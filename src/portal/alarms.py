"""When a thing tells its person of itself: an event some time before it starts, a to-do before its hour (docs/calendar.md
"Alarms"). What is kept is iCalendar's own VALARM (RFC 5545 §3.6.6), as a phone wrote it or as it is written here, so a phone that
has the calendar over CalDAV rings by it too, and what it set is what the site rings by.

On the pages and to a model an alarm is a number: the minutes before. 0 is the moment itself; for a day without an hour it counts
from its midnight, so -540 is nine that morning. What no number says (a phone's alarm at an instant of a repeating one, one some
time after the start) is kept and rung by, and only counted.

The clock (Clock) rings nothing itself: it says what stands now — what has come due and is not over — and who is told, and where,
is portal/notices.py's. An alarm that had passed already when its thing was last changed does not stand: who puts down what begins
in five minutes does not want to be told ten minutes before."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from . import i18n
from .caltime import CalendarError, parse_when
from .i18n import t
from .voice import Things, in_words

MOST = 5                                # alarms of one thing
MAX_KEPT = 20_000                       # characters of what a client wrote of them
EARLIEST, LATEST = 4 * 7 * 1440, -1439  # the minutes before; after the midnight of a day, to its last minute
BLOCK = re.compile(r"^BEGIN:VALARM\n.*?^END:VALARM\n?", re.S | re.M | re.I)
TRIGGER = re.compile(r"^TRIGGER((?:;[^:\n]*)?):([^\n]+)", re.M | re.I)
INSTANT = re.compile(r"^(TRIGGER;(?:[^:\n]*;)?VALUE=DATE-TIME[^:\n]*:)(\d{8}T\d{6}Z)$", re.M | re.I)
SEEN = re.compile(r"^ACKNOWLEDGED(?:;[^:\n]*)?:(\d{8}T\d{6}Z)", re.M | re.I)  # RFC 9074: put away on a phone
NONE = re.compile(r"^ACTION:NONE", re.M | re.I)  # how one client says that there is none
SPAN = re.compile(r"^([+-]?)P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$", re.I)
STAMP = "%Y%m%dT%H%M%SZ"


def midnight(day: str) -> datetime:
    """Where a day begins: as the host reads its clock, which is how the site says every hour."""
    return datetime.fromisoformat(day).astimezone()


@dataclass(frozen=True)
class When:
    """When a thing is, to its alarms. `at`: what the minutes count from; `allday`: a day, `at` its midnight."""
    start: datetime
    end: datetime
    at: datetime
    allday: bool = False

    @property
    def day(self) -> datetime:
        return self.at if self.allday else midnight(self.at.astimezone().date().isoformat())


def span(start: str, end: str, allday: bool) -> When:
    a, b = ((midnight(x) if allday else parse_when(x, False)) for x in (start, end))
    return When(a, b, a, allday)


@dataclass(frozen=True)
class Alarm:
    instant: datetime | None  # or, when there is none,
    before: timedelta         # how long before the start,
    end: bool = False         # or the end
    seen: datetime | None = None

    def rings(self, w: When) -> datetime:
        return self.instant or (w.end if self.end else w.start) - self.before


def _instant(text: str) -> datetime:
    return datetime.strptime(text.upper(), STAMP).replace(tzinfo=timezone.utc)


def read(kept: str) -> list[Alarm]:
    """The alarms of what is kept of a thing; what cannot be read is passed over, and kept."""
    out = []
    for block in BLOCK.findall(kept):
        m = TRIGGER.search(block)
        if not m or NONE.search(block):
            continue
        params, value = m[1].upper(), m[2].strip()
        try:
            seen = _instant(s[1]) if (s := SEEN.search(block)) else None
            if "VALUE=DATE-TIME" in params:
                out.append(Alarm(_instant(value), timedelta(), seen=seen))
            elif d := SPAN.match(value):
                w, days, h, mins, secs = (int(x or 0) for x in d.groups()[1:])
                long = timedelta(weeks=w, days=days, hours=h, minutes=mins, seconds=secs)
                out.append(Alarm(None, long if d[1] == "-" else -long, "RELATED=END" in params, seen))
        except (ValueError, OverflowError):
            continue
    return out


def _says(n: int, allday: bool) -> bool:
    return (LATEST if allday else 0) <= n <= EARLIEST


def minutes(kept: str, w: When | None, repeats: bool = False) -> tuple[list[int], int]:
    """The alarms a number says, the earliest first, and how many there are besides."""
    said, others = set(), 0
    for a in read(kept) if w else ():
        n = None if a.instant and repeats else round((w.at - a.rings(w)).total_seconds() / 60)
        if n is not None and _says(n, w.allday):
            said.add(n)
        else:
            others += 1
    return sorted(said, reverse=True), others


def checked(given: Any, allday: bool) -> list[int]:
    if not isinstance(given, list) or len(given) > MOST or any(not isinstance(n, int) or isinstance(n, bool) or not _says(n, allday) for n in given):
        raise CalendarError(400, t("alarms 는 몇 분 전인지의 수를 {n}개까지 적은 목록입니다: {lo} 부터 {hi} 까지.", n=MOST, lo=LATEST if allday else 0, hi=EARLIEST))
    return sorted(set(given), reverse=True)


def put(kept: str, before: Iterable[int], end: bool = False) -> str:
    """What is kept, with these alarms in place of those it had. `end`: they count from the end, as those of a to-do that is due."""
    rest = BLOCK.sub("", kept)
    for n in before:
        days, mins = divmod(abs(n), 1440)
        h, m = divmod(mins, 60)
        clock = (f"{h}H" if h else "") + (f"{m}M" if m or not n else "")
        rest += (f"BEGIN:VALARM\nACTION:DISPLAY\nDESCRIPTION:Reminder\nTRIGGER{';RELATED=END' if end else ''}:"
                 f"{'-' if n > 0 else ''}P{f'{days}D' if days else ''}{f'T{clock}' if clock else ''}\nEND:VALARM\n")
    return rest


def only(extra: str) -> str:
    """Of what a client wrote, the alarms."""
    return "".join(BLOCK.findall(extra))


def retimed(kept: str, was: str, at: str) -> str:
    """What is kept of a thing whose time changed: an alarm at an instant moves as far as the thing did, and goes when it has no
    time any more. One some time before follows by itself."""
    if not kept or was == at or not was:
        return kept
    if not at:
        return BLOCK.sub(lambda m: "" if INSTANT.search(m[0]) else m[0], kept)
    by = parse_when(at, len(at) == 10) - parse_when(was, len(was) == 10)
    return INSTANT.sub(lambda m: m[1] + (_instant(m[2]) + by).strftime(STAMP), kept)


def turned(kept: str, was: When | None, now: When | None, repeats: bool, end: bool = False) -> str:
    """What is kept of a thing that got an hour, or lost it: its alarms ring at the hour of the day they did."""
    if not was or not now or was.allday == now.allday or not (had := minutes(kept, was, repeats)[0]):
        return kept
    anew = (round((now.at - (now.day + (was.at - timedelta(minutes=n) - was.day))).total_seconds() / 60) for n in had)
    return put(kept, sorted({n if _says(n, now.allday) else 0 for n in anew}, reverse=True), end)


def tied(kept: str, start: bool, due: bool) -> str:
    """For a client: an alarm that counts from what the to-do does not say counts from what it does."""
    def tie(m: re.Match) -> str:
        params = m[1]
        if "VALUE=DATE-TIME" in params.upper():
            return m[0]
        ends = "RELATED=END" in params.upper()
        if ends and not due or not ends and not start and due:
            params = re.sub(r";RELATED=[^;]*", "", params, flags=re.I) + ("" if ends else ";RELATED=END")
        return f"TRIGGER{params}:{m[2]}"
    return TRIGGER.sub(tie, kept) if start or due else kept


def words(before: Iterable[int], allday: bool) -> str:
    """As a person reads them (the approvals): what web/shared/1/alarms.ts says on a page."""
    def one(n: int) -> str:
        if allday:
            days, at = max(0, -(-n // 1440)), -n % 1440
            clock = f"{at // 60:02}:{at % 60:02}"
            return t("{n}일 전 {clock}", n=days, clock=clock) if days else t("그날 {clock}", clock=clock)
        if n and n % 1440 == 0:
            return t("{n}일 전", n=n // 1440)
        if n and n % 60 == 0:
            return t("{n}시간 전", n=n // 60)
        return t("{n}분 전", n=n) if n else t("정각")
    return ", ".join(one(n) for n in before)


# ── the clock ─────────────────────────────────────────────────────────────

KIND = "alarms"               # the [notice] of apps/calendar/app.toml and apps/todo/app.toml
LOOK = 5.0                    # seconds between two looks
AHEAD = timedelta(hours=26)   # how far on the alarms are laid out,
LAID = 3600.0                 # and for how many seconds that is good while nothing changes
STANDS = timedelta(hours=24)  # an alarm nobody did anything about stands no longer


@dataclass(frozen=True)
class Due:
    """One ringing of one thing. `of`: the thing, by its address (`event:…`); `to`: a person's uid, or "@<project>", whoever is in
    it then."""
    app: str
    of: str
    to: str
    rings: datetime
    over: datetime
    when: When
    says: str

    @property
    def id(self) -> str:
        return f"{self.of}:{self.rings.timestamp():.0f}"

    def said(self) -> dict[str, Any]:
        return {"of": self.of, "text": in_words(lambda: text(self)), "until": self.over.timestamp()}


def coming(kept: str, changed: float, whens: Iterable[When], lo: datetime, hi: datetime) -> Iterator[tuple[datetime, When]]:
    """What rings in [lo, hi) of a thing last changed at `changed`, and for which of its times."""
    alarms, since = read(kept), datetime.fromtimestamp(changed, timezone.utc)
    for i, w in enumerate(whens):
        for a in alarms:
            at = a.rings(w)
            if lo <= at < hi and at >= since and not (a.seen and a.seen >= at) and not (a.instant and i):
                yield at, w


def reach(kept: str) -> tuple[timedelta, timedelta]:
    """How far before and after what rings the thing itself may be."""
    spans = [a.before for a in read(kept)] + [timedelta()]
    return -min(spans) + timedelta(days=1), max(spans) + timedelta(days=1)


class Clock:
    """What stands at a moment. `lay(lo, hi)`: every ringing between two, from the store; `mark()`: another when the store has
    changed; `members`: who is in a project."""

    def __init__(self, *, lay: Callable[[datetime, datetime], list[Due]], mark: Callable[[], Any], members: Callable[[str], Iterable[str]]):
        self.lay, self.mark, self.members = lay, mark, members
        self.laid: list[Due] = []
        self.good: tuple[Any, float] = (None, 0.0)

    def stands(self, now: float) -> dict[tuple[str, str, str], Things]:
        """By person and app what has come due and is not over, the latest first; of one thing the latest alone."""
        mark, at = self.mark(), datetime.fromtimestamp(now, timezone.utc)
        if mark != self.good[0] or now >= self.good[1]:
            self.laid, self.good = self.lay(at - STANDS, at + AHEAD), (mark, now + LAID)
        out: dict[tuple[str, str, str], dict[str, Due]] = {}
        for d in sorted(self.laid, key=lambda d: d.rings, reverse=True):
            if d.rings <= at < min(d.over, d.rings + STANDS):
                for uid in self.members(d.to[1:]) if d.to.startswith("@") else (d.to,):
                    out.setdefault((uid, d.app, KIND), {}).setdefault(d.of, d)
        return {who: [(d.id, d.said) for d in ds.values()] for who, ds in out.items()}


def text(d: Due) -> str:
    """`15:00 what it is`, with the day where it is another than the one it rings on."""
    at = d.when.at.astimezone()
    ahead = (at.date() - d.rings.astimezone().date()).days
    day = (t("오늘") if d.when.allday else "") if ahead == 0 else t("내일") if ahead == 1 else i18n.day(at.timestamp())
    return " ".join(x for x in (day, "" if d.when.allday else at.strftime("%H:%M"), d.says) if x)
