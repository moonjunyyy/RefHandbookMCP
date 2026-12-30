BEGIN TRANSACTION;
CREATE TABLE requests (
    id      TEXT PRIMARY KEY,
    uid     TEXT NOT NULL UNIQUE,
    name    TEXT NOT NULL DEFAULT '',
    mail    TEXT NOT NULL DEFAULT '',
    purpose TEXT NOT NULL,
    created REAL NOT NULL
);
INSERT INTO "requests" VALUES('iS3u6ojF8Kd8gjxt','yuna','이유나','','다음 달부터',1798523468.0809679);
COMMIT;
PRAGMA user_version = 1;
