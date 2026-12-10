"""The kernel in the running server: the store's graph, its migrations and its package upgrades.

The graph is the store. What is known (nodes, their basis, the topics that route to them) is written to it
directly and read from it; the rules of the installed packages judge it. The cards are the one thing still
kept beside it (store.py): the graph holds their image, redrawn when a card changes.

Opening a store runs, once each and in order:

  schema 3  graph only (graph_only.migrate). A store of schema 2 kept its statements in ledger tables with
            the graph as their image; the image becomes the store, each ledger's topic takes what the
            ledger held, and the tables are dropped. The file is backed up to `<db>.pre-graph` first. Where the image
            is not what the tables hold, the table stands and the image is brought to it; nothing the
            store holds stops the move. A move that fails anyway is undone whole: the store stays as it
            was and is opened for reading, and writes to its graph are refused with the reason.
  packages  every open compares the installed package rules with the code's. A rule the store still has
            as installed is replaced by the new version; a rule the user has changed since is kept, and
            the conflict is logged (k_log 'package conflict').
  cards     the procedure cards that come with the server are loaded when their text changed (cards.py).

Opening never takes the server down. Every stage is run by itself: one that fails is undone, said (the
log; `Store.problems`, which start shows) and skipped, and the stages that do not need it still run. A
store this code cannot read at all (a newer schema; ledger tables older than schema 2) is not touched: it
gets no graph, and every call that needs one is refused by name, with what to do (`Store.blocked`).
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from collections.abc import Callable

from ..store import Handbook, HandbookError
from . import migrate
from .graph import Graph

log = logging.getLogger("refhandbook.kernel")
_ATTACH = threading.Lock()
SCHEMA_VERSION = 3


class Store:
    """One store's kernel graph and its bookkeeping."""

    def __init__(self, hb: Handbook, graph: bool = True):
        self.hb = hb
        self.blocked = ""  # why writes to the graph are refused: the store is not at this code's schema ("" when it is)
        self.problems: list[str] = []  # the stages of opening that failed and were skipped
        self._g: Graph | None = Graph(hb.db) if graph else None

    @property
    def g(self) -> Graph:
        """The graph. A store whose graph this code cannot read refuses here, by name, at the call that needs it."""
        if self._g is None:
            raise HandbookError(self.blocked)
        return self._g

    @g.setter
    def g(self, value: Graph) -> None:
        self._g = value

    # ── bookkeeping ──────────────────────────────────────────────────────

    def meta(self, key: str) -> str | None:
        r = self.g.db.execute("SELECT value FROM k_meta WHERE key = ?", (key,)).fetchone()
        return r[0] if r else None

    def set_meta(self, key: str, value: str | None) -> None:
        if value is None:
            self.g.db.execute("DELETE FROM k_meta WHERE key = ?", (key,))
        else:
            self.g.db.execute("INSERT OR REPLACE INTO k_meta VALUES (?, ?)", (key, value))

    def schema(self) -> int:
        v = self.meta("schema")
        if v is None and self.meta("kernel_status") == "active":
            return 1  # stores migrated by 0.7.0 recorded only their status
        return int(v or 0)

    # ── the cards' image ─────────────────────────────────────────────────

    def _handbook_fingerprint(self) -> str:
        h = hashlib.sha1()
        for sql in ("SELECT id, revision, updated_at FROM entries ORDER BY id",
                    "SELECT * FROM relations ORDER BY src, type, dst",
                    "SELECT * FROM relation_types ORDER BY name"):
            for row in self.hb.db.execute(sql):
                h.update(json.dumps(list(row), default=str).encode())
        return h.hexdigest()

    def sync_handbook(self) -> None:
        fp = self._handbook_fingerprint()
        if self.meta("sync:handbook") == fp:
            return
        with self.g.tx():
            kept = migrate.foreign_edges(self.g, migrate.HANDBOOK_IMAGE)  # an entry's refs to cards, their tags
            migrate.drop_handbook(self.g)
            migrate.handbook_to_graph(self.g, self.hb.export())
            migrate.restore_edges(self.g, kept)
            self.set_meta("sync:handbook", fp)

    # ── packages ─────────────────────────────────────────────────────────

    def upgrade_packages(self) -> list[str]:
        """Bring the installed package rules to this code's version, without ever making the store
        unopenable. Returns the rules kept against a new package version.

        A package rule the user changed or retired (its origin is no longer the kernel) is kept, and
        if the package changed it too the conflict is logged. A rule unchanged since install is
        replaced. A rule the package dropped is retired, unless another rule still uses it. If the
        new rules cannot stand beside the store's other rules, the model's proposals are retired
        first (they are advice, and say so in the log); if the user's own rules are what conflicts,
        the upgrade is deferred and logged, and the store keeps its installed version."""
        from .packages import VOCABULARIES
        from .packages import work as pkg

        for voc in VOCABULARIES:  # each by its own digest, before the rules that name their types
            if self.meta(f"package:{voc.PKG}") != voc.digest():
                with self.g.tx():
                    voc.install(self.g)
                    self.set_meta(f"package:{voc.PKG}", voc.digest())
        digest = pkg.digest()
        if self.meta(f"package:{pkg.PKG}") == digest:
            return []
        try:
            with self.g.tx():
                return self._upgrade(digest)
        except HandbookError as first:
            proposals = [r["id"] for r in self.g.active_rules() if r["authority"] == "proposed"]
            try:
                if not proposals:
                    raise
                with self.g.tx():
                    for rid in proposals:
                        self.g.db.execute("UPDATE k_rules SET state = 'retired', origin = 'kernel' WHERE id = ?", (rid,))
                        self.g.log("kernel", f"proposal {rid} retired: the package upgrade conflicts with the "
                                             f"proposals ({first}); re-propose against the new package", rid)
                    self.g._bump_rules()
                    return self._upgrade(digest)
            except HandbookError as e:
                with self.g.tx():
                    self.g.log("kernel", f"package upgrade deferred: {e}", f"package:{pkg.PKG}")
                log.error("package %s upgrade deferred in %s: %s", pkg.PKG, self.hb.path, e)
                return []

    def _upgrade(self, digest: str) -> list[str]:
        from .graph import rule_sha
        from .packages import work as pkg

        installed = {r["id"]: dict(r) for r in self.g.db.execute("SELECT * FROM k_rules WHERE pkg = ?", (pkg.PKG,))}
        keep = {rid for rid, row in installed.items() if row["origin"] != "kernel"}  # the user's decision stands
        new = {r["id"]: r for r in pkg.RULES}
        for rid in sorted(set(installed) - set(new) - keep):
            if installed[rid]["state"] == "retired":
                continue
            try:
                self.g.retire_rule(rid, actor="kernel")
                self.set_meta(f"pkgbase:{rid}", None)
            except HandbookError as e:  # another rule still uses it: it stays, as a rule of the store
                self.g.log("kernel", f"package dropped rule {rid}, kept: {e}", rid)
        pkg.install(self.g, skip=keep)
        conflicts = []
        for rid, spec in new.items():
            if rid in keep:
                if self.meta(f"pkgbase:{rid}") != rule_sha(spec) and rule_sha(installed[rid]) != rule_sha(spec):
                    conflicts.append(rid)  # both changed it: the user's stands, the package's is reported
                continue
            self.set_meta(f"pkgbase:{rid}", rule_sha(spec))
        for rid in conflicts:
            self.g.log("kernel", f"package conflict: rule {rid} kept as the user changed or retired it; the package "
                                 "has a new version", rid)
        self.set_meta(f"package:{pkg.PKG}", digest)
        if conflicts:
            log.warning("package %s upgraded in %s with %d conflict(s): %s", pkg.PKG, self.hb.path, len(conflicts), conflicts)
        return sorted(conflicts)


def _has_table(hb: Handbook, name: str) -> bool:
    return hb.db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone() is not None


def _schema(hb: Handbook) -> tuple[int, str]:
    """The store's kernel schema, and why this code cannot read its graph ("" when it can). Read before
    anything writes: a store this code cannot read is left exactly as it is."""
    schema = 0
    if _has_table(hb, "k_meta"):
        row = hb.db.execute("SELECT value FROM k_meta WHERE key = 'schema'").fetchone()
        status = hb.db.execute("SELECT value FROM k_meta WHERE key = 'kernel_status'").fetchone()
        try:
            schema = int(row[0]) if row else (1 if status and status[0] == "active" else 0)
        except ValueError:
            return 0, (f"REFUSED: {hb.path} says its kernel schema is {row[0]!r}, which is not a number. The store was "
                       "not touched, and this version neither reads nor writes its graph.")
        if schema > SCHEMA_VERSION:
            return schema, (f"REFUSED: {hb.path} has kernel schema {schema}, newer than this code ({SCHEMA_VERSION}): "
                            "upgrade the server instead of opening it. The store was not touched, and this version "
                            "neither reads nor writes its graph.")
    if schema < 2 and _has_table(hb, "rl_ledgers"):
        return schema, (f"REFUSED: {hb.path} keeps ledgers in tables this code no longer reads (kernel schema {schema}). "
                        "The store was not touched, and this version neither reads nor writes its graph: refhandbook "
                        "0.10, the last version that reads the tables, brings it to schema 2; then this version moves it.")
    return schema, ""


def _stage(m: Store, what: str, fn: Callable[[], object]) -> None:
    """One stage of opening, by itself. A stage that fails is undone, said (the log, `m.problems`) and
    skipped: the stages that do not need it still run, and the store opens."""
    db = m.hb.db
    try:
        fn()
        if db.in_transaction:  # each stage is durable by itself: a later one that fails undoes only its own work
            db.commit()
    except Exception as e:  # noqa: BLE001 — whatever it is, it does not take the server down
        if db.in_transaction:
            db.rollback()
        m.problems.append(f"{what} ({type(e).__name__}: {e})")
        log.exception("opening %s: %s failed and was skipped", m.hb.path, what)


def _mark(m: Store) -> None:
    if m.schema() < SCHEMA_VERSION:  # a store with no ledgers: nothing to move
        with m.g.tx():
            m.set_meta("schema", str(SCHEMA_VERSION))


def _sweep(m: Store) -> None:
    """A store moved by a version that left types of the research package behind is swept here."""
    from . import graph_only

    if m.g.db.execute("SELECT 1 FROM k_types WHERE pkg = ? LIMIT 1", (graph_only.OLD_PKG,)).fetchone():
        with m.g.tx():
            graph_only.sweep_old_vocabulary(m.g)


def attach(hb: Handbook) -> Store:
    """The store's graph: created on first use, with the store migrated, its packages and its cards current.

    It always returns a store, whatever the store holds (see the module's text): `blocked` says why writes
    to its graph are refused, `problems` which stages of opening were skipped."""
    m = getattr(hb, "_kernel", None)
    if m is not None:
        return m
    with _ATTACH:
        m = getattr(hb, "_kernel", None)
        if m is not None:
            return m
        from .. import cards
        from . import graph_only

        try:
            schema, why = _schema(hb)
            m = Store(hb, graph=not why)
        except Exception as e:  # noqa: BLE001 — not even its tables can be read or made: said, not thrown
            schema, why = 0, (f"REFUSED: {hb.path} could not be opened as a store ({type(e).__name__}: {e}). "
                              "Nothing was changed.")
            m = Store(hb, graph=False)
            log.exception("opening %s failed before its graph could be read", hb.path)
        if why:
            m.blocked = why
            log.error("%s", why)
            hb._kernel = m  # type: ignore[attr-defined]
            return m
        if schema == 2:
            try:
                if hb.backup("pre-graph"):
                    log.info("backed up %s to %s.pre-graph", hb.path, hb.path)
                graph_only.migrate(m)
                if hb.db.in_transaction:
                    hb.db.commit()
            except Exception as e:  # noqa: BLE001 — a store that cannot be moved stays as it was, and the server stays up
                if hb.db.in_transaction:
                    hb.db.rollback()
                m.blocked = ("REFUSED: this store could not be moved to the graph and is as it was, at schema 2 "
                             f"({type(e).__name__}: {e}). Reading it, the cards and the sandbox work; a write to its "
                             "graph is refused until a server version that completes the move opens it. `refhandbook "
                             "--db <store> migrate-check` repeats the move on a copy and says where it stops.")
                log.exception("the graph-only migration of %s failed: the store is left at schema 2 and opened "
                              "for reading", hb.path)
        if not m.blocked:
            _stage(m, "the package upgrade", m.upgrade_packages)
            _stage(m, "the schema mark", lambda: _mark(m))
            _stage(m, "the sweep of the removed package's types", lambda: _sweep(m))
        _stage(m, "the server's cards", lambda: cards.ensure(hb, m))
        _stage(m, "the cards' image", m.sync_handbook)
        _stage(m, "the blob sweep", m.g.prune_blobs)
        hb.on_change(m.sync_handbook)
        hb._kernel = m  # type: ignore[attr-defined]
        return m
