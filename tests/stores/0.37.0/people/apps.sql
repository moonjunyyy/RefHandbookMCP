BEGIN TRANSACTION;
CREATE TABLE store (
    app     TEXT NOT NULL,
    uid     TEXT NOT NULL,
    key     TEXT NOT NULL,
    value   TEXT NOT NULL,
    updated REAL NOT NULL,
    PRIMARY KEY (app, uid, key)
);
INSERT INTO "store" VALUES('site','theo','prefs','{"lang":"en"}',1.79852348437094044e+09);
INSERT INTO "store" VALUES('wordgen','theo','saved-sets','[{"name":"바다","words":["파도","소금"]}]',1.79852348437913322e+09);
INSERT INTO "store" VALUES('today','mina','calendar.week.limit','6',1.798546094461169e+09);
INSERT INTO "store" VALUES('site','sora','prefs','{"apps":["mail","calendar","photos"],"bar":["mail","photos"]}',1.7985956819772396e+09);
INSERT INTO "store" VALUES('site','mina','prefs','{"theme":"dark","apps":["calendar","todo","photos","vault","blog","board","mail","budget"],"bar":["todo","calendar","photos"],"seen":["calendar","todo","photos","vault","blog","board"],"guides":["home:1","site:1","calendar:1","todo:1","photos:1","vault:1","blog:1","board:1"],"homeCustomized":true,"home":[{"app":"calendar","widget":"month","at":{"4":[1,1]}},{"app":"todo","widget":"tasks","title":"할 것","params":{"list":"mine"}},{"app":"calendar","widget":"today","size":"2x1"}]}',1.79860085524957752e+09);
COMMIT;
PRAGMA user_version = 1;
