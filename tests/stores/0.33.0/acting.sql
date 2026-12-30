BEGIN TRANSACTION;
CREATE TABLE choices (uid TEXT NOT NULL, app TEXT NOT NULL, deed TEXT NOT NULL, say TEXT NOT NULL, at REAL NOT NULL,
                                    PRIMARY KEY (uid, app, deed));
INSERT INTO "choices" VALUES('글 1','글 1','글 1','글 1',1.5);
INSERT INTO "choices" VALUES('글 2','글 2','글 2','글 2',2.5);
INSERT INTO "choices" VALUES('글 3','글 3','글 3','글 3',3.5);
COMMIT;
PRAGMA user_version = 1;
