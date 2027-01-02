"""The policy of a person's photo folders: which folder a photo would go to, said as rules they put together themselves
(docs/photos.md §3).

A policy is a flow of blocks (portal/blockflow.py), down which each photo goes one way. What is everybody's there is a photo's
too: a block that asks and one that makes a value, the variables, how texts compare. What is said here is what a photo is: what
can be asked of it (FIELDS), what is known of each from the start (OWN), and two blocks of its own (BLOCKS), one that names a
folder (`folder`) and one that weighs all the folders against each other (`weigh`) and sends on the photos it is not sure of.
KIT is all of it; `walk` sends photos down.

What weighs is rules. Each looks at one thing — what is in the picture, when or where it was taken, how its file or the
folders are named, where the person last put photos — and gives every folder a number from 0 to 1, or says nothing. No rule
stands above the others: the likeness of two pictures (the search's vectors) is one of them, a date another. How
much a rule counts is the person's (HOW), and so is for which photos it is asked (`if`). Together:

    a folder's score  =  the sum of  weight · what the rule says  over the rules that say something, by their weights;
    a rule that must hold (`must`) also puts out every folder it gives 0; one it says nothing of stays in.

What a rule can be is KINDS, what a photo can be near by is SIGNALS: tables, as FIELDS and BLOCKS are, which the page draws its
editor from (`tables`), so a new kind is a line here and nothing in the page.

Nothing here touches a file: `Shelf` holds what the index knows of the photos (portal/photoindex.py) as columns.

    walk      some photos down a flow: the folders for each, with why, and the way it went
    find      the photos like one, among those that hold to some conditions
    trial     how often a policy would have been right about photos the person has already put away
    fit       a policy put together from the person's own folders, each rule kept only if it makes it right more often
    flow_of   a list of rules, as a policy was before it was a flow, as the flow that says the same
    worded    a policy from before there were variables in every text, as it is written now; `unworded` the way back
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from calendar import monthrange
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, timezone
from typing import Any

import numpy as np

from . import blockflow, photoeye, variables
from .blockflow import Block, Field, Known, Op, Own, Param, Reading, Trip, compare
from .blockflow import FlowError as PolicyError
from .i18n import N_, t
from .photoeye import CHUNK, Eye, unit
from .variables import composed, natural, seen

DAY = 86400.0
NEIGHBOURS = 20  # of the likeness: how many of the nearest photos speak
DEEP = 2000  # and how many are kept for when some folders are out (a twentieth of a large library)
CROWD = 200  # of the time, the place and the number: how many on either side
SPREAD = 0.06  # of the likeness: how much further (a cosine) a photo may be than the nearest before it hardly counts
ASKED = 400  # photos a trial asks about
SURE = 0.95  # what is called sure: a score from which a trial's first folder was right this often
GAIN = 0.01  # a rule `fit` keeps makes the policy better by at least this
MOST_RULES = 20
FALLEN = 0.3  # how sure a folder named outright is, at the most, when what was weighed before it said too little
SHOWN = 5  # folders suggested for a photo
LEAST = 0.01  # a score below which a folder is not worth naming
PURE, FEW = 0.9, 25  # a condition `fit` may turn into a rule: this much of what holds to it is in one folder, at least so many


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
    paths: list[str] = field(default_factory=list)  # the folders as the storage place names them
    top: str = ""  # and the library's own
    turn: int = 0  # of the index, when it was made (portal/photoindex.py)
    right: np.ndarray = field(default_factory=lambda: np.zeros(0, bool))  # the person said of these that they are where they belong
    decided: np.ndarray = field(default_factory=lambda: np.zeros(0, bool))  # where they stand here is what the person decided, not where the file is (`placed`)
    eye: Eye | None = None  # how the person's folders taught it to look (portal/photoeye.py); None: as the model sees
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
    def seen(self) -> np.ndarray:
        """What each photo is to the eye the folders taught, length 1; zeros for one that was not looked at."""
        return self.keep("seen", lambda: self.eye.sees(self.look))  # type: ignore[union-attr]

    def untaught(self) -> None:
        """What was kept of how the eye saw before it was taught anew goes."""
        for k in [k for k in self._kept if k == "seen" or (isinstance(k, tuple) and k[0] == "only")]:
            del self._kept[k]

    def without(self, rows: np.ndarray | None) -> Shelf:
        """The shelf with an eye that was taught by all the photos but these: what is asked about them then is a fair question.
        None: with none, as the model sees."""
        if self.eye is None:
            return self
        out = replace(self, eye=None if rows is None else photoeye.without(self, rows), _kept=dict(self._kept))
        out.untaught()
        return out

    def only(self, top: str) -> Shelf:
        """The same photos, of which those in the folders under `top` alone are examples, and those folders alone may be named."""
        def made() -> Shelf:
            if self.eye is not None:
                self.seen  # noqa: B018 — worked out once, for all of these
            into = np.array([f != top and _under(f, top) for f in self.folders], bool)
            return replace(self, target=self.target & into, _kept={k: v for k, v in self._kept.items() if k not in ("examples", "placed", "deep") and not (isinstance(k, tuple) and k[0] in ("line", "only"))})
        return self.keep(("only", top), made)

    def placed(self, put: dict[int, str]) -> Shelf:
        """The same photos, some of them where the person has decided that they go (id -> the folder, as the library names it), though
        their files are not there yet: no more to be put away, and examples to the others from then on."""
        if not put:
            return self
        folders, paths, target = list(self.folders), list(self.paths), self.target.tolist()
        known = {f: i for i, f in enumerate(folders)}
        ids = np.array(sorted(put), np.int64)
        rows = np.searchsorted(self.ids, ids)
        ok = rows < len(self)
        ok[ok] &= self.ids[rows[ok]] == ids[ok]
        folder, waiting, decided = self.folder.copy(), self.waiting.copy(), np.zeros(len(self), bool)
        for i, r in zip(ids[ok].tolist(), rows[ok]):
            to = put[i]
            if to not in known:
                known[to] = len(folders)
                folders.append(to)
                paths.append(to[1:] if to.startswith("/") else "/".join(x for x in (self.top, to) if x))
                target.append(True)
            folder[r], waiting[r], decided[r] = known[to], False, True
        return replace(self, folder=folder, folders=folders, paths=paths, target=np.array(target, bool), waiting=waiting, decided=decided,
                       _kept={k: v for k, v in self._kept.items() if k in ("norm", "seen", "day", "low", "kind", "numbered")})

    @property
    def day(self) -> np.ndarray:
        """The day each was taken, a number; -1 when that is not known."""
        return self.keep("day", lambda: np.where(np.isnan(self.taken), -1, np.nan_to_num(self.taken) // DAY).astype(np.int64))

    @property
    def low(self) -> list[str]:
        return self.keep("low", lambda: [composed(n).lower() for n in self.names])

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


def cosines(shelf: Shelf, asked: np.ndarray, each: Callable[[int, np.ndarray], None], taught: bool = False) -> None:
    """The likeness of every photo to each of `asked` (rows of floats, length 1), a chunk of the shelf at a time. `taught`: as the
    folders taught it, and as the model sees where they did not."""
    if taught and shelf.eye is not None:
        for i in range(0, len(shelf), CHUNK):
            each(i, asked @ shelf.seen[i:i + CHUNK].T)
        return
    for i in range(0, len(shelf), CHUNK):
        part = shelf.look[i:i + CHUNK].astype(np.float32)
        length = shelf.norm[i:i + CHUNK]
        each(i, asked @ (part / np.where(length > 0, length, 1)[:, None]).T)


Hide = Callable[[np.ndarray, "slice | np.ndarray"], np.ndarray]  # (the rows asked about, some of the shelf) -> which of these each may not see


def nearest(shelf: Shelf, rows: np.ndarray, k: int, among: np.ndarray, hide: Hide | None = None, asked: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """The k photos of `among` most like each asked about: (their rows, how like, -1 where there are fewer)."""
    q = asked if asked is not None else shelf.seen[rows] if shelf.eye is not None else unit(shelf.look[rows])
    best, at = np.full((len(q), k), -1.0, np.float32), np.zeros((len(q), k), np.int64)
    if asked is None and among.sum() < len(shelf) / 4:  # a few folders of many: the others are not looked at
        some = np.flatnonzero(among & (shelf.norm > 0))
        sims = q @ (shelf.seen[some] if shelf.eye is not None else unit(shelf.look[some])).T
        if hide is not None:
            sims[hide(rows, some)] = -1
        n = min(k, len(some))
        if n:
            top = np.argpartition(-sims, n - 1, axis=1)[:, :n]
            best[:, :n], at[:, :n] = np.take_along_axis(sims, top, 1), some[top]
        order = np.argsort(-best, axis=1, kind="stable")
        return np.take_along_axis(at, order, 1), np.take_along_axis(best, order, 1)

    def each(i: int, sims: np.ndarray) -> None:
        nonlocal best, at
        part = slice(i, i + sims.shape[1])
        sims[:, ~(among[part] & (shelf.norm[part] > 0))] = -1
        if hide is not None:
            sims[hide(rows, part)] = -1
        if sims.shape[1] > 2 * k:  # its own nearest first: few of them are among all of them
            some = np.argpartition(sims, sims.shape[1] - k, axis=1)[:, -k:]
            sims, where = np.take_along_axis(sims, some, 1), some + part.start
        else:
            where = np.broadcast_to(np.arange(part.start, part.start + sims.shape[1]), sims.shape)
        both, all_ = np.concatenate([best, sims], 1), np.concatenate([at, where], 1)
        top = np.argpartition(-both, min(k, both.shape[1] - 1), axis=1)[:, :k]
        best, at = np.take_along_axis(both, top, 1), np.take_along_axis(all_, top, 1)

    cosines(shelf, q, each, taught=asked is None)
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


def speakers(shelf: Shelf, found: Found, signal: Signal, allowed: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The folders the neighbours of each photo are in, and which of them speak: those in an allowed one, no more than `most`."""
    of = shelf.folder[found.at]
    ok = (found.at >= 0) & allowed[np.arange(len(found.at))[:, None], of]
    if signal.most:
        ok &= np.cumsum(ok, axis=1) <= signal.most
    return of, ok


def spoken(shelf: Shelf, found: Found, signal: Signal, within: float, allowed: np.ndarray) -> np.ndarray:
    """What the neighbours of each photo say of the folders they are in, those in an allowed one alone: a row that sums to 1,
    or nan when none speaks."""
    n, folders = len(found.at), len(shelf.folders)
    row = np.arange(n)[:, None]
    of, ok = speakers(shelf, found, signal, allowed)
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


def _dated(rule: dict[str, Any], shelf: Shelf, rows: np.ndarray, hide: Hide | None, allowed: np.ndarray, kept: dict[Any, Any], known: Known) -> np.ndarray:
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


def _near(rule: dict[str, Any], shelf: Shelf, rows: np.ndarray, hide: Hide | None, allowed: np.ndarray, kept: dict[Any, Any], known: Known) -> np.ndarray:
    signal, within = SIGNALS[rule["by"]], float(rule["within"])
    deep = bool((allowed != shelf.target).any())  # some folders are out: the nearest of the others are further down
    key = (rule["by"], within, deep and signal.most > 0)
    if key not in kept:
        kept[key] = signal.near(shelf, rows, within, hide, deep)
    return spoken(shelf, kept[key], signal, within, allowed)


LATELY = {1: N_("하루"), 7: N_("한 주"), 30: N_("한 달")}


def _used(rule: dict[str, Any], shelf: Shelf, rows: np.ndarray, hide: Hide | None, allowed: np.ndarray, kept: dict[Any, Any], known: Known) -> np.ndarray:
    """The folders the person put photos into lately, the last the most."""
    one = np.array([math.exp(-(shelf.now - shelf.used[f]) / (float(rule["lately"]) * DAY)) if f in shelf.used else 0.0 for f in shelf.folders], np.float32)
    return np.broadcast_to(one if one.max(initial=0) > 0.05 else np.full(len(one), np.nan, np.float32), (len(rows), len(shelf.folders)))


# ── what can be asked of a photo ──────────────────────────────────────────

SHAPES = {"wide": N_("가로로 긴 사진"), "tall": N_("세로로 긴 사진"), "square": N_("정사각형")}


def _under(folder: str, top: str) -> bool:
    return not top or folder == top or folder.startswith(top + "/")


def _in_folder(s: Shelf, v: Any) -> np.ndarray:
    ok = np.array([_under(f, str(v)) for f in s.folders], bool)
    return ok[s.folder] if len(s) else np.zeros(0, bool)


def _when(s: Shelf, v: Any, after: bool) -> np.ndarray:
    at = (date.fromisoformat(str(v)) - EPOCH).days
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


def _clean(name: str, value: str) -> str:
    """A variable as it goes into a folder's name: no folder more than was written, but where it is one itself ({folder})."""
    parts = value.split("/") if name in ("folder", "picked") else [value]
    return "/".join(x for p in parts if (x := re.sub(r"[/\\\0]", " ", p).strip(" ").lstrip(". ")))


def _places(s: Shelf) -> dict[str, str]:
    """The folders there are, with those that only hold others, by their names with the letters put together."""
    def every() -> dict[str, str]:
        out = {composed("/".join(p[:i])): "/".join(p[:i]) for f in s.folders if f for p in [f.split("/")] for i in range(1, len(p))}
        return out | {composed(f): f for f in s.folders if f}
    return s.keep("places", every)


def _there(s: Shelf, folders: list[str]) -> list[bool]:
    return [composed(f) in _places(s) for f in folders]


FIELDS: dict[str, Field] = {
    "name": Field(N_("파일 이름"), compare("has", "hasnt", "starts", "ends", "like", "re"), texts=lambda s: s.names),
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
    "folder": Field(N_("지금 있는 폴더"), {"in": Op(N_("{} 안"), "folder", _in_folder)} | compare("has", "hasnt", "re"),
                    texts=lambda s: s.keep("folder of each", lambda: [s.folders[f] for f in s.folder])),
    "there": Field(N_("이미 있는 폴더인지"), {
        "is": Op(N_("{} 이(가) 있음"), "goes", each=_there, put=_clean),
        "not": Op(N_("{} 이(가) 아직 없음"), "goes", each=lambda s, v: [not x for x in _there(s, v)], put=_clean)}),
}


def _of_day(how: Callable[[date], str]) -> Callable[[Shelf, Sequence[int]], list[str]]:
    return lambda s, rows: ["" if (d := int(s.day[r])) < 0 else how(EPOCH + timedelta(days=d)) for r in rows]


def _stem(name: str) -> str:
    return seen(name.rpartition(".")[0] or name).strip()


def _numbers(s: Shelf, rows: Sequence[int]) -> list[str]:
    return [m[2] if (m := NUMBER.search(_stem(s.names[r]))) else "" for r in rows]


OWN: dict[str, Own] = {
    "yyyy": Own(N_("연도"), _of_day(lambda d: f"{d.year:04d}")), "mm": Own(N_("월"), _of_day(lambda d: f"{d.month:02d}")), "dd": Own(N_("일"), _of_day(lambda d: f"{d.day:02d}")),
    "camera": Own(N_("카메라"), lambda s, rows: [s.camera[r] for r in rows]),
    "kind": Own(N_("파일 종류"), lambda s, rows: [s.kind[r] for r in rows]),
    "name": Own(N_("파일 이름"), lambda s, rows: [_stem(s.names[r]) for r in rows]),
    "number": Own(N_("이름의 번호"), _numbers),
    "folder": Own(N_("지금 있는 폴더"), lambda s, rows: [s.folders[s.folder[r]] for r in rows]),
    "picked": Own(N_("고른 폴더"), lambda s, rows: [""] * len(rows)),  # what a block that weighs came to (`_weighs`)
    "hh": Own(N_("찍은 시"), lambda s, rows: ["" if np.isnan(s.taken[r]) else f"{int(s.taken[r] % DAY // 3600):02d}" for r in rows]),
    "width": Own(N_("가로 픽셀"), lambda s, rows: [str(int(s.width[r])) if s.width[r] else "" for r in rows]),
    "height": Own(N_("세로 픽셀"), lambda s, rows: [str(int(s.height[r])) if s.height[r] else "" for r in rows]),
}


def holds(shelf: Shelf, asked: dict[str, Any] | None) -> np.ndarray:
    """Which photos hold to the conditions: {any: false, of: [{field, op, value}]}; to none asked, all do."""
    if not (asked or {}).get("of"):
        return np.ones(len(shelf), bool)
    return np.array(blockflow.holds(KIT, asked, Known(KIT, shelf, range(len(shelf))))[0], bool)


# ── the kinds of rule ─────────────────────────────────────────────────────

def _filled(known: Known, i: int, folder: str) -> str | None:
    """The folder a photo goes to, by the name it has there already, however its letters were written down; None when the
    photo does not say what is to be filled in."""
    first = variables.pieces(folder)[:1]
    if first and isinstance(first[0], variables.Place) and first[0].name in ("folder", "picked") and not first[0].form and (rest := folder.partition("}")[2]).startswith("/"):
        to = _inside(known, i, known.get(i, first[0].name), rest.strip("/"))
    else:
        to = known.filled(i, folder, put=_clean)
    return to and _places(known.things).get(composed(to), to)


def _inside(known: Known, i: int, at: str, rest: str) -> str | None:
    """The folder `rest` in the folder `at`: where a photo goes that is sorted within the folder it is in. One that was sorted so
    before is in such a folder already, and is not sent into another inside that: with {folder}/{yyyy}-{mm} what is in
    제주/2024-05 stays, and one of May that is in 제주/2024-06 goes to the folder beside it. So sorting again changes nothing."""
    said = known.filled(i, rest, put=_clean)
    if not said or not at:
        return None
    parts, n = at.split("/"), said.count("/") + 1
    last = composed("/".join(parts[-n:]))
    made = last == composed(said) or (shape := _shape_of(known.things, rest)) is not None and shape.fullmatch(last) is not None
    return "/".join([*(parts[:-n] if made and len(parts) >= n else parts), said])


SHAPED = {"yyyy": r"\d{4}", "mm": r"\d\d", "dd": r"\d\d", "hh": r"\d\d", "number": r"\d+", "width": r"\d+", "height": r"\d+"}


def _shape_of(s: Shelf, rest: str) -> re.Pattern[str] | None:
    """What a folder looks like that such a text made, whichever photo it was made for; None when that cannot be told: a name,
    or what was caught or made on the way, may be anything."""
    def read() -> re.Pattern[str] | None:
        out = ""
        for x in variables.pieces(rest):
            if isinstance(x, str):
                out += re.escape(composed(x))
            elif x.name in SHAPED and not x.form:
                out += SHAPED[x.name]
            elif x.name in ("camera", "kind") and not x.form:
                out += f"(?:{'|'.join(sorted({re.escape(composed(_clean(x.name, v))) for v in (s.camera if x.name == 'camera' else s.kind) if v}, reverse=True)) or '(?!)'})"
            else:
                return None
        return re.compile(out)
    return s.keep(("shape of", rest), read)


def _home(s: Shelf, at: str) -> str:
    """The folder whose folders a photo is sorted into that is to be sorted within the one it is in: that one, or, where nothing
    is in it, the one it is in itself — there it was put when it was sorted before."""
    held = s.keep("holds others", lambda: {x for f in s.folders if f for x in ("/".join(f.split("/")[:k]) for k in range(f.count("/") + 1))})
    return at if at in held else at.rpartition("/")[0]


BY_NAME = {"in": N_("폴더 이름이 이 글 안에 있음"), "has": N_("폴더 이름 안에 이 글이 있음"), "is": N_("폴더 이름이 이 글과 같음")}


def _plain(text: str) -> str:
    """Letters and numbers alone: 긴 항해, 긴_항해 and [긴항해] are one name."""
    return re.sub(r"[\W_]+", "", variables.folded(text))


def _named(rule: dict[str, Any], shelf: Shelf, rows: np.ndarray, hide: Hide | None, allowed: np.ndarray, kept: dict[Any, Any], known: Known) -> np.ndarray:
    """1 for a folder whose own name goes with the text, a half for one that is in such a folder, 0 for another; nan for a photo
    that does not say what is in the text."""
    parts = shelf.keep("plain names", lambda: [[_plain(x) for x in f.split("/")] for f in shelf.folders])
    test = {"in": lambda f, v: len(f) > 1 and f in v, "has": lambda f, v: v in f, "is": lambda f, v: f == v}[rule["way"]]
    out = np.full((len(rows), len(shelf.folders)), np.nan, np.float32)
    told: dict[str, np.ndarray] = {}
    for i in range(len(rows)):
        if v := _plain(known.filled(i, rule["text"]) or ""):
            if v not in told:
                told[v] = np.array([1.0 if test(p[-1], v) else 0.5 if any(test(x, v) for x in p[:-1]) else 0.0 for p in parts], np.float32)
            out[i] = told[v]
    return out


@dataclass(frozen=True)
class Kind:
    label: str
    about: str
    options: dict[str, dict[str, Any]]  # name -> {label, choices: {value: words}}, {label, folder: True} or {label, text: what a new rule has}
    says: Callable[[dict[str, Any], Shelf, np.ndarray, "Hide | None", np.ndarray, dict[Any, Any], Known], np.ndarray] | None  # None: it names the folder itself (put)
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
    "named": Kind(N_("이름이 맞는 폴더"), N_("폴더 이름과 글을 견줍니다. 띄어쓰기와 부호, 대소문자는 보지 않고, 맞는 폴더 안의 폴더는 절반으로 칩니다."),
                  {"way": {"label": N_("맞는 것"), "choices": BY_NAME}, "text": {"label": N_("글"), "text": "{name}"}}, _named, (), lambda r: N_("이름이 맞는 폴더")),
    "put": Kind(N_("조건에 맞으면 이 폴더"), N_("조건에 맞는 사진에 이 폴더를 맨 앞에 제안합니다. 없는 폴더면 옮길 때 만듭니다."), {"to": {"label": N_("폴더"), "folder": True}}, None),
}
HOW: dict[str, tuple[str, float]] = {"must": (N_("꼭 맞아야"), 2.0), "much": (N_("많이"), 3.0), "some": (N_("보통"), 2.0), "little": (N_("조금"), 1.0)}


def tables(shelf: Shelf | None = None) -> dict[str, Any]:
    """What a flow of photos is made of (blockflow.tables), and the kinds of rule a `weigh` has, in the reader's language."""
    def said(o: dict[str, Any]) -> dict[str, Any]:
        out = {"label": t(o["label"])} | {k: o[k] for k in ("text",) if k in o}
        if "choices" in o:
            out["choices"] = [[v, t(w)] for v, w in o["choices"].items()]
        if "by" in o:
            out["by"] = {k: [[v, t(w)] for v, w in c.items()] for k, c in o["by"].items()}
        return out
    return blockflow.tables(KIT, shelf) | {
        "kinds": [{"id": k, "label": t(x.label), "about": t(x.about), "options": {n: said(o) for n, o in x.options.items()}} for k, x in KINDS.items() if x.says is not None],
        "how": [[k, t(w)] for k, (w, _) in HOW.items()]}


# ── a policy, read ────────────────────────────────────────────────────────


def _folder(v: Any) -> str:
    """A folder as the library names it (portal/photoindex.py label): '' the top, a '/' first for one outside it."""
    out = "/" if str(v or "").strip().startswith("/") else ""
    parts = [p.strip() for p in str(v or "").replace("\\", "/").split("/") if p.strip()]
    if any(p.startswith(".") or "\0" in p for p in parts) or len("/".join(parts)) > 400:
        raise PolicyError(t("쓸 수 없는 폴더 이름입니다: {name}", name=str(v)[:80]))
    return out + "/".join(parts) if parts else ""


def conditions(d: Any) -> dict[str, Any]:
    """Conditions as kept, from what a page sent (the search's, which stand in no flow)."""
    return blockflow.conditions(KIT, d)


def listed(rules: Any, known: Iterable[str] | None = None) -> list[dict[str, Any]]:
    """Rules as kept, from what a page sent (or an earlier version kept): each with every option of its kind."""
    if not isinstance(rules, list):
        raise PolicyError(t("정책을 읽을 수 없습니다."))
    if len(rules) > MOST_RULES:
        raise PolicyError(t("규칙은 {n}개까지입니다.", n=MOST_RULES))
    out = []
    reading = Reading(KIT, frozenset(OWN if known is None else known))
    for r in rules:
        kind = KINDS.get(str(r.get("kind"))) if isinstance(r, dict) else None
        if kind is None:
            raise PolicyError(t("모르는 규칙입니다."))
        one: dict[str, Any] = {"kind": r["kind"], "on": r.get("on") is not False, "how": r.get("how") if r.get("how") in HOW else "some", "if": blockflow.conditions(KIT, r.get("if") or {}, reading.known)}
        for name, o in kind.options.items():
            v = r.get(name)
            if o.get("folder") or "text" in o:
                one[name] = _goes(reading, v) if o.get("folder") else KIT.type("text")(reading, v if v is not None else o["text"])
                if not one[name].strip():
                    raise PolicyError(t("{field}: 값을 적으세요.", field=t(kind.label)))
                continue
            may = o["by"][one["by"]] if "by" in o else o["choices"]
            got = next((k for k in may if str(k) == str(v) or _number(k) == _number(v) is not None), None)
            one[name] = got if got is not None else next(iter(may))
        if kind.says is None and not one["if"]["of"]:
            raise PolicyError(t("'{rule}' 규칙에는 조건이 하나는 있어야 합니다.", rule=t(kind.label)))
        out.append(one)
    return out


def _goes(r: Reading, v: Any) -> str:
    """A folder photos go to, with places in it that are variables there are."""
    to = _folder(v).strip("/")
    if not to:
        raise PolicyError(t("넣을 폴더를 적으세요."))
    return blockflow.placed(r, to)


def _rules(r: Reading, v: Any) -> list[dict[str, Any]]:
    out = listed(v or [], r.known)
    if any(KINDS[x["kind"]].says is None for x in out):
        raise PolicyError(t("모르는 규칙입니다."))
    return out


# ── a policy as a flow ────────────────────────────────────────────────────


@dataclass
class Notes:
    """What the blocks said of some photos: of each the folders it would go to ({folder, score, why: [[block, rule, how much]],
    new}), those a block was sure enough of and those weighed too lightly, and how sure a folder named further down may be."""
    most: int
    here: bool  # the folder a photo is in may be named (a trial's question)
    hide: Hide | None
    strong: list[list[dict[str, Any]]]
    weak: list[list[dict[str, Any]]]
    trust: list[float]


def _goes_to(b: dict[str, Any], trip: Trip, some: list[int]) -> list[tuple[str, list[int]]]:
    s, notes = trip.things, trip.mine
    known = s.keep("every folder", lambda: set(s.folders))
    for j in some:
        to = _filled(trip.known, j, b["to"])
        if to and (notes.here or to != s.folders[s.folder[trip.rows[j]]]):
            notes.strong[j].append({"folder": to, "score": notes.trust[j], "why": [[b["id"], 0, 1.0]], "new": to not in known})
    return [("then", some)]


def _would_go(b: dict[str, Any], trip: Trip, some: list[int]) -> list[dict[str, str] | None]:
    return [{"": to} if (to := _filled(trip.known, j, b["to"])) else None for j in some]


def _among(b: dict[str, Any], known: Known, j: int) -> str:
    """The folder whose folders are weighed for a photo; "": all there are."""
    if not b["among"]:
        return ""
    return _home(known.things, known.get(j, "folder")) if b["among"].strip() == "{folder}" else _filled(known, j, b["among"]) or ""


def _weighs(b: dict[str, Any], trip: Trip, some: list[int]) -> list[tuple[str, list[int]]]:
    if not b["among"]:
        return _weighed(b, trip, some, trip.things)
    within: dict[str, list[int]] = {}
    for j in some:
        within.setdefault(_among(b, trip.known, j), []).append(j)
    went: dict[str, list[int]] = {}
    for top, those in within.items():
        for exit_, x in _weighed(b, trip, those, trip.things.only(top) if top else trip.things):
            went.setdefault(exit_, []).extend(x)
    return [(e, sorted(x)) for e, x in went.items()]


def _weighed(b: dict[str, Any], trip: Trip, some: list[int], s: Shelf) -> list[tuple[str, list[int]]]:
    notes = trip.mine
    use = [i for i, r in enumerate(b["rules"]) if r["on"]]
    score, said = together([b["rules"][i] for i in use], s, np.asarray(trip.rows)[some], notes.hide, known=trip.known.part(some))
    level = float(b["level"])
    on, then, ends = [], [], []
    for k, j in enumerate(some):
        own = s.folders[s.folder[trip.rows[j]]]
        mine: list[dict[str, Any]] = []
        for f in np.argsort(-score[k], kind="stable")[:notes.most + 1] if use else ():
            if score[k, f] < LEAST or len(mine) >= notes.most:
                break
            if notes.here or s.folders[f] != own:
                mine.append({"folder": s.folders[f], "score": round(float(score[k, f]), 4), "new": False,
                             "why": [[b["id"], i, round(float(x[k, f]), 3)] for i, x in zip(use, said) if x[k, f] > 0]})
        if b["unsure"] and (not mine or mine[0]["score"] < level):
            notes.weak[j] = mine + notes.weak[j]
            notes.trust[j] = min(notes.trust[j], max(level, FALLEN))
            on.append(j)
        elif b["then"] and mine:  # what is said further down of the folder it came to is meant first
            notes.weak[j] = mine + notes.weak[j]
            notes.trust[j] = min(notes.trust[j], mine[0]["score"])
            trip.known.got[j]["picked"] = mine[0]["folder"]
            then.append(j)
        else:
            notes.strong[j] += mine
            ends.append(j)
    return [("then", then), ("unsure", on), ("", ends)]


def _picked(b: dict[str, Any], trip: Trip, some: list[int], exit_: str) -> None:
    """While a block below is being written: the folder a photo is in stands for the one that would be picked for it."""
    if exit_ == "then":
        for j in some:
            if own := trip.known.get(j, "folder"):
                trip.known.got[j]["picked"] = own


START: list[dict[str, Any]] = [{"kind": "near", "by": "look"}, {"kind": "near", "by": "time"}]  # what a new library begins with, until it is fitted
LEVELS = {"0": N_("제안할 폴더가 없을 때"), "0.3": N_("첫 제안이 30% 아래일 때"), "0.5": N_("첫 제안이 50% 아래일 때"), "0.7": N_("첫 제안이 70% 아래일 때")}
BLOCKS: dict[str, Block] = {
    "ask": replace(blockflow.ASK, about=N_("사진마다 조건을 묻고, 맞으면 한쪽으로, 아니면 다른 쪽으로 보냅니다. 정규식의 괄호가 잡은 것은 그 아래 블록들에서 변수로 쓸 수 있습니다.")),
    "folder": Block(N_("이 폴더로"), N_("여기 온 사진에 이 폴더를 제안합니다. 없는 폴더면 옮길 때 만듭니다. 이어지는 화살표가 있으면 그다음 후보도 함께 찾습니다."), {"then": N_("다음 후보")},
                    {"to": Param(N_("폴더"), "goes", empty=N_("넣을 폴더를 고르세요."))}, _goes_to, _would_go, quick="then", shape="round"),
    "weigh": Block(N_("견주어 고르기"), N_("폴더마다 점수를 매겨 높은 것부터 제안합니다. 첫 제안이 약하면 다른 쪽으로 보내, 그쪽의 말을 앞에 둘 수 있습니다. 고른 다음으로 이어지면 고른 폴더를 변수로 써서 그 안의 폴더로 나눌 수 있습니다."), {"then": N_("고른 다음"), "unsure": N_("약하면")},
                   {"among": Param(N_("어느 폴더 안에서"), "among", N_("비워 두면 모든 폴더에서 고릅니다. '지금 있는 폴더'를 넣으면 그 안의 폴더 가운데서 고릅니다.")), "rules": Param(N_("규칙"), "rules", plain=[{"kind": "near", "on": True, "how": "some", "if": blockflow.NONE, "by": "look", "within": "0.0"}]), "level": Param(N_("약하다는 것은"), "choice", choices=LEVELS, only={"unsure": ()}, plain="0")}, _weighs, quick="unsure", skip=_picked, side="then"),
    "make": blockflow.MAKE,
}
KIT = blockflow.Kit(FIELDS, OWN, BLOCKS, {"folder": lambda r, v: _folder(v), "goes": _goes, "among": lambda r, v: _goes(r, v) if str(v or "").strip() else "", "rules": _rules}, most=MOST_RULES, cased=True)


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
        blocks.append({"id": last, "kind": "weigh", "among": "", "rules": scored, "level": "0", "then": "", "unsure": ""})
    for r in named:
        if not r["on"]:
            n = len(blocks)
            blocks += [{"id": f"b{n + 1}", "kind": "ask", "if": r["if"], "yes": f"b{n + 2}", "no": ""}, {"id": f"b{n + 2}", "kind": "folder", "to": r["to"], "then": ""}]
    return {"start": blocks[0]["id"] if on or scored else "", "blocks": blocks}


PLACES = ("yyyy", "mm", "dd", "camera", "kind")  # what a photo said of itself in the releases before there were variables in every text


def rules_of(p: dict[str, Any]) -> dict[str, Any]:
    """What of a flow a list of rules can say, for a release from before there were flows: down its main way, each condition
    whose "yes" names a folder, then what weighs. A flow that was such a list is that list again. (The flow as 0.25.0 kept
    it: `unworded` comes first.)"""
    by, out, seen = {b["id"]: b for b in p["blocks"]}, [], set()
    old = lambda b: not any(blockflow.regex(KIT, c) for c in b["if"]["of"])  # noqa: E731 — it knew no regular expression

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
    was, whole = unled(p)
    return whole and plain(was) == plain(unled(flow_of(rules_of(was)["rules"]))[0])


def worded(p: dict[str, Any]) -> dict[str, Any]:
    """A policy as the releases before 0.30.0 wrote it (a flow, or a list of rules), written as it is now: where braces were
    letters like any other, they are made to stand for themselves."""
    def where(w: dict[str, Any]) -> dict[str, Any]:
        return w | {"of": [c | {"value": variables.plainly(c["value"], c["op"] == "re")} if c["field"] == "name" or c["op"] == "re" else c for c in w["of"]]}

    def one(x: dict[str, Any]) -> dict[str, Any]:
        out = dict(x)
        if x.get("if"):
            out["if"] = where(x["if"])
        if "to" in x:
            out["to"] = re.sub(r"\{\w+\}|[{}]", lambda m: m[0] if len(m[0]) > 1 else m[0] * 2, x["to"]) if re.search(r"\{\{|\}\}", x["to"]) else x["to"]
        if "rules" in x:
            out["rules"] = [one(r) for r in x["rules"]]
        return out
    return one(p) if "rules" in p else p | {"blocks": [one(b) for b in p["blocks"]]}


def led(p: dict[str, Any]) -> dict[str, Any]:
    """A policy as 0.30.0 to 0.32.0 kept it, with what a block that weighs can be told since: nothing, in each of its own."""
    return p | {"blocks": [{"among": "", "then": "", **b} if b["kind"] == "weigh" else b for b in p["blocks"]]}


def unled(p: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """And back: what of a flow those releases can say, and whether that is all of it. A block with the folder that was picked in
    it is left out, and what led to it leads on."""
    whole, gone, blocks = True, {}, []
    for b in p["blocks"]:
        if b["kind"] == "weigh":
            whole &= not b.get("among") and not b.get("then")
            b = {k: v for k, v in b.items() if k not in ("among", "then")}
        if re.search(r"(?<!\{)\{\$?picked\b", json.dumps({k: v for k, v in b.items() if k not in ("rules", "id")}, ensure_ascii=False)):
            whole, gone[b["id"]] = False, b[list(BLOCKS[b["kind"]].exits)[-1]]
            continue
        if b["kind"] == "weigh":
            rules = [r for r in b["rules"] if not re.search(r"(?<!\{)\{\$?picked\b", json.dumps(r, ensure_ascii=False))]
            whole &= len(rules) == len(b["rules"])
            b["rules"] = rules
        blocks.append(b)
    return p | _joined(p["start"], blocks, gone), whole


def _joined(start: str, blocks: list[dict[str, Any]], gone: dict[str, str]) -> dict[str, Any]:
    """A flow without some of its blocks: what led to one leads to where it led."""
    def on(i: str) -> str:
        seen = set()
        while i in gone and i not in seen:
            seen.add(i)
            i = gone[i]
        return i
    return {"start": on(start), "blocks": [b | {e: on(b[e]) for e in BLOCKS[b["kind"]].exits if e in b} for b in blocks]}


def uncased(p: dict[str, Any]) -> dict[str, Any]:
    """A policy whose conditions say nothing of large and small letters: before 0.41.1 they were the same everywhere."""
    def where(w: dict[str, Any]) -> dict[str, Any]:
        return w | {"of": [{k: v for k, v in c.items() if k != "case"} for c in w["of"]]}

    def one(x: dict[str, Any]) -> dict[str, Any]:
        return x | ({"if": where(x["if"])} if x.get("if") else {}) | ({"rules": [one(r) for r in x["rules"]]} if "rules" in x else {})
    return p | {"blocks": [one(b) for b in p["blocks"]]}


def unworded(p: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """And back: what of a flow 0.25.0 to 0.29.x can say, and whether that is all of it. A block they cannot say is left out,
    and what led to it leads on (of one that asks, to where it sent the others)."""
    whole = True

    def where(w: dict[str, Any]) -> dict[str, Any] | None:
        of = []
        for c in w["of"]:
            v = c["value"]
            if c["field"] in (blockflow.VALUE, "there") or (c["field"], c["op"]) in (("name", "hasnt"), ("name", "ends"), ("folder", "has"), ("folder", "hasnt")):
                return None
            if c["field"] == "name" or c["op"] == "re":
                v = variables.literal(v, c["op"] == "re")
                if v is None:
                    return None
            of.append(c | {"value": v})
        return w | {"of": of}
    asks = {b["id"]: where(b["if"]) for b in p["blocks"] if b["kind"] == "ask"}
    caught = {k for w in asks.values() if w for c in w["of"] if c["op"] == "re" for k in blockflow.groups(c["value"])}

    def folder(to: str) -> str | None:
        out = ""
        for x in variables.pieces(to):
            if isinstance(x, str):
                out += x
            elif x.form or (x.name not in PLACES and x.name not in caught):
                return None
            else:
                out += f"{{{x.name}}}"
        return out if len(re.findall(r"\{\w+\}", out)) == len(variables.uses(to)) else None
    blocks, gone = [], {}
    for b in p["blocks"]:
        one = b
        if b["kind"] == "ask":
            one = b | {"if": asks[b["id"]]}
        elif b["kind"] == "folder":
            one = b | {"to": folder(b["to"])}
        elif b["kind"] == "weigh":
            rules = [r | {"if": w} for r in b["rules"] if r["kind"] != "named" and (w := where(r["if"])) is not None]
            whole &= len(rules) == len(b["rules"])
            one = b | {"rules": rules}
        if b["kind"] == "make" or one.get("if", 0) is None or one.get("to", 0) is None:
            whole, gone[b["id"]] = False, b[list(BLOCKS[b["kind"]].exits)[-1]]
        else:
            blocks.append(one)
    return _joined(p["start"], blocks, gone), whole


def policy(d: Any) -> dict[str, Any]:
    """A policy as kept, from what a page sent: a flow with every block whole — or a list of rules, as the flow that says the same."""
    return flow_of(listed(d["rules"])) if isinstance(d, dict) and "rules" in d else blockflow.read(KIT, d)


def renamed(p: dict[str, Any], now: Callable[[str], str]) -> dict[str, Any]:
    """A policy once some folders have other names (`now`: what one is called): wherever it names one, it names it as it is
    called now. Of a text with variables in it, the folders written out before the first of them."""
    def goes(v: str) -> str:
        parts, said = v.split("/"), []
        for x in parts:
            if (word := variables.literal(x)) is None:
                break
            said.append(word)
        for k in range(len(said), 0, -1):
            was = "/".join(said[:k])
            if (new := now(was)) != was and not new.startswith("/"):
                return "/".join([variables.plainly(new), *parts[k:]])
        return v

    def where(w: dict[str, Any]) -> dict[str, Any]:
        kinds = [FIELDS[c["field"]].ops[c["op"]].value if c["field"] in FIELDS else "" for c in w["of"]]
        return w | {"of": [c | {"value": now(c["value"]) if k == "folder" else goes(c["value"])} if k in ("folder", "goes") else c for c, k in zip(w["of"], kinds)]}

    def one(x: dict[str, Any]) -> dict[str, Any]:
        return x | ({"if": where(x["if"])} if x.get("if") else {}) | {k: goes(x[k]) for k in ("to", "among") if x.get(k)} | ({"rules": [one(r) for r in x["rules"]]} if "rules" in x else {})
    return p | {"blocks": [one(b) for b in p["blocks"]]}


def _number(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# ── a policy, asked ───────────────────────────────────────────────────────


def _says(rule: dict[str, Any], shelf: Shelf, rows: np.ndarray, hide: Hide | None, allowed: np.ndarray, kept: dict[Any, Any], known: Known) -> np.ndarray:
    """What one rule says of every folder for each photo: nan where it says nothing. `kept`: what was found near these photos."""
    said = np.array(KINDS[rule["kind"]].says(rule, shelf, rows, hide, allowed, kept, known), np.float32)  # type: ignore[misc]
    if rule["if"]["of"]:
        said[~np.array(blockflow.holds(KIT, rule["if"], known)[0], bool)] = np.nan
    return said


def together(rules: list[dict[str, Any]], shelf: Shelf, rows: np.ndarray, hide: Hide | None = None, kept: dict[Any, Any] | None = None,
             told: dict[Any, np.ndarray] | None = None, known: Known | None = None) -> tuple[np.ndarray, list[np.ndarray]]:
    """The folders' scores for each photo, -1 for a folder that is out, and what each rule said. The rules that must hold are
    asked first: the others look only at what is in the folders these leave. `told`: answers kept from one call to the next."""
    kept, told, known = {} if kept is None else kept, {} if told is None else told, known or Known(KIT, shelf, rows)
    allowed = np.broadcast_to(shelf.target, (len(rows), len(shelf.folders))).copy()
    said: list[np.ndarray] = [np.zeros(0)] * len(rules)
    musts: tuple[str, ...] = ()
    for i in sorted(range(len(rules)), key=lambda i: (rules[i]["how"] != "must", rules[i]["kind"] == "near", i)):
        r = rules[i]
        one = _word(r)
        if (one, musts) not in told:
            if len(told) >= 80:  # a row a photo, a column a folder: not without end
                told.clear()
            told[one, musts] = _says(r, shelf, rows, hide, allowed, kept, known)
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
    known = Known(KIT, shelf, rows)
    for i, r in enumerate(rules):
        if r["on"] and KINDS[r["kind"]].says is None:
            ok = holds(shelf, r["if"])[rows]
            for j in np.flatnonzero(ok):
                if to := _filled(known, int(j), r["to"]):
                    out[j].append((i, to))
    return out


@dataclass
class Walk:
    """What a flow said of some photos: of each the folders it would go to, best first ({folder, score, why: [[block, rule,
    how much]], new}), its way ([block, exit], the last with the exit it did not take when it ended there), and the variables
    it came to have."""
    folders: list[list[dict[str, Any]]]
    ways: list[list[list[str]]]
    known: Known


def walk(p: dict[str, Any], shelf: Shelf, rows: np.ndarray, hide: Hide | None = None, most: int = SHOWN, here: bool = False) -> Walk:
    """Sends photos down the flow. `here`: the folder a photo is in may be named (a trial's question), else it is left out."""
    n = len(rows)
    notes = Notes(most, here, hide, [[] for _ in range(n)], [[] for _ in range(n)], [1.0] * n)
    trip, _ = blockflow.walk(KIT, p, shelf, rows, notes)
    out = []
    for a_, b_ in zip(notes.strong, notes.weak):
        once: dict[str, dict[str, Any]] = {}
        for x in a_ + b_:
            once.setdefault(x["folder"], x)
        out.append(list(once.values())[:most])
    return Walk(out, trip.ways, trip.known)


def suggest(p: dict[str, Any], shelf: Shelf, rows: np.ndarray, most: int = SHOWN) -> list[list[dict[str, Any]]]:
    """For each photo the folders it would go to, best first."""
    return walk(p, shelf, rows, most=most).folders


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


# ── the photos that were put away, held to the policy again ───────────────


def judged(p: dict[str, Any], shelf: Shelf, rows: np.ndarray) -> list[tuple[str, float, float, list[Any]]]:
    """Where the policy would have each of these if it were not where it is yet: the folder that comes first, as the storage
    place names it ("": none does), how much it had, how much the one the photo is in had, and what spoke for the first."""
    paths, kinds, out = dict(zip(shelf.folders, shelf.paths)), {b["id"]: b["kind"] for b in p["blocks"]}, []
    went = walk(p, shelf, rows, _itself(shelf), here=True)
    for f, gone, i in zip(went.folders, went.ways, rows):
        own = shelf.folders[shelf.folder[i]]
        best = f[0] if f else {"folder": own, "score": 0.0}
        mine = next((x for x in f if x["folder"] == own), None)
        # weighed first, and sent on to be divided within what came first: the dividing is what counts, not that it had been weighed too
        led = mine and mine is not best and kinds[best["why"][0][0]] == "folder" and [mine["why"][0][0], "then"] in gone
        out.append((paths.get(best["folder"]) or "/".join(x for x in (shelf.top, best["folder"]) if x), float(best["score"]), 0.0 if not mine or led else float(mine["score"]), best.get("why", [])))
    return out


def again(p: dict[str, Any], shelf: Shelf, rows: np.ndarray, inside: str | None = None) -> Walk:
    """Sends photos down the flow as if they were not where they are, each asked of the others: the first folder may be the one it is
    in. `inside`: into the folders in this one alone."""
    out = walk(p, shelf if inside is None else shelf.only(inside), rows, _itself(shelf), here=True)
    if inside is not None:
        out.folders = [[x for x in f if x["folder"] != inside and _under(x["folder"], inside)] for f in out.folders]
    return out


# ── the photos that wait, and what can be said of each ────────────────────

MAYBE = 0.3  # a first folder with less is no answer: what the photo has in common with others that wait is said before it
KIN = 3  # photos that stand together for want of a folder, at the least
SPAN = 31 * DAY  # how far apart in time they may be taken, where that is known
MOST_KIN = 20_000  # of more, the newest are held to each other
DIRECT = 400  # photos that wait, of which the service itself says where they go as a page asks; of more the worker does, ahead of it


def told(p: dict[str, Any], leave: Iterable[str] | None, inbox: Iterable[str] | None) -> str:
    """What the photos that wait are asked by, as one word: by another policy, or with other folders to come from and to leave alone, what
    was said of them is said no more. Where the blocks stand on the page is no part of it."""
    return hashlib.blake2b(json.dumps([blockflow.unlaid(p), list(leave or ()), list(inbox or ())], sort_keys=True).encode(), digest_size=8).hexdigest()


def loosened(p: dict[str, Any]) -> dict[str, Any] | None:
    """A policy none of whose rules puts a folder out: what had to hold counts much. None: none had to."""
    if not any(r["on"] and r["how"] == "must" for b in p["blocks"] if b["kind"] == "weigh" for r in b["rules"]):
        return None
    return p | {"blocks": [b | {"rules": [r | {"how": "much"} if r["how"] == "must" else r for r in b["rules"]]} if b["kind"] == "weigh" else b for b in p["blocks"]]}


def guess(p: dict[str, Any], shelf: Shelf, rows: np.ndarray) -> list[dict[str, Any]]:
    """What the policy says of photos that wait: {to: the folders, best first, way, got, loose}. Where it has no folder, because the
    rules that must hold leave none, the ones there would be without that (`loose`)."""
    went = walk(p, shelf, rows)
    out = [{"to": to, "way": way, "got": got, "loose": False} for to, way, got in zip(went.folders, went.ways, went.known.got)]
    none = [k for k, x in enumerate(out) if not x["to"]]
    if none and (free := loosened(p)) is not None:
        for k, to in zip(none, walk(free, shelf, rows[none]).folders):
            out[k] |= {"to": to, "loose": bool(to)}
    return out


def offered(p: dict[str, Any], shelf: Shelf, rows: np.ndarray) -> list[dict[str, Any]]:
    """Where the policy would have photos wherever they are now, each asked of the others as if it were not put away yet: {to: the
    folders, best first, the one it is in among them, loose} as in `guess`; `other`: where it is right there, the ones it would go to if that
    folder were not."""
    went = again(p, shelf, rows)
    out = [{"to": to, "loose": False} for to in went.folders]
    none = [k for k, x in enumerate(out) if not x["to"]]
    if none and (free := loosened(p)) is not None:
        for k, to in zip(none, again(free, shelf, rows[none]).folders):
            out[k] = {"to": to, "loose": bool(to)}
    right = [k for k, x in enumerate(out) if not x["to"] or x["to"][0]["folder"] == shelf.folders[shelf.folder[rows[k]]]]
    for x in out:
        x["other"] = []
    for k, to in zip(right, walk(p, shelf, rows[right], lambda rows, part: shelf.folder[part][None] == shelf.folder[rows][:, None]).folders if right else []):
        out[k]["other"] = to
    return out


def unsure(said: dict[str, Any]) -> bool:
    """Whether what was said of a photo that waits is no answer: no folder, none that the policy allows, or one with too little."""
    return said["loose"] or not said["to"] or said["to"][0]["score"] < MAYBE


def _seen(shelf: Shelf, rows: np.ndarray) -> np.ndarray:
    return shelf.seen[rows] if shelf.eye is not None else unit(shelf.look[rows])


def kindred(shelf: Shelf) -> float:
    """How alike two photos are that belong together, by the person's folders: what most photos have with the third most like them
    in the folder they are in."""
    def asked() -> float:
        held = np.bincount(shelf.folder[shelf.examples], minlength=len(shelf.folders)) if len(shelf) else np.zeros(0)
        may = np.flatnonzero(shelf.examples & (held[shelf.folder] > KIN) & (shelf.norm > 0))
        if len(may) < 20:
            return 0.6
        some = np.random.default_rng(3).choice(may, min(len(may), 300), replace=False)
        _, sims = nearest(shelf, some, KIN, shelf.examples, lambda rows, part: (shelf.folder[part][None] != shelf.folder[rows][:, None]) | (np.arange(len(shelf))[part][None] == rows[:, None]))
        return float(np.clip(np.quantile(sims[:, -1], 0.4), 0.35, 0.95))
    return shelf.keep("kindred", asked)


def kin(shelf: Shelf, rows: np.ndarray, least: int = KIN) -> np.ndarray:
    """Which of these photos belong together, by how alike they are and when they were taken: of each the id of the photo its group
    stands around, 0 for one that is alone. The photo with the most like it gathers them first, so no group is a chain."""
    lead = np.zeros(len(rows), np.int64)
    ok = np.flatnonzero(shelf.norm[rows] > 0)
    if len(ok) > MOST_KIN:
        ok = np.sort(ok[np.argsort(-np.nan_to_num(shelf.taken[rows[ok]], nan=-np.inf), kind="stable")[:MOST_KIN]])
    if len(ok) < least:
        return lead
    seen, taken, like = _seen(shelf, rows[ok]), shelf.taken[rows[ok]], kindred(shelf)
    near: list[np.ndarray] = []
    for i in range(0, len(ok), 1024):
        close_ = seen[i:i + 1024] @ seen.T >= like
        close_ &= ~(np.abs(taken[i:i + 1024, None] - taken[None]) > SPAN)  # nan: not known, and nothing against it
        near += [np.flatnonzero(x) for x in close_]
    free = np.ones(len(ok), bool)
    for i in sorted(range(len(ok)), key=lambda i: -len(near[i])):
        if free[i] and len(mine := near[i][free[near[i]]]) >= least:
            lead[ok[mine]] = shelf.ids[rows[ok[i]]]
            free[mine] = False
    return lead


def begins(shelf: Shelf, rows: np.ndarray) -> str:
    """How a new folder for these begins, where most of the person's folders begin with a day: with theirs, the earliest."""
    names = [f.rpartition("/")[2] for i, f in enumerate(shelf.folders) if shelf.target[i] and f]
    for form, of in ((r"(?:19|20)\d{6}([ _-]?)", "{:04d}{:02d}{:02d}"), (r"(?:19|20)\d\d-\d\d-\d\d([ _-]?)", "{:04d}-{:02d}-{:02d}"), (r"(?:19|20)\d\d\.\d\d\.\d\d([ _-]?)", "{:04d}.{:02d}.{:02d}")):
        hits = [m for n in names if (m := re.match(form, n))]
        if len(hits) * 2 > len(names) and len(known := shelf.taken[rows][~np.isnan(shelf.taken[rows])]):
            d = datetime.fromtimestamp(float(known.min()), timezone.utc)
            return of.format(d.year, d.month, d.day) + (max({m[1] for m in hits}, key=[m[1] for m in hits].count) or "_")
    return ""


ALIKE = 4  # photos of a folder shown as the ones most like another


def because(p: dict[str, Any], shelf: Shelf, row: int, folders: list[str]) -> dict[str, Any]:
    """What speaks for each of these folders in the case of one photo, as if it were not put away yet. `rules`: each rule that was
    weighed on its way, {block, rule, said: [0 to 1, None: nothing], n: [how many of the photos near it are there], of: how many
    were near}; `near`: the photos of each folder most like it, and how like."""
    rows, hide = np.array([row]), _itself(shelf)
    went, by = again(p, shelf, rows), {b["id"]: b for b in p["blocks"]}
    at = [shelf.folders.index(f) if f in shelf.folders else -1 for f in folders]
    each = lambda x: [None if f < 0 or x[f] != x[f] else x[f] for f in at]  # noqa: E731
    rules = []
    for id_, _ in went.ways[0]:
        b = by[id_]
        if b["kind"] != "weigh":
            continue
        top, use = _among(b, went.known, 0), [i for i, r in enumerate(b["rules"]) if r["on"]]
        s = shelf.only(top) if top else shelf
        _, said = together([b["rules"][i] for i in use], s, rows, hide, known=went.known)
        allowed = np.broadcast_to(s.target, (1, len(s.folders))).copy()
        for i, x in zip(use, said):
            if b["rules"][i]["how"] == "must":
                allowed &= np.isnan(x) | (x > 0)
        for i, x in zip(use, said):
            r, one = b["rules"][i], {"block": id_, "rule": i, "said": [None if v is None else round(float(v), 3) for v in each(x[0])]}
            if r["kind"] == "near" and not np.isnan(x).all():
                signal, within = SIGNALS[r["by"]], float(r["within"])
                of, ok = speakers(s, signal.near(s, rows, within, hide, bool((allowed != s.target).any())), signal, allowed)
                n = np.bincount(of[ok], minlength=len(s.folders))
                one |= {"n": [int(v or 0) for v in each(n)], "of": int(n.sum())}
            rules.append(one)
    near: list[list[tuple[int, float]]] = []
    for f in at:
        i, x = nearest(shelf, rows, ALIKE, shelf.examples & (shelf.folder == f), hide) if f >= 0 and shelf.norm[row] > 0 else (np.zeros((1, 0), np.int64), np.zeros((1, 0)))
        near.append([(int(a), round(max(0.0, float(b_)), 3)) for a, b_ in zip(i[0], x[0]) if b_ > -1])
    score = {x["folder"]: x["score"] for x in went.folders[0]}
    return {"rules": rules, "near": near, "score": [score.get(f, 0.0) for f in folders], "way": went.ways[0]}


# ── how good a policy is, by what is already put away ─────────────────────


def _asked(shelf: Shelf, n: int, seed: int) -> np.ndarray:
    """Photos to ask about: any that stand in a folder that takes more and holds others besides."""
    held = np.bincount(shelf.folder[shelf.examples], minlength=len(shelf.folders)) if len(shelf) else np.zeros(0)
    may = np.flatnonzero(shelf.examples & (held[shelf.folder] > 1))
    return np.sort(np.random.default_rng(seed).choice(may, n, replace=False)) if len(may) > n else may


TENTH = 10


def _fairly(shelf: Shelf, rows: np.ndarray) -> list[tuple[Shelf, np.ndarray]]:
    """The photos asked about, each with a shelf whose eye it did not teach: together where they are few among all, else a fifth of
    them at a time, so that enough are left to teach."""
    if shelf.eye is None:
        return [(shelf, rows)]
    return [(shelf.without(x), x) for x in np.array_split(rows, 1 if len(rows) * TENTH < shelf.examples.sum() else 5) if len(x)]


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
    fair = _fairly(shelf, rows)
    own = [shelf.folders[f] for f in shelf.folder[rows]]
    out: dict[str, Any] = {"n": len(rows)}
    for name, hide in (("", _itself(shelf)), ("fresh", _its_day(shelf))):
        parts = [walk(p, s, some, hide, here=True) for s, some in fair]
        went = Walk([x for w in parts for x in w.folders], [x for w in parts for x in w.ways], parts[0].known)
        # a folder in the one it is in says that too, and more: a policy that divides the folders is not wrong because it was not asked yet
        rank = np.array([next((i for i, x in enumerate(f) if x["folder"] == mine or (mine and x["folder"].startswith(mine + "/"))), 10 ** 6) for f, mine in zip(went.folders, own)])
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
    shelf = shelf.without(rows) if len(rows) * TENTH < shelf.examples.sum() else shelf.without(None)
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
