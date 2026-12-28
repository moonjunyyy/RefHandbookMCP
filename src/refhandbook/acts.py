"""What a model does in the site's apps for its person: reading, writing and removing there, and what waits for their word
(docs/apps.md, "모델이 앱을 다루는 길").

An act is one deed in one app, said as data, so that it can be shown before it is done and done later just as it was shown:

    {kind: app,    app: site,   deed: write,  what: app:lablog,        folder, sha, declaration, files, size, note}
    {kind: app,    app: site,   deed: remove, what: app:lablog}
    {kind: store,  app: lablog, deed: write,  what: store:lablog/days, value, rev, before}
    {kind: store,  app: lablog, deed: remove, what: store:lablog/days, rev, before}

Hand carries one out. It has no right of its own: for each it asks the sign-in for a token, in the person's name and for that
deed in that app alone, and whether there is one is what the person chose there (portal/acting.py). Where they asked to be
asked, the act is kept here (Acts) and stands among their approvals; their click brings the browser's own token along, and
that is what the sign-in gives the token for. A model cannot bring it, and neither can this code by itself.

What is shown is what is done: a folder is read again and must be the same bytes, a value must still be the one it stands in
place of. If not, the act fails and says so.

A new kind of thing is a class here (KINDS) that says how it is read and done; the tools, the page and the choice are the same.
No MCP import here.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import threading
import time
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, urlencode

from portal import acting, stores, tokens

from .agents import http
from .store import HandbookError

KEPT = 30 * 86400.0      # how long an act that is over is remembered
WAITS_MAX = 50           # acts of one person that may wait at once
WAITS, DONE, REFUSED, FAILED = "waits", "done", "refused", "failed"
PASSED = ("node_modules",)  # never of a build, and thousands of files
SHOWN = 20_000           # characters of a value a tool or the page shows

FORM = stores.Form("acts", (stores.Step("0.19.0", "what a model asked to do in an app, and what came of it", (stores.Objects("""
CREATE TABLE IF NOT EXISTS acts (id TEXT PRIMARY KEY, uid TEXT NOT NULL, act TEXT NOT NULL, state TEXT NOT NULL,
                                 why TEXT NOT NULL DEFAULT '', asked REAL NOT NULL, decided REAL, said TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS acts_uid ON acts(uid, state);
"""),)),))


class ActError(HandbookError):
    """An act that cannot be done, in words for who asked."""


class Ask(Exception):
    """The person wants to be asked first."""


class Acts:
    """The acts that wait and what came of the others, each person's own."""

    def __init__(self, path: str):
        self._lock = threading.Lock()
        self.db = stores.connect(path, FORM)

    def put(self, uid: str, act: dict[str, Any], why: str = "") -> str:
        now = time.time()
        with self._lock, self.db:
            self.db.execute("DELETE FROM acts WHERE state != ? AND decided < ?", (WAITS, now - KEPT))
            for i, text in self.db.execute("SELECT id, act FROM acts WHERE uid = ? AND state = ?", (uid, WAITS)).fetchall():
                had = json.loads(text)
                if (had["what"], had["deed"]) == (act["what"], act["deed"]):  # asked again: the newer one is what is meant
                    self.db.execute("DELETE FROM acts WHERE id = ?", (i,))
            if self.db.execute("SELECT count(*) FROM acts WHERE uid = ? AND state = ?", (uid, WAITS)).fetchone()[0] >= WAITS_MAX:
                raise ActError(f"{WAITS_MAX} acts wait for this person already: no more until they have decided")
            aid = "act:" + secrets.token_hex(4)
            self.db.execute("INSERT INTO acts (id, uid, act, state, why, asked) VALUES (?, ?, ?, ?, ?, ?)",
                            (aid, uid, json.dumps(act, ensure_ascii=False), WAITS, why, now))
        return aid

    def _rows(self, where: str, args: tuple[Any, ...]) -> list[dict[str, Any]]:
        with self._lock:
            cur = self.db.execute(f"SELECT id, act, state, why, asked, decided, said FROM acts WHERE {where}", args)
            rows = [dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()]
        return [r | {"act": json.loads(r["act"])} for r in rows]

    def waiting(self, uid: str) -> list[dict[str, Any]]:
        return self._rows("uid = ? AND state = ? ORDER BY asked", (uid, WAITS))

    def get(self, uid: str, aid: str) -> dict[str, Any] | None:
        return next(iter(self._rows("uid = ? AND id = ?", (uid, aid))), None)

    def settle(self, uid: str, aid: str, state: str, said: str = "") -> bool:
        """Whether it still waited: of two answers the first one counts."""
        with self._lock, self.db:
            return self.db.execute("UPDATE acts SET state = ?, decided = ?, said = ? WHERE id = ? AND uid = ? AND state = ?",
                                   (state, time.time(), said, aid, uid, WAITS)).rowcount == 1


@dataclass(frozen=True)
class Place:
    """Where the services of this site are, and the key that says it is the handbook that asks."""

    key: Any
    exchange: str  # the sign-in's exchange, on this host
    address: str   # the same by its public name, which a signature is for
    apps: str      # the apps' service (portal/apps.py)
    origin: str    # the site, as a page of it says


class Hand:
    def __init__(self, place: Place, client: http.Client | None = None):
        self.place, self.client = place, client or http.Client(timeout=30, workers=1, direct=True)

    def token(self, uid: str, app: str, deed: str, there: str = "") -> str:
        """For one deed in one app. `there`: the token of the person's browser, when it is they who say so now."""
        p = self.place
        form = {"grant_type": acting.GRANT, "scope": deed, "resource": app, "subject_token_type": acting.JWT, "actor_token_type": acting.JWT,
                "actor_token": tokens.issue(p.key, acting.ACTOR, p.address, uid), "subject_token": there}
        r = self._send("POST", p.exchange, urlencode(form).encode(), {"content-type": "application/x-www-form-urlencoded"})
        d = r.json() if r.content[:1] == b"{" else {}
        if r.status_code == 200:
            return d["access_token"]
        if d.get("error") == "interaction_required":
            raise Ask
        if d.get("error") == "access_denied":
            raise ActError(f"REFUSED: the person does not let a model {deed} in {app}. It is theirs to change, on {p.origin}/approvals/apps; "
                           "nothing was done. Do not work around it, and go on with what does not need it.")
        raise ActError(f"the sign-in gave no token ({d.get('error', r.status_code)}: {d.get('error_description', '')})")

    def call(self, uid: str, app: str, deed: str, method: str, path: str, data: Any = None, there: str = "",
             headers: dict[str, str] | None = None, token: str = "") -> http.Response:
        raw = data if isinstance(data, bytes) else None if data is None else json.dumps(data, ensure_ascii=False).encode()
        h = {"x-auth-token": token or self.token(uid, app, deed, there), "x-requested-with": "fetch", "accept-language": "en",
             "content-type": "application/octet-stream" if isinstance(data, bytes) else "application/json", **(headers or {})}
        return self._send(method, self.place.apps + path, raw, h)

    def _send(self, method: str, url: str, raw: bytes | None, headers: dict[str, str]) -> http.Response:
        try:
            return self.client._send(method, url, raw, headers)
        except http.HttpError as e:
            raise ActError(f"the site's service did not answer: {e}") from e


def _said(r: http.Response) -> str:
    """Why a service said no, in its words."""
    try:
        e = r.json().get("error")
        return e["message"] if isinstance(e, dict) else str(e)
    except (ValueError, AttributeError, KeyError):
        return f"HTTP {r.status_code}"


def _ok(r: http.Response) -> http.Response:
    if r.status_code >= 400:
        raise ActError(_said(r))
    return r


# ── the kinds ────────────────────────────────────────────────────────────

SHELF = "/apps/site/api/v1"
SITE = acting.ANYTHING_ELSE  # the list of apps itself: whom a person lets hand one in


@dataclass
class Build:
    declaration: str
    files: dict[str, bytes]
    sha: str

    @property
    def size(self) -> int:
        return sum(map(len, self.files.values()))


def build_of(files: Any, folder: str) -> Build:
    """An app's folder in the sandbox: its app.toml, and the files of the folder it says is its build — as the page that hands
    one in from there gathers it (web/src/lib/build.ts). `files`: the container's files (agents/fs.py FileSystem)."""
    from portal.shelf import FILE_MAX, FILES_MAX, WHOLE_MAX

    place, top = files.at(folder)
    join = lambda *parts: "/".join(x for x in parts if x and x != ".")  # noqa: E731

    def read(rel: str) -> bytes:
        f, size = place.open_file(rel)
        with f:
            if size > FILE_MAX:
                raise ActError(f"{rel}: {size} bytes; a file is at most {FILE_MAX}")
            return f.read()

    try:
        declaration = read(join(top, "app.toml")).decode()
        named = tomllib.loads(declaration).get("build", "")
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        raise ActError(f"{folder}/app.toml: {e}") from e
    base = join(top, str(named).strip("/").removeprefix("./"))
    out: dict[str, bytes] = {}

    def walk(rel: str, under: str) -> None:
        for name, kind, _, _ in place.entries(rel or "."):
            to = join(under, name)
            if name.startswith(".") or name in PASSED:
                continue
            if kind == "dir":
                walk(join(rel, name), to)
            elif kind == "file" and to != "app.toml" and not name.endswith((".map", ".html")):
                out[to] = read(join(rel, name))
                if len(out) > FILES_MAX or sum(map(len, out.values())) > WHOLE_MAX:
                    raise ActError(f"{folder}: more than {FILES_MAX} files or {WHOLE_MAX >> 20} MB; is {base!r} the build, not the sources?")

    walk(base, "")
    if not out:
        raise ActError(f"{folder}: nothing is built in {base or '.'}: build the app first")
    h = hashlib.sha256(declaration.encode())
    for p in sorted(out):
        h.update(f"\0{p}\0{len(out[p])}\0".encode() + out[p])
    return Build(declaration, out, h.hexdigest())


class Apps:
    """app: the apps of the site. Reading lists them; writing hands one in, for an administrator to take; removing takes back
    one the person handed in."""

    name = "app"

    def read(self, hand: Hand, uid: str, rest: str) -> str:
        d = _ok(hand.call(uid, SITE, "read", "GET", f"{SHELF}/apps")).json()
        if rest:
            o = next((o for o in d["offers"] if o["id"] == rest), None)
            a = next((a for a in d["apps"] if a["id"] == rest), None)
            if o is None and a is None:
                raise ActError(f"there is no app {rest!r} here; app_read('app') lists them")
            out = [self._line(a)] if a else []
            return "\n".join(out + ([f"handed in by this person, {len(o['versions'])} version(s), newest first:", *map(self._version, o["versions"])] if o else []))
        out = [f"{len(d['apps'])} apps on this site for {d['me']} (store: keeps values of each person's, app_read('store:<id>')):", *map(self._line, d["apps"])]
        mine = [f"  {o['id']}: {o['versions'][0]['state']}" + (f" — {o['versions'][0]['why']}" if o["versions"][0].get("why") else "") for o in d["offers"]]
        return "\n".join(out + (["handed in by this person:", *mine] if mine else []))

    @staticmethod
    def _line(a: dict[str, Any]) -> str:
        return f"  {a['id']}: {a['title']}" + (f" — {a['description']}" if a["description"] else "") + (" [store]" if a["keeps"] else "") + (f" [handed in by {a['by']}]" if a.get("by") else "")

    @staticmethod
    def _version(v: dict[str, Any]) -> str:
        return f"  {v['n']}: {v['state']}" + (f" ({v['why']})" if v.get("why") else "")

    def plan(self, hand: Hand, uid: str, rest: str, *, value: Any, folder: str, rev: str, remove: bool, files: Callable[[], Any]) -> dict[str, Any]:
        if remove:
            if not rest:
                raise ActError("say which: app:<id>")
            return {"kind": self.name, "app": SITE, "deed": "remove", "what": f"app:{rest}", "title": rest}
        if value is not None or not folder:
            raise ActError("an app is handed in from the folder it was built in: folder='/work/<app>', where its app.toml is (card sys-site-app)")
        b = build_of(files(), folder)
        d = tomllib.loads(b.declaration)
        app = str(d.get("id", ""))
        if rest and rest != app:
            raise ActError(f"{folder}/app.toml says id = {app!r}, not {rest!r}")
        return {"kind": self.name, "app": SITE, "deed": "write", "what": f"app:{app}", "title": str((d.get("ko") or d.get("en") or d).get("title", app)), "folder": folder,
                "sha": b.sha, "declaration": b.declaration, "files": len(b.files), "size": b.size}

    def do(self, hand: Hand, uid: str, act: dict[str, Any], there: str, files: Callable[[], Any]) -> str:
        app = act["what"].partition(":")[2]
        at = f"{SHELF}/offers/{quote(app, safe='')}"
        if act["deed"] == "remove":
            _ok(hand.call(uid, SITE, "remove", "DELETE", at, there=there))
            return f"app:{app} is taken back"
        b = build_of(files(), act["folder"])
        if b.sha != act["sha"]:
            raise ActError(f"{act['folder']} has changed since this was asked: ask again")
        token = hand.token(uid, SITE, "write", there)  # one for all of it: a folder goes in many requests
        n = _ok(hand.call(uid, SITE, "write", "POST", f"{SHELF}/offers", {"declaration": b.declaration, "note": act.get("note", "")}, token=token)).json()["n"]
        for path, data in b.files.items():
            _ok(hand.call(uid, SITE, "write", "PUT", f"{at}/files/{quote(path)}", data, token=token))
        _ok(hand.call(uid, SITE, "write", "POST", f"{at}/hand-in", {}, token=token))
        return (f"app:{app} is handed in, version {n}. It stands for everyone once an administrator takes it; until then the person tries it at "
                f"{hand.place.origin}/apps/{app}/~{n}/, and it is looked over at {hand.place.origin}/apps/offers/{app}")


class Store:
    """store:<app>/<key>: the values an app keeps for the person."""

    name = "store"

    @staticmethod
    def _of(rest: str) -> tuple[str, str]:
        app, _, key = rest.partition("/")
        if not app:
            raise ActError("say which app: store:<app>, or store:<app>/<key>")
        return app, key

    def _value(self, hand: Hand, uid: str, app: str, key: str) -> tuple[Any, str]:
        r = hand.call(uid, app, "read", "GET", f"/apps/{quote(app, safe='')}/api/store/{quote(key, safe='')}")
        if r.status_code == 404 and _said(r) == "no such key":
            return None, ""
        return _ok(r).json(), r.headers.get("etag", "").strip('"')

    def read(self, hand: Hand, uid: str, rest: str) -> str:
        app, key = self._of(rest)
        if not key:
            keys = _ok(hand.call(uid, app, "read", "GET", f"/apps/{quote(app, safe='')}/api/store")).json()["keys"]
            return "\n".join([f"store:{app}: {len(keys)} value(s)", *(f"  store:{app}/{k['key']} ({k['size']} bytes)" for k in keys)])
        value, rev = self._value(hand, uid, app, key)
        if not rev:
            raise ActError(f"store:{app}/{key}: nothing is kept under that name")
        text = json.dumps(value, ensure_ascii=False, indent=1)
        return f"rev {rev}\n{text[:SHOWN]}" + (f"\n… {len(text) - SHOWN} more characters" if len(text) > SHOWN else "")

    def plan(self, hand: Hand, uid: str, rest: str, *, value: Any, folder: str, rev: str, remove: bool, files: Callable[[], Any]) -> dict[str, Any]:
        app, key = self._of(rest)
        if not key or folder or (value is None and not remove):
            raise ActError("a value is written under a key: app_write('store:<app>/<key>', value=…, rev=<the one read>)")
        before, now = self._value(hand, uid, app, key)
        if now != rev:
            raise ActError(f"store:{app}/{key}: " + (f"it is there already: read it, and write with the rev it has ({now})" if not rev else
                                                    "nothing is kept there any more" if not now else f"it has changed since you read it: its rev is {now}"))
        if remove and not now:
            raise ActError(f"store:{app}/{key}: nothing is kept under that name")
        return {"kind": self.name, "app": app, "deed": "remove" if remove else "write", "what": f"store:{app}/{key}", "rev": now, "before": before,
                **({} if remove else {"value": value})}

    def do(self, hand: Hand, uid: str, act: dict[str, Any], there: str, files: Callable[[], Any]) -> str:
        app, key = self._of(act["what"].partition(":")[2])
        at = f"/apps/{quote(app, safe='')}/api/store/{quote(key, safe='')}"
        only = {"if-match": f'"{act["rev"]}"'} if act["rev"] else {"if-none-match": "*"}
        r = hand.call(uid, app, act["deed"], "DELETE" if act["deed"] == "remove" else "PUT", at, act.get("value"), there=there, headers=only)
        if r.status_code == 412:
            raise ActError(f"{act['what']} has changed since this was asked: read it again")
        rev = _ok(r).headers.get("etag", "").strip('"')
        return f"{act['what']} is " + ("removed" if act["deed"] == "remove" else f"written: rev {rev}")


KINDS: dict[str, Any] = {k.name: k for k in (Apps(), Store())}
WHAT = re.compile(r"([a-z]+)(?::(.+))?", re.S)


def kind_of(what: str) -> tuple[Any, str]:
    m = WHAT.fullmatch((what or "").strip())
    if not m or m[1] not in KINDS:
        raise ActError(f"{what!r}: a thing is <kind>:<name>, the kinds here: {', '.join(KINDS)} (and act:<id>, what waits)")
    return KINDS[m[1]], m[2] or ""
