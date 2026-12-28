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
path: a token for one app does not open another app's data. An app that people handed in and that stands without an install
(portal/shelf.py) keeps its people's things here too; its token is the site's own, as nginx was told of no such app. What people write for anyone to read is served from here too, on a
host of its own (portal/blog.py). A write must say `Content-Type:
application/json`, which a cross-site form cannot send and a cross-site script cannot send without a
CORS preflight this service never answers.
"""
import json
import re
import threading
import time
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from . import blog, i18n, membership, shelf, stores, tokens
from . import site as site_mod
from .config import Settings
from .facts import SIGNIN, facts
from .security import SecurityHeadersMiddleware

SITE = "site"  # the shell's app: whom the tokens of what is under /apps/ and was not installed are for (web/app.toml)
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

    def put(self, app: str, uid: str, key: str, value: str, items: int) -> bool:
        """False when the user already has `items` other keys in this app."""
        with self._lock:
            exists = self.db.execute("SELECT 1 FROM store WHERE app=? AND uid=? AND key=?", (app, uid, key)).fetchone()
            if not exists:
                n = self.db.execute("SELECT count(*) FROM store WHERE app=? AND uid=?", (app, uid)).fetchone()[0]
                if n >= items:
                    return False
            self.db.execute("INSERT OR REPLACE INTO store VALUES (?,?,?,?,?)", (app, uid, key, value, time.time()))
        return True

    def delete(self, app: str, uid: str, key: str) -> None:
        with self._lock:
            self.db.execute("DELETE FROM store WHERE app=? AND uid=? AND key=?", (app, uid, key))


def create_app(settings: Settings | None = None, store: Store | None = None, public_key=None, posts: blog.Blog | None = None,
               groups_of=membership.groups_of, offered: shelf.Shelf | None = None) -> FastAPI:
    s = settings or Settings()
    site = s.site()  # read at start: a bad site file stops the service
    apps = {a.id: a.storage for a in site.apps if a.storage}
    public_key = public_key or tokens.load_public_key(s.sso_public_key_file)
    store = store or Store(s.apps_db)
    offered = offered or shelf.Shelf(s.shelf_db, site, facts(s.site_file) if s.site_file else facts(), _lacks(s))

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(SecurityHeadersMiddleware)

    def err(status: int, message: str) -> JSONResponse:
        return JSONResponse({"error": message}, status_code=status)

    def who(request: Request, name: str) -> str | None:
        """The uid, if the token was minted for this very app."""
        token = request.headers.get("x-auth-token", "")
        try:
            return tokens.verify(public_key, token, s.sso_issuer, name) if token else None
        except tokens.TokenError:
            return None

    def room(request: Request, name: str) -> site_mod.Storage | None:
        """How much a person may keep in an app: an installed one, one of the shelf, one its author or an administrator tries."""
        return apps.get(name) or offered.storage_of(name, who(request, SITE), lambda uid: s.admin_group in groups_of(uid))

    def gate(request: Request, name: str, key: str | None = None) -> tuple[str | None, JSONResponse | None]:
        if room(request, name) is None:
            return None, err(404, "no such app")
        uid = who(request, name if name in apps else SITE)
        if uid is None:
            return None, err(401, "sign in first")
        if key is not None and not KEY.match(key):
            return None, err(400, "a key is lowercase letters, digits, _ . - (up to 64)")
        return uid, None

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
        value = store.get(name, uid, key)
        if value is None:
            return err(404, "no such key")
        return Response(value, media_type="application/json")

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
        if not store.put(name, uid, key, value, may.items):
            return err(409, f"at most {may.items} keys per app")
        return Response(status_code=204)

    @app.delete("/apps/{name}/api/store/{key}")
    async def delete(request: Request, name: str, key: str):
        uid, bad = gate(request, name, key)
        if bad:
            return bad
        store.delete(name, uid, key)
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
                     writes=lambda uid: not may or bool(may & groups_of(uid)), is_admin=lambda uid: s.admin_group in groups_of(uid), prefs=prefs)
    # the last of all: what no address above is, under /apps/, is an app of the shelf's
    shelf.install(app, offered, origin=s.sso_issuer, who=lambda r: who(r, SITE), is_admin=lambda uid: s.admin_group in groups_of(uid))
    app.add_middleware(i18n.Language)
    return app


def _lacks(s: Settings):  # noqa: ANN202
    """What the modules of a build ask the site for and it does not have, as the installer asks it (portal/deploy.py)."""
    from . import deploy

    f = facts(s.site_file) if s.site_file else facts()
    return lambda app, dist: deploy._lacks(app, dist, f, Path("/"))
