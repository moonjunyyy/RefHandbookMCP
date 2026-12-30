"""A conversation is the chain of its sessions (handbook-entry-graph U70, A52): it goes on from its last session only;
going on, what it read counts unless changed since, and what it handed on comes back; a new one begins from nothing."""

import pytest

from refhandbook import gates, graphs, server, work_api, workqueue

from .conftest import Work, token


@pytest.fixture
def w(hb, monkeypatch):
    monkeypatch.setattr(gates, "ENABLED", True)
    monkeypatch.setattr(server, "_handbook", hb)
    graphs.G()
    return Work(hb)


def label(sid: str) -> str:
    return graphs.G().db.execute("SELECT label FROM k_sessions WHERE id = ?", (sid,)).fetchone()[0]


def queued(sid: str) -> list[str]:
    g = graphs.G()
    return [r[0] or r[1] for r in g.db.execute(
        "SELECT ref, text FROM k_queue WHERE state = 'ready' AND mandatory = 1 AND lane = 'session' AND session = ?"
        " AND kind != 'near' ORDER BY id", (sid,))]


def test_a_new_conversation_is_its_own_and_one_that_goes_on_keeps_it(w):
    assert label(w.s) == w.s
    work_api.end(w.s)
    out = work_api.start(w.s, said="and then")
    s2 = token(out)
    assert label(s2) == w.s and f"CONVERSATION {w.s}" in out.split("\n")[1]
    work_api.end(s2)
    s3 = token(work_api.start(s2, said="later, in a new chat"))
    assert label(s3) == w.s
    assert label(token(work_api.start())) != w.s  # no session named: a new conversation


def test_a_conversation_goes_on_only_from_its_last_session(w):
    work_api.end(w.s)
    s2 = token(work_api.start(w.s, said="first"))
    work_api.end(s2)
    out = work_api.start(w.s, said="from the earlier one again")
    s3 = token(out)
    assert label(s3) == s3 and f"went on from it in {s2}" in out and f"name {s2}" in out


def test_cards_and_nodes_the_conversation_read_count_until_they_change(w):
    w.topic()
    server.open_entry("sys-intent", session=w.s)
    work_api.end(w.s)
    s2 = token(work_api.start(w.s, said="go on"))
    work_api.add(s2, "directive", "draw the chart", "geo")
    assert "sys-intent" not in queued(s2)  # read in this conversation, unchanged
    fresh = token(work_api.start())
    work_api.add(fresh, "directive", "draw the other chart", "geo")
    assert "sys-intent" in queued(fresh)  # another conversation read nothing


def test_a_node_read_in_the_conversation_is_read_again_once_another_conversation_changed_it(w):
    E = w.topic()
    from refhandbook import entry_api
    entry_api.open_node("geo", session=w.s)
    work_api.end(w.s)
    s2 = token(work_api.start(w.s, said="go on"))
    assert gates._read(graphs.G(), s2, E)
    other = token(work_api.start())
    g = graphs.G()
    with g.tx():
        from refhandbook.kernel import sessions
        sessions.claim(g, sessions.get(g, other, "store"), [E])  # another conversation writes the topic
    assert not gates._read(graphs.G(), s2, E)


def test_what_a_conversation_handed_on_comes_back_when_it_goes_on(w):
    workqueue.push(w.s, text="check the second chart")
    out = work_api.end(w.s)
    assert "HANDED ON" in out
    out = work_api.start(w.s, said="go on")
    s2 = token(out)
    assert "item(s) it handed on are back" in out  # the task and the intake of its message (U96)
    g = graphs.G()
    assert g.db.execute("SELECT count(*) FROM k_queue WHERE session = ? AND text = 'check the second chart'", (s2,)).fetchone()[0] == 1


def test_what_another_conversation_handed_on_stays_shared(w):
    workqueue.push(w.s, text="check the third chart")
    work_api.end(w.s)
    fresh = token(work_api.start())
    g = graphs.G()
    assert g.db.execute("SELECT lane FROM k_queue WHERE text = 'check the third chart'").fetchone()[0] == "user"
    assert label(fresh) == fresh
