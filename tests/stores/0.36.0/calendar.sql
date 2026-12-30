BEGIN TRANSACTION;
CREATE TABLE calendars (
    id      TEXT PRIMARY KEY,
    owner   TEXT NOT NULL,              -- a uid (kind user) or a project's cn (kind group)
    kind    TEXT NOT NULL,              -- user | group
    name    TEXT NOT NULL,
    color   TEXT NOT NULL DEFAULT '',
    main    INTEGER NOT NULL DEFAULT 0, -- the one made for the owner on first sight: cannot be deleted
    created REAL NOT NULL
, version INTEGER NOT NULL DEFAULT 0);
INSERT INTO "calendars" VALUES('글 1','글 1','글 1','글 1','글 1',1,1.5,1);
INSERT INTO "calendars" VALUES('글 2','글 2','글 2','글 2','글 2',2,2.5,2);
INSERT INTO "calendars" VALUES('글 3','글 3','글 3','글 3','글 3',3,3.5,3);
CREATE TABLE devices (
    id        TEXT PRIMARY KEY,
    uid       TEXT NOT NULL,
    name      TEXT NOT NULL,
    secret    TEXT NOT NULL,            -- sha256 of the password; the password itself is shown once and kept nowhere
    created   REAL NOT NULL,
    last_used REAL NOT NULL DEFAULT 0
);
INSERT INTO "devices" VALUES('글 1','글 1','글 1','글 1',1.5,1.5);
INSERT INTO "devices" VALUES('글 2','글 2','글 2','글 2',2.5,2.5);
INSERT INTO "devices" VALUES('글 3','글 3','글 3','글 3',3.5,3.5);
CREATE TABLE events (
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
, ver INTEGER NOT NULL DEFAULT 0, ical_uid TEXT NOT NULL DEFAULT '', assignee TEXT NOT NULL DEFAULT '');
INSERT INTO "events" VALUES('글 1','글 1','글 1','글 1','글 1','글 1','글 1',1,'글 1','글 1','글 1',1.5,'글 1',1.5,'글 1',1,1,'글 1','글 1');
INSERT INTO "events" VALUES('글 2','글 2','글 2','글 2','글 2','글 2','글 2',2,'글 2','글 2','글 2',2.5,'글 2',2.5,'글 2',2,2,'글 2','글 2');
INSERT INTO "events" VALUES('글 3','글 3','글 3','글 3','글 3','글 3','글 3',3,'글 3','글 3','글 3',3.5,'글 3',3.5,'글 3',3,3,'글 3','글 3');
CREATE TABLE feeds (
    token   TEXT PRIMARY KEY,
    uid     TEXT NOT NULL,
    cals    TEXT NOT NULL,              -- JSON list of calendar ids, [] = all the person may see
    name    TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL
);
INSERT INTO "feeds" VALUES('글 1','글 1','글 1','글 1',1.5);
INSERT INTO "feeds" VALUES('글 2','글 2','글 2','글 2',2.5);
INSERT INTO "feeds" VALUES('글 3','글 3','글 3','글 3',3.5);
CREATE TABLE links (
    a       TEXT NOT NULL,              -- two addresses, the smaller first
    b       TEXT NOT NULL,
    by      TEXT NOT NULL,
    grp     TEXT NOT NULL DEFAULT '',   -- the project a link to a note was made for: its members see it
    created REAL NOT NULL,
    PRIMARY KEY (a, b)
);
INSERT INTO "links" VALUES('글 1','글 1','글 1','글 1',1.5);
INSERT INTO "links" VALUES('글 2','글 2','글 2','글 2',2.5);
INSERT INTO "links" VALUES('글 3','글 3','글 3','글 3',3.5);
CREATE TABLE lists (
    key     TEXT PRIMARY KEY,           -- list_key(): tasks/<uid> or tasks/@<project>
    version INTEGER NOT NULL            -- grows with every change under it: the ctag / sync-token of the list over CalDAV
);
INSERT INTO "lists" VALUES('글 1',1);
INSERT INTO "lists" VALUES('글 2',2);
INSERT INTO "lists" VALUES('글 3',3);
CREATE TABLE moved (
    task    TEXT NOT NULL,
    field   TEXT NOT NULL,              -- day or due
    was     TEXT NOT NULL,              -- the day it said before
    at      REAL NOT NULL,              -- when it was changed, and who changed it
    by      TEXT NOT NULL
);
INSERT INTO "moved" VALUES('글 1','글 1','글 1',1.5,'글 1');
INSERT INTO "moved" VALUES('글 2','글 2','글 2',2.5,'글 2');
INSERT INTO "moved" VALUES('글 3','글 3','글 3',3.5,'글 3');
CREATE TABLE tasks (
    id      TEXT PRIMARY KEY,
    uid     TEXT NOT NULL,              -- whose list (grp ''), or who wrote it on the project's
    text    TEXT NOT NULL,
    done    INTEGER NOT NULL DEFAULT 0,
    due     TEXT NOT NULL DEFAULT '',   -- 2026-11-02, or '' when it has no day
    rank    REAL NOT NULL,              -- the order the person keeps: lower first; a new one goes last
    created REAL NOT NULL,
    updated REAL NOT NULL
, grp TEXT NOT NULL DEFAULT '', assignee TEXT NOT NULL DEFAULT '', updated_by TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT '', day TEXT NOT NULL DEFAULT '', due_at TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', est INTEGER NOT NULL DEFAULT 0, star INTEGER NOT NULL DEFAULT 0, rrule TEXT NOT NULL DEFAULT '', parent TEXT NOT NULL DEFAULT '', done_at REAL NOT NULL DEFAULT 0, seq INTEGER NOT NULL DEFAULT 0, ver INTEGER NOT NULL DEFAULT 0, ical_uid TEXT NOT NULL DEFAULT '', extra TEXT NOT NULL DEFAULT '', began TEXT NOT NULL DEFAULT '', day_set REAL NOT NULL DEFAULT 0, due_set REAL NOT NULL DEFAULT 0);
INSERT INTO "tasks" VALUES('글 1','글 1','글 1',1,'글 1',1.5,1.5,1.5,'글 1','글 1','글 1','글 1','글 1','글 1','글 1',1,1,'글 1','글 1',1.5,1,1,'글 1','글 1','글 1',1.5,1.5);
INSERT INTO "tasks" VALUES('글 2','글 2','글 2',2,'글 2',2.5,2.5,2.5,'글 2','글 2','글 2','글 2','글 2','글 2','글 2',2,2,'글 2','글 2',2.5,2,2,'글 2','글 2','글 2',2.5,2.5);
INSERT INTO "tasks" VALUES('글 3','글 3','글 3',3,'글 3',3.5,3.5,3.5,'글 3','글 3','글 3','글 3','글 3','글 3','글 3',3,3,'글 3','글 3',3.5,3,3,'글 3','글 3','글 3',3.5,3.5);
CREATE TABLE tombstones (
    cal     TEXT NOT NULL,              -- an event deleted from this calendar, at this version (sync-collection)
    id      TEXT NOT NULL,
    version INTEGER NOT NULL
);
INSERT INTO "tombstones" VALUES('글 1','글 1',1);
INSERT INTO "tombstones" VALUES('글 2','글 2',2);
INSERT INTO "tombstones" VALUES('글 3','글 3',3);
CREATE INDEX calendars_owner ON calendars(owner, kind);
CREATE INDEX events_cal ON events(cal, start);
CREATE INDEX tombstones_cal ON tombstones(cal, version);
CREATE INDEX devices_uid ON devices(uid);
CREATE INDEX tasks_uid ON tasks(uid, done, rank);
CREATE INDEX links_b ON links(b);
CREATE TRIGGER task_gone AFTER DELETE ON tasks BEGIN
    DELETE FROM links WHERE a = 'task:' || OLD.id OR b = 'task:' || OLD.id; END;
CREATE TRIGGER event_gone AFTER DELETE ON events BEGIN
    DELETE FROM links WHERE a = 'event:' || OLD.id OR b = 'event:' || OLD.id; END;
CREATE INDEX moved_task ON moved(task, field, at);
CREATE TRIGGER moved_gone AFTER DELETE ON tasks BEGIN
    DELETE FROM moved WHERE task = OLD.id; END;
COMMIT;
PRAGMA user_version = 3;
