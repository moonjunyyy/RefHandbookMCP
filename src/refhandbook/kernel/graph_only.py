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

The move does not refuse a store for what it holds. The tables were the original (0.10 wrote them first and
drew the image from them), so where the image is not what they hold the table stands: a row whose node differs
gives the node its text, a row with no node is drawn from the table, a ledger with no node (a quarantined one)
gets one. A type the research package left behind is deleted when nothing has it, and kept under the package
name "legacy" when something does. What cannot be drawn is said in the log (`migration v3: …`) and is in the
backup runtime.attach made before. If the move still fails, for a reason nobody foresaw, it is undone whole and
the store stays as it was: runtime.attach then opens it for reading and refuses writes, with the reason. It
never takes the server down."""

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
LEGACY_PKG = "legacy"  # a type the research package left behind and something still has
SEC_TYPE = {letter: t for t, letter in work.LETTER.items()}  # the section letter a row had → its node type
DEP_RE = re.compile(r"(?<![\w/])(?:[a-z_]+:)?(?:([A-Za-z0-9_.-]+)/)?([A-Z]\d+)(?!\w)")  # ID · ref:ID · ref:<ledger>/ID


class NotCurrent(RuntimeError):
    """The store cannot be moved. Nothing the store holds raises this any more (reconcile brings the image
    to the tables); it is kept for a move that cannot go on at all."""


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


def _key(status: str | None) -> str:
    """The state a status cell names: its first word ('superseded→E26' is superseded), as 0.10 drew it."""
    m = re.match(r"\s*([A-Za-z]+)", status or "")
    return m.group(1).lower() if m else ""


def reconcile(g: Graph) -> tuple[list[str], list[tuple[str, str, str]]]:
    """Bring the image to what the tables hold. The tables were the original, so where the two differ the
    table stands: a row whose node differs gives the node its text, a row with no node is drawn from the
    table, and a ledger with no node gets one. Returns what was done, one line each, and the rows drawn anew
    as (ledger, node, dep cell): their basis is linked once the work vocabulary is there (_link_drawn).
    Nothing here refuses: what cannot be drawn is said, and it is in the backup."""
    db = g.db
    notes: list[str] = []
    drawn: list[tuple[str, str, str]] = []
    for key, why in db.execute("SELECT key, value FROM k_meta WHERE key LIKE 'quarantine:%'").fetchall():
        notes.append(f"ledger {key[len('quarantine:'):]} was quarantined ({why[:120]}): what the graph lacks of it "
                     "is drawn from its tables")
    for lg in db.execute("SELECT id, question, turn, map FROM rl_ledgers ORDER BY id").fetchall():
        L = lg["id"]
        n = g.get_node(L)
        if n is not None and n["type"] == "missing":  # a placeholder a reference made: the ledger takes its place
            g.delete_node(L, actor=K)
            n = None
        if n is None:
            g.put_node(L, "ledger", actor=K, state="open", content=lg["question"], origin="user", validate=False,
                       attrs={"turn": lg["turn"], "map": lg["map"]})
            notes.append(f"ledger {L} had no node in the graph: drawn from its table")
        elif n["type"] != "ledger":
            notes.append(f"ledger {L}: the node of that name is a {n['type']}, so its rows are not moved (they are in the backup)")
            continue
        held = {i for i, _, _ in _contained(g, L)}
        for r in db.execute("SELECT * FROM rl_rows WHERE ledger = ? ORDER BY num, id", (L,)).fetchall():
            name, nid = f"{L}/{r['id']}", r["nid"]
            node = g.get_node(nid) if nid else None
            if node is not None and node["type"] == "missing":
                g.delete_node(nid, actor=K)
                node = None
            if node is None:
                type_ = SEC_TYPE.get(r["sec"])
                if not nid or type_ is None:
                    lacks = "it has no node id" if not nid else f"its section {r['sec']!r} is unknown"
                    notes.append(f"{name} was not in the graph and {lacks}: not drawn (it is in the backup)")
                    continue
                g.put_node(nid, type_, actor=K, state=_key(r["status"]), content=r["content"], origin=r["origin"],
                           validate=False,
                           attrs={"rid": r["id"], "sec": r["sec"], "xref": name, "num": r["num"], "status": r["status"],
                                  "evidence": r["evidence"], "dep": r["dep"], "grp": r["grp"],
                                  "turn_created": r["turn_created"], "turn_updated": r["turn_updated"],
                                  "clock": r["clock_updated"], "nid": nid})
                g.link(L, CONTAINS, nid, actor=K)
                drawn.append((L, nid, r["dep"]))
                notes.append(f"{name} was not in the graph: drawn from its row")
                continue
            if nid not in held:
                g.link(L, CONTAINS, nid, actor=K)
                notes.append(f"{name}: its node was not held by the ledger: linked")
            if (node["content"], node["origin"], node["attrs"].get("status"), node["attrs"].get("evidence")) != (
                    r["content"], r["origin"], r["status"], r["evidence"]):
                g.update_node(nid, actor=K, validate=False, state=_key(r["status"]), content=r["content"],
                              origin=r["origin"], attrs={"status": r["status"], "evidence": r["evidence"]})
                notes.append(f"{name} differed from its row: the row's text stands")
        now = _contained(g, L)
        for kind, table in (("verdict", "rl_verdicts"), ("document", "rl_docs")):
            want = db.execute(f"SELECT COUNT(*) FROM {table} WHERE ledger = ?", (L,)).fetchone()[0]
            have = sum(t == kind for _, t, _ in now)
            if want != have:
                notes.append(f"ledger {L}: {want} {kind}s in the tables, {have} in the graph: the difference is not "
                             "drawn (it is in the backup)")
    return notes, drawn


def _link_drawn(g: Graph, drawn: list[tuple[str, str, str]]) -> list[str]:
    """The basis links a row drawn by reconcile has and gives: its own dep cell, and the dep cells of the rows
    that rest on it (the image had no node to link them to). Read from the tables; a target that is not
    there is said."""
    if not drawn:
        return []
    new = {nid for _, nid, _ in drawn}
    nid_of = {(r["ledger"], r["id"]): r["nid"] for r in g.db.execute("SELECT ledger, id, nid FROM rl_rows")}
    notes = []
    for r in g.db.execute("SELECT ledger, id, nid, dep FROM rl_rows WHERE dep != '' ORDER BY ledger, num").fetchall():
        for lg, rid in DEP_RE.findall(r["dep"]):
            t = nid_of.get((lg or r["ledger"], rid))
            if r["nid"] not in new and t not in new:
                continue  # both were in the image, and so was their link
            if t and t != r["nid"] and g.get_node(r["nid"]) is not None and g.get_node(t) is not None:
                g.link(r["nid"], work.BASIS, t, actor=K)
            else:
                notes.append(f"{r['ledger']}/{r['id']} names {(lg + '/') if lg else ''}{rid} in its dep cell, which is "
                             "not there: no basis link")
    return notes


def sweep_old_vocabulary(g: Graph) -> dict[str, list[str]]:
    """The types the removed research package left in a store. One that no node and no link has is deleted;
    one that something still has is kept under the package name "legacy", so that what has it stays
    readable. Never an error, and it can be run again: a store moved before this existed is swept at open."""
    db = g.db
    gone, kept = [], []
    for (name,) in db.execute("SELECT name FROM k_types WHERE pkg = ? ORDER BY name", (OLD_PKG,)).fetchall():
        used = (db.execute("SELECT COUNT(*) FROM k_nodes WHERE type = ?", (name,)).fetchone()[0]
                + db.execute("SELECT COUNT(*) FROM k_edges WHERE type = ?", (name,)).fetchone()[0])
        if used:
            db.execute("UPDATE k_types SET pkg = ? WHERE name = ?", (LEGACY_PKG, name))
            kept.append(name)
        else:
            db.execute("DELETE FROM k_types WHERE name = ?", (name,))
            gone.append(name)
    if kept:
        g.log(K, f"types of the removed research package still in use, kept as {LEGACY_PKG}: {', '.join(kept)}", "store")
    if gone:
        g.log(K, f"types of the removed research package that nothing has, deleted: {', '.join(gone)}", "store")
    return {"deleted": gone, "kept": kept}


def _retire_store_rules(g: Graph) -> list[str]:
    """Retire the store's own rules that cannot stand without the research package: one that names one of
    its rules, or applies to a ledger. A rule already retired is not listed again."""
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
    if retired:
        g._bump_rules()
    return retired


def _retire_rules(g: Graph) -> list[str]:
    """Delete the research package's rules; retire the store's rules that cannot stand without them."""
    retired = _retire_store_rules(g)
    g.db.execute("DELETE FROM k_rules WHERE pkg = ?", (OLD_PKG,))
    g._bump_rules()
    return retired


def migrate(m: Any) -> dict[str, Any]:
    """Make the graph of a schema-2 store its only store (see the module's text). `m` is runtime.Store."""
    g: Graph = m.g
    db = g.db
    report: dict[str, Any] = {"ledgers": 0, "nodes": 0, "sessions": 0}
    with g.tx():
        notes, drawn = reconcile(g)  # the image is brought to the tables before anything is moved
        m.upgrade_packages()  # the work vocabulary (basis, replaces, …) and its rules, beside the old ones for now
        early: list[str] = []
        if m.meta(f"package:{work.PKG}") != work.digest():
            # rules of the store stand in the way: those that name the research package go with it anyway
            early = _retire_store_rules(g)
            m.upgrade_packages()
        if m.meta(f"package:{work.PKG}") != work.digest():
            # still not: the types and links alone, so that what the store holds is moved and can be read and
            # written. No check runs until the rules are in: every open tries them again (upgrade_packages)
            work.vocabulary(g)
            notes.append("the work package's rules could not be installed beside the store's rules (k_log 'package "
                         "upgrade deferred' says why): its types and links alone were installed, and the rules are "
                         "tried again at every open")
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
        notes += _link_drawn(g, drawn)
        # the old loop's machinery
        db.execute("DELETE FROM k_edges WHERE type IN ('pending_hit', 'raised', 'runs', 'planned')")
        db.execute("DELETE FROM k_nodes WHERE type = 'session'")
        db.execute("UPDATE k_sessions SET closed = ? WHERE closed IS NULL", (time.time(),))
        db.execute("DELETE FROM k_writes")
        db.execute("DELETE FROM k_seen")
        report["rules_retired"] = early + _retire_rules(g)
        # whatever the research package still has in k_types goes or is kept as legacy: never a reason to stop
        report["vocabulary"] = sweep_old_vocabulary(g)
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
        report["notes"] = len(notes)
        for line in notes[:500]:
            g.log(K, f"migration v3: {line}", "store")
        m.set_meta("schema", "3")
        g.log(K, f"migration v3 (graph only): {report['ledgers']} ledger(s) became topics holding {report['nodes']} "
                 f"node(s); {report['sessions']} session node(s) and the ledger tables removed; "
                 f"{len(report['rules_retired'])} store rule(s) retired", "store", **report)
    log.info("graph-only migration of %s: %s", m.hb.path, report)
    return report
