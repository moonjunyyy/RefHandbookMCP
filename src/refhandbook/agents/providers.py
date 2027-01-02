"""Provider adapters over plain HTTP (agents/http.py, on the standard library), one per wire format:
Anthropic Messages, OpenAI Responses, OpenAI Chat Completions (what most OpenAI-compatible servers
speak), Gemini generateContent; and a scripted `fake` for tests.

An adapter is built for a base URL: the provider's own, or a custom key's. The base URL runs up to
and including the version path, the part before `/messages`, `/responses`, `/chat/completions` or
`/models/<m>:generateContent` (https://api.anthropic.com/v1, http://localhost:11434/v1). A custom
endpoint's address is checked before every call (`check_endpoint`): https, and a public address,
unless the administrator lists the host in RHB_AGENT_PRIVATE_ENDPOINTS (a model server on the LAN).

Each adapter maps one neutral shape onto its API:

    history  — a list of provider-native entries, appended to and never edited (the transcript);
    user(t)  — the native entry for a user text, with the pictures it shows (Picture);
    results  — the native entries answering every tool call of the last step (plus optional text,
               placed after the results: the append-only place for reminders and new mail), with the
               pictures a call gave (the read tool's of an image file);
    step()   — one model turn: returns the native entries to append, the text, the tool calls and
               the usage. With Options.live it is streamed (server-sent events) and `live` hears what
               the user would be shown so far: the turn's text, or what it has written of the reply
               tool's text (LIVE_TOOL); a stream that breaks is asked again whole.

A picture goes where the provider takes one: Claude an image block (also inside a tool_result),
Gemini an inlineData part after the function responses, OpenAI a user message after the tool
outputs (image_url, input_image) — the one place both of its formats take a picture.

The provider's own turn is appended verbatim: Anthropic thinking blocks, OpenAI reasoning items
(with encrypted content; the store is off) and Gemini thought signatures go back exactly as they
came. Anthropic binds thinking blocks to the conversation prefix, so nothing earlier is ever
rewritten: trimming old tool output is the server's context editing there, and a digest starts a
new segment that replays no earlier thinking (docs/agents.md §5).
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import os
import re
import socket
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .http import Client, HttpError, Response

log = logging.getLogger("refhandbook.agents.providers")

ANTHROPIC_URL = "https://api.anthropic.com/v1"
OPENAI_URL = "https://api.openai.com/v1"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta"
RETRYABLE = {408, 409, 429, 500, 502, 503, 504, 529}
# Claude API models that take the server-side refusal fallback (fallbacks: "default")
FALLBACK_MODELS = ("claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5")
FALLBACK_BETA = "server-side-fallback-2026-07-01"
TRIM_BETA = "context-management-2025-06-27"
# Effort levels in one order, lowest first. The grant's levels (team.EFFORTS) and every provider's
# are names on this scale. Which of them a model takes is the model's own: it is learned from the
# provider's answer, not listed here (Adapter._effort).
EFFORT_SCALE = ("none", "minimal", "low", "medium", "high", "xhigh", "max")


def effort_order(want: str) -> list[str]:
    """The levels to send for `want`, in the order they are tried: `want` itself, then the nearest on
    the scale, the lower before the higher at the same distance."""
    i = EFFORT_SCALE.index(want)
    return sorted(EFFORT_SCALE, key=lambda x: (abs(EFFORT_SCALE.index(x) - i), EFFORT_SCALE.index(x) > i))


def _put(body: dict[str, Any], path: tuple[str, ...], value: Any) -> None:
    *outer, leaf = path
    for k in outer:
        body = body.setdefault(k, {})
    body[leaf] = value


def _reasoning(d: dict[str, Any]) -> str:
    """What an OpenAI-compatible server says of its model's reasoning in a message or a delta, where it says it:
    reasoning_content (vLLM, DeepSeek) or reasoning (OpenRouter)."""
    for k in ("reasoning_content", "reasoning"):
        if isinstance(d.get(k), str):
            return d[k]
    return ""


def _has(body: dict[str, Any], path: tuple[str, ...]) -> bool:
    """Whether `body` holds a field at `path`."""
    for k in path:
        if not isinstance(body, dict) or k not in body:
            return False
        body = body[k]
    return True


def _get(body: Any, path: tuple[str, ...]) -> Any:
    """The value at `path` of `body`; None where there is none."""
    for k in path:
        if not isinstance(body, dict) or k not in body:
            return None
        body = body[k]
    return body


def _letters(text: str) -> str:
    """A text as a refusal is matched against field names: its letters alone, lower case."""
    return re.sub(r"[^a-z]", "", text.lower())


@dataclass(frozen=True)
class Field:
    """A field of a request that a model may refuse, and what is done when a refusal (a 400) names it (Adapter._yielded).
    `names`: how the provider's errors name it, letters only; `rank`: of the fields one refusal names, the lowest yields
    first. kind — drop: left out; levels: the next level the model takes (effort); items: the items of the list that the
    refusal names by `key` or by place (`index`, a pattern with the place as its group); alias: sent under `alias`, and
    left out once that is refused too."""
    path: tuple[str, ...]
    names: tuple[str, ...]
    rank: int
    kind: str = "drop"
    alias: tuple[str, ...] = ()
    key: str = ""
    index: str = ""


# the ranks of the fields every adapter may have (Adapter.fields): the least of a request first — a level down, then sampling,
# then being shown the thinking, then what one adapter adds (more_fields: 4–5), the output's bound (6), and the tools last
RANKS = {"effort": 0, "top_p": 1, "temperature": 2, "thoughts": 3}


def _drop(body: dict[str, Any], path: tuple[str, ...]) -> None:
    """Remove the field at `path`, and the objects it leaves empty."""
    if not path or path[0] not in body:
        return
    if len(path) == 1:
        del body[path[0]]
    elif isinstance(body[path[0]], dict):
        _drop(body[path[0]], path[1:])
        if not body[path[0]]:
            del body[path[0]]


@dataclass
class ToolSpec:
    name: str
    description: str
    schema: dict[str, Any]


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]
    error: str | None = None  # the arguments did not parse


@dataclass
class Picture:
    """A picture the model is shown: its bytes in base64 and its media type, and what it is (a path, a file's name)."""
    mime: str
    data: str
    name: str = ""


# a picture by its file's ending, of the kinds every provider takes; one of them at most PICTURE_BYTES (5 MB as base64,
# what Claude takes on every platform)
PICTURE_TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}
PICTURE_BYTES = 3_750_000
# Gemini's safety settings (generateContent safetySettings: ai.google.dev/api/generate-content, SafetySetting): the
# categories a person may set, and the thresholds, as the API names them. A category not set keeps the model's default
# (Off from Gemini 2.5 on); what no setting lifts (child safety and the like) stays blocked whatever is sent.
GEMINI_SAFETY: dict[str, tuple[str, ...]] = {
    "categories": ("HARM_CATEGORY_HARASSMENT", "HARM_CATEGORY_HATE_SPEECH", "HARM_CATEGORY_SEXUALLY_EXPLICIT",
                   "HARM_CATEGORY_DANGEROUS_CONTENT", "HARM_CATEGORY_JAILBREAK"),
    "thresholds": ("OFF", "BLOCK_NONE", "BLOCK_ONLY_HIGH", "BLOCK_MEDIUM_AND_ABOVE", "BLOCK_LOW_AND_ABOVE"),
}

# Gemini's image settings (generateContent generationConfig.imageConfig: ai.google.dev/api/generate-content, ImageConfig;
# local-inference T117): the aspect ratio and the size of the pictures an image model (Nano Banana) makes, as the API names
# them. One not set is the model's default (1K; a ratio from the pictures it is given); a model that takes one not (the
# text models, or a size it has not: Flash Lite Image 1K only) refuses it, and it is left out for that model (_yielded).
GEMINI_IMAGE: dict[str, tuple[str, ...]] = {
    "aspect_ratio": ("1:1", "1:4", "4:1", "1:8", "8:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9"),
    "image_size": ("512", "1K", "2K", "4K"),
}

LIVE_TOOL = "reply"  # the tool whose `text` the user is shown as it is written (agents/crew.py: a chat's answer)


@dataclass
class Step:
    native: list[Any]
    text: str
    calls: list[ToolCall]
    usage: dict[str, int]
    stop: str
    refusal: bool = False
    effort: str | None = None  # the effort level sent (None: none was); a refusing model gets another
    thinking: str = ""  # what the provider showed of its thinking (a summary), where it was asked to (Options.think)
    pictures: list[Picture] = field(default_factory=list)  # the pictures the model made in its answer (Gemini's image models)
    no_tools: bool = False  # the model takes no tools (it refused them): its text is its answer


@dataclass
class Options:
    max_output: int = 16000
    effort: str | None = None
    takes: list[str] | None = None  # the effort levels the model takes, as its provider lists them (None: unknown)
    trim: bool = False  # clear old tool results (Anthropic: server-side context editing)
    keep_results: int = 6  # with trim on the client side: tool results kept whole
    agent: dict[str, Any] = field(default_factory=dict)  # for the fake adapter
    live: Callable[[str], None] | None = None  # stream the turn; hears what the user is shown of it so far
    think: bool = False  # ask the provider to show its thinking, where it can (Adapter.thoughts_path)
    thought: Callable[[str], None] | None = None  # with live: hears what it has shown of its thinking so far
    safety: dict[str, str] | None = None  # Gemini's thresholds by category (GEMINI_SAFETY), where the block set some
    image: dict[str, str] | None = None  # Gemini's image settings (GEMINI_IMAGE: aspect_ratio, image_size), where it set some
    temperature: float | None = None  # sampling the block set (flows: sampling); None: the provider's own
    top_p: float | None = None


class StreamBroken(Exception):
    """A stream that does not read as its provider's: the turn is asked again whole."""


def _sse(line: str) -> Any:
    """The JSON of a server-sent event's `data:` line; None for any other line and for [DONE]."""
    if not line.startswith("data:"):
        return None
    d = line[5:].strip()
    if not d or d == "[DONE]":
        return None
    try:
        return json.loads(d)
    except ValueError as e:
        raise StreamBroken(f"a data line that is not JSON: {d[:200]}") from e


def _events(r: Response) -> list[Any]:
    return [x for x in (_sse(line) for line in r.text.splitlines()) if x is not None]


def _partial_text(raw: str) -> str | None:
    """The `text` field of a tool call's arguments as far as they are written (a JSON object cut anywhere): None
    before the field begins."""
    m = re.search(r'"text"\s*:\s*"', raw)
    if not m:
        return None
    esc = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", '"': '"', "\\": "\\", "/": "/"}
    out, i = [], m.end()
    while i < len(raw):
        c = raw[i]
        if c == '"':
            break
        if c == "\\":
            if i + 1 >= len(raw):
                break
            e = raw[i + 1]
            if e == "u":
                try:
                    out.append(chr(int(raw[i + 2:i + 6], 16)) if i + 6 <= len(raw) else "")
                except ValueError:
                    break
                if i + 6 > len(raw):
                    break
                i += 6
                continue
            out.append(esc.get(e, e))
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out).encode("utf-16", "surrogatepass").decode("utf-16", "replace")


class _Live:
    """What the user is shown of a turn while it is written: what it has written of the reply tool's text, once it
    calls that tool, else its text. `hear` is told each time that changes."""

    def __init__(self, hear: Callable[[str], None], thought: Callable[[str], None] | None = None):
        self.hear, self.thought, self.text, self.said, self.thinking = hear, thought, "", "", ""
        self.calls: dict[Any, list[str]] = {}  # the turn's tool calls as they are written: key → [name, raw arguments]

    def add_text(self, s: str) -> None:
        if s:
            self.text += s
            self._tell()

    def add_thought(self, s: str) -> None:
        """What the provider shows of its thinking, as it comes (Options.think)."""
        if s:
            self.thinking += s
            if self.thought is not None:
                self.thought(self.thinking)

    def tool(self, key: Any, name: str) -> None:
        self.calls.setdefault(key, [name, ""])

    def add_args(self, key: Any, s: str) -> None:
        if key in self.calls and s:
            self.calls[key][1] += s
            if self.calls[key][0] == LIVE_TOOL:
                self._tell()

    def _tell(self) -> None:
        reply = next((t for t in (_partial_text(raw) for name, raw in self.calls.values() if name == LIVE_TOOL)
                      if t is not None), None)
        shown = reply if reply is not None else self.text
        if shown != self.said:
            self.said = shown
            self.hear(shown)


class ProviderError(Exception):
    def __init__(self, message: str, *, status: int = 0, retryable: bool = False, retry_after: float | None = None,
                 auth: bool = False):
        super().__init__(message)
        self.status, self.retryable, self.retry_after, self.auth = status, retryable, retry_after, auth


def _said(r: Response) -> str:
    """What an error response says: the provider's message, else the start of the body."""
    try:
        body = r.json()
        return body.get("error", {}).get("message") if isinstance(body.get("error"), dict) else str(body)[:500]
    except ValueError:
        return r.text[:500]


def _check(r: Response, who: str) -> dict[str, Any]:
    if r.status_code == 200:
        return r.json()
    msg = _said(r)
    ra = r.headers.get("retry-after")
    try:
        retry_after = float(ra) if ra else None
    except ValueError:
        retry_after = None
    raise ProviderError(f"{who} {r.status_code}: {msg}", status=r.status_code, retryable=r.status_code in RETRYABLE,
                        retry_after=retry_after, auth=r.status_code in (401, 403))


def _args(raw: Any) -> tuple[dict[str, Any], str | None]:
    if isinstance(raw, dict):
        return raw, None
    try:
        v = json.loads(raw or "{}")
    except (TypeError, ValueError) as e:
        return {}, f"arguments are not valid JSON: {e}"
    return (v, None) if isinstance(v, dict) else ({}, "arguments must be a JSON object")


class EndpointRefused(ProviderError):
    pass


def _private_ok() -> set[str]:
    return {x.strip().lower() for x in os.environ.get("RHB_AGENT_PRIVATE_ENDPOINTS", "").split(",") if x.strip()}


async def check_endpoint(url: str) -> None:
    """Refuse a custom endpoint that is not https to a public address, unless its host (or host:port)
    is in RHB_AGENT_PRIVATE_ENDPOINTS. Checked on every call: a name can resolve elsewhere later."""
    from urllib.parse import urlparse

    u = urlparse(url)
    host = (u.hostname or "").lower()
    port = u.port or (443 if u.scheme == "https" else 80)
    allow = _private_ok()
    if host in allow or f"{host}:{port}" in allow:
        return
    if u.scheme != "https":
        raise EndpointRefused(f"{host}: plain http only to hosts the administrator lists in "
                              "RHB_AGENT_PRIVATE_ENDPOINTS", status=0)
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as e:
        raise EndpointRefused(f"{host}: does not resolve ({e})", status=0, retryable=True) from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise EndpointRefused(f"{host} resolves to {ip}, not a public address; the administrator can "
                                  "allow it in RHB_AGENT_PRIVATE_ENDPOINTS", status=0)


class Adapter:
    name = ""
    default_url = ""
    effort_path: tuple[str, ...] = ()  # where the effort level goes in the request body
    effort_names: tuple[str, ...] = ()  # how the provider's errors name that field: letters only, lower case
    # the usage counts that are part of another (count → the one it is in), for billable()
    usage_within: dict[str, str] = {}
    # its thinking is not bounded by the grant's limits: the approval page says so (docs/agents.md §5)
    thinking_unbounded = False
    # Options.think: where the request asks to be shown the thinking, with what; how its errors name that field
    thoughts_path: tuple[str, ...] = ()
    thoughts_value: Any = None
    thoughts_names: tuple[str, ...] = ()
    # where a request carries the sampling a block set (Options.temperature, top_p); an adapter with none sends none
    sampling_paths: dict[str, tuple[str, ...]] = {}
    # the fields of its requests other than effort, sampling and thoughts that a model may refuse (Field; ranks 4–7)
    more_fields: dict[str, Field] = {}

    def __init__(self, base_url: str | None = None):
        self.base = (base_url or self.default_url).rstrip("/")
        self.custom = bool(base_url) and self.base != self.default_url
        self.refused: dict[str, set[str]] = {}  # model → the effort levels it refused
        # model → what it refused of a request: a field's name, "<field>:<item>" for an item of a list, "<field>:alias"
        # for a field it takes only under its other name (Field). Kept with the key (agents/crew.py _learn).
        self.left_out: dict[str, set[str]] = {}
        self.fields = self._fields()

    def _fields(self) -> dict[str, Field]:
        """Every field of its requests that a model may refuse, one table: effort (levels), the sampling, the ask for
        thinking, and the adapter's own (more_fields)."""
        f: dict[str, Field] = {}
        if self.effort_path:
            f["effort"] = Field(self.effort_path, self.effort_names, RANKS["effort"], "levels")
        for n, path in self.sampling_paths.items():
            f[n] = Field(path, (_letters(n),), RANKS[n])
        if self.thoughts_path:
            f["thoughts"] = Field(self.thoughts_path, self.thoughts_names, RANKS["thoughts"])
        return {**f, **self.more_fields}

    def takes(self, model: str, name: str) -> bool:
        """Whether `model` has not refused the field `name` (or one of its items, as "<field>:<item>")."""
        return name not in self.left_out.get(model, ())

    def _field(self, body: dict[str, Any], model: str, name: str, value: Any) -> None:
        """Put `value` at the place of field `name` — under its other name once the model refused the first — unless it is
        None or the model refused the field."""
        f = self.fields[name]
        _drop(body, f.path)
        if f.alias:
            _drop(body, f.alias)
        if value is None or not self.takes(model, name):
            return
        _put(body, f.alias if f.alias and not self.takes(model, f"{name}:alias") else f.path, value)

    def _yielded(self, r: Response, body: dict[str, Any], model: str, opts: Options) -> bool:
        """Whether `r` refuses a field `body` carries: a 400 that names one (Field.names in its letters). Of the fields it
        names the one of lowest rank yields, as its kind says, and stays so for this model; the caller sends again. A
        refusal that names none of them is the caller's to report."""
        if r.status_code != 400:
            return False
        said = _letters(r.text)
        named = sorted((f.rank, n) for n, f in self.fields.items()
                       if (_has(body, f.path) or (f.alias and _has(body, f.alias))) and any(x in said for x in f.names))
        for _, n in named:
            if self._yield(n, r, body, model, opts):
                log.info("%s %s refused %s: %s", self.name, model, n, _said(r)[:200])
                return True
        return False

    def _yield(self, n: str, r: Response, body: dict[str, Any], model: str, opts: Options) -> bool:
        f = self.fields[n]
        out = self.left_out.setdefault(model, set())
        if f.kind == "levels":
            level = _get(body, f.path)
            if level is None:
                return False
            self.refused.setdefault(model, set()).add(str(level))
            self._effort(body, model, opts)
            return True
        if f.kind == "items":
            items = _get(body, f.path) or []
            hit = {x.get(f.key) for x in items if x.get(f.key) and x[f.key] in r.text}
            if f.index:
                hit |= {items[int(i)].get(f.key) for i in re.findall(f.index, r.text, re.I) if int(i) < len(items)}
            if not hit:
                return False
            out.update(f"{n}:{x}" for x in hit)
            left = [x for x in items if x.get(f.key) not in hit]
            if left:
                _put(body, f.path, left)
            else:
                _drop(body, f.path)
            return True
        if f.kind == "alias" and _has(body, f.path):
            out.add(f"{n}:alias")
            _put(body, f.alias, _get(body, f.path))
            _drop(body, f.path)
            return True
        out.add(n)
        _drop(body, f.path)
        if f.alias:
            _drop(body, f.alias)
        return True

    def _thoughts(self, body: dict[str, Any], model: str, opts: Options) -> None:
        """Ask in `body` to be shown the thinking (opts.think), where the provider can and `model` has not refused it."""
        if self.thoughts_path:
            self._field(body, model, "thoughts", self.thoughts_value if opts.think else None)

    def _sampling(self, body: dict[str, Any], model: str, opts: Options) -> None:
        """Put into `body` the sampling the block set (opts.temperature, opts.top_p), less what `model` refused."""
        for name in self.sampling_paths:
            self._field(body, model, name, getattr(opts, name))

    def _effort(self, body: dict[str, Any], model: str, opts: Options) -> str | None:
        """Put into `body` the level to send for opts.effort: the first of effort_order that `model`
        takes (opts.takes, when its provider lists them) and has not refused. Returns it; None when
        there is none to send, and the field is left out."""
        level = None
        if opts.effort and self.effort_path:
            refused = self.refused.get(model, set())
            takes = None if opts.takes is None else set(opts.takes)
            level = next((x for x in effort_order(opts.effort)
                          if x not in refused and (takes is None or x in takes)), None)
        if level is None:
            _drop(body, self.effort_path)
        else:
            _put(body, self.effort_path, level)
        return level

    def user(self, text: str, pictures: list[Picture] | tuple[Picture, ...] = ()) -> list[Any]:
        raise NotImplementedError

    def results(self, results: list[tuple[ToolCall, str, bool]], extra: str | None = None,
                pictures: dict[str, list[Picture]] | None = None) -> list[Any]:
        raise NotImplementedError

    async def step(self, http: Client, key: str, model: str, system: str, tools: list[ToolSpec],
                   history: list[Any], opts: Options) -> Step:
        """One turn: streamed where opts.live asks for it, and asked again whole where the stream breaks."""
        if opts.live is None:
            return await self._step(http, key, model, system, tools, history, opts, None)
        live = _Live(opts.live, opts.thought)
        try:
            return await self._step(http, key, model, system, tools, history, opts, live)
        except StreamBroken as e:
            log.warning("%s %s: the stream broke (%s); asked again whole", self.name, model, e)
            if live.said:
                opts.live("")
            if live.thinking and opts.thought is not None:
                opts.thought("")
            return await self._step(http, key, model, system, tools, history, opts, None)

    async def _step(self, http: Client, key: str, model: str, system: str, tools: list[ToolSpec],
                    history: list[Any], opts: Options, live: _Live | None) -> Step:
        raise NotImplementedError

    async def _post(self, http: Client, url: str, body: dict[str, Any], headers: dict[str, str],
                    live: _Live | None) -> Response:
        """The request, streamed into `live` where there is one (each event to _hear)."""
        if live is None:
            return await http.post(url, json=body, headers=headers)
        return await http.stream(url, json=body, headers=headers, line=lambda x: self._heard(live, x))

    def _heard(self, live: _Live, line: str) -> None:
        try:
            ev = _sse(line)
        except StreamBroken:
            return  # the whole stream is read again at its end, where it is refused
        if ev is not None:
            self._hear(live, ev)

    def _hear(self, live: _Live, ev: Any) -> None:
        """One event of the stream, told to `live`."""

    async def catalog(self, http: Client, key: str) -> dict[str, dict[str, Any]]:
        """The provider's model list: model → what it says of the model (effort: the levels it takes;
        max_input, max_output: token limits; price: costs.py's form), as far as it says anything."""
        raise NotImplementedError

    async def models(self, http: Client, key: str) -> list[str]:
        return list(await self.catalog(http, key))

    def billable(self, usage: dict[str, int]) -> dict[str, int]:
        """A step's usage with each token counted once, by kind (costs.KINDS)."""
        b = {k: int(usage.get(k, 0) or 0) for k in ("input", "output", "cache_read", "cache_write", "reasoning")}
        for part, whole in self.usage_within.items():
            b[whole] = max(0, b[whole] - b[part])
        return b


# ── Anthropic ────────────────────────────────────────────────────────────


class Anthropic(Adapter):
    name = "anthropic"
    default_url = ANTHROPIC_URL
    sampling_paths = {"temperature": ("temperature",), "top_p": ("top_p",)}
    effort_path = ("output_config", "effort")
    effort_names = ("effort",)
    # adaptive thinking, its summary shown: the latest models think without asking but show nothing unless asked
    # (platform.claude.com/docs/en/build-with-claude/thinking: display "summarized"); one that thinks only with a
    # budget refuses it, and is not asked again
    thoughts_path = ("thinking",)
    thoughts_value = {"type": "adaptive", "display": "summarized"}
    thoughts_names = ("thinking",)
    # the server-side refusal fallback, where the account or the model is offered none
    more_fields = {"fallbacks": Field(("fallbacks",), ("fallback",), 5)}

    @staticmethod
    def _betas(body: dict[str, Any]) -> list[str]:
        """The betas a request needs, by what it carries."""
        return [*([TRIM_BETA] if "context_management" in body else []), *([FALLBACK_BETA] if "fallbacks" in body else [])]

    def _headers(self, key: str, betas: list[str]) -> dict[str, str]:
        h = {"anthropic-version": "2023-06-01", "content-type": "application/json"}
        if key:
            h["x-api-key"] = key
        if betas:
            h["anthropic-beta"] = ",".join(betas)
        return h

    @staticmethod
    def _image(p: Picture) -> dict[str, Any]:
        return {"type": "image", "source": {"type": "base64", "media_type": p.mime, "data": p.data}}

    def user(self, text, pictures=()):  # noqa: ANN001
        return [{"role": "user", "content": [*(self._image(p) for p in pictures), {"type": "text", "text": text}]}]

    def results(self, results, extra=None, pictures=None):  # noqa: ANN001
        content: list[dict[str, Any]] = []
        for c, text, err in results:
            shown = (pictures or {}).get(c.id) or []
            body: Any = [{"type": "text", "text": text or "(a picture)"}, *(self._image(p) for p in shown)] if shown else text
            content.append({"type": "tool_result", "tool_use_id": c.id, "content": body, **({"is_error": True} if err else {})})
        if extra:
            content.append({"type": "text", "text": extra})
        return [{"role": "user", "content": content}]

    def _hear(self, live, ev):  # noqa: ANN001
        t = ev.get("type")
        if t == "content_block_start" and (ev.get("content_block") or {}).get("type") == "tool_use":
            live.tool(ev.get("index"), ev["content_block"].get("name", ""))
        elif t == "content_block_delta":
            d = ev.get("delta") or {}
            if d.get("type") == "text_delta":
                live.add_text(d.get("text", ""))
            elif d.get("type") == "input_json_delta":
                live.add_args(ev.get("index"), d.get("partial_json", ""))
            elif d.get("type") == "thinking_delta":
                live.add_thought(d.get("thinking", ""))

    @staticmethod
    def _streamed(r: Response) -> dict[str, Any]:
        """The message a stream of events makes (as the API would have answered it whole)."""
        msg: dict[str, Any] | None = None
        blocks: dict[int, dict[str, Any]] = {}
        raw: dict[int, str] = {}
        for ev in _events(r):
            t = ev.get("type")
            if t == "error":
                e = ev.get("error") or {}
                overloaded = e.get("type") in ("overloaded_error", "api_error", "rate_limit_error")
                raise ProviderError(f"anthropic: {e.get('type')}: {e.get('message', '')}", status=529 if overloaded else 0,
                                    retryable=overloaded)
            if t == "message_start":
                msg = dict(ev.get("message") or {})
            elif t == "content_block_start":
                blocks[ev["index"]] = dict(ev.get("content_block") or {})
            elif t == "content_block_delta":
                b, d = blocks[ev["index"]], ev.get("delta") or {}
                kind = d.get("type")
                if kind == "text_delta":
                    b["text"] = b.get("text", "") + d.get("text", "")
                elif kind == "input_json_delta":
                    raw[ev["index"]] = raw.get(ev["index"], "") + d.get("partial_json", "")
                elif kind == "thinking_delta":
                    b["thinking"] = b.get("thinking", "") + d.get("thinking", "")
                elif kind == "signature_delta":
                    b["signature"] = b.get("signature", "") + d.get("signature", "")
                elif kind == "citations_delta":
                    b.setdefault("citations", []).append(d.get("citation"))
            elif t == "content_block_stop":
                i = ev["index"]
                if i in raw:
                    try:
                        blocks[i]["input"] = json.loads(raw[i] or "{}")
                    except ValueError as e:
                        raise StreamBroken(f"a tool's arguments that are not JSON: {raw[i][:200]}") from e
            elif t == "message_delta" and msg is not None:
                msg.update({k: v for k, v in (ev.get("delta") or {}).items() if v is not None})
                msg["usage"] = {**(msg.get("usage") or {}), **(ev.get("usage") or {})}
        if msg is None:
            raise StreamBroken("no message_start")
        msg["content"] = [blocks[i] for i in sorted(blocks)]
        return msg

    async def _step(self, http, key, model, system, tools, history, opts, live):  # noqa: ANN001
        # the system prompt and the tools never change within an agent's life, the history is only
        # appended to: top-level cache_control caches the whole prefix up to the last block
        body: dict[str, Any] = {
            "model": model, "max_tokens": opts.max_output, "system": [{"type": "text", "text": system}],
            "tools": [{"name": t.name, "description": t.description, "input_schema": t.schema} for t in tools],
            "messages": history, "cache_control": {"type": "ephemeral"},
        }
        self._effort(body, model, opts)
        self._thoughts(body, model, opts)
        self._sampling(body, model, opts)
        if opts.trim:
            body["context_management"] = {"edits": [{"type": "clear_tool_uses_20250919"}]}
        if not self.custom and model in FALLBACK_MODELS:  # a safety decline is retried on another model in the same call
            self._field(body, model, "fallbacks", "default")
        url = f"{self.base}/messages"
        if live is not None:
            body["stream"] = True
        r = await self._post(http, url, body, self._headers(key, self._betas(body)), live)
        while self._yielded(r, body, model, opts):
            r = await self._post(http, url, body, self._headers(key, self._betas(body)), live)
        level = _get(body, self.effort_path)
        d = _check(r, "anthropic") if live is None or r.status_code != 200 else self._streamed(r)
        content = d.get("content") or []
        calls = [ToolCall(b["id"], b["name"], b.get("input") or {}) for b in content if b.get("type") == "tool_use"]
        text = "".join(b.get("text", "") for b in content if b.get("type") == "text")
        thinking = "\n\n".join(b["thinking"] for b in content if b.get("type") == "thinking" and b.get("thinking"))
        u = d.get("usage") or {}
        usage = {"input": u.get("input_tokens", 0), "output": u.get("output_tokens", 0),
                 "cache_read": u.get("cache_read_input_tokens") or 0,
                 "cache_write": u.get("cache_creation_input_tokens") or 0}
        stop = d.get("stop_reason") or ""
        return Step([{"role": "assistant", "content": content}], text, calls, usage, stop, refusal=stop == "refusal",
                    effort=level, thinking=thinking)

    async def catalog(self, http, key):  # noqa: ANN001
        d = _check(await http.get(f"{self.base}/models?limit=100", headers=self._headers(key, [])), "anthropic")
        out: dict[str, dict[str, Any]] = {}
        for m in d.get("data", []):
            info: dict[str, Any] = {}
            caps = m.get("capabilities")
            effort = caps.get("effort") if isinstance(caps, dict) else None
            if isinstance(effort, dict):
                info["effort"] = [] if effort.get("supported") is False else [
                    x for x in EFFORT_SCALE if isinstance(effort.get(x), dict) and effort[x].get("supported")]
            for field_, name in (("max_input_tokens", "max_input"), ("max_tokens", "max_output")):
                if isinstance(m.get(field_), int) and m[field_] > 0:
                    info[name] = m[field_]
            out[m["id"]] = info
        return out


# ── OpenAI (Responses API, stateless: store off, reasoning carried encrypted) ─────


def _bearer(key: str) -> dict[str, str]:
    return {"content-type": "application/json", **({"authorization": f"Bearer {key}"} if key else {})}


class OpenAI(Adapter):
    name = "openai"
    default_url = OPENAI_URL
    sampling_paths = {"temperature": ("temperature",), "top_p": ("top_p",)}
    effort_path = ("reasoning", "effort")
    effort_names = ("reasoningeffort",)
    usage_within = {"cache_read": "input", "reasoning": "output"}
    # a summary of its reasoning ("auto": the most detailed the model gives); a model without reasoning refuses it
    # (developers.openai.com/api/docs/guides/reasoning#reasoning-summaries)
    thoughts_path = ("reasoning", "summary")
    thoughts_value = "auto"
    thoughts_names = ("summary",)
    more_fields = {"include": Field(("include",), ("encrypted", "reasoning"), 5),  # a model without encrypted reasoning
                   "max_output": Field(("max_output_tokens",), ("maxoutputtokens",), 6)}

    def _headers(self, key: str) -> dict[str, str]:
        return _bearer(key)

    def user(self, text, pictures=()):  # noqa: ANN001
        return [{"role": "user", "content": [*({"type": "input_image", "image_url": f"data:{p.mime};base64,{p.data}"}
                                               for p in pictures), {"type": "input_text", "text": text}]}]

    def results(self, results, extra=None, pictures=None):  # noqa: ANN001
        out: list[Any] = [{"type": "function_call_output", "call_id": c.id, "output": text} for c, text, _ in results]
        shown = [p for c, _, _ in results for p in (pictures or {}).get(c.id) or []]
        if shown:
            out += self.user("The pictures the tool calls above gave: " + ", ".join(p.name or p.mime for p in shown), shown)
        if extra:
            out += self.user(extra)
        return out

    def _hear(self, live, ev):  # noqa: ANN001
        t = ev.get("type")
        if t == "response.output_item.added" and (ev.get("item") or {}).get("type") == "function_call":
            live.tool(ev.get("output_index"), ev["item"].get("name", ""))
        elif t == "response.output_text.delta":
            live.add_text(ev.get("delta", ""))
        elif t == "response.function_call_arguments.delta":
            live.add_args(ev.get("output_index"), ev.get("delta", ""))
        elif t == "response.reasoning_summary_part.added" and live.thinking:
            live.add_thought("\n\n")  # the next part of the summary
        elif t == "response.reasoning_summary_text.delta":
            live.add_thought(ev.get("delta", ""))

    @staticmethod
    def _streamed(r: Response) -> dict[str, Any]:
        for ev in reversed(_events(r)):
            t = ev.get("type")
            if t in ("response.completed", "response.incomplete") and isinstance(ev.get("response"), dict):
                return ev["response"]
            if t in ("response.failed", "error"):
                e = (ev.get("response") or {}).get("error") or ev.get("error") or ev
                raise ProviderError(f"openai: {e.get('message') or e}", retryable=False)
        raise StreamBroken("no response.completed")

    @staticmethod
    def _replayable(item: dict[str, Any]) -> dict[str, Any]:
        """With the store off, item ids refer to nothing on the server: keep them only on reasoning
        items (which carry their encrypted content)."""
        if item.get("type") == "reasoning":
            return item
        return {k: v for k, v in item.items() if k not in ("id", "status")}

    def _render(self, history: list[Any], opts: Options) -> list[Any]:
        items = [self._replayable(i) for i in history]
        if not opts.trim:
            return items
        outs = [i for i, it in enumerate(items) if it.get("type") == "function_call_output"]
        cut = set(outs[:-opts.keep_results]) if len(outs) > opts.keep_results * 2 else set()
        return [{**it, "output": "[older tool output elided; re-run or read the file if needed]"} if i in cut else it
                for i, it in enumerate(items)]

    async def _step(self, http, key, model, system, tools, history, opts, live):  # noqa: ANN001
        body: dict[str, Any] = {
            "model": model, "instructions": system, "input": self._render(history, opts), "store": False,
            "tools": [{"type": "function", "name": t.name, "description": t.description, "parameters": t.schema,
                       "strict": False} for t in tools],
        }
        self._field(body, model, "max_output", opts.max_output)
        self._effort(body, model, opts)
        self._thoughts(body, model, opts)
        self._sampling(body, model, opts)
        self._field(body, model, "include", ["reasoning.encrypted_content"])
        url = f"{self.base}/responses"
        if live is not None:
            body["stream"] = True
        r = await self._post(http, url, body, self._headers(key), live)
        while self._yielded(r, body, model, opts):  # a reasoning model takes no temperature or top_p, and so on
            r = await self._post(http, url, body, self._headers(key), live)
        level = _get(body, self.effort_path)
        d = _check(r, "openai") if live is None or r.status_code != 200 else self._streamed(r)
        output = d.get("output") or []
        calls, texts, thoughts, refusal = [], [], [], False
        for it in output:
            if it.get("type") == "reasoning":
                thoughts += [s.get("text", "") for s in it.get("summary") or [] if isinstance(s, dict) and s.get("text")]
            elif it.get("type") == "function_call":
                args, err = _args(it.get("arguments"))
                calls.append(ToolCall(it["call_id"], it["name"], args, err))
            elif it.get("type") == "message":
                for c in it.get("content") or []:
                    if c.get("type") == "output_text":
                        texts.append(c.get("text", ""))
                    elif c.get("type") == "refusal":
                        refusal = True
                        texts.append(c.get("refusal", ""))
        u = d.get("usage") or {}
        usage = {"input": u.get("input_tokens", 0), "output": u.get("output_tokens", 0),
                 "cache_read": (u.get("input_tokens_details") or {}).get("cached_tokens", 0),
                 "reasoning": (u.get("output_tokens_details") or {}).get("reasoning_tokens", 0)}
        stop = d.get("status", "")
        if stop == "incomplete":
            stop = "incomplete:" + str((d.get("incomplete_details") or {}).get("reason", ""))
        return Step(list(output), "".join(texts), calls, usage, stop, refusal=refusal, effort=level,
                    thinking="\n\n".join(thoughts))

    async def catalog(self, http, key):  # noqa: ANN001
        d = _check(await http.get(f"{self.base}/models", headers=self._headers(key)), "openai")
        return {i: {} for i in sorted(m["id"] for m in d.get("data", []))}


# ── OpenAI Chat Completions (most OpenAI-compatible servers: vLLM, Ollama, OpenRouter, …) ─────


class OpenAIChat(Adapter):
    name = "openai-chat"
    default_url = OPENAI_URL
    sampling_paths = {"temperature": ("temperature",), "top_p": ("top_p",)}
    effort_path = ("reasoning_effort",)
    effort_names = ("reasoningeffort",)
    usage_within = {"cache_read": "input"}
    # a model list's `pricing` (OpenRouter: USD per token, as strings) by costs.py's kinds
    PRICING = {"prompt": "input", "completion": "output", "input_cache_read": "cache_read",
               "input_cache_write": "cache_write", "internal_reasoning": "reasoning"}

    more_fields = {
        "stream_options": Field(("stream_options",), ("streamoptions",), 5),  # a server that streams without saying the usage
        # max_tokens, or max_completion_tokens where a model wants that name (OpenAI's reasoning models)
        "max_output": Field(("max_tokens",), ("maxtokens", "maxcompletiontokens"), 6, "alias", alias=("max_completion_tokens",)),
        # a server that serves no tool calls (vLLM without --enable-auto-tool-choice): the model answers in text
        "tools": Field(("tools",), ("toolchoice", "functioncalling"), 7),
    }

    def user(self, text, pictures=()):  # noqa: ANN001
        if not pictures:
            return [{"role": "user", "content": text}]
        return [{"role": "user", "content": [*({"type": "image_url", "image_url": {"url": f"data:{p.mime};base64,{p.data}"}}
                                               for p in pictures), {"type": "text", "text": text}]}]

    def results(self, results, extra=None, pictures=None):  # noqa: ANN001
        out: list[Any] = [{"role": "tool", "tool_call_id": c.id, "content": text} for c, text, _ in results]
        shown = [p for c, _, _ in results for p in (pictures or {}).get(c.id) or []]
        if shown:
            out += self.user("The pictures the tool calls above gave: " + ", ".join(p.name or p.mime for p in shown), shown)
        if extra:
            out += self.user(extra)
        return out

    def _hear(self, live, ev):  # noqa: ANN001
        d = ((ev.get("choices") or [{}])[0] or {}).get("delta") or {}
        if isinstance(d.get("content"), str):
            live.add_text(d["content"])
        live.add_thought(_reasoning(d))
        for tc in d.get("tool_calls") or []:
            fn = tc.get("function") or {}
            if fn.get("name"):
                live.tool(tc.get("index"), fn["name"])
            live.add_args(tc.get("index"), fn.get("arguments") or "")

    @staticmethod
    def _streamed(r: Response) -> dict[str, Any]:
        """The completion a stream of chunks makes (as the API would have answered it whole)."""
        text, refusal, finish, usage, reasoning = "", "", "", {}, ""
        calls: dict[int, dict[str, Any]] = {}
        for ch in _events(r):
            if ch.get("error"):
                e = ch["error"]
                raise ProviderError(f"openai-chat: {e.get('message') if isinstance(e, dict) else e}")
            usage = ch.get("usage") or usage
            for c in ch.get("choices") or []:
                d = c.get("delta") or {}
                text += d.get("content") or ""
                refusal += d.get("refusal") or ""
                reasoning += _reasoning(d)
                for tc in d.get("tool_calls") or []:
                    x = calls.setdefault(int(tc.get("index", len(calls))), {"id": "", "name": "", "arguments": ""})
                    fn = tc.get("function") or {}
                    x["id"] = x["id"] or tc.get("id") or ""
                    x["name"] += fn.get("name") or ""
                    x["arguments"] += fn.get("arguments") or ""
                finish = c.get("finish_reason") or finish
        msg: dict[str, Any] = {"content": text, **({"refusal": refusal} if refusal else {}),
                               **({"reasoning_content": reasoning} if reasoning else {})}
        if calls:
            msg["tool_calls"] = [{"id": x["id"], "type": "function", "function": {"name": x["name"], "arguments": x["arguments"]}}
                                 for _, x in sorted(calls.items())]
        return {"choices": [{"message": msg, "finish_reason": finish}], "usage": usage}

    def _render(self, history: list[Any], opts: Options) -> list[Any]:
        if not opts.trim:
            return history
        outs = [i for i, m in enumerate(history) if m.get("role") == "tool"]
        cut = set(outs[:-opts.keep_results]) if len(outs) > opts.keep_results * 2 else set()
        return [{**m, "content": "[older tool output elided; re-run or read the file if needed]"} if i in cut else m
                for i, m in enumerate(history)]

    async def _step(self, http, key, model, system, tools, history, opts, live):  # noqa: ANN001
        body: dict[str, Any] = {
            "model": model, "messages": [{"role": "system", "content": system}, *self._render(history, opts)],
        }
        self._field(body, model, "tools", [{"type": "function", "function": {"name": t.name, "description": t.description,
                                                                           "parameters": t.schema}} for t in tools] or None)
        self._field(body, model, "max_output", opts.max_output)
        self._effort(body, model, opts)
        self._sampling(body, model, opts)
        url = f"{self.base}/chat/completions"
        if live is not None:
            body["stream"] = True
            self._field(body, model, "stream_options", {"include_usage": True})
        r = await self._post(http, url, body, _bearer(key), live)
        while self._yielded(r, body, model, opts):
            r = await self._post(http, url, body, _bearer(key), live)
        level = _get(body, self.effort_path)
        d = _check(r, "openai-chat") if live is None or r.status_code != 200 else self._streamed(r)
        choice = (d.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        calls, native_calls = [], []
        for i, tc in enumerate(msg.get("tool_calls") or []):
            fn = tc.get("function") or {}
            cid = tc.get("id") or f"call-{len(history)}-{i}"
            args, err = _args(fn.get("arguments"))
            calls.append(ToolCall(cid, fn.get("name", ""), args, err))
            native_calls.append({"id": cid, "type": "function",
                                 "function": {"name": fn.get("name", ""), "arguments": fn.get("arguments") or "{}"}})
        text = msg.get("content") or ""
        if isinstance(text, list):  # some servers return content parts
            text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
        # only the fields every server accepts back (a reasoning_content echoed back is refused by some)
        entry: dict[str, Any] = {"role": "assistant", "content": text or None}
        if native_calls:
            entry["tool_calls"] = native_calls
        u = d.get("usage") or {}
        usage = {"input": u.get("prompt_tokens", 0), "output": u.get("completion_tokens", 0),
                 "cache_read": (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0}
        stop = choice.get("finish_reason") or ""
        return Step([entry], text, calls, usage, stop, refusal=bool(msg.get("refusal")) or stop == "content_filter",
                    effort=level, thinking=_reasoning(msg), no_tools=bool(tools) and not self.takes(model, "tools"))

    async def catalog(self, http, key):  # noqa: ANN001
        d = _check(await http.get(f"{self.base}/models", headers=_bearer(key)), "openai-chat")
        out: dict[str, dict[str, Any]] = {}
        for m in sorted((m for m in d.get("data", []) if isinstance(m, dict) and "id" in m), key=lambda m: m["id"]):
            info: dict[str, Any] = {}
            pricing = m.get("pricing")
            if isinstance(pricing, dict):
                price = {}
                for field_, kind in self.PRICING.items():
                    try:
                        x = float(pricing.get(field_))
                    except (TypeError, ValueError):
                        continue
                    if x > 0 or kind in ("input", "output"):
                        price[kind] = x
                if price.get("input", -1) >= 0 and price.get("output", -1) >= 0:  # a negative price: varies by route
                    info["price"] = price
            out[m["id"]] = info
        return out


# ── Gemini ───────────────────────────────────────────────────────────────

_GEMINI_SCHEMA_KEYS = {"type", "description", "properties", "required", "items", "enum", "format", "nullable"}


def gemini_schema(s: Any) -> Any:
    """JSON Schema → the OpenAPI subset generateContent accepts (upper-case types, no extras). A value of one of several
    types (anyOf: a text or a list of them) is said as the first, the one that subset can say."""
    if not isinstance(s, dict):
        return s
    some = [x for x in s.get("anyOf") or [] if isinstance(x, dict) and x.get("type") != "null"]
    if some and "type" not in s:
        s = {**{k: v for k, v in s.items() if k != "anyOf"}, **some[0]}
    out: dict[str, Any] = {}
    for k, v in s.items():
        if k not in _GEMINI_SCHEMA_KEYS:
            continue
        if k == "type":
            out[k] = (v[0] if isinstance(v, list) else v).upper()
        elif k == "properties":
            out[k] = {name: gemini_schema(sub) for name, sub in v.items()}
        elif k == "items":
            out[k] = gemini_schema(v)
        else:
            out[k] = v
    return out


class Gemini(Adapter):
    name = "gemini"
    default_url = GEMINI_URL
    sampling_paths = {"temperature": ("generationConfig", "temperature"), "top_p": ("generationConfig", "topP")}
    effort_path = ("generationConfig", "thinkingConfig", "thinkingLevel")
    effort_names = ("thinkinglevel",)
    usage_within = {"cache_read": "input"}  # thoughtsTokenCount is apart from candidatesTokenCount
    thinking_unbounded = True  # the grant's limits do not set its thinking (the user's choice)
    # its thought summaries, as parts marked thought (ai.google.dev/gemini-api/docs/generate-content/thinking#summaries)
    thoughts_path = ("generationConfig", "thinkingConfig", "includeThoughts")
    thoughts_value = True
    thoughts_names = ("includethoughts",)
    more_fields = {
        # a category a model refuses, named by itself or by its place (safety_settings[i])
        "safety": Field(("safetySettings",), ("safetysettings", "harmcategory"), 4, "items", key="category",
                        index=r"safety_?settings\[(\d+)\]"),
        # the pictures' ratio and size (GEMINI_IMAGE): a text model, or one without that size, refuses them
        "image": Field(("generationConfig", "imageConfig"), ("imageconfig", "aspectratio", "imagesize"), 5),
        # the image models (Nano Banana) take no bound on the output (local-inference U63) and no function calling (T102)
        "max_output": Field(("generationConfig", "maxOutputTokens"), ("maxoutputtokens",), 6),
        "tools": Field(("tools",), ("functioncalling",), 7),
    }

    def _headers(self, key: str) -> dict[str, str]:
        return {"content-type": "application/json", **({"x-goog-api-key": key} if key else {})}

    def _safety(self, body: dict[str, Any], model: str, opts: Options) -> None:
        """Put the block's thresholds (opts.safety) into `body`, less the categories `model` refused."""
        self._field(body, model, "safety", [{"category": c, "threshold": v} for c, v in (opts.safety or {}).items()
                                            if self.takes(model, f"safety:{c}")] or None)

    def _image_config(self, body: dict[str, Any], model: str, opts: Options) -> None:
        """Put the block's image settings (opts.image) into `body` as the API names them, unless `model` refused them."""
        names = {"aspect_ratio": "aspectRatio", "image_size": "imageSize"}
        self._field(body, model, "image", {names[k]: v for k, v in (opts.image or {}).items() if k in names} or None)

    @staticmethod
    def _image(p: Picture) -> dict[str, Any]:
        return {"inlineData": {"mimeType": p.mime, "data": p.data}}

    def user(self, text, pictures=()):  # noqa: ANN001
        return [{"role": "user", "parts": [*(self._image(p) for p in pictures), {"text": text}]}]

    def results(self, results, extra=None, pictures=None):  # noqa: ANN001
        parts: list[dict[str, Any]] = []
        for c, text, err in results:
            fr: dict[str, Any] = {"name": c.name, "response": {"error" if err else "output": text}}
            if not c.id.startswith("gemini-"):
                fr["id"] = c.id
            parts.append({"functionResponse": fr})
        for c, _, _ in results:  # after every response: each model that sees pictures takes them there
            for p in (pictures or {}).get(c.id) or []:
                parts += [{"text": f"The picture {c.name} gave: {p.name or p.mime}"}, self._image(p)]
        if extra:
            parts.append({"text": extra})
        return [{"role": "user", "parts": parts}]

    def _hear(self, live, ev):  # noqa: ANN001
        for i, p in enumerate(((ev.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []):
            if "functionCall" in p and p["functionCall"].get("name") == LIVE_TOOL:
                key = ("call", len(live.calls), i)
                live.tool(key, LIVE_TOOL)
                live.add_args(key, json.dumps(p["functionCall"].get("args") or {}, ensure_ascii=False))
            elif "text" in p and p.get("thought"):
                live.add_thought(p["text"])
            elif "text" in p:
                live.add_text(p["text"])

    @staticmethod
    def _streamed(r: Response) -> dict[str, Any]:
        """The answer a stream of chunks makes, as the same answer unstreamed has it: a run of text chunks (of one
        thoughtness) is one part, carrying the signature that came with any of its chunks; a signature that comes alone, in
        a part of no text, goes on the text part before it. A picture model checks that the text before its pictures keeps
        its signature: a run split in two left one of them without (local-inference H13, T118)."""
        parts: list[dict[str, Any]] = []
        out: dict[str, Any] = {}
        finish = ""
        chunks = _events(r)
        if not chunks:
            raise StreamBroken("no chunk")
        for ch in chunks:
            if ch.get("error"):
                e = ch["error"]
                raise ProviderError(f"gemini: {e.get('message') if isinstance(e, dict) else e}")
            if ch.get("usageMetadata"):
                out["usageMetadata"] = ch["usageMetadata"]
            if ch.get("promptFeedback"):
                out["promptFeedback"] = ch["promptFeedback"]
            for c in (ch.get("candidates") or [])[:1]:
                finish = c.get("finishReason") or finish
                for p in (c.get("content") or {}).get("parts") or []:
                    last = parts[-1] if parts else None
                    texts = {"text", "thought", "thoughtSignature"}
                    if (last is not None and "text" in p and set(p) <= texts and set(last) <= texts and "text" in last
                            and bool(p.get("thought")) == bool(last.get("thought"))
                            and not (p.get("thoughtSignature") and last.get("thoughtSignature"))):
                        last["text"] = last.get("text", "") + p.get("text", "")
                        if p.get("thoughtSignature"):
                            last["thoughtSignature"] = p["thoughtSignature"]
                    else:
                        parts.append(dict(p))
        if parts or finish:
            out["candidates"] = [{"content": {"role": "model", "parts": parts}, **({"finishReason": finish} if finish else {})}]
        return out

    def _render(self, history: list[Any], opts: Options) -> list[Any]:
        if not opts.trim:
            return history
        idx = [(i, j) for i, c in enumerate(history) for j, p in enumerate(c.get("parts") or [])
               if "functionResponse" in p]
        if len(idx) <= opts.keep_results * 2:
            return history
        cut = set(idx[:-opts.keep_results])
        out = []
        for i, c in enumerate(history):
            parts = []
            for j, p in enumerate(c.get("parts") or []):
                if (i, j) in cut:
                    fr = dict(p["functionResponse"])
                    fr["response"] = {"output": "[older tool output elided; re-run or read the file if needed]"}
                    p = {**p, "functionResponse": fr}
                parts.append(p)
            out.append({**c, "parts": parts})
        return out

    async def _step(self, http, key, model, system, tools, history, opts, live):  # noqa: ANN001
        body: dict[str, Any] = {"systemInstruction": {"parts": [{"text": system}]}, "contents": self._render(history, opts)}
        self._field(body, model, "tools", [{"functionDeclarations": [
            {"name": t.name, "description": t.description, "parameters": gemini_schema(t.schema)} for t in tools]}])
        self._field(body, model, "max_output", opts.max_output)
        self._effort(body, model, opts)
        self._thoughts(body, model, opts)
        self._safety(body, model, opts)
        self._image_config(body, model, opts)
        self._sampling(body, model, opts)
        url = f"{self.base}/models/{model}:" + ("generateContent" if live is None else "streamGenerateContent?alt=sse")
        r = await self._post(http, url, body, self._headers(key), live)
        while self._yielded(r, body, model, opts):
            r = await self._post(http, url, body, self._headers(key), live)
        level = _get(body, self.effort_path)
        d = _check(r, "gemini") if live is None or r.status_code != 200 else self._streamed(r)
        cands = d.get("candidates") or []
        u = d.get("usageMetadata") or {}
        usage = {"input": u.get("promptTokenCount", 0), "output": u.get("candidatesTokenCount", 0),
                 "cache_read": u.get("cachedContentTokenCount", 0), "reasoning": u.get("thoughtsTokenCount", 0)}
        if not cands:
            reason = (d.get("promptFeedback") or {}).get("blockReason", "no candidates")
            return Step([], f"(blocked: {reason})", [], usage, str(reason), refusal=True, effort=level)
        content = cands[0].get("content") or {"role": "model", "parts": []}
        content.setdefault("role", "model")
        calls, texts, thoughts, pictures = [], [], [], []
        for i, p in enumerate(content.get("parts") or []):
            if "functionCall" in p:
                fc = p["functionCall"]
                calls.append(ToolCall(fc.get("id") or f"gemini-{i}", fc["name"], fc.get("args") or {}))
            elif "text" in p and p.get("thought"):
                thoughts.append(p["text"])
            elif "text" in p:
                texts.append(p["text"])
            elif isinstance(p.get("inlineData"), dict) and not p.get("thought"):  # a picture it made (its thought's are drafts)
                pic = p["inlineData"]
                pictures.append(Picture(pic.get("mimeType") or "image/png", pic.get("data") or "", f"picture {len(pictures) + 1}"))
        stop = cands[0].get("finishReason", "")
        return Step([content], "".join(texts), calls, usage, stop,
                    refusal=stop in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII"), effort=level,
                    thinking="\n\n".join(t for t in thoughts if t), pictures=pictures,
                    no_tools=bool(tools) and not self.takes(model, "tools"))

    async def _levels(self, http, key) -> list[str] | None:  # noqa: ANN001
        """The levels the API itself names for the effort field, read from its own description (Google's discovery
        document): the request's schema followed along effort_path to the field's values. None when it is not said.
        Its model list does not say which of them a model takes: that is found out (Adapter._yielded)."""
        root, _, version = self.base.rpartition("/")
        try:
            r = await http.get(f"{root}/$discovery/rest?version={version}", headers=self._headers(key))
            schemas = r.json()["schemas"] if r.status_code == 200 else {}
            at = schemas["GenerateContentRequest"]
            for name in self.effort_path:
                at = at["properties"][name]
                at = schemas[at["$ref"]] if "$ref" in at else at
            return [x for x in EFFORT_SCALE if x.upper() in at["enum"]] or None
        except (HttpError, KeyError, TypeError, ValueError) as e:
            log.info("gemini: its description names no effort levels: %r", e)
            return None

    async def catalog(self, http, key):  # noqa: ANN001
        d = _check(await http.get(f"{self.base}/models?pageSize=200", headers=self._headers(key)), "gemini")
        levels = None if self.custom else await self._levels(http, key)
        out: dict[str, dict[str, Any]] = {}
        for m in sorted(d.get("models", []), key=lambda m: m.get("name", "")):
            if "generateContent" not in (m.get("supportedGenerationMethods") or []):
                continue
            info: dict[str, Any] = {}
            if m.get("thinking") is False:
                info["effort"] = []  # it does not think: no level is sent
            elif m.get("thinking") and levels:
                info["effort"] = list(levels)
            for field_, name in (("inputTokenLimit", "max_input"), ("outputTokenLimit", "max_output")):
                if isinstance(m.get(field_), int) and m[field_] > 0:
                    info[name] = m[field_]
            out[m["name"].removeprefix("models/")] = info
        return out


# ── fake (tests) ─────────────────────────────────────────────────────────


class Fake(Adapter):
    """A scripted provider. `policy(agent, history, system)` returns {"text": str, "calls": [(name,
    args), ...]}; the history entries are plain dicts {"role", "text"|"calls"|"results"}."""

    name = "fake"

    def __init__(self, policy: Callable[[dict[str, Any], list[Any], str], dict[str, Any]], base_url: str | None = None):
        super().__init__(base_url)
        self.policy = policy
        self.n = 0

    def user(self, text, pictures=()):  # noqa: ANN001
        return [{"role": "user", "text": text, **({"pictures": [p.name for p in pictures]} if pictures else {})}]

    def results(self, results, extra=None, pictures=None):  # noqa: ANN001
        return [{"role": "user", "text": extra or "",
                 "results": [{"id": c.id, "name": c.name, "text": t, "error": e,
                              **({"pictures": [p.name for p in (pictures or {})[c.id]]} if (pictures or {}).get(c.id) else {})}
                             for c, t, e in results]}]

    async def step(self, http, key, model, system, tools, history, opts):  # noqa: ANN001
        out = self.policy(opts.agent, history, system)
        calls = []
        for name, args in out.get("calls", []):
            self.n += 1
            calls.append(ToolCall(f"call{self.n}", name, args))
        if opts.live is not None:  # as a stream would tell it: the thinking, the text, then the reply tool's text
            live = _Live(opts.live, opts.thought)
            if opts.think:
                live.add_thought(out.get("thinking", ""))
            live.add_text(out.get("text", ""))
            for c in calls:
                live.tool(c.id, c.name)
                live.add_args(c.id, json.dumps(c.args, ensure_ascii=False))
        entry = {"role": "assistant", "text": out.get("text", ""), "calls": [c.__dict__ for c in calls]}
        n_in = sum(len(json.dumps(h)) for h in history) // 4
        return Step([entry], out.get("text", ""), calls, {"input": n_in, "output": 10}, "tool_use" if calls else "end",
                    thinking=out.get("thinking", "") if opts.think else "")

    async def catalog(self, http, key):  # noqa: ANN001
        return {"fake": {}}


# by wire format (keys.FORMATS)
ADAPTERS: dict[str, Callable[..., Adapter]] = {"anthropic": Anthropic, "openai": OpenAI, "openai-chat": OpenAIChat,
                                               "gemini": Gemini}


def adapter(fmt: str, base_url: str = "") -> Adapter:
    try:
        return ADAPTERS[fmt](base_url or None)
    except KeyError as e:
        raise ProviderError(f"no adapter for format {fmt!r}") from e


async def check_key(provider: str, secret: str, fmt: str, base: str) -> tuple[dict[str, dict[str, Any]], str]:
    """Check a key once with the provider's model list: (its catalog, "ok"); a refused key raises; a
    provider that cannot be reached now gives ({}, "unchecked") (the runner finds out on use)."""
    from portal.i18n import t

    from . import keys as K
    from .http import Client

    if provider not in K.PROVIDERS:
        raise K.KeyError_(t("제공자를 고르세요"))
    if provider == "custom":
        if fmt not in K.FORMATS:
            raise K.KeyError_(t("Custom 서버의 형식을 고르세요"))
        base = K.check_base_url(base)
        try:
            await check_endpoint(base)
        except EndpointRefused as e:
            raise K.KeyError_(t("이 주소는 쓸 수 없습니다: {error}", error=e)) from e
    else:
        fmt, base = K.NATIVE_FORMAT[provider], ""
    try:
        async with Client(timeout=15.0, workers=2) as http:
            models = await adapter(fmt, base).catalog(http, secret)
        return models, "ok"
    except ProviderError as e:
        if e.auth:
            raise K.KeyError_(t("제공자가 키를 거부했습니다 ({status})", status=e.status)) from e
        if e.status == 404:  # no model list on this server: the key is not refused
            return {}, "unchecked"
        raise K.KeyError_(K.scrub(t("키를 확인하지 못했습니다: {error}", error=e), [secret])[:300]) from e
    except (HttpError, ValueError):
        return {}, "unchecked"
