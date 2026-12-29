"""A zip of scans seen as a folder of pages (docs/photos.md §5): what is in it, by the names a person would give, and one page
at a time out of it. It is never unpacked and only ever read.

A zip is known by its name (`.zip`; `.cbz`, the same file by the name comics go by), and a page by its way through it, as if
the zip were a folder: `만화/1권.zip/001.jpg`. So whatever knows a photo by its folder and its name — the index, the
page, where a person is in a book — needs no word for a zip.

A zip comes from anywhere: how many names it holds and how large a page grows are looked at before anything is made of them."""

from __future__ import annotations

import io
import threading
import zipfile
from collections import Counter
from collections.abc import Callable
from typing import IO, Any

ENDS = (".zip", ".cbz")
NAMES = 32 << 20  # bytes of its list of names: some 300,000 of them
PICTURES = 10_000  # in one: more is no book, but a heap of data that happens to be pictures
PAGE = 200 << 20  # bytes of one page, once it is out
TAIL = 65_557  # where a zip says where that list is: its last bytes, with the longest comment there may be

LOCKED, PACKED, BROKEN, LARGE, TORN = "zip-locked", "zip-packed", "zip-broken", "zip-large", "zip-torn"  # why one is not read; the last, of a page (photos.py has the words)
EMPTY, OTHER = "zip-empty", "zip-other"  # one with no picture in it, and what is no zip but packs pictures too
OTHERS = (".rar", ".cbr", ".7z", ".cb7", ".alz", ".egg", ".tar", ".cbt")  # those: not read here, and said so


class Shut(ValueError):
    """A zip, or a page of one, that is not read: one of the words above."""


def is_zip(name: str) -> bool:
    return not name.startswith(".") and name.lower().endswith(ENDS)


def is_other(name: str) -> bool:
    return not name.startswith(".") and name.lower().endswith(OTHERS)


def zipped(path: str) -> bool:
    """Whether this folder, or this photo's, is a zip or in one."""
    return any(x.lower().endswith(ENDS) for x in path.split("/"))


def _told(names: list[bytes]) -> str:
    """The letters names are in that do not say it: all of a zip's in one kind. What a Korean Windows wrote is often sound as
    Japanese too, and the other way round — but then as letters hardly anyone writes: the kind with the fewest of those."""
    for n in names:
        try:
            n.decode("utf-8")
        except UnicodeDecodeError:
            break
    else:
        return "utf-8"
    best, least = "", 2.0
    for letters, common in (("cp949", "euc_kr"), ("cp932", "iso2022_jp")):
        try:
            said = Counter(c for n in names for c in n.decode(letters) if c > "\x7f")
        except UnicodeDecodeError:
            continue
        rare = sum(k for c, k in said.items() if not c.encode(common, "ignore").decode(common)) / said.total()
        if rare < least:
            best, least = letters, rare
    return best or "cp437"  # which reads anything


def open_zip(f: IO[bytes]) -> zipfile.ZipFile:
    size = f.seek(0, io.SEEK_END)
    f.seek(max(0, size - TAIL))
    tail = f.read(TAIL)
    end = tail.rfind(b"PK\5\6")
    if end < 0:
        raise Shut(BROKEN)
    more = tail.rfind(b"PK\6\6", 0, end)  # a large one says it here
    listed = int.from_bytes(tail[more + 40:more + 48] if more >= 0 else tail[end + 12:end + 16], "little")
    if listed > NAMES:
        raise Shut(LARGE)
    try:
        return zipfile.ZipFile(f)
    except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError, EOFError) as e:
        raise Shut(BROKEN) from e


def pages(z: zipfile.ZipFile, is_picture: Callable[[str], bool]) -> dict[str, zipfile.ZipInfo]:
    """Its pictures by their way in it. A folder that holds all of them is left out: a zip of `1권/001.jpg` … is that volume."""
    raw: list[tuple[zipfile.ZipInfo, str | bytes]] = []
    for i in z.infolist():
        plain = i.flag_bits & 0x800 or i.filename != i.orig_filename.partition("\0")[0]  # it says what letters its name is in, or says it once more in ones all read
        raw.append((i, i.filename if plain else i.filename.encode("cp437")))  # else the bytes as they stand
    told = _told([n for _, n in raw if isinstance(n, bytes)])
    found: list[tuple[list[str], zipfile.ZipInfo]] = []
    for i, n in raw:
        way = [x.strip() for x in (n if isinstance(n, str) else n.decode(told)).replace("\\", "/").split("/")]
        way = [x for x in way if x and x != "."]
        if i.is_dir() or not way or not is_picture(way[-1]) or any(x.startswith(".") or x == "__MACOSX" or "\0" in x for x in way):
            continue
        found.append((way, i))
    open_ = [(way, i) for way, i in found if not i.flag_bits & 1 and i.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)]
    if found and not open_:
        raise Shut(LOCKED if found[0][1].flag_bits & 1 else PACKED)
    if len(open_) > PICTURES:
        raise Shut(LARGE)
    first = open_[0][0][:-1] if open_ else []
    for way, _ in open_:
        while first != way[:len(first)] or len(first) >= len(way):
            first = first[:-1]
    return {"/".join(way[len(first):]): i for way, i in open_}


def out(z: zipfile.ZipFile, i: zipfile.ZipInfo) -> bytes:
    if i.file_size > PAGE:
        raise Shut(LARGE)
    try:
        with z.open(i) as f:
            data = f.read(i.file_size)  # asked for by its size, no more than that is ever unpacked
    except Exception as e:  # each thing that can be wrong with one has an error of its own
        raise Shut(TORN) from e
    if len(data) != i.file_size:
        raise Shut(TORN)
    return data


def split(place: Any, path: str) -> tuple[str, str]:
    """A page's zip ('': it is in none), and its way in it. A folder may be named like a zip: it is passed by."""
    parts = path.split("/")
    for k, x in enumerate(parts[:-1], 1):
        if x.lower().endswith(ENDS) and place.kind("/".join(parts[:k])) == "file":
            return "/".join(parts[:k]), "/".join(parts[k:])
    return "", path


class Zips:
    """The zips a few pages are read out of, each opened once. For several threads; `close` when none of them reads."""

    def __init__(self, place: Any, is_picture: Callable[[str], bool]):
        self.place, self.is_picture = place, is_picture
        self.lock = threading.Lock()
        self.had: dict[str, tuple[IO[bytes], zipfile.ZipFile, dict[str, zipfile.ZipInfo]]] = {}

    def _of(self, path: str) -> tuple[IO[bytes], zipfile.ZipFile, dict[str, zipfile.ZipInfo]]:
        with self.lock:
            if path not in self.had:
                f, _ = self.place.open_file(path)
                try:
                    z = open_zip(f)
                    self.had[path] = f, z, pages(z, self.is_picture)
                except BaseException:
                    f.close()
                    raise
            return self.had[path]

    def pages(self, path: str) -> dict[str, zipfile.ZipInfo]:
        return self._of(path)[2]

    def page(self, path: str) -> bytes | None:
        """A photo's bytes, when it is in a zip; None: it is a file like any other."""
        zip_, name = split(self.place, path)
        if not zip_:
            return None
        _, z, held = self._of(zip_)
        if name not in held:
            raise Shut(TORN)
        return out(z, held[name])

    def close(self) -> None:
        with self.lock:
            for f, z, _ in self.had.values():
                z.close()
                f.close()
            self.had.clear()

    def __enter__(self) -> Zips:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
