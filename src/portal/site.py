"""The site's services: the apps its files declare (deploy/site.toml and each app's app.toml, read by
portal/declared.py), checked, and what they render.

A service ("app") is a backend the site sign-in fronts: the account portal, refhandbook, and whatever
comes next. Its declaration says where it lives (routes), whom tokens are minted for (audience),
and how it is shown (title, description, links, menu). portal/deploy.py renders the nginx snippets
from it; the SSO shows its cards on the main page and mints tokens for its audiences; the portal's
menu shows its apps.

Rules the renderer enforces, so a new entry cannot weaken the site by omission:
  - a `site` route goes through the sign-in (auth_request) and, if its app has an audience, carries
    a token minted for that audience alone; a `public` route clears X-Auth-Token, so no backend ever
    receives a token it did not ask nginx for
  - every route path is unique, every limit names a declared zone, ids and audiences are plain names
  - raw nginx directives (`nginx = "..."`) are allowed for what the schema does not cover, and are
    copied verbatim: review them like the config they are
  - an app the site hosts (`static`, `storage`) gets its routes generated, and its tokens are minted
    for its id alone, which the storage service checks against the app in the path
  - an app that `requires` keys of [site] (what only this host knows: another host's address, the
    certificate to reach it) is in the site only where all are given — elsewhere it has no card, page,
    route or audience, and its placeholders are never filled; a route that `requires` them is left out
    the same way, and the app stays with its other routes
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import declared
from .declared import DEEDS, NAME, SiteError
from .i18n import N_, catalog, t

# A widget's room on the main page's grid (docs/frame.md §4): the one declaration — the frame receives it
# (/auth/api/v1/me `sizes`, `grid`) and draws, snaps and names sizes from it, nowhere else. The grid's unit is a
# GRID-th of a cell's side: the room of an app's mark with its name under it. A size counts units (columns, rows):
# "icon" is one unit — what a launcher takes, and the first, so the default; the ones named NxM are N by M cells.
GRID = 2
# A cell is as tall as its size says (parts.css .widgets), so a widget of a list wants a tall one: any of 1-4 by 1-4 cells.
SIZES: dict[str, tuple[int, int]] = {"icon": (1, 1)} | {f"{c}x{r}": (c * GRID, r * GRID) for r in range(1, 5) for c in range(1, 5)}
THEMES = ("auto", "light", "dark")  # the values of a person's theme (docs/frame.md §1)


def version() -> str:
    """The site's version (pyproject.toml's, of the installed distribution): shown in the settings."""
    from importlib import metadata

    try:
        return metadata.version("refhandbookmcp")
    except metadata.PackageNotFoundError:  # a source tree on sys.path without an install
        return ""


FRAME = 1  # the version of the frame the sign-in serves (/auth/static/site.js, theme.css, parts.css)
# The catalog's tags (docs/apps-vault-calendar.md §1.1): a fixed vocabulary an app picks from, so the catalog
# can filter by them and every language has their words.
TAGS = (N_("연구"), N_("글쓰기"), N_("AI"), N_("도구"), N_("일정"), N_("자료"))
MATCHES = ("prefix", "exact", "regex", "priority")  # priority = `^~` (a prefix that wins over regexes)
AUTH = ("site", "public")
# limit name → rate; the zone is <site name>_<limit>. api: the pages' own calls (they poll a run, say); send: a
# folder sent file by file, counted apart — in the zone of the calls it would leave the person's every page turned away after it
ZONES = {"login": "10r/m", "oauth": "30r/m", "api": "10r/s", "send": "50r/s"}


# The person's look (docs/frame.md §1.3): what the settings page offers over theme.css's tokens, declared beside the
# site file (look.toml) and carried to the frame (/auth/api/v1/me `look`). A choice redeclares tokens — a palette
# for the light and the dark theme, the others once — and the first choice of a kind is theme.css's own. The
# frame writes nothing but these tokens; the parts take them (parts.css), as they take every token.
LOOK_KINDS = ("palette", "colorset", "corner", "type", "heading", "mono", "size", "row")
# the look's fonts (docs/frame.md §1.3): the body's (--sans), the headings' (--serif) and the code's (--mono). A choice
# of these may name the open fonts it needs (ids of web/fonts.json, served at look.toml's `fonts`) and the group it is listed under.
FONT_KINDS = ("type", "heading", "mono")
FONT_GROUPS = {"sans": N_("고딕"), "serif": N_("명조"), "hand": N_("손글씨"), "display": N_("제목용"), "mono": N_("고정폭")}
FONTS_AT = re.compile(r"^/(?!/)[A-Za-z0-9._~/-]*/$")  # where the fonts are served: an address of this site, a folder
TOKEN = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
TOKEN_VALUE = re.compile(r"^[^;{}<>\\\n]{1,200}$")  # a value inside a declaration: it cannot close one or open another


def _tokens(where: str, d: object) -> dict[str, str]:
    if not isinstance(d, dict):
        raise SiteError(f"{where}: a table of tokens (name = value)")
    for k, v in d.items():
        if not TOKEN.match(k) or not isinstance(v, str) or not TOKEN_VALUE.match(v):
            raise SiteError(f"{where}: {k} = {v!r}: a token name (lowercase, -) and a value without ; {{ }} < > \\")
    return dict(d)


def _look(data: dict) -> dict:
    """The look (portal/declared.py look_of), checked: {kind: [{id, label, tr, tokens | light+dark, fonts+group}], columns: [..],
    fonts: the address the open fonts are served at}."""
    look = data.get("look") or {}
    bad = set(look) - set(LOOK_KINDS) - {"columns", "fonts"}
    if bad:
        raise SiteError(f"look: unknown kinds {sorted(bad)} (the kinds are {LOOK_KINDS}, columns and fonts)")
    out: dict = {}
    for kind in LOOK_KINDS:
        seen, choices = set(), []
        for c in look.get(kind, []):
            known = {"id", "label", "tr"} | ({"light", "dark"} if kind == "palette" else {"tokens"}) | ({"fonts", "group"} if kind in FONT_KINDS else set())
            if set(c) - known or not NAME.match(str(c.get("id", ""))) or not c.get("label"):
                raise SiteError(f"look.{kind}: a choice has an id (lowercase, -), a label and {sorted(known - {'id', 'label', 'tr'})}")
            if c["id"] in seen:
                raise SiteError(f"look.{kind}: {c['id']} is declared twice")
            seen.add(c["id"])
            choice = {"id": c["id"], "label": c["label"], "tr": dict(c.get("tr") or {})}
            if kind == "palette":
                light, dark = _tokens(f"look.palette.{c['id']}.light", c.get("light", {})), _tokens(f"look.palette.{c['id']}.dark", c.get("dark", {}))
                if set(light) != set(dark):
                    raise SiteError(f"look.palette.{c['id']}: light and dark redeclare the same tokens")
                choice |= {"light": light, "dark": dark}
            else:
                choice["tokens"] = _tokens(f"look.{kind}.{c['id']}.tokens", c.get("tokens", {}))
            if kind in FONT_KINDS:
                if c.get("group") not in FONT_GROUPS:
                    raise SiteError(f"look.{kind}.{c['id']}: group is one of {sorted(FONT_GROUPS)}")
                fonts = c.get("fonts", [])
                if not isinstance(fonts, list) or any(not isinstance(f, str) or not NAME.match(f) for f in fonts):
                    raise SiteError(f"look.{kind}.{c['id']}: fonts are ids of the open fonts (lowercase, -)")
                choice |= {"group": c["group"], "fonts": list(fonts)}
            choices.append(choice)
        out[kind] = choices
    at = look.get("fonts", "")
    if not isinstance(at, str) or (at and not FONTS_AT.match(at)):
        raise SiteError("look.fonts: where the open fonts are served — an address of this site ending in /")
    if not at and any(c["fonts"] for k in FONT_KINDS for c in out[k]):
        raise SiteError("look.fonts: a choice names open fonts — say where they are served")
    out["fonts"] = at
    cols = look.get("columns", [])
    if not isinstance(cols, list) or any(not isinstance(n, int) or n < 0 or n > 12 for n in cols):
        raise SiteError("look.columns: numbers of the main page's columns (0 = as many as fit, up to 12)")
    out["columns"] = list(cols)
    return out


@dataclass(frozen=True)
class Link:
    label: str
    href: str
    groups: tuple[str, ...] = ()  # shown only to members of one of these (the backend still checks)
    tr: dict[str, str] = field(default_factory=dict, compare=False, hash=False)  # the label in other languages

    def shown_to(self, groups: set[str] | frozenset[str]) -> bool:
        return not self.groups or bool(set(self.groups) & set(groups))

    def label_in(self, lang: str) -> str:
        return self.tr.get(lang) or t(self.label)  # a label of ours (N_) has its words in the catalog


@dataclass(frozen=True)
class Kind:
    """What an app has that the others name (a project, a to-do, a note), and where one opens: `href`, with {id} where its
    id goes ([kind] of the app's file, docs/frame.md §1.9). No other app writes that address."""
    name: str
    href: str
    groups: tuple[str, ...] = ()  # who can open one (the backend still checks); to anyone else it is its name alone
    # Where its things are answered, for one that a model may reach (portal/things.py): a path of the site. What one is called
    # and what its fields are, in the site's own language and in the others, for the person who is shown what is done to it.
    api: str = ""
    only: str = ""  # "read": there is nothing to be done to one but to read it
    title: str = ""
    fields: dict = field(default_factory=dict, compare=False, hash=False)
    tr: dict = field(default_factory=dict, compare=False, hash=False)

    def text(self, lang: str) -> str:
        return (self.tr.get(lang) or {}).get("title") or self.title

    def field_words(self, lang: str) -> dict[str, dict[str, str]]:
        """Its fields in their order: {field: {"label": …, <a value>: its word}}."""
        said = (self.tr.get(lang) or {}).get("fields", {})
        return {k: ({"label": w} if isinstance(w, str) else dict(w)) for k, v in self.fields.items() for w in (said.get(k, v),)}


@dataclass(frozen=True)
class Notice:
    """What an app's service tells its person of when they are not here ([notice] of the app's file, docs/notices.md): what it is
    called, and the page one opens that names no other. `each`: every thing of it is a notification of its own; else the newest
    takes the place of the one before."""
    name: str
    href: str = ""
    each: bool = False
    title: str = ""
    description: str = ""
    tr: dict = field(default_factory=dict, compare=False, hash=False)

    def text(self, name: str, lang: str) -> str:
        return (self.tr.get(lang) or {}).get(name) or getattr(self, name)


@dataclass(frozen=True)
class Thing:
    """A kind a model may reach, and the service that answers it: whose route takes its address (load())."""
    kind: Kind
    app: str
    audience: str  # whom a token for it is for
    upstream: str


@dataclass(frozen=True)
class Address:
    """One way to connect to an app, shown on its page with a copy button: `value` is what the person
    types or pastes (an address, a URI, a command), and may name the person looking as {user};
    `label` says which client it is for."""
    value: str
    label: str = ""
    tr: dict[str, str] = field(default_factory=dict, compare=False, hash=False)  # the label in other languages

    def label_in(self, lang: str) -> str:
        return self.tr.get(lang) or self.label


def _addresses(app_id: str, code) -> tuple[Address, ...]:  # noqa: ANN001 — a string, or a list of tables
    """An app's ways to connect: one line (a string), or a list of {value, label, tr} — one address per client."""
    if isinstance(code, str):
        return (Address(code),) if code else ()
    if not isinstance(code, list):
        raise SiteError(f"app {app_id}: connect is one address, or a table of them by client")
    out = []
    for c in code:
        if not isinstance(c["value"], str) or not c["value"]:
            raise SiteError(f"app {app_id}: each way to connect is an address (a text)")
        out.append(Address(c["value"], c.get("label", ""), c["tr"]))
    return tuple(out)


@dataclass(frozen=True)
class Source:
    """Where a setting's choices are read: a path of the site, the list in its answer, an item's value and label."""
    path: str
    list: str
    value: str
    label: str


@dataclass(frozen=True)
class Param:
    """A setting of a widget, kept by a person with each place they give it ([ask] of the app's file,
    docs/frame.md §4): one of `choices` (value, label), or one of the person's own objects read from
    `source` (the file's `from`) with `all`, the word for no filter."""
    id: str
    label: str
    default: str = ""
    choices: tuple[tuple[str, str], ...] = ()
    source: Source | None = None
    all: str = ""
    tr: dict[str, dict] = field(default_factory=dict, compare=False, hash=False)

    def json(self, lang: str) -> dict:
        """As /me carries it, in a language."""
        words = self.tr.get(lang) or {}
        out: dict = {"id": self.id, "label": words.get("label") or self.label, "default": self.default}
        if self.source:
            s = self.source
            out["from"] = {"path": s.path, "list": s.list, "value": s.value, "label": s.label}
            out["all"] = words.get("all") or self.all
        else:
            named = words.get("choices") or {}
            out["choices"] = [{"value": v, "label": named.get(v) or label} for v, label in self.choices]
        return out


@dataclass(frozen=True)
class Widget:
    """A piece an app contributes to the main page (docs/frame.md §4): its ES module draws into a cell
    of the grid for whoever has the app on. `module` is a path under the app's own files (a static
    app) or an absolute path (a service's); `href` is where the frame imports it from."""
    id: str
    title: str
    module: str
    size: str = "1x1"
    description: str = ""  # one line: what the piece shows or does, for the person choosing it (docs/frame.md §4)
    was: str = ""  # "<app>/<widget>": the widget this one was, under another app — a place a person gave that is this one's (web/frame)
    href: str = ""  # filled by load(): the module's absolute path
    params: tuple[Param, ...] = ()  # its settings, kept with each place a person gives it ([ask])
    tr: dict[str, dict[str, str]] = field(default_factory=dict, compare=False, hash=False)

    def text(self, name: str, lang: str) -> str:
        return (self.tr.get(lang) or {}).get(name) or getattr(self, name)


SIZE = re.compile(r"^(\d+)([kmg]?)$")  # as nginx writes one: 16k, 4m, 0 (no limit)


def octets(size: str) -> int:
    n, unit = SIZE.match(size).groups()  # type: ignore[union-attr] — checked where it is declared
    return int(n) << {"": 0, "k": 10, "m": 20, "g": 30}[unit]


@dataclass(frozen=True)
class Storage:
    """How much each person may keep in an app (`storage` of its app.toml, else [storage] of the site file)."""
    items: int
    size: str  # of one item: nginx refuses a larger body, and the service one it was sent some other way

    @property
    def octets(self) -> int:
        return octets(self.size)


@dataclass(frozen=True)
class Route:
    path: str
    match: str = "prefix"
    auth: str = "site"
    upstream: str = ""
    limit: str = ""
    burst: int = 10
    body: str = ""
    stream: bool = False
    signin: bool = True  # on 401, send a browser to the sign-in page; False passes the 401 and its
    #                      WWW-Authenticate through (for clients that answer it themselves)
    nginx: str = ""
    note: str = ""
    page: bool = False  # one of a pages app's paths (served only once that app is published)
    fresh: bool = False  # a session a remembered device opened gives the password once more first (portal/sso.py)
    # keys of [site] this route needs, as an app's `requires`: where one is not set the route is not in the site (and its
    # placeholders are never filled), while its app is, with its other routes (docs/inference.md §2)
    requires: tuple[str, ...] = ()


@dataclass(frozen=True)
class App:
    id: str
    title: str
    description: str = ""  # the tagline: one line (what the app gives), on its card and in the catalog
    about: str = ""  # two or three sentences (what it does, what stays), on its page in the catalog
    tags: tuple[str, ...] = ()  # from TAGS
    audience: str = ""
    upstream: str = ""
    groups: tuple[str, ...] = ()
    menu: str = ""  # the menu label; "" = not in the portal's menu
    links: tuple[Link, ...] = ()
    code: tuple[Address, ...] = ()  # the ways to connect to it (Address), on its page in the catalog
    card: bool = True
    icon: str = ""  # a short mark for the app (an emoji or a letter or two) on its card and in the app list
    # the app's words in other languages: {lang: {title, description, about, menu}} (Korean is the file's own)
    tr: dict[str, dict[str, str]] = field(default_factory=dict, compare=False, hash=False)
    # An app hosted by the site itself (portal/apps.py): `static` serves its built files at /apps/<id>/
    # (true: from <apps_root>/<id>, or a directory), `storage` gives each user a JSON store at
    # /apps/<id>/api/. Their routes are generated; with a storage the app's audience is its id.
    static: bool | str = False
    storage: Storage | None = None
    # The app's pages (docs/frame.md §1.8): `module` is the ES module that draws them — a path under the app's own
    # files (a static app) or an absolute one — and `pages` the paths it draws (a path ending in "/": it and
    # everything below; any other, "/" too: that path exactly; none given, a static app's own /apps/<id>/). The
    # site's shell answers every one of them and mounts the module, whoever built it: there is one kind of app.
    # The shell is the static app with `pages` and no module: its paths are its own (the main page, the store, …).
    # `public`: its files need no sign-in (the APIs do; `storage` gives it each user's store, too).
    module: str = ""
    pages: tuple[str, ...] = ()
    public: bool = False
    build: str = ""  # its built files in the code tree (web/dist): the installer publishes them when there
    # Every app is off until a person turns it on (docs/frame.md §2). `optional = false`: it cannot be
    # turned off (the account), and the frame keeps it in the person's own menu rather than the apps'.
    optional: bool = True
    # `default = true`: on for an account that has no settings kept yet (docs/frame.md §2 R13); a kept
    # choice stays as it is. The frame reads it from /auth/api/v1/me — no list of app ids in the code.
    default: bool = False
    # where a person's word of what stood in the way goes, and the page it is read on (docs/board.md, "Reports"): the
    # frame offers it in the name's menu of every page while some app declares it
    reports: tuple[str, str] = ("", "")
    widgets: tuple[Widget, ...] = ()  # what it offers the main page ([widget], docs/frame.md §4)
    # What the app is to the others (docs/frame.md §1.9): where its things open, by their kind, and the ES module of the
    # parts it lends them (a list, a card, a question), which they reach through the frame and never by its path.
    kinds: tuple[Kind, ...] = ()
    notices: tuple[Notice, ...] = ()
    provides: str = ""
    # What anyone reads, on a host of its own (docs/blog.md): `host` is that host, and the app that has it answers every
    # address there (one app of the site does); `open`: a hosted app that stands there too, at /apps/<id>/, for whoever
    # comes, keeping what they make in their browser (in a site with no such host it is as any other app); `opens`: the files it shows, by the end of their name, and the
    # address that shows one ({file}: where the file is) — a post that holds such a file has it opened by the app.
    host: str = ""
    open: bool = False
    opens: dict[str, str] = field(default_factory=dict, compare=False, hash=False)
    # keys of [site] that only this host gives (site.local.toml: the address of a service on another host, the
    # certificate to reach it): the app is in the site where all of them are set, and nowhere else (docs/inference.md §2)
    requires: tuple[str, ...] = ()
    routes: tuple[Route, ...] = ()
    # [values]: the numbers and words its own module reads by name (its page's `values` in /me, the context's `values`;
    # declared._values checks them)
    values: dict = field(default_factory=dict, compare=False, hash=False)

    def text(self, name: str, lang: str) -> str:
        """`title`, `description`, `about` or `menu`, in `lang` if the file says it there."""
        return (self.tr.get(lang) or {}).get(name) or getattr(self, name)


@dataclass(frozen=True)
class Site:
    apps: tuple[App, ...] = field(default_factory=tuple)
    look: dict = field(default_factory=dict, compare=False, hash=False)  # look.toml, checked (_look)
    acting: dict[str, str] = field(default_factory=dict, compare=False, hash=False)  # [acting]: what a model may do in an app, until its person says (acting.py)
    things: tuple[Thing, ...] = ()  # the kinds a model may reach, and where each is answered
    absent: dict[str, str] = field(default_factory=dict, compare=False, hash=False)  # an app of the list whose declaration is not where its source says: that place

    def look_in(self, lang: str) -> dict:
        """The look's choices for the frame, their labels in `lang`; where the fonts are; the fonts' group words."""
        words = catalog(lang)
        return {**{k: ([{**{x: v for x, v in c.items() if x not in ("tr",)}, "label": c["tr"].get(lang) or c["label"]}
                        for c in self.look.get(k, [])] if k != "columns" else list(self.look.get(k, [])))
                   for k in (*LOOK_KINDS, "columns")},
                "fonts": self.look.get("fonts", ""), "groups": {g: words.get(w, w) for g, w in FONT_GROUPS.items()}}

    @property
    def shell(self) -> App | None:
        """The app whose index.html answers every page: static, with paths of its own and no module."""
        return next((a for a in self.apps if a.static and a.pages and not a.module), None)

    def pages_for(self, groups: set[str] | frozenset[str] = frozenset()) -> list[dict]:
        """What the shell mounts, for someone in `groups`: each app's module and the paths it draws."""
        return [{"app": a.id, "module": a.module, "paths": list(a.pages), **({"values": dict(a.values)} if a.values else {})}
                for a in self.apps if a.module and (not a.groups or set(a.groups) & set(groups))]

    def kinds_for(self, groups: set[str] | frozenset[str] = frozenset()) -> dict[str, str]:
        """Where a thing of each kind opens, for someone in `groups`."""
        return {k.name: k.href for a in self.apps if not a.groups or set(a.groups) & set(groups)
                for k in a.kinds if not k.groups or set(k.groups) & set(groups)}

    def parts_for(self, groups: set[str] | frozenset[str] = frozenset()) -> dict[str, str]:
        """The module of the parts each app lends the others."""
        return {a.id: a.provides for a in self.apps if a.provides and (not a.groups or set(a.groups) & set(groups))}

    @property
    def public(self) -> App | None:
        """The app whose public side has a host of its own."""
        return next((a for a in self.apps if a.host), None)

    @property
    def address(self) -> str:
        """Where what anyone reads is; "" where the site has no such side."""
        return f"https://{self.public.host}" if self.public else ""

    def for_anyone(self, lang: str, here: str = "") -> list[dict]:
        """What someone who is not signed in may open: the public side, and the apps that stand there. `here`: the host
        the addresses are for — on the public one they are its own paths, elsewhere they name it."""
        if not self.public:
            return []
        at = "" if here == self.public.host else self.address
        return [{"id": a.id, "title": a.text("title", lang), "icon": a.icon, "href": f"{at}/" if a.host else f"{at}/apps/{a.id}/",
                 **({"opens": {end: f"/apps/{a.id}/{to}" for end, to in a.opens.items()}} if a.opens else {})}
                for a in sorted(self.apps, key=lambda a: not a.host) if a.host or a.open]

    def audience_of(self, app: str) -> str:
        """Whom a token for what is in this app is for: its own service, or the one that answers its things (the to-dos are
        the calendar's). "" where no service is."""
        return next((a.audience for a in self.apps if a.id == app and a.audience), "") or next((x.audience for x in self.things if x.app == app), "")

    @property
    def audiences(self) -> tuple[str, ...]:
        return tuple(sorted({a.audience for a in self.apps if a.audience}))

    def menu(self, groups: set[str] | frozenset[str] = frozenset(), lang: str = "ko") -> list[Link]:
        return [Link(a.text("menu", lang), a.links[0].href if a.links else "/") for a in self.apps
                if a.menu and (not a.groups or set(a.groups) & set(groups))]

    def cards(self, groups: set[str] | frozenset[str] = frozenset()) -> list[App]:
        """The main page's cards for someone in `groups`: the apps they may see, each with the links
        they may see."""
        from dataclasses import replace

        return [replace(a, links=tuple(ln for ln in a.links if ln.shown_to(groups))) for a in self.apps
                if a.card and (not a.groups or set(a.groups) & set(groups))]


def card(a: App, lang: str) -> dict:
    """An app as the pages are told of it (/auth/api/v1/me, and the shelf's own): its words in `lang`, where it opens (its
    first link, or its page among the apps), its widgets."""
    return {"id": a.id, "title": a.text("title", lang), "description": a.text("description", lang),
            "about": a.text("about", lang), "tags": [t(x) for x in a.tags], "code": [{"label": c.label_in(lang), "value": c.value} for c in a.code],
            "icon": a.icon, "href": a.links[0].href if a.links else f"/app/{a.id}", "optional": a.optional, "default": a.default,
            **({"reports": dict(zip(("post", "page"), a.reports))} if a.reports[0] else {}),
            "links": [{"label": ln.label_in(lang), "href": ln.href} for ln in a.links],
            "widgets": [{"id": w.id, "title": w.text("title", lang), "description": w.text("description", lang),
                         "href": w.href, "size": w.size, **({"was": w.was} if w.was else {}),
                         **({"params": [p.json(lang) for p in w.params]} if w.params else {})}
                        for w in a.widgets]}


def _route(app_id: str, d: dict) -> Route:
    known = set(Route.__dataclass_fields__)
    bad = set(d) - known
    if bad:
        raise SiteError(f"app {app_id}: unknown route fields {sorted(bad)}")
    r = Route(**{**d, "requires": tuple(d.get("requires", ()))})
    if not r.path.startswith("/") and r.match != "regex":
        raise SiteError(f"app {app_id}: route path {r.path!r} must start with /")
    if r.match not in MATCHES:
        raise SiteError(f"app {app_id}: route {r.path}: match is one of {MATCHES}")
    if r.auth not in AUTH:
        raise SiteError(f"app {app_id}: route {r.path}: auth is one of {AUTH}")
    if r.limit and r.limit not in ZONES:
        raise SiteError(f"app {app_id}: route {r.path}: limit is one of {sorted(ZONES)}")
    if r.fresh and r.auth != "site":
        raise SiteError(f"app {app_id}: route {r.path}: fresh asks the site sign-in, so its auth is site")
    if r.body and not SIZE.match(r.body):
        raise SiteError(f"app {app_id}: route {r.path}: body is an nginx size (16k, 4m, 0)")
    if any(c in r.path for c in "{};\n"):
        raise SiteError(f"app {app_id}: route {r.path!r}: no braces, semicolons or newlines")
    return r


def _kind(app_id: str, d: dict) -> Kind:
    k = Kind(**{**d, "href": d.get("href", ""), "groups": tuple(d.get("groups", ()))})
    if not all(NAME.match(x) for x in k.name.split(".")) or k.name == "app":  # an app is a kind of the frame's own
        raise SiteError(f"app {app_id}: kind {k.name!r}: lowercase letters, digits and -, and not app")
    if not isinstance(k.href, str) or not k.href.startswith("/") or k.href.count("{id}") > 1 or any(c in k.href.replace("{id}", "") for c in "{}; \n\\"):
        raise SiteError(f"app {app_id}: kind {k.name}: a path of the site, with {{id}} where the id goes")
    if k.api and (not isinstance(k.api, str) or not k.api.startswith("/") or k.api.endswith("/") or any(c in k.api for c in "{}; \n\\?#")):
        raise SiteError(f"app {app_id}: kind {k.name}: api is the path its things are answered at, with no / at its end")
    if k.only not in ("", "read"):
        raise SiteError(f"app {app_id}: kind {k.name}: only is \"read\", or not said")
    return k


def _notice(app_id: str, d: dict) -> Notice:
    n = Notice(**d)
    if not NAME.match(n.name):
        raise SiteError(f"app {app_id}: notice {n.name!r}: lowercase letters, digits and -")
    if not isinstance(n.href, str) or not n.href.startswith("/") or n.href.startswith("//") or any(c in n.href for c in "{}; \n\\"):
        raise SiteError(f"app {app_id}: notice {n.name}: a path of the site, which one opens")
    if not isinstance(n.each, bool):
        raise SiteError(f"app {app_id}: notice {n.name}: each is true or false")
    return n


def _takes(page: str, path: str) -> bool:
    """Whether a path is one an app's page declares: one ending in "/" takes everything below it, any other itself."""
    return path.rstrip("/") == page.rstrip("/") or (page.endswith("/") and page != "/" and path.startswith(page))


def _param(app_id: str, widget_id: str, d: dict) -> Param:
    where = f"app {app_id}: widget {widget_id}"
    if not isinstance(d, dict):
        raise SiteError(f"{where}: a parameter is a table")
    bad = set(d) - {"id", "label", "default", "choices", "from", "all", "tr"}
    if bad:
        raise SiteError(f"{where}: unknown parameter fields {sorted(bad)}")
    pid, label, default = d.get("id", ""), d.get("label", ""), d.get("default", "")
    if not isinstance(pid, str) or not NAME.match(pid) or not isinstance(label, str) or not label:
        raise SiteError(f"{where}: a parameter needs an id (lowercase letters, digits and -) and a label")
    where = f"{where}: parameter {pid}"
    choices, source = d.get("choices"), d.get("from")
    if (choices is None) == (source is None):
        raise SiteError(f"{where}: one of choices and from")
    if not isinstance(default, str):
        raise SiteError(f"{where}: default is text")
    tr = d.get("tr") or {}
    if choices is not None:
        if (not isinstance(choices, list) or not choices
                or any(not isinstance(c, dict) or set(c) != {"value", "label"} or not all(isinstance(v, str) for v in c.values()) for c in choices)):
            raise SiteError(f"{where}: choices are tables of value and label")
        pairs = tuple((c["value"], c["label"]) for c in choices)
        values = {v for v, _ in pairs}
        if len(values) < len(pairs):
            raise SiteError(f"{where}: a choice's value is given twice")
        if default not in values:
            raise SiteError(f"{where}: default is one of its choices")
        if "all" in d:
            raise SiteError(f"{where}: all goes with from")
        return Param(id=pid, label=label, default=default, choices=pairs, tr=tr)
    if not isinstance(source, dict) or set(source) != {"path", "list", "value", "label"} or not all(isinstance(v, str) and v for v in source.values()):
        raise SiteError(f"{where}: from names path, list, value and label")
    path = source["path"]
    if not path.startswith("/") or path.startswith("//") or ".." in path or any(c in path for c in " \n\\{};?#"):
        raise SiteError(f"{where}: from.path is a path of the site")
    if default:
        raise SiteError(f"{where}: a setting read from the site starts with no filter (no default)")
    word = d.get("all", "")
    if not isinstance(word, str) or not word:
        raise SiteError(f"{where}: all is the word for no filter")
    return Param(id=pid, label=label, source=Source(**source), all=word, tr=tr)


def _widget(app_id: str, d: dict) -> Widget:
    d = dict(d)
    declared = d.pop("param", [])
    known = set(Widget.__dataclass_fields__) - {"href", "params"}
    bad = set(d) - known
    if bad:
        raise SiteError(f"app {app_id}: unknown widget fields {sorted(bad)}")
    try:
        w = Widget(**d)
    except TypeError as e:
        raise SiteError(f"app {app_id}: a widget needs id, title and module") from e
    if not NAME.match(w.id):
        raise SiteError(f"app {app_id}: widget id {w.id!r}: lowercase letters, digits and -")
    if w.was and [bool(NAME.match(x)) for x in w.was.split("/")] != [True, True]:
        raise SiteError(f"app {app_id}: widget {w.id}: was is <app>/<widget>")
    if w.size not in SIZES:
        raise SiteError(f"app {app_id}: widget {w.id}: size is one of {tuple(SIZES)}")
    if not w.module or any(c in w.module for c in "{};\n "):
        raise SiteError(f"app {app_id}: widget {w.id}: module is a path")
    if len(w.description) > 80:
        raise SiteError(f"app {app_id}: widget {w.id}: description is one line (80 characters)")
    if not isinstance(declared, list):
        raise SiteError(f"app {app_id}: widget {w.id}: param is a list of tables")
    params = tuple(_param(app_id, w.id, p) for p in declared)
    if len({p.id for p in params}) < len(params):
        raise SiteError(f"app {app_id}: widget {w.id}: a parameter id is declared twice")
    return Widget(**d, params=params)


def _filled(value, f):  # noqa: ANN001, ANN202 — every string of the file through the facts' placeholders
    if isinstance(value, str):
        return f.substitute(value)
    if isinstance(value, list):
        return [_filled(v, f) for v in value]
    if isinstance(value, dict):
        return {k: _filled(v, f) for k, v in value.items()}
    return value


REQUIRED = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


def _given(d: dict, f, where: str = "") -> bool:  # noqa: ANN001 — f: portal.facts.Facts
    """Whether an app (or one of its routes) is in the site on this host: one that `requires` keys of [site] is only
    where every one of them is set (and not empty). Asked before any string of the file is filled, so that what is
    absent here never asks for its placeholders."""
    need = d.get("requires", [])
    if not isinstance(need, list) or not all(isinstance(k, str) and REQUIRED.match(k) for k in need):
        where = where or f"app {d.get('id')!r}"
        raise SiteError(f"{where}: requires is a list of [site] keys (lowercase letters, digits and _)")
    return all(f.extra.get(k) for k in need)


def _routes_given(d: dict, f) -> dict:  # noqa: ANN001 — f: portal.facts.Facts
    """An app with the routes this host gives what they `require` (_given); the others are left out before filling."""
    routes = d.get("route", [])
    if not isinstance(routes, list):
        return d  # one() says what is wrong with it
    kept = [r for r in routes if not isinstance(r, dict) or _given(r, f, f"app {d.get('id')!r}: route {r.get('path')!r}")]
    return d if len(kept) == len(routes) else {**d, "route": kept}


def one(d: dict, f) -> App:  # noqa: ANN001 — f: portal.facts.Facts
    """An app as its declaration says it (declared.app_of), checked by itself. What it may not share with another — its id,
    its paths, its kinds — is load()'s to look at, or the shelf's (portal/shelf.py)."""
    from dataclasses import replace

    d = dict(d)
    routes = tuple(_route(d.get("id", "?"), r) for r in d.pop("route", []))
    links = tuple(Link(**{**ln, "groups": tuple(ln.get("groups", ()))}) for ln in d.pop("link", []))
    code = _addresses(d.get("id", "?"), d.pop("code", ""))
    widgets = tuple(_widget(d.get("id", "?"), w) for w in d.pop("widget", []))
    kinds = tuple(_kind(d.get("id", "?"), k) for k in d.pop("kind", []))
    notices = tuple(_notice(d.get("id", "?"), n) for n in d.pop("notice", []))
    d["groups"] = tuple(d.get("groups", ()))
    d["pages"] = tuple(d.get("pages", ()))
    d["requires"] = tuple(d.get("requires", ()))
    d["tags"] = tuple(d.get("tags", ()))
    if set(d["tags"]) - set(TAGS):
        raise SiteError(f"app {d.get('id')}: tags are among {TAGS}, not {sorted(set(d['tags']) - set(TAGS))}")
    known = set(App.__dataclass_fields__) - {"routes", "links", "widgets", "code", "kinds", "notices"}
    bad = set(d) - known
    if bad:
        raise SiteError(f"app {d.get('id')}: unknown fields {sorted(bad)}")
    said = d.pop("reports", {})
    if said and (set(said) != {"post", "page"} or not all(str(v).startswith("/") for v in said.values())):
        raise SiteError(f"app {d.get('id')!r}: reports takes post and page, each a path of the site")
    a = App(**d, routes=routes, links=links, widgets=widgets, code=code, kinds=kinds, notices=notices, reports=(said.get("post", ""), said.get("page", "")))
    if not NAME.match(a.id):
        raise SiteError(f"app id {a.id!r}: lowercase letters, digits and -")
    if a.default and not a.optional:
        raise SiteError(f"app {a.id}: default is for an optional app (one that is not is always on)")
    if a.module and not a.pages:
        if not a.static:
            raise SiteError(f"app {a.id}: a module draws pages: name their paths")
        a = replace(a, pages=(f"/apps/{a.id}/",))
    if a.pages and not (a.module or a.static):
        raise SiteError(f"app {a.id}: pages need the module that draws them (or a static app that is the shell)")
    if a.storage:
        a = replace(a, storage=_storage(a.id, a.storage))
    _anyones(a)
    if a.static or a.storage:
        a = _hosted(a, f)
    if a.module:
        a = replace(a, module=_module(a, a.module, "module"))
    if a.widgets:
        if len({w.id for w in a.widgets}) < len(a.widgets):
            raise SiteError(f"app {a.id}: a widget id is declared twice")
        a = replace(a, widgets=tuple(replace(w, href=_module(a, w.module, f"widget {w.id}: module")) for w in a.widgets))
    for k in a.kinds:
        if not any(_takes(p, re.split(r"[?#]", k.href)[0]) for p in a.pages):
            raise SiteError(f"app {a.id}: kind {k.name} opens at {k.href}, and the app draws no such page")
    if a.provides:
        a = replace(a, provides=_module(a, a.provides, "provides"))
    if a.audience and not NAME.match(a.audience):
        raise SiteError(f"app {a.id}: audience {a.audience!r}: lowercase letters, digits and -")
    return a


def load(path: str | Path, f=None) -> Site:  # noqa: ANN001 — f: portal.facts.Facts (default: the site's own)
    from .facts import FactError, facts, local_file

    path = Path(path)
    try:
        f = f or facts(str(path))
        data, absent = declared.read(path, local_file(path), f.fetched)
        data["app"] = [_routes_given(d, f) for d in data["app"] if _given(d, f)]
        data = _filled(data, f)
    except FactError as e:
        raise SiteError(str(e)) from e
    apps, seen_ids, seen_paths, seen_kinds, shell = [], set(), set(), {}, ""
    for d in data.get("app", []):
        a = one(d, f)
        if a.pages and not a.module:
            if shell:
                raise SiteError(f"app {a.id}: the site has one shell, and it is {shell}")
            shell = a.id
        for k in a.kinds:
            if k.name in seen_kinds:
                raise SiteError(f"app {a.id}: kind {k.name} is {seen_kinds[k.name]}'s already")
            seen_kinds[k.name] = a.id
        apps.append(a)
        if a.id in seen_ids:
            raise SiteError(f"app {a.id} is declared twice")
        seen_ids.add(a.id)
    if len(sides := [a.id for a in apps if a.host]) > 1:
        raise SiteError(f"one app has the public host, and {' and '.join(sides)} say so")
    if any(a.module for a in apps) and not shell:
        raise SiteError("apps draw pages, and no static app of the file is the shell that mounts them")
    apps = [_paged(a, shell) for a in apps]
    for a in apps:
        for r in a.routes:
            key = (r.match, r.path, r.page)  # a page path stands in for another route once its app is live
            if key in seen_paths:
                raise SiteError(f"route {r.match} {r.path} is declared twice")
            seen_paths.add(key)
            if not (r.upstream or a.upstream) and not any(d in r.nginx for d in ("alias", "return", "rewrite")):
                raise SiteError(f"app {a.id}: route {r.path} has no upstream (and no alias/return/rewrite of its own)")
    return Site(tuple(apps), _look(data), _acting(data.get("acting", {})), _things(apps), absent)


def speaker(site: Site, f, app: str) -> str:  # noqa: ANN001 — f: portal.facts.Facts
    """The role whose service answers an app, or the things in it (the to-dos are the calendar's): who may speak of it ([notice])."""
    at = next((a.upstream for a in site.apps if a.id == app), "") or next((x.upstream for x in site.things if x.app == app), "")
    return next((role for role, port in f.ports.items() if port and at == f.upstream(role)), "")


def _things(apps: list[App]) -> tuple[Thing, ...]:
    """Every kind with an api, and the service behind its address: said once, by the route that takes it."""
    out: list[Thing] = []
    for a in apps:
        for k in a.kinds:
            if not k.api:
                continue
            fits = [(b, r) for b in apps for r in b.routes if r.match in ("prefix", "priority") and k.api.startswith(r.path)]
            b, r = max(fits, key=lambda x: len(x[1].path), default=(None, None))
            if b is None or not b.audience or r.auth != "site" or not _proxied(b, r):
                raise SiteError(f"app {a.id}: kind {k.name}: no service with the site's sign-in answers {k.api}")
            if (own := a.audience or next((x.audience for x in out if x.app == a.id), "")) and own != b.audience:
                raise SiteError(f"app {a.id}: kind {k.name} is answered by {b.audience}, and the app's tokens are for {own}")
            out.append(Thing(k, a.id, b.audience, r.upstream or b.upstream))
    return tuple(out)


def _acting(said: dict) -> dict[str, str]:
    """[acting] of the site file: for each deed, the word it starts with (portal/acting.py). Not said: no."""
    for deed, say in said.items():
        if say not in DEEDS.get(deed, ()):
            raise SiteError(f"[acting]: {deed} = {say!r}; it says " + ", ".join(f"{d} ({' | '.join(x)})" for d, x in DEEDS.items()))
    return dict(said)


def _module(a: App, path: str, what: str) -> str:
    """Where a module is: under a static app's own files, or the absolute path it names."""
    if any(c in path for c in "{};\n "):
        raise SiteError(f"app {a.id}: {what} is a path")
    if path.startswith("/"):
        return path
    if not a.static:
        raise SiteError(f"app {a.id}: {what} {path!r} must be an absolute path (the app is not static)")
    return f"/apps/{a.id}/{path}"


def _paged(a: App, shell: str) -> App:
    """The routes of an app's pages: the shell's index.html answers each, whoever drew it, and the address stays."""
    from dataclasses import replace

    base, routes = f"/apps/{a.id}/", []
    for page in a.pages:
        if not page.startswith("/") or any(c in page for c in "{};\n "):
            raise SiteError(f"app {a.id}: pages are paths (/, /account/)")
        # a hosted app's own address is its files' too: the page is that address alone, and below it the files answer
        # first (_hosted: what is no file is the page again)
        exact = page == "/" or not page.endswith("/") or page == base
        routes.append(Route(path=page, match="exact" if exact else "prefix", auth="public", page=True,
                            nginx=f"rewrite ^ /apps/{shell}/index.html last;", note=f"a page: the shell answers, {a.id} draws it"))
    return replace(a, routes=(*routes, *a.routes))


HOST = re.compile(r"(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{2,63}")
END = re.compile(r"[a-z0-9]+(?:\.[a-z0-9]+)*")


def _anyones(a: App) -> None:
    """What an app says of the public side, checked."""
    if a.host and not HOST.fullmatch(a.host):
        raise SiteError(f"app {a.id}: host {a.host!r}: the name of a host (blog.example.org)")
    if a.host and not a.upstream:
        raise SiteError(f"app {a.id}: a host of its own needs the service that answers there")
    if a.open is not False and (a.open is not True or not a.static or a.host):
        raise SiteError(f"app {a.id}: open is true, for an app of built files")
    if a.opens and not (a.open and isinstance(a.opens, dict) and all(
            END.fullmatch(k) and isinstance(v, str) and v.count("{file}") == 1 and not any(c in v for c in " \n\\;<>\"'") and not v.startswith("/")
            for k, v in a.opens.items())):
        raise SiteError(f"app {a.id}: opens names a file by its end and the address under the app that shows it "
                        "(\"board.json\" = \"?from={file}\"), for an app that is open")


def _storage(app_id: str, d: dict) -> Storage:
    items, size = d["items"], d["size"]
    if not isinstance(items, int) or isinstance(items, bool) or items < 1:
        raise SiteError(f"app {app_id}: storage: items is a number of them, one or more")
    if not isinstance(size, str) or not SIZE.match(size) or not octets(size):
        raise SiteError(f"app {app_id}: storage: size is of one item, as nginx writes it (64k, 1m)")
    return Storage(items, size)


def _hosted(a: App, f) -> App:  # noqa: ANN001 — f: portal.facts.Facts
    """The routes of an app the site hosts, before any of its own."""
    from dataclasses import replace

    # each user's storage (portal/apps.py) takes a token of the app's own; an app without one may be one that calls a service
    # under that service's name (the board's is the handbook's), and its files need no token
    if a.storage and a.audience and a.audience != a.id:
        raise SiteError(f"app {a.id}: the audience of an app with a storage is its id ({a.id}), not {a.audience!r}")
    audience = a.id if a.storage else a.audience
    base = f"/apps/{a.id}"
    routes = []
    if a.storage:
        routes.append(Route(path=f"{base}/api/", upstream=f.upstream("apps"), body=a.storage.size,
                            signin=False, note="each user's storage (portal/apps.py)"))
    if a.static:
        root = a.static if isinstance(a.static, str) else f"{f.apps_root}/{a.id}"
        if not root.startswith("/") or any(c in root for c in "{};\n "):
            raise SiteError(f"app {a.id}: static is true or an absolute directory, not {root!r}")
        routes += [Route(path=base, match="exact", auth="public", nginx=f"return 301 {base}/$is_args$args;"),
                   Route(path=f"{base}/", auth="public" if a.public else "site",
                         nginx=f"alias {root.rstrip('/')}/;\nindex index.html;\ntry_files $uri {base}/index.html;\n"
                               "add_header Cache-Control $asset_cache always;",
                         note="its built files")]
    links = a.links or ((Link(N_("열기"), f"{base}/"),) if a.static else ())
    return replace(a, audience=audience, links=links, routes=(*routes, *a.routes))


# ── nginx ────────────────────────────────────────────────────────────────


def _audience_regex(r: Route) -> str:
    """The $request_uri pattern of a route (the request URI carries the query string)."""
    if r.match == "regex":
        return f"~{r.path}"
    if r.match == "exact":
        return f"~^{re.escape(r.path)}(\\?|$)"
    return f"~^{re.escape(r.path.rstrip('/'))}(/|\\?|$)"


def _by_place(site: Site) -> list[tuple[App, Route]]:
    """Every route in the order nginx would look for its place: a pattern, then the longest path. A map takes the first of its
    lines that fits, so a path that others lie under (/apps/, the shelf's) comes after them, or their tokens would be its own."""
    return sorted(((a, r) for a in site.apps for r in a.routes), key=lambda x: (x[1].match != "regex", -len(x[1].path)))


def _fresh_map(site: Site) -> list[str]:
    """Which locations need a password given in the session (X-Auth-Fresh), by the same patterns."""
    return ["map $request_uri $auth_fresh {", '    default "";',
            *(f"    {_audience_regex(r):40} 1;   # {a.id}" for a, r in _by_place(site) if r.fresh), "}"]


# How long a browser keeps a file of an app the site hosts: one whose address changes with what is in it (the name a
# build gives it, a font's version) is kept and not asked for again; every other is asked for each time, cheaply (its
# ETag), so a new build is met at once and never an old index.html that names files it no longer has. By $uri, what was
# found: a name that is not there is answered with index.html, and that is not kept under the name.
KEPT = r"""map $uri$is_args$args $asset_cache {
    default "no-cache";
    "~^[^?]*/assets/[^/?]+-[A-Za-z0-9_-]{8}\.[a-z0-9]+(\?|$)" "max-age=31536000, immutable";   # vite: name-<hash of it>.js
    "~^[^?]*\.woff2\?v=" "max-age=31536000, immutable";   # web/scripts/fonts.mjs: ?v=<the package's version>
}"""


def render_map(site: Site, name: str) -> str:
    out = ["# Generated by the installer (portal/deploy.py) from the site file: edit that, not this.",
           "# http level: which backend a token is minted for. $request_uri, not $uri: the map is read",
           "# inside the auth subrequest, where $uri is /_auth.",
           *[f"limit_req_zone $binary_remote_addr zone={name}_{z}:10m rate={rate};" for z, rate in ZONES.items()],
           "map $request_uri $auth_audience {", '    default "";']
    out += [f"    {_audience_regex(r):40} {a.audience};   # {a.id}" for a, r in _by_place(site) if a.audience and r.auth == "site"]
    out.append("}")
    out += [*_fresh_map(site), KEPT]
    return "\n".join(out) + "\n"


def _proxied(a: App, r: Route) -> str:
    """The backend nginx sends a route's requests to; '' for one it answers itself."""
    upstream = r.upstream or a.upstream
    return upstream if upstream and not r.page and "alias" not in r.nginx and "return" not in r.nginx else ""


def _bare(site: Site) -> list[tuple[App, Route]]:
    """The path a route begins at, without its last slash, where it lies under another backend's route: that one's to
    answer. nginx would not send it there: it answers `/x` itself with a redirect to `/x/` whenever a proxied `/x/` is
    declared — and a service whose own path is `/x` sends that back, round and round until the browser gives up."""
    from dataclasses import replace

    every = [(a, r) for a in site.apps for r in a.routes if r.match in ("prefix", "priority") and _proxied(a, r)]
    said = {r.path for a in site.apps for r in a.routes if r.match == "exact"}
    out = []
    for _, r in every:
        bare = r.path.rstrip("/")
        around = [(a, q) for a, q in every if q is not r and bare.startswith(q.path)]
        if r.path.endswith("/") and around and bare not in said:
            a, q = max(around, key=lambda x: len(x[1].path))
            out.append((a, replace(q, path=bare, match="exact", note=f"not a redirect to {r.path}: it is {q.path}'s own")))
    return out


def _location(a: App, r: Route, name: str) -> list[str]:
    head = {"prefix": f"location {r.path}", "exact": f"location = {r.path}", "regex": f"location ~ {r.path}",
            "priority": f"location ^~ {r.path}"}[r.match]
    body = []
    if r.auth == "site":
        body.append("auth_request /_auth;")
        if a.audience:
            body.append("auth_request_set $auth_token $upstream_http_x_auth_token;")
        if r.signin:
            body.append("error_page 401 = @signin;")
    if r.limit:
        body.append(f"limit_req zone={name}_{r.limit} burst={r.burst} nodelay;")
    if upstream := _proxied(a, r):
        body.append(f"include snippets/{name}-proxy.conf;")
        # a token goes only where nginx minted one for this app; everywhere else it is cleared
        body.append("proxy_set_header X-Auth-Token $auth_token;" if r.auth == "site" and a.audience
                    else 'proxy_set_header X-Auth-Token "";')
        body.append(f"proxy_pass {upstream};")
    if r.body:
        body.append(f"client_max_body_size {r.body};")
    if r.stream:
        body += ["proxy_buffering off;", "proxy_cache off;", "proxy_read_timeout 360s;", "proxy_send_timeout 360s;"]
    body += [ln.strip() for ln in r.nginx.strip().splitlines() if ln.strip()]
    note = f"   # {r.note}" if r.note else ""
    return [f"{head} {{{note}", *[f"    {b}" for b in body], "}"]


def body_limit(site: Site) -> str:
    """The largest body a route of the site takes: the limit of the server, and of the router in front of it, so that
    what an app declares is not refused on the way to it. "" where no route says: nginx's own."""
    said = [r.body for a in site.apps for r in a.routes if r.body]
    return max(said, key=lambda b: octets(b) or float("inf"), default="")


def page_paths(site: Site, live: set[str] | None = None) -> set[str]:
    """The paths the site's shell answers (of the apps `live`: published; None: every one)."""
    return {r.path for a in site.apps if live is None or a.id in live for r in a.routes if r.page}


def render_public(site: Site, name: str, f) -> str:  # noqa: ANN001 — f: portal.facts.Facts
    """The locations of the public host: its app's service for every address, the built files of the pages' parts and of
    the apps that stand there. No location asks the sign-in, and a token is cleared from all: what is not here is not there."""
    if not site.public:
        return ""
    files = "add_header Cache-Control $asset_cache always;\nadd_header X-Content-Type-Options nosniff always;"
    out = [Route("/", auth="public", upstream=f"{site.public.upstream}/{site.public.id}/public/", limit="api", burst=80, note="what anyone reads")]
    if site.shell:
        base = f"/apps/{site.shell.id}/"
        # the fonts are asked for by a page that has no origin too (a figure of a post, in its sandbox)
        out += [Route(f"{base}{part}/", auth="public", note=f"the pages' {part}",
                      nginx=f"alias {f.apps_root}/{site.shell.id}/{part}/;\n{files}\nadd_header Access-Control-Allow-Origin * always;")
                for part in ("shared", "fonts")]
    for a in site.apps:
        if a.open:
            root = a.static if isinstance(a.static, str) else f"{f.apps_root}/{a.id}"
            out += [Route(f"/apps/{a.id}", match="exact", auth="public", nginx=f"return 301 /apps/{a.id}/$is_args$args;"),
                    Route(f"/apps/{a.id}/api/", auth="public", nginx="return 404;", note="nobody has an account here: what is made stays in the browser"),
                    Route(f"/apps/{a.id}/", auth="public", note=f"{a.id}, for whoever comes",
                          nginx=f"alias {root.rstrip('/')}/;\nindex index.html;\n{files}\nadd_header Content-Security-Policy \"{OPEN_CSP.replace('SITE', f.issuer)}\" always;")]
    return "\n".join(line for r in out for line in _location(site.public, r, name)) + "\n"


# An app that stands on the public host runs its own files and reaches no other place than the site (SITE), which tells the
# frame who is reading (web/frame/frame.ts askReader) and that host nothing else; a post may hold it in a frame.
OPEN_CSP = "default-src 'self'; connect-src 'self' SITE; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; font-src 'self' data:; worker-src 'self' blob:; object-src 'none'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'"


def render_locations(site: Site, name: str, live: set[str] | None = None) -> str:
    """Every app's locations. An app's page paths only if it is `live` (its build and the shell's are published:
    until then those paths stay with whatever served them before). None: every one."""
    from dataclasses import replace

    out = ["# Generated by the installer (portal/deploy.py) from the site file: edit that, not this.",
           "# Included inside the site's server block."]
    taken = {(r.match, r.path) for a in site.apps if live is None or a.id in live for r in a.routes if r.page}
    for a in site.apps:
        routes = [r for r in a.routes if (not r.page or live is None or a.id in live)
                  and (r.page or (r.match, r.path) not in taken)]
        if not routes:
            continue
        if a.module and a.static and (live is None or a.id in live):  # what is no file of the app is a page of it: the shell's
            routes = [replace(r, nginx=r.nginx.replace(f" /apps/{a.id}/index.html;", f" /apps/{site.shell.id}/index.html;")) for r in routes]
        out += ["", f"# ── {a.id}: {a.title} " + "─" * max(0, 60 - len(a.id) - len(a.title))]
        for r in routes:
            out += _location(a, r, name)
    if bare := _bare(site):
        out += ["", "# ── a path that is one service's, and another route's without its last slash (portal/site.py _bare)"]
        for a, r in bare:
            out += _location(a, r, name)
    return "\n".join(out) + "\n"
