"""What the tables of a note say of money: which of them is a plan and which is what was spent, which column holds the day, the
category, the words and the amount, and what each row comes to (docs/budget.md §2).

Nobody declares anything in the note. A column is known by its heading (given/money-tables.toml) and by what stands in it, taken
together over the whole table, so columns may stand in any order, be called as a bank calls them, or have no heading at all. What a
table is, is read from the heading right over it, then from its columns, then from what stands further out. What cannot be told is
never passed over in silence: a row that could not be read says why, and a column that was taken where another might have been meant
says so (`doubt`).

Amounts are added in decimals. Two currencies are never added to one another."""

from __future__ import annotations

import csv
import io
import re
import tomllib
import unicodedata
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from functools import cache, lru_cache
from pathlib import Path

from . import tables
from .tables import Row, Table

GIVEN = Path(__file__).parent / "given" / "money-tables.toml"
MOST = Decimal(10) ** 15  # past this a number is no amount
KEPT = 20_000  # cells remembered: the same day, amount and category stand in a table many times over
FEW = 8  # rows from which on it tells that no two of them are called the same
LONG = 500  # letters of a line that may be one thing spent
EXACT, ENDS, HAS, MAYBE, HINT = 6.0, 4.5, 4.0, 3.0, 1.5  # how much a heading says of what its column is
NUMBERS = ("amount", "out", "in", "plan", "real")
ROLES = {"spent": ("date", "category", "what", "amount", "out", "in", "side", "state"), "plan": ("category", "plan", "real", "side", "date")}


@cache
def words() -> dict:
    return tomllib.loads(GIVEN.read_text(encoding="utf-8"))


def word(part: str, name: str, lang: str) -> str:
    """What the site itself writes for it."""
    said = words()[part][name]
    return (said.get(lang) or said["en"])[0]


# ── what stands in a cell

_LINK = re.compile(r"!?\[\[([^\[\]|]*?)(?:\\?\|([^\[\]]*))?\]\]")
_AWAY = re.compile(r"!?\[([^\[\]]*)\]\([^()]*\)")
_MARK = re.compile(r"\*\*|__|~~|==|`")
_ONE = re.compile(r"^([*_])(.+)\1$")
_ESC = re.compile(r"\\([\\|*_~`#\[\]()<>$.!+-])")


def nfkc(s: str) -> str:
    return unicodedata.normalize("NFKC", s).replace("\u2212", "-").replace("\u2013", "-").replace("\u00a0", " ")


@lru_cache(KEPT)
def plain(cell: str) -> str:
    """The words of a cell without their markdown."""
    s = _LINK.sub(lambda m: m[2] or m[1].rpartition("/")[2], cell)
    s = _AWAY.sub(r"\1", s)
    s = _MARK.sub("", re.sub(r"<br\s*/?>", " ", s))
    s = _ONE.sub(r"\2", s.strip())
    return _ESC.sub(r"\1", s).strip()


def struck(cell: str) -> bool:
    return bool(re.fullmatch(r"~~[^~]+~~", cell.strip()))


@lru_cache(KEPT)
def bare(name: str) -> str:
    """A name as it is compared: without case, blanks, marks, and what it has in brackets."""
    s = re.sub(r"[(\[{][^()\[\]{}]*[)\]}]", "", nfkc(name)).casefold()
    return re.sub(r"[^\w₩$€¥£/]", "", s)


def _tokens(name: str) -> set[str]:
    return set(re.findall(r"[a-z]+", re.sub(r"[(\[{][^()\[\]{}]*[)\]}]", "", nfkc(name)).casefold()))


def _says(name: str, said: Iterable[str]) -> float:
    """How much of `said` a name is: EXACT, ENDS or HAS; 0: nothing."""
    at, tokens, best = bare(name), _tokens(name), 0.0
    if not at:
        return 0.0
    for w in said:
        k = bare(w)
        if at == k:
            return EXACT
        if k.isascii():
            if tokens and _tokens(w) and _tokens(w) <= tokens:
                best = max(best, HAS)
        elif len(k) > 1 and k in at:
            best = max(best, ENDS if at.endswith(k) else HAS)
    return best


@lru_cache(KEPT)
def named(role: str, name: str) -> float:
    """How much a column's heading says that it is this."""
    w = words()["column"][role]
    strong = _says(name, (*w["ko"], *w["en"]))
    weak = _says(name, w.get("maybe", ()))
    return max(strong, MAYBE if weak == EXACT else HINT if weak else 0.0)


@cache
def _bares(part: str, name: str) -> frozenset[str]:
    return frozenset(bare(w) for lang in words()[part][name].values() for w in lang)


def is_word(part: str, name: str, value: str) -> bool:
    at = bare(value)
    return bool(at) and at in _bares(part, name)


@lru_cache(KEPT)
def _last(part: str, names: tuple[str, ...], text: str) -> str:
    """Which of these a line of words is about: the one said last, as 지출 계획 is a plan and 예산 집행 is not."""
    s, at, best = nfkc(text).casefold(), (-1, 0), ""
    for name in names:
        for lang in words()[part][name].values():
            for w in lang:
                k = nfkc(w).casefold()
                if len(k) < 2 or k.isascii() and len(k) < 4 and k != s.strip():  # In and Out are in any line of English
                    continue
                i = max((m.start() for m in re.finditer(rf"\b{re.escape(k)}\b", s)), default=-1) if k.isascii() else s.rfind(k)
                if i >= 0 and (i + len(k), len(k)) > at:
                    at, best = (i + len(k), len(k)), name
    return best


# ── amounts

@dataclass(frozen=True)
class Amount:
    value: Decimal
    currency: str = ""


def _currencies() -> str:
    return "|".join(re.escape(s) for s in sorted((s for x in words()["currency"].values() for s in x), key=len, reverse=True))


@cache
def _amount() -> re.Pattern[str]:
    cur = _currencies()
    return re.compile(rf"(?P<open>\()?\s*(?P<s1>[-+△▲])?\s*(?P<c1>{cur})?\s*(?P<s2>[-+△▲])?\s*(?P<n>[\d.,' ]*\d[\d.,' ]*k?|[\d.,' 억만천백]*[억만천백][\d.,' 억만천백]*)\s*(?P<c2>{cur})?\s*(?P<s3>[-+])?\s*(?(open)\))", re.I)  # i18n: data


@cache
def currency_of(sign: str) -> str:
    return next((k for k, v in words()["currency"].items() if sign.casefold() in v), "")


def number(s: str) -> Decimal | None:
    """12,000 · 12 000 · 1.234,56 · 12.5 · 12.000 (money has two decimals at most: those are thousands) · 3만 5천 · 12k"""
    s = s.strip().replace("'", ",")
    if re.search("[억만천백]", s):  # i18n: data
        return _korean(s)
    k = 1000 if s[-1:] in "kK" else 1
    s = s.rstrip("kK").strip()
    if re.fullmatch(r"\d{1,3}(?: \d{3})+(?:[.,]\d{1,2})?", s):
        s = s.replace(" ", "")
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d{1,2})?|\.\d{1,2}", s) or k > 1 and re.fullmatch(r"\d+\.\d+", s):
        s = s.replace(",", "")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+,\d{1,2}", s):
        s = s.replace(".", "").replace(",", ".")
    else:
        return None
    try:
        out = Decimal(s) * k
    except InvalidOperation:
        return None
    return out if out < MOST else None


def _korean(s: str) -> Decimal | None:
    total, rest = Decimal(0), s.replace(" ", "")
    for unit, much in (("억", 10**8), ("만", 10**4)):  # i18n: data
        head, found, tail = rest.partition(unit)
        if found:
            part = _small(head) if head else Decimal(1)
            if part is None:
                return None
            total, rest = total + part * much, tail
    last = _small(rest) if rest else Decimal(0)
    return total + last if last is not None and total + last < MOST else None


def _small(s: str) -> Decimal | None:
    total = Decimal(0)
    for unit, much in (("천", 1000), ("백", 100)):  # i18n: data
        head, found, tail = s.partition(unit)
        if found:
            part = number(head) if head else Decimal(1)
            if part is None:
                return None
            total, s = total + part * much, tail
    if not s:
        return total
    n = number(s) if not re.search("[억만천백]", s) else None  # i18n: data
    return total + n if n is not None else None


@lru_cache(KEPT)
def amount(text: str) -> Amount | None:
    m = _amount().fullmatch(nfkc(text).strip())
    if not m or (m["c1"] and m["c2"] and (m["c1"] == m["c2"] or currency_of(m["c1"]) != currency_of(m["c2"]))):  # $-1$ is mathematics
        return None
    n = number(m["n"])
    if n is None:
        return None
    below = bool(m["open"]) != any(s and s in "-△▲" for s in (m["s1"], m["s2"], m["s3"]))
    return Amount(-n if below else n, currency_of(m["c1"] or m["c2"] or ""))


def currency_in(name: str) -> str:
    """The currency a heading says in its brackets or beside its name: 금액(원), Amount USD."""
    s = nfkc(name).casefold()
    for part in [*re.findall(r"[(\[]([^()\[\]]*)[)\]]", s), *re.split(r"[\s/·]+", s)]:
        if got := currency_of(part.strip()):
            return got
    return ""


# ── days

_MONTHS = {m: i % 12 + 1 for i, m in enumerate("january february march april may june july august september october november december".split())}
_MONTHS |= {k[:3]: v for k, v in _MONTHS.items()} | {"sept": 9}
_KO, _EN = "월화수목금토일", ("mon", "tue", "wed", "thu", "fri", "sat", "sun")  # i18n: data
_WD = r"(?:[\s,]*\(?\s*(?P<w{n}>[월화수목금토일](?:요일)?|(?:mon|tue|wed|thu|fri|sat|sun)[a-z]{{0,6}})\.?\s*\)?,?)?"  # i18n: data
_TM = r"(?P<t>[\sT]+(?:오전|오후|am|pm)?\s*\d{1,2}:\d{2}(?::\d{2})?(?:\s*[ap]m)?)?"  # i18n: data
_FORMS = [(name, re.compile(rf"{_WD.format(n=1)}\s*{body}{_WD.format(n=2)}{_TM}\s*", re.I)) for name, body in (
    ("ymd", r"(?P<y>\d{4})\s*[-./년]\s*(?P<m>\d{1,2})\s*[-./월]\s*(?P<d>\d{1,2})\s*[일.]?"),  # i18n: data
    ("aby", r"(?P<a>\d{1,2})[-./](?P<b>\d{1,2})[-./](?P<y>\d{4})"),
    ("abc", r"'?(?P<a>\d{1,2})\s*[-./년]\s*(?P<b>\d{1,2})\s*[-./월]\s*(?P<c>\d{1,2})\s*[일.]?"),  # i18n: data
    ("whole", r"(?P<y>20\d\d)(?P<m>\d\d)(?P<d>\d\d)(?:\d{4}|\d{6})?"),
    ("md", r"(?P<m>\d{1,2})\s*월\s*(?P<d>\d{1,2})\s*일?"),  # i18n: data
    ("ab", r"(?P<a>\d{1,2})\s*[-/.]\s*(?P<b>\d{1,2})\.?"),
    ("mon", r"(?P<n>[a-z]{3,9})\.?\s+(?P<d>\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(?P<y>\d{4}))?"),
    ("dmon", r"(?P<d>\d{1,2})(?:st|nd|rd|th)?[\s-]+(?P<n>[a-z]{3,9})\.?(?:,?[\s-]+(?P<y>\d{4}))?"),
    ("d", r"(?P<d>\d{1,2})\s*일?"))]  # i18n: data


@dataclass(frozen=True)
class Day:
    """A day as it was written: the parts that were said, and where each stands in the words."""
    y: int | None
    m: int | None
    d: int
    text: str
    at: tuple[tuple[str, int, int], ...]
    swap: bool = False  # a/b, which either way round is a day


def _valid(y: int | None, m: int | None, d: int) -> bool:
    try:
        date(y or 2024, m or 1, d)
        return True
    except ValueError:
        return False


@lru_cache(KEPT)
def day_of(text: str, order: str = "md", lone: bool = False, year: int | None = None) -> Day | None:
    """`order`: which of 3/4 is the month. `lone`: a number alone is a day of the month (3일 is one anywhere). `year`: the one that is about, which tells
    26/12/03 from 12/03/26."""
    s = nfkc(text).strip()
    for name, form in _FORMS:
        if name == "d" and not lone and "일" not in s or not (m := form.fullmatch(s)):  # i18n: data
            continue
        at = {k: m.span(k) for k in m.groupdict() if m[k] is not None}
        got = {k: int(m[k]) for k in at if k in "ymdabc"}
        swap = False
        if name in ("mon", "dmon"):
            got["m"] = _MONTHS.get(m["n"].casefold(), 0)
            at["m"] = at.pop("n")
        if name == "abc":
            yy = (year or 0) % 100
            if len(m["a"]) == 2 and (got["a"] == yy or got["c"] != yy):
                names = {"a": "y", "b": "m", "c": "d"}
            else:
                names = {"a": "m", "b": "d", "c": "y"} if order == "md" and got["a"] <= 12 else {"a": "d", "b": "m", "c": "y"}
            got, at = {n: got[k] for k, n in names.items()}, {**{k: v for k, v in at.items() if k not in "abc"}, **{n: at[k] for k, n in names.items()}}
            got["y"] += 2000
        elif "a" in got:
            swap = got["a"] <= 12 and got["b"] <= 12
            one, two = ("m", "d") if got["a"] <= 12 and (order == "md" or got["b"] > 12) else ("d", "m")
            got[one], got[two], at[one], at[two] = got.pop("a"), got.pop("b"), at.pop("a"), at.pop("b")
        y, mo, d = got.get("y"), got.get("m"), got["d"]
        if mo == 0 or not _valid(y, mo, d) or y is not None and not 1990 <= y <= 2100:
            continue
        return Day(y, mo, d, s, tuple((k, *v) for k, v in at.items() if k in ("y", "m", "d", "w1", "w2", "t")), swap)
    return None


@dataclass(frozen=True)
class When:
    """The time a note, or a part of it, is about, as far as it says."""
    y: int | None = None
    m: int | None = None
    d: int | None = None

    @property
    def month(self) -> str:
        return f"{self.y:04}-{self.m:02}" if self.y and self.m else ""


_IN = [(name, re.compile(p, re.I)) for name, p in (
    ("ymd", r"(?<!\d)(?P<y>20\d\d)\s*[-._/년]\s*(?P<m>1[0-2]|0?[1-9])\s*[-._/월]\s*(?P<d>3[01]|[12]\d|0?[1-9])(?!\d)"),  # i18n: data
    ("whole", r"(?<!\d)(?P<y>20\d\d)(?P<m>1[0-2]|0[1-9])(?P<d>3[01]|[12]\d|0[1-9])(?!\d)"),
    ("ym", r"(?<!\d)(?P<y>20\d\d)\s*[-._/년]?\s*(?P<m>1[0-2]|0?[1-9])(?:\s*월|(?![\d월일]))"),  # i18n: data
    ("yym", r"(?<!\d)(?P<y>\d\d)년\s*(?P<m>1[0-2]|0?[1-9])\s*월"),  # i18n: data
    ("mon", rf"\b(?P<n>{'|'.join(sorted(_MONTHS, key=len, reverse=True))})\b\.?,?\s*(?P<y>20\d\d)?"),
    ("md", r"(?<!\d)(?P<m>1[0-2]|0?[1-9])\s*월\s*(?P<d>3[01]|[12]\d|0?[1-9])\s*일"),  # i18n: data
    ("m", r"(?<!\d)(?P<m>1[0-2]|0?[1-9])\s*월"),  # i18n: data
    ("y", r"(?<!\d)(?P<y>20\d\d)(?!\d)"))]
_YEAR_BEFORE = re.compile(r"(?<!\d)(20\d\d)\s*$")


def when_in(text: str) -> tuple[When, dict[str, tuple[int, int]]] | None:
    """The time a name or a heading says, and where in it each part stands."""
    s = unicodedata.normalize("NFC", text)
    for name, form in _IN:
        for m in form.finditer(s):
            at = {k: m.span(k) for k in m.groupdict() if m[k] is not None}
            if name == "mon":
                if m["n"].casefold() == "may" and m["n"] != "May":
                    continue
                y = int(m["y"]) if m["y"] else None
                if y is None and (b := _YEAR_BEFORE.search(s[:m.start()])):
                    y, at["y"] = int(b[1]), b.span(1)
                at["m"] = at.pop("n")
                return When(y, _MONTHS[m["n"].casefold()]), at
            got = {k: int(m[k]) for k in at}
            if name == "yym":
                got["y"] += 2000
            return When(got.get("y"), got.get("m"), got.get("d")), at
    return None


def when_of(path: str, over: Iterable[str] = ()) -> When:
    """What a table is about in time: its note's folders and name, then the headings over it, the nearest having the last word."""
    out = When()
    for part in [*path.removesuffix(".md").split("/"), *over]:
        if got := when_in(part):
            w = got[0]
            out = When(w.y or out.y, w.m, w.d) if w.m else When(w.y)
    return out


def full(day: Day, about: When, today: date) -> date | None:
    """The whole day of one that may lack its year or its month."""
    m = day.m or about.m
    if not m:
        return None
    y = day.y or about.y
    if y is None:  # the last one there was, or one about to be
        y = today.year if (m, day.d) <= ((today + timedelta(days=31)).month, 31) or today.month == 12 else today.year - 1
    try:
        return date(y, m, day.d)
    except ValueError:
        return None


# ── which column is what

@dataclass
class Column:
    name: str
    said: list[str]  # what stands in it, empty cells left out
    days: float = 0.0  # shares of what stands in it
    sums: float = 0.0
    marked: bool = False  # some amount in it says its currency, or its heading does
    side: float = 0.0


def _columns(names: list[str], rows: list[list[str]]) -> list[Column]:
    out = []
    for i, name in enumerate(names):
        said = [s for r in rows if i < len(r) and (s := plain(r[i])) and not is_word("row", "sum", s)]
        c, n = Column(plain(name), said), len(said) or 1
        lone = named("date", c.name) > 0
        got = [amount(s) for s in said]
        c.days = sum(day_of(s, lone=lone) is not None or _relative(s) is not None for s in said) / n
        c.sums = sum(g is not None or s in ("-", "–", "—") for g, s in zip(got, said, strict=True)) / n
        c.marked = any(g and g.currency for g in got) or bool(currency_in(c.name))
        c.side = sum(side_of(s) != "" for s in said) / n
        out.append(c)
    return out


def side_of(s: str) -> str:
    return next((x for x in ("in", "out") if is_word("side", x, s)), "")


def _fit(role: str, i: int, c: Column, known: set[str]) -> float:
    """How well a column would be this: 0 where it cannot be."""
    name = named(role, c.name)
    if role == "date":
        return name + 3 * c.days - .1 * i if c.days >= .6 or not c.said and name else 0
    if role in NUMBERS:
        if c.said and c.sums < .5:
            return 0
        if not c.said:
            return name
        if not name and role != "amount" and role != "plan":
            return 0
        return name + 3 * c.sums * (.3 if c.days >= .6 and not name and not c.marked else 1) + c.marked + (.01 * i if not name else -.01 * i)
    if role == "side":
        return name + 5 * c.side if c.side >= .6 else 0
    if role == "state":
        return name if name >= HAS else 0
    if not name and (max(c.sums, c.days) >= .6 or not c.said):
        return 0
    different = len({bare(s) for s in c.said}) / (len(c.said) or 1)
    if role == "category":
        if c.name and name < MAYBE and not known:  # a heading nobody knows: words, it may be, but not what they are sorted by
            return 0
        same = sum(bare(s) in known for s in c.said) / (len(c.said) or 1)
        return name + .5 + 2 * same + .8 * (1 - different) - .02 * i
    said = [bare(w) for w in words()["column"][role]["ko"] + words()["column"][role]["en"]]
    return name + .7 + .5 * different - (.001 * said.index(bare(c.name)) if name == EXACT else 0)  # of 내용 and 적요, the first


def assign(columns: list[Column], roles: tuple[str, ...], known: set[str]) -> dict[str, int]:
    """Each role to one column at most, and each column to one role, so that all of them together fit the best."""
    fit = {(r, i): s for r in roles for i, c in enumerate(columns) if (s := _fit(r, i, c, known)) > 0}
    if "what" not in roles:  # in a plan it is planned by whatever it is called: 품목, 내용
        fit |= {("category", i): s - 1 for i, c in enumerate(columns) if ("category", i) not in fit and (s := _fit("what", i, c, known)) > 1}
    other = {i for i, c in enumerate(columns) if (n := named("other", c.name)) and n > max((named(r, c.name) for r in roles), default=0)}
    fit = {k: v for k, v in fit.items() if k[1] not in other}
    got: dict[str, int] = {}
    for (r, i), _ in sorted(fit.items(), key=lambda x: (-x[1], x[0][1])):
        if r not in got and i not in got.values():
            got[r] = i
    worth = lambda g: sum(fit.get((r, i), -99) for r, i in g.items())  # noqa: E731
    while True:  # two that would fit better the other way round; one that would leave its column to another
        best, now = None, worth(got)
        for r in roles:
            for i in range(len(columns)):
                if (r, i) not in fit or got.get(r) == i:
                    continue
                by = next((x for x, k in got.items() if k == i), None)
                new = {**got, r: i}
                if by:
                    new.pop(by)
                    for k in sorted(range(len(columns)), key=lambda k, b=by: -fit.get((b, k), 0)):  # noqa: B023
                        if (by, k) in fit and k not in new.values():
                            new[by] = k
                            break
                if (w := worth(new)) > now + 1e-9:
                    best, now = new, w
        if best is None:
            return got
        got = best


# ── what a table says

@dataclass
class Item:
    kind: str  # "plan" or "spent"
    line: int
    category: str
    value: Decimal  # what is planned or spent; below nothing: given back
    side: str = "out"
    what: str = ""
    day: date | None = None
    month: str = ""  # 2026-12, 2026 for a year's, "" where nothing says which
    currency: str = ""
    summed: bool = False  # a sum over a month that stands in the plan's own table


@dataclass
class Unread:
    line: int
    why: str  # "amount", "empty", "day", "cancelled"
    text: str
    counted: bool = False  # it is among the items all the same


@dataclass
class Read:
    table: Table
    kind: str = ""  # "plan", "spent"; "": it is about money, and which of the two cannot be told; "none": it is not about money
    columns: dict[str, int] = field(default_factory=dict)
    doubt: tuple[str, list[int]] | None = None  # a role, and the columns it may be, the one that was taken first
    sure: bool = False  # it says itself that it is one of the two
    when: When = field(default_factory=When)
    side: str = "out"
    below: frozenset[str] = frozenset()  # the columns of amounts that are written below nothing: of one for both ways, what went out
    items: list[Item] = field(default_factory=list)
    unread: list[Unread] = field(default_factory=list)
    sums: list[tuple[int, dict[str, Decimal], str]] = field(default_factory=list)  # the rows that add up the others: line, role -> value


def _relative(s: str) -> int | None:
    return 0 if is_word("row", "today", s) else -1 if is_word("row", "yesterday", s) else None


def _order(said: list[str], about: When) -> str:
    """Which of 3/4 is the month in a column of days."""
    first = second = 0
    for s in said:
        d = day_of(s)
        m = re.match(r"\D*(\d{1,2})[-/.](\d{1,2})", nfkc(s)) if d and (d.y is None or re.match(r"\D*\d{1,2}[-/.]\d{1,2}[-/.]\d{4}", nfkc(s))) else None
        if m:
            a, b = int(m[1]), int(m[2])
            first += (b > 12) * 100 + (a == about.m)
            second += (a > 12) * 100 + (b == about.m)
    return "dm" if second > first else "md"


def _kind(over: list[str], columns: list[Column], when: When, name: str, spent: dict[str, int], plan: dict[str, int]) -> tuple[str, bool]:
    """Which of the two a table is, and whether it says so itself."""
    own = over[-1:] + (over[-2:-1] if len(over) > 1 and not _about(over[-1]) else [])
    strong = lambda got, r: r in got and named(r, columns[got[r]].name) >= HAS  # noqa: E731
    money = [r for r in ("amount", "out", "in") if r in spent]
    may = {"spent": bool(money) and ("date" in spent or bool(when.m)), "plan": "plan" in plan and "category" in plan}
    if strong(plan, "plan") and may["plan"] and "date" not in spent or strong(plan, "plan") and strong(plan, "real") and may["plan"]:
        return "plan", True
    for text in reversed(own):
        if (k := _about(text)) and may[k]:
            return k, True
    if may["spent"] and "date" in spent:
        said = strong(spent, "date") and any(named(r, columns[spent[r]].name) >= HAS for r in money)
        return "spent", said or any(_about(x) for x in [*over, name])
    for text in reversed([name, *over]):
        if (k := _about(text)) and may[k]:
            return k, True
    return "", False


def _about(text: str) -> str:
    return _last("table", ("plan", "spent"), text) or ("spent" if _last("side", ("in", "out"), text) else "")


def _moneyed(text: str) -> bool:
    """Whether what is called this is about money."""
    return bool(_last("table", ("money",), text)) or not {w for lang in words()["table"]["money"].values() for w in lang if len(w) < 2}.isdisjoint(re.findall(r"\w+", nfkc(text)))


def look(table: Table, path: str, today: date, known: set[str] = frozenset()) -> Read:  # type: ignore[assignment]
    """What one table is and says."""
    rows = [r.cells for r in table.rows]
    columns = _columns(table.head.cells, rows)
    when = when_of(path, table.over)
    if when.m and when.y is None:  # 12월: the last one there was when the note was written
        when = When(full(Day(None, when.m, 1, "", ()), when, today).year, when.m, when.d)  # type: ignore[union-attr]
    out = Read(table, when=when)
    if table.broken or not columns:
        out.kind = "" if any(_about(x) for x in table.over[-1:]) else "none"
        return out
    spent, plan = assign(columns, ROLES["spent"], known), assign(columns, ROLES["plan"], known)
    if "amount" in spent and ("out" in spent or "in" in spent):  # one amount for both ways, or a column for each
        ways = [r for r in ("out", "in") if r in spent]
        if max(named(r, columns[spent[r]].name) for r in ways) > named("amount", columns[spent["amount"]].name) or len(ways) == 2:
            spent.pop("amount")
        else:
            for r in ways:
                spent.pop(r)
    if "category" not in spent and "what" in spent:  # 항목, alone: what they are sorted by, unless hardly two are the same
        c = columns[spent["what"]]
        if named("what", c.name) == MAYBE and named("category", c.name) == MAYBE and (len(c.said) < FEW or len({bare(s) for s in c.said}) <= .7 * len(c.said) or any(bare(s) in known for s in c.said)):
            spent["category"] = spent.pop("what")
    name = path.removesuffix(".md").rpartition("/")[2]
    texts = [*path.removesuffix(".md").split("/"), *table.over]
    held = [columns[got[r]] for got in (spent, plan) for r in NUMBERS if r in got]
    if not held:
        out.kind = "none"
        return out
    if not any(c.marked or _moneyed(c.name) or any(named(r, c.name) >= MAYBE for r in ("amount", "out", "in")) for c in held):  # numbers that do not say they are money
        far = any(_moneyed(x) for x in texts)
        if not far or not any(_about(x) for x in table.over[-1:]) and not any(named(r, c.name) >= HAS for r in ("plan", "real") for c in held) and all(bare(c.name) for c in held):
            out.kind = "" if far and "date" in spent else "none"  # among notes of money they are asked about, elsewhere they are something else
            return out
    out.kind, out.sure = _kind(table.over, columns, out.when, name, spent, plan)
    if not out.kind:
        return out
    out.columns = got = plan if out.kind == "plan" else spent
    if out.kind == "plan":
        got.pop("date", None)
        if "real" in got and named("real", columns[got["real"]].name) < HAS:
            got.pop("real")
    near = [x for x in reversed(texts) if _last("side", ("in", "out"), x)]
    if near and _last("side", ("in", "out"), near[0]) == "in":
        out.side = "in"
    _doubt(out, columns)
    _rows(out, columns, today)
    return out


def _doubt(out: Read, columns: list[Column]) -> None:
    """Another column that is as much the amount as the one taken."""
    role = next((r for r in ("amount", "plan") if r in out.columns), "")
    if not role:
        return
    at = out.columns[role]
    n = named(role, columns[at].name)
    taken = set(out.columns.values())
    others = [i for i, c in enumerate(columns) if i not in taken and c.said and c.sums >= .6 and c.days < .6 and named(role, c.name) == n and not named("other", c.name)
              and [plain(r.cells[i]) if i < len(r.cells) else "" for r in out.table.rows] != [plain(r.cells[at]) if at < len(r.cells) else "" for r in out.table.rows]]
    if others:
        out.doubt = (role, [at, *others])


def _rows(out: Read, columns: list[Column], today: date) -> None:
    got, about = out.columns, out.when
    order = _order(columns[got["date"]].said, about) if "date" in got else "md"
    lone = "date" in got and named("date", columns[got["date"]].name) > 0
    money = [r for r in NUMBERS if r in got]
    of = {r: currency_in(columns[got[r]].name) for r in money} | {"": next((c for x in reversed(out.table.over) if (c := currency_in(x))), "")}
    if out.kind == "spent":
        seen = {r: [a.value for s in columns[got[r]].said if (a := amount(s)) and a.value] for r in money}
        out.below = frozenset(r for r, vs in seen.items() if sum(v < 0 for v in vs) > len(vs) / 2)
    last: date | None = None
    for row in out.table.rows:
        cells = [plain(c) for c in row.cells] + [""] * (out.table.width - len(row.cells))
        at = lambda r: cells[got[r]] if r in got else ""  # noqa: B023, E731
        if not any(cells):
            continue
        text = " · ".join(c for c in cells if c)
        if is_word("row", "sum", next(c for c in cells if c)) or is_word("row", "sum", at("category")) or is_word("row", "sum", at("what")):
            out.sums.append((row.line, {r: a.value for r in money if (a := amount(at(r)))}, text))
            continue
        said = [c for c in row.cells if c.strip()]
        if all(struck(c) for c in said) or any(is_word("row", "cancelled", at(r)) for r in ("state", "side")) or at("state").casefold() in ("y", "예") and named("state", columns[got["state"]].name) and "취소" in bare(columns[got["state"]].name):  # i18n: data
            out.unread.append(Unread(row.line, "cancelled", text))
            continue
        day, wrong = None, False
        if "date" in got:
            if at("date") in ("", "〃", '"', "''", "″"):
                day = last
            elif (ago := _relative(at("date"))) is not None:
                day = today + timedelta(days=ago)
            else:
                d = day_of(at("date"), order, lone, about.y or today.year)
                day = full(d, about, today) if d else None
                wrong = day is None
            last = day or last
        if day is None and about.d and about.m and not wrong:
            day = full(Day(about.y, about.m, about.d, "", ()), about, today)
        month = f"{day:%Y-%m}" if day else about.month or (str(about.y) if about.y else "")
        category, what = at("category").lstrip("#"), at("what")
        if out.kind == "spent" and "category" not in got and (tag := re.search(r"(?:^|\s)#([\w/-]+)\s*$", what)):
            category, what = tag[1], what[:tag.start()].strip()
        side = side_of(at("side")) or out.side
        values = {r: amount(at(r)) for r in money}
        bad = [r for r in money if at(r) and values[r] is None and at(r) not in ("-", "–", "—")]
        if bad:
            out.unread.append(Unread(row.line, "amount", text))
            continue
        some = {r: v for r, v in values.items() if v is not None}
        make = lambda kind, v, r, s=side: Item(kind, row.line, category, v.value, s, what, day, month, v.currency or of[r] or of[""], r == "real")  # noqa: B023, E731
        if out.kind == "plan":
            if "plan" in some:
                out.items.append(make("plan", some["plan"], "plan"))
            if "real" in some:
                out.items.append(make("spent", some["real"], "real"))
            if not some and category:  # a category with nothing planned for it yet
                out.items.append(Item("plan", row.line, category, Decimal(0), side, "", None, month))
            continue
        if not some:
            out.unread.append(Unread(row.line, "empty", text))
            continue
        if not month and wrong:
            out.unread.append(Unread(row.line, "day", text))
            continue
        if wrong:
            out.unread.append(Unread(row.line, "day", text, counted=True))
        if "amount" in some:
            v = some["amount"]
            if "amount" in out.below:
                out.items.append(make("spent", Amount(abs(v.value), v.currency), "amount", "out" if v.value < 0 else "in"))
            else:
                out.items.append(make("spent", v, "amount"))
        for r in ("out", "in"):
            if r in some and (some[r].value or len(some) == 1):
                v = some[r]
                out.items.append(make("spent", Amount(-v.value, v.currency) if r in out.below else v, r, r))


def read(text: str, path: str, today: date) -> list[Read]:
    """The tables of a note, in the order they stand. `today`: the day it was written, for what it says without a year, and for 오늘 in it."""
    found = tables.read(text)
    first = [look(x, path, today) for x in found]
    known = {bare(i.category) for r in first if r.kind == "plan" for i in r.items if i.category}
    out = [look(r.table, path, today, known) if known and r.kind == "spent" else r for r in first]
    if any(r.kind == "spent" for r in out):  # beside what was spent, a table of categories and amounts that says nothing of itself is the plan
        for n, r in enumerate(out):
            if r.kind == "" and not r.table.broken:
                table = Table(r.table.head, r.table.align, r.table.rows, [*r.table.over, word("table", "plan", "en")])
                if (again := look(table, path, today)).kind == "plan":
                    again.table, again.sure = r.table, False
                    out[n] = again
    return out


HAS_TABLE = re.compile(r"^[ \t>]*(?:\|[ \t]*)?:?-+:?[ \t]*\|", re.M)


READER = 1  # one more whenever a note may be read otherwise than before: what was kept of the notes is made again


def marks(text: str, path: str, today: date) -> set[tuple[str, str]]:
    """What a note has of money, for the list of the books: (plan · spent · "", month · year · "")."""
    if not HAS_TABLE.search(text):
        return set()
    out: set[tuple[str, str]] = set()
    for r in read(text, path, today):
        if r.kind == "none":
            continue
        kind = r.kind if r.sure else ""
        out |= {(i.kind if kind else "", i.month) for i in r.items} or {(kind, r.when.month or (str(r.when.y) if r.when.y else ""))}
    return out


# ── what is written by hand in one line, and what is pasted

@dataclass
class Line:
    """One thing spent (or that came in), as it was read from what was typed or pasted."""
    day: date | None = None
    category: str = ""
    what: str = ""
    value: Decimal | None = None
    side: str = "out"
    currency: str = ""
    text: str = ""
    why: str = ""


@cache
def _loose() -> re.Pattern[str]:
    cur = _currencies()
    n = r"\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:\.\d+)?k?"
    return re.compile(rf"(?<![\w.,/:-])[-+]?\s?(?:(?P<c1>{cur})\s?)?(?P<n>(?:(?:{n})?\s?[억만천백]\s?)+(?:{n})?|{n})(?:\s?(?P<c2>{cur}))?(?![\w,/:-])", re.I)  # i18n: data


_LOOSE_DAY = re.compile(r"(?<![\w.,/-])(?:\d{4}[-./]\d{1,2}[-./]\d{1,2}|\d{4}년\s*\d{1,2}월\s*\d{1,2}일|\d{1,2}월\s*\d{1,2}일|\d{1,2}/\d{1,2}|\d{1,2}일)(?:\s*\([월화수목금토일]\))?(?![\w/-])")  # i18n: data


def line(text: str, today: date, categories: Iterable[str] = ()) -> Line:
    """점심 12,000 · 12/3 스타벅스 5400 식비 · 어제 택시 만원 · +50000 용돈. A category that is known is one wherever it stands; one that is
    not is the word after the amount."""
    rest, out = nfkc(text[:LONG]).strip(), Line(text=text.strip()[:LONG])
    if m := _LOOSE_DAY.search(rest):
        d = day_of(m[0], lone=True)
        out.day = full(d, When(today.year, today.month) if d.m is None else When(), today) if d else None
        if out.day:
            rest = f"{rest[:m.start()]} {rest[m.end():]}"
    if out.day is None:
        for w in rest.split():
            if (ago := _relative(w)) is not None:
                out.day, rest = today + timedelta(days=ago), re.sub(rf"(?<!\S){re.escape(w)}(?!\S)", " ", rest, count=1)
                break
    out.day = out.day or today
    known = {bare(c): c for c in categories if c}
    for w in sorted({*rest.split(), *(c for c in known.values() if " " in c and c.casefold() in rest.casefold())}, key=len, reverse=True):
        if bare(w) in known or w.startswith("#") and len(w) > 1:
            out.category = known.get(bare(w), w.lstrip("#"))
            rest = re.sub(rf"(?<!\S){re.escape(w)}(?!\S)", " ", rest, count=1, flags=re.I)
            break
    found = [(m, a) for m in _loose().finditer(rest) if (a := amount(m[0].replace(" ", "") if re.search("[억만천백]", m[0]) else m[0]))]  # i18n: data
    if not found:
        out.why = "amount"
    else:
        m, a = next(((m, a) for m, a in reversed(found) if a.currency or "," in m["n"] or re.search("[억만천백]", m["n"])), found[-1])  # i18n: data
        out.value, out.currency = a.value, a.currency
        if m[0].lstrip().startswith("+"):
            out.side = "in"
        after = rest[m.end():].split()
        if not out.category and len(after) == 1 and re.search(r"\w", rest[:m.start()]) and not is_word("side", "in", after[0]):  # 점심 12,000 간식: one of its own making
            out.category, rest = after[0], rest[:m.start()]
        else:
            rest = f"{rest[:m.start()]} {rest[m.end():]}"
    for w in rest.split():
        if is_word("side", "in", w) and len(w) > 1:
            out.side = "in"
            rest = re.sub(rf"(?<!\S){re.escape(w)}(?!\S)", " ", rest, count=1) if rest.strip() != w else rest
    out.what = re.sub(r"\s+", " ", rest).strip(" ,·|-")
    return out


def _grid(text: str) -> list[list[str]]:
    """What is pasted from a sheet or a bank's page, as rows of cells; empty where it is not of columns."""
    lines = [x for x in text.replace("\r", "").split("\n") if x.strip()]
    if sum("\t" in x for x in lines) > len(lines) / 2:
        return [[c.strip().strip('"') for c in x.split("\t")] for x in lines]
    for mark in (",", ";"):
        try:
            rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO("\n".join(lines)), delimiter=mark, skipinitialspace=True)]
        except csv.Error:
            continue
        if len(rows) > 1 and Counter(map(len, rows)).most_common(1)[0][0] >= 3:
            return rows
    if len(lines) > 1 and Counter(n := [len(re.split(r"\s{2,}", x.strip())) for x in lines]).most_common(1)[0][0] >= 3 and len(n) > 1:
        return [re.split(r"\s{2,}", x.strip()) for x in lines]
    return []


def _headed(rows: list[list[str]]) -> int:
    """Which row is the headings: the first of the top ones that names two columns, or that has only words where the next has a day and an
    amount; -1: none does."""
    is_ = lambda c: amount(c) is not None or day_of(c) is not None  # noqa: E731
    for i, r in enumerate(rows[:15]):
        if sum(any(named(role, c) >= MAYBE for role in ("date", "category", "what", *NUMBERS, "other")) for c in r if c) >= 2 and not any(amount(c) for c in r if c):
            return i
    return next((i for i, (r, after) in enumerate(zip(rows[:15], rows[1:], strict=False)) if len([c for c in r if c]) > 1 and len(r) == len(after) and not any(is_(c) for c in r if c)
                 and any(day_of(c) for c in after) and any(amount(c) for c in after)), -1)


def pasted(text: str, today: date, categories: Iterable[str] = (), take: int | None = None) -> tuple[list[Line], Read | None]:
    """What was typed or pasted, one line or a statement of many, and how its columns were read where it has some. `take`: the column that is
    the amount, where its person has said so."""
    categories = [*categories]
    known = {bare(c) for c in categories}
    found = tables.read(text)
    reads = [look(x, "", today, known) for x in found]
    if not found and (rows := _grid(text)):
        top = _headed(rows)
        width = max(map(len, rows[max(top, 0):]))
        full_ = lambda r: Row(0, [tables.cell(c) for c in r] + [""] * (width - len(r)), [])  # noqa: E731
        head = full_(rows[top] if top >= 0 else [])
        body = [Row(i, full_(r).cells, []) for i, r in enumerate(rows) if i > top]
        if take is not None and take < width:
            head.cells[take] = f"{word('column', 'amount', 'ko')} ({head.cells[take]})"  # as it would be said in a note
        reads = [look(Table(head, [""] * width, body, [word("side", "out", "ko")]), "", today, known)]
    use = [r for r in reads if r.kind == "spent"]
    if not use:
        return [line(x, today, categories) for x in text.replace("\r", "").split("\n") if x.strip()], None
    out: list[tuple[int, Line]] = []
    for r in use:
        out += [(i.line, Line(i.day, i.category, i.what, i.value, i.side, i.currency)) for i in r.items]
        out += [(u.line, Line(text=u.text, why=u.why)) for u in r.unread if not u.counted]
    return [x for _, x in sorted(out, key=lambda x: x[0])], use[0]


# ── writing as the table is written

def dated(rows: list[str], day: date) -> str:
    """A day written as the days of this column are."""
    for raw in reversed(rows):
        s = nfkc(plain(raw)).strip()
        d = day_of(s, lone=True)
        if not d:
            continue
        spans = {k: (a, b) for k, a, b in d.at}
        order = _order([plain(r) for r in rows], When(day.year, day.month))
        if (d := day_of(s, order, True, day.year)) is None:
            continue
        spans, said = {k: (a, b) for k, a, b in d.at}, {"y": day.year, "m": day.month, "d": day.day}
        two = any(len(p) == 2 and p[0] == "0" for r in rows if (x := day_of(plain(r), order, True, day.year)) for k, a, b in x.at if k in "md" for p in [x.text[a:b]])
        new = s
        for k, (a, b) in sorted(spans.items(), key=lambda x: -x[1][0]):
            old = s[a:b]
            if k == "t":
                put = ""
            elif k in ("w1", "w2"):
                name = _KO[day.weekday()] if old[0] in _KO else _EN[day.weekday()]
                put = name + ("요일" if old.endswith("요일") else "") if old[0] in _KO else (name if old.islower() else name.upper() if old.isupper() else name.capitalize())  # i18n: data
            elif not old.isdigit():
                full_ = next(m for m, i in _MONTHS.items() if i == day.month)
                put = full_ if len(old) > 4 else full_[:3]
                put = put if old.islower() else put.capitalize()
            elif k == "y":
                put = str(day.year)[-len(old):]
            else:
                put = f"{said[k]:02}" if two or old[0] == "0" or len(old) == 2 and int(old) >= 10 and "월" not in s and not _short(rows, order, day) else str(said[k])  # i18n: data
            new = new[:a] + put + new[b:]
        return raw.replace(s, new.strip()) if s in raw else new.strip()
    return day.isoformat()


def _short(rows: list[str], order: str, day: date) -> bool:
    """Whether some day or month of the column is written with one figure."""
    return any(b - a == 1 for r in rows if (x := day_of(plain(r), order, True, day.year)) for k, a, b in x.at if k in "md")


def priced(rows: list[str], value: Decimal, currency: str = "") -> str:
    """An amount written as the amounts of this column are."""
    said = [(r, nfkc(plain(r)).strip()) for r in rows]
    said = [(r, s) for r, s in said if amount(s)]
    even = value == value.to_integral_value() and not any(re.search(r"\d\.\d{2}\b", s) for _, s in said)
    body = f"{abs(value):,.0f}" if even else f"{abs(value):,.2f}"
    if said and any(abs(amount(s).value) >= 1000 and "," not in s and not re.search("[억만천백]", s) for _, s in said):  # type: ignore[union-attr]; i18n: data
        body = body.replace(",", "")
    sign = "-" if value < 0 else ""
    for raw, s in reversed(said):
        a = amount(s)
        if currency and a and a.currency != currency and not (not a.currency and currency):
            continue
        m = _amount().fullmatch(s)
        if m and a and (not currency or a.currency == currency or not a.currency):
            new = f"{sign}{m['c1'] or ''}{body}{m['c2'] or ''}"
            return raw.replace(s, new) if s in raw else new
    return f"{sign}{body}"
