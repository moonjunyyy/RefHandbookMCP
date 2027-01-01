"""MCP surface of the handbook."""

from __future__ import annotations

import functools
import logging
import threading
from collections.abc import Callable
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import Field

from . import agents_api, apps_api, cap_api, entry_api, gates, graphs, render, reports, ui, work_api
from .agents.fs import Picture
from .store import Handbook, HandbookError, slugify

# What a conversation is given when the server is loaded: instructions.py, the same text an agent's block that opens a
# session is told (agents/crew.py). Everything else arrives as the result of start.
from .instructions import INSTRUCTIONS, MAX_INSTRUCTIONS  # noqa: E402,F401 — tests read them here

READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
DELETE = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=True, open_world_hint=False)
APPEND = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)

# mcp 2 runs sync tools on worker threads. A store is one SQLite connection, and a write checks its
# session's claims, then writes: so tool calls run one at a time.
_CALLS = threading.RLock()


def _sent(out: Any) -> Any:
    """What a tool gave, as it is sent: a picture goes beside its text, so that a model sees it."""
    if not isinstance(out, Picture):
        return out
    return CallToolResult(content=[TextContent(type="text", text=str(out)), Image(data=out.data, format=out.mime[6:]).to_image_content()],
                          structured_content={"result": str(out)})


def _serialized(fn: Callable[..., Any]) -> Callable[..., Any]:
    """One call at a time, and refusals keep their text: mcp 2 replaces the message of any exception
    other than ToolError with "Error executing tool <name>", and a REFUSED says what to do."""

    @functools.wraps(fn)
    def run(*args: Any, **kwargs: Any) -> Any:
        with _CALLS:
            try:
                return _sent(fn(*args, **kwargs))
            except HandbookError as e:
                reports.seen(f"{fn.__name__}: {reports.shape_of(str(e), fn.__name__)}", at="mcp")
                raise ToolError(str(e)) from e
            except Exception as e:
                reports.seen(f"{fn.__name__}: {type(e).__name__}", at="mcp")
                raise

    return run


log = logging.getLogger("refhandbook.server")

# The writes that name no session (a card, a relation, a topic's route, a tag, a memo): refused unless a
# session of the store is in use, so that no conversation changes the store before it has called start.
# A value lists the actions of a mixed tool that write; None means every call writes.
GATED: dict[str, set[str] | None] = {
    "save_entry": None, "delete_entry": None, "relate": None, "unrelate": None, "define_relation_type": None,
    "entry_node": None, "ref": None, "unref": None, "tag": None, "bookmark": None, "delete_node": None,
    "memo": {"write", "drop"},
}


def _gated(fn: Callable[..., Any]) -> Callable[..., Any]:
    actions = GATED[fn.__name__]

    @functools.wraps(fn)
    def run(*args: Any, **kwargs: Any) -> Any:
        if actions is None or kwargs.get("action") in actions:
            _unblocked()
            if not work_api.in_use(graphs.G()):
                raise HandbookError(work_api.NOT_STARTED)
        return fn(*args, **kwargs)

    return run


def _unblocked() -> None:
    """A store that could not be brought to this code's schema is open for reading: a write to its graph is
    refused here, with the reason and what to do, instead of the whole server failing at open."""
    why = graphs.blocked()
    if why:
        raise HandbookError(why)


def _writes(fn: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(fn)
    def run(*args: Any, **kwargs: Any) -> Any:
        _unblocked()
        return fn(*args, **kwargs)

    return run


TOOLS: list[tuple[Callable[..., Any], ToolAnnotations]] = []
META: dict[str, dict[str, Any]] = {}  # a tool's _meta, where it has one (a panel it is drawn in: ui.resourceUri)


def tool(annotations: ToolAnnotations, meta: dict[str, Any] | None = None) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Record a tool; make() registers every recorded tool on a server."""

    def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
        TOOLS.append((fn, annotations))
        if meta:
            META[fn.__name__] = meta
        return fn

    return deco


def _text(text: str) -> Callable[[], str]:
    """A resource's reader that gives `text` (a reader with no parameters: the resource's address holds no variable)."""
    return lambda: text


def make(**settings: Any) -> MCPServer:
    """An MCP server with every tool registered. remote.build passes the OAuth settings; tests use it
    bare to call the tools as a client would."""
    from . import version

    server = MCPServer("refhandbook", instructions=INSTRUCTIONS, version=version(), **settings)
    for fn, annotations in TOOLS:
        if fn.__name__ in GATED:
            fn = _gated(fn)
        elif fn in work_api.WRITE_TOOLS or fn in upkeep.TOOLS:
            fn = _writes(fn)
        server.tool(annotations=annotations, meta=META.get(fn.__name__))(_serialized(fn))
    for name, (uri, text) in ui.PAGES.items():  # the panels the tools name (MCP Apps): each a page of its own
        server.resource(uri, name=name, mime_type=ui.MIME, meta=ui.META)(_text(text))
    return server


_handbook: Handbook | None = None
# Remote mode sets this: uid -> that user's Handbook. The uid comes from the access token.
_user_store: Callable[[str], Handbook] | None = None


def asking() -> str:
    """Whose call this is: the access token's user."""
    from mcp.server.auth.middleware.auth_context import get_access_token

    token = get_access_token()
    if token is None or not token.subject:
        raise HandbookError("not signed in: this server needs an access token with a user")
    return token.subject


def handbook() -> Handbook:
    global _handbook
    if _user_store is not None:
        return _user_store(asking())
    if _handbook is None:
        _handbook = Handbook()
    graphs.bind(_handbook)  # the graph commands work on this store; its first use loads the server's cards
    return _handbook


# ── the session and the graph's writes: start comes first ────────────────
for _fn in work_api.WRITE_TOOLS:
    tool(APPEND)(_fn)


def _attached() -> Handbook:
    """The store, with its graph attached: migrated, its packages and the server's cards current."""
    from .kernel import runtime

    hb = handbook()
    runtime.attach(hb)
    return hb


@tool(READ)
def lookup(
    situation: Annotated[str, Field(description="The situation as observed: error text, what the user just did, or a few words.")],
    limit: int = 5,
    session: Annotated[str, Field(description="The session start returned: the lookup and the cards it offers are recorded; the session's writes wait until one of them (or sys-no-card) is opened.")] = "",
) -> str:
    """Find the cards that fit a situation: a fault, a request, or what just happened in the conversation
    (the user corrected something, a command was refused). Returns each candidate's condition, to be
    confirmed before the card is opened."""
    hb = _attached()
    rows = hb.lookup(situation, limit)
    for r in rows:
        r["routes"] = _routes(hb, r["id"])
    gates.note(session, "lookup", situation, offers=[r["id"] for r in rows])
    return render.candidates(situation, rows)


def _routes(hb: Handbook, card: str) -> list[tuple[str, str]]:
    """The topics that route to a card (entry_api.card_entries), from this store's graph."""
    from .kernel import runtime

    return entry_api.card_entries(runtime.attach(hb).g, card)


@tool(READ)
def open_entry(
    id: str,
    rev: Annotated[int | None, Field(description="A kept earlier revision to show instead of the card in use.")] = None,
    session: Annotated[str, Field(description="The session start returned: the card counts as read for its gates.")] = "",
) -> str:
    """Show one card: its condition, what to do at once, its numbered steps, and its related cards.
    Follow it in order. Its head line gives 'rev N': the base a later save_entry of this card names."""
    from .store import decomposition

    hb = _attached()
    if rev is not None and rev != (head := hb.get_entry(id)["revision"]):
        return (f"REVISION {rev} of [{id}], kept as the base of merges; the card in use is rev {head}.\n\n"
                + render.card(hb.get_revision(id, rev), []))
    e = hb.get_entry(id)
    card = render.card(e, hb.neighbors(id), _routes(hb, e["id"]))
    parts = decomposition(e)
    if parts:
        card = (f"SPLIT BEFORE USE: this card holds more than one topic ({' · '.join(parts)}). Split it first "
                "(lookup('split a card')), then follow the part that fits.\n\n" + card)
    gates.note(session, "card", e["id"])
    return card


@tool(READ)
def index(group_by: Literal["tag", "kind", "alpha"] = "tag") -> str:
    """List every card, grouped by tag, by kind, or alphabetically by title."""
    return render.index(_attached().index(group_by))


@tool(READ)
def traverse(
    id: str,
    types: Annotated[
        list[str] | None,
        Field(description="Only follow these relation names, e.g. ['escalates_to']. Inverse names work too."),
    ] = None,
    depth: Annotated[int, Field(ge=1, le=6)] = 2,
) -> str:
    """Walk the card relations outward from a card, in both directions."""
    return render.walk(id, _attached().traverse(id, types, depth))


@tool(WRITE)
def save_entry(
    title: Annotated[str | None, Field(description="Unambiguous name of the situation. Required when creating.")] = None,
    id: Annotated[str | None, Field(description="Card to update. Omit to create; the id is derived from the title.")] = None,
    kind: Annotated[str | None, Field(description="'checklist' (default) for a procedure, 'reference' for one list or table.")] = None,
    condition: Annotated[str | None, Field(description="The situation: the observable state that confirms this is the right card.")] = None,
    objective: Annotated[str | None, Field(description="What following the card achieves.")] = None,
    body: Annotated[str | None, Field(description="A reference card's list or table.")] = None,
    triggers: Annotated[list[str] | None, Field(description="The keywords it is found by: error strings, symptoms, the user's words.")] = None,
    tags: list[str] | None = None,
    base: Annotated[int | None, Field(description="The revision you read: open_entry shows 'rev N'. Required to update a card; omit to create one.")] = None,
    items: Annotated[
        list[dict[str, Any]] | None,
        Field(
            description=(
                "The actions, in order. Each: {text, phase?, kind?, response?, when?, goto?, ends?}. "
                "phase: 'memory' (do at once, at most four), 'action' (default), 'deferred'. "
                "kind: 'step' (default, numbered), 'caution' or 'note'. response: the expected result. "
                "when: makes the step conditional. goto: the card to continue in. ends: true if the card ends here."
            )
        ),
    ] = None,
) -> str:
    """Create a card, or update one by id: a situation, the actions to take in it, and the keywords it is
    found by. One card holds one procedure (one situation, at most 10 short steps) or one list or table,
    and is short, or it is refused, to be split: at most 280 characters a line, 3200 in all. A card is never the record
    of a conversation: what the user said or decided is a node (add). A card is written in English; the
    user's own words, their terms and the keywords stay in the user's language. An update names the revision
    it was written against (base); it is merged with a later save, or refused as a CONFLICT where both changed
    the same place."""
    hb = _attached()
    target = slugify(id or title) if id or title else None
    if target and target.startswith("sys-") and any(
            v is not None for v in (title if id else None, kind, condition, objective, body, tags, items)):
        raise HandbookError(f"REFUSED: [{target}] comes with the server and is replaced when its file changes. Only its "
                            "keywords can be added to (triggers, kept across reloads); a procedure of your own is a "
                            "card under another id. Nothing was written.")
    if base is None and target and hb.exists(target):
        raise HandbookError(
            f"REFUSED: [{target}] exists, and an update names the revision it was written against: "
            f"open_entry({target!r}) shows the card and its 'rev N'; pass base=N. "
            + ("" if id else "(Sent without an id, this save would have replaced the card that has this title.) ")
            + "Nothing was written.")
    entry = hb.save_entry(
        id=id, title=title, kind=kind, condition=condition, objective=objective,
        body=body, triggers=triggers, tags=tags, items=items, atomic=True, base=base,
    )  # fmt: skip
    card = render.card(entry, hb.neighbors(entry["id"]))
    return f"{entry['merge']}\n\n{card}" if entry.get("merge") else card


@tool(DELETE)
def delete_entry(id: str) -> str:
    """Delete a card and every relation that touches it. To retire a card but keep its history,
    relate its replacement to it with 'supersedes' instead."""
    _attached().delete_entry(id)
    return f"Deleted [{id}]."


@tool(WRITE)
def relate(
    src: str,
    type: Annotated[str, Field(description="A relation type or its inverse, e.g. 'escalates_to', 'requires', 'see_also'.")],
    dst: str,
    note: Annotated[str, Field(description="Why the two are linked, shown next to the link.")] = "",
) -> str:
    """Link two cards with a typed relation, read as 'src <type> dst'."""
    s, t, d = _attached().relate(src, type, dst, note)
    return f"[{s}] {t} -> [{d}]"


@tool(DELETE)
def unrelate(src: str, type: str, dst: str) -> str:
    """Remove a relation between two cards."""
    removed = _attached().unrelate(src, type, dst)
    return "Removed." if removed else "No such relation."


@tool(WRITE)
def define_relation_type(
    name: Annotated[str, Field(description="Active-voice name read src -> dst, e.g. 'mitigates'.")],
    inverse: Annotated[str | None, Field(description="Name read dst -> src, e.g. 'mitigated_by'. Omit for a symmetric relation.")] = None,
    description: str = "",
) -> str:
    """Add a card relation type, or change the inverse name or description of an existing one."""
    rt = _attached().define_relation_type(name, inverse, description)
    return f"{rt['name']} / {rt['inverse']}"


@tool(READ)
def relation_types() -> str:
    """List the relation types that cards can be linked with."""
    return "\n".join(
        f"{r['name']} / {r['inverse']}" + (f" — {r['description']}" if r["description"] else "")
        for r in _attached().relation_types()
    )


@tool(READ)
def audit() -> str:
    """Check every card for what makes it hard to find, hard to confirm, or broken: a missing
    condition, too many immediate items, more than one topic, links to nothing, orphans."""
    return render.audit(_attached().audit())


# ── the graph, read; topics, routes and tags; the model's memo ───────────
# The functions live in modules with no MCP import, so the server's CLI runs the same code.
from . import memo_api, query_api, upkeep  # noqa: E402

for _fn in entry_api.READ_TOOLS + query_api.READ_TOOLS:
    tool(READ)(_fn)
for _fn in entry_api.WRITE_TOOLS + memo_api.WRITE_TOOLS:
    tool(APPEND)(_fn)
for _fn in entry_api.DELETE_TOOLS + upkeep.TOOLS:
    tool(DELETE)(_fn)

# ── what waits for the person's word: a panel in the conversation ───────
def _site(path: str = "") -> str:
    """An address of the site this server stands beside ("" where it knows of none: a local server)."""
    import os

    base = os.environ.get("RHB_PUBLIC_URL", "").rstrip("/")
    return f"{base}{path}" if base else ""


def waiting() -> dict[str, Any]:
    """What waits for the person's word, as the site's approval page has it (agents/approvals.py `waiting`), in the part a
    panel shows, each with where it is decided on the site."""
    import time

    from .agents import approvals as A

    ws = cap_api.W()
    uid, _ = agents_api.owner(ws.hb)
    w = A.waiting(uid, ws)
    cut = lambda v, n=400: (v or "")[:n]  # noqa: E731
    page = _site("/approvals")
    return {
        "url": page, "at": round(time.time(), 3),
        "asks": [{"id": x["id"], "text": cut(x["text"], 800), "asked": x["asked"], "url": page} for x in w["asks"]],
        "runs": [{"id": x["id"], "title": cut(x["title"], 120), "goal": cut(x["goal"]), "by": x["by"], "requested": x["requested"],
                  "url": _site(f"/approvals/runs/{x['id']}")} for x in w["runs"]],
        "grants": [{"kind": x["kind"], "name": x["name"], "version": x["version"], "current": x["current"], "widens": bool(x["widens"]),
                    "note": cut(x["note"]), "author": x["author"], "asked": x["asked"], "url": page} for x in w["grants"]],
        "rules": [{"id": x["id"], "message": cut(x["message"]), "why": cut(x["why"]), "severity": x["severity"], "url": page} for x in w["rules"]],
        "acts": [{"id": x["id"], "app": x.get("app"), "deed": x.get("deed"), "what": cut(str(x.get("what") or ""), 200), "why": cut(x.get("why")),
                  "asked": x.get("asked"), "url": page} for x in w["acts"]],
    }


KINDS = (("asks", "what a model put to you"), ("runs", "runs a model asked for"), ("grants", "what would widen what a model may do"),
         ("rules", "proposed rules"), ("acts", "acts in the apps"))


def _said(d: dict[str, Any]) -> str:
    """The same as text, for a client that draws no panel (and for the model, which reads this and not the panel)."""
    lines = [f"- {n} {what}" for k, what in KINDS if (n := len(d[k]))]
    head = "WAITS for the user's word on the site" + (f" ({d['url']})" if d["url"] else "") + ":" if lines else "Nothing waits for the user's word."
    items = [f"  {k}: " + "; ".join(str(x.get("title") or x.get("text") or x.get("message") or x.get("name") or x.get("id"))[:80] for x in d[k][:5])
             for k, _ in KINDS if d[k]]
    return "\n".join([head, *lines, *items, "Decided on the site only (its sign-in): no tool of a model's decides."])


@tool(READ, meta={"ui": {"resourceUri": ui.APPROVALS}})
def approvals() -> CallToolResult:
    """Show the user what waits for their word on the site: what a model put to them, the runs a model asked for, what
    would widen what a model may do, proposed rules and acts in the apps. A client that draws MCP Apps shows it as a
    panel in the conversation, each thing with a button that opens it on the site; another gets the same as text.
    Nothing is decided here: the user approves, rejects and answers on the site's approval page, where no tool reaches."""
    d = waiting()
    return CallToolResult(content=[TextContent(type="text", text=_said(d))], structured_content=d, _meta={"ui": {"resourceUri": ui.APPROVALS}})


# ── the sandbox and the agents ───────────────────────────────────────────
cap_api.configure(handbook, _CALLS)
agents_api.configure(handbook, _CALLS)
for _fn in cap_api.WRITE_TOOLS + agents_api.WRITE_TOOLS:
    tool(APPEND)(_fn)
for _fn in agents_api.READ_TOOLS + apps_api.READ_TOOLS:
    tool(READ)(_fn)
for _fn in apps_api.WRITE_TOOLS:
    tool(DELETE)(_fn)
