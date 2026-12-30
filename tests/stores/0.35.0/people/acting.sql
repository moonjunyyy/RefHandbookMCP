BEGIN TRANSACTION;
CREATE TABLE choices (uid TEXT NOT NULL, app TEXT NOT NULL, deed TEXT NOT NULL, say TEXT NOT NULL, at REAL NOT NULL,
                                    PRIMARY KEY (uid, app, deed));
INSERT INTO "choices" VALUES('theo','wordgen','write','yes',1798523487.203);
INSERT INTO "choices" VALUES('theo','calendar','write','no',1798523487.211);
INSERT INTO "choices" VALUES('mina','mail','read','no',1798595681.987);
COMMIT;
PRAGMA user_version = 1;
