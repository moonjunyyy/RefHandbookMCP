BEGIN TRANSACTION;
CREATE TABLE store (
    app     TEXT NOT NULL,
    uid     TEXT NOT NULL,
    key     TEXT NOT NULL,
    value   TEXT NOT NULL,
    updated REAL NOT NULL,
    PRIMARY KEY (app, uid, key)
);
INSERT INTO "store" VALUES('글 1','글 1','글 1','글 1',1.5);
INSERT INTO "store" VALUES('글 2','글 2','글 2','글 2',2.5);
INSERT INTO "store" VALUES('글 3','글 3','글 3','글 3',3.5);
COMMIT;
PRAGMA user_version = 1;
