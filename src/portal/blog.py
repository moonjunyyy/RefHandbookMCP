"""The blogs: what each person of the site writes for anyone to read, at an address of its own (docs/blog.md).

One store, two sides:

    writing   /blog/api/v1/…    on the site, behind its sign-in: a person's own blog, which nobody else writes in
    reading   /blog/public/…    what nginx serves as the whole of the blogs' own host (blog.<the realm's domain>): no
                                sign-in, no cookie, none of the site's APIs — a page there can reach nothing of anyone's

A blog is one person's: its name is its address (`/@name`), its posts stand under it (`/@name/<address>`), and how it
looks is its owner's to say. A post of nobody's blog (one that came with the site, or whose writer has made none yet)
stands at the root. An administrator writes only what is nobody's; another's they may block (portal/blocks.py).

A post is markdown with files beside it: pictures, documents, and pages of their own (`.html`) that a reader works with
(`![what it shows](plane.html)`). What is being written and what is read are two things: a save changes the first, and
publishing copies it whole, its files with it, so nothing half written is ever read.

A file is answered so that it can do no more than show itself: a page among them runs in a sandbox without the host's
origin, wherever it is opened."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import secrets
import threading
import time
import tomllib
import unicodedata
from collections.abc import Callable
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.routing import Route

from . import blocks, i18n, stores
from .api import ApiError, answer, body, endpoint, forbidden, to_reader, unauthorized
from .i18n import t
from .security import Static

log = logging.getLogger("portal.blog")
HERE = Path(__file__).parent
GIVEN = HERE / "given"  # the posts that come with the site, a folder each: post.toml, post.md and the files beside them
API = "/blog/api/v1"
PUBLIC = "/blog/public"  # nginx puts it before every path asked of the blog's host

TITLE_MAX = 120
SUMMARY_MAX = 300
BODY_MAX = 200_000
FILE_MAX = 4 << 20    # one file (the route's body limit is above it)
FILES_MAX = 60        # of one post
TAGS_MAX = 8
SLUG = re.compile(r"[a-z0-9가-힣](?:[a-z0-9가-힣-]{0,78}[a-z0-9가-힣])?")  # i18n: data
TAG = re.compile(r"[^\s,#/?&]{1,30}")
FILE = re.compile(r"[^\W_][\w .()+-]{0,99}\.([A-Za-z0-9]{1,5})")
# what may stand beside a post, and what it is answered as
TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "webp": "image/webp",
         "avif": "image/avif", "svg": "image/svg+xml", "pdf": "application/pdf", "html": "text/html; charset=utf-8",
         "css": "text/css; charset=utf-8", "js": "text/javascript; charset=utf-8", "json": "application/json",
         "csv": "text/csv; charset=utf-8", "txt": "text/plain; charset=utf-8", "mp4": "video/mp4", "webm": "video/webm",
         "mp3": "audio/mpeg"}
RESERVED = {"apps", "auth", "feed", "public", "static"}  # what the host serves besides posts
# a blog
NAME = re.compile(r"[a-z0-9가-힣](?:[a-z0-9가-힣-]{0,28}[a-z0-9가-힣])?")  # i18n: data
ABOUT_MAX = 300
LINKS_MAX = 6
POSTS_MAX = 1000
SPACE = 500 << 20     # the files of one person's blog
LISTS = ("lines", "cards")
FACES = ("cover", "face")  # the wide picture at its head, and the small one beside its title
FACE_TYPES = {"png", "jpg", "jpeg", "gif", "webp", "avif"}
LOOKS = ("palette", "corner", "type", "heading", "mono")  # of the site's look (deploy/look.toml), what a blog chooses for itself
TONES = {"bg", "card", "soft", "line", "text", "muted", "ok", "warn", "bad", "bad-text", "accent", "accent-hover", "accent-text",
         "accent-soft", "accent-fill", "accent-fill-hover", "accent-fill-text"}  # what a colour of one's own becomes (web/frame/color.ts)
HEX = re.compile(r"#[0-9a-fA-F]{6}")
PICTURE = re.compile(r"!\[[^\]]*\]\(<?([^)>\s]+\.(?:png|jpe?g|gif|webp|avif|svg))>?\)", re.I)

FORM = stores.Form("blog", (stores.Step("0.16.0", "posts, the files beside them, and what of them is read", (stores.Objects("""
CREATE TABLE IF NOT EXISTS posts (
  id TEXT PRIMARY KEY, slug TEXT NOT NULL UNIQUE, author TEXT NOT NULL DEFAULT '', title TEXT NOT NULL,
  summary TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '[]', lang TEXT NOT NULL DEFAULT 'ko',
  body TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1, created REAL NOT NULL, updated REAL NOT NULL,
  shown TEXT);
CREATE TABLE IF NOT EXISTS files (
  post TEXT NOT NULL REFERENCES posts(id) ON DELETE CASCADE, name TEXT NOT NULL, sha TEXT NOT NULL, PRIMARY KEY (post, name));
CREATE TABLE IF NOT EXISTS blobs (sha TEXT PRIMARY KEY, size INTEGER NOT NULL, data BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS moved (slug TEXT PRIMARY KEY, post TEXT NOT NULL REFERENCES posts(id) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS given (name TEXT PRIMARY KEY, at REAL NOT NULL);
"""),)), stores.Step("0.18.0", "a blog of each person's own, and a post's address in it", (stores.Columns("posts", (
    ("path", "TEXT NOT NULL DEFAULT ''"),)), stores.Objects("""
CREATE TABLE IF NOT EXISTS blogs (
  owner TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, title TEXT NOT NULL, about TEXT NOT NULL DEFAULT '',
  dress TEXT NOT NULL DEFAULT '{}', created REAL NOT NULL, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS named (name TEXT PRIMARY KEY, owner TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS went (
  owner TEXT NOT NULL, path TEXT NOT NULL, post TEXT NOT NULL REFERENCES posts(id) ON DELETE CASCADE, PRIMARY KEY (owner, path));
CREATE INDEX IF NOT EXISTS posts_author ON posts(author);
"""))), stores.Step("0.28.0", "a post an administrator blocks", (stores.Columns("posts", (("blocked", "TEXT NOT NULL DEFAULT ''"),)),))))
# `posts.path`: the post's address in its writer's blog ('': as its slug says). `slug` is one of its own among all posts: the
# address at the root, where a post of no blog stands and from where one of a blog is led to its place.
# `posts.blocked`: what it is under, as portal/blocks.py keeps it. `named`: the names a blog had. `went`: the addresses a post had in it. Both lead on.


class BlogError(ApiError):
    """What the person can act on: said as it is."""

    def __init__(self, message: str, status: int = 400, code: str = "invalid"):
        super().__init__(status, code, message)


def slug_of(title: str) -> str:
    """An address from a title: its letters and digits, joined by hyphens."""
    words = re.findall(r"[a-z0-9가-힣]+", unicodedata.normalize("NFC", title).lower())  # i18n: data
    out = "-".join(words)[:60].strip("-")
    return out if out and out not in RESERVED else f"post-{secrets.token_hex(3)}"


def type_of(name: str) -> str:
    return TYPES[name.rsplit(".", 1)[-1].lower()]


class Blog:
    """The store. Every method takes its own lock: callers need none."""

    def __init__(self, path: str, given: Path | None = GIVEN):
        self._lock = threading.RLock()
        self.db = stores.connect(path, FORM)
        self.db.execute("PRAGMA foreign_keys = ON")
        if given is not None:
            self.take_given(given)

    # ── what is written ──────────────────────────────────────────────────

    def _row(self, where: str, *args: Any) -> dict[str, Any] | None:
        cur = self.db.execute(f"SELECT * FROM posts WHERE {where}", args)
        row = cur.fetchone()
        if row is None:
            return None
        out = dict(zip([c[0] for c in cur.description], row))
        out["tags"] = json.loads(out["tags"])
        out["shown"] = json.loads(out["shown"]) if out["shown"] else None
        out["blocked"] = blocks.standing(out["blocked"])
        return out

    def _need(self, pid: str) -> dict[str, Any]:
        post = self._row("id = ?", pid)
        if post is None:
            raise BlogError(t("그런 글이 없습니다."), 404, "not_found")
        return post

    # ── a blog ───────────────────────────────────────────────────────────

    def _blogs(self, where: str = "1", *args: Any) -> list[dict[str, Any]]:
        cur = self.db.execute(f"SELECT * FROM blogs WHERE {where}", args)
        return [b | {"dress": json.loads(b["dress"])} for b in (dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall())]

    def _blog(self, owner: str) -> dict[str, Any] | None:
        return next(iter(self._blogs("owner = ?", owner)), None) if owner else None

    def blog(self, owner: str) -> dict[str, Any] | None:
        """A person's blog, for its owner."""
        with self._lock:
            b = self._blog(owner)
        if b is None:
            return None
        d = b["dress"]
        return {k: b[k] for k in ("name", "title", "about")} | {
            "href": f"/@{b['name']}", "look": d.get("look", {}), "tones": d.get("tones", {}), "links": d.get("links", []),
            "list": d.get("list", LISTS[0]), "pin": d.get("pin"), "pictures": {w: d[w]["sha"][:12] for w in FACES if w in d}}

    def set_blog(self, owner: str, said: dict[str, Any], choices: dict[str, Any] | None = None) -> dict[str, Any]:
        """A person's blog, made or changed: what is not said stays. `choices`: the site's look, of which it takes its own."""
        with self._lock, self.db:
            was, v = self._blog(owner), {}
            if was is None or "name" in said:
                name = unicodedata.normalize("NFC", str(said.get("name") or "")).strip().lower().removeprefix("@")
                if not NAME.fullmatch(name):
                    raise BlogError(t("블로그의 주소는 한글, 영문 소문자, 숫자와 - 로 30자까지 적습니다."))
                if self.db.execute("SELECT 1 FROM blogs WHERE name = ? AND owner != ? UNION SELECT 1 FROM named WHERE name = ? AND owner != ?",
                                   (name, owner, name, owner)).fetchone():
                    raise BlogError(t("이미 다른 블로그의 주소입니다: {name}", name=name), 409, "taken")
                v["name"] = name
            if was is None or "title" in said:
                v["title"] = " ".join(str(said.get("title") or "").split())
                if not v["title"]:
                    raise BlogError(t("블로그의 이름을 적으세요."))
                if len(v["title"]) > TITLE_MAX:
                    raise BlogError(t("{n}자까지 적을 수 있습니다.", n=TITLE_MAX))
            if "about" in said:
                v["about"] = str(said["about"] or "").replace("\r\n", "\n").strip()
                if len(v["about"]) > ABOUT_MAX:
                    raise BlogError(t("{n}자까지 적을 수 있습니다.", n=ABOUT_MAX))
            dress = (was["dress"] if was else {}) | _dress(said, choices or {})
            v |= {"dress": json.dumps(dress, ensure_ascii=False), "updated": time.time()}
            if was is None:
                v |= {"owner": owner, "created": v["updated"]}
                self.db.execute(f"INSERT INTO blogs ({', '.join(v)}) VALUES ({', '.join('?' * len(v))})", tuple(v.values()))
            else:
                if v.get("name", was["name"]) != was["name"]:  # it was read there: that name leads on, and is nobody else's
                    self.db.execute("INSERT OR REPLACE INTO named VALUES (?, ?)", (was["name"], owner))
                self.db.execute(f"UPDATE blogs SET {', '.join(f'{k} = ?' for k in v)} WHERE owner = ?", (*v.values(), owner))
            self.db.execute("DELETE FROM named WHERE name = ?", (v.get("name", ""),))
        return self.blog(owner)  # type: ignore[return-value]

    def _dressed(self, owner: str, change: dict[str, Any]) -> None:
        """Some of a blog's dress, changed; None takes one off."""
        b = self._blog(owner)
        if b is None:
            raise BlogError(t("블로그를 먼저 만드세요."), 409, "no_blog")
        dress = {k: v for k, v in (b["dress"] | change).items() if v is not None}
        self.db.execute("UPDATE blogs SET dress = ?, updated = ? WHERE owner = ?", (json.dumps(dress, ensure_ascii=False), time.time(), owner))

    def set_picture(self, owner: str, which: str, name: str, data: bytes | None) -> dict[str, Any]:
        """The wide picture at the head of a blog, or the small one beside its title; None takes it off."""
        if which not in FACES:
            raise BlogError(t("그런 자리가 없습니다."), 404, "not_found")
        kind = name.rsplit(".", 1)[-1].lower()
        if data is not None and kind not in FACE_TYPES:
            raise BlogError(t("그림 파일을 고르세요."))
        if data is not None and len(data) > FILE_MAX:
            raise BlogError(t("파일 하나는 {n}MB까지입니다.", n=FILE_MAX >> 20), 413, "too_large")
        with self._lock, self.db:
            if data is None:
                self._dressed(owner, {which: None})
            else:
                self._dressed(owner, {which: {"type": kind, "sha": self._keep(owner, data)}})
            self._sweep()
        return self.blog(owner)  # type: ignore[return-value]

    def pin(self, pid: str, on: bool) -> None:
        """The post that stands first in its blog: one, or none."""
        with self._lock, self.db:
            self._dressed(self._need(pid)["author"], {"pin": pid if on else None})

    def _named_by(self, owner: str) -> set[str]:
        """The files a person's posts and blog name, those of what is read among them."""
        out = {r[0] for r in self.db.execute("SELECT f.sha FROM files f JOIN posts p ON p.id = f.post WHERE p.author = ?", (owner,))}
        for (shown,) in self.db.execute("SELECT shown FROM posts WHERE author = ? AND shown IS NOT NULL", (owner,)):
            out |= set(json.loads(shown)["files"].values())
        b = self._blog(owner)
        return out | {b["dress"][w]["sha"] for w in FACES if b and w in b["dress"]}

    def _keep(self, owner: str, data: bytes) -> str:
        """A file's bytes, kept once whoever names them; refused where a person has no more room."""
        sha = hashlib.sha256(data).hexdigest()
        size = dict(self.db.execute("SELECT sha, size FROM blobs"))
        have = self._named_by(owner)
        if owner and sha not in have and sum(size.get(x, 0) for x in have) + len(data) > SPACE:
            raise BlogError(t("블로그에 둘 수 있는 파일은 모두 {n}MB까지입니다.", n=SPACE >> 20), 413, "too_large")
        self.db.execute("INSERT OR IGNORE INTO blobs VALUES (?, ?, ?)", (sha, len(data), data))
        return sha

    def _path(self, post: dict[str, Any], blog: dict[str, Any] | None) -> str:
        """A post's address, from the root of the host."""
        return f"/@{blog['name']}/{post['path'] or post['slug']}" if blog else f"/{post['slug']}"

    # ── a post ───────────────────────────────────────────────────────────

    def _files(self, pid: str) -> dict[str, str]:
        return dict(self.db.execute("SELECT name, sha FROM files WHERE post = ? ORDER BY name", (pid,)))

    def _content(self, post: dict[str, Any]) -> dict[str, Any]:
        """What of a post is read, as it stands now: publishing copies this."""
        return {k: post[k] for k in ("title", "summary", "tags", "lang", "body")} | {"files": self._files(post["id"])}

    def json(self, post: dict[str, Any], *, whole: bool = False) -> dict[str, Any]:
        """A post for the one who writes it: `state` is draft (nobody reads it), shown, or changed (what is read is older);
        `blocked`: why nobody reads it although it is shown."""
        shown = post["shown"]
        state = "draft" if not shown else "shown" if {k: shown[k] for k in self._content(post)} == self._content(post) else "changed"
        blog = self._blog(post["author"])
        out = {k: post[k] for k in ("id", "author", "title", "summary", "tags", "lang", "version", "created", "updated")}
        out |= {"slug": (post["path"] or post["slug"]) if blog else post["slug"], "href": self._path(post, blog), "state": state,
                "at": shown["at"] if shown else None, "edited": shown["edited"] if shown else None, "blocked": blocks.shown(post["blocked"])}
        if whole:
            size = dict(self.db.execute("SELECT f.name, b.size FROM files f JOIN blobs b ON b.sha = f.sha WHERE f.post = ?", (post["id"],)))
            out |= {"body": post["body"], "files": [{"name": n, "size": size[n], "type": type_of(n)} for n in sorted(size)]}
        return out

    def posts(self, author: str = "") -> list[dict[str, Any]]:
        """A person's posts; '': those that are in nobody's hands."""
        with self._lock:
            ids = [r[0] for r in self.db.execute("SELECT id FROM posts WHERE author = ? ORDER BY updated DESC, id", (author,))]
            return [self.json(self._need(i)) for i in ids]

    def get(self, pid: str) -> dict[str, Any]:
        with self._lock:
            return self.json(self._need(pid), whole=True)

    def author(self, pid: str) -> str:
        with self._lock:
            return self._need(pid)["author"]

    def _taken(self, slug: str, owner: str, pid: str = "") -> bool:
        """Whether an address is another post's: in the blog of `owner`, or ('') at the root. One that a post had is still its own."""
        if owner:
            return bool(self.db.execute("SELECT 1 FROM posts WHERE author = ? AND id != ? AND iif(path = '', slug, path) = ? "
                                        "UNION SELECT 1 FROM went WHERE owner = ? AND path = ? AND post != ?", (owner, pid, slug, owner, slug, pid)).fetchone())
        return bool(self.db.execute("SELECT 1 FROM posts WHERE slug = ? AND id != ? UNION SELECT 1 FROM moved WHERE slug = ? AND post != ?",
                                    (slug, pid, slug, pid)).fetchone())

    def _place(self, author: str) -> str:
        """Whose addresses a writer's posts have: their blog's, or ('') the root's while they have none."""
        return author if self._blog(author) else ""

    def _checked(self, said: dict[str, Any], owner: str, pid: str = "") -> dict[str, Any]:
        """The fields of a post as a page sent them, each as it is kept; what is not one is refused."""
        out: dict[str, Any] = {}
        for k, most, need in (("title", TITLE_MAX, True), ("summary", SUMMARY_MAX, False), ("body", BODY_MAX, False)):
            if k in said:
                v = str(said[k] or "").replace("\r\n", "\n")
                v = v if k == "body" else " ".join(v.split())
                if need and not v:
                    raise BlogError(t("제목을 적으세요."))
                if len(v) > most:
                    raise BlogError(t("{n}자까지 적을 수 있습니다.", n=most))
                out[k] = v
        if "tags" in said:
            tags = list(dict.fromkeys(unicodedata.normalize("NFC", str(x)).strip() for x in said["tags"] or [] if str(x).strip()))
            if len(tags) > TAGS_MAX or not all(TAG.fullmatch(x) for x in tags):
                raise BlogError(t("태그는 {n}개까지, 빈칸 없이 30자까지입니다.", n=TAGS_MAX))
            out["tags"] = json.dumps(tags, ensure_ascii=False)
        if "lang" in said:
            if said["lang"] not in i18n.LANGS:
                raise BlogError(t("그런 언어가 없습니다."))
            out["lang"] = said["lang"]
        if "slug" in said:
            slug = unicodedata.normalize("NFC", str(said["slug"] or "")).strip().lower()
            if not SLUG.fullmatch(slug) or slug in RESERVED:
                raise BlogError(t("주소는 한글, 영문 소문자, 숫자와 - 로 적습니다."))
            if self._taken(slug, owner, pid):
                raise BlogError(t("이미 다른 글의 주소입니다: {slug}", slug=slug), 409, "taken")
            out["slug"] = slug
        return out

    def _free(self, slug: str, owner: str = "") -> str:
        out, n = slug, 1
        while self._taken(out, owner):
            n += 1
            out = f"{slug}-{n}"
        return out

    def new(self, author: str, said: dict[str, Any]) -> dict[str, Any]:
        with self._lock, self.db:
            if author and self.db.execute("SELECT count(*) FROM posts WHERE author = ?", (author,)).fetchone()[0] >= POSTS_MAX:
                raise BlogError(t("글은 {n}개까지 둘 수 있습니다.", n=POSTS_MAX))
            owner = self._place(author)
            v = self._checked({"title": ""} | said, owner)
            want = v.get("slug") or slug_of(v["title"])
            v |= {"slug": self._free(want), "path": self._free(want, owner)} if owner else {"slug": v.get("slug") or self._free(want)}
            now, pid = time.time(), secrets.token_hex(6)
            v |= {"id": pid, "author": author, "created": now, "updated": now}
            self.db.execute(f"INSERT INTO posts ({', '.join(v)}) VALUES ({', '.join('?' * len(v))})", tuple(v.values()))
        return self.get(pid)

    def save(self, pid: str, said: dict[str, Any], base: int | None) -> dict[str, Any]:
        """What was written, over the version it was written from: another's later one is not written over."""
        with self._lock, self.db:
            post = self._need(pid)
            if base != post["version"]:
                raise BlogError(t("그사이 다른 곳에서 이 글을 고쳤습니다. 새로 고친 뒤 다시 적어 주세요."), 409, "changed")
            owner = self._place(post["author"])
            v = self._checked(said, owner, pid)
            was = (post["path"] or post["slug"]) if owner else post["slug"]
            now = v.pop("slug", was)
            if owner:  # it was read there: that address leads on
                if post["shown"] and now != was:
                    self.db.execute("INSERT OR REPLACE INTO went VALUES (?, ?, ?)", (owner, was, pid))
                self.db.execute("DELETE FROM went WHERE owner = ? AND path = ?", (owner, now))
            else:
                if post["shown"] and now != was:
                    self.db.execute("INSERT OR REPLACE INTO moved VALUES (?, ?)", (was, pid))
                self.db.execute("DELETE FROM moved WHERE slug = ?", (now,))
            v |= {"path" if owner else "slug": now, "updated": time.time(), "version": post["version"] + 1}
            self.db.execute(f"UPDATE posts SET {', '.join(f'{k} = ?' for k in v)} WHERE id = ?", (*v.values(), pid))
        return self.get(pid)

    def take(self, pid: str, owner: str) -> dict[str, Any]:
        """A post in nobody's hands goes into a person's blog; where it stood leads there."""
        with self._lock, self.db:
            post = self._need(pid)
            if post["author"]:
                raise BlogError(t("다른 사람의 글입니다."), 403, "forbidden")
            if self._blog(owner) is None:
                raise BlogError(t("블로그를 먼저 만드세요."), 409, "no_blog")
            self.db.execute("UPDATE posts SET author = ?, path = ? WHERE id = ?", (owner, self._free(post["slug"], owner), pid))
        return self.get(pid)

    def remove(self, pid: str) -> None:
        with self._lock, self.db:
            self._need(pid)
            self.db.execute("DELETE FROM posts WHERE id = ?", (pid,))
            self._sweep()

    # ── the files beside it ──────────────────────────────────────────────

    def put_file(self, pid: str, name: str, data: bytes) -> dict[str, Any]:
        name = unicodedata.normalize("NFC", name)
        if not (m := FILE.fullmatch(name)) or m.group(1).lower() not in TYPES:
            raise BlogError(t("이 이름이나 종류의 파일은 붙일 수 없습니다: {name}", name=name[:80]))
        if len(data) > FILE_MAX:
            raise BlogError(t("파일 하나는 {n}MB까지입니다.", n=FILE_MAX >> 20), 413, "too_large")
        with self._lock, self.db:
            self._need(pid)
            have = self._files(pid)
            if name not in have and len(have) >= FILES_MAX:
                raise BlogError(t("파일은 {n}개까지 붙일 수 있습니다.", n=FILES_MAX))
            self.db.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?)", (pid, name, self._keep(self._need(pid)["author"], data)))
            self._sweep()
        return self.get(pid)

    def drop_file(self, pid: str, name: str) -> dict[str, Any]:
        with self._lock, self.db:
            if not self.db.execute("DELETE FROM files WHERE post = ? AND name = ?", (pid, name)).rowcount:
                raise BlogError(t("그런 파일이 없습니다."), 404, "not_found")
            self._sweep()
        return self.get(pid)

    def file(self, pid: str, name: str) -> tuple[bytes, str]:
        with self._lock:
            return self._blob(self._files(pid).get(name))

    def _blob(self, sha: str | None) -> tuple[bytes, str]:
        row = self.db.execute("SELECT data FROM blobs WHERE sha = ?", (sha,)).fetchone() if sha else None
        if row is None:
            raise BlogError(t("그런 파일이 없습니다."), 404, "not_found")
        return row[0], sha or ""

    def _sweep(self) -> None:
        """What neither a post nor what is read of one names any more goes."""
        named = {r[0] for r in self.db.execute("SELECT sha FROM files")}
        for (shown,) in self.db.execute("SELECT shown FROM posts WHERE shown IS NOT NULL"):
            named |= set(json.loads(shown)["files"].values())
        for b in self._blogs():
            named |= {b["dress"][w]["sha"] for w in FACES if w in b["dress"]}
        for (sha,) in self.db.execute("SELECT sha FROM blobs").fetchall():
            if sha not in named:
                self.db.execute("DELETE FROM blobs WHERE sha = ?", (sha,))

    # ── what is read ─────────────────────────────────────────────────────

    def publish(self, pid: str, now: float | None = None) -> dict[str, Any]:
        """What is read of it is what it is now. Of one that is blocked: what will be, and what an administrator reads of it (`held`)."""
        with self._lock, self.db:
            post, now = self._need(pid), time.time() if now is None else now
            was = post["shown"]
            shown = self._content(post) | {"at": was["at"] if was else now, "edited": now}
            self.db.execute("UPDATE posts SET shown = ? WHERE id = ?", (json.dumps(shown, ensure_ascii=False), pid))
            self._sweep()
        return self.get(pid)

    def withdraw(self, pid: str) -> dict[str, Any]:
        with self._lock, self.db:
            self._need(pid)
            self.db.execute("UPDATE posts SET shown = NULL WHERE id = ?", (pid,))
            self._sweep()
        return self.get(pid)

    def block(self, pid: str, said: dict[str, Any] | None, by: str) -> None:
        """Nobody reads it, for a while and for a reason (blocks.py); None: they do again."""
        with self._lock, self.db:
            post = self._need(pid)
            if said is not None and not post["shown"]:
                raise BlogError(t("공개된 글이 아닙니다."), 409, "not_shown")
            self.db.execute("UPDATE posts SET blocked = ? WHERE id = ?", (blocks.made(said, by) if said is not None else "", pid))

    def answer(self, pid: str, said: Any) -> dict[str, Any]:
        """The writer's word to the administrator who blocked it."""
        with self._lock, self.db:
            if (block := self._need(pid)["blocked"]) is None:
                raise BlogError(t("막혀 있지 않습니다."), 409, "not_blocked")
            self.db.execute("UPDATE posts SET blocked = ? WHERE id = ?", (blocks.answered(block, said), pid))
        return self.get(pid)

    def blocked(self) -> list[dict[str, Any]]:
        """The posts under a block, for an administrator: whose they are and why. Of one taken back meanwhile, no word: it is its writer's."""
        with self._lock:
            posts = [self._need(r[0]) for r in self.db.execute("SELECT id FROM posts WHERE blocked != ''")]
            return [{"id": p["id"], "author": p["author"], "title": p["shown"]["title"] if p["shown"] else "", "blocked": blocks.shown(p["blocked"], admin=True)}
                    for p in sorted(posts, key=lambda p: -(p["blocked"] or {"at": 0})["at"]) if p["blocked"]]

    def held(self, pid: str) -> dict[str, Any]:
        """What would be read of a post were it not blocked, for the administrator who judges it: never the draft."""
        with self._lock:
            post = self._need(pid)
            if not (post["blocked"] and post["shown"]):
                raise BlogError(t("막아 둔 글이 아닙니다."), 404, "not_found")
            return post["shown"]

    def held_file(self, pid: str, file: str) -> tuple[bytes, str]:
        with self._lock:
            return self._blob(self.held(pid)["files"].get(unicodedata.normalize("NFC", file)))

    def _read(self, post: dict[str, Any], blog: dict[str, Any] | None) -> dict[str, Any]:
        """A post as it is read: what was published of it, where it stands, and whose blog that is."""
        shown = post["shown"]
        first = next((unicodedata.normalize("NFC", m) for m in PICTURE.findall(shown["body"]) if unicodedata.normalize("NFC", m) in shown["files"]), None)
        return {"id": post["id"], "href": self._path(post, blog), "author": post["author"], "picture": first,
                "blog": {"name": blog["name"], "title": blog["title"], "href": f"/@{blog['name']}"} if blog else None,
                "pinned": bool(blog) and blog["dress"].get("pin") == post["id"], "blocked": post["blocked"]} | shown

    def read(self, name: str = "") -> list[dict[str, Any]]:
        """The posts anyone reads, the newest first: everyone's, or one blog's."""
        with self._lock:
            blogs = {b["owner"]: b for b in (self._blogs("name = ?", name) if name else self._blogs())}
            ids = [r[0] for r in self.db.execute("SELECT id, author FROM posts WHERE shown IS NOT NULL") if not name or r[1] in blogs]
            posts = [self._need(i) for i in ids]
        return sorted((self._read(p, blogs.get(p["author"])) for p in posts if not p["blocked"]), key=lambda p: (-p["at"], p["href"]))

    def called(self, name: str) -> dict[str, Any] | str | None:
        """The blog of a name, as anyone sees it; the name it has now; None where there is none."""
        name = unicodedata.normalize("NFC", name)
        with self._lock:
            if b := next(iter(self._blogs("name = ?", name)), None):
                return b | {"href": f"/@{b['name']}"}
            row = self.db.execute("SELECT b.name FROM named n JOIN blogs b ON b.owner = n.owner WHERE n.name = ?", (name,)).fetchone()
        return row[0] if row else None

    def at(self, slug: str, name: str = "") -> dict[str, Any] | str | None:
        """What is read at an address, of the blog `name` or ('') of the root; the path it is at now; None where nothing is.
        One that is blocked is there and says so (`blocked`): whoever answers must not show it."""
        slug = unicodedata.normalize("NFC", slug)
        with self._lock:
            if name:
                b = next(iter(self._blogs("name = ?", unicodedata.normalize("NFC", name))), None)
                if b is None:
                    now = self.called(name)
                    return f"/@{now}/{slug}" if isinstance(now, str) else None
                if (post := self._row("author = ? AND iif(path = '', slug, path) = ?", b["owner"], slug)) is not None:
                    return self._read(post, b) if post["shown"] else None
                row = self.db.execute("SELECT post FROM went WHERE owner = ? AND path = ?", (b["owner"], slug)).fetchone()
            else:
                if (post := self._row("slug = ?", slug)) is not None:
                    b = self._blog(post["author"])
                    return None if not post["shown"] else self._path(post, b) if b else self._read(post, None)
                row = self.db.execute("SELECT post FROM moved WHERE slug = ?", (slug,)).fetchone()
            post = self._need(row[0]) if row else None
            return self._path(post, self._blog(post["author"])) if post and post["shown"] else None

    def shown_file(self, slug: str, file: str, name: str = "") -> tuple[bytes, str]:
        post = self.at(slug, name)
        with self._lock:
            return self._blob(post["files"].get(unicodedata.normalize("NFC", file)) if isinstance(post, dict) and not post["blocked"] else None)

    def picture(self, name: str, which: str) -> tuple[bytes, str, str]:
        """A picture of a blog's own: its bytes, their digest, and what kind they are."""
        b = self.called(name)
        said = b["dress"].get(which) if isinstance(b, dict) and which in FACES else None
        with self._lock:
            return *self._blob(said["sha"] if said else None), said["type"] if said else ""

    # ── what comes with the site ─────────────────────────────────────────

    def take_given(self, folder: Path) -> None:
        """The posts that come with the site, each taken in once: from then on it is a post like any other, and one that
        was deleted does not come back."""
        with self._lock:
            had = {r[0] for r in self.db.execute("SELECT name FROM given")}
            for place in sorted(p for p in folder.glob("*/post.toml") if p.parent.name not in had) if folder.is_dir() else ():
                said, name = tomllib.loads(place.read_text()), place.parent.name
                with self.db:
                    at = _seconds(said["date"])
                    post = self.new("", {"title": said["title"], "summary": said.get("summary", ""), "tags": said.get("tags", []),
                                         "lang": said.get("lang", i18n.DEFAULT), "slug": self._free(name),
                                         "body": (place.parent / "post.md").read_text()})
                    for f in sorted(place.parent.iterdir()):
                        if f.name not in ("post.toml", "post.md") and not f.name.startswith("."):
                            self.put_file(post["id"], f.name, f.read_bytes())
                    self.publish(post["id"], at)
                    self.db.execute("INSERT INTO given VALUES (?, ?)", (name, time.time()))


def _dress(said: dict[str, Any], choices: dict[str, Any]) -> dict[str, Any]:
    """How a blog looks, as its owner sent it, each part checked: only what the site has to choose from, colours that are
    colours, and links that are addresses."""
    out: dict[str, Any] = {}
    if "look" in said:
        look = {k: v for k, v in dict(said["look"] or {}).items() if v}
        for k, v in look.items():
            if k == "accent":
                ok = isinstance(v, str) and HEX.fullmatch(v)
            else:
                ok = k in LOOKS and v in {c["id"] for c in choices.get(k, [])}
            if not ok:
                raise BlogError(t("그런 모양이 없습니다: {name}", name=f"{k} {v}"[:60]))
        tones = {s: dict((said.get("tones") or {}).get(s) or {}) for s in ("light", "dark")} if look.get("accent") else {}
        if any(k not in TONES or not isinstance(v, str) or not HEX.fullmatch(v) for of in tones.values() for k, v in of.items()):
            raise BlogError(t("그런 모양이 없습니다: {name}", name="tones"))
        out |= {"look": look, "tones": tones}
    if "links" in said:
        links = [{"label": " ".join(str(x.get("label") or "").split())[:40], "url": str(x.get("url") or "").strip()[:300]} for x in said["links"] or []]
        links = [x for x in links if x["label"] or x["url"]]
        if len(links) > LINKS_MAX:
            raise BlogError(t("링크는 {n}개까지입니다.", n=LINKS_MAX))
        if not all(re.fullmatch(r"(https?://|mailto:)[^\s\"'<>]+", x["url"]) for x in links):
            raise BlogError(t("링크는 https:// 로 시작하는 주소나 mailto: 주소입니다."))
        out["links"] = [x | {"label": x["label"] or re.sub(r"^(https?://|mailto:)", "", x["url"]).strip("/")[:40]} for x in links]
    if "list" in said:
        if said["list"] not in LISTS:
            raise BlogError(t("그런 모양이 없습니다: {name}", name=str(said["list"])[:60]))
        out["list"] = said["list"]
    return out


def tokens_of(look: dict[str, Any], dress: dict[str, Any]) -> dict[str, Any] | None:
    """What a blog's look says of the tokens (web/frame/frame.ts lookTokens, which does it for a person's own); None: the
    blog has none of its own, and is seen as its reader sees the site."""
    mine = dress.get("look") or {}
    if not mine:
        return None
    pick = {k: next((c for c in look.get(k) or [] if c["id"] == mine.get(k)), None) for k in LOOKS}
    both: dict[str, str] = {}
    for k in ("corner", "type", "heading", "mono"):
        both |= (pick[k] or {}).get("tokens") or {}
    scheme = {s: ((pick["palette"] or {}).get(s) or {}) | (dress.get("tones") or {}).get(s, {}) for s in ("light", "dark")}
    fonts = [f for k in ("type", "heading", "mono") for f in (pick[k] or (look.get(k) or [{}])[0]).get("fonts", [])]
    return scheme | {"both": both, "fonts": [f"{look['fonts']}{f}.css" for f in dict.fromkeys(fonts)] if look.get("fonts") else []}


def _seconds(day: Any) -> float:
    """A date of a post.toml: midday of the day, so no time zone makes it another."""
    return datetime(day.year, day.month, day.day, 3, tzinfo=timezone.utc).timestamp()


# ── a file, answered ─────────────────────────────────────────────────────

def sandboxed(kind: str, host: str) -> str:
    """The policy a file is answered with. A page may run its own scripts and take the site's look from the host, in a
    sandbox: without an origin it reaches no cookie, no storage and no API of the host it is opened on. Anything else
    runs nothing."""
    if kind.startswith("text/html"):
        own = f"'self' {host}".strip()
        return (f"sandbox allow-scripts allow-popups allow-downloads; default-src 'none'; script-src {own} 'unsafe-inline'; "
                f"style-src {own} 'unsafe-inline'; img-src {own} data: blob:; font-src {own} data:; media-src {own} data: blob:; "
                f"frame-ancestors 'self'; base-uri 'none'; form-action 'none'")
    return "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'self'"


FIGURE = b"/auth/static/figure.js"


def file_answer(request: Request, name: str, data: bytes, sha: str, *, host: str, keep: str) -> Response:
    """`host`: where it is answered, for a page's policy. `?fit`: the page stands in a post (web/shared/1/post.ts). One that
    was not written for that is given what makes it fit there, after its end; the file itself stays as it is."""
    kind, tag = type_of(name), f'"{sha[:32]}"'
    if "fit" in request.query_params and kind.startswith("text/html") and FIGURE not in data:
        data, tag = data + b'\n<script src="' + FIGURE + b'" data-fit></script>\n', f'"{sha[:32]}-fit"'
    headers = {"ETag": tag, "Cache-Control": keep, "X-Content-Type-Options": "nosniff", "X-Frame-Options": "SAMEORIGIN",
               "Accept-Ranges": "bytes"}
    if kind != "application/pdf":  # the browser's own reader of these is stopped by a sandbox
        headers["Content-Security-Policy"] = sandboxed(kind, host)
    else:
        headers["Content-Security-Policy"] = "frame-ancestors 'self'"  # …and by a policy on what it is made of; it runs in that reader, not here
    if request.headers.get("if-none-match") == tag:
        return Response(status_code=304, headers=headers)
    span = re.fullmatch(r"bytes=(\d*)-(\d*)", request.headers.get("range", ""))
    if span and (span[1] or span[2]):  # a film is asked for in pieces
        size = len(data)
        start = int(span[1]) if span[1] else max(0, size - int(span[2]))
        end = min(int(span[2]), size - 1) if span[1] and span[2] else size - 1
        if start > end or start >= size:
            return Response(status_code=416, headers=headers | {"Content-Range": f"bytes */{size}"})
        return Response(data[start:end + 1], 206, headers | {"Content-Range": f"bytes {start}-{end}/{size}"}, media_type=kind)
    return Response(data, headers=headers, media_type=kind)


# ── the routes ───────────────────────────────────────────────────────────

def install(app: FastAPI, blog: Blog, *, origin: str, address: str, name: str, home: str, signin: str,
            stranger: Callable[[str], dict[str, Any]], who: Callable[[Request], str | None], writes: Callable[[str], bool],
            is_admin: Callable[[str], bool], prefs: Callable[[str], dict[str, Any]] = lambda uid: {}, contact: str = "") -> None:
    """The writing and the reading, on the service. `origin`: the site's, where the writing is; `address`: the public
    host's; `name`: the site's name; `home`: its front page; `signin`: its sign-in; `stranger`: what the frame of a page
    is told for someone who is not signed in, in a language: the look, and what stands on the public host; `prefs`: a
    person's settings of the site."""
    api = endpoint(origin=origin, user_errors=(blocks.BlockError,))
    guide = f"{address}/_/report" if contact else ""  # what may be blocked and how it goes, for anyone to read

    def writer(request: Request, pid: str = "") -> str:
        """Who asks, if they may write. A post is its writer's and nobody else's; one in nobody's hands is an
        administrator's to look after."""
        uid = who(request)
        if uid is None:
            raise unauthorized()
        if not writes(uid):
            raise forbidden(t("블로그에 글을 쓸 수 있는 사람이 아닙니다."))
        if pid and (author := blog.author(pid)) != uid and not (is_admin(uid) and not author):
            raise forbidden(t("다른 사람의 글입니다."))
        return uid

    def admin(request: Request) -> str:
        """Who asks, if they may block a post: an administrator, and one who has another's before them."""
        uid = who(request)
        if uid is None:
            raise unauthorized()
        if not is_admin(uid):
            raise forbidden(t("관리자만 할 수 있습니다."))
        if blog.author(request.path_params["pid"]) == uid:
            raise BlogError(t("내 글입니다. 공개를 거두세요."))
        return uid

    def on(method: str, path: str) -> Callable[..., Any]:
        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            app.router.routes.append(Route(API + path, api(fn), methods=[method]))
            return fn
        return deco

    @on("GET", "/posts")
    async def posts(request: Request) -> Any:
        uid = writer(request)
        out = {"me": uid, "address": address, "blog": blog.blog(uid), "posts": await run_in_threadpool(blog.posts, uid), "limits": LIMITS}
        if is_admin(uid):  # what is in nobody's hands, and what others have for anyone to read (its drafts are its writer's)
            read = await run_in_threadpool(blog.read)
            out |= {"loose": await run_in_threadpool(blog.posts), "others": [{k: p[k] for k in ("id", "href", "author", "title", "at", "blog")}
                                                                             for p in read if p["author"] not in ("", uid)],
                    "blocked": await run_in_threadpool(blog.blocked), "blocks": blocks.choices() | {"guide": guide}}
        return out

    @on("GET", "/reader")
    async def reader(request: Request) -> Any:
        """For a page of the public host, once the sign-in has said that somebody is there (sso.py): whose blog is
        theirs, and how they have the site look. Nothing else of anyone's is answered to that host."""
        uid = who(request)
        if uid is None:
            raise unauthorized()
        mine, kept = blog.blog(uid), prefs(uid)
        return JSONResponse({"uid": uid, "admin": is_admin(uid), "blog": mine and mine["name"], "prefs": {k: kept[k] for k in ("lang", "theme", "look") if k in kept}},
                            headers=to_reader(request, address))

    @on("PUT", "/blog")
    async def set_blog(request: Request) -> Any:
        return await run_in_threadpool(blog.set_blog, writer(request), await body(request), stranger(i18n.current())["look"])

    @on("PUT", "/blog/pictures/{which}/{name}")
    async def set_picture(request: Request) -> Any:
        uid = writer(request)
        if int(request.headers.get("content-length") or 0) > FILE_MAX:
            raise BlogError(t("파일 하나는 {n}MB까지입니다.", n=FILE_MAX >> 20), 413, "too_large")
        return await run_in_threadpool(blog.set_picture, uid, request.path_params["which"], request.path_params["name"], await request.body())

    @on("DELETE", "/blog/pictures/{which}")
    async def drop_picture(request: Request) -> Any:
        return await run_in_threadpool(blog.set_picture, writer(request), request.path_params["which"], "", None)

    @on("POST", "/posts")
    async def new(request: Request) -> Any:
        uid = writer(request)
        if blog.blog(uid) is None:
            raise BlogError(t("블로그를 먼저 만드세요."), 409, "no_blog")
        return answer(await run_in_threadpool(blog.new, uid, await body(request)), 201)

    def opens() -> dict[str, str]:
        """By what of the site a file in a post is opened, by its ending."""
        return {end: to for o in stranger(i18n.current())["open"] for end, to in o.get("opens", {}).items()}

    @on("GET", "/posts/{pid}")
    async def one(request: Request) -> Any:
        writer(request, pid := request.path_params["pid"])
        return blog.get(pid) | {"address": address, "limits": LIMITS, "opens": opens(), "guide": guide}

    @on("PUT", "/posts/{pid}")
    async def save(request: Request) -> Any:
        writer(request, pid := request.path_params["pid"])
        said = await body(request)
        return await run_in_threadpool(blog.save, pid, said, said.get("version"))

    @on("DELETE", "/posts/{pid}")
    async def remove(request: Request) -> Any:
        writer(request, pid := request.path_params["pid"])
        await run_in_threadpool(blog.remove, pid)
        return {"ok": True}

    @on("POST", "/posts/{pid}/publish")
    async def publish(request: Request) -> Any:
        writer(request, pid := request.path_params["pid"])
        return await run_in_threadpool(blog.publish, pid)

    @on("POST", "/posts/{pid}/withdraw")
    async def withdraw(request: Request) -> Any:
        writer(request, pid := request.path_params["pid"])
        return await run_in_threadpool(blog.withdraw, pid)

    @on("PUT", "/posts/{pid}/block")
    async def block(request: Request) -> Any:
        uid = admin(request)
        said = await body(request)
        await run_in_threadpool(blog.block, pid := request.path_params["pid"], said, uid)
        log.warning("post %s of %s blocked by %s (%s): %s", pid, blog.author(pid), uid, said["kind"], said["why"])
        return {"ok": True}

    @on("DELETE", "/posts/{pid}/block")
    async def unblock(request: Request) -> Any:
        uid = admin(request)
        await run_in_threadpool(blog.block, pid := request.path_params["pid"], None, uid)
        log.warning("post %s of %s let through again by %s", pid, blog.author(pid), uid)
        return {"ok": True}

    @on("GET", "/posts/{pid}/held")
    async def held(request: Request) -> Any:
        admin(request)
        post = await run_in_threadpool(blog.held, request.path_params["pid"])
        return {k: post[k] for k in ("title", "summary", "body", "edited")} | {"opens": opens()}

    @on("GET", "/posts/{pid}/held/{name}")
    async def held_file(request: Request) -> Any:
        admin(request)
        file = request.path_params["name"]
        return file_answer(request, file, *await run_in_threadpool(blog.held_file, request.path_params["pid"], file), host=origin, keep="no-store")

    @on("POST", "/posts/{pid}/answer")
    async def answer_(request: Request) -> Any:
        writer(request, pid := request.path_params["pid"])
        return await run_in_threadpool(blog.answer, pid, (await body(request)).get("text"))

    @on("POST", "/posts/{pid}/take")
    async def take(request: Request) -> Any:
        return await run_in_threadpool(blog.take, pid := request.path_params["pid"], writer(request, pid))

    @on("POST", "/posts/{pid}/pin")
    async def pin(request: Request) -> Any:
        writer(request, pid := request.path_params["pid"])
        await run_in_threadpool(blog.pin, pid, bool((await body(request)).get("on")))
        return {"ok": True}

    @on("PUT", "/posts/{pid}/files/{name}")
    async def put_file(request: Request) -> Any:
        writer(request, pid := request.path_params["pid"])
        if int(request.headers.get("content-length") or 0) > FILE_MAX:
            raise BlogError(t("파일 하나는 {n}MB까지입니다.", n=FILE_MAX >> 20), 413, "too_large")
        return await run_in_threadpool(blog.put_file, pid, request.path_params["name"], await request.body())

    @on("DELETE", "/posts/{pid}/files/{name}")
    async def drop_file(request: Request) -> Any:
        writer(request, pid := request.path_params["pid"])
        return await run_in_threadpool(blog.drop_file, pid, request.path_params["name"])

    @on("GET", "/posts/{pid}/files/{name}")
    async def draft_file(request: Request) -> Any:
        writer(request, pid := request.path_params["pid"])
        file = request.path_params["name"]
        return file_answer(request, file, *await run_in_threadpool(blog.file, pid, file), host=origin, keep="no-cache")

    # ── the public host ──────────────────────────────────────────────────

    templates = Jinja2Templates(directory=HERE / "templates")
    templates.env.globals.update(t=t, day=_day, iso=_iso, enc=lambda s: quote(s, safe=""), at=lambda s: quote(s, safe="/@"))
    policy = PAGE_CSP.replace("connect-src 'self'", f"connect-src 'self' {origin}")  # who reads is asked of the site (web/frame/frame.ts askReader)

    def page(request: Request, template: str, status: int = 200, dress: dict[str, Any] | None = None, **ctx: Any) -> HTMLResponse:
        """`dress`: how the blog it is of looks; without one, as the site does (and, for one who is signed in there, as theirs does)."""
        lang = i18n.current()
        frame = stranger(lang)
        worn = tokens_of(frame["look"], dress or {})
        fonts = worn["fonts"] if worn else [f"{frame['look']['fonts']}{x}.css" for kind in ("type", "heading", "mono") for x in (frame["look"][kind] or [{}])[0].get("fonts", [])]
        return templates.TemplateResponse(request, template, {"lang": lang, "name": name, "home": home, "address": address, "contact": contact, "frame": frame,
                                                              "worn": json.dumps(worn, ensure_ascii=False) if worn else "",
                                                              "fonts": list(dict.fromkeys(fonts)), **ctx},
                                          status_code=status, headers={"Content-Security-Policy": policy, "Cache-Control": "no-cache",
                                                                       "Referrer-Policy": "strict-origin-when-cross-origin", "Vary": "Cookie, Accept-Language"})

    def nothing(request: Request) -> HTMLResponse:
        return page(request, "blog_missing.html", 404)

    # the frame's look and parts, under the name they have on the site
    app.mount(f"{PUBLIC}/auth/static", Static(directory=HERE / "static"), name="public-static")

    @app.get(f"{PUBLIC}/auth/api/v1/me", include_in_schema=False)
    async def me() -> Response:
        """What the frame asks on every page: here nobody is anybody."""
        return JSONResponse({"uid": None, "title": name, "signin": signin, "home": home} | stranger(i18n.current()),
                            headers={"Cache-Control": "no-cache", "Vary": "Cookie, Accept-Language"})

    def list_(request: Request, tag: str, of: dict[str, Any] | None = None) -> Response:
        every = blog.read(of["name"] if of else "")
        tags = sorted({x for p in every for x in p["tags"]})
        tag = unicodedata.normalize("NFC", tag)
        tag = tag if tag in tags else ""
        shown = [p for p in every if not tag or tag in p["tags"]]
        return page(request, "blog_list.html", dress=of and of["dress"], blog=of, posts=sorted(shown, key=lambda p: not (of and p["pinned"])),
                    tags=tags, tag=tag, here=of["href"] if of else "/")

    @app.get(f"{PUBLIC}/", include_in_schema=False)
    def front(request: Request, tag: str = "") -> Response:
        return list_(request, tag)

    def feed_of(posts: list[dict[str, Any]], title: str, at: str = "") -> Response:
        return Response(atom(posts[:30], address, title, at), media_type="application/atom+xml; charset=utf-8",
                        headers={"Cache-Control": "max-age=600", "Content-Security-Policy": "default-src 'none'"})

    @app.get(f"{PUBLIC}/feed.xml", include_in_schema=False)
    def feed() -> Response:
        return feed_of(blog.read(), name)

    def leads(to: str) -> Response:
        return RedirectResponse(f"{address}{quote(to, safe='/@')}", 301)

    def post(request: Request, slug: str, of: str = "") -> Response:
        found = blog.at(slug, of)
        if isinstance(found, str):
            return leads(found)
        if found is None:
            return nothing(request)
        if found["blocked"]:
            return page(request, "blog_blocked.html", 403)
        near = blog.read(of) if of else [p for p in blog.read() if not p["blog"]]  # its neighbours are of the same blog, the newest first
        i = next(n for n, p in enumerate(near) if p["id"] == found["id"])
        whose = blog.called(of) if of else None
        return page(request, "blog_post.html", dress=whose["dress"] if isinstance(whose, dict) else None, post=found,
                    newer=near[i - 1] if i else None, older=near[i + 1] if i + 1 < len(near) else None)

    def shown_file(request: Request, slug: str, file: str, of: str = "") -> Response:
        try:
            data, sha = blog.shown_file(slug, file, of)
        except BlogError:
            to = blog.at(slug, of)
            return leads(f"{to}/{file}") if isinstance(to, str) else nothing(request)
        return file_answer(request, file, data, sha, host=address, keep="max-age=300")

    @app.get(f"{PUBLIC}/_/report", include_in_schema=False)  # `_` begins no post's address
    def report(request: Request) -> Response:
        """How somebody reports a post, what may be reported, and what comes of it: said beforehand, where there is an address to write to."""
        return page(request, "blog_report.html", days=blocks.DAYS, report=True) if contact else nothing(request)

    # a blog's own addresses before the root's: `/@name/post` is also a post's file by its shape
    @app.get(f"{PUBLIC}/@{{of}}", include_in_schema=False)
    def one_blog(request: Request, of: str, tag: str = "") -> Response:
        found = blog.called(of)
        return leads(f"/@{found}") if isinstance(found, str) else list_(request, tag, found) if found else nothing(request)

    @app.get(f"{PUBLIC}/@{{of}}/feed.xml", include_in_schema=False)
    def blog_feed(request: Request, of: str) -> Response:
        found = blog.called(of)
        return leads(f"/@{found}/feed.xml") if isinstance(found, str) else feed_of(blog.read(found["name"]), found["title"], found["href"]) if found else nothing(request)

    @app.get(f"{PUBLIC}/@{{of}}/_/{{which}}", include_in_schema=False)
    def blog_picture(request: Request, of: str, which: str) -> Response:
        try:
            data, sha, kind = blog.picture(of, which)
        except BlogError:
            return nothing(request)
        return file_answer(request, f"{which}.{kind}", data, sha, host=address, keep="max-age=300")

    @app.get(f"{PUBLIC}/@{{of}}/{{slug}}", include_in_schema=False)
    def blog_post(request: Request, of: str, slug: str) -> Response:
        return post(request, slug, of)

    @app.get(f"{PUBLIC}/@{{of}}/{{slug}}/{{file}}", include_in_schema=False)
    def blog_file(request: Request, of: str, slug: str, file: str) -> Response:
        return shown_file(request, slug, file, of)

    @app.get(f"{PUBLIC}/{{slug}}", include_in_schema=False)
    def root_post(request: Request, slug: str) -> Response:
        return post(request, slug)

    @app.get(f"{PUBLIC}/{{slug}}/{{file}}", include_in_schema=False)
    def root_file(request: Request, slug: str, file: str) -> Response:
        return shown_file(request, slug, file)


LIMITS = {"about": ABOUT_MAX, "links": LINKS_MAX, "title": TITLE_MAX, "summary": SUMMARY_MAX, "body": BODY_MAX, "file": FILE_MAX, "types": sorted(TYPES)}
PAGE_CSP = ("default-src 'self'; img-src 'self' data: https:; style-src 'self' 'unsafe-inline'; connect-src 'self'; object-src 'none'; "
            "form-action 'none'; frame-ancestors 'none'; base-uri 'none'")


def _day(at: float, lang: str) -> str:
    d = datetime.fromtimestamp(at, timezone.utc).astimezone()
    return f"{d.year}년 {d.month}월 {d.day}일" if lang == "ko" else f"{d.day} {d.strftime('%B')} {d.year}"  # i18n: data


def _iso(at: float) -> str:
    return datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="seconds")


def atom(posts: list[dict[str, Any]], address: str, name: str, at: str = "") -> str:
    """The feed: what a reader's program asks for. `at`: the blog it is of ('': everyone's)."""
    base = escape(f"{address}{quote(at, safe='/@')}")
    out = ['<?xml version="1.0" encoding="utf-8"?>', '<feed xmlns="http://www.w3.org/2005/Atom">', f"<title>{escape(name)}</title>",
           f'<link href="{base}{"" if at else "/"}"/>', f'<link rel="self" href="{base}/feed.xml"/>', f"<id>{base}/</id>",
           f"<updated>{_iso(max((p['edited'] for p in posts), default=0))}</updated>", f"<author><name>{escape(name)}</name></author>"]
    for p in posts:
        to = escape(f"{address}{quote(p['href'], safe='/@')}")
        by = f"<author><name>{escape(p['blog']['title'])}</name></author>" if p["blog"] and not at else ""
        out += ["<entry>", f"<title>{escape(p['title'])}</title>", f'<link href="{to}"/>', f"<id>{to}</id>", by,
                f"<published>{_iso(p['at'])}</published>", f"<updated>{_iso(p['edited'])}</updated>", f"<summary>{escape(p['summary'])}</summary>",
                *[f'<category term="{escape(x)}"/>' for x in p["tags"]], "</entry>"]
    return "\n".join([*(x for x in out if x), "</feed>"]) + "\n"
