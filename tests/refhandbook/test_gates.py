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


# ── the content the server can see: an absence claimed, a finished directive's check line ──

def _frame_check_card(w, hb):
    """A card tagged `check` in the topic's frame, as the project's '답 전 검사' card is."""
    E = w.topic()
    hb.save_entry(title="Reply check", condition="about to reply in this topic", tags=["check"],
                  items=[{"text": "retrieve, derive, compare"}], atomic=True)
    graphs.G()
    entry_api.ref(E, "card:reply-check", "check")
    entry_api.bookmark(E, "card:reply-check")
    return E


def _enter(w, E, *cards):
    read(w, "sys-intent", "sys-types", "sys-enter", "sys-ungrounded", "sys-evidence", *cards)
    entry_api.refs(E, order="bookmarked", session=w.s)


def test_a_model_statement_of_absence_waits_for_the_absence_card_a_query_and_a_failed_call(w):
    E = w.topic()
    _enter(w, E)
    out = refused(w.add, "claim", "the step from the pair to the line is a gap: nothing proves it")
    assert "sys-absence" in out and "query(" in out and "not found:" in out
    read(w, "sys-refusal", "sys-absence")
    from refhandbook import query_api
    query_api.query("SELECT id FROM rows WHERE topic = 'geo'", session=w.s)
    out = refused(w.add, "claim", "the step from the pair to the line is a gap: nothing proves it")
    assert "not found:" in out and "query(" not in out
    read(w, "sys-refusal")
    w.add("claim", "the step from the pair to the line is a gap: nothing proves it",
          evidence="not found: query(rows of geo for 'pair line'), open_node(E)")
    # a user's statement, a plan, and a statement that claims no lack pass as before
    read(w, "sys-origin")
    w.add("claim", "the step from the pair to the line is a gap", by="user")
    w.add("plan", "look for the gap in the record")
    w.add("claim", "the pair balance holds at every zero")


def test_a_finished_directive_in_a_topic_with_a_check_card_carries_its_check_line_citing_nodes_the_session_read(w, hb):
    E = _frame_check_card(w, hb)
    _enter(w, E, "reply-check")
    h = w.add("claim", "the chart is log")
    u = w.add("directive", "Say where the chart stands")
    server.lookup("where the chart stands", session=w.s)
    read(w, "sys-no-card")
    w.set(u, "state", "answered")
    out = refused(w.end)
    assert "check:" in out and "reply-check" in out
    read(w, "sys-refusal")
    w.set(u, "evidence", "chat: now. check: 회수 H1 · 유도 ok · 금지선 0 · 반론 0 · 입장 유지")
    out = refused(w.end)
    assert f"open_node({h!r}" in out and "H1" in out
    read(w, "sys-refusal")
    entry_api.open_node(h, session=w.s)
    assert w.end().startswith("ENDED")


def test_a_check_line_that_names_no_node_of_the_topic_or_nothing_at_all_is_refused(w, hb):
    E = _frame_check_card(w, hb)
    _enter(w, E, "reply-check")
    u = w.add("directive", "Say where the chart stands")
    server.lookup("where the chart stands", session=w.s)
    read(w, "sys-no-card")
    w.set(u, "state", "done")
    w.set(u, "evidence", "check: 회수 Z99 · 유도 ok")
    assert "Z99" in refused(w.end)
    read(w, "sys-refusal")
    w.set(u, "evidence", "check: 유도 ok · 금지선 0")
    assert "cites no node" in refused(w.end)
    read(w, "sys-refusal")
    w.set(u, "evidence", "check: 회수 not found: query(rows of geo for 'chart stands') · 유도 ok")
    assert w.end().startswith("ENDED")


def test_a_query_whose_result_holds_a_node_counts_as_reading_it(w, hb):
    from refhandbook import query_api
    E = _frame_check_card(w, hb)
    _enter(w, E, "reply-check")
    h = w.add("claim", "the chart is log")
    u = w.add("directive", "Say where the chart stands")
    server.lookup("where the chart stands", session=w.s)
    read(w, "sys-no-card")
    query_api.query("SELECT topic, id, head FROM rows WHERE topic = 'geo' AND type = 'claim'", session=w.s)
    w.set(u, "state", "answered")
    w.set(u, "evidence", f"check: 회수 H1 {h} · 유도 ok")
    assert w.end().startswith("ENDED")


def test_a_topic_without_a_check_card_asks_for_no_check_line(w):
    E = w.topic()
    _enter(w, E)
    u = w.add("directive", "Say where the chart stands")
    server.lookup("where the chart stands", session=w.s)
    read(w, "sys-no-card")
    w.set(u, "state", "answered")
    assert w.end().startswith("ENDED")
