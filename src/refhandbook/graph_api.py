"""The graph, for the person it belongs to (the site's page /handbook; docs/entry-graph.md): the entry graph as
nodes and links, read-only, as JSON behind the site sign-in.

Three readings, each small enough to draw:

    GET /handbook/api/v1/graph             the overview: every entry (a topic, with the number of rows it routes
                                           to), the cards and the other entries it routes
                                           to, the tags it and its rows carry, and the rows more than one entry
                                           routes to. What joins two topics is there (a route between entries, a
                                           shared row, a tag of both); a row only one entry reaches is not.
    GET /handbook/api/v1/graph/entry?id=   one entry opened: the rows it routes to, the basis links between those
                                           rows, and their tags.
    GET /handbook/api/v1/node?id=          one node: what it is and what it says.
    GET /handbook/api/v1/tree?id=&dir=     a topic or a node read as a tree (entry_api.tree_rows): down, what
                                           rests on it; up, what it rests on. depth, k, live as there.
    POST /handbook/api/v1/node/edit        the person changes what they read: a topic's title or question, a
                                           statement's text {id, field, value}. The one write here.

A person reads and edits their own store only. An edit is the person's own: a statement the model wrote becomes
theirs (by user(adopted)), a conversation that read it before is refused once with what it says now (as with
another session's write), and an item is queued in the shared lane for the next session of the topic: read the
new words, re-judge what rests on them. The routes are installed on the handbook's server (remote.build), as the
board's are."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import anyio
from starlette.requests import Request

from portal.api import ApiError, body, endpoint, unauthorized

from . import entry_api, work_api, workqueue
from .kernel import runtime
from .kernel.graph import Graph
from .kernel.packages.work import BASIS as DEP_EDGE
from .store import Handbook, HandbookError

PREFIX = "/handbook/api/v1"
CONTENT = 6000  # how much of a node's content one reading carries
LINKED = 60  # how many of a node's links, each way, are named one by one (the counts are of all)
HIDDEN_TAGS = "tag:structure:"  # the mark of the structure is on every entry: it joins nothing


def _row_types(g: Graph) -> set[str]:
    return {r[0] for r in g.db.execute("SELECT type FROM k_type_class WHERE class = 'row'")}


def overview(g: Graph) -> dict[str, Any]:
    """Every entry and what joins the entries; a row only one entry routes to is counted, not listed."""
    rows = _row_types(g)
    nodes: dict[str, dict[str, Any]] = {}
    links: dict[tuple[str, str, str], dict[str, Any]] = {}

    def node(i: str, type_: str, **more: Any) -> dict[str, Any]:
        return nodes.setdefault(i, {"id": i, "type": type_, "title": entry_api.title(g, i), **more})

    def link(s: str, t: str, kind: str, n: int = 1) -> None:
        old = links.setdefault((s, t, kind), {"s": s, "t": t, "kind": kind, "n": 0})
        old["n"] += n

    for (i,) in g.db.execute("SELECT id FROM k_nodes WHERE type = 'entry' ORDER BY created, id"):
        node(i, "entry", n=0)
    reached: dict[str, list[str]] = {}  # a row -> the entries that route to it
    for src, dst, type_, state in g.db.execute(
            "SELECT e.src, e.dst, n.type, n.state FROM k_edges e JOIN k_nodes n ON n.id = e.dst"
            " WHERE e.type = 'ref' AND e.src IN (SELECT id FROM k_nodes WHERE type = 'entry') ORDER BY e.clock"):
        if type_ in rows:
            nodes[src]["n"] += 1
            reached.setdefault(dst, []).append(src)
        elif type_ == "entry":
            link(src, dst, "route")
        elif type_ == "card":
            node(dst, "card")
            link(src, dst, "card")
        elif type_ == "tag" and not dst.startswith(HIDDEN_TAGS):
            node(dst, "tag")
            link(src, dst, "tag")
    for row, entries in reached.items():
        if len(entries) > 1:
            n = g.node(row)
            node(row, "row", kind=n["type"], state=n["state"], shared=True)
            for e in entries:
                link(e, row, "shared")
    # a tag an entry carries, or that rows it routes to carry (n: how many of them)
    for src, tag in g.db.execute("SELECT src, dst FROM k_edges WHERE type = 'tagged'"
                                 " AND src IN (SELECT id FROM k_nodes WHERE type = 'entry')"):
        if not tag.startswith(HIDDEN_TAGS):
            node(tag, "tag")
            link(src, tag, "tag")
    for entry, tag, n in g.db.execute(
            "SELECT r.src, t.dst, COUNT(*) FROM k_edges t JOIN k_edges r ON r.dst = t.src AND r.type = 'ref'"
            " WHERE t.type = 'tagged' AND r.src IN (SELECT id FROM k_nodes WHERE type = 'entry')"
            " GROUP BY r.src, t.dst"):
        if entry in nodes and not tag.startswith(HIDDEN_TAGS):
            node(tag, "tag")
            link(entry, tag, "tag", n)
    return {"nodes": list(nodes.values()), "links": list(links.values())}


def opened(g: Graph, entry: str) -> dict[str, Any]:
    """One entry opened: the rows it routes to, the basis links between them, their tags."""
    n = g.get_node(entry)
    if n is None or n["type"] != "entry":
        raise ApiError(404, "not_found", f"no entry {entry!r}")
    rows = _row_types(g)
    over = {(t, s) for t, s in g.db.execute("SELECT type, state FROM k_state_class WHERE class = 'finished'")}
    nodes: dict[str, dict[str, Any]] = {}
    for dst, attrs, type_, state in g.db.execute(
            "SELECT e.dst, e.attrs, n.type, n.state FROM k_edges e JOIN k_nodes n ON n.id = e.dst"
            " WHERE e.src = ? AND e.type = 'ref' ORDER BY e.clock", (entry,)):
        if type_ in rows:
            a = json.loads(attrs or "{}")
            nodes[dst] = {"id": dst, "type": "row", "kind": type_, "state": state, "done": (type_, state) in over, "label": a.get("label", ""),
                          "title": entry_api.title(g, dst, a.get("label", "")), "mark": bool(a.get("bookmark"))}
    links: list[dict[str, Any]] = []
    ids = list(nodes)
    for at in range(0, len(ids), 400):  # within SQLite's bound on the number of parameters
        part = ids[at:at + 400]
        marks = ", ".join("?" * len(part))
        for src, dst in g.db.execute(f"SELECT src, dst FROM k_edges WHERE type = ? AND src IN ({marks})", (DEP_EDGE, *part)):
            if dst in nodes:
                links.append({"s": src, "t": dst, "kind": "basis"})
        for src, tag in g.db.execute(f"SELECT src, dst FROM k_edges WHERE type = 'tagged' AND src IN ({marks})", part):
            if not tag.startswith(HIDDEN_TAGS):
                nodes.setdefault(tag, {"id": tag, "type": "tag", "title": entry_api.title(g, tag)})
                links.append({"s": src, "t": tag, "kind": "tag"})
    return {"id": entry, "nodes": list(nodes.values()), "links": links}


def node(g: Graph, node_id: str) -> dict[str, Any]:
    """One node: what it is, what it says and how it is known, and the links that leave and reach it — how many of each
    type, and the first of them by name, so a number leads to what it counts."""
    n = g.get_node(node_id)
    if n is None:
        raise ApiError(404, "not_found", f"no node {node_id!r}")
    count = lambda col: dict(g.db.execute(  # noqa: E731
        f"SELECT type, COUNT(*) FROM k_edges WHERE {col} = ? GROUP BY type ORDER BY type", (node_id,)))
    rows = _row_types(g)

    def named(col: str, other: str) -> list[dict[str, Any]]:
        got = g.db.execute(
            f"SELECT e.type, e.{other}, n.type, n.state FROM k_edges e JOIN k_nodes n ON n.id = e.{other} WHERE e.{col} = ?"
            f" AND e.{other} NOT LIKE '{HIDDEN_TAGS}%' ORDER BY e.type, e.clock LIMIT {LINKED}", (node_id,)).fetchall()
        return [{"link": link, "id": i, "type": type_, "state": state, "title": entry_api.title(g, i),
                 "reads": type_ == "entry" or type_ in rows} for link, i, type_, state in got]  # reads: the tree can be read from it

    text = n["content"] or ""
    return {"id": node_id, "type": n["type"], "state": n["state"], "author": n["author"], "title": entry_api.title(g, node_id),
            "name": (n["attrs"] or {}).get("xref", ""), "content": text[:CONTENT], "cut": len(text) > CONTENT,
            "evidence": (n["attrs"] or {}).get("evidence") or "",
            "out": count("src"), "in": count("dst"), "leaves": named("src", "dst"), "reaches": named("dst", "src")} | ({"question": (n["attrs"] or {}).get("question") or ""}
                                                      if n["type"] == "entry" else {})


TITLE = 300  # a topic's title: one line
FIELDS = {"entry": ("title", "question"), "row": ("text",)}


def edit(g: Graph, uid: str, node_id: str, field: str, value: str) -> dict[str, Any]:
    """The person changes a topic's title or question, or a statement's text, as they read it on the site."""
    n = g.get_node(node_id)
    if n is None:
        raise ApiError(404, "not_found", f"no node {node_id!r}")
    kind = "entry" if n["type"] == "entry" else "row" if n["type"] in _row_types(g) else ""
    if not kind or field not in FIELDS[kind]:
        allowed = ", ".join(FIELDS.get(kind, ())) or "nothing"
        raise ApiError(400, "invalid", f"a {n['type']} takes {allowed} here")
    with g.tx():
        if kind == "entry" and field == "title":
            text = " ".join((value or "").split())
            if not text or len(text) > TITLE:
                raise ApiError(400, "invalid", f"a title is one line of 1 to {TITLE} characters")
            g.update_node(node_id, actor="user", content=text)
        elif kind == "entry":
            g.update_node(node_id, actor="user", attrs={"question": work_api.atom(value, "question")})
        else:
            text = work_api.atom(value)
            origin = n.get("origin") or ""
            g.update_node(node_id, actor="user", content=text, attrs={"clock": g.clock(), "edited_by": uid},
                          origin=origin if origin.lower().startswith("user") else "user(adopted)")
        clock = g.tick()  # a conversation that read the node before is refused once, with the new words
        g.db.execute("INSERT OR REPLACE INTO k_writes VALUES (?, ?, ?, ?)", (work_api.STORE, node_id, clock, f"site:{uid}"))
        deps = work_api._dependents(g, node_id) if kind == "row" else []
        topics = [node_id] if kind == "entry" else work_api._topics_of(g, node_id)
        name = (n["attrs"] or {}).get("xref") or (n["attrs"] or {}).get("name") or node_id
        if topics:
            then = f" — re-judge what rests on it: {', '.join(deps[:8])}" if deps else ""
            workqueue.put(g, lane="user", kind="task", topic=topics[0], priority=2.0, why="the person edited it on the site",
                          text=f"the person changed the {field} of {name} on the site: read it as it now stands{then}")
        g.log("user", f"edit {field} on the site", node_id)
    return node(g, node_id) | {"rests_on_it": deps}


def install(m: Any, *, stores: Callable[[str], Handbook], who: Callable[[Request], str | None], public_url: str,
            lock: Any) -> None:
    """Register the graph's routes on the MCP server `m` (remote.build)."""
    from urllib.parse import urlparse

    origin = "{0.scheme}://{0.netloc}".format(urlparse(public_url))
    api = endpoint(origin=origin, user_errors=(HandbookError,))

    def route(path: str) -> Callable[..., Any]:
        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            m.custom_route(PREFIX + path, methods=["GET"])(api(fn))
            return fn
        return deco

    async def read(request: Request, fn: Callable[[Graph], Any]) -> Any:
        uid = who(request)
        if uid is None:
            raise unauthorized()

        def run() -> Any:
            with lock:  # the store is one connection: a reading takes its turn among the tool calls
                return fn(runtime.attach(stores(uid)).g)
        return await anyio.to_thread.run_sync(run)

    @route("/graph")
    async def graph(request: Request) -> Any:
        return await read(request, overview)

    @route("/graph/entry")
    async def graph_entry(request: Request) -> Any:
        return await read(request, lambda g: opened(g, request.query_params.get("id", "")))

    @route("/node")
    async def one_node(request: Request) -> Any:
        return await read(request, lambda g: node(g, request.query_params.get("id", "")))

    @m.custom_route(PREFIX + "/node/edit", methods=["POST"])
    @api
    async def edit_node(request: Request) -> Any:
        uid = who(request)
        if uid is None:
            raise unauthorized()
        got = await body(request)

        def run() -> Any:
            with lock:
                return edit(runtime.attach(stores(uid)).g, uid, str(got.get("id", "")), str(got.get("field", "")),
                            str(got.get("value", "")))
        return await anyio.to_thread.run_sync(run)

    @route("/tree")
    async def as_tree(request: Request) -> Any:
        q = request.query_params

        def number(key: str, default: int, top: int) -> int:
            raw = q.get(key, "")
            return max(1, min(top, int(raw))) if raw.isdigit() else default
        return await read(request, lambda g: entry_api.tree_rows(
            g, q.get("id", ""), q.get("dir", "down"), number("depth", 12, 12), number("k", 3000, 3000),
            q.get("live", "") in ("1", "true"), q.get("entry", "")))
