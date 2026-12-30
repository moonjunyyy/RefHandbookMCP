BEGIN TRANSACTION;
CREATE TABLE notices (
  id TEXT PRIMARY KEY, title TEXT NOT NULL, body TEXT NOT NULL, author TEXT NOT NULL,
  pinned INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL, updated REAL NOT NULL, release TEXT NOT NULL DEFAULT '');
INSERT INTO "notices" VALUES('b539fafd919e','금요일 저녁에 잠깐 멈춥니다','**20분**쯤입니다.','mina',1,1798523484.209,1798523484.209,'');
INSERT INTO "notices" VALUES('75cf053d708a','지난 공지','끝났습니다.','mina',0,1798523484.218,1798523484.218,'');
CREATE TABLE releases_passed (version TEXT PRIMARY KEY, by TEXT NOT NULL, at REAL NOT NULL);
CREATE TABLE report_by (
  report TEXT NOT NULL REFERENCES reports(id) ON DELETE CASCADE, uid TEXT NOT NULL, n INTEGER NOT NULL DEFAULT 1,
  last REAL NOT NULL, PRIMARY KEY (report, uid));
INSERT INTO "report_by" VALUES('24f46d9f68b4','jun',1,1.79852348422593069e+09);
INSERT INTO "report_by" VALUES('d90acb8177ee','sora',1,1.79852348423476767e+09);
CREATE TABLE reports (
  id TEXT PRIMARY KEY, source TEXT NOT NULL, key TEXT NOT NULL, text TEXT NOT NULL, at TEXT NOT NULL DEFAULT '',
  state TEXT NOT NULL DEFAULT 'open', answer TEXT NOT NULL DEFAULT '', answered_by TEXT, answered REAL,
  version TEXT NOT NULL DEFAULT '', n INTEGER NOT NULL DEFAULT 1, first REAL NOT NULL, last REAL NOT NULL);
INSERT INTO "reports" VALUES('24f46d9f68b4','person','said:/calendar:달력에서 주를 넘기면 깜빡입니다','달력에서 주를 넘기면 깜빡입니다','/calendar','done','','mina',1.79852348425241303e+09,'0.22.0',1,1.79852348422593069e+09,1.79852348422593069e+09);
INSERT INTO "reports" VALUES('d90acb8177ee','person','said:/photos:사진이 옆으로 누워 있어요','사진이 옆으로 누워 있어요','/photos','open','',NULL,NULL,'0.22.0',1,1.79852348423476767e+09,1.79852348423476767e+09);
CREATE TABLE shares (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, author TEXT NOT NULL,
  title TEXT NOT NULL, about TEXT NOT NULL DEFAULT '', payload TEXT NOT NULL,
  version INTEGER NOT NULL DEFAULT 1, imports INTEGER NOT NULL DEFAULT 0,
  created REAL NOT NULL, updated REAL NOT NULL, hidden_by TEXT, hidden_why TEXT,
  UNIQUE (kind, author, name));
CREATE INDEX reports_key ON reports (key, state);
COMMIT;
PRAGMA user_version = 2;
