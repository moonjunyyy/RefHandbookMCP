"""Times and repeats as the calendar service keeps them (docs/calendar.md "Time"): UTC instants and dates, and the RRULE
subset it expands — shared by its events (portal/calendar.py), its to-dos (portal/todo.py) and CalDAV (portal/caldav.py)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from .i18n import t

DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
INSTANT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?Z$")
FREQS = ("DAILY", "WEEKLY", "MONTHLY", "YEARLY")
DAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
MAX_OCCURRENCES = 1000  # of one event in one query: a bound, not a feature


class CalendarError(ValueError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


# ── time ──────────────────────────────────────────────────────────────────


def parse_when(text: str, allday: bool) -> datetime:
    """A stored or given time as a UTC datetime (a date at midnight when allday)."""
    if allday:
        if not DATE.match(text):
            raise CalendarError(400, t("종일 일정의 날짜는 YYYY-MM-DD 꼴입니다."))
        try:
            d = date.fromisoformat(text)
        except ValueError as e:
            raise CalendarError(400, t("종일 일정의 날짜는 YYYY-MM-DD 꼴입니다.")) from e
        return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
    if not INSTANT.match(text):
        raise CalendarError(400, t("시각은 UTC 로 YYYY-MM-DDTHH:MM:SSZ 꼴입니다."))
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError as e:
        raise CalendarError(400, t("시각은 UTC 로 YYYY-MM-DDTHH:MM:SSZ 꼴입니다.")) from e


def parse_bound(text: str) -> datetime:
    """A query bound: a date or an instant."""
    return parse_when(text, allday=bool(DATE.match(text)))


def fmt(dt: datetime, allday: bool) -> str:
    return dt.date().isoformat() if allday else dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def ics_time(dt: datetime, allday: bool) -> str:
    return dt.strftime("%Y%m%d") if allday else dt.strftime("%Y%m%dT%H%M%SZ")


# ── repeats ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Rule:
    freq: str
    interval: int = 1
    count: int | None = None
    until: datetime | None = None
    byday: tuple[int, ...] = ()  # weekday numbers (Monday 0), weekly only

    def text(self) -> str:
        parts = [f"FREQ={self.freq}"]
        if self.interval != 1:
            parts.append(f"INTERVAL={self.interval}")
        if self.byday:
            parts.append("BYDAY=" + ",".join(DAYS[d] for d in self.byday))
        if self.count is not None:
            parts.append(f"COUNT={self.count}")
        if self.until is not None:
            parts.append("UNTIL=" + self.until.strftime("%Y%m%dT%H%M%SZ"))
        return ";".join(parts)


def parse_rule(text: str) -> Rule | None:
    """The RRULE subset this service expands; CalendarError on anything else."""
    text = (text or "").strip()
    if not text:
        return None
    fields: dict[str, str] = {}
    for part in text.split(";"):
        k, _, v = part.partition("=")
        k = k.strip().upper()
        if not k or not v or k in fields:
            raise CalendarError(400, t("반복 규칙을 읽을 수 없습니다: {rule}", rule=text))
        fields[k] = v.strip().upper()
    freq = fields.pop("FREQ", "")
    if freq not in FREQS:
        raise CalendarError(400, t("반복은 DAILY·WEEKLY·MONTHLY·YEARLY 중 하나입니다."))
    try:
        interval = int(fields.pop("INTERVAL", "1"))
        count = int(fields.pop("COUNT")) if "COUNT" in fields else None
    except ValueError as e:
        raise CalendarError(400, t("반복 규칙을 읽을 수 없습니다: {rule}", rule=text)) from e
    if interval < 1 or interval > 366 or (count is not None and not 1 <= count <= MAX_OCCURRENCES):
        raise CalendarError(400, t("반복 규칙을 읽을 수 없습니다: {rule}", rule=text))
    until = None
    if "UNTIL" in fields:
        u = fields.pop("UNTIL")
        try:
            until = (datetime.strptime(u, "%Y%m%dT%H%M%SZ") if "T" in u else datetime.strptime(u, "%Y%m%d")).replace(tzinfo=timezone.utc)
        except ValueError as e:
            raise CalendarError(400, t("반복 규칙을 읽을 수 없습니다: {rule}", rule=text)) from e
    byday: tuple[int, ...] = ()
    if "BYDAY" in fields:
        if freq != "WEEKLY":
            raise CalendarError(400, t("BYDAY 는 매주 반복에서만 씁니다."))
        try:
            byday = tuple(sorted({DAYS.index(d) for d in fields.pop("BYDAY").split(",")}))
        except ValueError as e:
            raise CalendarError(400, t("반복 규칙을 읽을 수 없습니다: {rule}", rule=text)) from e
    if fields:
        raise CalendarError(400, t("반복 규칙에서 모르는 부분: {part}", part=", ".join(sorted(fields))))
    if count is not None and until is not None:
        raise CalendarError(400, t("COUNT 와 UNTIL 은 함께 쓰지 않습니다."))
    return Rule(freq, interval, count, until, byday)


def _add_months(d: datetime, months: int) -> datetime | None:
    y, m = divmod(d.month - 1 + months, 12)
    try:
        return d.replace(year=d.year + y, month=m + 1)
    except ValueError:
        return None  # no such day that month (the 31st, Feb 29): the standard skips it


def occurrences(start: datetime, rule: Rule | None) -> Iterator[datetime]:
    """The starts of an event's instances, in order, from its first; finite under COUNT/UNTIL, else
    the caller stops. Weekly BYDAY: the named days of every INTERVAL-th week from the week of `start`
    (weeks start on Monday), none before `start`."""
    if rule is None:
        yield start
        return
    n = 0

    def ok(dt: datetime) -> bool:
        return rule.until is None or dt <= rule.until

    if rule.freq == "WEEKLY" and rule.byday:
        week = start - timedelta(days=start.weekday())
        w = 0
        while True:
            for d in rule.byday:
                dt = week + timedelta(days=w * 7 * rule.interval + d)
                if dt < start:
                    continue
                if not ok(dt) or (rule.count is not None and n >= rule.count):
                    return
                n += 1
                yield dt
            w += 1
            if w > 100000:
                return
        return
    k = 0
    while True:
        if rule.freq == "DAILY":
            dt: datetime | None = start + timedelta(days=k * rule.interval)
        elif rule.freq == "WEEKLY":
            dt = start + timedelta(days=7 * k * rule.interval)
        elif rule.freq == "MONTHLY":
            dt = _add_months(start, k * rule.interval)
        else:
            dt = _add_months(start, 12 * k * rule.interval)
        k += 1
        if k > 100000:
            return
        if dt is None:
            continue
        if not ok(dt):
            return
        if rule.count is not None and n >= rule.count:
            return
        n += 1  # only generated instances count: a month without the day is not one
        yield dt
