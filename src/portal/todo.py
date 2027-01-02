"""To-dos, and the links between the things a person keeps (docs/todo.md) — part of the calendar service
(portal/calendar.py), whose database they share and beside whose events they stand.

    GET    /calendar/api/v1/tasks[?list=]            mine (default) · assigned · all (both) · every (mine and all of my projects') · @<project>
    POST   /calendar/api/v1/tasks                    {text, group?, parent?, …the fields below}
                                                     to-dos are within a model's reach too (portal/things.py): OPTIONS, ?try=1, revs
    GET/PATCH/DELETE /calendar/api/v1/tasks/<id>     text, done, state, began, day, due, due_at, note, est, star, rrule, parent, rank, assignee
    POST   /calendar/api/v1/tasks/<id>/block         {start, end?, cal?, day?}: time taken for it: an event of mine linked to it
    POST   /calendar/api/v1/tasks/clear-done[?group=]
    GET    /calendar/api/v1/tasklists · GET /calendar/api/v1/members?group=
    GET    /calendar/api/v1/links?of=<address>       what is linked to a thing, as far as this person may see it
    POST   /calendar/api/v1/links {a, b, group?} · DELETE /calendar/api/v1/links?a=&b=
    POST   /calendar/api/v1/links/moved {from, to}   a note (or a folder of notes, ending in /) that has another address now

A to-do says when twice: `due`, the day it must be done by (with `due_at`, an instant, when an hour matters), and
`day`, the day the person means to do it. It stands on one list, a person's own or a project's. One may lie under
another (`parent`), one level deep. A repeating one (`rrule`, the service's RRULE subset) that is checked off leaves a
done copy and stands again at its next day.

What came of a plan is kept beside it: `began`, the instant it was begun (when it was first put to doing, unless the
person says another), `done_at`, and the days it had before (`moved`). A day changed within SETTLING of being put down,
a move or a doing taken back so soon, is still being written: nothing is kept of it.

A link has no direction and says only that two things belong together. Each end is an address: `task:<id>`,
`event:<id>`, `note:<vault>/<path>`. One end at least is a to-do or an event: notes link to notes by their own
wikilinks. A link shows to whoever may see both ends; a note is the vault service's, so a link to one shows to who made
it, and to a project's members when it was made for that project (`group`). When a to-do or an event is deleted, by
whichever way, its links go with it (triggers).
"""

from __future__ import annotations

import re
import time
import uuid
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta, timezone

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from . import alarms, stores, things
from .caltime import DATE, CalendarError, fmt, occurrences, parse_rule, parse_when
from .i18n import t

HOME = "todo"  # the app whose kind a to-do is (apps/todo/app.toml): what a model may do to one is what its person lets it do there
MAX_TASKS = 1000  # open or done, on one list (a person's, a project's)
SEVERAL = 200     # changed by one request
MAX_NOTE = 4000
MAX_EST = 60 * 24 * 7  # minutes
MAX_LINKS = 100  # of one thing
BLOCK = 60  # minutes a block takes when neither it nor the to-do says
SETTLING = 3600  # seconds a day put down is still being written: changed within them, it was never the plan
MAX_MOVED = 20  # the days kept of one to-do's `day`, and of its `due`: the first and the latest
STATES = ("", "doing")  # of one not done: to do, being done

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id      TEXT PRIMARY KEY,
    uid     TEXT NOT NULL,              -- whose list (grp ''), or who wrote it on the project's
    text    TEXT NOT NULL,
    done    INTEGER NOT NULL DEFAULT 0,
    due     TEXT NOT NULL DEFAULT '',   -- 2026-11-02, or '' when it has no day
    rank    REAL NOT NULL,              -- the order the person keeps: lower first; a new one goes last
    created REAL NOT NULL,
    updated REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS tasks_uid ON tasks(uid, done, rank);
"""
SHARED = stores.Columns("tasks", (("grp", "TEXT NOT NULL DEFAULT ''"),          # the project whose list it is on; '': the person's own (uid)
                                  ("assignee", "TEXT NOT NULL DEFAULT ''"),     # the 담당 of a project's to-do: one member, or none
                                  ("updated_by", "TEXT NOT NULL DEFAULT ''")))  # who changed it last
APP = (stores.Columns("tasks", (("state", "TEXT NOT NULL DEFAULT ''"),          # STATES
                                ("day", "TEXT NOT NULL DEFAULT ''"),            # the day it is meant for
                                ("due_at", "TEXT NOT NULL DEFAULT ''"),         # the instant on the due day, when an hour matters
                                ("note", "TEXT NOT NULL DEFAULT ''"),
                                ("est", "INTEGER NOT NULL DEFAULT 0"),          # minutes it is thought to take; 0: not said
                                ("star", "INTEGER NOT NULL DEFAULT 0"),
                                ("rrule", "TEXT NOT NULL DEFAULT ''"),
                                ("parent", "TEXT NOT NULL DEFAULT ''"),
                                ("done_at", "REAL NOT NULL DEFAULT 0"),
                                ("seq", "INTEGER NOT NULL DEFAULT 0"),          # grows with each change of it: its ETag
                                ("ver", "INTEGER NOT NULL DEFAULT 0"),          # its list's version at the last change
                                ("ical_uid", "TEXT NOT NULL DEFAULT ''"),       # the UID a CalDAV client gave
                                ("extra", "TEXT NOT NULL DEFAULT ''"))),        # what a client wrote that is not held here, as it came (alarms)
       stores.Objects("""
CREATE TABLE IF NOT EXISTS lists (
    key     TEXT PRIMARY KEY,           -- list_key(): tasks/<uid> or tasks/@<project>
    version INTEGER NOT NULL            -- grows with every change under it: the ctag / sync-token of the list over CalDAV
);
CREATE TABLE IF NOT EXISTS links (
    a       TEXT NOT NULL,              -- two addresses, the smaller first
    b       TEXT NOT NULL,
    by      TEXT NOT NULL,
    grp     TEXT NOT NULL DEFAULT '',   -- the project a link to a note was made for: its members see it
    created REAL NOT NULL,
    PRIMARY KEY (a, b)
);
CREATE INDEX IF NOT EXISTS links_b ON links(b);
CREATE TRIGGER IF NOT EXISTS task_gone AFTER DELETE ON tasks BEGIN
    DELETE FROM links WHERE a = 'task:' || OLD.id OR b = 'task:' || OLD.id; END;
CREATE TRIGGER IF NOT EXISTS event_gone AFTER DELETE ON events BEGIN
    DELETE FROM links WHERE a = 'event:' || OLD.id OR b = 'event:' || OLD.id; END;
"""))
PLANS = (stores.Columns("tasks", (("began", "TEXT NOT NULL DEFAULT ''"),        # the instant it was begun; '': not known
                                  ("day_set", "REAL NOT NULL DEFAULT 0"),       # when the `day` it has was put down
                                  ("due_set", "REAL NOT NULL DEFAULT 0"))),     # and the `due`
         stores.Objects("""
CREATE TABLE IF NOT EXISTS moved (
    task    TEXT NOT NULL,
    field   TEXT NOT NULL,              -- day or due
    was     TEXT NOT NULL,              -- the day it said before
    at      REAL NOT NULL,              -- when it was changed, and who changed it
    by      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS moved_task ON moved(task, field, at);
CREATE TRIGGER IF NOT EXISTS moved_gone AFTER DELETE ON tasks BEGIN
    DELETE FROM moved WHERE task = OLD.id; END;
"""))

ADDRESS = re.compile(r"^(?:(task|event):([A-Za-z0-9][A-Za-z0-9._@-]{0,127})|(note):([a-z0-9-]{1,40})/([^\x00-\x1f]{1,400}))$")


@dataclass
class Task:
    id: str
    uid: str
    text: str
    done: bool
    due: str
    rank: float
    created: float
    updated: float
    group: str = ""  # the project whose list it is on; "": the person's own
    assignee: str = ""  # the 담당 of a project's to-do: a member, or none
    updated_by: str = ""
    state: str = ""
    day: str = ""
    due_at: str = ""
    note: str = ""
    est: int = 0
    star: bool = False
    rrule: str = ""
    parent: str = ""
    done_at: float = 0
    seq: int = 0
    ver: int = 0
    ical_uid: str = ""
    extra: str = ""
    began: str = ""
    day_set: float = 0
    due_set: float = 0

    def when(self) -> alarms.When | None:
        """When it is, to its alarms: where it is due; with no such day, the day it is meant for. What a phone counts from its start
        counts from the day vtodo.write gives it."""
        if not (self.due or self.day):
            return None
        end = parse_when(self.due_at, False) if self.due_at else alarms.midnight(self.due or self.day)
        early = self.day and self.due and self.day < self.due and not self.due_at and not self.rrule
        return alarms.When(alarms.midnight(self.day) if early else end, end, end, not self.due_at)

    def json(self) -> dict:
        out = asdict(self)
        for inner in ("ver", "ical_uid", "extra", "uid", "day_set", "due_set"):
            del out[inner]
        before, others = alarms.minutes(self.extra, self.when(), bool(self.rrule)) if self.extra else ([], 0)
        return {**out, "by": self.uid, "alarms": before, "alarms_else": others}


COLUMNS = ("id, uid, text, done, due, rank, created, updated, grp, assignee, updated_by, state, day, due_at, note, est, star,"
           " rrule, parent, done_at, seq, ver, ical_uid, extra, began, day_set, due_set")
FIELDS = ("text", "done", "due", "rank", "assignee", "state", "day", "due_at", "note", "est", "star", "rrule", "parent",
          "done_at", "ical_uid", "extra", "began")  # what a change may set, under these names


def list_key(uid: str, group: str = "") -> str:
    return f"tasks/@{group}" if group else f"tasks/{uid}"


def address(text: str) -> tuple[str, str, str]:
    """An address → (kind, id, "") of a to-do or an event, (note, vault, path) of a note."""
    m = ADDRESS.match(text or "")
    if not m:
        raise CalendarError(400, t("읽을 수 없는 주소입니다: {address}", address=str(text)[:80]))
    return (m[1], m[2], "") if m[1] else (m[3], m[4], m[5])


def ends(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a < b else (b, a)


def instant(at: float) -> str:
    return fmt(datetime.fromtimestamp(at, timezone.utc), False)


def shifted(day: str, days: int) -> str:
    return (date.fromisoformat(day) + timedelta(days=days)).isoformat() if day else ""


def next_of(x: Task, today: str) -> tuple[int, str] | None:
    """A repeating to-do's next day after it is checked off on `today`: how many days it moves, and its rule from there on.
    The next is the first after its day that is not past already, so a daily one left for a week stands once, tomorrow.
    None: it does not repeat, or that was the last."""
    base = x.due or x.day
    rule = parse_rule(x.rrule) if x.rrule and base else None
    if rule is None:
        return None
    after = max(base, today)
    for n, dt in enumerate(occurrences(parse_when(base, True), rule)):
        d = fmt(dt, True)
        if d > after:
            left = rule if rule.count is None else type(rule)(rule.freq, rule.interval, rule.count - n, None, rule.byday)
            return (date.fromisoformat(d) - date.fromisoformat(base)).days, left.text()
    return None


class TaskStore:
    """The to-dos and the links in the calendar's database (portal/calendar.py Store: `db`, `_lock`)."""

    TASK_ORDER = " ORDER BY done, CASE WHEN done THEN -updated ELSE rank END"  # open ones first in the list's order, then the done, latest first

    # ── reading
    def _task(self, row: tuple) -> Task:
        x = Task(*row)
        x.done, x.star = bool(x.done), bool(x.star)
        return x

    def _tasks(self, where: str, *args: object) -> list[Task]:
        with self._lock:
            rows = self.db.execute(f"SELECT {COLUMNS} FROM tasks WHERE {where}{self.TASK_ORDER}", args).fetchall()
        return [self._task(r) for r in rows]

    def tasks_of(self, uid: str) -> list[Task]:
        """The person's own list."""
        return self._tasks("uid=? AND grp=''", uid)

    def tasks_in(self, group: str) -> list[Task]:
        """A project's list."""
        return self._tasks("grp=?", group)

    def tasks_on(self, uid: str, group: str) -> list[Task]:
        return self.tasks_in(group) if group else self.tasks_of(uid)

    def tasks_for(self, uid: str, groups: list[str]) -> list[Task]:
        """What is assigned to the person on the lists of these projects."""
        return self._tasks(f"assignee=? AND grp IN ({','.join('?' * len(groups))})", uid, *groups) if groups else []

    def tasks_alarmed(self) -> list[Task]:
        """The open ones with alarms."""
        return self._tasks("done=0 AND extra LIKE '%BEGIN:VALARM%'")

    def children(self, tid: str) -> list[Task]:
        return self._tasks("parent=?", tid)

    def task(self, tid: str) -> Task | None:
        with self._lock:
            row = self.db.execute(f"SELECT {COLUMNS} FROM tasks WHERE id=?", (tid,)).fetchone()
        return self._task(row) if row else None

    def list_version(self, uid: str, group: str = "") -> int:
        with self._lock:
            row = self.db.execute("SELECT version FROM lists WHERE key=?", (list_key(uid, group),)).fetchone()
        return row[0] if row else 0

    # ── writing: every change of a to-do grows its list's version and its own
    def _bump_list(self, key: str) -> int:
        self.db.execute("INSERT INTO lists VALUES (?, 1) ON CONFLICT(key) DO UPDATE SET version = version + 1", (key,))
        return self.db.execute("SELECT version FROM lists WHERE key=?", (key,)).fetchone()[0]

    def add_task(self, uid: str, text: str, due: str = "", group: str = "", assignee: str = "", tid: str = "", **v) -> Task:  # noqa: ANN003
        tid = tid or uuid.uuid4().hex[:12]
        now = time.time()
        with self._lock:
            last = (self.db.execute("SELECT MAX(rank) FROM tasks WHERE grp=?", (group,)) if group else
                    self.db.execute("SELECT MAX(rank) FROM tasks WHERE uid=? AND grp=''", (uid,))).fetchone()[0]
            ver = self._bump_list(list_key(uid, group))
            row = {"id": tid, "uid": uid, "text": text, "due": due, "rank": (last or 0.0) + 1.0, "created": now, "updated": now,
                   "grp": group, "assignee": assignee, "updated_by": uid, "ver": ver, "day_set": now, "due_set": now,
                   **({"began": instant(now)} if v.get("state") == "doing" else {}), **{k: v[k] for k in FIELDS if k in v}}
            self.db.execute(f"INSERT INTO tasks ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
        return self.task(tid)  # type: ignore[return-value]

    def update_task(self, tid: str, by: str, anew: bool = False, **v) -> Task:  # noqa: ANN003
        """`anew`: the days given are another time's, not this one's moved."""
        x = self.task(tid)
        assert x and not set(v) - set(FIELDS), (tid, set(v) - set(FIELDS))
        now = time.time()
        moved = [f for f in ("day", "due") if v.get(f, getattr(x, f)) != getattr(x, f)]
        if "began" not in v and not v.get("done") and v.get("state", x.state) != x.state:
            if v["state"] == "doing" and not x.began:
                v["began"] = instant(now)
            elif not v["state"] and x.began > instant(now - SETTLING):
                v["began"] = ""
        v |= {f"{f}_set": now for f in moved}
        with self._lock:
            for f in moved if not anew else ():
                if now - (getattr(x, f"{f}_set") or x.created) <= SETTLING:
                    if self._put_back(tid, f, v[f], now):
                        v[f"{f}_set"] = 0  # it stands as it did
                elif getattr(x, f):
                    self._keep_day(tid, f, getattr(x, f), now, by)
            sets = "".join(f"{k}=?, " for k in v)
            ver = self._bump_list(list_key(x.uid, x.group))
            self.db.execute(f"UPDATE tasks SET {sets}updated=?, updated_by=?, seq=seq+1, ver=? WHERE id=?",
                            (*v.values(), now, by, ver, tid))
        return self.task(tid)  # type: ignore[return-value]

    def _keep_day(self, tid: str, field: str, was: str, now: float, by: str) -> None:
        self.db.execute("INSERT INTO moved VALUES (?,?,?,?,?)", (tid, field, was, now, by))
        kept = [r[0] for r in self.db.execute("SELECT rowid FROM moved WHERE task=? AND field=? ORDER BY at", (tid, field))]
        self.db.executemany("DELETE FROM moved WHERE rowid=?", [(r,) for r in kept[1:1 + max(0, len(kept) - MAX_MOVED)]])

    def _put_back(self, tid: str, field: str, to: str, now: float) -> bool:
        """A day given back what it said before, soon after it was moved (the undo of a page): it was not moved."""
        last = self.db.execute("SELECT rowid, was, at FROM moved WHERE task=? AND field=? ORDER BY at DESC LIMIT 1", (tid, field)).fetchone()
        if not last or last[1] != to or now - last[2] > SETTLING:
            return False
        self.db.execute("DELETE FROM moved WHERE rowid=?", (last[0],))
        return True

    def moved_of(self, tids: Iterable[str]) -> dict[str, list[dict]]:
        """The days these had before, the first first: {field, was, at, by}."""
        tids, out = set(tids), {}
        with self._lock:
            rows = self.db.execute("SELECT task, field, was, at, by FROM moved ORDER BY at").fetchall()
        for tid, *row in rows:
            if tid in tids:
                out.setdefault(tid, []).append(dict(zip(("field", "was", "at", "by"), row)))
        return out

    def finish_task(self, tid: str, by: str, today: str) -> Task:
        """Check a to-do off, and what lies under it. One that repeats leaves a done copy of itself, with the time already
        taken for it, and stands again at its next day, what lies under it to do again."""
        x = self.task(tid)
        assert x
        now = time.time()
        step = next_of(x, today)
        if step is None:
            for y in self.children(tid):
                if not y.done:
                    self.update_task(y.id, by, done=1, state="", done_at=now)
            return self.update_task(tid, by, done=1, state="", done_at=now)
        days, rule = step
        copy = self.add_task(x.uid, x.text, x.due, x.group, x.assignee, done=1, done_at=now, rank=x.rank, day=x.day, due_at=x.due_at,
                             note=x.note, est=x.est, star=int(x.star), parent=x.parent, began=x.began)
        with self._lock:  # what came of this time's plan goes with this time; what was taken for it up to now was for it too, what is ahead for the next
            self.db.execute("UPDATE moved SET task=? WHERE task=?", (copy.id, tid))
            for (a,) in self.db.execute("SELECT l.a FROM links l JOIN events e ON l.a = 'event:' || e.id WHERE l.b=? AND e.start<=?",
                                        (f"task:{tid}", fmt(datetime.now(timezone.utc), False))).fetchall():
                self.db.execute("UPDATE links SET b=? WHERE a=? AND b=?", (f"task:{copy.id}", a, f"task:{tid}"))
        for y in self.children(tid):
            if y.done:
                self.update_task(y.id, by, done=0, done_at=0)
        at = fmt(parse_when(x.due_at, False) + timedelta(days=days), False) if x.due_at else ""
        return self.update_task(tid, by, anew=True, state="", began="", day=shifted(x.day, days), due=shifted(x.due, days), due_at=at, rrule=rule,
                                extra=alarms.retimed(x.extra, x.due_at, at))

    def _drop(self, x: Task) -> None:
        with self._lock:
            ver = self._bump_list(list_key(x.uid, x.group))
            self.db.execute("DELETE FROM tasks WHERE id=?", (x.id,))
            self.db.execute("INSERT INTO tombstones VALUES (?,?,?)", (list_key(x.uid, x.group), x.id, ver))

    def delete_task(self, tid: str) -> bool:
        """A to-do, and what lies under it."""
        x = self.task(tid)
        for y in [*self.children(tid), *([x] if x else [])]:
            self._drop(y)
        return x is not None

    def clear_done_tasks(self, uid: str, group: str = "") -> int:
        """Take out the done ones of a list. One with something open under it stays."""
        done = [x for x in self.tasks_on(uid, group) if x.done]
        gone = [x for x in done if all(y.done for y in self.children(x.id))]
        for x in gone:
            self._drop(x)
        return len(gone)

    # ── links
    def link(self, a: str, b: str, by: str, group: str = "") -> None:
        a, b = ends(a, b)
        with self._lock:
            self.db.execute("INSERT INTO links VALUES (?,?,?,?,?) ON CONFLICT(a, b) DO UPDATE SET grp = excluded.grp WHERE excluded.grp <> ''",
                            (a, b, by, group, time.time()))

    def unlink(self, a: str, b: str) -> bool:
        with self._lock:
            return self.db.execute("DELETE FROM links WHERE a=? AND b=?", ends(a, b)).rowcount > 0

    def links_of(self, one: str) -> list[dict]:
        """What is linked to a thing, the first linked first: {to, by, group}."""
        with self._lock:
            rows = self.db.execute("SELECT a, b, by, grp FROM links WHERE a=? OR b=? ORDER BY created", (one, one)).fetchall()
        return [{"to": b if a == one else a, "by": by, "group": grp} for a, b, by, grp in rows]

    def move_links(self, src: str, dst: str, may: Callable[[str, str], bool]) -> int:
        """Notes that have another address now: `src` one of them, or a folder's (ending in /). `may(by, group)`: whose."""
        folder = src.endswith("/")
        with self._lock:
            rows = [r for r in self.db.execute("SELECT a, b, by, grp, created FROM links WHERE a LIKE 'note:%' OR b LIKE 'note:%'").fetchall()
                    if any(x.startswith(src) if folder else x == src for x in r[:2]) and may(r[2], r[3])]
            for a, b, by, grp, created in rows:
                self.db.execute("DELETE FROM links WHERE a=? AND b=?", (a, b))
                na, nb = ends(*(dst + x[len(src):] if (x.startswith(src) if folder else x == src) else x for x in (a, b)))
                self.db.execute("INSERT OR IGNORE INTO links VALUES (?,?,?,?,?)", (na, nb, by, grp, created))
        return len(rows)

    def blocks_of(self, cals: Iterable[str], tids: Iterable[str]) -> dict[str, list[dict]]:
        """The time taken for to-dos: to-do → its linked events on these calendars, in time order."""
        cals, tids = set(cals), set(tids)
        out: dict[str, list[dict]] = {}
        with self._lock:
            rows = self.db.execute("SELECT l.b, e.id, e.cal, e.summary, e.start, e.end, e.allday FROM links l"
                                   " JOIN events e ON l.a = 'event:' || e.id WHERE l.b LIKE 'task:%' ORDER BY e.start").fetchall()
        for b, eid, cal, summary, start, end, allday in rows:
            if b[5:] in tids and cal in cals:
                out.setdefault(b[5:], []).append({"id": eid, "cal": cal, "summary": summary, "start": start, "end": end, "allday": bool(allday)})
        return out

    def tasks_at(self, eids: Iterable[str]) -> dict[str, list[Task]]:
        """Event → the to-dos linked to it."""
        eids = set(eids)
        out: dict[str, list[Task]] = {}
        with self._lock:
            rows = self.db.execute(f"SELECT l.a, {', '.join('t.' + c.strip() for c in COLUMNS.split(','))} FROM links l"
                                   " JOIN tasks t ON l.b = 'task:' || t.id WHERE l.a LIKE 'event:%'").fetchall()
        for a, *row in rows:
            if a[6:] in eids:
                out.setdefault(a[6:], []).append(self._task(tuple(row)))
        return out


# ── what a client wrote that is not held here (portal/caldav.py read_vtodo): kept as it came ───────────────


# ── the service ───────────────────────────────────────────────────────────


def mount(app: FastAPI, store, prefix: str, *, kept: things.Things, gate, body_of, text_field, visible, owned_event, projects_of, members_of, rights_of) -> None:  # noqa: ANN001
    """The routes of the to-dos and the links on the calendar service's app, with its own gate and helpers."""

    def refuse(why: str) -> None:
        if why:
            raise CalendarError(403, why)

    def member_of(uid: str, group: str) -> str:
        if not group or group not in projects_of(uid):
            raise CalendarError(404, t("그런 프로젝트가 없습니다."))
        return group

    def day_field(data: dict, name: str) -> str:
        v = text_field(data, name, 10)
        if v:
            if not DATE.match(v):
                raise CalendarError(400, t("{name} 는 날짜(2026-11-02)입니다.", name=name))
            parse_when(v, True)
        return v

    def flag(data: dict, name: str) -> int:
        if not isinstance(data[name], bool):
            raise CalendarError(400, t("{name} 은 참/거짓입니다.", name=name))
        return int(data[name])

    def values(data: dict, current: Task | None, uid: str, group: str = "") -> dict:
        """A new or changed to-do's fields, checked, and together consistent with what it already is."""
        v: dict = {}
        if "text" in data or current is None:
            v["text"] = text_field(data, "text", 200, required=True)
        if "note" in data:
            v["note"] = text_field(data, "note", MAX_NOTE)
        for name in ("due", "day"):
            if name in data:
                v[name] = day_field(data, name)
        if "due_at" in data:
            at = text_field(data, "due_at", 32)
            v["due_at"] = fmt(parse_when(at, False), False) if at else ""
        for name in ("done", "star"):
            if name in data:
                v[name] = flag(data, name)
        if "state" in data:
            if data["state"] not in STATES:
                raise CalendarError(400, t("state 는 '' 또는 doing 입니다."))
            v["state"] = data["state"]
        if "began" in data:
            at = text_field(data, "began", 32)
            v["began"] = fmt(parse_when(at, False), False) if at else ""
            if v["began"] > instant(current.done_at if current and current.done_at else time.time() + 60):
                raise CalendarError(400, t("시작한 때는 지금이나 끝낸 때보다 뒤일 수 없습니다."))
        if "rank" in data:
            if not isinstance(data["rank"], (int, float)) or isinstance(data["rank"], bool):
                raise CalendarError(400, t("rank 는 수입니다."))
            v["rank"] = float(data["rank"])
        if "est" in data:
            if not isinstance(data["est"], int) or isinstance(data["est"], bool) or not 0 <= data["est"] <= MAX_EST:
                raise CalendarError(400, t("est 는 분 단위의 수입니다(0 – {n}).", n=MAX_EST))
            v["est"] = data["est"]
        if "rrule" in data:
            rule = parse_rule(text_field(data, "rrule", 200))
            v["rrule"] = rule.text() if rule else ""
        if "assignee" in data:  # the 담당: a member of the list's project, or none; a person's own list has none
            name = text_field(data, "assignee", 64)
            if name and (not group or name not in members_of(group)):
                raise CalendarError(400, t("담당은 그 프로젝트의 구성원이어야 합니다."))
            v["assignee"] = name
        if "parent" in data:
            v["parent"] = under(text_field(data, "parent", 128), current, uid, group)
        now = {k: v.get(k, getattr(current, k) if current else "") for k in ("due", "day", "due_at", "rrule")}
        if not now["due"] and now["due_at"]:
            if v.get("due_at"):
                raise CalendarError(400, t("시각에는 기한일이 있어야 합니다."))
            v["due_at"] = ""  # its day was taken away, its hour with it
        elif current and v.get("due") and current.due and "due_at" not in v and current.due_at:  # another day, the same hour
            days = (date.fromisoformat(v["due"]) - date.fromisoformat(current.due)).days
            v["due_at"] = fmt(parse_when(current.due_at, False) + timedelta(days=days), False)
        if now["rrule"] and not (now["due"] or now["day"]):
            if v.get("rrule"):
                raise CalendarError(400, t("반복하는 할 일에는 할 날이나 기한일이 있어야 합니다."))
            v["rrule"] = ""
        kept = current.extra if current else ""
        then = as_if(uid, current, v)
        if "alarms" in data:
            if data["alarms"] and not then.when():
                raise CalendarError(400, t("알림에는 할 날이나 기한일이 있어야 합니다."))
            v["extra"] = alarms.put(kept, alarms.checked(data["alarms"], not then.due_at), bool(then.due))
        elif kept and current:
            at = alarms.retimed(kept, current.due_at, then.due_at)
            at = alarms.turned(at, current.when(), then.when(), bool(then.rrule), bool(then.due)) if then.when() else alarms.put(at, ())
            if at != kept:
                v["extra"] = at
        return v

    def as_if(uid: str, current: Task | None, v: dict) -> Task:
        """The to-do with these fields: as it would be."""
        return replace(current or Task("", uid, "", False, "", 0.0, 0.0, 0.0), **v)

    def under(tid: str, current: Task | None, uid: str, group: str) -> str:
        """The to-do another is put under: on the same list, itself under none; one with some under it goes under none."""
        if not tid:
            return ""
        p = store.task(tid)
        if not p or p.group != group or (not group and p.uid != uid):
            raise CalendarError(404, t("그런 할 일이 없습니다."))
        if p.parent or (current and (p.id == current.id or store.children(current.id))):
            raise CalendarError(400, t("할 일은 한 단까지만 아래에 둘 수 있습니다."))
        return p.id

    def task_refusal(uid: str, x: Task | None, group: str, v: dict) -> str:
        """Why `uid` may not give this to-do of a project's list the 담당 in `v` ("" when they may). Making, changing,
        checking off and deleting a project's to-dos are every member's; setting or changing the 담당 — a feature of
        the project unit — needs task.assign (portal/permissions.py). A person's own list has no 담당."""
        if not group or "assignee" not in v or v["assignee"] == (x.assignee if x else "") or "task.assign" in rights_of(uid, group):
            return ""
        return t("이 프로젝트에서 담당을 정할 권한이 없습니다.")

    def owned_task(uid: str, tid: str) -> Task:
        """A to-do the person may change: their own, or one on the list of a project of theirs."""
        x = store.task(tid)
        if not x or (x.group not in projects_of(uid) if x.group else x.uid != uid):
            raise CalendarError(404, t("그런 할 일이 없습니다."))
        return x

    VIEWS = ("", "mine", "assigned", "all", "every")  # besides @<project>

    def listed(uid: str, view: str) -> list[Task]:
        """The to-dos of one view: mine · assigned (to me, on my projects' lists) · all (both) · every · @<project>."""
        if view.startswith("@"):
            return store.tasks_in(member_of(uid, view[1:]))
        if view not in VIEWS:
            raise CalendarError(400, t("list 는 mine · assigned · all · every · @프로젝트 가운데 하나입니다."))
        groups = sorted(projects_of(uid))
        out = store.tasks_of(uid) if view != "assigned" else []
        if view in ("assigned", "all"):
            out += store.tasks_for(uid, groups)
        if view == "every":
            for g in groups:
                out += store.tasks_in(g)
        return sorted(out, key=lambda x: (x.done, -x.updated if x.done else x.rank))

    def shown(uid: str, xs: list[Task]) -> list[dict]:
        """To-dos as the page reads them, each with the time taken for it on the calendars this person sees, and the days it had before."""
        ids = [x.id for x in xs]
        blocks, moved = store.blocks_of([c.id for c in visible(uid)], ids), store.moved_of(ids)
        return [{**x.json(), "blocks": blocks.get(x.id, []), "moved": moved.get(x.id, [])} for x in xs]

    def today_of(data: dict) -> str:
        """The person's day, when they say it (their browser knows it); else the server's."""
        return day_field(data, "today") or date.today().isoformat()

    def about_tasks(uid: str) -> dict:
        """What a to-do is, to a model (portal/things.py)."""
        groups = sorted(projects_of(uid))
        member_of: dict[str, list[str]] = {}
        for g in groups:
            for m in members_of(g):
                member_of.setdefault(m, []).append(g)
        return {"about": "A to-do, on the person's own list or on a project's. It says when twice: due, the day it must be done by, and day, the "
                         "day they mean to do it. A day is 2026-11-02, an instant UTC, 2026-11-02T09:00:00Z. Give no date they did not.",
                "list": "tasks",
                "asks": {"list": {"about": "whose; mine when not said", "choices": {
                    "mine": "their own", "assigned": "given to them, on their projects' lists", "all": "both", "every": "their own and all of their projects'",
                    **{f"@{g}": f"the list of project {g}" for g in groups}}}},
                "fields": {"text": {"about": "what to do, to 200 characters", "required": True}, "note": {"about": f"to {MAX_NOTE} characters"},
                           "day": {"about": "the day they mean to do it"}, "due": {"about": "the day it must be done by"},
                           "due_at": {"about": "the instant on that day, when an hour matters"}, "est": {"about": "the minutes it takes"},
                           "alarms": {"about": "when they are told of it: a list of up to 5 numbers, the minutes before its hour, [0] at it; [] never. With no hour "
                                               "they count from the midnight of its due day, or of the day it is meant for: -540 is nine that morning. Give none they did not ask for"},
                           "star": {"about": "true: it matters more"}, "state": {"about": "'' or doing"},
                           "began": {"about": "the instant it was begun; when it is not said, the one it is put to doing"},
                           "done": {"about": "true: checked off, with what lies under it; one that repeats stands again at its next day"},
                           "today": {"about": "with done, the person's day today, when it may not be the server's", "later": True, "into": "done"},
                           "rrule": {"about": "FREQ=DAILY|WEEKLY|MONTHLY|YEARLY with INTERVAL, COUNT or UNTIL, for a weekly one BYDAY=MO,WE; it needs a day or a due"},
                           "parent": {"about": "the id of the to-do it lies under, one step deep, on the same list"},
                           "group": {"about": "the project on whose list it goes: its members see it; their own when not said", "choices": {g: g for g in groups}, "once": True},
                           "assignee": {"about": "on a project's list, the one member it is given to; empty: nobody",
                                        "choices": {m: ", ".join(gs) for m, gs in sorted(member_of.items())}}},
                "shows": {"blocks": "the time taken for it on the calendar", "moved": "the days it had before: field (day or due), what it was, at and by whom it was changed"}}

    def read(v: dict, current: Task | None = None) -> dict:
        """Checked fields as a to-do says them."""
        out = {k: bool(x) if k in ("done", "star") else x for k, x in v.items() if k != "extra"}
        return out | ({"alarms": as_if("", current, v).json()["alarms"]} if "extra" in v else {})

    def task_words(x: dict) -> dict[str, str]:
        """What a person reads for the id of the to-do it lies under."""
        p = store.task(x["parent"]) if x.get("parent") else None
        said = x.get("alarms") and {"alarms": alarms.words(x["alarms"], not x.get("due_at"))}
        return ({"parent": p.text} if p else {}) | (said or {})

    @app.get(f"{prefix}/members")
    async def list_members(request: Request):
        uid = gate(request)
        group = member_of(uid, request.query_params.get("group", ""))
        return {"group": group, "members": sorted(members_of(group))}

    @app.get(f"{prefix}/tasklists")
    async def task_lists(request: Request):
        uid = gate(request)
        return {"lists": [{"id": "mine", "name": t("내 것만")}, {"id": "assigned", "name": t("내가 맡은 것만")}]
                         + [{"id": f"@{g}", "name": t("프로젝트 {g}", g=g)} for g in sorted(projects_of(uid))]}

    @app.options(f"{prefix}/tasks")
    async def what_a_task_is(request: Request):
        return about_tasks(kept.gate(request).uid)

    @app.get(f"{prefix}/tasks")
    async def list_tasks(request: Request):
        uid = kept.gate(request).uid
        return {"tasks": shown(uid, listed(uid, request.query_params.get("list", "")))}

    @app.post(f"{prefix}/tasks")
    async def add_task(request: Request):
        me = kept.gate(request)
        uid, data = me.uid, await body_of(request)
        kept.known(me, data, about_tasks, new=True)
        group = member_of(uid, text_field(data, "group", 64)) if data.get("group") else ""
        v = values(data, None, uid, group)
        refuse(task_refusal(uid, None, group, v))
        if len(store.tasks_on(uid, group)) >= MAX_TASKS:
            raise CalendarError(409, t("할 일은 {n}개까지입니다. 끝난 것을 먼저 치우세요.", n=MAX_TASKS))
        if (held := kept.settle(request, me, after=read(v) | {"group": group}, shared=bool(group), words=task_words)) is not None:
            return held
        x = store.add_task(uid, v.pop("text"), v.pop("due", ""), group, v.pop("assignee", ""), **v)
        return things.tagged(shown(uid, [x])[0], str(x.seq), 201)

    @app.post(f"{prefix}/tasks/clear-done")
    async def clear_done(request: Request):
        uid = gate(request)
        group = request.query_params.get("group", "")
        return {"removed": store.clear_done_tasks(uid, member_of(uid, group) if group else "")}

    @app.post(f"{prefix}/tasks/several")
    async def change_several(request: Request):
        """Several at once: each looked over as if it were alone, and none is changed when one may not be."""
        uid, data = gate(request), await body_of(request)
        changes, remove = data.get("changes") or [], data.get("remove") or []
        if not isinstance(changes, list) or not isinstance(remove, list) or not all(isinstance(c, dict) for c in changes) or not 0 < len(changes) + len(remove) <= SEVERAL:
            raise CalendarError(400, t("changes 는 id 와 바꿀 칸의, remove 는 id 의 목록이고 합해서 {n}개까지입니다.", n=SEVERAL))
        looked = []
        for c in changes:
            x = owned_task(uid, str(c.get("id")))
            v = values(c, x, uid, x.group)
            refuse(task_refusal(uid, x, x.group, v))
            looked.append((x, v, today_of(c)))
        gone = [owned_task(uid, str(i)) for i in remove]
        changed = [kept_as(uid, *one) for one in looked]
        return {"tasks": shown(uid, changed), "removed": sum(store.delete_task(x.id) for x in gone)}

    def kept_as(uid: str, current: Task, v: dict, today: str) -> Task:
        """A to-do with its checked fields kept; one that is done now is finished, as its repeat says."""
        done = v.pop("done", None)
        if done == 0:
            v["done"], v["done_at"] = 0, 0
        elif done:
            v.pop("state", None)  # finished, not taken back
        x = store.update_task(current.id, uid, **v) if v else current
        return store.finish_task(current.id, uid, today) if done and not current.done else x

    @app.get(f"{prefix}/tasks/{{tid}}")
    async def get_task(request: Request, tid: str):
        uid = kept.gate(request).uid
        x = owned_task(uid, tid)
        return things.tagged(shown(uid, [x])[0], str(x.seq))

    @app.patch(f"{prefix}/tasks/{{tid}}")
    async def update_task(request: Request, tid: str):
        me = kept.gate(request)
        uid, data = me.uid, await body_of(request)
        current = owned_task(uid, tid)
        kept.known(me, data, about_tasks, new=False)
        v = values(data, current, uid, current.group)
        refuse(task_refusal(uid, current, current.group, v))
        was = current.json()
        if (held := kept.settle(request, me, before=was, after=was | {k: x for k, x in read(v, current).items() if k in was}, rev=str(current.seq), shared=bool(current.group), words=task_words)) is not None:
            return held
        x = kept_as(uid, current, v, today_of(data))
        return things.tagged(shown(uid, [x])[0], str(x.seq))

    @app.delete(f"{prefix}/tasks/{{tid}}")
    async def delete_task(request: Request, tid: str):
        me = kept.gate(request)
        x = owned_task(me.uid, tid)
        gone = x.json() | {"under": [y.text for y in store.children(tid)]}  # they go with it
        if (held := kept.settle(request, me, before=gone, rev=str(x.seq), shared=bool(x.group), words=task_words)) is not None:
            return held
        store.delete_task(tid)
        return Response(status_code=204)

    @app.post(f"{prefix}/tasks/{{tid}}/block")
    async def add_block(request: Request, tid: str):
        """Time taken for a to-do: an event of the person's, linked to it. Whoever's list the to-do is on, the time is
        the person's own: it goes on their main calendar unless they name another they may write."""
        uid = gate(request)
        x = owned_task(uid, tid)
        data = await body_of(request)
        cals = visible(uid)
        cal = str(data.get("cal") or cals[0].id)
        if cal not in {c.id for c in cals}:
            raise CalendarError(404, t("그런 캘린더가 없습니다."))
        start = parse_when(text_field(data, "start", 32, required=True), False)
        end_s = text_field(data, "end", 32)
        end = parse_when(end_s, False) if end_s else start + timedelta(minutes=x.est or BLOCK)
        if end <= start:
            raise CalendarError(400, t("끝은 시작 뒤여야 합니다."))
        day = day_field(data, "day")
        e = store.add_event(uid, cal=cal, summary=x.text, description="", location="", start=fmt(start, False), end=fmt(end, False),
                            allday=False, rrule="", exdates=[])
        store.link(f"event:{e.id}", f"task:{tid}", uid)
        if day and not x.day:
            store.update_task(tid, uid, day=day)
        return JSONResponse({"event": e.json(), "task": shown(uid, [store.task(tid)])[0]}, status_code=201)

    # ── links
    def seen(uid: str, one: str, by: str = "", group: str = "") -> dict | None:
        """What stands at an address, as this person may see it; None when they may not, or it is not there."""
        kind, a, path = address(one)
        if kind == "note":
            return {"address": one, "kind": kind, "vault": a, "path": path} if by in ("", uid) or group in projects_of(uid) else None
        try:
            if kind == "task":
                x = owned_task(uid, a)
                return {"address": one, "kind": kind, "id": x.id, "title": x.text, "done": x.done, "due": x.due, "day": x.day, "group": x.group}
            e = owned_event(uid, a)
            return {"address": one, "kind": kind, "id": e.id, "title": e.summary, "start": e.start, "end": e.end, "allday": e.allday, "cal": e.cal}
        except CalendarError:
            return None

    def must_see(uid: str, one: str) -> dict:
        got = seen(uid, one)
        if got is None:
            raise CalendarError(404, t("이을 것을 찾을 수 없습니다."))
        return got

    @app.get(f"{prefix}/links")
    async def list_links(request: Request):
        uid = gate(request)
        one = request.query_params.get("of", "")
        must_see(uid, one)
        out = []
        for row in store.links_of(one):
            if one.startswith("note:") and row["by"] != uid and row["group"] not in projects_of(uid):
                continue  # the note is another's: what they linked to it is theirs
            if (x := seen(uid, row["to"], row["by"], row["group"])) is not None:
                out.append(x)
        return {"links": out}

    @app.post(f"{prefix}/links")
    async def add_link(request: Request):
        uid = gate(request)
        data = await body_of(request)
        a, b = text_field(data, "a", 480, required=True), text_field(data, "b", 480, required=True)
        kinds = {address(a)[0], address(b)[0]}
        if a == b or kinds == {"note"}:
            raise CalendarError(400, t("노트끼리는 노트 안에서 [[이름]] 으로 잇습니다.") if kinds == {"note"} else t("같은 것끼리는 잇지 않습니다."))
        must_see(uid, a)
        other = must_see(uid, b)
        group = member_of(uid, text_field(data, "group", 64)) if data.get("group") else ""
        if len(store.links_of(a)) >= MAX_LINKS or len(store.links_of(b)) >= MAX_LINKS:
            raise CalendarError(409, t("한 가지에 이을 수 있는 것은 {n}개까지입니다.", n=MAX_LINKS))
        store.link(a, b, uid, group)
        return JSONResponse(other, status_code=201)

    @app.delete(f"{prefix}/links")
    async def delete_link(request: Request):
        uid = gate(request)
        a, b = request.query_params.get("a", ""), request.query_params.get("b", "")
        row = next((r for r in store.links_of(a) if r["to"] == b), None)
        if row is None or any(seen(uid, x, row["by"], row["group"]) is None for x in (a, b)):
            raise CalendarError(404, t("그런 연결이 없습니다."))
        store.unlink(a, b)
        return Response(status_code=204)

    @app.post(f"{prefix}/links/moved")
    async def moved_links(request: Request):
        uid = gate(request)
        data = await body_of(request)
        src, dst = (text_field(data, k, 480, required=True) for k in ("from", "to"))
        if {address(src)[0], address(dst)[0]} != {"note"} or src.endswith("/") != dst.endswith("/"):
            raise CalendarError(400, t("노트의 주소, 또는 / 로 끝나는 폴더의 주소 둘입니다."))
        mine = projects_of(uid)
        return {"moved": store.move_links(src, dst, lambda by, group: by == uid or group in mine)}
