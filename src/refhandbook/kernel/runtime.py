"""The kernel in the running server: the store's graph, its migrations and its package upgrades.

The graph is the store. What is known (nodes, their basis, the topics that route to them) is written to it
directly and read from it; the rules of the installed packages judge it. The cards are the one thing still
kept beside it (store.py): the graph holds their image, redrawn when a card changes.

Opening a store runs, once each and in order:

  schema 3  graph only (graph_only.migrate). A store of schema 2 kept its statements in ledger tables with
            the graph as their image; the image becomes the store, each ledger's topic takes what the
            ledger held, and the tables are dropped. The file is backed up to `<db>.pre-graph` first. A
            store older than schema 2, or one whose image is not current, is refused untouched: the last
            version that reads the tables (0.10) brings it to schema 2.
  packages  every open compares the installed package rules with the code's. A rule the store still has
            as installed is replaced by the new version; a rule the user has changed since is kept, and
            the conflict is logged (k_log 'package conflict').
  cards     the procedure cards that come with the server are loaded when their text changed (cards.py).
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading

from ..store import Handbook, HandbookError
from . import migrate
from .graph import Graph

log = logging.getLogger("refhandbook.kernel")
_ATTACH = threading.Lock()
SCHEMA_VERSION = 3


class Store:
    """One store's kernel graph and its bookkeeping."""

    def __init__(self, hb: Handbook):
        self.hb = hb
        self.g = Graph(hb.db)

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


def attach(hb: Handbook) -> Store:
    """The store's graph: created on first use, with the store migrated, its packages and its cards current."""
    m = getattr(hb, "_kernel", None)
    if m is not None:
        return m
    with _ATTACH:
        m = getattr(hb, "_kernel", None)
        if m is not None:
            return m
        from .. import cards
        from . import graph_only

        kernel = _has_table(hb, "k_meta")
        if kernel:  # before anything writes to it: a store this code cannot read is left exactly as it is
            row = hb.db.execute("SELECT value FROM k_meta WHERE key = 'schema'").fetchone()
            status = hb.db.execute("SELECT value FROM k_meta WHERE key = 'kernel_status'").fetchone()
            schema = int(row[0]) if row else (1 if status and status[0] == "active" else 0)
            if schema > SCHEMA_VERSION:
                raise RuntimeError(f"{hb.path} has kernel schema {schema}, newer than this code "
                                   f"({SCHEMA_VERSION}); upgrade the server instead of opening it")
        else:
            schema = 0
        if schema < 2 and _has_table(hb, "rl_ledgers"):
            raise RuntimeError(f"{hb.path} keeps ledgers in tables this code no longer reads (kernel schema {schema}); "
                               "open it once with refhandbook 0.10, which brings it to schema 2, then with this version")
        if schema == 2 and hb.backup("pre-graph"):
            log.info("backed up %s to %s.pre-graph", hb.path, hb.path)
        m = Store(hb)
        if schema == 2:
            graph_only.migrate(m)
        m.upgrade_packages()
        if m.schema() < SCHEMA_VERSION:  # a store with no ledgers: nothing to move
            with m.g.tx():
                m.set_meta("schema", str(SCHEMA_VERSION))
        cards.ensure(hb, m)
        m.sync_handbook()
        m.g.prune_blobs()
        if hb.db.in_transaction:  # opening is a boundary: what it decided is durable before any tool runs
            hb.db.commit()
        hb.on_change(m.sync_handbook)
        hb._kernel = m  # type: ignore[attr-defined]
        return m
