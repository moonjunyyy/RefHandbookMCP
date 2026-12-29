BEGIN TRANSACTION;
CREATE TABLE requests (
    id      TEXT PRIMARY KEY,
    uid     TEXT NOT NULL UNIQUE,
    name    TEXT NOT NULL DEFAULT '',
    mail    TEXT NOT NULL DEFAULT '',
    purpose TEXT NOT NULL,
    created REAL NOT NULL
);
INSERT INTO "requests" VALUES('mg3orY3pUYDo4a1f','yuna','이유나','','다음 달부터',1.79852097873070168e+09);
COMMIT;
PRAGMA user_version = 1;
