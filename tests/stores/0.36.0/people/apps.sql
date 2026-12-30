BEGIN TRANSACTION;
CREATE TABLE store (
    app     TEXT NOT NULL,
    uid     TEXT NOT NULL,
    key     TEXT NOT NULL,
    value   TEXT NOT NULL,
    updated REAL NOT NULL,
    PRIMARY KEY (app, uid, key)
);
INSERT INTO "store" VALUES('site','theo','prefs','{"lang":"en"}',1798523484.3709405);
INSERT INTO "store" VALUES('wordgen','theo','saved-sets','[{"name":"바다","words":["파도","소금"]}]',1798523484.3791332);
INSERT INTO "store" VALUES('today','mina','calendar.week.limit','6',1798546094.461169);
INSERT INTO "store" VALUES('site','sora','prefs','{"apps":["mail","calendar","photos"],"bar":["mail","photos"]}',1798595681.9772396);
INSERT INTO "store" VALUES('site','mina','prefs','{"theme":"dark","apps":["calendar","todo","photos","vault","blog","board","mail"],"bar":["todo","calendar","photos"],"seen":["calendar","todo","photos","vault","blog","board"],"guides":["home:1","site:1","calendar:1","todo:1","photos:1","vault:1","blog:1","board:1"],"homeCustomized":true,"home":[{"app":"calendar","widget":"month","at":{"4":[1,1]}},{"app":"todo","widget":"tasks","title":"할 것","params":{"list":"mine"}},{"app":"calendar","widget":"today","size":"2x1"}]}',1798595694.7013726);
COMMIT;
PRAGMA user_version = 1;
