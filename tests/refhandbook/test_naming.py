"""A node is named the same way in every command (naming.py), and a name that is not there is refused with what it may
have meant: reports of 2026-12-28 (open_node, set, ref: no node …; add: no topic …; open_entry: no entry with id …)."""

from __future__ import annotations

import pytest

from refhandbook import entry_api, memo_api, naming, render, work_api
from refhandbook.store import HandbookError


@pytest.fixture
def named(w):
    other = w.topic("Heat", name="heat-kernel")
    e3 = w.add("claim", "the chart is conformal", by="user")
    h = w.add("claim", "the kernel is even", "heat-kernel", by="user")
    return w, e3, h, other


def test_every_command_takes_a_node_by_its_topic_and_short_name(named):
    w, nid, h, other = named
    short = w.g.node(nid)["attrs"]["rid"]
    name = f"geo/{short}"
    assert entry_api.open_node(name) == entry_api.open_node(nid)
    assert entry_api.refs(name, direction="in") == entry_api.refs(nid, direction="in")
    assert nid in entry_api.ref("heat-kernel", name, "from geo") and w.g.edges(src=other, type_="ref", dst=nid)
    assert "bookmark" in entry_api.bookmark("heat-kernel", name)
    assert entry_api.refs("heat-kernel").startswith(f"refs {other} out")
    assert entry_api.tag(name, "maps").startswith(f"tag {nid}") and w.g.edges(src=nid, type_="tagged")
    assert entry_api.unref("heat-kernel", name) == f"unref {other} -> {nid}"
    assert entry_api.entry_node("The heat kernel", id="heat-kernel", name="heat-kernel") == f"entry {other}: The heat kernel"
    memo_api.memo("write", key="m", text="read lately", about=[name, "heat-kernel"])
    assert {e["dst"] for e in w.g.edges(src="memo:m", type_="about")} == {nid, other}
    assert short in work_api.set_field(w.s, name, "evidence", "file:x")


def test_the_beginning_of_an_id_is_enough_when_no_other_begins_so(named):
    w, nid, h, _ = named
    assert naming.find(w.g, nid[:12]) == nid and entry_api.open_node(nid[:14]) == entry_api.open_node(nid)
    assert naming.find(w.g, nid[:6]) is None  # too short to be meant as one
    a, b = "n:" + "ab" * 16, "n:" + "ab" * 15 + "cd"
    for i in (a, b):
        w.g.put_node(i, "claim", actor="model", state="open", content="twins")
    assert naming.find(w.g, a[:20]) is None and naming.find(w.g, a) == a


def test_a_refusal_says_what_the_name_may_have_meant(named):
    w, nid, h, _ = named
    short = w.g.node(nid)["attrs"]["rid"]
    with pytest.raises(HandbookError, match=rf"a short name is a topic's own. Which of .*geo/{short}"):
        entry_api.open_node(short)
    with pytest.raises(HandbookError, match=r"no topic 'heat'\. Near it: heat-kernel"):
        entry_api.open_node("heat/E1")
    with pytest.raises(HandbookError, match=r"REFUSED: no topic 'heat_kernel'\. Near it: heat-kernel\."):
        w.add("claim", "x holds", "heat_kernel")
    with pytest.raises(HandbookError, match="No topic has it"):
        entry_api.open_node("Q99")
    with pytest.raises(HandbookError, match="REFUSED: no node 'n:0000'"):
        work_api.set_field(w.s, "n:0000", "state", "true")


def test_a_card_that_is_not_there_is_refused_with_the_ones_near(hb):
    hb.save_entry(title="Draw a heat map", condition="a map is to be drawn", items=[{"text": "draw"}])
    with pytest.raises(HandbookError, match=r"no entry with id 'draw-heat-map'\. Near it: draw-a-heat-map"):
        hb.get_entry("draw-heat-map")


def test_the_list_of_cards_holds_each_card_once_however_many_tags_it_has(hb):
    long = "the sweep is to be drawn " * 40
    hb.save_entry(title="Plot a sweep", condition=long, items=[{"text": "draw"}], tags=["data", "plot", "sweep"])
    out = render.index(hb.index("tag"))
    lines = [ln for ln in out.splitlines() if "[plot-a-sweep]" in ln]
    assert len(lines) == 3 and lines[1:] == ["  [plot-a-sweep]"] * 2
    assert lines[0].startswith("  [plot-a-sweep] Plot a sweep — the sweep") and len(lines[0]) < 220


def test_near_names_are_those_that_hold_the_word_then_those_spelled_alike():
    assert naming.near("dev", ["default", "devel", "dev-gpu", "build"])[:2] == ["devel", "dev-gpu"]
    assert naming.near("", ["a"]) == [] and naming.near("zzz", ["alpha", "beta"]) == []
