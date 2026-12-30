BEGIN TRANSACTION;
CREATE TABLE libraries (
    id      TEXT PRIMARY KEY,
    uid     TEXT NOT NULL,
    name    TEXT NOT NULL,
    place   TEXT NOT NULL,
    path    TEXT NOT NULL,
    inbox   TEXT NOT NULL,
    leave   TEXT NOT NULL,
    policy  TEXT NOT NULL,
    trial   TEXT NOT NULL,
    by      TEXT NOT NULL,
    created REAL NOT NULL, books TEXT NOT NULL DEFAULT '[]',
    UNIQUE (uid, place, path)
);
INSERT INTO "libraries" VALUES('dac7336b53','mina','우리 사진','/data/mina','사진','[""]','["20240406_벚꽃", "20240501_제주", "20240712_지리산"]','{"start": "pdf", "blocks": [{"id": "w", "kind": "weigh", "among": "{folder}", "rules": [{"kind": "near", "on": true, "how": "some", "if": {"any": false, "of": []}, "by": "look", "within": "0.0"}], "level": "0.5", "then": "i", "unsure": "m"}, {"id": "i", "kind": "folder", "to": "{picked}/{yyyy}-{mm}", "then": ""}, {"id": "m", "kind": "folder", "to": "{folder}/{yyyy}-{mm}", "then": ""}, {"id": "pdf", "kind": "ask", "if": {"any": false, "of": [{"field": "name", "op": "ends", "value": ".pdf"}]}, "yes": "", "no": "w"}]}','{}','mina',1.7985234812668333e+09,'[]');
INSERT INTO "libraries" VALUES('f878521c15','@atlas','답사','/project/atlas','답사 사진','[""]','[]','{"start": "a", "blocks": [{"id": "a", "kind": "ask", "if": {"any": true, "of": [{"field": "name", "op": "has", "value": "{{원본}}"}, {"field": "name", "op": "like", "value": "{*}.jpg"}]}, "yes": "put", "no": "b"}, {"id": "b", "kind": "ask", "if": {"any": false, "of": [{"field": "name", "op": "re", "value": "^(?P<기기>[a-z]+)_\\{기기\\}_(\\d{4})"}]}, "yes": "by", "no": "w"}, {"id": "put", "kind": "folder", "to": "원본/{yyyy}", "then": "w"}, {"id": "by", "kind": "folder", "to": "기기/{기기}/{2}", "then": ""}, {"among": "", "then": "", "id": "w", "kind": "weigh", "rules": [{"kind": "dated", "on": true, "how": "must", "if": {"any": false, "of": []}, "same": "day", "slack": "0:1"}, {"kind": "near", "on": true, "how": "some", "if": {"any": false, "of": [{"field": "name", "op": "starts", "value": "{"}]}, "by": "look", "within": "0.0"}], "level": "0", "unsure": ""}], "unled": "{\"start\": \"a\", \"blocks\": [{\"id\": \"a\", \"kind\": \"ask\", \"if\": {\"any\": true, \"of\": [{\"field\": \"name\", \"op\": \"has\", \"value\": \"{{원본}}\"}, {\"field\": \"name\", \"op\": \"like\", \"value\": \"{*}.jpg\"}]}, \"yes\": \"put\", \"no\": \"b\"}, {\"id\": \"b\", \"kind\": \"ask\", \"if\": {\"any\": false, \"of\": [{\"field\": \"name\", \"op\": \"re\", \"value\": \"^(?P<기기>[a-z]+)_\\\\{기기\\\\}_(\\\\d{4})\"}]}, \"yes\": \"by\", \"no\": \"w\"}, {\"id\": \"put\", \"kind\": \"folder\", \"to\": \"원본/{yyyy}\", \"then\": \"w\"}, {\"id\": \"by\", \"kind\": \"folder\", \"to\": \"기기/{기기}/{2}\", \"then\": \"\"}, {\"id\": \"w\", \"kind\": \"weigh\", \"rules\": [{\"kind\": \"dated\", \"on\": true, \"how\": \"must\", \"if\": {\"any\": false, \"of\": []}, \"same\": \"day\", \"slack\": \"0:1\"}, {\"kind\": \"near\", \"on\": true, \"how\": \"some\", \"if\": {\"any\": false, \"of\": [{\"field\": \"name\", \"op\": \"starts\", \"value\": \"{\"}]}, \"by\": \"look\", \"within\": \"0.0\"}], \"level\": \"0\", \"unsure\": \"\"}]}"}','{}','mina',1.79852348241422033e+09,'[]');
INSERT INTO "libraries" VALUES('c20deee49c','sora','책장','/data/sora','책장','[""]','[]','{"start": "a", "blocks": [{"id": "a", "kind": "ask", "if": {"any": false, "of": [{"field": "name", "op": "re", "value": "^(?P<제목>.+?)\\s*(\\d+)권"}, {"field": "name", "op": "hasnt", "value": "{{원본}}"}]}, "yes": "ten", "no": "rest"}, {"id": "ten", "kind": "make", "name": "묶음", "how": "sum", "text": "", "find": "", "with": "", "sum": "({2} - 1) // 10 * 10 + 1", "then": "first"}, {"id": "first", "kind": "ask", "if": {"any": false, "of": [{"field": "value", "op": "same", "what": "묶음", "value": "1"}]}, "yes": "one", "no": "many"}, {"id": "one", "kind": "folder", "to": "만화/{제목}", "then": ""}, {"id": "many", "kind": "folder", "to": "만화/{제목}/{묶음:3}", "then": ""}, {"id": "rest", "kind": "folder", "to": "그 밖/{yyyy}", "then": ""}, {"id": "loose", "kind": "make", "name": "안_쓰는_것", "how": "replace", "text": "{제목}", "find": "\\s+", "with": "", "sum": "", "then": "rest"}]}','{"n": 0}','sora',1.79852348345451879e+09,'["만화", "스캔"]');
INSERT INTO "libraries" VALUES('2a631c7f60','sora','여러 가지','/data/sora','여러 가지','[""]','[]','{"start": "b1", "blocks": [{"among": "", "then": "", "id": "b1", "kind": "weigh", "rules": [{"kind": "near", "on": true, "how": "some", "if": {"any": false, "of": []}, "by": "look", "within": "0.0"}, {"kind": "near", "on": true, "how": "some", "if": {"any": false, "of": []}, "by": "time", "within": "10800.0"}], "level": "0", "unsure": ""}], "unled": "{\"start\": \"b1\", \"blocks\": [{\"id\": \"b1\", \"kind\": \"weigh\", \"rules\": [{\"kind\": \"near\", \"on\": true, \"how\": \"some\", \"if\": {\"any\": false, \"of\": []}, \"by\": \"look\", \"within\": \"0.0\"}, {\"kind\": \"near\", \"on\": true, \"how\": \"some\", \"if\": {\"any\": false, \"of\": []}, \"by\": \"time\", \"within\": \"10800.0\"}], \"level\": \"0\", \"unsure\": \"\"}]}"}','{}','sora',1.79855385043453645e+09,'[]');
INSERT INTO "libraries" VALUES('31e5cd5be6','sora','봄','/data/sora','철마다/봄','[""]','[]','{"start": "b1", "blocks": [{"id": "b1", "kind": "weigh", "among": "", "rules": [{"kind": "near", "on": true, "how": "some", "if": {"any": false, "of": []}, "by": "look", "within": "0.0"}, {"kind": "near", "on": true, "how": "some", "if": {"any": false, "of": []}, "by": "time", "within": "10800.0"}], "level": "0", "then": "", "unsure": ""}]}','{}','sora',1.79856170013676023e+09,'[]');
INSERT INTO "libraries" VALUES('04fc1968fe','sora','여름','/data/sora','철마다/여름','[""]','[]','{"start": "b1", "blocks": [{"id": "b1", "kind": "weigh", "among": "", "rules": [{"kind": "near", "on": true, "how": "some", "if": {"any": false, "of": []}, "by": "look", "within": "0.0"}, {"kind": "near", "on": true, "how": "some", "if": {"any": false, "of": []}, "by": "time", "within": "10800.0"}], "level": "0", "then": "", "unsure": ""}]}','{}','sora',1.7985617001431508e+09,'[]');
CREATE TABLE photo_moves (
    library TEXT NOT NULL,
    batch   TEXT NOT NULL,
    uid     TEXT NOT NULL,
    at      REAL NOT NULL,
    src     TEXT NOT NULL,
    dst     TEXT NOT NULL,
    undone  INTEGER NOT NULL
);
INSERT INTO "photo_moves" VALUES('dac7336b53','232a0a4ed1bd','mina',1.79852348240145611e+09,'사진/20241019_야경/PXL_1051.jpg','사진/새로 만든/폴더/PXL_1051.jpg',0);
INSERT INTO "photo_moves" VALUES('dac7336b53','a40fd4ce3932','mina',1798553850.3578,'사진/20240406_벚꽃/PXL_1001.jpg','사진/20240501_제주/PXL_1001.jpg',1);
INSERT INTO "photo_moves" VALUES('dac7336b53','5f07b39b1a55','mina',1.79855385038825631e+09,'사진/20240406_벚꽃/PXL_1002.jpg','사진/20240501_제주/PXL_1002.jpg',0);
INSERT INTO "photo_moves" VALUES('dac7336b53','645d71895b25','mina',1.7985617000536189e+09,'사진/또 하나/같은 사진.jpg','.trash/사진/또 하나/같은 사진.jpg',1);
CREATE TABLE photo_reading (
    library TEXT NOT NULL,
    uid     TEXT NOT NULL,
    folder  TEXT NOT NULL,
    page    TEXT NOT NULL,
    at      INTEGER NOT NULL,
    pages   INTEGER NOT NULL,
    seen    REAL NOT NULL,
    PRIMARY KEY (library, uid, folder)
);
INSERT INTO "photo_reading" VALUES('c20deee49c','sora','만화/모험/1권','7.jpg',6,12,1.79852351766762447e+09);
INSERT INTO "photo_reading" VALUES('c20deee49c','sora','묶음/탐험/2권.cbz','004.jpg',3,5,1.79852353639863085e+09);
INSERT INTO "photo_reading" VALUES('c20deee49c','sora','만화/고양이','2.jpg',1,5,1.79854609455257391e+09);
CREATE TABLE photo_right (
    library TEXT NOT NULL,
    path    TEXT NOT NULL,
    uid     TEXT NOT NULL,
    at      REAL NOT NULL,
    PRIMARY KEY (library, path)
);
INSERT INTO "photo_right" VALUES('dac7336b53','사진/새로 만든/폴더/PXL_1051.jpg','mina',1.79856169966224861e+09);
INSERT INTO "photo_right" VALUES('dac7336b53','사진/20241019_야경/PXL_1050.jpg','mina',1.79856169966224932e+09);
INSERT INTO "photo_right" VALUES('dac7336b53','사진/20241019_야경/PXL_1049.jpg','mina',1.79856169966224956e+09);
CREATE TABLE photo_ways (
    library TEXT NOT NULL,
    uid     TEXT NOT NULL,
    folder  TEXT NOT NULL,
    how     TEXT NOT NULL,
    seen    REAL NOT NULL,
    PRIMARY KEY (library, uid, folder)
);
INSERT INTO "photo_ways" VALUES('c20deee49c','sora','만화/모험','{"lay": "two", "way": "rtl", "fit": "page", "cover": true, "halve": false}',1.79852351768847179e+09);
CREATE TABLE storage (
    uid     TEXT PRIMARY KEY,
    since   REAL NOT NULL
);
INSERT INTO "storage" VALUES('mina',1.79852346656435585e+09);
INSERT INTO "storage" VALUES('sora',1.79852347519831466e+09);
INSERT INTO "storage" VALUES('jun',1.7985991021900959e+09);
CREATE TABLE vaults (
    id      TEXT PRIMARY KEY,
    uid     TEXT NOT NULL,
    name    TEXT NOT NULL,
    path    TEXT NOT NULL,
    created REAL NOT NULL,
    UNIQUE (uid, path)
);
INSERT INTO "vaults" VALUES('1a4060a248','mina','노트','/data/mina/노트',1.79852347511323499e+09);
INSERT INTO "vaults" VALUES('8e83ae6e41','@atlas','회의록','/project/atlas/회의록',1.79852347517801284e+09);
CREATE INDEX photo_moves_library ON photo_moves(library, at);
COMMIT;
PRAGMA user_version = 6;
