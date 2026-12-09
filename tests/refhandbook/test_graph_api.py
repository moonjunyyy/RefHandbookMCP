"""The graph's JSON API (refhandbook/graph_api.py, /handbook/api/v1): the entry graph as nodes and links, read-only,
behind the site sign-in, each person their own store. The overview holds what joins the topics and counts the rest."""

from __future__ import annotations

import pytest

from refhandbook import entry_api, graphs, server, work_api
from refhandbook.kernel import runtime

from .conftest import node_id, token
from .test_remote import BASE, FakeAccounts, built, cfg, client, key, site_token  # noqa: F401 — fixtures

G = "/handbook/api/v1"
CARD = "card:geo-where-things-are"


@pytest.fixture
def accounts():
    return FakeAccounts({"moon", "kim"}, admins=set())


def get(c, path, uid="moon", **params):
    return c.get(G + path, params=params, headers={"X-Auth-Token": site_token(c.key, uid), "Origin": BASE})


def _two_topics(uid="moon"):
    """Two topics: geo routes to its two statements, a card and the other topic; num routes to its statement and
    to geo's first one; a statement of each carries the tag charts. Returns (geo, num, e1, e2, n1)."""
    hb = server._user_store(uid)
    graphs.use_resolver(lambda: hb)  # the store, outside a request
    try:
        s = token(work_api.start())
        geo = node_id(entry_api.entry_node("the log chart", name="geo"))
        num = node_id(entry_api.entry_node("the natural numbers", name="num"))
        e1 = node_id(work_api.add(s, "object", "the object", "geo", by="user", evidence="given"))
        e2 = node_id(work_api.add(s, "object", "its chart", "geo", by="user", evidence="given", basis=["E1"]))
        n1 = node_id(work_api.add(s, "object", "the count", "num", by="user", evidence="given"))
        hb.save_entry(title="Geo: where things are", kind="reference", condition="picked up again", body="notes")
        entry_api.ref(geo, CARD)
        entry_api.ref(geo, num)
        entry_api.ref(num, e1, "the object")
        for node, tag in ((geo, "structure:entry-1"), (num, "structure:entry-1"), (e2, "charts"), (n1, "charts")):
            entry_api.tag(node, tag)
    finally:
        graphs.use_resolver(server.handbook)
    return geo, num, e1, e2, n1


def test_the_graph_is_behind_the_sign_in_and_each_person_reads_their_own(client):
    geo = _two_topics()[0]
    for path in ("/graph", f"/graph/entry?id={geo}", f"/node?id={geo}"):
        assert client.get(G + path).status_code == 401
    assert get(client, "/graph", uid="kim").json() == {"nodes": [], "links": []}
    assert get(client, "/node", uid="kim", id=geo).status_code == 404


def test_the_overview_holds_the_topics_and_what_joins_them_and_counts_the_rest(client):
    geo, num, e1, e2, n1 = _two_topics()
    seen = get(client, "/graph").json()
    nodes = {n["id"]: n for n in seen["nodes"]}
    assert set(nodes) == {geo, num, CARD, "tag:charts", e1}  # not e2, n1: one topic's own
    assert (nodes[geo]["type"], nodes[geo]["title"], nodes[geo]["n"]) == ("entry", "the log chart", 2)
    assert nodes[num]["n"] == 2 and "ledger" not in nodes[geo]
    assert nodes[e1]["type"] == "row" and nodes[e1]["kind"] == "object" and nodes[e1]["shared"] is True
    assert nodes[CARD]["title"] == "Geo: where things are" and nodes["tag:charts"]["type"] == "tag"
    assert {(x["s"], x["t"], x["kind"]) for x in seen["links"]} == {
        (geo, num, "route"), (geo, CARD, "card"), (geo, e1, "shared"),
        (num, e1, "shared"), (geo, "tag:charts", "tag"), (num, "tag:charts", "tag")}  # the structure mark joins nothing


def test_an_entry_opens_into_its_rows_their_basis_links_and_their_tags(client):
    geo, _num, e1, e2, _n1 = _two_topics()
    seen = get(client, "/graph/entry", id=geo).json()
    nodes = {n["id"]: n for n in seen["nodes"]}
    assert seen["id"] == geo and set(nodes) == {e1, e2, "tag:charts"}
    assert (nodes[e2]["type"], nodes[e2]["kind"], nodes[e2]["state"], nodes[e2]["label"]) == ("row", "object", "established", "E2")
    assert nodes[e2]["title"] == "E2 · its chart" and nodes[e1]["mark"] is False
    assert {(x["s"], x["t"], x["kind"]) for x in seen["links"]} == {(e2, e1, "basis"), (e2, "tag:charts", "tag")}
    assert get(client, "/graph/entry", id=e1).status_code == 404  # a statement is not an entry
    assert get(client, "/graph/entry", id="n:nothing").status_code == 404


def test_a_node_says_what_it_is_and_nothing_is_written(client):
    geo, _num, e1, _e2, _n1 = _two_topics()
    g = runtime.attach(server._user_store("moon")).g
    before = g.db.execute("SELECT COUNT(*), COALESCE(SUM(version), 0) FROM k_nodes").fetchone()[:]
    one = get(client, "/node", id=e1).json()
    assert (one["type"], one["state"], one["name"], one["content"], one["cut"]) == ("object", "established", "geo/E1", "the object", False)
    assert one["in"]["ref"] == 2 and one["in"]["basis"] == 1  # two topics, and the statement that rests on it
    assert get(client, "/node", id="n:nothing").status_code == 404
    get(client, "/graph")
    get(client, "/graph/entry", id=geo)
    assert g.db.execute("SELECT COUNT(*), COALESCE(SUM(version), 0) FROM k_nodes").fetchone()[:] == before
