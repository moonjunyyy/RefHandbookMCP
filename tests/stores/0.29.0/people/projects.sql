BEGIN TRANSACTION;
CREATE TABLE bases (
    cn   TEXT PRIMARY KEY,
    keys TEXT NOT NULL
);
CREATE TABLE deleted (
    cn      TEXT NOT NULL,
    gid     INTEGER NOT NULL,
    deleted REAL NOT NULL,
    by      TEXT NOT NULL,
    members TEXT NOT NULL DEFAULT ''
);
CREATE TABLE grants (
    cn   TEXT NOT NULL,
    uid  TEXT NOT NULL,
    role TEXT NOT NULL,
    PRIMARY KEY (cn, uid, role)
);
INSERT INTO "grants" VALUES('atlas','sora','0743d0d2');
CREATE TABLE invites (
    id         TEXT PRIMARY KEY,
    cn         TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    note       TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL,
    created    REAL NOT NULL,
    expires    REAL NOT NULL
);
INSERT INTO "invites" VALUES('Ox920_ynWs0u','garden','e7687a1e3f94c13003b02aec3830394df13ed4fc0fb796d7e0b25b3fd780fc7b','아직 안 쓴 것','sora',1.79852347056936883e+09,1.79912827056936883e+09);
CREATE TABLE owners (
    cn  TEXT NOT NULL,
    uid TEXT NOT NULL,
    PRIMARY KEY (cn, uid)
);
INSERT INTO "owners" VALUES('atlas','mina');
INSERT INTO "owners" VALUES('garden','sora');
INSERT INTO "owners" VALUES('oldlab','theo');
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
INSERT INTO "projects" VALUES('atlas','지도 연구','함께 그리는 지도','request',1,1.79852347001356983e+09,'mina',0.0);
INSERT INTO "projects" VALUES('garden','텃밭','','invite',0,1.79852347041954302e+09,'sora',0.0);
INSERT INTO "projects" VALUES('oldlab','옛 실험실','끝난 일','open',1,1.79852347061822414e+09,'theo',1.79852347065635633e+09);
CREATE TABLE requests (
    id      TEXT PRIMARY KEY,
    cn      TEXT NOT NULL,
    uid     TEXT NOT NULL,
    note    TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL,
    UNIQUE (cn, uid)
);
INSERT INTO "requests" VALUES('COzdfnijaSDo','atlas','hana','아직 답이 없음',1.7985234703048563e+09);
CREATE TABLE roles (
    cn    TEXT NOT NULL,
    id    TEXT NOT NULL,
    title TEXT NOT NULL,
    keys  TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (cn, id)
);
INSERT INTO "roles" VALUES('atlas','0743d0d2','일정 맡은이','event.assign,task.assign');
COMMIT;
PRAGMA user_version = 1;
