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
INSERT INTO "calendars" VALUES('u-ea750021741b','mina','user','내 캘린더','',1,1798523466.541481,5);
INSERT INTO "calendars" VALUES('g-998ece20905f','atlas','group','atlas','',1,1798523474.3999047,2);
INSERT INTO "calendars" VALUES('u-7e929e87f5cd','mina','user','운동','#33aa55',0,1798523474.5603318,1);
INSERT INTO "calendars" VALUES('g-5ccac9fd66a4','atlas','group','답사','',0,1798523474.5722909,1);
INSERT INTO "calendars" VALUES('u-db4d9cc02136','jun','user','내 캘린더','',1,1798523474.665242,0);
INSERT INTO "calendars" VALUES('u-a392b4899aa7','theo','user','내 캘린더','',1,1798523474.7343931,0);
INSERT INTO "calendars" VALUES('g-1a4c7a64fda9','garden','group','garden','',1,1798523474.7425151,1);
INSERT INTO "calendars" VALUES('g-23944211ba90','oldlab','group','oldlab','',1,1798523474.7501929,0);
INSERT INTO "calendars" VALUES('u-727ad907fb33','sora','user','내 캘린더','',1,1798523474.9722879,0);
CREATE TABLE devices (
    id        TEXT PRIMARY KEY,
    uid       TEXT NOT NULL,
    name      TEXT NOT NULL,
    secret    TEXT NOT NULL,            -- sha256 of the password; the password itself is shown once and kept nowhere
    created   REAL NOT NULL,
    last_used REAL NOT NULL DEFAULT 0
);
INSERT INTO "devices" VALUES('17e2bdb7c9','jun','폰','1f3a067e05e3312cd3bacae3bdffc0660ab811a13c3621165ccc101eee052ee9',1798523474.7882354,0.0);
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
INSERT INTO "events" VALUES('f4bd2e31da0c40c6ac742a99aa4328e2','u-ea750021741b','치과','2번째','시내','2026-11-03T05:00:00Z','2026-11-03T06:00:00Z',0,'','[]','CONFIRMED',1798523474.584513,'mina',1798523474.584513,'mina',0,1,'','');
INSERT INTO "events" VALUES('8ac73131f4fd4151954b1748226b99e7','u-ea750021741b','출장','','','2026-11-05','2026-11-07',1,'','[]','CONFIRMED',1798523474.6042337,'mina',1798523474.6042337,'mina',0,2,'','');
INSERT INTO "events" VALUES('717dad6af0004bf78390e9eac5ed88e9','u-ea750021741b','생일','','','2026-03-12','2026-03-13',1,'FREQ=YEARLY','[]','CONFIRMED',1798523474.6246412,'mina',1798523474.6246412,'mina',0,3,'','');
INSERT INTO "events" VALUES('1f57ff9ef68f404c96fdbc1aec1013c7','u-7e929e87f5cd','달리기','','','2026-10-05T21:30:00Z','2026-10-05T22:10:00Z',0,'FREQ=WEEKLY;BYDAY=MO,TH','[]','CONFIRMED',1798523474.6451645,'mina',1798523474.6451645,'mina',0,1,'','');
INSERT INTO "events" VALUES('5489ecd5def64fef8f97e9d47c46e69a','g-998ece20905f','아침 모임','','','2026-11-02T00:30:00Z','2026-11-02T00:45:00Z',0,'FREQ=WEEKLY;BYDAY=MO,WE,FR','["2026-11-04T00:30:00Z"]','CONFIRMED',1798523474.673383,'jun',1798523474.7025073,'mina',1,2,'','');
INSERT INTO "events" VALUES('abb423cdf7314f298710ee535dd0391c','g-5ccac9fd66a4','바닷가 측량','','','2026-12-10T01:00:00Z','2026-12-10T08:00:00Z',0,'','[]','CONFIRMED',1798523474.7150037,'jun',1798523474.7150037,'jun',0,1,'','sora');
INSERT INTO "events" VALUES('330092a633d44727bdb3fe1e5cbde6f3','g-1a4c7a64fda9','물 주기','','','2026-12-01T22:00:00Z','2026-12-01T22:20:00Z',0,'FREQ=DAILY;INTERVAL=2;COUNT=40','[]','CONFIRMED',1798523474.7632165,'theo',1798523474.7632165,'theo',0,1,'','');
INSERT INTO "events" VALUES('a8c619b520a14952840f6a9b6ba17243','u-ea750021741b','발표 준비','','','2026-12-15T05:00:00Z','2026-12-15T07:00:00Z',0,'','[]','CONFIRMED',1798523474.9991417,'mina',1798523474.9991417,'mina',0,4,'','');
INSERT INTO "events" VALUES('be3cece605084d969efade07da1d0008','u-ea750021741b','학회 초록','','','2026-12-29T05:00:00Z','2026-12-29T07:00:00Z',0,'','[]','CONFIRMED',1798595694.7528524,'mina',1798595694.7528524,'mina',0,5,'','');
CREATE TABLE feeds (
    token   TEXT PRIMARY KEY,
    uid     TEXT NOT NULL,
    cals    TEXT NOT NULL,              -- JSON list of calendar ids, [] = all the person may see
    name    TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL
);
INSERT INTO "feeds" VALUES('czgXt6uiX8tPk6tZvrlXR8CrOq5r9b8V','mina','[]','',1798523474.7784228);
CREATE TABLE links (
    a       TEXT NOT NULL,              -- two addresses, the smaller first
    b       TEXT NOT NULL,
    by      TEXT NOT NULL,
    grp     TEXT NOT NULL DEFAULT '',   -- the project a link to a note was made for: its members see it
    created REAL NOT NULL,
    PRIMARY KEY (a, b)
);
INSERT INTO "links" VALUES('event:a8c619b520a14952840f6a9b6ba17243','task:0282512ec516','mina','',1798523475.0105076);
INSERT INTO "links" VALUES('note:1a4060a248/일/지도.md','task:0282512ec516','mina','',1798523475.2179964);
INSERT INTO "links" VALUES('event:be3cece605084d969efade07da1d0008','task:18536e1929b3','mina','',1798595694.7635591);
CREATE TABLE lists (
    key     TEXT PRIMARY KEY,           -- list_key(): tasks/<uid> or tasks/@<project>
    version INTEGER NOT NULL            -- grows with every change under it: the ctag / sync-token of the list over CalDAV
);
INSERT INTO "lists" VALUES('tasks/mina',22);
INSERT INTO "lists" VALUES('tasks/@atlas',4);
INSERT INTO "lists" VALUES('tasks/@garden',1);
CREATE TABLE moved (
    task    TEXT NOT NULL,
    field   TEXT NOT NULL,              -- day or due
    was     TEXT NOT NULL,              -- the day it said before
    at      REAL NOT NULL,              -- when it was changed, and who changed it
    by      TEXT NOT NULL
);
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
INSERT INTO "tasks" VALUES('0282512ec516','mina','발표 준비',0,'2026-12-20',1.0,1798523474.7987316,1798546094.4831641,'','','mina','','2026-12-30','','스무 장 안쪽으로',120,1,'','',0.0,1,10,'','','',0.0,0.0);
INSERT INTO "tasks" VALUES('cfe4a1da2297','mina','그림 고르기',1,'',2.0,1798523474.8164079,1798523474.8679543,'','','mina','','','','',0,0,'','0282512ec516',1798523474.8624458,1,5,'','','',0.0,0.0);
INSERT INTO "tasks" VALUES('e3164ac719f3','mina','말할 것 적기',0,'',3.0,1798523474.8322992,1798523474.8322992,'','','mina','','','','',0,0,'','0282512ec516',0.0,0,3,'','','',0.0,0.0);
INSERT INTO "tasks" VALUES('7e80682e8fb2','mina','연습',0,'',4.0,1798523474.8468232,1798523474.8468232,'','','mina','','','','',0,0,'','0282512ec516',0.0,0,4,'','','',0.0,0.0);
INSERT INTO "tasks" VALUES('68018d9ee99b','mina','약 먹기',0,'',5.0,1798523474.8778396,1798523474.8778396,'','','mina','','2026-12-28','','',0,0,'FREQ=DAILY','',0.0,0,6,'','','',0.0,0.0);
INSERT INTO "tasks" VALUES('b3f98e26552a','mina','장보기',0,'2026-12-29',6.0,1798523474.8938162,1798546094.4939103,'','','mina','','2026-12-30','','',0,0,'','',0.0,1,11,'','','',0.0,0.0);
INSERT INTO "tasks" VALUES('750c0367a335','mina','세금 신고',1,'',7.0,1798523474.9123304,1798523474.933507,'','','mina','','','','',0,0,'','',1798523474.9279823,1,9,'','','',0.0,0.0);
INSERT INTO "tasks" VALUES('536413b07e57','jun','측량기 빌리기',0,'2026-12-09',1.0,1798523474.9443266,1798523474.9443266,'atlas','sora','jun','','','','',0,0,'','',0.0,0,1,'','','',0.0,0.0);
INSERT INTO "tasks" VALUES('f837fe745f1b','sora','표 그리기',0,'',2.0,1798523474.9609809,1798523474.9609809,'atlas','','sora','doing','','','',0,0,'','',0.0,0,2,'','','',0.0,0.0);
INSERT INTO "tasks" VALUES('2ff023b50560','theo','씨앗 주문',0,'',1.0,1798523474.9829073,1798523474.9829073,'garden','','theo','','','','',0,0,'','',0.0,0,1,'','','',0.0,0.0);
INSERT INTO "tasks" VALUES('18536e1929b3','mina','학회 초록',0,'2027-01-05',8.0,1798595694.7177832,1798599102.1603184,'','','mina','doing','2026-12-26','','',240,0,'','',0.0,2,22,'','','2026-12-27T00:00:00Z',0.0,0.0);
INSERT INTO "tasks" VALUES('cad7fde18736','mina','책상 정리',0,'2027-01-02',9.0,1798595694.7733505,1798595694.8094864,'','','mina','','2027-01-02','','',0,0,'','',0.0,2,16,'','','',0.0,0.0);
INSERT INTO "tasks" VALUES('923f87d6a1dc','mina','전기요금',1,'2026-12-28',10.0,1798595694.8201017,1798595694.8430765,'','','mina','','','','',0,0,'','',1798595694.8372517,1,18,'','','',0.0,0.0);
INSERT INTO "tasks" VALUES('c4233d5d560f','mina','약 먹기',0,'',11.0,1798595694.8535903,1798595694.8850663,'','','mina','','2026-12-31','','',0,0,'FREQ=DAILY','',0.0,1,21,'','','',0.0,0.0);
INSERT INTO "tasks" VALUES('04bff4eb35ce','mina','약 먹기',1,'',11.0,1798595694.868557,1798595694.868557,'','','mina','','2026-12-30','','',0,0,'','',1798595694.8685138,0,20,'','','',0.0,0.0);
INSERT INTO "tasks" VALUES('4297fd41e499','jun','측량 도구 점검',0,'2026-12-29',3.0,1798595694.8944812,1798595694.9173095,'atlas','','jun','doing','','','',0,0,'','',0.0,1,4,'','','',0.0,0.0);
CREATE TABLE tombstones (
    cal     TEXT NOT NULL,              -- an event deleted from this calendar, at this version (sync-collection)
    id      TEXT NOT NULL,
    version INTEGER NOT NULL
);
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
