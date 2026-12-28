"""The blog: what people of the site write for anyone to read, at an address of its own (docs/blog.md).

One store, two sides:

    writing   /blog/api/v1/…    on the site, behind its sign-in; who may write is the app's `groups` (apps/blog/app.toml)
    reading   /blog/public/…    what nginx serves as the whole of the blog's own host (blog.<the realm's domain>): no
                                sign-in, no cookie, none of the site's APIs — a page there can reach nothing of anyone's

A post is markdown with files beside it: pictures, documents, and pages of their own (`.html`) that a reader works with
(`![what it shows](plane.html)`). What is being written and what is read are two things: a save changes the first, and
publishing copies it whole, its files with it, so nothing half written is ever read.

A file is answered so that it can do no more than show itself: a page among them runs in a sandbox without the host's
origin, wherever it is opened."""

from __future__ import annotations

import hashlib
import json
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

from . import i18n, stores
from .api import ApiError, answer, body, endpoint, forbidden, unauthorized
from .i18n import t
from .security import Static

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
"""),)),))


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
        return out

    def _need(self, pid: str) -> dict[str, Any]:
        post = self._row("id = ?", pid)
        if post is None:
            raise BlogError(t("그런 글이 없습니다."), 404, "not_found")
        return post

    def _files(self, pid: str) -> dict[str, str]:
        return dict(self.db.execute("SELECT name, sha FROM files WHERE post = ? ORDER BY name", (pid,)))

    def _content(self, post: dict[str, Any]) -> dict[str, Any]:
        """What of a post is read, as it stands now: publishing copies this."""
        return {k: post[k] for k in ("title", "summary", "tags", "lang", "body")} | {"files": self._files(post["id"])}

    def json(self, post: dict[str, Any], *, whole: bool = False) -> dict[str, Any]:
        """A post for the one who writes it: `state` is draft (nobody reads it), shown, or changed (what is read is older)."""
        shown = post["shown"]
        state = "draft" if not shown else "shown" if {k: shown[k] for k in self._content(post)} == self._content(post) else "changed"
        out = {k: post[k] for k in ("id", "slug", "author", "title", "summary", "tags", "lang", "version", "created", "updated")}
        out |= {"state": state, "at": shown["at"] if shown else None, "edited": shown["edited"] if shown else None}
        if whole:
            size = dict(self.db.execute("SELECT f.name, b.size FROM files f JOIN blobs b ON b.sha = f.sha WHERE f.post = ?", (post["id"],)))
            out |= {"body": post["body"], "files": [{"name": n, "size": size[n], "type": type_of(n)} for n in sorted(size)]}
        return out

    def posts(self) -> list[dict[str, Any]]:
        with self._lock:
            ids = [r[0] for r in self.db.execute("SELECT id FROM posts ORDER BY updated DESC, id")]
            return [self.json(self._need(i)) for i in ids]

    def get(self, pid: str) -> dict[str, Any]:
        with self._lock:
            return self.json(self._need(pid), whole=True)

    def author(self, pid: str) -> str:
        with self._lock:
            return self._need(pid)["author"]

    def _checked(self, said: dict[str, Any], pid: str = "") -> dict[str, Any]:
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
            taken = self.db.execute("SELECT 1 FROM posts WHERE slug = ? AND id != ? UNION SELECT 1 FROM moved WHERE slug = ? AND post != ?",
                                    (slug, pid, slug, pid)).fetchone()
            if taken:
                raise BlogError(t("이미 다른 글의 주소입니다: {slug}", slug=slug), 409, "taken")
            out["slug"] = slug
        return out

    def _free(self, slug: str) -> str:
        out, n = slug, 1
        while self.db.execute("SELECT 1 FROM posts WHERE slug = ? UNION SELECT 1 FROM moved WHERE slug = ?", (out, out)).fetchone():
            n += 1
            out = f"{slug}-{n}"
        return out

    def new(self, author: str, said: dict[str, Any]) -> dict[str, Any]:
        with self._lock, self.db:
            v = self._checked({"title": ""} | said)
            v.setdefault("slug", self._free(slug_of(v["title"])))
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
            v = self._checked(said, pid)
            if post["shown"] and v.get("slug", post["slug"]) != post["slug"]:  # it was read there: that address leads on
                self.db.execute("INSERT OR REPLACE INTO moved VALUES (?, ?)", (post["slug"], pid))
            self.db.execute("DELETE FROM moved WHERE slug = ?", (v.get("slug", post["slug"]),))
            v |= {"updated": time.time(), "version": post["version"] + 1}
            self.db.execute(f"UPDATE posts SET {', '.join(f'{k} = ?' for k in v)} WHERE id = ?", (*v.values(), pid))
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
            sha = hashlib.sha256(data).hexdigest()
            self.db.execute("INSERT OR IGNORE INTO blobs VALUES (?, ?, ?)", (sha, len(data), data))
            self.db.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?)", (pid, name, sha))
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
        for (sha,) in self.db.execute("SELECT sha FROM blobs").fetchall():
            if sha not in named:
                self.db.execute("DELETE FROM blobs WHERE sha = ?", (sha,))

    # ── what is read ─────────────────────────────────────────────────────

    def publish(self, pid: str, now: float | None = None) -> dict[str, Any]:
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

    def read(self) -> list[dict[str, Any]]:
        """The posts anyone reads, the newest first."""
        with self._lock:
            rows = self.db.execute("SELECT slug, shown FROM posts WHERE shown IS NOT NULL").fetchall()
        return sorted(({"slug": s} | json.loads(x) for s, x in rows), key=lambda p: (-p["at"], p["slug"]))

    def at(self, slug: str) -> dict[str, Any] | str | None:
        """What is read at an address; the address it moved to; None where nothing is."""
        slug = unicodedata.normalize("NFC", slug)
        with self._lock:
            post = self._row("slug = ?", slug)
            if post is not None:
                return {"slug": post["slug"]} | post["shown"] if post["shown"] else None
            row = self.db.execute("SELECT p.slug FROM moved m JOIN posts p ON p.id = m.post WHERE m.slug = ? AND p.shown IS NOT NULL",
                                  (slug,)).fetchone()
        return row[0] if row else None

    def shown_file(self, slug: str, name: str) -> tuple[bytes, str]:
        post = self.at(slug)
        with self._lock:
            return self._blob(post["files"].get(unicodedata.normalize("NFC", name)) if isinstance(post, dict) else None)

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


def file_answer(request: Request, name: str, data: bytes, sha: str, *, host: str, keep: str) -> Response:
    """`host`: where it is answered, for a page's policy."""
    kind, tag = type_of(name), f'"{sha[:32]}"'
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
            is_admin: Callable[[str], bool]) -> None:
    """The writing and the reading, on the service. `origin`: the site's, where the writing is; `address`: the public
    host's; `name`: the site's name; `home`: its front page; `signin`: its sign-in; `stranger`: what the frame of a page
    is told for someone who is not signed in, in a language: the look, and what stands on the public host."""
    api = endpoint(origin=origin)

    def writer(request: Request, pid: str = "") -> str:
        uid = who(request)
        if uid is None:
            raise unauthorized()
        if not writes(uid):
            raise forbidden(t("블로그에 글을 쓸 수 있는 사람이 아닙니다."))
        if pid and blog.author(pid) != uid and not is_admin(uid):  # a post is its writer's, and the administrators'
            raise forbidden(t("다른 사람의 글입니다."))
        return uid

    def on(method: str, path: str) -> Callable[..., Any]:
        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            app.router.routes.append(Route(API + path, api(fn), methods=[method]))
            return fn
        return deco

    @on("GET", "/posts")
    async def posts(request: Request) -> Any:
        uid = writer(request)
        admin = is_admin(uid)
        return {"me": uid, "address": address, "posts": [p for p in await run_in_threadpool(blog.posts) if admin or p["author"] == uid],
                "limits": LIMITS}

    @on("POST", "/posts")
    async def new(request: Request) -> Any:
        return answer(await run_in_threadpool(blog.new, writer(request), await body(request)), 201)

    @on("GET", "/posts/{pid}")
    async def one(request: Request) -> Any:
        writer(request, pid := request.path_params["pid"])
        opens = {end: to for o in stranger(i18n.current())["open"] for end, to in o.get("opens", {}).items()}
        return blog.get(pid) | {"address": address, "limits": LIMITS, "opens": opens}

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
    templates.env.globals.update(t=t, day=_day, iso=_iso, enc=lambda s: quote(s, safe=""))

    def page(request: Request, template: str, status: int = 200, **ctx: Any) -> HTMLResponse:
        lang = i18n.current()
        frame = stranger(lang)
        fonts = [f"{frame['look']['fonts']}{x}.css" for kind in ("type", "heading", "mono") for x in (frame["look"][kind] or [{}])[0].get("fonts", [])]
        return templates.TemplateResponse(request, template, {"lang": lang, "name": name, "home": home, "address": address, "frame": frame,
                                                              "fonts": list(dict.fromkeys(fonts)), **ctx},
                                          status_code=status, headers={"Content-Security-Policy": PAGE_CSP, "Cache-Control": "no-cache",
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

    @app.get(f"{PUBLIC}/", include_in_schema=False)
    def front(request: Request, tag: str = "") -> Response:
        every = blog.read()
        tags = sorted({x for p in every for x in p["tags"]})
        tag = unicodedata.normalize("NFC", tag)
        tag = tag if tag in tags else ""
        return page(request, "blog_list.html", posts=[p for p in every if not tag or tag in p["tags"]], tags=tags, tag=tag)

    @app.get(f"{PUBLIC}/feed.xml", include_in_schema=False)
    def feed() -> Response:
        return Response(atom(blog.read()[:30], address, name), media_type="application/atom+xml",
                        headers={"Cache-Control": "max-age=600", "Content-Security-Policy": "default-src 'none'"})

    @app.get(f"{PUBLIC}/{{slug}}", include_in_schema=False)
    def post(request: Request, slug: str) -> Response:
        found = blog.at(slug)
        if isinstance(found, str):
            return RedirectResponse(f"{address}/{quote(found)}", 301)
        if found is None:
            return nothing(request)
        every = blog.read()  # the newest first
        i = next(n for n, p in enumerate(every) if p["slug"] == found["slug"])
        return page(request, "blog_post.html", post=found, newer=every[i - 1] if i else None, older=every[i + 1] if i + 1 < len(every) else None)

    @app.get(f"{PUBLIC}/{{slug}}/{{file}}", include_in_schema=False)
    def shown_file(request: Request, slug: str, file: str) -> Response:
        try:
            data, sha = blog.shown_file(slug, file)
        except BlogError:
            return nothing(request)
        return file_answer(request, file, data, sha, host=address, keep="max-age=300")


LIMITS = {"title": TITLE_MAX, "summary": SUMMARY_MAX, "body": BODY_MAX, "file": FILE_MAX, "types": sorted(TYPES)}
PAGE_CSP = ("default-src 'self'; img-src 'self' data: https:; style-src 'self' 'unsafe-inline'; object-src 'none'; "
            "form-action 'none'; frame-ancestors 'none'; base-uri 'none'")


def _day(at: float, lang: str) -> str:
    d = datetime.fromtimestamp(at, timezone.utc).astimezone()
    return f"{d.year}년 {d.month}월 {d.day}일" if lang == "ko" else f"{d.day} {d.strftime('%B')} {d.year}"  # i18n: data


def _iso(at: float) -> str:
    return datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="seconds")


def atom(posts: list[dict[str, Any]], address: str, name: str) -> str:
    """The feed: what a reader's program asks for."""
    out = ['<?xml version="1.0" encoding="utf-8"?>', '<feed xmlns="http://www.w3.org/2005/Atom">', f"<title>{escape(name)}</title>",
           f'<link href="{escape(address)}/"/>', f'<link rel="self" href="{escape(address)}/feed.xml"/>', f"<id>{escape(address)}/</id>",
           f"<updated>{_iso(max((p['edited'] for p in posts), default=0))}</updated>", f"<author><name>{escape(name)}</name></author>"]
    for p in posts:
        at = f"{address}/{quote(p['slug'])}"
        out += ["<entry>", f"<title>{escape(p['title'])}</title>", f'<link href="{escape(at)}"/>', f"<id>{escape(at)}</id>",
                f"<published>{_iso(p['at'])}</published>", f"<updated>{_iso(p['edited'])}</updated>", f"<summary>{escape(p['summary'])}</summary>",
                *[f'<category term="{escape(x)}"/>' for x in p["tags"]], "</entry>"]
    return "\n".join([*out, "</feed>"]) + "\n"

