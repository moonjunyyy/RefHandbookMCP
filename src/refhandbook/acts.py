"""What a model does in the site's apps for its person: reading, writing and removing there, and what waits for their word
(docs/apps.md, "모델이 앱을 다루는 길").

An act is one deed in one app, said as data, so that it can be shown before it is done and done later just as it was shown:

    {kind: app,    app: site,   deed: write,  what: app:lablog,        folder, sha, declaration, files, size, note}
    {kind: app,    app: site,   deed: remove, what: app:lablog}
    {kind: store,  app: lablog, deed: write,  what: store:lablog/days, value, rev, before}
    {kind: store,  app: lablog, deed: remove, what: store:lablog/days, rev, before}
    {kind: task,   app: todo,   deed: write share, what: task:7be2, rev, changes: [{before, after, words, texts}], value: [{…}]}

Hand carries one out. It has no right of its own: for each it asks the sign-in for a token, in the person's name and for that
deed in that app alone, and whether there is one is what the person chose there (portal/acting.py). Where they asked to be
asked, the act is kept here (Acts) and stands among their approvals; their click brings the browser's own token along, and
that is what the sign-in gives the token for. A model cannot bring it, and neither can this code by itself.

What is shown is what is done: a folder is read again and must be the same bytes, a value must still be the one it stands in
place of. If not, the act fails and says so.

`app` and `store` are classes here (KINDS): what every site has. The others are what the site's apps declare (Thing: an event, a
to-do; portal/things.py): one more is a declaration and a service that answers it, and nothing here. The tools, the page and the
choice are the same for all.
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
from difflib import SequenceMatcher
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode

from portal import acting, stores, tokens
from portal import site as site_mod

from .agents import http
from .store import HandbookError

KEPT = 30 * 86400.0      # how long an act that is over is remembered
WAITS_MAX = 50           # acts of one person that may wait at once
WAITS, DONE, REFUSED, FAILED = "waits", "done", "refused", "failed"
PASSED = ("node_modules",)  # never of a build, and thousands of files
SHOWN = 20_000           # characters of one part of what a tool says
LONG = 300               # characters of a text that is read by its lines
AROUND = 2               # lines shown beside one that changes
LINES_MAX = 2000         # of a text's change, that are kept to be shown
ALIKE_MAX = 3000         # lines between a text's first change and its last in which what stays is looked for
ADDS_MAX = 50            # new things in one act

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
                same = had["value"] == act["value"] if act.get("new") and had.get("new") else True  # two new things are two, unless they are one asked for twice
                if (had["what"], had["deed"]) == (act["what"], act["deed"]) and same:  # asked again: the newer one is what is meant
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

    def people(self) -> list[str]:
        with self._lock:
            return [r[0] for r in self.db.execute("SELECT DISTINCT uid FROM acts WHERE state = ?", (WAITS,))]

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
    things: tuple[site_mod.Thing, ...] = ()  # the kinds its apps declare


class Hand:
    def __init__(self, place: Place, client: http.Client | None = None):
        self.place, self.client = place, client or http.Client(timeout=30, workers=1, direct=True)
        self.kinds: dict[str, Any] = KINDS | {x.kind.name: Thing(x) for x in place.things}

    def kind_of(self, what: str) -> tuple[Any, str]:
        """The kind a thing is of, and the rest of what was said: its name there, or `?…`, what is asked of the list."""
        m = WHAT.fullmatch((what or "").strip())
        if not m or m[1] not in self.kinds:
            raise ActError(f"{what!r}: a thing is <kind>:<name>, the kinds here: {', '.join(self.kinds)} (and act:<id>, what waits)")
        return self.kinds[m[1]], m[2] or m[3] or ""

    def token(self, uid: str, app: str, deed: str, there: str = "") -> str:
        """For one deed in one app (`write share`: where others see it). `there`: the token of the person's browser, when it is
        they who say so now."""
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
            raise ActError(f"REFUSED: the person does not let a model {d.get('error_description') or deed} in {app}. It is theirs to change, on {p.origin}/approvals/apps; "
                           "nothing was done. Do not work around it, and go on with what does not need it.")
        raise ActError(f"the sign-in gave no token ({d.get('error', r.status_code)}: {d.get('error_description', '')})")

    def call(self, uid: str, app: str, deed: str, method: str, path: str, data: Any = None, there: str = "",
             headers: dict[str, str] | None = None, token: str = "", at: str = "") -> http.Response:
        """`at`: the service, when it is not the apps' own."""
        raw = data if isinstance(data, bytes) else None if data is None else json.dumps(data, ensure_ascii=False).encode()
        h = {"x-auth-token": token or self.token(uid, app, deed, there), "x-requested-with": "fetch", "accept-language": "en",
             "content-type": "application/octet-stream" if isinstance(data, bytes) else "application/json", **(headers or {})}
        return self._send(method, (at or self.place.apps) + path, raw, h)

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
        out = [f"{len(d['apps'])} apps on this site for {d['me']} ([store]: keeps values of each person's, app_read('store:<id>'); any other [<kind>]: what it has, app_read('<kind>')):", *map(self._line, d["apps"])]
        mine = [f"  {o['id']}: {o['versions'][0]['state']}" + (f" — {o['versions'][0]['why']}" if o["versions"][0].get("why") else "") for o in d["offers"]]
        return "\n".join(out + (["handed in by this person:", *mine] if mine else []))

    @staticmethod
    def _line(a: dict[str, Any]) -> str:
        return f"  {a['id']}: {a['title']}" + (f" — {a['description']}" if a["description"] else "") + (" [store]" if a["keeps"] else "") + "".join(f" [{k}]" for k in a.get("things", {})) + (f" [handed in by {a['by']}]" if a.get("by") else "")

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
        return f"rev {rev}\n{json.dumps(value, ensure_ascii=False, indent=1)}"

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


def by_lines(v: Any) -> bool:
    """Whether a value is a text a person reads by its lines."""
    return isinstance(v, str) and ("\n" in v or len(v) > LONG)


def difference(was: str, now: str) -> dict[str, Any]:
    """What a text's change comes to, for who is shown it: {lines: [[how, line]], more}. `how`: + put in, - taken out, a space for
    one beside them that stays; "@" n: n lines stay and are passed over. No line at all: only the ends of lines change."""
    a, b = was.splitlines(), now.splitlines()
    top = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    end = next((i for i, (x, y) in enumerate(zip(reversed(a[top:]), reversed(b[top:]))) if x != y), min(len(a), len(b)) - top)
    at, to = max(0, top - AROUND), max(0, end - AROUND)  # what is the same at both ends is not looked through
    x, y = a[at:len(a) - to], b[at:len(b) - to]
    out: list[list[Any]] = [["@", at]] if at else []
    seen = 0
    groups = [[("replace", 0, len(x), 0, len(y))]] if max(len(x), len(y)) > ALIKE_MAX else SequenceMatcher(None, x, y).get_grouped_opcodes(AROUND)
    for group in groups if x != y else ():
        if (gap := group[0][1] - seen) > 0:
            out = [["@", at + gap]] if not seen else [*out, ["@", gap]]
        for how, i1, i2, j1, j2 in group:
            out += [[" ", s] for s in x[i1:i2]] if how == "equal" else [*(["-", s] for s in x[i1:i2]), *(["+", s] for s in y[j1:j2])]
        seen = group[-1][2]
    if (rest := to + len(x) - seen) > 0 and x != y:
        out.append(["@", rest])
    out = out if x != y else []
    return {"lines": out[:LINES_MAX], "more": max(0, len(out) - LINES_MAX)}


class Thing:
    """<kind>:<id>: a thing of a kind the site's apps declare. Its service says what one is and answers the five verbs
    (portal/things.py); what a deed on it takes, and what would come of it, it says to a try, which does nothing."""

    def __init__(self, thing: site_mod.Thing):
        self.name, self.thing, self.app = thing.kind.name, thing, thing.app

    def _call(self, hand: Hand, uid: str, deed: str, method: str, rest: str = "", data: Any = None, **more: Any) -> http.Response:
        return _ok(hand.call(uid, self.app, deed, method, self.thing.kind.api + rest, data, at=self.thing.upstream, **more))

    @staticmethod
    def _rev(r: http.Response) -> str:
        return r.headers.get("etag", "").removeprefix("W/").strip('"')

    @staticmethod
    def _line(x: dict[str, Any], names: list[str]) -> str:
        return json.dumps({k: x[k] for k in names if x.get(k) not in (None, "", False, 0, [], {})}, ensure_ascii=False)

    def read(self, hand: Hand, uid: str, rest: str) -> str:
        if rest and not rest.startswith("?"):
            r = self._call(hand, uid, "read", "GET", "/" + quote(rest, safe=""))
            x = r.json()  # a long text as it is written, so that a line of it can be named word for word
            return (f"{self.name}:{rest} rev {self._rev(r)}\n{json.dumps({k: v for k, v in x.items() if not by_lines(v)}, ensure_ascii=False, indent=1)}"
                    + "".join(f"\n--- {k}, {len(v)} characters ---\n{v}" for k, v in x.items() if by_lines(v)))
        d = self._call(hand, uid, "read", "OPTIONS").json()
        asked = dict(parse_qsl(rest[1:]))
        if more := sorted(set(asked) - set(d["asks"])):
            raise ActError(f"{self.name}: a list is not asked by {', '.join(more)}, only by {', '.join(d['asks'])}")
        out = [] if rest else self._said(d)
        if rest or not any(a.get("required") for a in d["asks"].values()):
            found = self._call(hand, uid, "read", "GET", f"?{urlencode(asked)}" if asked else "").json()[d["list"]]
            names = [*d["fields"], *d["shows"]]
            out += [f"{len(found)} {self.name}(s)" + (":" if found else ""), *(f"  {self.name}:{x['id']} {self._line(x, names)}" for x in found)]
        return "\n".join(out)

    def _said(self, d: dict[str, Any]) -> list[str]:
        """What one is, as its service says it."""
        def lines(what: dict[str, Any]) -> list[str]:
            return [f"  {k}{'*' if f.get('required') else ''}: {f['about']}" + ("; when it is made only" if f.get("once") else "; of one that is there only" if f.get("later") else "")
                    + (" (" + " · ".join(f"{c}" + (f" = {w}" if w != c else "") for c, w in f["choices"].items()) + ")" if f.get("choices") else "") for k, f in what.items()]
        ask = "&".join(f"{k}=…" for k, a in d["asks"].items() if a.get("required")) or f"{next(iter(d['asks']), '')}=…"
        return [d["about"], f"A list: app_read('{self.name}?{ask}'), asked by", *lines(d["asks"]),
                f"One, with its rev: app_read('{self.name}:<id>')." + (" Its fields (* a new one has to say):" if d["fields"] else ""), *lines(d["fields"]),
                *(f"  ({k}: {w}; it is read only)" for k, w in d["shows"].items()),
                *(["It is read and nothing else: no app_write takes one."] if self.thing.kind.only else []),
                *(f"As files: {f['name']} is {f['path']} on the host. A container that mounts it to write is the person's leave to work there by commands too." for f in d.get("folders", [])),
                *([] if self.thing.kind.only else [f"app_write('{self.name}', value={{…}}) makes one, or several with a list of them; '{self.name}:<id>' with its rev and the fields that change changes it, with remove takes it out."])]

    def plan(self, hand: Hand, uid: str, rest: str, *, value: Any, folder: str, rev: str, remove: bool, files: Callable[[], Any]) -> dict[str, Any]:
        if self.thing.kind.only:
            raise ActError(f"{self.name}: it is read and nothing else; app_read('{self.name}') says how")
        given = value if isinstance(value, list) and not rest else [value]
        if folder or rest.startswith("?") or (remove and (not rest or value is not None)) or (not remove and not (given and all(isinstance(v, dict) and v for v in given))):
            raise ActError(f"app_write('{self.name}', value={{…}}) makes one (a list of them: several), app_write('{self.name}:<id>', value={{what changes}}, rev=…) "
                           f"changes one, app_write('{self.name}:<id>', remove=True, rev=…) takes it out; app_read('{self.name}') says what its fields are")
        if len(given) > ADDS_MAX:
            raise ActError(f"at most {ADDS_MAX} at a time")
        if rest and not rev:
            raise ActError(f"{self.name}:{rest}: say the rev it was read with (app_read('{self.name}:{rest}'))")
        method, at = ("DELETE" if remove else "PATCH", "/" + quote(rest, safe="")) if rest else ("POST", "")
        tried = [self._call(hand, uid, "read", method, at + "?try=1", None if remove else v, headers={"if-match": f'"{rev}"'} if rest else None).json() for v in given]
        takes = {d for x in tried for d in x["deeds"]}
        for x in tried:  # of a text that is read by its lines, what changes in it is kept to be shown, and not the whole of it twice
            was, now = x["before"] or {}, x["after"] or {}
            long = [k for k in {**was, **now} if by_lines(was.get(k)) or by_lines(now.get(k))]
            x["texts"] = {k: difference(was.get(k) or "", now.get(k) or "") for k in long if was.get(k) != now.get(k)}
            x |= {side: {k: v for k, v in x[side].items() if k not in long} if x[side] is not None else None for side in ("before", "after")}
        return {"kind": self.name, "app": self.app, "deed": " ".join(d for d in acting.DEEDS if d in takes), "what": f"{self.name}:{rest}" if rest else self.name, "rev": rev,
                "changes": [{k: x[k] for k in ("before", "after", "words", "texts")} for x in tried], "value": None if remove else given, **({} if rest else {"new": True})}

    def do(self, hand: Hand, uid: str, act: dict[str, Any], there: str, files: Callable[[], Any]) -> str:
        rest = act["what"].partition(":")[2]
        token = hand.token(uid, self.app, act["deed"], there)  # one for all of it
        if not act.get("new"):
            gone = act["value"] is None
            r = hand.call(uid, self.app, act["deed"], "DELETE" if gone else "PATCH", f"{self.thing.kind.api}/{quote(rest, safe='')}", None if gone else act["value"][0],
                          headers={"if-match": f'"{act["rev"]}"'}, token=token, at=self.thing.upstream)
            if r.status_code == 412:
                raise ActError(f"{act['what']} has changed since this was asked: read it again")
            return f"{act['what']} is " + ("removed" if _ok(r).status_code == 204 else f"changed: rev {self._rev(r)}")
        made: list[str] = []
        for v in act["value"]:
            try:
                made.append(f"{self.name}:{self._call(hand, uid, act['deed'], 'POST', data=v, token=token).json()['id']}")
            except ActError as e:
                raise ActError(f"{e}" + (f" ({len(made)} of {len(act['value'])} are made: {', '.join(made)}; the rest are not)" if made else "")) from e
        return f"made: {', '.join(made)}"

    def shown(self, act: dict[str, Any], lang: str) -> dict[str, Any]:
        """The act in the words of who is asked: of each thing the fields that change, or all that is said of one that comes or
        goes; before and after, each as a person reads it. A field the app has no word for stands under its own name."""
        labels = self.thing.kind.field_words(lang)
        said = lambda x, words, k: words[k] if k in words else labels.get(k, {}).get(str(x[k]), x[k]) if x.get(k) not in (None, "", False, 0, []) else None  # noqa: E731
        out = []
        for i, c in enumerate(act["changes"]):
            was, now, words, texts = c["before"] or {}, c["after"] or {}, c["words"], c.get("texts", {})
            sent = (act["value"] or [{}] * len(act["changes"]))[i]
            names = [*labels, *(k for k in {**sent, **texts} if k not in labels and (k in now or k in texts))]
            rows = [(k, {"text": texts[k]} if k in texts else {"before": said(was, words["before"], k), "after": said(now, words["after"], k)}) for k in names]
            head = next((str(x.get(k)) for x in (was, now) for k in labels if x.get(k)), "")
            out.append({"title": head, "lines": [{"label": labels.get(k, {}).get("label", k), **r} for k, r in rows if "text" in r or r["before"] != r["after"]]})
        return {"thing": self.thing.kind.text(lang), "new": bool(act.get("new")), "changes": out}


KINDS: dict[str, Any] = {k.name: k for k in (Apps(), Store())}
WHAT = re.compile(r"([a-z][a-z0-9.-]*)(?::(.+)|(\?.*))?", re.S)
