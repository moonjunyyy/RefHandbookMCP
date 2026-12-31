"""The work queue: what the model does next is held by the server, not by the model's memory.

The model drives a procedure the way a pilot runs a checklist: it takes the next item (pop), does what the
item and its card say, and reports what it came to (ack), which hands it the item after. It never has to
remember what comes next, only to take it. The work an item opens is queued as it is reported (ack's queue) or
as it turns up (push): on what is seen, not on a feeling that something might be forgotten, which never comes.

What a flight deck's checklists do and this one does too (CAA CAP 676 and CAP 708; Degani and Wiener, NASA CR
177549): what is outstanding stays in view, with how far along it is (HAVE, at the end of every answer); an item
left for a more urgent one is on hold and shown as such, and comes back before the end; a response says the value,
not "checked"; what waits for a later phase is listed for it (at the reply).

    item     one thing to do: a card to follow (kind card), a task in words (task), or the intake of a
             user's message (the card sys-intake). It lives in a lane:
               session  this conversation's own items;
               user     shared by every session of the store (work handed on to a later one);
               wait     what only the user can settle: never popped, put to the user in the reply;
               upkeep   what the store no longer uses, offered for disposal (upkeep.py): a session takes the
                        ones of the topics it worked in, or any with pop(lane='upkeep').
    order    a mandatory item comes first, in the order it was queued (what a card requires, a branch's
             card, what a write needed and its session had not read). The rest go by their weight
                 k = priority · exp(−α · (now − ready)),   α = ln 2 / the lane's half-life,
             the largest first. Within a lane the order of two items never changes as time passes (their
             ratio holds no t); the decay orders a new item against old ones, and marks an item whose weight
             fell below FADE of its priority as faded: shown, never dropped without a word.
    pop      lease the next item to the session and return it with its card. A card that requires another
             the session has not read queues that one first (mandatory) and returns it instead.
    ack      the item is done (or dropped, or put back for later). For a card, `branch` names the steps
             whose IF held: the card each sends to (GO TO) is queued next, mandatory: only the branch taken
             is expanded, after the choice is made. ack returns the next item.
    job      a command that goes on past its call is a job, not an item: it starts when it is launched and ends when
             its process does, and no session's end touches it. The conversation that launched it watches it
             (k_job_watch); once it has ended, one item comes up in that conversation's session: read it back.
    lease    an item popped and never acked goes back to the queue when its lease runs out: nothing waits on
             a session that ended without saying so.

    near     a statement that was written, with the ones to hold it against (near.py): done when each of them has its
             word (same, contradicts, narrows, replaces, apart). A session that ends before that leaves it to the topic.

A write is never held up by the queue: what a write needed and its session had not read is queued instead,
mandatory, ahead of the rest (gates.needs); what the session reads by itself before its turn comes is then done
(gates.met), and not handed to it a second time."""

from __future__ import annotations

import math
import re
import time
from collections.abc import Callable
from typing import Annotated, Any

from pydantic import Field

from . import gates, graphs, near, render, reports, review
from .kernel import sessions
from .kernel.graph import Graph
from .kernel.packages.work import AWAITS
from .store import HandbookError

STORE = "store"  # the scope a conversation's session works on (work_api.STORE)
UPKEEP = "upkeep"
FEEDBACK = "feedback"  # not a lane of this store: the site's list of what stood in the way (reports.py)
REPORT = "report:"     # an item that is one of that list's: its ref, and what its ack answers
LANES = ("session", "user", "wait", UPKEEP)
SHARED = ("user", UPKEEP)  # the lanes every session of the store draws on
HALF_LIFE = {"session": 3600.0, "user": 3 * 86400.0, "wait": math.inf, UPKEEP: 7 * 86400.0}  # seconds
FADE = 0.05           # an item whose weight fell below this share of its priority is shown as faded
LEASE = 30 * 60.0     # how long a popped item stays with its session before it goes back
INTAKE = "sys-intake"  # the card a user's message is taken in by
DEPTH = 3             # how deep a popped card's requirements are followed
SHOWN = 8
RECORD_SHOWN = 40      # items a record of a session that is over lists
MAX_TEXT = 600        # a task's words: what to do, not the work itself
SAYS_NOTHING = {"", "ok", "okay", "done", "yes", "checked", "set", "완료", "확인", "네", "예", "함"}  # i18n: data

_TABLE = """CREATE TABLE IF NOT EXISTS k_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lane TEXT NOT NULL,
    session TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL,
    ref TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL DEFAULT '',
    why TEXT NOT NULL DEFAULT '',
    topic TEXT NOT NULL DEFAULT '',
    priority REAL NOT NULL DEFAULT 1.0,
    mandatory INTEGER NOT NULL DEFAULT 0,
    ready REAL NOT NULL,
    state TEXT NOT NULL DEFAULT 'ready',
    lease_session TEXT,
    lease_until REAL,
    parent INTEGER,
    response TEXT,
    created REAL NOT NULL,
    closed REAL)"""
_INDEX = "CREATE INDEX IF NOT EXISTS k_queue_open ON k_queue (state, lane, session)"
# the conversation an item is kept for (an item a session handed on, a correction for the conversation that wrote a node):
# a table of its own beside the queue's, so a queue made before it is read as it is
_CONVERSATIONS = "CREATE TABLE IF NOT EXISTS k_queue_conversation (item INTEGER PRIMARY KEY, conversation TEXT NOT NULL)"
_WATCH = ("CREATE TABLE IF NOT EXISTS k_job_watch (job TEXT PRIMARY KEY, conversation TEXT NOT NULL, what TEXT NOT NULL DEFAULT '',"
          " created REAL NOT NULL)")  # a job a conversation launched, until its read-back item comes up
# what an item is about, read by query as item_links (U87): 'on' — the nodes, cards or topics it was put for (push on=…);
# 'answers' — the item an answer given on the site answers (item:<id>); 'wrote' — a node written as the user's from it
_ABOUT = ("CREATE TABLE IF NOT EXISTS k_queue_about (item INTEGER NOT NULL, target TEXT NOT NULL, how TEXT NOT NULL DEFAULT 'on',"
          " PRIMARY KEY (item, target, how))")
ITEM = "item:"  # how an item is named as a link's target
OPEN = ("ready", "leased")
RUNNING = "running"   # a job's item while the job goes on: not to be taken, only said
ANSWER_WEIGHT = 4.0   # the person's answer is taken up before ordinary work
ANSWERED = f"take in the user's message (card {INTAKE})"  # what an answer given on the site is, to who takes it
JOB_WEIGHT = 2.0      # what has ended is read back before ordinary work, while it is still of use
# What a job came to, in words (cap_api sets it: the job's record is the sandbox's, the queue only holds its place).
job_says: Callable[[str], str] | None = None


class QueueError(HandbookError):
    """A call the caller can fix (an item that does not exist). A push is never one of these."""


def ensure(g: Graph) -> None:
    g.db.execute(_TABLE)
    g.db.execute(_INDEX)
    g.db.execute(_CONVERSATIONS)
    g.db.execute(_ABOUT)
    g.db.execute(_WATCH)


def about(g: Graph, item: int, targets: list[str], how: str = "on") -> None:
    """Links of an item to what it is about (k_queue_about): nodes, cards, topics, or another item (item:<id>)."""
    ensure(g)
    for t in dict.fromkeys(x for x in targets if x):
        g.db.execute("INSERT OR IGNORE INTO k_queue_about (item, target, how) VALUES (?, ?, ?)", (int(item), t, how))


def abouts(g: Graph, item: int, how: str = "on") -> list[str]:
    ensure(g)
    return [r[0] for r in g.db.execute("SELECT target FROM k_queue_about WHERE item = ? AND how = ? ORDER BY rowid",
                                       (int(item), how))]


def intake_of(g: Graph, sid: str) -> int | None:
    """The item that carried the user's latest message into this session: its intake (pop or start with said), or an
    answer given on the site that it took up. None when it has none."""
    ensure(g)
    r = g.db.execute("SELECT id FROM k_queue WHERE (session = ? OR lease_session = ?) AND parent IS NULL"
                     " AND ((kind = 'card' AND ref = ?) OR (kind = 'task' AND text LIKE ?)) ORDER BY id DESC LIMIT 1",
                     (sid, sid, INTAKE, ANSWERED.replace("%", "") + ":%")).fetchone()
    return int(r[0]) if r else None


def _on(g: Graph, refs: list[str] | None, topic: str) -> tuple[list[str], list[str]]:
    """What push's `on` names, as ids (a node by id or <topic>/<short name> or its short name in `topic`, a card:<id>, a
    topic by its name, an item:<id>), and the words it could not place."""
    from . import naming

    got, lost = [], []
    for x in refs or []:
        x = str(x or "").strip()
        if not x:
            continue
        if x.startswith((ITEM, "card:")) or g.get_node(x) is not None:
            got.append(x)
        elif found := naming.find(g, x, topic):
            got.append(found)
        elif r := g.db.execute("SELECT id FROM k_nodes WHERE type = 'entry' AND json_extract(attrs, '$.name') = ?", (x,)).fetchone():
            got.append(r[0])
        else:
            lost.append(x)
    return got, lost


def keep_for(g: Graph, item: int, conv: str) -> None:
    """The conversation an item is kept for: what it hands on comes back to it when it goes on ('' : none)."""
    if conv:
        g.db.execute("INSERT OR REPLACE INTO k_queue_conversation VALUES (?, ?)", (item, conv))
    else:
        g.db.execute("DELETE FROM k_queue_conversation WHERE item = ?", (item,))


def kept_for(g: Graph, item: int) -> str:
    r = g.db.execute("SELECT conversation FROM k_queue_conversation WHERE item = ?", (item,)).fetchone()
    return r[0] if r else ""


def take_back(g: Graph, conv: str, sid: str) -> int:
    """A conversation goes on in a new session: the tasks its earlier session left in the queue (end_session), not yet
    taken by another session, are its own again. How many came back."""
    ensure(g)
    if not conv:
        return 0
    return g.db.execute("UPDATE k_queue SET lane = 'session', session = ? WHERE lane = 'user' AND state IN ('ready', 'running')"
                               " AND id IN (SELECT item FROM k_queue_conversation WHERE conversation = ?)", (sid, conv)).rowcount


def alpha(lane: str) -> float:
    h = HALF_LIFE.get(lane, HALF_LIFE["session"])
    return 0.0 if math.isinf(h) else math.log(2) / h


def weight(row: dict[str, Any], now: float) -> float:
    """k = priority · exp(−α · (now − ready)); a mandatory item outweighs every other."""
    if row["mandatory"]:
        return math.inf
    return float(row["priority"]) * math.exp(-alpha(row["lane"]) * max(0.0, now - float(row["ready"])))


def faded(row: dict[str, Any], now: float) -> bool:
    return not row["mandatory"] and weight(row, now) < FADE * float(row["priority"])


def _rows(g: Graph, sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    cur = g.db.execute(sql, args)
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def get(g: Graph, item: int) -> dict[str, Any] | None:
    rows = _rows(g, "SELECT * FROM k_queue WHERE id = ?", (item,))
    return rows[0] if rows else None


def put(g: Graph, *, lane: str = "session", session: str = "", kind: str = "task", ref: str = "", text: str = "",
        why: str = "", priority: float = 1.0, mandatory: bool = False, parent: int | None = None, topic: str = "",
        now: float | None = None) -> tuple[int, bool]:
    """Queue one item: (its id, whether it is new). The same card or task with the same words, already open in
    the same place, is that item: queuing it again changes nothing (and a mandatory call makes it mandatory)."""
    ensure(g)
    now = time.time() if now is None else now
    lane = lane if lane in LANES else "session"
    sid = session if lane == "session" else ""
    same = _rows(g, "SELECT id, mandatory FROM k_queue WHERE state IN ('ready', 'leased') AND lane = ? AND session = ?"
                    " AND kind = ? AND ref = ? AND text = ?", (lane, sid, kind, ref, text))
    if same:
        if mandatory and not same[0]["mandatory"]:
            g.db.execute("UPDATE k_queue SET mandatory = 1 WHERE id = ?", (same[0]["id"],))
        return int(same[0]["id"]), False
    cur = g.db.execute(
        "INSERT INTO k_queue (lane, session, kind, ref, text, why, topic, priority, mandatory, ready, parent, created)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (lane, sid, kind, ref, text, why, topic, max(1e-6, float(priority)), int(bool(mandatory)), now, parent, now))
    return int(cur.lastrowid), True


def await_job(g: Graph, sid: str, jid: str, what: str, now: float | None = None) -> None:
    """A job that goes on past its call: the conversation of the session that launched it watches it. It is no item
    while it runs; once it has ended, its read-back comes up in the conversation's session (_come_in)."""
    ensure(g)
    now = time.time() if now is None else now
    own = g.db.execute("SELECT label FROM k_sessions WHERE id = ?", (sid,)).fetchone()
    g.db.execute("INSERT OR IGNORE INTO k_job_watch (job, conversation, what, created) VALUES (?, ?, ?, ?)",
                 (jid, (own[0] if own and own[0] else sid), what[:MAX_TEXT], now))


def watched(g: Graph, jid: str) -> bool:
    """Whether a conversation watches this job (it goes on, or ended and its read-back has not come up yet)."""
    ensure(g)
    return g.db.execute("SELECT 1 FROM k_job_watch WHERE job = ?", (jid,)).fetchone() is not None


def _watched(g: Graph, sid: str) -> list[dict[str, Any]]:
    """The jobs the conversation of this session launched and has not had back yet, as lines for HAVE (not items)."""
    own = g.db.execute("SELECT label FROM k_sessions WHERE id = ?", (sid,)).fetchone()
    conv = own[0] if own and own[0] else sid
    return [{"id": r["job"], "kind": "job", "ref": r["job"], "text": r["what"], "why": "", "mandatory": 0, "priority": JOB_WEIGHT,
             "lane": "session", "ready": r["created"]}
            for r in _rows(g, "SELECT * FROM k_job_watch WHERE conversation = ? ORDER BY created", (conv,))]


def job_item(g: Graph, jid: str) -> int | None:
    """The item a job stands in the queue as, while it is not done."""
    ensure(g)
    row = g.db.execute("SELECT id FROM k_queue WHERE kind = 'job' AND ref = ? AND state IN ('running', 'ready', 'leased')", (jid,)).fetchone()
    return int(row[0]) if row else None


def job_read(g: Graph, jid: str, said: str, now: float | None = None) -> None:
    """What a job came to has been read (job check): its item is done, and not handed out a second time."""
    ensure(g)
    g.db.execute("DELETE FROM k_job_watch WHERE job = ?", (jid,))
    g.db.execute("UPDATE k_queue SET state = 'done', closed = ?, response = ?, lease_session = NULL, lease_until = NULL"
                 " WHERE kind = 'job' AND ref = ? AND state IN ('running', 'ready', 'leased')", (time.time() if now is None else now, said, jid))


def _goes_on(g: Graph, jid: str) -> bool:
    return g.db.execute("SELECT 1 FROM k_nodes n JOIN k_state_class c ON c.type = n.type AND c.state = n.state AND c.class = 'live'"
                        " WHERE n.id = ?", (jid,)).fetchone() is not None


def _come_in(g: Graph, now: float) -> None:
    """The jobs that have ended since: each one's read-back is queued in the session of the conversation that launched
    it (its latest), and the watch ends. Items of the earlier kind (state running) come up as before."""
    for r in _rows(g, "SELECT * FROM k_job_watch"):
        if not _goes_on(g, r["job"]):
            sid = sessions.latest(g, STORE, r["conversation"]) or ""
            if sid and _session(g, sid) is None:
                sid = ""  # its session is over: the read-back stays in the queue for another (U96), its conversation first
            cur = g.db.execute("INSERT INTO k_queue (lane, session, kind, ref, text, why, topic, priority, mandatory, ready, created)"
                               " VALUES (?, ?, 'job', ?, ?, 'the job ended', '', ?, 0, ?, ?)",
                               ("session" if sid else "user", sid, r["job"], r["what"], JOB_WEIGHT, now, now))
            if not sid:
                keep_for(g, int(cur.lastrowid), r["conversation"])
            g.db.execute("DELETE FROM k_job_watch WHERE job = ?", (r["job"],))
    for r in _rows(g, "SELECT id, ref FROM k_queue WHERE state = 'running'"):
        if not _goes_on(g, r["ref"]):
            g.db.execute("UPDATE k_queue SET state = 'ready', ready = ? WHERE id = ?", (now, r["id"]))


def _release(g: Graph, now: float) -> None:
    """Leases that ran out: the item goes back, as it was. Jobs that ended: theirs come up."""
    _come_in(g, now)
    g.db.execute("UPDATE k_queue SET state = 'ready', lease_session = NULL, lease_until = NULL"
                 " WHERE state = 'leased' AND lease_until < ?", (now,))


def _met(g: Graph, sid: str, now: float) -> None:
    """What a write needed and the session has read since, without being handed it: done, and not handed to it again."""
    said = "read since: event "
    used = {int(r[0][len(said):]) for r in g.db.execute("SELECT response FROM k_queue WHERE session = ? AND response LIKE ?",
                                                        (sid, said + "%"))}
    for r in _rows(g, "SELECT * FROM k_queue WHERE state = 'ready' AND lane = 'session' AND session = ? AND mandatory = 1"
                      " AND parent IS NULL AND ref != ? ORDER BY id", (sid, INTAKE)):
        if (by := gates.met(g, sid, r, used)) is not None:
            used.add(by)
            g.db.execute("UPDATE k_queue SET state = 'done', closed = ?, response = ? WHERE id = ?", (now, f"{said}{by}", r["id"]))


def _touched_topics(g: Graph, sid: str) -> set[str]:
    sn = f"session:{sid}"
    out = set()
    for e in g.edges(src=sn, type_="touched"):
        n = g.get_node(e["dst"])
        if n is None:
            continue
        if n["type"] == "entry":
            out.add(e["dst"])
        else:
            out.update(r[0] for r in g.db.execute(
                "SELECT x.src FROM k_edges x JOIN k_nodes t ON t.id = x.src AND t.type = 'entry'"
                " WHERE x.dst = ? AND x.type = 'ref'", (e["dst"],)))
    return out


def visible(g: Graph, sid: str, lane: str = "") -> list[dict[str, Any]]:
    """The ready items this session may take: its own, the shared ones (user, upkeep) of the topics it worked in,
    and every mandatory one meant for it. lane='user' or 'upkeep' takes from that whole lane, 'feedback' from the
    reports it took."""
    own = _rows(g, "SELECT * FROM k_queue WHERE state = 'ready' AND lane = 'session' AND session = ?", (sid,))
    if lane == "session":
        return own
    if lane == FEEDBACK:  # the site's reports taken into this session: what was asked for, before its other items
        return [r for r in own if r["ref"].startswith(REPORT)]
    if lane in SHARED:
        return _rows(g, "SELECT * FROM k_queue WHERE state = 'ready' AND lane = ?", (lane,))
    shared = _rows(g, f"SELECT * FROM k_queue WHERE state = 'ready' AND lane IN ({','.join('?' * len(SHARED))})", SHARED)
    topics = _touched_topics(g, sid)
    return own + [r for r in shared if r["mandatory"] or (r["topic"] and r["topic"] in topics)]


def choose(rows: list[dict[str, Any]], now: float) -> dict[str, Any] | None:
    """Mandatory first, in the order queued; then the largest weight (ties: the older first)."""
    if not rows:
        return None
    return max(rows, key=lambda r: (r["mandatory"], -r["id"] if r["mandatory"] else weight(r, now), -r["id"]))


def _requires(hb: Any, card: str) -> list[str]:
    try:
        return [n["id"] for n in hb.neighbors(card) if n["label"] == "requires" and n["title"]]
    except Exception:  # noqa: BLE001 — a card the store does not hold requires nothing
        return []


def _expand(g: Graph, hb: Any, sid: str, pick: dict[str, Any], now: float) -> dict[str, Any]:
    """A card that requires a card this session has not read and has not queued: the required one is queued
    first (mandatory) and taken instead, as deep as DEPTH."""
    for _ in range(DEPTH):
        if pick["kind"] != "card":
            return pick
        need = [c for c in _requires(hb, pick["ref"]) if not gates.opened(g, sid, c)
                and not g.db.execute("SELECT 1 FROM k_queue WHERE state = 'done' AND kind = 'card' AND ref = ?"
                                     " AND (session = ? OR lane = 'user')", (c, sid)).fetchone()]
        if not need:
            return pick
        first = None
        for c in need:
            i, _new = put(g, lane="session", session=sid, kind="card", ref=c, mandatory=True, parent=pick["id"],
                          why=f"{pick['ref']} requires it", now=now)
            first = first or i
        pick = get(g, first) or pick
    return pick


def _lease(g: Graph, row: dict[str, Any], sid: str, now: float) -> None:
    g.db.execute("UPDATE k_queue SET state = 'leased', lease_session = ?, lease_until = ? WHERE id = ?",
                 (sid, now + LEASE, row["id"]))


def _head(row: dict[str, Any], now: float) -> str:
    w = weight(row, now)
    how = "mandatory" if row["mandatory"] else f"k {w:.2f} of {row['priority']:g}" + (" · faded" if faded(row, now) else "")
    return f"ITEM {row['id']} · {row['kind']}{' ' + row['ref'] if row['ref'] else ''} · {row['lane']} · {how}"


def _first(text: str | None) -> str:
    """The first line of a text ('' when it has none)."""
    return next(iter((text or "").strip().splitlines()), "")


def describe(row: dict[str, Any], now: float) -> str:
    """One line for a listing."""
    what = row["ref"] if row["kind"] == "card" else row["why"] if row["kind"] == near.KIND else _first(row["text"])[:90]
    return f"  {row['id']} [{'mandatory' if row['mandatory'] else f'{weight(row, now):.2f}'}] {row['kind']}: {what}" + (
        f"  — {row['why'][:80]}" if row["why"] and row["kind"] != near.KIND else "")


def show(g: Graph, hb: Any, row: dict[str, Any], sid: str, now: float) -> str:
    """What a popped item says: a card is shown whole (and counts as read), a task with the cards that fit it."""
    out = [_head(row, now)]
    if row["kind"] == near.KIND:
        others = near.unpack(row["text"])
        if (n := g.get_node(row["ref"])) is None:
            return "\n".join([*out, "the statement is gone: ack this item."])
        return "\n".join([*out, f"DO         {row['why']}", f"  {' '.join((n['content'] or '').split())}", "AGAINST", *near.lines(g, row["ref"], others),
                          "", f"DONE → {near.close(row['id'], g, row['ref'], others)}"])
    if row["why"]:
        out.append(f"WHY        {row['why']}")
    if row["text"] and row["kind"] != "card":
        out.append(f"DO         {row['text']}")
        if (row["ref"] or "").startswith(review.REF) and row["parent"]:  # a seat: what the user said on the site (SOURCE)
            case = g.db.execute("SELECT ref FROM k_queue WHERE id = ?", (row["parent"],)).fetchone()
            out += review.source(g, case["ref"]) if case else []
            if row["ref"] == f"{review.REF}expert":
                out += review.verdicts(g, row["parent"])
    elif row["text"]:
        out.append(f"FOR        {row['text']}")
    if row["kind"] == "card":
        try:
            e = hb.get_entry(row["ref"])
        except Exception:  # noqa: BLE001 — a card gone since it was queued: the item says so and is done with
            out.append(f"the card {row['ref']} is no longer in the store: ack this item (outcome='dropped').")
            return "\n".join(out)
        gates.note(sid, "card", e["id"])
        sends = [(n, it) for n, it in enumerate((i for i in e["items"] if i["kind"] == "step"), 1) if it.get("goto")]
        branches = [(n, it) for n, it in sends if it.get("when")]
        parts = [n for n, it in sends if not it.get("when")]
        out += ["", render.card(e, hb.neighbors(e["id"]))]
        if branches:
            out += ["", f"BRANCHES: steps {', '.join(str(n) for n, _ in branches)} — ack(item, branch='<the steps whose "
                        "IF held>'): only their cards are queued next."]
        if parts:
            out += ["", f"PARTS: steps {', '.join(map(str, parts))} — their cards are queued in this order when you ack this one."]
    elif row["kind"] == "job":
        out += ["", job_says(row["ref"]) if job_says else f"{row['ref']} has ended: job(action='check', id='{row['ref']}') says what it came to."]
    elif row["kind"] == "task":
        rows = hb.lookup(row["text"], 3) if row["text"] else []
        if rows:
            out += ["", "CARDS FOR IT (open the one whose condition fits: open_entry(id, session)):"]
            out += [f"  [{r['id']}] {r['title']} — {r['condition'][:120]}" for r in rows]
    out += ["", f"DONE → ack({row['id']}, response=<what it came to>, queue=[<each piece of work it opened>])"]
    return "\n".join(out)


# ── what a session holds ─────────────────────────────────────────────────

def held(g: Graph, sid: str, now: float) -> dict[str, Any]:
    """What the session has: the item in hand (the one taken last), those on hold, what is queued in the order it
    will come, what is kept for the reply, and how many of its items are done of how many."""
    # Reading only: this is the last line of every answer, said after the write's own transaction has ended, and a write
    # here would open another that nothing closes. An item whose lease ran out is read as waiting (take puts it back).
    ensure(g)
    hand = _rows(g, "SELECT * FROM k_queue WHERE state = 'leased' AND lease_session = ? AND lease_until >= ?"
                    " ORDER BY lease_until DESC, id DESC", (sid, now))
    ready = _rows(g, "SELECT * FROM k_queue WHERE (state = 'ready' OR (state = 'leased' AND lease_until < ?))"
                     " AND lane = 'session' AND session = ?", (now, sid))
    ready.sort(key=lambda r: (not r["mandatory"], r["id"] if r["mandatory"] else -weight(r, now), r["id"]))
    jobs = _rows(g, "SELECT * FROM k_queue WHERE state = 'running' AND lane = 'session' AND session = ? ORDER BY id", (sid,))
    jobs += _watched(g, sid)  # jobs, not items: said beside the queue
    ended = [r for r in jobs if not _goes_on(g, r["ref"])]  # ended since the queue was last taken from: their read-back is next
    ready = ended + ready
    wait = _rows(g, "SELECT * FROM k_queue WHERE state = 'ready' AND lane = 'wait' AND session = ? ORDER BY id", (sid,))
    done = g.db.execute("SELECT COUNT(*) FROM k_queue WHERE state IN ('done', 'dropped') AND session = ? AND lane = 'session'",
                        (sid,)).fetchone()[0]
    running = [r for r in jobs if r not in ended]
    return {"now": hand[:1], "hold": hand[1:], "next": ready, "running": running, "reply": wait, "done": done,
            "all": done + len(ready) + len(running) + len([r for r in hand if r["lane"] == "session"])}


def _name(row: dict[str, Any], width: int = 60) -> str:
    what = row["ref"] if row["kind"] == "card" else row["why"] if row["kind"] == near.KIND else _first(row["text"])
    if row["kind"] == "card" and _first(row["text"]):
        what += f" — {_first(row['text'])}"
    return f"{row['id']} {what[:width].rstrip()}{'…' if len(what) > width else ''}"


def have(g: Graph, sid: str, now: float) -> list[str]:
    """What the session holds, a line each: the head of start's answer, and pop(peek=True)."""
    h = held(g, sid, now)
    out = [f"HAVE ({h['done']} of {h['all']} done)"]
    for label, rows in (("in hand", h["now"]), ("on hold", h["hold"]), ("next", h["next"]), ("running", h["running"]), ("at the reply", h["reply"])):
        for n, r in enumerate(rows[:SHOWN]):
            out.append(f"  {label if n == 0 else '':<13}{_name(r, 110)}")
        if len(rows) > SHOWN:
            out.append(f"  {'':<13}and {len(rows) - SHOWN} more")
    if not h["next"]:
        out.append(f"  {'next':<13}nothing is queued")
    return out


def have_line(g: Graph, sid: str, now: float | None = None) -> str:
    """The same in one line, at the end of every answer that names the session."""
    h = held(g, sid, time.time() if now is None else now)
    said = [f"in hand {_name(h['now'][0], 40)}" if h["now"] else
            "nothing in hand: pop the next; work that is on no list, push" if h["next"] else
            "nothing in hand: work you still do is on no list, push it; else reply"]
    if h["hold"]:
        said.append("on hold " + ", ".join(str(r["id"]) for r in h["hold"][:4]))
    said.append(f"next {len(h['next'])}: " + " · ".join(_name(r, 40) for r in h["next"][:2]) + (" · …" if len(h["next"]) > 2 else "")
                if h["next"] else "next nothing")
    if h["running"]:
        said.append(f"running {len(h['running'])}: " + " · ".join(_name(r, 40) for r in h["running"][:2]) + (" · …" if len(h["running"]) > 2 else ""))
    if h["reply"]:
        said.append(f"at the reply {len(h['reply'])}")
    return f"HAVE ({h['done']} of {h['all']} done)  " + " | ".join(said)


def _queue_work(g: Graph, sid: str, texts: list[str], parent: int | None, why: str, now: float,
                targets: list[str] | None = None) -> list[str]:
    """Pieces of work queued together, in the order given: a line each. `targets`: what each is about (push's on)."""
    out = []
    for t in texts:
        if t := str(t or "").strip()[:MAX_TEXT]:
            i, new = put(g, lane="session", session=sid, text=t, why=why, parent=parent, now=now)
            about(g, i, targets or [])
            out.append(f"  {i} {t.splitlines()[0][:100]}" + ("" if new else " (already queued)"))
    return out


def reply_view(g: Graph, sid: str, now: float) -> str:
    """The queue is empty for this session: the reply comes next, with what only the user can settle."""
    wait = _rows(g, "SELECT * FROM k_queue WHERE state = 'ready' AND lane = 'wait' AND (session = '' OR session = ?)"
                    " ORDER BY id", (sid,))
    shared = _rows(g, "SELECT * FROM k_queue WHERE state = 'ready' AND lane = 'user'")
    out = ["REPLY: nothing is queued for this session. Write the reply to the user; the session stays open: the next message is pop(session, said=…).",
           "  first: is anything you did or started on no list (a fix not sent, a thing seen broken)? push it"]
    if going := held(g, sid, now)["running"]:
        out.append("  still running: " + " · ".join(_name(r, 80) for r in going[:SHOWN]) + ". Write what does not hang on it, then pop again: what "
                   "has ended by then comes up. One that goes on past the reply goes on: its read-back comes to this conversation when it ends")
    if wait:
        out.append("PUT TO THE USER (only they can settle these; ack each once asked):")
        out += [describe(r, now) for r in wait[:SHOWN]]
    if shared:
        top = sorted(shared, key=lambda r: -weight(r, now))[:3]
        out.append(f"SHARED: {len(shared)} item(s) wait for any session; pop(lane='user') takes one. Heaviest:")
        out += [describe(r, now) for r in top]
    upkeep = g.db.execute("SELECT COUNT(*) FROM k_queue WHERE state = 'ready' AND lane = ?", (UPKEEP,)).fetchone()[0]
    if upkeep:
        out.append(f"UPKEEP: {upkeep} item(s) offer idle cards and statements for disposal; pop(lane='{UPKEEP}') takes one.")
    return "\n".join(out)


# ── what only the person can settle, as they see it on the site ──────────

def asks(g: Graph) -> list[dict[str, Any]]:
    """What the models put to the person and nobody has settled yet, the latest first."""
    ensure(g)
    return [{"id": r["id"], "text": r["text"], "asked": r["created"]} for r in
            _rows(g, "SELECT * FROM k_queue WHERE lane = 'wait' AND state IN ('ready', 'leased') AND kind = 'task' ORDER BY id DESC")]


def answer(g: Graph, items: list[int], words: str, now: float | None = None) -> int:
    """The person's word on what was put to them: it goes to the conversation that asked, in hand if that is still open, else
    kept for it on the shared lane. No words: they put it away, and nobody is told. How many were settled."""
    ensure(g)
    now, words, settled = time.time() if now is None else now, words.strip(), 0
    for i in items:
        row = get(g, i)
        if row is None or row["lane"] != "wait" or row["state"] not in OPEN:
            continue
        g.db.execute("UPDATE k_queue SET state = ?, closed = ?, response = ?, lease_session = NULL, lease_until = NULL WHERE id = ?",
                     ("done" if words else "dropped", now, f"the user: {words}" if words else "put away by the user", i))
        settled += 1
        if not words:
            continue
        s = sessions.known(g, row["session"], STORE) if row["session"] else None
        here = s is not None and s["closed"] is None
        n, _ = put(g, lane="session" if here else "user", session=row["session"] if here else "", why="the user answered on the site",
                   text=f"{ANSWERED}: {words}\n  to what was put to them: {row['text']}", priority=ANSWER_WEIGHT, now=now)
        about(g, n, [f"{ITEM}{i}"], "answers")  # the answer's item names the item it answers, and what that was about
        about(g, n, abouts(g, i))
        if s is not None and not here:
            keep_for(g, n, sessions.conversation(s))
    return settled


def _session(g: Graph, sid: str) -> dict[str, Any] | None:
    try:
        s = sessions.get(g, (sid or "").strip(), STORE)
    except sessions.SessionError:
        return None
    g.db.execute("UPDATE k_sessions SET active = ? WHERE id = ?", (time.time(), s["id"]))
    return s


def _need_session(g: Graph, sid: str) -> dict[str, Any]:
    s = _session(g, sid)
    if s is None:
        raise QueueError(f"REFUSED: no open session {sid!r}{sessions.over(g, sid or '', STORE)}. A session that is over is not "
                         f"taken over: pop(session={sid!r}) shows its record; start(session={sid!r}, said=…) opens a new one. "
                         "Nothing was taken.")
    return s


def take(g: Graph, sid: str, lane: str = "", now: float | None = None) -> str:
    """Lease the next item to the session and say what it is; the reply view when there is none."""
    hb = graphs.hb()
    now = time.time() if now is None else now
    ensure(g)
    _release(g, now)
    _met(g, sid, now)
    pick = choose(visible(g, sid, lane), now)
    if pick is None and lane == FEEDBACK:
        return "No report waits that this session has not taken."
    if pick is None and not lane and (open_ := held(g, sid, now)["now"]):  # before the end, what is not finished is shown again
        return (f"NOT FINISHED: item {open_[0]['id']} was taken and not reported. Do it and ack it, or ack(outcome='dropped') "
                f"and say why.\n\n{show(g, hb, open_[0], sid, now)}")
    if pick is None:
        return reply_view(g, sid, now)
    pick = _expand(g, hb, sid, pick, now)
    _lease(g, pick, sid, now)
    return show(g, hb, pick, sid, now)


def needs_to_items(g: Graph, sid: str, needs: list[tuple[str | None, str]]) -> list[str]:
    """What a write needed and its session had not read, queued mandatory: one line each for the write's result."""
    out = []
    for card, text in needs:
        if card:
            i, new = put(g, lane="session", session=sid, kind="card", ref=card, mandatory=True, why=text)
            what = card
        else:
            i, new = put(g, lane="session", session=sid, kind="task", text=text, mandatory=True, why="the write needed it")
            what = text
        if new:
            out.append(f"  {i} {what[:140]}")
    return out


def hold(g: Graph, sid: str, node: str, topic: str, before: list[str] | None = None) -> str:
    """A statement was written: the statements near it (near.py) are one mandatory item, and the write's answer says
    them, so they are judged while the statement is in view. `before`: those it was judged against in its old wording."""
    if not gates.ENABLED:
        return ""
    old = before or []
    others = [(i, "judged against its old wording") for i in old] + [x for x in near.near(g, node) if x[0] not in old]
    if not others:
        return ""
    ensure(g)
    g.db.execute("UPDATE k_queue SET state = 'dropped', response = 'reworded since' WHERE kind = ? AND ref = ? AND state IN ('ready', 'leased')",
                 (near.KIND, node))
    i, _ = put(g, session=sid, kind=near.KIND, ref=node, text=near.pack(others), mandatory=True, topic=topic,
               why=f"hold {g.node(node)['attrs'].get('xref') or node} against the {len(others)} near it")
    return near.told(i, g, node, others)


def _judged(g: Graph, row: dict[str, Any], response: str, now: float) -> tuple[bool, list[str]]:
    """The ack of a 'near' item: the links are made; what has no word yet keeps the item."""
    if g.get_node(row["ref"]) is None:
        return True, ["  the statement is gone"]
    made, left = near.judge(g, row["ref"], near.unpack(row["text"]), response, "model")
    lines = [f"  {x}" for x in made]
    if left:
        g.db.execute("UPDATE k_queue SET text = ? WHERE id = ?", (near.pack(left), row["id"]))
        lines += [f"NOT CLOSED: {len(left)} without a word", *near.lines(g, row["ref"], left),
                  f"  {near.close(row['id'], g, row['ref'], left)}"]
    return not left, lines


def queued_note(lines: list[str]) -> str:
    if not lines:
        return ""
    return ("\nQUEUED (mandatory: the next pop takes these first; the write above went through):\n" + "\n".join(lines))


NOT_THEIRS = "The list of reports is an administrator's to take from; push(lane='feedback') leaves one."


def _reports_listed(now: float) -> str:
    """The whole of the site's open reports, a line each, the one met most first: read, and nothing taken."""
    list_, uid, admin = reports.here() or (None, "", False)
    if list_ is None or not admin:
        return NOT_THEIRS
    rows = list_.list(uid, True, reports.OPEN)
    return "\n".join([f"REPORTS ({len(rows)} open): pop(lane='{FEEDBACK}') takes the first; its ack answers it."] + [
        f"  {x['id']}  {x['source']} · {x['n']}×, {x['people']} people · {_ago(now - x['last'])}"
        + (f" · at {x['at']}" if x["at"] else "") + (" · in hand" if x["state"] == "doing" else "") + f"\n    {' '.join(x['text'].split())}"
        for x in rows])


def _ago(seconds: float) -> str:
    return f"{seconds / 86400:.0f} d ago" if seconds >= 172800 else f"{seconds / 3600:.0f} h ago" if seconds >= 5400 else f"{max(seconds, 0) / 60:.0f} min ago"


def _reports_in(g: Graph, sid: str, now: float) -> str:
    """The site's open reports as items of this session, the one met most first; '' when they came, else why not."""
    list_, uid, admin = reports.here() or (None, "", False)
    if list_ is None or not admin:
        return NOT_THEIRS
    for x in reversed(list_.list(uid, True, reports.OPEN)[:SHOWN]):
        put(g, session=sid, ref=REPORT + x["id"], text=x["text"][:MAX_TEXT], priority=1.0 + math.log1p(x["people"]) + math.log1p(x["n"]) / 4, now=now,
            why=f"feedback · {x['source']} · {x['n']}×, {x['people']} people" + (f" · at {x['at']}" if x["at"] else ""))
    return ""


def _answer_report(row: dict[str, Any], outcome: str, response: str) -> list[str]:
    """An item that is a report, acked: its state and the answer go to who left it."""
    if not row["ref"].startswith(REPORT) or (at := reports.here()) is None:
        return []
    list_, uid, admin = at
    try:
        list_.settle(row["ref"][len(REPORT):], uid, admin, "done" if outcome == "done" else "aside", response)
        return ["  the report is answered with this response: who left it reads it"]
    except ValueError as e:  # the board's own refusal (board.BoardError)
        return [f"  the report was not answered: {e}"]


def end_session(g: Graph, sid: str, now: float | None = None) -> list[str]:
    """A session ends: it lets go of what it held, and nothing else ends with it (handbook-entry-graph U93). Every task it
    did not finish stays in the queue, one rule for all of them (U96, U101): in the shared lane, for another session to
    take; its conversation, if it goes on, takes them back first (take_back). A review seat goes back to be handed
    again; a report stays on the site's list. Jobs it launched go on. Lines for end's result."""
    ensure(g)
    now = time.time() if now is None else now
    own = g.db.execute("SELECT id, label FROM k_sessions WHERE id = ?", (sid,)).fetchone()
    conv, handed = ((own[1] or "") or own[0]) if own else "", []
    for r in _rows(g, "SELECT * FROM k_queue WHERE state IN ('ready', 'leased', 'running') AND lane = 'session' AND session = ?", (sid,)):
        if r["ref"].startswith(REPORT):  # it stays on the site's list: the next to take from it finds it there
            g.db.execute("UPDATE k_queue SET state = 'dropped', closed = ?, response = 'back on the list' WHERE id = ?", (now, r["id"]))
        elif not review.give_back(g, r):  # a seat goes back to be handed again; every other task stays in the queue
            g.db.execute("UPDATE k_queue SET lane = 'user', mandatory = 0, session = '', state = 'ready', lease_session = NULL,"
                         " lease_until = NULL WHERE id = ?", (r["id"],))
            keep_for(g, r["id"], conv)
            handed.append(describe(r | {"lane": "user", "mandatory": 0}, now))
    g.db.execute("UPDATE k_queue SET state = 'ready', lease_session = NULL, lease_until = NULL"
                 " WHERE state = 'leased' AND lease_session = ?", (sid,))
    return ["HANDED ON (shared lane: a later session takes them):"] + handed[:SHOWN] if handed else []


def record(g: Graph, sid: str, now: float) -> str:
    """What a session that is over did, read only (handbook-entry-graph U76): the items it held, with what each came to.
    Nothing is taken, queued or opened."""
    rows = _rows(g, "SELECT * FROM k_queue WHERE session = ? OR lease_session = ? ORDER BY id DESC", (sid, sid))
    out = [f"SESSION {sid} IS OVER{sessions.over(g, sid, STORE)}: its record, read only — nothing was taken, queued or opened. "
           f"start(session={sid!r}, said=…) opens the next session of its conversation.",
           f"RECORD ({len(rows)} item(s), the latest first):"]
    for r in rows[:RECORD_SHOWN]:
        out.append(f"  {r['id']} {r['kind']} {r['state']}: {_first(r['text'])[:90] or r['ref']}"
                   + (f"  → {_first(r['response'] or '')[:160]}" if r["response"] else ""))
    if len(rows) > RECORD_SHOWN:
        out.append(f"  … {len(rows) - RECORD_SHOWN} more: query(\"SELECT * FROM items WHERE …\")")
    return "\n".join(out)


# ── the commands ─────────────────────────────────────────────────────────

def pop(
    session: Annotated[str, Field(description="The session start returned (one that is over: its record is shown).")],
    said: Annotated[str, Field(description="When the user wrote while this session is open: what they said, in a few words. Queues the intake of their message first.")] = "",
    lane: Annotated[str, Field(description="Empty: this session's items, then the shared ones of its topics. 'user': take from the shared lane; 'upkeep': from the disposal candidates; 'feedback': what stood in people's way (an administrator's).")] = "",
    peek: Annotated[bool, Field(description="List what is queued, take nothing (with lane='feedback': the whole list of reports).")] = False,
) -> str:
    """Take the next item of an open session: what to do now, with the card that says how. Mandatory items come first;
    the rest by priority decayed with waiting. Given a session that is over, it shows that session's record, read only,
    and takes, queues and opens nothing."""
    g = graphs.G()
    now = time.time()
    if _session(g, session) is None and (k := sessions.known(g, session, STORE)) is not None and k["closed"] is not None:
        return record(g, k["id"], now)  # its record may be read; it is not taken over (U76)
    with g.tx():
        s, opened = _need_session(g, session), ""  # pop takes items; start opens sessions
        ensure(g)
        if said.strip():
            put(g, lane="session", session=s["id"], kind="card", ref=INTAKE, text=said.strip()[:MAX_TEXT],
                mandatory=True, why="the user wrote", now=now)
        if lane == FEEDBACK:
            if peek:
                return f"{opened}{_reports_listed(now)}\n{have_line(g, s['id'], now)}"
            if why := _reports_in(g, s["id"], now):
                return f"{opened}{why}\n{have_line(g, s['id'], now)}"
        if peek:
            _release(g, now)
            _met(g, s["id"], now)
            rows = sorted(visible(g, s["id"], lane), key=lambda r: (not r["mandatory"], r["id"] if r["mandatory"]
                                                                       else -weight(r, now)))
            out = have(g, s["id"], now)
            shared = [r for r in rows if r["lane"] != "session"]
            out += ["SHARED (this session may take them):"] + [describe(r, now) for r in shared[:2 * SHOWN]] if shared else []
            fade = [r for r in rows if faded(r, now)]
            if fade:
                out.append(f"FADED ({len(fade)}): weight under {FADE:g} of priority — do it, push it again, or "
                           "ack(outcome='dropped') with why")
            return opened + "\n".join(out)
        hand = "IN HAND (taken for you; ack it when done):\n" if opened else ""
        return f"{opened}{hand}{take(g, s['id'], lane, now)}\n{have_line(g, s['id'], now)}"


def push(
    session: Annotated[str, Field(description="The session start returned (without one the item goes to the shared lane).")],
    text: Annotated[str | list[str], Field(description="What to do, in words; several pieces of work: a list, one item each, in the order to do them.")] = "",
    card: Annotated[str, Field(description="Or a card to follow (its id): the item is that card.")] = "",
    priority: Annotated[float, Field(description="Its weight before it decays; 1 is ordinary.")] = 1.0,
    lane: Annotated[str, Field(description="session (this conversation) · user (shared: a later session) · wait (only the user can settle it: put to them in the reply) · feedback (something of this service itself stood in the way: what you were doing, what happened, what would have helped).")] = "session",
    topic: Annotated[str, Field(description="For a shared item: the topic (id) whose sessions take it.")] = "",
    on: Annotated[list[str] | None, Field(description="What it is about: the nodes (ids, <topic>/<short name>), cards (card:<id>), topics or items (item:<id>) it was put for — a question put to the user (lane wait) above all, so its answer reaches them. query reads them in item_links.")] = None,
) -> str:
    """Queue work as it turns up, in the same message: a failure, a fix, a thing to check, a job to read back, a
    file to send, the next pieces of what you are on. Never refused: with no open session it goes to the shared lane.
    Name what each item is about with `on`."""
    g = graphs.G()
    now = time.time()
    with g.tx():
        ensure(g)
        s = _session(g, session)
        sid = s["id"] if s else ""
        ln = (lane or "session").strip().lower()
        if ln == FEEDBACK and (left := [w for w in (_leave_word(str(x)) for x in (text if isinstance(text, list) else [text])) if w]):
            return "\n".join(left) + (f"\n{have_line(g, sid, now)}" if sid else "")  # a word each piece
        if ln == FEEDBACK:  # a server of one person has no list: a later session takes it
            ln = "user"
        if ln not in LANES:
            ln = "session"
        if ln == "session" and not sid:
            ln = "user"
        targets, lost = _on(g, on, (topic or "").strip())
        note = (f"\n  NOT PLACED in on: {', '.join(lost)} — name a node by its id or <topic>/<short name>" if lost else "") + (
            "\n  NOTE: a question put to the user names what it is about (on=[…] or topic): its answer is read against it"
            if ln == "wait" and not targets and not (topic or "").strip() else "")
        if isinstance(text, list):
            if len(text) > 1 and ln == "session":
                lines = _queue_work(g, sid, text, None, "pushed", now, targets)
                return "\n".join([f"PUSHED {len(lines)}:", *lines, have_line(g, sid, now)]) + note
            if len(text) > 1 and not (card or "").strip():  # the shared lanes too: an item a piece, never joined and cut
                lines = []
                for piece in text:
                    if t := str(piece or "").strip()[:MAX_TEXT]:
                        i, new = put(g, lane=ln, session=sid, text=t, why="pushed", priority=priority,
                                     topic=(topic or "").strip(), now=now)
                        if ln == "wait" and sid:
                            g.db.execute("UPDATE k_queue SET session = ? WHERE id = ?", (sid, i))
                        about(g, i, targets)
                        lines.append(f"  {i} {t.splitlines()[0][:100]}" + ("" if new else " (already queued)"))
                if lines:
                    return "\n".join([f"PUSHED {len(lines)} · {ln}:", *lines] + ([have_line(g, sid, now)] if sid else [])) + note
            text = "; ".join(str(t) for t in text)
        t = (text or "").strip()
        c = (card or "").strip()
        if not t and not c:
            return "Nothing pushed: give the text of what to do, or a card."
        if len(t) > MAX_TEXT:
            t = t[:MAX_TEXT]
        kind = "card" if c else "task"
        i, new = put(g, lane=ln, session=sid, kind=kind, ref=c, text=t, why="pushed", priority=priority,
                     topic=(topic or "").strip(), now=now)
        if ln == "wait" and sid:
            g.db.execute("UPDATE k_queue SET session = ? WHERE id = ?", (sid, i))
        about(g, i, targets)
        row = get(g, i)
        line = f"\n{have_line(g, sid, now)}" if sid else ""
    return f"PUSHED {i}" + ("" if new else " (already queued: the same item)") + f" · {ln} · " + describe(row, now).strip() + note + line


def _leave_word(text: str) -> str:
    """A model's word on the site's list; '' where there is none."""
    at = reports.here()
    if at is None or not text.strip():
        return ""
    try:
        x = at[0].leave(at[1], "model", text)
    except ValueError as e:
        return f"NOT LEFT: {e}"
    return "LEFT on the site's list of reports" + (f": met {x['n']} times now" if x["n"] > 1 else "") + ". Go on with the work; the administrators answer it."


_BRANCH = re.compile(r"\d+")


def _unsaid(g: Graph, sid: str, row: dict[str, Any], response: str) -> list[str]:
    """What an ack left out, said and not refused: a response that says nothing, a message whose work is on no list."""
    out = []
    if (response or "").strip().rstrip(".!").lower() in SAYS_NOTHING:
        out.append("  RESPONSE missing: say what it came to (a value, a node, a file), as whoever takes this up reads only that")
    if row["ref"] == INTAKE and not g.db.execute(
            "SELECT 1 FROM k_queue WHERE lane = 'session' AND session = ? AND kind = 'task' AND created >= ?",
            (sid, row["created"])).fetchone():
        out.append("  NO WORK QUEUED from this message: push(session, [<each piece, in order>]) — unless answering is all it asks")
    return out


def ack(
    session: Annotated[str, Field(description="The session start returned.")],
    item: Annotated[int, Field(description="The item's number (pop shows it).")],
    response: Annotated[str, Field(description="What doing it came to: a value, a node id, a file, a short answer. Not 'done' or 'checked'.")] = "",
    queue: Annotated[list[str] | None, Field(description="The work it opened or holds, one line a piece, in the order to do it: queued in this call.")] = None,
    branch: Annotated[str, Field(description="For a card: the numbers of the steps whose IF held (e.g. '1,3'); their cards are queued next. Empty: none held.")] = "",
    outcome: Annotated[str, Field(description="done · dropped (not to be done: say why in response) · later (put it back).")] = "done",
    next: Annotated[bool, Field(description="Take the next item in the same call.")] = True,  # noqa: A002
) -> str:
    """Report what the item came to (or that it is dropped, or put back), with the work it opened: `queue` puts
    each piece in the queue. For a card, name the branches taken: only those are expanded. Returns the next item."""
    g = graphs.G()
    hb = graphs.hb()
    now = time.time()
    with g.tx():
        s = _need_session(g, session)
        ensure(g)
        row = get(g, int(item))
        if row is None:
            raise QueueError(f"REFUSED: no item {item}. pop(peek=True) lists what is queued. Nothing was changed.")
        oc = (outcome or "done").strip().lower()
        if oc not in ("done", "dropped", "later"):
            oc = "done"
        lines = []
        judged, said = True, []
        if row["kind"] == near.KIND and oc != "later" and row["state"] in OPEN:  # 'dropped' leaves the pair unsaid: the same answer
            oc = "done"
            judged, said = _judged(g, row, response, now)
        elif (row["ref"] or "").startswith(review.REF) and oc != "later" and row["state"] in OPEN:  # a seat answers by its verdict
            oc = "done"
            judged, said = review.judged(g, row, response, now)
        if not judged:
            lines += [f"ITEM {row['id']} is still open.", *said]
        elif oc == "later":
            g.db.execute("UPDATE k_queue SET state = 'ready', lease_session = NULL, lease_until = NULL, response = ?"
                         " WHERE id = ?", ((response or "").strip() or None, row["id"]))
            lines.append(f"ITEM {row['id']} put back.")
        else:
            g.db.execute("UPDATE k_queue SET state = ?, closed = ?, response = ?, lease_session = NULL,"
                         " lease_until = NULL WHERE id = ?", (oc, now, (response or "").strip() or None, row["id"]))
            lines.append(f"ITEM {row['id']} {oc}.")
            lines += _answer_report(row, oc, (response or "").strip())
            lines += said
        if oc == "done" and row["kind"] == "card":
            try:
                steps = [i for i in hb.get_entry(row["ref"])["items"] if i["kind"] == "step"]
            except Exception:  # noqa: BLE001 — the card is gone: nothing to branch to
                steps = []
            # the branches named, and the parts: a step that sends on under no condition is work whenever the card is.
            # A named step at which the card ends leaves out the parts after it.
            named = list(dict.fromkeys(int(x) for x in _BRANCH.findall(branch)))
            stop = min((n for n in named if 1 <= n <= len(steps) and steps[n - 1].get("ends")), default=len(steps) + 1)
            parts = [n for n, st in enumerate(steps, 1) if st.get("goto") and not st.get("when") and n < stop]
            for n in sorted({*named, *parts}):
                if not 1 <= n <= len(steps):
                    lines.append(f"  step {n}: the card has no such step")
                    continue
                st = steps[n - 1]
                if st.get("goto"):
                    i, new = put(g, lane="session", session=s["id"], kind="card", ref=st["goto"], mandatory=True,
                                 parent=row["id"], text=row["text"] if row["ref"] == INTAKE else "",
                                 why=f"step {n} of {row['ref']}: {st.get('when') or st['text']}"[:200], now=now)
                    lines.append(f"  step {n} → {st['goto']} queued ({i})" + ("" if new else ", already queued"))
                elif st.get("ends"):
                    lines.append(f"  step {n}: the card ends here")
        opened = _queue_work(g, s["id"], queue or [], row["id"], f"opened by {row['id']}", now)
        lines += ["  queued:", *("  " + x for x in opened)] if opened else []
        if oc == "done" and row["kind"] != near.KIND:
            lines += _unsaid(g, s["id"], row, response)
        if next:
            lines += ["", take(g, s["id"], "", now)]
        lines.append(have_line(g, s["id"], now))
    return "\n".join(lines)


TOOLS = [pop, push, ack]
