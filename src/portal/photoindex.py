"""What the site knows of the photos of one library (docs/photos.md §2): a row a photo with what its file says of it, a small
picture of it, and the vector of what is in it (`look`). All of it is made from the photos and made again whenever it is not
there, so it has no form to keep and no copy (as a vault's index has none).

    <data>/photos/<library>/index.db        the rows
    <data>/photos/<library>/small/ab/<id>   the small pictures: jpeg, the short side SHORT, upright, sRGB

Three write in it: the worker, a process of its own (portal/photowork.py) that walks the folders, reads the files and looks at
the pictures; the service (portal/photos.py), when a photo is moved from a page; and, through the service, a person's
device that takes part of the looking (`lend`, `take`). A photo that only moved keeps its row, and what was made of it.
"""

from __future__ import annotations

import contextlib
import heapq
import json
import os
import shutil
import sqlite3
import struct
import threading
import time
from collections import deque
from collections.abc import Callable, Container, Iterable, Iterator
from contextlib import closing, contextmanager
from dataclasses import replace
from itertools import groupby
from pathlib import Path
from typing import Any
from urllib.parse import quote

import numpy as np

from .photorules import Shelf, natural, way
from .photozip import zipped

SHORT = 256  # px of the short side of a small picture: enough for the model, which is given all of it, and for a grid
LONG = 8  # times that, the long side at most: more is left out, at the ends of a wide one and at the foot of a tall one
LENT = 120.0  # seconds a device has a photo for before another may look at it
PICTURES = frozenset("jpg jpeg jfif png webp gif bmp tif tiff heic heif avif".split())
HARDLY, PILED, WORTH = 2.0, 10.0, 20  # seconds in which a count is the count still, and one that takes longer, at the most: so many times as long as it took
READING = "reading"  # `wrong` while the worker has the file open: it is left at a file that stopped it
GONE = "gone"  # and when the file was not where it had been: moved while the worker went on, and tried again the next time

TABLES = """
CREATE TABLE IF NOT EXISTS photos (
    id      INTEGER PRIMARY KEY,
    path    TEXT NOT NULL UNIQUE,   -- in the storage place, as the files app names it
    folder  TEXT NOT NULL,
    name    TEXT NOT NULL,
    size    INTEGER NOT NULL,
    mtime   REAL NOT NULL,
    taken   REAL,                   -- seconds on the camera's own clock
    own     INTEGER NOT NULL DEFAULT 0,  -- that time is the photo's own word
    lat     REAL, lon REAL,
    camera  TEXT NOT NULL DEFAULT '',
    width   INTEGER NOT NULL DEFAULT 0,
    height  INTEGER NOT NULL DEFAULT 0,
    read    INTEGER NOT NULL DEFAULT 0,  -- the file was read and its small picture is there
    wrong   TEXT NOT NULL DEFAULT '',    -- why it could not be
    look    BLOB,
    lent    REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS photos_todo ON photos(read, wrong) WHERE look IS NULL;
CREATE TABLE IF NOT EXISTS zips (  -- the zips as they were when their pages were written down: one that has not changed is not opened again
    path    TEXT PRIMARY KEY,
    size    INTEGER NOT NULL,
    mtime   REAL NOT NULL,
    n       INTEGER NOT NULL,          -- its pages
    wrong   TEXT NOT NULL              -- why it could not be read
);
CREATE TABLE IF NOT EXISTS zip_same (  -- of a zip as large as another: what is in it, as one number, and its ends (`hash` and `ends` in MORE)
    path    TEXT PRIMARY KEY,
    size    INTEGER NOT NULL,
    mtime   REAL NOT NULL,
    hash    TEXT NOT NULL,
    ends    TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS judged (  -- of a photo that was put away: where the policy would have it (portal/photorules.py judged)
    id      INTEGER PRIMARY KEY,
    folder  TEXT NOT NULL,             -- the folder it was in when it was asked
    best    TEXT NOT NULL,             -- the folder that came first
    score   REAL NOT NULL,             -- how much that one had, and how much its own
    own     REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS asked (  -- and of each of those: in which round it was asked, and what spoke for that folder
    id      INTEGER PRIMARY KEY,
    round   INTEGER NOT NULL,
    why     TEXT NOT NULL              -- [[block, rule, how much], …]; '' where it is in the right one
);
CREATE TABLE IF NOT EXISTS stirred (  -- the folders that are not what they were when the photos were held to the policy: how many came, went or look otherwise
    folder  TEXT PRIMARY KEY,
    n       INTEGER NOT NULL,          -- since all photos were asked
    new     INTEGER NOT NULL           -- since those were whom it concerns first
);
CREATE TABLE IF NOT EXISTS guess (  -- of a photo that waits: what the policy says of it (portal/photorules.py guess), when more wait than are asked as a page opens
    id      INTEGER PRIMARY KEY,
    said    TEXT NOT NULL,             -- {to, way, got, loose}
    lead    INTEGER NOT NULL DEFAULT 0, -- the photo those like it stand around, for want of a folder; 0: none
    round   INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS faces (  -- of a photo the picture's own bits, whatever else its file says: two that begin alike, or whose small pictures are one, are looked at whole
    id      INTEGER PRIMARY KEY,
    small   TEXT NOT NULL,             -- its small picture as one number
    whole   TEXT NOT NULL DEFAULT '',  -- the picture itself, bit for bit, where another file may hold the same; '?': it could not be read
    head    TEXT NOT NULL DEFAULT ''   -- where the picture's own data begin in the file (photowork.py begins), as one number; '': a file that is not read so
);
CREATE TABLE IF NOT EXISTS gone (id INTEGER PRIMARY KEY, at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""
# What a later release keeps of a photo besides. `at`: the turn a row was last changed in, by which a shelf is brought up to date
# without reading them all; `hash`: of a file as large as another, what is in it as one number ("~…": of its ends alone, "?…": it
# could not be read); `ends`: what its ends were ("~…"), once it was read whole too: by it one that comes later finds it.
MORE = (("at", "INTEGER NOT NULL DEFAULT 0"), ("hash", "TEXT NOT NULL DEFAULT ''"), ("ends", "TEXT NOT NULL DEFAULT ''"))
_STIRRED = """INSERT INTO stirred SELECT {0}.folder, 0, 0 WHERE NOT EXISTS (SELECT 1 FROM stirred WHERE folder = {0}.folder);
    UPDATE stirred SET n = n + 1, new = new + 1 WHERE folder = {0}.folder;"""
SHOWS = "path, folder, name, taken, own, lat, lon, camera, width, height, look"  # the columns a shelf is made of
_TURN = "(SELECT COALESCE(MAX(CAST(value AS INTEGER)), 0) + 1 FROM meta WHERE key = 'turn')"
AFTER = f"""
CREATE INDEX IF NOT EXISTS photos_folder_taken ON photos(folder, taken);
CREATE INDEX IF NOT EXISTS photos_at ON photos(at);
CREATE INDEX IF NOT EXISTS photos_size ON photos(size);
CREATE INDEX IF NOT EXISTS photos_hash ON photos(hash) WHERE hash != '';
CREATE INDEX IF NOT EXISTS gone_at ON gone(at);
CREATE INDEX IF NOT EXISTS faces_small ON faces(small);
CREATE INDEX IF NOT EXISTS faces_head ON faces(head) WHERE head != '';
CREATE INDEX IF NOT EXISTS faces_whole ON faces(whole) WHERE whole != '';
CREATE TRIGGER IF NOT EXISTS photos_came AFTER INSERT ON photos BEGIN UPDATE photos SET at = {_TURN} WHERE id = NEW.id; END;
CREATE TRIGGER IF NOT EXISTS photos_changed AFTER UPDATE OF {SHOWS} ON photos BEGIN UPDATE photos SET at = {_TURN} WHERE id = NEW.id; END;
CREATE TRIGGER IF NOT EXISTS photos_other AFTER UPDATE OF size, mtime ON photos BEGIN UPDATE photos SET hash = '' WHERE id = NEW.id; END;
CREATE TRIGGER IF NOT EXISTS faces_other AFTER UPDATE OF size, mtime ON photos BEGIN DELETE FROM faces WHERE id = NEW.id; END;
CREATE TRIGGER IF NOT EXISTS faces_went AFTER DELETE ON photos BEGIN DELETE FROM faces WHERE id = OLD.id; END;
CREATE TRIGGER IF NOT EXISTS photos_went AFTER DELETE ON photos BEGIN
    INSERT OR REPLACE INTO gone VALUES (OLD.id, {_TURN}); DELETE FROM judged WHERE id = OLD.id; DELETE FROM asked WHERE id = OLD.id; END;
CREATE TRIGGER IF NOT EXISTS stirred_came AFTER INSERT ON photos WHEN EXISTS (SELECT 1 FROM asked) BEGIN {_STIRRED.format("NEW")} END;
CREATE TRIGGER IF NOT EXISTS stirred_went AFTER DELETE ON photos WHEN EXISTS (SELECT 1 FROM asked) BEGIN {_STIRRED.format("OLD")} END;
CREATE TRIGGER IF NOT EXISTS stirred_moved AFTER UPDATE OF folder ON photos WHEN OLD.folder != NEW.folder AND EXISTS (SELECT 1 FROM asked) BEGIN {_STIRRED.format("OLD")} {_STIRRED.format("NEW")} END;
CREATE TRIGGER IF NOT EXISTS stirred_looks AFTER UPDATE OF look ON photos WHEN OLD.look IS NOT NEW.look AND OLD.folder = NEW.folder AND EXISTS (SELECT 1 FROM asked) BEGIN {_STIRRED.format("NEW")} END;
CREATE TRIGGER IF NOT EXISTS guess_went AFTER DELETE ON photos BEGIN DELETE FROM guess WHERE id = OLD.id; END;
CREATE TRIGGER IF NOT EXISTS guess_moved AFTER UPDATE OF folder ON photos WHEN OLD.folder != NEW.folder BEGIN DELETE FROM guess WHERE id = NEW.id; END;
DROP INDEX IF EXISTS photos_folder;
"""


PLAINLY = 3  # how many times as much another folder has to have of a photo as the one it is in
SURELY, HARDLY_SURE = 0.7, 0.3  # what is asked of the other folder at the most, and at the least
OTHERS_IN = 3  # photos besides it that a folder holds at the least, to have a say
# of the photos that are where they were when they were judged, those another folder has plainly more of
_ENOUGH = f"MAX({HARDLY_SURE}, MIN(COALESCE(f.sure, 1), {SURELY}))"  # asked of the other folder: what it has of its own photos, one with another
_ELSEWHERE = f"""SELECT j.id, j.folder, j.best, j.score, j.own, {_ENOUGH} AS enough FROM judged j JOIN photos p ON p.id = j.id AND p.folder = j.folder
    LEFT JOIN (SELECT folder, AVG(own) AS sure FROM judged GROUP BY folder) f ON f.folder = j.best
    JOIN (SELECT folder, COUNT(*) AS n FROM judged GROUP BY folder) m ON m.folder = j.folder
    WHERE j.best != j.folder AND j.score > j.own"""
_PLAIN = f"j.own * {PLAINLY} <= j.score AND (j.score >= 0.999 OR (j.score >= {_ENOUGH} AND m.n > {OTHERS_IN}))"
STRAY = f"{_ELSEWHERE} AND {_PLAIN}"
# and those the policy would put elsewhere too, but not so plainly: what is asked about next, the most doubtful first
DOUBT = f"{_ELSEWHERE} AND NOT ({_PLAIN}) AND m.n > {OTHERS_IN}"
LEVELS = {"plain": STRAY, "less": DOUBT}
ANSWERS = 40  # of the last answers to what was not plain, by which a person sees whether it is worth going on


# what is in a photo's file, as far as it is told apart from others: a file as large as no other is its own
_WHAT = "CASE WHEN p.hash = '' OR p.hash GLOB '[~?]*' THEN 'i' || p.id ELSE p.hash END"
# the photos that may hold one picture in files that are not the same
_MAYBE_ONE = " UNION ".join(f"SELECT id FROM faces WHERE whole = '' AND {k} IN (SELECT f.{k} FROM faces f JOIN photos p ON p.id = f.id WHERE f.{k} != '' GROUP BY f.{k} HAVING COUNT(DISTINCT {_WHAT}) > 1)" for k in ("small", "head"))


def is_picture(name: str) -> bool:
    return not name.startswith(".") and name.rpartition(".")[2].lower() in PICTURES and "." in name


def under(folder: str, top: str) -> bool:
    return not top or folder == top or folder.startswith(top + "/")


def went(path: str, a: str, b: str) -> str:
    """Where a path is once `a` became `b`: with it, when it is that or under it."""
    return "/".join(x for x in (b, path[len(a):].strip("/")) if x) if under(path, a) else path


def ways(folder: str) -> Iterator[str]:
    """The folder and all it is in, the top ('') left out."""
    while folder.strip("/"):
        yield folder
        folder = folder.rpartition("/")[0]


def within(folder: str, tops: Container[str]) -> bool:
    """Whether a folder is one of these or under one, however many they are; '' among them is all there is."""
    return "" in tops or any(x in tops for x in ways(folder))


def label(folder: str, top: str) -> str:
    """A folder of the storage place as a library whose top is `top` names it: by the way from its top ('' the top itself),
    and with a '/' first when it is not in the library (a folder new photos come from)."""
    return folder[len(top):].strip("/") if under(folder, top) else f"/{folder}"


def full(name: str, top: str) -> str:
    """The folder of the storage place a library's name for it means: the other way round."""
    return name.strip("/") if name.startswith("/") else "/".join(x for x in (top, name) if x)


def waits(name: str, inbox: Container[str]) -> bool:
    """Whether what is in a folder is still to be put away: '' in the inbox is the top's own photos, not what is under it. A
    zip is a book, wherever it is."""
    return not zipped(name) and (name in inbox or any(x in inbox for x in ways(name)))


def pack(parts: Iterable[tuple[dict[str, Any], bytes]], **more: Any) -> bytes:
    """Several small files as one answer: the length of a JSON head, the head ({items: [{…, size}]}), the bytes one after another."""
    items, body = [], []
    for head, data in parts:
        items.append(head | {"size": len(data)})
        body.append(data)
    top = json.dumps({"items": items, **more}, separators=(",", ":")).encode()
    return struct.pack("<I", len(top)) + top + b"".join(body)


def small(vector: np.ndarray) -> bytes:
    """A vector as it is kept: 8 bits a number, the largest 127 (its direction is what counts, not its length)."""
    v = np.asarray(vector, np.float32)
    top = float(np.abs(v).max(initial=0))
    if not top or not np.isfinite(top):
        raise ValueError("a vector of nothing")
    return np.round(v * (127 / top)).astype(np.int8).tobytes()


def broken(file: Path) -> bool:
    """Whether an index cannot be read to its end (the machine went off in the middle of a write: nothing here waits for the disk)."""
    try:
        with closing(sqlite3.connect(f"file:{quote(str(file))}?mode=ro", uri=True, timeout=30)) as db:
            return db.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok"
    except sqlite3.OperationalError:
        return False  # held, or not to be reached: no word on what is in it
    except sqlite3.DatabaseError:
        return True


class Index:
    def __init__(self, folder: Path, mend: bool = False):
        """`mend`: one that is broken is thrown away, with the small pictures its rows named, and begun again (the service's to say:
        the worker opens it beside the service)."""
        self.folder = Path(folder)
        if mend and (self.folder / "index.db").exists() and broken(self.folder / "index.db"):
            shutil.rmtree(self.folder)
        (self.folder / "small").mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db = sqlite3.connect(self.folder / "index.db", check_same_thread=False, isolation_level=None, timeout=30)
        self.lock = threading.RLock()
        self.line: tuple[Any, deque[int]] = (None, deque())  # what is still to be read, in its order (`unread`)
        self.past: dict[bool, int | None] = {}  # the photo lent last, from either end (`lend`)
        self.lines_same: dict[tuple[Any, ...], deque[Any]] = {}  # the files that are as large as another (`unhashed`)
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.execute("PRAGMA synchronous = OFF")  # made again if it is lost
        self.db.executescript(TABLES)
        for name, declaration in MORE:
            if name not in {r[1] for r in self.db.execute("PRAGMA table_info(photos)")}:
                with contextlib.suppress(sqlite3.OperationalError):  # the worker and the service open it at once: one of them adds it
                    self.db.execute(f"ALTER TABLE photos ADD COLUMN {name} {declaration}")
        if "head" not in {r[1] for r in self.db.execute("PRAGMA table_info(faces)")}:  # made before it was asked of the bits alone
            with contextlib.suppress(sqlite3.OperationalError), self.writes():
                self.db.execute("ALTER TABLE faces ADD COLUMN head TEXT NOT NULL DEFAULT ''")
                self.db.execute("DELETE FROM faces")
        old = "SELECT 1 FROM sqlite_master WHERE name = 'zip_hashes'"  # an earlier release's, with no place in it for the ends: it makes it anew if it comes back
        if self.db.execute(old).fetchone():
            with self.writes():
                if self.db.execute(old).fetchone():
                    self.db.execute("INSERT OR IGNORE INTO zip_same (path, size, mtime, hash) SELECT path, size, mtime, hash FROM zip_hashes")
                    self.db.execute("DROP TABLE zip_hashes")
        self.db.executescript(AFTER)
        if mend:
            self.db.execute("DELETE FROM gone")  # no shelf is made yet that would have them
        self._counted: tuple[Any, float, dict[str, int]] = (None, 0.0, {})
        self._piled: tuple[Any, float, dict[str, int]] = (None, 0.0, {})  # what it was of, until when it is good, what it came to

    def close(self) -> None:
        self.db.close()

    @contextmanager
    def writes(self) -> Iterator[None]:
        """All of it or none. Two processes write here: what is read inside is still so when it is written."""
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                yield
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
            self.db.execute("COMMIT")

    # ── a few words of the library's own
    def said(self, key: str) -> str:
        with self.lock:
            row = self.db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else ""

    def say(self, key: str, value: str) -> None:
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))

    def changed(self) -> None:
        """Marks that the rows are not what they were (a shelf made of them is made again)."""
        with self.lock:
            self.db.execute("INSERT INTO meta VALUES ('turn', '1') ON CONFLICT (key) DO UPDATE SET value = CAST(value AS INTEGER) + 1")

    @property
    def turn(self) -> str:
        return self.said("turn")

    def cut(self) -> None:
        """The small pictures of what is longer than LONG are made again, once: they were pressed together before, and are cut now."""
        if self.said("long") == "cut":
            return
        with self.lock:
            n = self.db.execute("UPDATE photos SET read = 0, look = NULL, lent = 0 WHERE read = 1 AND wrong = '' AND max(width, height) > ? * min(width, height)", (LONG,)).rowcount
        self.say("long", "cut")
        if n:
            self.changed()

    def wears(self, model: str) -> None:
        """The vectors are this model's: another's are thrown away, two models' are not alike."""
        if self.said("model") != model:
            with self.lock:
                self.db.execute("UPDATE photos SET look = NULL, lent = 0 WHERE look IS NOT NULL")
            self.say("model", model)
            self.changed()

    # ── what is in the folders
    def first(self, found: dict[str, tuple[int, float]]) -> None:
        """Photos of a library that has none yet, as the walk comes upon them: they are there before it has been everywhere."""
        with self.writes():
            self.db.executemany("INSERT OR IGNORE INTO photos (path, folder, name, size, mtime) VALUES (?, ?, ?, ?, ?)", [(p, p.rpartition("/")[0], p.rpartition("/")[2], s, m) for p, (s, m) in found.items()])
        self.changed()

    def stir(self) -> None:
        """The folders are not as a walk that is under way saw them: what it comes back with is not taken (`meet`)."""
        with self.lock:
            self.db.execute("INSERT INTO meta VALUES ('stirred', '1') ON CONFLICT (key) DO UPDATE SET value = CAST(value AS INTEGER) + 1")

    def meet(self, found: dict[str, tuple[int, float]], since: str | None = None) -> tuple[int, int] | None:
        """The photos as they are now ({path: (size, mtime)}): new ones get a row, one that moved keeps its own, one that
        changed is read again, one that is gone goes. (new or changed, gone); None: the folders were stirred after `since`."""
        with self.lock:
            with self.writes():
                if since is not None and self.said("stirred") != since:
                    return None
                had = {p: (i, s, m) for i, p, s, m in self.db.execute("SELECT id, path, size, mtime FROM photos")}
                gone = {p: v for p, v in had.items() if p not in found}
                lost: dict[tuple[int, float], list[str]] = {}
                for p, (_, s, m) in gone.items():
                    lost.setdefault((s, m), []).append(p)
                new = changed = 0
                for p, (s, m) in found.items():
                    folder, _, name = p.rpartition("/")
                    if p in had:
                        if had[p][1:] != (s, m):
                            changed += 1
                            self.db.execute("UPDATE photos SET size = ?, mtime = ?, read = 0, wrong = '', look = NULL, lent = 0 WHERE id = ?", (s, m, had[p][0]))
                        continue
                    was = lost.get((s, m), [])
                    same = [q for q in was if q.rpartition("/")[2] == name] or (was if len(was) == 1 else [])
                    if same:  # it is where another of its size and time was: the same photo, moved
                        was.remove(same[0])
                        self.db.execute("UPDATE photos SET path = ?, folder = ?, name = ? WHERE id = ?", (p, folder, name, gone.pop(same[0])[0]))
                        changed += 1
                        continue
                    new += 1
                    self.db.execute("INSERT INTO photos (path, folder, name, size, mtime) VALUES (?, ?, ?, ?, ?)", (p, folder, name, s, m))
                for p, (i, _, _) in gone.items():
                    self.db.execute("DELETE FROM photos WHERE id = ?", (i,))
            for i, _, _ in gone.values():
                self.small_of(i).unlink(missing_ok=True)
        if new or changed or gone:
            self.changed()
        return new + changed, len(gone)

    def bound(self, path: str, size: int, mtime: float) -> dict[str, tuple[int, float]] | None:
        """The pages of a zip as they were written down, {path: (size, mtime)}; None: it is new, or not what it was."""
        with self.lock:
            was = self.db.execute("SELECT n FROM zips WHERE path = ? AND size = ? AND mtime = ?", (path, size, mtime)).fetchone()
            pages = {p: (s, m) for p, s, m in self.db.execute("SELECT path, size, mtime FROM photos WHERE path > ? AND path < ?", (f"{path}/", f"{path}0"))} if was else {}
            return pages if was and len(pages) == was[0] else None  # fewer: a version that knew no zips was here

    def shut(self, path: str) -> str:
        """Why a zip could not be read; '' when it could."""
        with self.lock:
            row = self.db.execute("SELECT wrong FROM zips WHERE path = ?", (path,)).fetchone()
        return row[0] if row else ""

    def binds(self, zips: dict[str, tuple[int, float, int, str]]) -> None:
        """The zips there are now, {path: (size, mtime, its pages, why it could not be read)}, once their pages are written down (`meet`)."""
        with self.writes():
            self.db.execute("DELETE FROM zips")
            self.db.executemany("INSERT INTO zips VALUES (?, ?, ?, ?, ?)", [(p, *v) for p, v in zips.items()])

    def follow(self, moves: list[tuple[str, str | None]], stays: Callable[[str], bool]) -> int:
        """Files and folders went from one path of the place to another (None: away): what is known of the photos goes with them.
        One that is no photo of the library where it is now (`stays` says of a path) is forgotten. How many it was."""
        with self.lock:
            now: dict[int, str | None] = {}
            zips: list[tuple[str, str | None]] = []
            with self.writes():
                for a, b in moves:
                    some = ("", ()) if not a else ("WHERE path = ? OR (path > ? AND path < ?)", (a, f"{a}/", f"{a}0"))
                    now |= {i: None if b is None else went(p, a, b) for i, p in self.db.execute(f"SELECT id, path FROM photos {some[0]}", some[1])}
                    zips += [(p, None if b is None else went(p, a, b)) for p, in self.db.execute(f"SELECT path FROM zips {some[0]}", some[1])]
                left = [i for i, p in now.items() if p is None or not stays(p)]
                for i in left:
                    del now[i]
                self.db.executemany("DELETE FROM photos WHERE id = ?", [(i,) for i in left])
                self.db.executemany("DELETE FROM photos WHERE path = ? AND id != ?", [(p, i) for i, p in now.items()])
                self.db.executemany("UPDATE photos SET path = ?, folder = ?, name = ?, wrong = CASE WHEN read = 0 THEN '' ELSE wrong END WHERE id = ?",
                                    [(p, p.rpartition("/")[0], p.rpartition("/")[2], i) for i, p in now.items()])
                for p, q in zips:
                    for table in ("zips", "zip_same"):
                        self.db.execute(*((f"UPDATE OR REPLACE {table} SET path = ? WHERE path = ?", (q, p)) if q else (f"DELETE FROM {table} WHERE path = ?", (p,))))
                for a, b in moves:  # a folder that has another name is the same folder to those that were judged in it
                    if a and b:
                        for k in ("folder", "best"):
                            for f, in self.db.execute(f"SELECT DISTINCT {k} FROM judged WHERE {k} = ? OR ({k} > ? AND {k} < ?)", (a, f"{a}/", f"{a}0")).fetchall():
                                self.db.execute(f"UPDATE judged SET {k} = ? WHERE {k} = ?", (went(f, a, b), f))
            for i in left:
                self.small_of(i).unlink(missing_ok=True)
        if now or left or zips:
            self.changed()
        return len(now) + len(left)

    # ── what each file says
    def small_of(self, pid: int) -> Path:
        return self.folder / "small" / f"{pid % 256:02x}" / str(pid)

    def smalls(self, pids: list[int]) -> Iterator[tuple[dict[str, Any], bytes]]:
        for i in pids:
            try:
                yield {"id": i}, self.small_of(i).read_bytes()
            except OSError:
                continue

    def unread(self, n: int, top: str = "", inbox: list[str] | None = None, ahead: deque[int] | None = None) -> list[tuple[int, str, float]]:
        """Photos to read (id, path, mtime): the ones a page shows without a picture (`want`), the rest of the folder that is
        open on it (`open`), then `ahead` (each folder's first page: its cover), then the ones waiting to be put away, then
        the newest."""
        todo = "SELECT id, path, mtime FROM photos WHERE read = 0 AND wrong = ''"
        out: dict[int, tuple[int, str, float]] = {}

        def take(ids: deque[int]) -> None:
            while ids and len(out) < n:
                if r := self.db.execute(f"{todo} AND id = ?", (ids.popleft(),)).fetchone():
                    out[r[0]] = r
        with self.lock:
            take(deque(json.loads(self.said("want") or "[]")))
            for r in self.db.execute(f"{todo} AND folder = ? ORDER BY name LIMIT ?", (self.said("open"), n)).fetchall():
                if len(out) < n:
                    out[r[0]] = r
            if ahead:
                take(ahead)
            key = top, tuple(inbox or [])
            if self.line[0] == key:
                take(self.line[1])
            if len(out) < n:  # the line is at its end, or was never made: what there is now
                self.line = key, self._in_line(top, set(inbox or []))
                take(self.line[1])
        return list(out.values())

    def _in_line(self, top: str, inbox: set[str]) -> deque[int]:
        """All that is to be read, the ones waiting to be put away first, then the newest: in order once, not for each batch."""
        rows = self.db.execute("SELECT id, folder FROM photos WHERE read = 0 AND wrong = '' ORDER BY mtime DESC").fetchall()
        come = {f: waits(label(f, top), inbox) for f in {r[1] for r in rows}}
        return deque(i for i, f in sorted(rows, key=lambda r: not come[r[1]]))

    def want(self, pids: list[int]) -> list[int]:
        """A page shows these and has no picture of them: the ones that will have one, which are read next."""
        with self.lock:
            come = [i for i in pids if self.db.execute("SELECT 1 FROM photos WHERE id = ? AND read = 0 AND wrong IN ('', ?)", (i, READING)).fetchone()]
            if come:
                self.say("want", json.dumps(come))
        return come

    def covers(self) -> deque[int]:
        """The first page of each folder, in the folders' order."""
        with self.lock:
            rows = self.db.execute("SELECT id, folder, name FROM photos").fetchall()
        first: dict[str, tuple[Any, int]] = {}
        for i, folder, name in rows:
            k = natural(name)
            if folder not in first or k < first[folder][0]:
                first[folder] = k, i
        return deque(first[f][1] for f in sorted(first, key=way))

    def opened(self, folder: str) -> None:
        """A page shows this folder: what of it is not read yet is read next."""
        with self.lock:
            if self.said("open") != folder and self.db.execute("SELECT 1 FROM photos WHERE folder = ? AND read = 0 AND wrong = '' LIMIT 1", (folder,)).fetchone():
                self.say("open", folder)

    def reading(self, pids: list[int]) -> None:
        with self.lock:
            self.db.executemany("UPDATE photos SET wrong = ? WHERE id = ?", [(READING, i) for i in pids])

    def stopped(self) -> int:
        """Files a worker was at when it ended before its time: they are not opened again until they change. One that was not
        found is looked for again."""
        with self.lock:
            self.db.execute("UPDATE photos SET wrong = '' WHERE wrong = ?", (GONE,))
            return self.db.execute("UPDATE photos SET wrong = 'stopped' WHERE wrong = ?", (READING,)).rowcount

    def learned(self, pid: int, facts: dict[str, Any]) -> None:
        with self.lock:
            if facts.get("wrong"):
                self.db.execute("UPDATE photos SET read = 0, wrong = ? WHERE id = ?", (facts["wrong"][:200], pid))
            else:
                self.db.execute("UPDATE photos SET read = 1, wrong = '', taken = ?, own = ?, lat = ?, lon = ?, camera = ?, width = ?, height = ? WHERE id = ?",
                                (facts.get("taken"), int(facts.get("own", False)), facts.get("lat"), facts.get("lon"), facts.get("camera", "")[:80], facts["width"], facts["height"], pid))

    def outside(self, folders: list[str]) -> tuple[str, list[str]]:
        """The rows in none of these folders of the storage place, nor under one, nor in a zip: a condition on `folder`, and its
        values. '' is all of it."""
        if "" in folders:
            return "0", []
        tops = set(folders)
        with self.lock:
            inside = [f for f, in self.db.execute("SELECT DISTINCT folder FROM photos") if zipped(f) or within(f, tops)]
        return "folder NOT IN (SELECT value FROM json_each(?))", [json.dumps(inside)]

    # ── what is in the picture
    def lend(self, n: int, last: bool = False, books: list[str] | None = None) -> list[int]:
        """Photos to be looked at, for whoever asks: theirs for LENT seconds. The worker takes the newest; a device begins at
        the other end (`last`), so the two do not meet before the end. The pages of `books` (folders of the place) are not looked at."""
        now = time.time()
        out, of = self.outside(books or [])
        with self.writes():
            for past in dict.fromkeys((self.past.get(last), None)):  # on from the last one; then from the end again, for what came back since
                on = "" if past is None else f" AND id {'>' if last else '<'} {past}"
                got = [r[0] for r in self.db.execute(f"SELECT id FROM photos WHERE look IS NULL AND read = 1 AND wrong = '' AND lent < ? AND {out}{on} ORDER BY id {'ASC' if last else 'DESC'} LIMIT ?", (now, *of, n))]
                if got:
                    break
            self.past[last] = got[-1] if got else None
            self.db.executemany("UPDATE photos SET lent = ? WHERE id = ?", [(now + LENT, i) for i in got])
        return got

    def give_back(self, pids: list[int]) -> None:
        with self.lock:
            self.past.clear()
            self.db.executemany("UPDATE photos SET lent = 0 WHERE id = ? AND look IS NULL", [(i,) for i in pids])

    def take(self, looks: list[tuple[int, bytes]]) -> int:
        """Vectors of photos that had none: how many were kept."""
        with self.writes():
            n = sum(self.db.execute("UPDATE photos SET look = ?, lent = 0 WHERE id = ? AND look IS NULL AND read = 1", (v, i)).rowcount for i, v in looks)
        return n

    def look_of(self, pid: int) -> np.ndarray | None:
        with self.lock:
            row = self.db.execute("SELECT look FROM photos WHERE id = ?", (pid,)).fetchone()
        return np.frombuffer(row[0], np.int8) if row and row[0] else None

    def any_look(self) -> int | None:
        """A photo that has a vector already, to see whether another's come out the same."""
        with self.lock:
            row = self.db.execute("SELECT id FROM photos WHERE look IS NOT NULL ORDER BY RANDOM() LIMIT 1").fetchone()
        return row[0] if row else None

    # ── files that are one and the same
    def rehash(self) -> None:
        """What could not be read the last time is tried again: it was being moved, or its storage was not there."""
        with self.writes():
            self.db.execute("DELETE FROM zip_same WHERE hash GLOB '[?]*' OR NOT EXISTS (SELECT 1 FROM zips z WHERE z.path = zip_same.path AND z.size = zip_same.size AND z.mtime = zip_same.mtime)")
            self.db.execute("UPDATE photos SET hash = '' WHERE hash GLOB '[?]*'")
            self.db.execute("UPDATE faces SET whole = '' WHERE whole = '?'")
            for t in ("photos", "zip_same"):
                self.db.execute(f"UPDATE {t} SET ends = CASE WHEN hash GLOB '~*' THEN hash ELSE '' END WHERE ends = '?' OR ends = '' AND hash GLOB '~*'")
        self.lines_same.clear()

    def unhashed(self, n: int, whole: bool, zips: bool) -> list[tuple[Any, str, int, float]]:
        """Files as large as another whose two ends are to be looked at; or, `whole`, those whose ends are another's too, were that
        one read to its end long ago: (what names it, its path, its size, its time). `zips`: of the zips; the photos in one are
        not files."""
        line = self.lines_same.setdefault((whole, zips), deque())
        t, key = ("zip_same", "path") if zips else ("photos", "id")
        # read whole by a release that did not write down what the ends were, and one came that is as large
        unsaid = f"ends = '' AND hash != '' AND hash NOT GLOB '[~?]*' AND size IN (SELECT size FROM {t} WHERE hash GLOB '~*')"
        with self.lock:
            for more in (False, True):
                if more:
                    if whole:
                        line.extend(i for i, in self.db.execute(f"SELECT {key} FROM {t} WHERE hash GLOB '~*' AND (ends, size) IN (SELECT ends, size FROM {t} WHERE ends GLOB '~*' AND hash NOT GLOB '[?]*' AND hash != '' GROUP BY ends, size HAVING COUNT(*) > 1)"))
                    elif zips:
                        line.extend(p for p, in self.db.execute(f"SELECT path FROM zips WHERE wrong = '' AND size IN (SELECT size FROM zips WHERE wrong = '' GROUP BY size HAVING COUNT(*) > 1) AND path NOT IN (SELECT path FROM zip_same) UNION ALL SELECT path FROM zip_same WHERE {unsaid}"))
                    else:
                        line.extend(i for i, f in self.db.execute(f"SELECT id, folder FROM photos WHERE hash = '' AND size IN (SELECT size FROM photos GROUP BY size HAVING COUNT(*) > 1) OR {unsaid}") if not zipped(f))
                still = "hash GLOB '~*'" if whole else "hash = '' OR ends = ''"
                while line:
                    some = [line.popleft() for _ in range(min(n, len(line)))]
                    if got := [r for i in some if (r := self.db.execute("SELECT path, path, size, mtime FROM zips WHERE path = ?" if zips else f"SELECT id, path, size, mtime FROM photos WHERE id = ? AND ({still})", (i,)).fetchone())]:
                        return got
        return []

    def hashes(self, got: list[tuple[Any, int, float, str]], whole: bool, zips: bool) -> None:
        """(what names it, its size and its time when it was asked for, what is in it): one that is another meanwhile is asked for again."""
        t, key = ("zip_same", "path") if zips else ("photos", "id")
        with self.writes():
            if whole:
                self.db.executemany(f"UPDATE {t} SET hash = ? WHERE {key} = ? AND size = ? AND mtime = ?", [(h, k, s, m) for k, s, m, h in got])
                return
            if zips:
                self.db.executemany("INSERT OR IGNORE INTO zip_same (path, size, mtime, hash) SELECT path, size, mtime, '?' FROM zips WHERE path = ? AND size = ? AND mtime = ?", [(k, s, m) for k, s, m, _ in got])
            self.db.executemany(f"UPDATE {t} SET ends = ?, hash = CASE WHEN hash = '' OR hash GLOB '[~?]*' THEN ? ELSE hash END WHERE {key} = ? AND size = ? AND mtime = ?",
                                [(h if h[:1] == "~" else h[:1] if h[:1] == "?" else "", h, k, s, m) for k, s, m, h in got])

    def alike(self, books: Iterable[str] = ()) -> tuple[list[list[tuple[Any, ...]]], list[list[tuple[Any, ...]]]]:
        """What is there more than once, together. Of the photos (id, path, size, mtime, how much it says of itself — when, where, by which
        camera —, what is in its file): those whose pictures are the same bit for bit, whatever else their files say, and so those
        whose files are. Of the zips (0, path, size, mtime): those whose files are. A page of `books` (folders of the place) is no copy of
        another: a book has its empty ones."""
        out, of = self.outside(list(books))
        with self.lock:
            rows = self.db.execute(f"""SELECT p.id, p.path, p.size, p.mtime, p.own + (p.lat IS NOT NULL) + (p.camera != ''), {_WHAT}, COALESCE(f.whole, '') FROM photos p LEFT JOIN faces f ON f.id = p.id
                WHERE {out} AND (p.id IN (SELECT id FROM photos WHERE hash != '' AND hash NOT GLOB '[~?]*' AND (hash, size) IN (SELECT hash, size FROM photos WHERE hash != '' AND hash NOT GLOB '[~?]*' GROUP BY hash, size HAVING COUNT(*) > 1))
                    OR p.id IN (SELECT id FROM faces WHERE whole IN (SELECT whole FROM faces WHERE whole != '' AND whole != '?' GROUP BY whole HAVING COUNT(*) > 1))) ORDER BY p.path""", of).fetchall()
            zips = self.db.execute("SELECT hash, 0, path, size, mtime FROM zip_same WHERE hash != '' AND hash NOT GLOB '[~?]*' AND (hash, size) IN (SELECT hash, size FROM zip_same GROUP BY hash, size HAVING COUNT(*) > 1) ORDER BY hash, path").fetchall()
        sets: dict[int, list[tuple[Any, ...]]] = {}
        known: dict[tuple[str, str], int] = {}  # by what is in a file, and by its picture: the set it is in
        for n, (*row, whole) in enumerate(rows):
            keys = [("file", row[5])] + ([("picture", whole)] if whole not in ("", "?") else [])
            into = min([known[k] for k in keys if k in known], default=n)
            for k in keys:
                if (was := known.get(k, into)) != into:  # the one file was held to the others by its bytes, the other by its picture: they are one
                    sets[into] = sorted(sets[into] + sets.pop(was), key=lambda r: r[1])
                    known.update({x: into for x, at in known.items() if at == was})
                known[k] = into
            sets.setdefault(into, []).append(tuple(row))
        return [x for x in sets.values() if len(x) > 1], [[r[1:] for r in same] for _, same in groupby(zips, key=lambda r: r[0])]

    # ── the picture's own bits
    def unfaced(self, n: int) -> list[tuple[int, str]]:
        """Photos of whose picture nothing is written down yet: (id, path); a page in a zip is no file."""
        with self.lock:
            line = self.lines_same.setdefault((False, False, "small"), deque())
            if not line:
                line.extend((i, p) for i, p, f in self.db.execute("SELECT id, path, folder FROM photos WHERE read = 1 AND wrong = '' AND id NOT IN (SELECT id FROM faces)") if not zipped(f))
            return [line.popleft() for _ in range(min(n, len(line)))]

    def faced(self, got: list[tuple[int, str, str]]) -> None:
        """(the photo, its small picture and where its own data begin, each as one number)."""
        with self.writes():
            self.db.executemany("INSERT OR REPLACE INTO faces (id, small, head) SELECT id, ?, ? FROM photos WHERE id = ? AND read = 1", [(small_, head, i) for i, small_, head in got])

    def unpictured(self, n: int) -> list[tuple[int, str, int, float]]:
        """Photos whose picture may be another's whose file is not the same: (id, path, size, mtime)."""
        with self.lock:
            line = self.lines_same.setdefault((True, False, "small"), deque())
            if not line:
                line.extend(i for i, in self.db.execute(_MAYBE_ONE))
            while line:
                some = [line.popleft() for _ in range(min(n, len(line)))]
                if got := [r for i in some if (r := self.db.execute("SELECT p.id, p.path, p.size, p.mtime FROM photos p JOIN faces f ON f.id = p.id WHERE p.id = ? AND f.whole = ''", (i,)).fetchone())]:
                    return got
        return []

    def pictured(self, got: list[tuple[int, int, float, str]]) -> None:
        """(the photo, its size and its time when it was asked for, its picture as a number)."""
        with self.writes():
            self.db.executemany("UPDATE faces SET whole = ? WHERE id = ? AND EXISTS (SELECT 1 FROM photos WHERE id = faces.id AND size = ? AND mtime = ?)", [(w, i, s, m) for i, s, m, w in got])

    # ── what does not fit
    def judged(self) -> dict[int, tuple[str, str, int]]:
        """The photos that were held to the policy: the folder each was in then, the one that came first, and in which round it was
        (0: by a version that did not count them)."""
        with self.lock:
            return {i: (f, b, r or 0) for i, f, b, r in self.db.execute("SELECT j.id, j.folder, j.best, a.round FROM judged j LEFT JOIN asked a ON a.id = j.id")}

    def judge(self, rows: list[tuple[int, str, str, float, float, list[Any]]], round_: int) -> None:
        """What the policy said of some photos: (id, the folder it is in, the one that came first, what that had, what its own had, why)."""
        with self.writes():
            self.db.executemany("INSERT OR REPLACE INTO judged VALUES (?, ?, ?, ?, ?)", [r[:5] for r in rows])
            self.db.executemany("INSERT OR REPLACE INTO asked VALUES (?, ?, ?)", [(r[0], round_, json.dumps(r[5], separators=(",", ":")) if r[1] != r[2] else "") for r in rows])

    def unjudge(self, pids: list[int] | None = None, before: int | None = None) -> None:
        """Nothing is known of these photos any more; of none (None); of those last asked before a round."""
        with self.writes():
            if before is not None:
                self.db.execute("DELETE FROM judged WHERE id NOT IN (SELECT id FROM asked WHERE round >= ?)", (before,))
                self.db.execute("DELETE FROM asked WHERE round < ?", (before,))
                return
            for table in ("judged", "asked"):
                if pids is None:
                    self.db.execute(f"DELETE FROM {table}")
                else:
                    self.db.executemany(f"DELETE FROM {table} WHERE id = ?", [(i,) for i in pids])

    def stirred(self) -> dict[str, tuple[int, int]]:
        """The folders photos came into or went out of since all were asked, and since those were whom it concerns first."""
        with self.lock:
            return {f: (n, new) for f, n, new in self.db.execute("SELECT folder, n, new FROM stirred")}

    def calmed(self, was: dict[str, tuple[int, int]], whole: bool) -> None:
        """What was stirred up to then is seen to; what was since is not."""
        with self.writes():
            self.db.executemany("UPDATE stirred SET n = n - ?, new = new - ? WHERE folder = ?", [(n if whole else 0, new, f) for f, (n, new) in was.items()])
            self.db.execute("DELETE FROM stirred WHERE n <= 0")

    def astray(self) -> set[int]:
        with self.lock:
            return {i for i, in self.db.execute(f"SELECT id FROM ({STRAY})")}

    def why(self, pids: list[int]) -> dict[int, list[Any]]:
        with self.lock:
            return {i: json.loads(r[0] or "[]") for i in pids if (r := self.db.execute("SELECT why FROM asked WHERE id = ?", (i,)).fetchone())}

    def stir_up(self, folders: dict[str, int]) -> None:
        """So many photos came into these folders or went out of them, as far as the sorting goes: their files stay."""
        with self.writes():
            for f, n in folders.items():
                self.db.execute("INSERT INTO stirred VALUES (?, ?, ?) ON CONFLICT (folder) DO UPDATE SET n = n + excluded.n, new = new + excluded.new", (f, n, n))

    # ── what is said of the photos that wait
    # by one policy (`key`: photorules.told), which the service and the worker may not know of at the same time
    def asking(self, key: str) -> dict[str, Any]:
        """How far the asking by this policy has come ({key, round, open}). What another one said is gone."""
        with self.writes():
            return self._asking(key)

    def _asking(self, key: str) -> dict[str, Any]:
        was = json.loads(self.said("guessed") or "{}")
        if was.get("key") != key:
            self.db.execute("DELETE FROM guess")
            was = {"key": key, "round": was.get("round", 0)}
            self.say("guessed", json.dumps(was))
        return was

    def guesses(self, key: str) -> dict[int, tuple[dict[str, Any], int, int]]:
        """Of each that this policy was asked about: what it said, the one it stands around, and in which round."""
        with self.writes():
            self._asking(key)
            rows = self.db.execute("SELECT id, said, lead, round FROM guess").fetchall()
        return {i: (json.loads(said), lead, r) for i, said, lead, r in rows}

    def asked(self, was: dict[str, Any]) -> bool:
        """How far it has come now. False: by another policy meanwhile, and nothing is written."""
        with self.writes():
            if mine := json.loads(self.said("guessed") or "{}").get("key") == was["key"]:
                self.say("guessed", json.dumps(was))
        return mine

    def guess(self, rows: list[tuple[int, dict[str, Any]]], round_: int, key: str) -> bool:
        """What this policy said of these. False: another one is asked by now, and nothing is written."""
        with self.writes():
            if json.loads(self.said("guessed") or "{}").get("key") != key:
                return False
            self.db.executemany("INSERT INTO guess (id, said, round) VALUES (?, ?, ?) ON CONFLICT (id) DO UPDATE SET said = excluded.said, round = excluded.round", [(i, json.dumps(x, separators=(",", ":"), ensure_ascii=False), round_) for i, x in rows])
        return True

    def leads(self, lead: dict[int, int]) -> None:
        with self.writes():
            self.db.execute("UPDATE guess SET lead = 0 WHERE lead != 0")
            self.db.executemany("UPDATE guess SET lead = ? WHERE id = ?", [(k, i) for i, k in lead.items() if k])

    def guessed(self) -> dict[str, Any]:
        """Of how many photos something was said, and whether the worker goes on with it: what an open page asks again and again."""
        with self.lock:
            return {"n": self.db.execute("SELECT COUNT(*) FROM guess").fetchone()[0], "open": bool(json.loads(self.said("guessed") or "{}").get("open"))}

    def many_wait(self, top: str, inbox: list[str], most: int) -> bool:
        """Whether more than so many photos wait, as their folders say: without the rows, for it is asked often."""
        with self.lock:
            held = self.db.execute("SELECT folder, COUNT(*) FROM photos GROUP BY folder").fetchall()
        come = set(inbox)
        return sum(n for f, n in held if waits(label(f, top), come)) > most

    def unread_ids(self) -> list[int]:
        """Those that will be read yet: of one that cannot be, no more will be known than is."""
        with self.lock:
            return [i for i, in self.db.execute("SELECT id FROM photos WHERE read = 0 AND wrong IN ('', ?)", (READING,))]

    def answered(self, pids: list[int], moved: bool) -> None:
        """A person said of these where they belong: of the ones that were not plainly out of place it is kept whether they went."""
        with self.lock:
            n = self.db.execute(f"SELECT COUNT(*) FROM ({DOUBT}) WHERE id IN (SELECT value FROM json_each(?))", (json.dumps(pids),)).fetchone()[0]
        if n:
            self.say("answers", json.dumps([*json.loads(self.said("answers") or "[]"), *[int(moved)] * n][-ANSWERS:]))

    def strays(self, level: str = "plain") -> list[tuple[str, str, int, float, float]]:
        """What does not fit, folder by folder: (the folder photos are in, the one the policy says, how many, how plainly, what was
        asked of that one). A photo is named when the other folder has as much of it as that folder has of its own photos, one with another, and PLAINLY
        times what the one it is in has: so a folder whose photos are hard to tell asks for less (confident learning: Northcutt,
        Jiang and Chuang, 2021). Measured on two public sets of 8,000 photos in 100 folders, a twentieth of them put into another
        folder: 95 and 99 % of those were found, and 87 and 96 % of what was named was one."""
        with self.lock:
            return self.db.execute(f"SELECT folder, best, COUNT(*), {'SUM' if level == 'plain' else 'AVG'}(score - own), MIN(enough) FROM ({LEVELS[level]}) GROUP BY folder, best ORDER BY 4 DESC").fetchall()

    def stray(self, folder: str, best: str, n: int, level: str = "plain") -> list[tuple[int, float, float]]:
        """Those of one folder that go to one other, the plainest first: with how much that one has of it, and its own."""
        with self.lock:
            return self.db.execute(f"SELECT id, score, own FROM ({LEVELS[level]}) WHERE folder = ? AND best = ? ORDER BY score - own DESC, id LIMIT ?", (folder, best, n)).fetchall()

    def piles(self, going: bool = False, books: Iterable[str] = ()) -> dict[str, int]:
        """How many do not fit where they are, how many sets of files are one and the same, and how many photos were held to the
        policy so far: while the worker goes on a count that takes long is not made anew each time."""
        what, now = (self.turn, tuple(books)), time.monotonic()
        if self._piled[2] and (self._piled[0] == what or going and now < self._piled[1]):
            return dict(self._piled[2])
        with self.lock:
            astray = self.db.execute(f"SELECT COUNT(*) FROM ({STRAY})").fetchone()[0]
            same = sum(len(x) for x in self.alike(books))
            judged = self.db.execute("SELECT COUNT(*) FROM judged").fetchone()[0]
            less = self.db.execute(f"SELECT COUNT(*) FROM ({DOUBT})").fetchone()[0]
        end = time.monotonic()
        self._piled = what, end + min(PILED, WORTH * (end - now)), {"astray": astray, "less": less, "same": same, "judged": judged}
        return dict(self._piled[2])

    # ── what stands where
    def counts(self, books: list[str] | None = None, going: bool = False) -> dict[str, int]:
        """How many there are, how many of them were read, are to be looked at (`look`) and were (`looked`), and could not be read.
        `going`: the worker is at it, and every page that is open asks again and again: what was counted a moment ago is good enough."""
        what, now = (self.turn, tuple(books or [])), time.monotonic()
        if self._counted[2] and self._counted[0][1] == what[1] and (self._counted[0] == what or going and now - self._counted[1] < HARDLY):
            return dict(self._counted[2])
        out, of = self.outside(books or [])
        with self.lock:
            n, read, wrong = self.db.execute("SELECT COUNT(*), COALESCE(SUM(read), 0), COALESCE(SUM(wrong NOT IN ('', ?, ?)), 0) FROM photos", (READING, GONE)).fetchone()
            wrong += self.db.execute("SELECT COUNT(*) FROM zips WHERE wrong != ''").fetchone()[0]
            look, looked = self.db.execute(f"SELECT COUNT(*), COUNT(look) FROM photos WHERE read = 1 AND {out}", of).fetchone()
        self._counted = what, now, {"photos": n, "read": read, "look": look, "looked": looked, "wrong": wrong}
        return dict(self._counted[2])

    def glance(self, top: str, inbox: list[str], books: list[str]) -> tuple[int, int, list[int]]:
        """What the list of the photo folders says of one, without its rows: how many photos, how many waiting, and four of them
        to know it by: the newest of the four newest folders, or the covers of the first books."""
        with self.lock:
            held = [(f, n, t or 0.0) for f, n, t in self.db.execute("SELECT folder, COUNT(*), MAX(taken) FROM photos GROUP BY folder")]
        come = set(inbox)
        faces: list[int] = []
        first = sorted((f for f, _, _ in held), key=way)[:4] if "" in books else [f for f, _, _ in heapq.nlargest(4, held, key=lambda x: x[2])]
        with self.lock:
            for k in range(4):  # the first of each, then their second …
                for f in first:
                    if "" in books:
                        names = sorted(self.db.execute("SELECT name, id FROM photos WHERE folder = ?", (f,)).fetchall(), key=lambda x: natural(x[0]))[:1] if not k else []
                        faces += [i for _, i in names]
                    elif r := self.db.execute("SELECT id FROM photos WHERE folder = ? ORDER BY taken DESC, id LIMIT 1 OFFSET ?", (f, k)).fetchone():
                        faces.append(r[0])
                if len(faces) >= 4 or "" in books:
                    break
        return sum(n for _, n, _ in held), sum(n for f, n, _ in held if waits(label(f, top), come)), faces[:4]

    def paths(self, pids: list[int]) -> dict[int, str]:
        with self.lock:
            return {i: r[0] for i in pids if (r := self.db.execute("SELECT path FROM photos WHERE id = ?", (i,)).fetchone())}

    def ids(self, paths: list[str]) -> dict[str, int]:
        with self.lock:
            return {p: r[0] for p in paths if (r := self.db.execute("SELECT id FROM photos WHERE path = ?", (p,)).fetchone())}

    def faults(self, n: int = 200) -> list[tuple[str, str]]:
        with self.lock:
            return self.db.execute("SELECT path, wrong FROM zips WHERE wrong != '' UNION ALL SELECT path, wrong FROM photos WHERE wrong NOT IN ('', ?, ?) ORDER BY path LIMIT ?", (READING, GONE, n)).fetchall()

    def shelf(self, top: str = "", inbox: list[str] | None = None, leave: list[str] | None = None, used: dict[str, float] | None = None, dims: int = 384, books: list[str] | None = None,
              right: Container[str] = (), had: Shelf | None = None) -> Shelf:
        """The rows as columns, for the rules, the folders by the library's names: what is in an `inbox` folder is waiting,
        and nothing is suggested into one, into what is under a `leave` folder or one of `books`, into a zip, or out of the library.
        `right`: the photos (their paths) the person said are where they belong. `had`: the shelf as it was made before: only the
        rows that changed since are read, for while the worker goes on some do every second, and they are few among all."""
        turn = int(self.turn or 0)  # before the rows: what is written meanwhile is read again the next time
        out = self._since(had, dims) if had is not None and had.look.shape[1] == dims else None
        s = out if out is not None else self._whole(dims)
        names = [label(f, top) for f in s.paths]
        come, off, bound = set(inbox or []), {x for x in leave or [] if x}, set(books or [])
        waiting = np.array([waits(f, come) for f in names], bool)
        left = np.array([f.startswith("/") or zipped(f) or within(f, off) or within(f, bound) for f in names], bool)
        said = np.zeros(len(s), bool)
        if right:
            with self.lock:
                some = [r[0] for r in self.db.execute("SELECT id FROM photos WHERE path IN (SELECT value FROM json_each(?))", (json.dumps(list(right)),))]
            said = np.isin(s.ids, some)
        same = had is not None and s._kept and names == had.folders and np.array_equal(~(waiting | left), had.target) and np.array_equal(waiting[s.folder] if len(s) else said, had.waiting)
        return replace(s, folders=names, waiting=waiting[s.folder] if len(s) else np.zeros(0, bool), target=~(waiting | left), used=used or {}, now=time.time(), turn=turn, top=top, right=said,
                       _kept=s._kept if same else {})

    def _rows(self, where: str = "", of: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
        with self.lock:
            return self.db.execute(f"SELECT id, folder, name, taken, own, lat, lon, camera, width, height, look FROM photos {where} ORDER BY id", of).fetchall()

    def _whole(self, dims: int) -> Shelf:
        rows = self._rows()
        paths: dict[str, int] = {}
        at = np.fromiter((paths.setdefault(r[1], len(paths)) for r in rows), np.int64, len(rows))
        return Shelf(ids=np.fromiter((r[0] for r in rows), np.int64, len(rows)), names=[r[2] for r in rows], folder=at, folders=[], paths=list(paths), waiting=np.zeros(0, bool), target=np.zeros(0, bool),
                     camera=[r[7] for r in rows], look=_looks(rows, dims), **_numbers(rows))

    def _since(self, had: Shelf, dims: int) -> Shelf | None:
        """A shelf brought up to date: the rows that came or changed since its turn, without those that went. None: so much is
        otherwise that it is made anew."""
        with self.lock:
            n = self.db.execute("SELECT COUNT(*) FROM (SELECT 1 FROM photos WHERE at > ? LIMIT ?)", (had.turn, len(had) // 3 + 1000)).fetchone()[0]
            gone = [r[0] for r in self.db.execute("SELECT id FROM gone WHERE at > ?", (had.turn,))]
        if n > len(had) // 3 + 999:
            return None
        rows = self._rows("WHERE at > ?", (had.turn,))
        ids = np.fromiter((r[0] for r in rows), np.int64, len(rows))
        where = np.searchsorted(had.ids, ids)
        old = np.zeros(len(rows), bool)
        old[where < len(had)] = had.ids[where[where < len(had)]] == ids[where < len(had)]
        if (~old).any() and len(had) and ids[~old].min() < had.ids[-1]:
            return None
        if not rows and not gone:
            return replace(had, _kept=dict(had._kept))
        paths = {p: i for i, p in enumerate(had.paths)}
        folder = np.fromiter((paths.setdefault(r[1], len(paths)) for r in rows), np.int64, len(rows))
        new = _numbers(rows)
        at = where[old]
        fresh = [r for r, x in zip(rows, old) if not x]
        moved = bool(gone or fresh) or bool((had.folder[at] != folder[old]).any()) or any(had.names[i] != r[2] for i, r in zip(at, (r for r, x in zip(rows, old) if x)))
        facts = moved or any(not np.array_equal(getattr(had, k)[at], v[old], equal_nan=v.dtype.kind == "f") for k, v in new.items()) or any(had.camera[i] != r[7] for i, r in zip(at, (r for r, x in zip(rows, old) if x)))

        def column(was: np.ndarray, now: np.ndarray) -> np.ndarray:
            out = np.concatenate([was, now[~old]])
            out[at] = now[old]
            return out

        def words(was: list[str], k: int) -> list[str]:
            out = [*was, *(r[k] for r in fresh)]
            for i, r in zip(at.tolist(), (r for r, x in zip(rows, old) if x)):
                out[i] = r[k]
            return out
        s = replace(had, ids=np.concatenate([had.ids, ids[~old]]), names=words(had.names, 2) if moved else had.names, folder=column(had.folder, folder), paths=list(paths), camera=words(had.camera, 7) if facts else had.camera,
                    look=column(had.look, _looks(rows, dims)), **{k: column(getattr(had, k), v) for k, v in new.items()})
        s._kept = {k: v for k, v in had._kept.items() if not moved and (not facts or _of(k) in BY_NAME) and _of(k) not in BY_LOOK}
        if "norm" in had._kept:  # the longest to work out, and the looks come a few at a time
            norm = np.concatenate([had._kept["norm"], np.zeros(len(fresh), np.float32)])
            touched = np.concatenate([at, np.arange(len(had), len(had) + len(fresh))])
            norm[touched] = np.linalg.norm(s.look[touched].astype(np.float32), axis=1)
            s._kept["norm"] = norm
            if "seen" in had._kept and had.eye is not None:
                seen = np.concatenate([had._kept["seen"], np.zeros((len(fresh), had._kept["seen"].shape[1]), np.float32)])
                seen[touched] = had.eye.sees(s.look[touched])
                s._kept["seen"] = seen
        if gone:
            stay = ~np.isin(s.ids, np.setdiff1d(np.array(gone, np.int64), ids))
            keep_ = np.flatnonzero(stay).tolist()
            s = replace(s, names=[s.names[i] for i in keep_], camera=[s.camera[i] for i in keep_], _kept={k: v[stay] for k, v in s._kept.items() if k in ("norm", "seen")},
                        **{k: getattr(s, k)[stay] for k in ("ids", "folder", "look", *new)})
        held = np.bincount(s.folder, minlength=len(s.paths)) > 0
        if not held.all():  # a folder with nothing left in it is none here
            s = replace(s, folder=(np.cumsum(held) - 1)[s.folder], paths=[p for p, x in zip(s.paths, held) if x])
        return s


BY_NAME = frozenset(("covers", "low", "kind", "numbered", "folder of each", "places", "every folder", "plain names", "spans", "said", "examples"))  # what is worked out of names and folders alone
BY_LOOK = frozenset(("norm", "seen", "look"))  # and what goes by the looks


def _of(key: Any) -> str:
    """What is kept by a key goes by: the first word of it, or, of a condition, what is asked about."""
    return key if isinstance(key, str) else key[1] if key[0] == "holds" else key[0]


def _numbers(rows: list[tuple[Any, ...]]) -> dict[str, np.ndarray]:
    def floats(k: int) -> np.ndarray:
        return np.fromiter((np.nan if r[k] is None else r[k] for r in rows), np.float64, len(rows))
    return {"taken": floats(3), "own": np.fromiter((bool(r[4]) for r in rows), bool, len(rows)), "lat": floats(5), "lon": floats(6),
            "width": np.fromiter((r[8] for r in rows), np.int64, len(rows)), "height": np.fromiter((r[9] for r in rows), np.int64, len(rows))}


def _looks(rows: list[tuple[Any, ...]], dims: int) -> np.ndarray:
    blank = bytes(dims)
    return np.frombuffer(b"".join(r[10] if r[10] and len(r[10]) == dims else blank for r in rows), np.int8).reshape(len(rows), dims).copy()


def forget(folder: Path) -> None:
    shutil.rmtree(folder, ignore_errors=True)


def owner_dir(data: str | os.PathLike[str], library: str) -> Path:
    return Path(data) / "photos" / library
