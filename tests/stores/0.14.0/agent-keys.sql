BEGIN TRANSACTION;
CREATE TABLE api_keys (
    uid         TEXT NOT NULL,
    provider    TEXT NOT NULL,
    label       TEXT NOT NULL,
    epk         BLOB NOT NULL,
    nonce       BLOB NOT NULL,
    ct          BLOB NOT NULL,
    fingerprint TEXT NOT NULL,
    created     REAL NOT NULL,
    last_used   REAL,
    status      TEXT NOT NULL DEFAULT 'ok',
    format      TEXT NOT NULL DEFAULT '',
    base_url    TEXT NOT NULL DEFAULT '',
    models      TEXT NOT NULL DEFAULT '[]',
    model_info  TEXT NOT NULL DEFAULT '{}', listed REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (uid, provider, label)
);
INSERT INTO "api_keys" VALUES('글 1','글 1','글 1',X'01',X'01',X'01','글 1',1.5,1.5,'글 1','글 1','글 1','글 1','글 1',1.5);
INSERT INTO "api_keys" VALUES('글 2','글 2','글 2',X'02',X'02',X'02','글 2',2.5,2.5,'글 2','글 2','글 2','글 2','글 2',2.5);
INSERT INTO "api_keys" VALUES('글 3','글 3','글 3',X'03',X'03',X'03','글 3',3.5,3.5,'글 3','글 3','글 3','글 3','글 3',3.5);
COMMIT;
