"""Graph only: what "the research layer is gone and the graph is the store" means, as things that can be counted.

    no research command, module, page or rule is left, and no code writes a ledger table;
    a store of schema 2 opens as a graph-only store that holds everything its ledgers held;
    what a conversation is given at load is one order, short enough to arrive whole.

The store these run on was built by refhandbook 0.10 (data/make_v2_store.py): two ledgers, a cross-ledger dep,
a pending hit, verdicts, a document, an open and a closed session, an entry, a memo, two rules of the store."""

import asyncio
import re
import sqlite3
from pathlib import Path

import pytest

from refhandbook import Handbook, entry_api, graphs, query_api, server, work_api
from refhandbook.kernel import graph_only, runtime
from refhandbook.kernel.packages import work
from refhandbook.store import HandbookError

from .conftest import token, v2_store

SRC = Path(server.__file__).parent


@pytest.fixture
def old(tmp_path):
    return v2_store(tmp_path / "moon.db")


@pytest.fixture
def new(old):
    hb = Handbook(old)
    graphs.bind(hb)
    yield runtime.attach(hb)
    graphs.bind(None)


def _one(g, sql, *args):
    return g.db.execute(sql, args).fetchone()[0]


def _topic(g, name):
    return _one(g, "SELECT id FROM k_nodes WHERE type = 'entry' AND json_extract(attrs, '$.name') = ?", name)


# ── nothing of the research layer is left ────────────────────────────────

def test_no_research_command_is_registered():
    names = [t.name for t in asyncio.run(server.make().list_tools())]
    assert not [n for n in names if "research" in n or "ledger" in n]
    assert names[0] == "start"


def test_no_research_module_page_or_rule_is_left_and_no_code_reads_a_ledger_table():
    files = [p for p in SRC.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    assert not [p.name for p in files if "research" in p.name.lower()] and not (SRC / "research_pages").exists()
    for p in files:
        # the migration reads the tables once and drops them; opening asks only whether an old store has them
        if p.suffix != ".py" or p.name in ("graph_only.py", "runtime.py"):
            continue
        text = p.read_text()
        for gone in (r"\brl_[a-z]+", r"\bresearch_[a-z]+", r"\brs[-_][a-z]"):
            assert not re.search(gone, text), (p.name, gone)
    assert "rl_rows" not in (SRC / "kernel/runtime.py").read_text()
    assert not [r["id"] for r in work.RULES if not r["id"].startswith("w_")]


def test_what_a_conversation_is_given_at_load_is_one_order_and_arrives_whole():
    text = server.INSTRUCTIONS
    assert text.startswith("start opens a session: the first call of a conversation")
    assert len(text) <= server.MAX_INSTRUCTIONS <= 1000  # a client cuts what is long: nothing after the cut arrives
    assert "research" not in text and "ledger" not in text and " if " not in text.split("\n")[0]


# ── a store of schema 2 becomes a graph-only store ───────────────────────

def test_the_ledger_tables_are_gone_and_a_backup_of_the_store_is_kept(old, new):
    g = new.g
    assert new.schema() == 3
    assert not [r[0] for r in g.db.execute("SELECT name FROM sqlite_master WHERE name LIKE 'rl\\_%' ESCAPE '\\'")]
    assert not _one(g, "SELECT COUNT(*) FROM k_nodes WHERE type IN ('ledger', 'session')")
    assert not [r[0] for r in g.db.execute(
        "SELECT name FROM k_types WHERE pkg = 'research' OR name IN ('ledger', 'dep_ref', 'pending_hit', 'raised')")]
    backup = sqlite3.connect(f"{old}.pre-graph")
    assert backup.execute("SELECT COUNT(*) FROM rl_rows").fetchone()[0] == 12  # the store as it was


def test_each_ledger_is_a_topic_that_routes_to_everything_the_ledger_held(new):
    g = new.g
    geo, num = _topic(g, "geo"), _topic(g, "num")
    n = g.node(geo)
    assert n["content"] == "Log chart"  # the entry that routed to the ledger stands for it now
    assert n["attrs"]["question"] == "what the chart is" and n["attrs"]["map"].startswith("Q vector EL")
    assert n["attrs"]["sessions"] == 1 and g.node(num)["content"] == "natural numbers as a sum of Gaussians"
    rows = query_api.query("SELECT topic, id, type, state FROM rows ORDER BY topic, id").splitlines()[1:-1]
    assert rows == ["geo\tA1\tassumption\ton", "geo\tA2\tassumption\tproposed", "geo\tE1\tobject\testablished",
                    "geo\tE2\tobject\tsuperseded", "geo\tE3\tobject\testablished", "geo\tH1\tclaim\tundecided",
                    "geo\tK1\tplan\tblocked", "geo\tU1\tdirective\tactive", "geo\tthe sum\tobject\testablished",
                    "num\tE1\tobject\testablished", "num\tK1\tplan\tblocked", "num\tT1\tresult\ton", "num\tU1\tdirective\tactive"]
    assert _one(g, "SELECT COUNT(*) FROM k_nodes WHERE type IN (SELECT type FROM k_type_class WHERE class = 'row')") == 12
    labels = {r[0]: r[1] for r in g.db.execute(
        "SELECT json_extract(e.attrs, '$.label'), n.type FROM k_edges e JOIN k_nodes n ON n.id = e.dst WHERE e.src = ? AND e.type = 'ref'", (geo,))}
    assert {labels[k] for k in ("D1", "main", "smooth", "H1@main", "H1@smooth")} == {"document", "config", "verdict"}
    assert query_api.query("SELECT claim, config, verdict FROM verdicts ORDER BY config").splitlines()[1:3] == [
        "H1\tmain\tundecided", "H1\tsmooth\ttrue"]


def test_what_rested_on_what_still_does_within_a_topic_and_across_topics(new):
    g = new.g
    basis = sorted((g.node(e["src"])["attrs"]["xref"], g.node(e["dst"])["attrs"]["xref"]) for e in g.edges(type_=work.BASIS))
    assert basis == [("geo/E1", "geo/A1"), ("geo/E3", "geo/E2"), ("geo/H1", "geo/E1"), ("num/E1", "geo/E1"), ("num/E1", "num/T1")]
    assert not g.edges(type_="contains")


def test_what_was_open_in_the_ledgers_is_open_in_the_topics(new):
    out = entry_api.open_node("geo")
    assert "OPEN DIRECTIVES\n  U1 [active] derive the vector EL" in out
    assert "PLANS\n  K1 [blocked: user] await reaction" in out
    assert "RE-JUDGE (1): A2 [proposed]" in out  # H1 is undecided: its main verdict set it
    # the pending hit the old loop held open is what the topic's check says now
    assert "CHECK: 1 error, 0 warnings\n  ERROR E3: rests on E2, which is superseded" in out
    started = work_api.start()
    assert "geo · Log chart — 1 open directive, 1 plan, 1 to re-judge" in started
    assert "num · natural numbers as a sum of Gaussians — 1 open directive, 1 plan" in started


def test_the_sessions_of_the_old_loop_are_closed_and_work_goes_on_in_a_new_one(new):
    g = new.g
    assert not _one(g, "SELECT COUNT(*) FROM k_sessions WHERE closed IS NULL")
    s = token(work_api.start())
    assert work_api.add(s, "object", "the chart, corrected", "geo", basis=["E1"], by="entailed(E1)").startswith("E4 ")
    work_api.link(s, "geo/E4", "replaces", "geo/E2")
    work_api.link(s, "geo/E3", "basis", "geo/E4")
    work_api.unlink(s, "geo/E3", "basis", "geo/E2")
    assert "CHECK: 0 errors" in entry_api.open_node("geo"), entry_api.open_node("geo")
    # the graph's clock is above every clock a ledger counted by: a change shows as after the document's sync
    assert g.node(work_api.resolve(g, "geo/E4"))["attrs"]["clock"] > 20


def test_routes_tags_bookmarks_memos_and_the_users_cards_are_kept(new):
    g = new.g
    geo = _topic(g, "geo")
    refs = {e["attrs"].get("label"): e for e in g.edges(src=geo, type_="ref")}
    assert refs["E1"]["attrs"].get("bookmark") is True and "the sum" in refs  # its own labels, and a row of num
    assert "ledger" not in refs
    assert g.edges(src=work_api.resolve(g, "geo/H1"), type_="tagged")[0]["dst"] == "tag:linearity"
    assert [e["dst"] for e in g.edges(src="memo:geo/live", type_="about")] == [geo]
    assert new.hb.exists("where-the-chart-s-files-are")


def test_the_research_cards_are_replaced_by_the_servers_cards(new):
    ids = new.hb._column("SELECT id FROM entries")
    assert not [i for i in ids if i.startswith("rs-")]
    assert {"sys-correction", "sys-retrieve", "sys-verify", "sys-commands"} <= set(ids)
    assert new.hb.lookup("the user corrected something")[0]["id"] == "sys-correction"


def test_a_rule_of_the_store_that_named_the_research_package_is_retired_and_said_so(new):
    g = new.g
    assert not _one(g, "SELECT COUNT(*) FROM k_rules WHERE pkg = 'research'")
    assert {r["id"]: r["state"] for r in map(g.get_rule, ("rs_u_signal", "rs_w_no_signal"))} == {
        "rs_u_signal": "active", "rs_w_no_signal": "retired"}  # one named rs_row and applied to a ledger; one stands alone
    said = _one(g, "SELECT event FROM k_log WHERE ref = 'rs_w_no_signal' ORDER BY seq DESC LIMIT 1")
    assert "retired by the graph-only migration: it names rs_row" in said
    assert "migration v3 (graph only): 2 ledger(s) became topics" in _one(g, "SELECT event FROM k_log WHERE ref = 'store' ORDER BY seq DESC LIMIT 1")


def test_opening_it_again_changes_nothing(old, new):
    g = new.g
    before = g.db.execute("SELECT COUNT(*), SUM(version) FROM k_nodes").fetchone()[:], _one(g, "SELECT COUNT(*) FROM k_edges")
    graphs.bind(None)
    new.hb.close()
    again = runtime.attach(Handbook(old))
    assert again.schema() == 3
    assert (again.g.db.execute("SELECT COUNT(*), SUM(version) FROM k_nodes").fetchone()[:], _one(again.g, "SELECT COUNT(*) FROM k_edges")) == before


# ── a store that cannot be moved whole is left as it was ─────────────────

def _untouched(path):
    db = sqlite3.connect(path)
    try:
        return (db.execute("SELECT value FROM k_meta WHERE key = 'schema'").fetchone()[0],
                db.execute("SELECT COUNT(*) FROM rl_rows").fetchone()[0],
                db.execute("SELECT COUNT(*) FROM k_nodes WHERE type = 'ledger'").fetchone()[0])
    finally:
        db.close()


@pytest.mark.parametrize("damage, said", [
    ("INSERT INTO k_meta VALUES ('quarantine:geo', 'its round trip differs')", "ledger geo was quarantined"),
    ("UPDATE rl_rows SET content = 'changed behind the graph' WHERE ledger = 'geo' AND id = 'E1'", "geo/E1 differed from its row"),
    ("DELETE FROM k_nodes WHERE id = (SELECT nid FROM rl_rows WHERE ledger = 'num' AND id = 'T1')", "num/T1 was not in the graph"),
])
def test_an_image_that_is_not_what_the_tables_hold_is_brought_to_them_and_the_store_is_moved(old, damage, said):
    db = sqlite3.connect(old)
    db.execute("PRAGMA foreign_keys = ON")
    db.execute(damage)
    db.commit()
    rows = db.execute("SELECT ledger, id, nid, content FROM rl_rows").fetchall()  # the tables are the original
    db.close()
    m = runtime.attach(Handbook(old))
    g = m.g
    assert not m.blocked and not m.problems and m.schema() == 3 and graph_only.held(g.db) is None
    for ledger, rid, nid, content in rows:  # every row is a node with the table's text, routed from its topic
        assert g.node(nid)["content"] == content, f"{ledger}/{rid}"
        assert _one(g, "SELECT COUNT(*) FROM k_edges WHERE src = ? AND type = 'ref' AND dst = ?", _topic(g, ledger), nid) == 1
    assert _one(g, "SELECT COUNT(*) FROM k_edges WHERE type = 'basis'") == 5  # also what rested on a row drawn anew
    assert _one(g, "SELECT COUNT(*) FROM k_log WHERE event LIKE ?", f"migration v3: {said}%") == 1


def test_the_migration_can_be_tried_on_a_copy_first_and_the_store_is_only_read(old, capsys):
    from refhandbook import cli

    before = old.read_bytes()
    assert cli.main(["--db", str(old), "migrate-check"]) == 0
    out = capsys.readouterr().out
    assert "schema 2 -> 3 on a copy; the store itself was not changed" in out
    assert "13 statements" not in out and "12 statements (the tables held 12), 5 basis links, 2 topics" in out
    assert "  geo: 1 check error, e.g. E3: rests on E2, which is superseded" in out
    assert "  rule rs_w_no_signal retired by the graph-only migration" in out
    assert old.read_bytes() == before and not Path(f"{old}.pre-graph").exists()
    db = sqlite3.connect(old)
    db.execute("INSERT INTO k_meta VALUES ('quarantine:geo', 'its round trip differs')")
    db.commit()
    db.close()
    assert cli.main(["--db", str(old), "migrate-check"]) == 0  # no longer a refusal: drawn from the tables, and said
    assert "  migration v3: ledger geo was quarantined" in capsys.readouterr().out


def test_a_store_older_than_schema_2_is_refused_untouched(old):
    db = sqlite3.connect(old)
    db.execute("UPDATE k_meta SET value = '1' WHERE key = 'schema'")
    db.commit()
    db.close()
    m = runtime.attach(Handbook(old))  # it opens, without a graph: the reason is said at the call that needs one
    assert "refhandbook 0.10" in m.blocked and "was not touched" in m.blocked
    with pytest.raises(HandbookError, match="no longer reads"):
        m.g
    assert _untouched(old) == ("1", 12, 2)
