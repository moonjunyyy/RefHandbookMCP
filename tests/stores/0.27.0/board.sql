BEGIN TRANSACTION;
CREATE TABLE notices (
  id TEXT PRIMARY KEY, title TEXT NOT NULL, body TEXT NOT NULL, author TEXT NOT NULL,
  pinned INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL, updated REAL NOT NULL, release TEXT NOT NULL DEFAULT '');
INSERT INTO "notices" VALUES('글 1','글 1','글 1','글 1',1,1.5,1.5,'글 1');
INSERT INTO "notices" VALUES('글 2','글 2','글 2','글 2',2,2.5,2.5,'글 2');
INSERT INTO "notices" VALUES('글 3','글 3','글 3','글 3',3,3.5,3.5,'글 3');
CREATE TABLE releases_passed (version TEXT PRIMARY KEY, by TEXT NOT NULL, at REAL NOT NULL);
INSERT INTO "releases_passed" VALUES('글 1','글 1',1.5);
INSERT INTO "releases_passed" VALUES('글 2','글 2',2.5);
INSERT INTO "releases_passed" VALUES('글 3','글 3',3.5);
CREATE TABLE report_by (
  report TEXT NOT NULL REFERENCES reports(id) ON DELETE CASCADE, uid TEXT NOT NULL, n INTEGER NOT NULL DEFAULT 1,
  last REAL NOT NULL, PRIMARY KEY (report, uid));
INSERT INTO "report_by" VALUES('글 1','글 1',1,1.5);
INSERT INTO "report_by" VALUES('글 2','글 2',2,2.5);
INSERT INTO "report_by" VALUES('글 3','글 3',3,3.5);
CREATE TABLE reports (
  id TEXT PRIMARY KEY, source TEXT NOT NULL, key TEXT NOT NULL, text TEXT NOT NULL, at TEXT NOT NULL DEFAULT '',
  state TEXT NOT NULL DEFAULT 'open', answer TEXT NOT NULL DEFAULT '', answered_by TEXT, answered REAL,
  version TEXT NOT NULL DEFAULT '', n INTEGER NOT NULL DEFAULT 1, first REAL NOT NULL, last REAL NOT NULL);
INSERT INTO "reports" VALUES('글 1','글 1','글 1','글 1','글 1','글 1','글 1','글 1',1.5,'글 1',1,1.5,1.5);
INSERT INTO "reports" VALUES('글 2','글 2','글 2','글 2','글 2','글 2','글 2','글 2',2.5,'글 2',2,2.5,2.5);
INSERT INTO "reports" VALUES('글 3','글 3','글 3','글 3','글 3','글 3','글 3','글 3',3.5,'글 3',3,3.5,3.5);
CREATE TABLE shares (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, author TEXT NOT NULL,
  title TEXT NOT NULL, about TEXT NOT NULL DEFAULT '', payload TEXT NOT NULL,
  version INTEGER NOT NULL DEFAULT 1, imports INTEGER NOT NULL DEFAULT 0,
  created REAL NOT NULL, updated REAL NOT NULL, hidden_by TEXT, hidden_why TEXT,
  UNIQUE (kind, author, name));
INSERT INTO "shares" VALUES('글 1','글 1','글 1','글 1','글 1','글 1','글 1',1,1,1.5,1.5,'글 1','글 1');
INSERT INTO "shares" VALUES('글 2','글 2','글 2','글 2','글 2','글 2','글 2',2,2,2.5,2.5,'글 2','글 2');
INSERT INTO "shares" VALUES('글 3','글 3','글 3','글 3','글 3','글 3','글 3',3,3,3.5,3.5,'글 3','글 3');
CREATE INDEX reports_key ON reports (key, state);
COMMIT;
PRAGMA user_version = 2;
