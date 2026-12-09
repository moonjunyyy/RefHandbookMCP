"""Deleting a topic or a tag (entry_api.delete_node): refused while it has links unless forced, only
entry nodes and tags, only the writer's own, and logged."""

import asyncio
import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from refhandbook import entry_api, server
from refhandbook.entry_api import EntryError
from refhandbook.kernel.graph import Forbidden

from .conftest import node_id as _id
from .test_entry_graph import _card, _row, g, rs  # noqa: F401 (g and rs are fixtures)


def test_an_empty_entry_is_deleted_and_the_log_says_what_it_was(rs, g):  # noqa: F811
    eid = _id(entry_api.entry_node("made twice by mistake"))
    assert entry_api.delete_node(eid) == f"deleted entry {eid}: made twice by mistake"
    assert g.get_node(eid) is None
    (event,) = g.db.execute("SELECT actor, ref, meta FROM k_log WHERE event = 'node.delete'").fetchall()
    assert event[0] == "model" and event[1] == eid
    assert json.loads(event[2]) == {"type": "entry", "title": "made twice by mistake", "links_out": {}, "links_in": {}}
    with pytest.raises(EntryError, match="no node"):
        entry_api.delete_node(eid)


def test_an_entry_with_links_is_refused_with_their_counts_and_force_deletes_it_with_them(rs, g):  # noqa: F811
    row, card = _row(rs), _card(rs)
    eid = _id(entry_api.entry_node("the log chart"))
    other = _id(entry_api.entry_node("a neighbouring topic"))
    entry_api.ref(eid, row, label="E1")
    entry_api.ref(eid, card)
    entry_api.tag(eid, "charts")
    entry_api.ref(other, eid)
    with pytest.raises(EntryError) as e:
        entry_api.delete_node(eid)
    assert "still has links (out: ref 2, tagged 1; in: ref 1)" in str(e.value) and "Nothing was deleted" in str(e.value)
    assert g.get_node(eid) is not None and len(g.edges(src=eid)) == 3
    assert entry_api.delete_node(eid, force=True) == f"deleted entry {eid}: the log chart (with 4 links)"
    assert g.get_node(eid) is None and not g.edges(src=eid) and not g.edges(dst=eid)
    for kept in (row, card, "tag:charts", other, rs.E):  # what it reached stays
        assert g.get_node(kept) is not None
    assert [e["src"] for e in g.edges(dst=row, type_="ref")] == [rs.E]  # the statement is still its own topic's


def test_a_tag_is_deleted_once_nothing_carries_it(rs, g):  # noqa: F811
    eid = _id(entry_api.entry_node("topic"))
    entry_api.tag(eid, "Fourier")
    with pytest.raises(EntryError, match=r"tag tag:fourier still has links \(in: tagged 1\)"):
        entry_api.delete_node("tag:fourier")
    entry_api.tag(eid, "Fourier", remove=True)
    assert entry_api.delete_node("tag:fourier") == "deleted tag tag:fourier: Fourier"
    assert g.get_node("tag:fourier") is None and g.get_node(eid) is not None


def test_statements_and_cards_are_not_deleted_here_and_neither_is_another_writers_node(rs, g):  # noqa: F811
    row, card = _row(rs), _card(rs)
    for node, where in ((row, "a statement is closed by its state"), (card, "delete_entry")):
        with pytest.raises(EntryError, match=where):
            entry_api.delete_node(node, force=True)
        assert g.get_node(node) is not None
    g.put_node("n:users", "entry", actor="user", content="the user's own topic")
    with pytest.raises(Forbidden, match="written by user"):
        entry_api.delete_node("n:users")
    assert g.get_node("n:users") is not None


def test_the_tool_is_registered_as_a_delete_and_its_refusal_reaches_the_caller(rs, monkeypatch):  # noqa: F811
    monkeypatch.setattr(server, "_handbook", rs.hb)
    eid = _id(entry_api.entry_node("topic"))
    entry_api.tag(eid, "kept")
    s = server.make()
    tools = {t.name: t for t in asyncio.run(s.list_tools())}
    assert tools["delete_node"].annotations.destructive_hint is True
    with pytest.raises(ToolError, match=r"still has links \(out: tagged 1\)"):
        asyncio.run(s.call_tool("delete_node", {"node": eid}))
    done = asyncio.run(s.call_tool("delete_node", {"node": eid, "force": True})).content[0].text
    assert done == f"deleted entry {eid}: topic (with 1 link)"
