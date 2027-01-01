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
    own = token(work_api.start(w.s, said="go on"))  # the conversation that wrote it reviews none of it
    assert not [r for r in seats() if r[4] == own]
    takers = [new_conversation() for _ in range(5)]
    held = {t: [r[0] for r in seats() if r[4] == t] for t in takers}
    assert [len(v) for v in held.values()] == [1, 1, 1, 1, 0]  # four seats open; the expert waits


def test_a_reviewer_is_handed_its_roles_seats_first_and_still_its_share(w):
    w.topic()
    work_api.add(w.s, "claim", "A 는 B 이다", "geo", by="user")
    work_api.add(w.s, "claim", "C 는 D 이다", "geo", by="user")
    t = token(work_api.start(review_role="antithesis"))
    assert sorted(r[1] for r in seats() if r[4] == t) == ["review:antithesis", "review:antithesis"]  # one seat a case
    other = new_conversation()  # an ordinary conversation is handed by order, as before
    assert sorted(r[1] for r in seats() if r[4] == other) == ["review:thesis", "review:thesis"]
    e = token(work_api.start(review_role="expert"))  # no expert's seat is open: the others fill its share
    assert len([r for r in seats() if r[4] == e]) == 2
    with pytest.raises(work_api.WorkError, match="REFUSED"):
        work_api.start(review_role="judge")


def test_a_session_an_agents_block_opens_takes_no_seats(w):
    """local-inference U40: the runner opens a block's session as start does (agents/crew.py), and hands it none of the
    other conversations' review seats; they stay for the next conversation."""
    w.topic()
    work_api.add(w.s, "claim", "A 는 B 이다", "geo", by="user")
    sid, shown = work_api.opened(said="오소리 이야기", seats=False)
    assert shown.startswith(f"SESSION {sid}") and "REVIEW:" not in shown and "오소리 이야기" in shown
    assert not [r for r in seats() if r[4] == sid]
    other = new_conversation()
    assert [r[1] for r in seats() if r[4] == other] == ["review:thesis"]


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
    fix = rows("SELECT q.lane, c.conversation FROM k_queue q JOIN k_queue_conversation c ON c.item = q.id"
               " WHERE q.text LIKE 'Review case % flagged%'")
    assert [tuple(x) for x in fix] == [("user", producer)]
    work_api.end(producer)
    back = token(work_api.start(producer, said="go on"))
    assert rows("SELECT count(*) FROM k_queue WHERE session = ? AND text LIKE 'Review case % flagged%'", back)[0][0] == 1


def test_a_second_flag_on_a_disputed_node_joins_its_open_correction_with_both_clauses(w):
    w.topic()
    work_api.add(w.s, "claim", "A 는 B 이다", "geo", by="user")
    work_api.add(w.s, "claim", "C 는 D 이다", "geo", by="model")  # H2: the clause of the second flag
    node = rows("SELECT ref FROM k_queue WHERE kind = 'review-case'")[0][0]
    g = graphs.G()
    with g.tx():  # a second case on the same node, as a later sampled write opens one
        review.wrote(g, w.s, node, 0.0)

    first, second = [r[0] for r in rows("SELECT id FROM k_queue WHERE kind = 'review-case' ORDER BY id")]
    clause, said = {first: "H1", second: "H2"}, {}
    for _ in range(30):  # conversations come and answer what they are handed: pass, and the expert flags
        if not rows("SELECT 1 FROM k_queue WHERE kind = 'review-case' AND state = 'open'"):
            break
        t = new_conversation()
        for seat, ref, case in rows("SELECT id, ref, parent FROM k_queue WHERE session = ? AND ref LIKE 'review:%'"
                                    " AND state IN ('ready', 'leased')", t):
            verdict = "flag" if ref == "review:expert" else "pass"
            out = workqueue.ack(t, seat, response=f"{verdict} · clause: {clause[case]} · turn: chat:abc 12:00 · off",
                                next=False)
            assert f"ITEM {seat} done" in out, out
            if verdict == "flag":
                said[case] = out
    assert "is disputed" in said[first] and "joins its open correction" in said[second]
    fixes = rows("SELECT text FROM k_queue WHERE text LIKE 'Review case% flagged%'")
    assert len(fixes) == 1 and "clause: H1" in fixes[0][0] and "clause: H2" in fixes[0][0]
    assert fixes[0][0].startswith(f"Review cases {first}, {second} flagged") and fixes[0][0].endswith(review.TAIL)
    assert len(fixes[0][0]) <= workqueue.MAX_TEXT
    assert (graphs.G().get_node(node)["attrs"] or {})["disputed"].count("review case") == 2


def test_a_seat_left_undone_at_the_end_goes_back_to_be_handed_again(w):
    w.topic()
    work_api.add(w.s, "claim", "A 는 B 이다", "geo", by="user")
    t = new_conversation()
    seat = [r[0] for r in seats() if r[4] == t][0]
    work_api.end(t)
    r = rows("SELECT lane, state, session FROM k_queue WHERE id = ?", seat)[0]
    assert tuple(r) == ("review", "ready", "") and workqueue.kept_for(graphs.G(), seat) == ""


def test_a_seat_of_a_session_that_ran_out_goes_back_and_the_next_session_is_handed_it(w, monkeypatch):
    w.topic()
    work_api.add(w.s, "claim", "A 는 B 이다", "geo", by="user")
    t = new_conversation()
    seat = [r[0] for r in seats() if r[4] == t][0]
    workqueue.ack(t, seat, outcome="later", next=False)  # put back: it stays with t
    graphs.G().db.execute("UPDATE k_sessions SET active = active - ? WHERE id = ?", (work_api.IDLE + 60, t))
    nxt = new_conversation()  # start ends t (ran out, not by end): its seat is handed again
    r = rows("SELECT lane, state, session FROM k_queue WHERE id = ?", seat)[0]
    assert r[0] == "session" and r[2] == nxt and r[1] in ("ready", "leased")  # handed (it may be taken at once)


# ── the expert's seat: the user's choice (U72) ───────────────────────────

def four_answered(w):
    """A case whose four seats have answered, each in a conversation of its own."""
    w.topic()
    work_api.add(w.s, "claim", "A 는 B 이다", "geo", by="user")
    for _ in range(4):
        t = new_conversation()
        seat = [r[0] for r in seats() if r[4] == t][0]
        workqueue.ack(t, seat, response="pass · clause: H1 · turn: chat:abc 12:00", next=False)


def test_only_the_user_chooses_the_expert_and_a_model_needs_one_of_their_keys_and_a_cost_limit(w):
    g = graphs.G()
    assert review.choice(g) == {"mode": "chat"}
    with pytest.raises(review.ReviewError):
        review.choose(g, "model", key="anthropic/main", model="claude-haiku-5-5", max_cost=1, mine=["anthropic/main"], actor="model")
    with pytest.raises(review.ReviewError, match="not one of your keys"):
        review.choose(g, "model", key="openai/x", model="m", max_cost=1, mine=["anthropic/main"])
    with pytest.raises(review.ReviewError, match="cost limit"):
        review.choose(g, "model", key="anthropic/main", model="claude-haiku-5-5", mine=["anthropic/main"])
    c = review.choose(g, "model", key="anthropic/main", model="claude-haiku-5-5", max_cost=0.5, mine=["anthropic/main"])
    assert c == {"mode": "model", "key": "anthropic/main", "model": "claude-haiku-5-5", "max_cost": 0.5}
    assert g.node(review.SETTING)["author"] == "user"
    assert review.choose(g, "chat") == {"mode": "chat"}


def test_with_a_model_chosen_the_expert_is_a_run_on_that_route_and_its_answer_closes_the_case(w, monkeypatch):
    monkeypatch.setattr(review, "_keys", lambda: {"anthropic/main"})
    review.choose(graphs.G(), "model", key="anthropic/main", model="claude-haiku-5-5", max_cost=0.5, mine=["anthropic/main"])
    four_answered(w)
    seat = rows("SELECT id, state, lane, session, response FROM k_queue WHERE ref = 'review:expert'")[0]
    assert seat[1] == review.ANSWERING and seat[2] == "review" and seat[3] == "" and seat[4].startswith("run:")
    run = graphs.G().node(seat[4])
    grant = graphs.G().node(f"{seat[4]}:grant")["attrs"]
    assert grant["routes"] == [{"key": "anthropic/main", "model": "claude-haiku-5-5", "roles": ["lead"]}]
    assert grant["max_cost"] == 0.5 and grant["max_steps"] == review.EXPERT_STEPS and grant["max_agents"] == 1
    assert run["attrs"]["review_case"] == rows("SELECT parent FROM k_queue WHERE id = ?", seat[0])[0][0]  # the case it answers
    assert "A 는 B 이다" in run["content"] and run["content"].count("pass · clause: H1") == 4  # the four verdicts, the node
    new_conversation()  # still at work: nothing changes
    assert rows("SELECT state FROM k_queue WHERE id = ?", seat[0])[0][0] == review.ANSWERING
    monkeypatch.setattr(review, "_outcome", lambda g, r: ("done", "flag · clause: H1 · turn: chat:abc 12:00 · the model's reading"))
    new_conversation()
    assert rows("SELECT state FROM k_queue WHERE id = ?", seat[0])[0][0] == "done"
    assert rows("SELECT state FROM k_queue WHERE kind = 'review-case'")[0][0] == "done"
    node = rows("SELECT id FROM k_nodes WHERE content = 'A 는 B 이다'")[0][0]
    assert "review case" in (graphs.G().get_node(node)["attrs"] or {}).get("disputed", "")


def test_an_answer_without_its_pointers_or_a_run_that_fails_gives_the_seat_back_to_a_chat(w, monkeypatch):
    monkeypatch.setattr(review, "_keys", lambda: {"anthropic/main"})
    review.choose(graphs.G(), "model", key="anthropic/main", model="claude-haiku-5-5", max_cost=0, mine=["anthropic/main"])
    four_answered(w)
    seat = rows("SELECT id FROM k_queue WHERE ref = 'review:expert'")[0][0]
    monkeypatch.setattr(review, "_outcome", lambda g, r: ("done", "Looks fine to me."))
    t = new_conversation()
    assert rows("SELECT session FROM k_queue WHERE id = ?", seat)[0][0] == t  # a chat seat again, handed at once
    assert rows("SELECT state FROM k_queue WHERE kind = 'review-case'")[0][0] == "open"


def test_a_model_that_cannot_start_leaves_the_expert_a_chat_seat(w, monkeypatch):
    review.choose(graphs.G(), "model", key="anthropic/main", model="claude-haiku-5-5", max_cost=1, mine=["anthropic/main"])

    def refused(*a, **k):
        raise RuntimeError("container 'default' is not in force")

    monkeypatch.setattr(review, "_keys", lambda: {"anthropic/main"})
    monkeypatch.setattr(review, "_begin", refused)
    four_answered(w)
    assert rows("SELECT state FROM k_queue WHERE ref = 'review:expert'")[0][0] == "ready"


def test_a_key_deleted_since_it_was_chosen_leaves_the_expert_a_chat_seat(w, monkeypatch):
    review.choose(graphs.G(), "model", key="anthropic/main", model="claude-haiku-5-5", max_cost=1, mine=["anthropic/main"])
    monkeypatch.setattr(review, "_keys", lambda: set())
    four_answered(w)
    assert tuple(rows("SELECT state, response FROM k_queue WHERE ref = 'review:expert'")[0]) == ("ready", None)


def test_a_seat_on_a_node_from_a_site_answer_is_shown_the_users_words_and_cites_the_item(w):
    """A node taken in from an answer on the site names the item in its evidence; the answer is kept on that item, so the
    seat is shown the question and the user's words (SOURCE), and its verdict cites the item (turn: approvals:N)."""
    g = graphs.G()
    w.topic()
    workqueue.push(w.s, "add the box's total CPU limit, and match the visible cores to cpus?", lane="wait")
    [q] = workqueue.asks(g)
    with g.tx():
        workqueue.answer(g, [q["id"]], "보이는 코어 수만 맞춰 줘")
    work_api.add(w.s, "directive", "보이는 코어 수를 정책의 cpus 에 맞춘다", "geo", by="user",
                 evidence=f"sourced: https://www.m00nny.kr/approvals (asks) item {q['id']} — answers the second part only")
    out = work_api.start()
    t = token(out)
    assert f"SOURCE     the site answer, item {q['id']}" in out
    assert "said:    보이는 코어 수만 맞춰 줘" in out and "asked:   add the box's total CPU limit" in out
    seat = [r[0] for r in seats() if r[4] == t][0]
    out = workqueue.ack(t, seat, response=f"pass · clause: U1 · turn: approvals:{q['id']} · it says what was answered", next=False)
    assert f"ITEM {seat} done" in out and "held to U1" in out


def test_the_intake_item_of_a_site_answer_is_a_source_too_and_other_evidence_has_none(w):
    g = graphs.G()
    w.topic()
    workqueue.push(w.s, "cpuset 으로도 걸까?", lane="wait")
    [q] = workqueue.asks(g)
    work_api.end(w.s)
    with g.tx():
        workqueue.answer(g, [q["id"]], "이미 되어 있으면 됐다")
    [r] = workqueue._rows(g, "SELECT * FROM k_queue WHERE lane = 'user' AND text LIKE '%이미 되어 있으면%'")
    s = token(work_api.start(w.s, said="go on"))
    work_api.add(s, "directive", "이미 적용되어 있으면 cpuset 을 따로 걸지 않는다", "geo", by="user",
                 evidence=f"sourced: https://www.m00nny.kr/approvals (asks) — 사이트 답, 접수 항목 {r['id']}")
    work_api.add(s, "directive", "표를 그대로 둔다", "geo", by="user", evidence="chat: 2026-12-30 10:02 KST")
    nodes = [n for (n,) in rows("SELECT ref FROM k_queue WHERE kind = 'review-case' ORDER BY id")]
    site, chat = (review.source(g, n) for n in nodes)
    i = next(k for k, x in enumerate(site) if x.startswith(f"SOURCE     the site answer, item {q['id']}"))
    assert site[i + 1] == "  asked:   cpuset 으로도 걸까?" and site[i + 2] == "  said:    이미 되어 있으면 됐다"
    # the chat message has no words of the user's on the server: only the intake that carried it, in the model's words
    assert chat and all("site answer" not in x for x in chat) and "in the model's words: go on" in chat[0]


def test_what_an_item_is_about_and_what_was_written_from_it_are_read_by_query(w):
    """U87: push names what an item is about (on=…); an answer given on the site names the question it answers and
    inherits what that was about; a node written as the user's names the item that carried the message; and query reads
    the items, their answers and those links (items, item_links) — never which session holds an item."""
    from refhandbook import query_api

    g = graphs.G()
    w.topic()
    work_api.add(w.s, "claim", "A 는 B 이다", "geo", by="model")
    out = workqueue.push(w.s, "keep A, or drop it?", lane="wait", on=["geo/H1", "nowhere/X9"])
    assert "NOT PLACED in on: nowhere/X9" in out
    assert "NOTE: a question put to the user names" in workqueue.push(w.s, "and this?", lane="wait")
    [_, q] = workqueue.asks(g)
    with g.tx():
        workqueue.answer(g, [q["id"]], "keep it")
    [carried] = workqueue._rows(g, "SELECT * FROM k_queue WHERE text LIKE '%keep it%' AND lane = 'session'")
    workqueue.pop(w.s)  # the answer comes into this session's hand
    work_api.add(w.s, "directive", "A 를 둔다", "geo", by="user", evidence=f"sourced: https://www.m00nny.kr/approvals (asks) item {carried['id']}")
    u = rows("SELECT id FROM k_nodes WHERE content = 'A 를 둔다'")[0][0]
    h1 = rows("SELECT id FROM k_nodes WHERE content = 'A 는 B 이다'")[0][0]
    got = query_api.query(f"SELECT i.id, i.response, l.how FROM item_links l JOIN items i ON i.id = l.item WHERE l.target = '{u}'")
    assert f"{carried['id']}\t\twrote" in got
    got = query_api.query(f"SELECT l.how, l.target, i.response FROM item_links l JOIN items i ON i.id = {q['id']}"
                          f" WHERE l.item = {carried['id']} ORDER BY l.how")
    assert f"answers\titem:{q['id']}\tthe user: keep it" in got and f"on\t{h1}\tthe user: keep it" in got
    # counted, or read by id alone (k_queue's rowid): the authorizer sees the table by its bare name (report 4b1dff0d4f8e)
    assert query_api.query("SELECT count(*) FROM items").splitlines()[-1] == "1 row"
    assert query_api.query(f"SELECT id FROM items WHERE id = {q['id']}").splitlines()[1:] == [str(q["id"]), "1 row"]
    assert query_api.query("SELECT count(*) FROM item_links").splitlines()[-1] == "1 row"
    assert query_api.query("SELECT i.id FROM items i WHERE i.id IN (SELECT item FROM item_links) LIMIT 1").splitlines()[-1] == "1 row"
    with pytest.raises(Exception, match="no such column: session"):
        query_api.query("SELECT session FROM items")
    with pytest.raises(Exception):
        query_api.query("SELECT session, lease_session FROM main.k_queue")  # the authorizer: those columns are not read


def test_pieces_pushed_together_each_name_what_they_are_about(w):
    w.topic()
    work_api.add(w.s, "claim", "A 는 B 이다", "geo", by="model")
    workqueue.push(w.s, ["check A", "then B"], on=["geo/H1"])
    got = rows("SELECT q.text, a.how FROM k_queue q JOIN k_queue_about a ON a.item = q.id WHERE q.text IN ('check A', 'then B')")
    assert sorted(tuple(r) for r in got) == [("check A", "on"), ("then B", "on")]


def test_the_expert_seat_when_handed_shows_the_other_seats_verdicts(w):
    """FOCUS['expert'] says 'Read the other seats' verdicts (pop shows them)': the seat a conversation is handed lists them
    (feedback 02ba46ddfb67, e9921c344918, e12473915c38)."""
    w.topic()
    work_api.add(w.s, "claim", "A 는 B 이다", "geo", by="user")
    for n in range(4):
        t = new_conversation()
        seat = [r[0] for r in seats() if r[4] == t][0]
        workqueue.ack(t, seat, response=f"pass · clause: H1 · turn: chat:abc 12:0{n} · seat {n}", next=False)
    shown = work_api.start()
    expert = token(shown)
    seat = [r for r in seats() if r[4] == expert][0]
    assert seat[1] == "review:expert"
    case = rows("SELECT parent FROM k_queue WHERE id = ?", seat[0])[0][0]
    lines = review.verdicts(graphs.G(), case)
    assert lines[0].startswith("OTHER SEATS") and len(lines) == 5
    assert all(f"seat {n}" in "\n".join(lines) for n in range(4))
    assert "OTHER SEATS" in shown and "seat 3" in shown
