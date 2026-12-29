BEGIN TRANSACTION;
CREATE TABLE invites (
    id         TEXT PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    note       TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL,
    created    REAL NOT NULL,
    expires    REAL NOT NULL
);
INSERT INTO "invites" VALUES('글 1','글 1','글 1','글 1',1.5,1.5);
INSERT INTO "invites" VALUES('글 2','글 2','글 2','글 2',2.5,2.5);
INSERT INTO "invites" VALUES('글 3','글 3','글 3','글 3',3.5,3.5);
COMMIT;
PRAGMA user_version = 1;
