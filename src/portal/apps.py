"""Each signed-in user's own storage for the site's apps: /apps/<app>/api/, behind the site sign-in.

An app that declares `storage` (its app.toml, docs/apps.md) keeps JSON values here under names
of its choosing, per user, so what someone saves follows their account rather than a browser. How many
and how large they may be is declared too: [storage] of the site file, or the app's own word. The
app's static files are nginx's; only this API is served from here.

    GET    /apps/<app>/api/me            {"uid": ...}
    GET    /apps/<app>/api/store         {"keys": [{"key", "updated", "size"}, ...]}
    GET    /apps/<app>/api/store/<key>   the value (404 if none)
    PUT    /apps/<app>/api/store/<key>   the value (a JSON body); 204
    DELETE /apps/<app>/api/store/<key>   204

nginx mints the token for the app's own audience (its id), and the token must name the app in the
path: a token for one app does not open another app's data. Whom the site tells of something, and in which browsers, is kept and
sent from here too (portal/notices.py). An app that people handed in and that stands without an install
(portal/shelf.py) keeps its people's things here too; its token is the site's own, as nginx was told of no such app. What people write for anyone to read is served from here too, on a
host of its own (portal/blog.py). A write must say `Content-Type:
application/json`, which a cross-site form cannot send and a cross-site script cannot send without a
CORS preflight this service never answers.
"""
import json
import re
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from . import blog, i18n, membership, notices, shelf, stores, tokens, webpush
from . import site as site_mod
from .config import Settings
from .facts import SIGNIN, facts
from .security import SecurityHeadersMiddleware
from .things import DEED

SITE = "site"  # the shell's app: whom the tokens of what is under /apps/ and was not installed are for (web/app.toml)
NEW = "new"  # the rev of a value that is not there yet
KEY = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,63}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS store (
    app     TEXT NOT NULL,
    uid     TEXT NOT NULL,
    key     TEXT NOT NULL,
    value   TEXT NOT NULL,
    updated REAL NOT NULL,
    PRIMARY KEY (app, uid, key)
);
"""
FORM = stores.Form("apps", (stores.Step("0.11.0", "what each app keeps for each person", (stores.Objects(SCHEMA),)),))


class Changed(Exception):
    """The value is not the one that was read: its rev now."""


class Store:
    def __init__(self, path: str):
        self._lock = threading.Lock()
        self.db = stores.connect(path, FORM, isolation_level=None)

    def keys(self, app: str, uid: str) -> list[dict]:
        with self._lock:
            # octet_length: the bytes, read from the row's header; length() would read every value whole to count its letters
            rows = self.db.execute("SELECT key, updated, octet_length(value) FROM store WHERE app=? AND uid=? ORDER BY key",
                                   (app, uid)).fetchall()
        return [{"key": k, "updated": u, "size": n} for k, u, n in rows]

    def get(self, app: str, uid: str, key: str) -> str | None:
        with self._lock:
            row = self.db.execute("SELECT value FROM store WHERE app=? AND uid=? AND key=?", (app, uid, key)).fetchone()
        return row[0] if row else None

    def read(self, app: str, uid: str, key: str) -> tuple[str | None, str]:
        """(the value, its rev: another each time it is written)."""
        with self._lock:
            row = self.db.execute("SELECT value, updated FROM store WHERE app=? AND uid=? AND key=?", (app, uid, key)).fetchone()
        return (row[0], repr(row[1])) if row else (None, "")

    def put(self, app: str, uid: str, key: str, value: str, items: int, read: str | None = None) -> str | None:
        """Its new rev; None when the user already has `items` other keys in this app. `read`: the rev this stands in place
        of (NEW: there is none yet); Changed, with the rev there is, when it is another."""
        with self._lock:
            exists = self.db.execute("SELECT updated FROM store WHERE app=? AND uid=? AND key=?", (app, uid, key)).fetchone()
            there = repr(exists[0]) if exists else NEW
            if read is not None and read != there:
                raise Changed(there)
            if not exists:
                n = self.db.execute("SELECT count(*) FROM store WHERE app=? AND uid=?", (app, uid)).fetchone()[0]
                if n >= items:
                    return None
            now = time.time()
            self.db.execute("INSERT OR REPLACE INTO store VALUES (?,?,?,?,?)", (app, uid, key, value, now))
        return repr(now)

    def delete(self, app: str, uid: str, key: str, read: str | None = None) -> None:
        """`read`: as for put."""
        with self._lock:
            row = self.db.execute("SELECT updated FROM store WHERE app=? AND uid=? AND key=?", (app, uid, key)).fetchone() if read is not None else None
            if read is not None and read != (there := repr(row[0]) if row else NEW):
                raise Changed(there)
            self.db.execute("DELETE FROM store WHERE app=? AND uid=? AND key=?", (app, uid, key))


def create_app(settings: Settings | None = None, store: Store | None = None, public_key=None, posts: blog.Blog | None = None,
               groups_of=membership.groups_of, offered: shelf.Shelf | None = None, told: notices.Notices | None = None, key_of=None) -> FastAPI:
    s = settings or Settings()
    site = s.site()  # read at start: a bad site file stops the service
    apps = {a.id: a.storage for a in site.apps if a.storage}
    public_key = public_key or tokens.load_public_key(s.sso_public_key_file)
    store = store or Store(s.apps_db)
    f = facts(s.site_file) if s.site_file else facts()
    offered = offered or shelf.Shelf(s.shelf_db, site, f, _lacks(s))
    told = told or notices.Notices(s.push_db, site, origin=s.public_url, title=s.site_title, hosts=s.push_hosts, groups_of=groups_of,
                                   vapid=webpush.Vapid(s.push_key_file, s.public_url))

    @asynccontextmanager
    async def life(app: FastAPI):  # noqa: ANN202
        yield
        told.close()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=life)
    app.add_middleware(SecurityHeadersMiddleware)

    def err(status: int, message: str) -> JSONResponse:
        return JSONResponse({"error": message}, status_code=status)

    def who(request: Request, name: str, app: str = "") -> str | None:
        """The uid, if the token was minted for this very audience. `app`: whose things the request is about, where a model
        that acts for the person is answered too (portal/acting.py), as far as its token goes: one deed in that app."""
        token = request.headers.get("x-auth-token", "")
        try:
            return tokens.verify(public_key, token, s.sso_issuer, name, DEED.get(request.method, "") if app else "", app) if token else None
        except tokens.TokenError:
            return None

    def acts(request: Request, name: str) -> bool:
        """Whether it is a model that acts for the person who asks, by a token `who` took."""
        return tokens.deeds(public_key, request.headers.get("x-auth-token", ""), s.sso_issuer, name) is not None

    def room(request: Request, name: str) -> site_mod.Storage | None:
        """How much a person may keep in an app: an installed one, one of the shelf, one its author or an administrator tries."""
        return apps.get(name) or offered.storage_of(name, who(request, SITE, name), lambda uid: s.admin_group in groups_of(uid))

    def gate(request: Request, name: str, key: str | None = None) -> tuple[str | None, JSONResponse | None]:
        if room(request, name) is None:
            return None, err(404, "no such app")
        uid = who(request, name if name in apps else SITE, name)
        if uid is None:
            return None, err(401, "sign in first")
        if key is not None and not KEY.match(key):
            return None, err(400, "a key is lowercase letters, digits, _ . - (up to 64)")
        return uid, None

    def replaces(request: Request, name: str) -> tuple[str | None, JSONResponse | None]:
        """Which value a write stands in place of, by its rev: a page may say it, a model that acts for the person has to."""
        read = NEW if request.headers.get("if-none-match") == "*" else request.headers.get("if-match", "").strip('"') or None
        if read is None and acts(request, name if name in apps else SITE):
            return None, err(428, "say which one it replaces: If-Match with the ETag it was read with, or If-None-Match: * for a new one")
        return read, None

    def changed(e: Changed) -> JSONResponse:
        return JSONResponse({"error": "it has changed since it was read", "rev": e.args[0]}, 412)

    @app.get("/apps/{name}/api/me")
    async def me(request: Request, name: str):
        uid, bad = gate(request, name)
        return bad or {"uid": uid}

    @app.get("/apps/{name}/api/store")
    async def list_keys(request: Request, name: str):
        uid, bad = gate(request, name)
        return bad or {"keys": store.keys(name, uid)}

    @app.get("/apps/{name}/api/store/{key}")
    async def get(request: Request, name: str, key: str):
        uid, bad = gate(request, name, key)
        if bad:
            return bad
        value, rev = store.read(name, uid, key)
        if value is None:
            return err(404, "no such key")
        return Response(value, media_type="application/json", headers={"ETag": f'"{rev}"'})

    @app.put("/apps/{name}/api/store/{key}")
    async def put(request: Request, name: str, key: str):
        uid, bad = gate(request, name, key)
        if bad:
            return bad
        if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
            return err(415, "send application/json")
        may = room(request, name)
        body = await request.body()
        if len(body) > may.octets:
            return err(413, f"a value is at most {may.octets} bytes")
        try:
            value = json.dumps(json.loads(body), ensure_ascii=False, separators=(",", ":"))
        except (ValueError, UnicodeDecodeError):
            return err(400, "the body is not JSON")
        read, bad = replaces(request, name)
        if bad:
            return bad
        try:
            rev = store.put(name, uid, key, value, may.items, read)
        except Changed as e:
            return changed(e)
        if rev is None:
            return err(409, f"at most {may.items} keys per app")
        return Response(status_code=204, headers={"ETag": f'"{rev}"'})

    @app.delete("/apps/{name}/api/store/{key}")
    async def delete(request: Request, name: str, key: str):
        uid, bad = gate(request, name, key)
        if bad:
            return bad
        read, bad = replaces(request, name)
        if bad:
            return bad
        try:
            store.delete(name, uid, key, read)
        except Changed as e:
            return changed(e)
        return Response(status_code=204)

    @app.get("/apps/healthz")
    async def healthz():
        return Response("ok", media_type="text/plain")

    if site.public:  # what people write for anyone to read (portal/blog.py)
        may = set(site.public.groups)

        def prefs(uid: str) -> dict:
            """A person's settings of the site, as the frame keeps them (web/frame/frame.ts)."""
            kept = json.loads(store.get(SITE, uid, "prefs") or "{}")
            return kept if isinstance(kept, dict) else {}

        def stranger(lang: str) -> dict:
            return {"lang": lang, "theme": "auto", "look": site.look_in(lang), "open": site.for_anyone(lang, site.public.host)}

        blog.install(app, posts or blog.Blog(s.blog_db), origin=s.sso_issuer, address=site.address, name=s.site_title, home=f"{s.public_url}/",
                     signin=f"{s.public_url}{SIGNIN}", stranger=stranger, who=lambda r: who(r, site.public.id),
                     writes=lambda uid: not may or bool(may & groups_of(uid)), is_admin=lambda uid: s.admin_group in groups_of(uid), prefs=prefs, contact=s.contact)
    notices.install(app, told, origin=s.sso_issuer, who=lambda r: who(r, SITE), f=f, key_of=key_of or _keys(f))
    # the last of all: what no address above is, under /apps/, is an app of the shelf's
    shelf.install(app, offered, origin=s.sso_issuer, who=lambda r: who(r, SITE), is_admin=lambda uid: s.admin_group in groups_of(uid),
                  acting=lambda r: who(r, SITE, SITE), groups_of=groups_of)
    app.add_middleware(i18n.Language)
    return app


def _keys(f):  # noqa: ANN001, ANN202 — f: portal.facts.Facts
    """The public key of each role that has one on this host, read when it first speaks: the installer may make it while this runs."""
    kept: dict[str, object] = {}

    def of(role: str) -> object | None:
        if role not in kept and (at := Path(f.conf_dir(role)) / f"{role}-public.pem").is_file():
            kept[role] = tokens.load_public_key(str(at))
        return kept.get(role)
    return of


def _lacks(s: Settings):  # noqa: ANN202
    """What the modules of a build ask the site for and it does not have, as the installer asks it (portal/deploy.py)."""
    from . import deploy

    f = facts(s.site_file) if s.site_file else facts()
    return lambda app, dist: deploy._lacks(app, dist, f, Path("/"))
