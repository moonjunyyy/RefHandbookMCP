"""Upkeep: what nothing uses any more is offered for disposal, and what stays says why.

A store that only grows outgrows its reader: models add cards and statements and never take one away, until
there are more than a model can handle (2026-12-19). Upkeep is the device's own way to shrink it, so that no
model has to think of it.

    use      a card is used when a session opens it (open_entry with the session, or a pop that shows it); a
             statement when a session reads it (open_node, refs and tree count one; a query that returned k
             nodes counts 1/k for each, its attention split k ways). Being made is the first use; being kept
             is a use. Uses are counted from the first recorded read of the store (RECORDS): what came before
             is not known, so nothing is idle for want of a record.
    measure  an object's idleness, in its own rate of use:
                 λ̂ = (n + 1) / (a + G),    s = λ̂ · t,
             n its uses, a the span from its birth to its last use, t the time since, G the grace. It is a
             candidate when e^(−s) < ε, i.e. s > ln(1/ε): at the rate it was used, its silence is improbable.
             One never used is a candidate after G·ln(1/ε); one used every day never is; s grows with idle time
             alone, and a use starts it again. (The rate over the whole life, n / (a + t), cannot pass ln(1/ε)
             with n ≤ 3: a card used twice would never be one, and one never used would need a rule of its own.)
    not      the server's own cards (every deploy brings them back), the user's statements other than a finished
             directive (USER_DONE: what the user asked and has been answered or done, or replaced; 2026-12-20), a
             statement a live one rests on, a card another card's step goes to or that one requires, what the kernel
             wrote other than a plan that has finished (a job's or the queue's plan, done or dropped; 2026-12-29).
    sweep    at most once per SWEEP, from start: one item per topic in the upkeep lane — the card sys-dispose with
             that topic's idlest candidates (what no topic routes to goes under none). A topic whose item is still
             open is passed by; at most MAX_ITEMS are open at once. The sweep never stops start: past BUDGET, or
             on any error, it is skipped and start says so.
    dispose  takes each target out of the store and keeps a copy for RETAIN; keep records why one stays (its
             idle count starts again); restore brings a disposed one back while its copy is kept. A topic never
             gives a disposed statement's short name to another (names_top, read by work_api._next_name). The
             sweep drops copies past RETAIN.

No MCP import here, so the server and its CLI run the same code."""

from __future__ import annotations

import json
import math
import re
import time
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import Field

from . import entry_api, gates, graphs, work_api, workqueue
from .kernel import migrate, sessions
from .kernel.graph import Graph
from .kernel.packages import work
from .store import HandbookError

ACTOR = "model"          # a tool call is the model's
DAY = 86400.0
GRACE = 7 * DAY          # G: what a new object is given before its silence counts
EPSILON = 0.05           # ε: a silence less probable than this, at the object's own rate, makes it a candidate
THRESHOLD = math.log(1 / EPSILON)
SWEEP = DAY              # how often the sweep runs (from start)
RETAIN = 30 * DAY        # how long a disposed object's copy is kept for restore
PER_ITEM = 12            # candidates one item names (the idlest of its topic)
MAX_ITEMS = 20           # upkeep items open at once
BUDGET = 5.0             # seconds a sweep may take
CARD = "sys-dispose"     # the card an upkeep item follows
LANE = workqueue.UPKEEP
CARD_NODE = "card:"
SYSTEM_TAG = "system"    # the server's own cards (cards.py)
SWEPT = "upkeep:swept"   # k_meta: when the sweep last ran
ACTIONS = ("dispose", "keep", "restore")
RESTS = "live statement(s) rest on it"  # a refusal that a disposal later in the same call may lift
USER_DONE = ("answered", "done", "superseded")  # the states in which the user's directive may go (2026-12-20)
KERNEL_PLAN = "plan"  # the one kind of the kernel's own writing that may go, once finished (2026-12-29)
_FINISHED = "EXISTS (SELECT 1 FROM k_state_class f WHERE f.type = {t} AND f.state = {s} AND f.class = 'finished')"

_TABLES = (
    "CREATE TABLE IF NOT EXISTS k_upkeep (target TEXT PRIMARY KEY, born REAL NOT NULL, kept REAL, why TEXT)",
    "CREATE TABLE IF NOT EXISTS k_disposed (target TEXT PRIMARY KEY, kind TEXT NOT NULL, data TEXT NOT NULL,"
    " why TEXT NOT NULL DEFAULT '', session TEXT NOT NULL DEFAULT '', at REAL NOT NULL)",
)


class UpkeepError(HandbookError):
    """A call the caller can fix (no session, a keep without its reason). A target refused is a line of the
    result, not an error: the others go through."""


def ensure(g: Graph) -> None:
    for t in _TABLES:
        g.db.execute(t)
    gates._ensure(g)  # the record of uses is the gates' record of reads


# ── the measure ──────────────────────────────────────────────────────────

def idleness(uses: float, born: float, last: float, now: float, grace: float = GRACE) -> float:
    """s = λ̂ · t, λ̂ = (n + 1) / (a + G): n uses, a = last − born, t = now − last."""
    last = max(last, born)
    return (uses + 1.0) / (last - born + grace) * max(0.0, now - last)


def candidate(s: float) -> bool:
    """e^(−s) < ε."""
    return s > THRESHOLD


def _epoch(iso: str | None) -> float | None:
    try:
        return datetime.fromisoformat(iso).timestamp() if iso else None
    except ValueError:
        return None


def records_start(g: Graph) -> float | None:
    """When the store began to record uses: before it, nothing is known of them."""
    r = g.db.execute("SELECT MIN(at) FROM k_session_events").fetchone()
    return float(r[0]) if r and r[0] is not None else None


def _row_types(g: Graph) -> list[str]:
    return [r[0] for r in g.db.execute("SELECT type FROM k_type_class WHERE class = 'row'")]


_LIVE_DEPENDENT = (
    "SELECT m.id FROM k_edges b JOIN k_nodes m ON m.id = b.src WHERE b.dst = {x} AND b.type = '" + work.BASIS + "'"
    " AND m.state != 'stale' AND NOT EXISTS (SELECT 1 FROM k_state_class f WHERE f.type = m.type"
    " AND f.state = m.state AND f.class = 'finished')")  # work_api._dependents, for many nodes at once


def _node_uses(g: Graph) -> dict[str, tuple[float, float, float]]:
    """nid -> (its uses, the first, the last): a read counts one, a query's read 1/k of the k it returned."""
    rows = g.db.execute(
        "WITH q AS (SELECT ref, COUNT(*) AS k FROM k_session_events WHERE kind = 'read' AND ref IS NOT NULL"
        " GROUP BY ref) SELECT e.target, SUM(CASE WHEN e.ref IS NULL THEN 1.0 ELSE 1.0 / q.k END), MIN(e.at), MAX(e.at)"
        " FROM k_session_events e LEFT JOIN q ON q.ref = e.ref WHERE e.kind = 'read' GROUP BY e.target")
    return {t: (float(n or 0), float(first or 0), float(last or 0)) for t, n, first, last in rows}


def _card_uses(g: Graph) -> dict[str, tuple[float, float]]:
    rows = g.db.execute("SELECT target, COUNT(*), MAX(at) FROM k_session_events WHERE kind = 'card' GROUP BY target")
    return {t: (float(n), float(last or 0)) for t, n, last in rows}


def _first_topic(g: Graph, node: str) -> str:
    r = g.db.execute("SELECT e.src FROM k_edges e JOIN k_nodes t ON t.id = e.src AND t.type = 'entry'"
                     " WHERE e.dst = ? AND e.type = 'ref' ORDER BY e.clock LIMIT 1", (node,)).fetchone()
    return r[0] if r else ""


def _label(g: Graph, E: str, node: str) -> str:
    r = g.db.execute("SELECT json_extract(attrs, '$.label') FROM k_edges WHERE src = ? AND type = 'ref' AND dst = ?",
                     (E, node)).fetchone() if E else None
    return (r[0] if r and r[0] else "") or ""


def measures(g: Graph, now: float) -> list[dict[str, Any]]:
    """Every object upkeep may offer, with its measure: {target, uses, born, last, s}. A statement
    met for the first time is born now (its wall-clock birth is not kept), unless a read of it is older."""
    ensure(g)
    start = records_start(g) or now
    types = _row_types(g)
    out: list[dict[str, Any]] = []
    if types:
        nu = _node_uses(g)
        marks = ",".join("?" * len(types))
        rows = g.db.execute(
            f"SELECT n.id FROM k_nodes n WHERE n.type IN ({marks}) AND (n.author = 'model' OR (n.author = 'kernel'"
            f" AND n.type = '{KERNEL_PLAN}' AND " + _FINISHED.format(t="n.type", s="n.state") + "))"
            " AND (lower(n.origin) NOT LIKE 'user%' OR (n.type = 'directive' AND n.state IN ("
            + ",".join("?" * len(USER_DONE)) + "))) AND NOT EXISTS (" + _LIVE_DEPENDENT.format(x="n.id") + ")",
            (*types, *USER_DONE)).fetchall()
        g.db.executemany("INSERT OR IGNORE INTO k_upkeep (target, born) VALUES (?, ?)",
                         [(i, min(now, nu[i][1] or now) if i in nu else now) for (i,) in rows])
        kept = {t: (b, k) for t, b, k in g.db.execute("SELECT target, born, kept FROM k_upkeep")}
        for (i,) in rows:
            n, _, last = nu.get(i, (0.0, 0.0, 0.0))
            born, k = kept.get(i, (now, None))
            out.append(_measure(i, n, max(born, start), last, k, now))
    cu = _card_uses(g)
    for cid, saved in g.db.execute(
            "SELECT e.id, COALESCE((SELECT MIN(saved_at) FROM entry_revisions r WHERE r.entry_id = e.id), e.updated_at)"
            " FROM entries e"
            " WHERE NOT EXISTS (SELECT 1 FROM tags t WHERE t.entry_id = e.id AND t.tag = ?)"
            " AND NOT EXISTS (SELECT 1 FROM items i WHERE i.goto = e.id AND i.entry_id != e.id)"
            " AND NOT EXISTS (SELECT 1 FROM relations r WHERE r.type = 'requires' AND r.dst = e.id AND r.src != e.id)",
            (SYSTEM_TAG,)).fetchall():
        n, last = cu.get(cid, (0.0, 0.0))
        born = _epoch(saved) or now
        k = g.db.execute("SELECT kept FROM k_upkeep WHERE target = ?", (CARD_NODE + cid,)).fetchone()
        out.append(_measure(CARD_NODE + cid, n, max(born, start), last, k[0] if k else None, now))
    return out


def _measure(target: str, n: float, born: float, last: float, kept: float | None, now: float) -> dict[str, Any]:
    if kept:
        n, last = n + 1.0, max(last, kept)
    return {"target": target, "uses": n, "born": born, "last": max(last, born), "s": idleness(n, born, last or born, now)}


# ── the sweep ────────────────────────────────────────────────────────────

def due(g: Graph, now: float) -> bool:
    r = g.db.execute("SELECT value FROM k_meta WHERE key = ?", (SWEPT,)).fetchone()
    return r is None or now - float(r[0]) >= SWEEP


def _open_items(g: Graph) -> list[dict[str, Any]]:
    workqueue.ensure(g)
    return workqueue._rows(g, "SELECT * FROM k_queue WHERE lane = ? AND state IN ('ready', 'leased')", (LANE,))


def _line(m: dict[str, Any], now: float) -> str:
    idle = (now - m["last"]) / DAY
    return f"{m['label'] + ' ' if m['label'] else ''}{m['target']} (idle {idle:.0f} d, used {m['uses']:.3g})"


def sweep(g: Graph, now: float) -> list[str]:
    """Queue the topics' idlest candidates, one item per topic; drop copies past RETAIN. Lines for start."""
    ensure(g)
    gone = g.db.execute("DELETE FROM k_disposed WHERE at < ?", (now - RETAIN,)).rowcount
    g.db.execute("DELETE FROM k_upkeep WHERE target NOT IN (SELECT id FROM k_nodes)"
                 " AND target NOT IN (SELECT 'card:' || id FROM entries)")
    found = [m for m in measures(g, now) if candidate(m["s"])]
    for m in found:  # where each is routed from: asked of the candidates only
        m["topic"] = _first_topic(g, m["target"])
        m["label"] = _label(g, m["topic"], m["target"])
    open_ = _open_items(g)
    busy = {r["topic"] for r in open_}
    room = MAX_ITEMS - len(open_)
    groups: dict[str, list[dict[str, Any]]] = {}
    for m in sorted(found, key=lambda m: -m["s"]):
        groups.setdefault(m["topic"], []).append(m)
    queued = 0
    for E, ms in sorted(groups.items(), key=lambda kv: -kv[1][0]["s"]):
        if room <= 0:
            break
        if E in busy:
            continue
        name = ((g.node(E)["attrs"] or {}).get("name") or E) if E else "(no topic)"
        listed = ms[:PER_ITEM]
        _, new = workqueue.put(g, lane=LANE, kind="card", ref=CARD, topic=E, now=now,
                               text=f"{name}: " + "; ".join(_line(m, now) for m in listed),
                               why=f"upkeep: {len(ms)} idle here (e^(−s) < {EPSILON:g}), the {len(listed)} idlest listed")
        queued += new
        room -= new
    g.db.execute("INSERT INTO k_meta VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                 (SWEPT, repr(now)))
    out = []
    if queued:
        out.append(f"UPKEEP: {queued} topic(s) have idle cards or statements to judge (keep with a reason, or "
                   f"dispose): their items are in the upkeep lane, pop(lane='{LANE}') takes one")
    if gone:
        out.append(f"UPKEEP: {gone} disposed cop{'y' if gone == 1 else 'ies'} past {RETAIN / DAY:.0f} days dropped")
    return out


def run_sweep(g: Graph, now: float | None = None) -> list[str]:
    """The sweep, if it is due, in a transaction of its own and within BUDGET. Never raises: start goes on."""
    now = time.time() if now is None else now
    try:
        if not due(g, now):
            return []
        with g.tx(), g.budget(BUDGET):
            return sweep(g, now)
    except Exception as e:  # noqa: BLE001 — upkeep must never stop a conversation from starting
        return [f"UPKEEP: the sweep was skipped ({type(e).__name__}: {str(e)[:120]}); it runs again at the next start"]


# ── dispose, keep, restore ───────────────────────────────────────────────

def _target(g: Graph, hb: Any, ref: str) -> tuple[str, str]:
    """('card', its id) or ('node', its nid), or a refusal line as ('', why)."""
    ref = (ref or "").strip()
    if ref.startswith(CARD_NODE):
        cid = ref[len(CARD_NODE):]
        return ("card", cid) if hb.exists(cid) else ("", f"no card {cid!r}")
    try:
        return "node", work_api.resolve(g, ref)
    except HandbookError:
        if hb.exists(ref):
            return "card", ref
        return "", f"no node or card {ref!r} (a statement by n:… or <topic>/<short name>, a card by card:<id>)"


def _finished_kernel_plan(g: Graph, n: dict[str, Any]) -> bool:
    """A plan the kernel wrote (one that awaited a job, one the queue made) and that has finished: nothing waits on it
    any more, so the model may take it out like its own (2026-12-29). One still queued, running or blocked stays."""
    return n["author"] == "kernel" and n["type"] == KERNEL_PLAN and g.db.execute(
        "SELECT " + _FINISHED.format(t="?", s="?"), (n["type"], n["state"])).fetchone()[0] == 1


def _dispose_node(g: Graph, s: dict[str, Any], nid: str, why: str, now: float) -> str:
    n = g.node(nid)
    if n["author"] != "model" and not _finished_kernel_plan(g, n):
        return (f"{nid}: refused — written by {n['author']}: the model disposes only of what it wrote, "
                "and of the kernel's plans once they have finished")
    if n["type"] not in _row_types(g):
        return f"{nid}: refused — a {n['type']} is not a statement (a topic or a tag: delete_node; a memo: memo drop)"
    if (n["origin"] or "").lower().startswith("user") and not (n["type"] == "directive" and n["state"] in USER_DONE):
        return (f"{nid}: refused — the user's statement, and not a finished directive ({', '.join(USER_DONE)}): "
                "their words are the record while they stand")
    deps = [r[0] for r in g.db.execute(_LIVE_DEPENDENT.format(x="?"), (nid,))]
    if deps:
        return (f"{nid}: refused — {len(deps)} {RESTS} ({', '.join(work_api._name(g, d) for d in deps[:5])}): "
                "dispose of those first, set them stale, or unlink the basis")
    try:
        sessions.claim(g, s, [nid])
    except sessions.Conflict:
        return f"{nid}: refused — another session changed it since this one read it: open_node it, then decide again"
    edges = [dict(r) for r in g.db.execute("SELECT src, type, dst, attrs, origin, clock FROM k_edges WHERE src = ? OR dst = ?",
                                           (nid, nid))]
    row = dict(g.db.execute("SELECT * FROM k_nodes WHERE id = ?", (nid,)).fetchone())
    name = work_api.called(g, nid)
    topics = [e["src"] for e in edges if e["type"] == "ref" and e["dst"] == nid]
    for e in edges:  # the topic never gives this short name to another node
        label = json.loads(e["attrs"] or "{}").get("label") or ""
        if e["type"] == "ref" and e["dst"] == nid and (m := re.fullmatch(r"([A-Z]{1,2})(\d+)", label)):
            a = g.node(e["src"])["attrs"]
            top = dict(a.get("names_top") or {})
            top[m.group(1)] = max(int(top.get(m.group(1)) or 0), int(m.group(2)))
            g.update_node(e["src"], actor="kernel", validate=False, attrs={"names_top": top})
    g.db.execute("INSERT OR REPLACE INTO k_disposed (target, kind, data, why, session, at) VALUES (?, 'node', ?, ?, ?, ?)",
                 (nid, json.dumps({"node": row, "edges": edges}, ensure_ascii=False), why, s["id"], now))
    g.tick()
    # its edges go with it; a finished plan of the kernel's (checked above) is deleted as its writer's, and the log
    # below says the model took it out
    g.delete_node(nid, actor="kernel" if n["author"] == "kernel" else ACTOR)
    g.db.execute("DELETE FROM k_upkeep WHERE target = ?", (nid,))
    g.log(ACTOR, "node.dispose", nid, why=why, name=name)
    for E in topics:
        work_api._touch(g, s, E, [])
    return f"{name} {nid}: disposed"


def _dispose_card(g: Graph, hb: Any, s: dict[str, Any], cid: str, why: str, now: float) -> str:
    e = hb.get_entry(cid)
    if SYSTEM_TAG in e["tags"]:
        return f"card:{cid}: refused — the server's own card: every deploy brings it back (change its file instead)"
    steps = [r[0] for r in hb.db.execute("SELECT DISTINCT entry_id FROM items WHERE goto = ? AND entry_id != ?", (cid, cid))]
    needs = [r[0] for r in hb.db.execute("SELECT src FROM relations WHERE type = 'requires' AND dst = ? AND src != ?",
                                         (cid, cid))]
    if steps or needs:
        said = "; ".join(w for w in (steps and f"a step of {', '.join(steps[:5])} goes to it",
                                     needs and f"{', '.join(needs[:5])} require(s) it") if w)
        return f"card:{cid}: refused — {said}: change those first, or keep this one"
    for item in e["items"]:
        item.pop("goto_title", None)
    relations = [dict(r) for r in hb.db.execute("SELECT * FROM relations WHERE src = ? OR dst = ?", (cid, cid))]
    image = ("SELECT id FROM k_nodes WHERE id = ?", (CARD_NODE + cid,))
    foreign = [list(r) for r in migrate.foreign_edges(g, image)]  # a topic's route to it, its tags
    topics = [r[0] for r in foreign if r[1] == "ref" and r[2] == CARD_NODE + cid]
    g.db.execute("INSERT OR REPLACE INTO k_disposed (target, kind, data, why, session, at) VALUES (?, 'card', ?, ?, ?, ?)",
                 (CARD_NODE + cid, json.dumps({"entry": e, "relations": relations, "edges": foreign}, ensure_ascii=False),
                  why, s["id"], now))
    hb.delete_entry(cid)  # its relations go with it; the graph's image follows (runtime.sync_handbook)
    g.db.execute("DELETE FROM k_upkeep WHERE target = ?", (CARD_NODE + cid,))
    g.log(ACTOR, "card.dispose", CARD_NODE + cid, why=why, title=e["title"])
    for E in topics:
        if g.get_node(E) is not None:
            work_api._touch(g, s, E, [])
    return f"card:{cid} ({e['title'][:60]}): disposed"


def _restore(g: Graph, hb: Any, s: dict[str, Any], target: str) -> str:
    r = g.db.execute("SELECT kind, data FROM k_disposed WHERE target = ?", (target,)).fetchone()
    if r is None:
        return f"{target}: refused — no disposed copy (it was never disposed, or its copy is past {RETAIN / DAY:.0f} days)"
    data = json.loads(r[1])
    if r[0] == "node":
        node = data["node"]
        if g.get_node(node["id"]) is not None:
            return f"{target}: refused — a node with this id is in the store"
        cols = ("id", "type", "state", "content", "attrs", "origin", "author", "version", "created", "updated")
        g.db.execute(f"INSERT INTO k_nodes ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                     tuple(node[c] for c in cols))
        back = migrate.restore_edges(g, [tuple(e[k] for k in ("src", "type", "dst", "attrs", "origin", "clock"))
                                        for e in data["edges"]])
        lost = len(data["edges"]) - back
    else:
        e = data["entry"]
        cid = e["id"]
        if hb.exists(cid):
            return f"{target}: refused — a card with this id is in the store"
        hb.save_entry(**{k: e[k] for k in ("id", "title", "kind", "condition", "objective", "body", "triggers", "tags",
                                            "items") if k in e})
        back = lost = 0
        for rel in data["relations"]:
            if hb.exists(rel["src"]) and hb.exists(rel["dst"]):
                hb.relate(rel["src"], rel["type"], rel["dst"], rel.get("note", ""))
                back += 1
            else:
                lost += 1
        n = migrate.restore_edges(g, [tuple(x) for x in data["edges"]])
        back, lost = back + n, lost + len(data["edges"]) - n
    g.db.execute("DELETE FROM k_disposed WHERE target = ?", (target,))
    g.db.execute("INSERT INTO k_upkeep (target, born, kept, why) VALUES (?, ?, ?, 'restored')"
                 " ON CONFLICT(target) DO UPDATE SET kept = excluded.kept, why = excluded.why",
                 (target, time.time(), time.time()))
    g.log(ACTOR, f"{r[0]}.restore", target)
    return f"{target}: restored with {back} link(s)" + (f"; {lost} not (their other end is gone)" if lost else "")


def _one(g: Graph, hb: Any, s: dict[str, Any], act: str, ref: str, why: str, now: float) -> str:
    """One target of a dispose call: the line that says what became of it."""
    if act == "restore":
        t = (ref or "").strip()
        return _restore(g, hb, s, t if t.startswith(("n:", CARD_NODE)) else CARD_NODE + t)
    kind, x = _target(g, hb, ref)
    if not kind:
        return f"{ref}: refused — {x}"
    if act == "keep":
        key = CARD_NODE + x if kind == "card" else x
        g.db.execute("INSERT INTO k_upkeep (target, born, kept, why) VALUES (?, ?, ?, ?) ON CONFLICT(target)"
                     " DO UPDATE SET kept = excluded.kept, why = excluded.why", (key, now, now, why))
        g.log(ACTOR, f"{kind}.keep", key, why=why)
        return f"{key}: kept — {why[:80]}"
    return _dispose_card(g, hb, s, x, why, now) if kind == "card" else _dispose_node(g, s, x, why, now)


def dispose(
    session: Annotated[str, Field(description="The session start returned.")],
    targets: Annotated[list[str], Field(description="Statements (n:…, or <topic>/<short name>) and cards (card:<id>).")],
    action: Annotated[Literal["dispose", "keep", "restore"], Field(
        description="dispose: take it out of the store (a copy is kept 30 days) · keep: it stays, and why says what it "
                    "is still for · restore: bring a disposed one back.")] = "dispose",
    why: Annotated[str, Field(description="dispose: what holds it now, or why nothing needs it · keep: what it is still "
                                          "for (required).")] = "",
) -> str:
    """Take idle cards and statements out of the store, keep them with the reason, or bring one back. An upkeep
    item (sys-dispose) names the candidates; any card or statement can be disposed of the same way. Each target
    is judged alone: one refused (a statement a live one rests on, a card another card goes to or requires, the
    server's own cards, the user's statements other than a finished directive) says what still uses it, and the
    others go through."""
    g, hb = graphs.G(), graphs.hb()
    act = (action or "dispose").strip().lower()
    if act not in ACTIONS:
        raise UpkeepError(f"REFUSED: action is one of {', '.join(ACTIONS)}. Nothing was changed.")
    why = (why or "").strip()
    if act == "keep" and not why:
        raise UpkeepError("REFUSED: keep says what it is still for (why): a thing kept without a reason is the store "
                          "growing again. Nothing was changed.")
    if len(why) > work_api.MAX_EVIDENCE:
        raise UpkeepError(f"REFUSED: why is {len(why)} characters (at most {work_api.MAX_EVIDENCE}). Nothing was changed.")
    if not targets:
        raise UpkeepError("REFUSED: name at least one target. Nothing was changed.")
    now = time.time()
    with g.tx():
        s = work_api._session(g, session)
        ensure(g)
        needs = gates.needs(g, s, gates.context(g, "dispose", sid=s["id"]))
        said: dict[str, str] = {}
        todo = list(dict.fromkeys(targets))
        while todo:  # a statement refused for what rests on it is tried again once those went in the same call
            again = []
            for ref in todo:
                said[ref] = _one(g, hb, s, act, ref, why, now)
                if RESTS in said[ref]:
                    again.append(ref)
            if len(again) == len(todo):
                break
            todo = again
        lines = [said[r] for r in dict.fromkeys(targets)]
        queued = workqueue.needs_to_items(g, s["id"], needs)
    done = sum(1 for line in lines if line.endswith(("disposed", "restored")) or ": restored" in line or ": kept" in line)
    head = f"{act.upper()}: {done} of {len(lines)}"
    return "\n".join([head, *(f"  {line}" for line in lines)]) + workqueue.queued_note(queued)


dispose = work_api._noted(dispose)  # a refusal queues sys-refusal, as for the other writes
TOOLS = [dispose]
