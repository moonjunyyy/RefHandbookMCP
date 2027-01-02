"""The photo folders: a folder of a person's storage (or a project's) looked after as photos (docs/photos.md).

    GET    /photos/api/v1/libraries                      {libraries, places, looks}
    POST   /photos/api/v1/libraries {place, path, name, books?}   look after a folder of a place (books: it holds books, not photos);
                                 {place, paths, books?}   several at once, each its own, by its folder's name
    GET    /photos/api/v1/at?place=                       the libraries in a place, and what is said of their folders: for the pages
                                 of the files, which ask with every folder
    GET    …/libraries/<id>                               it, what stands in it, how far the reading is ({there: false}: its folder is not)
    PATCH  …/libraries/<id> {name?, path?, inbox?, leave?, books?, policy?, taken?}   path: its folder is this one now; taken: the rule for a name that is
    DELETE …/libraries/<id>                               forget it (the photos stay)
    POST   …/libraries/<id>/look-again {all?}             walk its folders now; all: hold every photo to the policy again
    GET    …/libraries/<id>/thumbs?ids=                   small pictures, several in one answer (photoindex.pack)
    GET    …/libraries/<id>/page?path=                    a page as it is, out of the zip it is in (photozip.py); a photo that is a
                                 file is the files app's to give
    POST   …/libraries/<id>/find {like | look | picture, where, offset, n, spans?}   photos: the newest, or the most like one;
                                 {folder, order: "name"}  one folder's own, as pages: by their names, 2 before 10; {name}: as many
                                 as it takes to have the one of this name ({at}: which it is)
    GET    …/libraries/<id>/policy                        its policy, how it does, and what a policy can be made of
    POST   …/libraries/<id>/try {policy, photos?}         how a policy would do on what is already put away, and the way
                                 of some photos down it
    POST   …/libraries/<id>/holds {if}                    how many photos hold to some conditions, a few of them, and what a
                                 regular expression catches in their names ({wrong}: it cannot be read as it stands)
    POST   …/libraries/<id>/fit                           a policy made from the folders as they are
    GET    …/libraries/<id>/why?photo=&to=                what speaks for that folder in a photo's case, and for the one it is in
    GET    …/libraries/<id>/names                         what a photo is called where its name is taken (photonames.py): the rule, and those to choose from
    POST   …/libraries/<id>/names {rule}                  what one would be called by such a rule ({wrong}: it cannot be read as it stands)
    GET    …/libraries/<id>/suggest?of=&offset=           photos by the folder each would go to: those waiting; of=astray: those put
                                 away that do not fit where they are; of=folder&folder=&inside=1: all of a folder, sorted again (inside:
                                 into the folders in it alone)
    POST   …/libraries/<id>/offers {photos}               the folders these would go to, wherever they are now; where they are right, the ones they
                                 would go to if that one were not (`other`); and those photos were put into lately: what stands first where the
                                 person picks a folder for them
    POST   …/libraries/<id>/right {photos, right?}        these are where they belong, whatever the policy says (right false: not any more)
    GET    …/libraries/<id>/same?of=photos|zips&by=       the photos whose pictures are the same bit for bit, or the zips that are one file, and which of each would be kept
    POST   …/libraries/<id>/same {of, by, keep?, but?, batch?}   the others go to the trash of their place, taken back like a move
    POST   …/libraries/<id>/move {moves: [{id, to, own?}]}   put photos into folders (one whose name is taken gets another; own: the person's own choice)
    GET    …/libraries/<id>/moves · POST …/undo {batch}   what was moved lately · take one back
    PUT    …/libraries/<id>/reading {folder, page, at, of}  where the person is in a book (at -1: nowhere)
    PUT    …/libraries/<id>/ways {folder, how}            how the person reads the books of a folder
    GET    …/libraries/<id>/work?n=                       small pictures for a device to look at
    POST   …/libraries/<id>/work {model, looks}           what it saw in them

It is the vault service's: that one reaches people's storage (portal/vault.py), and what a library may be is what the files
app may open. A library is its owner's, and an owner is a person or a project (@<group>), as a vault's is. The photos are
only read here, and moved by the one file core when the person says so. What is made of them (photoindex.py) is
made by a process of its own that comes when there is something new and goes when there is nothing left (photowork.py).

The same files are the files app's and the notes'. What a page of any of them moves, renames, deletes or puts there is told
here (`Photos.follow`), so a library has it at once, and what is said of a folder by its name goes with the folder."""

from __future__ import annotations

import base64
import binascii
import heapq
import json
import logging
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from collections import defaultdict
from collections.abc import Awaitable, Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import anyio
import numpy as np
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from . import blockflow, filecore, photoeye, photoindex, photonames, photorules, photozip
from .i18n import N_, t
from .photoindex import Index, full, label, under, went
from .variables import composed, natural

log = logging.getLogger(__name__)

Stamp = Callable[[str], tuple[int, float] | None]  # of a path of a place: filecore.Files.stamp
PREFIX = "/photos/api/v1"
MOST = 200  # libraries of one owner
AGAIN, OFTEN = 60.0, 20  # seconds a walk of the folders holds good for whoever opens the library; and so many times as long as it took
HOURLY = 3600.0  # seconds between two walks nobody asked for
SLICE = 20.0  # seconds a library is worked on while another waits
IDLE = 600.0  # seconds a library's rows are kept at hand after the last question
FRESH = 5.0  # seconds they are not made again while the worker goes on
PAGE = 200  # photos of one answer
FOLDERS = 5000  # folders one thing is said of
PAGES = 1000  # and of a folder that is read
FEW = 6  # photos shown of the ones some conditions hold for
ROUND = 600  # photos that are asked about at once
TOGETHER = 120  # and shown of those that go from one folder to one other
COPIES = 100  # sets of files that are one and the same of one answer
MOVES = 1000  # photos of one move
OFFERED, LATELY = 6, 5  # folders put forward for photos that are to be moved, and of those that got some lately
SPOKEN = 48  # and the photos asked about, of more that are moved together
LEAST = 0.05  # a folder with less is not worth a word
PACK = 64  # small pictures of one answer
WORK = 16  # photos lent to a device at once
SAME = 0.9  # how like the site's a device's vector of the same picture must be: 8-bit numbers differ a little by machine (0.984 at the least, measured), another picture's by far more
PICTURE = 400_000  # bytes of a small picture sent to be looked for
KEPT = 90 * 86400.0  # seconds a move can be taken back
SHELVED = 5000  # books of a library a person's place is kept in, and folders their way of reading is
WAYS = {"lay": ("auto", "one", "two", "down"), "way": ("ltr", "rtl"), "fit": ("page", "width"), "cover": (True, False), "halve": (True, False)}  # web/shared/1/reader.ts How

KEEP = {"full": N_("정보가 가장 많은 것"), "placed": N_("정리된 폴더에 있는 것"), "old": N_("가장 오래된 것"), "short": N_("경로가 가장 짧은 것")}  # which of those that are there more than once is kept; of files that say as much the one in a sorted folder

SCHEMA = """
CREATE TABLE IF NOT EXISTS libraries (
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
    created REAL NOT NULL,
    UNIQUE (uid, place, path)
);
CREATE TABLE IF NOT EXISTS photo_moves (
    library TEXT NOT NULL,
    batch   TEXT NOT NULL,
    uid     TEXT NOT NULL,
    at      REAL NOT NULL,
    src     TEXT NOT NULL,
    dst     TEXT NOT NULL,
    undone  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS photo_moves_library ON photo_moves(library, at);
"""


READING = """
CREATE TABLE IF NOT EXISTS photo_reading (
    library TEXT NOT NULL,
    uid     TEXT NOT NULL,
    folder  TEXT NOT NULL,
    page    TEXT NOT NULL,
    at      INTEGER NOT NULL,
    pages   INTEGER NOT NULL,
    seen    REAL NOT NULL,
    PRIMARY KEY (library, uid, folder)
);
CREATE TABLE IF NOT EXISTS photo_ways (
    library TEXT NOT NULL,
    uid     TEXT NOT NULL,
    folder  TEXT NOT NULL,
    how     TEXT NOT NULL,
    seen    REAL NOT NULL,
    PRIMARY KEY (library, uid, folder)
);
"""


def _each(db: sqlite3.Connection, form: str) -> Iterator[tuple[str, dict[str, Any], tuple[str, str, str, str]]]:
    """The libraries whose policy is of this form ("rules", "blocks"), with it and what is kept: policy, trial, inbox, leave."""
    for lib, *kept in db.execute("SELECT id, policy, trial, inbox, leave FROM libraries").fetchall():
        try:
            d = json.loads(kept[0])
        except ValueError:
            continue
        if isinstance(d, dict) and form in d:
            yield lib, d, tuple(kept)


def flowed(db: sqlite3.Connection) -> None:
    """The policies kept as lists of rules, each as the flow that says the same (photorules.flow_of). `was`: the list as it
    was kept, with how it had done; it goes when the flow is changed (Kept.change)."""
    for lib, d, kept in _each(db, "rules"):
        flow, _ = photorules.unworded(photorules.unled(photorules.policy(photorules.worded(d)))[0])  # as 0.25.0 wrote it: the next step is `spelled`
        db.execute("UPDATE libraries SET policy = ?, trial = '{}' WHERE id = ?", (json.dumps({**flow, "was": kept}, ensure_ascii=False), lib))


def ruled(db: sqlite3.Connection) -> None:
    """And back: a flow nobody changed is the list it was, to the letter; of another what a list of rules can say
    (photorules.rules_of), and the rest is in the store's copy."""
    for lib, d, now in _each(db, "blocks"):
        if was := d.get("was"):
            policy, trial = was[0], was[1] if tuple(was[2:]) == now[2:] else "{}"  # it was counted on those folders
        else:
            policy, trial = json.dumps(photorules.rules_of(d), ensure_ascii=False), "{}"
        db.execute("UPDATE libraries SET policy = ?, trial = ? WHERE id = ?", (policy, trial, lib))


def unsaid(db: sqlite3.Connection) -> list[tuple[str, int]]:
    """The flows of which a list of rules says only a part (photorules.as_rules)."""
    n = sum("was" not in d and not photorules.as_rules(d) for _, d, _ in _each(db, "blocks"))
    return [("libraries.policy", n)] if n else []


def to_flow(db: sqlite3.Connection) -> bool:
    """Whether a file is older than that: a policy in it is a list, or it has not what came just before."""
    return bool(not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'photo_ways'").fetchone() or
                db.execute("SELECT 1 FROM libraries WHERE json_valid(policy) AND json_type(policy, '$.rules') IS NOT NULL LIMIT 1").fetchone())


def spelled(db: sqlite3.Connection) -> None:
    """The flows from before a text could hold a variable anywhere, in which braces were letters like any other: written so that
    they still are (photorules.worded). `before`: the policy to the letter, as `was` above; most are what they were."""
    for lib, d, kept in _each(db, "blocks"):
        if (now := photorules.worded(d)) != d:
            db.execute("UPDATE libraries SET policy = ? WHERE id = ?", (json.dumps(now | {"before": kept[0]}, ensure_ascii=False), lib))


def unspelled(db: sqlite3.Connection) -> None:
    """And back: a flow nobody changed is what it was, to the letter; of another what 0.29.0 can say (photorules.unworded),
    and the rest is in the store's copy."""
    for lib, d, _ in _each(db, "blocks"):
        if before := d.get("before"):
            db.execute("UPDATE libraries SET policy = ? WHERE id = ?", (before, lib))
        elif (was := d | photorules.unworded(d)[0]) != d:
            db.execute("UPDATE libraries SET policy = ?, trial = '{}' WHERE id = ?", (json.dumps(was, ensure_ascii=False), lib))


def unspoken(db: sqlite3.Connection) -> list[tuple[str, int]]:
    """The flows of which 0.29.0 can say only a part."""
    n = sum("before" not in d and not photorules.unworded(d)[1] for _, d, _ in _each(db, "blocks"))
    return [("libraries.policy", n)] if n else []


def _weighing(db: sqlite3.Connection) -> Iterator[tuple[str, dict[str, Any], tuple[str, str, str, str]]]:
    """The flows with a block that weighs."""
    return ((lib, d, kept) for lib, d, kept in _each(db, "blocks") if any(b.get("kind") == "weigh" for b in d["blocks"]))


def led(db: sqlite3.Connection) -> None:
    """The blocks that weigh, which may be told among which folders, and lead on to what divides the folder they came to. `unled`:
    the policy to the letter, as `was` and `before` above."""
    for lib, d, kept in _weighing(db):
        db.execute("UPDATE libraries SET policy = ? WHERE id = ?", (json.dumps(photorules.led(d) | {"unled": kept[0]}, ensure_ascii=False), lib))


def unled(db: sqlite3.Connection) -> None:
    """And back: a flow nobody changed is what it was, to the letter; of another what 0.32.0 can say, and the rest is in the
    store's copy."""
    for lib, d, _ in _each(db, "blocks"):
        now, whole = photorules.unled(d)
        if "unled" not in d and now == d:
            continue
        was = d.get("unled") or json.dumps(now, ensure_ascii=False)
        whole |= "unled" in d
        db.execute("UPDATE libraries SET policy = ?, trial = CASE WHEN ? THEN trial ELSE '{}' END WHERE id = ?", (was, whole, lib))


def unmet(db: sqlite3.Connection) -> list[tuple[str, int]]:
    """The flows of which 0.32.0 can say only a part."""
    n = sum("unled" not in d and not photorules.unled(d)[1] for _, d, _ in _each(db, "blocks"))
    return [("libraries.policy", n)] if n else []


def standing(db: sqlite3.Connection) -> None:
    """Nobody has moved a block yet: a flow that says nothing of it (`at`) is laid out by its arrows, as it was."""


def laid(db: sqlite3.Connection) -> list[tuple[str, int]]:
    """The flows somebody laid out by hand: 0.38.0 lays every flow out itself."""
    n = sum(any("at" in b for b in d["blocks"]) for _, d, _ in _each(db, "blocks"))
    return [("libraries.policy", n)] if n else []


def unlaid(db: sqlite3.Connection) -> None:
    """And back: the flows say what they said, and where their blocks stood is in the store's copy."""
    for lib, d, _ in _each(db, "blocks"):
        if any("at" in b for b in d["blocks"]):
            db.execute("UPDATE libraries SET policy = ? WHERE id = ?", (json.dumps(blockflow.unlaid(d), ensure_ascii=False), lib))


def alike(db: sqlite3.Connection) -> None:
    """Large and small letters are the same in every condition until one says that they are not (`case`)."""


def _apart(db: sqlite3.Connection) -> Iterator[tuple[str, dict[str, Any], dict[str, Any]]]:
    """The flows with a condition that tells them apart, and each without."""
    return ((lib, d, now) for lib, d, _ in _each(db, "blocks") if (now := photorules.uncased(d)) != d)


def apart(db: sqlite3.Connection) -> list[tuple[str, int]]:
    n = sum(1 for _ in _apart(db))
    return [("libraries.policy", n)] if n else []


def unapart(db: sqlite3.Connection) -> None:
    """And back: 0.41.0 tells them apart nowhere; which conditions did is in the store's copy."""
    for lib, _, now in list(_apart(db)):
        db.execute("UPDATE libraries SET policy = ?, trial = '{}' WHERE id = ?", (json.dumps(now, ensure_ascii=False), lib))


def to_lead(db: sqlite3.Connection) -> bool:
    return to_flow(db) or any("then" not in b for _, d, _ in _weighing(db) for b in d["blocks"] if b.get("kind") == "weigh")


RIGHT = """
CREATE TABLE IF NOT EXISTS photo_right (
    library TEXT NOT NULL,
    path    TEXT NOT NULL,
    uid     TEXT NOT NULL,
    at      REAL NOT NULL,
    PRIMARY KEY (library, path)
);
"""

PUT = """
CREATE TABLE IF NOT EXISTS photo_put (
    library TEXT NOT NULL,
    path    TEXT NOT NULL,
    folder  TEXT NOT NULL,
    own     INTEGER NOT NULL,
    uid     TEXT NOT NULL,
    at      REAL NOT NULL,
    PRIMARY KEY (library, path)
);
"""

WHY = {photozip.EMPTY: N_("그림이 들어 있지 않은 zip 입니다. zip 안에 든 zip 은 열지 않습니다."), photozip.OTHER: N_("zip 이 아닌 묶음은 열지 않습니다. zip 으로 다시 묶어 주세요."), "stopped": N_("읽는 도중에 멈춘 파일입니다."), photozip.LOCKED: N_("암호가 걸린 zip 입니다."), photozip.PACKED: N_("여기서 풀지 못하는 방식으로 압축한 zip 입니다. 보통 방식(Deflate)이나 압축 없이 다시 묶어 주세요."),
       photozip.BROKEN: N_("zip 을 열 수 없습니다. 파일이 온전한지 확인해 주세요."), photozip.LARGE: N_("너무 커서 읽지 않습니다."), photozip.TORN: N_("zip 안의 이 쪽이 온전하지 않습니다.")}

BOOKS = (("books", "TEXT NOT NULL DEFAULT '[]'"),)  # of `libraries`: the folders whose pictures are the pages of books
TAKEN = (("taken", "TEXT NOT NULL DEFAULT '{name} ({n})'"),)  # what a photo is called where its name is taken (photonames.FIRST); '': it is left where it is


class PhotoError(ValueError):
    def __init__(self, status: int, message: str, code: str = ""):
        super().__init__(message)
        self.status = status
        self.code = code


@dataclass
class Library:
    id: str
    uid: str
    name: str
    place: str  # the storage root it is in, as the host names it
    path: str  # its top in that place
    inbox: list[str]
    leave: list[str]
    policy: dict[str, Any]
    trial: dict[str, Any]
    by: str
    created: float
    books: list[str]  # folders of pages: read as a book, not looked at, nothing suggested into them
    taken: str  # what a photo is called in a folder where another has its name (photonames.py)


class Kept:
    """Which folders are looked after, and what was moved from their pages: tables of the vault service's one file."""

    def __init__(self, db: sqlite3.Connection, lock: Any):
        self.db, self.lock = db, lock

    def _one(self, r: tuple) -> Library:
        lib = Library(*r[:5], *(json.loads(x) for x in r[5:9]), *r[9:11], json.loads(r[11]), r[12])
        for k in ("was", "before", "unled"):  # for the way back alone (ruled, unspelled, unled)
            lib.policy.pop(k, None)
        return lib

    def of(self, owners: list[str]) -> list[Library]:
        with self.lock:
            rows = [r for o in owners for r in self.db.execute("SELECT * FROM libraries WHERE uid = ? ORDER BY created", (o,))]
        return [self._one(r) for r in rows]

    def all(self) -> list[Library]:
        with self.lock:
            return [self._one(r) for r in self.db.execute("SELECT * FROM libraries").fetchall()]

    def add(self, owner: str, name: str, place: str, path: str, by: str, books: bool = False) -> Library:
        lib = Library(uuid.uuid4().hex[:10], owner, name, place, path, [] if books else [""], [], photorules.policy({"rules": photorules.START}), {}, by, time.time(), [""] if books else [], photonames.FIRST)
        with self.lock:
            try:
                self.db.execute("INSERT INTO libraries VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (lib.id, owner, name, place, path, *(json.dumps(x, ensure_ascii=False) for x in (lib.inbox, lib.leave, lib.policy, lib.trial)), by, lib.created, json.dumps(lib.books), lib.taken))
            except sqlite3.IntegrityError as e:
                raise PhotoError(409, t("이미 사진 폴더로 쓰는 폴더입니다.")) from e
        return lib

    def change(self, lib: Library, **what: Any) -> None:
        with self.lock:
            for k, v in what.items():
                setattr(lib, k, v)
                self.db.execute(f"UPDATE libraries SET {k} = ? WHERE id = ?", (v if k in ("name", "path", "taken") else json.dumps(v, ensure_ascii=False), lib.id))

    def follow(self, lib: Library, moves: list[tuple[str, str, bool]]) -> None:
        """Files and folders of the place went from one path to another (True: a folder, or a zip): what is said of a folder of
        this library by its name — the library's own, what it is for, the policy, where a person is in a book — is said of it still,
        and a photo that was moved from the pages is taken back from where it is now."""
        folders = [(a, b) for a, b, many in moves if many]

        def now(path: str) -> str:
            for a, b in folders:
                path = went(path, a, b) if under(path, a) else went(composed(path), composed(a), b) if under(composed(path), composed(a)) else path
            return path
        top = now(lib.path) if lib.path else ""

        def called(name: str) -> str:
            return label(now(full(name, lib.path)), top) if name else ""

        def those(names: list[str], outside: bool = False) -> list[str]:
            out = {x: called(x) for x in names}
            return list(dict.fromkeys(c for x, c in out.items() if c == x or not (any(p.startswith(".") for p in c.split("/")) or (c.startswith("/") and not outside))))
        if folders:
            new = {"path": top, "inbox": those(lib.inbox, True), "leave": those(lib.leave), "books": those(lib.books), "policy": photorules.renamed(lib.policy, called)}
            if top != lib.path and any(x.id != lib.id and (x.uid, x.place, x.path) == (lib.uid, lib.place, top) for x in self.all()):
                return  # that folder is another library's already
            if top != lib.path and lib.name == lib.path.rpartition("/")[2]:
                new["name"] = top.rpartition("/")[2][:60]
            with self.lock:
                for table in ("photo_reading", "photo_ways"):
                    for f, in self.db.execute(f"SELECT DISTINCT folder FROM {table} WHERE library = ?", (lib.id,)).fetchall():
                        if (c := called(f)) != f:
                            self.db.execute(f"UPDATE OR REPLACE {table} SET folder = ? WHERE library = ? AND folder = ?", (c, lib.id, f))
            self.change(lib, **{k: v for k, v in new.items() if v != getattr(lib, k)})
        files = {a: b for a, b, _ in moves}
        with self.lock:
            for p, f, *more in self.db.execute("SELECT path, folder, own, uid, at FROM photo_put WHERE library = ?", (lib.id,)).fetchall():
                if (c := files.get(p) or now(p), g := now(f) if f else f) != (p, f):
                    self.db.execute("DELETE FROM photo_put WHERE library = ? AND path = ?", (lib.id, p))
                    if c.rpartition("/")[0] != g:  # else it is there now
                        self.db.execute("INSERT OR REPLACE INTO photo_put VALUES (?,?,?,?,?,?)", (lib.id, c, g, *more))
            self.db.executemany("DELETE FROM photo_right WHERE library = ? AND path = ?", [(lib.id, a) for a, _, many in moves if not many])  # it was right where it was
            if folders:
                for p, in self.db.execute("SELECT path FROM photo_right WHERE library = ?", (lib.id,)).fetchall():
                    if (c := now(p)) != p:
                        self.db.execute("UPDATE OR REPLACE photo_right SET path = ? WHERE library = ? AND path = ?", (c, lib.id, p))
            for row, a, b in self.db.execute("SELECT rowid, src, dst FROM photo_moves WHERE library = ? AND undone = 0", (lib.id,)).fetchall():
                if (c := now(a), d := files.get(b) or now(b)) != (a, b):
                    self.db.execute("UPDATE photo_moves SET src = ?, dst = ? WHERE rowid = ?", (c, d, row))

    def remove(self, lib: Library) -> None:
        with self.lock:
            self.db.execute("DELETE FROM libraries WHERE id = ?", (lib.id,))
            for table in ("photo_moves", "photo_reading", "photo_ways", "photo_right", "photo_put"):
                self.db.execute(f"DELETE FROM {table} WHERE library = ?", (lib.id,))

    # ── photos the person said are where they belong, whatever the policy says
    def right(self, lib: str) -> list[str]:
        with self.lock:
            return [p for p, in self.db.execute("SELECT path FROM photo_right WHERE library = ?", (lib,))]

    def belong(self, lib: str, uid: str, paths: list[str], right: bool = True) -> None:
        with self.lock:
            if right:
                self.db.executemany("INSERT OR REPLACE INTO photo_right VALUES (?,?,?,?)", [(lib, p, uid, time.time()) for p in paths])
            else:
                self.db.executemany("DELETE FROM photo_right WHERE library = ? AND path = ?", [(lib, p) for p in paths])

    # ── where the person decided that photos go, while their files are where they were
    def puts(self, lib: str) -> dict[str, tuple[str, bool]]:
        """Of each such photo (its path) the folder of the place, and whether that was the person's own choice, not the policy's. In the order it was decided."""
        with self.lock:
            return {p: (f, bool(own)) for p, f, own in self.db.execute("SELECT path, folder, own FROM photo_put WHERE library = ? ORDER BY at, rowid", (lib,))}

    def put(self, lib: str, uid: str, to: dict[str, tuple[str, bool]]) -> None:
        with self.lock:
            self.db.executemany("INSERT OR REPLACE INTO photo_put VALUES (?,?,?,?,?,?)", [(lib, p, f, int(own), uid, time.time()) for p, (f, own) in to.items()])

    def unput(self, lib: str, paths: Iterable[str]) -> None:
        with self.lock:
            self.db.executemany("DELETE FROM photo_put WHERE library = ? AND path = ?", [(lib, p) for p in paths])

    def moved(self, lib: str, batch: str, uid: str, pairs: list[tuple[str, str]]) -> None:
        now = time.time()
        with self.lock:
            self.db.executemany("INSERT INTO photo_moves VALUES (?,?,?,?,?,?,0)", [(lib, batch, uid, now, a, b) for a, b in pairs])
            self.db.execute("DELETE FROM photo_moves WHERE at < ?", (now - KEPT,))

    def moves(self, lib: str, n: int = 30) -> list[dict[str, Any]]:
        with self.lock:
            rows = self.db.execute("SELECT batch, uid, MAX(at), COUNT(*), MAX(undone), COUNT(DISTINCT rtrim(dst, replace(dst, '/', ''))), MIN(dst) FROM photo_moves WHERE library = ? GROUP BY batch ORDER BY 3 DESC LIMIT ?", (lib, n)).fetchall()
        return [{"batch": b, "uid": u, "at": at, "n": k, "undone": bool(x), "folders": f, "to": d.rpartition("/")[0], "trash": under(d, filecore.TRASH)} for b, u, at, k, x, f, d in rows]

    def batch(self, lib: str, batch: str) -> list[tuple[str, str]]:
        with self.lock:
            return self.db.execute("SELECT src, dst FROM photo_moves WHERE library = ? AND batch = ? AND undone = 0", (lib, batch)).fetchall()

    def undone(self, lib: str, batch: str) -> None:
        with self.lock:
            self.db.execute("UPDATE photo_moves SET undone = 1 WHERE library = ? AND batch = ?", (lib, batch))

    # ── a person's reading
    def reading(self, lib: str, uid: str) -> dict[str, Any]:
        """Where the person is in each book, what they read last first; and how they read the books of a folder, likewise."""
        with self.lock:
            at = self.db.execute("SELECT folder, page, at, pages, seen FROM photo_reading WHERE library = ? AND uid = ? ORDER BY seen DESC", (lib, uid)).fetchall()
            ways = self.db.execute("SELECT folder, how FROM photo_ways WHERE library = ? AND uid = ? ORDER BY seen DESC", (lib, uid)).fetchall()
        return {"reading": [{"folder": f, "page": p, "at": i, "of": n, "seen": s} for f, p, i, n, s in at], "ways": [{"folder": f, "how": json.loads(h)} for f, h in ways]}

    def read(self, lib: str, uid: str, folder: str, page: str, at: int, pages: int) -> None:
        with self.lock:
            if at < 0:
                self.db.execute("DELETE FROM photo_reading WHERE library = ? AND uid = ? AND folder = ?", (lib, uid, folder))
            else:
                self.db.execute("INSERT OR REPLACE INTO photo_reading VALUES (?,?,?,?,?,?,?)", (lib, uid, folder, page, at, pages, time.time()))
                self._last("photo_reading", lib, uid)

    def reads(self, lib: str, uid: str, folder: str, how: dict[str, Any]) -> None:
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO photo_ways VALUES (?,?,?,?,?)", (lib, uid, folder, json.dumps(how), time.time()))
            self._last("photo_ways", lib, uid)

    def _last(self, table: str, lib: str, uid: str) -> None:
        self.db.execute(f"DELETE FROM {table} WHERE library = ? AND uid = ? AND rowid IN (SELECT rowid FROM {table} WHERE library = ? AND uid = ? ORDER BY seen DESC LIMIT -1 OFFSET ?)", (lib, uid, lib, uid, SHELVED))

    def used(self, lib: str) -> dict[str, float]:
        with self.lock:
            rows = self.db.execute("SELECT dst, at FROM photo_moves WHERE library = ? AND undone = 0 ORDER BY at", (lib,)).fetchall()
        return {d.rpartition("/")[0]: at for d, at in rows if not under(d, filecore.TRASH)}


# ── the worker, one library at a time ─────────────────────────────────────


@dataclass
class Hands:
    """Who does the reading: a line of libraries and one process at a time (photowork.py), started when one is due. One with much
    to read does not keep the others waiting: after SLICE it is told to end where it is, and goes on when its turn comes again."""
    run: Callable[[dict[str, Any], threading.Event], dict[str, Any] | None]  # what it is told, when it is to end -> what it did
    due: Callable[[str, bool], dict[str, Any] | None]  # a library's id, whether its folders are walked -> what the worker is told; None: it cannot be reached now
    every: Callable[[], list[str]]
    waiting: list[str] = field(default_factory=list)
    walks: set[str] = field(default_factory=set)  # of those, whose folders are to be walked: the others are only gone on with
    at: str = ""
    out: str = ""  # one that is not looked after any more (`drop`)
    later: dict[str, float] = field(default_factory=dict)  # those that have something to do in a while (`due` of what it did), and when
    hour: float = field(default_factory=lambda: time.monotonic() + HOURLY)  # when all are walked again
    ended: threading.Event = field(default_factory=threading.Event)
    turn: threading.Condition = field(default_factory=threading.Condition)
    thread: threading.Thread | None = None
    stopped: bool = False

    def ask(self, lib: str, walk: bool = True, first: bool = False, anew: bool = False) -> None:
        """`first`: before the others that wait. `anew`: what it was told is not so any more, so it does not go on with that."""
        with self.turn:
            if walk:
                self.walks.add(lib)
            if first and lib in self.waiting:
                self.waiting.remove(lib)
            if lib not in self.waiting:
                self.waiting.insert(0 if first else len(self.waiting), lib)
            if anew and self.at == lib:
                self.ended.set()
            if self.thread is None and not self.stopped:
                self.thread = threading.Thread(target=self._go, name="photos", daemon=True)
                self.thread.start()
            self.turn.notify_all()

    def busy(self, lib: str) -> bool:
        return self.at == lib or lib in self.waiting

    def drop(self, lib: str, wait: float = 60.0) -> bool:
        """Lets go of a library, at once or as soon as the worker is off it. False: it is at it still."""
        with self.turn:
            if lib in self.waiting:
                self.waiting.remove(lib)
            self.later.pop(lib, None)
            if self.at == lib:
                self.out = lib
                self.ended.set()
            return self.turn.wait_for(lambda: self.at != lib, wait)

    def _mind(self, lib: str, ended: threading.Event, done: threading.Event) -> None:
        """Ends it when its time is over and another waits."""
        begun = time.monotonic()
        while not done.wait(0.5):
            if time.monotonic() - begun > SLICE and any(x != lib for x in list(self.waiting)):
                ended.set()

    def _go(self) -> None:
        while not self.stopped:
            with self.turn:
                if not self.waiting:
                    self.turn.wait(max(0.0, min([self.hour, *self.later.values()]) - time.monotonic()))
                    now = time.monotonic()
                    if not self.waiting and now >= self.hour:
                        self.waiting += self.every()
                        self.walks.update(self.waiting)
                        self.hour = now + HOURLY
                    self.waiting += [x for x, at in self.later.items() if at <= now and x not in self.waiting]
                if not self.waiting:
                    continue
                self.at = lib = self.waiting.pop(0)
                self.later.pop(lib, None)
                self.ended = ended = threading.Event()
                walk = lib in self.walks
                self.walks.discard(lib)
            done = threading.Event()
            threading.Thread(target=self._mind, args=(lib, ended, done), name="photos-turn", daemon=True).start()
            did: dict[str, Any] | None = None
            try:
                if d := self.due(lib, walk):
                    did = self.run(d, ended)
            except Exception:  # noqa: BLE001 — the next library is not held up by this one
                log.exception("photos: %s", lib)
            finally:
                done.set()
                with self.turn:
                    if ended.is_set() and did is not None and self.out != lib:  # it goes on after the others
                        if did.get("again"):
                            self.walks.add(lib)
                        if lib not in self.waiting:
                            self.waiting.append(lib)
                    elif did and did.get("due") and self.out != lib:
                        self.later[lib] = time.monotonic() + did["due"]
                    self.at = self.out = ""
                    self.turn.notify_all()


def process(d: dict[str, Any], ended: threading.Event) -> dict[str, Any] | None:
    """The worker as a process: what it says goes to the service's log when it ends badly."""
    p = subprocess.Popen([sys.executable, "-m", "portal.photowork", "index"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         env={**os.environ, "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"})  # it has threads of its own, and theirs beside those take three times as long
    said: str | None = json.dumps(d)
    told = False
    while True:
        try:
            out, wrong = p.communicate(said, timeout=0.5)
            break
        except subprocess.TimeoutExpired:
            said = None
            if ended.is_set() and not told:
                p.terminate()
                told = True
    if p.returncode:
        log.error("photos: the reading of %s ended with %s: %s", d["index"], p.returncode, wrong[-2000:])
        return None
    return json.loads(out)


# ── the service's part ────────────────────────────────────────────────────


@dataclass
class Reach:
    """What the vault service lends: who asks, whose groups, which places, a place's files, a request's JSON."""
    gate: Callable[[Request], str]
    owners: Callable[[str], list[str]]
    storage: Callable[[str], list[dict]]
    place_of: Callable[[str, str], filecore.Storage]
    body_of: Callable[[Request], Awaitable[dict]]
    key: Callable[[str], str]


@dataclass
class Photos:
    """What the vault service has of the photo folders: whether one is being read, and whom it tells of what its other pages did."""
    busy: Callable[[str], bool]
    follow: Callable[..., None]


def mount(app: FastAPI, reach: Reach, db: sqlite3.Connection, lock: Any, data: Path, model: str = "", threads: int = 0,
          run: Callable[[dict[str, Any], threading.Event], dict[str, Any] | None] = process) -> Photos:
    kept = Kept(db, lock)
    open_lock = threading.RLock()
    indexes: dict[str, Index] = {}
    shelves: dict[str, tuple[tuple, float, float, photorules.Shelf]] = {}  # library -> (what it was made from, made, asked, the rows)
    taught: dict[str, tuple[str, photoeye.Eye | None]] = {}  # library -> how its folders taught it to look, and which time that was
    asked_by: dict[str, str] = {}  # whose way into the storage the worker may use: who opened the library last
    folder = Path(model) if model else None

    def eye() -> dict[str, Any] | None:
        """The model, when the photos app's build has it."""
        try:
            return json.loads((folder / "model.json").read_text()) if folder else None
        except (OSError, ValueError):
            return None

    def index_of(lib: Library) -> Index:
        with open_lock:
            at = indexes.get(lib.id)
            if at is None:
                at = indexes[lib.id] = Index(photoindex.owner_dir(data, lib.id), mend=True)
            return at

    def library(uid: str, lid: str) -> Library:
        lib = next((x for x in kept.of(reach.owners(uid)) if x.id == lid), None)
        if lib is None:
            raise PhotoError(404, t("그런 사진 폴더가 없습니다."))
        asked_by[lid] = uid
        return lib

    def place(uid: str, lib: Library) -> filecore.Storage:
        return reach.place_of(uid, reach.key(lib.place))

    def due(lid: str, walk: bool) -> dict[str, Any] | None:
        lib = next((x for x in kept.all() if x.id == lid), None)
        if lib is None:
            return None
        try:
            at = reach.place_of(asked_by.get(lid, lib.by), reach.key(lib.place))
            if at.kind(lib.path) != "dir":
                return None
            root = at.top
        except ValueError:  # not staged, or whoever added it is of the project no more, or its folder is gone: when someone opens it again
            return None
        said = eye()
        return {"index": str(index_of(lib).folder), "root": str(root), "top": lib.path, "inbox": lib.inbox, "books": lib.books, "leave": lib.leave, "threads": max(1, threads), "walk": walk,
                "model": str(folder) if said and threads else "", "policy": None if "" in lib.books else lib.policy, "used": used(lib), "right": kept.right(lib.id), "put": {p: f for p, (f, _) in kept.puts(lib.id).items()}}

    hands = Hands(run, due, lambda: [x.id for x in kept.all()])

    def used(lib: Library) -> dict[str, float]:
        """The folders photos were put into from the pages, as the library names them, and when."""
        return {label(f, lib.path): w for f, w in kept.used(lib.id).items()}

    def shelf(lib: Library) -> photorules.Shelf:
        at, now = index_of(lib), time.monotonic()
        made = (at.turn, json.dumps([lib.path, lib.inbox, lib.leave, lib.books]))
        with open_lock:
            for k in [k for k, x in shelves.items() if now - x[2] > IDLE and k != lib.id]:
                del shelves[k]
            had = shelves.get(lib.id)
            if had and (had[0] == made or (had[0][1] == made[1] and hands.at == lib.id and now - had[1] < FRESH)):
                shelves[lib.id] = (*had[:2], now, had[3])
                return had[3]
        out = at.shelf(lib.path, lib.inbox, lib.leave, used(lib), books=lib.books, had=had and had[3])
        time_ = json.loads(at.said("judged") or "{}").get("eye", "")
        if taught.get(lib.id, ("", None))[0] != time_:
            taught[lib.id] = time_, photoeye.kept(at.folder)
        if out.eye is not (now_eye := taught.get(lib.id, ("", None))[1]):
            out.eye = now_eye
            out.untaught()
        with open_lock:
            shelves[lib.id] = (made, now, now, out)
        return out

    arranged: dict[str, tuple[photorules.Shelf, Any, photorules.Shelf]] = {}

    def puts(lib: Library) -> dict[int, tuple[str, bool]]:
        """The photos the person decided on: the folder, as the library names it, and whether it was their own choice."""
        was = kept.puts(lib.id)
        ids = index_of(lib).ids(list(was)) if was else {}
        return {ids[p]: (label(f, lib.path), own) for p, (f, own) in was.items() if p in ids}

    def arrange(lib: Library) -> photorules.Shelf:
        """The photos where the person has decided that they go: what the sorting goes by. Everywhere else they are where their files are."""
        s, put = shelf(lib), puts(lib)
        had = arranged.get(lib.id)
        if had is None or had[0] is not s or had[1] != put:
            had = arranged[lib.id] = s, put, s.placed({i: f for i, (f, _) in put.items()})
        return had[2]

    def anew(lib: Library) -> None:
        """What a page asks for next is made of the rows as they are now, whatever the worker is at."""
        index_of(lib).changed()
        with open_lock:
            shelves.pop(lib.id, None)

    def tops(lib: Library) -> list[str]:
        """Where the photos of a library are: its folder, and those outside it that new ones come from."""
        return [lib.path, *(full(x, lib.path) for x in lib.inbox if x.startswith("/"))]

    def holds_(lib: Library) -> Callable[[str], bool]:
        """Whether a file of the place is a photo of this library: a picture in one of its folders."""
        within = tops(lib)
        return lambda path: photoindex.is_picture(path.rpartition("/")[2]) and any(under(path, x) and not any(p.startswith(".") for p in path[len(x):].split("/")) for x in within)

    def followed(lib: Library, uid: str, stamp: Stamp, moves: list[tuple[str, str]], gone: list[str], came: list[str]) -> None:
        if not any(under(p, x) or under(x, p) for p in {*(p for m in moves for p in m), *gone, *came} for x in tops(lib)):
            return  # nothing of it
        at, is_zip, had = index_of(lib), photozip.is_zip, holds_(lib)
        at.stir()
        file = {p: stamp(p) for p in [*(b for _, b in moves), *came]}  # None: a folder
        kept.follow(lib, [(a, b, file[b] is None or (is_zip(a) and is_zip(b))) for a, b in moves])
        holds = holds_(lib)
        away = [(p, None) for p in gone if not under(lib.path, p)]  # not its own folder: the rows wait for that to be back
        n = at.follow([*((a, None if file[b] and is_zip(a) and not is_zip(b) else b) for a, b in moves), *away], holds)

        def inner(p: str) -> str:
            """A photo there could be in it: what is in a folder, or in a zip, is for the worker to find."""
            return f"{p}/x.jpg" if file.get(p) is None or is_zip(p) else p
        new = [b for a, b in moves if holds(inner(b)) and not had(inner(b).replace(b, a, 1))] + [p for p in came if holds(inner(p)) or under(lib.path, p)]
        at.first({p: file[p] for p in new if inner(p) == p})
        if n or new:
            anew(lib)
        if new or hands.busy(lib.id):  # the walk under way is lost
            asked_by.setdefault(lib.id, uid)
            hands.ask(lib.id)
        elif n and "" not in lib.books:  # each folder is what is in it: what is said of the others is asked anew
            asked_by.setdefault(lib.id, uid)
            hands.ask(lib.id, walk=False)

    def follow(uid: str, place: str, stamp: Stamp, moves: Iterable[tuple[str, str]] = (), gone: Iterable[str] = (), came: Iterable[str] = ()) -> None:
        """A page moved, deleted or put files in a place: the libraries there have it now, not after the next walk. The files are where
        they are, whatever becomes of this: what goes wrong here is set right by that walk."""
        for lib in kept.all():
            if lib.place == place:
                try:
                    followed(lib, uid, stamp, list(moves), list(gone), list(came))
                except Exception:  # noqa: BLE001
                    log.exception("photos: %s did not follow", lib.id)

    def there(uid: str, lib: Library) -> bool:
        """Whether a library's folder is where it was. A place that cannot be reached now says nothing of it."""
        try:
            return place(uid, lib).kind(lib.path) == "dir"
        except ValueError as e:
            return getattr(e, "status", 0) != 404

    def said(lib: Library) -> dict[str, Any]:
        return {"id": lib.id, "name": lib.name, "group": lib.uid[1:] if lib.uid.startswith("@") else None, "place": reach.key(lib.place), "path": lib.path,
                "inbox": lib.inbox, "leave": lib.leave, "books": lib.books, "taken": lib.taken, "created": lib.created}

    def held(at: Index) -> dict[str, Any]:
        """How the photos that are put away were held to the policy last: `round`, by which a page knows that there is something
        new; when that was; whether it goes on; and how many folders are not what they were since all were asked."""
        d = json.loads(at.said("judged") or "{}")
        return {"round": d.get("round", 0) - bool(d.get("open")), "at": d.get("at"), "open": bool(d.get("open")), "stirred": len(at.stirred()), "eye": d.get("eye", "")}

    def shown(s: photorules.Shelf, i: int) -> dict[str, Any]:
        return {"id": int(s.ids[i]), "name": s.names[i], "folder": s.folders[s.folder[i]], "width": int(s.width[i]), "height": int(s.height[i]),
                "taken": None if np.isnan(s.taken[i]) else float(s.taken[i]), "own": bool(s.own[i]), "camera": s.camera[i],
                "at": None if np.isnan(s.lat[i]) else [round(float(s.lat[i]), 6), round(float(s.lon[i]), 6)]}

    def pages(lib: Library) -> list[str]:
        """The folders of books as the storage place names them."""
        return [full(x, lib.path) for x in lib.books]

    def folder_name(v: Any) -> str:
        return photorules._folder(v)

    def whole(d: Any, key: str, most: int, least: int = 0, plain: int = 0) -> int:
        try:
            return max(least, min(most, int(d.get(key, plain))))
        except (TypeError, ValueError):
            return max(least, plain)

    @app.exception_handler(PhotoError)
    async def photo_error(request: Request, e: PhotoError):  # noqa: ANN202
        return JSONResponse({"error": {"code": e.code, "message": str(e)} if e.code else str(e)}, status_code=e.status)

    @app.exception_handler(photorules.PolicyError)
    async def policy_error(request: Request, e: photorules.PolicyError):  # noqa: ANN202
        return JSONResponse({"error": {"code": f"block:{e.block}", "message": str(e)} if e.block else str(e)}, status_code=400)

    # ── the libraries
    ALL = f"{PREFIX}/libraries"
    ONE = f"{ALL}/{{lid}}"

    @app.get(ALL)
    def libraries(request: Request):
        uid = reach.gate(request)
        places = reach.storage(uid)
        out = []
        for lib in kept.of(reach.owners(uid)):
            n, waiting, faces = index_of(lib).glance(lib.path, lib.inbox, lib.books)
            put = len(kept.puts(lib.id))
            out.append({**said(lib), "there": there(uid, lib), "photos": n, "put": put, "waiting": max(0, waiting - put), "faces": faces, "working": hands.busy(lib.id)})
        return {"libraries": out, "places": places, "looks": eye() is not None}

    @app.get(f"{PREFIX}/at")
    def at_place(request: Request):
        uid = reach.gate(request)
        return {"libraries": [said(lib) for lib in kept.of(reach.owners(uid)) if reach.key(lib.place) == request.query_params.get("place")]}

    @app.post(ALL)
    async def add(request: Request):
        uid = reach.gate(request)
        d = await reach.body_of(request)
        p = next((x for x in reach.storage(uid) if x["id"] and x["id"] == d.get("place")), None)
        if p is None or p["status"] != "ok":
            raise PhotoError(404, t("그런 저장소가 없습니다."))
        storage = reach.place_of(uid, p["id"])
        owner = f"@{p['group']}" if p["group"] else uid

        def one_more(asked: str, name: str = "") -> Library:
            path = "/".join(storage._parts(asked))
            if storage.kind(path) != "dir":
                raise PhotoError(400, t("폴더가 아닙니다: {path}", path=path))
            if len(kept.of([owner])) >= MOST:
                raise PhotoError(409, t("사진 폴더는 {n}개까지입니다.", n=MOST))
            lib = kept.add(owner, name[:60] or path.rpartition("/")[2] or p["path"].rstrip("/").rpartition("/")[2], p["path"], path, uid, d.get("books") is True)
            asked_by[lib.id] = uid
            return lib
        if d.get("paths") is None:
            lib = one_more(str(d.get("path") or ""), str(d.get("name") or "").strip())
            hands.ask(lib.id, first=True)
            return JSONResponse(said(lib), status_code=201)
        if not isinstance(d["paths"], list) or not d["paths"] or len(d["paths"]) > MOST:
            raise PhotoError(400, t("폴더의 목록을 주세요."))
        made, left = [], []
        for x in dict.fromkeys(str(x or "") for x in d["paths"]):
            try:
                made.append(one_more(x))
            except ValueError as e:
                left.append({"path": x, "why": str(e)})
        for lib in reversed(made):
            hands.ask(lib.id, first=True)
        return JSONResponse({"libraries": [said(x) for x in made], "left": left}, status_code=201 if made else 409)

    @app.get(ONE)
    def one(request: Request, lid: str):
        uid = reach.gate(request)
        lib = library(uid, lid)
        ro = place(uid, lib).ro
        at = index_of(lib)
        walked = float(at.said("walked") or 0)
        if time.time() - walked > max(AGAIN, OFTEN * float(at.said("walk took") or 0)) and not hands.busy(lid):
            hands.ask(lid)
        busy = hands.busy(lid)  # asked before the counts: when it is over, they are the last
        s = shelf(lib)
        n = np.bincount(s.folder, minlength=len(s.folders)) if len(s) else np.zeros(0, int)
        cover = {f: int(s.ids[i]) for f, i in s.covers.items()}
        m = eye() if "" not in lib.books else None
        put = arrange(lib)
        judge = put.examples & ~np.isin(put.ids, list(at.ids(kept.right(lib.id)).values()))  # of whom it is asked whether they fit

        def folders() -> list[dict[str, Any]]:
            inbox, books = set(lib.inbox), set(lib.books)
            return sorted(({"path": f, "n": int(n[i]), "cover": cover[i], "waiting": photoindex.waits(f, inbox), "target": bool(s.target[i]),
                            "book": photozip.zipped(f) or photoindex.within(f, books)}
                           for i, f in enumerate(s.folders)), key=lambda x: photorules.way(x["path"]))
        return {**said(lib), "ro": ro, "there": there(uid, lib), **at.counts(pages(lib), busy), **kept.reading(lib.id, uid), "waiting": int(put.waiting.sum()), "put": int(put.decided.sum()), "walked": walked, "working": busy,
                "looks": {"ready": m is not None, "here": bool(m and threads)}, "piles": {**at.piles(busy, pages(lib)), "judge": int((judge & ~put.decided).sum() if len(put.decided) else judge.sum())}, "held": held(at),
                "folders": s.keep("said", folders)}

    @app.get(f"{ONE}/now")
    def now(request: Request, lid: str):
        """How far the reading is: what a page that is open asks every few seconds, in place of the whole of the library."""
        lib = library(reach.gate(request), lid)
        busy = hands.busy(lid)
        return {**index_of(lib).counts(pages(lib), busy), "working": busy, "held": held(index_of(lib)), "asked": index_of(lib).guessed()}

    @app.patch(ONE)
    async def change(request: Request, lid: str):
        uid = reach.gate(request)
        lib = library(uid, lid)
        d = await reach.body_of(request)
        if "path" in d:  # its folder was moved where no page saw it
            st = place(uid, lib)
            path = "/".join(st._parts(str(d["path"] or "")))
            if st.kind(path) != "dir":
                raise PhotoError(400, t("폴더가 아닙니다: {path}", path=path))
            if any(x.id != lid and (x.uid, x.place, x.path) == (lib.uid, lib.place, path) for x in kept.all()):
                raise PhotoError(409, t("이미 사진 폴더로 쓰는 폴더입니다."))
            if path != lib.path:
                await anyio.to_thread.run_sync(resettle, lib, path)
        new: dict[str, Any] = {}
        if "name" in d:
            new["name"] = str(d["name"] or "").strip()[:60]
            if not new["name"]:
                raise PhotoError(400, t("이름을 적으세요."))
        for k in ("inbox", "leave", "books"):
            if k in d:
                if not isinstance(d[k], list) or len(d[k]) > FOLDERS:
                    raise PhotoError(400, t("폴더의 목록을 주세요."))
                new[k] = list(dict.fromkeys(folder_name(x) for x in d[k]))
        if "taken" in d:
            new["taken"] = photonames.rule(d["taken"])
        if "policy" in d:
            new["policy"] = photorules.policy(d["policy"])
            told = blockflow.unlaid(new["policy"]) != blockflow.unlaid(lib.policy)  # a block that only stands elsewhere says what it said
            if told:
                new["trial"] = {}
        moved = any(set(new.get(k, getattr(lib, k))) != set(getattr(lib, k)) for k in ("inbox", "books"))
        if moved or set(new.get("leave", lib.leave)) != set(lib.leave):
            new["trial"] = {}  # it was counted on other folders
        kept.change(lib, **new)
        if moved or "leave" in new or ("policy" in new and told):  # another folder's photos come in, or go, or are to be looked at; or all are held to another policy
            hands.ask(lid, walk=moved, anew=True)
        return said(lib)

    def resettle(lib: Library, path: str) -> None:
        """The library's folder is this one: what is known of the photos, and said of the folders in it, holds for it."""
        was = lib.path
        kept.change(lib, path=path, inbox=[label(full(x, was), path) if x.startswith("/") else x for x in lib.inbox])
        index_of(lib).stir()
        index_of(lib).follow([(was, path)], holds_(lib))
        anew(lib)
        hands.ask(lib.id)

    @app.delete(ONE)
    def remove(request: Request, lid: str):
        lib = library(reach.gate(request), lid)
        if not hands.drop(lid):
            raise PhotoError(409, t("사진을 읽는 중입니다. 조금 뒤에 다시 빼 주세요."))
        kept.remove(lib)
        with open_lock:
            shelves.pop(lid, None)
            taught.pop(lid, None)
            if at := indexes.pop(lid, None):
                at.close()
        photoindex.forget(photoindex.owner_dir(data, lid))
        return Response(status_code=204)

    @app.post(f"{ONE}/look-again")
    async def look_again(request: Request, lid: str):
        lib = library(reach.gate(request), lid)
        if (await request.body()) and (await reach.body_of(request)).get("all") is True:
            index_of(lib).say("judge all", "1")
        hands.ask(lid, first=True)
        return {"working": True}

    @app.get(f"{ONE}/faults")
    def faults(request: Request, lid: str):
        lib = library(reach.gate(request), lid)
        return {"faults": [{"path": p, "why": t(WHY[w]) if w in WHY else w} for p, w in index_of(lib).faults()]}

    @app.get(f"{ONE}/thumbs")
    def thumbs(request: Request, lid: str):
        lib = library(reach.gate(request), lid)
        ids = [int(x) for x in request.query_params.get("ids", "").split(",") if x.isdigit()][:PACK]
        at = index_of(lib)
        there = list(at.smalls(ids))
        later = at.want(sorted(set(ids) - {x["id"] for x, _ in there}, key=ids.index))  # the page asks for these again
        return Response(photoindex.pack(there, later=later), media_type="application/octet-stream", headers={"Cache-Control": "no-store" if later else "private, max-age=3600"})

    @app.get(f"{ONE}/page")
    def page(request: Request, lid: str):
        uid = reach.gate(request)
        lib = library(uid, lid)
        path = request.query_params.get("path", "")
        if not photozip.zipped(path) or not index_of(lib).ids([path]):
            raise PhotoError(404, t("그런 쪽이 없습니다."))
        try:
            with photozip.Zips(place(uid, lib), photoindex.is_picture) as z:
                data = z.page(path)
        except photozip.Shut as e:
            raise PhotoError(409, t(WHY[str(e)])) from e
        if data is None:  # in a folder that is named like a zip
            f, _ = place(uid, lib).open_file(path)
            with f:
                data = f.read()
        return Response(data, headers=filecore.shown(path.rpartition("/")[2]))

    # ── finding
    @app.post(f"{ONE}/find")
    async def find(request: Request, lid: str):
        lib = library(reach.gate(request), lid)
        d = await reach.body_of(request)
        where = photorules.conditions(d.get("where") or {})
        return await anyio.to_thread.run_sync(found, lib, d, where)

    def look_at(picture: bytes) -> np.ndarray:
        """What is in a small picture a page sent: seen by the worker's eye, in a process of its own."""
        if not eye():
            raise PhotoError(409, t("모습으로 찾는 모델이 이 사이트에 아직 없습니다."), "no-model")
        r = subprocess.run([sys.executable, "-m", "portal.photowork", "look", json.dumps({"model": str(folder)})], input=picture, capture_output=True, timeout=60)
        if r.returncode or not r.stdout:
            raise PhotoError(400, t("이 그림을 읽지 못했습니다."))
        return np.frombuffer(r.stdout, np.int8)

    def found(lib: Library, d: dict, where: dict) -> dict[str, Any]:
        s, asked, but = shelf(lib), None, None
        if d.get("like") is not None:
            but = whole(d, "like", 2 ** 62)
            asked = index_of(lib).look_of(but)
            if asked is None:
                raise PhotoError(409, t("아직 살펴보지 않은 사진입니다. 조금 뒤에 다시 찾아 주세요."), "not-yet")
        elif d.get("look") or d.get("picture"):
            try:
                raw = base64.b64decode(str(d.get("look") or d.get("picture")), validate=True)
            except (binascii.Error, ValueError) as e:
                raise PhotoError(400, t("이 그림을 읽지 못했습니다.")) from e
            if len(raw) > PICTURE:
                raise PhotoError(413, t("이 그림을 읽지 못했습니다."))
            asked = np.frombuffer(raw, np.int8) if d.get("look") else look_at(raw)
            if len(asked) != s.look.shape[1] or not asked.any():
                raise PhotoError(400, t("이 그림을 읽지 못했습니다."))
        folder = folder_name(d["folder"]) if d.get("folder") is not None else None
        if folder is not None:
            index_of(lib).opened(full(folder, lib.path))
        rows, near = photorules.find(s, asked, where, but, folder, d.get("order") == "name")
        at, most = whole(d, "offset", 10 ** 9), PAGE if folder is None else PAGES
        n = whole(d, "n", most, 1, most)
        name = next((k for k, i in enumerate(rows) if s.names[i] == d["name"]), None) if d.get("name") else None
        if name is not None:
            n = min(max(n, name + 1 - at), most)
        return {"total": len(rows), **({"at": name} if d.get("name") else {}), **({"spans": spans(s, rows)} if d.get("spans") and asked is None and d.get("order") != "name" else {}), "photos": [shown(s, i) | ({"near": round(float(near[at + k]), 3)} if len(near) else {}) for k, i in enumerate(rows[at:at + n])]}

    def spans(s: Any, rows: np.ndarray) -> list[dict[str, Any]]:
        """Where each day begins among rows ordered by the time they were taken (the newest first, those of no time last):
        its first row's time, on the camera's clock, and its place (site-frame U121: a list's rail is the whole of it)."""
        taken = s.taken[rows]
        day = np.where(np.isnan(taken), -1.0, np.floor(taken / 86400.0))
        first = np.flatnonzero(np.r_[True, day[1:] != day[:-1]]) if len(rows) else np.zeros(0, np.int64)
        return [{"at": None if np.isnan(taken[k]) else float(taken[k]), "first": int(k)} for k in first]

    # ── the policy
    @app.get(f"{ONE}/policy")
    def policy(request: Request, lid: str):
        lib = library(reach.gate(request), lid)
        return {"policy": lib.policy, "trial": {k: v for k, v in lib.trial.items() if k != "eye"}, "tables": photorules.tables(shelf(lib))}

    @app.post(f"{ONE}/try")
    async def try_(request: Request, lid: str):
        lib = library(reach.gate(request), lid)
        d = await reach.body_of(request)
        p = photorules.policy(d.get("policy"))
        ids = {x for x in (d.get("photos") or [])[:PACK] if isinstance(x, int)}

        def go() -> tuple[dict[str, Any], list[dict[str, Any]]]:
            s = shelf(lib)
            rows = np.flatnonzero(np.isin(s.ids, list(ids))) if ids else np.zeros(0, np.int64)
            went = photorules.walk(p, s, rows)
            return photorules.trial(p, s), [{"id": int(s.ids[i]), "to": to, "way": way, "got": got} for i, to, way, got in zip(rows, went.folders, went.ways, went.known.got)]
        out, went = await anyio.to_thread.run_sync(go)
        if p == lib.policy:
            kept.change(lib, trial=out | {"eye": held(index_of(lib))["eye"]})
        return {"trial": out, "went": went}

    @app.post(f"{ONE}/holds")
    async def holds(request: Request, lid: str):
        """What a block that is being written says of the photos that come to it (`policy`, `block`), or conditions alone (`if`)
        of all: how many, of how many, and of a few what it caught or made ("": the folder it names). `known`: what the variables
        there are hold for the first of them. `near`: how many have what they are to start or end with, but elsewhere, and one of them;
        `cased`: how many only differ in large and small letters."""
        lib = library(reach.gate(request), lid)
        d = await reach.body_of(request)
        flow, block = (d.get("policy"), str(d.get("block"))) if d.get("block") else ({"start": "q", "blocks": [{"id": "q", "kind": "ask", "if": d.get("if") or {}}]}, "q")

        def some() -> dict[str, Any]:
            s = shelf(lib)
            trip, come, said = blockflow.tried(photorules.KIT, flow, block, s)
            ok = [(i, x) for i, x in zip(come, said) if x is not None]
            few = heapq.nsmallest(FEW, ok, key=lambda x: -np.nan_to_num(s.taken[x[0]], nan=-np.inf))
            one = few[0] if few else (come[0], {}) if come else None
            near, cased = blockflow.nearly(photorules.KIT, flow, block, s, said), blockflow.nearly(photorules.KIT, flow, block, s, said, case=True)
            return {"total": len(ok), "of": len(come), "photos": [shown(s, i) | {"caught": x} for i, x in few], "known": trip.known.all(one[0]) | one[1] if one else {},
                    "near": {"n": near[0], "text": near[1]} if near[0] else None, "cased": {"n": cased[0], "text": cased[1]} if cased[0] else None}
        try:
            return await anyio.to_thread.run_sync(some)
        except photorules.PolicyError as e:  # asked while it is being written: not there yet is an answer
            return {"wrong": str(e), "block": e.block if d.get("block") else ""}

    @app.post(f"{ONE}/fit")
    def fit(request: Request, lid: str):
        s = shelf(library(reach.gate(request), lid))
        p = photorules.policy(photorules.fit(s))
        return {"policy": p, "trial": photorules.trial(p, s)}

    @app.get(f"{ONE}/suggest")
    def suggest(request: Request, lid: str):
        """Photos together by the folder each would go to first: those that wait (`pool`), those that do not fit where they are (`astray`),
        or ROUND of those of a folder that is sorted again, as if they were not put away yet. One that would come to where it is stays."""
        lib, q = library(reach.gate(request), lid), request.query_params
        s = arrange(lib)
        if q.get("of") == "astray":
            return astray(lib, s, whole(q, "offset", 10 ** 9), "less" if q.get("level") == "less" else "plain")
        if s.examples.sum() > 1 and lib.trial.get("eye") != (now_eye := held(index_of(lib))["eye"]):  # counted on folders that were others
            kept.change(lib, trial=photorules.trial(lib.policy, shelf(lib)) | {"eye": now_eye})
        if q.get("of") != "folder":
            return pool(lib, s, whole(q, "offset", 10 ** 9))
        again, inside = folder_name(q.get("folder")), q.get("inside") == "1"
        of = np.array([under(f, again) for f in s.folders], bool)
        right = set(kept.right(lid))
        rows = np.array([i for i in np.flatnonzero(of[s.folder] & (s.target[s.folder] | s.waiting)) if not (len(s.decided) and s.decided[i]) and f"{s.paths[s.folder[i]]}/{s.names[i]}".lstrip("/") not in right], np.int64)
        rows = rows[np.argsort(np.nan_to_num(s.taken[rows], nan=np.inf), kind="stable")]
        at = whole(q, "offset", 10 ** 9)
        some = rows[at:at + ROUND]
        sure = (lib.trial.get("sure") or {}).get("score", 2)
        groups: dict[str, dict[str, Any]] = {}
        stay = 0
        for k in range(0, len(some), 128):
            part = some[k:k + 128]
            went = photorules.again(lib.policy, s, part, again if inside else None)
            for i, to, way, got in zip(part, went.folders, went.ways, went.known.got):
                own = s.folders[s.folder[i]]
                if not to or to[0]["folder"] == own:
                    stay += 1
                    continue
                to = [x for x in to if x["folder"] != own]
                g = groups.setdefault(to[0]["folder"], {"kind": "folder", "folder": to[0]["folder"], "new": to[0]["new"], "photos": []})
                g["photos"].append(shown(s, i) | {"to": to, "way": way, "got": got, "sure": to[0]["score"] >= sure})
        order = sorted(groups.values(), key=lambda g: (-sum(p["sure"] for p in g["photos"]), -len(g["photos"])))
        return {"total": len(rows), "offset": at, "round": len(some), "stay": stay, "groups": order, "sure": lib.trial.get("sure"), "unseen": int((s.norm[some] == 0).sum())}

    @app.post(f"{ONE}/offers")
    async def offers(request: Request, lid: str):
        lib = library(reach.gate(request), lid)
        ids = (await reach.body_of(request)).get("photos")
        if not isinstance(ids, list) or not ids or not all(isinstance(x, int) for x in ids):
            raise PhotoError(400, t("사진을 고르세요 (한 번에 {n}장까지).", n=MOVES))

        def go() -> dict[str, Any]:
            s = arrange(lib)
            rows = np.flatnonzero(np.isin(s.ids, ids[:10 * MOVES]))
            rows = np.array([i for i in rows if not photozip.zipped(s.folders[s.folder[i]])], np.int64)
            some = rows[np.unique(np.linspace(0, len(rows) - 1, min(len(rows), SPOKEN)).astype(np.int64))] if len(rows) else rows
            at = {s.folders[s.folder[i]] for i in rows}
            said = photorules.offered(lib.policy, s, some) if "" not in lib.books else []

            def best(of: str) -> list[dict[str, Any]]:
                """The folders that were said of them, the one that most was said for first."""
                for_: dict[str, dict[str, Any]] = {}
                for x in said:
                    for to in x[of]:
                        one = for_.setdefault(to["folder"], {"folder": to["folder"], "n": 0, "score": 0.0, "new": to["new"], "loose": x["loose"], "here": at == {to["folder"]}, "why": to["why"]})
                        one["n"] += 1
                        one["score"] += to["score"]
                return [x | {"score": round(x["score"] / x["n"], 3)} for x in sorted(for_.values(), key=lambda x: (x["loose"], -x["score"])) if x["score"] / x["n"] >= LEAST]
            folders = best("to")[:OFFERED]
            other = [x for x in best("other") if x["folder"] not in {y["folder"] for y in folders}][:OFFERED]
            there_ = set(s.folders)
            late = [f for f, _ in sorted(used(lib).items(), key=lambda x: -x[1]) if f in there_ and at != {f} and not photozip.zipped(f) and not any(x["folder"] == f for x in folders + other)]
            return {"of": len(rows), "asked": len(some), "folders": folders, "other": other, "lately": late[:LATELY]}
        return await anyio.to_thread.run_sync(go)

    def spoken(lib: Library, s: photorules.Shelf) -> tuple[np.ndarray, dict[int, dict[str, Any]], dict[int, int]]:
        """The photos that wait, the first taken first; what the policy, as it is now, says of each; and with whom those stand that it has no
        folder for. Of more than DIRECT it is what the worker said of them: of the ones it has not come to yet, and DIRECT that are asked here, there is none."""
        ix, rows = index_of(lib), np.flatnonzero(s.waiting)
        rows = rows[np.argsort(np.nan_to_num(s.taken[rows], nan=np.inf), kind="stable")]
        ids = s.ids[rows].tolist()

        def asked(some: np.ndarray) -> dict[int, dict[str, Any]]:
            return {int(s.ids[r]): x for k in range(0, len(some), 128) for r, x in zip(some[k:k + 128], photorules.guess(lib.policy, s, some[k:k + 128]))}
        if len(rows) <= photorules.DIRECT:
            said = asked(rows)
            alone = np.array([r for r, i in zip(rows, ids) if photorules.unsure(said[i])], np.int64)
            return rows, said, dict(zip(s.ids[alone].tolist(), photorules.kin(s, alone).tolist())) if len(alone) else {}
        key = photorules.told(lib.policy, lib.leave, lib.inbox)
        had = ix.guesses(key)
        new = asked(np.array([r for r, i in zip(rows[::-1], ids[::-1]) if i not in had][:photorules.DIRECT], np.int64))
        ix.guess(list(new.items()), 0, key)
        return rows, {i: x for i, (x, _, _) in had.items()} | new, {i: k for i, (_, k, _) in had.items()}

    def pool(lib: Library, s: photorules.Shelf, at: int) -> dict[str, Any]:
        """The photos that wait, all of them, so that what can be said of some is not behind those of which nothing can: first the folders
        the policy has for them, the surest before the others; then photos that have no folder but are of a kind (`kin`); then those with a folder that is
        hardly one, or that a rule puts out (`loose`); and at the end those of which nothing is known. ROUND photos at the most, from the group `at` on.
        Those the policy was not asked about yet are only counted (`later`)."""
        rows, said, lead = spoken(lib, s)
        sure = (lib.trial.get("sure") or {}).get("score", 2)
        groups: dict[tuple[str, Any], dict[str, Any]] = {}
        n = dict.fromkeys(("sure", "maybe", "kin", "weak", "none", "later"), 0)
        for r, i in zip(rows, s.ids[rows].tolist()):
            if (x := said.get(i)) is None:
                n["later"] += 1
                continue
            first = x["to"][0] if x["to"] else None
            if first and not photorules.unsure(x):
                kind, key = "sure" if first["score"] >= sure else "maybe", ("folder", first["folder"])
            elif lead.get(i):
                kind, key = "kin", ("kin", lead[i])
            else:
                kind, key = ("weak", ("weak", (first["folder"], x["loose"]))) if first else ("none", ("none", ""))
            n[kind] += 1
            g = groups.setdefault(key, {"kind": key[0], "folder": first["folder"] if first and key[0] != "kin" else None, "new": bool(first and first["new"] and key[0] != "kin"), "loose": x["loose"] and key[0] == "weak", "sure": 0, "sum": 0.0, "rows": []})
            g["sure"] += kind == "sure"
            g["sum"] += first["score"] if first else 0.0
            g["rows"].append((r, i, x))
        rank = {"folder": 0, "kin": 1, "weak": 2, "none": 3}
        order = sorted(groups.values(), key=lambda g: (rank[g["kind"]], -g["sure"], -(g["sum"] / len(g["rows"])) if g["kind"] == "weak" else 0, -len(g["rows"])))
        out, count = [], 0
        for g in order[at:]:
            if count >= ROUND:
                break
            some = g.pop("rows")
            if g["kind"] == "kin":  # the folders that are nearest to them all the same, and how a new one may begin
                near: dict[str, dict[str, Any]] = {}
                for _, _, x in some:
                    for to in x["to"]:
                        one = near.setdefault(to["folder"], {"folder": to["folder"], "new": to["new"], "loose": x["loose"], "score": 0.0})
                        one["score"] += to["score"] / len(some)
                g["near"] = [x | {"score": round(x["score"], 3)} for x in sorted(near.values(), key=lambda x: -x["score"])[:3]]
                g["hint"] = photorules.begins(s, np.array([r for r, _, _ in some]))
            g |= {"n": len(some), "ids": [i for _, i, _ in some[:MOVES]],
                  "photos": [shown(s, r) | {"to": x["to"], "way": x["way"], "got": x["got"], "sure": g["kind"] == "folder" and x["to"][0]["score"] >= sure} for r, _, x in some[:TOGETHER]]}
            del g["sum"]
            out.append(g)
            count += min(len(some), TOGETHER)
            at += 1
        return {"total": len(rows), "pairs": len(order), "offset": at, "round": count, "groups": out, "counts": n, "sure": lib.trial.get("sure"), "unseen": int((s.norm[rows] == 0).sum())}

    def astray(lib: Library, s: photorules.Shelf, at: int, level: str) -> dict[str, Any]:
        """The photos put away that do not fit where they are (the worker held them to the policy), together by the folder they are
        in and the one they would go to. `level`: those that do not plainly, or the ones that are doubtful ("less"): these are next, once the
        plain ones are seen to, so that it goes on for as long as the policy would have a photo elsewhere."""
        ix = index_of(lib)
        pairs, there_, out, n = ix.strays(level), set(s.paths), [], 0
        for own, best, many, _, enough in pairs[at:]:
            if n >= ROUND:
                break
            few = ix.stray(own, best, TOGETHER, level)
            ids = np.array([x for x, _, _ in few], np.int64)
            rows = np.searchsorted(s.ids, ids)
            ok = rows < len(s)
            ok[ok] &= s.ids[rows[ok]] == ids[ok]
            to, why = label(best, lib.path), ix.why([x for x, _, _ in few])
            photos = [shown(s, i) | {"to": [{"folder": to, "score": score, "new": best not in there_, "why": why.get(int(s.ids[i]), [])}], "way": [], "got": {}, "sure": level == "plain", "here": had}
                      for i, good, (_, score, had) in zip(rows, ok, few) if good]
            if photos:
                out.append({"kind": "astray", "folder": to, "from": label(own, lib.path), "new": best not in there_, "n": many, "enough": enough, "photos": photos})
            n += len(photos)
            at += 1
        return {"total": sum(p[2] for p in pairs), "pairs": len(pairs), "offset": at, "groups": out, "level": level, "answers": json.loads(ix.said("answers") or "[]"), "sure": None, "unseen": 0, "plainly": photoindex.PLAINLY, "enough": [photoindex.HARDLY_SURE, photoindex.SURELY]}

    @app.get(f"{ONE}/why")
    def why(request: Request, lid: str):
        """What speaks for a folder in the case of one photo, rule by rule, beside what does for the folder it is in (where it waits:
        for none), with the photos of each that are most like it. Asked of the folders as they are now."""
        lib, q = library(reach.gate(request), lid), request.query_params
        s = arrange(lib)
        row = np.flatnonzero(s.ids == whole(q, "photo", 2 ** 62))
        if not len(row):
            raise PhotoError(404, t("그런 사진이 없습니다."))
        i = int(row[0])
        own = None if s.waiting[i] else s.folders[s.folder[i]]
        folders = [folder_name(q.get("to")), *([own] if own is not None else [])]
        got = photorules.because(lib.policy, s, i, folders)
        return {"photo": shown(s, i), "folders": folders, **got, "near": [[shown(s, k) | {"near": x} for k, x in few] for few in got["near"]],
                "plainly": photoindex.PLAINLY, "enough": [photoindex.HARDLY_SURE, photoindex.SURELY]}

    # ── a name that is taken
    def called(rule: str, s: photorules.Shelf) -> dict[str, Any]:
        one = photonames.example(rule, s)
        return {"rule": rule, "example": one and {"name": one[0], "new": one[1]}}

    @app.get(f"{ONE}/names")
    def names(request: Request, lid: str):
        lib = library(reach.gate(request), lid)
        s = shelf(lib)
        words = photorules.tables()
        return {**called(lib.taken, s), "rules": [called(r, s) | {"label": t(w)} for r, w in photonames.RULES.items()],
                "own": [[photonames.N, t("빈 번호 (2부터)")], *(x for x in words["own"] if x[0] in photonames.OWNED)], "forms": words["forms"]}

    @app.post(f"{ONE}/names")
    async def name(request: Request, lid: str):
        lib = library(reach.gate(request), lid)
        try:
            return called(photonames.rule((await reach.body_of(request)).get("rule")), shelf(lib))
        except photorules.PolicyError as e:  # asked while it is being written: not there yet is an answer
            return {"wrong": str(e)}

    @app.post(f"{ONE}/right")
    async def right(request: Request, lid: str):
        uid = reach.gate(request)
        lib = library(uid, lid)
        d = await reach.body_of(request)
        ids = d.get("photos")
        if not isinstance(ids, list) or not ids or len(ids) > MOVES or not all(isinstance(x, int) for x in ids):
            raise PhotoError(400, t("사진을 고르세요 (한 번에 {n}장까지).", n=MOVES))
        at, belongs = index_of(lib), d.get("right") is not False
        paths = at.paths(ids)
        if belongs:
            at.answered(ids, False)
        kept.belong(lid, uid, list(paths.values()), belongs)
        at.unjudge(list(paths))
        at.changed()
        if not belongs:
            hands.ask(lid, walk=False)
        return {"n": len(paths)}

    # ── files that are one and the same
    def order_of(lib: Library, by: str) -> Callable[[tuple[Any, ...]], tuple[Any, ...]]:
        """Which of several is kept: the first in this order."""
        come, off = set(lib.inbox), {x for x in lib.leave if x}

        def placed(path: str) -> int:
            f = label(path.rpartition("/")[0], lib.path)
            return 2 if photoindex.waits(f, come) else 0 if photoindex.within(f, off) else 1  # what is left alone is not taken from, if another may be
        return {"full": lambda x: (-x[4] if len(x) > 4 else 0, -x[2], placed(x[1]), x[3], len(x[1]), natural(x[1])), "placed": lambda x: (placed(x[1]), x[3], len(x[1]), natural(x[1])), "old": lambda x: (x[3], placed(x[1]), len(x[1]), natural(x[1])),
                "short": lambda x: (x[1].count("/"), len(x[1]), x[3], natural(x[1]))}[by if by in KEEP else "full"]

    def sets_of(lib: Library) -> dict[str, list[list[tuple[Any, ...]]]]:
        photos, zips = index_of(lib).alike(pages(lib))
        return {"photos": photos, "zips": zips}

    @app.get(f"{ONE}/same")
    def same(request: Request, lid: str):
        lib, q = library(reach.gate(request), lid), request.query_params
        every = sets_of(lib)
        of = q.get("of") if q.get("of") in every else "photos"
        sets, order, at = every[of], order_of(lib, q.get("by", "")), whole(q, "offset", 10 ** 9)
        s = shelf(lib)
        row = {int(x): i for i, x in enumerate(s.ids)} if of != "zips" and sets else {}
        some = [sorted(x, key=order) for x in sets[at:at + COPIES]]
        return {"of": of, **{k: len(v) for k, v in every.items()}, "files": sum(len(x) - 1 for x in sets), "bytes": sum(sum(f[2] for f in x) - min(x, key=order)[2] for x in sets), "offset": at,
                "keep": [[k, t(v)] for k, v in KEEP.items()],
                "sets": [[(shown(s, row[i]) if i in row else {"id": i, "name": p.rpartition("/")[2], "folder": label(p.rpartition("/")[0], lib.path)}) | {"path": p, "size": n, "mtime": m, "other": bool(more) and more[1] != x[0][5]} for i, p, n, m, *more in x] for x in some]}

    @app.post(f"{ONE}/same")
    async def clear(request: Request, lid: str):
        """Of the photos that are the same bit for bit, and of the zips that are one file, one is kept, the others go to the trash: MOVES files at the most, `more` says how
        many sets are left. Each is looked at once more: one that is not what it was when it was found stays."""
        uid = reach.gate(request)
        lib = library(uid, lid)
        d = await reach.body_of(request)
        mine, but = ({str(x) for x in d.get(k) or []} for k in ("keep", "but"))
        batch = str(d.get("batch") or "")
        if not re.fullmatch(r"[0-9a-f]{12}", batch):
            batch = uuid.uuid4().hex[:12]

        def go() -> dict[str, Any]:
            of = str(d.get("of") or "photos")
            st, order = place(uid, lib), order_of(lib, str(d.get("by") or ""))
            st.writable()
            sets = [x for x in sets_of(lib).get(of, []) if not any(f[1] in but for f in x)]
            done: list[tuple[str, str]] = []
            left, freed, seen = [], 0, 0
            for x in sets:
                if len(done) >= MOVES:
                    break
                seen += 1
                first, *rest = sorted(x, key=lambda f: (f[1] not in mine, order(f)))
                if st.stamp(first[1]) != (first[2], first[3]):
                    left.append({"path": first[1], "why": t("그사이에 바뀐 파일이 있어 그대로 두었습니다.")})
                    continue
                for _, path, size, mtime, *_ in rest:
                    if st.stamp(path) != (size, mtime):
                        left.append({"path": path, "why": t("그사이에 바뀐 파일이 있어 그대로 두었습니다.")})
                        continue
                    try:
                        done.append((path, st.discard(path)))
                        freed += size
                    except ValueError as e:
                        left.append({"path": path, "why": str(e)})
            if done:
                follow(uid, lib.place, st.stamp, gone=[a for a, _ in done])
                kept.moved(lib.id, batch, uid, done)
            return {"moved": len(done), "bytes": freed, "left": left, "more": len(sets) - seen, "batch": batch}
        return await anyio.to_thread.run_sync(go)

    # ── moving
    def put(uid: str, lib: Library, pairs: list[tuple[str, str]], batch: str) -> dict[str, Any]:
        """Moves files of the place, each to its new path, never over a name taken: one that is gets another by the library's rule
        (photonames.py). What moved, with the new names, and what stayed with why."""
        st = place(uid, lib)
        st.writable()
        done, left, new = [], [], []
        there: dict[str, set[str]] = {}  # what stands in each folder photos come into
        number: dict[tuple[str, str], int] = {}  # of one name in one folder: the number to try next

        def free(src: str, folder: str, name: str) -> str:
            pid = index_of(lib).ids([src]).get(src)
            s = shelf(lib)
            row = np.flatnonzero(s.ids == pid) if pid is not None else ()
            out, k = photonames.other(lib.taken, name, photonames.holding(s, int(row[0]) if len(row) else None), there[folder], number.get((folder, photonames.plain(name)), 2))
            number[folder, photonames.plain(name)] = k
            return out

        def moved(src: str, dst: str) -> str:
            folder, _, name = dst.rpartition("/")
            if folder not in there:
                there[folder] = {photonames.plain(x) for x in st.names(folder)}
            is_taken = photonames.plain(name) in there[folder]
            if is_taken and not lib.taken:
                raise PhotoError(409, t("이미 있는 이름입니다: {path}", path=dst))
            for again in range(5):
                called_ = free(src, folder, name) if again or is_taken else name
                there[folder].add(photonames.plain(called_))
                try:
                    return st.move(src, f"{folder}/{called_}".lstrip("/"))
                except ValueError as e:
                    if getattr(e, "status", 0) != 409 or not lib.taken or again == 4:
                        raise
            raise AssertionError
        for src, dst in pairs:
            if src == dst:
                continue
            if photozip.split(st, src)[0] or photozip.split(st, dst)[0]:
                left.append({"path": src, "why": t("zip 안의 그림은 옮기지 않습니다.")})
                continue
            try:
                done.append((src, moved(src, dst)))
            except ValueError as e:
                left.append({"path": src, "why": str(e)})
                continue
            if (now_ := done[-1][1].rpartition("/")[2]) != dst.rpartition("/")[2]:
                new.append({"name": dst.rpartition("/")[2], "new": now_})
        if done:
            follow(uid, lib.place, st.stamp, done)
            if batch:
                kept.moved(lib.id, batch, uid, done)
        return {"moved": len(done), "left": left, "batch": batch if done else None, "named": new, "went": dict(done)}

    @app.post(f"{ONE}/move")
    async def move(request: Request, lid: str):
        uid = reach.gate(request)
        lib = library(uid, lid)
        d = await reach.body_of(request)
        asked = d.get("moves")
        if not isinstance(asked, list) or not asked or len(asked) > MOVES or not all(isinstance(m, dict) for m in asked):
            raise PhotoError(400, t("옮길 사진을 고르세요 (한 번에 {n}장까지).", n=MOVES))
        want = {whole(m, "id", 2 ** 62): full(folder_name(m.get("to")), lib.path) for m in asked}
        chosen = {whole(m, "id", 2 ** 62) for m in asked if m.get("own") is True}

        def go() -> dict[str, Any]:
            paths = index_of(lib).paths(list(want))
            to = {i: f"{x}/{paths[i].rpartition('/')[2]}" if x else paths[i].rpartition("/")[2] for i, x in want.items() if i in paths}
            out = put(uid, lib, [(paths[i], x) for i, x in to.items()], uuid.uuid4().hex[:12])
            went = out.pop("went")
            if some := [p for i, p in index_of(lib).paths(sorted(chosen)).items() if i in paths and p == went.get(paths[i])]:
                kept.belong(lid, uid, some)  # put there by hand, where the policy had said another: it is not said again
            if out["moved"]:
                hands.ask(lid, walk=False)  # they are held to the policy where they are now
            return out
        return await anyio.to_thread.run_sync(go)

    # ── decided first, and the files after it
    def decide_(uid: str, lib: Library, to: dict[int, tuple[str, bool]]) -> int:
        """These photos go there, says the person: it counts at once, as an example to the others, and their files stay where they are
        until the disk is brought to it. One that is there already is where it belongs. How many it was said of."""
        ix, s = index_of(lib), arrange(lib)
        paths, was = ix.paths(list(to)), {int(s.ids[r]): s.paths[s.folder[r]] for r in np.flatnonzero(np.isin(s.ids, list(to)))}
        ix.answered(list(paths), True)
        put, stay, stir = {}, [], defaultdict(int)
        for i, p in paths.items():
            folder, own = full(to[i][0], lib.path), to[i][1]
            if folder == p.rpartition("/")[0]:
                stay.append(p)
            elif not photozip.zipped(p):
                put[p] = folder, own
            for f in {folder, was.get(i, folder)} if folder != was.get(i) else ():
                stir[f] += 1
        kept.unput(lib.id, stay)
        kept.belong(lib.id, uid, stay)
        kept.put(lib.id, uid, put)
        ix.unjudge(list(paths))
        ix.stir_up(stir)
        ix.changed()
        return len(put) + len(stay)

    @app.post(f"{ONE}/decide")
    async def decide(request: Request, lid: str):
        """{moves: [{id, to, own?}]}, or {sure: true}: all that the policy is sure of. {photos}: these are undecided again; {all: true}: all are."""
        uid = reach.gate(request)
        lib = library(uid, lid)
        d = await reach.body_of(request)
        place(uid, lib).writable()
        asked = d.get("moves")

        def go() -> dict[str, Any]:
            if asked is not None:
                if not isinstance(asked, list) or not asked or len(asked) > MOVES or not all(isinstance(m, dict) for m in asked):
                    raise PhotoError(400, t("옮길 사진을 고르세요 (한 번에 {n}장까지).", n=MOVES))
                n = decide_(uid, lib, {whole(m, "id", 2 ** 62): (folder_name(m.get("to")), m.get("own") is True) for m in asked})
            elif d.get("sure") is True:
                s = arrange(lib)
                rows, said, _ = spoken(lib, s)
                sure = (lib.trial.get("sure") or {}).get("score", 2)
                to = {i: (x["to"][0]["folder"], False) for i in s.ids[rows].tolist() if (x := said.get(i)) and not photorules.unsure(x) and x["to"][0]["score"] >= sure}
                n = decide_(uid, lib, to) if to else 0
            else:
                was, ix = puts(lib), index_of(lib)
                ids = list(was) if d.get("all") is True else [x for x in d.get("photos") or [] if x in was]
                paths = ix.paths(ids)
                kept.unput(lib.id, paths.values())
                stir: dict[str, int] = defaultdict(int)
                for i, p in paths.items():
                    for f in (full(was[i][0], lib.path), p.rpartition("/")[0]):
                        stir[f] += 1
                ix.stir_up(stir)
                ix.changed()
                n = len(ids)
            if n:
                hands.ask(lid, walk=False)
            return {"n": n, "put": len(puts(lib))}
        return await anyio.to_thread.run_sync(go)

    @app.get(f"{ONE}/decided")
    def decided(request: Request, lid: str):
        """What was decided and is not on the disk yet, together by from where to where."""
        lib = library(reach.gate(request), lid)
        s, there_ = shelf(lib), set(shelf(lib).folders)
        groups: dict[tuple[str, str], dict[str, Any]] = {}
        row = {int(x): i for i, x in enumerate(s.ids)}
        for i, (to, _) in (was := puts(lib)).items():
            if i in row:
                own = s.folders[s.folder[row[i]]]
                groups.setdefault((own, to), {"kind": "put", "from": own, "folder": to, "new": to not in there_, "ids": []})["ids"].append(i)
        order = sorted(groups.values(), key=lambda g: -len(g["ids"]))
        return {"total": len(was), "groups": [g | {"n": len(g["ids"]), "ids": g["ids"][:MOVES], "photos": [shown(s, row[i]) for i in g["ids"][:TOGETHER]]} for g in order[:ROUND]]}

    @app.post(f"{ONE}/apply")
    async def apply(request: Request, lid: str):
        """Brings the disk to what was decided: MOVES files at the most, `more` says how many are left; `but`: these stay, for they could not
        be moved. One batch for all of it (`batch`), which is taken back like a move."""
        uid = reach.gate(request)
        lib = library(uid, lid)
        d = await reach.body_of(request)
        but, batch = {str(x) for x in d.get("but") or []}, str(d.get("batch") or "")
        if not re.fullmatch(r"[0-9a-f]{12}", batch):
            batch = uuid.uuid4().hex[:12]

        def go() -> dict[str, Any]:
            was = {p: x for p, x in kept.puts(lid).items() if p not in but}
            some = dict(list(was.items())[:MOVES])
            out = put(uid, lib, [(p, f"{f}/{p.rpartition('/')[2]}".lstrip("/")) for p, (f, _) in some.items()], batch)
            went = out.pop("went")
            kept.belong(lid, uid, [went[p] for p, (_, own) in some.items() if own and p in went])
            kept.unput(lid, went)
            if went:
                hands.ask(lid, walk=False)
            return out | {"batch": batch, "more": len(was) - len(some)}
        return await anyio.to_thread.run_sync(go)

    @app.get(f"{ONE}/moves")
    def moves(request: Request, lid: str):
        lib = library(reach.gate(request), lid)
        return {"moves": [m | {"to": label(m["to"], lib.path)} for m in kept.moves(lib.id)]}

    @app.post(f"{ONE}/undo")
    async def undo(request: Request, lid: str):
        uid = reach.gate(request)
        lib = library(uid, lid)
        d = await reach.body_of(request)
        batch = str(d.get("batch") or "")

        def go() -> dict[str, Any]:
            pairs = kept.batch(lib.id, batch)
            if not pairs:
                raise PhotoError(404, t("되돌릴 것이 없습니다."))
            place(uid, lib).writable()
            kept.undone(lib.id, batch)  # first: it says where they were put, not where they are now
            out = put(uid, lib, [(b, a) for a, b in pairs], "")
            went = out.pop("went")
            if d.get("decided") is True:  # as it was before the disk was brought to it
                kept.put(lib.id, uid, {went[b]: (b.rpartition("/")[0], False) for _, b in pairs if b in went})
                index_of(lib).changed()
            return out
        return await anyio.to_thread.run_sync(go)

    # ── a person's reading
    @app.put(f"{ONE}/reading")
    async def reading(request: Request, lid: str):
        uid = reach.gate(request)
        lib = library(uid, lid)
        d = await reach.body_of(request)
        at = whole(d, "at", 10 ** 6, -1)
        kept.read(lib.id, uid, folder_name(d.get("folder")), str(d.get("page") or "")[:255], at, whole(d, "of", 10 ** 6, at + 1))
        return Response(status_code=204)

    @app.put(f"{ONE}/ways")
    async def ways(request: Request, lid: str):
        uid = reach.gate(request)
        lib = library(uid, lid)
        d = await reach.body_of(request)
        how = d.get("how")
        if not isinstance(how, dict) or set(how) != set(WAYS) or not all(type(how[k]) is type(v[0]) and how[k] in v for k, v in WAYS.items()):
            raise PhotoError(400, "how is {" + ", ".join(WAYS) + "}")
        kept.reads(lib.id, uid, folder_name(d.get("folder")), how)
        return Response(status_code=204)

    # ── a device's part of the looking
    @app.get(f"{ONE}/work")
    def work(request: Request, lid: str):
        """Small pictures to look at, theirs for a while; with them one that was seen already (`known`), to see whether this
        device's numbers come out as the site's do."""
        lib = library(reach.gate(request), lid)
        m, at = eye(), index_of(lib)
        if not m:
            raise PhotoError(409, t("모습으로 찾는 모델이 이 사이트에 아직 없습니다."), "no-model")
        at.wears(m["sha256"])
        ids = at.lend(whole(request.query_params, "n", WORK, 1, WORK), last=True, books=pages(lib))
        known = at.any_look() if ids else None
        return Response(photoindex.pack(at.smalls([*ids, *([known] if known else [])]), known=known, model=m["sha256"], **{k: v for k, v in at.counts(pages(lib)).items() if k in ("photos", "look", "looked")}),
                        media_type="application/octet-stream", headers={"Cache-Control": "no-store"})

    @app.post(f"{ONE}/work")
    async def worked(request: Request, lid: str):
        lib = library(reach.gate(request), lid)
        d = await reach.body_of(request)
        m, at = eye(), index_of(lib)
        if not m or d.get("model") != m["sha256"]:
            raise PhotoError(409, t("이 기기의 모델이 사이트의 것과 다릅니다. 화면을 새로 여세요."), "model")
        looks: list[tuple[int, bytes]] = []
        for x in (d.get("looks") or [])[:WORK + 1]:
            try:
                raw = base64.b64decode(str(x["look"]), validate=True)
                pid = int(x["id"])
            except (KeyError, TypeError, ValueError, binascii.Error) as e:
                raise PhotoError(400, "a look is {id, look}") from e
            if len(raw) != m["numbers"] or not any(raw):
                raise PhotoError(400, "a look is {id, look}")
            looks.append((pid, raw))
        known = d.get("known")
        for pid, raw in looks:
            if pid == known and (ours := at.look_of(pid)) is not None:
                a, b = photorules.unit(ours[None])[0], photorules.unit(np.frombuffer(raw, np.int8)[None])[0]
                if float(a @ b) < SAME:
                    at.give_back([i for i, _ in looks])
                    raise PhotoError(409, t("이 기기의 계산이 사이트의 것과 다릅니다. 이 기기로는 거들지 않습니다."), "differs")
        n = await anyio.to_thread.run_sync(at.take, [x for x in looks if x[0] != known])
        if n:
            at.changed()
        return {"kept": n}

    return Photos(hands.busy, follow)


def default_threads() -> int:
    """How much of the host the looking takes when nothing says otherwise: a quarter of its cores, behind everything else."""
    return max(1, (os.cpu_count() or 4) // 4)

