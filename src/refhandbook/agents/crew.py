"""The agents at work (docs/agents.md §6): one `Crew` per store runs that store's approved runs, one
asyncio task per agent, in the runner unit (the only process that can open the users' API keys).

A run is found by its marker, `<db>.sandbox/runs/<hex>`, which the approval page writes when the user
approves it and the crew removes when the run closes; so the runner opens only stores with work. A
store with an enabled schedule has `<db>.sandbox/schedules`: the crew fires what is due (presets.py).

The planner (`tick`, about once a second, under the store's lock):
  - opens the root agent (a lead) of a newly approved run;
  - opens queued spawns as slots free;
  - starts a task for every open agent whose lease it can take (a crashed runner's lease expires);
  - cancels a run the user (or the model, through agent_run) asked to cancel;
  - closes a run whose root agent has finished, which applies the grant's retention.

An agent's task is the loop: lease, budget checks, one model turn, the tool calls, the results, again.
The store is never touched while a model call or a sandbox command is in flight: every store access
is a short `with self.lock:` block with no await inside, so the job runner's threads and the planner
interleave with the agents.

Routing (the grant's `routes`): an agent starts on the first route for its role. A call that keeps
failing (retryable errors after backoff), a refused key or a refused endpoint moves it to the next
route for the role; with another wire format, its transcript cannot be carried over, so it starts a
new segment from its brief and notes. With no route left, the agent is cancelled with the reason,
which its parent (or, for the root, the user) reads.

Transcripts are JSONL files beside the store (`<db>.sandbox/agents/<hex>/transcripts/<a>.jsonl`), one
line per model turn, user text or batch of tool results, each tagged with its segment. A segment is
what one model call sees; a new one starts at a digest checkpoint, at every step under the `minimal`
context level, and after a switch of wire format. A turn whose tool results never landed (the runner
was killed) gets "interrupted" results on resume: tool calls are never replayed.
"""

from __future__ import annotations

import asyncio
import base64
import functools
import inspect
import json
import logging
import os
import re
import secrets
import shutil
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from .. import graphs
from ..instructions import INSTRUCTIONS
from ..kernel.graph import KernelError
from ..kernel.scopes import ScopeRefused
from ..store import HandbookError
from . import costs
from . import providers as P
from .http import Client, HttpError
from .keys import RELIST, Key, KeyError_, KeyStore, scrub
from . import flows
from .presets import Presets
from .team import NOTE_KINDS, ROLES, Team, TeamError, effort_of, render_note
from .branches import Branches, branch_name, offers_git
from .workspace import Workspace

log = logging.getLogger("refhandbook.crew")

K = "kernel"
RELIST_WAIT = 20.0  # seconds the first agent on a key waits for a newer model list, at most
LEASE = 120.0  # seconds; renewed before every step and while waiting
TICK = 1.0
SHOW = 6000  # characters of a tool result the model sees (head and tail of longer output)
DIGEST_EVERY = 12  # steps per segment under the digest context level
MAX_CLONES = 4
WAIT_MAX = 7200.0
POLL = 1.0  # seconds between checks while an agent waits for children (no tokens spent)
# a chat's answer not given by this many turns: the runner asks for it every turn after (local-inference U66: 42 turns
# of reading and no answer shown)
CHAT_REPLY_BY = 4
CHAT_NO_REPLY = ("You have not replied yet, after {turns} turns, and the user sees nothing. Call reply now with what you "
                 "have: the answer, or what you found so far and what you are still doing. Go on after it if more is left.")
SH_WAIT_CHAT = 60.0  # seconds a chat's answer waits on a command before it is handed back as a job (_t_sh)
# … and any other agent, unless it asks for more, and at most (agent-providers U15 T19: a turn held 36120 s by one command,
# its page still, its budget unchecked)
SH_WAIT = 300.0
SH_WAIT_MAX = 1800.0
# a chat's block that has replied: the model turns it is given after that for the handbook's work, then it is finished
# with its reply (local-inference U68 T108: a block that had answered went on to its turn limit, the run not ending)
CHAT_AFTER_REPLY = 8
JOB_POLL = 0.3  # … and while its sandbox command runs, whose end it hears (bell.py)
NUDGES = 2  # answers without a tool call before the answer is taken as the agent's exit
CONCURRENT_CALLS = 4  # model calls in flight per key
HB_START = 12000  # characters of what start showed that a block's first brief carries


def run_dir(ws: Workspace, run: str) -> Path:
    return ws.base / "agents" / run.split(":", 1)[1]


def mark(ws: Workspace, run: str) -> None:
    """Tell the runner the run has work (the approval page, after the grant)."""
    d = ws.base / "runs"
    d.mkdir(parents=True, exist_ok=True)
    (d / run.split(":", 1)[1]).touch()


def unmark(ws: Workspace, run: str) -> None:
    (ws.base / "runs" / run.split(":", 1)[1]).unlink(missing_ok=True)


def schedules_marker(ws: Workspace) -> Path:
    """Present while the store has an enabled schedule (agents/presets.py), so the runner opens it."""
    return ws.base / "schedules"


def _cut(text: str, n: int = SHOW) -> str:
    if len(text) <= n:
        return text
    head = n // 3
    return f"{text[:head]}\n… ({len(text) - n} characters cut) …\n{text[-(n - head):]}"


# ── prompts and tools: fixed for an agent's life, so the provider's prompt cache holds ──────

COMMON = """\
You are one agent of a team working on a run for a user. The team shares knowledge through notes
(a note is written once and passed by id), talks through messages, and splits work by spawning
agents. Your brief (the first message) says who you are, your task, and what you hold.

How to work:
- Work with the tools. Every answer you give must be a tool call; text alone does not reach anyone.
- Record what you learn as notes (note): one fact, finding, decision or plan per note, with the ids
  it rests on in refs. Others see your notes by id; post=true shares a note with the whole run.
- The sandbox (sh, read, write, ls) has no network unless the user's policy allows it; your working
  directory there is your run's directory under /work, shared with your team.
{team}- A note becomes verified only when another agent checks it (verify). Never verify your own note.
- End with finish(outcome, text, refs): text is what your parent (or the user) reads; refs carry the
  notes that back it. If finish is refused, the refusal says what is missing.
- Stuck on a known kind of problem? lookup the symptom in the handbook and follow the card.
"""

# what an agent that may spawn is told besides (a flow's plain block works alone: it has no such tools)
TEAM = """\
- Spawn only for independent, context-heavy subtasks; give a child the note ids it needs (give),
  not long text. Where your brief leaves the model of those you spawn to you, name the cheapest one
  that can do the part (spawn's model).
- Read your children's results with wait before you finish; you cannot finish while one is unread.
"""
ALONE = ("spawn", "wait", "cancel")  # the tools of an agent with others under it

ROLE_TEXT = {
    "lead": "Your role: lead. Plan the work, split it among workers where that pays, check what comes "
            "back (have a verifier check what matters), and give the user one clear result.",
    "worker": "Your role: worker. Do your task thoroughly and report back what you found or made, with "
              "the notes and files that back it. Spawn only if your task truly splits.",
    "verifier": "Your role: verifier. Check the notes and results you were given: re-derive, re-run, look "
                "for counter-evidence. Mark each with verify (verified or disputed, with evidence), then "
                "finish with your verdict.",
    "alone": "Your role: this step of the flow, alone. Do its task yourself, thoroughly, and finish with what "
             "you found or made, and the notes and files that back it: the next step works from that.",
}


def next_label(choices: list[dict[str, str]], want: str) -> str | None:
    """The arrow a flow step's agent named (its label as drawn), by name or by the step it leads to."""
    for c in choices:
        if want in (c["label"].lower(), c["to"].lower() or flows.END):
            return c["label"]
    return None


def system_prompt(role: str, alone: bool = False) -> str:
    return COMMON.replace("{team}", "" if alone else TEAM) + "\n" + ROLE_TEXT["alone" if alone else role]


S = {"type": "string"}
IDS = {"type": "array", "items": {"type": "string"}}


def _tool(name: str, description: str, props: dict[str, Any], required: list[str]) -> P.ToolSpec:
    return P.ToolSpec(name, description, {"type": "object", "properties": props, "required": required})


TOOLS = [
    _tool("sh", "Run a shell command in the sandbox, in your run's directory under /work. Returns the exit "
          "code, stdout and stderr (long output is cut in the middle). A command still running after `wait` seconds goes "
          "on beside your work, and its job is handed back: sh(job=…) waits on it again and reads it.",
          {"cmd": S, "timeout": {"type": "number", "description": "seconds the command may run; at most the policy's"},
           "wait": {"type": "number", "description": "seconds to wait for it before it is handed back as a job that goes "
                                                     "on (default 300, at most 1800; a chat's answer: 60 unless you say more)"},
           "job": {"type": "string", "description": "a job sh handed back: wait on it and read it, in place of cmd"}}, []),
    _tool("branch", "Take git repositories of the user's folders onto this run's branch, so that the run can change them. "
          "Name the ones you are about to change, by path, and no others: until then they are read-only, and reading "
          "needs no branch. A folder that is no repository needs none: it is written in place.",
          {"repos": {**IDS, "description": "paths, e.g. [\"/Workspace/project\"]"}}, ["repos"]),
    _tool("read", "Read a text file of the workspace (a path relative to your run's directory, or /work/…). A picture "
          "(png, jpg, gif, webp) is shown to you as a picture.",
          {"path": S, "offset": {"type": "integer"}, "limit": {"type": "integer"}}, ["path"]),
    _tool(P.LIVE_TOOL, "Show the user your answer now: it is the chat's reply, in Markdown ($…$ for math), shown to them as "
          "you write it. What is left to do (the handbook's work) goes on after it; finish ends the turn.",
          {"text": S}, ["text"]),
    _tool("write", "Write a text file of the workspace (replacing it).", {"path": S, "text": S}, ["path", "text"]),
    _tool("ls", "List a directory of the workspace.", {"path": S}, []),
    _tool("note", "Record a note (one fact, finding, plan, decision or question). Returns its id.",
          {"text": S, "kind": {"type": "string", "enum": list(NOTE_KINDS)}, "title": S, "refs": IDS,
           "pin": {"type": "boolean", "description": "keep it whole in your context"},
           "post": {"type": "boolean", "description": "share it with every agent of the run"}}, ["text"]),
    _tool("recall", "Search the run's notes by words.", {"query": S, "limit": {"type": "integer"}}, ["query"]),
    _tool("open", "Show a note, message or artifact of the run by id.", {"id": S}, ["id"]),
    _tool("verify", "Mark another agent's note verified or disputed, with your evidence.",
          {"id": S, "verdict": {"type": "string", "enum": ["verified", "disputed"]}, "evidence": S},
          ["id", "verdict", "evidence"]),
    _tool("send", "Send a message to another agent of the run, carrying notes by id.",
          {"to": S, "text": S, "refs": IDS}, ["to", "text"]),
    _tool("spawn", "Start agents. mode fresh: one agent (role, goal, give). split: one per part. clone: n "
          "copies of you that continue from your context, each with a variant instruction. Returns ids; "
          "with no slot free a spawn is queued and starts when one frees.",
          {"mode": {"type": "string", "enum": ["fresh", "split", "clone"]},
           "role": {"type": "string", "enum": list(ROLES)}, "goal": S, "give": IDS,
           "model": {"type": "string", "description": "one of the grant's models for that role"},
           "parts": {"type": "array", "items": {"type": "object", "properties": {
               "goal": S, "give": IDS, "role": {"type": "string", "enum": list(ROLES)}, "model": S},
               "required": ["goal"]}},
           "n": {"type": "integer"}, "variants": {"type": "array", "items": S}}, ["mode"]),
    _tool("wait", "Wait (without spending tokens) for agents you spawned to finish, and read their results. "
          "ids: default all your unfinished children. mode all (default) or any.",
          {"ids": IDS, "mode": {"type": "string", "enum": ["all", "any"]}, "timeout": {"type": "number"}}, []),
    _tool("cancel", "Cancel one of your descendants (and its own descendants).", {"id": S, "why": S}, ["id", "why"]),
    _tool("checkpoint", "Write a digest of your work so far (goal, done, open, decisions, note ids); your "
          "context restarts from it. Call it when asked to.", {"digest": S}, ["digest"]),
    _tool("finish", "End your work: outcome, the text your parent (or the user) reads, and the notes that "
          "back it. In a flow whose step has several next steps, next names the one to go to.",
          {"outcome": {"type": "string", "enum": ["done", "partial", "failed"]}, "text": S, "refs": IDS,
           "next": {"type": "string", "description": "in a flow: the name of the next step, as your brief lists"}},
          ["outcome", "text"]),
    _tool("lookup", "Find handbook cards for a situation (a symptom, an error, a few words).", {"situation": S},
          ["situation"]),
    _tool("open_entry", "Open a handbook card by id.", {"id": S}, ["id"]),
]


# ── transcripts ──────────────────────────────────────────────────────────


class Transcript:
    def __init__(self, path: Path):
        self.path = path

    def lines(self, seg: int | None = None) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        out = []
        for raw in self.path.read_text().splitlines():
            try:
                x = json.loads(raw)
            except ValueError:
                continue  # a line cut by a crash
            if seg is None or x.get("seg") == seg:
                out.append(x)
        return out

    def append(self, seg: int, kind: str, entries: list[Any], calls: list[P.ToolCall] | None = None) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line: dict[str, Any] = {"seg": seg, "kind": kind, "entries": entries, "at": round(time.time(), 3)}
        if calls:
            line["calls"] = [{"id": c.id, "name": c.name, "args": c.args} for c in calls]
        with open(self.path, "a") as f:
            f.write(json.dumps(line, ensure_ascii=False, default=str) + "\n")


# ── an agent's state in the task ─────────────────────────────────────────


class AgentFailed(Exception):
    pass


# ── a block that works in a RefHandbook session (flows: handbook; docs/agents.md "A block in a RefHandbook session") ──

# The handbook's tools a block's agent is given, as the server gives them to a conversation; start and end are the runner's
# (it opens the session at the agent's first brief and ends it when the agent ends), and deleting is left to the user's own.
HB_TOOLS = ("pop", "ack", "push", "add", "set", "link", "unlink", "carry", "refs", "open_node", "tree", "query",
            "entry_node", "ref", "unref", "tag", "bookmark", "memo")
HB_READS = {"refs", "open_node", "tree", "query"}
HB_BRIEF = ("RefHandbook, the user's knowledge ledger and work queue, is open for you in session {session}, as it is for any "
            "conversation with the user. The orders it gives every conversation:\n{orders}\n"
            "Here the runner has called start for you (with the user's words, when there are any), and the sandbox's tools are "
            "sh, read, write and ls. Begin with what is in hand. Every handbook tool names your session; it is filled in when you "
            "leave it out. Do not end the session: it ends when you finish, and your finish text is what the user reads.")
# a chat's block (flows: reply, local-inference U65): what it does, in order, before anything it may look up — a model follows
# what comes first, and it is in the middle of answering one turn
CHAT_STEPS = ("You answer one turn of the user's chat. Do these in order:\n"
              "1. Call reply with your answer to the user's last message, as soon as you have it: the user sees it as you write "
              "it. Look in the handbook or the sandbox first only where the answer needs it; a command that runs long is "
              "handed back as a job after a minute (sh): reply first, and read it after.\n"
              "{handbook}"
              "{last}. Call finish with outcome \"done\". Its text may be empty: the reply is the answer.")
CHAT_HANDBOOK = ("2. Your RefHandbook session {session} is already open: the runner called start for you, so call neither start "
                 "nor end. Its item in hand is at the end of this brief (IN HAND): do it as its card says, then ack it; ack "
                 "gives the next. Go on until nothing is in hand. Every handbook tool names your session; it is filled in "
                 "when you leave it out.\n")
CHAT_PERSON = "What the user has said of themselves (their RefHandbook, topic person), to answer them as they are:\n{person}"
CHAT_TOOLLESS = ("You answer one turn of the user's chat, and you take no tools: what you write, and any picture you make, "
                 "is the answer the user is shown. Answer the user's last message.")
CHAT_ORDERS = ("To look things up, not to follow now: the orders RefHandbook gives every conversation (its first call, start, "
               "is done for you: your session above is open), and below them what start showed.\n{orders}")


def _plain(schema: Any) -> Any:
    """A tool's JSON schema as every provider takes it: an optional value as its own type, without titles or defaults.
    The names under `properties` are the arguments', not keywords: an argument called `title` (entry_node's) stays, or
    `required` would name what is not there — Gemini refuses the whole request for it (400, 2026-12-30)."""
    if isinstance(schema, list):
        return [_plain(x) for x in schema]
    if not isinstance(schema, dict):
        return schema
    some = [x for x in schema.get("anyOf") or [] if x != {"type": "null"}]
    if len(some) == 1:
        schema = {**{k: v for k, v in schema.items() if k != "anyOf"}, **some[0]}
    return {k: ({name: _plain(sub) for name, sub in v.items()} if k in ("properties", "$defs") and isinstance(v, dict) else _plain(v))
            for k, v in schema.items() if k not in ("title", "default")}


@functools.cache
def handbook_tools() -> dict[str, tuple[Callable[..., Any], Any, P.ToolSpec]]:
    """name → (function, its argument model, its tool for the provider): the server's own functions and descriptions."""
    from mcp.server.mcpserver.utilities.func_metadata import func_metadata

    from .. import entry_api, memo_api, query_api, work_api

    fns = {f.__name__: f for f in [*work_api.WRITE_TOOLS, *entry_api.READ_TOOLS, *entry_api.WRITE_TOOLS,
                                   *query_api.READ_TOOLS, *memo_api.WRITE_TOOLS]}
    out = {}
    for name in HB_TOOLS:
        fn = fns[name]
        meta = func_metadata(fn)
        out[name] = (fn, meta, P.ToolSpec(name, (inspect.getdoc(fn) or name)[:1500], _plain(meta.arg_model.model_json_schema())))
    return out


@dataclass
class Ctx:
    aid: str
    run: str
    role: str
    seg: int
    route: int
    adapter: P.Adapter
    key: Key
    transcript: Transcript
    history: list[Any] = field(default_factory=list)
    alone: bool = False  # a flow's plain block: it spawns nobody
    branches: bool = False  # its policy mounts folders to write, and offers git: there may be repositories to take
    finished: bool = False
    closing: bool = False  # its last model turn: it is offered finish alone (and a chat's reply), to hand in what it has
    said: str = ""  # the last text it wrote: what it hands in if it is ended at its turn limit (_budget)
    new_segment: str | None = None  # a digest to restart from after this step
    since_segment: int = 0
    handbook: str = ""  # the RefHandbook session it works in (flows: handbook), once the runner opened it
    chat: dict[str, Any] | None = None  # a chat's block (flows: reply): its turns streamed, its answer shown by reply
    safety: dict[str, str] | None = None  # what its block asks of Gemini's safety filters (flows: safety), its helpers too
    sampling: dict[str, Any] = field(default_factory=dict)  # how its block's model samples (flows: sampling), its helpers too
    thinking: str = ""  # what its provider has shown of its thinking in the steps before this one (flows: reply)
    pictures: dict[str, list[P.Picture]] = field(default_factory=dict)  # the pictures the step's tool calls gave, by call


class _LiveWriter:
    """What a chat's block has written so far in a step (`live`), and what it has shown of its thinking (`thinking`,
    after that of its steps before, `before`), kept on its agent at most every `every` seconds (flows: reply); flush
    keeps the last of them."""

    def __init__(self, crew: Crew, aid: str, every: float, before: str):
        self.crew, self.aid, self.every, self.before, self.at = crew, aid, every, before, 0.0
        self.pending: dict[str, str] = {}

    def __call__(self, text: str) -> None:
        self._hold("live", text)

    def thought(self, text: str) -> None:
        self._hold("thinking", _joined(self.before, text))

    def _hold(self, name: str, text: str) -> None:
        self.pending[name] = text
        if time.monotonic() - self.at >= self.every:
            self.flush()

    def flush(self) -> None:
        if not self.pending:
            return
        said, self.pending, self.at = self.pending, {}, time.monotonic()
        with self.crew.lock:
            self.crew.team.update_agent(self.aid, **said)


def _mounts(ws: Any, policy: str) -> list[dict[str, Any]]:
    """The folders of the user's that `policy` mounts ({target, rw, source}); none where it is not there."""
    try:
        return list(ws.policy(policy)["attrs"].get("mounts") or [])
    except HandbookError:
        return []


def _places(mounts: list[dict[str, Any]]) -> str:
    """The mounts in words: each target, and whether it may be written."""
    return ", ".join(f"{m['target']} ({'writable' if m.get('rw') else 'read-only'})" for m in mounts)


def _joined(before: str, now: str) -> str:
    """The thinking of a chat's block so far: its earlier steps', then this one's."""
    return f"{before}\n\n{now}" if before and now else before or now


class Crew:
    """The runs of one store. Every store access holds `lock` (the job runner's lock for the store)."""

    def __init__(self, ws: Workspace, lock: threading.RLock, keys: KeyStore | None, *,
                 runner: Any = None, adapter_for: Callable[[Key], P.Adapter] | None = None,
                 http: Client | None = None, prices: costs.Prices | None = None):
        self.ws, self.lock, self.keys, self.runner = ws, lock, keys, runner
        self.prices = prices
        self.adapter_for = adapter_for or (lambda k: P.adapter(k.format, k.base_url))
        self.http = http
        with lock:
            self.team = Team(ws.g)
            self.presets = Presets(ws.g, schedules_marker(ws))
        self.g = ws.g
        self.uid = ws.owner
        self.rid = f"crew:{os.getpid()}:{secrets.token_hex(3)}"
        self.tasks: dict[str, asyncio.Task[None]] = {}
        self.sems: dict[str, asyncio.Semaphore] = {}
        self.relisted: dict[tuple[str, str], float] = {}  # a key → when its provider was last asked for its models
        self.ending: list[tuple[str, str]] = []  # runs that just ended, and how: their branches are finished next
        self.waits: dict[str, tuple[list[str], str]] = {}  # an agent in `wait` → what for, and its mode (all, any)
        self.stopped = False
        self.leaving = False  # another runner takes over: each agent here goes to it after the step it is in
        self.planning = False  # in the middle of a tick: a run's branches may be being finished

    # ── the planner ──────────────────────────────────────────────────────

    def runs(self) -> list[str]:
        d = self.ws.base / "runs"
        return [f"run:{m.name}" for m in sorted(d.iterdir())] if d.is_dir() else []

    async def serve(self) -> None:
        while not self.stopped:
            self.planning = True
            try:
                await self.tick()
            except Exception:  # noqa: BLE001 — one bad tick never stops the crew
                log.exception("crew %s: tick", self.uid)
            self.planning = False
            await asyncio.sleep(TICK)

    async def tick(self) -> int:
        """One planning pass; returns how many agent tasks it started."""
        if self.http is None:
            self.http = Client(timeout=900.0)
        if self.prices is not None:
            await self.prices.refresh(self.http)  # only when the kept catalog is old: a file's age otherwise
        for aid, t in list(self.tasks.items()):
            if t.done():
                del self.tasks[aid]
            elif self.leaving and aid in self.waits:  # it does nothing but wait for others: the next runner's can as well
                t.cancel()
        if self.leaving:
            return 0
        with self.lock:  # the user's schedules that are due open their runs (as the page would)
            for run in self.presets.due():
                mark(self.ws, run)
        started = 0
        for run in self.runs():
            try:
                with self.lock:
                    start = self._plan(run)
            except Exception as e:  # noqa: BLE001 — one run that cannot be planned holds no other up
                log.exception("run %s: planning", run)
                self._stuck(run, f"{type(e).__name__}: {e}")
                continue
            self._stuck(run, "")
            for aid in start:
                self.tasks[aid] = asyncio.create_task(self._agent(aid), name=aid)
                started += 1
        while self.ending:  # outside the store's lock: git runs in the sandbox for as long as it takes
            await self._end_branches(*self.ending.pop(0))
        return started

    async def _end_branches(self, run: str, outcome: str) -> None:
        """A run's branches at its end (agents/branches.py): committed, merged when it ended done; the run keeps
        what became of each."""
        if self.runner is None or not hasattr(self.runner, "end_branches"):
            return
        try:
            with self.lock:
                goal = self.g.node(run)["content"]
                policy = self.team.grant(run)["policy"]
        except (TeamError, KernelError):
            return  # never granted: no command ran, no branch was made
        try:
            got = await asyncio.to_thread(self.runner.end_branches, run, policy, outcome, goal)
            if got:
                with self.lock:
                    self.g.update_node(run, actor=K, attrs={"branches": got})
        except Exception:  # noqa: BLE001 — one run's branches never stop the crew
            log.exception("run %s: its branches", run)

    def _stuck(self, run: str, why: str) -> None:
        """Say on the run why it does not go on (the page shows it), and take that back once it does."""
        try:
            with self.lock:
                n = self.g.get_node(run)
                if n is not None and (n["attrs"].get("stuck") or "") != why:
                    self.g.update_node(run, actor=K, attrs={"stuck": why or None})
        except Exception:  # noqa: BLE001
            log.exception("run %s: saying why it is stuck", run)

    def _plan(self, run: str) -> list[str]:
        t, g = self.team, self.g
        n = g.get_node(run)
        if n is None or n["state"] != "open":
            unmark(self.ws, run)
            return []
        a = n["attrs"]
        if a.get("cancel"):
            for ag in t.agents(run, "open"):
                task = self.tasks.pop(ag["id"], None)
                if task is not None:
                    task.cancel()
            t.cancel_run(run, str(a["cancel"]), actor=K)
            self._stop_jobs(run)
            self.ending.append((run, "cancelled"))
            self._retained(run)
            unmark(self.ws, run)
            return []
        if a.get("phase") not in ("approved", "running"):
            return []
        root = t.root(run)
        if root is None:
            try:
                root = t.open_agent(run, role="lead", goal=n["content"], mode="root", actor=K, own=bool(a.get("flow")))
            except (KernelError, HandbookError) as e:
                t.set_phase(run, "failed", error=str(e))
                t.cancel_run(run, f"the lead could not start: {e}", actor=K)
                unmark(self.ws, run)
                return []
        if g.node(root)["state"] == "closed":
            ra = g.node(root)["attrs"]
            if ra.get("outcome") in ("cancelled", "failed"):  # the lead did not get there: the run failed
                stopped = ra.get("flow_end") if ra.get("flow_end") != "end" else None  # a flow says where, and why
                t.set_phase(run, "failed", error=ra.get("error") or stopped or f"the lead ended {ra.get('outcome')}")
                self._stop_jobs(run)
            try:
                t.close_run(run, actor=K)
            except ScopeRefused as e:
                t.set_phase(run, "failed", error=str(e))
                log.warning("run %s cannot close: %s", run, e)
            self.ending.append((run, g.node(run)["attrs"].get("phase") or "failed"))
            self._retained(run)
            unmark(self.ws, run)
            return []
        for q in t.queued(run):
            if t.free_slot(run) is None:
                break
            spec, parent = q["attrs"]["spec"], q["attrs"]["parent"]
            if g.node(parent)["state"] != "open":
                t.mark_request(q["id"], "dropped", why="its parent finished")
                continue
            try:
                child = t.open_agent(run, parent=parent, actor="model", **spec)
                t.mark_request(q["id"], "started", agent=child)
            except (KernelError, HandbookError) as e:
                t.mark_request(q["id"], "dropped", why=str(e))
        self._unjam(run)
        start = []
        for ag in t.agents(run, "open"):
            if ag["id"] in self.tasks:
                continue
            if t.lease(ag["id"], self.rid, LEASE):
                start.append(ag["id"])
        return start

    def _unjam(self, run: str) -> None:
        """When every agent at work waits for others and those asked for have no place to start in, none of them
        could ever go on: the last one asked for is dropped, and whoever waits for it is told to do it itself."""
        t = self.team
        queued = t.queued(run)
        if not queued or t.free_slot(run) is not None:
            return
        for a in t.crewed(run):
            if a["state"] != "open":
                continue
            ids, mode = self.waits.get(a["id"], ([], ""))
            done, pending, dropped = self._resolve(ids)
            if not pending or (mode == "any" and (done or dropped)):
                return  # at work, or about to be
        n = t.grant(run)["max_agents"]
        t.mark_request(queued[-1]["id"], "dropped", why=f"all {n} agents the run may have at once are waiting for "
                       "others, so it cannot start: do it yourself")

    def _retained(self, run: str) -> None:
        """Transcripts follow retention: kept under all and verified, removed under exits and purge."""
        try:
            level = self.team.grant(run)["retention"]
        except TeamError:
            level = "verified"
        if level in ("exits", "purge"):
            shutil.rmtree(run_dir(self.ws, run) / "transcripts", ignore_errors=True)

    # ── an agent ─────────────────────────────────────────────────────────

    async def _agent(self, aid: str) -> None:
        try:
            await self._live(aid)
        except asyncio.CancelledError:
            raise
        except AgentFailed as e:
            self._fail(aid, str(e))
        except Exception as e:  # noqa: BLE001 — the agent ends with the reason; the crew goes on
            log.exception("agent %s", aid)
            self._fail(aid, f"runner error: {type(e).__name__}: {e}")
        finally:
            with self.lock:
                n = self.g.get_node(aid)
                if n is not None and n["state"] == "open":
                    self.team.release(aid, self.rid)
                elif n is not None and n["attrs"].get("hb_session") and not n["attrs"].get("hb_ended"):
                    self._end_handbook(aid, n["attrs"]["hb_session"])

    # ── a flow's conductor (agents/flows.py): the root of a run with a flow, which calls no model ──

    async def _conduct(self, aid: str, flow: dict[str, Any]) -> None:
        while not self.leaving:
            with self.lock:
                if not self.team.lease(aid, self.rid, LEASE) or self.g.node(aid)["state"] != "open":
                    return
                if self._conduct_step(aid, flow):
                    return
            await asyncio.sleep(POLL)

    def _exit(self, root: str, child: str) -> dict[str, Any] | None:
        for e in self.g.edges(dst=root, type_="to"):
            p = self.g.node(e["src"])
            if p["attrs"].get("from") == child and p["attrs"].get("kind") == "exit":
                return p
        return None

    def _conduct_step(self, aid: str, flow: dict[str, Any]) -> bool:
        """One look at the flow: while a block runs, wait; when it has finished, follow the arrow its
        agent chose into the next block, or end. True once the flow has ended.

        The conductor keeps `flow_path` (each block run in order: step, agent, the arrow taken out of
        it) and, at the end, `flow_end` (why it stopped)."""
        t, g = self.team, self.g
        root = g.node(aid)
        run = root["attrs"]["run"]
        path: list[dict[str, Any]] = [dict(x) for x in root["attrs"].get("flow_path") or []]
        if not path:
            return self._open_block(aid, run, flow, path, flow["start"], None)
        last = path[-1]
        if "agent" not in last:  # opened by an earlier look that found no slot: try again
            return self._open_block(aid, run, flow, path[:-1], last["step"], last.get("after"))
        n = g.node(last["agent"])
        if n["state"] != "closed":
            return False
        s = flows.step(flow, last["step"])
        outcome = n["attrs"].get("outcome") or "failed"
        p = self._exit(aid, last["agent"])
        if p is not None and p["state"] == "sent":
            t.read(aid, p["id"])
        chosen = n["attrs"].get("next")
        edge = flows.choose(flow, s["id"], chosen, sum(1 for x in path if x["step"] == s["id"]))
        if outcome in ("failed", "cancelled") and not chosen:
            why = p["content"].removeprefix("cancelled: ").splitlines()[:1] if p and outcome == "cancelled" else []
            return self._end(aid, flow, path, ": ".join([f"'{s['title']}' {outcome}", *(x[:300] for x in why)]))
        if n["attrs"].get("exhausted") and not chosen:  # it handed in what it had at its turn limit: the flow ends with it
            return self._end(aid, flow, path, f"'{s['title']}' {outcome}: {n['attrs']['exhausted']}")
        if edge is None:
            if flows.outs(flow, s["id"]):
                return self._end(aid, flow, path, f"'{s['title']}' chose no next step"
                                 + (f" ({chosen!r} is not one of its arrows)" if chosen else ""))
            return self._end(aid, flow, path, "")
        last["next"] = edge["label"]
        if not edge["to"]:
            return self._end(aid, flow, path, "")
        visits = sum(1 for x in path if x["step"] == edge["to"])
        if visits >= flow["max_visits"]:
            nxt = flows.step(flow, edge["to"])
            return self._end(aid, flow, path, f"'{nxt['title']}' would run more than {flow['max_visits']} times")
        before = {"title": s["title"], "outcome": outcome, "text": p["content"] if p else "",
                  "give": [x["id"] for x in t.carried(p["id"])] if p else []}
        return self._open_block(aid, run, flow, path, edge["to"], before)

    def _open_block(self, aid: str, run: str, flow: dict[str, Any], path: list[dict[str, Any]], sid: str,
                    before: dict[str, Any] | None) -> bool:
        """Open the agent of a block: its command, then what the block before it returned (and the notes
        that came with it); it learns the arrows out of it, to choose one when it finishes."""
        t = self.team
        s = flows.step(flow, sid)
        if t.free_slot(run) is None:  # the block before is still giving its place back: the next look tries again
            t.update_agent(aid, flow_path=[*path, {"step": sid, "after": before}], status="waiting")
            return False
        visit = 1 + sum(1 for x in path if x["step"] == sid)
        goal = s["command"]
        if before:
            goal += (f"\n\nWhat the previous step '{before['title']}' returned ({before['outcome']}):\n"
                     f"{before['text']}")
        choices = [{"label": e["label"], "to": flows.step(flow, e["to"])["title"] if e["to"] else ""}
                   for e in flows.ways(flow, sid, visit)]
        try:
            with self.g.tx():  # the block and its place on the path at once: a runner stopped here opens it once
                child = t.open_agent(run, role="lead" if s.get("team") else "worker", goal=goal, parent=aid, model=s["model"],
                                     key=s["key"], give=(before or {}).get("give") or [], actor=K, variant=s["title"], own=True,
                                     helpers=flows.helpers(s), effort=s.get("effort", ""),
                                     helper_effort=s.get("helper_effort", "") if s.get("team") else "")
                t.update_agent(child, step=sid, block=s["title"], visit=visit, alone=not s.get("team"), choices=choices,
                               round=visit > 1 and flows.endless(flow), **({"handbook": s["handbook"]} if "handbook" in s else {}),
                               **({"chat": s["reply"]} if s.get("reply") else {}), **({"pictures": s["pictures"]} if s.get("pictures") else {}),
                               **({"safety": s["safety"]} if s.get("safety") else {}),
                               **({"sampling": s["sampling"]} if s.get("sampling") else {}))
                t.update_agent(aid, flow_path=[*path, {"step": sid, "agent": child}], status="waiting")
        except (KernelError, HandbookError) as e:  # there was a place: what refused it stays, so the flow ends
            return self._end(aid, flow, path, f"'{s['title']}' could not start: {e}")
        return False

    def _end(self, aid: str, flow: dict[str, Any], path: list[dict[str, Any]], why: str) -> bool:
        """End the flow: the result is the last block's text, after the path taken; `why`, if the flow
        stopped before a block with no arrow out of it."""
        t, g = self.team, self.g
        path = [x for x in path if "agent" in x]
        names = [flows.step(flow, x["step"])["title"] for x in path]
        last = path[-1] if path else None
        text, refs, outcome = "", [], "failed"
        if last is not None:
            n = g.node(last["agent"])
            p = self._exit(aid, last["agent"])
            if p is not None:
                if p["state"] == "sent":
                    t.read(aid, p["id"])
                text = p["content"]
                refs = [x["id"] for x in t.carried(p["id"])]
            outcome = n["attrs"].get("outcome") or "failed"
            if outcome == "cancelled":
                outcome = "failed"
            if why and outcome == "done":
                outcome = "partial"
        for p in t.inbox(aid):  # anything else addressed to the conductor
            t.read(aid, p["id"])
        # one block that ran once and ended as drawn: its text is the result, nothing to add
        head = "" if len(path) == 1 and not why else \
            "Path: " + (" → ".join(names) or "(none)") + (f"\nStopped: {why}" if why else "")
        t.update_agent(aid, flow_path=path, flow_end=why or "end")
        t.finish(aid, outcome, f"{head}\n\n{text}".strip(), list(dict.fromkeys(refs)), actor=K)
        return True

    def _fail(self, aid: str, why: str) -> None:
        with self.lock:
            n = self.g.get_node(aid)
            if n is not None and n["state"] == "open":
                self.team.update_agent(aid, error=why)
                self.team.cancel_agent(aid, why, actor=K)

    def _open_key(self, provider: str, label: str) -> Key:
        if self.keys is None:
            raise KeyError_("the runner has no access to API keys (no agent-keys credential)")
        return self.keys.get(self.uid, provider, label)

    def _brief(self, aid: str, note: str = "") -> str:
        t, g = self.team, self.g
        n = g.node(aid)
        a = n["attrs"]
        run = a["run"]
        grant = t.grant(run)
        r = g.node(run)
        held = t.held(aid)
        digest = a.get("digest")
        if a.get("chat"):
            return self._chat_brief(aid, note)
        parts = [f"You are agent {aid}, role {a['role']}, depth {a['depth']} of at most {grant['max_depth']}.",
                 f"Run {run}. The user's goal: {r['content']}"]
        if a.get("block"):
            k = int(a.get("visit") or 1)
            parts.append(f"You are the step '{a['block']}' of a flow the user drew"
                         + (f", for the {_nth(k)} time" if k > 1 else "") + f". Your task: {n['content']}")
            choices = a.get("choices") or []
            if len(choices) > 1:
                parts.append("When you finish, choose what comes next with finish(next=...), one of:\n" + "\n".join(
                    f"- {c['label']!r} (" + (f"goes to the step '{c['to']}')" if c["to"] else
                                             "ends the run: your finish text is the result the user reads)") for c in choices))
                if a.get("round"):
                    parts.append(f"The flow is drawn as a round with no way out, so it goes on until a step ends it. "
                                 f"When the user's goal is met and another round would find nothing to do, choose "
                                 f"{choices[-1]['label']!r}; while something is left, go on.")
            elif choices and not choices[0]["to"]:
                parts.append("The run ends when you finish: your finish text is the result the user reads.")
            elif choices:
                parts.append(f"When you finish, the step '{choices[0]['to']}' comes next and gets your finish text.")
            else:
                parts.append("Yours is the last step: your finish text is the result the user reads.")
        elif a.get("parent"):
            parts.append(f"Your parent is {a['parent']}; your task from it: {n['content']}")
        else:
            parts.append("You lead the run: your finish text is the result the user reads.")
        if a.get("variant"):
            parts.append(f"Your variant: {a['variant']}")
        parts += self._sandbox(a, run, grant)
        if a.get("hb_session"):
            parts.append(HB_BRIEF.format(session=a["hb_session"], orders=INSTRUCTIONS))
        parts += self._held(aid, a, grant, held, digest, note)
        return "\n\n".join(parts)

    def _chat_brief(self, aid: str, note: str) -> str:
        """A chat's block (flows: reply): its steps first, in order, then the app's words for the turn, the conversation,
        its sandbox, and last what it may look up — the handbook's orders and what start showed (`note`). Under the lock."""
        n = self.g.node(aid)
        a = n["attrs"]
        run = a["run"]
        grant = self.team.grant(run)
        sid = a.get("hb_session")
        who = self._person()
        said = [CHAT_PERSON.format(person=who)] if who else []
        if a.get("toolless"):  # a model that takes no tools (an image model): the turn and the conversation, nothing to call
            return "\n\n".join([CHAT_TOOLLESS, *said, n["content"], f"The conversation so far:\n{self.g.node(run)['content']}"])
        parts = [CHAT_STEPS.format(handbook=CHAT_HANDBOOK.format(session=sid) if sid else "", last=3 if sid else 2),
                 *said, n["content"], f"The conversation so far (the run's goal, agent {aid}):\n{self.g.node(run)['content']}"]
        parts += self._sandbox(a, run, grant)
        parts += self._held(aid, a, grant, self.team.held(aid), a.get("digest"), "")
        if sid:
            parts.append(CHAT_ORDERS.format(orders=INSTRUCTIONS))
        if note:
            parts.append(note)
        return "\n\n".join(parts)

    def _person(self) -> str:
        """What the user has said of themselves (query_api.person: the topic `person`, by code), for a chat's brief; ''
        where there is none or the store cannot say. Under the lock."""
        from .. import query_api

        try:
            with graphs.within(self.ws.hb):
                return query_api.person()
        except (KernelError, HandbookError, OSError):
            return ""

    def _sandbox(self, a: dict[str, Any], run: str, grant: dict[str, Any]) -> list[str]:
        """What an agent's brief says of its sandbox: its directory and limits, the user's folders in it, and where it may
        write them (a repository on the run's branch). Under the lock."""
        t = self.team
        parts = [f"Sandbox: your working directory is /work/runs/{run.split(':', 1)[1]} (policy "
                 f"{grant['policy']}). Limits: {grant['max_steps']} model turns for you"
                 + ("." if a.get("alone") else f"; {grant['max_agents']} agents at once, you among them, and "
                    f"{len(t.free_tickets(run))} more to spawn in the run.")]
        mounts = _mounts(self.ws, grant["policy"])
        rw = [m["target"] for m in mounts if m.get("rw")]
        if mounts:  # where they are: the file tools see /work alone (_path)
            parts.append(f"The user's folders mounted in your sandbox: {_places(mounts)}. They are in your shell (sh); "
                         "read, write and ls reach /work alone.")
        if rw and not self._branches(grant["policy"]):
            parts.append(f"The user's folders you may write are {', '.join(rw)}. There is no git in your sandbox, so what "
                         "you change in them changes in place, at once.")
        elif rw:
            parts.append(f"The user's folders you may write are {', '.join(rw)}. Some of what is in them are git "
                         "repositories, some are not.\n"
                         "- A repository is read-only until you take it: branch(repos=[...]) puts it on this run's branch "
                         f"{branch_name(run)}, for every agent of the run. Take only those you are about to change; to "
                         "read, build or test elsewhere, none. When the run ends done, what was changed on the branch is "
                         "committed and merged into the branch the repository has checked out, or left on the run's "
                         "branch if the merge conflicts. Commit on that branch and switch to no other: what is on "
                         "another is not merged. It holds what git tracks; branch says where the rest can be read.\n"
                         "- A folder that is no repository has no branch and no history: what you write there is changed "
                         "in place, at once, where the user and other runs see it. Change only what the task asks for, "
                         "and keep a copy of what you overwrite.")
            if on := Branches(run_dir(self.ws, run), run).of("open"):
                parts.append("On the run's branch so far: " + ", ".join(r.inside for r in on) + ".")
            if shut := self._shut(run):
                parts.append(shut)
        return parts

    def _held(self, aid: str, a: dict[str, Any], grant: dict[str, Any], held: list[Any], digest: str | None,
              note: str) -> list[str]:
        """The rest of a brief: the models it may spawn on, the notes it holds, its last digest, and `note`."""
        parts = []
        pinned = [render_note(x) for x, pin in held if pin]
        others = [render_note(x, full=False) for x, pin in held if not pin]
        on = a.get("helpers")
        if on and not on.get("any"):
            parts.append(f"The agents you spawn run on {on['model']} (the user's choice: leave spawn's model out).")
        elif on:
            parts.append(f"The agents you spawn run on {on['model']} unless you name another (spawn's model). "
                         "Models: " + "; ".join(sorted({x["model"] + self._priced(x) for x in grant["routes"]})))
        elif not a.get("alone"):
            models = sorted({f"{x['model']} ({', '.join(x['roles'])}{self._priced(x, '; ')})" for x in grant["routes"]})
            parts.append("Models of the grant: " + "; ".join(models))
        if pinned:
            parts.append("Notes you hold (pinned):\n" + "\n".join(pinned))
        if others:
            parts.append("Other notes you hold (open them by id):\n" + "\n".join(others))
        if digest:
            parts.append(f"Your last digest:\n{digest}")
        if note:
            parts.append(note)
        return parts

    def _shut(self, run: str) -> str:
        """The repositories the run may only read, because no branch could be made in them, and why; '' when none."""
        shut = Branches(run_dir(self.ws, run), run).of("closed")
        return "Read-only in this run, since no branch of its own could be made there: " + "; ".join(
            f"{r.inside} ({' '.join(r.why.split())[:200]})" for r in shut) if shut else ""

    def _branches(self, policy: str) -> bool:
        """Whether a run of this policy may take repositories: it mounts folders to write, and offers git."""
        try:
            pol = self.ws.policy(policy)["attrs"]
        except HandbookError:
            return False
        return any(m.get("rw") for m in pol.get("mounts") or []) and offers_git(pol)

    def _untaken(self, run: str, text: str) -> str:
        """After a command that found something read-only: how to take the repositories it speaks of."""
        seen = Branches(run_dir(self.ws, run), run).of("seen")
        named = [r.inside for r in seen if re.search(re.escape(r.inside) + r"(?![\w.-])", text)]
        if not seen:
            return ""
        return ("Read-only until this run takes it: branch(repos=[" + ", ".join(json.dumps(x, ensure_ascii=False) for x in named)
                + "])." if named else "A git repository of the user's folders is read-only until this run takes it: "
                "branch(repos=[<its path>]).")

    def _priced(self, route: dict[str, Any], head: str = ": ") -> str:
        """What a route's model costs, for whoever may choose it; '' when no list says."""
        try:
            key = next((k for k in self.keys.list(self.uid) if k.ref == route["key"]), None) if self.keys else None
            price = costs.price_of(key, route["model"], self.prices) if key else None
        except (KeyError_, OSError, sqlite3.Error):
            price = None
        return f"{head}{price['input'] * 1e6:g} USD in, {price['output'] * 1e6:g} out per million tokens" if price else ""

    def _route(self, aid: str) -> tuple[dict[str, Any], dict[str, Any], int]:
        n = self.g.node(aid)
        grant = self.team.grant(n["attrs"]["run"])
        i = int(n["attrs"].get("route", 0))
        return n, grant, i

    async def _live(self, aid: str) -> None:
        with self.lock:
            n = self.g.node(aid)
            flow = None if n["attrs"].get("parent") else self.g.node(n["attrs"]["run"])["attrs"].get("flow")
        if flow:
            return await self._conduct(aid, flow)
        with self.lock:
            n, grant, i = self._route(aid)
            a = n["attrs"]
            route = grant["routes"][i]
            run_root = run_dir(self.ws, a["run"])
        provider, label = route["key"].split("/", 1)
        try:
            key = await asyncio.to_thread(self._open_key, provider, label)
        except KeyError_ as e:
            key = Key(provider, label, "", "", "")
            ctx = Ctx(aid, a["run"], a["role"], int(a.get("segment", 0)), i, P.Adapter(), key,
                      Transcript(run_root / a["transcript"]))
            await self._next_route(ctx, f"key {route['key']}: {e}")
        else:
            ctx = Ctx(aid, a["run"], a["role"], int(a.get("segment", 0)), i, self.adapter_for(key), key,
                      Transcript(run_root / a["transcript"]))
            await self._relist(ctx)
            await self._load(ctx)
        ctx.alone, ctx.branches = bool(a.get("alone")), self._branches(grant["policy"])
        ctx.chat = a.get("chat") or None
        ctx.thinking = a.get("thinking") or ""
        with self.lock:
            ctx.safety, ctx.sampling = self._safety(n), self._nearest(n, "sampling") or {}
        with self.lock:
            ctx.handbook = ctx.handbook or self.g.node(aid)["attrs"].get("hb_session", "")
        nudges = 0
        while not self.leaving:  # between two steps: all of the last one is written down
            await asyncio.sleep(0)  # one step at a time per agent: no agent holds the loop
            with self.lock:
                if not self.team.lease(aid, self.rid, LEASE):
                    return  # another runner holds it now
                n, grant, _ = self._route(aid)
                if n["state"] != "open":
                    return
                warn = self._budget(n, grant, ctx.said, bool(ctx.chat))
                if warn is None:
                    return  # out of budget: ended with what it has, else cancelled
                if ctx.chat and self._chat_over(ctx, n):
                    return  # its reply stands: the turn is over (taken over by the next, or its share after it spent)
                # the last turn is for handing in: an agent that ran out of turns ends with what it has, not with nothing
                ctx.closing = int(n["attrs"].get("steps", 0)) >= int(grant["max_steps"]) - 1
                self.team.update_agent(aid, status="running")
                model = grant["routes"][ctx.route]["model"]
                info = ctx.key.model_info.get(model) or {}
                opts = P.Options(effort=effort_of(grant, n, ctx.route) or None, takes=info.get("effort"),
                                 trim=n["attrs"]["context"] == "trim",
                                 agent={"id": aid, "role": ctx.role, "goal": n["content"], "run": ctx.run,
                                        "parent": n["attrs"].get("parent"), "variant": n["attrs"].get("variant"),
                                        "model": n["attrs"].get("model")}, safety=ctx.safety,
                                 temperature=ctx.sampling.get("temperature"), top_p=ctx.sampling.get("top_p"),
                                 **({"max_output": ctx.sampling["max_output"]} if "max_output" in ctx.sampling else {}))
                if ctx.chat:  # a chat's: what it writes is shown as it comes, and what it is doing
                    self.team.update_agent(aid, live="", doing="")
            writer = _LiveWriter(self, aid, ctx.chat["every"], ctx.thinking) if ctx.chat else None
            if writer is not None:
                opts.live, opts.think, opts.thought = writer, ctx.chat["thinking"], writer.thought
            ctx.adapter.refused.setdefault(model, set()).update(info.get("refused") or [])
            ctx.adapter.left_out.setdefault(model, set()).update(info.get("refuses") or [])
            step = await self._call(ctx, model, opts)
            if step.text:
                ctx.said = step.text
            if writer is not None:
                writer.flush()
                ctx.thinking = _joined(ctx.thinking, step.thinking)
                with self.lock:  # the step's whole thinking, as its provider answered it at the end
                    self.team.update_agent(aid, **({"doing": ", ".join(c.name for c in step.calls)} if step.calls else {}),
                                           **({"thinking": ctx.thinking} if ctx.thinking else {}))
            model = grant["routes"][ctx.route]["model"] if ctx.route < len(grant["routes"]) else model
            await self._learn(ctx, model)
            ctx.transcript.append(ctx.seg, "turn", step.native, step.calls)
            ctx.history += step.native
            with self.lock:
                self.team.add_usage(aid, {**step.usage, **self._cost(ctx, model, step.usage)})
                if opts.effort and self.g.node(aid)["attrs"].get("effort") != (step.effort or ""):
                    self.team.update_agent(aid, effort=step.effort or "")  # what was sent: "" none
            if step.pictures:
                self._drawn(ctx, step.pictures)
            if not step.calls and step.no_tools:  # a model that takes no tools (an image model): its text is its answer
                with self.lock:
                    if ctx.chat:
                        self.team.update_agent(aid, reply=step.text, live=step.text)
                if self._auto_finish(ctx, step, "done"):
                    return
            if not step.calls:
                nudges += 1
                if step.refusal or nudges > NUDGES or ctx.closing:  # its last turn: what it wrote is what it hands in
                    if self._auto_finish(ctx, step, "partial" if ctx.closing else "done"):
                        return
                msg = ("You answered without a tool call; nobody reads that. To end, call finish(outcome, text, "
                       "refs); otherwise go on with the tools.")
                self._say(ctx, msg)
                continue
            nudges = 0
            if ctx.chat:
                with self.lock:
                    if self._chat_over(ctx, self.g.node(aid), taken_only=True):
                        return  # the conversation went on while this step was asked: its calls are not run
            results = []
            for call in step.calls:
                if ctx.finished:
                    results.append((call, "not run: you finished in an earlier call of this turn", True))
                    continue
                text, err = await self._dispatch(ctx, call)
                results.append((call, text, err))
            if ctx.finished:
                ctx.transcript.append(ctx.seg, "results", self._results(ctx, results, None))
                return
            with self.lock:
                extra = self._mail(ctx) + (warn and [warn] or [])
                a = self.g.node(aid)["attrs"]
                if ctx.chat and not a.get("reply") and int(a.get("steps", 0)) >= CHAT_REPLY_BY:
                    extra.append(CHAT_NO_REPLY.format(turns=int(a.get("steps", 0))))
                if self.g.node(aid)["attrs"]["context"] == "digest":
                    ctx.since_segment += 1
                    if ctx.since_segment >= DIGEST_EVERY and ctx.new_segment is None:
                        extra.append("Checkpoint now: call checkpoint(digest) with your goal, what is done, what "
                                     "is open, the decisions made and the note ids that matter.")
            entries = self._results(ctx, results, "\n\n".join(extra) or None)
            ctx.transcript.append(ctx.seg, "results", entries)
            ctx.history += entries
            with self.lock:
                level = self.g.node(aid)["attrs"]["context"]
            if ctx.new_segment is not None:
                self._segment(ctx, f"You checkpointed; your digest is above. Continue from it.")
            elif level == "minimal":
                self._segment(ctx, "Your last step:\n" + _render_step(step, results))

    async def _load(self, ctx: Ctx) -> None:
        """The current segment's history, with interrupted tool calls answered (a `wait` does nothing but wait: it goes on);
        or a fresh brief."""
        lines = ctx.transcript.lines(ctx.seg)
        if not lines:
            with self.lock:
                routes = self.team.grant(ctx.run)["routes"]
                model = routes[ctx.route]["model"] if ctx.route < len(routes) else ""
                if "tools" in ((ctx.key.model_info.get(model) or {}).get("refuses") or []):
                    self.team.update_agent(ctx.aid, toolless=True)  # its brief and its session follow (_chat_brief)
                shown = self._open_handbook(ctx)
                brief = self._brief(ctx.aid, shown)
                given = self.g.node(ctx.aid)["attrs"].get("pictures") or []
            pictures, missing = [], []
            for path in given:  # the files its block shows it (flows: pictures), with its brief
                try:
                    pictures.append(self._picture(ctx, path))
                except (ValueError, OSError, KernelError, HandbookError) as e:
                    missing.append(f"{path}: {e}")
            if missing:
                brief += "\n\nPictures that could not be shown:\n" + "\n".join(missing)
            self._say(ctx, brief, pictures)
            return
        for x in lines:
            ctx.history += x["entries"]
        last = lines[-1]
        if last["kind"] == "turn" and last.get("calls"):
            calls = [P.ToolCall(c["id"], c["name"], c["args"]) for c in last["calls"]]
            entries = ctx.adapter.results([(c, *(await self._dispatch(ctx, c))) if c.name == "wait" else
                                           (c, "interrupted: the runner restarted before this call finished; it "
                                               "was not re-run. Check its effects before repeating it.", True)
                                           for c in calls])
            ctx.transcript.append(ctx.seg, "results", entries)
            ctx.history += entries

    @staticmethod
    def _results(ctx: Ctx, results: list[tuple[P.ToolCall, str, bool]], extra: str | None) -> list[Any]:
        """The answers to a step's calls, with the pictures they gave (and those given up: the next step starts clean)."""
        shown, ctx.pictures = ctx.pictures, {}
        return ctx.adapter.results(results, extra, shown) if shown else ctx.adapter.results(results, extra)

    def _say(self, ctx: Ctx, text: str, pictures: list[P.Picture] | tuple[P.Picture, ...] = ()) -> None:
        entries = ctx.adapter.user(text, pictures) if pictures else ctx.adapter.user(text)
        ctx.transcript.append(ctx.seg, "user", entries)
        ctx.history += entries

    def _segment(self, ctx: Ctx, note: str) -> None:
        ctx.seg += 1
        ctx.history = []
        ctx.new_segment = None
        ctx.since_segment = 0
        with self.lock:
            self.team.update_agent(ctx.aid, segment=ctx.seg)
            brief = self._brief(ctx.aid, note)
        self._say(ctx, brief)

    async def _relist(self, ctx: Ctx) -> None:
        """Ask the provider for its model list again when the one kept with the key is old (keys.RELIST): what a
        model takes and costs changes, and only this process can open the key to ask. A provider that does not
        answer is asked again after as long; the list kept stands."""
        key, who = ctx.key, (ctx.key.provider, ctx.key.label)
        if self.keys is None or self.http is None or time.time() - max(key.listed, self.relisted.get(who, 0)) < RELIST:
            return
        self.relisted[who] = time.time()
        try:
            async with asyncio.timeout(RELIST_WAIT):
                catalog = await ctx.adapter.catalog(self.http, key.secret)
            if catalog:
                key.model_info = await asyncio.to_thread(self.keys.relist, self.uid, key.provider, key.label, catalog)
        except (P.ProviderError, HttpError, KeyError_, NotImplementedError, OSError, TimeoutError, ValueError) as e:
            log.warning("crew %s: the model list of %s/%s: %s", self.uid, *who, e)

    async def _learn(self, ctx: Ctx, model: str) -> None:
        """Keep with the key what `model` refused in this call — effort levels, fields of a request — for the agents
        after it (agent-providers U14: a run that learns it afresh pays a refused call every time)."""
        info = ctx.key.model_info.setdefault(model, {})
        new = sorted(set(ctx.adapter.refused.get(model, ())) - set(info.get("refused") or []))
        out = sorted(set(ctx.adapter.left_out.get(model, ())) - set(info.get("refuses") or []))
        if not new and not out:
            return
        if new:
            info["refused"] = sorted(set(info.get("refused") or []) | set(new))
        if out:
            info["refuses"] = sorted(set(info.get("refuses") or []) | set(out))
        if self.keys is not None:
            try:
                await asyncio.to_thread(self.keys.learn, self.uid, ctx.key.provider, ctx.key.label, model, new, out)
            except (KeyError_, OSError) as e:
                log.warning("crew %s: keeping what %s refused: %s", self.uid, model, e)

    def _cost(self, ctx: Ctx, model: str, usage: dict[str, int]) -> dict[str, int]:
        """What one call cost, in micro-USD, for the run's usage; a model with no price counts the call as
        unpriced."""
        price = costs.price_of(ctx.key, model, self.prices)
        if price is None:
            return {"unpriced": 1}
        return {"usd_micro": round(costs.cost(price, ctx.adapter.billable(usage)) * 1e6)}

    def _budget(self, n: dict[str, Any], grant: dict[str, Any], said: str = "", chat: bool = False) -> str | None:
        """None if the agent is out of budget (it is ended here); else a warning to pass on, or ''. One at its turn limit
        that did not finish in its last turn hands in what it last wrote ('partial'; a chat's block that replied, its
        reply, 'done'), and is cancelled only where that is refused (agent-providers U15 T18)."""
        a = n["attrs"]
        steps, max_steps = int(a.get("steps", 0)), int(grant["max_steps"])
        if steps >= max_steps:
            why = f"its {max_steps} model turns are used up"
            reply = a.get("reply") if chat else None
            self.team.update_agent(n["id"], exhausted=why)  # a flow stops at it (_conduct_step): no block after it spends more
            try:
                self.team.finish(n["id"], "done" if reply else "partial",
                                 reply or "\n\n".join(filter(None, [said.strip(), f"({why} before it finished.)"])),
                                 actor="kernel")
            except ScopeRefused:
                self.team.cancel_agent(n["id"], why, actor=K)
            return None
        used = self.team.run_usage(a["run"])
        tokens, max_tokens = used.get("input", 0) + used.get("output", 0), int(grant["max_tokens"])
        if max_tokens and tokens >= max_tokens:
            self.team.update_agent(n["id"], error="token budget used up")
            self.g.update_node(a["run"], actor=K, attrs={"cancel": f"the run's {max_tokens} tokens are used up",
                                                         "cancel_by": "kernel"})
            return None
        spent, max_cost = used.get("usd_micro", 0) / 1e6, float(grant.get("max_cost") or 0)
        if max_cost and spent >= max_cost:
            self.team.update_agent(n["id"], error="cost budget used up")
            self.g.update_node(a["run"], actor=K, attrs={"cancel": f"the run's {max_cost:g} USD are used up",
                                                         "cancel_by": "kernel"})
            return None
        if steps == max_steps - 2:  # the turn after this one is the last (Ctx.closing)
            return (f"Your next turn is your last ({steps + 2}/{max_steps}): it offers finish alone. Hand in what you have "
                    "then: outcome 'partial' where the work is not done, and in its text what is done and what is left.")
        if steps >= max_steps - 3 or (max_tokens and tokens >= 0.9 * max_tokens) or (max_cost and spent >= 0.9 * max_cost):
            return (f"Budget nearly used up ({steps}/{max_steps} turns" + (f", {tokens}/{max_tokens} tokens" if max_tokens
                    else "") + (f", {spent:.2f}/{max_cost:g} USD" if max_cost else "")
                    + "): wrap up now and finish with what you have.")
        return ""

    def _safety(self, n: dict[str, Any]) -> dict[str, str] | None:
        """What the block an agent is, or works under, asks of Gemini's safety filters (flows: safety): the nearest up
        its line that says it, so a block's helpers are asked as it is. Under the lock."""
        return self._nearest(n, "safety")

    def _nearest(self, n: dict[str, Any], key: str) -> dict[str, Any] | None:
        """The nearest up an agent's line (itself, its parent, …) that has the attribute `key`: what its block set, which
        the block's helpers take too. Under the lock."""
        seen: set[str] = set()
        while n is not None and n["id"] not in seen:
            seen.add(n["id"])
            if n["attrs"].get(key):
                return dict(n["attrs"][key])
            up = n["attrs"].get("parent")
            n = self.g.node(up) if up else None
        return None

    def _auto_finish(self, ctx: Ctx, step: P.Step, outcome: str = "done") -> bool:
        """An agent that keeps answering in plain text (or a refusal, or in its last turn) ends with that text as its exit
        (a chat's: its reply, where the text is empty; a flow step's choice: the one next step its text names, if exactly
        one). `outcome`: what it ends as, unless it refused."""
        outcome = "failed" if step.refusal else outcome
        with self.lock:
            choices = self.g.node(ctx.aid)["attrs"].get("choices") or []
            named = [c["label"] for c in choices if c["label"].lower() in (step.text or "").lower()]
            if len(choices) > 1 and len(named) == 1:
                self.team.update_agent(ctx.aid, next=named[0])
            try:
                self.team.finish(ctx.aid, outcome, step.text or self.g.node(ctx.aid)["attrs"].get("reply") or "(no answer)",
                                 actor="model")
                return True
            except ScopeRefused as e:
                if step.refusal:
                    self.team.cancel_agent(ctx.aid, f"the model declined: {step.text[:300]}", actor=K)
                    return True
                self._say(ctx, f"finish refused: {e}")
                return False

    # ── model calls, with backoff and routing ───────────────────────────

    def _sem(self, ref: str) -> asyncio.Semaphore:
        s = self.sems.get(ref)
        if s is None:
            s = self.sems[ref] = asyncio.Semaphore(CONCURRENT_CALLS)
        return s

    async def _call(self, ctx: Ctx, model: str, opts: P.Options) -> P.Step:
        system = system_prompt(ctx.role, ctx.alone)
        tools = [x for x in TOOLS if not (ctx.alone and x.name in ALONE) and (ctx.branches or x.name != "branch")
                 and (ctx.chat or x.name != P.LIVE_TOOL)]
        if ctx.closing:  # its last turn: it hands in what it has (_budget said so the turn before)
            tools = [x for x in tools if x.name in ("finish", P.LIVE_TOOL)]
        elif ctx.handbook:
            tools += [spec for _, _, spec in handbook_tools().values()]
        assert self.http is not None
        while True:
            err = ""
            for attempt in range(5):
                try:
                    if ctx.key.provider == "custom":
                        await P.check_endpoint(ctx.adapter.base)
                    async with self._sem(f"{ctx.key.provider}/{ctx.key.label}"):
                        return await ctx.adapter.step(self.http, ctx.key.secret, model, system, tools, ctx.history, opts)
                except P.ProviderError as e:
                    err = scrub(str(e), [ctx.key.secret])
                    if e.auth:
                        await asyncio.to_thread(self._mark_key, ctx.key, "rejected")
                        break
                    if not e.retryable or attempt == 4:
                        break
                    await asyncio.sleep(min(60.0, e.retry_after or 2.0 * 2 ** attempt))
                except HttpError as e:
                    err = scrub(f"{type(e).__name__}: {e}", [ctx.key.secret])
                    if attempt == 4:
                        break
                    await asyncio.sleep(2.0 * 2 ** attempt)
            model = await self._next_route(ctx, err)

    def _mark_key(self, key: Key, status: str) -> None:
        if self.keys is not None:
            self.keys.mark(self.uid, key.provider, key.label, status)

    async def _next_route(self, ctx: Ctx, why: str) -> str:
        """Move the agent to its next route; returns the model. No route left: AgentFailed."""
        with self.lock:
            n, grant, i = self._route(ctx.aid)
            order = list(n["attrs"].get("routes") or [i])
            later = order[order.index(i) + 1:] if i in order else []
        for j in later:
            route = grant["routes"][j]
            provider, label = route["key"].split("/", 1)
            try:
                key = await asyncio.to_thread(self._open_key, provider, label)
            except KeyError_ as e:
                why = f"{why}; key {route['key']}: {e}"
                continue
            old = ctx.adapter
            ctx.key, ctx.adapter, ctx.route = key, self.adapter_for(key), j
            await self._relist(ctx)
            with self.lock:
                self.team.update_agent(ctx.aid, route=j, provider=provider, key=label, model=route["model"],
                                       last_switch=why[:500])
                self.g.log(K, f"agent moved to route {j} ({route['key']} {route['model']}): {why[:300]}", ctx.aid)
            if not ctx.history or old.name != ctx.adapter.name:
                self._segment(ctx, f"(You continue on {route['model']}: the previous model failed. Your notes "
                                   "above are what you have; re-check files in the workspace if needed.)")
            return route["model"]
        raise AgentFailed(f"no route left for this {ctx.role}: {why}")

    # ── tools ────────────────────────────────────────────────────────────

    async def _dispatch(self, ctx: Ctx, call: P.ToolCall) -> tuple[str, bool]:
        if call.error:
            return call.error, True
        if ctx.handbook and call.name in HB_TOOLS:
            return self._handbook_call(ctx, call)
        fn = getattr(self, f"_t_{call.name}", None)
        if fn is None:
            return f"no tool {call.name!r}", True
        try:
            out = fn(ctx, call, **call.args)
            if asyncio.iscoroutine(out):
                out = await out
            return _cut(str(out)), False
        except TypeError as e:
            return f"bad arguments for {call.name}: {e}", True
        except (KernelError, HandbookError, ValueError, OSError) as e:
            return _cut(str(e)), True

    # ── a RefHandbook session ────────────────────────────────────────────

    def _open_handbook(self, ctx: Ctx) -> str:
        """A block that works in a RefHandbook session (flows: handbook) has it opened now, as start opens one for a
        conversation: going on from the run's last session, else the one the block names, with the user's words for its
        intake, and no review seats. What start showed, for the first brief; "" for any other agent."""
        from .. import work_api

        a = self.g.node(ctx.aid)["attrs"]
        given = a.get("handbook")
        if given is None or a.get("hb_session"):
            return ""
        if a.get("toolless"):
            return ""  # a model that takes no tools cannot work a session: it is not opened (its words stay the chat's)
        before = self.g.node(ctx.run)["attrs"].get("session") or given.get("session", "")
        try:
            with graphs.within(self.ws.hb):
                # a chat's block goes on from its conversation's session even while the turn before still holds it
                # (that one is over once this opens: local-inference T109)
                sid, shown = work_api.opened(before, given.get("said", ""), seats=False, resume=not a.get("chat"))
        except (KernelError, HandbookError) as e:
            return f"RefHandbook: no session could be opened for you ({e}); work without it."
        self.team.update_agent(ctx.aid, hb_session=sid)
        self.g.update_node(ctx.run, actor=K, attrs={"session": sid})
        ctx.handbook = sid
        return "What start showed:\n" + _cut(shown, HB_START)

    def _handbook_call(self, ctx: Ctx, call: P.ToolCall) -> tuple[str, bool]:
        """One of the handbook's tools, run as the server runs it for a conversation: on this store, in the agent's session."""
        fn, meta, _ = handbook_tools()[call.name]
        args = dict(call.args or {})
        if "session" in meta.arg_model.model_fields and not str(args.get("session") or "").strip():
            args["session"] = ctx.handbook
        try:
            given = meta.arg_model.model_validate(args).model_dump_one_level()
        except ValidationError as e:
            return f"bad arguments for {call.name}: {e}", True
        try:
            with self.lock, graphs.within(self.ws.hb):
                if call.name not in HB_READS and (why := graphs.blocked()):
                    raise HandbookError(why)
                return _cut(str(fn(**given))), False
        except (KernelError, HandbookError, ValueError) as e:
            return _cut(str(e)), True

    def _chat_over(self, ctx: Ctx, n: dict[str, Any], taken_only: bool = False) -> bool:
        """A chat's block whose turn is over, finished here with its reply: its conversation went on in a later turn (the
        session it worked in is over: that turn's block took it over), or it replied CHAT_AFTER_REPLY turns ago and has
        spent its share of the handbook's work (local-inference U68). Under the lock."""
        from .. import work_api

        a = n["attrs"]
        taken = False
        if ctx.handbook and not a.get("hb_ended"):
            try:
                with graphs.within(self.ws.hb):
                    taken = work_api.over(ctx.handbook)
            except (KernelError, HandbookError):
                taken = False
        spent = not taken_only and "replied_at" in a and int(a.get("steps", 0)) - int(a["replied_at"]) >= CHAT_AFTER_REPLY
        if not (taken or spent):
            return False
        if taken:
            self.team.update_agent(ctx.aid, hb_ended="went on in the conversation's next turn")
        reply = a.get("reply")
        try:
            ended = bool(reply) and bool(self.team.finish(ctx.aid, "done", reply, actor="kernel"))
        except ScopeRefused:  # helpers still open under it
            ended = False
        if not ended:  # nothing to hand in, or refused
            self.team.cancel_agent(ctx.aid, "its turn is over: " + ("the conversation went on before it answered" if not reply
                                   else "the conversation went on" if taken else "its share of the handbook's work is spent"),
                                   actor=K)
        ctx.finished = True
        return True

    def _stop_jobs(self, run: str) -> None:
        """The run's sandbox commands still queued or running, stopped: a run cancelled or failed leaves none going on to its
        bound (agent-providers U15 T20). Under the lock."""
        for (jid,) in self.ws.g.db.execute(
                "SELECT id FROM k_nodes WHERE type = 'job' AND state IN ('queued', 'running')"
                " AND json_extract(attrs, '$.asker') = ?", (run,)).fetchall():
            try:
                self.ws.cancel(jid, actor=K)
            except (KernelError, HandbookError) as e:
                log.warning("run %s: job %s not stopped: %s", run, jid, e)

    def _end_handbook(self, aid: str, sid: str) -> None:
        """The agent has ended: so has the session it worked in (what it pushed and did not do goes to the shared lane)."""
        from .. import work_api

        try:
            with graphs.within(self.ws.hb):
                said = work_api.end(sid)
        except (KernelError, HandbookError) as e:
            said = f"not ended: {e}"
        try:
            self.team.update_agent(aid, hb_ended=said[:2000])
        except (KernelError, HandbookError):
            log.warning("crew %s: %s ended its session %s: %s", self.uid, aid, sid, said[:200])

    def _path(self, ctx: Ctx, path: str) -> str:
        """A path of the workspace for read, write and ls: /work/…, or one relative to the run's directory. Any other
        absolute path is refused with where it is to be reached: a folder of the user's that the run's policy mounts is
        in its shell, and no other is in the sandbox (agents/fs.py). Called with the lock held."""
        path = (path or ".").strip()
        if path == "/work" or path.startswith("/work/"):
            return path
        if not path.startswith("/"):
            return f"runs/{ctx.run.split(':', 1)[1]}/{path}"
        policy = self.team.grant(ctx.run)["policy"]
        mounts = _mounts(self.ws, policy)
        if any(path == m["target"] or path.startswith(m["target"].rstrip("/") + "/") for m in mounts):
            raise TeamError(f"{path}: read, write and ls reach /work alone; the user's folders that policy {policy} mounts "
                            f"({_places(mounts)}) are in your shell: sh, e.g. cat, ls, cp into /work/…")
        raise TeamError(f"{path}: not in your sandbox. read, write and ls reach /work; policy {policy} mounts "
                        + (f"{_places(mounts)}, in your shell (sh)" if mounts else
                           "no folder of the user's (the run's policy is chosen when it starts)"))

    async def _t_sh(self, ctx: Ctx, call: P.ToolCall, cmd: str = "", timeout: float | None = None,
                    wait: float | None = None, job: str = "") -> str:
        """A command in the sandbox, waited on for `wait` seconds at most (SH_WAIT_MAX): an agent's default is SH_WAIT, a
        chat's answer's SH_WAIT_CHAT (local-inference T104, agent-providers T19: a turn held ten hours by one build, nothing
        moving on its page). One that goes on is handed back as its job, which sh(job=…) waits on again; it is the run's,
        ends by its own bound, and is stopped with the run if the run is cancelled or fails (_stop_jobs)."""
        d = f"/work/runs/{ctx.run.split(':', 1)[1]}"
        with self.lock:
            if job:
                jid = job if job.startswith("job:") else f"job:{job}"
                try:
                    j = self.ws.job(jid)
                except (KernelError, HandbookError) as e:
                    raise TeamError(f"no job {job}: {e}") from e
                if j["attrs"].get("asker") != ctx.run:
                    raise TeamError(f"{jid} is not a job of this run")
            elif not str(cmd).strip():
                raise TeamError("sh: a cmd to run, or the job of one that goes on")
            else:
                policy = self.team.grant(ctx.run)["policy"]
                pol = self.ws.policy(policy)["attrs"]
                if pol["commands"] != ["*"] and "sh" not in pol["commands"]:
                    raise TeamError(f"policy {policy} does not offer sh")
                if not self.ws.taken(d):
                    self.ws.mkdir(d)
                jid = self.ws.submit_command(cmd, actor="model", container=policy, cwd=d,
                                             timeout=timeout and max(1.0, float(timeout)),
                                             script=f"agent:{ctx.aid.rsplit(':', 1)[1]}", agent=ctx.aid, asker=ctx.run)
            t = float(self.ws.job(jid)["attrs"]["timeout"])
        end = time.time() + t + 120
        bound = (min(float(wait), SH_WAIT_MAX) if isinstance(wait, (int, float)) and wait >= 0
                 else SH_WAIT_CHAT if ctx.chat else SH_WAIT)
        handed = time.time() + bound
        with self.ws.bell(jid) as bell:
            if self.runner is not None:
                await asyncio.to_thread(self.runner.poll)
            while True:
                await bell.heard(JOB_POLL)
                with self.lock:
                    j = self.ws.job(jid)
                    if j["state"] not in ("queued", "running"):
                        break
                    if time.time() > end:
                        self.ws.cancel(jid, actor="kernel")
                        end += 30
                    elif time.time() > handed:
                        so_far = self.ws.output(j, "stdout")
                        return (f"still {j['state']}: {jid} goes on beside your work (its bound {t:g} s). sh(job=\"{jid}\") "
                                f"waits on it again and reads it.\n--- stdout so far ---\n{_cut(so_far, SHOW // 3)}")
                    self.team.lease(ctx.aid, self.rid, LEASE)
        from ..cap_api import _hints

        with self.lock:
            j = self.ws.job(jid)
            out, err = self.ws.output(j, "stdout"), self.ws.output(j, "stderr")
            hints = _hints(self.ws, j)
        if "Read-only file system" in out + err:
            hints = [*hints, *filter(None, (self._untaken(ctx.run, f"{cmd}\n{out}\n{err}"), self._shut(ctx.run)))]
        a = j["attrs"]
        head = f"{j['state']}" + (f", exit {a['exit']}" if "exit" in a else "") + (f": {a['error']}" if a.get("error") else "")
        return (f"{head}\n--- stdout ---\n{_cut(out, SHOW // 2)}" + (f"\n--- stderr ---\n{_cut(err, SHOW // 3)}" if err else "")
                + "".join("\n" + h for h in hints))

    async def _t_branch(self, ctx: Ctx, call: P.ToolCall, repos: list[str]) -> str:
        if not isinstance(repos, list) or not repos or not all(isinstance(x, str) and x.startswith("/") for x in repos):
            raise TeamError("repos: the paths of the repositories you will change, as the sandbox shows them")
        if self.runner is None or not ctx.branches:
            raise TeamError("there is no folder of the user's that this run may write by branches")
        with self.lock:
            policy = self.team.grant(ctx.run)["policy"]
        taking = asyncio.create_task(asyncio.to_thread(self.runner.branch, ctx.run, policy, repos))
        while not (await asyncio.wait({taking}, timeout=LEASE / 4))[0]:  # a big repository from a cold disk takes a while
            with self.lock:
                self.team.lease(ctx.aid, self.rid, LEASE)
        return "\n".join(taking.result())

    def _drawn(self, ctx: Ctx, pictures: list[P.Picture]) -> list[str]:
        """Keep the pictures a model made in its answer as files of the run (/work/runs/<id>/drawn/), and say them on
        the agent (`drawn`): a chat shows them under its reply (local-inference U63). Their paths."""
        d = f"/work/runs/{ctx.run.split(':', 1)[1]}/drawn"
        ends = {v: k for k, v in P.PICTURE_TYPES.items()}
        paths = []
        with self.lock:
            if not self.ws.taken(d):
                self.ws.mkdir(d)
            had = list(self.g.node(ctx.aid)["attrs"].get("drawn") or [])
            for p in pictures:
                try:
                    data = base64.b64decode(p.data, validate=False)
                except (ValueError, TypeError):
                    continue
                path = f"{d}/{ctx.aid.rsplit(':', 1)[1]}-{len(had) + len(paths) + 1}.{ends.get(p.mime, 'png')}"
                with self.ws.open_put(self._path(ctx, path)) as f:
                    f.write(data)
                paths.append(path)
            if paths:
                self.team.update_agent(ctx.aid, drawn=[*had, *paths])
        return paths

    def _picture(self, ctx: Ctx, path: str) -> P.Picture:
        """The picture at `path` of the workspace, as a model is shown it; ValueError where it cannot be."""
        mime = P.PICTURE_TYPES.get(path.rsplit(".", 1)[-1].lower()) if "." in path else None
        if mime is None:
            raise ValueError(f"{path}: not a picture a model takes (png, jpg, gif, webp)")
        with self.lock:
            f, size = self.ws.open_file(self._path(ctx, path))
            with f:
                if size > P.PICTURE_BYTES:
                    raise ValueError(f"{path}: {size} bytes, more than a picture may be ({P.PICTURE_BYTES})")
                data = f.read(P.PICTURE_BYTES + 1)
        return P.Picture(mime, base64.b64encode(data).decode("ascii"), path)

    def _t_read(self, ctx: Ctx, call: P.ToolCall, path: str, offset: int = 0, limit: int = 0) -> str:
        if "." in path and path.rsplit(".", 1)[-1].lower() in P.PICTURE_TYPES:  # seen, not read as text
            got = self._picture(ctx, path)
            ctx.pictures.setdefault(call.id, []).append(got)
            return f"{path}: a picture ({got.mime}), shown with this result"
        with self.lock:
            text = self.ws.read(self._path(ctx, path))
        lines = text.splitlines()
        if offset or limit:
            lines = lines[max(0, offset):(offset + limit) if limit else None]
        return "\n".join(lines)

    def _t_write(self, ctx: Ctx, call: P.ToolCall, path: str, text: str) -> str:
        with self.lock:
            n = self.ws.write(self._path(ctx, path), text)
        return f"wrote {n} bytes to {path}"

    def _t_ls(self, ctx: Ctx, call: P.ToolCall, path: str = ".") -> str:
        with self.lock:
            rows = self.ws.ls(self._path(ctx, path))
        return "\n".join(f"{k:4} {size:>10}  {name}" for name, k, size in rows) or "(empty)"

    def _t_note(self, ctx: Ctx, call: P.ToolCall, text: str, kind: str = "finding", title: str = "",
                refs: list[str] | None = None, pin: bool = False, post: bool = False) -> str:
        with self.lock:
            return self.team.note(ctx.run, ctx.aid, text, kind=kind, refs=refs, pin=pin, post=post, title=title)

    def _t_recall(self, ctx: Ctx, call: P.ToolCall, query: str, limit: int = 8) -> str:
        with self.lock:
            found = self.team.recall(ctx.run, query, agent=ctx.aid, limit=max(1, min(int(limit), 30)))
        return "\n".join(render_note(n, full=False) for n in found) or "no notes match"

    def _t_open(self, ctx: Ctx, call: P.ToolCall, id: str) -> str:
        with self.lock:
            n = self.g.node(id)
            if self.team._run_of(id) != ctx.run:
                raise TeamError(f"{id} belongs to another run")
            if n["type"] == "note":
                return render_note(n)
            if n["type"] == "packet":
                carried = self.team.carried(id)
                return (f"[{id}] from {n['attrs'].get('from')} ({n['attrs'].get('kind')}): {n['content']}"
                        + "".join("\n  carries " + render_note(c, full=False) for c in carried))
            if n["type"] == "artifact":
                return f"[{id}] file {n['attrs'].get('path')} ({n['attrs'].get('size')} bytes)"
        raise TeamError(f"{id} is a {n['type']}, not a note, message or artifact")

    def _t_verify(self, ctx: Ctx, call: P.ToolCall, id: str, verdict: str, evidence: str) -> str:
        with self.lock:
            if self.team._run_of(id) != ctx.run:
                raise TeamError(f"{id} belongs to another run")
            n = self.team.verify(id, ctx.aid, verdict, evidence)
        return f"{id} is {n['state']}"

    def _t_send(self, ctx: Ctx, call: P.ToolCall, to: str, text: str, refs: list[str] | None = None) -> str:
        with self.lock:
            handoff = self.g.node(ctx.aid)["attrs"]["handoff"]
            return self.team.send(ctx.aid, to, text, refs, handoff=handoff)

    def _t_spawn(self, ctx: Ctx, call: P.ToolCall, mode: str, role: str = "worker", goal: str = "",
                 give: list[str] | None = None, model: str | None = None, parts: list[dict[str, Any]] | None = None,
                 n: int = 1, variants: list[str] | None = None) -> str:
        with self.lock:
            me = self.g.node(ctx.aid)
            if me["attrs"].get("alone"):
                raise TeamError("this step works alone (the user did not make it a team): do it yourself")
            if mode == "fresh":
                if not goal.strip():
                    raise TeamError("a spawn needs a goal")
                specs = [{"role": role, "goal": goal, "give": give or [], "model": model, "mode": "fresh"}]
            elif mode == "split":
                if not parts:
                    raise TeamError("split needs parts: [{goal, give, role?, model?}]")
                specs = [{"role": p.get("role") or role, "goal": p["goal"], "give": p.get("give") or [],
                          "model": p.get("model") or model, "mode": "split"} for p in parts]
            elif mode == "clone":
                k = max(1, min(int(n or len(variants or []) or 1), MAX_CLONES))
                vs = (variants or []) + [""] * k
                specs = [{"role": ctx.role, "goal": me["content"], "give": [], "model": me["attrs"]["model"],
                          "key": f"{me['attrs']['provider']}/{me['attrs']['key']}",  # a copy of you: where you are
                          "mode": "clone", "variant": vs[i]} for i in range(k)]
            else:
                raise TeamError("mode: fresh, split or clone")
            if mode != "clone":
                for spec in specs:  # said now, not when a queued one would start
                    self.team.helper_on(me, spec["model"])
            out = []
            for spec in specs:
                if self.team.free_slot(ctx.run) is None:
                    out.append(f"{self.team.queue_spawn(ctx.run, ctx.aid, spec)} (queued: starts when a slot frees)")
                    continue
                try:
                    child = self.team.open_agent(ctx.run, parent=ctx.aid, actor="model", **spec)
                except ScopeRefused as e:
                    out.append(f"refused: {e}")
                    continue
                if mode == "clone":
                    self._clone_transcript(ctx, call, child, spec["variant"])
                out.append(child)
        return "\n".join(out)

    def _clone_transcript(self, ctx: Ctx, call: P.ToolCall, child: str, variant: str) -> None:
        """A clone on the same wire format continues from its parent's segment: the parent's spawn call
        is answered, in the clone's copy, with who the clone is."""
        c = self.g.node(child)
        grant = self.team.grant(ctx.run)
        route = grant["routes"][int(c["attrs"]["route"])]
        if route["key"] != f"{ctx.key.provider}/{ctx.key.label}":
            return  # another key or format: the clone starts from its brief
        dst = Transcript(run_dir(self.ws, ctx.run) / c["attrs"]["transcript"])
        for x in ctx.transcript.lines(ctx.seg):
            dst.append(0, x["kind"], x["entries"], None)
        last = ctx.transcript.lines(ctx.seg)[-1]
        answers = [(P.ToolCall(x["id"], x["name"], x["args"]),
                    f"You are the clone {child}, not the agent that spawned you. Continue the task on your own"
                    + (f" with this variant: {variant}" if variant else "") + "; finish when done." if x["id"] == call.id
                    else "not run in the clone", x["id"] != call.id) for x in last.get("calls") or []]
        dst.append(0, "results", ctx.adapter.results(answers))

    async def _t_wait(self, ctx: Ctx, call: P.ToolCall, ids: list[str] | None = None, mode: str = "all",
                      timeout: float | None = None) -> str:
        end = time.time() + max(1.0, min(float(timeout or WAIT_MAX), WAIT_MAX))
        with self.lock:
            if ids is None or not ids:
                ids = [c["id"] for c in self.team.children(ctx.aid) if c["state"] == "open"]
                ids += [q["id"] for q in self.team.queued(ctx.run) if q["attrs"]["parent"] == ctx.aid]
            for i in ids:
                n = self.g.node(i)
                if n["type"] == "agent" and n["attrs"].get("parent") != ctx.aid:
                    raise TeamError(f"{i} is not a child of yours")
            if not ids:
                return "you have no unfinished children"
            self.team.update_agent(ctx.aid, status="waiting")
            self.waits[ctx.aid] = (list(ids), mode)
        try:
            while True:
                with self.lock:
                    done, pending, dropped = self._resolve(ids)
                    if self.g.node(ctx.aid)["state"] != "open":
                        raise TeamError("you were cancelled")
                    if (mode == "any" and (done or dropped)) or not pending or time.time() > end:
                        out = [self._exit_of(ctx.aid, a) for a in done] + [f"{q}: not started ({why})" for q, why in dropped]
                        if pending:
                            out.append("still running: " + ", ".join(pending))
                        self.team.update_agent(ctx.aid, status="running")
                        return "\n\n".join(out)
                    self.team.lease(ctx.aid, self.rid, LEASE)
                await asyncio.sleep(POLL)
        finally:
            self.waits.pop(ctx.aid, None)

    def _resolve(self, ids: list[str]) -> tuple[list[str], list[str], list[tuple[str, str]]]:
        done, pending, dropped = [], [], []
        for i in ids:
            n = self.g.node(i)
            if n["type"] == "spawn_request":
                if n["state"] == "dropped":
                    dropped.append((i, n["attrs"].get("why", "")))
                    continue
                if n["state"] == "queued":
                    pending.append(i)
                    continue
                i, n = n["attrs"]["agent"], self.g.node(n["attrs"]["agent"])
            (done if n["state"] == "closed" else pending).append(i)
        return done, pending, dropped

    def _exit_of(self, me: str, child: str) -> str:
        for e in self.g.edges(dst=me, type_="to"):
            p = self.g.node(e["src"])
            if p["attrs"].get("from") == child and p["attrs"].get("kind") == "exit":
                if p["state"] == "sent":
                    self.team.read(me, p["id"])
                notes = self.team.carried(p["id"])
                return (f"{child} finished ({p['attrs'].get('outcome')}): {p['content']}"
                        + "".join("\n  " + render_note(x, full=False) for x in notes))
        return f"{child} finished without an exit message"

    def _t_cancel(self, ctx: Ctx, call: P.ToolCall, id: str, why: str) -> str:
        with self.lock:
            from ..kernel import scopes

            if ctx.aid not in scopes.ancestors(self.g, id):
                raise TeamError(f"{id} is not one of your descendants")
            self.team.cancel_agent(id, why, actor="model")
        task = self.tasks.pop(id, None)
        if task is not None:
            task.cancel()
        return f"{id} cancelled"

    def _t_checkpoint(self, ctx: Ctx, call: P.ToolCall, digest: str) -> str:
        with self.lock:
            nid = self.team.note(ctx.run, ctx.aid, digest, kind="digest", pin=False)
            self.team.update_agent(ctx.aid, digest=digest)
        ctx.new_segment = digest
        return f"digest {nid} recorded; your context restarts from it"

    def _t_reply(self, ctx: Ctx, call: P.ToolCall, text: str) -> str:
        if not ctx.chat:
            raise TeamError("reply is a chat's block's (flows: reply)")
        with self.lock:
            a = self.g.node(ctx.aid)["attrs"]
            self.team.update_agent(ctx.aid, reply=text, live=text,
                                   **({} if "replied_at" in a else {"replied_at": int(a.get("steps", 0))}))
        return (f"shown to the user as the chat's answer; do what is left of the handbook's work (at most {CHAT_AFTER_REPLY} "
                "more turns), then finish")

    def _t_finish(self, ctx: Ctx, call: P.ToolCall, outcome: str, text: str, refs: list[str] | None = None,
                  next: str | None = None) -> str:  # noqa: A002 — the tool's word
        if outcome not in ("done", "partial", "failed"):
            raise TeamError("outcome: done, partial or failed")
        with self.lock:
            choices = self.g.node(ctx.aid)["attrs"].get("choices") or []
            label = next_label(choices, " ".join(str(next).split()).lower()) if choices and next else None
            if (next and choices and label is None) or (label is None and len(choices) > 1):
                raise TeamError("say which step comes next: finish(next=...) with one of "
                                + ", ".join(repr(c["label"]) for c in choices))
            if label:
                self.team.update_agent(ctx.aid, next=label)
            text = text or self.g.node(ctx.aid)["attrs"].get("reply") or ""  # a chat's answer, shown by reply
            try:
                self.team.finish(ctx.aid, outcome, text, refs)
            except ScopeRefused as e:
                raise TeamError(str(e)) from e
        ctx.finished = True
        return "finished"

    def _t_lookup(self, ctx: Ctx, call: P.ToolCall, situation: str) -> str:
        from .. import render

        with self.lock:
            return render.candidates(situation, self.ws.hb.lookup(situation, 5, "all"))

    def _t_open_entry(self, ctx: Ctx, call: P.ToolCall, id: str) -> str:
        from .. import render

        with self.lock:
            return render.card(self.ws.hb.get_entry(id), self.ws.hb.neighbors(id))

    def _mail(self, ctx: Ctx) -> list[str]:
        """Unread messages to the agent, rendered and marked read (children's exits included)."""
        out = []
        for p in self.team.inbox(ctx.aid):
            self.team.read(ctx.aid, p["id"])
            notes = self.team.carried(p["id"])
            kind = "result" if p["attrs"].get("kind") == "exit" else "message"
            out.append(f"New {kind} {p['id']} from {p['attrs'].get('from')}: {p['content']}"
                       + "".join("\n  " + render_note(x, full=False) for x in notes))
        return out


def _nth(k: int) -> str:
    return f"{k}{'th' if 10 <= k % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(k % 10, 'th')}"


def _render_step(step: P.Step, results: list[tuple[P.ToolCall, str, bool]]) -> str:
    out = [f"You said: {step.text}"] if step.text else []
    for c, text, err in results:
        out.append(f"{c.name}({json.dumps(c.args, ensure_ascii=False)[:500]}) → {'error: ' if err else ''}"
                   f"{_cut(text, 1500)}")
    return "\n".join(out)


class CrewService:
    """The crews of the runner process, on one asyncio loop in a thread of its own."""

    def __init__(self, keys: KeyStore | None, adapter_for: Callable[[Key], P.Adapter] | None = None,
                 prices: costs.Prices | None = None):
        self.keys, self.adapter_for, self.prices = keys, adapter_for, prices
        self.crews: dict[str, Crew] = {}
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, name="rhb-crew", daemon=True)
        self.thread.start()

    def attach(self, db: str, runner: Any) -> Crew:
        crew = self.crews.get(db)
        if crew is None:
            crew = self.crews[db] = Crew(runner.ws, runner.lock, self.keys, runner=runner,
                                         adapter_for=self.adapter_for, prices=self.prices)
            asyncio.run_coroutine_threadsafe(crew.serve(), self.loop)
        return crew

    def leave(self) -> bool:
        """Another runner has the store now: no agent begins here, and each that is at work ends the step it is in and lets
        go of its lease, which the other takes. True once none is left."""
        for c in list(self.crews.values()):
            c.leaving = True
        return not any(c.tasks or c.planning for c in list(self.crews.values()))

    def close(self) -> None:
        async def stop() -> None:
            for c in self.crews.values():
                c.stopped = True
                for t in list(c.tasks.values()):
                    t.cancel()
                await asyncio.gather(*c.tasks.values(), return_exceptions=True)
                if c.http is not None:
                    await c.http.aclose()

        asyncio.run_coroutine_threadsafe(stop(), self.loop).result(timeout=30)
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=10)
