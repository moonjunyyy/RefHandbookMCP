BEGIN TRANSACTION;
CREATE TABLE requests (
    id      TEXT PRIMARY KEY,
    uid     TEXT NOT NULL UNIQUE,
    name    TEXT NOT NULL DEFAULT '',
    mail    TEXT NOT NULL DEFAULT '',
    purpose TEXT NOT NULL,
    created REAL NOT NULL
);
INSERT INTO "requests" VALUES('글 1','글 1','글 1','글 1','글 1',1.5);
INSERT INTO "requests" VALUES('글 2','글 2','글 2','글 2','글 2',2.5);
INSERT INTO "requests" VALUES('글 3','글 3','글 3','글 3','글 3',3.5);
COMMIT;
PRAGMA user_version = 1;
