"""Opening a store (kernel/runtime.py): a new one is graph-only from the start, the packages are kept current
without undoing what the user changed, and a store this code cannot read is left as it is."""

import sqlite3

import pytest

from refhandbook import Handbook
from refhandbook.kernel import runtime
from refhandbook.kernel.packages import work


def test_a_new_store_is_graph_only_with_the_work_package_and_the_servers_cards(tmp_path):
    hb = Handbook(tmp_path / "new.db")
    m = runtime.attach(hb)
    assert m.schema() == 3 and runtime.attach(hb) is m
    assert m.meta("package:work") == work.digest()
    assert {r["id"] for r in m.g.active_rules()} == {r["id"] for r in work.RULES}
    assert hb.exists("sys-correction") and m.g.get_node("card:sys-correction")["type"] == "card"
    assert not (tmp_path / "new.db.pre-graph").exists()  # nothing was moved: nothing to back up
    tables = [r[0] for r in hb.db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    assert not [t for t in tables if t.startswith("rl_")]


def test_what_opening_decided_is_durable_before_any_tool_runs(tmp_path):
    path = tmp_path / "s.db"
    runtime.attach(Handbook(path))
    other = sqlite3.connect(path)  # another connection sees it: nothing waits in an open transaction
    assert other.execute("SELECT value FROM k_meta WHERE key = 'schema'").fetchone()[0] == "3"
    assert other.execute("SELECT COUNT(*) FROM entries WHERE id LIKE 'sys-%'").fetchone()[0] > 40


def test_a_newer_store_is_left_exactly_as_it_is(tmp_path):
    path = tmp_path / "s.db"
    hb = Handbook(path)
    m = runtime.attach(hb)
    with m.g.tx():
        m.set_meta("schema", "9")
    hb.db.commit()
    hb.close()
    before = path.read_bytes()
    newer = Handbook(path)
    m = runtime.attach(newer)  # it opens without a graph, and says why at the call that needs one
    assert "kernel schema 9, newer than this code" in m.blocked
    with pytest.raises(Exception, match="kernel schema 9, newer than this code"):
        m.g
    newer.close()
    assert path.read_bytes() == before


def test_a_package_upgrade_replaces_installed_rules_and_keeps_the_users(tmp_path, monkeypatch):
    hb = Handbook(tmp_path / "s.db")
    m = runtime.attach(hb)
    g = m.g
    mine = dict(g.get_rule("w_o_plan"))
    g.define_rule("w_o_plan", "obligation", mine["body"], actor="user", applies_to="entry", severity="info",
                  message="PLAN {R}: mine")  # the user rewords a package rule
    changed = [dict(r, message=r["message"] + " (new)") if r["id"] in ("w_o_plan", "w_o_directive") else r for r in work.RULES]
    monkeypatch.setattr(work, "RULES", changed)
    assert m.upgrade_packages() == ["w_o_plan"]  # both changed it: the user's stands, and the conflict is reported
    assert g.get_rule("w_o_plan")["message"] == "PLAN {R}: mine"
    assert g.get_rule("w_o_directive")["message"].endswith("(new)")
    assert "package conflict: rule w_o_plan kept" in g.db.execute(
        "SELECT event FROM k_log WHERE ref = 'w_o_plan' ORDER BY seq DESC LIMIT 1").fetchone()[0]
    assert m.upgrade_packages() == []  # current: nothing to do


def test_remote_stores_attach_on_open(tmp_path):
    from refhandbook import remote

    hb = remote.UserStores(tmp_path)("moon")
    assert hb._kernel.schema() == 3 and hb.exists("sys-correction")
