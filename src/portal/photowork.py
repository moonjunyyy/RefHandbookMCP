"""The work behind a person's photo folders, in a process of its own (docs/photos.md §2): it walks the folders, reads each
new photo — when and where it was taken, by what, how large — makes its small picture, and looks at what is in it.

    python -m portal.photowork index '{"index": …, "root": …, "top": …, "inbox": [...], "books": [...], "model": …, "threads": 2}'
    python -m portal.photowork look  '{"model": …}'  < a small picture (jpeg)  > its vector, as kept

The vault service starts it when a library has something new and it ends by itself when nothing is left, so nothing of it — the
model, the readers of pictures — stays in the service, and a file that breaks a reader ends this process and not the
service. It runs behind everything else on the host (nice 19). The files are reached as the service reaches them (the one
file core, portal/filecore.py: no link followed) and are only ever read.

The model says what is in a picture as a vector: two pictures alike have vectors that point the same way. It is a file of
the photos app's build (apps/photos/model.json), the same one a person's device is given (apps/photos/src/look-worker.ts),
and both give it the same: all of the small picture, squeezed to a square — its middle alone told a person's folders apart
less well (docs/photos.md §4) — and one picture at a time: its numbers are 8 bits, scaled by all it is given at once, so a
picture looked at among others would come out a little otherwise each time."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import signal
import stat
import sys
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from itertools import islice
from pathlib import Path
from typing import Any

import numpy as np

from . import filecore, photoeye, photorules, photozip
from .photoindex import GONE, LONG, READING, SHORT, Index, full, is_picture, label, small

ENDS = 65536  # bytes of either end of a file, by which most that are as large as another are told apart
ASKED = 128  # photos held to the policy at once
AGAIN_FROM = 200  # photos moved since, or a fiftieth of them if that is more, from which all are held to it again at once
AGAIN_AFTER, AGAIN_SOON = 20, 3  # and when fewer did: once so many times as long has gone by as asking all of them took; when many did, no sooner than this many times
MEANWHILE, SOONEST = 10, 60.0  # and while photos are read: of those that wait, once so many times as long has gone by as asking took, and so many seconds
BATCH = 32  # photos read before the next are chosen: what a page came to show meanwhile goes first
EARLY = 1.0  # seconds of a first walk after which what it found is told
LARGEST = 300_000_000  # pixels of a picture that is opened
QUALITY = 82
NAMED = re.compile(r"(?<!\d)((?:19|20)\d\d)[-._]?(0[1-9]|1[0-2])[-._]?(0[1-9]|[12]\d|3[01])(?:(?:[-._ T]*|\s+at\s+)([01]\d|2[0-3])[-._:]?([0-5]\d)(?:[-._:]?([0-5]\d))?)?")


# ── the folders ───────────────────────────────────────────────────────────


def walk(place: filecore.Storage, tops: list[str], bound: Callable[[str, int, float], dict[str, tuple[int, float]]] | None = None,
         tell: Callable[[dict[str, tuple[int, float]]], None] | None = None, others: list[str] | None = None) -> dict[str, tuple[int, float]]:
    """Every photo under these folders of a place: {path: (size, mtime)}. A name with a dot first, a link and what is no
    regular file are left out; a folder that is not there holds nothing. `bound`: the pages of a zip, asked for each there is.
    `tell` hears of what was found every second or so, while it goes on; `others` is given the archives that are not read here."""
    found: dict[str, tuple[int, float]] = {}
    told, at_ = 0, time.monotonic()
    zips: list[tuple[str, int, float]] = []

    def down(fd: int, at: str) -> None:
        nonlocal told, at_
        inner = []
        if tell and time.monotonic() - at_ > EARLY and len(found) > told:
            tell(dict(islice(found.items(), told, None)))
            told, at_ = len(found), time.monotonic()
        with os.scandir(fd) as it:
            for e in it:
                if e.name.startswith("."):
                    continue
                st = e.stat(follow_symlinks=False)
                if stat.S_ISDIR(st.st_mode):
                    inner.append(e.name)
                elif stat.S_ISREG(st.st_mode) and is_picture(e.name):
                    found[f"{at}{e.name}"] = (st.st_size, st.st_mtime)
                elif bound and stat.S_ISREG(st.st_mode) and photozip.is_zip(e.name):
                    zips.append((f"{at}{e.name}", st.st_size, st.st_mtime))
                elif others is not None and stat.S_ISREG(st.st_mode) and photozip.is_other(e.name):
                    others.append(f"{at}{e.name}")
        for name in inner:
            try:
                sub = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
            except OSError:
                continue
            try:
                down(sub, f"{at}{name}/")
            finally:
                os.close(sub)

    for top in sorted(set(tops)):
        if any(top != x and (not x or top.startswith(x + "/")) for x in tops):
            continue  # inside another
        try:
            fd = place._dir_fd(place._parts(top))
        except (OSError, ValueError):
            continue
        try:
            down(fd, f"{top}/" if top else "")
        finally:
            os.close(fd)
    if tell and zips and len(found) > told:
        tell(dict(islice(found.items(), told, None)))
        told, at_ = len(found), time.monotonic()
    for z in zips:  # a folder may hold nothing but these, and each is to be opened: they are told of as they are
        found |= bound(*z)  # type: ignore[misc]
        if tell and time.monotonic() - at_ > EARLY and len(found) > told:
            tell(dict(islice(found.items(), told, None)))
            told, at_ = len(found), time.monotonic()
    return found


def stands(place: filecore.Storage, top: str) -> bool:
    try:
        return place.kind(top) == "dir"
    except ValueError:
        return False


# ── one photo ─────────────────────────────────────────────────────────────


def _seconds(text: Any) -> float | None:
    """EXIF's '2024:05:01 12:30:00' as seconds on that clock."""
    m = re.match(r"(\d{4})[:\-](\d\d)[:\-](\d\d)[ T](\d\d):(\d\d):(\d\d)", str(text or ""))
    try:
        return datetime(*map(int, m.groups()), tzinfo=timezone.utc).timestamp() if m else None  # type: ignore[arg-type]
    except ValueError:
        return None


def when_named(name: str) -> float | None:
    """The time a file's name says: 20240501_123000, IMG-20240501-WA0001, Screenshot 2024-05-01 at 12.30.00."""
    m = NAMED.search(name)
    if not m:
        return None
    y, mo, d, h, mi, s = (int(x) if x else 0 for x in m.groups())
    try:
        return datetime(y, mo, d, h, mi, s, tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None


def _degrees(value: Any, side: Any) -> float | None:
    try:
        d, m, s = (float(x) for x in value)
        out = d + m / 60 + s / 3600
        return -out if str(side).strip("\0 ").upper() in ("S", "W") else out
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def facts(im: Any, name: str, mtime: float) -> dict[str, Any]:
    """What a photo's file says of it: when and where, by which camera; the time by its name, else by its file, when it says none."""
    from PIL.ExifTags import GPS, IFD, Base

    exif = im.getexif()
    more = exif.get_ifd(IFD.Exif)
    taken = _seconds(more.get(Base.DateTimeOriginal)) or _seconds(more.get(Base.DateTimeDigitized))
    own = taken is not None
    if taken is None:
        taken = when_named(name)
    if taken is None:
        taken = mtime + datetime.fromtimestamp(mtime).astimezone().utcoffset().total_seconds()  # type: ignore[union-attr]  # the host's own clock
    where = exif.get_ifd(IFD.GPSInfo)
    lat, lon = _degrees(where.get(GPS.GPSLatitude), where.get(GPS.GPSLatitudeRef)), _degrees(where.get(GPS.GPSLongitude), where.get(GPS.GPSLongitudeRef))
    if lat is None or lon is None or (lat == 0 and lon == 0) or abs(lat) > 90 or abs(lon) > 180:
        lat = lon = None
    make, model = (re.sub(r"[\0\s]+", " ", str(exif.get(k) or "")).strip() for k in (Base.Make, Base.Model))
    camera = model if not make or model.lower().startswith(make.lower().split(" ")[0]) else f"{make} {model}".strip()
    return {"taken": taken, "own": own, "lat": lat, "lon": lon, "camera": camera}


def read(f: Any, name: str, mtime: float) -> tuple[dict[str, Any], bytes]:
    """A photo's facts and its small picture: upright, sRGB, the short side SHORT, the long one no more than LONG times that."""
    from PIL import Image, ImageCms, ImageOps

    Image.MAX_IMAGE_PIXELS = LARGEST
    if name.lower().endswith((".heic", ".heif")):
        import pillow_heif

        pillow_heif.register_heif_opener(thumbnails=False)
    with Image.open(f) as im:
        said = facts(im, name, mtime)
        width, height = im.size
        if im.getexif().get(0x0112, 1) >= 5:
            width, height = height, width
        icc = im.info.get("icc_profile")
        im.draft("RGB", (2 * SHORT, 2 * SHORT))  # a jpeg is opened at an eighth, a quarter or a half where that is enough
        out = ImageOps.exif_transpose(im)
        if out.mode in ("RGBA", "LA", "PA") or "transparency" in out.info:
            out = out.convert("RGBA")
            under = Image.new("RGBA", out.size, "white")
            under.alpha_composite(out)
            out = under
        w, h = out.size
        if max(w, h) > LONG * min(w, h):  # a panorama: its middle; a page scrolled through: where it begins
            w, h = min(w, LONG * h), min(h, LONG * w)
            left = (out.width - w) // 2
            out = out.crop((left, 0, left + w, h))
        scale = SHORT / min(w, h)
        size = (max(SHORT, round(w * scale)), max(SHORT, round(h * scale)))
        if icc and out.mode in ("RGB", "RGBA"):
            out = out.convert("RGB").resize(size, Image.Resampling.BICUBIC, reducing_gap=3)
            try:
                out = ImageCms.profileToProfile(out, ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile("sRGB"), outputMode="RGB") or out
            except (ImageCms.PyCMSError, OSError, ValueError):
                pass
        else:
            out = out.convert("RGB").resize(size, Image.Resampling.BICUBIC, reducing_gap=3)
        kept = io.BytesIO()
        out.save(kept, "JPEG", quality=QUALITY)
    return said | {"width": width, "height": height}, kept.getvalue()


# ── the looking ───────────────────────────────────────────────────────────


class Eye:
    """The model, given one small picture at a time; several at once are several threads, each its own picture."""

    def __init__(self, folder: Path, threads: int):
        import onnxruntime as ort

        self.said = json.loads((Path(folder) / "model.json").read_text())
        o = ort.SessionOptions()
        o.intra_op_num_threads = o.inter_op_num_threads = 1
        o.log_severity_level = 3
        self.run = ort.InferenceSession(str(Path(folder) / self.said["file"]), o, providers=["CPUExecutionProvider"])
        self.entry = self.run.get_inputs()[0].name
        self.pool = ThreadPoolExecutor(max(1, threads))

    def pixels(self, picture: bytes) -> Any:
        import numpy as np
        from PIL import Image

        n = self.said["side"]
        with Image.open(io.BytesIO(picture)) as im:
            a = np.asarray(im.convert("RGB").resize((n, n), Image.Resampling.BILINEAR), np.float32) / 255
        return ((a - np.array(self.said["mean"], np.float32)) / np.array(self.said["std"], np.float32)).transpose(2, 0, 1)[None]

    def look(self, picture: bytes) -> bytes:
        out = self.run.run(None, {self.entry: self.pixels(picture)})[0]
        return small(out.reshape(-1, out.shape[-1])[0])  # the first token stands for the whole picture


# ── a library, from its folders to what does not fit ──────────────────────


def index(d: dict[str, Any], ended: threading.Event) -> dict[str, int]:
    """All there is to do for a library, in its order, until nothing is left or it is told to end (another library's turn: the
    next run goes on from here): its folders are walked, its photos read, the files that are one and the same found, what is in
    the pictures looked at, and those that were put away held to the policy. Those that wait are held to it meanwhile (`between`)."""
    at = Index(Path(d["index"]))
    place = filecore.Storage(Path(d["root"]), ro=True)
    n = {"new": 0, "gone": 0, "read": 0, "looked": 0, "judged": 0}
    try:
        at.stopped()
        at.cut()
        if d.get("walk", True) and not walked(at, place, d, n, ended):
            return n
        read_all(at, place, d, n, ended, between(at, d, n, ended) if d.get("policy") else lambda: None)
        if d.get("policy") and not ended.is_set():
            judge(at, d, n, ended)
    finally:
        at.close()
    return n


def walked(at: Index, place: filecore.Storage, d: dict[str, Any], n: dict[str, int], ended: threading.Event) -> bool:
    """The folders as they are now. False: they went elsewhere meanwhile, and what was seen is not taken."""
    top, inbox = d["top"], d.get("inbox") or []
    zips: dict[str, tuple[int, float, int, str]] = {}
    empty, since, begun = not at.counts()["photos"], at.said("stirred"), time.monotonic()

    def bound(path: str, size: int, mtime: float) -> dict[str, tuple[int, float]]:
        """The pages of a zip: as they are written down, or, of one that is new, from its own list. They are as old as it is."""
        why, held = at.shut(path), at.bound(path, size, mtime)
        if held is None:
            why, held = "", {}
            if ended.is_set():
                n["again"] = 1  # the next run opens it
                return held
            try:
                with photozip.Zips(place, is_picture) as z:
                    held = {f"{path}/{name}": (i.file_size, mtime) for name, i in z.pages(path).items()}
                why = "" if held else photozip.EMPTY
            except photozip.Shut as e:
                why = str(e)
            except (OSError, ValueError):  # it could not be reached: tried again the next time
                why, mtime = photozip.BROKEN, -1.0
        zips[path] = size, mtime, len(held), why
        return held
    others: list[str] = []
    found = walk(place, [top, *(full(x, top) for x in inbox)], bound, at.first if empty else None, others)
    met = at.meet(found, since) if stands(place, top) else None
    if met is None:  # moved while it was walked: what was seen is not how it is. Whoever moved it on a page has asked for another walk
        return False
    n["new"], n["gone"] = met
    at.binds(zips | {p: (0, 0.0, 0, photozip.OTHER) for p in others})
    at.say("walked", str(int(datetime.now().timestamp())))
    at.say("walk took", f"{time.monotonic() - begun:.1f}")
    return True


def read_all(at: Index, place: filecore.Storage, d: dict[str, Any], n: dict[str, int], ended: threading.Event, meanwhile: Callable[[], None]) -> None:
    top, inbox, books = d["top"], d.get("inbox") or [], [full(x, d["top"]) for x in d.get("books") or []]
    threads, ahead = max(1, int(d.get("threads") or 1)), at.covers()
    eye: Eye | None = None
    zips_open = photozip.Zips(place, is_picture)  # those a batch is in

    def one(todo: tuple[int, str, float]) -> tuple[int, dict[str, Any], bytes]:
        pid, path, mtime = todo
        try:
            page = zips_open.page(path) if photozip.zipped(path) else None
            f = io.BytesIO(page) if page is not None else place.open_file(path)[0]
            with f:
                said, picture = read(f, path.rpartition("/")[2], mtime)
            return pid, said, picture
        except photozip.Shut as e:
            return pid, {"wrong": str(e)}, b""
        except Exception as e:  # noqa: BLE001 — whatever a file is, the next is read
            parts = path.split("/")
            there = any(place.stamp("/".join(parts[:k])) for k in range(len(parts), 0, -1))  # it, or the zip it is in
            return pid, {"wrong": f"{type(e).__name__}: {e}"[:200] or "?" if there else GONE}, b""

    with ThreadPoolExecutor(threads) as pool:
        more, told, held, seen = True, time.monotonic(), False, False
        while more and not ended.is_set():
            meanwhile()
            todo = at.unread(BATCH, top, inbox, ahead)
            at.reading([i for i, _, _ in todo])
            for pid, said, picture in pool.map(one, todo):
                if picture:
                    p = at.small_of(pid)
                    p.parent.mkdir(exist_ok=True, mode=0o700)
                    p.write_bytes(picture)
                at.learned(pid, said)
            zips_open.close()
            n["read"] += len(todo)
            if len(todo) < BATCH and not held:
                same(at, place, ended)  # before they are looked at: that takes hours where there are many, and has no part in it
                held = True
            if held and not seen and len(todo) < BATCH:  # each file is opened for it once: a little at a time, between what comes and what is looked at
                seen = pictures(at, place, pool, ended, EARLY)
            lent = at.lend(BATCH, books=books) if d.get("model") and len(todo) < BATCH else []  # looking takes ten times as long: every photo has its picture first
            if lent:
                if eye is None:
                    eye = Eye(Path(d["model"]), threads)
                    at.wears(eye.said["sha256"])
                looks: list[tuple[int, bytes]] = []
                for pid, future in deque((i, eye.pool.submit(lambda i=i: eye.look(at.small_of(i).read_bytes()))) for i in lent):
                    try:
                        looks.append((pid, future.result()))
                    except Exception as e:  # noqa: BLE001
                        at.learned(pid, {"wrong": f"look: {type(e).__name__}: {e}"})
                n["looked"] += at.take(looks)
            more = bool(todo or lent) or not seen
            if more and time.monotonic() - told > EARLY or not more and n["read"] + n["looked"]:  # a page has something new to ask for
                at.changed()
                told = time.monotonic()
        if ended.is_set():  # what was lent to this process is free again at once
            at.db.execute("UPDATE photos SET wrong = '' WHERE wrong = ?", (READING,))
            at.give_back([r[0] for r in at.db.execute("SELECT id FROM photos WHERE look IS NULL AND lent > 0")])
            at.changed()


# ── files that are one and the same ───────────────────────────────────────


def hashed(f: Any, size: int, whole_: bool) -> str:
    """What is in a file as one number; or, first, of its two ends alone: most files as large as another are told apart by that."""
    h = hashlib.blake2b(digest_size=16)
    if whole_:
        while part := f.read(1 << 20):
            h.update(part)
        return h.hexdigest()
    h.update(f.read(ENDS))
    if size > 2 * ENDS:
        f.seek(size - ENDS)
    h.update(f.read(ENDS))
    return ("" if size <= 2 * ENDS else "~") + h.hexdigest()


def same(at: Index, place: filecore.Storage, ended: threading.Event) -> None:
    """Finds the files, and the zips, that are another's copy to the last bit, whatever they are called. Only files as large as another
    are opened."""
    found = False
    at.rehash()
    for whole_ in (False, True):
        for zips in (False, True):
            while not ended.is_set() and (some := at.unhashed(BATCH, whole_, zips)):
                got = []
                for key, path, size, mtime in some:
                    try:
                        f, now = place.open_file(path)
                        with f:
                            got.append((key, size, mtime, hashed(f, size, whole_) if now == size else "?"))
                    except (OSError, ValueError):
                        got.append((key, size, mtime, "?"))  # it is not there now: asked for again the next time
                at.hashes(got, whole_, zips)
                found |= any(h != "?" for *_, h in got)
    if found:
        at.changed()


def begins(f: Any) -> str:
    """Where the picture's own data begin in a file, as one number: of a JPEG, a PNG or a WebP what the picture is made of, up to ENDS bytes of
    it, and nothing of what stands beside it — when and where it was taken, which way up it is shown, its colour profile, a word, what
    hangs on its end. '' for what is packed otherwise."""
    h, left = hashlib.blake2b(digest_size=16), ENDS
    top = f.read(12)
    if top[:2] == b"\xff\xd8":
        f.seek(2)
        while True:
            mark = f.read(1)
            if mark != b"\xff":
                return ""
            while mark == b"\xff":
                mark = f.read(1)
            if not mark or mark == b"\xd9":
                return ""
            size = int.from_bytes(f.read(2), "big") - 2
            if size < 0:
                return ""
            if 0xE0 <= mark[0] <= 0xEF and mark[0] != 0xEE or mark[0] == 0xFE:  # an application's own, or words; but 0xEE says what the colours are
                f.seek(size, 1)
                continue
            h.update(mark + f.read(size))
            if mark == b"\xda":
                data = f.read(left)
                end = data.find(b"\xff\xd9")
                h.update(data if end < 0 else data[:end])
                return h.hexdigest()
    png = top[:8] == b"\x89PNG\r\n\x1a\n"
    if not png and not (top[:4] == b"RIFF" and top[8:12] == b"WEBP"):
        return ""
    f.seek(8 if png else 12)
    own = (b"IHDR", b"PLTE", b"tRNS", b"acTL", b"fcTL", b"IDAT", b"fdAT") if png else (b"VP8 ", b"VP8L", b"ALPH", b"ANIM", b"ANMF")
    some = False
    while left > 0 and len(part := f.read(8)) == 8:
        size, kind = (int.from_bytes(part[:4], "big"), part[4:]) if png else (int.from_bytes(part[4:], "little"), part[:4])
        beside = 4 if png else size % 2  # what ends a part: its sum, or what makes it even
        if kind not in own:
            f.seek(size + beside, 1)
            continue
        data = f.read(min(size, left))
        some |= kind in (b"IDAT", b"VP8 ", b"VP8L", b"ANMF")
        left -= len(data)
        h.update(data)  # not how many parts it is in: another program divides it otherwise
        f.seek(size - len(data) + beside, 1)
    return h.hexdigest() if some else ""


def pictured(f: Any, name: str) -> str:
    """The picture of a file as one number: its points, bit for bit, as the file holds them, and nothing else of the file."""
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = LARGEST
    if name.lower().endswith((".heic", ".heif")):
        import pillow_heif

        pillow_heif.register_heif_opener(thumbnails=False)
    h = hashlib.blake2b(digest_size=16)
    with Image.open(f) as im:
        frames = getattr(im, "n_frames", 1) if im.format not in ("MPO", "HEIF") else 1  # what these hold besides is no part of what is seen
        for k in range(frames):
            im.seek(k)
            im.load()
            out: Any = im
            if im.mode in ("P", "PA", "LA", "1", "L"):  # packed otherwise, the same is seen
                out = im.convert("RGBA" if im.mode in ("PA", "LA") or "transparency" in im.info else "RGB")
            h.update(f"{out.mode} {out.width} {out.height};".encode())
            h.update(out.tobytes())
    return h.hexdigest()


def pictures(at: Index, place: filecore.Storage, pool: ThreadPoolExecutor, ended: threading.Event, long: float) -> bool:
    """Finds the files that hold one picture, the same bit for bit, whatever else they say. Of each the small picture there is and the beginning
    of its own data are held to the others'; only those that have either in common are read whole. It goes on for so long at the
    most: true when nothing is left."""
    until = time.monotonic() + long

    def near(todo: tuple[int, str]) -> tuple[int, str, str]:
        pid, path = todo
        try:
            small_ = hashlib.blake2b(at.small_of(pid).read_bytes(), digest_size=16).hexdigest()
        except OSError:
            small_ = f"?{pid}"  # thrown away: it is like no other
        try:
            with place.open_file(path)[0] as f:
                return pid, small_, begins(f)
        except (OSError, ValueError):
            return pid, small_, ""

    def whole_(todo: tuple[int, str, int, float]) -> tuple[int, int, float, str]:
        pid, path, size, mtime = todo
        try:
            f, now = place.open_file(path)
            with f:
                return pid, size, mtime, pictured(f, path.rpartition("/")[2]) if now == size else "?"
        except Exception:  # noqa: BLE001 — whatever a file is, the next is read
            return pid, size, mtime, "?"
    while some := at.unfaced(2 * BATCH):
        at.faced(list(pool.map(near, some)))
        if ended.is_set() or time.monotonic() > until:
            return False
    found = False
    while todo := at.unpictured(BATCH):
        at.pictured(list(pool.map(whole_, todo)))
        found = True
        if ended.is_set() or time.monotonic() > until:
            break
    if found:
        at.changed()
    return not todo


# ── those that were put away, held to the policy ──────────────────────────


def shelved(at: Index, d: dict[str, Any], had: photorules.Shelf | None = None) -> tuple[photorules.Shelf, photorules.Shelf]:
    """The photos as columns: as their files are (`had`: how that was before), and with those the person decided on where they go."""
    files = at.shelf(d["top"], d.get("inbox"), d.get("leave"), d.get("used"), books=d.get("books"), right=d.get("right") or (), had=had)
    shelf = files
    if put := d.get("put"):
        ids = at.ids(list(put))
        shelf = files.placed({i: label(put[p], d["top"]) for p, i in ids.items()})
    shelf.eye = photoeye.kept(at.folder)
    return files, shelf


def between(at: Index, d: dict[str, Any], n: dict[str, int], ended: threading.Event) -> Callable[[], None]:
    """What is called before the photos are read, and again and again between them: those that wait are held to the policy meanwhile, for
    the reading of a large library takes days, and what a person sees to first would be behind all of it. At once those the policy, as it is
    now, was never asked of; and all of them once more, for what was read and looked at since speaks for them, when MEANWHILE times as long
    has gone by as that took."""
    files: photorules.Shelf | None = None
    due, moved = 0.0, -1

    def go() -> None:
        nonlocal files, due, moved
        begun = time.monotonic()
        if begun < due or ended.is_set():
            return
        if at.many_wait(d["top"], d.get("inbox") or [], photorules.DIRECT):
            marks = sum(new for _, new in at.stirred().values())
            files, shelf = shelved(at, d, files)
            waiting(at, shelf, d, n, ended, int(moved >= 0 and marks != moved))
            moved = marks
        due = time.monotonic() + max(SOONEST, MEANWHILE * (time.monotonic() - begun))
    return go


def waiting(at: Index, shelf: photorules.Shelf, d: dict[str, Any], n: dict[str, int], ended: threading.Event, stirred: int) -> None:
    """Asks of every photo that waits, and was read, where the policy would have it, and which of them belong together where it has no folder
    (photorules.guess, kin), when more wait than the service asks about as a page opens (photorules.DIRECT). Once a photo was put somewhere all of
    them are asked again, for it speaks for the folder it is in now: first those that were never asked, then those the policy was least sure of."""
    if int(shelf.waiting.sum()) <= photorules.DIRECT:
        return
    rows = np.flatnonzero(shelf.waiting & ~np.isin(shelf.ids, at.unread_ids()))
    if not len(rows):
        return
    key = photorules.told(d["policy"], d.get("leave"), d.get("inbox"))
    was, had = at.asking(key), at.guesses(key)
    ids = shelf.ids[rows]
    old = np.array([had[i][2] if i in had else 0 for i in ids.tolist()], np.int64)
    if stirred or was.get("open") or not was["round"]:
        was |= {"round": was["round"] + (not was.get("open")), "open": True}
    elif (old > 0).all():
        return
    first = np.array([(had[i][0]["to"] or [{"score": 0}])[0]["score"] if i in had else -1.0 for i in ids.tolist()])
    todo = np.flatnonzero(old < was["round"] if was.get("open") else old == 0)
    todo = todo[np.lexsort((-np.nan_to_num(shelf.taken[rows[todo]]), first[todo]))]
    if not at.asked(was | {"open": True}):
        return
    threads = max(1, int(d.get("threads") or 1))
    with ThreadPoolExecutor(threads) as pool:
        for k in range(0, len(todo), ASKED * threads):
            if ended.is_set():
                return
            parts = [rows[todo[i:i + ASKED]] for i in range(k, min(k + ASKED * threads, len(todo)), ASKED)]
            one = lambda part: photorules.guess(d["policy"], shelf, part)  # noqa: E731
            got = [one(parts[0]), *pool.map(one, parts[1:])] if not k else list(pool.map(one, parts))
            if not at.guess([(int(shelf.ids[r]), x) for part, xs in zip(parts, got) for r, x in zip(part, xs)], was["round"], key):
                return  # the policy is another by now: whoever changed it has asked for another run
            at.changed()
    said = at.guesses(key)
    alone = np.array([r for r, i in zip(rows, ids.tolist()) if i in said and photorules.unsure(said[i][0])], np.int64)
    lead = photorules.kin(shelf, alone)
    at.leads({int(shelf.ids[r]): int(k) for r, k in zip(alone, lead)})
    at.asked(was | {"open": False})
    at.changed()


def judge(at: Index, d: dict[str, Any], n: dict[str, int], ended: threading.Event) -> None:
    """Asks of every photo that was put away where the policy would have it now, were it not there yet (photorules.judged): what
    says another folder is shown to the person among what does not fit. A folder is what is in it, so what was said of a photo
    holds while the folders stay as they are. They are asked in **rounds**:

    - once photos came into a folder or went out of it, those it concerns first: the ones that moved, those in such a folder or
      sent to one, and all that are shown as out of place;
    - and all of them, with an eye taught anew, when the policy or what the folders are for is another, when many moved, when the
      person asks for it, and else when AGAIN_AFTER times as long has gone by as that takes: a small library is asked whole
      each time, a large one is behind by minutes. `n["due"]`: in how many seconds that will be.

    What was said before stands until the photo is asked again. A round that was cut short goes on where it was."""
    marks = at.stirred()  # before the rows: what is stirred from here on is for the next round
    _, shelf = shelved(at, d)
    waiting(at, shelf, d, n, ended, sum(new for _, new in marks.values()))
    if ended.is_set():
        return
    rows = np.flatnonzero(shelf.examples & ~shelf.right & ~(shelf.decided if len(shelf.decided) else np.zeros(len(shelf), bool)))
    if not len(rows):
        at.say("judged", "")
        return
    key = hashlib.blake2b(json.dumps([d["policy"], sorted(d.get("leave") or []), sorted(d.get("books") or []), sorted(d.get("inbox") or [])], sort_keys=True).encode(), digest_size=8).hexdigest()
    was = json.loads(at.said("judged") or "{}")
    now, asked_for = time.time(), at.said("judge all") == "1"
    fresh = was.get("key") != key
    if fresh:
        at.unjudge()  # by another policy
        was = {"key": key, "round": was.get("round", 0)}
    old = at.judged()
    paths = [shelf.paths[f] for f in shelf.folder[rows]]
    said = [old.get(int(i), ("\0", "", 0)) for i in shelf.ids[rows]]
    here = np.array([x[0] == p for x, p in zip(said, paths)], bool)  # asked where it is
    other = {p for p, ok in zip(shelf.paths, shelf.target) if not ok}  # what comes into an inbox, or what is left alone, is no example to any
    at.calmed({f: x for f, x in marks.items() if f in other}, True)
    stirred = {f: x for f, x in marks.items() if f not in other}
    moved = sum(k for k, _ in stirred.values())
    if not was.get("open"):
        whole = fresh or asked_for or "whole" not in was or type(was["whole"]) is bool or (moved > 0 and now - was["whole"] >= (AGAIN_SOON if moved > max(AGAIN_FROM, len(rows) // 50) else AGAIN_AFTER) * was.get("took", 0.0))
        among = None if whole else sorted(f for f, (_, new) in stirred.items() if new)
        if not whole and not among and here.all():
            if moved:
                n["due"] = int(was["whole"] + AGAIN_AFTER * was.get("took", 0.0) - now) + 1
            return
        was |= {"round": was.get("round", 0) + 1, "among": among, "open": True, "spent": 0.0}
        if whole:
            eye, taught = photoeye.teach(shelf)
            photoeye.keep(at.folder, eye)
            was |= {"whole": now, "taught": taught, "eye": uuid.uuid4().hex[:8]}
            at.say("judge all", "")
        at.say("judged", json.dumps(was))
        at.calmed(stirred, whole)
        at.changed()
    shelf.eye = photoeye.kept(at.folder)
    shelf.untaught()
    whole, astray = was["among"] is None, at.astray()
    shown = np.array([int(i) in astray for i in shelf.ids[rows]], bool)
    among = set(was["among"] or ())
    ask = ~here | (np.array([x[2] < was["round"] for x in said], bool) & (whole | shown | np.array([x[0] in among or x[1] in among for x in said], bool)))
    todo = np.concatenate([rows[ask & shown], rows[ask & ~shown]])  # what the person sees first
    began = told = time.monotonic()
    spent = was["spent"]

    def so_far(**more: Any) -> None:
        was.update({"spent": round(spent + time.monotonic() - began, 3)} | more)
        at.say("judged", json.dumps(was))
        at.changed()
    threads = max(1, int(d.get("threads") or 1))
    with ThreadPoolExecutor(threads) as pool:
        for k in range(0, len(todo), ASKED * threads):
            if ended.is_set():
                so_far()
                return
            parts = [todo[i:i + ASKED] for i in range(k, min(k + ASKED * threads, len(todo)), ASKED)]
            asked = lambda part: photorules.judged(d["policy"], shelf, part)  # noqa: E731
            got = [asked(parts[0]), *pool.map(asked, parts[1:])] if not k else list(pool.map(asked, parts))  # the first alone: what is worked out once is there for the others
            at.judge([(int(shelf.ids[r]), shelf.paths[shelf.folder[r]], *x) for part, xs in zip(parts, got) for r, x in zip(part, xs)], was["round"])
            n["judged"] += sum(map(len, parts))
            if time.monotonic() - told > 5:
                so_far()
                told = time.monotonic()
    if whole:
        at.unjudge(before=was["round"])  # what is no example any more
    so_far(open=False, at=time.time())
    if whole:
        was["took"] = was["spent"]
        at.say("judged", json.dumps(was))
    if any(f not in other for f in at.stirred()):
        n["due"] = max(1, int(was["whole"] + AGAIN_AFTER * was.get("took", 0.0) - time.time()) + 1)


# ── the process ───────────────────────────────────────────────────────────


def main(argv: list[str]) -> int:
    what, d = argv[0], json.loads(argv[1] if len(argv) > 1 else sys.stdin.read())  # what is said of a library may be longer than a command can be
    try:
        os.nice(19 if what == "index" else 5)
    except OSError:
        pass
    if what == "look":
        sys.stdout.buffer.write(Eye(Path(d["model"]), 1).look(sys.stdin.buffer.read()))
        return 0
    ended = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: ended.set())
    print(json.dumps(index(d, ended)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
