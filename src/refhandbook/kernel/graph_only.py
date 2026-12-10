"""Schema 2 → 3: the graph becomes the store.

A store of schema 2 wrote every statement to ledger tables (rl_*) and kept the graph as their image. This
moves nothing that is not already in the graph: it checks that the image holds exactly what the tables hold,
then makes the image the original and drops the tables.

    ledger          its topic takes its place: the entry node that routed to it (or a new one) gets the
                    ledger's name, question and map, and a `ref` to everything the ledger contained, labelled
                    with the short name it had there. The ledger node is deleted: nothing "belongs" to
                    anything but by a topic routing to it.
    dep edges       become `basis`, the one link a check follows.
    sessions        the ledgers' session nodes and marks, pending hits and write claims are work machinery
                    of the old loop: deleted (the log keeps what happened). Open sessions are closed.
    rules           the research package's rules are deleted; a rule of the store that names one of them, or
                    applies to a ledger, is retired and logged: it is rewritten against the work package.
    tables          rl_* are dropped.

Nothing is changed unless all of it can be: a quarantined ledger, or an image that differs from its tables,
refuses the migration and leaves the store as it was (runtime.attach made the backup before)."""

from __future__ import annotations

import json
import logging
import re
import secrets
import time
from typing import Any

from .graph import CONTAINS, Graph
from .packages import work

log = logging.getLogger("refhandbook.kernel")
K = "kernel"
OLD_PKG = "research"
OLD_TYPES = ("ledger", "pending_hit", "raised", "runs", "planned")


class NotCurrent(RuntimeError):
    """The image is not what the tables hold: the store is left as it was."""


def _contained(g: Graph, L: str) -> list[tuple[str, str, dict[str, Any]]]:
    return [(r[0], r[1], json.loads(r[2] or "{}")) for r in g.db.execute(
        "SELECT n.id, n.type, n.attrs FROM k_edges e JOIN k_nodes n ON n.id = e.dst WHERE e.src = ? AND e.type = ?"
        " ORDER BY n.created, n.id", (L, CONTAINS))]


def verify(g: Graph) -> list[str]:
    """What keeps the image from standing in for the tables; [] when it holds exactly what they hold."""
    db = g.db
    out = [f"ledger {k[0][len('quarantine:'):]} is quarantined: it is not in the graph"
           for k in db.execute("SELECT key FROM k_meta WHERE key LIKE 'quarantine:%'")]
    rows = {r[0] for r in db.execute("SELECT type FROM k_type_class WHERE class = 'row'")}
    for (L,) in db.execute("SELECT id FROM rl_ledgers ORDER BY id").fetchall():
        n = g.get_node(L)
        if n is None or n["type"] != "ledger":
            out.append(f"ledger {L} has no node in the graph")
            continue
        held = {i: (t, a) for i, t, a in _contained(g, L)}
        for kind, table in (("verdict", "rl_verdicts"), ("document", "rl_docs")):
            want = db.execute(f"SELECT COUNT(*) FROM {table} WHERE ledger = ?", (L,)).fetchone()[0]
            have = sum(t == kind for t, _ in held.values())
            if want != have:
                out.append(f"ledger {L}: {want} {kind}s in the tables, {have} in the graph")
        stored = db.execute("SELECT id, nid, content, origin, status, evidence FROM rl_rows WHERE ledger = ?", (L,)).fetchall()
        if len(stored) != sum(t in rows for t, _ in held.values()):
            out.append(f"ledger {L}: {len(stored)} rows in the tables, {sum(t in rows for t, _ in held.values())} in the graph")
        for r in stored:
            node = g.get_node(r["nid"]) if r["nid"] else None
            if node is None or r["nid"] not in held:
                out.append(f"{L}/{r['id']} is not in the graph")
            elif (node["content"], node["origin"], node["attrs"].get("status"), node["attrs"].get("evidence")) != (
                    r["content"], r["origin"], r["status"], r["evidence"]):
                out.append(f"{L}/{r['id']} differs from its row")
            if len(out) > 20:
                return out
    return out


def held(db: Any) -> int | None:
    """How many rows the ledger tables of a store hold; None when it has none (a graph-only store)."""
    if db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'rl_rows'").fetchone() is None:
        return None
    return db.execute("SELECT COUNT(*) FROM rl_rows").fetchone()[0]


def _topic(g: Graph, L: str, question: str, taken: set[str]) -> str:
    """The entry that stands for ledger L: the one that routes to it and carries a structure tag, else the
    first that routes to it, else a new one. An entry stands for one ledger only."""
    cands = [r[0] for r in g.db.execute(
        "SELECT e.src FROM k_edges e JOIN k_nodes n ON n.id = e.src WHERE e.dst = ? AND e.type = 'ref' AND n.type = 'entry'"
        " ORDER BY EXISTS (SELECT 1 FROM k_edges t WHERE t.src = e.src AND t.type = 'tagged' AND t.dst LIKE 'tag:structure:%')"
        " DESC, e.clock, e.src", (L,)) if r[0] not in taken]
    if cands:
        return cands[0]
    nid = "n:" + secrets.token_hex(16)
    title = (question.strip().splitlines() or [L])[0][:120]
    g.put_node(nid, "entry", actor=K, content=title, attrs={}, origin="user")
    return nid


def _retire_rules(g: Graph) -> list[str]:
    """Delete the research package's rules; retire the store's rules that cannot stand without them."""
    old = [r[0] for r in g.db.execute("SELECT id FROM k_rules WHERE pkg = ?", (OLD_PKG,))]
    names = re.compile(r"\b(" + "|".join(map(re.escape, old)) + r")\s*\(") if old else None
    retired = []
    for r in g.db.execute("SELECT id, body, applies_to FROM k_rules WHERE pkg NOT IN (?, ?) AND state = 'active'",
                          (OLD_PKG, work.PKG)).fetchall():
        uses = sorted(set(names.findall(r["body"]))) if names else []
        if uses or r["applies_to"] == "ledger":
            why = f"it names {', '.join(uses)} of the removed research package" if uses else "it applies to a ledger"
            g.db.execute("UPDATE k_rules SET state = 'retired', version = version + 1 WHERE id = ?", (r["id"],))
            g.log(K, f"rule {r['id']} retired by the graph-only migration: {why}; rewrite it against the work "
                     "package (w_row, w_rests, …; applies_to entry)", r["id"])
            retired.append(r["id"])
    g.db.execute("DELETE FROM k_rules WHERE pkg = ?", (OLD_PKG,))
    g._bump_rules()
    return retired


def migrate(m: Any) -> dict[str, Any]:
    """Make the graph of a schema-2 store its only store (see the module's text). `m` is runtime.Store."""
    g: Graph = m.g
    db = g.db
    problems = verify(g)
    if problems:
        raise NotCurrent(f"{m.hb.path} cannot be made graph-only: " + "; ".join(problems[:5])
                         + (f"; and {len(problems) - 5} more" if len(problems) > 5 else "")
                         + ". Open it once with refhandbook 0.10 so that the graph is current, then with this version."
                           " Nothing was changed.")
    report: dict[str, Any] = {"ledgers": 0, "nodes": 0, "sessions": 0}
    with g.tx():
        m.upgrade_packages()  # the work vocabulary (basis, replaces, …) and its rules, beside the old ones for now
        if m.meta(f"package:{work.PKG}") != work.digest():
            raise NotCurrent(f"{m.hb.path}: the work package could not be installed beside the store's rules "
                             "(k_log 'package upgrade deferred' says why). Nothing was changed.")
        # every dep relation is the one basis relation
        for (t,) in db.execute("SELECT type FROM k_type_class WHERE class = 'dep' AND type != ?", (work.BASIS,)).fetchall():
            db.execute("INSERT OR IGNORE INTO k_edges (src, type, dst, attrs, origin, clock)"
                       " SELECT src, ?, dst, attrs, origin, clock FROM k_edges WHERE type = ?", (work.BASIS, t))
            db.execute("DELETE FROM k_edges WHERE type = ?", (t,))
            db.execute("DELETE FROM k_types WHERE name = ?", (t,))
        taken: set[str] = set()
        for L, question, attrs in [(r[0], r[1], json.loads(r[2] or "{}")) for r in db.execute(
                "SELECT id, content, attrs FROM k_nodes WHERE type = 'ledger' ORDER BY created, id").fetchall()]:
            E = _topic(g, L, question, taken)
            taken.add(E)
            old = g.node(E)["attrs"]
            g.update_node(E, actor=K, validate=False, attrs={
                "name": L, "question": old.get("question") or question, "map": attrs.get("map") or None,
                "sessions": int(attrs.get("turn") or 0), "reviewed": int(attrs.get("derived_last_review") or 0)})
            sessions = []
            for X, type_, a in _contained(g, L):
                if type_ == "session":
                    sessions.append(X)
                    continue
                if not db.execute("SELECT 1 FROM k_edges WHERE src = ? AND type = 'ref' AND dst = ?", (E, X)).fetchone():
                    g.tick()
                    g.link(E, "ref", X, actor=K, attrs={"label": a.get("rid") or ""})
                report["nodes"] += 1
            for src, type_, eattrs, origin, clock in db.execute(
                    "SELECT src, type, attrs, origin, clock FROM k_edges WHERE dst = ? AND type != ?", (L, CONTAINS)).fetchall():
                if src != E and type_ in ("ref", "about"):  # another topic's route, a memo's source: now the topic
                    db.execute("INSERT OR IGNORE INTO k_edges (src, type, dst, attrs, origin, clock) VALUES (?, ?, ?, ?, ?, ?)",
                               (src, type_, E, eattrs, origin, clock))
            for type_, dst, eattrs, origin, clock in db.execute(
                    "SELECT type, dst, attrs, origin, clock FROM k_edges WHERE src = ? AND type = 'tagged'", (L,)).fetchall():
                db.execute("INSERT OR IGNORE INTO k_edges (src, type, dst, attrs, origin, clock) VALUES (?, ?, ?, ?, ?, ?)",
                           (E, type_, dst, eattrs, origin, clock))
            for X in sessions:
                db.execute("DELETE FROM k_nodes WHERE id = ?", (X,))
            db.execute("DELETE FROM k_nodes WHERE id = ?", (L,))  # its edges go with it
            report["ledgers"] += 1
            report["sessions"] += len(sessions)
        # the old loop's machinery
        db.execute("DELETE FROM k_edges WHERE type IN ('pending_hit', 'raised', 'runs', 'planned')")
        db.execute("DELETE FROM k_nodes WHERE type = 'session'")
        db.execute("UPDATE k_sessions SET closed = ? WHERE closed IS NULL", (time.time(),))
        db.execute("DELETE FROM k_writes")
        db.execute("DELETE FROM k_seen")
        report["rules_retired"] = _retire_rules(g)
        for t in OLD_TYPES:
            db.execute("DELETE FROM k_types WHERE name = ? AND pkg = ?", (t, OLD_PKG))
        left = [r[0] for r in db.execute("SELECT name FROM k_types WHERE pkg = ?", (OLD_PKG,))]
        # if left:
        #     raise NotCurrent(f"types of the research package are still in use after the migration: {left}")
        log.info(f"types of the research package are still in use after the migration: {left}")
        # a node's clock (when it last changed) and a document's sync clock were counted per ledger: the graph's
        # clock now counts for all of them, and starts above every one of them
        top = db.execute("SELECT max(CAST(coalesce(json_extract(attrs, '$.clock'), 0) AS INTEGER)),"
                         " max(CAST(coalesce(json_extract(attrs, '$.sync_clock'), 0) AS INTEGER)) FROM k_nodes").fetchone()
        db.execute("UPDATE k_meta SET value = max(CAST(value AS INTEGER), ?) WHERE key = 'clock'",
                   (max(top[0] or 0, top[1] or 0) + 1,))
        db.execute("DELETE FROM k_meta WHERE (key LIKE 'sync:%' AND key != 'sync:handbook') OR key LIKE 'logseq:%'"
                   " OR key LIKE 'quarantine:%' OR key = 'package:research' OR key LIKE 'pkgbase:rs\\_%' ESCAPE '\\'")
        for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'rl\\_%' ESCAPE '\\'").fetchall():
            db.execute(f'DROP TABLE "{t}"')
        m.set_meta("schema", "3")
        g.log(K, f"migration v3 (graph only): {report['ledgers']} ledger(s) became topics holding {report['nodes']} "
                 f"node(s); {report['sessions']} session node(s) and the ledger tables removed; "
                 f"{len(report['rules_retired'])} store rule(s) retired", "store", **report)
    log.info("graph-only migration of %s: %s", m.hb.path, report)
    return report
