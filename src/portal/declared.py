"""What the site's files say, read into the one form portal/site.py checks (docs/apps.md is their guide).

    deploy/site.toml        `apps` (which, in the menu's order), [site] (the host's facts), [source] (where an app
                            comes from, when that is not apps/<id>), [storage] (how much a person may keep in an app), [acting] (what a model may do in them until a person says)
    deploy/look.toml        what the settings page offers over the theme: palettes, corners, fonts, sizes
    <the app>/app.toml      one app, in its own folder: how it is drawn and served, then its words by language

A file is written for the person who reads it: what an app is comes first, each language's words stand together,
and what follows from something else is not said again (one link to an app's own page, the routes of an API, the
fallback of a font). This module fills those in and says what it does not know; whether a value is right is
site.py's to check.

Installed, the same files stand side by side under /etc/<name>: site.toml, look.toml and apps/<id>.toml. An app's
file beside the site file is read before its folder's, so a service needs no code tree to know its apps.

Standard library only: the installer runs before the virtualenv exists.
"""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .i18n import DEFAULT, LANGS

TREE = Path(__file__).resolve().parents[2]  # the code tree: [source] paths start here
APP_FILE = "app.toml"
NAME = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
WORDS = ("title", "description", "about", "menu")
# What a route is, in a word (`as`): the fields it stands for, each still the route's own to say otherwise.
ROUTES = {
    "api": {"limit": "api", "burst": 40, "body": "64k", "signin": False},  # a page's own calls: a 401 is answered as JSON, not sent to the sign-in page
    "form": {"auth": "public", "limit": "login", "burst": 5, "body": "16k"},  # a form for someone with no account yet
    "open": {"auth": "public"},  # no sign-in: public files, or a service that asks for its own key
}
# [acting]: what a model may do in an app until its person says (portal/acting.py): for each deed, the words there are
NO, ASK, YES = "no", "ask", "yes"
DEEDS: dict[str, tuple[str, ...]] = {"read": (NO, YES), "write": (NO, ASK, YES), "remove": (NO, ASK, YES), "share": (NO, ASK, YES)}
KEYS = ("id", "icon", "tags", "groups", "default", "optional", "card", "public", "static", "storage", "requires", "service",
        "upstream", "audience", "module", "pages", "build", "reports", "connect", "link", "route", "widgets", "widget", "ask",
        "kind", "provides", "host", "open", "opens", "values", "notice")
STORAGE = ("items", "size")  # how much a person may keep in an app: how many items, and how large one may be
FALLBACK = {"serif": "serif-fallback", "mono": "mono-fallback"}  # the fonts after a chosen one, by its group; any other: sans-fallback


class SiteError(ValueError):
    pass


@dataclass(frozen=True)
class Source:
    """Where an app comes from: a folder (`path`, from the code tree), or a repository (`git`, at `rev`) the
    installer fetches."""
    path: str = ""
    git: str = ""
    rev: str = ""

    def folder(self, app: str, fetched: str) -> Path:
        """Its folder, from the code tree or absolute; a repository's is under `fetched`."""
        return Path(fetched) / app if self.git else Path(os.path.normpath(self.path or f"apps/{app}"))


def _toml(path: Path) -> dict:
    try:
        return tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as e:
        raise SiteError(f"{path}: {e}") from e


def _only(where: str, d: object, known, what: str = "fields") -> dict:  # noqa: ANN001 — known: a container of names
    if not isinstance(d, dict):
        raise SiteError(f"{where}: a table")
    if bad := sorted(set(d) - set(known)):
        raise SiteError(f"{where}: unknown {what} {bad} (docs/apps.md lists them: {', '.join(known)})")
    return d


def sources(site_file: Path, local: Path | None = None) -> dict[str, Source]:
    """The apps of the site, in order, each with where it comes from; a host's own [source] (site.local.toml) wins."""
    data = _toml(site_file)
    ids, given = data.get("apps", []), dict(data.get("source", {}))
    if not isinstance(ids, list) or not all(isinstance(x, str) and NAME.match(x) for x in ids):
        raise SiteError(f"{site_file}: apps is the list of the apps' ids (lowercase letters, digits and -)")
    if twice := {x for x in ids if ids.count(x) > 1}:
        raise SiteError(f"{site_file}: apps names {sorted(twice)} twice")
    if local and local.exists():
        given |= _toml(local).get("source", {})
    _only(f"{site_file}: [source]", given, ids, "apps")
    out = {}
    for app in ids:
        s = _only(f"{site_file}: source {app}", given.get(app, {}), ("path", "git", "rev"))
        if set(s) not in (set(), {"path"}, {"git", "rev"}) or not all(isinstance(v, str) and v for v in s.values()):
            raise SiteError(f"{site_file}: source {app}: a path, or a git address with the rev to take")
        if any(v.startswith("-") for v in s.values()):  # it is an argument of git's
            raise SiteError(f"{site_file}: source {app}: neither begins with -")
        out[app] = Source(**s)
    return out


def app_file(site_file: Path, app: str, source: Source, fetched: str) -> Path | None:
    """The app's declaration: the installed copy beside the site file, else its folder's; None where there is neither."""
    for p in (site_file.parent / "apps" / f"{app}.toml", TREE / source.folder(app, fetched) / APP_FILE):
        if p.is_file():
            return p
    return None


def look_file(site_file: Path) -> Path:
    return site_file.with_name("look.toml")


def files(site_file: Path, local: Path | None = None, fetched: str = "") -> dict[str, Path]:
    """Every file the site is declared in, by its name beside an installed site file."""
    apps = {f"apps/{app}.toml": app_file(site_file, app, s, fetched) for app, s in sources(site_file, local).items()}
    said = {"site.toml": site_file, "look.toml": look_file(site_file), **apps}
    if local and local.exists():
        said["site.local.toml"] = local
    return {name: p for name, p in said.items() if p and p.is_file()}


def read(site_file: Path, local: Path | None = None, fetched: str = "") -> tuple[dict, dict[str, str]]:
    """({site, look, app: [...]}, {an app that is not where its source says: that place}). An `[[app]]` written in the
    site file itself is one more app, in the same words as an app.toml."""
    data, apps, absent = _toml(site_file), [], {}
    _only(str(site_file), data, ("apps", "site", "source", "storage", "acting", "app"), "tables")
    storage = data.get("storage", {}) | (_toml(local).get("storage", {}) if local and local.exists() else {})
    _only(f"{site_file}: [storage]", storage, STORAGE)
    for app, source in sources(site_file, local).items():
        p = app_file(site_file, app, source, fetched)
        if p is None:
            absent[app] = str(source.folder(app, fetched))
            continue
        d = _toml(p)
        if d.get("id") != app:
            raise SiteError(f"{p}: its id is {d.get('id')!r}, and the site's list calls it {app!r}")
        apps.append(app_of(d, source.folder(app, fetched), storage, guest=source != Source()))
    apps += [app_of(d, storage=storage) for d in data.get("app", [])]
    look = look_file(site_file)
    acting = data.get("acting", {}) | (_toml(local).get("acting", {}) if local and local.exists() else {})
    return {"site": data.get("site", {}), "look": look_of(_toml(look)) if look.exists() else {}, "acting": acting, "app": apps}, absent


# ── an app ───────────────────────────────────────────────────────────────


class _Words:
    """An app's words, by language and by what they name: `[ko]`, `[ko.widget] today = {…}`. What is said of
    something the app does not declare is refused, so a misspelt name is not a missing word."""

    def __init__(self, app: str, d: dict):
        self.app = app
        self.by = {lang: _only(f"app {app}: [{lang}]", d.pop(lang), (*WORDS, "widget", "ask", "link", "connect", "kind", "notice"), "words")
                   for lang in LANGS if lang in d}

    def of(self, kind: str, names) -> None:  # noqa: ANN001 — names: a container of what is declared
        for lang, words in self.by.items():
            _only(f"app {self.app}: [{lang}.{kind}]", words.get(kind, {}), names, "names")

    def one(self, lang: str, kind: str, name: str, fields: tuple[str, ...]) -> dict:
        """What `lang` says of it; a bare text is its first word (a link's label)."""
        said = self.by.get(lang, {}).get(kind, {}).get(name, {})
        said = {fields[0]: said} if isinstance(said, str) else said
        return dict(_only(f"app {self.app}: [{lang}.{kind}] {name}", said, fields, "words"))

    def both(self, kind: str, name: str, fields: tuple[str, ...]) -> tuple[dict, dict]:
        """(the site's own language's, {another language: its}), the second only where it says something."""
        other = {lang: said for lang in self.by if lang != DEFAULT and (said := self.one(lang, kind, name, fields))}
        return self.one(DEFAULT, kind, name, fields), other


def _tables(app: str, d: dict, key: str) -> dict:
    got = d.pop(key, {})
    if not isinstance(got, dict):
        raise SiteError(f"app {app}: {key} is a table by name ([{key}.<name>], docs/apps.md)")
    return got


def app_of(declared: dict, folder: Path | None = None, storage: dict | None = None, guest: bool = False) -> dict:
    """An app.toml in the form site.py checks. `folder`: where the app is, for its build; `storage`: how much a person
    may keep in an app that does not say otherwise; `guest`: it comes from elsewhere ([source]), and its kinds are called
    by its own name first."""
    d = dict(declared)
    app = str(d.get("id", "?"))
    words = _Words(app, d)
    _only(f"app {app}", d, (*KEYS, *WORDS))
    d |= {k: v for k, v in words.by.get(DEFAULT, {}).items() if k in WORDS}
    if tr := {lang: own for lang, said in words.by.items() if lang != DEFAULT and (own := {k: said[k] for k in WORDS if k in said})}:
        d["tr"] = tr
    if service := d.pop("service", ""):  # one of the site's own (facts.ROLES): where it answers, and whom its tokens are for
        d = {"upstream": f"@@upstream:{service}@@", "audience": app} | d
    if "build" in d:  # a build is files the site serves
        d = {"static": True} | d | {"build": str((folder or Path()) / d["build"])}
    if d.get("storage"):
        d["storage"] = _storage(app, d["storage"], storage or {})
    if "values" in d:
        d["values"] = _values(app, d["values"])
    d["link"] = _links(app, d, words)
    d["code"] = _connect(app, d, words)
    d["widget"] = _widgets(app, d, words)
    d["kind"] = _kinds(app, d, f"{app}." if guest else "", words)
    d["notice"] = _notices(app, d, words)
    d["route"] = [_route(app, path, r) for path, r in _tables(app, d, "route").items()]
    return {k: v for k, v in d.items() if v not in ([], "")}


VALUE_NAME = re.compile(r"^[a-z][a-z0-9_]{0,31}$")


def _values(app: str, values: Any) -> dict:
    """[values]: what the app's own module reads by name (its context's `values`, docs/apps.md) — the numbers and words it
    would otherwise write in its code: intervals, how many, whether. A name is lowercase letters, digits and _; a value
    a number, a word or true/false."""
    if not isinstance(values, dict):
        raise SiteError(f"app {app}: [values] is a table of names and values")
    for k, v in values.items():
        if not VALUE_NAME.match(str(k)) or isinstance(v, (dict, list)) or v is None:
            raise SiteError(f"app {app}: value {k!r}: a name of lowercase letters, digits and _, with a number, a word or true/false")
    return dict(values)


def _storage(app: str, own: bool | dict, site: dict) -> dict:
    """`storage = true`: as much as the site says; a table says otherwise for this app. No number is this code's."""
    limits = site | (_only(f"app {app}: storage", own, STORAGE) if own is not True else {})
    if missing := [k for k in STORAGE if k not in limits]:
        raise SiteError(f"app {app}: storage has no {' and no '.join(missing)}: say it in [storage] of the site file, or for this app")
    return limits


def _links(app: str, d: dict, words: _Words) -> list[dict]:
    links = _tables(app, d, "link")
    words.of("link", links)
    if not links and d.get("module") and d.get("pages"):  # an app with a page of its own is opened there, by its name
        return [{"label": d.get("title", ""), "href": d["pages"][0],
                 "tr": {lang: said["title"] for lang, said in d.get("tr", {}).items() if "title" in said}}]
    out = []
    for name, link in links.items():
        link = {"href": link} if isinstance(link, str) else dict(_only(f"app {app}: link {name}", link, ("href", "groups")))
        said, other = words.both("link", name, ("label",))
        if not said:
            raise SiteError(f"app {app}: link {name} has no word in [{DEFAULT}.link]")
        out.append(said | link | {"tr": {lang: x["label"] for lang, x in other.items()}})
    return out


def _kinds(app: str, d: dict, whose: str, words: _Words) -> list[dict]:
    """What of the app's has an address the other apps may ask for by its name: `project = "/projects/{id}"`. The short
    names are the site's own apps'; `entry` of one that comes from elsewhere is `lablog.entry`, so none takes another's.
    One with an `api` is within a model's reach too (portal/things.py), and is called something: what is done to it is
    shown to the person in these words. Of one that is `only = "read"` nothing is, and it needs no word for its fields."""
    kinds = _tables(app, d, "kind")
    words.of("kind", kinds)
    out = []
    for name, k in kinds.items():
        k = {"href": k} if isinstance(k, str) else dict(_only(f"app {app}: kind {name}", k, ("href", "groups", "api", "only")))
        said, other = words.both("kind", name, ("title", "fields"))
        if k.get("api") and not (said.get("title") and (said.get("fields") or k.get("only"))):
            raise SiteError(f"app {app}: kind {name} has an api, and no title and fields in [{DEFAULT}.kind.{name}]")
        out.append({"name": whose + name} | k | said | ({"tr": other} if other else {}))
    return out


def _notices(app: str, d: dict, words: _Words) -> list[dict]:
    """What the app's service tells its person of when they are not here (portal/notices.py): `waits = "/approvals"`, a name and
    the page one opens when the service names no other; `{ href = …, each = true }`: every thing of it is a notification of its own.
    What it is called is what the person turns on and off."""
    notices = _tables(app, d, "notice")
    words.of("notice", notices)
    out = []
    for name, n in notices.items():
        n = {"href": n} if isinstance(n, str) else dict(_only(f"app {app}: notice {name}", n, ("href", "each")))
        said, other = words.both("notice", name, ("title", "description"))
        if not said.get("title"):
            raise SiteError(f"app {app}: notice {name} has no title in [{DEFAULT}.notice]")
        out.append({"name": name} | n | said | ({"tr": other} if other else {}))
    return out


def _connect(app: str, d: dict, words: _Words) -> str | list[dict]:
    """The ways to connect to an app: one address, or one per client with the client's name."""
    ways = d.pop("connect", "")
    words.of("connect", ways if isinstance(ways, dict) else ())
    if not isinstance(ways, dict):
        return ways
    out = []
    for name, value in ways.items():
        said, other = words.both("connect", name, ("label",))
        out.append({"value": value} | said | {"tr": {lang: x["label"] for lang, x in other.items()}})
    return out


def _widgets(app: str, d: dict, words: _Words) -> list[dict]:
    asks, drawn = _tables(app, d, "ask"), d.pop("widgets", "")
    widgets = _tables(app, d, "widget")
    words.of("widget", widgets)
    words.of("ask", asks)
    out, asked = [], set()
    for name, w in widgets.items():
        w = dict(_only(f"app {app}: widget {name}", w, ("size", "module", "was", "ask")))
        said, other = words.both("widget", name, ("title", "description"))
        params = w.pop("ask", [])
        if not isinstance(params, list) or (bad := [x for x in params if x not in asks]):
            raise SiteError(f"app {app}: widget {name} asks {bad if isinstance(params, list) else params!r}, and [ask] has no such thing")
        asked |= set(params)
        out.append({"id": name} | ({"module": drawn} if drawn else {}) | said | w | ({"tr": other} if other else {})
                   | ({"param": [_ask(app, p, asks[p], words) for p in params]} if params else {}))
    if idle := sorted(set(asks) - asked):
        raise SiteError(f"app {app}: no widget asks {idle}")
    return out


def _ask(app: str, name: str, ask: dict, words: _Words) -> dict:
    """What a person chooses for a widget: one of `choices` (their words are the languages'), or of their own things."""
    ask = dict(_only(f"app {app}: ask {name}", ask, ("choices", "default", "from")))
    said, other = words.both("ask", name, ("label", "all", "choices"))
    if "choices" in ask:
        values, named = ask["choices"], said.pop("choices", {})
        if not isinstance(values, list):
            raise SiteError(f"app {app}: ask {name}: choices is the list of their values")
        for lang, x in {DEFAULT: {"choices": named}, **other}.items():
            _only(f"app {app}: [{lang}.ask] {name}: choices", x.get("choices", {}), values, "values")
        ask["choices"] = [{"value": v, "label": named.get(v, v)} for v in values]
    return {"id": name} | said | ask | ({"tr": other} if other else {})


def _route(app: str, path: str, r: dict) -> dict:
    """One path nginx answers: `as` a kind of route, or `to` another path."""
    r = dict(_only(f"app {app}: route {path}", r, ("as", "to", "match", "auth", "upstream", "limit", "burst", "body", "stream", "signin", "fresh", "nginx", "requires")))
    kind, to = r.pop("as", ""), r.pop("to", "")
    if kind and kind not in ROUTES:
        raise SiteError(f"app {app}: route {path}: as is one of {', '.join(ROUTES)}")
    if to:
        if kind or r:
            raise SiteError(f"app {app}: route {path}: a path that leads to another says no more than `to`")
        r = {"match": "exact", "auth": "public", "nginx": f"return 301 {to}$is_args$args;"}
    if path.startswith("^"):
        r = {"match": "regex"} | r
    return {"path": path} | ROUTES.get(kind, {}) | r


# ── the look ─────────────────────────────────────────────────────────────


def look_of(look: dict) -> dict:
    """look.toml in the form site.py checks: a kind's choices in order, the first its default. A font is said once, in
    [font], and `type` (the body) and `heading` name it; each takes it into its own token."""
    look = dict(_only("look.toml", look, ("columns", "fonts", "palette", "colorset", "corner", "row", "size", "type", "heading", "mono", "font")))
    fonts, token = look.pop("font", {}), {"type": "sans", "heading": "serif", "mono": "mono"}
    named = set()

    def choice(kind: str, c: str | dict) -> dict:
        if isinstance(c, str):
            if kind not in token or c not in fonts:
                raise SiteError(f"look.toml: {kind} names {c!r}, and [font] has no such font")
            named.add(c)
            f = _only(f"look.toml: font {c}", fonts[c], ("name", *LANGS, "group", "files", "css"))
            after = FALLBACK.get(f.get("group", ""), "sans-fallback")
            c = {"id": c, "files": [c]} | {k: v for k, v in f.items() if k != "css"} | {"tokens": {token[kind]: f"{f.get('css', '')}, var(--{after})"}}
        c = dict(c)
        label = c.pop(DEFAULT, c.pop("name", ""))
        tr = {lang: c.pop(lang) for lang in LANGS if lang != DEFAULT and lang in c}
        return {"id": c.pop("id", ""), "label": label} | ({"tr": tr} if tr else {}) | ({"fonts": c.pop("files")} if "files" in c else {}) | c

    out = {k: look[k] for k in ("columns", "fonts") if k in look}
    out["palette"] = [choice("palette", {"id": name} | p) for name, p in look.get("palette", {}).items()]
    for kind in ("colorset", "corner", "row", "size", *token):
        out[kind] = [choice(kind, c) for c in look.get(kind, [])]
    if idle := sorted(set(fonts) - named):
        raise SiteError(f"look.toml: no list names the fonts {idle}")
    return out

