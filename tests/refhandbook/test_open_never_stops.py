"""Opening a store never takes the server down.

    what a store holds does not stop its move to the graph: a type the research package left behind is
    deleted, or kept as legacy when something has it;
    a move that fails anyway is undone whole: the store is as it was, opened for reading, and a write to its
    graph is refused with the reason: every other call goes on;
    a stage of opening that fails is skipped and said, and the rest opens;
    a store this code cannot read is not touched, and says so at the call that needs its graph.

The first deployment of the graph-only store (2026-12-10) raised from the middle of the move for a type
nothing used ('turn'), and the exception went up through every tool call, each of which ran the move again."""

import asyncio
import sqlite3

import pytest

from refhandbook import Handbook, cards, graphs, server
from refhandbook.kernel import graph_only, runtime
from refhandbook.kernel.packages import work
from refhandbook.store import HandbookError

from .conftest import v2_store


@pytest.fixture
def old(tmp_path):
    return v2_store(tmp_path / "moon.db")


@pytest.fixture(autouse=True)
def _unbound():
    yield
    graphs.bind(None)


def _sql(path, *statements):
    db = sqlite3.connect(path)
    for s in statements:
        db.execute(s)
    db.commit()
    db.close()


def _one(db, sql, *args):
    return db.execute(sql, args).fetchone()[0]


def _client(monkeypatch, hb):
    monkeypatch.setattr(server, "_handbook", hb)
    s = server.make()
    return lambda tool, **arguments: asyncio.run(s.call_tool(tool, arguments)).content[0].text


# ── what the research package left behind ───────────────────────────────

def test_a_type_the_old_package_left_behind_that_nothing_has_is_deleted_and_the_store_is_moved(old):
    _sql(old, "INSERT INTO k_types (name, kind, pkg) VALUES ('turn', 'scope', 'research')")
    m = runtime.attach(Handbook(old))
    db = m.g.db
    assert not m.blocked and not m.problems and m.schema() == 3
    assert _one(db, "SELECT COUNT(*) FROM k_types WHERE pkg = 'research'") == 0
    assert _one(db, "SELECT COUNT(*) FROM k_types WHERE name = 'turn'") == 0
    assert _one(db, "SELECT COUNT(*) FROM k_log WHERE event LIKE 'types of the removed research package that nothing has, deleted:%turn%'") == 1


def test_a_type_left_behind_that_a_node_still_has_is_kept_as_legacy_with_its_node(old):
    _sql(old, "INSERT INTO k_types (name, kind, pkg) VALUES ('turn', 'scope', 'research')",
         "INSERT INTO k_nodes (id, type, content) VALUES ('turn:geo:1', 'turn', 'a turn of an old loop')")
    m = runtime.attach(Handbook(old))
    db = m.g.db
    assert not m.blocked and m.schema() == 3
    assert _one(db, "SELECT pkg FROM k_types WHERE name = 'turn'") == graph_only.LEGACY_PKG
    assert m.g.node("turn:geo:1")["content"] == "a turn of an old loop"
    assert _one(db, "SELECT COUNT(*) FROM k_types WHERE pkg = 'research'") == 0


def test_a_store_moved_by_the_version_that_left_a_type_behind_is_swept_when_it_is_opened(old):
    first = Handbook(old)
    assert runtime.attach(first).schema() == 3
    first.db.close()
    _sql(old, "INSERT INTO k_types (name, kind, pkg) VALUES ('turn', 'scope', 'research')")  # as that version left it
    m = runtime.attach(Handbook(old))
    assert not m.problems and _one(m.g.db, "SELECT COUNT(*) FROM k_types WHERE pkg = 'research'") == 0


# ── a move that fails ───────────────────────────────────────────────────

def test_a_move_that_fails_leaves_the_store_as_it_was_open_for_reading_and_refuses_writes_with_the_reason(old, monkeypatch):
    def fails(m):
        m.g.db.execute("DELETE FROM rl_rows")  # what it did before it failed is undone
        raise KeyError("something nobody foresaw")

    monkeypatch.setattr(graph_only, "migrate", fails)
    hb = Handbook(old)
    m = runtime.attach(hb)  # it does not raise
    assert "something nobody foresaw" in m.blocked and "as it was, at schema 2" in m.blocked
    assert m.schema() == 2 and _one(m.g.db, "SELECT COUNT(*) FROM rl_rows") == 12
    assert runtime.attach(hb) is m  # and the move is not run again at every call
    call = _client(monkeypatch, hb)
    assert "nodes(" in call("query", q="tables") and "n\n" in call("query", q="SELECT COUNT(*) AS n FROM nodes")
    assert call("lookup", situation="a command is refused")  # the cards answer
    for tool, arguments in (("start", {}), ("entry_node", {"title": "a topic"}), ("memo", {"action": "write", "key": "k", "text": "t"})):
        with pytest.raises(Exception, match="could not be moved to the graph .*something nobody foresaw"):
            call(tool, **arguments)
    assert call("memo", action="list") is not None  # the reading half of a mixed tool goes on


def test_when_the_rules_cannot_be_installed_the_store_is_moved_with_the_types_alone_and_the_rules_come_later(old, monkeypatch):
    real = runtime.Store.upgrade_packages
    monkeypatch.setattr(runtime.Store, "upgrade_packages", lambda self: [])  # as when the store's rules stand in the way
    m = runtime.attach(Handbook(old))
    db = m.g.db
    assert not m.blocked and m.schema() == 3 and graph_only.held(db) is None
    assert _one(db, "SELECT COUNT(*) FROM k_edges WHERE type = 'basis'") == 5
    assert _one(db, "SELECT COUNT(*) FROM k_log WHERE event LIKE 'migration v3: the work package''s rules could not be installed%'") == 1
    assert m.meta(f"package:{work.PKG}") != work.digest()
    m.hb.db.close()
    monkeypatch.setattr(runtime.Store, "upgrade_packages", real)
    again = runtime.attach(Handbook(old))  # the next open installs them
    assert not again.problems and again.meta(f"package:{work.PKG}") == work.digest()


# ── a stage that fails ──────────────────────────────────────────────────

def test_a_stage_of_opening_that_fails_is_skipped_and_said_and_the_rest_opens(old, monkeypatch):
    def fails(hb, m):
        raise OSError("the card files are gone")

    monkeypatch.setattr(cards, "ensure", fails)
    hb = Handbook(old)
    m = runtime.attach(hb)
    assert not m.blocked and m.schema() == 3
    assert m.problems == ["the server's cards (OSError: the card files are gone)"]
    out = _client(monkeypatch, hb)("start")
    assert out.startswith("SESSION ") and "STORE: opening skipped the server's cards (OSError: the card files are gone)" in out
    assert "TOPICS:" in out  # the graph works


# ── a store this code cannot read ───────────────────────────────────────

def test_a_store_newer_than_the_code_is_not_touched_and_says_so_at_every_call_that_needs_its_graph(old, monkeypatch):
    _sql(old, "UPDATE k_meta SET value = '99' WHERE key = 'schema'")
    before = _one(sqlite3.connect(old), "SELECT COUNT(*) FROM k_types")
    hb = Handbook(old)
    m = runtime.attach(hb)
    assert "kernel schema 99, newer than this code" in m.blocked
    with pytest.raises(HandbookError, match="newer than this code"):
        graphs.bind(hb) or graphs.G()
    call = _client(monkeypatch, hb)
    for tool, arguments in (("start", {}), ("query", {"q": "SELECT 1"})):
        with pytest.raises(Exception, match="newer than this code"):
            call(tool, **arguments)
    hb.db.close()
    after = sqlite3.connect(old)  # nothing was installed, upgraded or marked
    assert _one(after, "SELECT COUNT(*) FROM k_types") == before
    assert _one(after, "SELECT value FROM k_meta WHERE key = 'schema'") == "99"
