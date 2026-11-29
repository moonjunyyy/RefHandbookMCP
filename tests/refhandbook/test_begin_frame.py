"""research_begin prints the frame of the ledger's topic on one line ahead of the obligations: the
cards its entry bookmarks. Every view carries it, so a session that starts from the obligations alone
(brief), or after its context was compacted, is still told what to read before it derives."""

from refhandbook import entry_api

from .test_entry_graph import _card, _id, _row, g  # noqa: F401 (g is a fixture)
from .test_research import Turn, rs  # noqa: F401 (rs is a fixture)


def _frame(out: str) -> list[str]:
    return [ln for ln in out.splitlines() if ln.startswith("FRAME")]


def test_begin_names_the_cards_the_entry_bookmarks_before_the_obligations_in_every_view(rs, g):  # noqa: F811
    row, card = _row(rs), _card(rs)  # (_row runs session 1 and closes it)
    t = Turn(rs)
    assert _frame(t.begin(2)) == []  # no entry routes to the ledger: no line
    eid = _id(entry_api.entry_node("the log chart"))
    entry_api.ref(eid, "geo")
    entry_api.ref(eid, card)
    entry_api.ref(eid, row, label="E1")
    entry_api.bookmark(eid, row)
    assert _frame(t.begin(2)) == []  # a card it routes to without a bookmark, and a bookmarked row: not the frame
    entry_api.bookmark(eid, card)
    for view in ("recent", "brief", "full"):
        out = t.begin(2, view=view)
        (line,) = _frame(out)
        assert line.endswith(f"[{card.removeprefix('card:')}] A card an entry routes to")
        assert "open_entry each before deriving" in line and "E1" not in line
        assert out.index("\nFRAME") < out.index("OBLIGATIONS")
    entry_api.bookmark(eid, card, on=False)
    assert _frame(t.begin(2)) == []


def test_the_frame_lists_each_bookmarked_card_once_in_the_order_they_were_routed(rs, g):  # noqa: F811
    first = _card(rs)
    second = "card:" + rs.hb.save_entry(title="Where the topic's things are", condition="picking the topic up",
                                        objective="its places")["id"]
    a, b = _id(entry_api.entry_node("the topic")), _id(entry_api.entry_node("the same topic, a second entry"))
    for e in (a, b):
        entry_api.ref(e, "geo")
    for e, c in ((a, first), (a, second), (b, first)):  # two entries of the ledger bookmark the same card
        entry_api.ref(e, c)
        entry_api.bookmark(e, c)
    (line,) = _frame(Turn(rs).begin(1))
    assert line.count("A card an entry routes to") == 1
    assert line.index("A card an entry routes to") < line.index("Where the topic's things are")
    other = Turn(rs, "two")
    rs.init("two", "another question")
    assert _frame(other.begin(1)) == []  # another ledger's entry bookmarks nothing: the line is the ledger's own


def test_the_session_loop_card_says_what_the_frame_line_is_for(rs):  # noqa: F811
    card = "\n".join(i["text"] for i in rs.hb.get_entry("rs-n1")["items"])
    assert "A `FRAME` line ahead of the obligations" in card and "Open each with `open_entry`" in card
