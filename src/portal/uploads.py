"""Uploads in pieces: one protocol for every place the site keeps files (docs/files.md §2).

A browser sends a file as pieces of at most CHUNK bytes, each request well under the site's own body limit
(client_max_body_size of the site and of the router in front of it), so a file of any size passes, and an
upload cut off goes on from where it stopped:

    POST   <place>/upload              {path, size, rename?}  → 201 {id, path, size, chunk, offset: 0}
    GET    <place>/upload/<id>                                → {id, path, size, offset}: where to go on from
    PUT    <place>/upload/<id>?offset=N   the next piece       → {id, offset} — the last: {path, size, done: true}
    DELETE <place>/upload/<id>                                the pieces so far are thrown away

`begin` refuses a name that is taken (409); with `rename` it takes the first free `name (2).ext`. The bytes
gather in a part file the place chooses (beside where the file will stand, hidden; or a folder of the
service's own on the same filesystem), and only the last piece puts the whole where it was asked for — never
over a name taken in the meantime. A piece at another offset than the part's length is refused (409); the
sender asks where the part stands (GET) and goes on from there. A part left behind is thrown away STALE seconds
after its last piece, at the next upload of the same place.

What is uploaded is a plain file, with no execute bit for anyone, whatever it holds (portal-projects A15): to
"leave out the binaries" would let a script with a #! line through, so none has the bit, and a program
uploaded to run is made runnable in the sandbox by a `chmod +x` said in so many words. A folder made on the
way is an ordinary folder (its search bit is what lets anyone into it).

The places: the agents' workspace (refhandbook/agents/api.py, /work) and a vault (portal/vault.py).
"""

from __future__ import annotations

import errno
import fcntl
import json
import os
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from .i18n import t

CHUNK = 2 << 20  # bytes of one piece: the site's routes for uploads let 4m through (deploy/site.toml), the router too
STALE = 24 * 3600  # seconds after its last piece that a part is thrown away
FILE_MODE = 0o666  # an uploaded file's mode before the umask: read and write, never execute
ID = re.compile(r"^[0-9a-f]{24}$")


class UploadError(Exception):
    """A refusal, with the HTTP status a service answers it with."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


@dataclass
class Upload:
    id: str
    owner: str
    path: str   # where the file is to stand, in the place's own terms
    size: int
    part: str   # the part file's path, where the bytes gather

    def offset(self) -> int:
        try:
            return os.stat(self.part).st_size
        except FileNotFoundError as e:
            raise UploadError(404, t('그 올리기는 이제 없습니다(버려졌거나 끝났습니다). 처음부터 다시 올리세요.')) from e

    def answer(self) -> dict:
        return {"id": self.id, "path": self.path, "size": self.size, "offset": self.offset(), "chunk": CHUNK}


def size_of(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise UploadError(400, t('size 에 파일의 길이(바이트)를 주세요.'))
    return value


def free(path: str, taken: Callable[[str], bool]) -> str:
    """`path` itself when it is free, else the first free 'name (2).ext', 'name (3).ext', …"""
    if not taken(path):
        return path
    head, _, name = path.rpartition("/")
    stem, dot, ext = name.rpartition(".") if "." in name.lstrip(".") else (name, "", "")
    for n in range(2, 10_000):
        cand = f"{stem} ({n}){dot}{ext}"
        cand = f"{head}/{cand}" if head else cand
        if not taken(cand):
            return cand
    raise UploadError(409, t('{path} 옆에 빈 이름이 없습니다.', path=path))


class Uploads:
    """The uploads of one place: what each is (a small JSON file under `state`) and its part file."""

    def __init__(self, state: Path):
        self.state = Path(state)
        self.state.mkdir(mode=0o700, parents=True, exist_ok=True)

    def _meta(self, uid: str) -> Path:
        if not ID.match(uid):
            raise UploadError(404, t('그런 올리기가 없습니다.'))
        return self.state / f"{uid}.json"

    def begin(self, owner: str, path: str, size: int, part_of: Callable[[str], Path]) -> Upload:
        """A new upload of `size` bytes to `path`; its part file (empty) where `part_of(id)` says."""
        size = size_of(size)
        self.sweep()
        uid = secrets.token_hex(12)
        part = Path(part_of(uid))
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, FILE_MODE)
        os.close(fd)
        up = Upload(uid, owner, path, size, str(part))
        tmp = self.state / f".{uid}.json"
        tmp.write_text(json.dumps(asdict(up)))
        os.replace(tmp, self._meta(uid))
        return up

    def get(self, owner: str, uid: str) -> Upload:
        try:
            d = json.loads(self._meta(uid).read_text())
        except (FileNotFoundError, ValueError) as e:
            raise UploadError(404, t('그 올리기는 이제 없습니다(버려졌거나 끝났습니다). 처음부터 다시 올리세요.')) from e
        up = Upload(**d)
        if up.owner != owner:
            raise UploadError(404, t('그런 올리기가 없습니다.'))
        return up

    def append(self, owner: str, uid: str, offset: int, data: bytes) -> tuple[Upload, int]:
        """Writes `data` at the end of the part, which must be `offset` long; the part's new length."""
        up = self.get(owner, uid)
        try:
            fd = os.open(up.part, os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW | os.O_CLOEXEC)
        except FileNotFoundError as e:
            raise UploadError(404, t('그 올리기는 이제 없습니다(버려졌거나 끝났습니다). 처음부터 다시 올리세요.')) from e
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as e:
                raise UploadError(409, t('이 올리기의 다른 조각을 쓰고 있습니다.')) from e
            at = os.fstat(fd).st_size
            if offset != at:
                raise UploadError(409, t('올리기는 {offset} 이 아니라 {at} 바이트에 있습니다. {at} 부터 이어 보내세요.', at=at, offset=offset))
            if at + len(data) > up.size:
                raise UploadError(400, t('처음에 말한 {size} 바이트보다 많습니다.', size=up.size))
            view = memoryview(data)
            while view:
                view = view[os.write(fd, view):]
            os.utime(self._meta(uid))  # the part is alive: the sweep counts from its last piece
            return up, at + len(data)
        finally:
            os.close(fd)

    def done(self, up: Upload) -> None:
        """The file is in place: what kept the upload goes."""
        self._meta(up.id).unlink(missing_ok=True)

    def cancel(self, owner: str, uid: str) -> None:
        up = self.get(owner, uid)
        Path(up.part).unlink(missing_ok=True)
        self.done(up)

    def sweep(self, now: float | None = None) -> int:
        """Throws away the uploads whose last piece is older than STALE; how many."""
        now = time.time() if now is None else now
        n = 0
        for meta in self.state.glob("*.json"):
            try:
                if now - meta.stat().st_mtime < STALE:
                    continue
                d = json.loads(meta.read_text())
                Path(d["part"]).unlink(missing_ok=True)
            except (OSError, ValueError, KeyError):
                pass
            meta.unlink(missing_ok=True)
            n += 1
        return n


def move_across(src: Path, dst_dir_fd: int, name: str, rename: Callable[[str, str, int, int], None]) -> None:
    """Puts the file `src` at `name` in the folder `dst_dir_fd` with `rename` (no replace); when the two are on
    different filesystems, the bytes are copied to a hidden file beside the target first, which is then renamed."""
    sfd = os.open(src.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        try:
            rename(src.name, name, sfd, dst_dir_fd)
            return
        except OSError as e:
            if e.errno != errno.EXDEV:
                raise
        tmp = f".{name}.{secrets.token_hex(4)}.part"
        out = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, FILE_MODE, dir_fd=dst_dir_fd)
        try:
            with open(src, "rb") as f, os.fdopen(out, "wb", closefd=False) as w:
                while chunk := f.read(1 << 20):
                    w.write(chunk)
        finally:
            os.close(out)
        try:
            rename(tmp, name, dst_dir_fd, dst_dir_fd)
        except OSError:
            os.unlink(tmp, dir_fd=dst_dir_fd)
            raise
        src.unlink(missing_ok=True)
    finally:
        os.close(sfd)


async def piece(request) -> bytes:  # noqa: ANN001 — a starlette (or FastAPI) Request
    """One piece's bytes, refused past CHUNK before they are all read."""
    n = request.headers.get("content-length")
    if n is not None and (not n.isdigit() or int(n) > CHUNK):
        raise UploadError(413, t('한 조각은 {n} 바이트까지입니다.', n=CHUNK))
    out = bytearray()
    async for chunk in request.stream():
        out += chunk
        if len(out) > CHUNK:
            raise UploadError(413, t('한 조각은 {n} 바이트까지입니다.', n=CHUNK))
    return bytes(out)
