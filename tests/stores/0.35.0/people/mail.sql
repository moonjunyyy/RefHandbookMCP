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
INSERT INTO "boxes" VALUES('b0b0b0b0b0','mina','mina@mail.example','imap.mail.example',993,'mina',X'F1012D2272D15001EE3C9A8B6D76649BD1E012A09B005B020B4A0C2191FE1B35BA9C2F7776','["INBOX", "모임"]','2026-06-01',1,'','',0,0.0,0.0,0.0,1.79859568186094021e+09);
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
INSERT INTO "folders" VALUES('b0b0b0b0b0','INBOX',1700000000,1,41,1,1.79859568187184071e+09);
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
INSERT INTO "mails" VALUES('c91dddcc2a2cf932','mina','b0b0b0b0b0','<1@mail.example>','답사 날짜를 정합시다','이준','jun@mail.example','[["강미나", "mina@mail.example"]]',1782000000.0,'토요일 오전이면 좋겠습니다.','<p>토요일 오전이면 좋겠습니다.</p>','[{"at": "2", "name": "지도.pdf", "type": "application/pdf", "size": 91234, "how": "base64", "cid": ""}]',95000,0,1,0,0.0,'["trip"]');
INSERT INTO "mails" VALUES('503111ec1a567340','mina','b0b0b0b0b0','','','','list@mail.example','[["강미나", "mina@mail.example"]]',1782000000.0,'답사 비용 청구서','','[]',800,0,0,1,1.79859568188324427e+09,'["trip", "bills"]');
CREATE TABLE places (     -- where in its mailbox a message is: one may be in several folders
    box      TEXT NOT NULL,
    folder   TEXT NOT NULL,
    n        INTEGER NOT NULL,          -- its number there (UID); below 0: by numbers that hold no more
    mail     TEXT NOT NULL,
    round    INTEGER NOT NULL,          -- the rules it was last held to
    PRIMARY KEY (box, folder, n)
);
INSERT INTO "places" VALUES('b0b0b0b0b0','INBOX',12,'c91dddcc2a2cf932',1);
INSERT INTO "places" VALUES('b0b0b0b0b0','INBOX',41,'503111ec1a567340',1);
CREATE TABLE rules (
    uid      TEXT PRIMARY KEY,
    rules    TEXT NOT NULL,             -- portal/mailrules.py, a JSON list
    round    INTEGER NOT NULL           -- grows as they change
);
INSERT INTO "rules" VALUES('mina','[{"id": "trip", "name": "답사", "if": {"any": true, "of": [{"field": "any", "op": "some", "value": "답사\n현장"}]}}, {"id": "bills", "name": "", "if": {"any": false, "of": [{"field": "subject", "op": "some", "value": "청구서"}, {"field": "from", "op": "none", "value": "광고"}]}}]',1);
INSERT INTO "rules" VALUES('sora','[{"id": "news", "name": "소식", "if": {"any": false, "of": [{"field": "subject", "op": "re", "value": "^\\[소식\\]"}]}}]',1);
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
