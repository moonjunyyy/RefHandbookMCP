BEGIN TRANSACTION;
CREATE TABLE storage (
    uid     TEXT PRIMARY KEY,
    since   REAL NOT NULL
);
INSERT INTO "storage" VALUES('글 1',1.5);
INSERT INTO "storage" VALUES('글 2',2.5);
INSERT INTO "storage" VALUES('글 3',3.5);
CREATE TABLE vaults (
    id      TEXT PRIMARY KEY,
    uid     TEXT NOT NULL,
    name    TEXT NOT NULL,
    path    TEXT NOT NULL,
    created REAL NOT NULL,
    UNIQUE (uid, path)
);
INSERT INTO "vaults" VALUES('글 1','글 1','글 1','글 1',1.5);
INSERT INTO "vaults" VALUES('글 2','글 2','글 2','글 2',2.5);
INSERT INTO "vaults" VALUES('글 3','글 3','글 3','글 3',3.5);
COMMIT;
