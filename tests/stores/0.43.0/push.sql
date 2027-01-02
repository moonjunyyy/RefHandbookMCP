BEGIN TRANSACTION;
CREATE TABLE choices (uid TEXT NOT NULL, app TEXT NOT NULL, kind TEXT NOT NULL, say INTEGER NOT NULL, at REAL NOT NULL,
                                    PRIMARY KEY (uid, app, kind));
INSERT INTO "choices" VALUES('글 1','글 1','글 1',1,1.5);
INSERT INTO "choices" VALUES('글 2','글 2','글 2',2,2.5);
INSERT INTO "choices" VALUES('글 3','글 3','글 3',3,3.5);
CREATE TABLE devices (id TEXT PRIMARY KEY, uid TEXT NOT NULL, endpoint TEXT NOT NULL UNIQUE, p256dh TEXT NOT NULL,
                                    auth TEXT NOT NULL, label TEXT NOT NULL, lang TEXT NOT NULL, bare INTEGER NOT NULL DEFAULT 0,
                                    created REAL NOT NULL, seen REAL NOT NULL, told REAL, failed TEXT NOT NULL DEFAULT '');
INSERT INTO "devices" VALUES('글 1','글 1','글 1','글 1','글 1','글 1','글 1',1,1.5,1.5,1.5,'글 1');
INSERT INTO "devices" VALUES('글 2','글 2','글 2','글 2','글 2','글 2','글 2',2,2.5,2.5,2.5,'글 2');
INSERT INTO "devices" VALUES('글 3','글 3','글 3','글 3','글 3','글 3','글 3',3,3.5,3.5,3.5,'글 3');
CREATE TABLE standing (uid TEXT NOT NULL, app TEXT NOT NULL, kind TEXT NOT NULL, id TEXT NOT NULL, since REAL NOT NULL,
                                     PRIMARY KEY (uid, app, kind, id));
INSERT INTO "standing" VALUES('글 1','글 1','글 1','글 1',1.5);
INSERT INTO "standing" VALUES('글 2','글 2','글 2','글 2',2.5);
INSERT INTO "standing" VALUES('글 3','글 3','글 3','글 3',3.5);
CREATE INDEX devices_uid ON devices(uid);
COMMIT;
PRAGMA user_version = 1;
