"""The gates (gates.py): what a write needed and its session had not read is queued, mandatory, and the write
goes through; the write's result says what was queued."""

import pytest

from refhandbook import entry_api, gates, graphs, server, work_api, workqueue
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


def queued(w) -> list[str]:
    """What is queued, mandatory, for the session: card ids and task texts (the near statements: test_near.py)."""
    g = graphs.G()
    return [r[0] or r[1] for r in g.db.execute(
        "SELECT ref, text FROM k_queue WHERE state = 'ready' AND mandatory = 1 AND lane = 'session' AND session = ?"
        " AND kind != 'near' ORDER BY id", (w.s,))]


def test_the_server_holds_the_cards_the_gates_name(w, hb):
    for c, _why, _test in gates.CARDS:
        assert hb.exists(c), c
    for c in (gates.NO_CARD, gates.REFUSAL, gates.ENTER, workqueue.INTAKE):
        assert hb.exists(c), c


def test_start_hands_the_first_item_and_a_read_with_a_closed_session_is_refused(w):
    out = work_api.start()
    assert "HAVE (" in out and "IN HAND" in out and workqueue.INTAKE in out
    E = w.topic()
    with pytest.raises(HandbookError, match="no open session"):
        entry_api.refs(E, session="S999-none")


def test_a_directive_goes_through_and_queues_the_intent_card_and_the_lookup_of_its_card(w):
    w.topic()
    out = work_api.add(w.s, "directive", "Chart the log measure", "geo")
    assert out.startswith("U1 ") and "QUEUED" in out and "went through" in out
    q = queued(w)
    assert "sys-intent" in q and "sys-types" in q
    assert any(t.startswith("lookup the card for what U1 asks") for t in q)


def test_a_card_already_read_is_not_queued_again(w):
    w.topic()
    read(w, "sys-intent", "sys-types")
    w.add("directive", "Chart the log measure")
    q = queued(w)
    assert "sys-intent" not in q and "sys-types" not in q


def test_what_a_write_needed_is_done_once_the_session_has_read_it_and_is_not_handed_to_it_again(w):
    E = w.topic()
    w.add("directive", "Chart the log measure")
    w.add("directive", "Name the chart's origin")
    w.add("claim", "the chart is log")
    asked = [t for t in queued(w) if t.startswith(gates.LOOK_UP)]
    assert len(asked) == 2 and {"sys-intent", "sys-types", "sys-enter"} <= set(queued(w))
    read(w, "sys-intent", "sys-types", "sys-enter")
    server.lookup("a measure is to be charted", session=w.s)
    workqueue.pop(w.s, peek=True)
    assert [t for t in queued(w) if t.startswith(gates.LOOK_UP)] == asked  # looked up, and no card opened of what it offered
    read(w, gates.NO_CARD)
    workqueue.pop(w.s, peek=True)
    left = queued(w)
    assert not {"sys-intent", "sys-types", "sys-enter"} & set(left)
    assert [t for t in left if t.startswith(gates.LOOK_UP)] == asked[1:]  # one lookup, one directive
    assert any(t.startswith("read the topic geo") for t in left)
    entry_api.refs(E, session=w.s)
    workqueue.pop(w.s, peek=True)
    assert not any(t.startswith("read the topic geo") for t in queued(w))


def test_an_unsettled_lookup_is_queued_to_be_settled(w):
    w.topic()
    read(w, "sys-intent", "sys-types")
    server.lookup("the user corrected something", session=w.s)
    w.add("plan", "draw the chart")
    assert any(t.startswith("settle lookup('the user corrected something')") for t in queued(w))


def test_a_write_refused_for_what_it_holds_queues_the_refusal_card(w):
    w.topic()
    with pytest.raises(HandbookError, match="one node holds one statement"):
        w.add("plan", "one. two. three.")
    assert "sys-refusal" in queued(w)
    w.add("plan", "draw the chart")  # the next write is not held up


def test_a_statement_in_a_topic_queues_the_topic_sys_enter_and_the_cards_it_bookmarks(w, hb):
    E = w.topic()
    hb.save_entry(title="Log chart map", condition="working in the log chart topic", items=[{"text": "read the map"}],
                  atomic=True)
    graphs.G()
    entry_api.ref(E, "card:log-chart-map", "map")
    entry_api.bookmark(E, "card:log-chart-map")
    w.add("claim", "the chart is log")
    q = queued(w)
    assert "sys-enter" in q and "log-chart-map" in q and any(t.startswith("read the topic geo") for t in q)


def test_a_verdict_on_a_claim_resting_on_a_document_queues_a_reading_of_it(w):
    w.topic()
    d = w.add("document", "another AI's draft")
    w.add("claim", "its step 3 holds", basis=[d], state="true")
    assert any(t.startswith("add a reading of the document D1") for t in queued(w))


def test_correcting_another_sessions_node_queues_the_correction_card_and_a_second_one_the_repeat(w, hb):
    w.topic()
    h = w.add("claim", "the chart is log")
    w.end(idle="a test writes without a user")
    w2 = Work(hb)
    w2.set(h, "text", "the chart is a log chart")
    assert "sys-correction" in queued(w2)
    w2.end(idle="a test writes without a user")
    w3 = Work(hb)
    w3.set(h, "text", "the chart is the log chart")
    assert "sys-repeated-correction" in queued(w3)


def test_a_new_topic_that_shares_an_existing_topics_words_needs_why_new(w):
    w.topic(title="Log measure chart of the chain", name="geo")
    with pytest.raises(HandbookError, match="why_new"):
        entry_api.entry_node("Chain log measure revisited", name="geo2")
    out = entry_api.entry_node("Chain log measure revisited", name="geo2", why_new="it studies the dual measure, not the chart")
    assert out.startswith("entry ")


def test_every_change_of_the_premises_brings_the_check_of_the_whole_set(w):
    w.topic()

    def check():
        return [r[0] for r in graphs.G().db.execute(
            "SELECT id FROM k_queue WHERE session = ? AND ref = 'sys-consistency' AND state = 'ready' AND mandatory = 1", (w.s,))]

    a = w.add("assumption", "The measure is bounded")
    w.add("assumption", "The order is total")
    q = queued(w)
    assert len(check()) == 1 and q.index("sys-premises") < q.index("sys-consistency")  # written in a row: checked together
    for change in (lambda: w.add("assumption", "The clock is discrete"), lambda: w.set(a, "text", "The measure is finite"),
                   lambda: w.set(a, "state", "on")):
        read(w, "sys-consistency")
        workqueue.ack(w.s, check()[0], response="together: the counting measure", next=False)
        assert not check()
        change()
        assert len(check()) == 1  # again, though the card was already read in this session
    w.set(a, "evidence", "chat: today")
    assert len(check()) == 1


def test_the_card_of_premises_sends_on_to_the_check_with_no_branch_named(w):
    i = workqueue.push(w.s, card="sys-premises")
    n = graphs.G().db.execute("SELECT id FROM k_queue WHERE session = ? AND ref = 'sys-premises'", (w.s,)).fetchone()[0]
    assert str(n) in i
    assert "sys-consistency queued" in workqueue.ack(w.s, n, response="one premise, by the user", next=False)


def test_with_the_gates_off_nothing_is_queued_for_a_write(w, monkeypatch):
    monkeypatch.setattr(gates, "ENABLED", False)
    w.topic()
    w.add("directive", "Chart the log measure")
    w.add("claim", "the chart is log")
    assert [t for t in queued(w) if t != workqueue.INTAKE and not t.startswith("lookup the card")] == []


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


def test_a_model_statement_of_absence_queues_the_absence_card_a_query_and_a_failed_call(w):
    w.topic()
    w.add("claim", "the step from the pair to the line is a gap: nothing proves it")
    q = queued(w)
    assert "sys-absence" in q
    assert any(t.startswith("query(") for t in q) and any("not found:" in t for t in q)
    before = len(queued(w))
    w.add("claim", "the pair balance holds at every zero")  # a statement that claims no lack queues nothing new
    assert len(queued(w)) == before


def test_end_hands_a_missing_check_line_on_to_the_shared_lane_instead_of_staying_open(w, hb):
    E = _frame_check_card(w, hb)
    u = w.add("directive", "Say where the chart stands")
    w.set(u, "state", "answered")
    out = w.end()
    assert out.startswith("ENDED") and "QUEUED FOR A LATER SESSION" in out and "check:" in out
    g = graphs.G()
    assert g.db.execute("SELECT count(*) FROM k_queue WHERE lane = 'user' AND text LIKE 'set(%check:%'").fetchone()[0] == 1
    assert E


def test_a_check_line_citing_a_node_the_session_read_leaves_nothing_behind(w, hb):
    from refhandbook import query_api
    _frame_check_card(w, hb)
    h = w.add("claim", "the chart is log")
    u = w.add("directive", "Say where the chart stands")
    query_api.query("SELECT topic, id, head FROM rows WHERE topic = 'geo' AND type = 'claim'", session=w.s)
    w.set(u, "state", "answered")
    w.set(u, "evidence", f"check: 회수 H1 {h} · 유도 ok")
    out = w.end()
    assert out.startswith("ENDED") and "check:" not in out
