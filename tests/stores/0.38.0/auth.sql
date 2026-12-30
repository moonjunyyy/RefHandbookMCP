BEGIN TRANSACTION;
CREATE TABLE clients (client_id TEXT PRIMARY KEY, info TEXT NOT NULL, created REAL NOT NULL,
                                    signed_in INTEGER NOT NULL DEFAULT 0);
INSERT INTO "clients" VALUES('글 1','글 1',1.5,1);
INSERT INTO "clients" VALUES('글 2','글 2',2.5,2);
INSERT INTO "clients" VALUES('글 3','글 3',3.5,3);
CREATE TABLE codes   (hash TEXT PRIMARY KEY, data TEXT NOT NULL, expires REAL NOT NULL,
                                    auth_time REAL NOT NULL);
INSERT INTO "codes" VALUES('글 1','글 1',1.5,1.5);
INSERT INTO "codes" VALUES('글 2','글 2',2.5,2.5);
INSERT INTO "codes" VALUES('글 3','글 3',3.5,3.5);
CREATE TABLE pending (id TEXT PRIMARY KEY, client_id TEXT NOT NULL, params TEXT NOT NULL,
                                    expires REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0);
INSERT INTO "pending" VALUES('글 1','글 1','글 1',1.5,1);
INSERT INTO "pending" VALUES('글 2','글 2','글 2',2.5,2);
INSERT INTO "pending" VALUES('글 3','글 3','글 3',3.5,3);
CREATE TABLE tokens  (hash TEXT PRIMARY KEY, kind TEXT NOT NULL, client_id TEXT NOT NULL,
                                    subject TEXT NOT NULL, scopes TEXT NOT NULL, resource TEXT,
                                    expires INTEGER NOT NULL, family TEXT NOT NULL, auth_time REAL NOT NULL,
                                    pair TEXT);
INSERT INTO "tokens" VALUES('글 1','글 1','글 1','글 1','글 1','글 1',1,'글 1',1.5,'글 1');
INSERT INTO "tokens" VALUES('글 2','글 2','글 2','글 2','글 2','글 2',2,'글 2',2.5,'글 2');
INSERT INTO "tokens" VALUES('글 3','글 3','글 3','글 3','글 3','글 3',3,'글 3',3.5,'글 3');
CREATE INDEX tokens_family ON tokens(family);
CREATE INDEX tokens_pair ON tokens(pair);
COMMIT;
PRAGMA user_version = 1;
