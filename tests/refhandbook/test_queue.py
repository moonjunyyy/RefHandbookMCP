"""The work queue (workqueue.py): the next thing to do is held by the server; the model pops, does, acks."""

import math

import pytest
from refhandbook.store import HandbookError

from refhandbook import entry_api, graphs, server, work_api, workqueue
from refhandbook.workqueue import QueueError

from .conftest import Work


@pytest.fixture
def w(hb, monkeypatch):
    monkeypatch.setattr(server, "_handbook", hb)
    graphs.G()  # the server's cards are loaded
    w = Work(hb)
    w.E = w.topic()
    return w


def item(out: str) -> int:
    return int(out.split("ITEM ", 1)[1].split()[0])


def test_start_takes_the_intake_of_the_users_message_first(hb, monkeypatch):
    monkeypatch.setattr(server, "_handbook", hb)
    graphs.G()
    out = work_api.start(said="chart the log measure")
    assert "IN HAND" in out and f"card {workqueue.INTAKE}" in out and "FOR        chart the log measure" in out
    assert "BRANCHES: steps 2, 3, 4, 5, 6" in out and "GO TO [sys-intent]" in out


def test_an_ability_is_taken_as_work_and_its_parts_are_queued_in_order(w, hb):
    for t in ("Part one", "Part two", "Elsewhere"):
        hb.save_entry(title=t, condition=f"{t} of the whole", items=[{"text": "do it"}], atomic=True)
    hb.save_entry(title="The whole", condition="a whole is to be made", tags=["skill"], atomic=True, items=[
        {"when": "it is another's", "text": "go there", "goto": "elsewhere"},
        {"text": "begin", "goto": "part-one"},
        {"when": "that was all of it", "text": "the card ends", "ends": True},
        {"text": "finish", "goto": "part-two"}])
    sid, g = w.s, graphs.G()
    with g.tx():
        g.db.execute("UPDATE k_queue SET state = 'done'")

    def whole():
        workqueue.push(sid, card="the-whole")
        shown = workqueue.pop(sid)
        assert "PARTS: steps 2, 4" in shown and "BRANCHES: steps 1 " in shown
        return item(shown)

    out = workqueue.ack(sid, whole(), response="a whole", next=False)
    assert out.index("step 2 → part-one") < out.index("step 4 → part-two") and "elsewhere" not in out
    assert "[part-one]" in (one := workqueue.pop(sid))
    workqueue.ack(sid, item(one), response="one", next=False)
    assert "[part-two]" in (two := workqueue.pop(sid))
    workqueue.ack(sid, item(two), response="two", next=False)
    out = workqueue.ack(sid, whole(), response="only the first", branch="3", next=False)  # it ended there
    assert "part-one" in out and "part-two" not in out


def test_a_card_acked_with_a_branch_queues_only_the_card_of_that_branch(w):
    out = workqueue.pop(w.s, said="no, the chart is not log")
    i = item(out)
    steps = [s for s in w.hb.get_entry(workqueue.INTAKE)["items"] if s["kind"] == "step"]
    n = next(k for k, s in enumerate(steps, 1) if s.get("goto") == "sys-correction")
    out = workqueue.ack(w.s, i, response="a correction", branch=str(n))
    assert f"step {n} → sys-correction queued" in out
    assert "card sys-correction" in out  # the branch's card is the next item
    assert "sys-intent" not in out.split("ITEM", 2)[-1].split("\n")[0]
    g = graphs.G()
    refs = [r[0] for r in g.db.execute("SELECT ref FROM k_queue WHERE session = ? AND kind = 'card'", (w.s,))]
    assert "sys-intent" not in refs and "sys-restatement" not in refs


def test_mandatory_first_in_order_then_the_heaviest_after_decay(w):
    g = graphs.G()
    now = 1_000_000.0
    with g.tx():
        a, _ = workqueue.put(g, session=w.s, text="old but heavy", priority=4.0, now=now - 2 * 3600)  # 4 · 1/4 = 1
        b, _ = workqueue.put(g, session=w.s, text="fresh", priority=1.5, now=now)
        c, _ = workqueue.put(g, session=w.s, text="must", mandatory=True, now=now)
        d, _ = workqueue.put(g, session=w.s, text="must too", mandatory=True, now=now)
    rows = workqueue.visible(g, w.s)
    assert workqueue.choose(rows, now)["id"] == c
    rows = [r for r in rows if r["id"] not in (c, d)]
    assert workqueue.choose(rows, now)["id"] == b
    r = workqueue.get(g, a)
    assert math.isclose(workqueue.weight(r, now), 1.0, rel_tol=1e-9)


def test_the_order_of_two_items_in_one_lane_never_changes_as_time_passes(w):
    g = graphs.G()
    with g.tx():
        x, _ = workqueue.put(g, session=w.s, text="x", priority=3.0, now=0.0)
        y, _ = workqueue.put(g, session=w.s, text="y", priority=1.0, now=3000.0)
    rx, ry = workqueue.get(g, x), workqueue.get(g, y)
    ratios = {round(workqueue.weight(rx, t) / workqueue.weight(ry, t), 9) for t in (3000.0, 9000.0, 50000.0)}
    assert len(ratios) == 1


def test_a_faded_item_is_shown_not_dropped(w):
    g = graphs.G()
    with g.tx():
        workqueue.put(g, session=w.s, text="long ago", now=0.0)
    out = workqueue.pop(w.s, peek=True)
    assert "FADED (1)" in out and "long ago" in out


def test_push_is_never_refused_and_without_a_session_goes_to_the_shared_lane(w):
    assert workqueue.push("S999-none", "remember the metric").startswith("PUSHED") and "· user ·" in \
        workqueue.push("S999-none", "remember the metric")
    assert workqueue.push(w.s, "").startswith("Nothing pushed")
    out = workqueue.push(w.s, "one. two. three. four.", lane="wait")
    assert out.startswith("PUSHED") and "· wait ·" in out


def test_a_list_pushed_to_a_shared_lane_is_an_item_a_piece_in_the_order_given(w):
    long = "x" * (workqueue.MAX_TEXT - 5)
    out = workqueue.push(w.s, ["first fix", long, "third fix"], lane="user")
    assert out.startswith("PUSHED 3 · user:")
    ids = [int(line.split()[0]) for line in out.splitlines()[1:4]]
    g = graphs.G()
    texts = [g.db.execute("SELECT text, lane FROM k_queue WHERE id = ?", (i,)).fetchone() for i in ids]
    assert [t[0] for t in texts] == ["first fix", long, "third fix"] and {t[1] for t in texts} == {"user"}
    out = workqueue.push(w.s, ["keep it?", "or drop it?"], lane="wait")
    assert out.startswith("PUSHED 2 · wait:")
    assert workqueue.push(w.s, ["only one"], lane="user").startswith("PUSHED ")


def test_a_wait_item_is_never_popped_but_put_to_the_user_in_the_reply(w):
    workqueue.push(w.s, "which metric: diagonal or full?", lane="wait")
    g = graphs.G()
    with g.tx():
        g.db.execute("UPDATE k_queue SET state = 'done' WHERE session = ? AND lane = 'session'", (w.s,))
    out = workqueue.pop(w.s)
    assert out.startswith("REPLY") and "PUT TO THE USER" in out and "which metric" in out


def test_an_item_popped_and_never_acked_goes_back_when_its_lease_runs_out(w):
    workqueue.push(w.s, "draw the chart")
    g = graphs.G()
    with g.tx():
        g.db.execute("UPDATE k_queue SET state = 'done' WHERE session = ? AND kind = 'card'", (w.s,))
    i = item(workqueue.pop(w.s))
    assert workqueue.get(g, i)["state"] == "leased"
    with g.tx():
        g.db.execute("UPDATE k_queue SET lease_until = 0 WHERE id = ?", (i,))
    assert item(workqueue.pop(w.s)) == i


def test_ack_hands_the_next_item_and_a_missing_item_is_refused(w):
    workqueue.push(w.s, "first")
    workqueue.push(w.s, "second", priority=0.5)
    g = graphs.G()
    with g.tx():
        g.db.execute("UPDATE k_queue SET state = 'done' WHERE session = ? AND kind = 'card'", (w.s,))
    i = item(workqueue.pop(w.s))
    out = workqueue.ack(w.s, i, response="done it")
    assert f"ITEM {i} done." in out and "DO         second" in out
    with pytest.raises(QueueError, match="no item 9999"):
        workqueue.ack(w.s, 9999)


def test_a_card_that_requires_another_not_yet_read_queues_that_one_first(w, hb):
    hb.save_entry(title="Draw a chart", condition="a chart is to be drawn", items=[{"text": "draw"}], atomic=True)
    hb.relate("draw-a-chart", "requires", "sys-enter")
    workqueue.push(w.s, card="draw-a-chart")
    g = graphs.G()
    with g.tx():
        g.db.execute("UPDATE k_queue SET state = 'done' WHERE session = ? AND ref = ?", (w.s, workqueue.INTAKE))
    out = workqueue.pop(w.s)
    assert "card sys-enter" in out and "draw-a-chart requires it" in out


def test_end_hands_what_was_pushed_and_not_done_to_the_shared_lane(w, hb):
    workqueue.push(w.s, "check the chart's origin")
    out = w.end(idle="a test writes without a user")
    assert "HANDED ON" in out and "check the chart's origin" in out
    later = Work(hb)
    assert "check the chart's origin" in workqueue.pop(later.s, lane="user")


def test_a_shared_item_of_a_topic_comes_to_a_session_that_works_in_that_topic(w, hb):
    workqueue.push(w.s, "re-derive the chart", lane="user", topic=w.E)
    other = Work(hb)
    g = graphs.G()
    with g.tx():
        g.db.execute("UPDATE k_queue SET state = 'done' WHERE kind = 'card'")
    assert workqueue.pop(other.s).startswith("REPLY")  # it has not worked in geo
    other.add("plan", "look at the chart")
    assert "re-derive the chart" in workqueue.pop(other.s)
    assert entry_api


def test_every_answer_ends_with_what_the_session_holds(w):
    i = item(workqueue.pop(w.s))
    out = workqueue.push(w.s, ["draw the chart", "check its origin"])
    assert out.startswith("PUSHED 2:") and "draw the chart" in out
    last = out.splitlines()[-1]
    assert last.startswith("HAVE (0 of 3 done)") and f"in hand {i} sys-intake" in last and "next 2: " in last
    assert last.index("draw the chart") < last.index("check its origin")  # in the order they were given
    out = work_api.add(w.s, "object", "the chart", "geo", by="user", evidence="given")
    assert out.splitlines()[-1].startswith("HAVE (0 of 3 done)")
    view = workqueue.pop(w.s, peek=True)
    assert view.startswith("HAVE (0 of 3 done)") and "\n  in hand      " in view and "\n  next         " in view


def test_an_item_left_for_a_new_message_is_on_hold_and_comes_back(w):
    first = item(workqueue.pop(w.s))
    out = workqueue.pop(w.s, said="wait, look at the metric first")
    second = item(out)
    assert out.splitlines()[-1].count(f"in hand {second} ") == 1 and f"on hold {first}" in out.splitlines()[-1]
    out = workqueue.ack(w.s, second, response="the metric is diagonal", next=False)
    assert f"in hand {first} " in out.splitlines()[-1]


def test_an_ack_queues_the_work_it_opened_in_the_order_given(w):
    i = item(workqueue.pop(w.s))
    out = workqueue.ack(w.s, i, response="three pieces", queue=["find: how others draw it", "draw it", "check it"])
    assert "queued:" in out and "DO         find: how others draw it" in out  # the first of them is next
    assert "(1 of 4 done)" in out.splitlines()[-1] and "next 2: " in out.splitlines()[-1]
    out = workqueue.ack(w.s, item(out.split("queued:")[1]), response="two ways")
    assert "DO         draw it" in out


def test_an_ack_that_says_nothing_or_queues_nothing_goes_through_and_is_told(w):
    i = item(workqueue.pop(w.s, said="draw the chart"))
    out = workqueue.ack(w.s, i, response="done")
    assert f"ITEM {i} done." in out and "RESPONSE missing" in out and "NO WORK QUEUED from this message" in out
    i = item(workqueue.pop(w.s, said="and its dual"))
    out = workqueue.ack(w.s, i, response="one piece", queue=["draw the dual"])
    assert "RESPONSE missing" not in out and "NO WORK QUEUED" not in out


def test_work_on_no_list_is_told_so(w):
    g = graphs.G()
    with g.tx():
        g.db.execute("UPDATE k_queue SET state = 'done' WHERE session = ?", (w.s,))
    out = work_api.add(w.s, "object", "the chart", "geo", by="user", evidence="given")
    assert "nothing in hand" in out.splitlines()[-1] and "push it" in out.splitlines()[-1]


# ── what was put to the person, answered on the site ─────────────────────

def test_the_persons_answer_comes_to_the_session_that_asked_ahead_of_ordinary_work(w):
    g = graphs.G()
    workqueue.push(w.s, "the ordinary piece")
    workqueue.push(w.s, "keep the old table, or drop it?", lane="wait")
    workqueue.push(w.s, "another thing", lane="wait")
    [second, first] = workqueue.asks(g)
    assert first["text"].startswith("keep the old table") and second["id"] > first["id"]
    with g.tx():
        assert workqueue.answer(g, [first["id"], 10 ** 6], " keep it ") == 1
        assert workqueue.answer(g, [first["id"]], "again") == 0  # settled once
    out = workqueue.pop(w.s)
    assert "keep it" in out and "to what was put to them: keep the old table" in out and workqueue.INTAKE in out
    assert workqueue.get(g, first["id"])["response"] == "the user: keep it"
    with g.tx():
        assert workqueue.answer(g, [second["id"]], "") == 1  # put away: nobody is told
    assert workqueue.asks(g) == [] and "another thing" not in workqueue.pop(w.s, peek=True)


def test_an_answer_to_a_conversation_that_is_over_waits_for_it(w):
    g = graphs.G()
    workqueue.push(w.s, "which of the two?", lane="wait")
    work_api.end(w.s)
    [q] = workqueue.asks(g)
    with g.tx():
        workqueue.answer(g, [q["id"]], "the second")
    [r] = workqueue._rows(g, "SELECT * FROM k_queue WHERE lane = 'user' AND state = 'ready' AND text LIKE '%the second%'")
    assert workqueue.kept_for(g, r["id"]) == w.s
    out = work_api.start(w.s, said="go on")  # the conversation goes on in its next session
    sid = out.split("SESSION ", 1)[1].split()[0]
    assert workqueue.get(g, r["id"])["session"] == sid and workqueue.get(g, r["id"])["lane"] == "session"


def test_the_start_that_opens_the_next_session_shows_the_board_and_pop_opens_none(w):
    work_api.end(w.s)
    with pytest.raises(HandbookError, match="pop takes the queue's items and opens none"):
        workqueue.pop(w.s, said="go on")
    out = work_api.start(w.s, said="go on")  # the user wrote again after the reply
    assert out.startswith("SESSION ")
    for head in ("DO (what you see", "SIGNALS (", "CAN (", "IN HAND (taken for you"):
        assert head in out, head
    sid = out.split("SESSION ", 1)[1].split()[0]
    again = workqueue.pop(sid, said="and one more thing")  # the session is open: it was entered, no board again
    assert "DO (what you see" not in again and not again.startswith("SESSION ")
