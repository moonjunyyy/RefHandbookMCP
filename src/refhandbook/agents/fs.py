"""The files of a container by the paths it sees them at: the one way in and out of them that is not a shell.

    read       a file's text, or what is in a folder
    write      a file from a text
    upload     a file from bytes, in pieces if it is large
    download   a file's bytes, in pieces if it is large

Everything else that is done with files (finding, moving, deleting, unpacking) is a line of the container's
shell. The model's `files` tool (cap_api) is this, so a path means one thing wherever it is written:
/work/notes.md, /Workspace/project/README.md. (A run's agents reach /work alone this way: what they do in the
folders of the user's, on a branch where it is a repository, only their shell shows: agents/branches.py.)

What is fixed and what is not. Fixed: a path reaches the workspace (/work) and what the container mounts, and
nothing else; it is written only where the container may write; no link is followed on the way (portal/filecore);
an upload is put together in order, and is refused when it is not what its checksum says. Free: a path may be
relative (from /work), folders that are missing are made, and a file is replaced by writing it again.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

from portal import filecore

from .. import naming
from .capkinds import mount_resolve, mount_shared
from .places import Mounted
from .workspace import Workspace, WorkspaceError

READ_MAX = 200_000  # bytes of a text one read gives
PIECE_MAX = 600_000  # bytes one download gives
PICTURE_MAX = 3_500_000  # bytes of a picture shown as one (a client takes about 5 MB, in base64)


class Picture(str):
    """What a read of a picture gives: its name, kind and size as text, and the picture itself, which the server sends
    beside the text (server.shown), so that a model sees it. To every other reader it is the text."""

    data: bytes
    mime: str


def picture(name: str, data: bytes, size: int) -> Picture | None:
    """`data` (all of it, or its beginning when it is larger than a picture may be) as a picture, by its first bytes."""
    mime = ("image/png" if data.startswith(b"\x89PNG\r\n\x1a\n") else "image/jpeg" if data.startswith(b"\xff\xd8\xff")
            else "image/gif" if data.startswith((b"GIF87a", b"GIF89a"))
            else "image/webp" if data.startswith(b"RIFF") and data[8:12] == b"WEBP" else "")
    if not mime:
        return None
    if size > PICTURE_MAX:
        raise WorkspaceError(f"{name}: a picture of {size} bytes, over the {PICTURE_MAX} that are shown: make it smaller in "
                             "the shell (magick in.png -resize 1600x out.jpg), then read that")
    p = Picture(f"{name}: {mime}, {size} bytes")
    p.data, p.mime = data, mime
    return p


def shown(name: str, data: bytes) -> str:
    """Bytes held elsewhere than in a file (a stored blob), read as a file is."""
    if p := picture(name, data, len(data)):
        return p
    if b"\0" in data[:READ_MAX]:
        raise WorkspaceError(f"{name}: not a text ({len(data)} bytes): upload it to a path, and look at it in the shell")
    return data[:READ_MAX].decode(errors="replace") + (f"\n… {len(data) - READ_MAX} more bytes" if len(data) > READ_MAX else "")


class FileSystem:
    """The files of one container of a store (`container`: a policy's name; empty: the development one)."""

    def __init__(self, ws: Workspace, container: str = "", asker: str = ""):
        self.ws = ws
        self.container = ws.container(container)
        self.mounts = ws.policy(self.container)["attrs"].get("mounts") or []
        self.asker = asker  # whose fork of /work this sees (agents/forks.py); '' the trunk itself

    def _work(self) -> Any:
        """/work as this caller sees it: its fork, or the trunk."""
        from . import forks

        return self.ws.forks.view(self.asker) if self.asker and forks.ON else self.ws

    def at(self, path: str) -> tuple[filecore.Files, str]:
        """(the place a path is in, the path inside it): a mount hides what is above it, as in the container."""
        p = (path or ".").strip()
        if not p.startswith("/"):
            return self._work(), p
        parts = [x for x in p.split("/") if x not in ("", ".")]
        if ".." in parts:
            raise WorkspaceError(f"{path!r}: write the path without '..'")
        p = "/" + "/".join(parts)
        under = [m for m in self.mounts if p == m["target"] or p.startswith(m["target"].rstrip("/") + "/")]
        if under:
            m = max(under, key=lambda m: len(m["target"]))
            root, ro = mount_resolve(self.ws, m["source"])
            return (Mounted(Path(root), m["target"], ro or not m.get("rw"), mount_shared(self.ws, m["source"])),
                    p[len(m["target"].rstrip("/")):].lstrip("/"))
        if p == self.ws.ALIAS or p.startswith(self.ws.ALIAS + "/"):
            return self._work(), p[len(self.ws.ALIAS):].lstrip("/")
        raise WorkspaceError(f"{path!r} is not among the files of container {self.container!r}: {self.places()}. "
                             "What is in its image or a unit is read in its shell")

    def places(self) -> str:
        """Where its files are, in words: each path, and whether it may be written."""
        return ", ".join([f"{self.ws.ALIAS} (rw)", *(f"{m['target']} ({'rw' if m.get('rw') else 'ro'})" for m in self.mounts)])

    def _found(self, path: str) -> tuple[filecore.Files, str, str]:
        """(the place, the path in it, what is there), or the refusal that says how far the path goes and what is there
        under a name like the one that is not."""
        place, rel = self.at(path)
        try:
            return place, rel, place.kind(rel)
        except WorkspaceError as e:
            parts, had = [p for p in rel.split("/") if p not in ("", ".")], []
            for p in parts:
                try:
                    if place.kind("/".join([*had, p])) != "dir":
                        break
                except WorkspaceError:
                    break
                had.append(p)
            if len(had) == len(parts):
                raise
            names = [n for n, *_ in place.entries("/".join(had) or ".")]
            raise WorkspaceError(f"{e}. {self.name('/'.join([*self._head(path, rel), *had]))} is there, without {parts[len(had)]!r}."
                                 f"{naming.offer(naming.near(parts[len(had)], names))}") from e

    @staticmethod
    def _head(path: str, rel: str) -> list[str]:
        """What stands before the place's own path in the path as it was written: its mount, or /work."""
        return [path[:len(path) - len(rel)].rstrip("/")] if path.startswith("/") and rel and path.endswith(rel) else []

    # ── the four ─────────────────────────────────────────────────────────

    def read(self, path: str, offset: int = 0, limit: int = 0) -> str:
        place, rel, kind = self._found(path)
        if kind == "dir":
            return self._folder(place, rel)
        f, size = place.open_file(rel)
        with f:
            if offset <= 0 and limit <= 0:
                head = f.read(16)
                if picture(path, head, 0) and (p := picture(self.name(path), head + f.read(PICTURE_MAX), size)):
                    return p
            f.seek(max(0, offset))
            data = f.read(min(limit, READ_MAX) if limit > 0 else READ_MAX)
        if b"\0" in data:
            raise WorkspaceError(f"{path}: not a text ({size} bytes): download it, or look at it in the shell")
        end = max(0, offset) + len(data)
        return data.decode(errors="replace") + (f"\n… {size - end} more bytes: offset={end}" if end < size else "")

    @staticmethod
    def _folder(place: filecore.Files, rel: str) -> str:
        rows = place.entries(rel)
        return "\n".join(f"{kind:4} {size if kind == 'file' else '':>12}  {name}{'/' if kind == 'dir' else ''}"
                         for name, kind, size, _ in rows) or "(empty)"

    def write(self, path: str, data: bytes) -> str:
        """The whole file, replaced."""
        self._put(path, data, None)
        return f"wrote {len(data)} bytes to {self.name(path)}"

    def upload(self, path: str, data: bytes, offset: int = 0, sha256: str = "") -> str:
        """A piece at `offset`: 0 begins the file, and each next one begins where the last one ended."""
        size, got = self._put(path, data, offset, sha256)
        return f"{self.name(path)}: {size} bytes, sha256 {got}"

    def download(self, path: str, offset: int = 0, limit: int = 0) -> dict[str, Any]:
        """{data, offset, size, sha256 (of the whole file), next (None at the end)}."""
        place, rel, kind = self._found(path)
        if kind == "dir":
            raise WorkspaceError(f"{path} is a folder: pack it in the shell (tar -czf /work/x.tar.gz …), then download that")
        f, size = place.open_file(rel)
        with f:
            sha = hashlib.file_digest(f, "sha256").hexdigest()
            f.seek(max(0, offset))
            data = f.read(min(limit, PIECE_MAX) if limit > 0 else PIECE_MAX)
        end = max(0, offset) + len(data)
        return {"data": data, "offset": max(0, offset), "size": size, "sha256": sha, "next": end if end < size else None}

    def name(self, path: str) -> str:
        """The absolute path a path means."""
        p = (path or ".").strip()
        return p if p.startswith("/") else os.path.normpath(f"{self.ws.ALIAS}/{p}")

    def _put(self, path: str, data: bytes, offset: int | None, sha256: str = "") -> tuple[int, str]:
        """(size, sha256) of the file once `data` is in it: at `offset`, which is where it ends now, or as the whole."""
        place, rel = self.at(path)
        fresh = not place.taken(rel)
        if not fresh and place.kind(rel) == "dir":
            raise WorkspaceError(f"{path} is a folder: name a file in it")
        if offset and fresh:
            raise WorkspaceError(f"{path}: an upload begins at offset 0")
        with place.open_put(rel) as f:
            size = os.fstat(f.fileno()).st_size
            if offset and offset != size:
                raise WorkspaceError(f"{path}: the next piece begins at offset {size}, not {offset}")
            if not offset:
                f.truncate(0)
            f.seek(offset or 0)
            f.write(data)
            f.flush()
            f.seek(0)
            got = hashlib.file_digest(f, "sha256").hexdigest()
            size = os.fstat(f.fileno()).st_size
        if sha256 and sha256.lower() != got:
            raise WorkspaceError(f"{path}: what arrived is not what was sent (sha256 {got}, {size} bytes): send it again "
                                 "from offset 0")
        return size, got
