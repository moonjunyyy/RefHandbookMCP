BEGIN TRANSACTION;
CREATE TABLE challenges (nonce TEXT PRIMARY KEY, device TEXT NOT NULL, expires REAL NOT NULL);
INSERT INTO "challenges" VALUES('글 1','글 1',1.5);
INSERT INTO "challenges" VALUES('글 2','글 2',2.5);
INSERT INTO "challenges" VALUES('글 3','글 3',3.5);
CREATE TABLE devices (id TEXT PRIMARY KEY, uid TEXT NOT NULL, label TEXT NOT NULL, jwk TEXT NOT NULL,
                                    thumb TEXT NOT NULL, mac TEXT NOT NULL, prev TEXT NOT NULL DEFAULT '',
                                    created REAL NOT NULL, used REAL NOT NULL, until REAL NOT NULL, ended REAL);
INSERT INTO "devices" VALUES('글 1','글 1','글 1','글 1','글 1','글 1','글 1',1.5,1.5,1.5,1.5);
INSERT INTO "devices" VALUES('글 2','글 2','글 2','글 2','글 2','글 2','글 2',2.5,2.5,2.5,2.5);
INSERT INTO "devices" VALUES('글 3','글 3','글 3','글 3','글 3','글 3','글 3',3.5,3.5,3.5,3.5);
CREATE INDEX devices_uid ON devices (uid);
COMMIT;
PRAGMA user_version = 1;
