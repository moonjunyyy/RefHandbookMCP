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
INSERT INTO "calendars" VALUES('u-38637fb6acac','mina','user','내 캘린더','',1,1.79852097715702033e+09,4);
INSERT INTO "calendars" VALUES('g-896b3b9a69ba','atlas','group','atlas','',1,1.79852098544080829e+09,2);
INSERT INTO "calendars" VALUES('u-ce8beb982952','mina','user','운동','#33aa55',0,1.79852098560869145e+09,1);
INSERT INTO "calendars" VALUES('g-8cf452402d20','atlas','group','답사','',0,1.79852098561792469e+09,1);
INSERT INTO "calendars" VALUES('u-783f66183e97','jun','user','내 캘린더','',1,1.79852098568465304e+09,0);
INSERT INTO "calendars" VALUES('u-472e3b231cf1','theo','user','내 캘린더','',1,1.79852098573499727e+09,0);
INSERT INTO "calendars" VALUES('g-4c218064cca5','garden','group','garden','',1,1.79852098574045705e+09,1);
INSERT INTO "calendars" VALUES('g-92c820da351a','oldlab','group','oldlab','',1,1.79852098574568867e+09,0);
INSERT INTO "calendars" VALUES('u-99b370a2d0a4','sora','user','내 캘린더','',1,1.79852098594357466e+09,0);
CREATE TABLE devices (
    id        TEXT PRIMARY KEY,
    uid       TEXT NOT NULL,
    name      TEXT NOT NULL,
    secret    TEXT NOT NULL,            -- sha256 of the password; the password itself is shown once and kept nowhere
    created   REAL NOT NULL,
    last_used REAL NOT NULL DEFAULT 0
);
INSERT INTO "devices" VALUES('d7367a655e','jun','폰','e58166ccfae8ca5067ae272def164bb5dcd443a3b50df2e6d87a3bbd8b712bca',1.79852098577854728e+09,0.0);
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
INSERT INTO "events" VALUES('36375fcda5844fee8e32919f785fcdbe','u-38637fb6acac','치과','2번째','시내','2026-11-03T05:00:00Z','2026-11-03T06:00:00Z',0,'','[]','CONFIRMED',1.79852098562716794e+09,'mina',1.79852098562716794e+09,'mina',0,1,'','');
INSERT INTO "events" VALUES('256902b9dd034cc8815f841defbb4f48','u-38637fb6acac','출장','','','2026-11-05','2026-11-07',1,'','[]','CONFIRMED',1.79852098564179587e+09,'mina',1.79852098564179587e+09,'mina',0,2,'','');
INSERT INTO "events" VALUES('fa84b84ea15a42fc8345797642871a25','u-38637fb6acac','생일','','','2026-03-12','2026-03-13',1,'FREQ=YEARLY','[]','CONFIRMED',1.79852098565582633e+09,'mina',1.79852098565582633e+09,'mina',0,3,'','');
INSERT INTO "events" VALUES('4c27c0d14f7f482286bf18a72e4071b5','u-ce8beb982952','달리기','','','2026-10-05T21:30:00Z','2026-10-05T22:10:00Z',0,'FREQ=WEEKLY;BYDAY=MO,TH','[]','CONFIRMED',1.79852098566972613e+09,'mina',1.79852098566972613e+09,'mina',0,1,'','');
INSERT INTO "events" VALUES('2786b383162b459088544a3d42f9b4de','g-896b3b9a69ba','아침 모임','','','2026-11-02T00:30:00Z','2026-11-02T00:45:00Z',0,'FREQ=WEEKLY;BYDAY=MO,WE,FR','["2026-11-04T00:30:00Z"]','CONFIRMED',1.79852098569004368e+09,'jun',1.79852098570993518e+09,'mina',1,2,'','');
INSERT INTO "events" VALUES('0372f4a7699d4f4f83440ceeb6cfeb04','g-8cf452402d20','바닷가 측량','','','2026-12-10T01:00:00Z','2026-12-10T08:00:00Z',0,'','[]','CONFIRMED',1.79852098572120261e+09,'jun',1.79852098572120261e+09,'jun',0,1,'','sora');
INSERT INTO "events" VALUES('5a0c72ca4ea94085ad3b81a8d3e443ef','g-4c218064cca5','물 주기','','','2026-12-01T22:00:00Z','2026-12-01T22:20:00Z',0,'FREQ=DAILY;INTERVAL=2;COUNT=40','[]','CONFIRMED',1.79852098575570058e+09,'theo',1.79852098575570058e+09,'theo',0,1,'','');
INSERT INTO "events" VALUES('281aa46665af4f7da55671941ea31031','u-38637fb6acac','발표 준비','','','2026-12-15T05:00:00Z','2026-12-15T07:00:00Z',0,'','[]','CONFIRMED',1798520985.96863,'mina',1798520985.96863,'mina',0,4,'','');
CREATE TABLE feeds (
    token   TEXT PRIMARY KEY,
    uid     TEXT NOT NULL,
    cals    TEXT NOT NULL,              -- JSON list of calendar ids, [] = all the person may see
    name    TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL
);
INSERT INTO "feeds" VALUES('NA1qIAkd1sHnuLpyuVbSUNITYohVICcY','mina','[]','',1.79852098576974034e+09);
CREATE TABLE links (
    a       TEXT NOT NULL,              -- two addresses, the smaller first
    b       TEXT NOT NULL,
    by      TEXT NOT NULL,
    grp     TEXT NOT NULL DEFAULT '',   -- the project a link to a note was made for: its members see it
    created REAL NOT NULL,
    PRIMARY KEY (a, b)
);
INSERT INTO "links" VALUES('event:281aa46665af4f7da55671941ea31031','task:a97e4d9ef1dc','mina','',1.79852098597900414e+09);
INSERT INTO "links" VALUES('note:5c5e83f6b1/일/지도.md','task:a97e4d9ef1dc','mina','',1.79852098619337344e+09);
CREATE TABLE lists (
    key     TEXT PRIMARY KEY,           -- list_key(): tasks/<uid> or tasks/@<project>
    version INTEGER NOT NULL            -- grows with every change under it: the ctag / sync-token of the list over CalDAV
);
INSERT INTO "lists" VALUES('tasks/mina',9);
INSERT INTO "lists" VALUES('tasks/@atlas',2);
INSERT INTO "lists" VALUES('tasks/@garden',1);
CREATE TABLE tasks (
    id      TEXT PRIMARY KEY,
    uid     TEXT NOT NULL,              -- whose list (grp ''), or who wrote it on the project's
    text    TEXT NOT NULL,
    done    INTEGER NOT NULL DEFAULT 0,
    due     TEXT NOT NULL DEFAULT '',   -- 2026-11-02, or '' when it has no day
    rank    REAL NOT NULL,              -- the order the person keeps: lower first; a new one goes last
    created REAL NOT NULL,
    updated REAL NOT NULL
, grp TEXT NOT NULL DEFAULT '', assignee TEXT NOT NULL DEFAULT '', updated_by TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT '', day TEXT NOT NULL DEFAULT '', due_at TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', est INTEGER NOT NULL DEFAULT 0, star INTEGER NOT NULL DEFAULT 0, rrule TEXT NOT NULL DEFAULT '', parent TEXT NOT NULL DEFAULT '', done_at REAL NOT NULL DEFAULT 0, seq INTEGER NOT NULL DEFAULT 0, ver INTEGER NOT NULL DEFAULT 0, ical_uid TEXT NOT NULL DEFAULT '', extra TEXT NOT NULL DEFAULT '');
INSERT INTO "tasks" VALUES('a97e4d9ef1dc','mina','발표 준비',0,'2026-12-20',1.0,1.7985209857889142e+09,1.7985209857889142e+09,'','','mina','','2026-12-15','','스무 장 안쪽으로',120,1,'','',0.0,0,1,'','');
INSERT INTO "tasks" VALUES('73e309db8183','mina','그림 고르기',1,'',2.0,1.7985209858037889e+09,1.79852098585247421e+09,'','','mina','','','','',0,0,'','a97e4d9ef1dc',1.79852098584725737e+09,1,5,'','');
INSERT INTO "tasks" VALUES('6aafcb3a1381','mina','말할 것 적기',0,'',3.0,1.79852098581781554e+09,1.79852098581781554e+09,'','','mina','','','','',0,0,'','a97e4d9ef1dc',0.0,0,3,'','');
INSERT INTO "tasks" VALUES('a6c3ff243704','mina','연습',0,'',4.0,1.79852098583159565e+09,1.79852098583159565e+09,'','','mina','','','','',0,0,'','a97e4d9ef1dc',0.0,0,4,'','');
INSERT INTO "tasks" VALUES('fe9bc9023a6f','mina','약 먹기',0,'',5.0,1798520985.862,1798520985.862,'','','mina','','2026-12-28','','',0,0,'FREQ=DAILY','',0.0,0,6,'','');
INSERT INTO "tasks" VALUES('9f5ca18ac022','mina','장보기',0,'2026-12-29',6.0,1.79852098587637543e+09,1.79852098587637543e+09,'','','mina','','','','',0,0,'','',0.0,0,7,'','');
INSERT INTO "tasks" VALUES('bf90331ce265','mina','세금 신고',1,'',7.0,1.7985209858902738e+09,1.79852098590953397e+09,'','','mina','','','','',0,0,'','',1.79852098590443825e+09,1,9,'','');
INSERT INTO "tasks" VALUES('1eee9a1e251a','jun','측량기 빌리기',0,'2026-12-09',1.0,1.79852098591897726e+09,1.79852098591897726e+09,'atlas','sora','jun','','','','',0,0,'','',0.0,0,1,'','');
INSERT INTO "tasks" VALUES('aac3e85d3bdb','sora','표 그리기',0,'',2.0,1.79852098593295764e+09,1.79852098593295764e+09,'atlas','','sora','doing','','','',0,0,'','',0.0,0,2,'','');
INSERT INTO "tasks" VALUES('0ffd362297a4','theo','씨앗 주문',0,'',1.0,1.79852098595344686e+09,1.79852098595344686e+09,'garden','','theo','','','','',0,0,'','',0.0,0,1,'','');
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
COMMIT;
PRAGMA user_version = 2;
