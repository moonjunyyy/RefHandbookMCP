BEGIN TRANSACTION;
CREATE TABLE acts (id TEXT PRIMARY KEY, uid TEXT NOT NULL, act TEXT NOT NULL, state TEXT NOT NULL,
                                 why TEXT NOT NULL DEFAULT '', asked REAL NOT NULL, decided REAL, said TEXT NOT NULL DEFAULT '');
CREATE INDEX acts_uid ON acts(uid, state);
COMMIT;
PRAGMA user_version = 1;
