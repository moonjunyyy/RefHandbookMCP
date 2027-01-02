BEGIN TRANSACTION;
CREATE TABLE bases (
    cn   TEXT PRIMARY KEY,
    keys TEXT NOT NULL
);
INSERT INTO "bases" VALUES('글 1','글 1');
INSERT INTO "bases" VALUES('글 2','글 2');
INSERT INTO "bases" VALUES('글 3','글 3');
CREATE TABLE deleted (
    cn      TEXT NOT NULL,
    gid     INTEGER NOT NULL,
    deleted REAL NOT NULL,
    by      TEXT NOT NULL,
    members TEXT NOT NULL DEFAULT ''
);
INSERT INTO "deleted" VALUES('글 1',1,1.5,'글 1','글 1');
INSERT INTO "deleted" VALUES('글 2',2,2.5,'글 2','글 2');
INSERT INTO "deleted" VALUES('글 3',3,3.5,'글 3','글 3');
CREATE TABLE grants (
    cn   TEXT NOT NULL,
    uid  TEXT NOT NULL,
    role TEXT NOT NULL,
    PRIMARY KEY (cn, uid, role)
);
INSERT INTO "grants" VALUES('글 1','글 1','글 1');
INSERT INTO "grants" VALUES('글 2','글 2','글 2');
INSERT INTO "grants" VALUES('글 3','글 3','글 3');
CREATE TABLE invites (
    id         TEXT PRIMARY KEY,
    cn         TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    note       TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL,
    created    REAL NOT NULL,
    expires    REAL NOT NULL
);
INSERT INTO "invites" VALUES('글 1','글 1','글 1','글 1','글 1',1.5,1.5);
INSERT INTO "invites" VALUES('글 2','글 2','글 2','글 2','글 2',2.5,2.5);
INSERT INTO "invites" VALUES('글 3','글 3','글 3','글 3','글 3',3.5,3.5);
CREATE TABLE owners (
    cn  TEXT NOT NULL,
    uid TEXT NOT NULL,
    PRIMARY KEY (cn, uid)
);
INSERT INTO "owners" VALUES('글 1','글 1');
INSERT INTO "owners" VALUES('글 2','글 2');
INSERT INTO "owners" VALUES('글 3','글 3');
CREATE TABLE projects (
    cn          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    join_policy TEXT NOT NULL DEFAULT 'request',
    listed      INTEGER NOT NULL DEFAULT 1,
    created     REAL NOT NULL,
    created_by  TEXT NOT NULL,
    archived    REAL NOT NULL DEFAULT 0
);
INSERT INTO "projects" VALUES('글 1','글 1','글 1','글 1',1,1.5,'글 1',1.5);
INSERT INTO "projects" VALUES('글 2','글 2','글 2','글 2',2,2.5,'글 2',2.5);
INSERT INTO "projects" VALUES('글 3','글 3','글 3','글 3',3,3.5,'글 3',3.5);
CREATE TABLE requests (
    id      TEXT PRIMARY KEY,
    cn      TEXT NOT NULL,
    uid     TEXT NOT NULL,
    note    TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL,
    UNIQUE (cn, uid)
);
INSERT INTO "requests" VALUES('글 1','글 1','글 1','글 1',1.5);
INSERT INTO "requests" VALUES('글 2','글 2','글 2','글 2',2.5);
INSERT INTO "requests" VALUES('글 3','글 3','글 3','글 3',3.5);
CREATE TABLE roles (
    cn    TEXT NOT NULL,
    id    TEXT NOT NULL,
    title TEXT NOT NULL,
    keys  TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (cn, id)
);
INSERT INTO "roles" VALUES('글 1','글 1','글 1','글 1');
INSERT INTO "roles" VALUES('글 2','글 2','글 2','글 2');
INSERT INTO "roles" VALUES('글 3','글 3','글 3','글 3');
COMMIT;
PRAGMA user_version = 1;
