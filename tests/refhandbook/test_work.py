"""The work commands (work_api): one session per conversation, and the atomic writes of the graph."""

import asyncio
import sqlite3
import time

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from refhandbook import Handbook, cards, entry_api, graphs, server, work_api, workqueue
from refhandbook.kernel.packages import work
from refhandbook.store import HandbookError
from refhandbook.work_api import WorkError

from .conftest import Work, node_id, said, token


# ── the session: start comes first ───────────────────────────────────────

def test_start_says_what_the_conversation_has_then_what_to_do_when(hb):
    out = work_api.start()
    assert out.startswith("SESSION S1-") and "pop(session, said=" in out
    head, first = out.split("IN HAND (taken for you; ack it when done):")
    assert head.index("HAVE (0 of 1 done)") < head.index("DO (what you see") < head.index("SIGNALS") < head.index("CAN (") < head.index("KNOW (")
    assert "in hand      1 sys-intake" in head and "next         nothing is queued" in head
    signals = head.split("SIGNALS")[1].split("\nCAN (")[0]
    assert "→ sys-correction" in signals and signals.count("→ sys-") == 13 and "→ sys-search" in signals
    assert "their words" not in out and "→ sys-intent" in out and "→ sys-restatement" in out
    assert "KNOW (topics): none yet. entry_node(title) makes one" in out
    assert "might forget" not in out  # work is queued on what is seen, not on a feeling
    assert len(head) < 6500  # what a conversation reads before anything else is short, all it can do included
    assert "card sys-intake" in first  # and then the first item: the intake of the user's message


def test_start_lists_the_abilities_beside_the_topics_and_anyone_adds_one(w, hb):
    can = work_api.start().split("\nCAN (")[1].split("\nKNOW (")[0]
    assert "→ sys-sandbox" in can and "→ sys-verify" in can and "→ sys-correction" not in can
    assert "lookup(<what you see>)" in can
    hb.save_entry(title="Draw a screen", condition="a page or a screen is to be made", items=[{"text": "draw"}], tags=["skill"], atomic=True)
    lines = work_api.start().split("\nCAN (")[1].splitlines()
    assert lines[1] == "  yours    Draw a screen → draw-a-screen"  # the store's own first
    hb.save_entry(title="Plot a sweep", condition="a sweep is to be drawn", items=[{"text": "draw"}], tags=["skill", "data"], atomic=True)
    data = next(ln for ln in work_api.start().split("\nCAN (")[1].splitlines() if ln.startswith("  data "))
    assert data.startswith("  data     Plot a sweep → plot-a-sweep · ") and "→ sys-table" in data  # in its kind, before the server's


def test_every_ability_of_the_server_is_under_a_kind_of_work_and_none_is_left_out(w):
    can = work_api.start().split("\nCAN (")[1].split("\nKNOW (")[0]
    of = {e["id"]: e["tags"] for e in cards.load()[1] if work_api.ABILITY in e["tags"]}
    assert len(of) >= 50 and all(len(set(tags) & set(work_api.KINDS)) == 1 for tags in of.values())
    assert all(f"→ {i}" in can for i in of) and "more: lookup" not in can and f"  {work_api.OWN}" not in can
    assert all(ln.count("→") <= work_api.SHOWN for ln in can.splitlines())


def test_start_lists_the_topics_with_what_is_open_in_each_the_ones_with_open_work_first(w):
    quiet = w.topic("A quiet topic", name="quiet")
    w.add("object", "nothing is open here", "quiet", by="user", evidence="given")
    w.add("directive", "derive the chart")
    w.add("plan", "run the check")
    w.add("claim", "the chart is conformal", by="user")
    topics = work_api.start().split("KNOW (")[1].splitlines()[1:]
    assert topics[0] == f"  {w.E}  geo · Log chart — 1 open directive, 1 plan, 1 to re-judge"
    assert topics[1] == f"  {quiet}  quiet · A quiet topic"


def test_what_the_user_said_of_themselves_is_put_in_front_of_a_conversation_by_code(hb):
    """local-inference U64: the topic person holds what the user says of themselves across topics; its statements by the
    user that are not finished are made into lines by code (query_api.person: newest first, cut at a bound), and start
    puts them in front — what a model wrote there is not among them."""
    from refhandbook import query_api

    assert query_api.person() == "" and "PERSON (" not in work_api.start()
    entry_api.entry_node("The user, as they say of themselves", name="person")
    s = token(work_api.start())
    work_api.add(s, "object", "전자공학을 전공했다", "person", by="user")
    work_api.add(s, "directive", "짧고 정확하게 답받고 싶다", "person", by="user")
    work_api.add(s, "claim", "아마 물리도 좋아할 것이다", "person")  # the model's: not the user's word
    work_api.end(s)
    assert query_api.person() == "- 짧고 정확하게 답받고 싶다\n- 전자공학을 전공했다"
    out = work_api.start()
    assert out.index("PERSON (what the user said of themselves, topic person") < out.index("HAVE (")
    assert "- 전자공학을 전공했다" in out and "물리" not in out.split("HAVE (")[0]
    assert query_api.person(limit=20) == "- 짧고 정확하게 답받고 싶다"


def test_no_write_without_a_session_and_none_after_its_end(hb):
    entry_api.entry_node("Log chart", name="geo")
    for call in (lambda s: work_api.add(s, "claim", "x holds", "geo"), lambda s: work_api.set_field(s, "geo", "map", "m"),
                 lambda s: work_api.link(s, "a", "basis", "b"), lambda s: work_api.carry(s, "a", "why"), work_api.end):
        with pytest.raises(WorkError, match="start opens one: it is the first call of every conversation"):
            call("S9-nothing")
    s = token(work_api.start())
    work_api.end(s)
    with pytest.raises(WorkError, match=f"no open session '{s}'"):
        work_api.add(s, "claim", "x holds", "geo")


def test_a_conversation_that_goes_on_after_its_session_ended_gets_the_next_one(w):
    """end closes a session before each reply; the user writes again, and start(session, said=…) opens the next one —
    pop takes the queue's items and opens no session."""
    work_api.end(w.s)
    record = workqueue.pop(w.s, said="and now the second part")  # its record may be read; it is not taken over (U76)
    assert record.startswith(f"SESSION {w.s} IS OVER (it ended at ") and "nothing was taken, queued or opened" in record
    out = work_api.start(w.s, said="and now the second part")
    new = token(out)
    assert new != w.s and out.startswith(f"SESSION {new} ({w.s} is over: this conversation goes on in {new})")
    assert "sys-intake" in out and "and now the second part" in out
    work_api.add(new, "claim", "x holds", "geo", by="user")
    work_api.end(new)
    out = work_api.start(new, said="a third")
    assert out.startswith(f"SESSION {token(out)} ({new} is over") and token(out) != new and "a third" in out.split("IN HAND")[1]


def test_a_session_not_used_for_long_is_over_and_the_conversation_goes_on_in_the_next(w):
    w.g.db.execute("UPDATE k_sessions SET active = ? WHERE id = ?", (time.time() - work_api.IDLE - 1, w.s))
    out = work_api.start(w.s)
    assert token(out) != w.s and [s["id"] for s in work_api.sessions.open_sessions(w.g, work_api.STORE)] == [token(out)]


def test_a_session_runs_out_and_start_closes_the_ones_left_open(w):
    w.g.db.execute("UPDATE k_sessions SET active = ? WHERE id = ?", (time.time() - work_api.IDLE - 1, w.s))
    with pytest.raises(WorkError, match="ran out"):
        w.add("claim", "x holds")
    other = token(work_api.start())
    w.g.db.execute("UPDATE k_sessions SET active = ? WHERE id = ?", (time.time() - work_api.IDLE - 1, other))
    third = token(work_api.start())
    assert [s["id"] for s in work_api.sessions.open_sessions(w.g, work_api.STORE)] == [third]
    assert w.g.node(f"session:{other}")["state"] == "closed"


def test_a_session_is_resumed_by_its_token(w):
    assert work_api.start(w.s).startswith(f"SESSION {w.s} (resumed)")


def test_the_server_refuses_a_write_that_names_no_session_until_start_was_called(monkeypatch):
    hb = Handbook(":memory:")
    monkeypatch.setattr(server, "_handbook", hb)
    s = server.make()

    def call(tool, **arguments):
        return asyncio.run(s.call_tool(tool, arguments)).content[0].text

    assert [t.name for t in asyncio.run(s.list_tools())][:7] == ["start", "add", "set", "link", "unlink", "carry", "end"]
    assert call("lookup", situation="the user corrected something").startswith("5 candidate")  # reads are open
    for tool, arguments in (("entry_node", {"title": "t"}), ("save_entry", {"title": "t", "condition": "c"}),
                            ("tag", {"node": "card:sys-correction", "name": "x"})):
        with pytest.raises(ToolError, match="no session is in use. start is the first call"):
            call(tool, **arguments)
    call("start")
    assert call("entry_node", title="t").startswith("entry n:")
    hb.db.execute("UPDATE k_sessions SET active = active - ?", (work_api.WINDOW + 1,))
    with pytest.raises(ToolError, match="no session is in use"):  # in use means used lately, not merely open
        call("entry_node", title="another")


# ── add: one node, one statement ─────────────────────────────────────────

def test_add_makes_one_node_routed_from_its_topic_and_resting_on_its_basis(w):
    a = w.add("assumption", "The metric is diagonal.", by="user")
    out = work_api.add(w.s, "object", "The chart is $x = \\log r$.", "geo", basis=["A1"], by="entailed(A1)",
                       evidence="computed: file:/work/x.py")
    rid, nid = out.split()[:2]
    assert rid == "E1" and said(out).endswith("· object [established] · rests on A1")
    n = w.g.node(nid)
    assert (n["type"], n["state"], n["origin"], n["author"]) == ("object", "established", "entailed(A1)", "model")
    assert n["attrs"]["rid"] == "E1" and n["attrs"]["xref"] == "geo/E1" and n["attrs"]["evidence"] == "computed: file:/work/x.py"
    assert {e["dst"]: e["attrs"] for e in w.g.edges(src=w.E, type_="ref")} == {a: {"label": "A1"}, nid: {"label": "E1"}}
    assert [e["dst"] for e in w.g.edges(src=nid, type_=work.BASIS)] == [a]
    assert w.g.db.execute("SELECT COUNT(*) FROM sqlite_master WHERE name LIKE 'rl\\_%' ESCAPE '\\'").fetchone()[0] == 0


def test_the_default_state_is_the_types_first_and_what_the_user_states_stands(w):
    states = {t: w.g.node(w.add(t, f"one {t}", by=by))["state"]
              for t, by in (("directive", ""), ("assumption", "user"), ("assumption", "model"), ("claim", "user"),
                            ("object", "user(adopted)"), ("plan", ""), ("reading", "model"), ("result", "entailed(A1)"))}
    assert states == {"directive": "active", "assumption": "proposed", "claim": "open", "object": "established",
                      "plan": "queued", "reading": "proposed", "result": "on"}
    assert w.g.node(work_api.resolve(w.g, "geo/A1"))["state"] == "on"  # the user's premise is on


@pytest.mark.parametrize("text, why", [
    ("First thing.\n\nSecond thing.", "holds 2"),
    ("- the first\n- the second", "holds 2"),
    ("1. the first\n2. the second\n3. the third", "holds 3"),
    ("One holds. Two holds. Three holds.", "holds 3"),
    ("a holds; b holds; c holds", "holds 3"),
    ("x" * (work_api.MAX_TEXT + 1), f"at most {work_api.MAX_TEXT}"),
    ("   ", "text is empty"),
])
def test_a_text_that_holds_more_than_one_statement_or_runs_long_is_refused_and_nothing_is_written(w, text, why):
    with pytest.raises(WorkError, match=why) as e:
        w.add("claim", text)
    assert "Nothing was written" in str(e.value)
    assert not w.g.edges(src=w.E, type_="ref")


@pytest.mark.parametrize("text", [
    "The chart is $x = \\log r$; see e.g. the flat case.",
    "It holds for $n \\geq 2$. For $n = 1$ it is trivial.",
    "The operator (linear; bounded; self-adjoint) commutes with the flow.",
    "the object\nits second line",
])
def test_one_statement_with_its_qualifier_a_formula_or_a_parenthesis_is_one(w, text):
    assert w.add("object", text).startswith("n:")


def test_evidence_is_short_and_a_state_is_one_of_the_types(w):
    with pytest.raises(WorkError, match=f"evidence is 401 characters \\(at most {work_api.MAX_EVIDENCE}\\)"):
        w.add("claim", "x holds", evidence="e" * 401)
    with pytest.raises(WorkError, match="'on' is not a state of a claim: one of open, true"):
        w.add("claim", "x holds", state="on")
    with pytest.raises(WorkError, match="'on' is not a state of an unknown: one of isolated, superseded"):
        w.add("unknown", "x is not known", state="on")
    with pytest.raises(WorkError, match="type is one of directive, criterion"):
        w.add("ledger", "x holds")
    with pytest.raises(WorkError, match="by is user, model, or entailed"):
        w.add("claim", "x holds", by="the committee")
    with pytest.raises(WorkError, match="no topic 'nowhere'"):
        w.add("claim", "x holds", "nowhere")
    with pytest.raises(WorkError, match="no node 'E9'"):
        w.add("claim", "x holds", basis=["E9"])
    k = w.add("plan", "wait for the user's alpha", state="blocked: user")
    assert w.g.node(k)["state"] == "blocked" and w.g.node(k)["attrs"]["status"] == "blocked: user"


def test_a_node_routed_under_another_label_is_still_found_by_its_own_name_and_its_number_is_not_reused(w):
    e1 = w.add("object", "the chart", by="user")
    entry_api.ref(w.E, e1, label="the chart itself")  # the topic relabels its route
    assert work_api.resolve(w.g, "geo/E1") == e1 and work_api.resolve(w.g, "geo/the chart itself") == e1
    assert work_api.add(w.s, "object", "its inverse", "geo", basis=["E1"], by="entailed(E1)").startswith("E2 ")


def test_a_basis_may_be_in_another_topic(w):
    w.add("result", "Mellin transform of a Gaussian", by="user", evidence="sourced: https://example.org/mellin")
    w.topic("The natural numbers", name="num")
    out = work_api.add(w.s, "object", "the sum over n of Gaussians", "num", basis=["geo/T1"], by="entailed(geo/T1)")
    assert out.startswith("E1 ") and said(out).endswith("rests on T1")


# ── set, link, unlink ────────────────────────────────────────────────────

def test_set_replaces_one_field_and_a_withdrawn_node_names_what_rests_on_it(w):
    a = w.add("assumption", "the metric is diagonal", by="user")
    e = w.add("object", "the chart", basis=["A1"], by="entailed(A1)")
    w.add("claim", "an old claim", basis=["A1"], by="user", state="refuted")
    out = w.set("geo/A1", "state", "off")
    assert out.splitlines() == ["A1 state: on → off", f"RESTS ON IT: E1 ({e})",
                                "  each: re-derive it, set it stale, or unlink this basis"]  # not the refuted claim
    assert w.g.node(a)["state"] == "off"
    assert w.set(e, "text", "the chart, restated") == "E1 text set" and w.g.node(e)["content"] == "the chart, restated"
    assert w.set(e, "by", "model") == "E1 by set" and w.g.node(e)["origin"] == "model"
    assert w.set(e, "evidence", "followed") == "E1 evidence set"
    with pytest.raises(WorkError, match="holds 2"):
        w.set(e, "text", "one thing.\n\nand another.")
    out = w.set(a, "text", "the metric is diagonal in the log chart")  # a correction in place: what rests on it is named
    assert out.splitlines() == ["A1 text set", f"RESTS ON IT: E1 ({e})",
                                "  each: still holds, re-derive it, set it stale, or unlink this basis"]
    with pytest.raises(WorkError, match="field is text, state, by or evidence"):
        w.set(e, "content", "x")


def test_link_and_unlink_make_and_take_one_edge(w):
    a, b = w.add("object", "the first", by="user"), w.add("object", "the second", by="user")
    assert w.link("geo/E2", "basis", "geo/E1") == "E2 basis E1"
    assert [e["dst"] for e in w.g.edges(src=b, type_=work.BASIS)] == [a]
    new = w.add("object", "the first, corrected", by="user")
    assert w.link(new, "replaces", a) == "E3 replaces E1"
    assert said(work_api.unlink(w.s, b, "basis", a)) == "E2 no longer basis E1" and not w.g.edges(src=b, type_=work.BASIS)
    with pytest.raises(WorkError, match="no basis link E2 → E1"):
        work_api.unlink(w.s, b, "basis", a)
    with pytest.raises(WorkError, match="type is one of basis, on, replaces"):
        w.link(b, "ref", a)
    with pytest.raises(WorkError, match="not linked to itself"):
        w.link(a, "basis", a)


def test_a_topic_takes_its_map_its_question_and_its_review(w):
    assert w.set("geo", "map", "Q the chart\n└─ Q1 the metric → A1") == "geo: map set"
    assert "MAP\nQ the chart" in entry_api.open_node("geo")
    w.set("geo", "question", "What is the chart?")
    assert w.g.node(w.E)["attrs"]["question"] == "What is the chart?"
    with pytest.raises(WorkError, match="a topic's fields are map, question and reviewed"):
        w.set("geo", "text", "x")
    with pytest.raises(WorkError, match=f"map is 2001 characters \\(at most {work_api.MAX_MAP}\\)"):
        w.set("geo", "map", "m" * 2001)


def test_a_review_comes_due_by_the_sessions_that_worked_in_a_topic(w):
    w.add("object", "the first", by="user")
    assert w.g.node(w.E)["attrs"]["sessions"] == 1
    w.add("object", "the second", by="user")
    assert w.g.node(w.E)["attrs"]["sessions"] == 1  # one session counts once
    w.g.update_node(w.E, actor="kernel", attrs={"sessions": 7}, validate=False)
    assert "REVIEW: 7 sessions since this topic's procedure was last reviewed" in entry_api.open_node("geo")
    assert w.set("geo", "reviewed", "no gap: the refusals were read") == "geo: reviewed set"
    assert "REVIEW" not in entry_api.open_node("geo")
    assert w.g.db.execute("SELECT event FROM k_log WHERE event LIKE 'review: %'").fetchone()[0] == "review: no gap: the refusals were read"


# ── two sessions ─────────────────────────────────────────────────────────

def test_a_write_that_meets_another_sessions_change_is_refused_once_with_what_the_node_says_now(w):
    e = w.add("object", "the chart", by="user")
    other = Work(w.hb)
    assert other.set(e, "state", "superseded") == "E1 state: established → superseded"
    with pytest.raises(WorkError) as c:
        w.set(e, "evidence", "followed")
    assert "CONFLICT: another session changed E1" in str(c.value) and "It now reads: [superseded] the chart" in str(c.value)
    assert w.g.node(e)["attrs"]["evidence"] == ""  # nothing was written
    assert w.set(e, "evidence", "followed") == "E1 evidence set"  # decided again with it in view: it goes through


# ── end ──────────────────────────────────────────────────────────────────

def test_end_names_an_open_directive_of_a_topic_worked_in_and_closes(w):
    u = w.add("directive", "derive the chart")
    w.end()
    later = Work(w.hb)
    later.add("object", "the chart", by="user", evidence="followed")
    out = later.end()
    assert out.startswith(f"ENDED {later.s}: 1 node changed: E1 [established]")
    assert "DIRECTIVE U1 is open: this session neither changed it (set) nor carried it (carry)" in out
    third = Work(w.hb)
    assert said(work_api.carry(third.s, "geo/U1", "waiting for the user's metric")) == "U1 carried: waiting for the user's metric"
    third.set(u, "state", "done")
    assert "U1 [done]" in third.end()


def test_end_queues_an_error_of_a_topic_worked_in_for_a_later_session_and_notes_a_missing_directive(w):
    w.add("assumption", "the metric is diagonal", by="user")
    w.add("object", "the chart", basis=["A1"], by="entailed(A1)")
    w.set("geo/A1", "state", "off")
    out = w.end()
    assert out.startswith(f"ENDED {w.s}: 2 nodes changed")
    assert "fix: geo: E1: rests on A1, which is off: re-derive E1, set it stale, or unlink that basis" in out
    assert "NO DIRECTIVE: nodes were written but none says what the user asked" in out
    g = graphs.G()
    assert g.db.execute("SELECT topic FROM k_queue WHERE lane = 'user' AND text LIKE 'fix: geo: E1%'").fetchone()[0] == w.E


def test_a_session_that_wrote_nothing_ends_and_only_an_open_directive_is_carried(w):
    with pytest.raises(WorkError, match="only an open directive is carried"):
        work_api.carry(w.s, w.add("object", "the chart", by="user"), "why")
    idle = Work(w.hb)
    out = idle.end()  # what it did not do stays in the queue for another session (U96), the intake of its message too
    assert out.startswith(f"ENDED {idle.s}: 0 nodes changed\nHANDED ON (shared lane") and "card: sys-intake" in out


def test_what_the_model_writes_cannot_stand_under_the_users_line(w):
    w.add("directive", "derive the chart")
    w.add("assumption", "smoothness", by="model", evidence="closure: U1")
    w.add("object", "the chart", basis=["A1"], by="user", evidence="followed")
    assert "fix: geo: E1: rests on A1, which the model wrote; a user node cannot" in w.end()
    w = Work(w.hb)
    w.add("assumption", "a premise with no closure", by="model")
    assert "A2: the model proposes it without 'closure:" in entry_api.open_node("geo")


def test_a_sourced_reading_of_a_file_written_as_the_models_assumption_is_told_to_be_a_result(w):
    out = work_api.add(w.s, "assumption", "the reconciler mounts the vault idmapped", "geo", by="model",
                       evidence="sourced: file:/work/site/src/portal/sso.py:47-58")
    assert "is a result, not a premise" in out and "type result" in out
    for type, by, ev in (("result", "model", "sourced: file:/x.py:1"), ("assumption", "user", "sourced: file:/x.py:1"),
                         ("assumption", "model", "closure: U1"), ("assumption", "model", "sourced: chat:abc")):
        assert "not a premise" not in work_api.add(w.s, type, f"a {type} by {by}", "geo", by=by, evidence=ev)


def test_the_commands_are_described_in_a_few_lines_each():
    for fn in work_api.WRITE_TOOLS:
        assert len(fn.__doc__) < 520, fn.__name__
    assert graphs.G is work_api.G


def test_a_session_works_in_the_topics_of_the_statements_it_changed_not_of_the_entries_they_ref(hb):
    """A topic that refs another topic's entry is not worked in by a session that only wrote in that other topic."""
    w = Work(hb)
    E1 = w.topic()
    w.add("directive", "Chart the log measure")
    w.end(idle="a test writes without a user")
    w2 = Work(hb)
    E2 = w2.topic(title="Chart notes", name="notes", why_new="its notes, not the chart")
    entry_api.ref(E1, E2, "notes")
    w2.add("plan", "collect the notes", topic="notes")
    assert w2.end(idle="a test writes without a user").startswith("ENDED")


def test_what_a_call_wrote_is_kept_when_it_returns(tmp_path, monkeypatch):
    """Every write a call makes is there for another process (the runner, the site) once it has answered. On
    2026-12-26 the line that ends each answer (workqueue.have_line) wrote outside any transaction: the first add
    left one open, no job was seen by the runner after it, and a restart would have dropped the rest."""
    from refhandbook import cap_api, workqueue
    from refhandbook.agents.workspace import Workspace
    from refhandbook.store import Handbook

    monkeypatch.setenv("RHB_RUNNER", "external")
    hb = Handbook(tmp_path / "u.db")
    monkeypatch.setattr(server, "_handbook", hb)
    monkeypatch.setattr(cap_api, "_resolve", lambda: hb)
    graphs.bind(hb)
    other = sqlite3.connect(tmp_path / "u.db", timeout=0.2)
    seen = lambda sql, *a: other.execute(sql, a).fetchone()  # noqa: E731
    try:
        sid = token(work_api.start(said="measure it"))
        assert seen("SELECT 1 FROM k_sessions WHERE id = ?", sid)
        entry_api.entry_node("Log chart", name="geo")
        n = node_id(work_api.add(sid, "claim", "the chart is flat", "geo", state="open"))
        assert seen("SELECT 1 FROM k_nodes WHERE id = ?", n)
        work_api.set_field(sid, n, "state", "true")
        assert seen("SELECT state FROM k_nodes WHERE id = ?", n) == ("true",)
        i = int(workqueue.push(sid, "draw it").split()[1])
        assert seen("SELECT state FROM k_queue WHERE id = ?", i) == ("ready",)
        assert "HAVE (" in cap_api.shell("echo hi", wait=0, session=sid, topic="geo")
        assert seen("SELECT count(*) FROM k_nodes WHERE type = 'job' AND state = 'queued'") == (1,)
        workqueue.ack(sid, 1, response="taken in")
        assert seen("SELECT state FROM k_queue WHERE id = 1") == ("done",)
        hb.save_entry(title="A chart", condition="a chart is wanted", items=[{"text": "draw"}])
        assert seen("SELECT 1 FROM entries WHERE id = 'a-chart'")
        work_api.end(sid)
        assert seen("SELECT closed IS NOT NULL FROM k_sessions WHERE id = ?", sid) == (1,)
        hb.db.execute("UPDATE k_queue SET why = 'alone' WHERE id = 1")  # a write outside a transaction is kept at once
        assert seen("SELECT why FROM k_queue WHERE id = 1") == ("alone",) and not hb.db.in_transaction
        assert isinstance(Workspace(hb).policies(), list)
    finally:
        other.close()
        graphs.bind(None)
        hb.close()


def test_a_commit_that_fails_leaves_no_transaction_open(hb):
    g = graphs.G()
    g.db.execute("CREATE TABLE a (id INTEGER PRIMARY KEY)")
    g.db.execute("CREATE TABLE b (a INTEGER REFERENCES a(id) DEFERRABLE INITIALLY DEFERRED)")
    for unit in (g.tx, hb._tx):
        with pytest.raises(sqlite3.IntegrityError), unit():
            g.db.execute("INSERT INTO b VALUES (7)")  # refused only when it is committed
        assert not g.db.in_transaction and g.db.execute("SELECT count(*) FROM b").fetchone()[0] == 0


def test_an_item_whose_lease_ran_out_is_said_to_wait_without_being_written(w):
    from refhandbook import workqueue

    i = int(workqueue.push(w.s, "draw it").split()[1])
    with w.g.tx():
        w.g.db.execute("UPDATE k_queue SET state = 'leased', lease_session = ?, lease_until = 1 WHERE id = ?", (w.s, i))
    before = w.g.db.total_changes
    assert f"{i} draw it" in workqueue.have_line(w.g, w.s).split("next ")[1] and w.g.db.total_changes == before


def test_several_quoted_turns_of_one_chat_are_a_locator_not_a_history(w):
    """Report 600d718f4fb7: 'turn 2 "…", turn 4 "…"' under one chat: locator is where the words are, not their history."""
    w.add("directive", "quoted at several turns", evidence='chat:abc turn 2 "레이텍은 출력용", turn 4 "항을 정점"')
    w.add("directive", "a reworded history", evidence="chat:abc turn 2 said X; turn 4 changed it to Y")
    w.add("directive", "sessions told one after another", evidence='session 3 “first”, session 5 then')
    out = entry_api.open_node("geo")
    assert "U1: its evidence holds a history" not in out
    assert "U2: its evidence holds a history" in out and "U3: its evidence holds a history" in out
