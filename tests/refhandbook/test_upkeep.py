"""Upkeep (upkeep.py): idle cards and statements are offered for disposal, kept with a reason, or taken out and
brought back."""

import math
import time

import pytest

from refhandbook import entry_api, graphs, server, upkeep, work_api, workqueue
from refhandbook.upkeep import DAY, GRACE, THRESHOLD, UpkeepError

from .conftest import Work


@pytest.fixture
def w(hb, monkeypatch):
    monkeypatch.setattr(server, "_handbook", hb)
    graphs.G()  # the server's cards are loaded
    w = Work(hb)
    w.E = w.topic()
    return w


def card(hb, title: str, **kw) -> str:
    return hb.save_entry(title=title, condition=f"when {title}", items=[{"text": "do it"}], **kw)["id"]


def later(g, days: float) -> float:
    """A time `days` after now, with every object already met by the sweep (its birth is now)."""
    now = time.time()
    upkeep.measures(g, now)
    return now + days * DAY


# ── the measure ──────────────────────────────────────────────────────────

def test_a_thing_never_used_becomes_a_candidate_after_the_grace_times_ln_1_over_epsilon():
    edge = GRACE * THRESHOLD
    assert not upkeep.candidate(upkeep.idleness(0, 0.0, 0.0, 0.99 * edge))
    assert upkeep.candidate(upkeep.idleness(0, 0.0, 0.0, 1.01 * edge))


def test_one_used_every_day_is_not_a_candidate_after_a_day_of_silence():
    s = upkeep.idleness(30, 0.0, 30 * DAY, 31 * DAY)
    assert not upkeep.candidate(s)


def test_one_used_twice_becomes_a_candidate_once_its_silence_is_long_at_its_own_rate():
    # the rate over the whole life, n / (a + t), would cap s at n = 2 < ln 20: never a candidate
    born, last = 0.0, 3 * DAY
    assert 2 < THRESHOLD
    assert not upkeep.candidate(upkeep.idleness(2, born, last, last + 5 * DAY))
    assert upkeep.candidate(upkeep.idleness(2, born, last, last + 30 * DAY))


def test_the_idle_count_grows_with_silence_alone_and_a_use_starts_it_again():
    a = upkeep.idleness(3, 0.0, 5 * DAY, 10 * DAY)
    b = upkeep.idleness(3, 0.0, 5 * DAY, 15 * DAY)
    assert math.isclose(b, 2 * a)
    assert upkeep.idleness(4, 0.0, 15 * DAY, 15 * DAY) == 0.0


# ── the sweep ────────────────────────────────────────────────────────────

def test_the_sweep_queues_one_item_per_topic_with_its_idle_statements_and_passes_by_what_is_used(w):
    a = w.add("claim", "The log chart has a fixed base.")
    b = w.add("claim", "The base is ten.", basis=[a])  # a live statement rests on a
    u = w.add("directive", "Chart the log measure.", by="user")
    g = graphs.G()
    t = later(g, 30)
    with g.tx():
        upkeep.sweep(g, t)
    rows = [r for r in upkeep._open_items(g) if r["topic"] == w.E]
    assert len(rows) == 1 and rows[0]["ref"] == upkeep.CARD
    text = rows[0]["text"]
    assert b in text and a not in text and u not in text
    with g.tx():
        upkeep.sweep(g, t + DAY)  # the topic's item is still open: passed by
    assert len([r for r in upkeep._open_items(g) if r["topic"] == w.E]) == 1


def test_a_card_no_topic_routes_to_goes_under_none_and_the_servers_cards_never(w):
    cid = card(w.hb, "Idle card")
    g = graphs.G()
    with g.tx():
        upkeep.sweep(g, later(g, 30))
    rows = upkeep._open_items(g)
    loose = [r for r in rows if r["topic"] == ""]
    assert loose and f"card:{cid}" in loose[0]["text"] and loose[0]["text"].startswith("(no topic)")
    assert not any("card:sys-" in r["text"] for r in rows)


def test_a_session_takes_the_upkeep_items_of_its_topics_and_pop_upkeep_takes_any(w):
    w.add("claim", "The log chart has a fixed base.")  # the session worked in the topic
    cid = card(w.hb, "Idle card")
    g = graphs.G()
    with g.tx():
        upkeep.sweep(g, later(g, 30))
    mine = [r for r in workqueue.visible(g, w.s) if r["lane"] == workqueue.UPKEEP]
    assert [r["topic"] for r in mine] == [w.E]
    other = work_api.start()
    s2 = other.split()[1]
    assert not [r for r in workqueue.visible(g, s2) if r["lane"] == workqueue.UPKEEP]
    every = workqueue.visible(g, s2, workqueue.UPKEEP)
    assert {r["topic"] for r in every} == {w.E, ""} and any(f"card:{cid}" in r["text"] for r in every)


def test_start_goes_on_when_the_sweep_fails(hb, monkeypatch):
    monkeypatch.setattr(server, "_handbook", hb)
    graphs.G()

    def boom(g, now):
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(upkeep, "sweep", boom)
    out = work_api.start(said="hello")
    assert out.startswith("SESSION ") and "UPKEEP: the sweep was skipped (RuntimeError: disk on fire)" in out
    assert "IN HAND" in out


def test_the_sweep_runs_at_most_once_a_day(w):
    g = graphs.G()
    now = time.time()
    assert upkeep.run_sweep(g, now) is not None and not upkeep.due(g, now + DAY / 2)
    assert upkeep.due(g, now + DAY)


# ── dispose, keep, restore ───────────────────────────────────────────────

def test_dispose_takes_a_statement_out_keeps_a_copy_and_restore_brings_it_back_with_its_links(w):
    a = w.add("claim", "The log chart has a fixed base.")
    b = w.add("claim", "The base is ten.", basis=[a])
    out = upkeep.dispose(w.s, [b], why="said by the axis label now")
    assert "DISPOSE: 1 of 1" in out and graphs.G().get_node(b) is None
    g = graphs.G()
    assert g.db.execute("SELECT kind FROM k_disposed WHERE target = ?", (b,)).fetchone()[0] == "node"
    out = upkeep.dispose(w.s, [b], action="restore")
    assert "restored with" in out and "not (their other end is gone)" not in out
    assert g.get_node(b) is not None and g.edges(src=b, type_="basis", dst=a)
    assert entry_api._ref(g, w.E, b)["attrs"]["label"] == "H2"


def test_a_topic_never_gives_a_disposed_statements_short_name_to_another(w):
    w.add("claim", "The log chart has a fixed base.")
    b = w.add("claim", "The base is ten.")
    upkeep.dispose(w.s, [b], why="wrong")
    out = work_api.add(w.s, "claim", "The base is e.", "geo")
    assert out.startswith("H3 ")


def test_dispose_refuses_what_is_still_used_and_goes_through_with_the_rest(w):
    a = w.add("claim", "The log chart has a fixed base.")
    b = w.add("claim", "The base is ten.", basis=[a])
    u = w.add("directive", "Chart the log measure.", by="user")
    out = upkeep.dispose(w.s, [a, u], why="tidy")
    assert "DISPOSE: 0 of 2" in out and "rest on it" in out and "not a finished directive" in out
    out = upkeep.dispose(w.s, [a, b], why="both gone")  # b first lifts a's refusal, in the same call
    assert "DISPOSE: 2 of 2" in out and graphs.G().get_node(a) is None


def test_keep_needs_its_reason_and_starts_the_idle_count_again(w):
    b = w.add("claim", "The base is ten.")
    with pytest.raises(UpkeepError):
        upkeep.dispose(w.s, [b], action="keep")
    g = graphs.G()
    now = time.time()
    with g.tx():  # the store has recorded uses for 40 days, and b was born 30 days ago
        g.db.execute("INSERT INTO k_session_events (session, kind, target, at) VALUES ('old', 'read', 'n:x', ?)",
                     (now - 40 * DAY,))
        upkeep.measures(g, now)
        g.db.execute("UPDATE k_upkeep SET born = ? WHERE target = ?", (now - 30 * DAY, b))
    s = lambda t: next(m["s"] for m in upkeep.measures(g, t) if m["target"] == b)  # noqa: E731
    assert upkeep.candidate(s(now))
    upkeep.dispose(w.s, [b], action="keep", why="the base is what every chart of the topic reads")
    assert s(time.time()) < 1e-3 and not upkeep.candidate(s(now + 30 * DAY))


def test_a_card_is_disposed_with_its_relations_and_routes_and_restored(w):
    cid = card(w.hb, "Idle card")
    other = card(w.hb, "Other card")
    w.hb.relate(cid, "see_also", other)
    entry_api.ref(w.E, f"card:{cid}", label="the idle one")
    out = upkeep.dispose(w.s, [f"card:{cid}"], why="merged into Other card")
    assert "disposed" in out and not w.hb.exists(cid)
    out = upkeep.dispose(w.s, [f"card:{cid}"], action="restore")
    assert "restored" in out and w.hb.exists(cid)
    assert any(n["id"] == other for n in w.hb.neighbors(cid))
    assert entry_api._ref(graphs.G(), w.E, f"card:{cid}") is not None


def test_a_card_is_refused_while_a_step_goes_to_it_and_the_servers_own_never(w):
    target = card(w.hb, "Target card")
    w.hb.save_entry(title="Router card", condition="when routing", items=[{"text": "go on", "goto": target}])
    out = upkeep.dispose(w.s, [f"card:{target}", "card:sys-intake"], why="tidy")
    assert "DISPOSE: 0 of 2" in out and "a step of router-card goes to it" in out and "server's own card" in out


def test_the_sweep_drops_copies_past_retain(w):
    b = w.add("claim", "The base is ten.")
    upkeep.dispose(w.s, [b], why="wrong")
    g = graphs.G()
    with g.tx():
        out = upkeep.sweep(g, time.time() + upkeep.RETAIN + DAY)
    assert any("dropped" in line for line in out)
    assert g.db.execute("SELECT 1 FROM k_disposed WHERE target = ?", (b,)).fetchone() is None


def test_a_finished_directive_of_the_users_is_offered_and_disposed_one_that_stands_is_not(w):
    done = w.add("directive", "Chart the log measure.", by="user")
    w.set(done, "state", "done")
    live = w.add("directive", "Keep the base at ten.", by="user")
    g = graphs.G()
    with g.tx():
        upkeep.sweep(g, later(g, 30))
    text = next(r["text"] for r in upkeep._open_items(g) if r["topic"] == w.E)
    assert done in text and live not in text
    out = upkeep.dispose(w.s, [done, live], why="answered long ago")
    assert "DISPOSE: 1 of 2" in out and graphs.G().get_node(done) is None and graphs.G().get_node(live) is not None


def test_a_finished_plan_the_kernel_wrote_is_offered_and_disposed_its_live_plans_and_other_writing_are_not(w):
    done = w.add("plan", "Read back the build log.")
    live = w.add("plan", "Wait for the build.")
    note = w.add("claim", "The build log is kept.")
    w.set(done, "state", "done")
    g = graphs.G()
    with g.tx():
        g.db.executemany("UPDATE k_nodes SET author = 'kernel' WHERE id = ?", [(done,), (live,), (note,)])
    with g.tx():
        upkeep.sweep(g, later(g, 30))
    text = next(r["text"] for r in upkeep._open_items(g) if r["topic"] == w.E)
    assert done in text and live not in text and note not in text
    out = upkeep.dispose(w.s, [done, live, note], why="the build log was read back")
    assert "DISPOSE: 1 of 3" in out and "written by kernel" in out
    g = graphs.G()
    assert g.get_node(done) is None and g.get_node(live) is not None and g.get_node(note) is not None
    out = upkeep.dispose(w.s, [done], action="restore")
    assert "restored with" in out and graphs.G().get_node(done)["author"] == "kernel"
