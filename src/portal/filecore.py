"""One file core for every place the site reaches files through a service: the agents' workspace (/work) and a
person's or a project's storage root (the explorer, portal/vault.py). A place is one directory; what a person does
in it — list, read, make a folder, rename or move, delete, download a file or a folder as a zip, put an uploaded
file in — is this class's, so a place never lacks what another has (docs/files.md).

What is under a place can be written by others meanwhile (a running job in /work, a member over SMB in a project's
storage), so the service never follows a name in it: every path is walked one component at a time on directory
descriptors, with no symlink followed (O_NOFOLLOW), and only regular files are opened (O_NONBLOCK, then fstat), so a
symlink swapped in, or a FIFO, cannot steer or stall a call.

A place says what it is called in its messages (`WHAT`), the prefix it is known by (`ALIAS`, '/work'), and how a
refusal is raised (`_fail`: the workspace raises its own error, the storage the vault service's, with a status).

`Files` is the core; `Storage` is a directory of a person's own (or a project's) storage — a storage root of the files
app, a folder mounted in the sandbox: it may be read-only, what the web makes in a project's is the group's, and
what is deleted goes to its .trash first.
"""

from __future__ import annotations

import logging
import mimetypes
import os
import re
import shutil
import stat
import threading
import time
import zipfile
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import IO, Any
from urllib.parse import quote

import anyio

from .uploads import free, move_across

# what a refusal is, for a place that answers with a status: 400 bad, 404 missing, 409 exists
BAD, MISSING, EXISTS = "bad", "missing", "exists"
STREAM = 1 << 16  # bytes read at a time for a download
TRASH = ".trash"  # where a storage keeps what was deleted, at its top (as Obsidian's own)
SHARED_DIR, SHARED_FILE = 0o2770, 0o660  # what the web makes in a project's storage (SMB's masks there)
COUNTED = 400  # folders of one listing whose entries are counted (each is opened for it)
WALKED = 50_000  # entries a folder's total is taken over at most: past it the total is said to be at least that
RUNS_AS_PAGE = ("image/svg+xml", "text/html", "application/xhtml+xml", "text/xml", "application/xml")  # only downloaded
RANGE = re.compile(r"bytes=(\d{0,18})-(\d{0,18})")  # one range of bytes
log = logging.getLogger("portal.filecore")


def rename_noreplace(src: str, dst: str, src_fd: int, dst_fd: int) -> None:
    """Atomically rename between directory descriptors, refusing an existing destination (the sandbox's)."""
    from refhandbook.agents.sandbox import rename_noreplace as rename

    rename(src, dst, src_fd, dst_fd)


NEAR = 0.8  # of its limit: from here on a place is said to be nearly full, to the person and to the model


def fullness(used: int | None, limit: float | None) -> str:
    """How a place stands to its limit: '' (well inside, or not known), near, over."""
    return "" if used is None or not limit or used < NEAR * limit else "near" if used <= limit else "over"


class Files:
    """The file operations on one directory, `top`. A subclass gives `top`, `WHAT`, `ALIAS`, `Error` and `_fail`."""

    WHAT = "the place"
    ALIAS = ""
    Error: type[Exception] = ValueError  # what every refusal of the place is (its `_fail` makes one)

    @property
    def top(self) -> Path:
        raise NotImplementedError

    def _fail(self, kind: str, message: str, path: str = "") -> Exception:
        """The error a refusal raises, an `Error`: `kind` is BAD, MISSING or EXISTS; `path` is the one it is about."""
        return self.Error(message)

    def _parts(self, rel: str) -> list[str]:
        rel = (rel or ".").strip()
        if self.ALIAS:
            rel = rel[len(self.ALIAS):] if rel == self.ALIAS or rel.startswith(self.ALIAS + "/") else rel
        parts = [p for p in rel.split("/") if p not in ("", ".")]
        if "\x00" in rel:
            raise self._fail(BAD, f"a path in {self.WHAT} cannot contain NUL", rel)
        if any(p == ".." for p in parts):
            raise self._fail(BAD, f"{rel!r} is outside {self.WHAT} (no '..')", rel)
        return parts

    def _dir_fd(self, parts: list[str], create: bool = False) -> int:
        """A descriptor of the directory parts[...] beneath the place, symlinks refused."""
        fd = os.open(self.top, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            for name in parts:
                if create:
                    try:
                        os.mkdir(name, 0o755, dir_fd=fd)
                    except FileExistsError:
                        pass
                try:
                    nxt = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
                except (NotADirectoryError, OSError) as e:
                    raise self._fail(MISSING if isinstance(e, FileNotFoundError) else BAD,
                                     f"{'/'.join(parts)!r}: {name!r} is not a directory of {self.WHAT} "
                                     f"(or is a symlink)", "/".join(parts)) from e
                os.close(fd)
                fd = nxt
            return fd
        except BaseException:
            os.close(fd)
            raise

    def _open_file(self, rel: str, flags: int, mode: int = 0o644) -> int:
        parts = self._parts(rel)
        if not parts:
            raise self._fail(BAD, "name a file", rel)
        d = self._dir_fd(parts[:-1], create=bool(flags & os.O_CREAT))
        try:
            fd = os.open(parts[-1], flags | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, mode, dir_fd=d)
        except OSError as e:
            raise self._fail(MISSING if isinstance(e, FileNotFoundError) else BAD,
                             f"{rel!r}: {e.strerror} (a symlink, a special file, or missing)", rel) from e
        finally:
            os.close(d)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise self._fail(BAD, f"{rel!r} is not a regular file", rel)
        os.set_blocking(fd, True)
        return fd

    def ls(self, rel: str = ".") -> list[tuple[str, str, int]]:
        return [(n, k, s) for n, k, s, _ in self.entries(rel)]

    def entries(self, rel: str = ".") -> list[tuple[str, str, int, float]]:
        """A folder's entries, by name: (name, kind, size of a file, mtime), nothing followed."""
        d = self._dir_fd(self._parts(rel))
        try:
            out = []
            with os.scandir(d) as it:
                for e in sorted(it, key=lambda e: e.name):
                    st = e.stat(follow_symlinks=False)
                    kind = _kind(st.st_mode)
                    out.append((e.name, kind, st.st_size if kind == "file" else 0, st.st_mtime))
            return out
        finally:
            os.close(d)

    def names(self, rel: str = ".") -> list[str]:
        """What stands in a folder, by its names alone; nothing where there is no such folder."""
        try:
            d = self._dir_fd(self._parts(rel))
        except self.Error:
            return []
        try:
            return os.listdir(d)
        finally:
            os.close(d)

    def listing(self, rel: str = ".") -> list[dict[str, Any]]:
        """A folder's entries as a page lists them: name, kind, size of a file, mtime, mode (rwx bits), the number of a
        folder's entries (`items`, for the first COUNTED folders) and where a link points (`target`: said, not followed)."""
        d = self._dir_fd(self._parts(rel))
        try:
            out, counted = [], 0
            with os.scandir(d) as it:
                rows = sorted(((e.name, e.stat(follow_symlinks=False)) for e in it), key=lambda x: x[0])
            for name, st in rows:
                kind = _kind(st.st_mode)
                row: dict[str, Any] = {"name": name, "kind": kind, "size": st.st_size if kind == "file" else 0,
                                       "mtime": st.st_mtime, "mode": stat.S_IMODE(st.st_mode)}
                if kind == "dir" and counted < COUNTED:
                    counted += 1
                    row["items"] = _count(d, name)
                elif kind == "link":
                    row["target"] = _target(d, name)
                out.append(row)
            return out
        finally:
            os.close(d)

    def room(self) -> dict[str, Any]:
        """How near the place is to where it holds no more: {size, limit, full}, of the filesystem it is on (a dataset of its
        own has its quota for the whole). What is held to another limit says so in its own `room`."""
        v = os.statvfs(self.top)
        size, limit = (v.f_blocks - v.f_bfree) * v.f_frsize, (v.f_blocks - v.f_bfree + v.f_bavail) * v.f_frsize
        return {"size": size, "limit": limit, "full": fullness(size, limit)}

    def info(self, rel: str) -> dict[str, Any]:
        """One entry in full: what the listing says of it, and for a folder what is in it all the way down — files,
        folders, bytes; `more` when it holds more than WALKED entries and the walk stopped there."""
        parts = self._parts(rel)
        d = self._dir_fd(parts[:-1])
        try:
            name = parts[-1] if parts else "."
            try:
                st = os.stat(name, dir_fd=d, follow_symlinks=False)
            except FileNotFoundError as e:
                raise self._fail(MISSING, f"no {rel!r} in {self.WHAT}", rel) from e
            kind = _kind(st.st_mode)
            out: dict[str, Any] = {"path": "/".join(parts), "name": parts[-1] if parts else "", "kind": kind,
                                   "size": st.st_size if kind == "file" else 0, "mtime": st.st_mtime,
                                   "mode": stat.S_IMODE(st.st_mode)}
            if kind == "link":
                out["target"] = _target(d, name)
        finally:
            os.close(d)
        if kind == "dir":
            top = self._dir_fd(parts)
            try:
                out["items"] = _count(top, ".")
                out["total"] = _total(top)
            finally:
                os.close(top)
        return out

    def read(self, rel: str, limit: int = 200_000) -> str:
        fd = self._open_file(rel, os.O_RDONLY)
        with os.fdopen(fd, "rb") as f:
            size = os.fstat(f.fileno()).st_size
            data = f.read(limit + 1)
        text = data[:limit].decode(errors="replace")
        return text + (f"\n… (cut at {limit} bytes of {size})" if len(data) > limit else "")

    def write(self, rel: str, text: str) -> int:
        fd = self._open_file(rel, os.O_WRONLY | os.O_CREAT)
        with os.fdopen(fd, "w") as f:
            f.truncate(0)
            return f.write(text)

    def remove(self, rel: str) -> None:
        """Removes the name itself: a symlink is unlinked, never followed; a directory is removed with
        its contents (shutil.rmtree on descriptors, which follows no symlink)."""
        parts = self._parts(rel)
        if not parts:
            raise self._fail(BAD, f"{self.WHAT} itself cannot be removed", rel)
        d = self._dir_fd(parts[:-1])
        try:
            st = os.stat(parts[-1], dir_fd=d, follow_symlinks=False)
            if stat.S_ISDIR(st.st_mode):
                shutil.rmtree(parts[-1], dir_fd=d)
            else:
                os.unlink(parts[-1], dir_fd=d)
        except FileNotFoundError as e:
            raise self._fail(MISSING, f"no {rel!r} in {self.WHAT}", rel) from e
        finally:
            os.close(d)

    def kind(self, rel: str) -> str:
        """What the name is, not following it: 'dir', 'file', 'link' or 'special' (the place itself is a dir)."""
        parts = self._parts(rel)
        if not parts:
            return "dir"
        d = self._dir_fd(parts[:-1])
        try:
            st = os.stat(parts[-1], dir_fd=d, follow_symlinks=False)
        except FileNotFoundError as e:
            raise self._fail(MISSING, f"no {rel!r} in {self.WHAT}", rel) from e
        finally:
            os.close(d)
        return _kind(st.st_mode)

    def mkdir(self, rel: str) -> str:
        """A new folder (with the folders above it that are missing); an existing name is refused."""
        parts = self._parts(rel)
        if not parts:
            raise self._fail(BAD, "name a folder", rel)
        d = self._dir_fd(parts[:-1], create=True)
        try:
            os.mkdir(parts[-1], 0o755, dir_fd=d)
        except FileExistsError as e:
            raise self._fail(EXISTS, f"{rel!r} already exists", rel) from e
        finally:
            os.close(d)
        return "/".join(parts)

    def move(self, src: str, dst: str) -> str:
        """Renames `src` to `dst`, both inside the place: a file, or a folder with what it holds; a
        symlink moves as itself, never followed. `dst` is the new path (folder/name), its missing folders
        made; a name already there is refused atomically,
        and so is a folder moved into itself. The new path is returned."""
        a, b = self._parts(src), self._parts(dst)
        if not a:
            raise self._fail(BAD, f"{self.WHAT} itself cannot be moved", src)
        if not b:
            raise self._fail(BAD, "name the new path", dst)
        if b[:len(a)] == a:
            raise self._fail(BAD, f"{dst!r} is {src!r} itself or inside it", dst)
        sd = self._dir_fd(a[:-1])
        try:
            try:
                os.stat(a[-1], dir_fd=sd, follow_symlinks=False)
            except FileNotFoundError as e:
                raise self._fail(MISSING, f"no {src!r} in {self.WHAT}", src) from e
            dd = self._dir_fd(b[:-1], create=True)
            try:
                try:
                    rename_noreplace(a[-1], b[-1], sd, dd)
                except FileExistsError as e:
                    raise self._fail(EXISTS, f"{dst!r} already exists", dst) from e
                except OSError as e:
                    raise self._fail(BAD, f"cannot move {src!r} to {dst!r}: {e.strerror}", src) from e
            finally:
                os.close(dd)
        finally:
            os.close(sd)
        return "/".join(b)

    def taken(self, rel: str) -> bool:
        """Whether something stands at `rel`; a path that leaves the place is refused, never 'free'."""
        parts = self._parts(rel)
        if not parts:
            return True
        try:
            self.kind("/".join(parts))
        except self.Error:  # nothing there, or a folder above it that is not one
            return False
        return True

    def place(self, part: Path, rel: str) -> str:
        """Puts an uploaded part at `rel` (its missing folders made), never over a name that is there: the
        new path. What lies under the place is reached by descriptors as everywhere here, no symlink followed."""
        parts = self._parts(rel)
        if not parts:
            raise self._fail(BAD, "name a file", rel)
        d = self._dir_fd(parts[:-1], create=True)
        try:
            move_across(part, d, parts[-1], rename_noreplace)
        except FileExistsError as e:
            raise self._fail(EXISTS, f"{rel!r} already exists", rel) from e
        except OSError as e:
            raise self._fail(BAD, f"cannot put the upload at {rel!r}: {e.strerror}", rel) from e
        finally:
            os.close(d)
        return "/".join(parts)

    def open_file(self, rel: str) -> tuple[IO[bytes], int]:
        """A regular file of the place to read as bytes, and its size (a symlink or a special file is refused)."""
        f = os.fdopen(self._open_file(rel, os.O_RDONLY), "rb")
        return f, os.fstat(f.fileno()).st_size

    def stamp(self, rel: str) -> tuple[int, float] | None:
        """How large a regular file is and when it changed, by which it is known again; None: it is no such file."""
        try:
            fd = self._open_file(rel, os.O_RDONLY)
        except (OSError, self.Error):
            return None
        try:
            st = os.fstat(fd)
        finally:
            os.close(fd)
        return st.st_size, st.st_mtime

    def open_put(self, rel: str) -> IO[bytes]:
        """A regular file of the place to read and write as bytes, made (with its missing folders) when there is none."""
        return os.fdopen(self._open_file(rel, os.O_RDWR | os.O_CREAT), "r+b")

    def move_into(self, srcs: list[str], into: str) -> list[str]:
        """Moves each of `srcs` into the folder `into` under its own name (the folder made if missing). Every
        move is checked before any is made — a source missing, a name already there, two sources with one
        name, a folder moved into itself — so a refusal leaves everything where it was. The new paths."""
        dest = self._parts(into)
        sources = [tuple(self._parts(s)) for s in srcs]
        if not sources or any(not p for p in sources):
            raise self._fail(BAD, f"name what to move (not {self.WHAT} itself)", into)
        selected = set(sources)
        if any(p[:i] in selected for p in sources for i in range(1, len(p))):
            raise self._fail(BAD, "select a folder or its contents, not both", into)
        flat = [p[-1] for p in sources]
        if len(set(flat)) != len(flat):
            raise self._fail(BAD, "two of them have one name: move them one at a time", into)
        targets = ["/".join(dest + [n]) for n in flat]
        for s, t in zip(srcs, targets):
            a = self._parts(s)
            if dest[:len(a)] == a:
                raise self._fail(BAD, f"{into!r} is {s!r} itself or inside it", into)
            self.kind(s)  # missing → refused
            if self.taken(t):
                raise self._fail(EXISTS, f"{t!r} already exists", t)
        return [self.move(s, t) for s, t in zip(srcs, targets)]

    def zip_dir(self, rel: str, out: IO[bytes]) -> int:
        """Writes the folder `rel` (the place itself when empty) to `out` as a zip of what it holds, paths
        relative to it. It walks descriptors as the rest of the class does: no symlink is followed, and only
        folders and regular files are packed (a link or a special file is left out). `out` may be a pipe:
        the zip is written as a stream. The number of files packed is returned."""
        top = self._dir_fd(self._parts(rel))
        try:
            with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
                return _zip_walk(z, top, "")
        finally:
            os.close(top)

    def zip_selection(self, rels: list[str]) -> list[list[str]]:
        """Normalize archive paths and reject colliding names before a response starts."""
        parts = [self._parts(r) for r in rels]
        if any(not p for p in parts):
            raise self._fail(BAD, f"name the entries ({self.WHAT} itself is zip_dir)", "")
        if len({p[-1] for p in parts}) != len(parts):
            raise self._fail(BAD, "two of them have one name", "")
        return parts

    def zip_paths(self, rels: list[str], out: IO[bytes], apart: bool = False) -> int:
        """Writes several entries to `out` as one zip, each under its own name: a file as itself, a folder with
        what it holds (a link or a special file is left out, as in zip_dir). Two entries with one name are refused, or
        told `apart` by a number: entries of many folders, where a camera counts from the beginning in each."""
        parts = [p for r in rels if (p := self._parts(r))] if apart else self.zip_selection(rels)
        packed, taken = 0, set()
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for p in parts:
                name = free(p[-1], taken.__contains__)
                taken.add(name)
                d = self._dir_fd(p[:-1])
                try:
                    packed += _zip_entry(z, d, p[-1], "", name)
                finally:
                    os.close(d)
        return packed


class Storage(Files):
    """A directory of a person's own storage, or a project's (`shared`), as a service reaches it: `ro` refuses every
    change (`writable`); what the web makes in a project's is the group's, as SMB makes it there (a folder 2770, a file
    0660 — the service's own umask would leave them its writer's alone); a deletion goes to the top's .trash, and a
    deletion inside the .trash is for good."""

    def __init__(self, root: Path, ro: bool = False, shared: bool = False):
        self.root = Path(root)
        self.ro = ro
        self.shared = shared

    @property
    def top(self) -> Path:
        return self.root

    def writable(self) -> None:
        """Refuses when the place is read-only."""
        if self.ro:
            raise self._fail(BAD, f"{self.WHAT} is read-only")

    def _standing(self, parts: list[str]) -> int:
        """How many leading components of `parts` stand already as folders."""
        for i in range(len(parts)):
            try:
                if self.kind("/".join(parts[:i + 1])) != "dir":
                    return i
            except self.Error:
                return i
        return len(parts)

    def _settle(self, parts: list[str], since: int, file: bool) -> None:
        """The folders made from `since` on (and the file at the end, `file`) take the shared modes."""
        if not self.shared:
            return
        for i in range(since, len(parts) - (1 if file else 0)):
            fd = self._dir_fd(parts[:i + 1])
            try:
                os.fchmod(fd, SHARED_DIR)
            finally:
                os.close(fd)
        if file:
            fd = self._open_file("/".join(parts), os.O_RDONLY)
            try:
                os.fchmod(fd, SHARED_FILE)
            finally:
                os.close(fd)

    def mkdir(self, rel: str) -> str:
        self.writable()
        parts = self._parts(rel)
        since = self._standing(parts)
        made = super().mkdir(rel)
        self._settle(parts, since, False)
        return made

    def move(self, src: str, dst: str) -> str:
        self.writable()
        parts = self._parts(dst)
        since = self._standing(parts[:-1])
        moved = super().move(src, dst)
        self._settle(parts[:-1], since, False)
        return moved

    def place(self, part: Path, rel: str) -> str:
        self.writable()
        parts = self._parts(rel)
        since = self._standing(parts[:-1])
        put = super().place(part, rel)
        self._settle(self._parts(put), since, True)
        return put

    def open_put(self, rel: str) -> IO[bytes]:
        self.writable()
        parts = self._parts(rel)
        since, fresh = self._standing(parts[:-1]), not self.taken(rel)
        f = super().open_put(rel)
        if fresh:
            self._settle(parts, since, True)
        return f

    def discard(self, rel: str) -> str:
        """Deletes the entry: into the top's .trash (a second of its name beside the first), where it now is; from inside
        the .trash, or the .trash itself, for good — ''."""
        self.writable()
        parts = self._parts(rel)
        self.kind(rel)  # missing: refused before anything moves
        if parts and parts[0] == TRASH:
            self.remove(rel)
            return ""
        target = f"{TRASH}/{'/'.join(parts)}"
        if self.taken(target):
            stem, dot, ext = target.rpartition(".") if "." in target.rpartition("/")[2] else (target, "", "")
            target = f"{stem}.{int(time.time())}{dot}{ext}" if dot else f"{target}.{int(time.time())}"
        return self.move(rel, target)


def _count(fd: int, name: str) -> int | None:
    """How many entries the folder `name` of `fd` holds; None when it cannot be read."""
    try:
        sub = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
    except OSError:
        return None
    try:
        with os.scandir(sub) as it:
            return sum(1 for _ in it)
    except OSError:
        return None
    finally:
        os.close(sub)


def _target(fd: int, name: str) -> str:
    try:
        return os.readlink(name, dir_fd=fd)
    except OSError:
        return ""


def _total(fd: int) -> dict[str, Any]:
    """What the folder `fd` holds all the way down, nothing followed, over at most WALKED entries."""
    out = {"files": 0, "folders": 0, "bytes": 0, "more": False}
    seen = 0

    def walk(d: int) -> bool:
        nonlocal seen
        with os.scandir(d) as it:
            for e in it:
                seen += 1
                if seen > WALKED:
                    return False
                st = e.stat(follow_symlinks=False)
                if stat.S_ISDIR(st.st_mode):
                    out["folders"] += 1
                    try:
                        sub = os.open(e.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=d)
                    except OSError:
                        continue  # not readable, or swapped for a link since
                    try:
                        if not walk(sub):
                            return False
                    finally:
                        os.close(sub)
                else:
                    out["files"] += 1
                    out["bytes"] += st.st_size if stat.S_ISREG(st.st_mode) else 0
        return True

    out["more"] = not walk(fd)
    return out


def _zip_entry(z: zipfile.ZipFile, fd: int, name: str, prefix: str, called: str = "") -> int:
    """Packs the entry `name` of the folder `fd` as `prefix + name` (or as `called`): a folder with what it holds, a regular
    file as itself, anything else (a link, a special file, one gone since it was listed) left out. Files packed."""
    try:
        st = os.stat(name, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return 0
    arc = prefix + (called or name)
    if stat.S_ISDIR(st.st_mode):
        try:
            sub = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
        except OSError:
            return 0  # swapped for a link since it was listed
        try:
            z.writestr(_zip_info(arc + "/", st, folder=True), b"")
            return _zip_walk(z, sub, arc + "/")
        finally:
            os.close(sub)
    if not stat.S_ISREG(st.st_mode):
        return 0
    try:
        f = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=fd)
    except OSError:
        return 0
    with os.fdopen(f, "rb") as src:
        fst = os.fstat(src.fileno())
        if not stat.S_ISREG(fst.st_mode):
            return 0
        os.set_blocking(src.fileno(), True)
        info = _zip_info(arc, fst)
        info.file_size = fst.st_size
        with z.open(info, "w", force_zip64=fst.st_size >= zipfile.ZIP64_LIMIT) as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
    return 1


def _zip_walk(z: zipfile.ZipFile, fd: int, prefix: str) -> int:
    """Packs what the folder `fd` holds under `prefix`, in name order. Files packed."""
    with os.scandir(fd) as it:
        names = sorted(e.name for e in it)
    return sum(_zip_entry(z, fd, n, prefix) for n in names)


def _kind(mode: int) -> str:
    return ("link" if stat.S_ISLNK(mode) else "dir" if stat.S_ISDIR(mode) else "file" if stat.S_ISREG(mode)
            else "special")


def _zip_info(name: str, st: os.stat_result, folder: bool = False) -> zipfile.ZipInfo:
    """A zip entry for `name` with the file's time (a zip holds none before 1980) and mode; a folder's is
    stored, with the MS-DOS directory bit as zip readers expect."""
    info = zipfile.ZipInfo(name, time.localtime(max(st.st_mtime, 315532800))[:6])
    info.external_attr = (st.st_mode & 0xFFFF) << 16 | (0x10 if folder else 0)
    info.compress_type = zipfile.ZIP_STORED if folder else zipfile.ZIP_DEFLATED
    return info


# ── downloads: a file's bytes, or a zip as it is packed ─────────────────────


def attachment(name: str) -> str:
    """A Content-Disposition that saves the response as `name` (RFC 6266: an ASCII fallback, and the name itself)."""
    plain = "".join(c if c.isascii() and c.isprintable() and c not in '"\\' else "_" for c in name) or "download"
    return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name, safe='')}"


def shown(name: str) -> dict[str, str]:
    """The headers of a file opened in the browser: its type, and inline — but one that could run as a page of this
    site (an SVG, HTML) is only ever downloaded."""
    kind = mimetypes.guess_type(name)[0] or "application/octet-stream"
    return {"Content-Type": kind, "Content-Disposition": attachment(name) if kind in RUNS_AS_PAGE else "inline",
            "Cache-Control": "private, max-age=60", "X-Content-Type-Options": "nosniff"}


async def file_chunks(f: IO[bytes], length: int | None = None) -> AsyncIterator[bytes]:
    """An open file's bytes from where it stands (`length` of them; None: to its end), read off the event loop."""
    try:
        while (length is None or length > 0) and (chunk := await anyio.to_thread.run_sync(f.read, STREAM if length is None else min(STREAM, length))):
            if length is not None:
                length -= len(chunk)
            yield chunk
    finally:
        f.close()


def part(f: IO[bytes], size: int, asked: str) -> tuple[int, dict[str, str], AsyncIterator[bytes]]:
    """An open file as an answer to a request whose Range header says `asked` (RFC 9110 §14): the status, the headers and
    the bytes. One range is answered with that part — a film is wound in, a document's page read, without the rest of the
    file; no range, several, or one that is not read as bytes: the whole; one past the end: 416."""
    whole = {"Accept-Ranges": "bytes", "Content-Length": str(size)}
    m = RANGE.fullmatch(asked.strip())
    if not m or not (m[1] or m[2]):
        return 200, whole, file_chunks(f)
    start, end = (max(size - int(m[2]), 0), size) if not m[1] else (int(m[1]), min(int(m[2]) + 1, size) if m[2] else size)
    if m[1] and m[2] and int(m[2]) < start:  # not a range: read as if none was asked
        return 200, whole, file_chunks(f)
    if start >= end:
        f.close()
        return 416, {"Accept-Ranges": "bytes", "Content-Range": f"bytes */{size}", "Content-Length": "0"}, _nothing()
    f.seek(start)
    return 206, {"Accept-Ranges": "bytes", "Content-Range": f"bytes {start}-{end - 1}/{size}", "Content-Length": str(end - start)}, file_chunks(f, end - start)


async def _nothing() -> AsyncIterator[bytes]:
    for chunk in ():
        yield chunk


async def piped(write: Callable[[IO[bytes]], Any]) -> AsyncIterator[bytes]:
    """What `write` writes to a stream, as it is written: `write` runs in a thread on a pipe's end and the
    response reads the other. A reader that goes away closes its end, and the writer stops on the broken pipe."""
    r, w = os.pipe()

    def produce() -> None:
        try:
            with os.fdopen(w, "wb") as out:
                write(out)
        except BrokenPipeError:
            pass
        except Exception:  # noqa: BLE001 — the response is under way: cut it short, and say why in the log
            log.exception("writing a download")

    threading.Thread(target=produce, name="download", daemon=True).start()
    try:
        while chunk := await anyio.to_thread.run_sync(os.read, r, STREAM):
            yield chunk
    finally:
        os.close(r)
