"""A to-do (portal/todo.py) as an iCalendar VTODO and back (RFC 5545 §3.6.2), for CalDAV (portal/caldav.py).

What is held here goes both ways: SUMMARY, DESCRIPTION, DUE (a date, or an instant when the to-do has an hour), DTSTART
(the day it is meant for), STATUS (NEEDS-ACTION · IN-PROCESS · COMPLETED), PRIORITY (1–4: starred), RRULE (the service's
subset) and RELATED-TO (what it lies under). What a client writes besides — its alarms above all — is kept as it came and
given back: a phone that finds its alarm gone after a change made elsewhere would stop ringing. The day a to-do is meant
for goes as DTSTART where the standard lets it (before DUE, of its kind) and always as X-M00NNY-DAY, which a client that
does not know it gives back untouched.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime, timezone

from . import alarms, caldav
from .calendar import content_lines, escape
from .caltime import CalendarError, fmt, ics_time, parse_rule, parse_when
from .i18n import t
from .todo import MAX_NOTE, MAX_TASKS, Task, list_key

MAX_EXTRA = 20_000  # characters of what a client wrote that is not held here
DAY = "X-M00NNY-DAY"
STATUS = {"": "NEEDS-ACTION", "doing": "IN-PROCESS"}
HELD = {"UID", "SUMMARY", "DESCRIPTION", "DUE", "DTSTART", "DURATION", "STATUS", "COMPLETED", "PERCENT-COMPLETE", "RRULE", DAY,
        "DTSTAMP", "CREATED", "LAST-MODIFIED", "SEQUENCE"}  # written anew each time


def starred(extra: str) -> bool | None:
    """What the kept PRIORITY says; None when there is none."""
    m = re.search(r"^PRIORITY(?:;[^:]*)?:(\d)", extra, re.M)
    return 1 <= int(m[1]) <= 4 if m else None


def write(x: Task, domain: str, uid_of: Callable[[str], str]) -> str:
    """One to-do as an iCalendar object. `uid_of(id)`: the UID of another of the list."""
    stamp = lambda s: ics_time(datetime.fromtimestamp(s, timezone.utc), False)  # noqa: E731
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//m00nny//calendar//KO", "CALSCALE:GREGORIAN", "BEGIN:VTODO",
             f"UID:{escape(x.ical_uid) if x.ical_uid else f'{x.id}@{domain}'}", f"DTSTAMP:{stamp(x.updated)}",
             f"CREATED:{stamp(x.created)}", f"LAST-MODIFIED:{stamp(x.updated)}", f"SUMMARY:{escape(x.text)}", f"SEQUENCE:{x.seq}"]
    if x.note:
        lines.append(f"DESCRIPTION:{escape(x.note)}")
    date = lambda d: ics_time(parse_when(d, True), True)  # noqa: E731
    if x.due_at:
        at = ics_time(parse_when(x.due_at, False), False)
        lines += [f"DUE:{at}"] + ([f"DTSTART:{at}"] if x.rrule else [])
    elif x.due:
        start = x.day if x.day and x.day < x.due and not x.rrule else x.due if x.rrule else ""
        lines += [f"DUE;VALUE=DATE:{date(x.due)}"] + ([f"DTSTART;VALUE=DATE:{date(start)}"] if start else [])
    elif x.day:
        lines.append(f"DTSTART;VALUE=DATE:{date(x.day)}")
    if x.day:
        lines.append(f"{DAY}:{date(x.day)}")
    if x.done:
        lines += ["STATUS:COMPLETED", f"COMPLETED:{stamp(x.done_at or x.updated)}", "PERCENT-COMPLETE:100"]
    else:
        lines.append(f"STATUS:{STATUS[x.state]}")
    if x.rrule:
        lines.append(f"RRULE:{parse_rule(x.rrule).text()}")  # type: ignore[union-attr]
    if x.parent:
        lines.append(f"RELATED-TO;RELTYPE=PARENT:{escape(uid_of(x.parent))}")
    extra = x.extra
    if starred(extra) not in (None, x.star) or (starred(extra) is None and x.star):
        extra = re.sub(r"^PRIORITY[;:].*\n", "", extra, flags=re.M)
        lines += ["PRIORITY:1"] if x.star else []
    extra = alarms.tied(extra, *(any(ln.startswith(name) for ln in lines) for name in ("DTSTART", "DUE")))
    lines += [*extra.splitlines(), "END:VTODO", "END:VCALENDAR"]
    return content_lines(lines)


def read(text: str) -> dict:
    """The one VTODO of an iCalendar object: the to-do's fields it says, with `uid`, `parent_uid`, `done` and `extra`.
    A field it does not say is left out, except those whose absence says something (no due day, no repeat, no note)."""
    depth: list[str] = []
    todos: list[list[str]] = []
    for ln in caldav.unfold(text):
        name, _, value = caldav.prop_line(ln)
        if name == "BEGIN" and value.strip().upper() == "VTODO" and depth[-1:] == ["VCALENDAR"]:
            todos.append([])
        elif len(depth) > 1 and depth[1] == "VTODO" and not (name == "END" and len(depth) == 2):
            todos[-1].append(ln)
        if name == "BEGIN":
            depth.append(value.strip().upper())
        elif name == "END" and depth:
            depth.pop()
    if not todos:
        raise caldav.DavError(403, t("VTODO 가 없습니다."))
    if len(todos) > 1:
        raise caldav.DavError(403, t("한 자원에는 VTODO 하나입니다."))
    out: dict = {"text": "", "note": "", "due": "", "due_at": "", "rrule": "", "done": False, "state": "", "uid": "", "parent_uid": ""}
    extra: list[str] = []
    start = kept_day = ""
    inner = 0
    for ln in todos[0]:
        name, params, value = caldav.prop_line(ln)
        if name == "BEGIN":
            inner += 1
        if inner:
            extra.append(ln)
            inner -= name == "END"
            continue
        if name == "SUMMARY":
            out["text"] = " ".join(caldav.unescape(value).split())
        elif name == "DESCRIPTION":
            out["note"] = caldav.unescape(value).strip()[:MAX_NOTE]
        elif name == "UID":
            out["uid"] = value.strip()[:255]
        elif name == "DUE":
            dt, whole = caldav.read_time(value, params)
            out["due"] = local_day(value, params, dt, whole)
            out["due_at"] = "" if whole else fmt(dt, False)
        elif name == "DTSTART":
            start = local_day(value, params, *caldav.read_time(value, params))
        elif name == DAY:
            kept_day = fmt(caldav.read_time(value, params)[0], True)
        elif name == "STATUS":
            s = value.strip().upper()
            out["done"], out["state"] = s in ("COMPLETED", "CANCELLED"), "doing" if s == "IN-PROCESS" else ""
        elif name == "RRULE":
            try:
                rule = parse_rule(value)
            except CalendarError as e:
                raise caldav.DavError(403, t("이 반복은 아직 받지 않습니다: {why}", why=str(e))) from e
            out["rrule"] = rule.text() if rule else ""
        elif name == "RELATED-TO" and params.get("RELTYPE", "PARENT").upper() == "PARENT":
            out["parent_uid"] = caldav.unescape(value).strip()
        elif name not in HELD and "TZID" not in params:  # a time in a zone would need the zone's table beside it
            extra.append(ln)
    if start and start != out["due"]:
        out["day"] = start
    elif kept_day:
        out["day"] = kept_day
    out["extra"] = "".join(f"{ln}\n" for ln in extra)
    if len(out["extra"]) > MAX_EXTRA:
        raise caldav.DavError(403, t("할 일에 딸린 것이 너무 큽니다."))
    out["star"] = bool(starred(out["extra"]))
    if out["rrule"] and not (out["due"] or out.get("day")):
        out["day"] = start or datetime.now().date().isoformat()  # a repeat needs a day to count from
    return out


def local_day(value: str, params: dict[str, str], dt: datetime, whole: bool) -> str:
    """The day a client's time falls on where it was written: as written with a zone or none, else on the server's day."""
    if whole:
        return fmt(dt, True)
    return dt.astimezone().date().isoformat() if value.strip().endswith("Z") else f"{value.strip()[:4]}-{value.strip()[4:6]}-{value.strip()[6:8]}"


class Shelf:
    """A list of to-dos as a CalDAV collection of VTODOs (caldav.Shelf's kind)."""

    component = "VTODO"
    color = ""
    main = False

    def __init__(self, store, uid: str, group: str, name: str):  # noqa: ANN001
        self.store, self.uid, self.group, self.name = store, uid, group, name
        self.id = f"tasks.{group}" if group else "tasks"

    @property
    def version(self) -> int:
        return self.store.list_version(self.uid, self.group)

    def all(self) -> list[Task]:
        return self.store.tasks_on(self.uid, self.group)

    def get(self, res: str) -> Task | None:
        x = self.store.task(res)
        return x if x and x.group == self.group and (self.group or x.uid == self.uid) else None

    def gone(self, since: int) -> list[str]:
        return self.store.tombstones(list_key(self.uid, self.group), since)

    def ics(self, xs: list[Task], domain: str) -> str:
        def uid_of(tid: str) -> str:
            p = self.store.task(tid)
            return p.ical_uid if p and p.ical_uid else f"{tid}@{domain}"
        if len(xs) == 1:
            return write(xs[0], domain, uid_of)
        inner = [write(x, domain, uid_of).split("BEGIN:VTODO", 1)[1].rsplit("END:VCALENDAR", 1)[0] for x in xs]
        return ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//m00nny//calendar//KO\r\nCALSCALE:GREGORIAN\r\n"
                + "".join("BEGIN:VTODO" + x for x in inner) + "END:VCALENDAR\r\n")

    def meets(self, x: Task, lo: datetime | None, hi: datetime | None) -> bool:
        """RFC 4791 §9.9 in short: one with no day of its own matches any range."""
        when = [parse_when(d, True) for d in (x.due, x.day) if d]
        return not when or any((lo is None or d >= lo) and (hi is None or d < hi) for d in when)

    def delete(self, res: str) -> None:
        self.store.delete_task(res)

    def put(self, uid: str, res: str, current: Task | None, text: str, domain: str) -> tuple[Task, bool]:
        """Write what a client sent. → the to-do, and whether it is what was sent (else the client reads it again)."""
        v = read(text)
        given = v.pop("uid")
        mine = self.all()
        by_uid = {x.ical_uid or f"{x.id}@{domain}": x for x in mine}
        parent = by_uid.get(v["parent_uid"]) if v["parent_uid"] else None
        if parent and not parent.parent and parent.id != res and not (current and self.store.children(current.id)):
            v["parent"] = parent.id
        else:
            v["parent"] = ""
            if v["parent_uid"]:  # not here (yet), or a depth this does not hold: kept as it was written, and read when it comes
                v["extra"] += f"RELATED-TO;RELTYPE=PARENT:{escape(v['parent_uid'])}\n"
        del v["parent_uid"]
        done = v.pop("done")
        v["star"] = int(v["star"])
        v["text"] = v["text"][:200] or t("(제목 없음)")
        if given:
            v["ical_uid"] = given
        if current:
            if current.due_at and v["due_at"] == current.due_at:
                v["due"] = current.due  # the hour is the same: so is the day it was said to be, wherever the client is
            if done:
                del v["state"]  # finished, not taken back
            x = self.store.update_task(res, uid, **v, **({} if done else {"done": 0, "done_at": 0}))
        else:
            if len(mine) >= MAX_TASKS:
                raise caldav.DavError(507, t("할 일은 {n}개까지입니다. 끝난 것을 먼저 치우세요.", n=MAX_TASKS))
            x = self.store.add_task(uid, v.pop("text"), v.pop("due"), self.group, tid=res, **v)
        for y in mine:  # one that came before what it lies under
            line = f"RELATED-TO;RELTYPE=PARENT:{escape(x.ical_uid or f'{x.id}@{domain}')}\n"
            if not x.parent and y.id != x.id and line in y.extra and not self.store.children(y.id):
                self.store.update_task(y.id, uid, parent=x.id, extra=y.extra.replace(line, ""))
        if done and not (current and current.done):
            y = self.store.finish_task(res, uid, datetime.now().date().isoformat())
            return y, y.done
        return x, True
