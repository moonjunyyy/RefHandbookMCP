"""Relational store for the handbook.

Entries are QRH-style cards. Everything a paper QRH fixes at print time (tabs,
index, cross-references) is a row here, so it can change at runtime:

    entries ──< items      ordered memory / action / deferred lines
            ──< triggers   alerting cues the entry is looked up by
            ──< tags       dynamic "tabs"
            ──< entry_revisions   each replaced revision, kept as the base of merges
    relations(src, type, dst)   typed edges; types live in relation_types
    edges                       view: relations + every step-level GO TO
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from . import naming

PHASES = ("memory", "action", "deferred")
ITEM_KINDS = ("step", "caution", "note")
ITEM_FIELDS = {"phase", "kind", "text", "response", "when", "goto", "ends"}
STEP_LINK = "continues_to"  # derived from items.goto, never stored in relations

DEFAULT_RELATION_TYPES = [
    (STEP_LINK, "continued_from", "A step in the source sends the reader to the target (derived)."),
    ("see_also", "see_also", "Loosely related; symmetric."),
    ("escalates_to", "escalated_from", "Use the target when the source did not resolve the situation."),
    ("precedes", "follows", "The source is normally completed before the target."),
    ("requires", "required_by", "The source assumes the target has been done or is understood."),
    ("supersedes", "superseded_by", "The source replaces the target; the target is kept for history."),
    ("part_of", "contains", "The source is one section of the target."),
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    id         TEXT PRIMARY KEY,
    kind       TEXT NOT NULL DEFAULT 'checklist',
    title      TEXT NOT NULL,
    condition  TEXT NOT NULL DEFAULT '',
    objective  TEXT NOT NULL DEFAULT '',
    body       TEXT NOT NULL DEFAULT '',
    revision   INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS triggers (
    entry_id TEXT NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
    phrase   TEXT NOT NULL,
    PRIMARY KEY (entry_id, phrase)
);
CREATE TABLE IF NOT EXISTS tags (
    entry_id TEXT NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
    tag      TEXT NOT NULL,
    PRIMARY KEY (entry_id, tag)
);
CREATE TABLE IF NOT EXISTS items (
    entry_id TEXT NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    phase    TEXT NOT NULL CHECK (phase IN ('memory', 'action', 'deferred')),
    kind     TEXT NOT NULL CHECK (kind IN ('step', 'caution', 'note')),
    text     TEXT NOT NULL,
    response TEXT,
    when_    TEXT,
    goto     TEXT,
    ends     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (entry_id, position)
);
CREATE TABLE IF NOT EXISTS relation_types (
    name        TEXT PRIMARY KEY,
    inverse     TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS relations (
    src  TEXT NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
    type TEXT NOT NULL REFERENCES relation_types(name),
    dst  TEXT NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
    note TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (src, type, dst)
);
CREATE INDEX IF NOT EXISTS relations_dst ON relations(dst);
CREATE INDEX IF NOT EXISTS items_goto ON items(goto);
CREATE VIEW IF NOT EXISTS edges AS
    SELECT src, type, dst, note FROM relations
    UNION
    SELECT entry_id, 'continues_to', goto, '' FROM items WHERE goto IS NOT NULL;
CREATE TABLE IF NOT EXISTS entry_revisions (
    entry_id TEXT NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    saved_at TEXT NOT NULL,
    data     TEXT NOT NULL,          -- the revision's content (MERGE_FIELDS), JSON
    PRIMARY KEY (entry_id, revision)
);
CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(
    entry_id UNINDEXED, title, triggers, condition, body,
    tokenize = 'porter unicode61'
);
"""

# ── atomicity: a card holds one topic ────────────────────────────────────
#
# A card is one of three shapes, and each holds exactly one thing:
#   procedure (checklist)  one situation → one outcome, by one sequence of steps; it branches only to
#                          other cards (GO TO, exits)
#   set (reference)        one homogeneous set: one list or one table, under at most one label
#   index (reference)      a list of other cards and nothing else
# Anything else holds more than one topic and is decomposable: split it, one card per part, and keep
# the original id as the first part or as the index of the parts (so every link to it still leads
# somewhere). decomposition() names the parts it finds; an empty list means the card is atomic.

MAX_STEPS = 10  # a longer sequence has sub-procedures in it
_HEADING = re.compile(r"^(#{1,6}\s+\S.*|\*\*[^*\n]{1,80}\*\*[.:]?\s*$|\*\*[^*\n]{1,80}[.:]\*\*.*)$")


def _sections(body: str) -> tuple[list[str], int]:
    """(section labels, number of tables) of a body."""
    labels, tables, prev = [], 0, False
    for line in body.splitlines():
        t = line.strip()
        if _HEADING.match(t):
            labels.append(re.sub(r"^#+\s*|\*\*", "", t).split(".")[0].strip()[:60])
        table = t.startswith("|")
        tables += table and not prev
        prev = table
    return labels, tables


def decomposition(entry: dict[str, Any]) -> list[str]:
    """The separable parts a card holds, as reasons a reader can act on; [] when it holds one."""
    out = []
    labels, tables = _sections(entry.get("body") or "")
    items = entry.get("items") or []
    heads = [i["text"] for i in items if i["kind"] == "note" and "\n" not in i["text"] and len(i["text"]) <= 80
             and not i["text"].rstrip().endswith((".", ":", ";", "!", "?")) and not i["text"].startswith("EXITS")]
    steps = [i for i in items if i["kind"] == "step" and i["phase"] == "action" and not i.get("ends") and not i.get("goto")]
    if entry.get("kind", "checklist") == "checklist":
        if labels or tables:
            what = ([f"section {', '.join(labels)}"] if labels else []) + ([f"{tables} table(s)"] if tables else [])
            out.append(f"reference material inside a procedure ({'; '.join(what)}): a set of its own")
        if len(heads) >= 2:
            out.append(f"{len(heads)} sub-procedures ({'; '.join(heads)}): one card each")
        if len(steps) > MAX_STEPS:
            out.append(f"{len(steps)} steps (over {MAX_STEPS}): a sequence this long holds sub-procedures")
    elif max(len(labels), tables) >= 2:
        what = ([f"sections {', '.join(labels)}"] if labels else []) + ([f"{tables} tables"] if tables else [])
        out.append(f"{len(labels) + tables} sets ({'; '.join(what)}): one card each, the original as their index")
    return out


# ── concision: a card is short ───────────────────────────────────────────
MAX_CARD = 3200  # characters of a card's own text: condition, objective, body and lines (cards are in English)
MAX_LINE = 280   # one step, caution or note


def verbosity(entry: dict[str, Any]) -> list[str]:
    """What makes a card longer than a card, as reasons a writer can act on; [] when it is concise."""
    items = entry.get("items") or []
    out = []
    long = [str(n) for n, i in enumerate(items, 1) if len(i["text"]) > MAX_LINE]
    if long:
        out.append(f"line {', '.join(long)} over {MAX_LINE} characters: say the action, not its explanation")
    size = sum(len(entry.get(k) or "") for k in ("condition", "objective", "body")) + sum(
        len(i["text"]) + len(i.get("response") or "") + len(i.get("when") or "") for i in items)
    if size > MAX_CARD:
        out.append(f"{size} characters of text (at most {MAX_CARD})")
    return out


# ── revisions and merging: a save says which revision it was written against ──
#
# A card is rewritten whole, so a save made from an older reading would undo what was saved since without
# anyone seeing it. As with a push in version control, a save names its base: the revision its writer read.
# On the current revision it goes in as it is. On an older one it is merged three ways (what was read,
# kept in entry_revisions; what is sent; what is saved now), and where both sides changed the same place it
# is refused with that place marked: the writer settles the marks and saves again on the current revision.

MERGE_FIELDS = ("title", "kind", "condition", "objective", "body", "triggers", "tags", "items")
SET_FIELDS = ("triggers", "tags")  # merged as sets: an addition or a removal on either side stands
ITEM_KEYS = ("phase", "kind", "text", "response", "when", "goto", "ends")
_MARK = re.compile(r"^(<<<<<<< |\|\|\|\|\|\|\| |>>>>>>> )", re.M)


def merge3(base: list[Any], mine: list[Any], theirs: list[Any]) -> list[tuple[Any, ...]]:
    """Three-way merge of sequences (a body's lines, a card's items): the chunks of the result in order,
    each ("ok", units) or ("conflict", mine, base, theirs). The stretches of `base` that both sides kept
    are the anchors. Between two anchors, a stretch only one side changed is taken from that side, one
    both changed alike is taken once, and one they changed differently is a conflict."""
    a = SequenceMatcher(None, base, mine, autojunk=False).get_matching_blocks()
    b = SequenceMatcher(None, base, theirs, autojunk=False).get_matching_blocks()
    anchors, i, j = [], 0, 0
    while i < len(a) and j < len(b):
        (ab, am, an), (bb, bm, bn) = a[i], b[j]
        lo, hi = max(ab, bb), min(ab + an, bb + bn)
        if lo < hi:
            anchors.append((lo, hi, am + lo - ab, bm + lo - bb))
        if ab + an < bb + bn:
            i += 1
        else:
            j += 1
    anchors.append((len(base), len(base), len(mine), len(theirs)))
    out: list[tuple[Any, ...]] = []

    def ok(units: list[Any]) -> None:
        if units and out and out[-1][0] == "ok":
            out[-1] = ("ok", out[-1][1] + units)
        elif units:
            out.append(("ok", units))

    zb = zm = zt = 0
    for lo, hi, m0, t0 in anchors:
        old, new, now = base[zb:lo], mine[zm:m0], theirs[zt:t0]
        if new == now or now == old:
            ok(new)
        elif new == old:
            ok(now)
        else:
            out.append(("conflict", new, old, now))
        ok(base[lo:hi])
        zb, zm, zt = hi, m0 + hi - lo, t0 + hi - lo
    return out


def _content(entry: dict[str, Any]) -> dict[str, Any]:
    """What a revision holds: the fields a save can change."""
    return {**{f: entry[f] for f in MERGE_FIELDS if f != "items"},
            "items": [{k: i[k] for k in ITEM_KEYS} for i in entry["items"]]}


def _units(field: str, value: Any) -> list[Any]:
    """A field as the units it is merged by: a body's lines, a card's items, otherwise the one value."""
    if field == "body":
        return value.split("\n")
    if field == "items":
        return [tuple(i[k] for k in ITEM_KEYS) for i in value]
    return [value]


def _lines(field: str, units: list[Any]) -> list[str]:
    """Units as lines a writer reads and sends back: an item is one JSON object, as save_entry takes it."""
    if field == "items":
        return [json.dumps({k: v for k, v in zip(ITEM_KEYS, u) if v not in (None, False)}, ensure_ascii=False)
                for u in units]
    return [str(u) for u in units]


def _unmarked(body: str | None, items: list[dict[str, Any]] | None) -> None:
    if any(_MARK.search(t) for t in [body or ""] + [i["text"] for i in items or []]):
        raise HandbookError("REFUSED: the text still carries merge marks (<<<<<<< · ||||||| · >>>>>>>): settle each "
                            "marked place, take the marks out, then save. Nothing was written.")


def _conflict_report(id: str, base: int, head: int, kept: bool, marked: dict[str, list[str]],
                     both: dict[str, list[str]], yours: list[str]) -> str:
    """What a refused save gets back: every field it sent, as it stands on the current revision."""
    marks = (f"<<<<<<< yours · ||||||| rev {base} (what you read) · ======= · >>>>>>> rev {head} (what is saved now)"
             if kept else f"<<<<<<< yours · ======= · >>>>>>> rev {head} (what is saved now); rev {base} was saved "
             "before revisions were kept, so there is nothing to merge from and every field of yours that differs "
             "is marked whole")
    out = [f"CONFLICT [{id}]: this save was written against rev {base}; the card is at rev {head}, and "
           f"{', '.join(marked)} changed on both sides. Nothing was written.",
           f"Marks: {marks}.",
           f"Resolve: settle each marked place (one side, or the two written together), take the marks out, then "
           f"save_entry(id={id!r}, base={head}, …) with every field below as it should read."
           + (" items are given one JSON object per line: send them as the list." if "items" in {*marked, *both} else "")]
    for f, lines in marked.items():
        out += ["", f"== {f}: CONFLICT ==", *lines]
    for f, lines in both.items():
        out += ["", f"== {f}: merged without overlap (yours and rev {head}'s changes): send this ==", *lines]
    if yours:
        out += ["", f"== {', '.join(yours)}: changed by you alone: send again as you sent it =="]
    return "\n".join(out)


# bm25 weights, one per search column: a hit on an alerting cue outranks a hit in the steps.
SEARCH_WEIGHTS = "0.0, 5.0, 8.0, 3.0, 1.0"

STOPWORDS = frozenset(
    "a an and are as at be but by do does for from how i if in is it its my no not of on or "
    "so than that the then there this to was we what when which why will with you".split()
)


_HANGUL_STEM = re.compile("[\uac00-\ud7a3]{2}")  # two Hangul syllables


def stems(term: str) -> list[str]:
    """What a query word is searched by: itself and, for a Hangul word, its first two syllables.
    Korean writes particles and endings onto the word ("corrected" is the noun "correction" and an
    ending, in one token), so the word as typed is the prefix of nothing a card says, while its
    stem is: a two-syllable cue is found by its inflected forms through the stem."""
    return [term, term[:2]] if len(term) > 2 and _HANGUL_STEM.match(term) else [term]


SIGNAL_TAG = "signal"  # a card entered from a situation: start lists these before any card is open


class HandbookError(ValueError):
    """A request the caller can fix: unknown id, bad item, reserved name."""


class CardConflict(HandbookError):
    """A save written against an older revision changes a place that was changed since. Nothing was written."""


def default_db_path() -> Path:
    return Path(os.environ.get("REFHANDBOOK_DB") or Path.home() / ".refhandbook" / "handbook.db")


def slugify(text: str) -> str:
    slug = re.sub(r"[^\w]+", "-", text.lower()).strip("-")
    if not slug:
        raise HandbookError(f"cannot derive an id from {text!r}")
    return slug[:64].rstrip("-")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Handbook:
    def __init__(self, path: str | Path | None = None):
        self.path = str(path) if path is not None else str(default_db_path())
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._hooks: list[Callable[[], None]] = []
        self._quiet = 0
        self.db = sqlite3.connect(self.path, check_same_thread=False, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        if self.path != ":memory:":  # the server and the runner share the file: readers never block a writer
            self.db.execute("PRAGMA journal_mode = WAL")
            self.db.execute("PRAGMA busy_timeout = 30000")
        # Transactions are opened by name only (_tx here, Graph.transaction): Python's own way opens one at the first
        # write outside them and leaves it to the caller to end, and one nobody ends holds back every later write of
        # the connection, unseen by the runner and lost with the process. A lone write is now kept at once.
        self.db.isolation_level = None
        self.db.executescript(SCHEMA)
        with self._tx():
            self.db.executemany(
                "INSERT OR IGNORE INTO relation_types VALUES (?, ?, ?)", DEFAULT_RELATION_TYPES
            )

    def close(self) -> None:
        self.db.close()

    def backup(self, tag: str) -> bool:
        """Copy the store to `<path>.<tag>` before a migration changes it, once: an existing copy is
        kept (it is the state before the first such migration). Returns True when it copied."""
        if self.path == ":memory:":
            return False
        dest = Path(f"{self.path}.{tag}")
        if dest.exists():
            return False
        target = sqlite3.connect(dest)
        try:
            self.db.backup(target)
        finally:
            target.close()
        return True

    # ── change notification: a mirror (the kernel graph) follows the cards ──

    def on_change(self, fn: "Callable[[], None]") -> None:
        self._hooks.append(fn)

    @contextmanager
    def _tx(self) -> Iterator[None]:
        """A write unit: its own transaction, or a savepoint inside a caller's (a capability record
        writing a card commits or rolls back with the record)."""
        if not self.db.in_transaction:
            self.db.execute("BEGIN IMMEDIATE")  # the write lock first (see Graph.transaction)
            try:
                yield
                self.db.execute("COMMIT")
            except BaseException:
                if self.db.in_transaction:
                    self.db.execute("ROLLBACK")
                raise
            return
        name = f"hb_{id(self) & 0xffff:x}_{os.getpid()}"
        self.db.execute(f"SAVEPOINT {name}")
        try:
            yield
        except BaseException:
            self.db.execute(f"ROLLBACK TO {name}")
            self.db.execute(f"RELEASE {name}")
            raise
        self.db.execute(f"RELEASE {name}")

    def changed(self) -> None:
        if not self._quiet:
            for fn in self._hooks:
                fn()

    @contextmanager
    def quiet(self) -> "Iterator[None]":
        """Batch many writes into one change notification, sent at the end."""
        self._quiet += 1
        try:
            yield
        finally:
            self._quiet -= 1
        self.changed()

    # ── entries ──────────────────────────────────────────────────────────

    def exists(self, entry_id: str) -> bool:
        return self.db.execute("SELECT 1 FROM entries WHERE id = ?", (entry_id,)).fetchone() is not None

    def _require(self, entry_id: str) -> None:
        if not self.exists(entry_id):
            raise HandbookError(f"no entry with id {entry_id!r}.{naming.offer(naming.near(entry_id, self._column('SELECT id FROM entries')))}"
                                " lookup(<the situation>) finds a card by what it is for")

    def save_entry(
        self,
        *,
        id: str | None = None,
        title: str | None = None,
        kind: str | None = None,
        condition: str | None = None,
        objective: str | None = None,
        body: str | None = None,
        triggers: list[str] | None = None,
        tags: list[str] | None = None,
        items: list[dict[str, Any]] | None = None,
        atomic: bool = False,
        base: int | None = None,
    ) -> dict[str, Any]:
        """Create an entry, or update one. On update, arguments left as None keep
        their stored value; a list argument replaces the stored list whole. With
        `atomic`, an entry that holds more than one topic is refused (nothing is
        written), with the parts it holds.

        `base` is the revision the update was written against. On the current revision it is
        saved as it is; on an older one it is merged with what was saved since (_rebase), the
        returned entry saying so under "merge", or refused as a CardConflict where the two
        overlap. Without `base` the update replaces whatever is stored: the store's own writers
        (the server's cards, a card record, an import) own what they write."""
        if id is None:
            if not title:
                raise HandbookError("a new entry needs a title")
            id = slugify(title)
        else:
            id = slugify(id)
        clean_items = None if items is None else [_clean_item(i, n) for n, i in enumerate(items, 1)]

        with self._tx():
            row = self.db.execute("SELECT * FROM entries WHERE id = ?", (id,)).fetchone()
            note = ""
            if base is not None:
                if row is None:
                    raise HandbookError(f"[{id}] does not exist, so there is no rev {base} of it (deleted since you "
                                        "read it?): omit base to create it. Nothing was written.")
                if base != row["revision"]:
                    merged, note = self._rebase(id, row["revision"], base, {
                        "title": title, "kind": kind, "condition": condition, "objective": objective, "body": body,
                        "triggers": triggers, "tags": tags, "items": clean_items})
                    title, kind, condition, objective, body, triggers, tags, clean_items = (
                        merged[f] for f in MERGE_FIELDS)
                _unmarked(body, clean_items)
            if row is not None:
                self._keep(id)
            if row is None:
                if not title:
                    raise HandbookError(f"no entry {id!r} to update; pass a title to create it")
                self.db.execute(
                    "INSERT INTO entries (id, kind, title, condition, objective, body, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (id, kind or "checklist", title, condition or "", objective or "", body or "", _now()),
                )
            else:
                keep = lambda new, col: row[col] if new is None else new
                self.db.execute(
                    "UPDATE entries SET kind = ?, title = ?, condition = ?, objective = ?, body = ?,"
                    " revision = revision + 1, updated_at = ? WHERE id = ?",
                    (
                        keep(kind, "kind"),
                        keep(title, "title"),
                        keep(condition, "condition"),
                        keep(objective, "objective"),
                        keep(body, "body"),
                        _now(),
                        id,
                    ),
                )
            for table, column, values in (("triggers", "phrase", triggers), ("tags", "tag", tags)):
                if values is not None:
                    self.db.execute(f"DELETE FROM {table} WHERE entry_id = ?", (id,))
                    self.db.executemany(
                        f"INSERT OR IGNORE INTO {table} (entry_id, {column}) VALUES (?, ?)",
                        [(id, v.strip()) for v in values if v.strip()],
                    )
            if clean_items is not None:
                self.db.execute("DELETE FROM items WHERE entry_id = ?", (id,))
                self.db.executemany(
                    "INSERT INTO items VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [
                        (id, n, i["phase"], i["kind"], i["text"], i["response"], i["when"], i["goto"], i["ends"])
                        for n, i in enumerate(clean_items)
                    ],
                )
            self._reindex(id)
            if atomic and (parts := decomposition(self.get_entry(id))):
                raise HandbookError(
                    f"REFUSED: {id!r} holds more than one topic: {' · '.join(parts)}. Write one card per part "
                    "(a procedure: one situation, one outcome, one sequence; a set: one list or table), link them "
                    "(GO TO, part_of, precedes), and keep this id as the first part or as their index "
                    "(lookup('split a card')). Nothing was written.")
            if atomic and (long := verbosity(self.get_entry(id))):
                raise HandbookError(
                    f"REFUSED: {id!r} is not concise: {'; '.join(long)}. A card says what to do in one situation, "
                    "in short lines; what is longer than a card is a file or a document the card points at. "
                    "Nothing was written.")
        self.changed()
        entry = self.get_entry(id)
        if note:
            entry["merge"] = note
        return entry

    def _reindex(self, entry_id: str) -> None:
        entry = self.get_entry(entry_id)
        lines = [entry["objective"], entry["body"], " ".join(entry["tags"])]
        for item in entry["items"]:
            lines += [item["text"], item["when"] or "", item["response"] or ""]
        self.db.execute("DELETE FROM search WHERE entry_id = ?", (entry_id,))
        self.db.execute(
            "INSERT INTO search VALUES (?, ?, ?, ?, ?)",
            (entry_id, entry["title"], "\n".join(entry["triggers"]), entry["condition"], "\n".join(lines)),
        )

    # ── revisions ────────────────────────────────────────────────────────

    def _keep(self, entry_id: str) -> None:
        """Keep the current revision before it is replaced (once): a later save written against it is
        merged from this."""
        e = self.get_entry(entry_id)
        self.db.execute("INSERT OR IGNORE INTO entry_revisions (entry_id, revision, saved_at, data) VALUES (?, ?, ?, ?)",
                        (entry_id, e["revision"], e["updated_at"], json.dumps(_content(e), ensure_ascii=False)))

    def revisions(self, entry_id: str) -> list[int]:
        """The kept revisions of a card, oldest first (the current one is the card itself)."""
        return self._column("SELECT revision FROM entry_revisions WHERE entry_id = ? ORDER BY revision", entry_id)

    def get_revision(self, entry_id: str, revision: int) -> dict[str, Any]:
        """A card as it was at a revision, in the shape of get_entry."""
        head = self.get_entry(entry_id)
        if revision == head["revision"]:
            return head
        row = self.db.execute("SELECT saved_at, data FROM entry_revisions WHERE entry_id = ? AND revision = ?",
                              (entry_id, revision)).fetchone()
        if row is None:
            kept = ", ".join(map(str, self.revisions(entry_id))) or "none"
            raise HandbookError(f"rev {revision} of [{entry_id}] is not kept (the card is at rev {head['revision']}; "
                                f"kept: {kept}). A revision is kept from the first save made after revisions were.")
        data = json.loads(row["data"])
        title = lambda i: (self.db.execute("SELECT title FROM entries WHERE id = ?", (i,)).fetchone() or [None])[0]  # noqa: E731
        return {"id": entry_id, **data, "revision": revision, "updated_at": row["saved_at"],
                "items": [{**i, "goto_title": title(i["goto"]) if i["goto"] else None} for i in data["items"]]}

    def _rebase(self, id: str, head: int, base: int, sent: dict[str, Any]) -> tuple[dict[str, Any], str]:
        """A save written against revision `base`, brought onto the current one. Returns the fields to write
        (None: leave as saved) and a line saying what was merged; raises CardConflict, with every sent field
        as it stands on the current revision and the overlaps marked, when both sides changed the same place."""
        if not 1 <= base < head:
            raise HandbookError(f"[{id}] is at rev {head}: there is no rev {base} to have read. open_entry shows the "
                                "card and its rev; pass that as base. Nothing was written.")
        now = _content(self.get_entry(id))
        kept = self.db.execute("SELECT data FROM entry_revisions WHERE entry_id = ? AND revision = ?", (id, base)).fetchone()
        old = json.loads(kept["data"]) if kept else None
        out = dict(sent)
        yours: list[str] = []            # fields only this save changed
        both: dict[str, list[str]] = {}  # fields merged from the two sides, as lines
        marked: dict[str, list[str]] = {}  # fields where the two sides overlap, as lines with marks
        for f in MERGE_FIELDS:
            mine = sent[f]
            if mine is None:
                continue
            if f in SET_FIELDS:
                mine = sorted({v.strip() for v in mine if v.strip()})
                show = lambda v: json.dumps(v, ensure_ascii=False)  # noqa: E731
                if mine == now[f]:
                    continue
                if old is None:
                    marked[f] = ["<<<<<<< yours", show(mine), "=======", show(now[f]), f">>>>>>> rev {head}"]
                    continue
                union = sorted((set(now[f]) - (set(old[f]) - set(mine))) | (set(mine) - set(old[f])))
                if union == now[f]:
                    out[f] = None
                elif union == mine:
                    yours.append(f)
                else:
                    out[f], both[f] = union, [show(union)]
                continue
            m, t = _units(f, mine), _units(f, now[f])
            if m == t:
                continue
            chunks = merge3(_units(f, old[f]), m, t) if old else [("conflict", m, None, t)]
            if any(c[0] == "conflict" for c in chunks):
                lines: list[str] = []
                for c in chunks:
                    if c[0] == "ok":
                        lines += _lines(f, c[1])
                        continue
                    lines += ["<<<<<<< yours", *_lines(f, c[1])]
                    if c[2] is not None:
                        lines += [f"||||||| rev {base}", *_lines(f, c[2])]
                    lines += ["=======", *_lines(f, c[3]), f">>>>>>> rev {head}"]
                marked[f] = lines
                continue
            units = [u for c in chunks for u in c[1]]
            if units == t:
                out[f] = None
            elif units == m:
                yours.append(f)
            else:
                both[f] = _lines(f, units)
                out[f] = "\n".join(units) if f == "body" else [dict(zip(ITEM_KEYS, u)) for u in units]
        if marked:
            raise CardConflict(_conflict_report(id, base, head, old is not None, marked, both, yours))
        said = [f"{f} (yours and rev {head}'s changes)" for f in both] + [f"{f} (yours)" for f in yours]
        return out, (f"MERGED [{id}]: written against rev {base}, saved onto rev {head}: "
                     + ("; ".join(said) if said else f"nothing of yours differs from rev {head}") + ".")

    def get_entry(self, entry_id: str) -> dict[str, Any]:
        row = self.db.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()
        if row is None:
            raise HandbookError(f"no entry with id {entry_id!r}.{naming.offer(naming.near(entry_id, self._column('SELECT id FROM entries')))}"
                                " lookup(<the situation>) finds a card by what it is for")
        entry = dict(row)
        entry["triggers"] = self._column("SELECT phrase FROM triggers WHERE entry_id = ? ORDER BY phrase", entry_id)
        entry["tags"] = self._column("SELECT tag FROM tags WHERE entry_id = ? ORDER BY tag", entry_id)
        entry["items"] = [
            {
                "phase": r["phase"],
                "kind": r["kind"],
                "text": r["text"],
                "response": r["response"],
                "when": r["when_"],
                "goto": r["goto"],
                "goto_title": r["goto_title"],
                "ends": bool(r["ends"]),
            }
            for r in self.db.execute(
                "SELECT i.*, e.title AS goto_title FROM items i LEFT JOIN entries e ON e.id = i.goto"
                " WHERE i.entry_id = ? ORDER BY i.position",
                (entry_id,),
            )
        ]
        return entry

    def _column(self, sql: str, *params: Any) -> list[Any]:
        return [r[0] for r in self.db.execute(sql, params)]

    def delete_entry(self, entry_id: str) -> None:
        self._require(entry_id)
        with self._tx():
            self.db.execute("DELETE FROM entries WHERE id = ?", (entry_id,))
            self.db.execute("DELETE FROM search WHERE entry_id = ?", (entry_id,))
        self.changed()

    # ── finding the right entry ──────────────────────────────────────────

    def lookup(self, situation: str, limit: int = 5) -> list[dict[str, Any]]:
        """The cards that fit a situation, best first."""
        terms = [s for t in re.findall(r"\w+", situation.lower()) if len(t) > 1 and t not in STOPWORDS
                 for s in stems(t)]
        if not terms:
            return []
        query = " OR ".join(f'"{t}"*' for t in dict.fromkeys(terms))
        rows = self.db.execute(
            f"SELECT e.id, e.kind, e.title, e.condition, e.objective,"
            f"       bm25(search, {SEARCH_WEIGHTS}) AS score,"
            f"       (SELECT group_concat(src, ', ') FROM relations"
            f"         WHERE type = 'supersedes' AND dst = e.id) AS superseded_by,"
            f"       (SELECT group_concat(tag, ' ') FROM tags WHERE entry_id = e.id AND tag LIKE 'device:%') AS device"
            f"  FROM search JOIN entries e ON e.id = search.entry_id"
            f" WHERE search MATCH ?"
            # A superseded entry is still findable, but never ahead of a current one.
            f" ORDER BY superseded_by IS NOT NULL, score LIMIT ?",
            (query, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def index(self, group_by: str = "tag") -> dict[str, list[dict[str, Any]]]:
        if group_by == "tag":
            sql = "SELECT COALESCE(t.tag, '(untagged)') AS grp, e.* FROM entries e LEFT JOIN tags t ON t.entry_id = e.id"
        elif group_by == "kind":
            sql = "SELECT e.kind AS grp, e.* FROM entries e"
        elif group_by == "alpha":
            sql = "SELECT upper(substr(e.title, 1, 1)) AS grp, e.* FROM entries e"
        else:
            raise HandbookError("group_by must be 'tag', 'kind' or 'alpha'")
        groups: dict[str, list[dict[str, Any]]] = {}
        for r in self.db.execute(sql + " ORDER BY grp = '(untagged)', grp, e.title COLLATE NOCASE"):
            groups.setdefault(r["grp"], []).append(dict(r))
        return groups

    # ── relations ────────────────────────────────────────────────────────

    def relation_types(self) -> list[dict[str, str]]:
        return [dict(r) for r in self.db.execute("SELECT * FROM relation_types ORDER BY name")]

    def define_relation_type(self, name: str, inverse: str | None = None, description: str = "") -> dict[str, str]:
        name, inverse = slugify(name).replace("-", "_"), slugify(inverse or name).replace("-", "_")
        for row in self.relation_types():
            taken = {row["name"], row["inverse"]}
            if row["name"] != name and taken & {name, inverse}:
                raise HandbookError(f"{name!r}/{inverse!r} collides with existing type {row['name']!r}/{row['inverse']!r}")
        if name == STEP_LINK:
            raise HandbookError(f"{STEP_LINK!r} is built in")
        with self._tx():
            self.db.execute(
                "INSERT INTO relation_types VALUES (?, ?, ?)"
                " ON CONFLICT(name) DO UPDATE SET inverse = excluded.inverse, description = excluded.description",
                (name, inverse, description),
            )
        self.changed()
        return {"name": name, "inverse": inverse, "description": description}

    def _orient(self, src: str, type: str, dst: str) -> tuple[str, str, str]:
        """Accept a type under either of its names; return the stored direction."""
        row = self.db.execute("SELECT name, inverse FROM relation_types WHERE ? IN (name, inverse)", (type,)).fetchone()
        if row is None:
            known = ", ".join(sorted({n for r in self.relation_types() for n in (r["name"], r["inverse"])}))
            raise HandbookError(f"unknown relation type {type!r}; define it first. Known: {known}")
        if row["name"] == STEP_LINK:
            raise HandbookError(f"{type!r} is derived from a step's goto; edit the entry's items instead")
        if row["name"] == type:
            return src, row["name"], dst
        return dst, row["name"], src

    def relate(self, src: str, type: str, dst: str, note: str = "") -> tuple[str, str, str]:
        self._require(src)
        self._require(dst)
        if src == dst:
            raise HandbookError("an entry cannot be related to itself")
        edge = self._orient(src, type, dst)
        with self._tx():
            self.db.execute(
                "INSERT INTO relations VALUES (?, ?, ?, ?)"
                " ON CONFLICT(src, type, dst) DO UPDATE SET note = excluded.note",
                (*edge, note),
            )
        self.changed()
        return edge

    def unrelate(self, src: str, type: str, dst: str) -> bool:
        s, t, d = self._orient(src, type, dst)
        with self._tx():
            cur = self.db.execute(
                "DELETE FROM relations WHERE type = ? AND ((src = ? AND dst = ?)"
                " OR (src = ? AND dst = ? AND type IN (SELECT name FROM relation_types WHERE name = inverse)))",
                (t, s, d, d, s),
            )
        self.changed()
        return cur.rowcount > 0

    def neighbors(self, entry_id: str) -> list[dict[str, Any]]:
        """Every edge touching the entry, read from the entry's side: an incoming
        edge is reported under the type's inverse name."""
        rows = self.db.execute(
            "SELECT e.type AS label, e.dst AS other, e.note FROM edges e WHERE e.src = :id"
            " UNION"
            " SELECT rt.inverse, e.src, e.note FROM edges e JOIN relation_types rt ON rt.name = e.type"
            "  WHERE e.dst = :id"
            " ORDER BY 1, 2",
            {"id": entry_id},
        ).fetchall()
        out = []
        for r in rows:
            title = self.db.execute("SELECT title FROM entries WHERE id = ?", (r["other"],)).fetchone()
            out.append({"label": r["label"], "id": r["other"], "title": title[0] if title else None, "note": r["note"]})
        return out

    def traverse(self, start: str, types: list[str] | None = None, depth: int = 2) -> list[dict[str, Any]]:
        """Breadth-first walk over edges in both directions. Each hop is reported
        once, the first time its far end is reached."""
        self._require(start)
        wanted = set(types) if types else None
        seen, hops, queue = {start}, [], deque([(start, 0)])
        while queue:
            node, d = queue.popleft()
            if d >= depth:
                continue
            for n in self.neighbors(node):
                if n["title"] is None or n["id"] in seen or (wanted and n["label"] not in wanted):
                    continue
                seen.add(n["id"])
                hops.append({"depth": d + 1, "from": node, **n})
                queue.append((n["id"], d + 1))
        return hops

    # ── audit ────────────────────────────────────────────────────────────

    def audit(self) -> list[dict[str, str]]:
        """Checks adapted from the CAP 676 Checklist Assessment Tool (paragraph
        numbers in brackets refer to CAP 676 Chapter 7)."""
        findings: list[dict[str, str]] = []

        def add(entry_id: str, level: str, message: str) -> None:
            findings.append({"entry": entry_id, "level": level, "message": message})

        linked = set(self._column("SELECT src FROM edges UNION SELECT dst FROM edges"))
        titles: dict[str, list[str]] = {}
        for entry_id in self._column("SELECT id FROM entries ORDER BY id"):
            e = self.get_entry(entry_id)
            titles.setdefault(e["title"].casefold(), []).append(entry_id)
            steps = [i for i in e["items"] if i["kind"] == "step"]
            memory = [i for i in steps if i["phase"] == "memory"]
            if not e["condition"]:
                add(entry_id, "error", "no condition: the reader cannot confirm this is the right entry [2.4]")
            if not e["triggers"]:
                add(entry_id, "warning", "no triggers: only findable by title and body text [1.10]")
            if e["kind"] == "checklist":
                if not e["objective"]:
                    add(entry_id, "warning", "no objective: the expected outcome is not stated [2.5]")
                if not steps:
                    add(entry_id, "error", "checklist has no steps")
                if len(memory) > 6:
                    add(entry_id, "error", f"{len(memory)} memory items; keep to six, preferably four [2.6]")
                elif len(memory) > 4:
                    add(entry_id, "warning", f"{len(memory)} memory items; four or fewer is preferred [2.6]")
            elif not e["body"] and not e["items"]:
                add(entry_id, "error", "entry has no content")
            for n, i in enumerate(steps, 1):
                if i["goto"] and i["goto_title"] is None:
                    add(entry_id, "error", f"step {n} goes to {i['goto']!r}, which does not exist [3.5]")
                if i["goto"] and i["ends"]:
                    add(entry_id, "error", f"step {n} both ends the entry and goes elsewhere [3.2]")
            for part in decomposition(e):
                add(entry_id, "error", f"holds more than one topic: {part} (split it: lookup('split a card'))")
            if entry_id not in linked and not e["tags"]:
                add(entry_id, "warning", "orphan: no tags and no relations, so it appears in no index group")
            for src in self._column("SELECT src FROM relations WHERE type = 'supersedes' AND dst = ?", entry_id):
                for user in self._column(
                    "SELECT src FROM edges WHERE dst = ? AND type != 'supersedes' AND src != ?", entry_id, src
                ):
                    add(user, "warning", f"links to {entry_id!r}, which is superseded by {src!r}")
        for ids in titles.values():
            if len(ids) > 1:
                add(ids[0], "error", f"title shared with {', '.join(ids[1:])}: titles must be unambiguous [2.3]")
        return findings

    # ── import / export ──────────────────────────────────────────────────

    def export(self) -> dict[str, Any]:
        entries = []
        for entry_id in self._column("SELECT id FROM entries ORDER BY id"):
            e = self.get_entry(entry_id)
            for item in e["items"]:
                del item["goto_title"]
            entries.append(e)
        return {
            "relation_types": [r for r in self.relation_types() if r["name"] != STEP_LINK],
            "entries": entries,
            "relations": [dict(r) for r in self.db.execute("SELECT * FROM relations ORDER BY src, type, dst")],
        }

    def load(self, data: dict[str, Any]) -> int:
        with self.quiet():
            return self._load(data)

    def _load(self, data: dict[str, Any]) -> int:
        for rt in data.get("relation_types", []):
            if not self.db.execute("SELECT 1 FROM relation_types WHERE name = ?", (rt["name"],)).fetchone():
                self.define_relation_type(rt["name"], rt.get("inverse"), rt.get("description", ""))
        fields = ("id", "title", "kind", "condition", "objective", "body", "triggers", "tags", "items")
        for e in data.get("entries", []):
            self.save_entry(**{k: e[k] for k in fields if k in e})
        for r in data.get("relations", []):
            self.relate(r["src"], r["type"], r["dst"], r.get("note", ""))
        return len(data.get("entries", []))


def _clean_item(raw: Any, n: int) -> dict[str, Any]:
    if isinstance(raw, str):
        raw = {"text": raw}
    if not isinstance(raw, dict):
        raise HandbookError(f"item {n} must be an object or a string")
    unknown = set(raw) - ITEM_FIELDS
    if unknown:
        raise HandbookError(f"item {n} has unknown field(s) {sorted(unknown)}; allowed: {sorted(ITEM_FIELDS)}")
    item = {
        "phase": raw.get("phase") or "action",
        "kind": raw.get("kind") or "step",
        "text": (raw.get("text") or "").strip(),
        "response": raw.get("response") or None,
        "when": raw.get("when") or None,
        "goto": slugify(raw["goto"]) if raw.get("goto") else None,
        "ends": bool(raw.get("ends")),
    }
    if item["phase"] not in PHASES:
        raise HandbookError(f"item {n}: phase must be one of {PHASES}")
    if item["kind"] not in ITEM_KINDS:
        raise HandbookError(f"item {n}: kind must be one of {ITEM_KINDS}")
    if not item["text"] and not (item["goto"] or item["ends"]):
        raise HandbookError(f"item {n} has no text")
    if item["kind"] != "step" and (item["goto"] or item["ends"] or item["response"]):
        raise HandbookError(f"item {n}: only a step can have a response, a goto or end the entry")
    return item
