"""The cards' image in the kernel graph.

The handbook's cards are stored in the card store (store.py); `handbook_to_graph` draws them as nodes
(a card, one step node per item chained by `next`, a GO TO as `continues_to`, each relation as an edge of
its own type), and `handbook_from_graph` rebuilds the export from the graph: a round trip returns the
export unchanged (tests/test_kernel_migration.py). The image is redrawn when a card changes
(runtime.Store.sync_handbook); the links someone made to a card (an entry's ref, a tag) are kept across
the redraw.
"""

from __future__ import annotations

from typing import Any

from .graph import MISSING, Graph, decode_type, encode_type
from .packages import VOCABULARIES
from .packages import handbook as hb_pkg
from .packages import work as work_pkg

ACTOR = "kernel"


def install(g: Graph) -> None:
    """Every package, in the order the server installs them (the topic rules apply to `entry`)."""
    for pkg in VOCABULARIES:
        pkg.install(g)
    work_pkg.install(g)


# The packages whose nodes and edges the image holds; an edge of any other package (an entry's ref, a
# tag) is someone's own writing that happens to touch the image, and is kept across the redraw.
PROJECTED_PKGS = ("handbook", "kernel", "")
HANDBOOK_IMAGE = ("SELECT id FROM k_nodes WHERE type IN ('card', 'step') OR (type = 'missing' AND id LIKE 'card:%')", ())


def foreign_edges(g: Graph, image: tuple[str, tuple]) -> list[tuple]:
    """The edges no projection makes that touch an image about to be rebuilt. Their ends keep their ids
    across the rebuild (a row's node is its nid, a card's node its id), so `restore_edges` puts them back."""
    nodes, args = image
    marks = ",".join("?" * len(PROJECTED_PKGS))
    return [tuple(r) for r in g.db.execute(
        f"SELECT e.src, e.type, e.dst, e.attrs, e.origin, e.clock FROM k_edges e JOIN k_types t ON t.name = e.type"
        f" WHERE t.pkg NOT IN ({marks}) AND (e.src IN ({nodes}) OR e.dst IN ({nodes}))",
        (*PROJECTED_PKGS, *args, *args))]


def restore_edges(g: Graph, kept: list[tuple]) -> int:
    """Put back what `foreign_edges` kept, with its writer and its clock, where both ends exist again (an
    edge to a row that is gone goes with it)."""
    n = 0
    for src, type_, dst, attrs, origin, clock in kept:
        if g.db.execute("SELECT COUNT(*) FROM k_nodes WHERE id IN (?, ?)", (src, dst)).fetchone()[0] == len({src, dst}):
            n += g.db.execute("INSERT INTO k_edges (src, type, dst, attrs, origin, clock) VALUES (?, ?, ?, ?, ?, ?)"
                              " ON CONFLICT(src, type, dst) DO NOTHING", (src, type_, dst, attrs, origin, clock)).rowcount
    return n


# ── cards ────────────────────────────────────────────────────────────────

ENTRY_KEYS = ("kind", "title", "condition", "objective", "body", "revision", "updated_at", "triggers", "tags")
ITEM_KEYS = ("phase", "kind", "text", "response", "when", "ends")


def _card(i: str) -> str:
    return f"card:{i}"


def handbook_to_graph(g: Graph, data: dict[str, Any]) -> int:
    """Load a handbook export (Handbook.export()). Returns the number of cards."""
    with g.tx():
        g.tick()
        for rt in data.get("relation_types", []):
            # the relation vocabulary lives in its own namespace (rel_…): a relation named like a
            # structural edge (next, member, contains) can never collide with it
            name = encode_type("rel", rt["name"])
            inverse = encode_type("rel", rt["inverse"]) if rt["inverse"] else name
            old = g.get_type(name)
            if old is None or (old["inverse"], old["description"]) != (inverse, rt.get("description", "")):
                g.define_type(name, "edge", actor=ACTOR, pkg=hb_pkg.PKG, inverse=inverse,
                              description=rt.get("description", ""))
        entries = data.get("entries", [])
        for e in entries:
            g.put_node(_card(e["id"]), "card", actor=ACTOR, content=e["title"], attrs={k: e[k] for k in ENTRY_KEYS})
        for e in entries:
            prev = None
            for pos, it in enumerate(e["items"]):
                sid = f"{_card(e['id'])}#{pos}"
                g.put_node(sid, "step", actor=ACTOR, content=it["text"],
                           attrs={"pos": pos, **{k: it[k] for k in ITEM_KEYS}})
                g.link(_card(e["id"]), "has_step", sid, actor=ACTOR, attrs={"pos": pos})
                if prev:
                    g.link(prev, "next", sid, actor=ACTOR)
                if it.get("goto"):
                    target = _card(it["goto"])
                    if g.get_node(target) is None:
                        g.ensure_missing(target, actor=ACTOR, attrs={"rid": it["goto"]})
                    g.link(sid, "continues_to", target, actor=ACTOR)
                prev = sid
        for r in data.get("relations", []):
            g.link(_card(r["src"]), encode_type("rel", r["type"]), _card(r["dst"]), actor=ACTOR,
                   attrs={"note": r["note"]})
    return len(entries)


def drop_handbook(g: Graph) -> None:
    """Remove the cards' image (cards, steps, and placeholders for cards a GO TO named)."""
    with g.tx():
        g.db.execute("DELETE FROM k_nodes WHERE type IN ('card', 'step') OR (type = ? AND id LIKE 'card:%')",
                     (MISSING,))


def handbook_from_graph(g: Graph) -> dict[str, Any]:
    types = [{"name": decode_type("rel", r["name"]),
              "inverse": decode_type("rel", r["inverse"]) if r["inverse"] else r["inverse"],
              "description": r["description"]}
             for r in g.db.execute("SELECT name, inverse, description FROM k_types WHERE kind = 'edge' AND pkg = ?"
                                   " AND (name LIKE 'rel\\_%' ESCAPE '\\' OR name LIKE 'relx\\_%' ESCAPE '\\')"
                                   " ORDER BY name", (hb_pkg.PKG,))]
    entries = []
    for r in g.db.execute("SELECT id FROM k_nodes WHERE type = 'card' ORDER BY id"):
        n = g.node(r[0])
        e = {"id": n["id"][len("card:"):], **{k: n["attrs"][k] for k in ENTRY_KEYS}, "items": []}
        for s in g.db.execute("SELECT dst FROM k_edges WHERE src = ? AND type = 'has_step'", (n["id"],)):
            st = g.node(s[0])
            goto = g.edges(src=st["id"], type_="continues_to")
            item = {k: st["attrs"][k] for k in ITEM_KEYS}
            item["goto"] = goto[0]["dst"][len("card:"):] if goto else None
            e["items"].append((st["attrs"]["pos"], item))
        e["items"] = [it for _, it in sorted(e["items"], key=lambda p: p[0])]
        entries.append(e)
    names = {encode_type("rel", t["name"]) for t in types}
    relations = [{"src": e["src"][len("card:"):], "type": decode_type("rel", e["type"]), "dst": e["dst"][len("card:"):],
                  "note": e["attrs"].get("note", "")}
                 for e in g.edges() if e["type"] in names]
    return {"relation_types": types, "entries": entries, "relations": relations}


__all__ = ["MISSING", "drop_handbook", "foreign_edges", "handbook_from_graph", "handbook_to_graph", "install",
           "restore_edges"]
