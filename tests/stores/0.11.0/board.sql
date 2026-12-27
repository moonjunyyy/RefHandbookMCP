BEGIN TRANSACTION;
CREATE TABLE notices (
  id TEXT PRIMARY KEY, title TEXT NOT NULL, body TEXT NOT NULL, author TEXT NOT NULL,
  pinned INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL, updated REAL NOT NULL);
INSERT INTO "notices" VALUES('글 1','글 1','글 1','글 1',1,1.5,1.5);
INSERT INTO "notices" VALUES('글 2','글 2','글 2','글 2',2,2.5,2.5);
INSERT INTO "notices" VALUES('글 3','글 3','글 3','글 3',3,3.5,3.5);
CREATE TABLE shares (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, author TEXT NOT NULL,
  title TEXT NOT NULL, about TEXT NOT NULL DEFAULT '', payload TEXT NOT NULL,
  version INTEGER NOT NULL DEFAULT 1, imports INTEGER NOT NULL DEFAULT 0,
  created REAL NOT NULL, updated REAL NOT NULL, hidden_by TEXT, hidden_why TEXT,
  UNIQUE (kind, author, name));
INSERT INTO "shares" VALUES('글 1','글 1','글 1','글 1','글 1','글 1','글 1',1,1,1.5,1.5,'글 1','글 1');
INSERT INTO "shares" VALUES('글 2','글 2','글 2','글 2','글 2','글 2','글 2',2,2,2.5,2.5,'글 2','글 2');
INSERT INTO "shares" VALUES('글 3','글 3','글 3','글 3','글 3','글 3','글 3',3,3,3.5,3.5,'글 3','글 3');
COMMIT;
