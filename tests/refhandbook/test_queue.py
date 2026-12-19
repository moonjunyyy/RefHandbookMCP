"""The work queue (workqueue.py): the next thing to do is held by the server; the model pops, does, acks."""

import math

import pytest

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
    assert "NEXT" in out and f"card {workqueue.INTAKE}" in out and "FOR        chart the log measure" in out
    assert "BRANCHES: steps 2, 3, 4, 5" in out and "GO TO [sys-intent]" in out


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
