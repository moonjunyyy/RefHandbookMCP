"""A model-origin row whose 'closure:' names only rows written within a day is warned at the write
(research_add, and research_set of its evidence): it was checked against the day's own work, not
against what stood before. A warning only: the row is written, nothing is refused."""

from refhandbook import research_api

from .test_entry_graph import g  # noqa: F401 (g is a fixture)
from .test_research import Turn, rs  # noqa: F401 (rs is a fixture)

WARN = "its closure names only rows written within a day"


def _age(g, seq: int, days: float) -> None:  # noqa: F811
    """Session `seq` of the ledger opened `days` ago."""
    g.db.execute("UPDATE k_sessions SET opened = opened - ? WHERE scope = 'geo' AND seq = ?", (days * 86400, seq))
    g.db.commit()


def test_a_closure_that_names_only_the_days_rows_is_warned_and_one_that_reaches_older_rows_is_not(rs, g):  # noqa: F811
    t = Turn(rs)
    t.begin(1)
    t.add("U", "a question", "user", "active")
    t.add("R", "what the term means", "user", "confirmed", evidence="stated")
    out = research_api.research_add("geo", t.T, "H", "a claim", "model", "proposed",
                                    evidence="closure: checked against R1", dep="R1")
    assert out.splitlines()[0] == "H1" and f"WARNING H1: {WARN} (R1)" in out  # R1 was written in this session
    t.carry("U1", "still open")
    t.end()
    _age(g, 1, 2)  # two days later
    t.begin(2)
    old = research_api.research_add("geo", t.T, "H", "a second claim", "model", "proposed",
                                    evidence="closure: checked against R1", dep="R1")
    assert old == "H2"  # it names a row that stood before the day: no warning
    t.add("R", "a second reading", "user", "confirmed", evidence="stated")
    mixed = research_api.research_add("geo", t.T, "H", "a third claim", "model", "proposed",
                                      evidence="closure: checked against R1 and R2", dep="R1 R2")
    assert mixed == "H3"  # one older row among them is enough
    fresh = research_api.research_add("geo", t.T, "E", "an object", "model", "proposed",
                                      evidence="closure: checked against R2, and against H3 (a)", dep="R2")
    assert f"WARNING E1: {WARN} (R2 H3)" in fresh  # rows of today only, however many
    assert rs._row("geo", "E1")["evidence"].startswith("closure:")  # written all the same


def test_only_a_model_rows_closure_that_names_rows_of_the_ledger_is_looked_at(rs, g):  # noqa: F811
    t = Turn(rs)
    t.begin(1)
    t.add("U", "a question", "user", "active")
    t.add("R", "what the term means", "user", "confirmed", evidence="stated")
    add = lambda sec, origin, evidence, dep="R1": research_api.research_add(  # noqa: E731
        "geo", t.T, sec, "a row", origin, "proposed" if sec != "R" else "confirmed", evidence=evidence, dep=dep)
    assert add("H", "user", "closure: checked against R1") == "H1"  # the user's row: not the model's closure
    assert add("H", "model", "followed from R1") == "H2"  # no closure in the cell
    assert add("H", "model", "closure: checked against the user's message, S119 and job:5ead56ca7c") == "H3"  # names no row
    assert add("H", "model", "closure: checked against ref:other/R1 and dev f0363a5") == "H4"  # another ledger's row, a hash
    assert add("H", "model", "closure: H5 itself", dep="") == "H5"  # its own id is not a row it was checked against
    out = research_api.research_set("geo", t.T, "H2", "evidence", "closure: checked against R1")
    assert out.splitlines()[0].startswith("H2.evidence:") and f"WARNING H2: {WARN} (R1)" in out  # at a later set too
    assert WARN not in research_api.research_set("geo", t.T, "H2", "content", "a row, reworded")
