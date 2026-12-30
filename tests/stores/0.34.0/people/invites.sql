BEGIN TRANSACTION;
CREATE TABLE invites (
    id         TEXT PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    note       TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL,
    created    REAL NOT NULL,
    expires    REAL NOT NULL
);
INSERT INTO "invites" VALUES('al8WbyuQc8PP','efcff775610caa7b6b599fc647b5257f1101efaa07d08bb6845bd21f05828005','아직 안 온 사람','mina',1798523467.9836488,1799128267.9836488);
COMMIT;
PRAGMA user_version = 1;
