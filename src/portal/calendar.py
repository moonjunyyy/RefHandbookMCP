"""Calendars: one for each person and one for each of their projects, with iCalendar events, behind
the site sign-in (docs/calendar.md).

    GET    /calendar/api/v1/calendars                the calendars this person may see (made on first sight)
    POST   /calendar/api/v1/calendars                another one of theirs, or of a project of theirs
    PATCH  /calendar/api/v1/calendars/<id>           name, color
    DELETE /calendar/api/v1/calendars/<id>           not the main one of a person or a project
    GET    /calendar/api/v1/events?from&to[&cal=a,b] the occurrences in [from, to): repeats expanded
    POST   /calendar/api/v1/events                   {cal, summary, start, end, allday, rrule, ...}
    GET/PATCH/DELETE /calendar/api/v1/events/<id>    events are within a model's reach too (portal/things.py): OPTIONS, ?try=1, revs
    GET    /calendar/api/v1/freebusy?group=cn&from&to  the members' busy spans, without their titles
    GET/POST/DELETE /calendar/api/v1/feeds[/<token>]   subscription addresses, read-only
    GET    /calendar/feed/<token>.ics                 the feed itself (a public route: the token is the key)
    …/tasks · /tasklists · /members · /links          to-dos, and what belongs together (portal/todo.py)
    GET    /calendar/api/v1/devices                  the device passwords (name, when made and last used — never the password)
    POST   /calendar/api/v1/devices {name}           a new one: the password is in the answer, once
    DELETE /calendar/api/v1/devices/<id>
    /calendar/dav/…                                  CalDAV (portal/caldav.py), HTTP Basic with uid and a device password

nginx mints the token for the audience `calendar`; what a person may see is theirs and their projects'
(portal/membership.py, NSS, on every request). Time is kept as UTC instants (2026-11-02T09:00:00Z) and
all-day events as dates (2026-11-02, the end exclusive), which is what the ICS feed says as it is.
Repeats are an RRULE subset expanded here: FREQ=DAILY|WEEKLY|MONTHLY|YEARLY, INTERVAL, COUNT, UNTIL,
BYDAY (weekly), plus EXDATE (the instances taken out; they still count toward COUNT, as the standard
says). A write must say `Content-Type: application/json` (as portal/apps.py: a cross-site form cannot).
To-dos stand on lists of their own and links join them to events and notes (portal/todo.py, docs/todo.md); they are
not events and do not go into the feeds.
An event on a project's calendar and a to-do on a project's list may name one member as its 담당 (the one
it is assigned to); a person's own have none: there is no one else to choose.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import threading
import time
import uuid
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from . import alarms, caldav, membership, permissions, stores, things, todo, tokens
from .caltime import (DATE, MAX_OCCURRENCES, CalendarError, Rule, fmt, ics_time, occurrences, parse_bound, parse_rule,  # noqa: F401 — read from here too
                      parse_when)
from .config import Settings
from .i18n import N_, t
from .security import SecurityHeadersMiddleware
from .voice import Voice, heard

AUDIENCE = "calendar"
PREFIX = "/calendar/api/v1"
FEED = "/calendar/feed"
NAME = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
MAX_SPAN_DAYS = 400  # of one events query
MAIN_NAME = N_("내 캘린더")  # a person's main calendar, named in their language when first seen

SCHEMA = """
CREATE TABLE IF NOT EXISTS calendars (
    id      TEXT PRIMARY KEY,
    owner   TEXT NOT NULL,              -- a uid (kind user) or a project's cn (kind group)
    kind    TEXT NOT NULL,              -- user | group
    name    TEXT NOT NULL,
    color   TEXT NOT NULL DEFAULT '',
    main    INTEGER NOT NULL DEFAULT 0, -- the one made for the owner on first sight: cannot be deleted
    created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS calendars_owner ON calendars(owner, kind);
CREATE TABLE IF NOT EXISTS events (
    id          TEXT PRIMARY KEY,
    cal         TEXT NOT NULL REFERENCES calendars(id) ON DELETE CASCADE,
    summary     TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    location    TEXT NOT NULL DEFAULT '',
    start       TEXT NOT NULL,          -- 2026-11-02T09:00:00Z, or 2026-11-02 when allday
    end         TEXT NOT NULL,          -- exclusive
    allday      INTEGER NOT NULL DEFAULT 0,
    rrule       TEXT NOT NULL DEFAULT '',
    exdates     TEXT NOT NULL DEFAULT '[]',
    status      TEXT NOT NULL DEFAULT 'CONFIRMED',
    created     REAL NOT NULL,
    created_by  TEXT NOT NULL,
    updated     REAL NOT NULL,
    updated_by  TEXT NOT NULL,
    seq         INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS events_cal ON events(cal, start);
CREATE TABLE IF NOT EXISTS feeds (
    token   TEXT PRIMARY KEY,
    uid     TEXT NOT NULL,
    cals    TEXT NOT NULL,              -- JSON list of calendar ids, [] = all the person may see
    name    TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS tombstones (
    cal     TEXT NOT NULL,              -- an event deleted from this calendar, at this version (sync-collection)
    id      TEXT NOT NULL,
    version INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS tombstones_cal ON tombstones(cal, version);
CREATE TABLE IF NOT EXISTS devices (
    id        TEXT PRIMARY KEY,
    uid       TEXT NOT NULL,
    name      TEXT NOT NULL,
    secret    TEXT NOT NULL,            -- sha256 of the password; the password itself is shown once and kept nowhere
    created   REAL NOT NULL,
    last_used REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS devices_uid ON devices(uid);
"""
FORM = stores.Form("calendar", (
    stores.Step("0.11.0", "calendars, events, to-dos, a phone's passwords", (
        stores.Objects(SCHEMA + todo.SCHEMA),
        stores.Columns("calendars", (("version", "INTEGER NOT NULL DEFAULT 0"),)),  # grows with every change under it: the ctag / sync-token
        stores.Columns("events", (("ver", "INTEGER NOT NULL DEFAULT 0"),            # the calendar's version at the last write
                                  ("ical_uid", "TEXT NOT NULL DEFAULT ''"),         # the UID a CalDAV client gave, kept as it came
                                  ("assignee", "TEXT NOT NULL DEFAULT ''"))),       # the 담당: one member of the calendar's project, or none
        todo.SHARED)),
    stores.Step("0.15.0", "a to-do's day, time, note and repeat; lists over CalDAV; what goes with what", todo.APP),
    stores.Step("0.36.0", "when a to-do was begun, and the days it had before", todo.PLANS),
    stores.Step("0.43.0", "an event's alarms", (stores.Columns("events", (("extra", "TEXT NOT NULL DEFAULT ''"),)),))))  # iCalendar lines (portal/alarms.py)
MAX_DEVICES = 20  # of one person


# ── the store ─────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Calendar:
    id: str
    owner: str
    kind: str
    name: str
    color: str
    main: bool
    created: float
    version: int = 0

    def json(self) -> dict:
        return {"id": self.id, "owner": self.owner, "kind": self.kind, "name": self.name, "color": self.color,
                "main": self.main, "created": self.created, "version": self.version}


@dataclass(frozen=True)
class Event:
    id: str
    cal: str
    summary: str
    description: str
    location: str
    start: str
    end: str
    allday: bool
    rrule: str
    exdates: tuple[str, ...]
    status: str
    created: float
    created_by: str
    updated: float
    updated_by: str
    seq: int
    ver: int = 0
    ical_uid: str = ""
    assignee: str = ""  # the 담당: a member of the calendar's project, or none
    extra: str = ""     # its alarms, as iCalendar has them

    def when(self) -> alarms.When:
        return alarms.span(self.start, self.end, self.allday)

    def json(self) -> dict:
        before, others = alarms.minutes(self.extra, self.when(), bool(self.rrule)) if self.extra else ([], 0)
        return {"id": self.id, "cal": self.cal, "summary": self.summary, "description": self.description,
                "location": self.location, "start": self.start, "end": self.end, "allday": self.allday,
                "rrule": self.rrule, "exdates": list(self.exdates), "status": self.status, "created": self.created,
                "created_by": self.created_by, "updated": self.updated, "updated_by": self.updated_by, "seq": self.seq,
                "assignee": self.assignee, "alarms": before, "alarms_else": others}


class Store(todo.TaskStore):
    def __init__(self, path: str):
        self._lock = threading.Lock()
        self.db = stores.connect(path, FORM, isolation_level=None)
        self.db.execute("PRAGMA foreign_keys = ON")

    # calendars
    def _cal(self, row: tuple) -> Calendar:
        return Calendar(row[0], row[1], row[2], row[3], row[4], bool(row[5]), row[6], row[7])

    def _bump(self, cid: str) -> int:
        """A change under the calendar: its version grows (the ctag and the sync-token). Under the lock."""
        self.db.execute("UPDATE calendars SET version=version+1 WHERE id=?", (cid,))
        return self.db.execute("SELECT version FROM calendars WHERE id=?", (cid,)).fetchone()[0]

    def main_calendar(self, owner: str, kind: str, name: str = "") -> Calendar:
        """The owner's main calendar, made on first sight (named `name`, else after the owner)."""
        with self._lock:
            row = self.db.execute("SELECT * FROM calendars WHERE owner=? AND kind=? AND main=1", (owner, kind)).fetchone()
            if row:
                return self._cal(row)
            cid = f"{kind[0]}-{uuid.uuid4().hex[:12]}"
            name = name or owner
            self.db.execute("INSERT INTO calendars VALUES (?,?,?,?,?,1,?,0)", (cid, owner, kind, name, "", time.time()))
            return self._cal(self.db.execute("SELECT * FROM calendars WHERE id=?", (cid,)).fetchone())

    def calendars_of(self, owner: str, kind: str) -> list[Calendar]:
        with self._lock:
            rows = self.db.execute("SELECT * FROM calendars WHERE owner=? AND kind=? ORDER BY main DESC, created", (owner, kind)).fetchall()
        return [self._cal(r) for r in rows]

    def calendar(self, cid: str) -> Calendar | None:
        with self._lock:
            row = self.db.execute("SELECT * FROM calendars WHERE id=?", (cid,)).fetchone()
        return self._cal(row) if row else None

    def add_calendar(self, owner: str, kind: str, name: str, color: str) -> Calendar:
        cid = f"{kind[0]}-{uuid.uuid4().hex[:12]}"
        with self._lock:
            self.db.execute("INSERT INTO calendars VALUES (?,?,?,?,?,0,?,0)", (cid, owner, kind, name, color, time.time()))
            return self._cal(self.db.execute("SELECT * FROM calendars WHERE id=?", (cid,)).fetchone())

    def update_calendar(self, cid: str, name: str | None, color: str | None) -> Calendar:
        with self._lock:
            if name is not None:
                self.db.execute("UPDATE calendars SET name=? WHERE id=?", (name, cid))
            if color is not None:
                self.db.execute("UPDATE calendars SET color=? WHERE id=?", (color, cid))
            return self._cal(self.db.execute("SELECT * FROM calendars WHERE id=?", (cid,)).fetchone())

    def delete_calendar(self, cid: str) -> None:
        with self._lock:
            self.db.execute("DELETE FROM calendars WHERE id=?", (cid,))

    # events
    def _event(self, row: tuple) -> Event:
        return Event(row[0], row[1], row[2], row[3], row[4], row[5], row[6], bool(row[7]), row[8],
                     tuple(json.loads(row[9])), row[10], row[11], row[12], row[13], row[14], row[15], row[16], row[17], row[18], row[19])

    def event(self, eid: str) -> Event | None:
        with self._lock:
            row = self.db.execute("SELECT * FROM events WHERE id=?", (eid,)).fetchone()
        return self._event(row) if row else None

    def events_of(self, cals: list[str]) -> list[Event]:
        if not cals:
            return []
        q = ",".join("?" * len(cals))
        with self._lock:
            rows = self.db.execute(f"SELECT * FROM events WHERE cal IN ({q}) ORDER BY start", cals).fetchall()
        return [self._event(r) for r in rows]

    def add_event(self, by: str, eid: str = "", **v) -> Event:  # noqa: ANN003
        eid = eid or uuid.uuid4().hex
        now = time.time()
        with self._lock:
            ver = self._bump(v["cal"])
            self.db.execute("INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,?,'',?,?)",
                            (eid, v["cal"], v["summary"], v["description"], v["location"], v["start"], v["end"],
                             int(v["allday"]), v["rrule"], json.dumps(v["exdates"]), "CONFIRMED", now, by, now, by, ver,
                             v.get("assignee", ""), v.get("extra", "")))
            return self._event(self.db.execute("SELECT * FROM events WHERE id=?", (eid,)).fetchone())

    def update_event(self, eid: str, by: str, **v) -> Event:  # noqa: ANN003
        with self._lock:
            was = self.db.execute("SELECT cal FROM events WHERE id=?", (eid,)).fetchone()
            ver = self._bump(v["cal"])
            if was and was[0] != v["cal"]:  # moved to another calendar: gone from the old one's point of view
                old_ver = self._bump(was[0])
                self.db.execute("INSERT INTO tombstones VALUES (?,?,?)", (was[0], eid, old_ver))
            self.db.execute("UPDATE events SET cal=?, summary=?, description=?, location=?, start=?, end=?, allday=?, rrule=?,"
                            " exdates=?, updated=?, updated_by=?, seq=seq+1, ver=? WHERE id=?",
                            (v["cal"], v["summary"], v["description"], v["location"], v["start"], v["end"], int(v["allday"]),
                             v["rrule"], json.dumps(v["exdates"]), time.time(), by, ver, eid))
            for column in ("assignee", "extra"):  # a writer that does not know of one (a device over CalDAV, of the 담당) leaves it as it was
                if column in v:
                    self.db.execute(f"UPDATE events SET {column}=? WHERE id=?", (v[column], eid))
            return self._event(self.db.execute("SELECT * FROM events WHERE id=?", (eid,)).fetchone())

    # alarms (portal/alarms.py): what rings, whose it is, and when that may be another
    def alarmed(self) -> list[tuple[str, Event]]:
        """The events with alarms, each with whose it is: a uid, or @<project>."""
        with self._lock:
            rows = self.db.execute("SELECT CASE c.kind WHEN 'group' THEN '@' || c.owner ELSE c.owner END, e.* FROM events e JOIN calendars c ON c.id = e.cal"
                                   " WHERE e.extra != ''").fetchall()
        return [(r[0], self._event(r[1:])) for r in rows]

    def owners(self) -> set[str]:
        """Everybody who has anything here: uids, and @<project>."""
        with self._lock:
            rows = self.db.execute("SELECT CASE kind WHEN 'group' THEN '@' || owner ELSE owner END FROM calendars UNION"
                                   " SELECT CASE grp WHEN '' THEN uid ELSE '@' || grp END FROM tasks").fetchall()
        return {r[0] for r in rows}

    def mark(self) -> tuple[int, int]:
        """Another once anything was written, here or by another process."""
        with self._lock:
            return self.db.total_changes, self.db.execute("PRAGMA data_version").fetchone()[0]

    def set_ical(self, eid: str, ical_uid: str) -> None:
        with self._lock:
            self.db.execute("UPDATE events SET ical_uid=? WHERE id=?", (ical_uid[:255], eid))

    def delete_event(self, eid: str) -> None:
        with self._lock:
            row = self.db.execute("SELECT cal FROM events WHERE id=?", (eid,)).fetchone()
            if not row:
                return
            ver = self._bump(row[0])
            self.db.execute("DELETE FROM events WHERE id=?", (eid,))
            self.db.execute("INSERT INTO tombstones VALUES (?,?,?)", (row[0], eid, ver))

    def tombstones(self, cid: str, since: int) -> list[str]:
        """The ids deleted from the calendar after version `since`."""
        with self._lock:
            rows = self.db.execute("SELECT id FROM tombstones WHERE cal=? AND version>? ORDER BY version", (cid, since)).fetchall()
        return [r[0] for r in rows]

    # devices: a password per device for CalDAV (shown once; kept as a hash)
    def devices_of(self, uid: str) -> list[dict]:
        with self._lock:
            rows = self.db.execute("SELECT id, name, created, last_used FROM devices WHERE uid=? ORDER BY created", (uid,)).fetchall()
        return [{"id": r[0], "name": r[1], "created": r[2], "last_used": r[3]} for r in rows]

    def add_device(self, uid: str, name: str) -> tuple[dict, str]:
        did = uuid.uuid4().hex[:10]
        password = secrets.token_urlsafe(18)
        now = time.time()
        with self._lock:
            self.db.execute("INSERT INTO devices VALUES (?,?,?,?,?,0)", (did, uid, name, hashlib.sha256(password.encode()).hexdigest(), now))
        return {"id": did, "name": name, "created": now, "last_used": 0}, password

    def delete_device(self, uid: str, did: str) -> bool:
        with self._lock:
            return self.db.execute("DELETE FROM devices WHERE uid=? AND id=?", (uid, did)).rowcount > 0

    def device_login(self, uid: str, password: str) -> bool:
        """Whether the password is one of the person's devices' (constant-time compare per device)."""
        digest = hashlib.sha256(password.encode()).hexdigest()
        with self._lock:
            rows = self.db.execute("SELECT id, secret FROM devices WHERE uid=?", (uid,)).fetchall()
            hit = [r[0] for r in rows if hmac.compare_digest(r[1], digest)]
            if hit:
                self.db.execute("UPDATE devices SET last_used=? WHERE id=?", (time.time(), hit[0]))
        return bool(hit)

    # feeds
    def feeds_of(self, uid: str) -> list[dict]:
        with self._lock:
            rows = self.db.execute("SELECT token, cals, name, created FROM feeds WHERE uid=? ORDER BY created", (uid,)).fetchall()
        return [{"token": r[0], "cals": json.loads(r[1]), "name": r[2], "created": r[3]} for r in rows]

    def add_feed(self, uid: str, cals: list[str], name: str) -> str:
        token = secrets.token_urlsafe(24)
        with self._lock:
            self.db.execute("INSERT INTO feeds VALUES (?,?,?,?,?)", (token, uid, json.dumps(cals), name, time.time()))
        return token

    def feed(self, token: str) -> dict | None:
        with self._lock:
            row = self.db.execute("SELECT token, uid, cals, name FROM feeds WHERE token=?", (token,)).fetchone()
        return {"token": row[0], "uid": row[1], "cals": json.loads(row[2]), "name": row[3]} if row else None

    def delete_feed(self, uid: str, token: str) -> bool:
        with self._lock:
            n = self.db.execute("DELETE FROM feeds WHERE uid=? AND token=?", (uid, token)).rowcount
        return n > 0


# ── expansion ─────────────────────────────────────────────────────────────


def expand(e: Event, lo: datetime, hi: datetime) -> list[dict]:
    """The occurrences of `e` that overlap [lo, hi), as the page draws them."""
    start = parse_when(e.start, e.allday)
    end = parse_when(e.end, e.allday)
    length = end - start
    rule = parse_rule(e.rrule) if e.rrule else None
    out = []
    n = 0
    for s in occurrences(start, rule):
        n += 1
        if s >= hi or n > MAX_OCCURRENCES:
            break
        if s + length <= lo:
            continue
        if fmt(s, e.allday) in e.exdates:
            continue
        out.append({**e.json(), "start": fmt(s, e.allday), "end": fmt(s + length, e.allday),
                    "first": e.start, "recurring": rule is not None})
    return out


def escape(s: str) -> str:
    """A text value of iCalendar (RFC 5545 §3.3.11)."""
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def content_lines(lines: list[str]) -> str:
    """Lines as iCalendar sends them (RFC 5545 §3.1): at most 75 octets each, continued with a space."""
    def fold(line: str) -> str:
        out, b = [], line.encode()
        while len(b) > 75:
            cut = 75
            while cut > 0 and (b[cut] & 0xC0) == 0x80:  # never inside a multibyte character
                cut -= 1
            out.append(b[:cut].decode())
            b = b" " + b[cut:]
        out.append(b.decode())
        return "\r\n".join(out)
    return "\r\n".join(fold(ln) for ln in lines) + "\r\n"


def ringing(store: Store, lo: datetime, hi: datetime) -> list[alarms.Due]:
    """Every alarm of an event or an open to-do that rings in [lo, hi)."""
    out = []
    for to, e in store.alarmed():
        after, before = alarms.reach(e.extra)
        whens = [e.when()] if not e.rrule else [alarms.span(o["start"], o["end"], e.allday) for o in expand(e, lo - after, hi + before)]
        out += [alarms.Due("calendar", f"event:{e.id}", to, at, max(w.end, at + timedelta(hours=1)), w, e.summary)
                for at, w in alarms.coming(e.extra, e.updated, whens, lo, hi)]
    for x in store.tasks_alarmed():
        w = x.when()
        out += [alarms.Due("todo", f"task:{x.id}", x.assignee or f"@{x.group}" if x.group else x.uid, at, at + alarms.STANDS, w, x.text)
                for at, w in alarms.coming(x.extra, x.updated, [w] if w else [], lo, hi)]
    return out


def ics(calendars: list[Calendar], events: list[Event], name: str, domain: str = "calendar", ring: bool = False) -> str:
    """The calendars as an iCalendar feed: the events as kept (RRULE and EXDATE included). A UID a
    CalDAV client gave is kept as it came; the service's own are <id>@<domain>. `ring`: with their alarms, which are their
    people's: a feed goes to whoever has its address."""
    names = {c.id: c.name for c in calendars}
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//m00nny//calendar//KO", "CALSCALE:GREGORIAN",
             f"X-WR-CALNAME:{escape(name)}"]
    for e in events:
        s, en = parse_when(e.start, e.allday), parse_when(e.end, e.allday)
        kind = ";VALUE=DATE" if e.allday else ""
        lines += ["BEGIN:VEVENT", f"UID:{escape(e.ical_uid) if e.ical_uid else f'{e.id}@{domain}'}",
                  f"DTSTAMP:{ics_time(datetime.fromtimestamp(e.updated, timezone.utc), False)}",
                  f"LAST-MODIFIED:{ics_time(datetime.fromtimestamp(e.updated, timezone.utc), False)}",
                  f"CREATED:{ics_time(datetime.fromtimestamp(e.created, timezone.utc), False)}",
                  f"DTSTART{kind}:{ics_time(s, e.allday)}", f"DTEND{kind}:{ics_time(en, e.allday)}",
                  f"SUMMARY:{escape(e.summary)}", f"SEQUENCE:{e.seq}", f"STATUS:{e.status}"]
        if e.description:
            lines.append(f"DESCRIPTION:{escape(e.description)}")
        if e.location:
            lines.append(f"LOCATION:{escape(e.location)}")
        if names.get(e.cal):
            lines.append(f"CATEGORIES:{escape(names[e.cal])}")
        if e.rrule:
            lines.append(f"RRULE:{parse_rule(e.rrule).text()}")  # type: ignore[union-attr]
        for x in e.exdates:
            lines.append(f"EXDATE{kind}:{ics_time(parse_when(x, e.allday), e.allday)}")
        lines += [*(e.extra.splitlines() if ring else ()), "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return content_lines(lines)


# ── the service ───────────────────────────────────────────────────────────


def create_app(settings: Settings | None = None, store: Store | None = None, public_key=None,  # noqa: ANN001
               projects_of: Callable[[str], set[str]] | None = None,
               members_of: Callable[[str], list[str]] | None = None,
               rights_of: Callable[[str, str], set[str]] | None = None, voice: Voice | None = None) -> FastAPI:
    """`rights_of(uid, project)`: what the person may do in the project (portal/permissions.py; the file the
    portal writes, PORTAL_PROJECTS_POLICY, unless given — the tests give it). `voice`: how people are told of their alarms, under
    this role's own key unless given."""
    s = settings or Settings()
    public_key = public_key or tokens.load_public_key(s.sso_public_key_file)
    store = store or Store(s.calendar_db)
    projects_of = projects_of or (lambda uid: membership.project_groups_of(uid, s.project_gid_min, s.project_gid_max))
    members_of = members_of or membership.members_of
    policy = permissions.Policy(s.projects_policy)
    rights_of = rights_of or (lambda uid, group: policy.rights(group, uid, group in projects_of(uid)))

    def people() -> set[str]:
        return {uid for o in store.owners() for uid in (members_of(o[1:]) if o.startswith("@") else (o,))}

    @asynccontextmanager
    async def life(app: FastAPI):  # noqa: ANN202
        clock = alarms.Clock(lay=lambda lo, hi: ringing(store, lo, hi), mark=store.mark, members=members_of)
        with heard("calendar", s, voice, [(a, alarms.KIND) for a in ("calendar", "todo")], stands=clock.stands, people=people, every=alarms.LOOK):
            yield

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=life)
    app.add_middleware(SecurityHeadersMiddleware)
    from . import i18n

    app.add_middleware(i18n.Language)

    def err(status: int, message: str) -> JSONResponse:
        return JSONResponse({"error": message}, status_code=status)

    @app.exception_handler(CalendarError)
    async def calendar_error(request: Request, e: CalendarError):  # noqa: ANN202
        return err(e.status, str(e))

    def who(request: Request) -> str:
        token = request.headers.get("x-auth-token", "")
        try:
            return tokens.verify(public_key, token, s.sso_issuer, AUDIENCE) if token else ""
        except tokens.TokenError:
            return ""

    def gate(request: Request) -> str:
        uid = who(request)
        if not uid:
            raise CalendarError(401, t("먼저 로그인하세요."))
        return uid

    def visible(uid: str) -> list[Calendar]:
        """The calendars this person may see: theirs, and each of their projects' (made on first sight)."""
        store.main_calendar(uid, "user", t(MAIN_NAME))
        out = store.calendars_of(uid, "user")
        for g in sorted(projects_of(uid)):
            store.main_calendar(g, "group")
            out += store.calendars_of(g, "group")
        return out

    def mine(uid: str, cid: str) -> Calendar:
        c = store.calendar(cid)
        if not c or c.id not in {x.id for x in visible(uid)}:
            raise CalendarError(404, t("그런 캘린더가 없습니다."))
        return c

    async def body_of(request: Request) -> dict:
        if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
            raise CalendarError(415, "send application/json")
        try:
            data = json.loads(await request.body())
        except ValueError as e:
            raise CalendarError(400, "the body is not JSON") from e
        if not isinstance(data, dict):
            raise CalendarError(400, "the body is not a JSON object")
        return data

    def text_field(data: dict, name: str, limit: int, required: bool = False, default: str = "") -> str:
        v = data.get(name, default)
        if v is None:
            v = ""
        if not isinstance(v, str):
            raise CalendarError(400, t("{name} 은(는) 글입니다.", name=name))
        v = v.strip()
        if required and not v:
            raise CalendarError(400, t("{name} 을(를) 적으세요.", name=name))
        if len(v) > limit:
            raise CalendarError(400, t("{name} 은(는) {n}자까지입니다.", name=name, n=limit))
        return v

    def event_values(uid: str, data: dict, current: Event | None = None) -> dict:
        """A new or changed event's fields, checked; the calendar must be one the person may see. A new one that names none
        goes on their own."""
        base = current.json() if current else {"cal": store.main_calendar(uid, "user", t(MAIN_NAME)).id}
        merged = {**base, **data}
        cal = mine(uid, str(merged.get("cal", "")))
        allday = bool(merged.get("allday", False))
        start_s = text_field(merged, "start", 32, required=True)
        end_s = text_field(merged, "end", 32)
        start = parse_when(start_s, allday)
        end = parse_when(end_s, allday) if end_s else start + (timedelta(days=1) if allday else timedelta(hours=1))
        if allday and end <= start:
            end = start + timedelta(days=1)
        if end <= start:
            raise CalendarError(400, t("끝은 시작 뒤여야 합니다."))
        rrule = text_field(merged, "rrule", 200)
        rule = parse_rule(rrule)
        exdates = merged.get("exdates") or []
        if not isinstance(exdates, list) or any(not isinstance(x, str) for x in exdates):
            raise CalendarError(400, t("exdates 는 날짜 목록입니다."))
        for x in exdates:
            parse_when(x, allday)
        assignee = ""  # the 담당: one member of the calendar's project, or none — a person's own calendar has none
        if cal.kind == "group":
            assignee = text_field(merged, "assignee", 64)
            if assignee and assignee not in members_of(cal.owner):
                if "assignee" in data:
                    raise CalendarError(400, t("담당은 그 프로젝트의 구성원이어야 합니다."))
                assignee = ""  # moved here from another project's calendar: the 담당 does not come along
        now = alarms.span(fmt(start, allday), fmt(end, allday), allday)
        if "alarms" in data:
            extra = alarms.put(current.extra if current else "", alarms.checked(data["alarms"], allday))
        elif current:
            extra = alarms.turned(current.extra if current.rrule else alarms.retimed(current.extra, current.start, fmt(start, allday)), current.when(), now, bool(rule))
        else:
            extra = ""
        return {"cal": cal.id, "assignee": assignee, "summary": text_field(merged, "summary", 200, required=True),
                "description": text_field(merged, "description", 4000), "location": text_field(merged, "location", 200),
                "start": fmt(start, allday), "end": fmt(end, allday), "allday": allday,
                "rrule": rule.text() if rule else "", "exdates": sorted(set(exdates)), "extra": extra}

    def read(v: dict) -> dict:
        """Checked fields as an event says them."""
        out = {k: x for k, x in v.items() if k != "extra"}
        return out | {"alarms": alarms.minutes(v["extra"], alarms.span(v["start"], v["end"], v["allday"]), bool(v["rrule"]))[0]}

    def refuse(why: str) -> None:
        if why:
            raise CalendarError(403, why)

    def event_refusal(uid: str, cal: Calendar, before: str, assignee: str) -> str:
        """Why `uid` may not give this event of a project's calendar the 담당 `assignee` ("" when they may). Making,
        changing and deleting a project's events are every member's, as the calendar's own functions; setting or
        changing the 담당 — a feature of the project unit — needs event.assign (portal/permissions.py)."""
        if cal.kind != "group" or assignee == before or "event.assign" in rights_of(uid, cal.owner):
            return ""
        return t("이 프로젝트에서 담당을 정할 권한이 없습니다.")

    def span(request: Request) -> tuple[datetime, datetime]:
        lo = request.query_params.get("from", "")
        hi = request.query_params.get("to", "")
        if not lo or not hi:
            raise CalendarError(400, t("from 과 to 를 주세요."))
        a, b = parse_bound(lo), parse_bound(hi)
        if b <= a or b - a > timedelta(days=MAX_SPAN_DAYS):
            raise CalendarError(400, t("구간은 {n}일까지입니다.", n=MAX_SPAN_DAYS))
        return a, b

    # ── calendars
    @app.get(f"{PREFIX}/calendars")
    async def list_calendars(request: Request):
        uid = gate(request)
        groups = sorted(projects_of(uid))
        return {"calendars": [c.json() for c in visible(uid)], "projects": groups,
                "rights": {g: [k for k in permissions.KEYS if k in rights_of(uid, g)] for g in groups}}

    @app.post(f"{PREFIX}/calendars")
    async def add_calendar(request: Request):
        uid = gate(request)
        data = await body_of(request)
        name = text_field(data, "name", 60, required=True)
        color = text_field(data, "color", 7)
        if color and not COLOR.match(color):
            raise CalendarError(400, t("색은 #rrggbb 꼴입니다."))
        group = text_field(data, "group", 32)
        if group:
            if group not in projects_of(uid):
                raise CalendarError(404, t("그런 프로젝트가 없습니다."))
            c = store.add_calendar(group, "group", name, color)
        else:
            c = store.add_calendar(uid, "user", name, color)
        return JSONResponse(c.json(), status_code=201)

    @app.patch(f"{PREFIX}/calendars/{{cid}}")
    async def update_calendar(request: Request, cid: str):
        uid = gate(request)
        mine(uid, cid)
        data = await body_of(request)
        name = text_field(data, "name", 60, required=True) if "name" in data else None
        color = text_field(data, "color", 7) if "color" in data else None
        if color and not COLOR.match(color):
            raise CalendarError(400, t("색은 #rrggbb 꼴입니다."))
        return store.update_calendar(cid, name, color).json()

    @app.delete(f"{PREFIX}/calendars/{{cid}}")
    async def delete_calendar(request: Request, cid: str):
        uid = gate(request)
        c = mine(uid, cid)
        if c.main:
            raise CalendarError(409, t("기본 캘린더는 지울 수 없습니다."))
        store.delete_calendar(cid)
        return Response(status_code=204)

    # ── events
    kept = things.Things(AUDIENCE, public_key, s.sso_issuer, AUDIENCE, CalendarError)

    def about_events(uid: str) -> dict:
        """What an event is, to a model (portal/things.py)."""
        cals = {c.id: c.name + (f" (project {c.owner}: its members see it)" if c.kind == "group" else "") for c in visible(uid)}
        member_of: dict[str, list[str]] = {}
        for g in sorted(projects_of(uid)):
            for m in members_of(g):
                member_of.setdefault(m, []).append(g)
        return {"about": "An event on a calendar of the person's or of a project of theirs. A time is a UTC instant, 2026-11-02T09:00:00Z: "
                         "turn it from the person's own zone, and ask which that is if you do not know. An all-day one has days, 2026-11-02, "
                         "and its end is the day after its last. A repeating one is one thing: to change or remove it is all its times; one "
                         "time is taken out by adding its start to exdates.",
                "list": "events",
                "asks": {"from": {"about": "a day or an instant", "required": True}, "to": {"about": f"the same, itself not in; at most {MAX_SPAN_DAYS} days on", "required": True},
                         "cal": {"about": "these calendars only, by id, with commas", "choices": cals}},
                "fields": {"summary": {"about": "its title", "required": True}, "start": {"about": "when", "required": True},
                           "end": {"about": "an hour after the start, or the one day, when not said"}, "allday": {"about": "true or false"},
                           "cal": {"about": "on which calendar; the person's own when not said", "choices": cals},
                           "location": {"about": "where"}, "description": {"about": "a note, to 4000 characters"},
                           "rrule": {"about": "FREQ=DAILY|WEEKLY|MONTHLY|YEARLY with INTERVAL, COUNT or UNTIL, and for a weekly one BYDAY=MO,WE; empty: once"},
                           "alarms": {"about": "when its people are told of it: a list of up to 5 numbers, the minutes before its start, [10]; [] never. Of an all-day one "
                                               "they count from its midnight: -540 is nine that morning, 900 nine the day before. Give none they did not ask for"},
                           "exdates": {"about": "the starts of a repeating one's times that do not take place, the whole list"},
                           "assignee": {"about": "on a project's calendar, the one member it is given to; empty: nobody",
                                        "choices": {m: ", ".join(gs) for m, gs in sorted(member_of.items())}}},
                "shows": {"first": "the start of a repeating one, where `start` is this time's", "tasks": "the to-dos it is time for"}}

    def event_words(x: dict) -> dict[str, str]:
        """What a person reads for a calendar's id, and for the end of an all-day event: the last day of it."""
        c = store.calendar(x["cal"])
        last = {"end": fmt(parse_when(x["end"], True) - timedelta(days=1), True)} if x["allday"] else {}
        return {"cal": c.name if c else x["cal"], **last, **({"alarms": alarms.words(x["alarms"], x["allday"])} if x["alarms"] else {})}

    @app.options(f"{PREFIX}/events")
    async def what_an_event_is(request: Request):
        return about_events(kept.gate(request).uid)

    @app.get(f"{PREFIX}/events")
    async def list_events(request: Request):
        uid = kept.gate(request).uid
        lo, hi = span(request)
        cals = visible(uid)
        want = [x for x in request.query_params.get("cal", "").split(",") if x]
        ids = [c.id for c in cals if not want or c.id in want]
        out = []
        for e in store.events_of(ids):
            out += expand(e, lo, hi)
        out.sort(key=lambda o: (o["start"], o["summary"]))
        mine_of = projects_of(uid)
        for_tasks = store.tasks_at({o["id"] for o in out})  # an event that is time taken for a to-do says so, and whether it is done
        for o in out:
            o["tasks"] = [{"id": x.id, "text": x.text, "done": x.done} for x in for_tasks.get(o["id"], [])
                          if (x.group in mine_of if x.group else x.uid == uid)]
        return {"events": out}

    @app.post(f"{PREFIX}/events")
    async def add_event(request: Request):
        me = kept.gate(request)
        uid, data = me.uid, await body_of(request)
        kept.known(me, data, about_events, new=True)
        v = event_values(uid, data)
        on = store.calendar(v["cal"])
        refuse(event_refusal(uid, on, "", v["assignee"]))
        if (held := kept.settle(request, me, after=read(v), shared=on.kind == "group", words=event_words)) is not None:
            return held
        e = store.add_event(uid, **v)
        return things.tagged(e.json(), str(e.seq), 201)

    def owned_event(uid: str, eid: str) -> Event:
        e = store.event(eid)
        if not e or e.cal not in {c.id for c in visible(uid)}:
            raise CalendarError(404, t("그런 일정이 없습니다."))
        return e

    @app.get(f"{PREFIX}/events/{{eid}}")
    async def get_event(request: Request, eid: str):
        e = owned_event(kept.gate(request).uid, eid)
        return things.tagged(e.json(), str(e.seq))

    @app.patch(f"{PREFIX}/events/{{eid}}")
    async def update_event(request: Request, eid: str):
        me = kept.gate(request)
        uid, data = me.uid, await body_of(request)
        e = owned_event(uid, eid)
        kept.known(me, data, about_events, new=False)
        v = event_values(uid, data, e)
        src, dst = store.calendar(e.cal), store.calendar(v["cal"])
        before = e.assignee if (src.kind, src.owner) == (dst.kind, dst.owner) else ""  # moved to another owner: its 담당 there is set anew
        refuse(event_refusal(uid, dst, before, v["assignee"]))
        if (held := kept.settle(request, me, before=e.json(), after=read(v), rev=str(e.seq), shared="group" in (src.kind, dst.kind), words=event_words)) is not None:
            return held
        e = store.update_event(eid, uid, **v)
        return things.tagged(e.json(), str(e.seq))

    @app.delete(f"{PREFIX}/events/{{eid}}")
    async def delete_event(request: Request, eid: str):
        me = kept.gate(request)
        e = owned_event(me.uid, eid)
        if (held := kept.settle(request, me, before=e.json(), rev=str(e.seq), shared=store.calendar(e.cal).kind == "group", words=event_words)) is not None:
            return held
        store.delete_event(eid)
        return Response(status_code=204)

    # ── free/busy of a project's members
    @app.get(f"{PREFIX}/freebusy")
    async def freebusy(request: Request):
        uid = gate(request)
        group = request.query_params.get("group", "")
        if group not in projects_of(uid):
            raise CalendarError(404, t("그런 프로젝트가 없습니다."))
        lo, hi = span(request)
        busy: dict[str, list[list[str]]] = {}
        for member in sorted(members_of(group)):
            cals = [c.id for c in store.calendars_of(member, "user")]
            spans = []
            for e in store.events_of(cals):
                spans += [[o["start"], o["end"]] for o in expand(e, lo, hi)]
            busy[member] = sorted(spans)
        return {"group": group, "busy": busy}

    # ── feeds
    def feed_url(request: Request, token: str) -> str:
        return f"{request.url.scheme}://{request.headers.get('host', request.url.netloc)}{FEED}/{token}.ics"

    @app.get(f"{PREFIX}/feeds")
    async def list_feeds(request: Request):
        uid = gate(request)
        return {"feeds": [{**f, "url": feed_url(request, f["token"])} for f in store.feeds_of(uid)]}

    @app.post(f"{PREFIX}/feeds")
    async def add_feed(request: Request):
        uid = gate(request)
        data = await body_of(request)
        name = text_field(data, "name", 60)
        cals = data.get("cals") or []
        if not isinstance(cals, list) or any(not isinstance(x, str) for x in cals):
            raise CalendarError(400, t("cals 는 캘린더 id 목록입니다."))
        for cid in cals:
            mine(uid, cid)
        if len(store.feeds_of(uid)) >= 20:
            raise CalendarError(409, t("구독 주소는 20개까지입니다. 몇 개를 먼저 거두세요."))
        token = store.add_feed(uid, cals, name)
        return JSONResponse({"token": token, "cals": cals, "name": name, "url": feed_url(request, token)}, status_code=201)

    @app.delete(f"{PREFIX}/feeds/{{token}}")
    async def delete_feed(request: Request, token: str):
        uid = gate(request)
        if not store.delete_feed(uid, token):
            raise CalendarError(404, t("그런 구독 주소가 없습니다."))
        return Response(status_code=204)

    @app.get(f"{FEED}/{{token}}.ics")
    async def feed(request: Request, token: str):
        """The feed: public by route, the token being the key; what it shows is what its owner may see
        now (a lost membership stops a project's events)."""
        f = store.feed(token)
        if not f:
            return Response("not found", status_code=404, media_type="text/plain")
        cals = visible(f["uid"])
        if f["cals"]:
            cals = [c for c in cals if c.id in f["cals"]]
        text = ics(cals, store.events_of([c.id for c in cals]), f["name"] or (cals[0].name if len(cals) == 1 else "calendar"),
                   request.headers.get("host", "calendar").split(":")[0])
        return Response(text, media_type="text/calendar; charset=utf-8",
                        headers={"Cache-Control": "private, max-age=300", "Content-Disposition": "inline; filename=calendar.ics"})

    # ── devices: a password per device for CalDAV (docs/calendar.md)
    @app.get(f"{PREFIX}/devices")
    async def list_devices(request: Request):
        uid = gate(request)
        return {"devices": store.devices_of(uid), "url": f"{request.url.scheme}://{request.headers.get('host', request.url.netloc)}{caldav.PREFIX}/",
                "username": uid}

    @app.post(f"{PREFIX}/devices")
    async def add_device(request: Request):
        uid = gate(request)
        data = await body_of(request)
        name = text_field(data, "name", 60, required=True)
        if len(store.devices_of(uid)) >= MAX_DEVICES:
            raise CalendarError(409, t("기기 비밀번호는 {n}개까지입니다. 안 쓰는 것을 먼저 거두세요.", n=MAX_DEVICES))
        d, password = store.add_device(uid, name)
        return JSONResponse({**d, "password": password, "username": uid,
                             "url": f"{request.url.scheme}://{request.headers.get('host', request.url.netloc)}{caldav.PREFIX}/"}, status_code=201)

    @app.delete(f"{PREFIX}/devices/{{did}}")
    async def delete_device(request: Request, did: str):
        uid = gate(request)
        if not store.delete_device(uid, did):
            raise CalendarError(404, t("그런 기기가 없습니다."))
        return Response(status_code=204)

    todo.mount(app, store, PREFIX, kept=things.Things(todo.HOME, public_key, s.sso_issuer, AUDIENCE, CalendarError), gate=gate, body_of=body_of, text_field=text_field, visible=visible, owned_event=owned_event,
               projects_of=projects_of, members_of=members_of, rights_of=rights_of)
    caldav.mount(app, store, visible, projects_of)

    @app.get("/calendar/healthz")
    async def healthz():
        return Response("ok", media_type="text/plain")

    return app
