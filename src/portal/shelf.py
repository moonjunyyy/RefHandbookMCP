"""The shelf: apps people hand in, which stand in the site without an install (docs/apps.md, "설치 없이 내는 앱").

An app of the site is a folder of a repository that the administrator installs. One of the shelf is the same thing — an
app.toml and its built files — handed in from the browser by anyone signed in, looked at by an administrator, and served
from here once they take it. Everyone finds it among the apps then, and adds it or not.

    draft ── hand in ──► offered ── an administrator ──► on (the version before it is kept, and can be put back)
                                                   └───► refused, with the reason

What it may be is less than an app of the site is. It draws pages under its own address and widgets, keeps what each
person makes in its store, lends parts and has kinds of its own name (`lablog.entry`); it has no service, no path, no group,
nothing that nginx or the sign-in is told of. That is why no install is needed: one route of the site's leads all of
`/apps/` here, and an address an installed app has is longer than it and wins (apps.toml's `[route]`, web/app.toml).

An app's code runs in the page as the person who opens it, as every app's does: nothing in the browser keeps it from what
that person may do. So being taken is the only gate, and what an administrator is shown is made for that: what it asks of
the site and of others, read from the code; what changed since the version that is on; and the app itself to try, open to
nobody but them and who handed it in.
"""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
import threading
import time
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from starlette.routing import Route

from . import declared, i18n, stores
from .api import ApiError, body, endpoint, forbidden, missing, unauthorized
from .i18n import t
from .site import App, Site, SiteError, card, one

API = "/apps/site/api/v1"
FILE_MAX = 4 << 20  # one file: with what the route takes (web/app.toml), no more than the notes' own, so a router in front needs no new limit
WHOLE_MAX = 32 << 20  # a version's files together
FILES_MAX = 400
APPS_MAX = 30  # one person's
NOTE_MAX = 500
TOML_MAX = 64 << 10
# What a declaration may say here; the rest is what an install is for.
SAYS = ("id", "icon", "tags", "module", "build", "widgets", "widget", "ask", "kind", "provides", "storage")
RESERVED = ("site", "offers", "api")  # addresses under /apps/ that are the site's own
PATH = re.compile(r"(?:[A-Za-z0-9_][A-Za-z0-9_.-]*/){0,8}[A-Za-z0-9_][A-Za-z0-9_.-]{0,120}")
TYPES = {"js": "text/javascript; charset=utf-8", "css": "text/css; charset=utf-8", "json": "application/json", "map": "application/json",
         "svg": "image/svg+xml", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "webp": "image/webp",
         "ico": "image/x-icon", "woff": "font/woff", "woff2": "font/woff2", "ttf": "font/ttf", "wasm": "application/wasm",
         "txt": "text/plain; charset=utf-8", "md": "text/plain; charset=utf-8", "csv": "text/csv; charset=utf-8", "bin": "application/octet-stream"}
READ = ("js", "css", "json", "svg", "txt", "md", "csv", "map")  # shown as text to who looks an app over

FORM = stores.Form("shelf", (stores.Step("0.17.0", "the apps people hand in, their versions and files", (stores.Objects("""
CREATE TABLE IF NOT EXISTS apps (id TEXT PRIMARY KEY, author TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS versions (
  app TEXT NOT NULL REFERENCES apps(id) ON DELETE CASCADE, n INTEGER NOT NULL, state TEXT NOT NULL,
  declaration TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', created REAL NOT NULL, offered REAL,
  decided REAL, decided_by TEXT, why TEXT NOT NULL DEFAULT '', PRIMARY KEY (app, n));
CREATE TABLE IF NOT EXISTS files (
  app TEXT NOT NULL, n INTEGER NOT NULL, path TEXT NOT NULL, sha TEXT NOT NULL, bytes BLOB NOT NULL,
  PRIMARY KEY (app, n, path), FOREIGN KEY (app, n) REFERENCES versions(app, n) ON DELETE CASCADE);
"""),)),))

DRAFT, OFFERED, ON, KEPT, REFUSED, OVER = "draft", "offered", "on", "kept", "refused", "over"  # OVER: another took its place


class ShelfError(ApiError):
    def __init__(self, message: str, status: int = 400, code: str = "invalid"):
        super().__init__(status, code, message)


def kind_of(path: str) -> str:
    return path.rsplit(".", 1)[-1].lower() if "." in path else ""


# ── what an app asks for, read from its code ─────────────────────────────

_WORDS = re.compile(r"""(["'`])(https?://[^\s"'`<>\\]{3,200}|wss?://[^\s"'`<>\\]{3,200}|/[a-z][a-z0-9_-]*/[^\s"'`<>\\]{0,160})\1?""")
_RUNS = re.compile(r"\beval\s*\(|\bnew\s+Function\s*\(|\bimportScripts\s*\(")
_NAMES = ("http://www.w3.org/", "https://www.w3.org/")  # names of a vocabulary, not places


def asks(files: dict[str, bytes], own: str, site: Site) -> dict[str, Any]:
    """What the code of an app names: the site's APIs, by the app each is; the places outside; whether it runs text as
    code. It is what is written there, not a proof: an address put together from pieces is not seen, and that is said."""
    apis = sorted(((r.path, a.id) for a in site.apps for r in a.routes if r.auth == "site" and not r.page and r.match != "regex"
                   and "alias" not in r.nginx), key=lambda x: -len(x[0]))
    inside: dict[str, str] = {}
    outside, runs = set(), []
    for path, data in sorted(files.items()):
        if kind_of(path) not in ("js", "json", "svg"):
            continue
        text = data.decode(errors="replace")
        if _RUNS.search(text):
            runs.append(path)
        for m in _WORDS.finditer(text):
            at = m[2]
            if at.startswith("/"):
                if not at.startswith((own, "/auth/static/", "/apps/site/shared/")) and (hit := next((x for x in apis if at.startswith(x[0]) and x[0] != "/apps/"), None)):
                    inside[re.split(r"[?#$]", at)[0]] = hit[1]
            elif not at.startswith(_NAMES):
                outside.add(re.split(r"[/?#$]", at.split("://", 1)[1])[0])
    return {"site": [{"path": p, "app": a} for p, a in sorted(inside.items())], "outside": sorted(x for x in outside if x), "runs": runs}


class Shelf:
    """The store, and what it holds as apps of the site. `site`: the installed ones, whose names and addresses are theirs."""

    def __init__(self, path: str, site: Site, facts: Any, lacks: Callable[[str, Path], list[str]] = lambda app, dist: []):
        self._lock = threading.RLock()
        self.db = stores.connect(path, FORM)
        self.db.execute("PRAGMA foreign_keys = ON")
        self.site, self.facts, self.lacks = site, facts, lacks
        self.storage = next((a.storage for a in site.apps if a.id == "site"), None)
        self._on: dict[str, App] | None = None

    # ── what it says ─────────────────────────────────────────────────────

    def app_of(self, text: str) -> App:
        """The app a declaration says, checked as the site's own are and held to what one of the shelf may be."""
        if len(text.encode()) > TOML_MAX:
            raise ShelfError(t("app.toml 이 너무 큽니다."))
        try:
            d = tomllib.loads(text)
        except tomllib.TOMLDecodeError as e:
            raise ShelfError(t("app.toml 을 읽을 수 없습니다: {why}", why=str(e))) from e
        if "@@" in text:
            raise ShelfError(t("app.toml 에 @@ 로 적는 자리표는 설치하는 앱만 씁니다."))
        if more := sorted(set(d) - {*SAYS, *declared.WORDS, *i18n.LANGS}):
            raise ShelfError(t("설치 없이 내는 앱은 {fields} 을(를) 적을 수 없습니다. 서버나 경로가 필요한 앱은 설치해야 합니다.", fields=", ".join(more)))
        name = str(d.get("id", ""))
        if not declared.NAME.match(name):
            raise ShelfError(t("앱의 이름(id)은 영문 소문자로 시작하고 소문자, 숫자, - 로 32자까지입니다."))
        if name in RESERVED or any(a.id == name for a in self.site.apps):
            raise ShelfError(t("{name} 은(는) 사이트의 앱이 쓰는 이름입니다.", name=name), 409, "taken")
        if not isinstance(d.get("module"), str) or d["module"].startswith("/"):
            raise ShelfError(t("module 에 화면을 그리는 파일을 적어 주세요 (app.js)."))
        try:
            limits = {"items": self.storage.items, "size": self.storage.size} if self.storage else {}
            a = one(declared.app_of({**d, "build": "."}, storage=limits, guest=True), self.facts)
        except SiteError as e:
            raise ShelfError(str(e)) from e
        if self.storage and a.storage and (a.storage.items > self.storage.items or a.storage.octets > self.storage.octets):
            raise ShelfError(t("저장소는 사이트가 주는 만큼까지입니다: {items}개, 하나에 {size}.", items=self.storage.items, size=self.storage.size))
        if any(k.groups or k.api for k in a.kinds):
            raise ShelfError(t("kind 에 groups 나 api 를 적을 수 없습니다."))
        return a

    def on(self) -> dict[str, App]:
        """The apps that are on, by their names. One an install has since taken the name of is not: the site's own goes first."""
        with self._lock:
            if self._on is None:
                self._on = {}
                for app, text in self.db.execute("SELECT app, declaration FROM versions WHERE state = ? ORDER BY decided", (ON,)):
                    try:
                        self._on[app] = self.app_of(text)
                    except ShelfError:  # the site's rules have changed since: it stands aside, and its author sees it say so
                        continue
            return self._on

    def _versions(self, app: str) -> list[dict[str, Any]]:
        cur = self.db.execute("SELECT n, state, declaration, note, created, offered, decided, decided_by, why FROM versions WHERE app = ? ORDER BY n DESC", (app,))
        return [dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()]

    def author(self, app: str) -> str | None:
        r = self.db.execute("SELECT author FROM apps WHERE id = ?", (app,)).fetchone()
        return r[0] if r else None

    def _files(self, app: str, n: int) -> dict[str, tuple[str, int]]:
        return {p: (sha, size) for p, sha, size in self.db.execute(
            "SELECT path, sha, octet_length(bytes) FROM files WHERE app = ? AND n = ? ORDER BY path", (app, n))}

    def file(self, app: str, n: int | None, path: str) -> tuple[bytes, str] | None:
        """A file of the version that is on (n: None), or of one of them."""
        with self._lock:
            if n is None and app not in self.on():
                return None
            return self.db.execute("SELECT f.bytes, f.sha FROM files f JOIN versions v ON v.app = f.app AND v.n = f.n WHERE f.app = ? AND f.path = ? AND "
                                   + ("v.state = 'on'" if n is None else "v.n = ?"), (app, path, *([] if n is None else [n]))).fetchone()

    def storage_of(self, app: str, uid: str | None, is_admin: Callable[[str], bool]) -> Any:
        """How much a person may keep in an app of the shelf; of one nobody has taken yet, its author and an administrator."""
        with self._lock:
            if app in self.on():
                return self.on()[app].storage
            whose = self.author(app)
            if uid is None or whose is None or (whose != uid and not is_admin(uid)):
                return None
            try:
                return self.app_of(self._versions(app)[0]["declaration"]).storage
            except (ShelfError, IndexError):
                return None

    def brief(self, app: str, lang: str) -> dict[str, Any]:
        """An app of the shelf in a list: its words as its newest version says them, and where each version is."""
        with self._lock:
            vs = self._versions(app)
            words = {"title": app, "icon": "", "description": ""}
            if vs:
                try:
                    a = self.app_of(vs[0]["declaration"])
                    words = {"title": a.text("title", lang) or app, "icon": a.icon, "description": a.text("description", lang)}
                except ShelfError as e:
                    words["problem"] = e.message
            return {"id": app, "author": self.author(app), **words,
                    "versions": [{k: v[k] for k in ("n", "state", "note", "created", "offered", "decided", "decided_by", "why")} for v in vs]}

    def list(self, uid: str, admin: bool, lang: str) -> list[dict[str, Any]]:
        with self._lock:
            ids = [r[0] for r in self.db.execute("SELECT a.id FROM apps a WHERE ? OR a.author = ? ORDER BY "
                                                 "(SELECT max(created) FROM versions WHERE app = a.id) DESC, a.id", (admin, uid))]
            return [self.brief(x, lang) for x in ids if self._versions(x)]

    def whole(self, app: str, lang: str) -> dict[str, Any]:
        """All there is to look over: the newest version's files against those that are on, what its code asks for."""
        with self._lock:
            out, vs = self.brief(app, lang), self._versions(app)
            new, on = vs[0], next((v for v in vs if v["state"] == ON), None)
            files, had = self._files(app, new["n"]), self._files(app, on["n"]) if on and on is not vs[0] else None
            code = {p: b for p, b in self.db.execute("SELECT path, bytes FROM files WHERE app = ? AND n = ?", (app, new["n"]))}
            changed = {p: "new" if p not in had else "same" if had[p][0] == sha else "changed" for p, (sha, _) in files.items()} if had is not None else {}
            return out | {"declaration": new["declaration"], "before": on["declaration"] if had is not None else None,
                          "files": [{"path": p, "size": size, "text": kind_of(p) in READ, **({"change": changed[p]} if changed else {})} for p, (_, size) in files.items()],
                          "gone": sorted(set(had or ()) - set(files)), "asks": asks(code, f"/apps/{app}/", self.site),
                          "module": self._module(new["declaration"])}

    def _module(self, text: str) -> str:
        try:
            return self.app_of(text).module
        except ShelfError:
            return ""

    # ── handing in ───────────────────────────────────────────────────────

    def draft(self, uid: str, text: str, note: Any) -> dict[str, Any]:
        """A new version, still empty. What this person had not handed in of the app goes: one draft at a time."""
        a = self.app_of(text)
        note = " ".join(str(note or "").split())
        if len(note) > NOTE_MAX:
            raise ShelfError(t("한마디는 {n}자까지입니다.", n=NOTE_MAX))
        now = round(time.time(), 3)
        with self._lock, self.db:
            whose = self.author(a.id)
            if whose not in (None, uid):
                raise ShelfError(t("{name} 은(는) 다른 사람이 낸 앱의 이름입니다.", name=a.id), 409, "taken")
            if whose is None:
                if self.db.execute("SELECT count(*) FROM apps WHERE author = ?", (uid,)).fetchone()[0] >= APPS_MAX:
                    raise ShelfError(t("앱은 한 사람이 {n}개까지 냅니다.", n=APPS_MAX), 409, "too_many")
                self.db.execute("INSERT INTO apps VALUES (?, ?, ?)", (a.id, uid, now))
            self.db.execute("DELETE FROM versions WHERE app = ? AND state = ?", (a.id, DRAFT))
            n = (self.db.execute("SELECT max(n) FROM versions WHERE app = ?", (a.id,)).fetchone()[0] or 0) + 1
            self.db.execute("INSERT INTO versions (app, n, state, declaration, note, created) VALUES (?, ?, ?, ?, ?, ?)", (a.id, n, DRAFT, text, note, now))
        return {"id": a.id, "n": n}

    def _draft(self, app: str) -> int:
        r = self.db.execute("SELECT n FROM versions WHERE app = ? AND state = ?", (app, DRAFT)).fetchone()
        if r is None:
            raise ShelfError(t("올리고 있는 판이 없습니다."), 409, "conflict")
        return r[0]

    def put(self, app: str, path: str, data: bytes) -> None:
        if not PATH.fullmatch(path) or kind_of(path) not in TYPES:
            raise ShelfError(t("받지 않는 파일입니다: {path}", path=path[:120]))
        if len(data) > FILE_MAX:
            raise ShelfError(t("파일 하나는 {n}MB까지입니다.", n=FILE_MAX >> 20), 413, "too_large")
        with self._lock, self.db:
            n = self._draft(app)
            has, size = self.db.execute("SELECT count(*), coalesce(sum(octet_length(bytes)), 0) FROM files WHERE app = ? AND n = ? AND path != ?", (app, n, path)).fetchone()
            if has >= FILES_MAX or size + len(data) > WHOLE_MAX:
                raise ShelfError(t("한 판은 파일 {n}개, 모두 {size}MB까지입니다.", n=FILES_MAX, size=WHOLE_MAX >> 20), 413, "too_large")
            self.db.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?, ?, ?)", (app, n, path, hashlib.sha256(data).hexdigest(), data))

    def offer(self, app: str) -> None:
        """The draft is handed in: it has what its declaration names, and asks the site for nothing it does not have."""
        with self._lock:
            n = self._draft(app)
            text = self.db.execute("SELECT declaration FROM versions WHERE app = ? AND n = ?", (app, n)).fetchone()[0]
            a, own = self.app_of(text), f"/apps/{app}/"
            files = {p: b for p, b in self.db.execute("SELECT path, bytes FROM files WHERE app = ? AND n = ?", (app, n))}
        named = [m.removeprefix(own) for m in (a.module, a.provides, *(w.href for w in a.widgets)) if m.startswith(own)]
        if lost := sorted({x for x in named if x not in files}):
            raise ShelfError(t("app.toml 이 적은 파일이 없습니다: {files}. 앱을 지은 폴더(dist)의 파일이 함께 있어야 합니다.", files=", ".join(lost)))
        with tempfile.TemporaryDirectory() as tmp:
            for p, b in files.items():
                (at := Path(tmp, p)).parent.mkdir(parents=True, exist_ok=True)
                at.write_bytes(b)
            if lost := self.lacks(app, Path(tmp)):
                raise ShelfError(t("사이트에 없는 것을 부릅니다: {names}", names=", ".join(lost[:8])))
        with self._lock, self.db:
            self.db.execute("UPDATE versions SET state = ? WHERE app = ? AND state = ?", (OVER, app, OFFERED))
            self.db.execute("UPDATE versions SET state = ?, offered = ? WHERE app = ? AND n = ?", (OFFERED, round(time.time(), 3), app, n))
            self._sweep(app)

    def _sweep(self, app: str) -> None:
        """The files of versions that nothing leads to any more. What was said of them stays."""
        self.db.execute("DELETE FROM files WHERE app = ? AND n NOT IN (SELECT n FROM versions WHERE app = ? AND state IN (?, ?, ?, ?))",
                        (app, app, DRAFT, OFFERED, ON, KEPT))

    # ── deciding ─────────────────────────────────────────────────────────

    def decide(self, app: str, n: Any, take: bool, by: str, why: Any = "") -> None:
        why = " ".join(str(why or "").split())[:NOTE_MAX]
        if not take and not why:
            raise ShelfError(t("돌려보내는 까닭을 적어 주세요."))
        with self._lock, self.db:
            r = self.db.execute("SELECT declaration FROM versions WHERE app = ? AND n = ? AND state = ?", (app, n, OFFERED)).fetchone()
            if r is None:  # handed in anew, or decided by another, since the page was opened
                raise ShelfError(t("그사이 바뀌었습니다. 다시 열어 확인해 주세요."), 409, "conflict")
            if take:
                self.app_of(r[0])
                self.db.execute("UPDATE versions SET state = ? WHERE app = ? AND state = ?", (OVER, app, KEPT))
                self.db.execute("UPDATE versions SET state = ? WHERE app = ? AND state = ?", (KEPT, app, ON))
            self.db.execute("UPDATE versions SET state = ?, decided = ?, decided_by = ?, why = ? WHERE app = ? AND n = ?",
                            (ON if take else REFUSED, round(time.time(), 3), by, why, app, n))
            self._sweep(app)
            self._on = None

    def back(self, app: str, by: str) -> None:
        """The version before the one that is on, in its place; asked again, that one."""
        with self._lock, self.db:
            kept = self.db.execute("SELECT n FROM versions WHERE app = ? AND state = ?", (app, KEPT)).fetchone()
            if kept is None:
                raise ShelfError(t("남겨 둔 앞의 판이 없습니다."), 409, "conflict")
            self.db.execute("UPDATE versions SET state = ? WHERE app = ? AND state = ?", (KEPT, app, ON))
            self.db.execute("UPDATE versions SET state = ?, decided = ?, decided_by = ? WHERE app = ? AND n = ?", (ON, round(time.time(), 3), by, app, kept[0]))
            self._on = None

    def remove(self, app: str) -> None:
        """Off the shelf, with all its versions. What people keep in its store stays theirs, and is there if it comes back."""
        with self._lock, self.db:
            self.db.execute("DELETE FROM apps WHERE id = ?", (app,))
            self._on = None


def install(app: FastAPI, shelf: Shelf, *, origin: str, who: Callable[[Request], str | None], is_admin: Callable[[str], bool],
            acting: Callable[[Request], str | None] = lambda r: None, groups_of: Callable[[str], set[str]] = lambda uid: set()) -> None:
    """`who`: the person who asks; `acting`: the one a model acts for (portal/acting.py), as far as its token goes. A model has
    what is this person's and nothing an administrator has besides: what is decided here is never decided by one."""
    api = endpoint(origin=origin)

    def user(request: Request, own: str = "", admins: bool = False) -> tuple[str, bool]:
        """Who asks, and whether they administer; `own`: an app only its author and the administrators know of."""
        uid = who(request)
        model = uid is None and not admins and (uid := acting(request)) is not None
        if uid is None:
            raise unauthorized()
        admin = not model and is_admin(uid)
        if admins and not admin:
            raise forbidden(t("관리자만 할 수 있습니다."))
        if own and not (admin and shelf.author(own)) and shelf.author(own) != uid:
            raise missing(t("그런 앱이 없습니다."))
        return uid, admin

    def route(method: str, path: str) -> Callable[..., Any]:
        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            app.router.routes.append(Route(path, api(fn), methods=[method]))
            return fn
        return deco

    def drawn(a: App, at: str = "") -> dict[str, Any]:
        """What the frame mounts of an app (as /auth/api/v1/me says it of the site's own); `at`: the address of one to try."""
        base = f"/apps/{a.id}/"
        return {"app": a.id, "module": a.module.replace(base, base + at, 1), "paths": [base + at] if at else list(a.pages),
                **({"values": dict(a.values)} if a.values else {})}

    @route("GET", f"{API}/shelf")
    async def stands(request: Request) -> Any:
        """What stands on the shelf, in the words of /auth/api/v1/me: the frame reads both and makes no difference."""
        _, admin = user(request)
        lang, on = i18n.current(), await run_in_threadpool(shelf.on)
        waits = shelf.db.execute("SELECT count(*) FROM versions WHERE state = ?", (OFFERED,)).fetchone()[0] if admin else 0
        return {"cards": [card(a, lang) | {"by": shelf.author(a.id)} for a in on.values()], "pages": [drawn(a) for a in on.values()],
                "kinds": {k.name: k.href for a in on.values() for k in a.kinds}, "parts": {a.id: a.provides for a in on.values() if a.provides}, "waits": waits}

    @route("GET", f"{API}/apps")
    async def everything(request: Request) -> Any:
        """Every app there is for this person, installed or of the shelf, and what they handed in: `keeps`, whether it has a
        store of theirs; `things`, the kinds in it a model may reach (portal/things.py), by their names: what one is called, where they are answered, and `only`, when they can but be read."""
        uid, _ = user(request)
        lang = i18n.current()

        def get() -> Any:
            mine = groups_of(uid)
            there = [a for a in shelf.site.apps if a.card and (not a.groups or set(a.groups) & mine)] + list(shelf.on().values())
            return [{"id": a.id, "title": a.text("title", lang) or a.id, "icon": a.icon, "description": a.text("description", lang),
                     "keeps": a.storage is not None, "things": {k.name: {"title": k.text(lang), "api": k.api, **({"only": k.only} if k.only else {})} for k in a.kinds if k.api}, **({"by": by} if (by := shelf.author(a.id)) and a.id in shelf.on() else {})} for a in there]
        return {"apps": await run_in_threadpool(get), "offers": await run_in_threadpool(shelf.list, uid, False, lang), "me": uid}

    @route("GET", f"{API}/offers")
    async def offers(request: Request) -> Any:
        uid, admin = user(request)
        return {"offers": await run_in_threadpool(shelf.list, uid, admin, i18n.current()), "me": uid, "admin": admin,
                "limits": {"file": FILE_MAX, "whole": WHOLE_MAX, "files": FILES_MAX, "types": sorted(TYPES)}}

    @route("POST", f"{API}/offers")
    async def begin(request: Request) -> Any:
        uid, _ = user(request)
        said = await body(request)
        return await run_in_threadpool(shelf.draft, uid, str(said.get("declaration", "")), said.get("note"))

    @route("GET", f"{API}/offers/{{app}}")
    async def look(request: Request) -> Any:
        _, admin = user(request, name := request.path_params["app"])
        out = await run_in_threadpool(shelf.whole, name, i18n.current())
        n = out["versions"][0]["n"]
        return out | {"admin": admin, "try": f"/apps/{name}/~{n}/" if out["module"] and out["versions"][0]["state"] in (DRAFT, OFFERED) else ""}

    @route("PUT", f"{API}/offers/{{app}}/files/{{path:path}}")
    async def put(request: Request) -> Any:
        uid, _ = user(request, name := request.path_params["app"])
        if shelf.author(name) != uid:
            raise forbidden(t("낸 사람만 올릴 수 있습니다."))
        if int(request.headers.get("content-length") or 0) > FILE_MAX:
            raise ShelfError(t("파일 하나는 {n}MB까지입니다.", n=FILE_MAX >> 20), 413, "too_large")
        await run_in_threadpool(shelf.put, name, request.path_params["path"], await request.body())
        return {"ok": True}

    @route("POST", f"{API}/offers/{{app}}/hand-in")
    async def hand_in(request: Request) -> Any:
        uid, _ = user(request, name := request.path_params["app"])
        if shelf.author(name) != uid:
            raise forbidden(t("낸 사람만 올릴 수 있습니다."))
        await run_in_threadpool(shelf.offer, name)
        return {"ok": True}

    @route("DELETE", f"{API}/offers/{{app}}")
    async def remove(request: Request) -> Any:
        user(request, name := request.path_params["app"])
        await run_in_threadpool(shelf.remove, name)
        return {"ok": True}

    @route("GET", f"{API}/offers/{{app}}/files/{{path:path}}")
    async def read(request: Request) -> Any:
        """A file of the newest version, as text to look over: never as what it is."""
        user(request, name := request.path_params["app"])
        n = shelf.db.execute("SELECT max(n) FROM versions WHERE app = ?", (name,)).fetchone()[0]
        got = await run_in_threadpool(shelf.file, name, n or 0, request.path_params["path"])
        if got is None or kind_of(request.path_params["path"]) not in READ:
            raise missing(t("그런 파일이 없습니다."))
        return Response(got[0], media_type="text/plain; charset=utf-8", headers={"Cache-Control": "no-store"})

    @route("POST", f"{API}/decisions/{{app}}")
    async def decide(request: Request) -> Any:
        """Under a path of its own: nginx asks for the password again on a remembered device (web/app.toml, `fresh`)."""
        uid, _ = user(request, name := request.path_params["app"], admins=True)
        said = await body(request)
        if said.get("back"):
            await run_in_threadpool(shelf.back, name, uid)
        else:
            await run_in_threadpool(shelf.decide, name, said.get("n"), said.get("take") is True, uid, said.get("why"))
        return {"ok": True}

    async def serve(request: Request) -> Response:
        """/apps/<id>/…: a file of an app of the shelf, or — what is no file is a page of it — the site's shell, which nginx
        gives. /apps/<id>/~3/…: of a version nobody has taken yet, for its author and the administrators."""
        name, _, path = request.path_params["rest"].partition("/")
        n = None
        if m := re.match(r"~(\d{1,9})(?:/|$)", path):
            n, path = int(m[1]), path[m.end():]
            try:
                user(request, name)
            except ApiError:
                n = -1
        elif who(request) is None:
            return Response(status_code=401)
        got = await run_in_threadpool(shelf.file, name, n, path) if path else None
        if got is None:
            if kind_of(path) in TYPES:  # a module that is not there is said so, or the page would be read as one
                return Response("no such file\n", 404, media_type="text/plain")
            return Response(headers={"X-Accel-Redirect": "/apps/site/index.html", "Cache-Control": "no-cache"})
        if request.headers.get("service-worker"):  # one would stay in the browsers after the app is gone
            return Response("no service worker here\n", 403, media_type="text/plain")
        tag = f'"{got[1][:32]}"'
        head = {"ETag": tag, "Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"}
        if kind_of(path) == "svg":  # opened by its address it is a document of this host: nothing in it runs
            head["Content-Security-Policy"] = "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:"
        if request.headers.get("if-none-match") == tag:
            return Response(status_code=304, headers=head)
        return Response(got[0], media_type=TYPES[kind_of(path)], headers=head)

    app.router.routes.append(Route("/apps/{rest:path}", serve, methods=["GET"]))


