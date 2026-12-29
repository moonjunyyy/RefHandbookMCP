"""Review: a sample of what was written as the user's is checked by a panel of other conversations, like a pull request.

handbook-entry-graph U69 (the panel: two thesis, two antithesis, one expert), U68 (part of the shared work assigned,
mandatory: shared items are passed on and never taken), C7 (a verdict stands on a clause and the human turn), C8 (a few
small items a session), P15 (a sample, taken by the user's parallel chats). The numbers are to be tuned as it runs.

A write of a node by the user (add, or its text set) is sampled one in SAMPLE. A sampled write opens a case: a row in
the lane 'review' that no session draws on, holding the node and the conversation that wrote it, and one item per seat
of the panel. A session that opens is handed up to PER_SESSION of them, mandatory: never of a case its own conversation
wrote, never two seats of one case to one conversation. The expert's seat opens when the other seats have answered.

A seat answers by ack with its verdict: 'pass' or 'flag', 'clause: <a node of the topic, a node id or a card>' and
'turn: chat:<where the user said it>'. An ack that lacks one, or names a clause that is no node or card, keeps the item.
The expert's flag marks the node disputed and queues its correction for the conversation that wrote it (it comes back
to it when that conversation goes on). A review is no approval: a pass is 'nothing found to stop it', and what the user
said is changed only on their word. A seat left undone when its session ends goes back to be handed to another."""

from __future__ import annotations

import hashlib
import os
import re
from typing import Any

from . import graphs
from .kernel.graph import Graph

ENABLED = os.environ.get("RHB_REVIEW", "on").strip().lower() not in ("off", "0", "false", "no")
SAMPLE = 3        # one write in SAMPLE is reviewed
PER_SESSION = 3   # review items a session is handed at most when it opens
LANE = "review"   # the lane the cases and their unassigned seats wait in: no session draws on it
CASE = "review-case"
REF = "review:"   # a seat's ref: review:<role>
# The panel: its seats, in order; each role's focus, taken in turn by its seats. Tuned as it runs.
PANEL = (("thesis", 2), ("antithesis", 2), ("expert", 1))
FOCUS = {
    "thesis": ("Find the grounds that it says what the user said: the human turn its evidence locates "
               "(conversation_search, kind=conversation), and the clause of the topic it keeps.",),
    "antithesis": ("Find where it departs from the human turn by substitution: a reading, name, formula or frame of "
                   "the model's written as the user's line.",
                   "Find where it departs from the human turn by loss: a part of what the user said left out, or "
                   "several pieces packed into one node."),
    "expert": ("Read the other seats' verdicts (pop shows them) and the topic's frame (its bookmarked cards); decide.",),
}
VERDICT = re.compile(r"\b(pass|flag)\b", re.I)
CLAUSE = re.compile(r"clause:\s*([^\s·,;]+)", re.I)
TURN = re.compile(r"turn:\s*(chat\S*\s*\S+)", re.I)
SAY = ("ack(item, response='pass | flag · clause: <the node or card it is held to> · turn: chat:<where the user said "
       "it> · <why, in a line>')")


def _conversation(g: Graph, sid: str) -> str:
    r = g.db.execute("SELECT id, label FROM k_sessions WHERE id = ?", (sid,)).fetchone()
    return ((r[1] or "") or r[0]) if r else ""


def _sampled(nid: str, clock: int) -> bool:
    return int(hashlib.sha256(f"{nid}:{clock}".encode()).hexdigest(), 16) % max(1, SAMPLE) == 0


def _name(g: Graph, nid: str) -> str:
    n = g.get_node(nid)
    a = (n or {}).get("attrs") or {}
    return a.get("xref") or a.get("rid") or nid


def _topic(g: Graph, nid: str) -> str:
    r = g.db.execute("SELECT e.src FROM k_edges e JOIN k_nodes t ON t.id = e.src AND t.type = 'entry'"
                     " WHERE e.dst = ? AND e.type = 'ref' ORDER BY e.clock LIMIT 1", (nid,)).fetchone()
    return r[0] if r else ""


def wrote(g: Graph, sid: str, nid: str, now: float) -> int | None:
    """A node by the user was written (added, or its text set): one in SAMPLE opens a review case. Its id, or None."""
    from . import workqueue

    if not ENABLED or not sid:
        return None
    n = g.get_node(nid)
    if n is None or not (n.get("origin") or "").lower().startswith("user") or not _sampled(nid, g.clock()):
        return None
    workqueue.ensure(g)
    conv, name, topic = _conversation(g, sid), _name(g, nid), _topic(g, nid)
    case = g.db.execute("INSERT INTO k_queue (lane, session, kind, ref, text, why, topic, priority, mandatory, ready, created, state)"
                        " VALUES (?, '', ?, ?, ?, ?, ?, 1, 0, ?, ?, 'open')",
                        (LANE, CASE, nid, conv, f"written by {sid}", topic, now, now)).lastrowid
    for role, count in PANEL:
        for i in range(count):
            focus = FOCUS[role][i % len(FOCUS[role])]
            text = (f"Review {name} ({nid}), seat {role} {i + 1}: {focus} Then {SAY}. A pass is 'nothing found to stop "
                    "it', never an approval of what the user decides.")[:workqueue.MAX_TEXT]
            g.db.execute("INSERT INTO k_queue (lane, session, kind, ref, text, why, topic, priority, mandatory, ready, parent, created, state)"
                         " VALUES (?, '', 'task', ?, ?, ?, ?, 2, 1, ?, ?, ?, ?)",
                         (LANE, f"{REF}{role}", text, f"review case {case}", topic, now, case, now,
                          "held" if role == "expert" else "ready"))
    return int(case)


def assign(g: Graph, sid: str, now: float) -> list[str]:
    """A session opens: it is handed up to PER_SESSION seats of other conversations' cases, mandatory. Lines saying so."""
    from . import workqueue

    if not ENABLED:
        return []
    workqueue.ensure(g)
    conv = _conversation(g, sid)
    handed = []
    for r in g.db.execute("SELECT q.id, q.parent FROM k_queue q JOIN k_queue c ON c.id = q.parent"
                          " WHERE q.lane = ? AND q.state = 'ready' AND c.kind = ? AND c.state = 'open' AND c.text != ?"
                          " ORDER BY q.id", (LANE, CASE, conv)).fetchall():
        if len(handed) >= PER_SESSION:
            break
        if g.db.execute("SELECT 1 FROM k_queue WHERE parent = ? AND conversation = ?", (r[1], conv)).fetchone():
            continue  # one seat of a case to a conversation
        g.db.execute("UPDATE k_queue SET lane = 'session', session = ?, conversation = ?, ready = ? WHERE id = ?",
                     (sid, conv, now, r[0]))
        handed.append(r[0])
    return [f"REVIEW: {len(handed)} seat(s) of other conversations' review cases are this session's, mandatory "
            f"({', '.join(map(str, handed))})"] if handed else []


def give_back(g: Graph, row: dict[str, Any]) -> bool:
    """A session ends with a seat undone: it goes back to be handed to another conversation. Whether the row was one."""
    if not (row.get("ref") or "").startswith(REF):
        return False
    g.db.execute("UPDATE k_queue SET lane = ?, session = '', conversation = '', state = 'ready', lease_session = NULL,"
                 " lease_until = NULL WHERE id = ?", (LANE, row["id"]))
    return True


def _clause_is(g: Graph, nid: str, token: str) -> bool:
    """Whether the clause names something there is: a node id, a short name of the node's topic (or topic/short), a card."""
    from . import gates

    if token.startswith("n:"):
        return g.get_node(token) is not None
    if "/" in token:
        topic, _, rid = token.partition("/")
        r = g.db.execute("SELECT id FROM k_nodes WHERE type = 'entry' AND json_extract(attrs, '$.name') = ?", (topic,)).fetchone()
        return bool(r and gates._by_rid(g, r[0], rid))
    if any(gates._by_rid(g, E, token) for E in gates._entries_of(g, nid)):
        return True
    try:
        return graphs.hb().db.execute("SELECT 1 FROM entries WHERE id = ?", (token,)).fetchone() is not None
    except Exception:  # noqa: BLE001
        return False


def judged(g: Graph, row: dict[str, Any], response: str, now: float) -> tuple[bool, list[str]]:
    """The ack of a seat: (whether it is answered, lines). A verdict without its pointers keeps the item."""
    from . import workqueue

    text = response or ""
    v, c, t = VERDICT.search(text), CLAUSE.search(text), TURN.search(text)
    case = g.db.execute("SELECT * FROM k_queue WHERE id = ?", (row["parent"],)).fetchone()
    nid = case["ref"] if case else ""
    missing = [w for w, m in (("pass or flag", v), ("clause: <node or card>", c), ("turn: chat:<where>", t)) if not m]
    if not missing and not _clause_is(g, nid, c.group(1)):
        missing = [f"a clause that is a node or a card ({c.group(1)!r} is neither)"]
    if missing:
        return False, [f"  a verdict stands on its pointers: {', '.join(missing)} — {SAY}"]
    lines = [f"  verdict {v.group(1).lower()} on {_name(g, nid)}, held to {c.group(1)}"]
    if case is None:
        return True, lines
    role = row["ref"][len(REF):]
    if role != "expert":
        left = g.db.execute("SELECT count(*) FROM k_queue WHERE parent = ? AND ref != ? AND id != ? AND state NOT IN ('done', 'dropped')",
                            (case["id"], f"{REF}expert", row["id"])).fetchone()[0]
        if left == 0:
            g.db.execute("UPDATE k_queue SET state = 'ready' WHERE parent = ? AND ref = ? AND state = 'held'",
                         (case["id"], f"{REF}expert"))
            lines.append("  the other seats have answered: the expert's seat is open")
        return True, lines
    g.db.execute("UPDATE k_queue SET state = 'done', closed = ?, response = ? WHERE id = ?", (now, text[:300], case["id"]))
    if v.group(1).lower() == "flag":
        n = g.get_node(nid)
        if n is not None:
            g.update_node(nid, actor="kernel", attrs={"disputed": f"review case {case['id']}: {text[:200]}"}, validate=False)
        i = g.db.execute("INSERT INTO k_queue (lane, session, kind, ref, text, why, topic, priority, mandatory, ready, created, conversation)"
                         " VALUES ('user', '', 'task', '', ?, ?, ?, 3, 0, ?, ?, ?)",
                         (f"Review case {case['id']} flagged {_name(g, nid)}: {text[:300]} — correct it by the clause, or "
                          "put the dispute to the user"[:workqueue.MAX_TEXT], f"review case {case['id']}", case["topic"],
                          now, now, case["text"])).lastrowid
        lines.append(f"  the expert flagged it: {_name(g, nid)} is disputed, its correction queued ({i}) for the conversation "
                     "that wrote it")
    return True, lines
