BEGIN TRANSACTION;
CREATE TABLE apps (id TEXT PRIMARY KEY, author TEXT NOT NULL, created REAL NOT NULL);
INSERT INTO "apps" VALUES('lablog','theo',1798520995.805);
CREATE TABLE files (
  app TEXT NOT NULL, n INTEGER NOT NULL, path TEXT NOT NULL, sha TEXT NOT NULL, bytes BLOB NOT NULL,
  PRIMARY KEY (app, n, path), FOREIGN KEY (app, n) REFERENCES versions(app, n) ON DELETE CASCADE);
INSERT INTO "files" VALUES('lablog',1,'app.js','d0d1f44c2c9f745fb7a5fd6f3b31f778f12fbdc77b850e379ec3c17a2caea10e',X'6578706F72742064656661756C7420686F7374203D3E20686F73742E617070656E64282768656C6C6F2729');
CREATE TABLE versions (
  app TEXT NOT NULL REFERENCES apps(id) ON DELETE CASCADE, n INTEGER NOT NULL, state TEXT NOT NULL,
  declaration TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', created REAL NOT NULL, offered REAL,
  decided REAL, decided_by TEXT, why TEXT NOT NULL DEFAULT '', PRIMARY KEY (app, n));
INSERT INTO "versions" VALUES('lablog',1,'on','
id = "lablog"
icon = "🧪"
tags = ["연구"]
module = "app.js"
storage = true

[ko]
title = "실험 일지"
description = "오늘 한 실험을 한 줄씩"

[en]
title = "Lab log"
','처음 내 봅니다',1798520995.805,1798520995.832,1798520995.861,'mina','');
COMMIT;
PRAGMA user_version = 1;
