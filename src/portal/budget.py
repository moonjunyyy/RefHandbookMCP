"""A person's books: what was planned to be spent and what was, as their notes say it (docs/budget.md). There is no store of its own.
A book is a folder of a vault whose notes have tables of money in them (portal/money.py says what a table is), a note a month where
this site writes them and in any other way where a person does. What is written from the page goes into those tables, in the form
they have, and the sums are made of the notes each time, so that a row changed in Obsidian and one written here count alike.

    GET    /budget/api/v1/books                    the books there are, over all the vaults of the person's
    GET    /budget/api/v1/book?vault=&folder=      what was planned and what was spent: span=month|year|all, at=2026-12
    POST   /budget/api/v1/read                     a line typed, or a statement pasted, read and not written
    POST   /budget/api/v1/rows                     written, each into the table of its month
    PATCH  /budget/api/v1/rows                     a row changed
    POST   /budget/api/v1/off                      a row taken off
    PUT    /budget/api/v1/plan                     what is planned for a category
    POST   /budget/api/v1/month                    the note of a month, begun as the last one stands
    POST   /budget/api/v1/say                      what a table, or a column of one, is: written into the note as its heading
    POST   /budget/api/v1/undo                     the notes as they were before one of these

It lives in the notes' service, which reaches the files (portal/vault.py). A page says which day it is: the service does not know
where the person is."""

from __future__ import annotations

import re
import threading
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from weakref import WeakKeyDictionary

import anyio
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from . import money, tables
from .i18n import current, t
from .money import Item, Read, bare, word

PREFIX = "/budget/api/v1"
NOTE = ".md"
ROWS = 1000  # written, or read, at once
PASTE = 400_000  # letters
TRIES = 4  # a note that Obsidian writes at the same moment is read again
TIMED = re.compile(r"(?:20\d\d년?(?:[-._ /]?(?:1[0-2]|0?[1-9])월?)?|(?:1[0-2]|0?[1-9])월)")  # a folder that only says when: its book is the one it lies in; i18n: data
KEPT = "CREATE TABLE IF NOT EXISTS money (path TEXT PRIMARY KEY, mtime REAL NOT NULL, by INTEGER NOT NULL, says TEXT NOT NULL)"
MONTH = re.compile(r"\d{4}-(?:0[1-9]|1[0-2])")


class BudgetError(ValueError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


@dataclass(frozen=True)
class Reach:
    """What the vault service lends: who asks, the vaults they reach (id -> record), one opened, what a person calls it, whether others
    have it too, a request's JSON."""
    gate: Callable[[Request], str]
    reachable: Callable[[str], dict[str, Any]]
    opened: Callable[[str, str], Any]
    called: Callable[[Any], str]
    shared: Callable[[Any], bool]
    body_of: Callable[[Request], Awaitable[dict[str, Any]]]


def folder_of(path: str) -> str:
    """The book a note is of: its folder, less the ones that only say a year or a month."""
    parts = path.split("/")[:-1]
    while parts and TIMED.fullmatch(parts[-1].strip()):
        parts.pop()
    return "/".join(parts)


def num(v: Decimal | None) -> int | float | None:
    return None if v is None else int(v) if v == v.to_integral_value() else round(float(v), 2)


# ── the notes of a vault that have money in them

_kept: WeakKeyDictionary[Any, dict[str, tuple[Any, ...]]] = WeakKeyDictionary()
_lock = threading.Lock()


def written(at: float) -> date:
    """The day a note was last written: a day in it without a year is the last one before that, whenever it is read."""
    return datetime.fromtimestamp(at).date()


def noted(v: Any) -> dict[str, set[tuple[str, str]]]:
    """The notes with tables of money, and what each has: (plan · spent · "", month). Kept beside the vault's index and made again for a
    note that changed, so that a vault of thousands is read once."""
    v.refresh()
    with v._lock:
        v.index.execute(KEPT)
        now = dict(v.index.execute("SELECT path, mtime FROM notes").fetchall())
        had = {p: (at, by) for p, at, by in v.index.execute("SELECT path, mtime, by FROM money")}
        due = {p for p, at in now.items() if had.get(p) != (at, money.READER)}
        texts = v.index.execute("SELECT path, body FROM fts WHERE body LIKE '%|%-%'").fetchall() if len(due) > 20 else []
        said = {p: body for p, body in texts if p in due}
    for p in due if not texts else ():
        try:
            said[p] = v.read(p)["text"]
        except ValueError:
            continue
    new = [(p, now[p], money.READER, "\n".join(sorted(f"{k} {m}" for k, m in money.marks(said.get(p, ""), p, written(now[p]))))) for p in due]
    with v._lock:
        v.index.execute("BEGIN")
        v.index.executemany("INSERT OR REPLACE INTO money VALUES (?,?,?,?)", new)
        v.index.executemany("DELETE FROM money WHERE path = ?", [(p,) for p in set(had) - set(now)])
        v.index.execute("COMMIT")
        rows = v.index.execute("SELECT path, says FROM money WHERE says != ''").fetchall()
    return {p: {tuple(x.split(" ", 1)) for x in says.split("\n")} for p, says in rows}  # type: ignore[misc]


@dataclass
class Noted:
    path: str
    sha: str
    text: str
    reads: list[Read]


def note(v: Any, path: str) -> Noted:
    x = v.read(path)
    at = written(x["mtime"])
    with _lock:
        mine = _kept.setdefault(v, {})
        if (had := mine.get(path)) and had[0] == (x["sha256"], at):
            return had[1]
    out = Noted(path, x["sha256"], x["text"], money.read(x["text"], path, at))
    with _lock:
        mine[path] = ((x["sha256"], at), out)
    return out


@dataclass
class Book:
    v: Any
    folder: str
    today: date
    shared: bool = False
    notes: list[Noted] = field(default_factory=list)

    def items(self) -> Iterable[tuple[Noted, Read, Item]]:
        for n in self.notes:
            for r in n.reads:
                for i in r.items:
                    yield n, r, i

    def tables(self, kind: str) -> list[tuple[Noted, Read]]:
        return [(n, r) for n in self.notes for r in n.reads if r.kind == kind]

    def span(self) -> str:
        """What its plan is for, a month, a year, or all of the time: what the page opens with."""
        said = {len(r.when.month) or (4 if r.when.y else 0) for _, r in self.tables("plan")}
        return "month" if 7 in said or not said else "year" if 4 in said else "all" if self.shared else "month"


def book(v: Any, folder: str, today: date, shared: bool = False) -> Book:
    out = Book(v, folder, today, shared)
    for p in sorted(noted(v)):
        if folder_of(p) == folder:
            try:
                out.notes.append(note(v, p))
            except ValueError:  # gone, or no more to be read, since the index saw it
                continue
    return out


# ── what a book comes to

def within(span: str, at: str, month: str) -> bool:
    return span == "all" or bool(month) and (month == at if span == "month" else month[:4] == at[:4])


def planned(b: Book, span: str, at: str) -> tuple[list[tuple[Noted, Read, Item]], str]:
    """The plan that is held against this time, and what it is for: a month's own; one that names no month stands for every month, and for
    the whole; a year's own before the sum of its months."""
    every = [x for x in b.items() if x[2].kind == "plan"]
    own = {k: [x for x in every if len(x[2].month) == k] for k in (7, 4, 0)}
    if span == "month":
        mine = [x for x in own[7] if x[2].month == at]
        return (mine, "month") if mine else (own[0], "any" if own[0] else "")
    if span == "year":
        for k, name in ((4, "year"), (7, "months")):
            if mine := [x for x in own[k] if x[2].month[:4] == at[:4]]:
                return mine, name
        return own[0], "any" if own[0] else ""
    if own[0]:
        return own[0], "any"
    years = {x[2].month for x in own[4]}
    mine = own[4] + [x for x in own[7] if x[2].month[:4] not in years]
    return mine, "sum" if mine else ""


def spent(b: Book, span: str, at: str) -> tuple[list[tuple[Noted, Read, Item]], int]:
    """What was spent in this time, row by row, and how many sums that stand in a plan's own table were left out, as their rows are here."""
    every = [x for x in b.items() if x[2].kind == "spent"]
    rows = {x[2].month for x in every if not x[2].summed}
    out, left = [], 0
    for x in every:
        i = x[2]
        if not within(span, at, i.month):
            continue
        if i.summed and any(m.startswith(i.month) or i.month.startswith(m) for m in rows if m or not i.month):
            left += 1
            continue
        out.append(x)
    return out, left


def _where(n: Noted, line: int) -> dict[str, Any]:
    return {"path": n.path, "line": line, "was": tables.lines_of(n.text)[line].rstrip("\r")}


def added(r: Read) -> list[tuple[int, str, Decimal, Decimal, Decimal]]:
    """The rows that add up the others: line, role, what it says, what all before it come to, what those since the last such row do."""
    out, since, one_way = [], -1, len({i.side for i in r.items if i.kind == "spent"}) < 2
    for line, said, _ in r.sums:
        for role, value in said.items():
            if role == "amount" and not one_way:  # what went out and what came in, in one column: whichever sum its person meant
                continue
            mine = [i for i in r.items if i.line < line and (i.kind == "plan" if role == "plan" else i.kind == "spent" and (role not in ("out", "in") or i.side == role))]
            out.append((line, role, abs(value), sum((i.value for i in mine), Decimal(0)), sum((i.value for i in mine if i.line > since), Decimal(0))))
        since = line
    return out


def view(b: Book, span: str, at: str) -> dict[str, Any]:
    plan, plan_of = planned(b, span, at)
    paid, left = spent(b, span, at)
    said = Counter(i.currency for _, _, i in [*plan, *paid] if i.currency)
    main = said.most_common(1)[0][0] if said else ""
    other: dict[str, dict[str, Any]] = {}
    groups: dict[str, dict[str, dict[str, Any]]] = {"out": {}, "in": {}}

    def of(i: Item) -> dict[str, Any] | None:
        if i.currency and i.currency != main:  # never added to the others
            o = other.setdefault(i.currency, {"currency": i.currency, "out": Decimal(0), "in": Decimal(0), "n": 0})
            if i.kind == "spent":
                o[i.side] += i.value
            o["n"] += 1
            return None
        return groups[i.side].setdefault(bare(i.category), {"category": i.category, "plan": None, "spent": Decimal(0), "at": None, "items": []})

    for n, r, i in plan:
        if g := of(i):
            g["plan"] = (g["plan"] or Decimal(0)) + i.value
            g["at"] = _where(n, i.line) if g["at"] is None and plan_of != "months" and plan_of != "sum" else g["at"]
    for n, _, i in paid:
        if g := of(i):
            g["spent"] += i.value
            if not i.summed:
                g["items"].append({**_where(n, i.line), "day": i.day.isoformat() if i.day else "", "month": i.month, "what": i.what, "category": i.category, "amount": num(i.value), "side": i.side})
    out: dict[str, Any] = {"span": span, "at": at, "currency": main, "plan_of": plan_of, "left": left, "others": [{**o, "out": num(o["out"]), "in": num(o["in"])} for o in other.values()]}
    for side, all_ in groups.items():
        first = [g for g in all_.values() if g["plan"] is not None]
        rest = sorted((g for g in all_.values() if g["plan"] is None), key=lambda g: -g["spent"])
        for g in all_.values():
            g["items"].sort(key=lambda x: (x["day"], x["path"], x["line"]), reverse=True)
        out[side] = [{**g, "plan": num(g["plan"]), "spent": num(g["spent"])} for g in [*first, *rest]]
    # what could not be read, or may have been meant otherwise, in the notes of this time
    mine = [(n, r) for n in b.notes for r in n.reads if r.kind != "none" and (any(within(span, at, i.month) for i in r.items) or within(span, at, r.when.month or (str(r.when.y) if r.when.y else "")) or not r.when.y and span != "all")]
    out["unread"] = [{**_where(n, u.line), "why": u.why, "text": u.text, "counted": u.counted} for n, r in mine for u in r.unread]
    out["unknown"] = [{**_where(n, r.table.head.line), "over": r.table.over[-1:], "broken": r.table.broken, "head": [money.plain(c) for c in r.table.head.cells], "rows": len(r.table.rows)} for n, r in mine if not r.kind]
    out["doubts"] = [{**_where(n, r.table.head.line), "role": r.doubt[0], "columns": [{"n": k, "name": money.plain(r.table.head.cells[k])} for k in r.doubt[1]]} for n, r in mine if r.doubt]
    out["sums"] = [{**_where(n, line), "said": num(value), "counted": num(real)} for n, r in mine if not any(u.why == "amount" for u in r.unread) for line, _, value, real, part in added(r) if value not in (real, part)]
    out["elsewhere"] = sum(bool(r.when.month) and i.month != r.when.month for n, r in mine if span == "month" and r.when.month == at for i in r.items if i.kind == "spent")
    out["tables"] = [{**_where(n, r.table.head.line), "kind": r.kind, "side": r.side, "over": r.table.over[-1:], "rows": len({i.line for i in r.items}), "flipped": "amount" in r.below,
                      "columns": [{"role": role, "name": money.plain(r.table.head.cells[k]) or str(k + 1)} for role, k in sorted(r.columns.items(), key=lambda x: x[1])]} for n, r in mine if r.kind]
    out["categories"] = categories(b)
    out["months"] = months(b, main)
    return out


def categories(b: Book) -> list[str]:
    """Every category of the book as it was first written, the planned ones first, then the ones most used."""
    names: dict[str, str] = {}
    used: Counter[str] = Counter()
    for kind in ("plan", "spent"):
        for _, _, i in b.items():
            if i.kind == kind and i.category:
                names.setdefault(bare(i.category), i.category)
                used[bare(i.category)] += 1 if kind == "spent" else 1000
    return [names[k] for k, _ in used.most_common()]


def months(b: Book, main: str) -> list[dict[str, Any]]:
    """Each month there is something of: planned, spent, and what came in."""
    every = sorted({i.month for _, _, i in b.items() if len(i.month) == 7})
    out = []
    for m in every:
        plan, _ = planned(b, "month", m)
        paid, _ = spent(b, "month", m)
        mine = lambda xs, side, c=main: sum((i.value for _, _, i in xs if i.side == side and i.currency in ("", c)), Decimal(0))  # noqa: E731
        out.append({"month": m, "plan": num(mine(plan, "out")) if plan else None, "spent": num(mine(paid, "out")), "in": num(mine(paid, "in"))})
    return out


# ── writing into the notes

@dataclass
class Entry:
    day: date
    category: str
    what: str
    value: Decimal
    side: str = "out"
    currency: str = ""


@dataclass
class Edits:
    """What one request did to the notes, so that it can be taken back."""
    v: Any
    done: dict[str, tuple[str | None, str]] = field(default_factory=dict)  # path -> (the text before, None: there was no note; the sha after)

    def edit(self, path: str, how: Callable[[str], str]) -> None:
        for n in range(TRIES):
            x = self.v.read(path)
            new = how(x["text"])
            if new == x["text"]:
                return
            try:
                got = self.v.write(path, new, x["sha256"])
            except ValueError as e:
                if getattr(e, "status", 0) == 412 and n < TRIES - 1:
                    continue
                raise
            self.done[path] = (self.done[path][0] if path in self.done else x["text"], got["sha256"])
            return

    def make(self, path: str, text: str) -> None:
        got = self.v.write(path, text, None)
        self.done[path] = (None, got["sha256"])

    def answer(self) -> dict[str, Any]:
        return {"notes": list(self.done), "undo": [{"path": p, "text": before, "sha256": after} for p, (before, after) in self.done.items()]}


def _again(text: str, path: str, today: date, like: Read) -> Read:
    """The same table in the text as it is now."""
    reads = money.read(text, path, today)
    same = [r for r in reads if r.table.head.cells == like.table.head.cells and r.table.over == like.table.over and r.kind == like.kind]
    if not same:
        raise BudgetError(412, t("그 사이 노트가 바뀌었습니다. 다시 열어 보세요."))
    return min(same, key=lambda r: abs(r.table.head.line - like.table.head.line))


def _column(r: Read, role: str) -> list[str]:
    """What stands in a column, for the form of what is written there."""
    k = r.columns.get(role)
    return [] if k is None else [x.cells[k] for x in r.table.rows if k < len(x.cells) and x.cells[k].strip()]


def _cells(r: Read, e: Entry) -> list[str]:
    """A row of this table that says it."""
    out = [""] * r.table.width

    def put(role: str, value: str) -> None:
        out[r.columns[role]] = value

    if "date" in r.columns:
        put("date", money.dated(_column(r, "date"), e.day))
    what = e.what
    if "category" in r.columns:
        put("category", e.category)
    elif e.category and "what" in r.columns:
        what = f"{what} #{re.sub(r'[^\w/-]+', '-', e.category)}".strip()
    elif e.category:
        raise BudgetError(409, t("이 표에는 분류를 적을 칸이 없습니다. 노트에서 칸을 하나 더한 뒤 적으세요."))
    if "what" in r.columns:
        put("what", what)
    elif what:
        raise BudgetError(409, t("이 표에는 내용을 적을 칸이 없습니다. 노트에서 칸을 하나 더한 뒤 적으세요."))
    if "side" in r.columns and (e.side == "in" or _column(r, "side")):
        said = next((s for s in reversed(_column(r, "side")) if money.side_of(money.plain(s)) == e.side), "")
        put("side", said or word("side", e.side, _lang(r)))
    role = e.side if e.side in r.columns else "amount" if "amount" in r.columns else next(x for x in ("out", "in") if x in r.columns)
    put(role, money.priced(_column(r, role), _signed(r, role, e), e.currency))
    return out


def _signed(r: Read, role: str, e: Entry) -> Decimal:
    """The amount with the sign this column gives it."""
    return -e.value if role in r.below and (role != "amount" or e.side == "out") else e.value


def _lang(r: Read) -> str:
    """The language a table is written in: its headings'."""
    return "ko" if re.search("[가-힣]", " ".join([*r.table.head.cells, *r.table.over])) else current()  # i18n: data


def _takes(r: Read, side: str) -> bool:
    """Whether what is written into this table can be told to be of this side."""
    return r.side == side or side in r.columns or "side" in r.columns or "amount" in r.below


def _target(b: Book, month: str, side: str) -> tuple[Noted, Read] | None:
    """The table a row of this month belongs in: the month's own, else one that has rows of it, else one that goes on over the months."""
    all_ = [(n, r) for n, r in b.tables("spent") if _takes(r, side) and any(x in r.columns for x in ("amount", side)) and "date" in r.columns]  # one with no column for the day would lose it
    good = lambda x: (x[1].side == side, "category" in x[1].columns, "state" not in x[1].columns, x[1].doubt is None)  # noqa: E731
    for some in ([x for x in all_ if x[1].when.month == month],
                 [x for x in all_ if not x[1].when.month and any(i.month == month for i in x[1].items)],
                 [x for x in all_ if x[1].when.m is None and x[1].when.y in (None, int(month[:4]))]):
        if some:
            return max(some, key=good)
    return None


def _sums(text: str, path: str, today: date, before: Read) -> str:
    """The rows that added up right do so again; one that did not is its person's."""
    had = added(before)
    for n, (_, _, value, whole, part) in enumerate(had):
        if value not in (whole, part):
            continue
        r = _again(text, path, today, before)
        now = added(r)
        if len(now) != len(had):  # the row that added up was the one taken off
            return text
        line, role, said, all_, since = now[n]
        real = all_ if value == whole else since
        if said != real:
            row = next(x for x in r.table.rows if x.line == line)
            had_ = row.cells[r.columns[role]]
            below = (money.amount(money.plain(had_)) or money.Amount(Decimal(0))).value < 0
            text = tables.change(text, r.table, row, {r.columns[role]: money.priced([had_], -real if below else real)})
    return text


def _put(text: str, path: str, today: date, like: Read, entries: list[Entry]) -> str:
    """With these in the table: by their days where it is by days, into the empty rows left at its end, before the row that adds it up."""
    r = _again(text, path, today, like)
    top, rows, sums = r.table.head.line + 2, r.table.rows, {line for line, _, _ in r.sums}
    full = [x for x in rows if any(money.plain(c) for c in x.cells) and x.line not in sums]
    empty = [x for x in rows if not any(money.plain(c) for c in x.cells) and (not full or x.line > full[-1].line)]
    days = {i.line: i.day for i in r.items if i.day}
    seen = [(x.line, days[x.line]) for x in full if x.line in days]
    falling = len({d for _, d in seen}) > 1 and all(a[1] >= b[1] for a, b in zip(seen, seen[1:], strict=False))
    rising = all(a[1] <= b[1] for a, b in zip(seen, seen[1:], strict=False))
    end = full[-1].line + 1 if full else top
    new: dict[int, list[list[str]]] = defaultdict(list)
    for e in sorted(entries, key=lambda e: e.day, reverse=falling):
        cells = _cells(r, e)
        if falling:
            new[next((line for line, d in seen if d <= e.day), end)].append(cells)
        elif rising and seen and e.day < seen[-1][1]:
            new[max((line + 1 for line, d in seen if d <= e.day), default=top)].append(cells)
        elif empty:
            at = empty.pop(0)
            text, end = tables.change(text, r.table, at, dict(enumerate(cells))), at.line + 1
        else:
            new[end].append(cells)
    return tables.put(text, r.table, new) if new else text


def _table(names: list[tuple[str, str]], rows: list[list[str]] = []) -> str:  # noqa: B006
    return "\n".join([f"| {' | '.join(n for n, _ in names)} |", f"| {' | '.join('---:' if a else '---' for _, a in names)} |", *(f"| {' | '.join(tables.cell(c) for c in r)} |" for r in rows)])


def _new(kind: str, side: str, lang: str, rows: list[list[str]] = [], level: int = 2) -> str:  # noqa: B006
    """A table of the site's own making, with its heading."""
    c = lambda role: word("column", role, lang)  # noqa: E731
    if kind == "plan":
        said = word("table", "plan", lang) if side == "out" else f"{word('side', 'in', lang)} {word('table', 'plan', lang)}"
        names = [(c("category"), ""), (c("amount"), "right")]
    else:
        said = word("table", "spent", lang) if side == "out" else word("side", "in", lang)
        names = [(c("date"), ""), (c("category"), ""), (c("what"), ""), (c("amount"), "right")]
    return f"{'#' * level} {said}\n\n{_table(names, rows)}\n"


def _join(text: str, more: str) -> str:
    end = "\r\n" if "\r\n" in text else "\n"
    return text.rstrip() + end * 2 + more.replace("\n", end) if text.strip() else more.replace("\n", end)


def _month_as(part: str, month: str, names: list[str]) -> str:
    """A note's or a folder's name, or a heading, with the month in it another."""
    got = money.when_in(part)
    if not got:
        return part
    y, m = month.split("-")
    out = part
    for k, (a, b) in sorted(got[1].items(), key=lambda x: -x[1][0]):
        old = part[a:b]
        if k == "y":
            new = y[-len(old):]
        elif k == "d":
            return part
        elif old.isdigit():
            two = old[0] == "0" or len(old) == 2 and part[b:b + 1].strip() != "월" and not any((w := money.when_in(x)) and "m" in w[1] and w[1]["m"][1] - w[1]["m"][0] == 1 for x in names)  # i18n: data
            new = m if two else str(int(m))
        else:
            whole = next(x for x, i in money._MONTHS.items() if i == int(m))
            new = whole if len(old) > 4 else whole[:3]
            new = new if old.islower() else new.upper() if old.isupper() else new.capitalize()
        out = out[:a] + new + out[b:]
    return out


def place(b: Book, month: str) -> str:
    """Where the note of a month is, or would be: called as the book's other months are."""
    at = [(w.month, n.path) for n in b.notes if (w := money.when_of(n.path)).month and not w.d]
    if mine := next((p for m, p in sorted(at) if m == month), None):
        return mine
    if at:
        last = max(at)[1]
        names = [p.removesuffix(NOTE).rpartition("/")[2] for _, p in at]
        folder, _, name = last.removesuffix(NOTE).rpartition("/")
        within_ = [_month_as(x, month, [x]) if TIMED.fullmatch(x) else x for x in folder.split("/") if x]
        return "/".join([*within_, _month_as(name, month, names)]) + NOTE
    return "/".join(x for x in (b.folder, month + NOTE) if x)


def _head(b: Book, path: str, month: str, lang: str) -> str:
    y, m = month.split("-")
    name = b.folder.rpartition("/")[2] or word("table", "plan", lang)
    return f"# {y}년 {int(m)}월 {name}\n" if lang == "ko" else f"# {date(int(y), int(m), 1):%B %Y} {name}\n"  # i18n: data (what is written into the note)


def begun(b: Book, month: str, lang: str) -> str:
    """What the note of a month begins with: the tables of the last month before it, with the columns and the words they have there, its
    plan as it was and nothing spent; where there is none, two tables of the site's own."""
    last = max((n for n in b.notes if (w := money.when_of(n.path)).month and not w.d and w.month < month and any(r.kind in ("plan", "spent") for r in n.reads)), key=lambda n: money.when_of(n.path).month, default=None)
    if last is None:
        return f"{_head(b, '', month, lang)}\n{_new('plan', 'out', lang)}\n{_new('spent', 'out', lang)}"
    lines, end = tables.lines_of(last.text), "\r" if "\r\n" in last.text else ""
    out: list[str] = []
    top = next((x for x in lines if x.startswith("# ")), None)
    out += [_month_as(top.rstrip("\r"), month, []) if top and money.when_in(top) else top.rstrip("\r") if top else _head(b, "", month, lang).strip(), ""]
    had: list[str] = []
    for r in last.reads:
        if r.kind not in ("plan", "spent") or "state" in r.columns:
            continue
        for line in range(r.table.head.line - 1, -1, -1):  # its headings, from the nearest up to the widest that was not said yet
            if m := tables.HEADING.match(lines[line].rstrip("\r")):
                if (h := lines[line].rstrip("\r")) != (top or "").rstrip("\r") and h not in had:
                    had.append(h)
                    out += [_month_as(h, month, []), ""]
                del m
                break
        else:
            line = -1
        if r.table.over and (cap := next((x.rstrip("\r") for x in reversed(lines[line + 1:r.table.head.line]) if x.strip()), "")) and r.table.over[-1] in cap and not cap.startswith("#"):
            out += [cap, ""]
        keep = [x.line for x in r.table.rows if r.kind == "plan"]
        out += [lines[x].rstrip("\r") for x in (r.table.head.line, r.table.head.line + 1, *keep)] + [""]
    text = "\n".join(out)
    old = [r for r in last.reads if r.kind in ("plan", "spent") and "state" not in r.columns]
    for n, was in enumerate(old):  # a column that was known by what stood in it alone says so itself, now that it is empty
        r = money.read(text, place(b, month), b.today)[n]
        lost = {k: role for role, k in was.columns.items() if r.columns.get(role) != k}
        if lost:
            text = tables.change(text, r.table, r.table.head, {k: _named(role, was.table.head.cells[k], _lang(was)) for k, role in lost.items()})
    fresh = Noted("", "", text, money.read(text, place(b, month), b.today))
    for r in fresh.reads:  # sums of what was spent beside the plan were last month's
        if "real" in r.columns:
            for x in r.table.rows:
                text = tables.change(text, r.table, x, {r.columns["real"]: ""})
    if not any(r.kind == "spent" for r in fresh.reads):
        text = _join(text, _new("spent", "out", lang))
    return (text.rstrip() + "\n").replace("\n", end + "\n") if end else text.rstrip() + "\n"


def write(b: Book, entries: list[Entry], lang: str) -> Edits:
    done = Edits(b.v)
    of: dict[tuple[str, str], list[Entry]] = defaultdict(list)
    for e in entries:
        of[f"{e.day:%Y-%m}", e.side].append(e)
    for (month, side), mine in sorted(of.items()):
        if (at := _target(b, month, side)) is None:
            path = place(b, month)
            made = b.v.taken(path)
            if not made:
                done.make(path, begun(b, month, lang))
            b.notes = [*(n for n in b.notes if n.path != path), note(b.v, path)]
            if (at := _target(b, month, side)) is None:
                done.edit(path, lambda text, s=side: _join(text, _new("spent", s, lang)))
                b.notes = [*(n for n in b.notes if n.path != path), note(b.v, path)]
                at = _target(b, month, side)
            if at is None:
                raise BudgetError(409, t("{path} 노트에 적을 표를 만들지 못했습니다. 노트를 열어 보세요.", path=path))
        n, r = at
        done.edit(n.path, lambda text, r=r, n=n, mine=mine: _sums(_put(text, n.path, b.today, r, mine), n.path, b.today, _again(text, n.path, b.today, r)))
        b.notes = [note(b.v, x.path) if x.path == n.path else x for x in b.notes]
    return done


def _line(text: str, line: int, was: str) -> int:
    """Where the row is now that stood there."""
    lines = [x.rstrip("\r") for x in tables.lines_of(text)]
    if 0 <= line < len(lines) and lines[line] == was:
        return line
    found = [i for i, x in enumerate(lines) if x == was]
    if len(found) != 1:
        raise BudgetError(412, t("그 사이 노트가 바뀌었습니다. 다시 열어 보세요."))
    return found[0]


def _of(text: str, path: str, today: date, line: int) -> tuple[Read, tables.Row]:
    for r in money.read(text, path, today):
        for x in r.table.rows:
            if x.line == line:
                return r, x
    raise BudgetError(412, t("그 사이 노트가 바뀌었습니다. 다시 열어 보세요."))


def _stand(text: str, path: str, today: date, line: int) -> str:
    """With its own day in the row after this one, where it had it from this one."""
    r, _ = _of(text, path, today, line)
    k = r.columns.get("date")
    after = next((x for x in r.table.rows if x.line == line + 1), None)
    if k is None or after is None or not any(c.strip() for c in after.cells) or money.plain(after.cells[k] if k < len(after.cells) else ""):
        return text
    day = next((i.day for i in r.items if i.line == after.line and i.day), None)
    return tables.change(text, r.table, after, {k: money.dated(_column(r, "date"), day)}) if day else text


def take_off(b: Book, path: str, line: int, was: str) -> Edits:
    done = Edits(b.v)

    def how(text: str) -> str:
        at = _line(text, line, was)
        r, _ = _of(text, path, b.today, at)
        return _sums(tables.drop(_stand(text, path, b.today, at), at), path, b.today, r)
    done.edit(path, how)
    return done


def change(b: Book, path: str, line: int, was: str, to: Entry, lang: str) -> Edits:
    n = next((x for x in b.notes if x.path == path), None)
    if n is None:
        raise BudgetError(404, t("그런 노트가 없습니다: {path}", path=path))
    at = _line(n.text, line, was)
    r, row = _of(n.text, path, b.today, at)
    old = next((i for i in r.items if i.line == at and i.kind == "spent"), None)
    if not _takes(r, to.side) or r.when.month and f"{to.day:%Y-%m}" != r.when.month and (old is None or f"{to.day:%Y-%m}" != old.month):  # it is another table's now
        done = take_off(b, path, line, was)
        more = write(book(b.v, b.folder, b.today, b.shared), [to], lang)
        for p, (before, after) in more.done.items():
            done.done[p] = (done.done[p][0] if p in done.done else before, after)
        return done
    done = Edits(b.v)

    def how(text: str) -> str:
        now = _line(text, line, was)
        text = _stand(text, path, b.today, now) if old is None or old.day != to.day else text
        r, row = _of(text, path, b.today, now)
        new = _cells(r, to)
        cells = {}
        for role, k in r.columns.items():
            had = row.cells[k] if k < len(row.cells) else ""
            same = {"date": old and old.day == to.day, "category": old and old.category == to.category, "what": old and old.what == to.what and old.category == to.category,
                    "amount": old and (old.value, old.side) == (to.value, to.side)}.get(role, False)
            if role in ("out", "in"):
                same = role != to.side and not money.plain(had) or role == to.side and old and (old.value, old.side) == (to.value, to.side)
            if role in ("state",) or same or role == "side" and money.side_of(money.plain(had)) == to.side:
                continue
            cells[k] = money.priced([had, *_column(r, role)][::-1] if had else _column(r, role), _signed(r, role, to), to.currency) if role in ("amount", to.side) else new[k]
        return _sums(tables.change(text, r.table, row, cells), path, b.today, r)
    done.edit(path, how)
    return done


def plan(b: Book, span: str, at: str, category: str, value: Decimal | None, side: str, lang: str) -> Edits:
    """What is planned for a category, in the plan that the page shows; None: it is planned no more."""
    done = Edits(b.v)
    had, of = planned(b, span, at)
    if of in ("months", "sum"):
        raise BudgetError(409, t("여러 달의 계획을 더한 것입니다. 달을 골라 그 달의 계획을 고치세요."))
    row = next(((n, r, i) for n, r, i in had if i.side == side and bare(i.category) == bare(category)), None)
    if row:
        n, r, i = row
        was = tables.lines_of(n.text)[i.line].rstrip("\r")
        if value is None:
            return take_off(b, n.path, i.line, was)

        def how(text: str) -> str:
            r, x = _of(text, n.path, b.today, _line(text, i.line, was))
            return _sums(tables.change(text, r.table, x, {r.columns["plan"]: money.priced([*_column(r, "plan"), x.cells[r.columns["plan"]]], value)}), n.path, b.today, r)
        done.edit(n.path, how)
        return done
    if value is None:
        return done
    mine = {id(r) for _, r, _ in had}
    said = lambda r: r.when.month or (str(r.when.y) if r.when.y else "")  # noqa: E731
    where = [(n, r) for n, r in b.tables("plan") if (id(r) in mine or not had and said(r) == (at if span == "month" else at[:4] if span == "year" else "")) and (r.side == side or "side" in r.columns)]
    if not where:
        if span != "month":
            raise BudgetError(409, t("이 기간의 계획을 적을 표가 없습니다. 달을 골라 적거나, 노트에 계획의 표를 만드세요."))
        path = place(b, at)
        if not b.v.taken(path):
            done.make(path, begun(b, at, lang))
        fresh = note(b.v, path)
        where = [(fresh, r) for r in fresh.reads if r.kind == "plan" and r.side == side]
        if where and any(bare(i.category) == bare(category) for i in where[0][1].items):  # it came with the last month's plan
            more = plan(book(b.v, b.folder, b.today, b.shared), span, at, category, value, side, lang)
            done.done[path] = (done.done[path][0] if path in done.done else more.done[path][0], more.done[path][1]) if path in more.done else done.done[path]
            return done
        if not where:
            def table(text: str) -> str:
                first = next((r for r in money.read(text, path, b.today) if r.kind == "spent"), None)
                new = _new("plan", side, lang)
                if first is None:
                    return _join(text, new)
                lines = tables.lines_of(text)
                up = next((i for i in range(first.table.head.line, -1, -1) if tables.HEADING.match(lines[i].rstrip("\r"))), first.table.head.line)
                end = "\r" if lines[0].endswith("\r") else ""
                return "\n".join([*lines[:up], *(x + end for x in new.split("\n")), *lines[up:]])
            done.edit(path, table)
            fresh = note(b.v, path)
            where = [(fresh, r) for r in fresh.reads if r.kind == "plan" and r.side == side]
    n, like = where[0]

    def add(text: str) -> str:
        r = _again(text, n.path, b.today, like)
        cells = [""] * r.table.width
        cells[r.columns["category"]], cells[r.columns["plan"]] = category, money.priced(_column(r, "plan"), value)
        if "side" in r.columns:
            cells[r.columns["side"]] = word("side", side, _lang(r))
        sums = {line for line, _, _ in r.sums}
        full = [x for x in r.table.rows if any(money.plain(c) for c in x.cells) and x.line not in sums]
        empty = next((x for x in r.table.rows if not any(money.plain(c) for c in x.cells)), None)
        if empty is not None:
            return _sums(tables.change(text, r.table, empty, dict(enumerate(cells))), n.path, b.today, r)
        return _sums(tables.put(text, r.table, {full[-1].line + 1 if full else r.table.head.line + 2: [cells]}), n.path, b.today, r)
    done.edit(n.path, add)
    return done


def _named(role: str, had: str, lang: str) -> str:
    """A column's heading with the usual word for it before its own."""
    return f"{word('column', role, lang)} ({had})" if had else word("column", role, lang)


def say(b: Book, path: str, line: int, was: str, column: int | None, role: str, lang: str) -> Edits:
    """What a table is, or a column of it, written into the note: a heading over it, or the usual word before the column's own."""
    done = Edits(b.v)

    def how(text: str) -> str:
        at = _line(text, line, was)
        r = next((r for r in money.read(text, path, b.today) if r.table.head.line == at), None)
        if r is None:
            raise BudgetError(412, t("그 사이 노트가 바뀌었습니다. 다시 열어 보세요."))
        ko = _lang(r) if re.search("[가-힣]", text) else lang  # i18n: data
        if column is None:
            lines = tables.lines_of(text)
            end = "\r" if lines[0].endswith("\r") else ""
            level = next((len(m[1]) for i in range(at, -1, -1) if (m := tables.HEADING.match(lines[i].rstrip("\r")))), 1)
            blank = [end] if at and lines[at - 1].strip() else []
            return "\n".join([*lines[:at], *blank, f"{'#' * min(6, level + 1)} {word('table', role, ko)}{end}", end, *lines[at:]])
        if not 0 <= column < r.table.width:
            raise BudgetError(400, t("그런 칸이 없습니다."))
        return tables.change(text, r.table, r.table.head, {column: _named(role, r.table.head.cells[column], ko)})
    done.edit(path, how)
    return done


# ── reading what is typed or pasted

def guess(b: Book) -> Callable[[str], str]:
    """The category that was given before to what is called the same, or begins with the same word: the last one."""
    whole: dict[str, str] = {}
    first: dict[str, str] = {}
    for _, _, i in sorted(b.items(), key=lambda x: (x[2].day or date.min)):
        if i.kind == "spent" and i.category and i.what:
            whole[bare(i.what)] = i.category
            if len(w := bare(i.what.split()[0])) > 1:
                first[w] = i.category
    return lambda what: whole.get(bare(what)) or (first.get(bare(what.split()[0]), "") if what.split() else "")


def reading(b: Book, text: str, take: int | None = None) -> dict[str, Any]:
    names = categories(b)
    lines, by = money.pasted(text, b.today, names, take)
    has = {bare(c) for c in names}
    known, last = guess(b), Counter((i.day, i.value, i.side) for _, _, i in b.items() if i.kind == "spent" and i.day)
    names = defaultdict(list)
    for _, _, i in b.items():
        if i.kind == "spent" and i.day:
            names[i.day, i.value, i.side].append(bare(i.what))
    rows = []
    for x in lines[:ROWS]:
        category = x.category or known(x.what)
        key = (x.day, x.value, x.side)
        same = bool(last[key]) and x.value is not None and any(not w or not bare(x.what) or w in bare(x.what) or bare(x.what) in w for w in names[key])
        rows.append({"day": x.day.isoformat() if x.day else "", "category": category, "guessed": bool(category and not x.category), "what": x.what, "amount": num(x.value), "side": x.side,
                     "currency": x.currency, "why": x.why, "text": x.text, "there": same, "fresh": bool(category) and bare(category) not in has})
    return {"rows": rows, "more": max(0, len(lines) - ROWS), "columns": None if by is None else [{"role": role, "name": money.plain(by.table.head.cells[k]) or str(k + 1)} for role, k in sorted(by.columns.items(), key=lambda x: x[1])],
            "doubt": None if by is None or by.doubt is None else {"role": by.doubt[0], "columns": [{"n": k, "name": money.plain(by.table.head.cells[k]) or str(k + 1)} for k in by.doubt[1]]}}


# ── the service

def mount(app: FastAPI, reach: Reach) -> None:
    @app.exception_handler(BudgetError)
    async def budget_error(request: Request, e: BudgetError):  # noqa: ANN202
        return JSONResponse({"error": e.message}, status_code=e.status)

    def day(said: object) -> date:
        try:
            return date.fromisoformat(str(said or ""))
        except ValueError as e:
            raise BudgetError(400, t("날은 2026-12-30 처럼 적습니다.")) from e

    def amount(said: object) -> Decimal:
        try:
            v = said if isinstance(said, int | float) and not isinstance(said, bool) else None
            out = Decimal(str(v)) if v is not None else (money.amount(str(said)) or money.Amount(Decimal("NaN"))).value
        except InvalidOperation as e:
            raise BudgetError(400, t("금액을 읽지 못했습니다.")) from e
        if not out.is_finite() or abs(out) >= money.MOST:
            raise BudgetError(400, t("금액을 읽지 못했습니다."))
        return out

    def word_of(said: object, most: int = 200) -> str:
        return re.sub(r"\s+", " ", str(said or "")).strip()[:most]

    def side_of(said: object) -> str:
        return "in" if said == "in" else "out"

    def open_(uid: str, d: dict[str, Any] | Any) -> Book:
        rec = reach.reachable(uid).get(str(d.get("vault") or ""))
        if rec is None:
            raise BudgetError(404, t("그런 볼트가 없습니다."))
        folder = str(d.get("folder") or "").strip().strip("/")
        if any(x.startswith(".") or not x for x in folder.split("/")) and folder:
            raise BudgetError(400, t("폴더의 이름은 점으로 시작하지 않습니다."))
        return book(reach.opened(uid, rec.id), folder, day(d.get("today")), reach.shared(rec))

    def path_of(b: Book, said: object) -> str:
        """A note of this book: nothing else of the vault is written from here."""
        path = str(said or "")
        if path not in {n.path for n in b.notes}:
            raise BudgetError(404, t("그런 노트가 없습니다: {path}", path=path))
        return path

    async def work(request: Request, how: Callable[[Book, dict[str, Any]], dict[str, Any]], status: int = 200) -> JSONResponse:
        uid = reach.gate(request)
        d = await reach.body_of(request)
        return JSONResponse(await anyio.to_thread.run_sync(lambda: how(open_(uid, d), d)), status)

    @app.get(f"{PREFIX}/books")
    def books(request: Request):
        uid = reach.gate(request)
        there, out = reach.reachable(uid), []
        for rec in there.values():
            of: dict[str, dict[str, Any]] = {}
            for path, says in noted(reach.opened(uid, rec.id)).items():
                b = of.setdefault(folder_of(path), {"months": set(), "notes": 0, "kinds": set()})
                b["notes"] += 1
                b["kinds"] |= {k for k, _ in says if k}
                b["months"] |= {m for k, m in says if k and m}
            out += [{"id": f"{rec.id}/{f}", "name": f.rpartition("/")[2] or reach.called(rec), "vault": rec.id, "in": reach.called(rec), "shared": reach.shared(rec), "folder": f, "notes": b["notes"], "months": len(b["months"]), "last": max(b["months"], default="")}
                    for f, b in of.items() if b["kinds"]]
        out.sort(key=lambda b: (b["shared"], -b["months"], b["folder"]))
        for b in out:  # two that are called the same say whose they are
            if sum(x["name"] == b["name"] for x in out) > 1:
                b["label"] = f"{b['name']} · {b['in']}"
        for b in out:
            b["label"] = b.get("label", b["name"])
        return {"books": out, "vaults": [{"id": r.id, "name": reach.called(r), "shared": reach.shared(r)} for r in there.values()], "folder": FOLDER.get(current(), FOLDER["en"])}

    @app.get(f"{PREFIX}/book")
    def one(request: Request):
        uid, q = reach.gate(request), request.query_params
        b = open_(uid, q)
        span = q.get("span") if q.get("span") in ("month", "year", "all") else b.span()
        at = q.get("at") if MONTH.fullmatch(q.get("at", "")) else f"{b.today:%Y-%m}"
        path = place(b, at)
        return {"vault": q["vault"], "folder": b.folder, "opens": b.span(), "note": {"path": path, "there": b.v.taken(path)}, **view(b, span, at)}

    @app.post(f"{PREFIX}/read")
    async def read_(request: Request):
        return await work(request, lambda b, d: reading(b, str(d.get("text") or "")[:PASTE], d["take"] if isinstance(d.get("take"), int) else None))

    @app.post(f"{PREFIX}/rows")
    async def rows(request: Request):
        def how(b: Book, d: dict[str, Any]) -> dict[str, Any]:
            said = d.get("rows")
            if not isinstance(said, list) or not 0 < len(said) <= ROWS or not all(isinstance(x, dict) for x in said):
                raise BudgetError(400, t("적을 것을 1개에서 {n}개까지 주세요.", n=ROWS))
            return write(b, [Entry(day(x.get("day")), word_of(x.get("category"), 80), word_of(x.get("what")), amount(x.get("amount")), side_of(x.get("side")), str(x.get("currency") or "")[:3]) for x in said], current()).answer()
        return await work(request, how, 201)

    @app.patch(f"{PREFIX}/rows")
    async def change_(request: Request):
        def how(b: Book, d: dict[str, Any]) -> dict[str, Any]:
            x = d.get("to") if isinstance(d.get("to"), dict) else {}
            to = Entry(day(x.get("day")), word_of(x.get("category"), 80), word_of(x.get("what")), amount(x.get("amount")), side_of(x.get("side")))
            return change(b, path_of(b, d.get("path")), int(d.get("line") or 0), str(d.get("was") or ""), to, current()).answer()
        return await work(request, how)

    @app.post(f"{PREFIX}/off")
    async def off_(request: Request):
        return await work(request, lambda b, d: take_off(b, path_of(b, d.get("path")), int(d.get("line") or 0), str(d.get("was") or "")).answer())

    @app.put(f"{PREFIX}/plan")
    async def plan_(request: Request):
        def how(b: Book, d: dict[str, Any]) -> dict[str, Any]:
            name, at = word_of(d.get("category"), 80), str(d.get("at") or "")
            if not name or not MONTH.fullmatch(at):
                raise BudgetError(400, t("분류의 이름을 적으세요."))
            return plan(b, d.get("span") if d.get("span") in ("year", "all") else "month", at, name, None if d.get("amount") is None else amount(d["amount"]), side_of(d.get("side")), current()).answer()
        return await work(request, how)

    @app.post(f"{PREFIX}/month")
    async def month_(request: Request):
        def how(b: Book, d: dict[str, Any]) -> dict[str, Any]:
            at = str(d.get("at") or "")
            if not MONTH.fullmatch(at):
                raise BudgetError(400, t("달은 2026-12 처럼 적습니다."))
            path, done = place(b, at), Edits(b.v)
            if b.v.taken(path):
                raise BudgetError(409, t("이미 있는 노트입니다: {path}", path=path))
            done.make(path, begun(b, at, current()))
            return done.answer()
        return await work(request, how, 201)

    @app.post(f"{PREFIX}/say")
    async def say_(request: Request):
        def how(b: Book, d: dict[str, Any]) -> dict[str, Any]:
            column, role = d.get("column"), str(d.get("role") or "")
            if role not in (("plan", "spent") if column is None else tuple(money.words()["column"])) or not isinstance(column, int | None):
                raise BudgetError(400, t("그런 칸이 없습니다."))
            return say(b, path_of(b, d.get("path")), int(d.get("line") or 0), str(d.get("was") or ""), column, role, current()).answer()
        return await work(request, how)

    @app.post(f"{PREFIX}/undo")
    async def undo(request: Request):
        def how(b: Book, d: dict[str, Any]) -> dict[str, Any]:
            files = d.get("undo")
            if not isinstance(files, list) or not all(isinstance(x, dict) and isinstance(x.get("text"), str | None) for x in files):
                raise BudgetError(400, t("되돌릴 것이 없습니다."))
            for x in files:
                path = path_of(b, x.get("path"))
                if b.v.read(path)["sha256"] != x.get("sha256"):
                    raise BudgetError(412, t("그 사이 노트가 바뀌어 되돌리지 않았습니다: {path}", path=path))
            for x in files:
                if x["text"] is None:
                    b.v.trash(x["path"])
                else:
                    b.v.write(x["path"], x["text"], x["sha256"])
            return {"notes": [x["path"] for x in files]}
        return await work(request, how)


FOLDER = {"ko": "가계부", "en": "Budget"}  # i18n: data (the folder a first book is offered)
