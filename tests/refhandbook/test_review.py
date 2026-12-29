"""The review panel (review.py; handbook-entry-graph U69 U68 C7 C8 P15): a sample of what is written as the user's is
checked by seats handed to other conversations — two thesis, two antithesis, then one expert — and a verdict stands
only on a clause and the human turn."""

import pytest

from refhandbook import graphs, review, server, work_api, workqueue

from .conftest import Work, token


@pytest.fixture
def w(hb, monkeypatch):
    monkeypatch.setattr(review, "ENABLED", True)
    monkeypatch.setattr(review, "SAMPLE", 1)  # every write by the user is sampled
    monkeypatch.setattr(server, "_handbook", hb)
    graphs.G()
    return Work(hb)


def rows(sql: str, *args):
    return graphs.G().db.execute(sql, args).fetchall()


def seats(state: str | None = None):
    q = "SELECT id, ref, state, lane, session FROM k_queue WHERE ref LIKE 'review:%'" + (" AND state = ?" if state else "")
    return rows(q, *([state] if state else []))


def new_conversation() -> str:
    return token(work_api.start())


def test_a_write_by_the_user_opens_a_case_with_its_panel_and_a_model_write_none(w):
    w.topic()
    work_api.add(w.s, "claim", "A 는 B 이다", "geo", by="user")
    assert len(rows("SELECT id FROM k_queue WHERE kind = 'review-case'")) == 1
    refs = sorted(r[1] for r in seats())
    assert refs == ["review:antithesis"] * 2 + ["review:expert"] + ["review:thesis"] * 2
    assert [r[2] for r in seats() if r[1] == "review:expert"] == ["held"]
    work_api.add(w.s, "claim", "C 는 D 이다", "geo", by="model")
    assert len(rows("SELECT id FROM k_queue WHERE kind = 'review-case'")) == 1


def test_seats_go_to_other_conversations_one_seat_of_a_case_each(w):
    w.topic()
    work_api.add(w.s, "claim", "A 는 B 이다", "geo", by="user")
    work_api.end(w.s)
    own = token(workqueue.pop(w.s, said="go on"))  # the conversation that wrote it reviews none of it
    assert not [r for r in seats() if r[4] == own]
    takers = [new_conversation() for _ in range(5)]
    held = {t: [r[0] for r in seats() if r[4] == t] for t in takers}
    assert [len(v) for v in held.values()] == [1, 1, 1, 1, 0]  # four seats open; the expert waits


def test_a_verdict_stands_only_on_a_clause_that_is_there_and_the_human_turn(w):
    w.topic()
    work_api.add(w.s, "claim", "A 는 B 이다", "geo", by="user")
    t = new_conversation()
    seat = [r[0] for r in seats() if r[4] == t][0]
    out = workqueue.ack(t, seat, response="pass", next=False)
    assert "still open" in out and "clause:" in out
    out = workqueue.ack(t, seat, response="pass · clause: Z99 · turn: chat:abc 12:00", next=False)
    assert "still open" in out and "neither" in out
    out = workqueue.ack(t, seat, response="pass · clause: H1 · turn: chat:abc 12:00 · it says what was said", next=False)
    assert f"ITEM {seat} done" in out and "held to H1" in out


def test_the_expert_opens_after_the_others_and_its_flag_disputes_the_node_for_the_conversation_that_wrote_it(w):
    w.topic()
    work_api.add(w.s, "claim", "A 는 B 이다", "geo", by="user")
    producer = w.s
    for _ in range(4):
        t = new_conversation()
        seat = [r[0] for r in seats() if r[4] == t][0]
        workqueue.ack(t, seat, response="pass · clause: H1 · turn: chat:abc 12:00", next=False)
    assert [r[2] for r in seats() if r[1] == "review:expert"] == ["ready"]
    expert = new_conversation()
    seat = [r[0] for r in seats() if r[4] == expert][0]
    out = workqueue.ack(expert, seat, response="flag · clause: H1 · turn: chat:abc 12:00 · a reading of the model's", next=False)
    assert "is disputed" in out
    node = rows("SELECT id FROM k_nodes WHERE content = 'A 는 B 이다'")[0][0]
    assert "review case" in (graphs.G().get_node(node)["attrs"] or {}).get("disputed", "")
    fix = rows("SELECT lane, conversation FROM k_queue WHERE text LIKE 'Review case % flagged%'")
    assert [tuple(x) for x in fix] == [("user", producer)]
    work_api.end(producer)
    back = token(workqueue.pop(producer, said="go on"))
    assert rows("SELECT count(*) FROM k_queue WHERE session = ? AND text LIKE 'Review case % flagged%'", back)[0][0] == 1


def test_a_seat_left_undone_at_the_end_goes_back_to_be_handed_again(w):
    w.topic()
    work_api.add(w.s, "claim", "A 는 B 이다", "geo", by="user")
    t = new_conversation()
    seat = [r[0] for r in seats() if r[4] == t][0]
    work_api.end(t)
    r = rows("SELECT lane, state, session, conversation FROM k_queue WHERE id = ?", seat)[0]
    assert tuple(r) == ("review", "ready", "", "")
