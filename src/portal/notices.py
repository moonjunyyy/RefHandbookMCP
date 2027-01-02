"""What the site tells its people of when they are not here: a notification in the browsers they said (docs/notices.md).

A service says what **stands** now for a person, of one kind: the whole of it, each thing by its id. It does not say what is
new, and it need not remember what it said. Here that is held against what stood before:

    there now, not before   the person is told, in every browser they registered, unless they turned this kind off
    before, and not now     it is settled (answered, done, read): nothing is sent, and a notification of it that is still up
                            goes the next time the site is opened on that device
    both                    nothing: the same thing never rings twice, however often it is said

What kinds there are is the apps' to declare ([notice] of app.toml), and only the service that answers an app speaks of it: it
signs with the key its role has on this host (portal/tokens.py), for one person at a time.

    PUT    /notices/<app>/<kind>                 a service's (portal/voice.py): {standing: [{id, text, href | of, until}]}; nginx
                                                 has no way here

The person's own, behind the sign-in (audience `site`), no model's:

    GET    /apps/site/api/v1/push                the kinds, and which are on; the browsers registered; the key to register with
    PUT    /apps/site/api/v1/push/kinds/<app>/<kind>   {on}
    GET    /apps/site/api/v1/push/standing       what stands now, by kind: a page puts away what is settled
    POST   /apps/site/api/v1/push/devices        {endpoint, keys}: this browser, when its person presses the button
    PUT    /apps/site/api/v1/push/devices/<id>   {endpoint, keys}: the same browser as it is now; 404 once it was taken off
    PATCH  /apps/site/api/v1/push/devices/<id>   {bare}: tell it that there is something, and not what
    DELETE /apps/site/api/v1/push/devices/<id>
    POST   /apps/site/api/v1/push/devices/<id>/try   one to see that it comes

What is said travels through the push service of the browser's maker, encrypted for that browser (portal/webpush.py). A browser
that is gone from there is forgotten here. Kept by the apps' service (portal/apps.py): it has the person's other settings of the
site, and no key or right of anyone's.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import secrets
import threading
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from starlette.routing import Route

from . import i18n, stores, tokens, webpush
from .api import ApiError, answer, bad, body, endpoint, missing, unauthorized
from .devices import label_of
from .facts import Facts
from .i18n import t
from .site import App, Notice, Site, speaker
from .voice import SPEAKS, STANDS_MAX

log = logging.getLogger(__name__)

API = "/apps/site/api/v1/push"
DEVICES_MAX = 20          # one person's: of more, the one not seen for longest goes
EACH_MAX = 5              # notifications at once of a kind whose things have one each: of more, the last says how many
TEXT_MAX = 400            # letters shown: a lock screen has room for fewer
KEEP = 24 * 3600          # seconds a push service holds one for a device that is off: less when it is over before
TRIES = 3
LATER_MAX = 30.0          # seconds to the next try, whatever the push service says
ID = re.compile(r"[\x21-\x7e]{1,80}")  # as it goes to a browser; another is kept by its digest
ID_MAX = 1000

FORM = stores.Form("push", (stores.Step("0.43.0", "the browsers people are told in, what they turned off, and what stands", (stores.Objects("""
CREATE TABLE IF NOT EXISTS devices (id TEXT PRIMARY KEY, uid TEXT NOT NULL, endpoint TEXT NOT NULL UNIQUE, p256dh TEXT NOT NULL,
                                    auth TEXT NOT NULL, label TEXT NOT NULL, lang TEXT NOT NULL, bare INTEGER NOT NULL DEFAULT 0,
                                    created REAL NOT NULL, seen REAL NOT NULL, told REAL, failed TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS devices_uid ON devices(uid);
CREATE TABLE IF NOT EXISTS choices (uid TEXT NOT NULL, app TEXT NOT NULL, kind TEXT NOT NULL, say INTEGER NOT NULL, at REAL NOT NULL,
                                    PRIMARY KEY (uid, app, kind));
CREATE TABLE IF NOT EXISTS standing (uid TEXT NOT NULL, app TEXT NOT NULL, kind TEXT NOT NULL, id TEXT NOT NULL, since REAL NOT NULL,
                                     PRIMARY KEY (uid, app, kind, id));
"""),)),))


def opened(path: str) -> Any:
    db = stores.connect(path, FORM)
    db.row_factory = _row
    return db


def _id(x: Any) -> str:
    """What a thing is known by here: its service's id, or where that is long or not plain (a phone names its events itself), a
    digest of it. '' where there is none."""
    i = str(x.get("id") or "") if isinstance(x, dict) else ""
    return i if ID.fullmatch(i) else "~" + hashlib.sha256(i.encode("utf-8", "replace")).hexdigest()[:32] if 0 < len(i) <= ID_MAX else ""


def _said(text: Any, lang: str) -> str:
    """A text as it is, or by language: {ko: …, en: …}."""
    if isinstance(text, dict):
        text = text.get(lang) or text.get(i18n.DEFAULT) or next(iter(text.values()), "")
    text = " ".join(str(text or "").split())
    return text if len(text) <= TEXT_MAX else text[: TEXT_MAX - 1].rstrip() + "…"


class Notices:
    def __init__(self, path: str, site: Site, *, origin: str, title: str, vapid: webpush.Vapid, hosts: tuple[str, ...],
                 groups_of: Callable[[str], set[str]], transport: webpush.Transport = webpush.post, background: bool = True):
        self._lock = threading.RLock()
        self.db = opened(path)
        self.site, self.origin, self.title, self.vapid, self.hosts = site, origin.rstrip("/"), title, vapid, hosts
        self.groups_of, self.transport = groups_of, transport
        self._pool = ThreadPoolExecutor(4, thread_name_prefix="push") if background else None
        self._over = threading.Event()

    # ── the kinds ──

    def kinds(self, uid: str) -> list[tuple[App, Notice]]:
        mine = self.groups_of(uid)
        return [(a, n) for a in self.site.apps for n in a.notices if not a.groups or set(a.groups) & mine]

    def kind(self, app: str, name: str) -> tuple[App, Notice]:
        for a in self.site.apps:
            for n in a.notices:
                if (a.id, n.name) == (app, name):
                    return a, n
        raise missing("no such kind of notice")

    def off(self, uid: str) -> set[tuple[str, str]]:
        with self._lock:
            return {(r["app"], r["kind"]) for r in self.db.execute("SELECT app, kind FROM choices WHERE uid = ? AND say = 0", (uid,))}

    def choose(self, uid: str, app: str, kind: str, on: bool) -> None:
        self.kind(app, kind)
        with self._lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO choices VALUES (?, ?, ?, ?, ?)", (uid, app, kind, int(on), time.time()))

    # ── the browsers ──

    def devices(self, uid: str) -> list[dict[str, Any]]:
        with self._lock:
            return self.db.execute("SELECT * FROM devices WHERE uid = ? ORDER BY created", (uid,)).fetchall()

    def device(self, uid: str, did: str) -> dict[str, Any]:
        with self._lock:
            row = self.db.execute("SELECT * FROM devices WHERE id = ? AND uid = ?", (did, uid)).fetchone()
        if row is None:
            raise missing(t("등록된 기기가 아닙니다."))
        return row

    def _browser(self, said: dict[str, Any]) -> webpush.Browser:
        keys = said.get("keys") if isinstance(said.get("keys"), dict) else {}
        b = webpush.Browser(str(said.get("endpoint", "")), str(keys.get("p256dh", "")), str(keys.get("auth", "")))
        if not webpush.allowed(b.endpoint, self.hosts):
            raise bad(t("이 브라우저의 알림을 나르는 곳({host})은 이 사이트가 쓰기로 한 곳이 아닙니다.", host=b.endpoint.split("/")[2][:100] if b.endpoint.count("/") > 2 else "?"), "push_host")
        try:
            b.keys()
        except webpush.PushError as e:
            raise bad(str(e)) from e
        return b

    def register(self, uid: str, said: dict[str, Any], label: str, lang: str) -> str:
        """This browser, for this person: one it was another's before is theirs no more."""
        b, now = self._browser(said), time.time()
        with self._lock, self.db:
            had = self.db.execute("SELECT id, uid FROM devices WHERE endpoint = ?", (b.endpoint,)).fetchone()
            if had and had["uid"] == uid:
                self.db.execute("UPDATE devices SET p256dh = ?, auth = ?, label = ?, lang = ?, seen = ?, failed = '' WHERE id = ?",
                                (b.p256dh, b.auth, label, lang, now, had["id"]))
                return had["id"]
            self.db.execute("DELETE FROM devices WHERE endpoint = ?", (b.endpoint,))
            did = "p" + secrets.token_hex(8)
            self.db.execute("INSERT INTO devices (id, uid, endpoint, p256dh, auth, label, lang, created, seen) VALUES (?,?,?,?,?,?,?,?,?)",
                            (did, uid, b.endpoint, b.p256dh, b.auth, label, lang, now, now))
            self.db.execute("DELETE FROM devices WHERE uid = ? AND id NOT IN (SELECT id FROM devices WHERE uid = ? ORDER BY seen DESC LIMIT ?)",
                            (uid, uid, DEVICES_MAX))
        return did

    def refresh(self, uid: str, did: str, said: dict[str, Any], label: str, lang: str) -> None:
        """A browser that is registered, as it is now: its address may have changed, and its language."""
        self.device(uid, did)
        b = self._browser(said)
        with self._lock, self.db:
            self.db.execute("DELETE FROM devices WHERE endpoint = ? AND id != ?", (b.endpoint, did))
            self.db.execute("UPDATE devices SET endpoint = ?, p256dh = ?, auth = ?, label = ?, lang = ?, seen = ? WHERE id = ?",
                            (b.endpoint, b.p256dh, b.auth, label, lang, time.time(), did))

    def bare(self, uid: str, did: str, on: bool) -> None:
        self.device(uid, did)
        with self._lock, self.db:
            self.db.execute("UPDATE devices SET bare = ? WHERE id = ?", (int(on), did))

    def remove(self, uid: str, did: str) -> None:
        self.device(uid, did)
        with self._lock, self.db:
            self.db.execute("DELETE FROM devices WHERE id = ?", (did,))

    # ── what stands ──

    def standing(self, uid: str) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        with self._lock:
            for r in self.db.execute("SELECT app, kind, id FROM standing WHERE uid = ? ORDER BY since", (uid,)):
                out.setdefault(f"{r['app']}.{r['kind']}", []).append(r["id"])
        return out

    def say(self, uid: str, app: str, kind: str, standing: Iterable[dict[str, Any]]) -> dict[str, int]:
        """All that stands now of a kind for a person, the one to be shown first before the others. What was not there is told."""
        a, n = self.kind(app, kind)
        now, things = time.time(), {}
        for x in standing:
            if not (i := _id(x)) or not (href := self._opens(x, n)).startswith("/") or href.startswith("//"):
                raise bad("standing: things with an id, a text and, if it is another than the kind's, the page one opens (/…) or the thing it is of (<kind>:<id>)")
            until = x.get("until")
            things[i] = {"text": x.get("text"), "href": href, "until": float(until) if isinstance(until, (int, float)) else now + KEEP}
        if len(things) > STANDS_MAX:
            raise bad(f"at most {STANDS_MAX} things of a kind")
        with self._lock, self.db:
            had = {r["id"] for r in self.db.execute("SELECT id FROM standing WHERE uid = ? AND app = ? AND kind = ?", (uid, app, kind))}
            self.db.executemany("DELETE FROM standing WHERE uid = ? AND app = ? AND kind = ? AND id = ?", [(uid, app, kind, i) for i in had - set(things)])
            new = [i for i in things if i not in had]
            self.db.executemany("INSERT INTO standing VALUES (?, ?, ?, ?, ?)", [(uid, app, kind, i, now) for i in new])
        if not new or (app, kind) in self.off(uid) or not any(k == (a, n) for k in self.kinds(uid)):
            return {"new": len(new), "told": 0}
        to, of = self.devices(uid), f"{app}.{kind}"
        last = EACH_MAX - 1 if len(new) > EACH_MAX else len(new) - 1
        told = [(f"{of}.{i}", [i]) for i in new[:last]] + [(f"{of}.{new[last]}", new[last:])] if n.each else [(of, new)]
        for tag, ids in told:
            some = [(i, things[i]) for i in ids]
            keep = max(60, min(KEEP, int(max(x["until"] for _, x in some) - now)))
            for d in to:
                self._hand_over(d, lambda d, some=some, tag=tag: self._message(a, n, some, tag, d["lang"], bool(d["bare"])), tag, keep)
        return {"new": len(new), "told": len(to)}

    def _opens(self, x: dict[str, Any], n: Notice) -> str:
        """The page a thing opens: the one it says; that of the thing it is of, as the app it is in declares ([kind]); the kind's."""
        name, _, one = str(x.get("of") or "").partition(":")
        where = next((k.href for a in self.site.apps for k in a.kinds if k.name == name), "") if one else ""
        return str(x.get("href") or "") or where.replace("{id}", quote(one, safe="")) or n.href

    def _message(self, a: App, n: Notice, new: list[tuple[str, dict[str, Any]]], tag: str, lang: str, bare: bool) -> dict[str, Any]:
        """One notification for these: it takes the place of the one with its tag."""
        first, more = new[0][1], len(new) - 1
        if bare:
            says = t("{n}건이 있습니다. 눌러서 보세요.", n=len(new))
        else:
            says = _said(first["text"], lang) + (" " + t("그리고 {n}건 더", n=more) if more else "")
        return self._shown(n.text("title", lang), says, n.href if more else first["href"], tag, lang, {"of": f"{a.id}.{n.name}", "ids": [i for i, _ in new[:20]]})

    def _shown(self, title: str, says: str, href: str, tag: str, lang: str, data: dict[str, Any]) -> dict[str, Any]:
        """As Declarative Web Push has it: a browser that knows it shows this by itself, any other by static/push.js."""
        static = f"{self.origin}/auth/static"
        return {"web_push": 8030, "notification": {
            "title": title, "body": says, "navigate": f"{self.origin}{href}", "lang": lang, **({"tag": tag, "renotify": True} if tag else {}),
            "icon": f"{static}/icon-192.png", "badge": f"{static}/badge-96.png", "timestamp": int(time.time() * 1000), "data": data}}

    # ── sending ──

    def _hand_over(self, d: dict[str, Any], what: Callable[[dict[str, Any]], dict[str, Any]], tag: str, keep: int) -> None:
        if self._pool is None:
            self._deliver(d, what, tag, keep)
        else:
            self._pool.submit(self._deliver, d, what, tag, keep)

    def _deliver(self, d: dict[str, Any], what: Callable[[dict[str, Any]], dict[str, Any]], tag: str, keep: int = KEEP, tries: int = TRIES) -> webpush.Answer:
        mark = i18n._current.set(d["lang"] if d["lang"] in i18n.LANGS else i18n.DEFAULT)
        try:
            data = json.dumps(what(d), ensure_ascii=False, separators=(",", ":")).encode()
            topic = webpush.b64u(hashlib.sha256(tag.encode()).digest())[:32] if tag else ""
            to = webpush.Browser(d["endpoint"], d["p256dh"], d["auth"])
            while True:
                tries -= 1
                got = webpush.send(data, to, self.vapid, keep=keep, topic=topic, transport=self.transport)
                if got.ok or got.later is None or tries <= 0 or self._over.wait(min(got.later, LATER_MAX)):
                    break
        except Exception as e:  # noqa: BLE001 — one browser's trouble is its own, and is read beside it
            log.exception("a notice to %s (%s)", d["id"], d["uid"])
            got = webpush.Answer(False, why=f"{type(e).__name__}: {e}"[:200])
        finally:
            i18n._current.reset(mark)
        with self._lock, self.db:
            if got.gone:
                self.db.execute("DELETE FROM devices WHERE id = ? AND endpoint = ?", (d["id"], d["endpoint"]))
            elif got.ok:
                self.db.execute("UPDATE devices SET told = ?, failed = '' WHERE id = ?", (time.time(), d["id"]))
            else:
                log.warning("a notice did not reach %s (%s): %s", d["id"], d["uid"], got.why)
                self.db.execute("UPDATE devices SET failed = ? WHERE id = ?", (got.why, d["id"]))
        return got

    def attempt(self, uid: str, did: str) -> webpush.Answer:
        """One to see that it comes: the answer is the push service's own, at once."""
        d = self.device(uid, did)
        return self._deliver(d, lambda d: self._shown(self.title, t("알림이 이 기기로 옵니다."), "/settings#notices", "", d["lang"], {}), "", tries=1)

    def close(self) -> None:
        self._over.set()
        if self._pool is not None:
            self._pool.shutdown(wait=True, cancel_futures=True)


def _row(cur: Any, r: tuple[Any, ...]) -> dict[str, Any]:
    return {c[0]: v for c, v in zip(cur.description, r)}


def install(app: FastAPI, notices: Notices, *, origin: str, who: Callable[[Request], str | None], f: Facts, key_of: Callable[[str], Any]) -> None:
    """`who`: the person who asks, by the sign-in's token; `key_of`: the public key of a role's service, None where it has none."""
    api = endpoint(origin=origin)

    def user(request: Request) -> str:
        if (uid := who(request)) is None:
            raise unauthorized()
        return uid

    def route(method: str, path: str) -> Callable[..., Any]:
        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            app.router.routes.append(Route(path, api(fn), methods=[method]))
            return fn
        return deco

    def yes(said: dict[str, Any], name: str) -> bool:
        if not isinstance(said.get(name), bool):
            raise bad(f"{name}: true or false")
        return said[name]

    def browser(request: Request) -> tuple[str, str]:
        return label_of(request.headers.get("user-agent", ""))[:80], i18n.current()

    @route("GET", API)
    async def all_of_it(request: Request) -> Any:
        uid, lang = user(request), i18n.current()

        def get() -> Any:
            if not notices.hosts:
                return {"here": False, "kinds": [], "devices": []}
            off = notices.off(uid)
            return {"here": True, "key": notices.vapid.public,
                    "kinds": [{"app": a.id, "kind": n.name, "of": a.text("title", lang), "icon": a.icon, "title": n.text("title", lang),
                               "description": n.text("description", lang), "on": (a.id, n.name) not in off} for a, n in notices.kinds(uid)],
                    "devices": [{k: d[k] for k in ("id", "label", "created", "seen", "told", "failed")} | {"bare": bool(d["bare"])} for d in notices.devices(uid)]}
        return await run_in_threadpool(get)

    @route("GET", f"{API}/standing")
    async def stands(request: Request) -> Any:
        return await run_in_threadpool(notices.standing, user(request))

    @route("PUT", f"{API}/kinds/{{app}}/{{kind}}")
    async def choose(request: Request) -> Any:
        uid, p = user(request), request.path_params
        await run_in_threadpool(notices.choose, uid, p["app"], p["kind"], on := yes(await body(request), "on"))
        return {"on": on}

    @route("POST", f"{API}/devices")
    async def register(request: Request) -> Any:
        uid = user(request)
        return answer({"id": await run_in_threadpool(notices.register, uid, await body(request), *browser(request))}, 201)

    @route("PUT", f"{API}/devices/{{id}}")
    async def refresh(request: Request) -> Any:
        uid = user(request)
        await run_in_threadpool(notices.refresh, uid, request.path_params["id"], await body(request), *browser(request))
        return {"id": request.path_params["id"]}

    @route("PATCH", f"{API}/devices/{{id}}")
    async def change(request: Request) -> Any:
        uid = user(request)
        await run_in_threadpool(notices.bare, uid, request.path_params["id"], on := yes(await body(request), "bare"))
        return {"bare": on}

    @route("DELETE", f"{API}/devices/{{id}}")
    async def remove(request: Request) -> Any:
        await run_in_threadpool(notices.remove, user(request), request.path_params["id"])
        return {"ok": True}

    @route("POST", f"{API}/devices/{{id}}/try")
    async def attempt(request: Request) -> Any:
        got = await run_in_threadpool(notices.attempt, user(request), request.path_params["id"])
        if got.gone:
            raise missing(t("이 기기의 등록이 끊겼습니다. 다시 켜 주세요."))
        if not got.ok:
            raise ApiError(502, "push", t("알림을 나르는 곳이 받지 않았습니다: {why}", why=got.why))
        return {"ok": True}

    @route("PUT", f"{SPEAKS}/{{app}}/{{kind}}")
    async def say(request: Request) -> Any:
        app_id, kind = request.path_params["app"], request.path_params["kind"]
        role = speaker(notices.site, f, app_id)
        key = key_of(role) if role else None
        if key is None:
            raise unauthorized()
        try:
            uid = str(tokens.claims(key, request.headers.get("authorization", "").removeprefix("Bearer "), role, f"{origin}{SPEAKS}")["sub"])
        except tokens.TokenError as e:
            raise unauthorized() from e
        said = (await body(request)).get("standing")
        if not isinstance(said, list):
            raise bad("standing: a list")
        return await run_in_threadpool(notices.say, uid, app_id, kind, said)
