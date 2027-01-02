"""Vaults: a person's markdown directories — the ones Obsidian opens — read and written in the browser,
behind the site sign-in (docs/vault.md).

    GET    /vault/api/v1/vaults                         {vaults: [...], roots: [...], places: [{path, group, ready, why}]} — theirs, and where they may add one (whose each place is; every project of theirs, with why when a vault cannot be put there yet)
    POST   /vault/api/v1/vaults   {path, name}          register a directory of their storage
    PATCH  /vault/api/v1/vaults/<id>  {name}             call it something else
    POST   /vault/api/v1/vaults/<id>/retry              ask root to stage it again now (after fixing the folder)
    DELETE /vault/api/v1/vaults/<id>                    forget it (the files stay)
    GET    /vault/api/v1/vaults/<id>/tree               folders (an empty one too) and notes (dotted folders hidden)
    GET    /vault/api/v1/vaults/<id>/file?path=         {path, text, sha256, mtime, size}
    PUT    /vault/api/v1/vaults/<id>/file?path=         {text}, If-Match: <sha256> (412 on a change meanwhile)
    GET    /vault/api/v1/vaults/<id>/raw?path=          an attachment (an image a note shows)
    POST   /vault/api/v1/vaults/<id>/move {from, to}             a note or a folder (with what it holds), never onto a name taken
    POST   /vault/api/v1/vaults/<id>/mkdir {path}                a new folder (201; 409 when the name is taken)
    POST   /vault/api/v1/vaults/<id>/upload {path, size, rename?} a file of any kind, sent in pieces (portal/uploads.py):
    GET · PUT · DELETE /vault/api/v1/vaults/<id>/upload/<up>      where it stands · the next piece at ?offset= · throw it away
    DELETE /vault/api/v1/vaults/<id>/file?path=         to .trash/
    GET    /vault/api/v1/vaults/<id>/search?q=          full text (FTS5), with snippets
    GET    /vault/api/v1/vaults/<id>/links?path=        {links, backlinks}
    GET    /vault/api/v1/vaults/<id>/recent?n=          the notes last changed
    GET    /vault/api/v1/day?at=&vault=                 the note of a day, where Obsidian's daily notes keep it (portal/daily.py)
    …      /vault/api/v1/notes[/<vault>/<path>]         the notes of all of them, one address a note: within a model's reach (portal/things.py)
    POST   /vault/api/v1/vaults/<id>/create             make the vault's missing folder (it stood in error: 'does not exist')

The explorer (docs/files.md §3): a person's storage and their projects' as places, like SMB's list of shares —
    GET    /vault/api/v1/storage                        {places: [{id, path, group, ready, why, status, reason, ro}]}
    GET    /vault/api/v1/storage/<place>/files?path=    a folder's entries, or a file's text (null when not text)
    GET    …/files/download?path=[&path=…]               a file as it is; a folder, or several entries, as one zip
    POST   …/files/pack {paths}                          more entries than an address holds, or two of one name: {pack}, for …/files/download?pack=
    GET    …/files/raw?path=                             a file to open in the browser (an image, a PDF, a text)
    POST   …/files/mkdir {path} · …/files/move {from, to} | {from: [...], into}
    DELETE …/files?path=[&path=…]                        to the root's .trash/
    POST   …/files/upload {path, size, rename?}, GET · PUT · DELETE …/files/upload/<up>   in pieces (portal/uploads.py)

The service runs as its own user and cannot see a person's files: root stages each registered
directory, idmapped, under PORTAL_VAULT_STAGE (<name>-vault-mounts, the same reconciler as the
handbook's sandbox mounts: refhandbook/agents/mounts.py with --picks vault). Without a stage (a
local run, the tests) the real path is used. A registered path must lie under an offered root
(PORTAL_VAULT_ROOTS, the syntax of RHB_SANDBOX_MOUNTS). The index (search, links) is the service's
own SQLite per vault, refreshed from the files' mtimes when asked.
A vault is its owner's, and an owner is a group (docs/projects.md): a person's own vault is kept
under their name; a directory under a group's root (an offer with {group}: a project's storage) is
kept under @<group> and is every member's — any of them registers it once, and each sees, opens,
renames and forgets it (`group` in its JSON names the group). Membership is what NSS says now.
A vault's `status` is ok, pending (root has not staged it yet) or error, and `reason` says why in the
person's words, with what to do (docs/apps-vault-calendar.md §7.5, R11); a refused registration says
where a vault may be (400).
The storage root of each place a person has is staged for them by the same reconciler once they open the files page
or the notes (they are recorded in `storage`; mounts.py ROOTS), so the explorer and a vault's 'create it?' write
into it as the person, with the project's gid under a project's root. Its file operations are the site's one file
core (portal/filecore.py), the agents' /work's too.
"""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import sqlite3
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import anyio
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from refhandbook.agents import mounts, sandbox

from . import budget, daily, filecore, membership, photos, stores, things, tokens, uploads
from .config import Settings
from .i18n import current, t
from .security import SecurityHeadersMiddleware

AUDIENCE = "vault"
PREFIX = "/vault/api/v1"
TEXT = {".md", ".txt", ".json", ".canvas", ".csv"}
NOTE = ".md"
HIDDEN = (".obsidian", ".git", ".trash")
TRASH = filecore.TRASH
MAX_TEXT = 4 << 20  # bytes of one note
MAX_RAW = 64 << 20
MAX_ENTRIES = 20000  # of one tree
LISTED = 20  # notes of a list that does not say how many, and at most
LISTED_MAX = 100
MAX_VIEW = 500_000  # bytes of a file's text the files page shows
REFRESH_EVERY = 2.0  # seconds between two walks of the same vault
MOST_PACKED = 5000  # entries downloaded together
PACKS = 200  # such picks kept at once: the oldest goes
GROUPS_EVERY = 30.0  # seconds a person's groups are kept before NSS is asked again
WIKILINK = re.compile(r"\[\[([^\[\]|#]+)(?:#[^\[\]|]*)?(?:\|[^\[\]]*)?\]\]")
TAG = re.compile(r"(?<![\w/])#([\w][\w/-]*)")
SEGMENT = re.compile(r"^[^/\0]{1,255}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS vaults (
    id      TEXT PRIMARY KEY,
    uid     TEXT NOT NULL,
    name    TEXT NOT NULL,
    path    TEXT NOT NULL,
    created REAL NOT NULL,
    UNIQUE (uid, path)
);
CREATE TABLE IF NOT EXISTS storage (
    uid     TEXT PRIMARY KEY,
    since   REAL NOT NULL
);
"""
FORM = stores.Form("vault", (stores.Step("0.11.0", "the folders registered, whose storage is known", (stores.Objects(SCHEMA),)),
                             stores.Step("0.22.0", "the photo folders, what was moved from their pages", (stores.Objects(photos.SCHEMA),)),
                             stores.Step("0.24.0", "which folders of a photo folder hold books, where a person is in them", (stores.Columns("libraries", photos.BOOKS), stores.Objects(photos.READING))),
                             stores.Step("0.25.0", "a photo folder's policy as a flow, where it was a list of rules", (stores.Rows(photos.flowed, due=photos.to_flow, back=photos.ruled, part=photos.unsaid),)),
                             stores.Step("0.30.0", "in a photo folder's policy, braces that are letters set apart from those that hold a variable", (stores.Rows(photos.spelled, due=photos.to_flow, back=photos.unspelled, part=photos.unspoken),)),
                             stores.Step("0.33.0", "photos said to be where they belong; a block of a photo folder's policy that weighs may be told among which folders, and lead on",
                                         (stores.Objects(photos.RIGHT), stores.Rows(photos.led, due=photos.to_lead, back=photos.unled, part=photos.unmet))),
                             stores.Step("0.39.0", "where the blocks of a photo folder's policy stand, once somebody moved one", (stores.Rows(photos.standing, due=photos.to_lead, back=photos.unlaid, part=photos.laid),)),
                             stores.Step("0.41.1", "what a photo is called in a folder where its name is taken; a condition of a policy may tell large and small letters apart", (stores.Columns("libraries", photos.TAKEN), stores.Rows(photos.alike, due=photos.to_lead, back=photos.unapart, part=photos.apart))),
                             stores.Step("0.42.0", "where the person decided that photos go, before their files do", (stores.Objects(photos.PUT),))))
# made again from the notes whenever it is not there: no form, no copy
INDEX = """
CREATE TABLE IF NOT EXISTS notes (path TEXT PRIMARY KEY, title TEXT NOT NULL, mtime REAL NOT NULL, size INTEGER NOT NULL);
CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(path UNINDEXED, title, body, tokenize = 'unicode61');
CREATE TABLE IF NOT EXISTS links (src TEXT NOT NULL, dst TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS links_dst ON links(dst);
CREATE INDEX IF NOT EXISTS links_src ON links(src);
CREATE TABLE IF NOT EXISTS tags (path TEXT NOT NULL, tag TEXT NOT NULL);
"""


class VaultError(ValueError):
    def __init__(self, status: int, message: str, code: str = ""):
        super().__init__(message)
        self.status = status
        self.code = code  # what the page acts on ('missing': a folder to make), beside the message it shows


@dataclass(frozen=True)
class VaultRecord:
    id: str
    uid: str
    name: str
    path: str
    created: float


class Registry:
    """Who registered which directory as a vault (PORTAL_VAULT_DB)."""

    def __init__(self, path: str):
        self._lock = threading.Lock()
        self.db = stores.connect(path, FORM, isolation_level=None)

    def _rec(self, row: tuple) -> VaultRecord:
        return VaultRecord(*row)

    def of(self, uid: str) -> list[VaultRecord]:
        with self._lock:
            rows = self.db.execute("SELECT * FROM vaults WHERE uid=? ORDER BY created", (uid,)).fetchall()
        return [self._rec(r) for r in rows]

    def get(self, uid: str, vid: str) -> VaultRecord | None:
        with self._lock:
            row = self.db.execute("SELECT * FROM vaults WHERE uid=? AND id=?", (uid, vid)).fetchone()
        return self._rec(row) if row else None

    def among(self, owners: list[str]) -> list[VaultRecord]:
        """The vaults of these owners (a person, and @<group> for each group of theirs), the person's first."""
        return [r for o in owners for r in self.of(o)]

    def find(self, owners: list[str], vid: str) -> VaultRecord | None:
        return next((r for o in owners if (r := self.get(o, vid)) is not None), None)

    def add(self, uid: str, name: str, path: str) -> VaultRecord:
        vid = uuid.uuid4().hex[:10]
        with self._lock:
            try:
                self.db.execute("INSERT INTO vaults VALUES (?,?,?,?,?)", (vid, uid, name, path, time.time()))
            except sqlite3.IntegrityError as e:
                raise VaultError(409, t("이미 등록한 경로입니다.")) from e
            return self._rec(self.db.execute("SELECT * FROM vaults WHERE id=?", (vid,)).fetchone())

    def remove(self, uid: str, vid: str) -> bool:
        with self._lock:
            return self.db.execute("DELETE FROM vaults WHERE uid=? AND id=?", (uid, vid)).rowcount > 0

    def visit(self, uid: str) -> bool:
        """Records that the person uses the web's way into their storage (the files page, the notes): root stages
        their whole storage from then on (mounts.py ROOTS). True the first time."""
        with self._lock:
            return self.db.execute("INSERT OR IGNORE INTO storage VALUES (?,?)", (uid, time.time())).rowcount > 0

    def rename(self, uid: str, vid: str, name: str) -> VaultRecord | None:
        with self._lock:
            self.db.execute("UPDATE vaults SET name=? WHERE uid=? AND id=?", (name, uid, vid))
            row = self.db.execute("SELECT * FROM vaults WHERE uid=? AND id=?", (uid, vid)).fetchone()
        return self._rec(row) if row else None


# ── paths ─────────────────────────────────────────────────────────────────


def clean(rel: str) -> str:
    """A path inside a vault, as kept: forward slashes, no empty or dot segments, nothing hidden."""
    rel = (rel or "").replace("\\", "/").strip().strip("/")
    if not rel:
        raise VaultError(400, t("경로를 주세요."))
    parts = [x for x in rel.split("/") if x]  # a doubled slash is nothing
    for p in parts:
        if p.startswith("."):  # . and .. included: nothing hidden, nothing above
            raise VaultError(400, t("점으로 시작하는 이름은 쓰지 않습니다: {name}", name=p))
        if not SEGMENT.match(p):
            raise VaultError(400, t("경로를 읽을 수 없습니다: {path}", path=rel))
    return "/".join(parts)


def is_text(rel: str) -> bool:
    return Path(rel).suffix.lower() in TEXT


def is_note(rel: str) -> bool:
    return rel.lower().endswith(NOTE)


def note_name(rel: str) -> str:
    return rel[:-len(NOTE)] if is_note(rel) else rel


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def edited(text: str, edits: object) -> str:
    """A text with some of its lines changed: each edit {old, new}, the old words standing there once. The text's own line ends
    are kept: who writes the edit sees none."""
    if not isinstance(edits, list) or not edits or not all(isinstance(e, dict) and set(e) == {"old", "new"} and isinstance(e["old"], str) and e["old"] and isinstance(e["new"], str) for e in edits):
        raise VaultError(400, t("edits 는 old 와 new 를 가진 것의 목록입니다."))
    ends = (lambda s: s.replace("\r\n", "\n").replace("\n", "\r\n")) if "\r\n" in text else (lambda s: s)
    for i, e in enumerate(edits, 1):
        old = ends(e["old"])
        if (n := text.count(old)) != 1:
            raise VaultError(400, t("{i}번째 고침의 old 가 노트에 {n}번 있습니다. 한 번만 있는 만큼 앞뒤를 더 적으세요: {old}", i=i, n=n, old=e["old"][:80]))
        text = text.replace(old, ends(e["new"]))
    return text


# ── a place of the explorer: a storage root ───────────────────────────────


class Place(filecore.Storage):
    """A person's storage root, or a project's, as the service reaches it (staged by root, or the real path without a
    stage): the site's one file core (portal/filecore.py), its refusals in the person's words with a status. A name
    with a dot first is listed and reached like any other — the page leaves it out until the person asks to see it."""

    WHAT = "the storage"
    Error = VaultError
    STATUS = {filecore.BAD: 400, filecore.MISSING: 404, filecore.EXISTS: 409}

    def part_of(self, rel: str, up: str) -> Path:
        """Where an upload to `rel` gathers: beside it, hidden, so the last piece is a rename on one filesystem.
        The folders above are made now; a path that leads outside the root is refused."""
        parts = self._parts(rel)
        since = self._standing(parts[:-1])
        os.close(self._dir_fd(parts[:-1], create=True))
        self._settle(parts[:-1], since, False)
        p = self.root.joinpath(*parts[:-1]) / f".{parts[-1]}.{up}.part"
        if not mounts._under(os.path.realpath(p.parent), os.path.realpath(self.root)):
            raise VaultError(400, t("저장소 밖으로 나가는 경로입니다: {path}", path=rel))
        return p

    def _fail(self, kind: str, message: str, path: str = "") -> Exception:
        said = (t("그런 파일이나 폴더가 없습니다: {path}", path=path) if kind == filecore.MISSING
                else t("이미 있는 이름입니다: {path}", path=path) if kind == filecore.EXISTS
                else t("폴더를 제 안으로 옮길 수 없습니다: {path}", path=path) if "itself or inside it" in message
                else t("할 수 없습니다: {why}", why=message))
        return VaultError(self.STATUS.get(kind, 400), said)

    def rel(self, rel: str, top: bool = False) -> str:
        """A path in the place as kept, nothing that leaves it; '' is the root itself, taken only when `top`."""
        parts = self._parts(rel)
        if not parts and not top:
            raise VaultError(400, t("경로를 주세요."))
        return "/".join(parts)

    def writable(self) -> None:
        if self.ro:
            raise VaultError(403, t("읽기 전용으로 열린 저장소입니다."))


# ── one vault's files and index ───────────────────────────────────────────


class Vault:
    def __init__(self, root: Path, index_path: str):
        self.root = root
        self.index = sqlite3.connect(index_path, check_same_thread=False, isolation_level=None)
        self.index.executescript(INDEX)
        if index_path != ":memory:":
            os.chmod(index_path, 0o600)
        self._lock = threading.Lock()
        self._refreshed = 0.0

    # files
    def resolve(self, rel: str) -> Path:
        """The file for a cleaned path, refused when it leads outside the vault (a symlink out)."""
        p = self.root / rel
        root = os.path.realpath(self.root)
        if not mounts._under(os.path.realpath(p), root):
            raise VaultError(400, t("볼트 밖으로 나가는 경로입니다: {path}", path=rel))
        return p

    def walk(self) -> Iterator[tuple[str, os.DirEntry[str]]]:
        """(path in the vault, entry) of every folder and file, a folder before what it holds and its files before its
        folders, by name; the dotted ones and the links left out; at most MAX_ENTRIES of each. Read once from the directories:
        the tree and the index are asked for with every note, and a vault holds thousands."""
        n, todo = [0, 0], [("", str(self.root))]  # files, folders
        while todo:
            up, folder = todo.pop()
            try:
                with os.scandir(folder) as found:
                    held = sorted((e for e in found if not e.name.startswith(".") and not e.is_symlink()), key=lambda e: e.name)
            except OSError:
                continue
            folders = [(f"{up}{e.name}", e) for e in held if e.is_dir()]
            for rel, e in [*((f"{up}{e.name}", e) for e in held if not e.is_dir()), *folders]:
                n[e.is_dir()] += 1
                if max(n) > MAX_ENTRIES:
                    return
                yield rel, e
            todo += [(f"{rel}/", e.path) for rel, e in reversed(folders)]

    def tree(self) -> dict:
        top: dict = {"name": "", "path": "", "type": "dir", "children": []}
        nodes: dict[str, dict] = {"": top}
        for rel, e in self.walk():
            if e.is_dir():
                node = nodes[rel] = {"name": e.name, "path": rel, "type": "dir", "children": []}
            else:
                try:
                    st = e.stat()
                except OSError:
                    continue
                node = {"name": e.name, "path": rel, "type": "note" if is_note(rel) else "text" if is_text(rel) else "file",
                        "mtime": st.st_mtime, "size": st.st_size}
            nodes[rel.rpartition("/")[0]]["children"].append(node)
        return top

    def read(self, rel: str) -> dict:
        p = self.resolve(rel)
        if not is_text(rel):
            raise VaultError(415, t("글 파일이 아닙니다: {path}", path=rel))
        try:
            data = p.read_bytes()
        except FileNotFoundError as e:
            raise VaultError(404, t("그런 노트가 없습니다: {path}", path=rel)) from e
        except IsADirectoryError as e:
            raise VaultError(404, t("그런 노트가 없습니다: {path}", path=rel)) from e
        if len(data) > MAX_TEXT:
            raise VaultError(413, t("너무 큰 파일입니다: {path}", path=rel))
        st = p.stat()
        return {"path": rel, "text": data.decode("utf-8", "replace"), "sha256": sha(data), "mtime": st.st_mtime, "size": st.st_size}

    def fits(self, rel: str, text: str) -> bytes:
        """What a note of this name and text is on the disk, or why there can be none."""
        if not is_text(rel):
            raise VaultError(415, t("글 파일이 아닙니다: {path}", path=rel))
        data = text.encode()
        if len(data) > MAX_TEXT:
            raise VaultError(413, t("너무 큰 파일입니다: {path}", path=rel))
        return data

    def write(self, rel: str, text: str, if_match: str | None) -> dict:
        p, data = self.resolve(rel), self.fits(rel, text)
        with self._lock:
            exists = p.exists()
            if exists:
                if p.is_dir():
                    raise VaultError(409, t("폴더입니다: {path}", path=rel))
                current = sha(p.read_bytes())
                if if_match is None:
                    raise VaultError(409, t("이미 있는 노트입니다. 지금 내용을 읽은 뒤 고치세요."))
                if if_match != current:
                    raise VaultError(412, t("그 사이 다른 데서 고쳐졌습니다. 다시 읽은 뒤 고치세요."))
            elif if_match:
                raise VaultError(412, t("그 노트는 이제 없습니다."))
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(f".{p.name}.{uuid.uuid4().hex[:6]}.tmp")
            tmp.write_bytes(data)
            os.replace(tmp, p)
            st = p.stat()
        self._refreshed = 0
        return {"path": rel, "sha256": sha(data), "mtime": st.st_mtime, "size": st.st_size}

    def raw(self, rel: str) -> tuple[bytes, str]:
        p = self.resolve(rel)
        try:
            if p.stat().st_size > MAX_RAW:
                raise VaultError(413, t("너무 큰 파일입니다: {path}", path=rel))
            data = p.read_bytes()
        except (FileNotFoundError, IsADirectoryError) as e:
            raise VaultError(404, t("그런 파일이 없습니다: {path}", path=rel)) from e
        return data, mimetypes.guess_type(rel)[0] or "application/octet-stream"

    def move(self, src: str, dst: str) -> None:
        a, b = self.resolve(src), self.resolve(dst)
        with self._lock:
            if not a.exists():
                raise VaultError(404, t("그런 노트가 없습니다: {path}", path=src))
            if b.exists():
                raise VaultError(409, t("이미 있는 이름입니다: {path}", path=dst))
            if a.is_dir() and (dst == src or dst.startswith(src + "/")):
                raise VaultError(400, t("폴더를 제 안으로 옮길 수 없습니다: {path}", path=dst))
            b.parent.mkdir(parents=True, exist_ok=True)
            os.replace(a, b)
        self._refreshed = 0

    def mkdir(self, rel: str) -> str:
        """A new folder (its parents with it); a name that is taken, by a folder or a note, is refused."""
        p = self.resolve(rel)
        with self._lock:
            if p.exists() or p.is_symlink():
                raise VaultError(409, t("이미 있는 이름입니다: {path}", path=rel))
            try:
                p.mkdir(parents=True)
            except (FileExistsError, NotADirectoryError) as e:  # a note stands where a parent folder would
                raise VaultError(409, t("이미 있는 이름입니다: {path}", path=rel)) from e
        return rel

    def taken(self, rel: str) -> bool:
        p = self.resolve(rel)
        return p.exists() or p.is_symlink()

    def part_of(self, rel: str, up: str) -> Path:
        """Where an upload to `rel` gathers: beside it, hidden (a dotted name: the tree and the index leave it out),
        so the last piece is a rename on one filesystem. The folders above are made now."""
        p = self.resolve(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p.parent / f".{p.name}.{up}.part"

    def place(self, part: Path, rel: str) -> str:
        """Puts an uploaded part at `rel` — at the first free name beside it when `rel` was taken meanwhile —
        never over anything: the path it has."""
        with self._lock:
            rel = uploads.free(rel, self.taken)
            p = self.resolve(rel)
            d = os.open(p.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
            try:
                uploads.move_across(part, d, p.name, sandbox.rename_noreplace)
            finally:
                os.close(d)
        self._refreshed = 0
        return rel

    def trash(self, rel: str) -> str:
        p = self.resolve(rel)
        with self._lock:
            if not p.exists():
                raise VaultError(404, t("그런 노트가 없습니다: {path}", path=rel))
            target = self.root / TRASH / rel
            if target.exists():
                target = target.with_name(f"{target.stem}.{int(time.time())}{target.suffix}")
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(p, target)
        self._refreshed = 0
        return target.relative_to(self.root).as_posix()

    # index
    def refresh(self, force: bool = False) -> None:
        """Read the notes whose mtime changed since the index saw them; forget the ones gone. The whole pass is one
        transaction: the connection commits each statement by itself otherwise, and a first index of a few thousand
        notes is then written to the disk statement by statement (minutes)."""
        if not force and time.monotonic() - self._refreshed < REFRESH_EVERY:
            return
        with self._lock:
            if not force and time.monotonic() - self._refreshed < REFRESH_EVERY:
                return  # another request refreshed it while this one waited for the lock
            self.index.execute("BEGIN")
            try:
                known = {r[0]: r[1] for r in self.index.execute("SELECT path, mtime FROM notes")}
                seen = set()
                for rel, e in self.walk():
                    if not is_note(rel) or e.is_dir():
                        continue
                    seen.add(rel)
                    try:
                        st = e.stat()
                    except OSError:
                        continue
                    if known.get(rel) == st.st_mtime:
                        continue
                    try:
                        text = Path(e.path).read_bytes()[:MAX_TEXT].decode("utf-8", "replace")
                    except OSError:
                        continue
                    title = note_name(rel).rpartition("/")[2]
                    self.index.execute("DELETE FROM fts WHERE path=?", (rel,))
                    self.index.execute("DELETE FROM links WHERE src=?", (rel,))
                    self.index.execute("DELETE FROM tags WHERE path=?", (rel,))
                    self.index.execute("INSERT OR REPLACE INTO notes VALUES (?,?,?,?)", (rel, title, st.st_mtime, st.st_size))
                    self.index.execute("INSERT INTO fts VALUES (?,?,?)", (rel, title, text))
                    for m in WIKILINK.finditer(text):
                        self.index.execute("INSERT INTO links VALUES (?,?)", (rel, m.group(1).strip()))
                    for m in TAG.finditer(text):
                        self.index.execute("INSERT INTO tags VALUES (?,?)", (rel, m.group(1)))
                for rel in set(known) - seen:
                    self.index.execute("DELETE FROM notes WHERE path=?", (rel,))
                    self.index.execute("DELETE FROM fts WHERE path=?", (rel,))
                    self.index.execute("DELETE FROM links WHERE src=?", (rel,))
                    self.index.execute("DELETE FROM tags WHERE path=?", (rel,))
            except BaseException:
                self.index.execute("ROLLBACK")
                raise
            self.index.execute("COMMIT")
            self._refreshed = time.monotonic()

    def daily(self) -> daily.Daily:
        """Where this vault keeps the note of a day."""
        def read(rel: str) -> str | None:
            try:
                return self.resolve(rel).read_bytes()[:MAX_TEXT].decode("utf-8", "replace")
            except (OSError, VaultError):
                return None
        return daily.Daily(read)

    def day(self, at: datetime, lang: str) -> dict:
        """The note of a day: where it is, or would be, what is in it, and what a new one begins with."""
        kept = self.daily()
        places = [clean(p) for p in kept.places(at, lang)]
        rel = next((p for p in places if self.resolve(p).is_file()), "")
        if rel:
            return {**self.read(rel), "there": True}
        return {"path": places[0], "there": False, "text": kept.start(at, note_name(places[0]).rpartition("/")[2], lang)}

    @staticmethod
    def _of(folder: str, tag: str) -> tuple[str, list[object]]:
        """The notes of a folder, with a tag: what a query says of their path."""
        sql, args = "", []
        if folder:
            sql, args = sql + " AND substr(path, 1, ?) = ?", [*args, len(folder) + 1, folder + "/"]
        if tag:
            sql, args = sql + " AND path IN (SELECT path FROM tags WHERE tag = ?)", [*args, tag.lstrip("#")]
        return sql, args

    def search(self, q: str, limit: int = 50, folder: str = "", tag: str = "") -> list[dict]:
        self.refresh()
        terms = [x for x in re.split(r"\s+", q.strip()) if x]
        if not terms:
            return []
        match = " ".join('"' + x.replace('"', '""') + '"*' for x in terms)
        only, args = self._of(folder, tag)
        with self._lock:
            rows = self.index.execute(
                f"SELECT path, title, snippet(fts, 2, '[', ']', '…', 12) FROM fts WHERE fts MATCH ?{only} ORDER BY bm25(fts) LIMIT ?",
                (match, *args, limit)).fetchall()
        return [{"path": r[0], "title": r[1], "snippet": r[2]} for r in rows]

    @staticmethod
    def names(paths: set[str]) -> dict[str, str]:
        """Each note's file name (lower case) → the first path, in order, that has it: what a bare [[name]] means.
        Made once for a pass over many links, so that a link is looked up and not searched for among every note."""
        out: dict[str, str] = {}
        for p in sorted(paths):
            out.setdefault(p.rpartition("/")[2].lower(), p)
        return out

    def resolve_link(self, target: str, paths: set[str], names: dict[str, str] | None = None) -> str | None:
        """Where a [[wikilink]] points: the note of that path, else the one note with that name."""
        name = target.strip().strip("/")
        if not name:
            return None
        for cand in (name, name + NOTE):
            if cand in paths:
                return cand
        tail = name.rpartition("/")[2].lower() + NOTE
        if names is not None:
            return names.get(tail)
        hits = sorted(p for p in paths if p.rpartition("/")[2].lower() == tail)
        return hits[0] if hits else None

    def links(self, rel: str) -> dict:
        self.refresh()
        with self._lock:
            paths = {r[0] for r in self.index.execute("SELECT path FROM notes")}
            out = [r[0] for r in self.index.execute("SELECT dst FROM links WHERE src=? ORDER BY rowid", (rel,))]
            rows = self.index.execute("SELECT src, dst FROM links").fetchall()
        names = self.names(paths)  # every link of the vault is resolved below: by a look-up each, not a search each
        links, seen = [], set()
        for dst in out:
            to = self.resolve_link(dst, paths, names)
            if (to or dst) in seen:
                continue
            seen.add(to or dst)
            links.append({"path": to, "text": dst})
        backlinks = sorted({src for src, dst in rows if src != rel and self.resolve_link(dst, paths, names) == rel})
        return {"path": rel, "links": links, "backlinks": backlinks}

    def recent(self, n: int = 10, folder: str = "", tag: str = "") -> list[dict]:
        self.refresh()
        only, args = self._of(folder, tag)
        with self._lock:
            rows = self.index.execute(f"SELECT path, title, mtime, size FROM notes WHERE 1{only} ORDER BY mtime DESC LIMIT ?", (*args, n)).fetchall()
        return [{"path": r[0], "title": r[1], "mtime": r[2], "size": r[3]} for r in rows]

    def tags(self) -> list[dict]:
        self.refresh()
        with self._lock:
            rows = self.index.execute("SELECT tag, count(*) FROM tags GROUP BY tag ORDER BY count(*) DESC, tag").fetchall()
        return [{"tag": r[0], "notes": r[1]} for r in rows]


# ── the service ───────────────────────────────────────────────────────────


def create_app(settings: Settings | None = None, registry: Registry | None = None, public_key=None,  # noqa: ANN001
               roots: str | None = None, stage: str | None = None, data_dir: str | None = None,
               groups_of: Callable[[str], list[str]] | None = None,
               projects_of: Callable[[str], set[str]] | None = None,
               photo_work: Callable[[dict], None] | None = None) -> FastAPI:
    """`groups_of`: the names of the groups a person is in; `projects_of`: those of them that are projects
    (NSS unless given — the tests give them); `photo_work`: what reads new photos (a process of its own unless given)."""
    s = settings or Settings()
    projects_of = projects_of or (lambda uid: membership.project_groups_of(uid, s.project_gid_min, s.project_gid_max))
    public_key = public_key or tokens.load_public_key(s.sso_public_key_file)
    registry = registry or Registry(s.vault_db)
    offered = mounts.parse(roots if roots is not None else s.vault_roots)
    stage_root = Path(stage) if stage else (Path(s.vault_stage) if s.vault_stage else None)
    data = Path(data_dir or s.vault_data)
    vaults: dict[str, Vault] = {}
    open_lock = threading.Lock()
    seen: dict[str, tuple[float, list[str]]] = {}  # a person's groups, asked of NSS at most every GROUPS_EVERY

    def groups(uid: str) -> list[str]:
        """The groups whose vaults are this person's too; none is asked for where no root is a group's."""
        if groups_of is not None:
            return groups_of(uid)
        at, names = seen.get(uid, (0.0, []))
        if time.monotonic() - at > GROUPS_EVERY or uid not in seen:
            names = mounts.group_names(uid, offered)
            seen[uid] = (time.monotonic(), names)
        return names

    def owners(uid: str) -> list[str]:
        return [uid] + [f"@{g}" for g in groups(uid)]

    def number(uid: str) -> int:
        try:
            import pwd

            return pwd.getpwnam(uid).pw_uid
        except KeyError:
            return 0

    def places(uid: str) -> list[dict]:
        """Where this person may register a vault, and whose each place is: their own roots (`group` None), the
        root of each group of theirs that is there (`group` names it: a project's storage) — and every other
        project of theirs with `ready` false and `why` a vault cannot be put there: "no-storage" (its storage
        root is not there yet), "not-member" (it is there, and the system does not list the person in the
        group yet), "not-offered" (the site offers no project storage for notes)."""
        n, gs = number(uid), groups(uid)
        out: list[dict] = []
        for o in offered:
            if not mounts.is_group(o):
                out.append({"path": mounts.expand(o.template, uid, n), "group": None, "ready": True, "why": "", "ro": o.ro})
                continue
            for g in gs:
                root = mounts.expand(o.template, uid, n, g)
                if os.path.isdir(root):
                    out.append({"path": root, "group": g, "ready": True, "why": "", "ro": o.ro})
        shared = [o for o in offered if mounts.is_group(o)]
        for g in sorted(set(projects_of(uid)) - {p["group"] for p in out}):
            root = mounts.expand(shared[0].template, uid, n, g) if shared else ""
            why = "not-offered" if not shared else "not-member" if os.path.isdir(root) else "no-storage"
            out.append({"path": root, "group": g, "ready": False, "why": why, "ro": bool(shared and shared[0].ro)})
        return out

    def where(uid: str) -> list[str]:
        return [p["path"] for p in places(uid) if p["ready"]]

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(SecurityHeadersMiddleware)
    from . import i18n

    app.add_middleware(i18n.Language)

    def err(status: int, message: str) -> JSONResponse:
        return JSONResponse({"error": message}, status_code=status)

    @app.exception_handler(VaultError)
    async def vault_error(request: Request, e: VaultError):  # noqa: ANN202
        if e.code:  # what the page acts on, with what it shows: {error: {code, message}} (the frame reads both forms)
            return JSONResponse({"error": {"code": e.code, "message": str(e)}}, status_code=e.status)
        return err(e.status, str(e))

    def gate(request: Request) -> str:
        token = request.headers.get("x-auth-token", "")
        try:
            uid = tokens.verify(public_key, token, s.sso_issuer, AUDIENCE) if token else ""
        except tokens.TokenError:
            uid = ""
        if not uid:
            raise VaultError(401, t("먼저 로그인하세요."))
        return uid

    PENDING = t("준비하는 중입니다 — 1분 안에 붙습니다. 그 뒤에도 그대로면 다시 시도하세요.")

    def reason_of(said: str) -> str:
        """What root said of a path (mounts.py, English with the path in it), as the person reads it."""
        if said.endswith("does not exist"):
            return t("그 폴더가 없습니다. 폴더를 만들거나, 경로를 고쳐 다시 등록하세요.")
        if said.endswith("is not a directory"):
            return t("폴더가 아닙니다. 노트가 든 폴더의 경로를 등록하세요.")
        if "is not yours" in said:
            return t("내 것이 아닌 폴더입니다. 내 저장소 안의 폴더를 등록하세요.")
        if "is not the group" in said:
            return t("프로젝트의 것이 아닌 폴더입니다. 프로젝트 저장소 안에서 만든 폴더를 등록하세요.")
        if "of a group you are in" in said:
            return t("이 프로젝트의 구성원이 아닙니다.")
        if "read-only" in said:
            return t("읽기 전용으로만 붙일 수 있는 폴더입니다.")
        if "leads outside" in said or "may mount from" in said:
            return t("볼트로 등록할 수 있는 곳 밖입니다.")
        return t("경로를 읽을 수 없습니다: {path}", path=said)

    def status(uid: str, rec: VaultRecord) -> tuple[str, str, Path | None]:
        """Whether the vault's files can be reached now: (ok|pending|error, why in the person's words, the
        directory when ok)."""
        if stage_root is None:
            p = Path(rec.path)
            return ("ok", "", p) if p.is_dir() else ("error", t("그 폴더가 없습니다. 폴더를 만들거나, 경로를 고쳐 다시 등록하세요."), None)
        st = mounts.status_of(stage_root, uid).get(rec.path)
        if st == "ok":
            p = mounts.staged_path(stage_root, uid, rec.path)
            return ("ok", "", p) if p.is_dir() else ("pending", PENDING, None)
        if not st:
            return ("pending", PENDING, None)
        return ("error", reason_of(st), None)

    def gone(uid: str, rec: VaultRecord) -> bool:
        """Whether the vault's folder is not there (what the card offers to make)."""
        if stage_root is None:
            return not Path(rec.path).exists()
        return mounts.status_of(stage_root, uid).get(rec.path, "").endswith("does not exist")

    def item(uid: str, rec: VaultRecord) -> dict:
        st, why, _ = status(uid, rec)
        return {"id": rec.id, "name": rec.name, "path": rec.path, "status": st, "reason": why, "created": rec.created,
                "group": rec.uid[1:] if rec.uid.startswith("@") else None, "missing": st == "error" and gone(uid, rec)}

    def opened(uid: str, vid: str) -> Vault:
        rec = registry.find(owners(uid), vid)
        if not rec:
            raise VaultError(404, t("그런 볼트가 없습니다."))
        st, why, root = status(uid, rec)
        if root is None:
            raise VaultError(409 if st == "pending" else 404, why)
        key = f"{uid}/{rec.id}"
        with open_lock:
            v = vaults.get(key)
            if v is None or v.root != root:
                (data / "index").mkdir(parents=True, exist_ok=True)
                v = vaults[key] = Vault(root, str(data / "index" / f"{uid}-{rec.id}.db"))
        return v

    # ── the storage: each place of the person's, staged whole for them (the explorer; a vault's 'create it?')
    def visited(uid: str) -> None:
        """The person uses the web's way into their storage: root stages it from now on — now, the first time."""
        if registry.visit(uid) and stage_root is not None:
            mounts.request(data)

    def root_reason(said: str) -> str:
        """What root said of a storage root, as the person reads it (a vault's folder has reason_of)."""
        if said.endswith("does not exist"):
            return t("이 저장소는 아직 만들어지지 않았습니다 — 만들어지면 여기에 붙습니다.")
        if "is not yours" in said or "is not the group" in said:
            return t("이 저장소의 주인이 맞지 않아 붙이지 않았습니다 — 관리자에게 물으세요.")
        return reason_of(said)

    def reached(uid: str, path: str) -> tuple[str, str, Path | None]:
        """Whether a storage root can be reached now: (ok|pending|error, why in the person's words, the directory)."""
        if stage_root is None:
            p = Path(path)
            return ("ok", "", p) if p.is_dir() else ("error", root_reason(f"{path} does not exist"), None)
        st = mounts.status_of(stage_root, uid).get(path)
        if st == "ok":
            p = mounts.staged_path(stage_root, uid, path)
            return ("ok", "", p) if p.is_dir() else ("pending", PENDING, None)
        return ("pending", PENDING, None) if not st else ("error", root_reason(st), None)

    def storage(uid: str) -> list[dict]:
        """The person's places, like SMB's list of shares: their storage, then each project's — every project of
        theirs, one where nothing can be reached yet with why (the vault's places)."""
        out = []
        for p in places(uid):
            st, why = ("", "")
            if p["ready"]:
                st, why, _ = reached(uid, p["path"])
            out.append({"id": mounts.key(p["path"]) if p["path"] else "", **p, "status": st, "reason": why})
        return out

    def place_of(uid: str, pid: str) -> Place:
        for p in places(uid):
            if p["ready"] and p["path"] and mounts.key(p["path"]) == pid:
                st, why, root = reached(uid, p["path"])
                if root is None:
                    raise VaultError(409 if st == "pending" else 404, why)
                return Place(root, p["ro"], p["group"] is not None)
        raise VaultError(404, t("그런 저장소가 없습니다."))

    def under(uid: str, host: str) -> tuple[Place, str] | None:
        """The place a host path lies in, reached now, and the path inside it; None when its root is not reached yet."""
        for p in places(uid):
            if p["ready"] and p["path"] and mounts._under(host, p["path"]):
                _, _, root = reached(uid, p["path"])
                return (Place(root, p["ro"], p["group"] is not None), host[len(p["path"]):].strip("/")) if root is not None else None
        return None

    def told(uid: str, host: str, moves: list[tuple[str, str]] = [], gone: list[str] = [], came: list[str] = []) -> None:  # noqa: B006
        """What a page did to files under a host path (a place, or a vault in one), for whoever else has the same files: the photo
        folders. Paths are from `host`."""
        for p in places(uid):
            if p["ready"] and p["path"] and mounts._under(host, p["path"]):
                _, _, root = reached(uid, p["path"])
                if root is not None:
                    inner = host[len(p["path"]):].strip("/")
                    at = lambda x: "/".join(y for y in (inner, x) if y)  # noqa: B023, E731
                    app.state.photos.follow(uid, p["path"], Place(root).stamp, [(at(a), at(b)) for a, b in moves], [at(x) for x in gone], [at(x) for x in came])
                return

    def host_of(uid: str, pid: str) -> str:
        return next(p["path"] for p in places(uid) if p["path"] and mounts.key(p["path"]) == pid)

    async def body_of(request: Request) -> dict:
        if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
            raise VaultError(415, "send application/json")
        try:
            body = await request.body()
            if len(body) > MAX_TEXT + 4096:
                raise VaultError(413, t("너무 큰 파일입니다: {path}", path=request.query_params.get("path", "")))
            d = json.loads(body)
        except ValueError as e:
            raise VaultError(400, "the body is not JSON") from e
        if not isinstance(d, dict):
            raise VaultError(400, "the body is not a JSON object")
        return d

    def rel_of(request: Request, name: str = "path") -> str:
        return clean(request.query_params.get(name, ""))

    # ── vaults
    @app.get(f"{PREFIX}/vaults")
    async def list_vaults(request: Request):
        uid = gate(request)
        visited(uid)  # the notes reach the person's storage too (a vault's 'create it?')
        return {"vaults": [item(uid, r) for r in registry.among(owners(uid))], "roots": where(uid), "places": places(uid)}

    @app.post(f"{PREFIX}/vaults")
    async def add_vault(request: Request):
        uid = gate(request)
        d = await body_of(request)
        path = str(d.get("path") or "").strip()
        name = str(d.get("name") or "").strip()[:60]
        if not path:
            raise VaultError(400, t("경로를 주세요."))
        n, gs = number(uid), groups(uid)
        if ".." in path.split("/"):
            raise VaultError(400, t("경로에 '..' 은 쓰지 않습니다."))
        try:
            host, offer = mounts.source_path(path, offered, uid, n, gs)
            _, group = mounts.root_under(host, offer, uid, n, gs)
        except mounts.MountError as e:
            may = ", ".join(where(uid))
            if not may:
                raise VaultError(400, t("이 사이트는 볼트를 둘 곳을 아직 열지 않았습니다. 관리자에게 물으세요.")) from e
            raise VaultError(400, t("{path} 은(는) 볼트로 등록할 수 있는 곳이 아닙니다. 등록할 수 있는 곳: {where} 안의 폴더", path=path, where=may)) from e
        owner = f"@{group}" if group else uid  # under a group's root it is the group's: every member's
        if len(registry.of(owner)) >= 20:
            raise VaultError(409, t("볼트는 20개까지입니다."))
        # a folder that is not there: where its storage root is reached, the page asks first ('missing') and the service
        # makes it when the person says so; where it is not reached yet, root says so later and the card offers it
        at = under(uid, host)
        if at is not None and at[1] and not at[0].taken(at[1]):
            if d.get("create") is not True:
                raise VaultError(404, t("{path} 폴더가 없습니다. 만들까요?", path=host), code="missing")
            at[0].writable()
            at[0].mkdir(at[1])
        rec = registry.add(owner, name or host.rpartition("/")[2] or host, host)
        if stage_root is not None:
            mounts.request(data)  # root stages it now (<name>-vault-mounts.path), else within a minute
        return JSONResponse(item(uid, rec), status_code=201)

    @app.patch(f"{PREFIX}/vaults/{{vid}}")
    async def rename_vault(request: Request, vid: str):
        uid = gate(request)
        d = await body_of(request)
        name = str(d.get("name") or "").strip()[:60]
        if not name:
            raise VaultError(400, t("이름을 적으세요."))
        had = registry.find(owners(uid), vid)
        rec = registry.rename(had.uid, vid, name) if had else None
        if not rec:
            raise VaultError(404, t("그런 볼트가 없습니다."))
        return item(uid, rec)

    @app.post(f"{PREFIX}/vaults/{{vid}}/retry")
    async def retry_vault(request: Request, vid: str):
        """After the person fixed the folder: root looks again now, and the vault says where it stands."""
        uid = gate(request)
        rec = registry.find(owners(uid), vid)
        if not rec:
            raise VaultError(404, t("그런 볼트가 없습니다."))
        vaults.pop(f"{uid}/{vid}", None)
        if stage_root is not None:
            mounts.request(data)
        return item(uid, rec)

    @app.post(f"{PREFIX}/vaults/{{vid}}/create")
    def create_vault_folder(request: Request, vid: str):
        """The vault's folder is not there (it stands in error, 'does not exist'): make it, as the person, in their
        storage root (or the project's), then root looks again; the vault as it stands."""
        uid = gate(request)
        rec = registry.find(owners(uid), vid)
        if not rec:
            raise VaultError(404, t("그런 볼트가 없습니다."))
        at = under(uid, rec.path)
        if at is None:
            raise VaultError(409, PENDING)
        if at[1] and not at[0].taken(at[1]):
            at[0].writable()
            at[0].mkdir(at[1])
        vaults.pop(f"{uid}/{vid}", None)
        if stage_root is not None:
            mounts.request(data)
        return item(uid, rec)

    @app.delete(f"{PREFIX}/vaults/{{vid}}")
    async def remove_vault(request: Request, vid: str):
        uid = gate(request)
        had = registry.find(owners(uid), vid)
        if not had or not registry.remove(had.uid, vid):
            raise VaultError(404, t("그런 볼트가 없습니다."))
        vaults.pop(f"{uid}/{vid}", None)
        if stage_root is not None:
            mounts.request(data)
        return Response(status_code=204)

    # ── files
    # The handlers that only read (and the trash, which awaits no body) are plain functions: the framework runs those
    # off the event loop, so a pass over the index — a first one is long — does not hold back a note's text or the tree.
    @app.get(f"{PREFIX}/vaults/{{vid}}/tree")
    def tree(request: Request, vid: str):
        return opened(gate(request), vid).tree()

    @app.get(f"{PREFIX}/vaults/{{vid}}/file")
    def read(request: Request, vid: str):
        return opened(gate(request), vid).read(rel_of(request))

    @app.put(f"{PREFIX}/vaults/{{vid}}/file")
    async def write(request: Request, vid: str):
        uid = gate(request)
        rel = rel_of(request)
        d = await body_of(request)
        text = d.get("text")
        if not isinstance(text, str):
            raise VaultError(400, t("text 에 글을 주세요."))
        return opened(uid, vid).write(rel, text, request.headers.get("if-match"))

    @app.get(f"{PREFIX}/vaults/{{vid}}/raw")
    def raw(request: Request, vid: str):
        data_, kind = opened(gate(request), vid).raw(rel_of(request))
        # a file that could run as a page (an SVG with a script, an HTML file) is only ever downloaded
        how = "attachment" if kind in ("image/svg+xml", "text/html", "application/xhtml+xml", "text/xml", "application/xml") else "inline"
        return Response(data_, media_type=kind, headers={"Cache-Control": "private, max-age=60", "X-Content-Type-Options": "nosniff",
                                                         "Content-Disposition": how})

    @app.post(f"{PREFIX}/vaults/{{vid}}/move")
    async def move(request: Request, vid: str):
        uid = gate(request)
        d = await body_of(request)
        src, dst = clean(str(d.get("from") or "")), clean(str(d.get("to") or ""))
        opened(uid, vid).move(src, dst)
        await anyio.to_thread.run_sync(lambda: told(uid, registry.find(owners(uid), vid).path, moves=[(src, dst)]))
        return {"path": dst}

    @app.post(f"{PREFIX}/vaults/{{vid}}/mkdir")
    async def mkdir(request: Request, vid: str):
        uid = gate(request)
        d = await body_of(request)
        rel = clean(str(d.get("path") or ""))
        return JSONResponse({"path": opened(uid, vid).mkdir(rel)}, status_code=201)

    # an upload in pieces (portal/uploads.py): the part is the upload's owner's and its vault's
    sent = uploads.Uploads(data / "uploads")

    def refused(e: uploads.UploadError) -> VaultError:
        return VaultError(e.status, e.message)

    def placed(uid: str, vid: str, v: Vault, up: uploads.Upload) -> dict:
        path = v.place(Path(up.part), up.path)
        sent.done(up)
        told(uid, registry.find(owners(uid), vid).path, came=[path])
        return {"path": path, "size": up.size, "done": True}

    @app.post(f"{PREFIX}/vaults/{{vid}}/upload")
    async def upload_begin(request: Request, vid: str):
        uid = gate(request)
        d = await body_of(request)
        rel = clean(str(d.get("path") or ""))
        v = opened(uid, vid)
        try:
            target = uploads.free(rel, v.taken) if d.get("rename") is True else rel
            if target == rel and v.taken(rel):
                raise VaultError(409, t("이미 있는 이름입니다: {path}", path=rel))
            up = sent.begin(f"{uid}/{vid}", target, d.get("size"), lambda i: v.part_of(target, i))
            return JSONResponse(placed(uid, vid, v, up) if up.size == 0 else up.answer(), status_code=201)
        except uploads.UploadError as e:
            raise refused(e) from e

    @app.get(f"{PREFIX}/vaults/{{vid}}/upload/{{up}}")
    def upload_where(request: Request, vid: str, up: str):
        try:
            return sent.get(f"{gate(request)}/{vid}", up).answer()
        except uploads.UploadError as e:
            raise refused(e) from e

    @app.put(f"{PREFIX}/vaults/{{vid}}/upload/{{up}}")
    async def upload_piece(request: Request, vid: str, up: str):
        uid = gate(request)
        at = request.query_params.get("offset", "")
        if not at.isdigit():
            raise VaultError(400, t("offset 에 이 조각의 자리(보낸 바이트 수)를 주세요."))
        v = opened(uid, vid)
        try:
            data_ = await uploads.piece(request)
            got, now = await anyio.to_thread.run_sync(sent.append, f"{uid}/{vid}", up, int(at), data_)
        except uploads.UploadError as e:
            raise refused(e) from e
        if now < got.size:
            return {"id": got.id, "offset": now}
        return await anyio.to_thread.run_sync(placed, uid, vid, v, got)

    @app.delete(f"{PREFIX}/vaults/{{vid}}/upload/{{up}}")
    def upload_cancel(request: Request, vid: str, up: str):
        try:
            sent.cancel(f"{gate(request)}/{vid}", up)
        except uploads.UploadError as e:
            raise refused(e) from e
        return {"cancelled": up}

    @app.delete(f"{PREFIX}/vaults/{{vid}}/file")
    def trash(request: Request, vid: str):
        uid, rel = gate(request), rel_of(request)
        at = opened(uid, vid).trash(rel)
        told(uid, registry.find(owners(uid), vid).path, gone=[rel])
        return {"path": rel, "trash": at}

    # ── index
    @app.get(f"{PREFIX}/vaults/{{vid}}/search")
    def search(request: Request, vid: str):
        q = request.query_params.get("q", "")
        return {"q": q, "hits": opened(gate(request), vid).search(q)}

    @app.get(f"{PREFIX}/vaults/{{vid}}/links")
    def links(request: Request, vid: str):
        return opened(gate(request), vid).links(rel_of(request))

    @app.get(f"{PREFIX}/vaults/{{vid}}/recent")
    def recent(request: Request, vid: str):
        try:
            n = max(1, min(100, int(request.query_params.get("n", "10"))))
        except ValueError:
            n = 10
        return {"notes": opened(gate(request), vid).recent(n)}

    @app.get(f"{PREFIX}/vaults/{{vid}}/tags")
    def tags(request: Request, vid: str):
        return {"tags": opened(gate(request), vid).tags()}

    # ── the notes, whichever vault they are in: one address a note, <vault>/<path>, as a link names it (portal/things.py)
    kept = things.Things(AUDIENCE, public_key, s.sso_issuer, AUDIENCE, VaultError)
    NOTES = f"{PREFIX}/notes"

    def reachable(uid: str) -> dict[str, VaultRecord]:
        return {r.id: r for r in registry.among(owners(uid)) if status(uid, r)[2] is not None}

    def shared(rec: VaultRecord) -> bool:
        return rec.uid.startswith("@")

    def about_notes(uid: str) -> dict:
        """What a note is, to a model."""
        there = reachable(uid)
        names = {r.id: r.name + (f" (project {r.uid[1:]}: its members see it)" if shared(r) else "") for r in there.values()}
        return {"about": "A note: a markdown file of a vault, the folder Obsidian opens. Its id is <vault>/<path>. [[name]] in the text leads to another note. "
                         "One that is removed goes to the vault's .trash. A note keeps its name and place here: moving one is the person's, on the page."
                         + "".join(f" The note of a day in {r.name}: {'/'.join(x for x in (d.folder, d.format) if x)}.md, by Moment's tokens."
                                   for r in there.values() if (d := opened(uid, r.id).daily()).said or (r.id == next(iter(there)) and not shared(r)))
                         + ("" if there else " This person has no vault that can be reached now: they add one on the page of the notes."),
                "list": "notes",
                "asks": {"q": {"about": "words in it, all of them"}, "vault": {"about": "in this vault only", "choices": names}, "folder": {"about": "under this folder, as Ideas/2026"},
                         "tag": {"about": "with this tag"}, "n": {"about": f"how many: {LISTED} when not said, at most {LISTED_MAX}; the last changed first, or with q the nearest"}},
                "fields": {"path": {"about": "where it lies in the vault, as Ideas/Operators.md; .md is put on when it has no ending", "required": True, "once": True},
                           "vault": {"about": "in which; may be left out where there is one only", "choices": names, "once": True},
                           "text": {"about": "the whole of it, markdown", "required": True},
                           "edits": {"about": "some of its lines, in place of the whole: [{old, new}], old standing there once, word for word", "later": True, "into": "text"},
                           "append": {"about": "put at its end, on a line of its own", "later": True, "into": "text"}},
                "shows": {"changed": "when it last was", "snippet": "where the words of q stand", "links": "what it leads to", "backlinks": "the notes that lead to it"},
                "folders": [{"id": r.id, "name": names[r.id], "path": r.path} for r in there.values()]}

    @app.get(f"{PREFIX}/day")
    def note_of_day(request: Request):
        """The person's own first; one whose Obsidian keeps daily notes before one that says nothing of them."""
        uid, q = gate(request), request.query_params
        try:
            at = datetime.fromisoformat(q.get("at", ""))
        except ValueError as e:
            raise VaultError(400, t("at 은 그 사람의 때입니다(2026-11-02T21:30).")) from e
        there = sorted(reachable(uid).values(), key=shared)
        if not there:
            return {"vault": None, "vaults": []}
        rec = next((r for r in there if r.id == q.get("vault")), None) or next((r for r in there if not shared(r) and opened(uid, r.id).daily().said), there[0])
        return {"vault": rec.id, "vaults": [{"id": r.id, "name": named(r)({})["vault"]} for r in there], **opened(uid, rec.id).day(at, current())}

    def named(rec: VaultRecord) -> Callable[[dict], dict[str, str]]:
        """What a person reads for the vault's id."""
        return lambda x: {"vault": rec.name + (f" · {rec.uid[1:]}" if shared(rec) else "")}

    def of_note(uid: str, nid: str) -> tuple[VaultRecord, Vault, str]:
        """A note by its address: whose it is, its vault, its path there."""
        vid, _, rel = nid.partition("/")
        v = opened(uid, vid)  # not theirs, or not there: said so
        return registry.find(owners(uid), vid), v, clean(rel)  # type: ignore[return-value]

    def changed(at: float) -> str:
        return datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    @app.options(NOTES)
    def what_a_note_is(request: Request):
        return about_notes(kept.gate(request).uid)

    @app.get(NOTES)
    def list_notes(request: Request):
        uid, q = kept.gate(request).uid, request.query_params
        n = max(1, min(LISTED_MAX, int(q["n"]))) if q.get("n", "").isdigit() else LISTED
        only = [q["vault"]] if q.get("vault") else list(reachable(uid))
        folder, words, out = clean(q["folder"]) if q.get("folder") else "", q.get("q", "").strip(), []
        for vid in only:
            v = opened(uid, vid)
            found = v.search(words, n, folder, q.get("tag", "")) if words else v.recent(n, folder, q.get("tag", ""))
            out += [{"id": f"{vid}/{x['path']}", "title": x["title"], **({"snippet": x["snippet"]} if words else {"changed": changed(x["mtime"]), "at": x["mtime"]})} for x in found]
        if not words:
            out.sort(key=lambda x: -x.pop("at"))
        return {"notes": out[:n]}

    @app.get(f"{NOTES}/{{nid:path}}")
    def get_note(request: Request, nid: str):
        _, v, rel = of_note(kept.gate(request).uid, nid)
        x = v.read(rel)
        near = v.links(rel) if is_note(rel) else {"links": [], "backlinks": []}
        return things.tagged({"id": nid, "vault": nid.partition("/")[0], "path": rel, "changed": changed(x["mtime"]), "links": [y["path"] or f"{y['text']} (no such note)" for y in near["links"]],
                              "backlinks": near["backlinks"], "text": x["text"]}, x["sha256"])

    @app.post(NOTES)
    async def add_note(request: Request):
        me = kept.gate(request)
        d = await body_of(request)

        def act() -> Response:
            kept.known(me, d, about_notes, new=True)
            there, vid = list(reachable(me.uid)), str(d.get("vault") or "")
            if not vid and len(there) != 1:
                raise VaultError(400, t("어느 볼트인지 vault 에 적으세요: {ids}", ids=", ".join(there) or "-"))
            rel, text = clean(str(d.get("path") or "")), d.get("text")
            rel = rel if Path(rel).suffix else rel + NOTE
            if not isinstance(text, str):
                raise VaultError(400, t("text 에 글을 주세요."))
            rec, v, rel = of_note(me.uid, f"{vid or there[0]}/{rel}")
            v.fits(rel, text)
            if v.taken(rel):
                raise VaultError(409, t("이미 있는 노트입니다. 지금 내용을 읽은 뒤 고치세요."))
            new = {"vault": rec.id, "path": rel, "text": text}
            if (held := kept.settle(request, me, after=new, shared=shared(rec), words=named(rec))) is not None:
                return held
            return things.tagged({"id": f"{rec.id}/{rel}", **new}, v.write(rel, text, None)["sha256"], 201)
        return await anyio.to_thread.run_sync(act)

    @app.patch(f"{NOTES}/{{nid:path}}")
    async def change_note(request: Request, nid: str):
        me = kept.gate(request)
        d = await body_of(request)

        def act() -> Response:
            rec, v, rel = of_note(me.uid, nid)
            kept.known(me, d, about_notes, new=False)
            how = [k for k in ("text", "edits", "append") if k in d]
            if len(how) != 1:
                raise VaultError(400, t("text, edits, append 가운데 하나를 주세요."))
            x = v.read(rel)
            was, text = x["text"], d[how[0]]
            if how[0] != "edits" and not isinstance(text, str):
                raise VaultError(400, t("text 에 글을 주세요."))
            if how[0] != "text" and sha(was.encode()) != x["sha256"]:  # read with what it could not make out: written back, that would be lost
                raise VaultError(415, t("UTF-8 이 아닌 글이라 일부만 고칠 수 없습니다: {path}", path=rel))
            if how[0] == "edits":
                text = edited(was, text)
            elif how[0] == "append":
                end = "\r\n" if "\r\n" in was else "\n"
                text = was + ("" if not was or was.endswith("\n") else end) + text.replace("\r\n", "\n").rstrip("\n").replace("\n", end) + end
            v.fits(rel, text)
            here = {"vault": rec.id, "path": rel}
            if (held := kept.settle(request, me, before={**here, "text": was}, after={**here, "text": text}, rev=x["sha256"], shared=shared(rec), words=named(rec))) is not None:
                return held
            return things.tagged({"id": nid, **here, "text": text}, v.write(rel, text, x["sha256"])["sha256"])
        return await anyio.to_thread.run_sync(act)

    @app.delete(f"{NOTES}/{{nid:path}}")
    def remove_note(request: Request, nid: str):
        me = kept.gate(request)
        rec, v, rel = of_note(me.uid, nid)
        x = v.read(rel)
        gone = {"vault": rec.id, "path": rel, "text": x["text"], "trash": f"{TRASH}/{rel}"}
        if (held := kept.settle(request, me, before=gone, rev=x["sha256"], shared=shared(rec), words=named(rec))) is not None:
            return held
        v.trash(rel)
        return Response(status_code=204)

    # ── the explorer: the person's places and the files in them (docs/files.md §3)
    # Every call names the place by its id (a digest of its root's path); a place that is not the person's is not found.
    STORE = f"{PREFIX}/storage"

    @app.get(STORE)
    def storage_places(request: Request):
        uid = gate(request)
        visited(uid)
        return {"places": storage(uid)}

    def path_of(request: Request, place: Place) -> str:
        return place.rel(request.query_params.get("path", ""), top=True)

    @app.get(f"{STORE}/{{pid}}/files")
    def storage_files(request: Request, pid: str):
        uid = gate(request)
        place = place_of(uid, pid)
        rel = path_of(request, place)
        kind = place.kind(rel)
        if kind == "dir":
            return {"path": rel, "kind": "dir", "ro": place.ro, "entries": place.listing(rel), "room": place.room()}
        if kind != "file":
            raise VaultError(400, t("링크나 특수 파일은 열지 않습니다: {path}", path=rel))
        f, size = place.open_file(rel)
        with f:
            head = f.read(MAX_VIEW + 1)
        text = head[:MAX_VIEW].decode(errors="replace")
        if "\x00" in text[:8000]:
            return {"path": rel, "kind": "file", "ro": place.ro, "size": size, "text": None}
        cut = t("… ({size} 바이트 가운데 {shown} 바이트까지 보입니다)", size=size, shown=MAX_VIEW) if len(head) > MAX_VIEW else ""
        return {"path": rel, "kind": "file", "ro": place.ro, "size": size, "text": text + (f"\n{cut}" if cut else "")}

    packs: dict[str, tuple[str, list[str]]] = {}  # what is to be downloaded together: more than an address holds

    def pack_name(some: list[str]) -> str:
        parents = {r.rpartition("/")[0] for r in some}
        return (parents.pop().rsplit("/", 1)[-1] if len(parents) == 1 else "") or "storage"

    @app.post(f"{STORE}/{{pid}}/files/pack")
    async def storage_pack(request: Request, pid: str):
        """{paths}: entries to download together, however many and from wherever, by the name this answers with
        (`/download?pack=`). Two of one name are told apart by a number."""
        uid = gate(request)
        paths = (await body_of(request)).get("paths")
        place = place_of(uid, pid)
        if not isinstance(paths, list) or not paths or len(paths) > MOST_PACKED:
            raise VaultError(400, t("한 번에 {n}개까지 내려받습니다.", n=MOST_PACKED))
        some = [place.rel(str(p)) for p in paths]
        for r in some:
            if place.kind(r) not in ("dir", "file"):
                raise VaultError(400, t("파일과 폴더만 함께 내려받습니다: {path}", path=r))
        while len(packs) >= PACKS:
            del packs[next(iter(packs))]
        packs[named := uuid.uuid4().hex] = f"{uid}/{pid}", some
        return JSONResponse({"pack": named}, status_code=201)

    @app.get(f"{STORE}/{{pid}}/files/download")
    def storage_download(request: Request, pid: str):
        """A file as it is; a folder (the root itself when the path is empty), or several entries, as one zip."""
        uid = gate(request)
        place = place_of(uid, pid)
        many = [place.rel(p) for p in request.query_params.getlist("path")]
        headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
        if named := request.query_params.get("pack"):
            by, some = packs.get(named, ("", []))
            if by != f"{uid}/{pid}":
                raise VaultError(404, t("내려받을 묶음이 없습니다. 다시 골라 내려받으세요."))
            return StreamingResponse(filecore.piped(lambda out: place.zip_paths(some, out, apart=True)), media_type="application/zip",
                                     headers={**headers, "Content-Disposition": filecore.attachment(f"{pack_name(some)}.zip")})
        if len(many) > 1:
            place.zip_selection(many)
            for r in many:
                if place.kind(r) not in ("dir", "file"):
                    raise VaultError(400, t("파일과 폴더만 함께 내려받습니다: {path}", path=r))
            return StreamingResponse(filecore.piped(lambda out: place.zip_paths(many, out)), media_type="application/zip",
                                     headers={**headers, "Content-Disposition": filecore.attachment(pack_name(many) + ".zip")})
        rel = path_of(request, place)
        kind = place.kind(rel)
        name = rel.rsplit("/", 1)[-1] or "storage"
        if kind == "dir":
            return StreamingResponse(filecore.piped(lambda out: place.zip_dir(rel, out)), media_type="application/zip",
                                     headers={**headers, "Content-Disposition": filecore.attachment(name + ".zip")})
        if kind != "file":
            raise VaultError(400, t("파일과 폴더만 내려받습니다: {path}", path=rel))
        f, size = place.open_file(rel)
        return StreamingResponse(filecore.file_chunks(f), media_type="application/octet-stream",
                                 headers={**headers, "Content-Disposition": filecore.attachment(name), "Content-Length": str(size)})

    @app.get(f"{STORE}/{{pid}}/files/raw")
    def storage_raw(request: Request, pid: str):
        """A file to open in the browser, or the range of it that is asked for; one that could run as a page (an SVG, HTML) is
        only ever downloaded."""
        uid = gate(request)
        place = place_of(uid, pid)
        rel = place.rel(request.query_params.get("path", ""))
        f, size = place.open_file(rel)
        status, more, chunks = filecore.part(f, size, request.headers.get("range", ""))
        return StreamingResponse(chunks, status_code=status, headers={**filecore.shown(rel.rsplit("/", 1)[-1]), **more})

    @app.get(f"{STORE}/{{pid}}/files/info")
    def storage_info(request: Request, pid: str):
        """One entry in full (a folder: what is in it all the way down), and the path SMB and ssh know it by."""
        uid = gate(request)
        place = place_of(uid, pid)
        rel = path_of(request, place)
        return {**place.info(rel), "where": "/".join(x for x in (host_of(uid, pid).rstrip("/"), rel) if x)}

    @app.post(f"{STORE}/{{pid}}/files/mkdir")
    async def storage_mkdir(request: Request, pid: str):
        uid = gate(request)
        d = await body_of(request)
        place = place_of(uid, pid)
        place.writable()
        return JSONResponse({"path": place.mkdir(place.rel(str(d.get("path") or "")))}, status_code=201)

    @app.post(f"{STORE}/{{pid}}/files/move")
    async def storage_move(request: Request, pid: str):
        """{from, to}: one entry to its new path; {from: [...], into}: several into a folder ('' the root), all or none."""
        uid = gate(request)
        d = await body_of(request)
        place = place_of(uid, pid)
        place.writable()
        if isinstance(d.get("from"), list):
            srcs = [place.rel(str(x)) for x in d["from"]]
            into = place.rel(str(d.get("into") or ""), top=True)
            moves = list(zip(srcs, place.move_into(srcs, into)))
            await anyio.to_thread.run_sync(lambda: told(uid, host_of(uid, pid), moves=moves))
            return {"moved": [{"from": a, "path": b} for a, b in moves]}
        src, dst = place.rel(str(d.get("from") or "")), place.rel(str(d.get("to") or ""))
        now = place.move(src, dst)
        await anyio.to_thread.run_sync(lambda: told(uid, host_of(uid, pid), moves=[(src, now)]))
        return {"from": src, "path": now}

    @app.delete(f"{STORE}/{{pid}}/files")
    def storage_delete(request: Request, pid: str):
        """To the root's .trash/ (as a vault's deletion; from inside it, for good), every one there before any goes."""
        uid = gate(request)
        place = place_of(uid, pid)
        rels = [place.rel(p) for p in request.query_params.getlist("path")]
        if not rels:
            raise VaultError(400, t("경로를 주세요."))
        for r in rels:
            place.kind(r)
        gone: list[str] = []
        try:
            for r in rels:
                gone.append(place.discard(r))
        finally:
            told(uid, host_of(uid, pid), gone=rels[:len(gone)])
        return {"deleted": rels, "trash": gone}

    # an upload in pieces (portal/uploads.py): the part gathers hidden beside where the file will stand
    def stored(uid: str, pid: str, place: Place, up: uploads.Upload) -> dict:
        path = place.place(Path(up.part), uploads.free(up.path, place.taken))
        sent.done(up)
        told(uid, host_of(uid, pid), came=[path])
        return {"path": path, "size": up.size, "done": True}

    @app.post(f"{STORE}/{{pid}}/files/upload")
    async def storage_upload_begin(request: Request, pid: str):
        uid = gate(request)
        d = await body_of(request)
        place = place_of(uid, pid)
        place.writable()
        rel = place.rel(str(d.get("path") or ""))
        try:
            target = uploads.free(rel, place.taken) if d.get("rename") is True else rel
            if target == rel and place.taken(rel):
                raise VaultError(409, t("이미 있는 이름입니다: {path}", path=rel))
            up = sent.begin(f"{uid}/storage/{pid}", target, d.get("size"), lambda i: place.part_of(target, i))
            return JSONResponse(stored(uid, pid, place, up) if up.size == 0 else up.answer(), status_code=201)
        except uploads.UploadError as e:
            raise refused(e) from e

    @app.get(f"{STORE}/{{pid}}/files/upload/{{up}}")
    def storage_upload_where(request: Request, pid: str, up: str):
        try:
            return sent.get(f"{gate(request)}/storage/{pid}", up).answer()
        except uploads.UploadError as e:
            raise refused(e) from e

    @app.put(f"{STORE}/{{pid}}/files/upload/{{up}}")
    async def storage_upload_piece(request: Request, pid: str, up: str):
        uid = gate(request)
        at = request.query_params.get("offset", "")
        if not at.isdigit():
            raise VaultError(400, t("offset 에 이 조각의 자리(보낸 바이트 수)를 주세요."))
        place = place_of(uid, pid)
        try:
            data_ = await uploads.piece(request)
            got, now = await anyio.to_thread.run_sync(sent.append, f"{uid}/storage/{pid}", up, int(at), data_)
        except uploads.UploadError as e:
            raise refused(e) from e
        if now < got.size:
            return {"id": got.id, "offset": now}
        return await anyio.to_thread.run_sync(stored, uid, pid, place, got)

    @app.delete(f"{STORE}/{{pid}}/files/upload/{{up}}")
    def storage_upload_cancel(request: Request, pid: str, up: str):
        try:
            sent.cancel(f"{gate(request)}/storage/{pid}", up)
        except uploads.UploadError as e:
            raise refused(e) from e
        return {"cancelled": up}

    # ── the photo folders, on the same places (portal/photos.py, docs/photos.md)
    app.state.photos: photos.Photos = photos.mount(app, photos.Reach(gate, owners, storage, place_of, body_of, mounts.key), registry.db, registry._lock, data,
                                    s.photo_model, s.photo_threads, **({"run": photo_work} if photo_work else {}))

    # ── the books: what the notes' tables say of money (portal/budget.py, docs/budget.md)
    budget.mount(app, budget.Reach(gate, reachable, opened, lambda rec: named(rec)({})["vault"], shared, body_of))

    @app.get("/vault/healthz")
    async def healthz():
        return Response("ok", media_type="text/plain")

    return app
