"""The site's services from the site file (portal/site.py, deploy/site.toml)."""
import json
import re
from pathlib import Path

import pytest

from .conftest import SITE
from portal import site
from portal.facts import facts

REPO = Path(__file__).resolve().parents[2]


def load():
    return site.load(SITE, facts(str(SITE)))


def test_the_shipped_file_declares_the_site():
    s = load()
    assert s.audiences == ("account", "blog", "calendar", "eq-sandbox", "inference", "mail", "refhandbook", "site", "today", "vault", "wordgen")
    assert {a.id for a in s.apps} >= {"account", "refhandbook", "site", "projects", "calendar", "vault"}
    pages = next(a for a in s.apps if a.id == "site")
    assert pages.pages == ("/", "/apps", "/app/", "/settings") and s.shell is pages  # the shell's own; the rest are the apps'
    assert pages.public and not pages.card
    # its files are public; each person's settings are in its store, behind the sign-in, for it alone
    assert pages.audience == "site" and pages.storage
    routes = {(r.match, r.path): r for r in pages.routes}
    assert routes[("exact", "/apps")].page and routes[("exact", "/settings")].page  # /apps/<id>/ stay the apps'
    assert routes[("prefix", "/apps/site/api/")].auth == "site" and routes[("prefix", "/apps/site/")].auth == "public"
    assert all(a.icon for a in s.apps if a.card)
    # the person's look: the kinds the settings page offers, each led by theme.css's own (no tokens redeclared)
    assert [k for k in site.LOOK_KINDS if s.look[k]] == list(site.LOOK_KINDS) and 0 in s.look["columns"]
    assert all(not (c.get("tokens") or c.get("light")) for c in (s.look[k][0] for k in site.LOOK_KINDS))
    assert s.look_in("en")["palette"][1]["label"] == "Forest" and "tr" not in s.look_in("ko")["palette"][1]


def test_the_connector_and_its_pages_are_one_app():
    """One backend, one app (2026-12-11): the graph, the approvals, the sandbox's files and the agents are the
    links of the app the connector is, and that app is named for the whole, not for one of its functions."""
    s = load()
    assert "agents" not in {a.id for a in s.apps}
    m = next(a for a in s.apps if a.id == "refhandbook")
    assert m.title == "MCP" and m.text("menu", "en") == "MCP"
    assert [ln.href for ln in m.links] == ["/handbook", "/approvals", "/sandbox", "/agents/files", "/agents/", "/agents/presets", "/agents/keys"]
    assert {"/mcp", "/handbook/api/", "/approvals/api/", "/agents/api/"} <= {r.path for r in m.routes}


def test_there_is_one_kind_of_app():
    """docs/frame.md §1.8: every page of the site is answered by the shell and drawn by the module the app names — none by a
    service on its own (site-frame U38: the approvals were, and kept a look and ways of their own through two fixes), and none
    by a document of an app's own (site-frame U26: apps were of two kinds, web/'s and the others)."""
    s = load()
    assert not [a.id for a in s.apps if a.static and a is not s.shell and not a.module]
    pages = {r.path: a.id for a in s.apps for r in a.routes if r.page}
    owner = lambda href: next((pages[p] for p in sorted(pages, key=len, reverse=True)  # noqa: E731
                               if href == p or (p.endswith("/") and p != "/" and href.startswith(p))), None)
    stray = [(a.id, ln.href) for a in s.apps if a is not s.shell for ln in a.links if owner(ln.href) != a.id]
    assert not stray, stray
    for a in s.apps:  # every app is a build of its own, in its folder or its repository; none is drawn by the site's
        if a.module:
            assert a.module == f"/apps/{a.id}/app.js" and a.build and a.pages
    # what the frame is told: the module and the paths, for whoever may see the app
    assert {"app": "wordgen", "module": "/apps/wordgen/app.js", "paths": ["/apps/wordgen/"]} in s.pages_for()


@pytest.mark.parametrize("text, why", [
    ('id = "a"\ntitle = "A"\nmodule = "/m.js"', "name their paths"),
    ('id = "a"\ntitle = "A"\nmodule = "m.js"\npages = ["/a"]', "absolute path"),
    ('id = "a"\ntitle = "A"\npages = ["/a"]', "need the module"),
    ('id = "a"\ntitle = "A"\nstatic = true\npages = ["/a"]', "one shell"),
])
def test_an_apps_pages_are_declared_whole(tmp_path, text, why):
    f = tmp_path / "site.toml"
    f.write_text(f'[[app]]\nid = "s"\ntitle = "S"\nstatic = true\npublic = true\npages = ["/"]\n[[app]]\n{text}\n')
    with pytest.raises(site.SiteError, match=why):
        site.load(f, facts(str(SITE)))


def test_a_hosted_apps_address_is_the_shells_and_its_files_its_own():
    out = site.render_locations(load(), "m00nny", live={"site", "wordgen"})
    block = _blocks(out)
    assert block("location = /apps/wordgen/").strip().endswith("rewrite ^ /apps/site/index.html last;")
    files = block("location /apps/wordgen/")
    assert "auth_request /_auth;" in files and "alias /var/www/m00nny/apps/wordgen/;" in files
    assert "try_files $uri /apps/site/index.html;" in files  # what is no file of the app is a page of it
    # a build from before the module (or none yet): the app stays the document it was
    own = _blocks(site.render_locations(load(), "m00nny", live={"site"}))
    assert "try_files $uri /apps/wordgen/index.html;" in own("location /apps/wordgen/")


def test_the_catalog_speaks_of_each_app_as_a_product():
    """docs/apps-vault-calendar.md §1: a product name (no status in brackets, no middle-dot pairing), a
    tagline of one line, an introduction of a sentence or three, tags from the vocabulary — in both languages."""
    s = load()
    for a in s.apps:
        if not a.card:
            continue
        for lang in ("ko", "en"):
            title, tagline, about = a.text("title", lang), a.text("description", lang), a.text("about", lang)
            assert "(" not in title and "·" not in title and len(title) <= 24, (a.id, lang, title)
            assert 0 < len(tagline) <= 48 and "\n" not in tagline and not tagline.endswith("."), (a.id, lang, tagline)
            assert 1 <= about.count(".") <= 3 and len(about) <= 240, (a.id, lang, about)
        assert set(a.tags) <= set(site.TAGS) and (a.tags or not a.optional), a.id  # every app in the catalog has a tag
    assert [t for t in site.TAGS] == ["연구", "글쓰기", "AI", "도구", "일정", "자료"]


def test_a_service_app_declares_its_widgets_pages_and_routes():
    s = load()
    cal = next(a for a in s.apps if a.id == "calendar")
    assert cal.audience == "calendar" and cal.upstream.endswith(":8120") and cal.links[0].href == "/calendar"
    assert [(w.id, w.href, w.size) for w in cal.widgets] == [("today", "/apps/calendar/widgets.js", "2x1"),
                                                            ("upcoming", "/apps/calendar/widgets.js", "1x2"),
                                                            ("month", "/apps/calendar/widgets.js", "2x2")]
    # the to-dos: an app of their own over the calendar service (the pages app's page, no route besides it)
    todo = next(a for a in s.apps if a.id == "todo")
    assert todo.default and todo.links[0].href == "/todo" and all(r.page for r in todo.routes if not r.path.startswith("/apps/"))
    assert [(w.id, w.href, w.size, w.was) for w in todo.widgets] == [("tasks", "/apps/todo/widgets.js", "1x2", "calendar/tasks"),
                                                                     ("late", "/apps/todo/widgets.js", "1x1", "")]
    routes = {r.path: r for r in cal.routes}
    assert not routes["/calendar/api/"].signin and routes["/calendar/feed/"].auth == "public"
    # CalDAV: public (the service answers its own 401 with Basic), a body for an event, and the discovery redirect
    assert routes["/calendar/dav/"].auth == "public" and not routes["/calendar/dav/"].signin and routes["/calendar/dav/"].body
    wk = routes["/.well-known/caldav"]
    assert wk.match == "exact" and wk.auth == "public" and wk.nginx.startswith("return 301 /calendar/dav/")
    assert "location = /.well-known/caldav" in site.render_locations(s, "m00nny")
    assert cal.default and vault.default if (vault := next(a for a in s.apps if a.id == "vault")) else False
    vault = next(a for a in s.apps if a.id == "vault")
    assert vault.audience == "vault" and vault.upstream.endswith(":8110")
    assert [(w.id, w.size) for w in vault.widgets] == [("recent", "1x2"), ("tags", "1x2"), ("home", "2x2")]
    assert {r.path: r.body for r in vault.routes if not r.page and not r.path.startswith("/apps/")} == {"/vault/api/": "5m"}  # beside its own files
    projects = next(a for a in s.apps if a.id == "projects")
    assert not projects.audience and all(r.page for r in projects.routes if not r.path.startswith("/apps/")) and projects.widgets[0].href == "/apps/projects/widgets.js"
    assert next(a for a in s.apps if a.id == "account").links[0].href == "/account/"  # the projects link became an app
    board = next(a for a in s.apps if a.id == "board")  # the public board: the handbook's API, the pages app's page
    assert board.audience == "refhandbook" and board.upstream.endswith(":8765") and board.links[0].href == "/board" and board.default
    assert [(w.id, w.href) for w in board.widgets] == [("news", "/apps/board/widgets.js")]
    assert [(r.path, r.signin) for r in board.routes if not r.page and not r.path.startswith("/apps/")] == [("/board/api/", False)]


def _blocks(out):
    blocks = dict(re.findall(r"(location [^{]+)\{(.*?)\n\}", out, re.S))

    def block(head):
        return next(v for k, v in blocks.items() if k.strip().split("   #")[0].strip() == head)
    return block


def test_the_pages_take_their_paths_only_once_published():
    before = _blocks(site.render_locations(load(), "m00nny", live=set()))  # the pages app not published yet
    assert "proxy_pass http://127.0.0.1:8080;" in before("location /account/")  # the portal's own pages still
    out = site.render_locations(load(), "m00nny", live={"site", "account", "refhandbook"})
    after = _blocks(out)
    for page in ("location = /", "location /account/", "location /agents/"):
        assert after(page).strip().endswith("rewrite ^ /apps/site/index.html last;") and "auth_request" not in after(page)
    assert out.count("location /account/ {") == 1  # the portal's /account/ gave way, its API and public pages did not
    assert "proxy_pass http://127.0.0.1:8080;" in after("location /account/api/")
    assert "auth_request" not in after("location /apps/site/")  # the pages' files are public; the APIs are not


def test_only_the_routes_minted_for_receive_a_token():
    out = site.render_locations(load(), "m00nny")
    block = _blocks(out)
    assert "proxy_set_header X-Auth-Token $auth_token;" in block("location /account/api/")
    assert "proxy_pass http://127.0.0.1:8080;" in block("location /account/api/")  # @@upstream:portal@@
    for api in ("location /agents/api/", "location /approvals/api/"):
        assert "proxy_set_header X-Auth-Token $auth_token;" in block(api)
    for public in ("location = /account/request", "location /mcp", "location ^~ /.well-known/oauth-",
                   "location ~ ^/(register|authorize|token|revoke)$"):
        assert 'proxy_set_header X-Auth-Token "";' in block(public) and "auth_request" not in block(public)
    assert "proxy_buffering off;" in block("location /mcp")
    m = site.render_map(load(), "m00nny")
    assert "~^/approvals/api(/|\\?|$)" in m and "~^/agents/api(/|\\?|$)" in m and "~^/login(\\?|$)" in m
    assert "zone=m00nny_login" in m


def test_the_invitation_sign_up_is_public_and_throttled():
    out = site.render_locations(load(), "m00nny")
    block = re.search(r"location /account/join/ \{.*?\n\}", out, re.S).group(0)
    assert "auth_request" not in block and "zone=m00nny_login" in block and 'X-Auth-Token "";' in block


@pytest.mark.parametrize("bad, message", [
    ('[[app]]\nid = "x"\ntitle = "X"\nupstream = "http://a"\n[app.route]\n"/a" = {}\n[[app]]\nid = "y"\ntitle = "Y"\nupstream = "http://a"\n[app.route]\n"/a" = {}\n',
     "declared twice"),
    ('[[app]]\nid = "x"\ntitle = "X"\ncolour = "red"\n', "unknown fields"),
    ('[[app]]\nid = "x"\ntitle = "X"\nupstream = "http://a"\n[app.route]\n"/a" = { limit = "huge" }\n', "limit"),
    ('[[app]]\nid = "x"\ntitle = "X"\n[app.route]\n"/a" = {}\n', "no upstream"),
    ('[[app]]\nid = "x"\ntitle = "X"\naudience = "Bad Name"\n', "audience"),
    ('[[app]]\nid = "x"\ntitle = "X"\nupstream = "http://a"\n[app.route]\n"/a;}" = {}\n', "no braces"),
    ('[[app]]\nid = "x"\ntitle = "X"\nupstream = "@@upstream:nope@@"\n', "no role"),
    ('[[app]]\nid = "x"\ntitle = "@@nothing@@"\n', "unknown placeholder"),
    ('[[app]]\nid = "x"\ntitle = "X"\ntags = ["연구", "nope"]\n', "tags are among"),
    ('[[app]]\nid = "x"\ntitle = "X"\n[app.en]\ntags = ["x"]\n', "unknown words"),
    ('[[app]]\nid = "x"\ntitle = "X"\nconnect = 3\n', "one address, or a table"),
    ('[[app]]\nid = "x"\ntitle = "X"\n[app.connect]\na = 3\n', "an address"),
    ('[[app]]\nid = "x"\ntitle = "X"\n[[app.route]]\npath = "/a"\n', "route is a table by name"),  # the form before app.toml
    ('[[app]]\nid = "x"\ntitle = "X"\n[app.route]\n"/a" = { as = "page" }\n', "as is one of"),
    ('[[app]]\nid = "x"\ntitle = "X"\n[app.route]\n"/a" = { to = "/b", body = "1m" }\n', "no more than `to`"),
    ('[[app]]\nid = "x"\ntitle = "X"\n[app.link]\nhelp = "/help"\n', "no word in"),
    ('[[app]]\nid = "x"\ntitle = "X"\n[app.ko.widget]\ntoday = { title = "오늘" }\n', "unknown names"),  # a word for what the app does not declare
    ('[look]\ncolumns = [3]\n', "unknown tables"),  # the look has a file of its own
])
def test_a_bad_entry_is_refused_before_anything_is_written(tmp_path, bad, message):
    f = tmp_path / "site.toml"
    f.write_text(bad)
    with pytest.raises(site.SiteError, match=message):
        site.load(f, facts(str(SITE)))


@pytest.mark.parametrize("bad, message", [
    ('shadow = []\n', "unknown fields"),
    ('corner = [{ id = "x", name = "X", tokens = { radius = "1px; } body { color: red" } }]\n', "without"),
    ('[palette.x]\nname = "X"\nlight = { accent = "#000" }\ndark = {}\n', "the same tokens"),
    ('columns = [3, 40]\n', "columns"),
    ('type = ["nowhere"]\n', "no such font"),
    ('[font]\nx = { name = "X", group = "sans", css = "X" }\n', "no list names"),
])
def test_a_bad_look_is_refused(tmp_path, bad, message):
    f = tmp_path / "site.toml"
    f.write_text("")
    f.with_name("look.toml").write_text(bad)
    with pytest.raises(site.SiteError, match=message):
        site.load(f, facts(str(SITE)))


def test_an_app_gives_its_ways_to_connect(tmp_path):
    """`connect`: one line (a string), or one labelled address per client; {user} is the person looking."""
    smb = next(a for a in load().apps if a.id == "smb")
    assert [c.value for c in smb.code] == ["net use \\\\samba.m00nny.kr\\{user} /TCPPORT:38445",
                                          "\\\\samba.m00nny.kr\\{user}", "smb://samba.m00nny.kr:38445/{user}",
                                          "smb://samba.m00nny.kr:38445/"]
    assert [c.label_in("en") for c in smb.code] == ["Windows — once, in the Command Prompt (Windows 11 24H2 or later)",
                                                    "Windows — from then on, in Explorer's address bar",
                                                    "macOS — in Finder's Connect to Server · Linux — in the file manager's address bar",
                                                    "macOS · Linux — the list of storages (yours and your projects')"]
    assert smb.code[0].label_in("ko").startswith("Windows") and smb.text("title", "en") == "SMB Storage"
    f = tmp_path / "site.toml"
    f.write_text('[[app]]\nid = "x"\ntitle = "X"\nconnect = "ssh x.example"\n')
    (x,) = site.load(f, facts(str(SITE))).apps
    assert [(c.label, c.value) for c in x.code] == [("", "ssh x.example")]


def test_the_main_pages_cards_follow_groups_down_to_each_link():
    s = site.Site((site.App("acct", "Account", links=(site.Link("Mine", "/a/"), site.Link("Users", "/a/admin", ("admin",)))),
                   site.App("lab", "Lab", groups=("admin",))))
    cards = s.cards({"user"})
    assert [a.id for a in cards] == ["acct"] and [ln.label for ln in cards[0].links] == ["Mine"]
    cards = s.cards({"admin"})
    assert [a.id for a in cards] == ["acct", "lab"] and [ln.label for ln in cards[0].links] == ["Mine", "Users"]


def test_the_site_file_offers_the_admin_pages_to_admins_only():
    acct = next(a for a in site.load(SITE, facts(str(SITE))).apps if a.id == "account")
    admin = {ln.label: ln.groups for ln in acct.links}
    assert admin["내 계정"] == () and "admin" in admin["사용자 관리"] and "helpdesk" in admin["사용자 관리"]


def test_the_menu_follows_groups():
    s = site.Site((site.App("a", "A", menu="A", links=(site.Link("A", "/a"),)), site.App("b", "B", menu="B", groups=("admin",))))
    assert [ln.label for ln in s.menu({"user"})] == ["A"]
    assert [ln.label for ln in s.menu({"admin"})] == ["A", "B"]


def _luminance(hex_: str) -> float:
    c = [int(hex_.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)] if len(hex_) == 7 else [int(x * 2, 16) / 255 for x in hex_.lstrip("#")]
    lin = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_every_palette_of_the_look_reads_in_both_themes():
    """docs/frame.md §1.3: a palette the site file declares redeclares the accent tokens over theme.css; in each theme
    every pairing the parts make of them (a button's text on it and on its hover, a link or a secondary button on the
    page and on a card, a hover on the soft accent) is at least 4.5:1, as theme.css's own palette is."""
    import re as _re
    from pathlib import Path

    theme = (Path(__file__).resolve().parents[2] / "src/portal/static/theme.css").read_text()
    blocks = {"light": _re.search(r":root \{(.*?)\n\}", theme, _re.S).group(1), "dark": _re.search(r':root\[data-theme="dark"\] \{(.*?)\n\}', theme, _re.S).group(1)}
    base = {}
    for scheme, block in blocks.items():
        tokens = dict(_re.findall(r"--([a-z-]+):\s*(#[0-9a-f]{3,6}\b|var\(--[a-z-]+\))", blocks["light"] + block))
        base[scheme] = {name: tokens.get(value[6:-1], value) if value.startswith("var(") else value
                        for name, value in tokens.items()}
    look = load().look
    pairs = [("accent-text", "accent"), ("accent-text", "accent-hover"), ("accent", "bg"), ("accent", "card"), ("accent-hover", "accent-soft"), ("accent", "accent-soft")]
    low = []
    for p in [{"id": "theme.css", "light": {}, "dark": {}}, *look["palette"]]:
        for scheme in ("light", "dark"):
            t = {**base[scheme], **p[scheme]}
            for fg, bg in pairs:
                r = _contrast(t[fg], t[bg])
                if r < 4.5:
                    low.append(f"{p['id']} {scheme}: {fg} on {bg} {r:.2f}")
    assert not low, "palettes below 4.5:1:\n" + "\n".join(low)


def _host(tmp_path, name, text, local=""):
    """A site file in a directory of its own, with this host's site.local.toml beside it (facts() is kept per path)."""
    d = tmp_path / name
    d.mkdir()
    (d / "site.toml").write_text(text)
    if local:
        (d / "site.local.toml").write_text(local)
    return d / "site.toml"


def test_an_app_of_another_host_is_in_the_site_only_where_this_host_gives_its_keys(tmp_path):
    """`requires` (docs/inference.md §2): the [site] keys that only this host has (site.local.toml). Without every one of
    them the app is not in the site — no card, route or audience — and its placeholders are never asked for; with them
    it is there, filled, and its token goes only to it."""
    entry = ('[[app]]\nid = "x"\ntitle = "X"\naudience = "x"\nrequires = ["x_upstream", "x_cert"]\n'
             'upstream = "@@x_upstream@@/"\n[app.route."/x/api/"]\nstream = true\n'
             'nginx = "proxy_ssl_certificate @@x_cert@@;"\n')
    for name, local in [("none", ""), ("one", '[site]\nx_upstream = "https://gpu.example:8443"\n'),
                        ("empty", '[site]\nx_upstream = "https://gpu.example:8443"\nx_cert = ""\n')]:
        f = _host(tmp_path, name, entry, local)
        s = site.load(f, facts(str(f)))
        assert s.apps == () and s.audiences == (), name
    f = _host(tmp_path, "both", entry, '[site]\nx_upstream = "https://gpu.example:8443"\nx_cert = "/etc/m/x.pem"\n')
    s = site.load(f, facts(str(f)))
    (x,) = s.apps
    assert x.requires == ("x_upstream", "x_cert") and x.upstream == "https://gpu.example:8443/" and s.audiences == ("x",)
    block = _blocks(site.render_locations(s, "m00nny"))("location /x/api/")
    assert "proxy_pass https://gpu.example:8443/;" in block and "proxy_ssl_certificate /etc/m/x.pem;" in block
    assert "proxy_set_header X-Auth-Token $auth_token;" in block and "proxy_buffering off;" in block
    for bad in ('requires = "x_upstream"', 'requires = ["X-Up"]', "requires = [3]"):
        f = _host(tmp_path, f"bad{abs(hash(bad))}", f'[[app]]\nid = "y"\ntitle = "Y"\n{bad}\n')
        with pytest.raises(site.SiteError, match="requires"):
            site.load(f, facts(str(f)))


def test_a_route_of_another_host_is_in_the_site_only_where_this_host_gives_its_keys(tmp_path):
    """A route's own `requires` (docs/inference.md §2): without every key the route alone is left out, before its
    placeholders are filled, and the app is there with its other routes and its audience; with them it is there, filled."""
    entry = ('[[app]]\nid = "x"\ntitle = "X"\naudience = "x"\nupstream = "http://127.0.0.1:9100/"\n'
             '[app.route."/x/api/"]\nstream = true\nrequires = ["x_upstream", "x_cert"]\nupstream = "@@x_upstream@@/"\n'
             'nginx = "proxy_ssl_certificate @@x_cert@@;"\n[app.route."/x/own/"]\n')
    for name, local in [("none", ""), ("one", '[site]\nx_upstream = "https://gpu.example:8443"\n')]:
        f = _host(tmp_path, f"r{name}", entry, local)
        s = site.load(f, facts(str(f)))
        (x,) = s.apps
        assert [r.path for r in x.routes] == ["/x/own/"] and s.audiences == ("x",), name
        out = site.render_locations(s, "m00nny")
        assert "location /x/own/ {" in out and "/x/api/" not in out and "@@" not in out, name
    f = _host(tmp_path, "rboth", entry, '[site]\nx_upstream = "https://gpu.example:8443"\nx_cert = "/etc/m/x.pem"\n')
    s = site.load(f, facts(str(f)))
    (x,) = s.apps
    assert [(r.path, r.requires) for r in x.routes] == [("/x/api/", ("x_upstream", "x_cert")), ("/x/own/", ())]
    block = _blocks(site.render_locations(s, "m00nny"))("location /x/api/")
    assert "proxy_pass https://gpu.example:8443/;" in block and "proxy_ssl_certificate /etc/m/x.pem;" in block
    bad = '[[app]]\nid = "y"\ntitle = "Y"\nupstream = "http://127.0.0.1:9100/"\n[app.route."/y/"]\nrequires = "y_up"\n'
    f = _host(tmp_path, "rbad", bad)
    with pytest.raises(site.SiteError, match="route '/y/': requires"):
        site.load(f, facts(str(f)))


INFERENCE = {"inference_upstream": "https://gpu1.example.org:8443", "inference_ca": "/etc/m00nny/inference/ca.pem",
             "inference_cert": "/etc/m00nny/inference/web.pem", "inference_key": "/etc/m00nny/inference/web.key"}


def test_the_chat_is_an_app_where_the_host_reaches_an_inference_server(tmp_path):
    """docs/inference.md: the chat (/chat) is in the shipped file on every host, each person's conversations in the
    app's store; the inference server's API is there only where this host gives its address and the certificates to
    reach it (elsewhere the chat answers on the person's keys, §6): the server's /v1/, through the sign-in with a token
    for `inference` alone, over TLS with this host's client certificate, streamed."""
    bare = load()  # a host without the four keys: the app, its pages and its store, and no route to a server
    chat = next(a for a in bare.apps if a.id == "inference")
    assert chat.pages == ("/chat", "/chat/") and chat.storage and not chat.requires and "/chat/api/" not in {r.path for r in chat.routes}
    out = site.render_locations(bare, "m00nny")
    assert "location /apps/inference/api/ {" in out and "location /chat/api/" not in out and "inference_" not in out
    local = "[site]\n" + "".join(f'{k} = "{v}"\n' for k, v in INFERENCE.items())
    f = _host(tmp_path, "gpu", SITE.read_text(), local)
    s = site.load(f, facts(str(f)))
    chat = next(a for a in s.apps if a.id == "inference")
    assert chat.module == "/apps/inference/app.js" and chat.pages == ("/chat", "/chat/") and chat.links[0].href == "/chat" and chat.storage
    assert chat.audience == "inference" and "inference" in s.audiences and chat.icon and chat.text("title", "en") == "Chat"
    out = site.render_locations(s, "m00nny")
    api = _blocks(out)("location /chat/api/")
    assert "auth_request /_auth;" in api and "proxy_set_header X-Auth-Token $auth_token;" in api
    assert "proxy_pass https://gpu1.example.org:8443/;" in api and "proxy_buffering off;" in api
    for line in (f"proxy_ssl_certificate {INFERENCE['inference_cert']};", f"proxy_ssl_certificate_key {INFERENCE['inference_key']};",
                 f"proxy_ssl_trusted_certificate {INFERENCE['inference_ca']};", "proxy_ssl_verify on;"):
        assert line in api, line
    assert "error_page 401 = @signin;" not in api  # a page's fetch hears its 401 as JSON
    assert "location /apps/inference/api/ {" in out  # the conversations: each person's store
    assert "inference;" in site.render_map(s, "m00nny")


def test_the_lock_file_knows_every_app():
    """`npm ci` (docs/site.md, "Installing") refuses a lock that lacks a workspace: a new app goes into it with `npm install --package-lock-only`."""
    lock = json.loads((REPO / "package-lock.json").read_text())["packages"]
    apps = {str(p.parent.relative_to(REPO)): json.loads(p.read_text()) for p in [REPO / "web" / "package.json", *(REPO / "apps").glob("*/package.json")]}
    said = lambda d: {k: d.get(k, {}) for k in ("dependencies", "devDependencies")}  # noqa: E731
    assert not [a for a, d in apps.items() if a not in lock or said(lock[a]) != said(d) or f"node_modules/{d['name']}" not in lock]
