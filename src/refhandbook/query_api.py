"""The compact read: one SELECT over the graph.

The reading tools open one node or list one node's links (entry_api). A question about many nodes at once
(which statements of a topic are unfinished, what two topics share, the state of every statement by name)
took one call per node. `query` answers it in one call, and its language is not a new one: SQLite's
SELECT, over six tables that lay the store out for reading.

Nothing is stored for those tables: each is a WITH clause put in front of the query. The query changes
nothing and reads nothing else. An authorizer allows SELECT, reads of the store's tables named in READABLE
and the functions in FUNCTIONS, and denies everything else: the other tables of the store (sessions, keys,
tokens), PRAGMA, ATTACH, and every write. A store in a file is read through a second
connection opened read-only.

No MCP import here, so the server and its CLI run the same code (as entry_api)."""

from __future__ import annotations

import re
import sqlite3
import time
from typing import Annotated
from urllib.parse import quote

from pydantic import Field

from . import gates, graphs
from .store import HandbookError

SECONDS = 5.0  # a query that runs longer is stopped
CHARS = 60_000  # and a result longer than this is cut at a row
_HEAD = "substr({0}, 1, min(80, CASE instr({0}, char(10)) WHEN 0 THEN 80 ELSE instr({0}, char(10)) - 1 END))"
_IN_TOPIC = ("FROM main.k_nodes n JOIN main.k_edges e ON e.dst = n.id AND e.type = 'ref' "
             "JOIN main.k_nodes t ON t.id = e.src AND t.type = 'entry'")
_TOPIC = "coalesce(json_extract(t.attrs, '$.name'), t.id)"

# name -> (columns, what it holds, the SELECT it stands for). `main.` keeps a table of ours from shadowing a
# stored one of the same name.
TABLES: dict[str, tuple[str, str, str]] = {
    "nodes": ("nid, type, state, name, head, content, author, origin, updated",
              "every node: a statement, a card (card:<id>), a topic (type entry), a tag (tag:<name>) …; head is "
              "the first line of content, name a statement's <topic>/<short name> (empty for a tag, a card and a topic)",
              "SELECT id, type, state, coalesce(json_extract(attrs, '$.xref'), ''), " + _HEAD.format("content")
              + ", content, author, origin, updated FROM main.k_nodes"),
    "links": ("src, type, dst, label, bookmark, clock",
              "every link: ref (a topic routes to a node, by label), tagged, basis (a statement rests on another), "
              "on, replaces, a card relation …; clock orders them by when they were made",
              "SELECT src, type, dst, coalesce(json_extract(attrs, '$.label'), ''), "
              "coalesce(json_extract(attrs, '$.bookmark'), 0), clock FROM main.k_edges"),
    "rows": ("topic, id, type, state, finished, by, head, content, evidence, nid, updated",
             "the statements of the topics, one line per topic that routes to it: topic is the topic's name (else "
             "its id), id the short name there; finished is 1 for done, dropped, superseded, refuted and history",
             "SELECT " + _TOPIC + ", coalesce(json_extract(e.attrs, '$.label'), ''), n.type, n.state, "
             "EXISTS (SELECT 1 FROM main.k_state_class c WHERE c.type = n.type AND c.state = n.state "
             "AND c.class = 'finished'), n.origin, " + _HEAD.format("n.content") + ", n.content, "
             "json_extract(n.attrs, '$.evidence'), n.id, n.updated "
             + _IN_TOPIC + " WHERE n.type IN (SELECT type FROM main.k_type_class WHERE class = 'row')"),
    "verdicts": ("topic, claim, config, verdict, nid",
                 "the verdict of a claim (its short name) under a configuration",
                 "SELECT " + _TOPIC + ", json_extract(n.attrs, '$.claim'), json_extract(n.attrs, '$.config'), n.state, n.id "
                 + _IN_TOPIC + " WHERE n.type = 'verdict'"),
    "cards": ("id, kind, title, rev, condition, objective, body, updated, nid",
              "the handbook cards; nid is the card's node (card:<id>)",
              "SELECT id, kind, title, revision, condition, objective, body, updated_at, 'card:' || id FROM main.entries"),
    "items": ("id, lane, kind, state, ref, topic, text, why, response, parent, created, closed",
              "the queue's items, open and closed: what was put (text), why, what it came to (response); a question put "
              "to the user (lane wait) holds their answer given on the site as its response ('the user: …'), and the item "
              "that carried that answer in holds it in its text. Which session holds an item is not shown",
              "SELECT id, lane, kind, state, ref, topic, text, why, response, parent, datetime(created, 'unixepoch'), "
              "datetime(closed, 'unixepoch') FROM main.k_queue"),
    "item_links": ("item, target, how",
                   "what an item is about: how 'on' (the nodes, cards, topics it was put for), 'answers' (target item:<id>, "
                   "the question a site answer answers), 'wrote' (a node written as the user's from the message it carried). "
                   "The source of a node: SELECT i.* FROM item_links l JOIN items i ON i.id = l.item WHERE l.target = '<nid>'",
                   "SELECT item, target, how FROM main.k_queue_about"),
    "uses": ("card, times, first, last",
             "how often each card was opened by a conversation that named its session (open_entry, or a pop that showed "
             "it), and when; a card never opened has times 0",
             "SELECT c.id, count(u.at), datetime(min(u.at), 'unixepoch'), datetime(max(u.at), 'unixepoch') FROM main.entries c "
             "LEFT JOIN main.k_session_events u ON u.kind = 'card' AND u.target = c.id GROUP BY c.id"),
}
PRELUDE = ", ".join(f"{name}({cols}) AS ({select})" for name, (cols, _what, select) in TABLES.items())
READABLE = {"k_nodes", "k_edges", "k_types", "k_type_class", "k_state_class", "entries"}
COLUMNS = {"k_session_events": {"kind", "target", "at"},  # of a table that also holds what is not shown (a session's token)
           "k_queue": {"id", "lane", "kind", "state", "ref", "topic", "text", "why", "response", "parent", "created", "closed"},
           "k_queue_about": {"item", "target", "how"}}
FUNCTIONS = frozenset("""-> ->> abs avg char coalesce concat concat_ws count date datetime dense_rank first_value
    format glob group_concat hex ifnull iif instr json_array_length json_extract json_type julianday lag last_value
    lead length like lower ltrim max min nullif printf quote rank replace round row_number rtrim sign strftime
    string_agg substr substring sum time total trim typeof unicode unixepoch upper""".split())
_LEAD = re.compile(r"\s*(with\s+recursive|with|select)\b", re.I)
HINT = ("query takes one SELECT (WITH … SELECT too) over " + ", ".join(TABLES)
        + "; it changes nothing and reads nothing else. query('tables') lists their columns.")


def _authorizer(db: sqlite3.Connection):  # noqa: ANN202
    """SELECT, the readable tables and the listed functions; nothing else. A table read with no column named
    (count(*)) is reported by its bare name, a table of the query's own (a WITH clause) included: such a
    name is allowed unless the store has a table called that. A table whose columns are listed in COLUMNS is
    reported by its bare name too when it is counted or its rowid is read (items.id is k_queue's INTEGER PRIMARY
    KEY): that shows no column it keeps back, so it is allowed. What it denies is kept on `allow.denied`, so a
    refusal can say what it was (SQLite's own word for a PRAGMA, an ATTACH or a write is only 'not authorized')."""
    stored = {r[0] for r in db.execute("SELECT name FROM sqlite_master UNION SELECT name FROM sqlite_temp_master")}
    stored |= {"sqlite_master", "sqlite_schema", "sqlite_temp_master", "sqlite_temp_schema"}

    def allow(action: int, a: str | None, b: str | None, _db: str | None, _inner: str | None) -> int:
        if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE):
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ and (a in READABLE or b in COLUMNS.get(a or "", ()) or (b == "" and (a not in stored or a in COLUMNS))):
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_FUNCTION and (b or "").lower() in FUNCTIONS:
            return sqlite3.SQLITE_OK
        allow.denied = _DENIED.get(action, "a statement other than SELECT") + (f" {a}" if action == sqlite3.SQLITE_PRAGMA and a else "")  # type: ignore[attr-defined]
        return sqlite3.SQLITE_DENY

    allow.denied = ""  # type: ignore[attr-defined]
    return allow


# What a denied action is, in words: the ones SQLite reports only as 'not authorized'.
_DENIED = {sqlite3.SQLITE_PRAGMA: "PRAGMA", sqlite3.SQLITE_ATTACH: "ATTACH", sqlite3.SQLITE_DETACH: "DETACH",
           sqlite3.SQLITE_TRANSACTION: "a transaction", sqlite3.SQLITE_READ: "a table of the store not shown here",
           sqlite3.SQLITE_FUNCTION: "a function not in the list", sqlite3.SQLITE_INSERT: "a write (INSERT)",
           sqlite3.SQLITE_UPDATE: "a write (UPDATE)", sqlite3.SQLITE_DELETE: "a write (DELETE)"}


def _connection(hb: object) -> sqlite3.Connection:
    """The connection a query runs on. A store in a file gets a second connection, opened read-only and kept
    with the store; an in-memory store has only its own. Either carries the authorizer for the length of a
    query."""
    if hb.path == ":memory:":  # type: ignore[attr-defined]
        return hb.db  # type: ignore[attr-defined]
    db = getattr(hb, "_query_db", None)
    if db is None:
        db = sqlite3.connect(f"file:{quote(hb.path)}?mode=ro", uri=True, check_same_thread=False, timeout=5)  # type: ignore[attr-defined]
        hb._query_db = db  # type: ignore[attr-defined]
    return db


def _cell(value: object, width: int) -> str:
    if value is None:
        return ""
    s = str(value).replace("\t", " ").replace("\r", "").replace("\n", " ⏎ ")
    return s if len(s) <= width else s[: width - 1] + "…"


def tables() -> str:
    return "\n".join(f"{name}({cols})\n    {what}" for name, (cols, what, _select) in TABLES.items())


_NID = re.compile(r"n:[0-9a-f]{32}")


def _held(g, cols: list[str], rows: list) -> list[str]:
    """The nodes a result holds, each a read of the session: a cell that is a node id, or a row whose `topic`
    and `id` columns name a statement."""
    out: list[str] = []
    for row in rows:
        out += [v for v in row if isinstance(v, str) and _NID.fullmatch(v)]
    if "topic" in cols and "id" in cols:
        ti, ii = cols.index("topic"), cols.index("id")
        for row in rows:
            t, i = row[ti], row[ii]
            if isinstance(t, str) and isinstance(i, str) and t and i:
                r = g.db.execute("SELECT id FROM k_nodes WHERE json_extract(attrs, '$.xref') = ?", (f"{t}/{i}",)).fetchone()
                if r:
                    out.append(r[0])
    return list(dict.fromkeys(out))


def query(
    q: Annotated[str, Field(description="One SELECT, in SQLite's syntax; 'tables' lists the tables and their columns.")],
    limit: Annotated[int, Field(ge=1, le=1000, description="How many rows to return at most.")] = 100,
    width: Annotated[int, Field(ge=10, le=4000, description="Where a cell is cut, in characters.")] = 120,
    session: Annotated[str, Field(description="The session start returned: the read is recorded for its gates.")] = "",
) -> str:
    """Read the graph with one SELECT (SQLite syntax: JOIN, GROUP BY, WITH RECURSIVE). Reading only. Use it
    for a question about many nodes at once; open_node reads one node whole. Tables:
    rows(topic, id, type, state, finished, by, head, content, evidence, nid, updated): the statements, by topic
    nodes(nid, type, state, name, head, content, author, origin, updated): every node
    links(src, type, dst, label, bookmark, clock): every link (ref, tagged, basis, on, replaces, card relations)
    verdicts(topic, claim, config, verdict, nid) · cards(id, kind, title, rev, condition, objective, body, updated, nid)
    uses(card, times, first, last): how often a card was opened
    items(id, lane, kind, state, ref, topic, text, why, response, parent, created, closed): the queue's items, with the
    answers given on the site · item_links(item, target, how): what an item is about, and the nodes written from it
    Example, the unfinished claims of a topic:
    SELECT id, state, head FROM rows WHERE topic = 'geo' AND type = 'claim' AND NOT finished
    The result is tab-separated under a header line, cells cut at `width`, rows at `limit`."""
    if q.strip().lower() in ("", "tables", "help"):
        return tables()
    m = _LEAD.match(q)
    if m is None:
        raise HandbookError("query: " + HINT)
    lead = m.group(1).lower()
    sql = (f"WITH {PRELUDE} {q}" if lead == "select"
           else ("WITH RECURSIVE " if "recursive" in lead else "WITH ") + PRELUDE + ", " + q[m.end():])
    hb = graphs.hb()
    graphs.G()  # the graph is attached (and current) before it is read
    db = _connection(hb)
    deadline = time.monotonic() + SECONDS
    auth = _authorizer(db)
    db.set_authorizer(auth)
    db.set_progress_handler(lambda: time.monotonic() > deadline, 2000)
    try:
        cur = db.execute(sql)
        cols = [d[0] for d in cur.description]
        got = cur.fetchmany(limit + 1)
        cur.close()
    except (sqlite3.Error, sqlite3.Warning) as e:
        if "interrupt" in str(e).lower():
            raise HandbookError(f"query: stopped after {SECONDS:g} s. Narrow it (a WHERE on topic, a bound on a "
                                "recursion).") from e
        if str(e) == "not authorized" and auth.denied:  # type: ignore[attr-defined]
            raise HandbookError(f"query: not authorized: {auth.denied} is not allowed here. " + HINT) from e  # type: ignore[attr-defined]
        raise HandbookError(f"query: {e}. " + HINT) from e
    finally:
        db.set_progress_handler(None, 0)
        db.set_authorizer(None)
    lines, size = ["\t".join(cols)], 0
    for row in got[:limit]:
        line = "\t".join(_cell(v, width) for v in row)
        size += len(line) + 1
        if size > CHARS:
            break
        lines.append(line)
    shown = len(lines) - 1
    gates.note(session, "query", q, reads=_held(graphs.G(), cols, got[:shown]))
    more = "; there are more: narrow the WHERE, select fewer columns, or page with LIMIT … OFFSET" if shown < len(got) else ""
    return "\n".join(lines + [f"{shown} row{'' if shown == 1 else 's'}{more}"])


# what the user says of themselves, across topics: who they are, how they want to be answered (local-inference U64)
PERSON = "person"  # the topic (an entry tagged so) that holds it
PERSON_CHARS = 1500  # at most this much of it is put in front of a conversation


def person(limit: int = PERSON_CHARS) -> str:
    """What the user has said of themselves: the statements by the user of the topic `person` that are not finished,
    newest first, one line each, as many as fit in `limit` — made by code, not by a model (local-inference U64, R25), so
    what stands in front of a conversation is what the user said. '' where there is none. On the store graphs.within opens."""
    hb = graphs.hb()
    graphs.G()
    try:
        got = _connection(hb).execute(f"WITH {PRELUDE} SELECT content FROM rows WHERE topic = ? AND by = 'user' "
                                      "AND NOT finished ORDER BY updated DESC", (PERSON,)).fetchall()
    except sqlite3.Error:
        return ""
    out, size = [], 0
    for (text,) in got:
        line = "- " + " ".join(str(text or "").split())
        if len(line) < 3:
            continue
        if size + len(line) + 1 > limit:
            break
        out.append(line)
        size += len(line) + 1
    return "\n".join(out)


READ_TOOLS = [query]
