"""The graph read as a tree (entry_api.tree, tree_rows; the site's /handbook/tree): one parent a node, the rest of
what it rests on marked on its line — a reading, the graph keeping its shape."""

import pytest

from refhandbook import entry_api, graph_api
from refhandbook.entry_api import EntryError


def _chart(w):
    """A directive, a premise, an object resting on both (first on the directive), a claim on the object."""
    u = w.add("directive", "derive the chart")
    a = w.add("assumption", "the metric is diagonal", by="user")
    e = w.add("object", "the chart", basis=["U1", "A1"])
    h = w.add("claim", "the chart is conformal", basis=["E1"])
    return u, a, e, h


def test_a_topic_reads_as_its_nodes_each_under_the_first_node_of_the_topic_it_rests_on(w):
    u, a, e, h = _chart(w)
    lines = entry_api.tree("geo", depth=5).splitlines()
    assert lines[0] == "tree Log chart · down · depth 5 · 4 of 4 lines"
    assert lines[1] == f"U1 [active] directive: derive the chart  {u}"  # the directives first, then the other types
    assert lines[2] == f"  E1 [proposed] object: the chart +on A1  {e}"  # its other basis rides on its line
    assert lines[3] == f"    H1 [open] claim: the chart is conformal  {h}"
    assert lines[4] == f"A1 [on] assumption: the metric is diagonal  {a}"
    assert len(lines) == 5  # nothing is shown twice: a tree, not the graph


def test_the_depth_cuts_a_branch_and_says_how_much_is_below_it(w):
    _chart(w)
    lines = entry_api.tree("geo", depth=1).splitlines()
    assert lines[1].startswith("U1 [active] directive: derive the chart … 1 below")
    assert [x.split(" [")[0] for x in lines[1:]] == ["U1", "A1"]
    cut = entry_api.tree("geo", depth=5, k=2).splitlines()
    assert cut[0].endswith("2 of 4 lines") and cut[-1].startswith("… 2 more lines")


def test_a_node_reads_up_to_what_it_rests_on_across_topics_and_one_met_again_is_marked(w):
    u, a, e, h = _chart(w)
    w.topic("A quiet topic", name="quiet")
    q = w.add("result", "the metric of the paper", "quiet", by="user", evidence="given")
    x = w.add("claim", "the chart is the paper's", basis=["E1", "A1", q])
    up = entry_api.tree(x, "up", depth=4).splitlines()
    assert up[0].startswith("tree geo/H2 · ") and " · up · depth 4" in up[0]
    assert [line.split(" [")[0] for line in up[1:]] == ["geo/E1", "  geo/U1", "  geo/A1", "geo/A1", "quiet/T1"]
    assert up[4].endswith(f"(above)  {a}") and "(above)" not in up[3]
    # read down in its topic, the claim resting on another topic's node says so on its line
    down = entry_api.tree("geo", depth=5).splitlines()
    assert any(line.strip().startswith("H2 [open] claim:") and "↗ quiet/T1" in line for line in down)


def test_live_leaves_out_what_is_finished_unless_something_open_is_below_it(w):
    u, a, e, h = _chart(w)
    w.add("plan", "an old plan", basis=["U1"], state="done")
    w.set(u, "state", "done")
    names = [line.split(" [")[0].strip() for line in entry_api.tree("geo", depth=5, live=True).splitlines()[1:]]
    assert names == ["U1", "E1", "H1", "A1"]  # the done directive stays: its object is open; the done plan goes
    assert "K1" in entry_api.tree("geo", depth=5)


def test_a_node_read_down_is_its_branch_of_the_topic(w):
    u, a, e, h = _chart(w)
    lines = entry_api.tree(u, depth=5).splitlines()
    assert lines[0].startswith("tree geo/U1 · ") or lines[0].startswith("tree U1 · ")
    assert [line.split(" [")[0] for line in lines[1:]] == ["E1", "  H1"]


def test_what_cannot_be_read_as_a_tree_is_refused_with_what_to_do(w):
    with pytest.raises(EntryError, match="a topic rests on nothing"):
        entry_api.tree("geo", "up")
    with pytest.raises(EntryError, match="no node"):
        entry_api.tree("n:nothing")


def test_the_page_reads_the_same_rows(w):
    u, a, e, h = _chart(w)
    got = entry_api.tree_rows(w.g, "geo", depth=12, limit=3000)
    assert got["root"]["id"] == w.E and got["context"] == w.E and got["direction"] == "down" and got["cut"] == 0
    assert [(r["name"], r["depth"]) for r in got["rows"]] == [("U1", 0), ("E1", 1), ("H1", 2), ("A1", 0)]
    assert got["rows"][1]["also"] == ["A1"] and got["rows"][0]["finished"] is False
    assert graph_api.PREFIX == "/handbook/api/v1"  # where the page asks: GET <prefix>/tree?id=&dir=&depth=
