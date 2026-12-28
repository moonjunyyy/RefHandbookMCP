"""Near statements (near.py): a written statement comes back with the ones to hold it against, and the pair is not let go unsaid."""

import re

import pytest

from refhandbook import entry_api, gates, near, server, work_api, workqueue
from refhandbook.kernel import rules

from .conftest import Work


@pytest.fixture
def w(hb, monkeypatch):
    monkeypatch.setattr(server, "_handbook", hb)
    monkeypatch.setattr(gates, "ENABLED", True)
    w = Work(hb)
    w.E = w.topic()
    return w


def write(w, type, text, topic="geo", **kw):
    return work_api.add(w.s, type, text, topic, **kw)


def item(out: str) -> int:
    return int(re.search(r"then ack\((\d+)", out).group(1))


def ack(w, i, response, **kw):
    return workqueue.ack(w.s, i, response=response, next=False, **kw)


def errors(w, topic=None):
    return [f.message for f in rules.evaluate(w.g, "check", topic or w.E, "entry") if f.severity == "block"
            and re.search("contradicts|says", f.message)]


SLOTS = "두 슬롯의 (m,n) 항은 위상과 진폭이 함께 맞아야 상쇄된다"
DENIED = "영점 단계는 로그측도 위의 적분량으로 판단한다 — 자연수 파동의 무한합을 공액곱으로 바꾼 것을 놓고 대칭을 본다, 두 슬롯은 없다."


def test_a_statement_comes_back_with_the_near_ones_and_stays_open_until_each_has_a_word(w):
    write(w, "object", "the metric of the log chart is diagonal", by="user")
    write(w, "object", "an apple is red", by="user")
    out = write(w, "object", "the metric of the log chart is diagonal and flat", by="user")
    assert "NEAR (1): hold E3 against each" in out and "E1 [established] user: the metric" in out and "apple" not in out
    i = item(out)
    said = ack(w, i, "looked at it")
    assert "is still open" in said and "NOT CLOSED: 1 without a word" in said
    assert "still open" in ack(w, i, "not worth it", outcome="dropped")  # leaving a pair unsaid is not a way out
    assert "E3 narrows E1" in (said := ack(w, i, "E1 narrows")) and f"ITEM {i} done." in said
    assert w.g.edges(type_="narrows") and not errors(w)


def test_a_short_denial_finds_what_it_denies_and_is_found_by_what_it_denies(w):
    write(w, "object", SLOTS, by="user")
    out = write(w, "directive", DENIED)
    assert "E1 [established]" in out and "(this denies: 두 슬롯은 없다.)" in out
    ack(w, item(out), "E1: contradicts")
    out = write(w, "criterion", "읽기 규칙: 역수변환 두 번은 두 슬롯 각각에 J 를 거는 것으로 읽는다", by="user")
    assert "U1 [active]" in out and "(it denies: 두 슬롯은 없다.)" in out
    w.topic("Another line of work", name="other", why_new="another line")
    assert "it denies" not in write(w, "object", "슬롯 둘을 가진 배선판", "other", by="user")  # a denial speaks for its topic


def test_two_that_contradict_are_an_error_of_the_topic_until_one_gives_way(w):
    a = w.add("object", "the slope of the chart is constant", by="user")
    out = write(w, "object", "the slope of the chart is not constant", by="user")
    ack(w, item(out), "E1 contradicts")
    assert errors(w) == ["E2: contradicts geo/E1, and both are in use: withdraw one (set state), or narrow one; what the "
                         "user stated gives way only to what the user said later"]
    assert "E2: contradicts geo/E1" in w.end()  # queued for the topic's next session, every time
    w.s = work_api.start().split()[1]
    w.set(a, "state", "superseded")
    assert not errors(w)


def test_what_was_withdrawn_and_is_said_again_is_named(w):
    a = w.add("claim", "the slope of the chart is constant", by="user")
    w.set(a, "state", "refuted")
    out = write(w, "claim", "the slope of the chart is constant", by="user")
    assert "H1 [refuted]" in out
    ack(w, item(out), "H1 same")
    assert errors(w) == ["H2: says again what geo/H1 said, which is refuted: withdraw it, or say in its evidence what is new since"]


def test_the_same_statement_in_two_topics_is_kept_once(w):
    w.add("object", "the slope of the chart is constant", by="user")
    w.topic("Another line of work", name="other", why_new="another line")
    out = write(w, "object", "the slope of the chart is constant", "other", by="user")
    assert "geo/E1 [established]" in out
    ack(w, item(out), "geo/E1 same")
    b = entry_api.naming.find(w.g, "other/E1", "")
    other = next(e["src"] for e in w.g.edges(type_="ref", dst=b))
    assert errors(w, other) == ["E1: says what geo/E1 says, and both are in use: keep the first (route it here with ref), withdraw the other"]


def test_a_judged_pair_is_not_asked_again_until_a_new_wording(w):
    w.add("object", "the slope of the chart is constant", by="user")
    b = w.add("object", "the slope of the chart is constant in time", by="user")
    i = next(r["id"] for r in workqueue.visible(w.g, w.s) if r["kind"] == near.KIND)
    ack(w, i, "E1 narrows")
    assert not near.near(w.g, b)
    out = work_api.set_field(w.s, b, "text", "the kettle boils")
    assert "E1 [established]" in out and "judged against its old wording" in out and not w.g.edges(type_="narrows")
    assert "NEAR" not in work_api.set_field(w.s, b, "text", "the kettle boils")  # the same words: nothing to hold


def test_the_words_are_read_by_the_name_and_not_by_a_longer_one(w):
    w.add("object", "the slope of the chart is constant", by="user")
    w.add("object", "the kettle boils at noon", by="user")
    b = w.g.node(w.add("object", "a third one entirely", by="user"))["id"]
    others = [(e, "") for e in (r[0] for r in w.g.db.execute("SELECT id FROM k_nodes WHERE type = 'object' ORDER BY rowid")) if e != b]
    made, left = near.judge(w.g, b, others, "E12 same, E1 apart", "model")
    assert made == ["E3 apart E1"] and len(left) == 1


def test_a_pair_not_judged_goes_to_the_next_session_of_the_topic(w):
    w.add("object", "the slope of the chart is constant", by="user")
    w.add("object", "the slope of the chart is constant in time", by="user")
    w.end()
    rows = workqueue._rows(w.g, "SELECT * FROM k_queue WHERE kind = ? AND state = 'ready'", (near.KIND,))
    assert [(r["lane"], r["topic"]) for r in rows] == [("user", w.E)]
    s = work_api.start().split()[1]
    shown = workqueue.show(w.g, w.hb, rows[0], s, 0.0)
    assert "hold geo/E2 against the 1 near it" in shown and "AGAINST\n  E1 [established]" in shown and "a word for each" in shown


def test_the_index_follows_what_is_written_and_what_is_gone(w):
    a = w.add("object", "the slope of the chart is constant", by="user")
    near.sync(w.g)
    assert w.g.db.execute("SELECT count(*) FROM k_near WHERE node = ?", (a,)).fetchone()[0] == 1
    with w.g.tx():
        w.g.db.execute("DELETE FROM k_nodes WHERE id = ?", (a,))
        near.sync(w.g)
    assert not w.g.db.execute("SELECT 1 FROM k_near WHERE node = ?", (a,)).fetchone()
    assert not near._search(w.g, "the slope of the chart", 0, 5)


def test_the_switch_that_queues_nothing_holds_nothing(w, monkeypatch):
    monkeypatch.setattr(gates, "ENABLED", False)
    w.add("object", "the slope of the chart is constant", by="user")
    assert "NEAR" not in write(w, "object", "the slope of the chart is constant", by="user")
