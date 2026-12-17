"""The gates (gates.py): a write waits until its session has read what it needs, and the refusal says what."""

import pytest

from refhandbook import entry_api, gates, graphs, server, work_api
from refhandbook.store import HandbookError

from .conftest import Work


@pytest.fixture
def w(hb, monkeypatch):
    monkeypatch.setattr(gates, "ENABLED", True)
    monkeypatch.setattr(server, "_handbook", hb)
    graphs.G()  # the server's cards are loaded
    return Work(hb)


def read(w, *cards):
    for c in cards:
        server.open_entry(c, session=w.s)


def refused(fn, *a, **kw) -> str:
    with pytest.raises(HandbookError) as e:
        fn(*a, **kw)
    assert "Nothing was" in str(e.value)
    return str(e.value)


def test_the_server_holds_the_cards_the_gates_name(w, hb):
    for c, _why, _test in gates.CARDS:
        assert hb.exists(c), c
    for c in (gates.NO_CARD, gates.REFUSAL, gates.ENTER):
        assert hb.exists(c), c


def test_start_lists_the_gates_and_a_read_with_a_closed_session_is_refused(w):
    assert "GATES:" in work_api.start()
    E = w.topic()
    with pytest.raises(HandbookError, match="no open session"):
        entry_api.refs(E, session="S999-none")


def test_a_directive_waits_for_the_intent_card_and_the_refusal_counts(w):
    w.topic()
    out = refused(w.add, "directive", "Chart the log measure")
    assert "sys-intent" in out and "sys-types" in out and "sys-refusal" in out
    read(w, "sys-intent", "sys-types", "sys-refusal")
    w.add("directive", "Chart the log measure")


def test_after_a_directive_the_next_write_waits_for_a_lookup_and_the_lookup_for_a_card(w):
    w.topic()
    read(w, "sys-intent", "sys-types")
    w.add("directive", "Chart the log measure")
    assert "lookup(" in refused(w.add, "plan", "draw the chart")
    read(w, "sys-refusal")
    server.lookup("the user corrected something", session=w.s)
    out = refused(w.add, "plan", "draw the chart")
    assert "settle lookup" in out and "sys-no-card" in out
    read(w, "sys-refusal", "sys-no-card")
    w.add("plan", "draw the chart")


def test_any_refusal_makes_the_next_write_wait_for_the_refusal_card(w):
    w.topic()
    read(w, "sys-types")
    refused(w.add, "plan", "one. two. three.")  # three statements: refused by add itself
    assert "sys-refusal" in refused(w.add, "plan", "draw the chart")
    read(w, "sys-refusal")
    w.add("plan", "draw the chart")


def test_a_statement_in_a_topic_waits_for_the_topic_sys_enter_and_the_cards_it_bookmarks(w, hb):
    E = w.topic()
    hb.save_entry(title="Log chart map", condition="working in the log chart topic", items=[{"text": "read the map"}],
                  atomic=True)
    graphs.G()
    entry_api.ref(E, "card:log-chart-map", "map")
    entry_api.bookmark(E, "card:log-chart-map")
    read(w, "sys-types", "sys-ungrounded")
    out = refused(w.add, "claim", "the chart is log")
    assert "refs(" in out and "sys-enter" in out and "log-chart-map" in out
    read(w, "sys-refusal", "sys-enter", "log-chart-map")
    entry_api.refs(E, order="bookmarked", session=w.s)
    w.add("claim", "the chart is log")


def test_a_verdict_on_a_claim_resting_on_a_document_waits_for_a_reading_of_it(w):
    E = w.topic()
    read(w, "sys-types", "sys-document", "sys-use", "sys-ungrounded", "sys-enter", "sys-verify", "sys-reading")
    entry_api.refs(E, session=w.s)
    d = w.add("document", "another AI's draft")
    assert "type='reading'" in refused(w.add, "claim", "its step 3 holds", basis=[d], state="true")
    read(w, "sys-refusal")
    w.add("reading", "the draft says step 3 follows from step 2", basis=[d])
    w.add("claim", "its step 3 holds", basis=[d], state="true")


def test_correcting_another_sessions_node_waits_for_the_correction_card_and_a_second_correction_for_the_repeat(w, hb):
    E = w.topic()
    read(w, "sys-types", "sys-ungrounded", "sys-enter")
    entry_api.refs(E, session=w.s)
    h = w.add("claim", "the chart is log")
    w.end(idle="a test writes without a user")
    w2 = Work(hb)
    assert "sys-correction" in refused(w2.set, h, "text", "the chart is a log chart")
    read(w2, "sys-refusal", "sys-correction", "sys-enter")
    entry_api.refs(E, session=w2.s)
    w2.set(h, "text", "the chart is a log chart")
    w2.end(idle="a test writes without a user")
    w3 = Work(hb)
    assert "sys-repeated-correction" in refused(w3.set, h, "text", "the chart is the log chart")


def test_a_new_topic_that_shares_an_existing_topics_words_needs_why_new(w):
    w.topic(title="Log measure chart of the chain", name="geo")
    with pytest.raises(HandbookError, match="why_new"):
        entry_api.entry_node("Chain log measure revisited", name="geo2")
    out = entry_api.entry_node("Chain log measure revisited", name="geo2", why_new="it studies the dual measure, not the chart")
    assert out.startswith("entry ")


def test_with_the_gates_off_nothing_is_refused_for_reading(w, monkeypatch):
    monkeypatch.setattr(gates, "ENABLED", False)
    w.topic()
    w.add("directive", "Chart the log measure")
    w.add("claim", "the chart is log")
    assert "GATES:" not in work_api.start()
