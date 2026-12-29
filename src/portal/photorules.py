"""The policy of a person's photo folders: which folder a photo would go to, said as rules they put together themselves
(docs/photos.md §3).

A policy is a flow: blocks with arrows between them, down which each photo goes one way. A block asks something of the photo
and sends it on by the answer (`ask`), names a folder (`folder`), or weighs all the folders against each other (`weigh`) and
sends on the photos it is not sure of. BLOCKS says what each is and where its arrows start from; `walk` sends photos down.

What weighs is rules. Each looks at one thing — what is in the picture, when or where it was taken, how its file or the
folders are named, where the person last put photos — and gives every folder a number from 0 to 1, or says nothing. No rule
stands above the others: the likeness of two pictures (the search's vectors) is one of them, a date another. How
much a rule counts is the person's (HOW), and so is for which photos it is asked (`if`). Together:

    a folder's score  =  the sum of  weight · what the rule says  over the rules that say something, by their weights;
    a rule that must hold (`must`) also puts out every folder it gives 0; one it says nothing of stays in.

What a rule can be is KINDS, what a photo can be near by is SIGNALS, what can be asked of a photo is FIELDS: tables, as BLOCKS is,
which the page draws its editor from (`tables`), so a new kind is a line here and nothing in the page.

Nothing here touches a file: `Shelf` holds what the index knows of the photos (portal/photoindex.py) as columns.

    walk      some photos down a flow: the folders for each, with why, and the way it went
    find      the photos like one, among those that hold to some conditions
    trial     how often a policy would have been right about photos the person has already put away
    fit       a policy put together from the person's own folders, each rule kept only if it makes it right more often
    flow_of   a list of rules, as a policy was before it was a flow, as the flow that says the same
"""

from __future__ import annotations

import math
import re
import unicodedata
from calendar import monthrange
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from fnmatch import fnmatchcase
from typing import Any

import numpy as np

from . import names
from .i18n import N_, t

DAY = 86400.0
NEIGHBOURS = 20  # of the likeness: how many of the nearest photos speak
DEEP = 2000  # and how many are kept for when some folders are out (a twentieth of a large library)
CROWD = 200  # of the time, the place and the number: how many on either side
SPREAD = 0.06  # of the likeness: how much further (a cosine) a photo may be than the nearest before it hardly counts
CHUNK = 8192  # rows of vectors taken at once
ASKED = 400  # photos a trial asks about
SURE = 0.95  # what is called sure: a score from which a trial's first folder was right this often
GAIN = 0.01  # a rule `fit` keeps makes the policy better by at least this
MOST_RULES = 20
MOST_BLOCKS = 60
FALLEN = 0.3  # how sure a folder named outright is, at the most, when what was weighed before it said too little
SHOWN = 5  # folders suggested for a photo
LEAST = 0.01  # a score below which a folder is not worth naming
PURE, FEW = 0.9, 25  # a condition `fit` may turn into a rule: this much of what holds to it is in one folder, at least so many


class PolicyError(ValueError):
    """A policy or a condition that cannot be read, in the person's words; `block`: the one it is about."""

    def __init__(self, message: str, block: str = ""):
        super().__init__(message)
        self.block = block


# ── what is known of the photos ───────────────────────────────────────────


@dataclass
class Shelf:
    """The photos of a library, a row each. `folder` is an index into `folders`; `waiting` are the ones still to be put
    away (no example to any rule); `target` says of each folder whether a photo may be suggested into it."""
    ids: np.ndarray
    names: list[str]
    folder: np.ndarray
    folders: list[str]
    waiting: np.ndarray
    target: np.ndarray
    taken: np.ndarray  # seconds, the time on the camera's own clock; nan: not known
    own: np.ndarray  # whether that time is the photo's own word (EXIF), not its name's or its file's
    lat: np.ndarray
    lon: np.ndarray
    camera: list[str]
    width: np.ndarray
    height: np.ndarray
    look: np.ndarray  # int8, a row of zeros: not looked at yet
    used: dict[str, float] = field(default_factory=dict)  # folder -> when a photo was last put there by hand
    now: float = 0.0
    _kept: dict[Any, Any] = field(default_factory=dict, repr=False)

    def __len__(self) -> int:
        return len(self.ids)

    def keep(self, key: Any, make: Callable[[], Any]) -> Any:
        """What is worked out from the columns once."""
        if key not in self._kept:
            self._kept[key] = make()
        return self._kept[key]

    @property
    def examples(self) -> np.ndarray:
        """Which photos stand where the person put them, in a folder that takes more."""
        return self.keep("examples", lambda: ~self.waiting & self.target[self.folder] if len(self) else np.zeros(0, bool))

    @property
    def covers(self) -> dict[int, int]:
        """The first page of each folder that holds photos: folder -> row."""
        def first() -> dict[int, int]:
            out: dict[int, tuple[Any, int]] = {}
            for i, (f, name) in enumerate(zip(self.folder.tolist(), self.names)):
                k = natural(name)
                if f not in out or k < out[f][0]:
                    out[f] = k, i
            return {f: i for f, (_, i) in out.items()}
        return self.keep("covers", first)

    @property
    def norm(self) -> np.ndarray:
        def lengths() -> np.ndarray:
            out = np.zeros(len(self), np.float32)
            for i in range(0, len(self), CHUNK):
                out[i:i + CHUNK] = np.linalg.norm(self.look[i:i + CHUNK].astype(np.float32), axis=1)
            return out
        return self.keep("norm", lengths)

    @property
    def day(self) -> np.ndarray:
        """The day each was taken, a number; -1 when that is not known."""
        return self.keep("day", lambda: np.where(np.isnan(self.taken), -1, np.nan_to_num(self.taken) // DAY).astype(np.int64))

    @property
    def low(self) -> list[str]:
        return self.keep("low", lambda: [n.lower() for n in self.names])

    @property
    def kind(self) -> list[str]:
        return self.keep("kind", lambda: [{"jpeg": "jpg", "jfif": "jpg", "heif": "heic", "tiff": "tif"}.get(x, x) for x in (n.rpartition(".")[2] for n in self.low)])

    def numbered(self) -> tuple[list[str], np.ndarray]:
        """A file's name as a row it is one of: what stands around its last number, and the number."""
        def split() -> tuple[list[str], np.ndarray]:
            rows, at = [], np.full(len(self), -1.0)
            for i, n in enumerate(self.low):
                stem = n.rpartition(".")[0] or n
                m = NUMBER.search(stem)
                rows.append(f"{m[1]}#{m[3]}" if m else stem)
                if m:
                    at[i] = float(m[2][:15])
            return rows, at
        return self.keep("numbered", split)


NUMBER = re.compile(r"^(.*?)(\d+)(\D*)$", re.S)


def cosines(shelf: Shelf, asked: np.ndarray, each: Callable[[int, np.ndarray], None]) -> None:
    """The likeness of every photo to each of `asked` (rows of floats, length 1), a chunk of the shelf at a time."""
    for i in range(0, len(shelf), CHUNK):
        part = shelf.look[i:i + CHUNK].astype(np.float32)
        length = shelf.norm[i:i + CHUNK]
        each(i, asked @ (part / np.where(length > 0, length, 1)[:, None]).T)


def unit(look: np.ndarray) -> np.ndarray:
    v = look.astype(np.float32)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.where(n > 0, n, 1)


Hide = Callable[[np.ndarray, slice], np.ndarray]  # (the rows asked about, some of the shelf) -> which of these each may not see


def nearest(shelf: Shelf, rows: np.ndarray, k: int, among: np.ndarray, hide: Hide | None = None, asked: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """The k photos of `among` most like each asked about: (their rows, how like, -1 where there are fewer)."""
    q = unit(shelf.look[rows]) if asked is None else asked
    best, at = np.full((len(q), k), -1.0, np.float32), np.zeros((len(q), k), np.int64)

    def each(i: int, sims: np.ndarray) -> None:
        nonlocal best, at
        part = slice(i, i + sims.shape[1])
        sims = np.where(among[part] & (shelf.norm[part] > 0), sims, -1)
        if hide is not None:
            sims[hide(rows, part)] = -1
        both, where = np.concatenate([best, sims], 1), np.concatenate([at, np.broadcast_to(np.arange(part.start, part.start + sims.shape[1]), sims.shape)], 1)
        top = np.argpartition(-both, min(k, both.shape[1] - 1), axis=1)[:, :k]
        best, at = np.take_along_axis(both, top, 1), np.take_along_axis(where, top, 1)

    cosines(shelf, q, each)
    order = np.argsort(-best, axis=1, kind="stable")
    return np.take_along_axis(at, order, 1), np.take_along_axis(best, order, 1)


# ── what a photo can be near by ───────────────────────────────────────────


@dataclass
class Found:
    """The photos near each asked about: a row of rows of the shelf (-1 where there are no more), and how near each is. More
    are kept than speak, so that when some folders are out the next nearest speak in their place."""
    at: np.ndarray
    near: np.ndarray


def by_look(shelf: Shelf, rows: np.ndarray, within: float, hide: Hide | None, deep: bool) -> Found:
    at, sims = nearest(shelf, rows, min(max(DEEP, len(shelf) // 20) if deep else NEIGHBOURS, max(len(shelf) - 1, 1)), shelf.examples, hide)
    ok = (sims > max(within, 0)) & (shelf.norm[rows] > 0)[:, None]
    return Found(np.where(ok, at, -1), sims)


def _line(shelf: Shelf, rows: np.ndarray, value: np.ndarray, within: float, hide: Hide | None, group: list[str] | None = None) -> Found:
    """The nearest along a line (a time, a number in a name), of the same `group` when there is one."""
    def lines() -> dict[str, np.ndarray]:
        held: dict[str, list[int]] = defaultdict(list)
        for i in np.flatnonzero(shelf.examples & ~np.isnan(value) & (value >= 0 if group is not None else True)):
            held[group[i] if group is not None else ""].append(int(i))
        return {k: np.array(sorted(v, key=lambda i: value[i])) for k, v in held.items()}
    by = shelf.keep(("line", group is not None), lines)
    out = Found(np.full((len(rows), 2 * CROWD), -1, np.int64), np.zeros((len(rows), 2 * CROWD), np.float32))
    for n, r in enumerate(rows):
        row = by.get(group[r] if group is not None else "", np.zeros(0, np.int64))
        v = value[r]
        if not len(row) or math.isnan(v) or (group is not None and v < 0):
            continue
        mid = int(np.searchsorted(value[row], v))
        some = row[max(0, mid - CROWD):mid + CROWD]
        far = np.abs(value[some] - v)
        ok = far <= within
        if hide is not None:
            ok &= ~hide(np.array([r]), slice(0, len(shelf)))[0][some]
        out.at[n, :ok.sum()], out.near[n, :ok.sum()] = some[ok], far[ok]
    return out


def by_time(shelf: Shelf, rows: np.ndarray, within: float, hide: Hide | None, deep: bool) -> Found:
    return _line(shelf, rows, shelf.taken, within, hide)


def by_number(shelf: Shelf, rows: np.ndarray, within: float, hide: Hide | None, deep: bool) -> Found:
    group, at = shelf.numbered()
    return _line(shelf, rows, at, within, hide, group)


def by_place(shelf: Shelf, rows: np.ndarray, within: float, hide: Hide | None, deep: bool) -> Found:
    some = shelf.keep("placed", lambda: np.flatnonzero(shelf.examples & ~np.isnan(shelf.lat)))
    lat, lon = np.radians(shelf.lat[some]), np.radians(shelf.lon[some])
    out = Found(np.full((len(rows), 2 * CROWD), -1, np.int64), np.zeros((len(rows), 2 * CROWD), np.float32))
    for n, r in enumerate(rows):
        a, b = math.radians(shelf.lat[r]), math.radians(shelf.lon[r])
        far = 2 * 6371000 * np.arcsin(np.sqrt(np.clip(np.sin((lat - a) / 2) ** 2 + np.cos(a) * np.cos(lat) * np.sin((lon - b) / 2) ** 2, 0, 1)))
        ok = far <= within  # nan (no place of its own): none
        if hide is not None and ok.any():
            ok &= ~hide(np.array([r]), slice(0, len(shelf)))[0][some]
        near = np.flatnonzero(ok)
        near = near[np.argsort(far[near])][:2 * CROWD]
        out.at[n, :len(near)], out.near[n, :len(near)] = some[near], far[near]
    return out


def alike(near: np.ndarray, ok: np.ndarray, within: float) -> np.ndarray:
    """How much photos count by their likeness: the nearest of them 1, the others by how much further they are."""
    best = np.where(ok, near, -np.inf).max(1, keepdims=True)
    return np.exp((near - np.where(np.isfinite(best), best, 0)) / SPREAD)


def close(near: np.ndarray, ok: np.ndarray, within: float) -> np.ndarray:
    return np.exp(-3 * near / within)


def spoken(shelf: Shelf, found: Found, signal: Signal, within: float, allowed: np.ndarray) -> np.ndarray:
    """What the neighbours of each photo say of the folders they are in, those in an allowed one alone: a row that sums to 1,
    or nan when none speaks."""
    n, folders = len(found.at), len(shelf.folders)
    row = np.arange(n)[:, None]
    of = shelf.folder[found.at]
    ok = (found.at >= 0) & allowed[row, of]
    if signal.most:
        ok &= np.cumsum(ok, axis=1) <= signal.most
    how = np.where(ok, signal.weigh(found.near, ok, within), 0)
    out = np.bincount((row * folders + of).ravel(), how.ravel(), minlength=n * folders).reshape(n, folders).astype(np.float32)
    total = out.sum(1, keepdims=True)
    return np.where(total > 0, out / np.where(total > 0, total, 1), np.nan)


@dataclass(frozen=True)
class Signal:
    label: str
    near: Callable[[Shelf, np.ndarray, float, Hide | None, bool], Found]
    weigh: Callable[[np.ndarray, np.ndarray, float], np.ndarray]
    most: int  # how many of the nearest speak; 0: all that are near enough
    within: tuple[tuple[float, str], ...]  # how near is near: (a number of the signal's own, its words); the first is what a new rule takes


SIGNALS: dict[str, Signal] = {
    "look": Signal(N_("모습"), by_look, alike, NEIGHBOURS, ((0.0, N_("닮은 만큼")), (0.7, N_("꽤 닮은 것만")), (0.78, N_("아주 닮은 것만")))),
    "time": Signal(N_("찍은 때"), by_time, close, 0, ((3 * 3600.0, N_("3시간 안")), (1200.0, N_("20분 안")), (DAY, N_("하루 안")), (7 * DAY, N_("한 주 안")))),
    "place": Signal(N_("찍은 곳"), by_place, close, 0, ((1000.0, N_("1 km 안")), (100.0, N_("100 m 안")), (10000.0, N_("10 km 안")))),
    "number": Signal(N_("파일 이름의 번호"), by_number, close, 0, ((20.0, N_("20번 안")), (5.0, N_("5번 안")), (100.0, N_("100번 안")))),
}


# ── the dates folders are named by ────────────────────────────────────────

_Y, _M, _D = r"(?P<y>(?:19|20)\d\d)", r"(?P<m>0?[1-9]|1[0-2])", r"(?P<d>0?[1-9]|[12]\d|3[01])"
DATES = [re.compile(p) for p in (
    r"(?<!\d)(?P<y>(?:19|20)\d\d)(?P<m>0[1-9]|1[0-2])(?P<d>0[0-9]|[12]\d|3[01])(?!\d)",  # 20240501, and 20240500 for a month
    rf"(?<!\d){_Y}\s*[-._/년]\s*{_M}\s*[-._/월]\s*{_D}(?!\d)",  # i18n: data
    rf"(?<!\d){_Y}\s*[-._/년]\s*{_M}(?!\d)",  # i18n: data
    r"(?<!\d)(?P<y>(?:19|20)\d\d)(?P<m>0[1-9]|1[0-2])(?!\d)",
    rf"(?<!\d){_Y}(?!\d)")]


def dated(folder: str) -> tuple[date, date] | None:
    """The days a folder's name says it is of: its own name's date, else the one its path adds up to (2024/05, 2024/05-12)."""
    def read(text: str) -> tuple[date, date] | None:
        for p in DATES:
            if m := p.search(text):
                g = m.groupdict()
                y, mo, d = int(g["y"]), int(g.get("m") or 0), int(g.get("d") or 0)
                try:
                    if mo and d:
                        return date(y, mo, d), date(y, mo, d)
                except ValueError:
                    continue
                return (date(y, mo, 1), date(y, mo, monthrange(y, mo)[1])) if mo else (date(y, 1, 1), date(y, 12, 31))
        return None
    parts = folder.split("/")
    for i in range(len(parts) - 1, -1, -1):
        alone = read(parts[i])
        joined = read("/".join(parts[max(0, i - 2):i + 1])) if i else None
        if joined and (not alone or joined[1] - joined[0] < alone[1] - alone[0]) and re.search(r"\d", parts[i]):
            return joined
        if alone:
            return alone
    return None


SAME = {"day": N_("적힌 날짜 안"), "month": N_("같은 달"), "year": N_("같은 해")}  # the days the name says (a month's, when it says a month), or wider
SLACK = {"0:0": N_("딱 맞게"), "0:1": N_("다음 날까지"), "0:3": N_("사흘 뒤까지"), "0:7": N_("한 주 뒤까지"), "0:31": N_("한 달 뒤까지"),  # days before : after
         "1:1": N_("앞뒤 하루까지"), "7:7": N_("앞뒤 한 주까지"), "31:31": N_("앞뒤 한 달까지")}


def _dated(rule: dict[str, Any], shelf: Shelf, rows: np.ndarray, hide: Hide | None, allowed: np.ndarray, kept: dict[Any, Any]) -> np.ndarray:
    """1 for a folder whose name's days hold the photo's, 0 for another; nan for a folder whose name says no date."""
    def spans() -> tuple[np.ndarray, np.ndarray]:
        lo, hi = np.full(len(shelf.folders), np.nan), np.full(len(shelf.folders), np.nan)
        for i, f in enumerate(shelf.folders):
            if s := dated(f):
                a, b = s
                if rule["same"] == "month":
                    a, b = a.replace(day=1), b.replace(day=monthrange(b.year, b.month)[1])
                elif rule["same"] == "year":
                    a, b = date(a.year, 1, 1), date(b.year, 12, 31)
                lo[i], hi[i] = ((x - EPOCH).days for x in (a, b))
        return lo, hi
    lo, hi = shelf.keep(("spans", rule["same"]), spans)
    day = shelf.day[rows].astype(np.float64)[:, None]
    before, after = (int(x) for x in rule["slack"].split(":"))
    out = np.where(np.isnan(lo)[None], np.nan, ((day >= lo - before) & (day <= hi + after)).astype(np.float32))
    out[shelf.day[rows] < 0] = np.nan
    return out.astype(np.float32)


EPOCH = date(1970, 1, 1)


def _near(rule: dict[str, Any], shelf: Shelf, rows: np.ndarray, hide: Hide | None, allowed: np.ndarray, kept: dict[Any, Any]) -> np.ndarray:
    signal, within = SIGNALS[rule["by"]], float(rule["within"])
    deep = bool((allowed != shelf.target).any())  # some folders are out: the nearest of the others are further down
    key = (rule["by"], within, deep and signal.most > 0)
    if key not in kept:
        kept[key] = signal.near(shelf, rows, within, hide, deep)
    return spoken(shelf, kept[key], signal, within, allowed)


LATELY = {1: N_("하루"), 7: N_("한 주"), 30: N_("한 달")}


def _used(rule: dict[str, Any], shelf: Shelf, rows: np.ndarray, hide: Hide | None, allowed: np.ndarray, kept: dict[Any, Any]) -> np.ndarray:
    """The folders the person put photos into lately, the last the most."""
    one = np.array([math.exp(-(shelf.now - shelf.used[f]) / (float(rule["lately"]) * DAY)) if f in shelf.used else 0.0 for f in shelf.folders], np.float32)
    return np.broadcast_to(one if one.max(initial=0) > 0.05 else np.full(len(one), np.nan, np.float32), (len(rows), len(shelf.folders)))


# ── what can be asked of a photo ──────────────────────────────────────────

SHAPES = {"wide": N_("가로로 긴 사진"), "tall": N_("세로로 긴 사진"), "square": N_("정사각형")}


def _under(folder: str, top: str) -> bool:
    return not top or folder == top or folder.startswith(top + "/")


def _text(test: Callable[[str, str], bool]) -> Callable[[Shelf, Any], np.ndarray]:
    return lambda s, v: np.fromiter((test(n, str(v).lower()) for n in s.low), bool, len(s))


def _glob(name: str, pattern: str) -> bool:
    return fnmatchcase(name, pattern) or fnmatchcase(name.rpartition(".")[0], pattern)


def pattern(v: Any) -> re.Pattern[str]:
    """A regular expression as it is read here (portal/names.py), to see that it can be and what it catches; it is held to
    names in a process of its own (`_held`)."""
    try:
        return names.compiled(str(v))
    except (re.error, OverflowError, RecursionError) as e:
        raise PolicyError(t("정규식을 읽을 수 없습니다: {why}", why=e)) from e


def composed(text: str) -> str:
    """A name with its letters put together, as a person types them: some systems write a syllable down in its parts."""
    return unicodedata.normalize("NFC", text)


def _held(shelf: Shelf, field_: str, value: str) -> list[dict[str, str] | None]:
    """A regular expression held to every photo's name, or to every folder's: what it caught ({"1": …, "title": …}), None where it does not match."""
    def ask() -> list[dict[str, str] | None]:
        try:
            return names.asked(value, [composed(x) for x in (shelf.names if field_ == "name" else shelf.folders)])
        except TimeoutError as e:
            raise PolicyError(t("이 정규식은 너무 오래 걸립니다: {value}", value=value)) from e
    return shelf.keep(("re", field_, value), ask) if len(shelf) else []


def _matches(field_: str) -> Callable[[Shelf, Any], np.ndarray]:
    def test(s: Shelf, v: Any) -> np.ndarray:
        ok = np.array([x is not None for x in _held(s, field_, str(v))], bool)
        return ok[s.folder] if field_ == "folder" and len(s) else ok
    return test


def caught(asked: dict[str, Any], shelf: Shelf, row: int) -> dict[str, str]:
    """What all the regular expressions of some conditions caught in one photo."""
    out: dict[str, str] = {}
    for c in asked["of"]:
        if FIELDS[c["field"]].ops[c["op"]].value == "regex":
            out |= _held(shelf, c["field"], c["value"])[row if c["field"] == "name" else shelf.folder[row]] or {}
    return out


def _in_folder(s: Shelf, v: Any) -> np.ndarray:
    ok = np.array([_under(f, str(v)) for f in s.folders], bool)
    return ok[s.folder] if len(s) else np.zeros(0, bool)


def _when(s: Shelf, v: Any, after: bool) -> np.ndarray:
    try:
        at = (date.fromisoformat(str(v)) - EPOCH).days
    except ValueError as e:
        raise PolicyError(t("날짜를 읽을 수 없습니다: {value}", value=v)) from e
    return (s.day >= at) if after else (s.day >= 0) & (s.day <= at)


def _shape(s: Shelf, v: Any) -> np.ndarray:
    w, h = s.width.astype(np.float64), np.maximum(s.height, 1).astype(np.float64)
    r = w / h
    return (s.width > 0) & {"wide": r > 1.05, "tall": r < 0.95, "square": (r >= 0.95) & (r <= 1.05)}[str(v)]


def _like(level: str) -> Callable[[Shelf, Any], np.ndarray]:
    """Like some photo of a folder: a folder of examples stands for what is meant."""
    def test(s: Shelf, v: Any) -> np.ndarray:
        some = np.flatnonzero(_in_folder(s, v) & (s.norm > 0))
        if not len(some):
            return np.zeros(len(s), bool)
        if len(some) > 512:
            some = some[np.linspace(0, len(some) - 1, 512).astype(np.int64)]
        out = np.zeros(len(s), bool)

        def each(i: int, sims: np.ndarray) -> None:
            out[i:i + sims.shape[1]] = sims.max(0) >= float(level)
        cosines(s, unit(s.look[some]), each)
        return out & (s.norm > 0)
    return test


@dataclass(frozen=True)
class Op:
    label: str  # the condition as it reads: {} is where its value stands
    value: str  # text · regex · folder · number · date · choice · none
    test: Callable[[Shelf, Any], np.ndarray]
    choices: dict[str, str] | None = None  # of a choice: value -> words; None: what the photos have (`values`)


@dataclass(frozen=True)
class Field:
    label: str
    ops: dict[str, Op]
    values: Callable[[Shelf], Iterable[str]] | None = None


FIELDS: dict[str, Field] = {
    "name": Field(N_("파일 이름"), {
        "has": Op(N_("{} 이(가) 들어 있음"), "text", _text(lambda n, v: v in n)),
        "starts": Op(N_("{} (으)로 시작"), "text", _text(str.startswith)),
        "like": Op(N_("{} 꼴 (* 은 아무 글자)"), "text", _text(_glob)),
        "re": Op(N_("정규식 {} 에 맞음"), "regex", _matches("name"))}),
    "look": Field(N_("모습"), {
        # measured on a library of 42,288: of a folder's own photos 26, 65 and 87 % are so near to another of it, of others' 0.4, 5 and 22 %
        "0.8": Op(N_("{} 의 사진과 아주 닮음"), "folder", _like("0.8")),
        "0.75": Op(N_("{} 의 사진과 꽤 닮음"), "folder", _like("0.75")),
        "0.7": Op(N_("{} 의 사진과 조금 닮음"), "folder", _like("0.7"))}),
    "taken": Field(N_("찍은 때"), {
        "from": Op(N_("{} 부터"), "date", lambda s, v: _when(s, v, True)),
        "until": Op(N_("{} 까지"), "date", lambda s, v: _when(s, v, False)),
        "own": Op(N_("사진에 적혀 있음"), "none", lambda s, v: s.own.copy()),
        "none": Op(N_("사진에 적혀 있지 않음"), "none", lambda s, v: ~s.own)}),
    "place": Field(N_("찍은 곳"), {
        "own": Op(N_("사진에 적혀 있음"), "none", lambda s, v: ~np.isnan(s.lat)),
        "none": Op(N_("사진에 적혀 있지 않음"), "none", lambda s, v: np.isnan(s.lat))}),
    "camera": Field(N_("카메라"), {"is": Op(N_("{} (으)로 찍음"), "choice", lambda s, v: np.fromiter((c == v for c in s.camera), bool, len(s)))},
                    lambda s: s.camera),
    "kind": Field(N_("파일 종류"), {"is": Op("{}", "choice", lambda s, v: np.fromiter((k == v for k in s.kind), bool, len(s)))}, lambda s: s.kind),
    "shape": Field(N_("꼴"), {"is": Op("{}", "choice", _shape, SHAPES)}),
    "size": Field(N_("긴 쪽의 픽셀"), {
        "least": Op(N_("{} 이상"), "number", lambda s, v: np.maximum(s.width, s.height) >= float(v)),
        "most": Op(N_("{} 이하"), "number", lambda s, v: (s.width > 0) & (np.maximum(s.width, s.height) <= float(v)))}),
    "folder": Field(N_("지금 있는 폴더"), {"in": Op(N_("{} 안"), "folder", _in_folder), "re": Op(N_("정규식 {} 에 맞음"), "regex", _matches("folder"))}),
}


def holds(shelf: Shelf, asked: dict[str, Any] | None) -> np.ndarray:
    """Which photos hold to the conditions: {any: false, of: [{field, op, value}]}; to none asked, all do."""
    of = (asked or {}).get("of") or []
    if not of:
        return np.ones(len(shelf), bool)
    each = [shelf.keep(("holds", c["field"], c["op"], str(c.get("value", ""))), lambda c=c: FIELDS[c["field"]].ops[c["op"]].test(shelf, c.get("value", ""))) for c in of]
    return np.logical_or.reduce(each) if (asked or {}).get("any") else np.logical_and.reduce(each)


# ── the kinds of rule ─────────────────────────────────────────────────────

PLACES = {"yyyy": N_("연도"), "mm": N_("월"), "dd": N_("일"), "camera": N_("카메라"), "kind": N_("파일 종류")}


def _filled(shelf: Shelf, row: int, folder: str, caught: dict[str, str] | None = None) -> str | None:
    """A folder with places to fill ({yyyy}/{mm}), for one photo; None when the photo does not say what is asked. `caught`:
    what the regular expressions on its way caught ({1}, {title})."""
    known: dict[str, str] = {k: re.sub(r"[/\\\0]", " ", v).strip().lstrip(".") for k, v in ((caught or {}) | {"camera": shelf.camera[row]}).items()} | {"kind": shelf.kind[row]}
    if shelf.day[row] >= 0:
        d = EPOCH + timedelta(days=int(shelf.day[row]))
        known |= {"yyyy": f"{d.year:04d}", "mm": f"{d.month:02d}", "dd": f"{d.day:02d}"}
    out = folder
    for k in re.findall(r"\{(\w+)\}", folder):
        if not known.get(k):
            return None
        out = out.replace(f"{{{k}}}", known[k])
    return out


@dataclass(frozen=True)
class Kind:
    label: str
    about: str
    options: dict[str, dict[str, Any]]  # name -> {label, choices: {value: words}} or {label, folder: True}
    says: Callable[[dict[str, Any], Shelf, np.ndarray, "Hide | None", np.ndarray, dict[Any, Any]], np.ndarray] | None  # None: it names the folder itself (put)
    tries: tuple[dict[str, Any], ...] = ()  # what `fit` tries of it
    why: Callable[[dict[str, Any]], str] = lambda r: ""


KINDS: dict[str, Kind] = {
    "near": Kind(N_("비슷한 사진이 있는 폴더"), N_("이미 정리한 사진 가운데 가까운 것들이 어느 폴더에 있는지 봅니다."),
                 {"by": {"label": N_("무엇이 비슷한가"), "choices": {k: s.label for k, s in SIGNALS.items()}},
                  "within": {"label": N_("얼마나"), "by": {k: {str(v): w for v, w in s.within} for k, s in SIGNALS.items()}}},
                 _near, tuple({"by": k, "within": v} for k, s in SIGNALS.items() for v, _ in (s.within if k != "look" else s.within[:1])),
                 lambda r: SIGNALS[r["by"]].label),
    "dated": Kind(N_("이름의 날짜가 맞는 폴더"), N_("폴더 이름에 적힌 날짜와 찍은 날짜를 견줍니다. 2024-05-01, 20240501, 2024년 5월, 2024/05 를 알아봅니다."),
                  {"same": {"label": N_("맞는 것"), "choices": SAME}, "slack": {"label": N_("여유"), "choices": SLACK}},
                  _dated, tuple({"same": s, "slack": k} for s in SAME for k in (("0:0",) if s == "year" else ("0:0", "0:1", "0:7", "0:31", "31:31"))), lambda r: SAME[r["same"]]),
    "used": Kind(N_("요즘 넣은 폴더"), N_("이 사이트에서 최근에 사진을 옮겨 넣은 폴더를 앞에 둡니다."),
                 {"lately": {"label": N_("최근"), "choices": {str(k): w for k, w in LATELY.items()}}}, _used, (), lambda r: N_("요즘 넣은 폴더")),
    "put": Kind(N_("조건에 맞으면 이 폴더"), N_("조건에 맞는 사진에 이 폴더를 맨 앞에 제안합니다. 없는 폴더면 옮길 때 만듭니다."),
                {"to": {"label": N_("폴더"), "folder": True, "places": PLACES}}, None),
}
HOW: dict[str, tuple[str, float]] = {"must": (N_("꼭 맞아야"), 2.0), "much": (N_("많이"), 3.0), "some": (N_("보통"), 2.0), "little": (N_("조금"), 1.0)}


def tables(shelf: Shelf | None = None) -> dict[str, Any]:
    """The three tables in the reader's language, for the page to draw a policy and its editor from; with a shelf, what its
    photos have for a choice that is theirs (their cameras, their kinds of file), the most frequent first."""
    def said(o: dict[str, Any]) -> dict[str, Any]:
        out = {"label": t(o["label"])}
        for k in ("choices", "places"):
            if k in o:
                out[k] = [[v, t(w)] for v, w in o[k].items()]
        if "by" in o:
            out["by"] = {k: [[v, t(w)] for v, w in c.items()] for k, c in o["by"].items()}
        return out | ({"folder": True} if o.get("folder") else {})

    def values(f: Field) -> list[list[str]]:
        n: dict[str, int] = defaultdict(int)
        for v in (f.values(shelf) if shelf is not None and f.values else ()):
            if v:
                n[v] += 1
        return [[v, v] for v, _ in sorted(n.items(), key=lambda x: (-x[1], x[0]))[:60]]
    return {
        "kinds": [{"id": k, "label": t(x.label), "about": t(x.about), "options": {n: said(o) for n, o in x.options.items()}} for k, x in KINDS.items() if x.says is not None],
        "how": [[k, t(w)] for k, (w, _) in HOW.items()],
        "blocks": [{"id": k, "label": t(b.label), "about": t(b.about), "exits": [[e, t(w)] for e, w in b.exits.items()]} for k, b in BLOCKS.items()],
        "levels": [[k, t(w)] for k, w in LEVELS.items()],
        "places": [[k, t(w)] for k, w in PLACES.items()],
        "fields": [{"id": k, "label": t(f.label), "ops": [{"id": o, "label": t(x.label), "value": x.value,
                    "choices": [[v, t(w)] for v, w in x.choices.items()] if x.choices else values(f) if x.value == "choice" else []} for o, x in f.ops.items()]} for k, f in FIELDS.items()],
    }


# ── a policy, read ────────────────────────────────────────────────────────


def _folder(v: Any) -> str:
    """A folder as the library names it (portal/photoindex.py label): '' the top, a '/' first for one outside it."""
    out = "/" if str(v or "").strip().startswith("/") else ""
    parts = [p.strip() for p in str(v or "").replace("\\", "/").split("/") if p.strip()]
    if any(p.startswith(".") or "\0" in p for p in parts) or len("/".join(parts)) > 400:
        raise PolicyError(t("쓸 수 없는 폴더 이름입니다: {name}", name=str(v)[:80]))
    return out + "/".join(parts) if parts else ""


def conditions(d: Any) -> dict[str, Any]:
    """Conditions as kept, from what a page sent: only what the tables know."""
    of = []
    for c in (d.get("of") if isinstance(d, dict) else None) or []:
        f = FIELDS.get(str(c.get("field"))) if isinstance(c, dict) else None
        op = f.ops.get(str(c.get("op"))) if f else None
        if not op:
            raise PolicyError(t("모르는 조건입니다."))
        v = str(c.get("value") if c.get("value") is not None else "").strip()[:200]
        if op.value in ("text", "regex"):
            v = str(c.get("value") or "")[:200] if op.value == "regex" else str(c.get("value") or "")[:200].lstrip()  # a space at its end is meant
        if op.value == "folder":
            v = _folder(v)
        elif op.value == "number":
            if not re.fullmatch(r"\d{1,6}", v):
                raise PolicyError(t("{field}: 수를 적으세요.", field=t(f.label)))
        elif op.value == "date":
            _when(EMPTY, v, True)
        elif op.value == "choice" and op.choices and v not in op.choices:
            raise PolicyError(t("모르는 조건입니다."))
        elif op.value in ("text", "regex", "choice") and not v:
            raise PolicyError(t("{field}: 값을 적으세요.", field=t(f.label)))
        elif op.value == "regex":
            pattern(v)
        of.append({"field": c["field"], "op": c["op"], "value": "" if op.value == "none" else v})
    if len(of) > MOST_RULES:
        raise PolicyError(t("조건은 {n}개까지입니다.", n=MOST_RULES))
    return {"any": bool(d.get("any")) if isinstance(d, dict) else False, "of": of}


def listed(rules: Any, places: tuple[str, ...] = tuple(PLACES)) -> list[dict[str, Any]]:
    """Rules as kept, from what a page sent (or an earlier version kept): each with every option of its kind."""
    if not isinstance(rules, list):
        raise PolicyError(t("정책을 읽을 수 없습니다."))
    if len(rules) > MOST_RULES:
        raise PolicyError(t("규칙은 {n}개까지입니다.", n=MOST_RULES))
    out = []
    for r in rules:
        kind = KINDS.get(str(r.get("kind"))) if isinstance(r, dict) else None
        if kind is None:
            raise PolicyError(t("모르는 규칙입니다."))
        one: dict[str, Any] = {"kind": r["kind"], "on": r.get("on") is not False, "how": r.get("how") if r.get("how") in HOW else "some", "if": conditions(r.get("if") or {})}
        for name, o in kind.options.items():
            v = r.get(name)
            if o.get("folder"):
                one[name] = _goes(v, places)
                continue
            may = o["by"][one["by"]] if "by" in o else o["choices"]
            got = next((k for k in may if str(k) == str(v) or _number(k) == _number(v) is not None), None)
            one[name] = got if got is not None else next(iter(may))
        if kind.says is None and not one["if"]["of"]:
            raise PolicyError(t("'{rule}' 규칙에는 조건이 하나는 있어야 합니다.", rule=t(kind.label)))
        out.append(one)
    return out


def _goes(v: Any, places: Iterable[str]) -> str:
    """A folder photos go to, with places to fill that are among these."""
    to = _folder(v).strip("/")
    if not to:
        raise PolicyError(t("넣을 폴더를 적으세요."))
    if bad := [k for k in re.findall(r"\{([^}]*)\}", to) if k not in places]:
        raise PolicyError(t("{{{name}}} 은(는) 쓸 수 없는 자리입니다.", name=bad[0]))
    return to


# ── a policy as a flow ────────────────────────────────────────────────────


@dataclass(frozen=True)
class Block:
    label: str
    about: str
    exits: dict[str, str]  # exit -> words; each leads to a block, or ('') to the end


BLOCKS: dict[str, Block] = {
    "ask": Block(N_("조건으로 나누기"), N_("사진마다 조건을 묻고, 맞으면 한쪽으로, 아니면 다른 쪽으로 보냅니다."), {"yes": N_("맞으면"), "no": N_("아니면")}),
    "folder": Block(N_("이 폴더로"), N_("여기 온 사진에 이 폴더를 제안합니다. 없는 폴더면 옮길 때 만듭니다. 이어지는 화살표가 있으면 그다음 후보도 함께 찾습니다."), {"then": N_("다음 후보")}),
    "weigh": Block(N_("견주어 고르기"), N_("폴더마다 점수를 매겨 높은 것부터 제안합니다. 첫 제안이 약하면 다른 쪽으로 보내, 그쪽의 말을 앞에 둘 수 있습니다."), {"unsure": N_("약하면")}),
}
LEVELS = {"0": N_("제안할 폴더가 없을 때"), "0.3": N_("첫 제안이 30% 아래일 때"), "0.5": N_("첫 제안이 50% 아래일 때"), "0.7": N_("첫 제안이 70% 아래일 때")}


def flow_of(rules: list[dict[str, Any]]) -> dict[str, Any]:
    """A list of rules as the flow that says the same: each condition with a folder asks in its turn, and what it does not
    settle goes on to the next; the rules that score stand together at the end. A rule that was off is a block nothing leads to."""
    named = [r for r in rules if KINDS[r["kind"]].says is None]
    scored = [r for r in rules if KINDS[r["kind"]].says is not None]
    on = [r for r in named if r["on"]]
    blocks: list[dict[str, Any]] = []
    last = f"b{2 * len(on) + 1}" if scored else ""
    for i, r in enumerate(on):
        then = f"b{2 * i + 3}" if i + 1 < len(on) else last
        blocks += [{"id": f"b{2 * i + 1}", "kind": "ask", "if": r["if"], "yes": f"b{2 * i + 2}", "no": then}, {"id": f"b{2 * i + 2}", "kind": "folder", "to": r["to"], "then": then}]
    if scored:
        blocks.append({"id": last, "kind": "weigh", "rules": scored, "level": "0", "unsure": ""})
    for r in named:
        if not r["on"]:
            n = len(blocks)
            blocks += [{"id": f"b{n + 1}", "kind": "ask", "if": r["if"], "yes": f"b{n + 2}", "no": ""}, {"id": f"b{n + 2}", "kind": "folder", "to": r["to"], "then": ""}]
    return {"start": blocks[0]["id"] if on or scored else "", "blocks": blocks}


def rules_of(p: dict[str, Any]) -> dict[str, Any]:
    """What of a flow a list of rules can say, for a release from before there were flows: down its main way, each condition
    whose "yes" names a folder, then what weighs. A flow that was such a list is that list again."""
    by, out, seen = {b["id"]: b for b in p["blocks"]}, [], set()
    old = lambda b: not any(FIELDS[c["field"]].ops[c["op"]].value == "regex" for c in b["if"]["of"])  # noqa: E731 — it knew no regular expression

    def named(b: dict[str, Any], on: bool) -> None:
        to = by.get(b["yes"])
        if to and to["kind"] == "folder" and old(b) and all(k in PLACES for k in re.findall(r"\{([^}]*)\}", to["to"])):
            out.append({"kind": "put", "on": on, "how": "some", "if": b["if"], "to": to["to"]})
            seen.add(to["id"])
    b = by.get(p["start"])
    while b:
        seen.add(b["id"])
        if b["kind"] == "ask":
            named(b, True)
        elif b["kind"] == "weigh":
            out += [r for r in b["rules"] if old(r)]
        b = by.get(b[list(BLOCKS[b["kind"]].exits)[-1]])
    for b in p["blocks"]:
        if b["kind"] == "ask" and b["id"] not in seen:
            named(b, False)
    return {"rules": out[:MOST_RULES]}


def as_rules(p: dict[str, Any]) -> bool:
    """Whether a list of rules says all of a flow: it comes back from one as it was, but for what its blocks are called."""
    names = {"id", *(e for b in BLOCKS.values() for e in b.exits)}

    def plain(f: dict[str, Any]) -> Any:
        at = {b["id"]: i for i, b in enumerate(f["blocks"])}
        return at.get(f["start"]), [{k: at.get(v) if k in names else v for k, v in b.items()} for b in f["blocks"]]
    return plain(p) == plain(flow_of(rules_of(p)["rules"]))


def policy(d: Any) -> dict[str, Any]:
    """A policy as kept, from what a page sent: a flow with every block whole — or a list of rules, as the flow that says the same."""
    if isinstance(d, dict) and "rules" in d:
        return flow_of(listed(d["rules"]))
    blocks = d.get("blocks") if isinstance(d, dict) else None
    if not isinstance(blocks, list) or not all(isinstance(b, dict) and b.get("kind") in BLOCKS and re.fullmatch(r"[a-z0-9]{1,12}", str(b.get("id"))) for b in blocks):
        raise PolicyError(t("정책을 읽을 수 없습니다."))
    if len(blocks) > MOST_BLOCKS:
        raise PolicyError(t("블록은 {n}개까지입니다.", n=MOST_BLOCKS))
    known = {b["id"] for b in blocks}
    if len(known) != len(blocks) or any(b.get(e) and b[e] not in known for b in blocks for e in BLOCKS[b["kind"]].exits) or (d.get("start") and d["start"] not in known):
        raise PolicyError(t("정책을 읽을 수 없습니다."))
    out = []
    asked = {b["id"]: conditions(b.get("if") or {}) for b in blocks if b["kind"] == "ask"}
    places = {*PLACES, *(k for c in asked.values() for x in c["of"] if FIELDS[x["field"]].ops[x["op"]].value == "regex" for k in groups(x["value"]))}
    for b in blocks:
        one: dict[str, Any] = {"id": b["id"], "kind": b["kind"]}
        if b["kind"] == "ask":
            one["if"] = asked[b["id"]]
            if not one["if"]["of"]:
                raise PolicyError(t("조건을 하나는 적으세요."), b["id"])
        elif b["kind"] == "folder":
            try:
                one["to"] = _goes(b.get("to"), places)
            except PolicyError as e:
                raise PolicyError(str(e), b["id"]) from e
        else:
            one["rules"] = listed(b.get("rules") or [])
            if any(KINDS[r["kind"]].says is None for r in one["rules"]):
                raise PolicyError(t("모르는 규칙입니다."), b["id"])
            one["level"] = str(b.get("level")) if str(b.get("level")) in LEVELS else "0"
        out.append(one | {e: str(b.get(e) or "") for e in BLOCKS[b["kind"]].exits})
    made = {"start": str(d.get("start") or ""), "blocks": out}
    ordered(made)
    return made


def groups(value: str) -> list[str]:
    """The names of what a regular expression's brackets catch: 1, 2 … and those that were given one."""
    p = pattern(value)
    return [*(str(i) for i in range(1, p.groups + 1)), *p.groupindex]


def ordered(p: dict[str, Any]) -> list[dict[str, Any]]:
    """The blocks a photo can come to, each after all that lead to it. An arrow that leads back is refused: a photo goes one way."""
    by = {b["id"]: b for b in p["blocks"]}
    out: list[dict[str, Any]] = []
    done: dict[str, bool] = {}  # block -> whether all that follows it was seen to; False: we are below it

    def down(i: str) -> None:
        if not i or done.get(i):
            return
        if i in done:
            raise PolicyError(t("화살표가 왔던 블록으로 돌아갑니다. 사진은 한 방향으로만 지나갑니다."), i)
        done[i] = False
        for e in BLOCKS[by[i]["kind"]].exits:
            down(by[i][e])
        done[i] = True
        out.append(by[i])
    for b in [p["start"], *by]:  # what nothing leads to must be no ring either: it may be joined later
        down(b)
    out.reverse()
    reach = {p["start"]}
    for b in out:
        if b["id"] in reach:
            reach |= {b[e] for e in BLOCKS[b["kind"]].exits}
    return [b for b in out if b["id"] in reach]


def _number(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


START: list[dict[str, Any]] = [{"kind": "near", "by": "look"}, {"kind": "near", "by": "time"}]  # what a new library begins with, until it is fitted


# ── a policy, asked ───────────────────────────────────────────────────────


def _says(rule: dict[str, Any], shelf: Shelf, rows: np.ndarray, hide: Hide | None, allowed: np.ndarray, kept: dict[Any, Any]) -> np.ndarray:
    """What one rule says of every folder for each photo: nan where it says nothing. `kept`: what was found near these photos."""
    said = np.array(KINDS[rule["kind"]].says(rule, shelf, rows, hide, allowed, kept), np.float32)  # type: ignore[misc]
    if rule["if"]["of"]:
        said[~holds(shelf, rule["if"])[rows]] = np.nan
    return said


def together(rules: list[dict[str, Any]], shelf: Shelf, rows: np.ndarray, hide: Hide | None = None, kept: dict[Any, Any] | None = None,
             told: dict[Any, np.ndarray] | None = None) -> tuple[np.ndarray, list[np.ndarray]]:
    """The folders' scores for each photo, -1 for a folder that is out, and what each rule said. The rules that must hold are
    asked first: the others look only at what is in the folders these leave. `told`: answers kept from one call to the next."""
    kept, told = {} if kept is None else kept, {} if told is None else told
    allowed = np.broadcast_to(shelf.target, (len(rows), len(shelf.folders))).copy()
    said: list[np.ndarray] = [np.zeros(0)] * len(rules)
    musts: tuple[str, ...] = ()
    for i in sorted(range(len(rules)), key=lambda i: (rules[i]["how"] != "must", rules[i]["kind"] == "near", i)):
        r = rules[i]
        one = _word(r)
        if (one, musts) not in told:
            if len(told) >= 80:  # a row a photo, a column a folder: not without end
                told.clear()
            told[one, musts] = _says(r, shelf, rows, hide, allowed, kept)
        said[i] = told[one, musts]
        if r["how"] == "must":
            allowed &= np.isnan(said[i]) | (said[i] > 0)
            musts = (*musts, one)
    total, weight = np.zeros(allowed.shape, np.float32), np.zeros((len(rows), 1), np.float32)
    for r, s in zip(rules, said):
        silent = np.isnan(s)
        total += HOW[r["how"]][1] * np.where(silent, 0, s)
        weight += HOW[r["how"]][1] * ~silent.all(1, keepdims=True)
    return np.where(allowed, total / np.where(weight > 0, weight, 1), -1), said


def _word(rule: dict[str, Any]) -> str:
    """A rule but for how much it counts."""
    return repr(sorted((k, repr(v)) for k, v in rule.items() if k not in ("how", "on")))


def _puts(rules: list[dict[str, Any]], shelf: Shelf, rows: np.ndarray) -> list[list[tuple[int, str]]]:
    """The folders these rules name outright for each photo, while a policy is made: (the rule, the folder), in their order."""
    out: list[list[tuple[int, str]]] = [[] for _ in rows]
    for i, r in enumerate(rules):
        if r["on"] and KINDS[r["kind"]].says is None:
            ok = holds(shelf, r["if"])[rows]
            for j in np.flatnonzero(ok):
                if to := _filled(shelf, int(rows[j]), r["to"]):
                    out[j].append((i, to))
    return out


@dataclass
class Walk:
    """What a flow said of some photos: of each the folders it would go to, best first ({folder, score, why: [[block, rule,
    how much]], new}), and its way ([block, exit], the last with the exit it did not take when it ended there)."""
    folders: list[list[dict[str, Any]]]
    ways: list[list[list[str]]]


def walk(p: dict[str, Any], shelf: Shelf, rows: np.ndarray, hide: Hide | None = None, most: int = SHOWN, here: bool = False) -> Walk:
    """Sends photos down the flow. `here`: the folder a photo is in may be named (a trial's question), else it is left out."""
    known = {f: i for i, f in enumerate(shelf.folders)}
    n = len(rows)
    strong: list[list[dict[str, Any]]] = [[] for _ in range(n)]
    weak: list[list[dict[str, Any]]] = [[] for _ in range(n)]
    ways: list[list[list[str]]] = [[] for _ in range(n)]
    got: list[dict[str, str]] = [{} for _ in range(n)]
    trust = [1.0] * n
    at: dict[str, list[int]] = {p["start"]: list(range(n))}

    def on(b: dict[str, Any], exit_: str, some: Iterable[int]) -> None:
        for j in some:
            ways[j].append([b["id"], exit_])
            at.setdefault(b[exit_], []).append(j)

    for b in ordered(p):
        some = at.get(b["id"])
        if not some:
            continue
        if b["kind"] == "ask":
            ok = holds(shelf, b["if"])[rows[some]]
            yes = [j for j, x in zip(some, ok) if x]
            for j in yes:
                got[j] = got[j] | caught(b["if"], shelf, int(rows[j]))
            on(b, "yes", yes)
            on(b, "no", [j for j, x in zip(some, ok) if not x])
        elif b["kind"] == "folder":
            for j in some:
                to = _filled(shelf, int(rows[j]), b["to"], got[j])
                if to and (here or to != shelf.folders[shelf.folder[rows[j]]]):
                    strong[j].append({"folder": to, "score": trust[j], "why": [[b["id"], 0, 1.0]], "new": to not in known})
            on(b, "then", some)
        else:
            use = [i for i, r in enumerate(b["rules"]) if r["on"]]
            score, said = together([b["rules"][i] for i in use], shelf, rows[some], hide)
            level = float(b["level"])
            for k, j in enumerate(some):
                mine: list[dict[str, Any]] = []
                for f in np.argsort(-score[k], kind="stable")[:most + 1] if use else ():
                    if score[k, f] < LEAST or len(mine) >= most:
                        break
                    if here or shelf.folders[f] != shelf.folders[shelf.folder[rows[j]]]:
                        mine.append({"folder": shelf.folders[f], "score": round(float(score[k, f]), 4), "new": False,
                                     "why": [[b["id"], i, round(float(x[k, f]), 3)] for i, x in zip(use, said) if x[k, f] > 0]})
                if b["unsure"] and (not mine or mine[0]["score"] < level):
                    weak[j] = mine + weak[j]
                    trust[j] = min(trust[j], max(level, FALLEN))
                    on(b, "unsure", [j])
                else:
                    strong[j] += mine
                    ways[j].append([b["id"], ""])
    out = []
    for a_, b_ in zip(strong, weak):
        once: dict[str, dict[str, Any]] = {}
        for x in a_ + b_:
            once.setdefault(x["folder"], x)
        out.append(list(once.values())[:most])
    return Walk(out, ways)


def suggest(p: dict[str, Any], shelf: Shelf, rows: np.ndarray, most: int = SHOWN) -> list[list[dict[str, Any]]]:
    """For each photo the folders it would go to, best first."""
    return walk(p, shelf, rows, most=most).folders


def natural(text: str) -> tuple[Any, ...]:
    """What names are put in order by, as a person counts: 2 before 10, whichever way the letters were written down."""
    parts = re.split(r"(\d+)", unicodedata.normalize("NFC", text).casefold())
    return tuple(int(x) if i % 2 else x for i, x in enumerate(parts))


def way(folder: str) -> tuple[Any, ...]:
    """The order of folders: each before what is in it, the ones beside each other by their names."""
    return tuple(natural(x) for x in folder.split("/")) if folder else ()


def find(shelf: Shelf, asked: np.ndarray | None, where: dict[str, Any] | None, but: int | None = None, folder: str | None = None, by_name: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """The photos that hold to `where`, the most like `asked` (a vector) first — or, with none, the newest, or `by_name` the
    first page first: (rows, how like). `folder`: the ones in it alone, not in what is under it."""
    among = holds(shelf, where)
    if folder is not None:
        among = among & (shelf.folder == (shelf.folders.index(folder) if folder in shelf.folders else -1))
    if but is not None:
        among = among & (shelf.ids != but)
    if asked is None:
        rows = np.flatnonzero(among)
        if by_name:
            return np.array(sorted(rows.tolist(), key=lambda i: (way(shelf.folders[shelf.folder[i]]), natural(shelf.names[i]))), np.int64), np.zeros(0, np.float32)
        return rows[np.argsort(-np.nan_to_num(shelf.taken[rows], nan=-np.inf), kind="stable")], np.zeros(0, np.float32)
    sims = np.zeros(len(shelf), np.float32)

    def each(i: int, s: np.ndarray) -> None:
        sims[i:i + s.shape[1]] = s[0]
    cosines(shelf, unit(asked[None]), each)
    rows = np.flatnonzero(among & (shelf.norm > 0))
    rows = rows[np.argsort(-sims[rows], kind="stable")]
    return rows, sims[rows]


# ── how good a policy is, by what is already put away ─────────────────────


def _asked(shelf: Shelf, n: int, seed: int) -> np.ndarray:
    """Photos to ask about: any that stand in a folder that takes more and holds others besides."""
    held = np.bincount(shelf.folder[shelf.examples], minlength=len(shelf.folders)) if len(shelf) else np.zeros(0)
    may = np.flatnonzero(shelf.examples & (held[shelf.folder] > 1))
    return np.sort(np.random.default_rng(seed).choice(may, n, replace=False)) if len(may) > n else may


def _itself(shelf: Shelf) -> Hide:
    return lambda rows, part: np.arange(len(shelf))[part][None] == rows[:, None]


def _its_day(shelf: Shelf) -> Hide:
    """The photo, and every other of its day: as when it is the first of that day to be put away."""
    return lambda rows, part: (shelf.day[part][None] == shelf.day[rows][:, None]) & (shelf.day[rows][:, None] >= 0) | (np.arange(len(shelf))[part][None] == rows[:, None])


def _ranks(shelf: Shelf, rows: np.ndarray, score: np.ndarray, named: list[list[tuple[int, str]]] | None = None) -> np.ndarray:
    """Where the folder each photo is in stands among those suggested, 0 the first; a large number when it is not."""
    mine = shelf.folder[rows]
    right = score[np.arange(len(rows)), mine]
    before = (score > right[:, None]) | ((score == right[:, None]) & (np.arange(score.shape[1])[None] < mine[:, None]))  # as suggest() orders them
    rank = np.where(right > 0, before.sum(1), 10 ** 6)
    for j, puts in enumerate(named or []):
        if puts:
            folders = list(dict.fromkeys(f for _, f in puts))
            own = shelf.folders[mine[j]]
            rank[j] = folders.index(own) if own in folders else rank[j] + len(folders)
    return rank


def _share(rank: np.ndarray, below: int) -> float:
    return round(float((rank < below).mean()), 4) if len(rank) else 0.0


def trial(p: dict[str, Any], shelf: Shelf, n: int = ASKED, seed: int = 1) -> dict[str, Any]:
    """How the policy does on photos already put away, each taken out in turn: how often the folder it is in comes first,
    and among those shown; `fresh` the same with every photo of its day taken out with it; `sure` the score from which the
    first folder was right SURE of the time, and how many photos have it. Of the flow, `arrows`: how many went by each
    ("b1.yes"), and `blocks`: of the photos whose first folder a block gave, how many there were and how many were right."""
    rows = _asked(shelf, n, seed)
    if not len(rows):
        return {"n": 0}
    own = [shelf.folders[f] for f in shelf.folder[rows]]
    out: dict[str, Any] = {"n": len(rows)}
    for name, hide in (("", _itself(shelf)), ("fresh", _its_day(shelf))):
        went = walk(p, shelf, rows, hide, here=True)
        rank = np.array([next((i for i, x in enumerate(f) if x["folder"] == mine), 10 ** 6) for f, mine in zip(went.folders, own)])
        got = {"first": _share(rank, 1), "shown": _share(rank, SHOWN)}
        if name:
            out[name] = got
            continue
        out |= got
        top = np.array([f[0]["score"] if f else 0.0 for f in went.folders])
        order = np.argsort(-top, kind="stable")
        right = np.cumsum(rank[order] == 0) / np.arange(1, len(order) + 1)
        good = np.flatnonzero((right >= SURE) & (np.arange(len(order)) >= min(19, len(order) - 1)))
        out["sure"] = {"score": round(float(top[order[good[-1]]]), 4), "share": round((good[-1] + 1) / len(order), 4), "right": round(float(right[good[-1]]), 4)} if len(good) else None
        arrows: dict[str, int] = defaultdict(int)
        blocks: dict[str, list[int]] = {}
        for f, way_, r in zip(went.folders, went.ways, rank):
            for b, e in way_:
                arrows[f"{b}.{e}"] += 1
            if f:
                gave = blocks.setdefault(f[0]["why"][0][0] if f[0]["why"] else "", [0, 0])
                gave[0] += 1
                gave[1] += int(r == 0)
        out |= {"arrows": dict(arrows), "blocks": blocks}
    return out


def _mined(shelf: Shelf) -> list[dict[str, Any]]:
    """Conditions that already say a folder: nearly all that hold to one are in it (the screenshots, one camera's photos)."""
    ex = np.flatnonzero(shelf.examples)
    if not len(ex):
        return []
    count = np.bincount(shelf.folder[ex], minlength=len(shelf.folders))
    groups: dict[tuple[str, str, str], list[int]] = defaultdict(list)
    for i in ex:
        start = re.match(r"[^\W\d_]{3,}[\W_]", shelf.low[i])  # the word it begins with, and what parts it from the rest
        if start:
            groups["name", "starts", start[0]].append(i)
        for f, v in (("camera", shelf.camera[i]), ("kind", shelf.kind[i])):
            if v:
                groups[f, "is", v].append(i)
    found = []
    for (f, op, v), rows in groups.items():
        at = np.bincount(shelf.folder[rows], minlength=len(shelf.folders))
        top = int(at.argmax())
        if len(rows) >= FEW and at[top] / len(rows) >= PURE and count[top] < 0.8 * len(ex):
            found.append((len(rows), {"kind": "put", "to": shelf.folders[top], "if": {"of": [{"field": f, "op": op, "value": v}]}}))
    seen: set[str] = set()
    out = []
    for _, r in sorted(found, key=lambda x: -x[0]):
        if r["to"] and r["to"] not in seen:
            seen.add(r["to"])
            out.append(r)
    return out[:6]


def fit(shelf: Shelf, n: int = ASKED, seed: int = 2) -> dict[str, Any]:
    """A policy made for this library: beginning with none, the rule that makes it right most often is added, one at a time,
    while one still does; then how much each counts is settled. `trial` asks about other photos than these and says how good
    it came out."""
    rows = _asked(shelf, min(n, max(100, 10 ** 6 // max(len(shelf.folders), 1))), seed)
    if len(rows) < 20:
        return flow_of(listed(START))
    tries = [listed([{"kind": k, **o}])[0] for k, x in KINDS.items() for o in x.tries]
    hides: tuple[tuple[Hide, dict[Any, Any], dict[Any, np.ndarray]], ...] = ((_itself(shelf), {}, {}), (_its_day(shelf), {}, {}))

    def worth(rules: list[dict[str, Any]], named: list[list[tuple[int, str]]] | None = None) -> float:
        out = 0.0
        for hide, kept, told in hides:
            rank = _ranks(shelf, rows, together(rules, shelf, rows, hide, kept, told)[0], named)
            out += 0.6 * _share(rank, 1) + 0.4 * _share(rank, SHOWN)
        return out / len(hides)

    def best_of(may: list[list[dict[str, Any]]]) -> tuple[float, list[dict[str, Any]]]:
        """The first of the policies that does best."""
        return max(((worth(x), -i, x) for i, x in enumerate(may)), key=lambda x: x[:2], default=(0.0, 0, []))[::2]

    def alike_of(r: dict[str, Any]) -> tuple[Any, ...]:
        """What a policy has once: one rule of a kind and of what it goes by. (The day and the month of a name are two: the
        month puts the other folders out, the day says which of what is left.)"""
        return r["kind"], r.get("by"), r.get("same")

    chosen: list[dict[str, Any]] = []
    best = 0.0
    while len(chosen) < 5:
        got, step = best_of([[*chosen, {**r, "how": how}] for r in tries for how in ("some", "must") if alike_of(r) not in map(alike_of, chosen)])
        if got < best + GAIN:
            break
        best, chosen = got, step
    for i in range(len(chosen)):  # then how much each counts, and how near is near
        same = [r for r in tries if alike_of(r) == alike_of(chosen[i])]
        got, step = best_of([[*chosen[:i], {**r, "how": how}, *chosen[i + 1:]] for r in same for how in HOW])
        if got > best + GAIN / 4:
            best, chosen = got, step
    puts: list[dict[str, Any]] = []
    for r in _mined(shelf):
        one = listed([r])[0]
        got = worth(chosen, _puts([*puts, one], shelf, rows))
        if got > best + GAIN / 4:
            best, puts = got, [*puts, one]
    return flow_of([*puts, *chosen] if chosen or puts else listed(START))


EMPTY = Shelf(np.zeros(0, np.int64), [], np.zeros(0, np.int64), [], np.zeros(0, bool), np.zeros(0, bool), np.zeros(0), np.zeros(0, bool),
              np.zeros(0), np.zeros(0), [], np.zeros(0, np.int64), np.zeros(0, np.int64), np.zeros((0, 1), np.int8))
