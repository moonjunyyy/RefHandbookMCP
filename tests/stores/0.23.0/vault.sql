BEGIN TRANSACTION;
CREATE TABLE libraries (
    id      TEXT PRIMARY KEY,
    uid     TEXT NOT NULL,
    name    TEXT NOT NULL,
    place   TEXT NOT NULL,
    path    TEXT NOT NULL,
    inbox   TEXT NOT NULL,
    leave   TEXT NOT NULL,
    policy  TEXT NOT NULL,
    trial   TEXT NOT NULL,
    by      TEXT NOT NULL,
    created REAL NOT NULL,
    UNIQUE (uid, place, path)
);
INSERT INTO "libraries" VALUES('글 1','글 1','글 1','글 1','글 1','글 1','글 1','글 1','글 1','글 1',1.5);
INSERT INTO "libraries" VALUES('글 2','글 2','글 2','글 2','글 2','글 2','글 2','글 2','글 2','글 2',2.5);
INSERT INTO "libraries" VALUES('글 3','글 3','글 3','글 3','글 3','글 3','글 3','글 3','글 3','글 3',3.5);
CREATE TABLE photo_moves (
    library TEXT NOT NULL,
    batch   TEXT NOT NULL,
    uid     TEXT NOT NULL,
    at      REAL NOT NULL,
    src     TEXT NOT NULL,
    dst     TEXT NOT NULL,
    undone  INTEGER NOT NULL
);
INSERT INTO "photo_moves" VALUES('글 1','글 1','글 1',1.5,'글 1','글 1',1);
INSERT INTO "photo_moves" VALUES('글 2','글 2','글 2',2.5,'글 2','글 2',2);
INSERT INTO "photo_moves" VALUES('글 3','글 3','글 3',3.5,'글 3','글 3',3);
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
CREATE INDEX photo_moves_library ON photo_moves(library, at);
COMMIT;
