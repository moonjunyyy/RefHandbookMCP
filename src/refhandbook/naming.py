"""How a call names a node, a topic or a card, read the same way by every command; and what it may have meant by a
name that is not there.

A node is named by its id (or the beginning of one no other id shares), by `<topic>/<short name>`, or by its short name
where the call has a topic. A topic is named by its id or its name. A name that finds nothing is refused with the names
nearest to it, so the next call is right without a search between."""

from __future__ import annotations

import re
from collections.abc import Iterable
from difflib import get_close_matches
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # the store refuses with these names too, and the graph is built on the store
    from .kernel.graph import Graph

BEGINS = re.compile(r"n:[0-9a-f]{8,31}")  # the beginning of a statement's or a topic's id: eight digits or more
SHORT = re.compile(r"[A-Z]{1,2}\d{1,5}")  # a short name (U13, E4)
NEAR = 4                                  # how many names a refusal offers


def near(name: str, names: Iterable[str], n: int = NEAR) -> list[str]:
    """The names most like `name`: those that hold it or that it holds, then those spelled alike."""
    names, low = list(dict.fromkeys(names)), name.strip().casefold()
    if not low:
        return []
    fold = {x.casefold(): x for x in names}
    holds = sorted((x for x in fold if low in x or (len(x) > 2 and x in low)), key=lambda x: (abs(len(x) - len(low)), x))
    return [fold[x] for x in dict.fromkeys([*holds, *get_close_matches(low, fold, n=n, cutoff=0.6)])][:n]


def offer(names: list[str]) -> str:
    """The end of a refusal: what is there under a name like the one asked for; '' when nothing is."""
    return f" Near it: {', '.join(names)}." if names else ""


# ── topics ───────────────────────────────────────────────────────────────

def topic(g: Graph, ref: str) -> str:
    """A topic's id from its id, the beginning of it, or its name; '' when there is none."""
    ref = (ref or "").strip()
    n = g.get_node(_whole(g, ref)) if ref else None
    if n is not None and n["type"] == "entry":
        return n["id"]
    rows = g.db.execute("SELECT id FROM k_nodes WHERE type = 'entry' AND json_extract(attrs, '$.name') = ?", (ref,)).fetchall()
    return rows[0][0] if len(rows) == 1 else ""


def topics_near(g: Graph, ref: str) -> list[str]:
    return near(ref, (r[0] for r in g.db.execute(
        "SELECT json_extract(attrs, '$.name') FROM k_nodes WHERE type = 'entry' AND json_extract(attrs, '$.name') IS NOT NULL")))


# ── nodes ────────────────────────────────────────────────────────────────

def _whole(g: Graph, ref: str) -> str:
    """An id from its beginning, when one node alone begins so; else the word as it was given."""
    if BEGINS.fullmatch(ref):
        rows = g.db.execute("SELECT id FROM k_nodes WHERE id > ? AND id < ? LIMIT 2", (ref, ref + "g")).fetchall()
        if len(rows) == 1:
            return rows[0][0]
    return ref


def labelled(g: Graph, E: str, label: str) -> str | None:
    """The node a topic routes to under this name: the route's label, else the node's own short name when
    exactly one routed node has it (a route may carry another label than the name the node was added by)."""
    r = g.db.execute("SELECT dst FROM k_edges WHERE src = ? AND type = 'ref' AND json_extract(attrs, '$.label') = ?",
                     (E, label)).fetchone()
    if r:
        return r[0]
    own = g.db.execute("SELECT e.dst FROM k_edges e JOIN k_nodes n ON n.id = e.dst WHERE e.src = ? AND e.type = 'ref'"
                       " AND json_extract(n.attrs, '$.rid') = ?", (E, label)).fetchall()
    return own[0][0] if len(own) == 1 else None


def find(g: Graph, ref: str, within: str = "") -> str | None:
    """A node by its id, the beginning of it, a topic's name, `<topic>/<short name>`, or its short name in `within`."""
    ref = _whole(g, (ref or "").strip())
    if not ref:
        return None
    if g.get_node(ref) is not None:
        return ref
    if E := topic(g, ref):
        return E
    if "/" in ref:
        t, label = ref.rsplit("/", 1)
        return labelled(g, E, label) if (E := topic(g, t)) else None
    return labelled(g, within, ref) if within else None


def lacking(g: Graph, ref: str) -> str:
    """Why a name found no node, in words, with what it may have meant."""
    ref = (ref or "").strip()
    said = f"no node {ref!r}"
    t, _, label = ref.rpartition("/")
    if t and not topic(g, t):
        return f"{said}: no topic {t!r}.{offer(topics_near(g, t))}"
    if SHORT.fullmatch(label) and not t:  # a short name alone says no topic
        rows = g.db.execute(
            "SELECT DISTINCT COALESCE(json_extract(t.attrs, '$.name'), t.id) FROM k_edges e JOIN k_nodes t ON t.id = e.src AND t.type = 'entry'"
            " JOIN k_nodes n ON n.id = e.dst WHERE e.type = 'ref' AND ? IN (json_extract(e.attrs, '$.label'), json_extract(n.attrs, '$.rid'))"
            " ORDER BY t.updated DESC LIMIT ?", (label, NEAR + 1)).fetchall()
        there = [f"{r[0]}/{label}" for r in rows[:NEAR]] + (["…"] if len(rows) > NEAR else [])
        return f"{said}: a short name is a topic's own. {'Which of ' + ', '.join(there) + '?' if there else 'No topic has it.'}"
    return f"{said}.{offer(topics_near(g, ref)) if not t and not ref.startswith('n:') else ''}"
