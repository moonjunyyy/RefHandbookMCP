"""Gates: the steps of the procedure that were left to the model's will, refused by the server instead.

start's PROCEDURE and SIGNALS and the cards say what to read before what to write. A model that calls the
procedure and still lets its first reaction decide the output skips them, and nothing stopped it (2026-12-18:
sessions graded another AI's draft line by line without the card that covers exactly that, and only the
user's correction brought the card in; a better keyword on the card did not help, since it was never looked
up). So every step whose occasion the server can see is a gate here: the write that needs it is refused, with
what to read, until the session has read it.

What the server sees is the session's own calls. Every write names the session; the reads that the gates
count name it too (lookup, open_entry, open_node, refs, tree, query take `session`), and each such read is
recorded. The gates, in the order a refusal lists them:

  refusal    after a write of the session was refused, sys-refusal is opened before its next write.
  offers     every lookup the session made is settled: one of the cards it offered was opened, or sys-no-card.
  lookup     after the session wrote a directive (added one, or changed one's text), its next other write
             waits for a lookup: the card for what was asked is looked for before acting on it.
  cards      a write that is a card's occasion waits for that card, opened once in the session (CARDS).
  frame      a model statement in a topic waits until the session has read the topic (open_node, refs or tree)
             and opened sys-enter and every card the topic bookmarks (its frame: map, where things are).
  document   a verdict on a claim that rests on a document waits for a reading in the topic that rests on it:
             what the document says is read in the topic's frame before anything in it is judged.
  topic      entry_node making a topic whose words overlap an existing topic's is refused unless it says why
             the work is not that topic's (why_new).
  absence    a model statement (claim, assumption, result, object) that says something is missing, unproven or
             unusable (ABSENCE) waits for sys-absence, a query in the session, and an evidence that names the
             failed calls ('not found: …'): an absence is never written from what was not searched.
  check      end, after the session finished a directive (answered, done) in a topic whose frame holds a card
             tagged 'check', waits for that directive's check line: 'check: …' in its evidence, every node it
             cites one the session read (open_node, refs, tree, or a query whose result held its nid).

What the server cannot see (what the user said, a draft not yet written) stays with the cards and the model:
no gate pretends to judge it. A card the store does not hold is never required. Every gate is a refusal that
says what to read, never an exception; RHB_GATES=off turns them all off (an emergency switch)."""

from __future__ import annotations

import os
import re
import time
from collections.abc import Callable, Iterable
from typing import Any

from . import graphs
from .kernel import sessions
from .kernel.graph import Graph
from .kernel.packages import work
from .store import HandbookError

ENABLED = os.environ.get("RHB_GATES", "on").strip().lower() not in ("off", "0", "false", "no")
STORE = "store"  # the scope a conversation's session works on (work_api.STORE)

NO_CARD = "sys-no-card"
REFUSAL = "sys-refusal"
ENTER = "sys-enter"
DECIDED = {"true", "false", "supports", "contradicts", "inconclusive"}  # a verdict on a claim
NEEDS_BASIS = {"claim", "reading", "object", "symbol", "approximation"}  # a model statement of these rests on something
FRAMED = set(work.TYPES) - {"directive", "plan", "parked"}  # what a model writes as the topic's knowledge
ABSENT = "sys-absence"
ABSENT_TYPES = {"claim", "assumption", "result", "object"}  # a model statement of absence is one of these
# what a model statement says when it claims a lack: a gap, no proof, unusable because equivalent to an open problem
ABSENCE = re.compile(r"빈 고리|빈 자리|빈 곳|미증명|증명 안 됨|증명되지 않|증명이 없|증명할 수 없|빠진 고리|빠져 있|더 필요하"  # i18n: data
                     r"|열린 문제|동치라서|동치이므로|동치여서|\bgap\b|\bunproven\b|missing link|not (?:yet )?proven"  # i18n: data
                     r"|cannot be (?:proven|shown|used)|no proof|open problem", re.I)
CHECK_TAG = "check"  # a card so tagged in a topic's frame: a finished directive there carries a check line
FINISHED = {"answered", "done"}  # the states in which a directive is finished
RANGE = 50  # how many names a cited range (H105–H107) expands to at most
_NODE = re.compile(r"n:[0-9a-f]{32}")
_RID = re.compile(r"(?<![A-Za-z0-9_/])(?:([a-z][a-z0-9-]*)/)?([A-Z]{1,2})(\d+)(?:\s*[–-]\s*(?:[A-Z]{1,2})?(\d+))?(?![A-Za-z0-9])")

_TABLE = ("CREATE TABLE IF NOT EXISTS k_session_events (id INTEGER PRIMARY KEY AUTOINCREMENT, session TEXT NOT NULL,"
          " kind TEXT NOT NULL, target TEXT NOT NULL DEFAULT '', ref INTEGER, at REAL NOT NULL)")
_INDEX = "CREATE INDEX IF NOT EXISTS k_session_events_sk ON k_session_events (session, kind, target)"


class GateRefused(HandbookError):
    """A write the session has not read for. Its text lists what to read; nothing was written."""


# ── the record of what a session read ────────────────────────────────────

def _ensure(g: Graph) -> None:
    g.db.execute(_TABLE)
    g.db.execute(_INDEX)


def _record(g: Graph, sid: str, kind: str, target: str = "", ref: int | None = None) -> int:
    cur = g.db.execute("INSERT INTO k_session_events (session, kind, target, ref, at) VALUES (?, ?, ?, ?, ?)",
                       (sid, kind, target, ref, time.time()))
    return int(cur.lastrowid)


def _last(g: Graph, sid: str, kind: str) -> int:
    r = g.db.execute("SELECT max(id) FROM k_session_events WHERE session = ? AND kind = ?", (sid, kind)).fetchone()
    return int(r[0] or 0)


def opened(g: Graph, sid: str, card: str, after: int = 0) -> bool:
    """Whether the session opened this card (after the event `after`)."""
    return g.db.execute("SELECT 1 FROM k_session_events WHERE session = ? AND kind = 'card' AND target = ? AND id > ?",
                        (sid, card, after)).fetchone() is not None


def _read(g: Graph, sid: str, node: str) -> bool:
    return g.db.execute("SELECT 1 FROM k_session_events WHERE session = ? AND kind = 'read' AND target = ?",
                        (sid, node)).fetchone() is not None


def note(session: str, kind: str, target: str = "", offers: Iterable[str] = (), reads: Iterable[str] = ()) -> None:
    """A read that names its session: the session must be open; the read is recorded (a lookup with the cards
    it offered; a query with the nodes its result held, each a read). A read that names no session is not
    recorded, and counts for no gate."""
    sid = (session or "").strip()
    if not sid:
        return
    g = graphs.G()
    with g.tx():
        try:
            sessions.get(g, sid, STORE)
        except sessions.SessionError:
            raise HandbookError(f"REFUSED: no open session {sid!r}: pass the session start returned (a read that names "
                                "its session counts for the gates of the session's writes). Nothing was read.") from None
        _ensure(g)
        rid = _record(g, sid, kind, target[:300])
        for card in dict.fromkeys(offers):
            _record(g, sid, "offer", card, rid)
        for node in dict.fromkeys(reads):
            _record(g, sid, "read", node, rid)
        g.db.execute("UPDATE k_sessions SET active = ? WHERE id = ?", (time.time(), sid))


def wrote(g: Graph, sid: str, kind: str, target: str) -> None:
    """A write the gates order by: 'directive' (a directive added, or its text changed)."""
    _ensure(g)
    _record(g, sid, kind, target)


def refused(session: str, command: str) -> None:
    """A write of the session was refused: its next write waits for sys-refusal. Never raises: recording a
    refusal must not hide the refusal it records."""
    sid = (session or "").strip()
    if not sid or not ENABLED:
        return
    try:
        g = graphs.G()
        with g.tx():
            if g.db.execute("SELECT 1 FROM k_sessions WHERE id = ? AND closed IS NULL", (sid,)).fetchone() is None:
                return
            _ensure(g)
            _record(g, sid, "refused", command)
    except Exception:  # noqa: BLE001 — the refusal itself is what the caller must see
        return


# ── what a write needs ───────────────────────────────────────────────────

def _model(n: dict[str, Any] | None) -> bool:
    return bool(n) and (n.get("origin") or "").lower().startswith("model")


def _not_basis(n: dict[str, Any]) -> bool:
    return n.get("state") in work.CLASSES["not_basis"]


# (card, the occasion as the refusal says it, the test of a write's context). Each is opened once a session.
CARDS: list[tuple[str, str, Callable[[dict[str, Any]], bool]]] = [
    ("sys-intent", "this writes what the user is after or said",
     lambda c: c["op"] == "add" and (c["type"] == "directive" or c["by"].startswith("user"))),
    ("sys-origin", "this sets whose statement a node is",
     lambda c: (c["op"] == "add" and c["type"] != "directive" and not c["by"].startswith("model"))
     or (c["op"] == "set" and c["field"] == "by")),
    ("sys-restatement", "this changes what a directive says (said again, narrowed, made more specific)",
     lambda c: c["op"] == "set" and c["field"] == "text" and c["type"] == "directive"),
    ("sys-correction", "this changes a node another session wrote, or withdraws one",
     lambda c: c["op"] == "set" and ((c["field"] == "text" and c["other_writer"])
                                     or (c["field"] == "state" and c["state"] in work.CLASSES["invalidating"]))),
    ("sys-repeated-correction", "this corrects a node an earlier session already corrected",
     lambda c: c["op"] == "set" and c["corrected_before"]),
    ("sys-ungrounded", "this rests on a node the model wrote or one whose state rules it out, or is a model statement "
                       "with no basis",
     lambda c: (c["op"] in ("add", "link") and any(_model(t) or _not_basis(t) for t in c["targets"]))
     or (c["op"] == "add" and c["by"].startswith("model") and not c["targets"] and c["type"] in NEEDS_BASIS)),
    ("sys-types", "this chooses a node's type and state", lambda c: c["op"] == "add"),
    ("sys-use", "this rests a node on another", lambda c: c["op"] in ("add", "link") and bool(c["targets"])),
    ("sys-evidence", "this writes a node's evidence",
     lambda c: (c["op"] == "add" and bool(c["evidence"])) or (c["op"] == "set" and c["field"] == "evidence")),
    ("sys-premises", "this adds a premise", lambda c: c["op"] == "add" and c["type"] == "assumption"),
    ("sys-define", "this defines an object", lambda c: c["op"] == "add" and c["type"] == "object"),
    ("sys-reading", "this adds a reading (of a term, or of what the user is after)",
     lambda c: c["op"] == "add" and c["type"] == "reading"),
    ("sys-approximation", "this adds an approximation", lambda c: c["op"] == "add" and c["type"] == "approximation"),
    ("sys-document", "this adds a document", lambda c: c["op"] == "add" and c["type"] == work.DOCUMENT),
    ("sys-verify", "this decides a claim true or false",
     lambda c: c["type"] == "claim" and c["state"] in ("true", "false") and (c["op"] == "add" or c["field"] == "state")),
    ("sys-map", "this writes a topic's map", lambda c: c["op"] == "set" and c["field"] == "map"),
]


def _cards() -> set[str]:
    """The cards the store holds: a gate never requires one that is not there."""
    hb = graphs.hb()
    try:
        return {r[0] for r in hb.db.execute("SELECT id FROM entries")}
    except Exception:  # noqa: BLE001 — a store without cards requires none
        return set()


def _frame(g: Graph, E: str) -> list[str]:
    """The cards a topic bookmarks: its frame (map, where things are, the procedure it follows)."""
    out = []
    for e in g.edges(src=E, type_="ref"):
        if e["dst"].startswith("card:") and (e["attrs"] or {}).get("bookmark"):
            out.append(e["dst"][len("card:"):])
    return out


def _reading_on(g: Graph, E: str, doc: str) -> bool:
    """Whether the topic routes to a reading, not withdrawn, that rests on the document."""
    withdrawn = tuple(work.CLASSES["withdrawn"])
    return g.db.execute(
        "SELECT 1 FROM k_edges r JOIN k_nodes n ON n.id = r.dst AND n.type = 'reading'"
        " JOIN k_edges b ON b.src = n.id AND b.type = ? AND b.dst = ?"
        f" WHERE r.src = ? AND r.type = 'ref' AND n.state NOT IN ({','.join('?' * len(withdrawn))})",
        (work.BASIS, doc, E, *withdrawn)).fetchone() is not None


# ── an absence claimed, a directive finished: what the server can see of the content ─────────

def _tagged(card: str, tag: str) -> bool:
    """Whether the store's card carries the tag."""
    try:
        return graphs.hb().db.execute("SELECT 1 FROM tags WHERE entry_id = ? AND tag = ?", (card, tag)).fetchone() is not None
    except Exception:  # noqa: BLE001 — a store without cards tags none
        return False


def _entries_of(g: Graph, node: str) -> list[str]:
    """The topics that route to the node."""
    return [r[0] for r in g.db.execute(
        "SELECT e.src FROM k_edges e JOIN k_nodes t ON t.id = e.src AND t.type = 'entry' WHERE e.dst = ? AND e.type = 'ref'"
        " ORDER BY e.clock", (node,))]


def _by_rid(g: Graph, E: str, rid: str) -> str | None:
    """The node the topic calls by this short name."""
    r = g.db.execute("SELECT dst FROM k_edges WHERE src = ? AND type = 'ref' AND json_extract(attrs, '$.label') = ?",
                     (E, rid)).fetchone()
    return r[0] if r else None


def cited(line: str) -> list[tuple[str, str | None, list[str]]]:
    """What a check line cites: (the token as written, the topic it names or None, the short names it expands to —
    a node id is its own single name). A range H105–H107 expands to each name; a range runs at most RANGE names."""
    out: list[tuple[str, str | None, list[str]]] = []
    for m in _NODE.finditer(line):
        out.append((m.group(0), None, [m.group(0)]))
    for m in _RID.finditer(line):
        topic, letters, a, b = m.group(1), m.group(2), int(m.group(3)), m.group(4)
        hi = int(b) if b else a
        if hi < a:
            a, hi = hi, a
        names = [f"{letters}{i}" for i in range(a, min(hi, a + RANGE - 1) + 1)]
        out.append((m.group(0), topic, names))
    return out


def _absence(g: Graph, sid: str, c: dict[str, Any], card: Callable[[str, str], None], need: list[str]) -> None:
    """A model statement that says something is missing, unproven or unusable waits for the absence card, a search
    of the record in this session, and an evidence that names the failed calls."""
    if c["op"] not in ("add", "set") or not c["by"].startswith("model") or c["type"] not in ABSENT_TYPES:
        return
    text = c.get("text") or ""
    if not text or not ABSENCE.search(text):
        return
    said = ABSENCE.search(text).group(0)
    card(ABSENT, f"this says something is missing, unproven or unusable ({said!r}): an absence is claimed only "
                 "behind a failed search")
    if g.db.execute("SELECT 1 FROM k_session_events WHERE session = ? AND kind = 'query'", (sid,)).fetchone() is None:
        need.append(f"query(<the topic's text, for what is said to be missing>, session={sid!r}) — {said!r} is an "
                    "absence claim: the record is searched in this session before one is written")
    ev = c.get("evidence") or ((c.get("node") or {}).get("attrs") or {}).get("evidence") or ""
    if "not found:" not in ev.lower():
        need.append(f"evidence 'not found: <the calls that failed>' — {said!r} is an absence claim: its evidence names "
                    "the search that failed (or, if it was found, the statement is not one of absence)")


def _finished(g: Graph, sid: str, need: list[str]) -> None:
    """A directive the session finished (answered, done) in a topic whose frame holds a card tagged CHECK_TAG carries
    its check line before end: 'check: …' in its evidence, every node it cites one the session read."""
    done = [r[0] for r in g.db.execute("SELECT DISTINCT target FROM k_session_events WHERE session = ? AND kind = 'finished'",
                                       (sid,))]
    for nid in done:
        n = g.get_node(nid)
        if n is None or n["type"] != "directive" or n["state"] not in FINISHED:
            continue
        Es = _entries_of(g, nid)
        cards = [f for E in Es for f in _frame(g, E) if _tagged(f, CHECK_TAG)]
        if not cards:
            continue
        label = (n["attrs"] or {}).get("rid") or nid
        ev = (n["attrs"] or {}).get("evidence") or ""
        m = re.search(r"check:(.*)", ev, re.S | re.I)
        if m is None:
            need.append(f"set({label!r}, 'evidence', '<its evidence> check: <retrieval: the node ids read, or not found: "
                        f"the calls> · <derivation> · <don\'t-lines> · <objections> · <stance>', session={sid!r}) — {label} was "
                        f"finished in a topic whose frame holds {cards[0]}: its check line is written before end")
            continue
        line = m.group(1)
        toks = cited(line)
        if not toks and "not found:" not in line.lower():
            need.append(f"{label}: its check line cites no node and names no failed call ('not found: <calls>'): the check "
                        "is not done until the line says what was read or what was searched for and not found")
            continue
        for tok, topic, names in toks:
            tops = Es
            if topic:
                r = g.db.execute("SELECT id FROM k_nodes WHERE type = 'entry' AND json_extract(attrs, '$.name') = ?",
                                 (topic,)).fetchone()
                tops = [r[0]] if r else []
            for name in names:
                target = name if name.startswith("n:") and g.get_node(name) is not None else None
                if target is None and not name.startswith("n:"):
                    target = next((x for E in tops if (x := _by_rid(g, E, name))), None)
                if target is None:
                    need.append(f"{label}: its check line names {tok} ({name}), which is no node of its topic — cite a node "
                                "id, a short name of the topic, or <topic>/<short name>")
                elif not _read(g, sid, target):
                    need.append(f"open_node({target!r}, session={sid!r}) — {label}'s check line cites {name}: a cited node "
                                "is one this session read (open_node, refs, tree, or a query whose result holds its nid)")


def context(g: Graph, op: str, *, type: str = "", by: str = "", field: str = "", state: str = "", evidence: str = "",
            targets: Iterable[str] = (), topics: Iterable[str] = (), node: dict[str, Any] | None = None,
            sid: str = "", text: str = "") -> dict[str, Any]:
    """What a write is, as the gates read it."""
    nodes = [n for t in dict.fromkeys(targets) if (n := g.get_node(t)) is not None]
    other = corrected = False
    if node is not None:
        w = sessions.last_writer(g, STORE, node["id"])
        other = w is not None and w != sid
        corrected = any(x != sid for x in (node.get("attrs") or {}).get("corrected_by") or [])
    return {"op": op, "type": type, "by": (by or "").strip().lower(), "field": field, "state": state,
            "evidence": evidence, "targets": nodes, "topics": list(topics), "node": node, "text": text,
            "other_writer": other, "corrected_before": corrected}


def check(g: Graph, s: dict[str, Any], c: dict[str, Any]) -> None:
    """Refuse the write unless the session has read what it needs. One refusal lists everything missing."""
    if not ENABLED:
        return
    _ensure(g)
    sid = s["id"]
    have = _cards()
    need: list[str] = []

    def card(cid: str, why: str, after: int = 0) -> None:
        if cid in have and not opened(g, sid, cid, after):
            need.append(f"open_entry({cid!r}, session={sid!r}) — {why}")

    if r := _last(g, sid, "refused"):
        card(REFUSAL, "a write of this session was refused: the card says what to do with a refusal", r)
    for lid, situation in g.db.execute("SELECT id, target FROM k_session_events WHERE session = ? AND kind = 'lookup'"
                                       " ORDER BY id", (sid,)).fetchall():
        offered = [x[0] for x in g.db.execute("SELECT target FROM k_session_events WHERE session = ? AND kind = 'offer'"
                                              " AND ref = ?", (sid, lid))]
        if not any(opened(g, sid, x, lid) for x in [*offered, NO_CARD]):
            said = ", ".join(offered[:5]) or "none"
            need.append(f"settle lookup({situation[:60]!r}): open the offered card whose condition fits ({said}), "
                        f"or {NO_CARD} if none fits — open_entry(id, session={sid!r})")
    if not c.get("directive_write") and (d := _last(g, sid, "directive")):
        if not g.db.execute("SELECT 1 FROM k_session_events WHERE session = ? AND kind = 'lookup' AND id > ?",
                            (sid, d)).fetchone():
            need.append(f"lookup(<what the user is after, as the situation>, session={sid!r}) — a directive was written "
                        "and no lookup followed: the card for it is looked for before acting")
    for cid, why, test in CARDS:
        try:
            hit = test(c)
        except (KeyError, TypeError):
            hit = False
        if hit:
            card(cid, why)
    _absence(g, sid, c, card, need)
    if c["op"] == "end":
        _finished(g, sid, need)
    if c["type"] in FRAMED and c["op"] in ("add", "set") and not c["by"].startswith(("user", "entailed")):
        for E in c["topics"][:1]:
            name = (g.node(E)["attrs"] or {}).get("name") or E
            if not _read(g, sid, E):
                need.append(f"refs({E!r}, order='bookmarked', session={sid!r}) or open_node({name!r}, session={sid!r}) "
                            f"— the topic is read before a statement is written in it")
            card(ENTER, "the topic is entered by its procedure before a statement is written in it")
            for f in _frame(g, E):
                card(f, f"the topic {name} bookmarks it: its frame is read before a statement is written in it")
    if c["type"] == "claim" and c["state"] in DECIDED:
        for t in c["targets"]:
            if t["type"] == work.DOCUMENT:
                for E in c["topics"][:1]:
                    if not _reading_on(g, E, t["id"]):
                        label = (t["attrs"] or {}).get("rid") or t["id"]
                        need.append(f"add(type='reading', basis=[{label!r}], …) in this topic first — a verdict on what "
                                    f"rests on the document {label} waits for a reading of what it says in the topic's "
                                    "frame")
    if need:
        if REFUSAL in have and not any(x.startswith(f"open_entry({REFUSAL!r}") for x in need):
            need.append(f"open_entry({REFUSAL!r}, session={sid!r}) — this refusal counts as one")
        raise GateRefused("REFUSED (gate): the session has not read what this write needs:\n  • " + "\n  • ".join(
            dict.fromkeys(need)) + "\nRead each (with session=), then repeat the call. Nothing was written.")


def corrected(g: Graph, sid: str, node: dict[str, Any]) -> dict[str, Any]:
    """The attrs that remember a correction of the node by this session (another session's later one is a repeat)."""
    seen = list((node.get("attrs") or {}).get("corrected_by") or [])
    return {"corrected_by": [*seen, sid][-8:]} if sid not in seen else {}


# ── a new topic ──────────────────────────────────────────────────────────

_WORD = re.compile(r"[0-9a-z\u0370-\u03ff\u3131-\u318e\uac00-\ud7a3]{2,}")
_PARTICLES = ("에서", "으로", "의", "을", "를", "은", "는", "이", "가", "과", "와", "로", "에", "도", "만")  # i18n: data (Korean particles stripped from words, not shown)
_STOP = {"the", "and", "of", "for", "with", "from", "into", "what", "where", "how", "its", "on", "in", "to", "a", "an",
         "topic", "work", "notes", "note", "그리고", "에서", "으로", "위한", "대한", "무엇", "어디", "정리", "검토"}  # i18n: data


def _words(text: str) -> set[str]:
    out = set()
    for w in _WORD.findall((text or "").lower()):
        for p in _PARTICLES:
            if len(w) > len(p) + 1 and w.endswith(p):
                w = w[: -len(p)]
                break
        if w not in _STOP:
            out.add(w)
    return out


def similar_topics(g: Graph, title: str, question: str = "", name: str = "") -> list[tuple[str, str, list[str]]]:
    """The topics whose words a new topic shares (at least two): (id, title, the shared words), most shared first."""
    mine = _words(f"{title} {question} {name.replace('-', ' ').replace('_', ' ')}")
    out = []
    for i, content, attrs in g.db.execute("SELECT id, content, attrs FROM k_nodes WHERE type = 'entry'"):
        a = (g.node(i)["attrs"] or {}) if attrs else {}
        theirs = _words(f"{content} {a.get('question') or ''} {(a.get('name') or '').replace('-', ' ')}")
        shared = sorted(mine & theirs)
        if len(shared) >= 2:
            out.append((i, (content or "").strip().splitlines()[0][:80] if (content or "").strip() else i, shared))
    return sorted(out, key=lambda x: -len(x[2]))[:5]
