BEGIN TRANSACTION;
CREATE TABLE apps (id TEXT PRIMARY KEY, author TEXT NOT NULL, created REAL NOT NULL);
INSERT INTO "apps" VALUES('글 1','글 1',1.5);
INSERT INTO "apps" VALUES('글 2','글 2',2.5);
INSERT INTO "apps" VALUES('글 3','글 3',3.5);
CREATE TABLE files (
  app TEXT NOT NULL, n INTEGER NOT NULL, path TEXT NOT NULL, sha TEXT NOT NULL, bytes BLOB NOT NULL,
  PRIMARY KEY (app, n, path), FOREIGN KEY (app, n) REFERENCES versions(app, n) ON DELETE CASCADE);
INSERT INTO "files" VALUES('글 1',1,'글 1','글 1',X'01');
INSERT INTO "files" VALUES('글 2',2,'글 2','글 2',X'02');
INSERT INTO "files" VALUES('글 3',3,'글 3','글 3',X'03');
CREATE TABLE versions (
  app TEXT NOT NULL REFERENCES apps(id) ON DELETE CASCADE, n INTEGER NOT NULL, state TEXT NOT NULL,
  declaration TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', created REAL NOT NULL, offered REAL,
  decided REAL, decided_by TEXT, why TEXT NOT NULL DEFAULT '', PRIMARY KEY (app, n));
INSERT INTO "versions" VALUES('글 1',1,'글 1','글 1','글 1',1.5,1.5,1.5,'글 1','글 1');
INSERT INTO "versions" VALUES('글 2',2,'글 2','글 2','글 2',2.5,2.5,2.5,'글 2','글 2');
INSERT INTO "versions" VALUES('글 3',3,'글 3','글 3','글 3',3.5,3.5,3.5,'글 3','글 3');
COMMIT;
PRAGMA user_version = 1;
