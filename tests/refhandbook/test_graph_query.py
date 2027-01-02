"""The compact read (query_api.query): one SELECT over the graph laid out as tables; it changes nothing and
reads nothing but those tables."""

import asyncio
import sqlite3

import pytest

from refhandbook import Handbook, entry_api, gates, graphs, query_api, server
from refhandbook.store import HandbookError

from .conftest import node_id as _id
from .test_entry_graph import g, rs  # noqa: F401 (fixtures)


def _topic(rs):  # noqa: F811
    e1 = rs.add("object", "the object\nits second line", by="user", evidence="followed")
    rs.add("object", "an old form of it", by="user", state="history", evidence="kept for the record")
    rs.add("assumption", "the chart is smooth", by="user", evidence="given")
    return e1


def _rows(out: str) -> list[str]:
    return out.splitlines()[1:]


def test_the_statements_of_a_topic_are_read_in_one_call(rs, g):  # noqa: F811
    e1 = _topic(rs)
    out = query_api.query("SELECT id, type, state, finished, by, head FROM rows WHERE topic = 'geo' ORDER BY id")
    assert out.splitlines() == ["id\ttype\tstate\tfinished\tby\thead", "A1\tassumption\ton\t0\tuser\tthe chart is smooth",
                                "E1\tobject\testablished\t0\tuser\tthe object",
                                "E2\tobject\thistory\t1\tuser\tan old form of it", "3 rows"]
    assert _rows(query_api.query("SELECT nid, name FROM rows r JOIN nodes USING (nid) WHERE r.id = 'E1'")) == [
        f"{e1}\tgeo/E1", "1 row"]


def test_a_join_gives_what_a_topic_routes_to_and_what_two_topics_share(rs, g):  # noqa: F811
    e1 = _topic(rs)
    eid = _id(entry_api.entry_node("the log chart, seen from elsewhere", name="other"))
    entry_api.ref(eid, e1, label="the object")
    entry_api.bookmark(eid, e1)
    entry_api.tag(eid, "charts")
    routed = query_api.query("SELECT r.id, l.label, l.bookmark FROM links l JOIN rows r ON r.nid = l.dst AND r.topic = 'other' "
                             f"WHERE l.src = '{eid}' AND l.type = 'ref'")
    assert _rows(routed) == ["the object\tthe object\t1", "1 row"]
    shared = query_api.query("SELECT nid, group_concat(topic, ' ') AS topics FROM (SELECT nid, topic FROM rows ORDER BY topic) "
                             "GROUP BY nid HAVING count(*) > 1")
    assert _rows(shared) == [f"{e1}\tgeo other", "1 row"]  # a statement two topics route to is one line in each
    tagged = query_api.query("WITH t AS (SELECT src FROM links WHERE type = 'tagged' AND dst = 'tag:charts') "
                             "SELECT n.type, n.head FROM nodes n JOIN t ON t.src = n.nid")
    assert _rows(tagged) == ["entry\tthe log chart, seen from elsewhere", "1 row"]
    reach = query_api.query("WITH RECURSIVE reach(nid) AS (SELECT '" + eid + "' UNION SELECT l.dst FROM links l "
                            "JOIN reach ON l.src = reach.nid WHERE l.type IN ('ref', 'tagged')) SELECT count(*) AS n FROM reach")
    assert _rows(reach) == ["3", "1 row"]  # the topic, the statement it routes to, its tag


def test_what_a_statement_rests_on_is_a_link(rs, g):  # noqa: F811
    _topic(rs)
    rs.add("claim", "the chart is conformal", basis=["E1", "A1"], by="entailed(E1, A1)")
    out = query_api.query("SELECT b.id FROM rows h JOIN links l ON l.src = h.nid AND l.type = 'basis' "
                          "JOIN rows b ON b.nid = l.dst WHERE h.id = 'H1' ORDER BY b.id")
    assert _rows(out) == ["A1", "E1", "2 rows"]


def test_cards_and_verdicts_are_tables_too(rs, g):  # noqa: F811
    rs.hb.save_entry(title="Disk full", condition="ENOSPC", items=[{"text": "df -h"}])
    assert _rows(query_api.query("SELECT id, kind, rev, nid FROM cards WHERE id = 'disk-full'")) == [
        "disk-full\tchecklist\t1\tcard:disk-full", "1 row"]
    assert _rows(query_api.query("SELECT type, head FROM nodes WHERE nid = 'card:disk-full'")) == ["card\tDisk full", "1 row"]
    assert _rows(query_api.query("SELECT count(*) AS n FROM verdicts")) == ["0", "1 row"]
    listed = query_api.query("tables")
    assert all(f"{name}(" in listed for name in query_api.TABLES) and "finished is 1 for done" in listed
    entry_api.tag("card:disk-full", "Storage")  # a tag is found by its head: its name is empty
    assert _rows(query_api.query("SELECT nid, head, name FROM nodes WHERE type = 'tag' AND head = 'Storage'")) == [
        "tag:storage\tStorage\t", "1 row"]
    assert "ledger" not in listed and "ledger" not in query_api.query.__doc__


def test_how_often_a_card_was_opened_is_a_table_and_whose_conversation_it_was_is_not_shown(rs, g):  # noqa: F811
    rs.hb.save_entry(title="Disk full", condition="ENOSPC", items=[{"text": "df -h"}])
    ask = "SELECT times, last IS NULL AS never FROM uses WHERE card = 'disk-full'"
    assert _rows(query_api.query(ask)) == ["0\t1", "1 row"]
    gates.note(rs.s, "card", "disk-full")
    assert _rows(query_api.query(ask)) == ["1\t0", "1 row"]
    for q in ("SELECT session FROM k_session_events", "SELECT * FROM main.k_session_events"):
        with pytest.raises(HandbookError, match="prohibited"):
            query_api.query(q)


@pytest.mark.parametrize("q, why", [
    ("DELETE FROM k_nodes", "one SELECT"),
    ("PRAGMA table_info(k_nodes)", "one SELECT"),
    ("SELECT * FROM rows; DELETE FROM k_nodes", "one statement"),
    ("SELECT * FROM k_sessions", "prohibited"),
    ("SELECT * FROM rl_rows", "no such table"),
    ("SELECT count(*) FROM k_sessions", "prohibited|not authorized"),
    ("SELECT name FROM sqlite_master", "prohibited"),
    ("WITH x AS (SELECT 1) INSERT INTO k_meta VALUES ('a', 'b')", r"not authorized: a write \(INSERT\) is not allowed here"),
    ("SELECT load_extension('x')", "not authorized"),
])
def test_nothing_is_changed_and_nothing_else_is_read(rs, g, q, why):  # noqa: F811
    before = g.db.execute("SELECT count(*) FROM k_nodes").fetchone()[0]
    with pytest.raises(HandbookError, match=why):
        query_api.query(q)
    assert g.db.execute("SELECT count(*) FROM k_nodes").fetchone()[0] == before
    entry_api.entry_node("the store's own connection writes as before")  # the authorizer went with the query


def test_rows_and_cells_are_cut_and_the_result_says_so(rs, g):  # noqa: F811
    _topic(rs)
    out = query_api.query("SELECT id, content FROM rows WHERE topic = 'geo' ORDER BY id", limit=2, width=12).splitlines()
    assert out[1] == "A1\tthe chart i…" and out[-1].startswith("2 rows; there are more")
    assert _rows(query_api.query("SELECT content FROM rows WHERE id = 'E1'"))[0] == "the object ⏎ its second line"


def test_a_query_that_runs_away_is_stopped(rs, g, monkeypatch):  # noqa: F811
    monkeypatch.setattr(query_api, "SECONDS", 0.2)
    with pytest.raises(HandbookError, match="stopped after 0.2 s"):
        query_api.query("WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT count(*) FROM n")


def test_a_store_in_a_file_is_read_through_a_read_only_connection_that_sees_each_write(tmp_path):
    hb = Handbook(tmp_path / "handbook.db")
    graphs.bind(hb)
    try:
        count = "SELECT count(*) AS n FROM nodes WHERE type = 'entry'"
        assert _rows(query_api.query(count)) == ["0", "1 row"]
        assert hb._query_db is not hb.db
        entry_api.entry_node("made after the reading connection was opened")
        assert _rows(query_api.query(count)) == ["1", "1 row"]
        with pytest.raises(sqlite3.Error):
            hb._query_db.execute("DELETE FROM k_nodes")
        with pytest.raises(HandbookError, match="prohibited"):
            query_api.query("SELECT * FROM k_sessions")
        hb._query_db.close()
        hb.close()
    finally:
        graphs.bind(None)


def test_the_tool_is_a_read(rs, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, "_handbook", rs.hb)
    s = server.make()
    tools = {t.name: t for t in asyncio.run(s.list_tools())}
    assert tools["query"].annotations.read_only_hint is True
    out = asyncio.run(s.call_tool("query", {"q": "SELECT count(*) AS n FROM rows"})).content[0].text
    assert out.splitlines() == ["n", "0", "1 row"]
