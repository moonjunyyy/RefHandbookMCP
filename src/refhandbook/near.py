"""Near statements: what a written statement is held against.

A contradiction is found when two statements stand side by side, and nothing put them there: a model wrote its
line, the line it repeats or denies stayed in the store, and the links between statements (what the user asked
for, to settle just that) were made by no one. So the server finds the near ones itself. Every statement that is
added or reworded comes back with the statements nearest to it, and one item of the queue that is done only when
each of them is named with one word:

  same         it says what that one says: one of the two is kept, the other is routed to it (ref) or withdrawn
  contradicts  the two cannot both stand: one is withdrawn, or one is narrowed
  narrows      it holds in a part of where that one holds; both stand
  replaces     it stands in place of that one
  apart        neither: they share words only

The word is the link's type, so the graph holds the judgment and the same pair is not asked about again until one
of the two is reworded. Two statements linked as contradicting (or the same) and both in use are an error of
their topics (kernel/packages/work.py, w_c_contradicts, w_c_same, w_c_revived), and an error is queued at every
end until it is settled.

What is near is found in two ways, by the letters the texts share (three at a time, so Korean endings and
formulas need no parser; SQLite's trigram index, ranked by bm25):

  the whole text   against every statement of the store, whatever its topic and also those withdrawn (a statement
                   refuted before and written again is one of the things to catch).
  the denials      a clause that says 'not', 'no', '없다', '아니다' is held by itself, inside the topic: against the
                   statements that speak of what it denies, and a new statement against the denials that were there.
                   A denial is a few words in a long line, so by the whole text it is never near.

What it cannot see is a contradiction that shares no words. The judgment is the model's: the server only refuses
to let a pair go by unsaid."""

from __future__ import annotations

import re
from typing import Any

from .kernel.graph import Graph
from .kernel.packages import work

KIND = "near"            # the queue item: hold this node against those
WORDS = ("same", "contradicts", "narrows", "replaces", "apart")
JUDGED = ("same", "contradicts", "narrows", "apart")  # what a new wording takes back (it was said of the old one)
TYPES = tuple(t for t in work.TYPES if t not in ("plan", "parked"))
SHOWN = 5                # near by the whole text, at most
DENIED = 3               # near by a denial, at most, each way
FLOOR = 0.12             # a near one's score, of what the text scores against itself (45 replaced pairs: median .25)
SHARE = 0.3              # or the letters they share, of all in either: in a small store bm25 counts a common word as nothing
POOL = 40                # how many the index is asked for before those already linked are left out
CLAUSE = 80              # a denial longer than this is a statement of its own: the whole text finds it
CUT = 160                # how much of a near one is shown
_NOT_USED = ("history", "dropped")

_SPLIT = re.compile(r"(?<=[.;:。!?])\s+|\s[—–]\s|\n+|,\s+|\s·\s")
_DENIES = re.compile(r"없[다는고이을]|아니[다고라며]|아닌|않[는다고은]|못 ?[한하]|\b(?:not|no|never|without|cannot)\b|n't\b", re.I)  # i18n: data
_DENIAL = re.compile(r"없|아니|아닌|않|못|^(?:not|no|never|without|cannot)$|n't$", re.I)  # i18n: data
_WORD = re.compile(r"[0-9a-z\u0370-\u03ff\u3131-\u318e\uac00-\ud7a3]{2,}")
_PARTICLES = ("에서는", "으로는", "에서", "으로", "까지", "부터", "의", "을", "를", "은", "는", "이", "가", "과", "와", "로", "에", "도", "만")  # i18n: data
_STOP = {"the", "and", "of", "for", "with", "from", "into", "on", "in", "to", "is", "are", "it", "that", "this", "as", "at",
         "by", "or", "be", "does", "do", "그리고", "또는"}  # i18n: data

_TABLES = """
CREATE TABLE IF NOT EXISTS k_near (id INTEGER PRIMARY KEY, node TEXT NOT NULL, denies INTEGER NOT NULL, text TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS k_near_node ON k_near (node);
CREATE TABLE IF NOT EXISTS k_near_seen (node TEXT PRIMARY KEY, version INTEGER NOT NULL);
CREATE VIRTUAL TABLE IF NOT EXISTS k_near_index USING fts5(text, content='k_near', content_rowid='id', tokenize='trigram');
"""


# ── the index ────────────────────────────────────────────────────────────

def denials(text: str) -> list[str]:
    """The clauses of a text that say something is not so, short enough to be held by themselves."""
    parts = [p.strip(" ()") for p in _SPLIT.split(text or "")]
    return [p for p in dict.fromkeys(parts) if 4 <= len(p) <= CLAUSE and _DENIES.search(p) and _stems(p)]


def _stems(text: str) -> list[str]:
    """The words of a clause that name what it is about: no particles, no 'not'."""
    out: list[str] = []
    for w in _WORD.findall(text.lower()):
        if _DENIAL.search(w):
            continue
        for p in _PARTICLES:
            if len(w) > len(p) + 1 and w.endswith(p):
                w = w[: -len(p)]
                break
        if w not in _STOP and w not in out:
            out.append(w)
    return out


def _speaks_of(clause: str, text: str) -> bool:
    """Whether the text holds every word of what the clause is about."""
    low = text.lower()
    return all(w in low for w in _stems(clause))


def sync(g: Graph) -> None:
    """Bring the index to the nodes as they are. It is filled from the nodes and never written by the commands, so no
    write can forget it; a store that has none yet gets it here, once."""
    if g.db.execute("SELECT 1 FROM sqlite_master WHERE name = 'k_near_seen'").fetchone() is None:
        for sql in _TABLES.strip().split(";\n"):
            g.db.execute(sql.rstrip(";"))
    marks = ",".join("?" * len(TYPES))
    gone = [r[0] for r in g.db.execute("SELECT s.node FROM k_near_seen s LEFT JOIN k_nodes n ON n.id = s.node WHERE n.id IS NULL")]
    changed = g.db.execute(f"SELECT n.id, n.version, n.content FROM k_nodes n LEFT JOIN k_near_seen s ON s.node = n.id"
                           f" WHERE n.type IN ({marks}) AND (s.version IS NULL OR s.version != n.version)", TYPES).fetchall()
    for node in [*gone, *(r[0] for r in changed)]:
        for i, t in g.db.execute("SELECT id, text FROM k_near WHERE node = ?", (node,)).fetchall():
            g.db.execute("INSERT INTO k_near_index (k_near_index, rowid, text) VALUES ('delete', ?, ?)", (i, t))
        g.db.execute("DELETE FROM k_near WHERE node = ?", (node,))
        g.db.execute("DELETE FROM k_near_seen WHERE node = ?", (node,))
    for node, version, content in changed:
        text = content or ""
        for denies, t in [(0, text), *((1, d) for d in denials(text))]:
            cur = g.db.execute("INSERT INTO k_near (node, denies, text) VALUES (?, ?, ?)", (node, denies, t))
            g.db.execute("INSERT INTO k_near_index (rowid, text) VALUES (?, ?)", (cur.lastrowid, t))
        g.db.execute("INSERT INTO k_near_seen (node, version) VALUES (?, ?)", (node, version))


def _grams(text: str) -> dict[str, None]:
    t = re.sub(r"\s+", " ", text.lower())
    return dict.fromkeys(t[i:i + 3] for i in range(len(t) - 2))


def _share(a: str, b: str) -> float:
    x, y = _grams(a).keys(), _grams(b).keys()
    return len(x & y) / (len(x | y) or 1)


def _search(g: Graph, text: str, denies: int, limit: int) -> list[tuple[str, float, str]]:
    """The nearest texts of the index: (node, score, text), the nearest first."""
    ask = " OR ".join('"' + x.replace('"', '""') + '"' for x in list(_grams(text))[:400] if x.strip() and "\0" not in x)
    if not ask:
        return []
    return [(n, -s, x) for n, s, x in g.db.execute(
        "SELECT k.node, bm25(k_near_index) AS score, k.text FROM k_near_index JOIN k_near k ON k.id = k_near_index.rowid"
        " WHERE k_near_index MATCH ? AND k.denies = ? ORDER BY score LIMIT ?", (ask, denies, limit))]


# ── what is near a node ──────────────────────────────────────────────────

def _topics(g: Graph, node: str) -> set[str]:
    return {r[0] for r in g.db.execute("SELECT e.src FROM k_edges e JOIN k_nodes t ON t.id = e.src AND t.type = 'entry'"
                                       " WHERE e.dst = ? AND e.type = 'ref'", (node,))}


def _linked(g: Graph, node: str) -> set[str]:
    """What it is already tied to: judged before, resting on it, or in its place."""
    marks = ",".join("?" * (len(WORDS) + 1))
    types = (*WORDS, work.BASIS)
    return {r[0] for r in g.db.execute(
        f"SELECT dst FROM k_edges WHERE src = ? AND type IN ({marks}) UNION SELECT src FROM k_edges WHERE dst = ? AND type IN ({marks})",
        (node, *types, node, *types))}


def near(g: Graph, node: str) -> list[tuple[str, str]]:
    """The statements to hold this one against: (node, the denial that names it, or '')."""
    n = g.node(node)
    if n["type"] not in TYPES or not (n["content"] or "").strip():
        return []
    sync(g)
    text = n["content"]
    leave = _linked(g, node) | {node}
    out: dict[str, str] = {}

    def usable(i: str) -> dict[str, Any] | None:
        m = None if i in leave or i in out else g.get_node(i)
        return m if m is not None and m["state"] not in _NOT_USED else None

    mine = _topics(g, node)
    # the denials first: few, and what a pair is most often missed by; the user's own words before the model's
    for clause in denials(text):
        found = [(i, s) for i, s, t in _search(g, clause, 0, 4 * POOL)
                 if _speaks_of(clause, t) and (m := usable(i)) is not None
                 and "finished" not in _classes(g, m) and mine & _topics(g, i)]
        found.sort(key=lambda x: (not (g.node(x[0])["origin"] or "").startswith("user"), -x[1]))
        for i, _ in found[: max(0, DENIED - len(out))]:
            out[i] = f"this denies: {clause}"
    here = 0
    for i, _, clause in _search(g, text, 1, 10 * POOL):
        if here < DENIED and _speaks_of(clause, text) and (m := usable(i)) is not None \
                and "finished" not in _classes(g, m) and mine & _topics(g, i):
            out[i] = f"it denies: {clause}"
            here += 1
    whole = _search(g, text, 0, POOL)
    self_ = next((s for i, s, _ in whole if i == node), 0.0)
    took = 0
    for i, s, t in whole:
        if took < SHOWN and (s >= FLOOR * self_ or _share(text, t) >= SHARE) and usable(i) is not None:
            out[i] = ""
            took += 1
    return list(out.items())


def _classes(g: Graph, n: dict[str, Any]) -> set[str]:
    return {r[0] for r in g.db.execute("SELECT class FROM k_state_class WHERE type = ? AND state = ?", (n["type"], n["state"]))}


# ── the item, and its judgment ───────────────────────────────────────────

def name(g: Graph, node: str, topics: set[str]) -> str:
    """What a node is called from these topics: its short name in one of them, else <topic>/<short name>."""
    n = g.get_node(node)
    if n is None:
        return node
    rid = n["attrs"].get("rid") or ""
    if not rid:
        return node
    theirs = _topics(g, node)
    return rid if theirs & topics else (n["attrs"].get("xref") or node)


def taken_back(g: Graph, node: str) -> list[str]:
    """A new wording: what was judged of the old one is taken back, and is judged again. The other ends."""
    out = []
    for e in [*g.edges(src=node), *g.edges(dst=node)]:
        if e["type"] in JUDGED:
            g.unlink(e["src"], e["type"], e["dst"], actor="kernel")
            out.append(e["dst"] if e["src"] == node else e["src"])
    return list(dict.fromkeys(out))


def lines(g: Graph, node: str, others: list[tuple[str, str]]) -> list[str]:
    mine = _topics(g, node)
    out = []
    for i, why in others:
        if (m := g.get_node(i)) is None:
            continue
        text = " ".join((m["content"] or "").split())
        out.append(f"  {name(g, i, mine)} [{m['state']}] {(m['origin'] or '').split('(')[0]}: {text[:CUT]}{'…' if len(text) > CUT else ''}"
                   + (f"\n      ({why})" if why else ""))
    return out


def told(item: int, g: Graph, node: str, others: list[tuple[str, str]]) -> str:
    """What the write's answer says: the near ones, and how the item is closed."""
    mine = _topics(g, node)
    return (f"\nNEAR ({len(others)}): hold {name(g, node, mine)} against each\n" + "\n".join(lines(g, node, others))
            + f"\n  then {close(item, g, node, others)}")


def close(item: int, g: Graph, node: str, others: list[tuple[str, str]]) -> str:
    names = [name(g, i, _topics(g, node)) for i, _ in others]
    return (f"ack({item}, response=\"" + ", ".join(f"{x} <word>" for x in names) + f"\") — a word for each: {' · '.join(WORDS)}")


def pack(others: list[tuple[str, str]]) -> str:
    return "\n".join(f"{i} {why}".rstrip() for i, why in others)


def unpack(text: str) -> list[tuple[str, str]]:
    return [(p[0], p[1] if len(p) > 1 else "") for line in (text or "").splitlines() if (p := line.split(" ", 1)) and p[0].startswith("n:")]


def judge(g: Graph, node: str, others: list[tuple[str, str]], response: str, actor: str) -> tuple[list[str], list[tuple[str, str]]]:
    """Read '<name> <word>' for each near one and make the links: (what was linked, the ones not judged)."""
    mine = _topics(g, node)
    made, left = [], []
    for i, why in others:
        if g.get_node(i) is None or g.get_node(node) is None:
            continue  # gone since: nothing to hold
        names = {i, name(g, i, mine), g.node(i)["attrs"].get("xref") or i}
        found = None
        for x in sorted(names, key=len, reverse=True):
            if m := re.search(rf"(?<![\w/-]){re.escape(x)}(?![\w/-])[\s:=→>-]*({'|'.join(WORDS)})\b", response or "", re.I):
                found = m.group(1).lower()
                break
        if found is None:
            left.append((i, why))
            continue
        g.link(node, found, i, actor=actor)
        made.append(f"{name(g, node, mine)} {found} {name(g, i, mine)}")
    return made, left
