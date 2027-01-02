BEGIN TRANSACTION;
CREATE TABLE acts (id TEXT PRIMARY KEY, uid TEXT NOT NULL, act TEXT NOT NULL, state TEXT NOT NULL,
                                 why TEXT NOT NULL DEFAULT '', asked REAL NOT NULL, decided REAL, said TEXT NOT NULL DEFAULT '');
INSERT INTO "acts" VALUES('글 1','글 1','글 1','글 1','글 1',1.5,1.5,'글 1');
INSERT INTO "acts" VALUES('글 2','글 2','글 2','글 2','글 2',2.5,2.5,'글 2');
INSERT INTO "acts" VALUES('글 3','글 3','글 3','글 3','글 3',3.5,3.5,'글 3');
CREATE INDEX acts_uid ON acts(uid, state);
COMMIT;
PRAGMA user_version = 1;
