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
from collections.abc import Iterable, Iterator
from contextlib import closing
from pathlib import Path
from typing import Any
from urllib.parse import quote

import numpy as np

from .photorules import Shelf, natural, way
from .photozip import LOOSE, zipped

SHORT = 256  # px of the short side of a small picture: enough for the model, which is given all of it, and for a grid
LENT = 120.0  # seconds a device has a photo for before another may look at it
PICTURES = frozenset("jpg jpeg jfif png webp gif bmp tif tiff heic heif avif".split())
READING = "reading"  # `wrong` while the worker has the file open: it is left at a file that stopped it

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


def label(folder: str, top: str) -> str:
    """A folder of the storage place as a library whose top is `top` names it: by the way from its top ('' the top itself),
    and with a '/' first when it is not in the library (a folder new photos come from)."""
    return folder[len(top):].strip("/") if under(folder, top) else f"/{folder}"


def full(name: str, top: str) -> str:
    """The folder of the storage place a library's name for it means: the other way round."""
    return name.strip("/") if name.startswith("/") else "/".join(x for x in (top, name) if x)


def outside(folders: list[str]) -> tuple[str, list[str]]:
    """The rows in none of these folders of the storage place, nor under one, nor in a zip: a condition on `folder`, and its
    values. '' is all of it."""
    if "" in folders:
        return "0", []
    return " AND ".join([LOOSE, *["NOT (folder = ? OR (folder > ? AND folder < ?))"] * len(folders)]), [x for f in folders for x in (f, f"{f}/", f"{f}0")]  # '0' is the sign after '/'


def waits(name: str, inbox: list[str]) -> bool:
    """Whether what is in a folder is still to be put away: '' in the inbox is the top's own photos, not what is under it. A
    zip is a book, wherever it is."""
    return not zipped(name) and any(name == x or (x != "" and under(name, x)) for x in inbox)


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
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.execute("PRAGMA synchronous = OFF")  # made again if it is lost
        self.db.executescript(TABLES)

    def close(self) -> None:
        self.db.close()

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

    def wears(self, model: str) -> None:
        """The vectors are this model's: another's are thrown away, two models' are not alike."""
        if self.said("model") != model:
            with self.lock:
                self.db.execute("UPDATE photos SET look = NULL, lent = 0 WHERE look IS NOT NULL")
            self.say("model", model)
            self.changed()

    # ── what is in the folders
    def meet(self, found: dict[str, tuple[int, float]]) -> tuple[int, int]:
        """The photos as they are now ({path: (size, mtime)}): new ones get a row, one that moved keeps its own, one that
        changed is read again, one that is gone goes. (new or changed, gone)."""
        with self.lock:
            had = {p: (i, s, m) for i, p, s, m in self.db.execute("SELECT id, path, size, mtime FROM photos")}
            gone = {p: v for p, v in had.items() if p not in found}
            lost: dict[tuple[int, float], list[str]] = {}
            for p, (_, s, m) in gone.items():
                lost.setdefault((s, m), []).append(p)
            new = changed = 0
            self.db.execute("BEGIN IMMEDIATE")
            try:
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
                self.db.execute("COMMIT")
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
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
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            self.db.execute("DELETE FROM zips")
            self.db.executemany("INSERT INTO zips VALUES (?, ?, ?, ?, ?)", [(p, *v) for p, v in zips.items()])
            self.db.execute("COMMIT")

    def moved(self, pid: int, path: str) -> None:
        with self.lock:
            folder, _, name = path.rpartition("/")
            self.db.execute("DELETE FROM photos WHERE path = ? AND id != ?", (path, pid))
            self.db.execute("UPDATE photos SET path = ?, folder = ?, name = ? WHERE id = ?", (path, folder, name, pid))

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
        """Photos to read (id, path, mtime): the folder that is open on a page (`open`), then `ahead` (each folder's first
        page: its cover), then the ones waiting to be put away, then the newest."""
        todo = "SELECT id, path, mtime FROM photos WHERE read = 0 AND wrong = ''"
        with self.lock:
            out = self.db.execute(f"{todo} AND folder = ? ORDER BY name LIMIT ?", (self.said("open"), n)).fetchall()
            had = {r[0] for r in out}
            while ahead and len(out) < n:
                if (i := ahead.popleft()) not in had and (r := self.db.execute(f"{todo} AND id = ?", (i,)).fetchone()):
                    out.append(r)
                    had.add(i)
            if len(out) < n:
                self.db.create_function("waits", 1, lambda f: waits(label(f, top), inbox or []), deterministic=True)
                out += [r for r in self.db.execute(f"{todo} ORDER BY waits(folder) DESC, mtime DESC LIMIT ?", (n,)) if r[0] not in had][:n - len(out)]
        return out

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
        """Files a worker was at when it ended before its time: they are not opened again until they change."""
        with self.lock:
            return self.db.execute("UPDATE photos SET wrong = 'stopped' WHERE wrong = ?", (READING,)).rowcount

    def learned(self, pid: int, facts: dict[str, Any]) -> None:
        with self.lock:
            if facts.get("wrong"):
                self.db.execute("UPDATE photos SET read = 0, wrong = ? WHERE id = ?", (facts["wrong"][:200], pid))
            else:
                self.db.execute("UPDATE photos SET read = 1, wrong = '', taken = ?, own = ?, lat = ?, lon = ?, camera = ?, width = ?, height = ? WHERE id = ?",
                                (facts.get("taken"), int(facts.get("own", False)), facts.get("lat"), facts.get("lon"), facts.get("camera", "")[:80], facts["width"], facts["height"], pid))

    # ── what is in the picture
    def lend(self, n: int, last: bool = False, books: list[str] | None = None) -> list[int]:
        """Photos to be looked at, for whoever asks: theirs for LENT seconds. The worker takes the newest; a device begins at
        the other end (`last`), so the two do not meet before the end. The pages of `books` (folders of the place) are not looked at."""
        now = time.time()
        out, of = outside(books or [])
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            got = [r[0] for r in self.db.execute(f"SELECT id FROM photos WHERE look IS NULL AND read = 1 AND wrong = '' AND lent < ? AND {out} ORDER BY id {'ASC' if last else 'DESC'} LIMIT ?", (now, *of, n))]
            self.db.executemany("UPDATE photos SET lent = ? WHERE id = ?", [(now + LENT, i) for i in got])
            self.db.execute("COMMIT")
        return got

    def give_back(self, pids: list[int]) -> None:
        with self.lock:
            self.db.executemany("UPDATE photos SET lent = 0 WHERE id = ? AND look IS NULL", [(i,) for i in pids])

    def take(self, looks: list[tuple[int, bytes]]) -> int:
        """Vectors of photos that had none: how many were kept."""
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            n = sum(self.db.execute("UPDATE photos SET look = ?, lent = 0 WHERE id = ? AND look IS NULL AND read = 1", (v, i)).rowcount for i, v in looks)
            self.db.execute("COMMIT")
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
        out, of = outside(books or [])
        with self.lock:
            n, read, wrong = self.db.execute("SELECT COUNT(*), COALESCE(SUM(read), 0), COALESCE(SUM(wrong NOT IN ('', ?)), 0) FROM photos", (READING,)).fetchone()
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
            return self.db.execute("SELECT path, wrong FROM zips WHERE wrong != '' UNION ALL SELECT path, wrong FROM photos WHERE wrong NOT IN ('', ?) ORDER BY path LIMIT ?", (READING, n)).fetchall()

    def shelf(self, top: str = "", inbox: list[str] | None = None, leave: list[str] | None = None, used: dict[str, float] | None = None, dims: int = 384, books: list[str] | None = None) -> Shelf:
        """The rows as columns, for the rules, the folders by the library's names: what is in an `inbox` folder is waiting,
        and nothing is suggested into one, into what is under a `leave` folder or one of `books`, into a zip, or out of the library."""
        with self.lock:
            rows = self.db.execute("SELECT id, folder, name, taken, own, lat, lon, camera, width, height, look, mtime FROM photos ORDER BY id").fetchall()
        folders: dict[str, int] = {}
        at = np.fromiter((folders.setdefault(r[1], len(folders)) for r in rows), np.int64, len(rows))
        names = [label(f, top) for f in folders]
        waiting = np.array([waits(f, inbox or []) for f in names], bool)
        left = np.array([f.startswith("/") or zipped(f) or any(under(f, x) for x in leave or [] if x) or any(under(f, x) for x in books or []) for f in names], bool)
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
