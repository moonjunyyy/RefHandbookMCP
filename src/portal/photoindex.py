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
CREATE INDEX IF NOT EXISTS photos_folder ON photos(folder);
CREATE INDEX IF NOT EXISTS photos_todo ON photos(read, wrong) WHERE look IS NULL;
CREATE TABLE IF NOT EXISTS zips (  -- the zips as they were when their pages were written down: one that has not changed is not opened again
    path    TEXT PRIMARY KEY,
    size    INTEGER NOT NULL,
    mtime   REAL NOT NULL,
    n       INTEGER NOT NULL,          -- its pages
    wrong   TEXT NOT NULL              -- why it could not be read
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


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
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.execute("PRAGMA synchronous = OFF")  # made again if it is lost
        self.db.executescript(TABLES)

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
                    self.db.execute(*(("UPDATE OR REPLACE zips SET path = ? WHERE path = ?", (q, p)) if q else ("DELETE FROM zips WHERE path = ?", (p,))))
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

    # ── what stands where
    def counts(self, books: list[str] | None = None) -> dict[str, int]:
        """How many there are, how many of them were read, are to be looked at (`look`) and were (`looked`), and could not be read."""
        out, of = self.outside(books or [])
        with self.lock:
            n, read, wrong = self.db.execute("SELECT COUNT(*), COALESCE(SUM(read), 0), COALESCE(SUM(wrong NOT IN ('', ?, ?)), 0) FROM photos", (READING, GONE)).fetchone()
            wrong += self.db.execute("SELECT COUNT(*) FROM zips WHERE wrong != ''").fetchone()[0]
            look, looked = self.db.execute(f"SELECT COUNT(*), COUNT(look) FROM photos WHERE read = 1 AND {out}", of).fetchone()
        return {"photos": n, "read": read, "look": look, "looked": looked, "wrong": wrong}

    def paths(self, pids: list[int]) -> dict[int, str]:
        with self.lock:
            return {i: r[0] for i in pids if (r := self.db.execute("SELECT path FROM photos WHERE id = ?", (i,)).fetchone())}

    def ids(self, paths: list[str]) -> dict[str, int]:
        with self.lock:
            return {p: r[0] for p in paths if (r := self.db.execute("SELECT id FROM photos WHERE path = ?", (p,)).fetchone())}

    def faults(self, n: int = 200) -> list[tuple[str, str]]:
        with self.lock:
            return self.db.execute("SELECT path, wrong FROM zips WHERE wrong != '' UNION ALL SELECT path, wrong FROM photos WHERE wrong NOT IN ('', ?, ?) ORDER BY path LIMIT ?", (READING, GONE, n)).fetchall()

    def shelf(self, top: str = "", inbox: list[str] | None = None, leave: list[str] | None = None, used: dict[str, float] | None = None, dims: int = 384, books: list[str] | None = None) -> Shelf:
        """The rows as columns, for the rules, the folders by the library's names: what is in an `inbox` folder is waiting,
        and nothing is suggested into one, into what is under a `leave` folder or one of `books`, into a zip, or out of the library."""
        with self.lock:
            rows = self.db.execute("SELECT id, folder, name, taken, own, lat, lon, camera, width, height, look, mtime FROM photos ORDER BY id").fetchall()
        folders: dict[str, int] = {}
        at = np.fromiter((folders.setdefault(r[1], len(folders)) for r in rows), np.int64, len(rows))
        names = [label(f, top) for f in folders]
        come, off, bound = set(inbox or []), {x for x in leave or [] if x}, set(books or [])
        waiting = np.array([waits(f, come) for f in names], bool)
        left = np.array([f.startswith("/") or zipped(f) or within(f, off) or within(f, bound) for f in names], bool)
        look = np.zeros((len(rows), dims), np.int8)
        for i, r in enumerate(rows):
            if r[10] and len(r[10]) == dims:
                look[i] = np.frombuffer(r[10], np.int8)

        def column(k: int) -> np.ndarray:
            return np.fromiter((np.nan if r[k] is None else r[k] for r in rows), np.float64, len(rows))
        return Shelf(ids=np.fromiter((r[0] for r in rows), np.int64, len(rows)), names=[r[2] for r in rows], folder=at, folders=names,
                     waiting=waiting[at] if rows else np.zeros(0, bool), target=~(waiting | left), taken=column(3), own=np.fromiter((bool(r[4]) for r in rows), bool, len(rows)),
                     lat=column(5), lon=column(6), camera=[r[7] for r in rows], width=np.fromiter((r[8] for r in rows), np.int64, len(rows)),
                     height=np.fromiter((r[9] for r in rows), np.int64, len(rows)), look=look, used=used or {}, now=time.time())


def forget(folder: Path) -> None:
    shutil.rmtree(folder, ignore_errors=True)


def owner_dir(data: str | os.PathLike[str], library: str) -> Path:
    return Path(data) / "photos" / library
