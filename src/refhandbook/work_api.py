"""The work commands: one session per conversation, and the atomic writes of the graph.

    start    open the session: the first call of every conversation. It returns, in this order, what the
             conversation has (the session token every write names, the item in hand, what is queued, what came
             back), what to do when (DO: a line a situation), the signal cards, what it can do (CAN), what is
             known (KNOW: the topics with what is open in each) and remembered (memos), side by side, and the
             item in hand whole (the intake of the user's message: workqueue.py).
    add      one node: one statement of one type, routed from one topic, resting on its basis.
    set      one field of one node.
    link     one edge.            unlink  take one edge away.
    carry    keep one open directive past this session, with the reason.
    end      close the session when its process ends: it lets go of what it held; its tasks stay in the queue.

Each command does one thing to the graph, directly: there is no second store behind it. What a node may hold
is checked where it is written (one statement, short); what a topic's nodes must satisfy is the work
package's rules (kernel/packages/work.py). What a write needed and its session had not read never holds the
write up: it is queued, mandatory, and the write's result says so (gates.needs, workqueue.needs_to_items).
No MCP import here, so the server and its CLI run the same code."""

from __future__ import annotations

import functools
import json
import re
import secrets
import time
from typing import Annotated, Any

from pydantic import Field

from . import gates, graphs, leavings, naming, near, reports, review, workqueue
from .kernel import rules, scopes, sessions
from .kernel.graph import Graph, KernelError
from .kernel.packages import work
from .store import HandbookError

ACTOR = "model"   # a tool call is the model's
STORE = "store"   # what a session works on: the whole store
IDLE = 12 * 3600.0     # a session not used for this long is over
WINDOW = 30 * 60.0     # "in use": a session was used this recently
MAX_TEXT = 400         # one statement
MAX_EVIDENCE = 400     # how it is known: a method and a locator, not the derivation
MAX_MAP = 2000         # a topic's map: where its things are
MAX_SYNCED = 80        # what a document was last brought to: a commit, a hash, a date
ONE = "two sentences at most, two clauses about a semicolon at most, no list and no second paragraph"  # what `statements` takes for one
SHOWN = 12             # how many lines of one kind a view lists
DUE_HEADING = "DUE"    # start's list of the plans whose awaited work has ended
LINKS = (work.BASIS, "on", "replaces", "same", "contradicts", "narrows", "apart", "member", "of", "under", work.AWAITS)
G = graphs.G


class WorkError(HandbookError):
    """A request the caller can fix. A HandbookError, so the server passes its text on as it is."""


# ── one node, one statement ──────────────────────────────────────────────

_ITEM = re.compile(r"^\s*(?:[-*•·]|\(?\d{1,2}[.)])\s+\S")
_OPAQUE = re.compile(r"\$\$.*?\$\$|\$[^$\n]*\$|`[^`\n]*`|\([^()\n]*\)", re.S)  # a formula, code, a parenthesis: one token
_ABBR = re.compile(r"\b(e\.g|i\.e|cf|vs|etc|Fig|Eq|Sec|Thm|Prop|Def|No|al)\.", re.I)
_SENTENCE = re.compile(r"(?<=[.!?。])\s+(?=\S)")
_REF_PART = re.compile(r"\b[A-Z]{1,2}\d{1,4}\s*(?:\(\d{1,2}\))+")   # 'H75 (2)', 'H74 (2)(3)': a part of a node, not a list
_ENUM = re.compile(r"(?:(?<=\s)|^)(?:\((\d{1,2})\)|([①-⑳])|\(([가-하])\))(?=\s)")  # an inline enumerator: (1) ① (가) — i18n: data
_FILLER = re.compile(r"^(?:(?:네+|예|아|음+|흠+|흐음+|ㅇ+|ㅋ+|ㅎ+|ㄱ+|응|그래|좋아요?|좋습니다|맞습니다|맞아요?|맞어|그렇죠|그렇지|"  # i18n: data
                     r"아하|오케이|ok|okay|yes|right)[\s.,!?…~ㅋㅎ]*)+$", re.I)  # a sentence that says nothing of its own — i18n: data
_DASH = re.compile(r"\s+—\s+")
_FINAL = re.compile(r"(?:[다라요죠음함임됨님까냐]|하라|않는다)$")  # a Korean clause that ends in a finite predicate — i18n: data


def _enumerated(raw: str) -> list[str]:
    """The pieces of an inline enumeration ((1) … (2) …, ① … ② …, (가) … (나) …), or [] when there is none: two
    enumerators of one kind that start the count. A reference to a part of a node (H75 (2)) is not one."""
    t = _REF_PART.sub("§", raw)
    marks = [m for m in _ENUM.finditer(t)]
    keys = [(1, int(m[1])) if m[1] else (2, ord(m[2]) - 0x2460 + 1) if m[2] else (3, ord(m[3]) - ord("가") + 1)  # i18n: data
            for m in marks]
    if not any(k == (kind, 1) for kind in (1, 2, 3) for k in keys) or len(keys) < 2:
        return []
    if not any(a[0] == b[0] and b[1] == a[1] + 1 for a, b in zip(keys, keys[1:])):
        return []
    return [p.strip(" ;,—:") for p in _ENUM.sub("\0", t).split("\0") if p.strip(" ;,—:")]


def _whole(segment: str) -> bool:
    """A dash segment that is a statement of its own: it ends in a finite predicate (an aside between dashes does not)."""
    return bool(_FINAL.search(re.sub(r"[\s§.,!?…:)\]]+$", "", segment)))


def statements(text: str) -> list[str]:
    """The separate pieces of information a text holds (handbook-entry-graph C6: one piece a node, the rest in their
    own nodes, linked): its paragraphs, its list items or an inline enumeration, three or more clauses joined by
    semicolons, three or more sentences not counting a bare acknowledgement (네, ㅇㅇ, ok), or three or more statements
    joined by dashes (a dash segment that ends in a finite predicate; an aside between two dashes is not one). One
    item when it holds one (a statement and its qualifier are one)."""
    t = text.strip()
    paras = [p.strip() for p in re.split(r"\n\s*\n", t) if p.strip()]
    if len(paras) > 1:
        return paras
    items = [line.strip() for line in t.splitlines() if _ITEM.match(line)]
    if len(items) > 1:
        return items
    raw = _ABBR.sub(lambda m: m.group(1) + "․", t)
    listed = _enumerated(raw)
    if len(listed) > 1:
        return listed
    plain = _OPAQUE.sub("§", raw)
    clauses = [c.strip() for c in plain.split(";") if c.strip()]
    if len(clauses) > 2:
        return clauses
    sents = [s.strip() for s in _SENTENCE.split(plain) if s.strip() and not _FILLER.match(s.strip())]
    if len(sents) > 2:
        return sents
    joined = [g.strip() for s in sents for c in s.split(";") for g in _DASH.split(c) if g.strip()]
    whole = [g for g in joined if _whole(g)]
    return whole if len(whole) > 2 else [t]


def atom(text: str, what: str = "text", cap: int = MAX_TEXT) -> str:
    """The text of one node, or the refusal that says how to split or shorten it."""
    t = (text or "").strip()
    if not t:
        raise WorkError(f"REFUSED: {what} is empty. Nothing was written.")
    parts = statements(t)
    if len(parts) > 1:
        shown = " ".join(f"({i}) {p[:50]}{'…' if len(p) > 50 else ''}" for i, p in enumerate(parts[:4], 1))
        raise WorkError(f"REFUSED: one node holds one statement, and this {what} holds {len(parts)}: {shown} "
                        "Give the first piece as text and the others as parts (one call writes each as its own node, linked to "
                        "the first), or add one node per piece and link them. Nothing was written.")
    if len(t) > cap:
        raise WorkError(f"REFUSED: {what} is {len(t)} characters (at most {cap}). Say the one thing; what supports it "
                        "goes in evidence as a locator (file:, chat:, a URL) or in a document. Nothing was written.")
    return t


def _short(text: str, what: str, cap: int) -> str:
    t = (text or "").strip()
    if len(t) > cap:
        raise WorkError(f"REFUSED: {what} is {len(t)} characters (at most {cap}): the method and a locator "
                        "(file:, chat:, a URL), not the derivation. Nothing was written.")
    return t


def key(status: str) -> str:
    """A state from a status text: its first word ('blocked: user' is the state blocked)."""
    m = re.match(r"\s*([A-Za-z_]+)", status or "")
    return m.group(1).lower() if m else ""


# ── sessions ─────────────────────────────────────────────────────────────

def _snode(sid: str) -> str:
    return f"session:{sid}"


def _end(g: Graph, s: dict[str, Any], why: str) -> None:
    """Close a session as the kernel (one that ran out, or one whose gate has passed)."""
    sessions.close(g, s["id"])
    _close_fork(g, s["id"])
    if g.get_node(_snode(s["id"])) is not None:
        g.update_node(_snode(s["id"]), actor="kernel", state="closed", attrs={"closed_as": why}, validate=False)
    g.log("kernel", f"session {s['id']} {why}", STORE)


def _close_fork(g: Graph, sid: str, how: str = "merge") -> list[str]:
    """The session's fork of /work (agents/forks.py) merged, kept or discarded once its commands end: lines for end, and
    the conflicts a merge left in the shared lane for the model to reconcile (site-frame U72). Never stops end."""
    from .agents import forks

    try:
        F = forks.at_store(graphs.hb().path)
        if F is None or F.name(sid) not in F.names():
            return []
        name = F.name(sid)
        alive = {r[0] for r in g.db.execute("SELECT id FROM k_nodes WHERE type = 'job' AND state = 'running'")}
        said = forks.report(F.close(sid, how, alive=alive))
    except Exception as e:  # noqa: BLE001
        return [f"FORK: not closed ({type(e).__name__}: {e}); it closes as merged when it has been idle"]
    for text in said["tasks"]:
        workqueue.put(g, lane="user", kind="task", text=text, why=f"{sid}'s fork merged", priority=2.0)
    if not said["lines"]:  # its commands still run: it closes when they end
        return [f"FORK {name}: {how} once its running commands end"]
    return said["lines"]


def open_session(g: Graph, before: str = "", now: float | None = None, role: str = "",
                 seats: bool = True) -> tuple[dict[str, Any], str]:
    """A session for a conversation, and the words that say so. `before`: the one it named, which is over — the
    conversation goes on in the new one (a new chat that goes on with earlier work).

    A conversation is the chain of its sessions (handbook-entry-graph U70, A52): the new session carries its label, the
    first session's id. It goes on only from the chain's last session: a session already gone on from starts a new
    conversation. Going on, what the conversation read counts (gates.opened, gates._read: unless changed since), its
    tasks it left in the queue come back first, and its earlier session's record can be read; the fork is this session's own (U99)."""
    now = time.time() if now is None else now
    old = sessions.known(g, before, STORE) if before.strip() else None
    conv, then = "", ""
    if old is not None:
        c = sessions.conversation(old)
        last = sessions.latest(g, STORE, c)
        if last in (None, old["id"]):
            conv = c
        else:
            then = last
    if old is not None and old["closed"] is None:
        _end(g, old, "ran out")
    s, _ = sessions.open(g, STORE, "chat", now=now)
    conv = conv or s["id"]
    g.db.execute("UPDATE k_sessions SET label = ? WHERE id = ?", (conv, s["id"]))
    s = dict(s, label=conv)
    leavings.begin(g, leavings.folder(graphs.hb().path), s["id"], old["id"] if old else "")
    back = 0
    if old is not None and not then:
        back = workqueue.take_back(g, conv, s["id"])  # its fork is its own (U99): the earlier one merges at its end
    scopes.open_scope(g, _snode(s["id"]), "session", actor=ACTOR, attrs={"n": s["seq"], "role": "chat", "conversation": conv})
    # other conversations' review seats, mandatory: every session takes its share (U97), a reviewer run its role's first;
    # none for a session an agent's block opens (`seats`, local-inference U40)
    handed = "".join(f"\n{x}" for x in review.assign(g, s["id"], now, role)) if seats else ""
    return s, _said_so(before, old, then, s, conv, back) + handed


def _said_so(before: str, old: dict[str, Any] | None, then: str, s: dict[str, Any], conv: str, back: int) -> str:
    """What the SESSION line adds: which conversation this session goes on in, or that it begins one."""
    if not before.strip():
        return ""
    if old is None:
        return f" ({before.strip()!r} is no session of this store: this is a new one)"
    if then:
        return (f" ({before.strip()} is over and the conversation went on from it in {then}: this is a new conversation;"
                f" to go on with that one, name {then})")
    return (f" ({before.strip()} is over: this conversation goes on in {s['id']})\nCONVERSATION {conv}: what it read counts"
            " unless changed since" + (f"; {back} item(s) it handed on are back in this session's lane" if back else ""))


def _session(g: Graph, sid: str) -> dict[str, Any]:
    """The open session `sid`, marked as used now; a refusal that says to start otherwise."""
    try:
        s = sessions.get(g, sid, STORE)
    except sessions.SessionError:
        raise WorkError(f"REFUSED: no open session {sid!r}{sessions.over(g, sid, STORE)}. start opens one: it is the first call of every "
                        "conversation, and start(session=<this one>, said=…) opens the next when the user has written again; "
                        "every write names the session they return. Nothing was written.") from None
    now = time.time()
    if now - s["active"] > IDLE:
        _end(g, s, "ran out")
        raise WorkError(f"REFUSED: session {sid} ran out (not used for {IDLE / 3600:.0f} h). start opens a new one. "
                        "Nothing was written.")
    g.db.execute("UPDATE k_sessions SET active = ? WHERE id = ?", (now, sid))
    return s


def in_use(g: Graph, within: float = WINDOW) -> bool:
    """Whether a session of this store was used within the window: what the server asks before a write
    that names no session (a card, a route, a tag, a memo)."""
    last = g.db.execute("SELECT max(active) FROM k_sessions WHERE scope = ? AND closed IS NULL", (STORE,)).fetchone()[0]
    return last is not None and time.time() - last <= within


NOT_STARTED = ("REFUSED: no session is in use. start is the first call of every conversation: it returns the "
               "session, the procedure and what is open. Call start, then repeat this call. Nothing was written.")

DO = """\
DO (what you see → what you do; read it here each time, it is not to be remembered)
  the user wrote, the session is open     → pop(session, said=<what they said, in a few words>), first, every message
  a new chat goes on with earlier work    → start(session=<its last session>)
  an item is in hand                      → do that item and nothing else → ack(item, response=<what it came to>)
  it holds more than one piece of work    → ack(…, queue=[<each piece, in order>]), before the first is begun
  something new turns up (a failure, a fix, a check, a file to send)
                                          → push(session, text) in the same message, then go on
  a step of the card begins IF, and holds → ack(…, branch='<its number>'): only that card is queued
  it rests on what can be looked up       → search beside it, in the same message (card sys-search)
  a result · a change                     → add, one node on its basis · set
  this service itself stood in the way    → push(session, <what you did, what happened, what would help>, lane='feedback')
  only the user can settle it             → push(session, text, lane='wait'): put to them at the reply
  a call is refused                       → it says what to fix: fix it, call again
  HAVE has nothing next                   → reply to the user; the session stays open for the next message"""


def _feedback() -> list[str]:
    """For an administrator's conversation: how much stands on the site's list of what got in people's way."""
    list_, uid, admin = reports.here() or (None, "", False)
    n = len(list_.list(uid, True, ("open",))) if list_ is not None and admin else 0
    return [f"FEEDBACK: {n} report(s) wait; pop(lane='{workqueue.FEEDBACK}') takes the one met most, and its ack answers it (peek=True: the list).", ""] if n else []


def _signals() -> list[str]:
    """The signal cards as lines `situation → card`: known at the start, before any card is open."""
    hb = graphs.hb()
    rows = hb.db.execute(
        "SELECT id, condition FROM entries WHERE id IN (SELECT entry_id FROM tags WHERE tag = 'signal')"
        " ORDER BY id").fetchall() if _has(hb, "tags") else []
    if not rows:
        return []
    return ["SIGNALS (when one fits, open its card before anything else: open_entry)"] + [
        f"  {r[1].strip()} → {r[0]}" for r in rows]


ABILITY = "skill"  # the tag of a card that opens an ability: a way to do a kind of work, not where a thing is
KINDS = ("code", "data", "math", "papers", "words", "choice", "running")  # the kinds of work: an ability's second tag
OWN = "yours"  # the line of an ability tagged with none of them
CUE = 60       # an ability's title, as start shows it


def _abilities(g: Graph) -> list[str]:
    """What can be done here, by kind of work: the cards tagged `skill` (each the first card of one way of working: its
    steps send to the others, the scripts and what they run in), a line a kind, then what the development container
    holds, the scripts that are kept, and how to look for the rest. A card anyone tags is on the list.

    A flat list of situations was one line of 150 characters a card and stopped at 24 cards. Picking one of a flat
    list gets worse with its length and with how alike its entries are, and picking a kind first repairs it
    (arXiv 2601.04748): so the kinds are the lines, and a card says itself by its title."""
    hb = graphs.hb()
    rows = hb.db.execute(
        "SELECT e.id, e.title, (SELECT group_concat(k.tag, ' ') FROM tags k WHERE k.entry_id = e.id)"
        " FROM entries e JOIN tags t ON t.entry_id = e.id WHERE t.tag = ?"
        " ORDER BY e.id LIKE 'sys-%', e.id", (ABILITY,)).fetchall() if _has(hb, "tags") else []
    kinds: dict[str, list[str]] = {k: [] for k in (OWN, *KINDS)}
    for id_, title, tags in rows:
        kind = next((k for k in KINDS if k in tags.split()), OWN)
        cue = title.strip()
        kinds[kind].append(f"{cue if len(cue) <= CUE else cue[:CUE - 1].rstrip() + '…'} → {id_}")
    out = ["CAN (abilities, by kind of work: when one fits, take it — push(card=<id>), and its parts are queued as you go; unasked)"]
    for kind, said in kinds.items():
        if said:
            more = f" · and {len(said) - SHOWN} more: lookup" if len(said) > SHOWN else ""
            out.append(f"  {kind:<8} " + " · ".join(said[:SHOWN]) + more)
    dev = g.get_node("policy:dev")
    held = [str(x).removeprefix("sys:").split("@")[0] for x in (dev["attrs"].get("layers") or [])] if dev else []
    scripts = g.db.execute("SELECT COUNT(*) FROM k_nodes WHERE type = 'script' AND state = 'active'").fetchone()[0]
    if dev:
        out.append("  a command, a build, a calculation → shell(command)" + (f": the container holds {', '.join(held)}" if held else ""))
    if scripts:
        out.append(f"  a thing done here before → run(name): {_count(scripts, 'script')} kept, cap(action='list', kind='script')")
    n = hb.db.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
    out.append(f"  anything else → lookup(<what you see>): {_count(n, 'card')} by situation. A way of working that will be used "
               f"again: save_entry(…, tags=['{ABILITY}', '<kind>'])")
    return out


def _memos(g: Graph) -> list[str]:
    n = g.db.execute("SELECT COUNT(*) FROM k_nodes WHERE type = 'memo'").fetchone()[0]
    return [f"REMEMBER  {_count(n, 'memo')} of earlier conversations: memo(action='list')"] if n else []


def _has(hb: Any, table: str) -> bool:
    return hb.db.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (table,)).fetchone() is not None


def _classes(g: Graph) -> dict[tuple[str, str], set[str]]:
    out: dict[tuple[str, str], set[str]] = {}
    for t, s, c in g.db.execute("SELECT type, state, class FROM k_state_class"):
        out.setdefault((t, s), set()).add(c)
    return out


def _open_counts(g: Graph) -> dict[str, dict[str, int]]:
    """For every topic: its open directives, its live plans, what is to re-judge, and when it last changed."""
    cls = _classes(g)
    out: dict[str, dict[str, int]] = {}
    for E, type_, state, updated in g.db.execute(
            "SELECT e.src, n.type, n.state, n.updated FROM k_edges e JOIN k_nodes n ON n.id = e.dst"
            " JOIN k_nodes t ON t.id = e.src AND t.type = 'entry' WHERE e.type = 'ref'"
            " AND n.type IN (SELECT type FROM k_type_class WHERE class = 'row')"):
        c = out.setdefault(E, {"directive": 0, "plan": 0, "rejudge": 0, "updated": 0, "nodes": 0})
        c["nodes"] += 1
        c["updated"] = max(c["updated"], updated)
        k = cls.get((type_, state), set())
        if type_ == "directive":
            c["directive"] += "u_open" in k
        elif type_ == "plan":
            c["plan"] += "k_live" in k
        else:
            c["rejudge"] += "rejudge" in k
    return out


def _count(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


def _topics(g: Graph) -> list[str]:
    counts = _open_counts(g)
    rows = []
    for i, title, attrs in g.db.execute("SELECT id, content, attrs FROM k_nodes WHERE type = 'entry'").fetchall():
        c = counts.get(i, {"directive": 0, "plan": 0, "rejudge": 0, "updated": 0, "nodes": 0})
        name = json.loads(attrs or "{}").get("name") or ""
        said = [w for w in (c["directive"] and _count(c["directive"], "open directive"),
                            c["plan"] and _count(c["plan"], "plan"),
                            c["rejudge"] and f"{c['rejudge']} to re-judge") if w]
        head = (title or "").strip().splitlines()[0][:70] if (title or "").strip() else ""
        rows.append((not said, -c["updated"], f"  {i}  {name + ' · ' if name else ''}{head}"
                     + (" — " + ", ".join(said) if said else "")))
    if not rows:
        return ["KNOW (topics): none yet. entry_node(title) makes one; every node is added to a topic."]
    rows.sort()
    out = ["KNOW (topics: open_node(<id>) shows what is open in one; entry_node(title) makes one)"] + [r[2] for r in rows[:SHOWN]]
    if len(rows) > SHOWN:
        out.append(f"  and {len(rows) - SHOWN} more: query(\"SELECT nid, head FROM nodes WHERE type = 'entry'\")")
    return out


def _due(g: Graph) -> list[str]:
    """The open plans whose awaited node has ended (a job run for them). The conversation that made a plan may be
    gone, so start says what has come back; each is read back, what it shows recorded, and the plan set done."""
    rows = g.db.execute(
        "SELECT p.id, t.id, t.state FROM k_nodes p JOIN k_edges a ON a.src = p.id AND a.type = ?"
        " JOIN k_nodes t ON t.id = a.dst"
        " JOIN k_state_class f ON f.type = t.type AND f.state = t.state AND f.class = 'finished'"
        " JOIN k_state_class k ON k.type = p.type AND k.state = p.state AND k.class = 'k_live'"
        " WHERE p.type = 'plan' ORDER BY p.updated DESC", (work.AWAITS,)).fetchall()
    if not rows:
        return []
    out = [f"{DUE_HEADING}: plans whose awaited work has ended: read each back, record what it shows, "
           "then set the plan done"]
    out += [f"  {called(g, p)} {(g.node(p)['content'] or '')[:90]} — {t} {state}" for p, t, state in rows[:SHOWN]]
    if len(rows) > SHOWN:
        out.append(f"  and {len(rows) - SHOWN} more: query(\"SELECT id, state, head FROM rows WHERE type = 'plan'"
                   f" AND state = '{work.DUE}'\")")
    return out + [""]


def called(g: Graph, node: str) -> str:
    """A node as another command's result names it: its short name and the name of the topic it is routed from."""
    topics = _topics_of(g, node)
    where = (g.node(topics[0])["attrs"].get("name") or topics[0]) if topics else "no topic"
    return f"{_name(g, node)} ({where})"


def _store_notes() -> list[str]:
    """What opening the store skipped: said at the start of every conversation until it is gone."""
    return [f"STORE: opening skipped {p}. The rest works; the server's log has the trace." for p in graphs.problems()]


def board(g: Graph) -> list[str]:
    """What to do when, what can be done here and what is known: the plans come back, the feedback, DO, SIGNALS, CAN,
    KNOW and REMEMBER. start shows it, and start opens the session at every message (the session is closed before each
    reply), so the entry commands are in front at every message, not only at the conversation's first call."""
    return [*_due(g), *_feedback(), DO, "", *_signals(), "", *_abilities(g), "", *_topics(g), *_memos(g)]


def start(
    session: Annotated[str, Field(description="The last session of the conversation to go on with (after a break, or in a new chat that continues it): what the conversation read counts unless changed since, and the tasks it left come into the new session. Empty: a new conversation. A session the conversation already went on from begins a new one.")] = "",
    said: Annotated[str, Field(description="What the user said, in a few words: its intake is the first item.")] = "",
    review_role: Annotated[str, Field(description="Only a reviewer's run that the user set up (a scheduled task) names one: thesis, antithesis or expert. That role's review seats are handed first; the other roles' still fill the session's share. Empty in every other conversation.")] = "",
) -> str:
    """Open a session: the memory of one process (a conversation, a run), open across its replies until end or 12 h
    unused. It starts here and nowhere else. It returns the session token every write names, what you have (the item in hand, what is queued, the plans
    whose awaited work has ended), what to do when, what can be done here (abilities), and what is known."""
    role = (review_role or "").strip().lower()
    if role and role not in review.ROLES:
        raise WorkError(f"REFUSED: review_role {review_role!r} is none of {', '.join(review.ROLES)} (or empty). Nothing was opened.")
    return opened(session, said, role)[1]


def opened(session: str = "", said: str = "", role: str = "", seats: bool = True, resume: bool = True) -> tuple[str, str]:
    """What start does, for whoever opens a session: its id, and what start shows. `seats`: whether the session takes its
    share of other conversations' review seats; an agent's block that opens one (agents/crew.py) takes none. `resume`:
    whether a session named that is still open is gone on in itself; a chat's block (resume=False) ends it and goes on in a
    new one of the same conversation, so two turns never share one (local-inference T109)."""
    g = G()
    now = time.time()
    from . import upkeep  # upkeep reads this module's names

    upkept = upkeep.run_sweep(g, now)  # at most once a day; it never stops a conversation from starting
    there = leavings.folder(graphs.hb().path)
    with g.tx():
        for old in sessions.open_sessions(g, STORE):
            if now - old["active"] > IDLE:
                _end(g, old, "ran out")
        before = sessions.known(g, session, STORE)
        if before is not None and before["closed"] is None and not resume:
            _end(g, before, "went on in the conversation's next turn")
            before = sessions.known(g, session, STORE)
        if goes_on := before is not None and before["closed"] is None:
            s, said_so = _session(g, session.strip()), " (resumed)"
        else:
            s, said_so = open_session(g, session, now, role, seats)
        sessions.ack(g, s["id"])  # what start shows is the store as it is now: later changes by others are news
        leavings.ask(g, there, s["id"], now)
        if said.strip() or not goes_on:
            workqueue.put(g, lane="session", session=s["id"], kind="card", ref=workqueue.INTAKE,
                          text=said.strip()[:workqueue.MAX_TEXT], mandatory=True, why="the user wrote", now=now)
        first = workqueue.take(g, s["id"], "", now)
        have = workqueue.have(g, s["id"], now)
    from .query_api import PERSON, person

    who = person()
    return s["id"], "\n".join([f"SESSION {s['id']}{said_so}", *_store_notes(), *upkept, "",
                               *([f"PERSON (what the user said of themselves, topic {PERSON}; local-inference U64):", who, ""]
                                 if who else []),
                               *have, "", *board(g), "",
                               "IN HAND (taken for you; ack it when done):", first])


def over(session: str) -> bool:
    """Whether the session is over (or not known): an agent's block reads it to see that its conversation went on."""
    s = sessions.known(G(), session, STORE)
    return s is None or s["closed"] is not None


# ── naming and finding ───────────────────────────────────────────────────

def _topic(g: Graph, ref: str) -> dict[str, Any]:
    """A topic by its id or its name."""
    if E := naming.topic(g, ref):
        return g.node(E)
    raise WorkError(f"REFUSED: no topic {(ref or '').strip()!r}.{naming.offer(naming.topics_near(g, ref or ''))} start lists the "
                    "topics (id and name); entry_node(title) makes one. Nothing was written.")


def resolve(g: Graph, ref: str, topic: str = "") -> str:
    """A node by its id, by `<topic>/<short name>`, or by its short name in `topic` (naming.py)."""
    if found := naming.find(g, ref, topic):
        return found
    raise WorkError(f"REFUSED: {naming.lacking(g, ref)} A node is named by its id (n:…), by <topic>/<short name>, or by its "
                    "short name in the topic of this call. Nothing was written.")


def _name(g: Graph, node: str) -> str:
    """What a node is called in a result: its short name, else its id."""
    n = g.get_node(node)
    return (n["attrs"].get("rid") if n else "") or node


def _next_name(g: Graph, E: str, letter: str) -> str:
    """The next short name of this letter in the topic: past every name it routes, and past every name of a
    statement disposed of from it (names_top, upkeep.py), so a name is never given to a second node."""
    top = int((g.node(E)["attrs"].get("names_top") or {}).get(letter) or 0)
    for a, rid in g.db.execute("SELECT e.attrs, json_extract(n.attrs, '$.rid') FROM k_edges e JOIN k_nodes n ON n.id = e.dst"
                               " WHERE e.src = ? AND e.type = 'ref'", (E,)):
        for name in (json.loads(a or "{}").get("label") or "", rid or ""):  # the route's label, the node's own name
            m = re.fullmatch(re.escape(letter) + r"(\d+)", name)
            top = max(top, int(m.group(1))) if m else top
    return f"{letter}{top + 1}"


def _topics_of(g: Graph, node: str) -> list[str]:
    return [r[0] for r in g.db.execute(
        "SELECT e.src FROM k_edges e JOIN k_nodes t ON t.id = e.src AND t.type = 'entry' WHERE e.dst = ? AND e.type = 'ref'"
        " ORDER BY e.clock", (node,))]


def _touch(g: Graph, s: dict[str, Any], node: str, topics: list[str] | None = None) -> None:
    """The session changed this node. A topic counts the sessions that worked in it (its review is due by them)."""
    sn = _snode(s["id"])
    scopes.touch(g, sn, node, actor=ACTOR)
    for E in topics if topics is not None else _topics_of(g, node):
        if E == node or g.edges(src=sn, type_="touched", dst=E):
            continue
        scopes.touch(g, sn, E, actor=ACTOR)
        a = g.node(E)["attrs"]
        g.update_node(E, actor="kernel", validate=False,
                      attrs={"sessions": int(a.get("sessions") or 0) + 1, "reviewed": int(a.get("reviewed") or 0)})


def _state(g: Graph, type_: str, status: str) -> str:
    k = key(status)
    declared = work.TYPES[type_][2] if type_ in work.TYPES else work.DOC_ROLES
    if k not in declared:
        raise WorkError(f"REFUSED: {status!r} is not a state of {'an' if type_[:1] in 'aeiou' else 'a'} {type_}: one of {', '.join(declared)} "
                        "(a note may follow it: 'blocked: user'). Nothing was written.")
    return k


def _default_state(type_: str, by: str) -> str:
    states = work.TYPES[type_][2] if type_ in work.TYPES else work.DOC_ROLES
    if by.lower().startswith(("user", "entailed")) and states[0] == "proposed":
        return states[1]  # what the user states, or what follows from it, stands: on, confirmed, established
    return states[0]


# ── the writes ───────────────────────────────────────────────────────────

class _Changed(Exception):
    """Another session changed this node since the writing session read it."""

    def __init__(self, node: str):
        self.node = node


def _claim(g: Graph, s: dict[str, Any], node: str) -> None:
    try:
        sessions.claim(g, s, [node])
    except sessions.Conflict:
        raise _Changed(node) from None


def _rereads(fn: Any) -> Any:
    """A write that meets another session's change is refused with what the node says now, and that
    reading counts: the same call, repeated with it in view, goes through."""

    @functools.wraps(fn)
    def run(session: str, *args: Any, **kwargs: Any) -> str:
        try:
            return fn(session, *args, **kwargs)
        except _Changed as e:
            g = G()
            n = g.get_node(e.node)
            sessions.ack(g, session, [e.node])
            now = f"[{n['attrs'].get('status') or n['state']}] {(n['content'] or '')[:200]}" if n else "(gone)"
            raise WorkError(f"CONFLICT: another session changed {_name(g, e.node)} ({e.node}) since this one read it. "
                            f"It now reads: {now} Decide again with that in view, then repeat the call. "
                            "Nothing was written.") from None

    return run


def add(
    session: Annotated[str, Field(description="The session start returned.")],
    type: Annotated[str, Field(description="directive (what the user is after: its intent, inferred) · criterion · reading (of a term, or one possible intent) · symbol · "
                                           "assumption · unknown · result (from outside) · object (a definition) · claim · "
                                           "approximation · parked · plan (a next action) · document")],
    text: Annotated[str, Field(description=f"The one statement, at most {MAX_TEXT} characters: {ONE}. For a document: its title or path.")],
    topic: Annotated[str, Field(description="The topic it is routed from: an entry's id or name (start lists them).")],
    basis: Annotated[list[str] | None, Field(description="The nodes it rests on: ids, or short names of this topic (E3), or <topic>/<short name>.")] = None,
    state: Annotated[str, Field(description="Its state; empty takes the type's first (what the user states or what follows from it: on, confirmed, established).")] = "",
    by: Annotated[str, Field(description="Whose statement: user · model · entailed(<what it follows from>). Empty: user for a directive, else model.")] = "",
    evidence: Annotated[str, Field(description=f"How it is known, at most {MAX_EVIDENCE} characters: the method and a locator (file:, chat:, a URL); for a model's proposal, 'closure: <what it was checked against>'.")] = "",
    parts: Annotated[list[str] | None, Field(description="The other pieces of what was said, one piece each: each becomes its own node of the same type, by, state and evidence, linked to the first (on), so the whole is read back by following the links.")] = None,
) -> str:
    """Add one node: one piece of information of one type, routed from one topic, resting on its basis. Refused
    when the text holds more than one piece or runs long: give the other pieces as parts, or write one node per
    piece and link them. Returns the node's short name in the topic and its id (and those of the parts)."""
    for p in parts or []:
        atom(p, "part")
    rid, nid, line = put(G(), session, type, text, topic, basis, state, by, evidence, gated=True)
    lines = [line]
    for p in parts or []:
        r2, n2, l2 = put(G(), session, type, p, topic, None, state, by, evidence, gated=True)
        link(session, n2, "on", nid)   # the convention for a split-off piece (sys-restatement 4)
        lines.append(f"{l2} · on {rid}")
    return "\n".join(lines)


def put(g: Graph, session: str, type: str, text: str, topic: str, basis: list[str] | None = None, state: str = "",
        by: str = "", evidence: str = "", *, dry: bool = False, gated: bool = False) -> tuple[str, str, str]:
    """add, on a given graph, for a command that writes a node as part of its own act (the plan that keeps a job's
    promise): the node's short name, its id, and add's line. dry: every refusal add would give, nothing written.
    gated: the gates apply (the add command); a command's own node (a job's plan) is not the model's statement."""
    type = (type or "").strip().lower()
    if type not in work.TYPES and type != work.DOCUMENT:
        raise WorkError(f"REFUSED: type is one of {', '.join(work.TYPES)}, {work.DOCUMENT}. Nothing was written.")
    text = atom(text)
    evidence = _short(evidence, "evidence", MAX_EVIDENCE)
    by = (by or ("user" if type == "directive" else "model")).strip()
    if not re.match(r"(user|model|entailed)\b", by.lower()):
        raise WorkError("REFUSED: by is user, model, or entailed(<what it follows from>). Nothing was written.")
    with g.tx():
        s = _session(g, session)
        E = _topic(g, topic)
        targets = [resolve(g, b, E["id"]) for b in basis or []]
        status = state.strip() or _default_state(type, by)
        k = _state(g, type, status)
        needs: list[tuple[str | None, str]] = []
        if gated:
            ctx = gates.context(g, "add", type=type, by=by, state=k, evidence=evidence, targets=targets,
                                topics=[E["id"]], sid=s["id"], text=text)
            needs = gates.needs(g, s, ctx | {"directive_write": type == "directive"})
        if dry:
            return "", "", ""
        rid = _next_name(g, E["id"], work.LETTER.get(type, work.DOC_LETTER))
        nid = "n:" + secrets.token_hex(16)
        sessions.claim(g, s, [nid])
        tname = E["attrs"].get("name") or ""
        attrs: dict[str, Any] = {"rid": rid, "status": status, "evidence": evidence, "clock": g.clock(),
                                 "xref": f"{tname}/{rid}" if tname else rid}
        if type == work.DOCUMENT:
            attrs |= {"label": text, "role": k, "sync_clock": 0}
        g.put_node(nid, type, actor=ACTOR, state=k, content=text, attrs=attrs, origin=by)
        g.link(E["id"], "ref", nid, actor=ACTOR, attrs={"label": rid})
        for t in dict.fromkeys(targets):
            g.link(nid, work.BASIS, t, actor=ACTOR)
        _touch(g, s, nid, [E["id"]])
        if gated and type == "directive":
            gates.wrote(g, s["id"], "directive", nid)
            needs.append((None, f"{gates.LOOK_UP}{rid} asks: lookup(<its situation>, session), then open the "
                                "one whose condition fits"))
        queued = workqueue.needs_to_items(g, s["id"], needs) if gated else []
        beside = workqueue.hold(g, s["id"], nid, E["id"]) if gated else ""
        if gated and by.lower().startswith("user"):  # a sample of what is written as the user's is reviewed (review.py)
            if (carried := workqueue.intake_of(g, s["id"])) is not None:  # the item that carried the message it came from
                workqueue.about(g, carried, [nid], "wrote")
            review.wrote(g, s["id"], nid, time.time())
    rests = f" · rests on {', '.join(_name(g, t) for t in dict.fromkeys(targets))}" if targets else ""
    hint = SOURCED_READING if gated and _sourced_reading(type, by, evidence) else ""
    return rid, nid, f"{rid} {nid} · {type} [{status}]{rests}" + beside + hint + workqueue.queued_note(queued)


SOURCED_READING = ("\n  NOTE: the model's reading of a file, sourced ('sourced: … file:'), is a result, not a premise: as an "
                   "assumption it waits for an adoption it will not get, and what rests on it rests on a proposal. "
                   "Write it as type result (and a premise of the model's own beside it, if there is one).")


def _sourced_reading(type: str, by: str, evidence: str) -> bool:
    """An assumption the model writes with 'sourced: … file:' evidence: a reading of code or a file, not a premise."""
    e = (evidence or "").lower()
    return type == "assumption" and (by or "").lower().startswith("model") and "sourced" in e and "file:" in e


def _dependents(g: Graph, node: str) -> list[str]:
    """The nodes that rest on this one and are still in use."""
    cls = _classes(g)
    out = []
    for i, type_, state in g.db.execute(
            "SELECT n.id, n.type, n.state FROM k_edges e JOIN k_nodes n ON n.id = e.src WHERE e.dst = ? AND e.type = ?"
            " ORDER BY n.created", (node, work.BASIS)):
        if state != "stale" and "finished" not in cls.get((type_, state), set()):
            out.append(f"{_name(g, i)} ({i})")
    return out


def set_field(
    session: Annotated[str, Field(description="The session start returned.")],
    node: Annotated[str, Field(description="The node: its id, or <topic>/<short name>.")],
    field: Annotated[str, Field(description=f"text (one statement, at most {MAX_TEXT} characters: {ONE}) · state · by · evidence (at most {MAX_EVIDENCE}: a method and a "
                                            f"locator); for a document also synced (the version it was brought to, at most {MAX_SYNCED}); for a topic: map (at most {MAX_MAP}) · question · reviewed.")],
    value: Annotated[str, Field(description="The new value, whole (it replaces the old one; the log keeps the history).")],
) -> str:
    """Replace one field of one node. state takes one of the type's states, optionally with a note
    ('blocked: user', 'superseded'). A new text, or a state that withdraws a node (superseded, refuted, false,
    off, stale), prints the nodes that rest on it: each still holds, is re-derived, set stale, or unlinked from it."""
    g = G()
    field = (field or "").strip().lower()
    with g.tx():
        s = _session(g, session)
        nid = resolve(g, node)
        n = g.node(nid)
        if n["type"] == "entry":
            ctx = gates.context(g, "set", type="entry", field=field, sid=s["id"])
        else:
            new = _state(g, n["type"], value) if field == "state" and (n["type"] in work.TYPES or n["type"] == work.DOCUMENT) else ""
            basis = [e["dst"] for e in g.edges(src=nid, type_=work.BASIS)] if field == "state" and n["type"] == "claim" else []
            ctx = gates.context(g, "set", type=n["type"], by=n.get("origin") or "", field=field, state=new, targets=basis,
                                topics=_topics_of(g, nid), node=n, sid=s["id"], text=value if field == "text" else "")
        ctx["directive_write"] = n["type"] == "directive"
        _claim(g, s, nid)
        needs = gates.needs(g, s, ctx)
        said = ""
        if n["type"] == "entry":
            if field == "map":
                g.update_node(nid, actor=ACTOR, attrs={"map": _short(value, "map", MAX_MAP) or None})
            elif field == "question":
                g.update_node(nid, actor=ACTOR, attrs={"question": atom(value, "question")})
            elif field == "reviewed":
                a = n["attrs"]
                g.update_node(nid, actor="kernel", validate=False, attrs={"reviewed": int(a.get("sessions") or 0)})
                g.log(ACTOR, f"review: {atom(value, 'the finding')}", nid)
            else:
                raise WorkError("REFUSED: a topic's fields are map, question and reviewed (its title: entry_node). "
                                "Nothing was written.")
            _touch(g, s, nid, [])
            return f"{n['attrs'].get('name') or nid}: {field} set" + workqueue.queued_note(
                workqueue.needs_to_items(g, s["id"], needs))
        row = n["type"] in work.TYPES or n["type"] == work.DOCUMENT
        if not row:
            raise WorkError(f"REFUSED: {nid} is a {n['type']}: set changes a statement node, a document or a topic. "
                            "Nothing was written.")
        stamp = {"clock": g.clock()}
        if field == "text":
            text = atom(value)
            before = near.taken_back(g, nid) if text != n["content"] else []
            g.update_node(nid, actor=ACTOR, content=text, attrs=stamp | ({"label": text} if n["type"] == work.DOCUMENT else {}))
            if text != n["content"] and (n.get("origin") or "").lower().startswith("user"):
                review.wrote(g, s["id"], nid, time.time())
            if deps := _dependents(g, nid):  # what rested on the old text is re-judged against the new one
                said = (" set\nRESTS ON IT: " + "; ".join(deps[:SHOWN]) + (f"; and {len(deps) - SHOWN} more" if len(deps) > SHOWN else "")
                        + "\n  each: still holds, re-derive it, set it stale, or unlink this basis")
        elif field == "state":
            k = _state(g, n["type"], value)
            g.update_node(nid, actor=ACTOR, state=k,
                          attrs=stamp | {"status": value.strip()} | ({"role": k} if n["type"] == work.DOCUMENT else {}))
            said = f": {n['state']} → {value.strip()}"
            if k in work.CLASSES["invalidating"] and (deps := _dependents(g, nid)):
                said += ("\nRESTS ON IT: " + "; ".join(deps[:SHOWN]) + (f"; and {len(deps) - SHOWN} more" if len(deps) > SHOWN else "")
                         + "\n  each: re-derive it, set it stale, or unlink this basis")
        elif field == "by":
            if not re.match(r"(user|model|entailed)\b", value.strip().lower()):
                raise WorkError("REFUSED: by is user, model, or entailed(<what it follows from>). Nothing was written.")
            g.update_node(nid, actor=ACTOR, origin=value.strip(), attrs=stamp)
        elif field == "evidence":
            g.update_node(nid, actor=ACTOR, attrs=stamp | {"evidence": _short(value, "evidence", MAX_EVIDENCE)})
        elif field == "synced" and n["type"] == work.DOCUMENT:
            g.update_node(nid, actor=ACTOR, attrs={"sync_clock": g.clock(), "plan": None,
                                                   "sha": _short(value, "synced", MAX_SYNCED) or None})
        else:
            raise WorkError("REFUSED: field is text, state, by or evidence (a document also takes synced). "
                            "Nothing was written.")
        if (field == "text" and ctx["other_writer"]) or (field == "state" and ctx["state"] in work.CLASSES["invalidating"]):
            if extra := gates.corrected(g, s["id"], n):  # a later session's correction of it is a repeat
                g.update_node(nid, actor="kernel", validate=False, attrs=extra)
        if field == "text" and n["type"] == "directive":
            gates.wrote(g, s["id"], "directive", nid)
        if field == "state" and n["type"] == "directive" and ctx["state"] in gates.FINISHED:
            gates.wrote(g, s["id"], "finished", nid)  # end asks for its check line where the topic's frame has one
        _touch(g, s, nid)
        queued = workqueue.needs_to_items(g, s["id"], needs)
        beside = workqueue.hold(g, s["id"], nid, next(iter(_topics_of(g, nid)), ""), before) if field == "text" and text != n["content"] else ""
    return f"{_name(g, nid)} {field}{said or ' set'}" + beside + workqueue.queued_note(queued)


set_field = _rereads(set_field)
set_field.__name__ = "set"  # the command's name; the function keeps Python's set usable in this module


def _ends(g: Graph, src: str, type: str, dst: str) -> tuple[str, str, str]:
    type = (type or "").strip().lower()
    if type not in LINKS:
        raise WorkError(f"REFUSED: type is one of {', '.join(LINKS)} (a topic's route is ref, a keyword is tag). "
                        "Nothing was written.")
    a, b = resolve(g, src), resolve(g, dst)
    if a == b:
        raise WorkError("REFUSED: a node is not linked to itself. Nothing was written.")
    return a, type, b


def link(
    session: Annotated[str, Field(description="The session start returned.")],
    src: Annotated[str, Field(description="The node the link leaves: its id, or <topic>/<short name>.")],
    type: Annotated[str, Field(description="basis (src rests on dst) · on (a plan or directive works on dst) · "
                                           "replaces (src stands in place of dst) · same · contradicts · narrows · apart (what the two are to "
                                           "each other, held side by side) · member · of · under · "
                                           "awaits (a plan waits for dst, a job, to end)")],
    dst: Annotated[str, Field(description="The node the link reaches.")],
) -> str:
    """Make one link between two nodes. basis is the only link a check follows: a node rests on what it
    names there and on nothing else."""
    g = G()
    with g.tx():
        s = _session(g, session)
        a, t, b = _ends(g, src, type, dst)
        n = g.node(a)
        needs = gates.needs(g, s, gates.context(g, "link", type=n["type"], by=n.get("origin") or "",
                                                state=n.get("state") or "", targets=[b] if t == work.BASIS else [],
                                                topics=_topics_of(g, a), sid=s["id"]))
        _claim(g, s, a)
        g.link(a, t, b, actor=ACTOR)
        _touch(g, s, a)
        queued = workqueue.needs_to_items(g, s["id"], needs)
    return f"{_name(g, a)} {t} {_name(g, b)}" + workqueue.queued_note(queued)


def unlink(
    session: Annotated[str, Field(description="The session start returned.")],
    src: Annotated[str, Field(description="The node the link leaves.")],
    type: Annotated[str, Field(description="basis · on · replaces · same · contradicts · narrows · apart · member · of · under · awaits")],
    dst: Annotated[str, Field(description="The node the link reaches.")],
) -> str:
    """Take one link away. Both nodes stay."""
    g = G()
    with g.tx():
        s = _session(g, session)
        a, t, b = _ends(g, src, type, dst)
        _claim(g, s, a)
        if not g.unlink(a, t, b, actor=ACTOR):
            raise WorkError(f"REFUSED: no {t} link {_name(g, a)} → {_name(g, b)}. Nothing was written.")
        _touch(g, s, a)
    return f"{_name(g, a)} no longer {t} {_name(g, b)}"


def carry(
    session: Annotated[str, Field(description="The session start returned.")],
    node: Annotated[str, Field(description="The open directive: its id, or <topic>/<short name>.")],
    why: Annotated[str, Field(description="Why it stays open past this session: one statement.")],
) -> str:
    """Keep one open directive open past this session, with the reason. end asks for this, or for a change
    of the directive, for every open directive of the topics the session worked in."""
    g = G()
    why = atom(why, "why")
    with g.tx():
        s = _session(g, session)
        nid = resolve(g, node)
        n = g.node(nid)
        if n["type"] != "directive" or n["state"] not in work.CLASSES["u_open"]:
            raise WorkError(f"REFUSED: {_name(g, nid)} is a {n['type']} [{n['state']}]: only an open directive is carried. "
                            "Nothing was written.")
        scopes.carry(g, _snode(s["id"]), nid, why, actor=ACTOR)
        g.log(ACTOR, f"carry {_name(g, nid)}: {why}", nid)
    return f"{_name(g, nid)} carried: {why}"


def end(
    session: Annotated[str, Field(description="The session start returned.")],
    idle: Annotated[str, Field(description="Only when nodes were written and the user asked nothing: why.")] = "",
    fork: Annotated[str, Field(description="What becomes of this session's fork of /work: merge (into /work for everyone; "
                                           "the default) · keep (kept apart, merged or discarded later with fork()) · discard.")] = "merge",
) -> str:
    """Close the session when its process ends; one unused for 12 h is over by itself. It lets go of what it held and
    ends nothing else: its unfinished tasks stay in the queue for another session, its jobs go on, a review seat goes
    back. An error in a topic it worked in is queued there; its fork of /work is merged (or kept, or discarded) once its
    commands have ended."""
    g = G()
    with g.tx():
        s = _session(g, session)
        sn = _snode(s["id"])
        if idle.strip():
            g.update_node(sn, actor="kernel", validate=False, attrs={"idle": atom(idle, "idle")})
        left = [t for c, t in gates.needs(g, s, gates.context(g, "end", sid=s["id"])) if c is None]
        notes = [f.message for f in scopes.findings(g, sn) if f.severity in ("block", "warn")]
        touched = [e["dst"] for e in g.edges(src=sn, type_="touched")]
        errors: list[tuple[str, str]] = []
        for E in touched:
            n = g.get_node(E)
            if n is not None and n["type"] == "entry":
                name = n["attrs"].get("name") or E
                errors += [(E, f"{name}: {f.message}") for f in rules.evaluate(g, "check", E, "entry")
                           if f.severity == "block"]
        handed = []
        for t in left:
            i, new = workqueue.put(g, lane="user", kind="task", text=t, why=f"left by {s['id']} at end", priority=2.0)
            handed += [f"  {i} {t[:120]}"] if new else []
        for E, msg in errors:
            i, new = workqueue.put(g, lane="user", kind="task", text=f"fix: {msg}", why=f"found at {s['id']}'s end",
                                   topic=E, priority=2.0)
            handed += [f"  {i} fix: {msg[:120]}"] if new else []
        lines = workqueue.end_session(g, s["id"])
        scopes.close(g, sn, actor=ACTOR, expect=None)
        sessions.close(g, s["id"])
    changed = [f"{_name(g, i)} [{n['state']}]" for i in touched
               if (n := g.get_node(i)) is not None and n["type"] != "entry"]
    out = (f"ENDED {s['id']}: {_count(len(changed), 'node')} changed"
           + (": " + ", ".join(changed[:2 * SHOWN]) + (" …" if len(changed) > 2 * SHOWN else "") if changed else ""))
    if handed:
        out += "\nQUEUED FOR A LATER SESSION (shared lane):\n" + "\n".join(handed[:SHOWN])
    if lines:
        out += "\n" + "\n".join(lines)
    with g.tx():
        forked = _close_fork(g, s["id"], fork)
    if forked:
        out += "\n" + "\n".join(forked)
    if left_there := leavings.end(g, leavings.folder(graphs.hb().path), s["id"]):
        out += "\n" + "\n".join(left_there)
    if notes:
        out += "\nNOTED (nothing is held open by these):\n  " + "\n  ".join(list(dict.fromkeys(notes))[:SHOWN])
    return out


# ── a topic, read ────────────────────────────────────────────────────────

def topic_view(g: Graph, E: str) -> list[str]:
    """What is open in a topic and what is wrong in it: its open directives and live plans (each with its
    first words), what is to re-judge, the other things its rules list, and its check."""
    cls = _classes(g)
    lists: dict[str, list[str]] = {"directive": [], "plan": [], "rejudge": []}
    total = 0
    for dst, a, type_, state, content, attrs in g.db.execute(
            "SELECT e.dst, e.attrs, n.type, n.state, n.content, n.attrs FROM k_edges e JOIN k_nodes n ON n.id = e.dst"
            " WHERE e.src = ? AND e.type = 'ref' AND n.type IN (SELECT type FROM k_type_class WHERE class = 'row')"
            " ORDER BY e.clock, n.created", (E,)):
        total += 1
        k = cls.get((type_, state), set())
        name = json.loads(a or "{}").get("label") or dst
        status = json.loads(attrs or "{}").get("status") or state
        head = (content or "").strip().splitlines()[0][:90] if (content or "").strip() else ""
        if type_ == "directive" and "u_open" in k:
            lists["directive"].append(f"  {name} [{status}] {head}  ({dst})")
        elif type_ == "plan" and "k_live" in k:
            lists["plan"].append(f"  {name} [{status}] {head}  ({dst})")
        elif type_ not in ("directive", "plan") and "rejudge" in k:
            lists["rejudge"].append(f"{name} [{state}]")
    out = []
    for kind, title in (("directive", "OPEN DIRECTIVES"), ("plan", "PLANS")):
        if lists[kind]:
            more = len(lists[kind]) - SHOWN
            out += [title] + lists[kind][-SHOWN:] + ([f"  and {more} older"] if more > 0 else [])
    if lists["rejudge"]:
        more = len(lists["rejudge"]) - 3 * SHOWN
        out.append(f"RE-JUDGE ({len(lists['rejudge'])}): " + ", ".join(lists["rejudge"][:3 * SHOWN])
                   + (f", and {more} more" if more > 0 else ""))
    listed = ("w_o_directive", "w_o_plan", "w_o_rejudge")
    out += [f.message for f in rules.evaluate(g, "obligation", E, "entry") if f.rule not in listed]
    try:
        found = rules.evaluate(g, "check", E, "entry")
    except KernelError as e:  # a rule over its budget: the topic is still read, and the view says what stopped
        out.append(f"CHECK: not done: {e}")
    else:
        errors = [f.message for f in found if f.severity == "block"]
        warns = [f.message for f in found if f.severity == "warn"]
        out.append(f"CHECK: {_count(len(errors), 'error')}, {_count(len(warns), 'warning')}")
        out += [f"  ERROR {m}" for m in errors[:SHOWN]] + [f"  WARN  {m}" for m in warns[:SHOWN]]
    out.append(f"NODES: {total} statements routed. refs(<this id>) lists them; "
               "query(\"SELECT id, type, state, head FROM rows WHERE topic = '<name>'\") reads many.")
    return out


link, unlink = _rereads(link), _rereads(unlink)


def _noted(fn: Any) -> Any:
    """A refused write is recorded for its session (gates: sys-refusal before the next write), then passed on. One
    that went through says what the session holds."""

    @functools.wraps(fn)
    def run(session: str, *args: Any, **kwargs: Any) -> str:
        try:
            out = fn(session, *args, **kwargs)
        except Exception as e:
            gates.refused(session, fn.__name__, str(e))
            raise
        return out if fn is _end_call else f"{out}\n{workqueue.have_line(G(), session.strip())}"

    return run


_end_call = end
add, set_field, link, unlink, carry, end = (_noted(f) for f in (add, set_field, link, unlink, carry, end))
READ_TOOLS: list[Any] = []
WRITE_TOOLS = [start, add, set_field, link, unlink, carry, end, *workqueue.TOOLS]
TOOLS = {f.__name__: f for f in WRITE_TOOLS}
