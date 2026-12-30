BEGIN TRANSACTION;
CREATE TABLE boxes (
    id       TEXT PRIMARY KEY,
    uid      TEXT NOT NULL,
    address  TEXT NOT NULL,
    host     TEXT NOT NULL,
    port     INTEGER NOT NULL,
    login    TEXT NOT NULL,
    secret   BLOB NOT NULL,             -- the password, sealed (Seal)
    folders  TEXT NOT NULL,             -- the folders that are looked into, by the server's names: a JSON list
    since    TEXT NOT NULL,             -- the day from which messages count
    paused   INTEGER NOT NULL DEFAULT 0,
    state    TEXT NOT NULL DEFAULT '',  -- '' or why it could not be read (imap.ImapError.kind; rule; full)
    said     TEXT NOT NULL DEFAULT '',  -- and what the server said
    fails    INTEGER NOT NULL DEFAULT 0,
    due      REAL NOT NULL DEFAULT 0,   -- when it is looked into next
    ok       REAL NOT NULL DEFAULT 0,   -- when it last was
    lost     REAL NOT NULL DEFAULT 0,   -- since when its person's account is not there
    created  REAL NOT NULL
);
INSERT INTO "boxes" VALUES('글 1','글 1','글 1','글 1',1,'글 1',X'01','글 1','글 1',1,'글 1','글 1',1,1.5,1.5,1.5,1.5);
INSERT INTO "boxes" VALUES('글 2','글 2','글 2','글 2',2,'글 2',X'02','글 2','글 2',2,'글 2','글 2',2,2.5,2.5,2.5,2.5);
INSERT INTO "boxes" VALUES('글 3','글 3','글 3','글 3',3,'글 3',X'03','글 3','글 3',3,'글 3','글 3',3,3.5,3.5,3.5,3.5);
CREATE TABLE folders (    -- how far a folder was gone through
    box      TEXT NOT NULL,
    name     TEXT NOT NULL,
    validity INTEGER NOT NULL,          -- its numbers hold while the server says this one (UIDVALIDITY)
    round    INTEGER NOT NULL,          -- by which of the person's rules
    top      INTEGER NOT NULL,          -- all above this are new,
    low      INTEGER NOT NULL,          -- all from this one up to it were looked at; 1: all there are
    swept    REAL NOT NULL DEFAULT 0,   -- when all that is kept of it was last looked for there
    PRIMARY KEY (box, name)
);
INSERT INTO "folders" VALUES('글 1','글 1',1,1,1,1,1.5);
INSERT INTO "folders" VALUES('글 2','글 2',2,2,2,2,2.5);
INSERT INTO "folders" VALUES('글 3','글 3',3,3,3,3,3.5);
CREATE TABLE mails (
    id       TEXT PRIMARY KEY,
    uid      TEXT NOT NULL,
    box      TEXT NOT NULL,
    key      TEXT NOT NULL,             -- its Message-ID
    subject  TEXT NOT NULL,
    name     TEXT NOT NULL,             -- who sent it
    address  TEXT NOT NULL,
    people   TEXT NOT NULL,             -- to whom: a JSON list of [name, address]
    at       REAL NOT NULL,             -- when it was sent, or came
    text     TEXT NOT NULL,
    page     TEXT NOT NULL,             -- the same as a page, as it came
    files    TEXT NOT NULL,             -- a JSON list of {at, name, type, size, how, cid}
    size     INTEGER NOT NULL,
    cut      INTEGER NOT NULL,          -- its text is longer than what is kept of it
    seen     INTEGER NOT NULL,          -- in the mailbox: read, starred
    star     INTEGER NOT NULL,
    opened   REAL NOT NULL DEFAULT 0,   -- when its person first read it here
    rules    TEXT NOT NULL              -- the rules that name it: a JSON list
);
INSERT INTO "mails" VALUES('글 1','글 1','글 1','글 1','글 1','글 1','글 1','글 1',1.5,'글 1','글 1','글 1',1,1,1,1,1.5,'글 1');
INSERT INTO "mails" VALUES('글 2','글 2','글 2','글 2','글 2','글 2','글 2','글 2',2.5,'글 2','글 2','글 2',2,2,2,2,2.5,'글 2');
INSERT INTO "mails" VALUES('글 3','글 3','글 3','글 3','글 3','글 3','글 3','글 3',3.5,'글 3','글 3','글 3',3,3,3,3,3.5,'글 3');
CREATE TABLE places (     -- where in its mailbox a message is: one may be in several folders
    box      TEXT NOT NULL,
    folder   TEXT NOT NULL,
    n        INTEGER NOT NULL,          -- its number there (UID); below 0: by numbers that hold no more
    mail     TEXT NOT NULL,
    round    INTEGER NOT NULL,          -- the rules it was last held to
    PRIMARY KEY (box, folder, n)
);
INSERT INTO "places" VALUES('글 1','글 1',1,'글 1',1);
INSERT INTO "places" VALUES('글 2','글 2',2,'글 2',2);
INSERT INTO "places" VALUES('글 3','글 3',3,'글 3',3);
CREATE TABLE rules (
    uid      TEXT PRIMARY KEY,
    rules    TEXT NOT NULL,             -- portal/mailrules.py, a JSON list
    round    INTEGER NOT NULL           -- grows as they change
);
INSERT INTO "rules" VALUES('글 1','글 1',1);
INSERT INTO "rules" VALUES('글 2','글 2',2);
INSERT INTO "rules" VALUES('글 3','글 3',3);
CREATE INDEX boxes_uid ON boxes(uid);
CREATE INDEX mails_uid ON mails(uid, at);
CREATE INDEX mails_box ON mails(box);
CREATE INDEX places_mail ON places(mail);
CREATE TRIGGER place_gone AFTER DELETE ON places WHEN NOT EXISTS (SELECT 1 FROM places WHERE mail = OLD.mail)
    BEGIN DELETE FROM mails WHERE id = OLD.mail; END;
CREATE TRIGGER box_gone AFTER DELETE ON boxes BEGIN
    DELETE FROM places WHERE box = OLD.id; DELETE FROM mails WHERE box = OLD.id; DELETE FROM folders WHERE box = OLD.id; END;
COMMIT;
PRAGMA user_version = 1;
