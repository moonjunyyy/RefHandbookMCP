BEGIN TRANSACTION;
CREATE TABLE blobs (sha TEXT PRIMARY KEY, size INTEGER NOT NULL, data BLOB NOT NULL);
INSERT INTO "blobs" VALUES('글 1',1,X'01');
INSERT INTO "blobs" VALUES('글 2',2,X'02');
INSERT INTO "blobs" VALUES('글 3',3,X'03');
CREATE TABLE blogs (
  owner TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, title TEXT NOT NULL, about TEXT NOT NULL DEFAULT '',
  dress TEXT NOT NULL DEFAULT '{}', created REAL NOT NULL, updated REAL NOT NULL);
INSERT INTO "blogs" VALUES('글 1','글 1','글 1','글 1','글 1',1.5,1.5);
INSERT INTO "blogs" VALUES('글 2','글 2','글 2','글 2','글 2',2.5,2.5);
INSERT INTO "blogs" VALUES('글 3','글 3','글 3','글 3','글 3',3.5,3.5);
CREATE TABLE files (
  post TEXT NOT NULL REFERENCES posts(id) ON DELETE CASCADE, name TEXT NOT NULL, sha TEXT NOT NULL, PRIMARY KEY (post, name));
INSERT INTO "files" VALUES('글 1','글 1','글 1');
INSERT INTO "files" VALUES('글 2','글 2','글 2');
INSERT INTO "files" VALUES('글 3','글 3','글 3');
CREATE TABLE given (name TEXT PRIMARY KEY, at REAL NOT NULL);
INSERT INTO "given" VALUES('글 1',1.5);
INSERT INTO "given" VALUES('글 2',2.5);
INSERT INTO "given" VALUES('글 3',3.5);
CREATE TABLE moved (slug TEXT PRIMARY KEY, post TEXT NOT NULL REFERENCES posts(id) ON DELETE CASCADE);
INSERT INTO "moved" VALUES('글 1','글 1');
INSERT INTO "moved" VALUES('글 2','글 2');
INSERT INTO "moved" VALUES('글 3','글 3');
CREATE TABLE named (name TEXT PRIMARY KEY, owner TEXT NOT NULL);
INSERT INTO "named" VALUES('글 1','글 1');
INSERT INTO "named" VALUES('글 2','글 2');
INSERT INTO "named" VALUES('글 3','글 3');
CREATE TABLE posts (
  id TEXT PRIMARY KEY, slug TEXT NOT NULL UNIQUE, author TEXT NOT NULL DEFAULT '', title TEXT NOT NULL,
  summary TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '[]', lang TEXT NOT NULL DEFAULT 'ko',
  body TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1, created REAL NOT NULL, updated REAL NOT NULL,
  shown TEXT, path TEXT NOT NULL DEFAULT '', blocked TEXT NOT NULL DEFAULT '');
INSERT INTO "posts" VALUES('글 1','글 1','글 1','글 1','글 1','글 1','글 1','글 1',1,1.5,1.5,'글 1','글 1','글 1');
INSERT INTO "posts" VALUES('글 2','글 2','글 2','글 2','글 2','글 2','글 2','글 2',2,2.5,2.5,'글 2','글 2','글 2');
INSERT INTO "posts" VALUES('글 3','글 3','글 3','글 3','글 3','글 3','글 3','글 3',3,3.5,3.5,'글 3','글 3','글 3');
CREATE TABLE went (
  owner TEXT NOT NULL, path TEXT NOT NULL, post TEXT NOT NULL REFERENCES posts(id) ON DELETE CASCADE, PRIMARY KEY (owner, path));
INSERT INTO "went" VALUES('글 1','글 1','글 1');
INSERT INTO "went" VALUES('글 2','글 2','글 2');
INSERT INTO "went" VALUES('글 3','글 3','글 3');
CREATE INDEX posts_author ON posts(author);
COMMIT;
PRAGMA user_version = 3;
