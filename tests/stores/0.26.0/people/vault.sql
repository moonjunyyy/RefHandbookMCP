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
INSERT INTO "libraries" VALUES('fcc7beaa17','mina','우리 사진','/data/mina','사진','[""]','["화면"]','{"start": "shot", "blocks": [{"id": "shot", "kind": "ask", "if": {"any": false, "of": [{"field": "name", "op": "re", "value": "^Screenshot_(?P<해>\\d{4})"}]}, "yes": "screen", "no": "weigh"}, {"id": "screen", "kind": "folder", "to": "화면/{해}", "then": ""}, {"id": "weigh", "kind": "weigh", "rules": [{"kind": "near", "on": true, "how": "some", "if": {"any": false, "of": []}, "by": "look", "within": "0.0"}, {"kind": "dated", "on": true, "how": "must", "if": {"any": false, "of": []}, "same": "day", "slack": "0:1"}], "level": "0", "unsure": "month"}, {"id": "month", "kind": "folder", "to": "모음/{yyyy}", "then": ""}]}','{"n": 51, "first": 0.9804, "shown": 1.0, "sure": {"score": 0.5, "share": 1.0, "right": 0.9804}, "arrows": {"shot.no": 51, "weigh.": 51}, "blocks": {"weigh": [51, 50]}, "fresh": {"first": 0.9804, "shown": 1.0}}','mina',1.79852099334106111e+09,'[]');
INSERT INTO "libraries" VALUES('62c2011516','@atlas','답사','/project/atlas','답사 사진','[""]','[]','{"start": "b1", "blocks": [{"id": "b1", "kind": "ask", "if": {"any": false, "of": [{"field": "camera", "op": "is", "value": "Pixel 9"}]}, "yes": "b2", "no": "b3"}, {"id": "b2", "kind": "folder", "to": "모음/{yyyy}/{mm}", "then": "b3"}, {"id": "b3", "kind": "weigh", "rules": [{"kind": "dated", "on": true, "how": "must", "if": {"any": false, "of": []}, "same": "day", "slack": "0:1"}, {"kind": "near", "on": true, "how": "some", "if": {"any": false, "of": []}, "by": "look", "within": "0.0"}], "level": "0", "unsure": ""}], "was": ["{\"rules\": [{\"kind\": \"dated\", \"on\": true, \"how\": \"must\", \"if\": {\"any\": false, \"of\": []}, \"same\": \"day\", \"slack\": \"0:1\"}, {\"kind\": \"put\", \"on\": true, \"how\": \"some\", \"if\": {\"any\": false, \"of\": [{\"field\": \"camera\", \"op\": \"is\", \"value\": \"Pixel 9\"}]}, \"to\": \"모음/{yyyy}/{mm}\"}, {\"kind\": \"near\", \"on\": true, \"how\": \"some\", \"if\": {\"any\": false, \"of\": []}, \"by\": \"look\", \"within\": \"0.0\"}]}", "{}", "[\"\"]", "[]"]}','{}','mina',1.79852099429119348e+09,'[]');
INSERT INTO "libraries" VALUES('4e4d276cf5','sora','책장','/data/sora','책장','[""]','[]','{"start": "b1", "blocks": [{"id": "b1", "kind": "weigh", "rules": [{"kind": "near", "on": true, "how": "some", "if": {"any": false, "of": []}, "by": "look", "within": "0.0"}, {"kind": "near", "on": true, "how": "some", "if": {"any": false, "of": []}, "by": "time", "within": "10800.0"}], "level": "0", "unsure": ""}], "was": ["{\"rules\": [{\"kind\": \"near\", \"on\": true, \"how\": \"some\", \"if\": {\"any\": false, \"of\": []}, \"by\": \"look\", \"within\": \"0.0\"}, {\"kind\": \"near\", \"on\": true, \"how\": \"some\", \"if\": {\"any\": false, \"of\": []}, \"by\": \"time\", \"within\": \"10800.0\"}]}", "{}", "[\"\"]", "[]"]}','{}','sora',1.79852099501931595e+09,'["만화"]');
CREATE TABLE photo_moves (
    library TEXT NOT NULL,
    batch   TEXT NOT NULL,
    uid     TEXT NOT NULL,
    at      REAL NOT NULL,
    src     TEXT NOT NULL,
    dst     TEXT NOT NULL,
    undone  INTEGER NOT NULL
);
INSERT INTO "photo_moves" VALUES('fcc7beaa17','b0783110d653','mina',1.79852099427816414e+09,'사진/20241019_야경/PXL_1051.jpg','사진/새로 만든/폴더/PXL_1051.jpg',0);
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
INSERT INTO "photo_reading" VALUES('4e4d276cf5','sora','만화/모험/1권','7.jpg',6,12,1.7985210301822555e+09);
INSERT INTO "photo_reading" VALUES('4e4d276cf5','sora','만화/고양이','2.jpg',1,5,1.79852103019359064e+09);
CREATE TABLE photo_ways (
    library TEXT NOT NULL,
    uid     TEXT NOT NULL,
    folder  TEXT NOT NULL,
    how     TEXT NOT NULL,
    seen    REAL NOT NULL,
    PRIMARY KEY (library, uid, folder)
);
INSERT INTO "photo_ways" VALUES('4e4d276cf5','sora','만화/모험','{"lay": "two", "way": "rtl", "fit": "page", "cover": true, "halve": false}',1.79852103020711588e+09);
CREATE TABLE storage (
    uid     TEXT PRIMARY KEY,
    since   REAL NOT NULL
);
INSERT INTO "storage" VALUES('mina',1.79852097717553854e+09);
INSERT INTO "storage" VALUES('sora',1.79852098617284297e+09);
CREATE TABLE vaults (
    id      TEXT PRIMARY KEY,
    uid     TEXT NOT NULL,
    name    TEXT NOT NULL,
    path    TEXT NOT NULL,
    created REAL NOT NULL,
    UNIQUE (uid, path)
);
INSERT INTO "vaults" VALUES('5c5e83f6b1','mina','노트','/data/mina/노트',1.79852098608128595e+09);
INSERT INTO "vaults" VALUES('e2695f7fbb','@atlas','회의록','/project/atlas/회의록',1.79852098615197134e+09);
CREATE INDEX photo_moves_library ON photo_moves(library, at);
COMMIT;
PRAGMA user_version = 4;
