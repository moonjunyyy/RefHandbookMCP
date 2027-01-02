"""The site frame (docs/frame.md): what the sign-in serves to every page and app, what the site file
may declare for the main page, and the rules the pages' code is held to.

C1 the parts and the pages name no colour outside the tokens; C2 the person's theme reaches the
frame's answer; C5 widgets are validated and resolved; C6 the pages have no page-head explanations,
no explanatory paragraphs on the pages this bundle rewrote (and no more than before on the others),
and no links dressed as buttons there."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from portal import site
from portal.config import Settings
from portal.facts import facts
from portal.sso import create_app
from . import front
from .conftest import SITE
from .front import ROOT, STATIC, WEB
from .front import ours as _ours
from .test_app import FakeKerberos
from .test_sso import ISS, sign_in

COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?)\(")


# ── C1: colour lives in the tokens only ───────────────────────────────────

def test_the_tokens_are_the_only_place_a_colour_is_named():
    """theme.css declares the colours; the other sheets — an app's own too —, the frame and the pages refer to them by name."""
    assert COLOUR.search((STATIC / "theme.css").read_text()), "theme.css holds the colours"
    offenders = []
    for p in [*(p for p in front.sheets() if p.name != "theme.css"), *front.sources()]:
        for n, line in enumerate(p.read_text().splitlines(), 1):
            if COLOUR.search(line) and "i18n: data" not in line and "colour: ok" not in line:
                offenders.append(f"{p.relative_to(ROOT)}:{n}: {line.strip()[:90]}")
    assert not offenders, "colours outside theme.css:\n" + "\n".join(offenders)


SPACE = re.compile(r"(?:^|[;{])\s*(?:padding|margin|gap|row-gap|column-gap)(?:-[a-z]+)?\s*:\s*([^;}]+)", re.M)
PX = re.compile(r"\d+(?:\.\d+)?px")
RATCHET_PX = 32  # px literals left in the parts' spacing declarations (hairlines of 1-3px): only down from here
PART_SHEETS = [p for p in front.sheets() if p.name in ("parts.css", "chrome.css", "widgets.css") or STATIC not in p.parents]


_HAIRLINE = 3
_LENGTH_PX = re.compile(r"(?<![\w.-])(\d+(?:\.\d+)?)px")
_NOT_A_SIZE = re.compile(r"^(border(-\w+)*|outline(-\w+)*|box-shadow|text-shadow|filter|backdrop-filter|transition|animation|letter-spacing|"
                         r"stroke(-\w+)*|text-underline-offset)$")
# What may still name a length in px past a hairline, and why (docs/frame.md §1.6): everything else is the window's scale.
_KEPT_PX = {"--shadow-pop": "a shadow's offset and blur", "--radius": "the person's corner (frame.ts writes it in px)",
            "--radius-s": "the person's corner", "--panel-radius": "the corner's cap", "--control-radius": "the corner's cap",
            "--grid-radius": "the corner's cap", "--reach": "the scale's own ends (360px, 1240px)",
            "--control-h": "a fingertip's least height (pointer: coarse)", "initial-value": "a registered property's fallback"}


def _declarations(text):
    """(selector, property, value) of a style sheet, @-rules flattened."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    out, stack, buf = [], [], ""
    for ch in text:
        if ch == "{":
            stack.append(buf.strip()); buf = ""
        elif ch == "}":
            if buf.strip() and stack:
                for decl in buf.split(";"):
                    if ":" in decl:
                        prop, value = decl.split(":", 1)
                        out.append((stack[-1], prop.strip(), value.strip()))
            if stack:
                stack.pop()
            buf = ""
        else:
            buf += ch
    return out


def test_every_size_follows_the_window():
    """docs/frame.md §1.6: every size of the site follows one measure of the window — the space a unit's multiples, the letters
    and what holds them in rem, a panel bound to the window in vh — so no length past a hairline is named in px, but for
    what _KEPT_PX names and the flow designer's picture (its blocks are measured in px by flows.ts)."""
    theme = (STATIC / "theme.css").read_text()
    assert "--window: min(100vw, 160vh)" in theme and "--reach:" in theme and "--u: calc(" in theme
    assert all(f"--s{i}: " in theme for i in range(1, 6)) and theme.count("var(--u)") >= 8  # the space: one unit's multiples
    stray = []
    for sheet in front.sheets():
        name = sheet.relative_to(ROOT)
        for sel, prop, value in _declarations(sheet.read_text()):
            if _NOT_A_SIZE.match(prop) or not any(float(n) > _HAIRLINE for n in _LENGTH_PX.findall(value)):
                continue
            if prop in _KEPT_PX or (".flow-" in sel and prop in ("font", "font-size")):
                continue
            stray.append(f"{name}: {sel[:60]} {{ {prop}: {value[:60]} }}")
    assert not stray, "lengths in px outside the window's scale:\n" + "\n".join(stray)


def test_space_is_a_token_scale():
    """R14 (docs/frame.md §5): paddings, margins and gaps are the scale theme.css declares (--s1..--s5, --pad, --gap),
    not numbers; what is left is a ratchet."""
    theme = (STATIC / "theme.css").read_text()
    assert all(f"--{k}:" in theme for k in ("s1", "s2", "s3", "s4", "s5", "pad", "gap", "icon", "icon-big", "cell"))
    parts = "".join(p.read_text() for p in PART_SHEETS)  # the header, the widgets' parts and the apps' own moved, the count did not
    n = sum(len(PX.findall(m.group(1))) for m in SPACE.finditer(parts))
    assert n <= RATCHET_PX, f"px literals in spacing declarations grew: {n} > {RATCHET_PX}"
    assert parts.count("var(--s") > 200  # the scale is what the parts use


RADIUS = re.compile(r"border-radius\s*:\s*([^;}]+)")


def test_corners_are_the_tokens_a_look_redeclares():
    """§1.3: the corners a person picks (--radius, --radius-s) reach every part — a corner in parts.css uses a size-limited token, a pill (999px), a circle (50%) or a hairline (≤ 3px), never a number of its own."""
    parts = "".join(p.read_text() for p in PART_SHEETS)
    own = [v.strip() for v in RADIUS.findall(parts)
           if any(not re.fullmatch(r"0|999px|50%|[0-3]px", w) for w in re.sub(r"var\(--(?:panel|control|grid|piece)-radius\)", "", v).split())]
    assert not own, f"corners of their own in parts.css: {own}"


APPS = ROOT / "apps"
SITE_ROUTE = re.compile(r"""href\s*[=:]\s*\{?\s*['"`]/(?:apps|settings)?/?['"`]""")


def _hosted_apps() -> list[tuple[Path, str]]:
    """Each hosted app whose sources are in this repository, with its sources (tests aside) and its page."""
    out = []
    for d in sorted(p for p in APPS.iterdir() if not p.is_symlink() and (p / "src").is_dir()):
        files = [f for f in sorted((d / "src").rglob("*")) if f.suffix in (".ts", ".tsx", ".css") and ".test." not in f.name and _ours(f)]
        page = d / "index.html"
        out.append((d, "\n".join(f.read_text() for f in files) + (page.read_text() if page.is_file() else "")))
    return out


def test_every_hosted_app_takes_the_chrome_from_the_frame():
    """docs/frame.md §1, §1.8: the site's header, menus, help and fonts are the frame's on every page — an app exports what
    draws its page into the element it is given, asks for the chrome only on a page of its own if it has one (npm run dev), and writes no
    link to the site's pages, no header bar, no font source, no message or prompt of its own."""
    apps = _hosted_apps()
    assert apps, "no hosted app with its sources here"
    for d, text in apps:
        if (d / "index.html").is_file():
            assert "chrome()" in text and "drawPage(" in text, f"{d.name} does not take the site's chrome"
        assert re.search(r"export default (?:(?:async )?function \w+\(host: HTMLElement, ctx: AppContext\)|app\((?:ctx|\(\)) =>)", text), f"{d.name} has no page module"
        assert not re.search(r"<header|window\.(?:confirm|prompt|alert)\(|createElement\('dialog'\)", text), f"{d.name} draws a part the frame has"
        found = SITE_ROUTE.search(text)
        assert not found, f"{d.name} links a page of the site itself: {found and found.group(0)}"
        assert not re.search(r"fonts\.(?:googleapis|gstatic)|@font-face", text), f"{d.name} loads a font of its own"
    assert "chrome.css" in (STATIC / "parts.css").read_text()  # the site's pages draw the same header


def test_a_list_is_put_in_order_by_carrying_its_rows():
    """docs/frame.md §1.7 R20: a turn is changed in one go. No row has buttons that send it a place up or down, and nothing trades two
    neighbours of a list: where people order things, the list is sortable() (web/frame/sort.ts)."""
    files = [p for p in [*(WEB / "frame").rglob("*.ts"), *(WEB / "src").rglob("*.ts"), *(WEB / "shared").rglob("*.ts"), *APPS.glob("*/src/**/*.ts")] if _ours(p) and "i18n" not in p.parts]
    trade = re.compile(r"\[(\w+)\[[^\]]+\], \1\[[^\]]+\]\] = \[\1\[")
    step = re.compile(r"(?:button|'button')\b.*'[↑↓▲▼←→]'\)")
    wrong = [f"{p.relative_to(ROOT)}:{n}" for p in files for n, line in enumerate(p.read_text().splitlines(), 1) if trade.search(line) or step.search(line)]
    assert not wrong, wrong
    assert "sortable(" in (WEB / "frame" / "parts.ts").read_text() and "sortable(" in (APPS / "refhandbook" / "src" / "grant.ts").read_text()


def test_the_page_help_has_one_place():
    """A guide's replay is an item of the person's menu in the site header, wherever guide() is called from:
    the frame puts it there, nothing hangs a help button on a page's element."""
    guide = (WEB / "frame" / "guide.ts").read_text()
    header = (WEB / "frame" / "parts.ts").read_text().split("export function header")[1].split("\nlet closing")[0]
    assert "setHelp(open)" in guide and "host.append" not in guide and "t('사용 안내')" not in guide
    assert "t('사용 안내')" in header.split("class: 'me'")[1]
    assert "body > header nav details > div button" in (STATIC / "chrome.css").read_text()


def test_nothing_the_site_file_declares_is_repeated_in_the_code():
    """R13/§4: which apps a new account starts with, and which sizes a cell may have, are the site file's and
    portal/site.py's declarations; the frame and the pages carry no copy of them."""
    s = site.load(SITE, facts(str(SITE)))
    ids = [a.id for a in s.apps if a.optional]
    frame_code = "\n".join(p.read_text() for p in (WEB / "frame").rglob("*.ts") if _ours(p))
    assert not [i for i in ids if f"'{i}'" in frame_code], "an app id is named in the frame code"
    pages = "\n".join(p.read_text() for p in front.pages()) + frame_code
    assert not [k for k in site.SIZES if f"'{k}'" in pages.replace("'1x1', cols: 1, rows: 1", "")], "a size id is named in the code"


def test_the_stylesheet_is_the_two_parts():
    """style.css (the name every page links) is the tokens and the parts, nothing of its own."""
    text = (STATIC / "style.css").read_text()
    assert '@import url("theme.css")' in text and '@import url("parts.css")' in text
    assert not re.search(r"^\s*[.#\w:\[][^{]*\{", text, re.M), "style.css declares no rule of its own"
    tokens = (STATIC / "theme.css").read_text()
    for name in ("--bg", "--card", "--soft", "--text", "--muted", "--line", "--accent", "--accent-hover", "--accent-text",
                 "--accent-soft", "--ok", "--bad", "--warn", "--shadow", "--serif", "--sans", "--mono", "--radius", "--radius-s"):
        assert f"{name}:" in tokens, name
    assert '[data-theme="dark"]' in tokens and ':root:not([data-theme="light"])' in tokens  # chosen, and the OS's


# ── C2: the theme reaches every page ──────────────────────────────────────

@pytest.fixture
def key():
    return Ed25519PrivateKey.generate()


@pytest.fixture
def app(tmp_path, key):
    s = Settings(session_secret="x" * 40, sso_secret="y" * 40, cookie_secure=False,
                 audit_log=str(tmp_path / "a.log"), sso_issuer=ISS, site_file=str(SITE))
    return create_app(s, FakeKerberos(), key)


def test_the_frame_tells_the_persons_theme_and_its_version(app):
    c = TestClient(app)
    me = c.get("/auth/api/v1/me").json()
    assert me["theme"] == "auto" and me["frame"] == site.FRAME
    assert set(me["look"]) == {*site.LOOK_KINDS, "columns", "fonts", "groups"} and me["look"]["palette"][0]["id"]  # what the settings offer
    assert me["look"]["fonts"].startswith("/") and set(me["look"]["groups"]) == set(site.FONT_GROUPS)  # where the open fonts are, their groups' words
    assert all(c["group"] in site.FONT_GROUPS and isinstance(c["fonts"], list) for k in site.FONT_KINDS for c in me["look"][k])
    assert c.get("/auth/api/v1/me", cookies={"theme": "dark"}).json()["theme"] == "dark"
    assert c.get("/auth/api/v1/me", cookies={"theme": "sepia"}).json()["theme"] == "auto"  # not a theme we have
    c, _ = sign_in(app)
    assert c.get("/auth/api/v1/me", cookies={"theme": "light"}).json()["theme"] == "light"


def test_signed_out_the_frame_shows_nothing_of_the_apps(app):
    """Signed out, the sign-in says who is there (no one) and nothing of the apps — no names, abouts or addresses;
    the main page then shows the way in only, and the header only the sign-in."""
    me = TestClient(app).get("/auth/api/v1/me").json()
    assert me["uid"] is None and me["cards"] == [] and me["menu"] == [] and me["title"]
    home = (WEB / "src" / "pages" / "home.ts").read_text()
    assert "widgetsOf(c)[0]))));" not in home.split("if (!frame.uid) {")[1].split("return;")[0]


def test_a_page_of_the_public_host_is_told_who_is_signed_in_and_no_other_page_is(app):
    """docs/blog.md: that host has no cookie of the site's, so its pages ask; nobody is an answer, not a refusal."""
    blog = "https://blog.m00nny.kr"
    signed, _ = sign_in(app)
    for c, uid in ((TestClient(app), None), (signed, "alice")):
        r = c.get("/auth/api/v1/reader", headers={"Origin": blog})
        assert r.status_code == 200 and r.json() == {"uid": uid} and r.headers["cache-control"] == "no-store"
        assert r.headers["access-control-allow-origin"] == blog and r.headers["access-control-allow-credentials"] == "true"
        for origin in ("null", "https://evil.example", ISS):
            assert "access-control-allow-origin" not in c.get("/auth/api/v1/reader", headers={"Origin": origin}).headers
    assert "access-control-allow-origin" not in signed.get("/auth/api/v1/me", headers={"Origin": blog}).headers  # that and nothing else


def test_connection_only_apps_open_their_information_page(app):
    c, _ = sign_in(app)
    cards = c.get('/auth/api/v1/me').json()['cards']
    assert all(c['href'] for c in cards)
    smb = next(x for x in cards if x['id'] == 'smb')
    assert smb['code'] and smb['href'] == '/app/smb'
    handbook = next(x for x in cards if x['id'] == 'refhandbook')  # it has a page of its own now: the knowledge graph
    assert handbook['code'] and handbook['href'] == '/handbook'


def test_the_sign_in_serves_the_frame(app):
    c = TestClient(app)
    for name, must in (("theme.js", "data-theme"), ("theme.css", "--bg:"), ("parts.css", ".card"), ("style.css", "@import"),
                       ("site.js", "export")):
        r = c.get(f"/auth/static/{name}")
        assert r.status_code == 200 and must in r.text, name
        # kept by the browser, which asks whether it changed: a page is fetched whole every time, its frame is not
        assert r.headers["cache-control"] == "no-cache", name
        assert c.get(f"/auth/static/{name}", headers={"If-None-Match": r.headers["etag"]}).status_code == 304, name
    assert c.get("/auth/login").headers["cache-control"] == "no-store"
    for page in ("/auth/login", "/"):
        assert 'src="/auth/static/theme.js"' in c.get(page).text  # before the stylesheet: no flash of the wrong theme


# ── C4, C5: optional apps and widgets ─────────────────────────────────────

def test_the_shipped_file_keeps_the_account_on_and_offers_a_widget():
    s = site.load(SITE, facts(str(SITE)))
    account = next(a for a in s.apps if a.id == "account")
    assert not account.optional and all(a.optional for a in s.apps if a.id != "account")
    eq = next(a for a in s.apps if a.id == "eq-sandbox")
    assert [(w.id, w.href, w.size) for w in eq.widgets] == [("boards", "/apps/eq-sandbox/widget.js", "1x1")]
    assert eq.widgets[0].text("title", "en") == "Recent boards" and eq.widgets[0].text("title", "ko") == "최근 작업판"


def test_the_frame_lists_each_apps_widgets(app):
    c, _ = sign_in(app)
    me = c.get("/auth/api/v1/me").json()
    eq = next(x for x in me["cards"] if x["id"] == "eq-sandbox")
    assert eq["optional"] is True and eq["widgets"] == [{"id": "boards", "title": "최근 작업판", "description": "최근에 연 작업판으로 바로",
                                                          "href": "/apps/eq-sandbox/widget.js", "size": "1x1"}]
    assert next(x for x in me["cards"] if x["id"] == "account")["optional"] is False
    assert eq["tags"] == ["연구", "도구"] and eq["about"].startswith("식의 부분을")
    en = c.get("/auth/api/v1/me", headers={"Accept-Language": "en"}).json()
    assert next(x for x in en["cards"] if x["id"] == "eq-sandbox")["tags"] == ["Research", "Tools"]


def test_the_frame_says_what_the_apps_are_to_each_other(app):
    """Where a thing of each kind opens, for whoever may open it, and what each app lends (docs/frame.md §1.9)."""
    out = TestClient(app).get("/auth/api/v1/me").json()
    assert out["kinds"] == {} == out["parts"]  # signed out: nothing of the apps
    c, _ = sign_in(app)
    me = c.get("/auth/api/v1/me").json()
    assert me["kinds"]["project"] == "/projects/{id}" and me["parts"]["todo"] == "/apps/todo/parts.js"
    assert "person" not in me["kinds"] and "person" in site.load(SITE, facts(str(SITE))).kinds_for({"admin"})  # an account's page is the administrators'


def test_the_frame_declares_the_sizes_and_the_default_apps(app):
    """R13 and §4: the frame reads which apps a new account starts with, and which sizes a cell may have,
    from the site file through /me — no list in the code."""
    c, _ = sign_in(app)
    me = c.get("/auth/api/v1/me").json()
    assert [c["id"] for c in me["cards"] if c["default"]] == ["projects", "today", "calendar", "todo", "vault", "files", "board", "blog"]  # the board: the notices reach everyone
    assert all(c["optional"] for c in me["cards"] if c["default"])
    assert me["sizes"] == [{"id": k, "cols": c, "rows": r} for k, (c, r) in site.SIZES.items()]
    # the grid's unit: one size is one unit (the icon tile, the first — the default), the others are whole cells
    assert me["grid"] == site.GRID and next(iter(site.SIZES.values())) == (1, 1)
    assert all(c % site.GRID == 0 and r % site.GRID == 0 for c, r in list(site.SIZES.values())[1:])
    assert all(w["size"] in site.SIZES for c in me["cards"] for w in c["widgets"])


def test_every_widget_says_what_it_is():
    """R12 (docs/frame.md §5): the person choosing a widget reads what it shows, in both languages."""
    s = site.load(SITE, facts(str(SITE)))
    for a in s.apps:
        for w in a.widgets:
            assert w.description and len(w.description) <= 80, (a.id, w.id)
            assert w.text("description", "en") != w.description, (a.id, w.id)  # it has its English


WIDGET = '[[app]]\nid = "x"\ntitle = "X"\nstatic = true\nwidgets = "w.js"\n[app.ko.widget]\nw = { title = "W" }\n'


@pytest.mark.parametrize("bad, message", [
    (WIDGET + '[app.widget]\nw = { size = "5x5" }\n', "size is one of"),
    ('[[app]]\nid = "x"\ntitle = "X"\nstatic = true\noptional = false\ndefault = true\n', "default is for an optional app"),
    (WIDGET.replace('widgets = "w.js"\n', "") + '[app.widget]\nw = {}\n', "needs id, title and module"),
    (WIDGET.replace('{ title = "W" }', "{}") + '[app.widget]\nw = {}\n', "needs id, title and module"),
    (WIDGET + '[app.widget]\nw = { colour = "red" }\n', "unknown fields"),
    (WIDGET.replace('"W" }', '"W", description = "' + "x" * 81 + '" }') + '[app.widget]\nw = {}\n', "one line"),
    (WIDGET + '[app.widget]\nw = {}\n[app.en.widget]\nw = { size = "2x2" }\n', "unknown words"),
    (WIDGET + '[app.widget]\n"Bad Id" = {}\n[app.en.widget]\n"Bad Id" = {}\n', "unknown names"),
    (WIDGET.replace("\nw = ", '\n"Bad Id" = ') + '[app.widget]\n"Bad Id" = {}\n', "widget id"),
    (WIDGET.replace("static = true", 'upstream = "http://a"') + '[app.widget]\nw = {}\n', "absolute path"),
])
def test_a_bad_widget_is_refused(tmp_path, bad, message):
    f = tmp_path / "site.toml"
    f.write_text(bad)
    with pytest.raises(site.SiteError, match=message):
        site.load(f, facts(str(SITE)))


def test_a_services_widget_names_its_own_path(tmp_path):
    f = tmp_path / "site.toml"
    f.write_text('[[app]]\nid = "x"\ntitle = "X"\nupstream = "http://a"\nwidgets = "/x/widget.js"\n[app.widget]\nw = { size = "2x1" }\n[app.ko.widget]\nw = { title = "W" }\n')
    s = site.load(f, facts(str(SITE)))
    assert s.apps[0].widgets[0].href == "/x/widget.js" and s.apps[0].widgets[0].size == "2x1"


# ── a widget's settings ([ask]): declared in the app's file, kept by a person with each place ──

ASK = WIDGET + '[app.widget]\nw = { ask = %s }\n[app.ask]\n'
DAYS = 'days = { default = "7", choices = ["3", "7"] }\n'
DAYS_KO = '[app.ko.ask]\ndays = { label = "기간", choices = { 3 = "사흘", 7 = "이레" } }\n'
CAL = 'cal = { from = { path = "/calendar/api/v1/calendars", list = "calendars", value = "id", label = "name" } }\n'


def test_a_widget_declares_its_settings(tmp_path):
    f = tmp_path / "site.toml"
    f.write_text(ASK % '["days", "cal"]' + DAYS + CAL + DAYS_KO + 'cal = { label = "캘린더", all = "모든 캘린더" }\n[app.en.ask]\n'
                 'days = { label = "Range", choices = { 3 = "3 days" } }\ncal = { label = "Calendar", all = "All calendars" }\n')
    days, cal = site.load(f, facts(str(SITE))).apps[0].widgets[0].params
    assert days.json("ko") == {"id": "days", "label": "기간", "default": "7", "choices": [{"value": "3", "label": "사흘"}, {"value": "7", "label": "이레"}]}
    assert days.json("en") == {"id": "days", "label": "Range", "default": "7", "choices": [{"value": "3", "label": "3 days"}, {"value": "7", "label": "이레"}]}
    assert cal.json("en") == {"id": "cal", "label": "Calendar", "default": "", "all": "All calendars",
                              "from": {"path": "/calendar/api/v1/calendars", "list": "calendars", "value": "id", "label": "name"}}
    assert cal.json("ko")["all"] == "모든 캘린더"


@pytest.mark.parametrize("bad, message", [
    (ASK % '["days"]' + 'days = {}\n' + DAYS_KO.replace(', choices = { 3 = "사흘", 7 = "이레" }', ""), "one of choices and from"),
    (ASK % '["days"]' + DAYS.replace('default = "7"', 'default = "9"') + DAYS_KO, "default is one of its choices"),
    (ASK % '["days"]' + DAYS.replace("{ ", '{ colour = "red", ', 1) + DAYS_KO, "unknown fields"),
    (ASK % '["days"]' + DAYS + DAYS_KO.replace("choices", 'all = "모두", choices'), "all goes with from"),
    (ASK % '["days"]' + DAYS + DAYS_KO.replace('7 = "이레"', '9 = "아흐레"'), "unknown values"),
    (ASK % '["cal"]' + CAL.replace("/calendar/api", "https://elsewhere") + '[app.ko.ask]\ncal = { label = "캘린더", all = "모두" }\n', "a path of the site"),
    (ASK % '["cal"]' + CAL + '[app.ko.ask]\ncal = { label = "캘린더" }\n', "the word for no filter"),
    (ASK % '["days", "days"]' + DAYS + DAYS_KO, "parameter id is declared twice"),
    (ASK % '["days"]' + DAYS + DAYS_KO + '[app.en.ask]\ndays = { title = "x" }\n', "unknown words"),
    (ASK % '["days"]' + DAYS, "a parameter needs an id"),  # no label in any language
    (ASK % '["weeks"]' + DAYS + DAYS_KO, "no such thing"),
    (ASK % "[]" + DAYS + DAYS_KO, "no widget asks"),
])
def test_a_bad_setting_is_refused(tmp_path, bad, message):
    f = tmp_path / "site.toml"
    f.write_text(bad)
    with pytest.raises(site.SiteError, match=message):
        site.load(f, facts(str(SITE)))


def test_the_frame_carries_a_widgets_settings(app):
    """A widget's settings reach the page through /me in the person's language; a widget without any is as before."""
    c, _ = sign_in(app)
    me = c.get("/auth/api/v1/me").json()
    widgets = {w["id"]: w for w in next(x for x in me["cards"] if x["id"] == "calendar")["widgets"]}
    assert [p["id"] for p in widgets["upcoming"]["params"]] == ["days", "calendar", "form"]
    todo = {w["id"]: w for w in next(x for x in me["cards"] if x["id"] == "todo")["widgets"]}
    assert [p["id"] for p in todo["tasks"]["params"]] == ["list"]  # which list a place shows: the viewer's own choice
    assert todo["tasks"]["was"] == "calendar/tasks" and "was" not in todo["late"]  # a place saved under the old address shows the same widget
    assert widgets["upcoming"]["params"][0]["default"] == "7" and widgets["upcoming"]["params"][1]["all"] == "모든 캘린더"
    en = c.get("/auth/api/v1/me", headers={"Accept-Language": "en"}).json()
    days = next(w for x in en["cards"] if x["id"] == "calendar" for w in x["widgets"] if w["id"] == "upcoming")["params"][0]
    assert days["label"] == "Range" and [o["label"] for o in days["choices"]] == ["3 days", "7 days", "14 days"]


def test_every_setting_is_said_in_both_languages():
    s = site.load(SITE, facts(str(SITE)))
    seen = 0
    for a in s.apps:
        for w in a.widgets:
            for p in w.params:
                seen += 1
                ko, en = p.json("ko"), p.json("en")
                assert en["label"] != ko["label"], (a.id, w.id, p.id)
                assert "all" not in ko or en["all"] != ko["all"], (a.id, w.id, p.id)
                assert all(x["label"] != y["label"] for x, y in zip(en.get("choices", []), ko.get("choices", []))), (a.id, w.id, p.id)
    assert seen  # the shipped file declares some


# ── C6: the pages are held to the rules ───────────────────────────────────

PAGES = WEB / "src" / "pages"
# explanatory paragraphs the pages still carry (docs/frame.md §5): the rewritten pages have none, and the
# others may only lose them. Raise a number here only with a reason in the same commit.
RATCHET = {"account.ts": 0, "agents.ts": 0, "flows.ts": 0, "projects.ts": 0, "approvals.ts": 0, "acts.ts": 0, "sandbox.ts": 0, "use.ts": 0, "schedule.ts": 0, "grant.ts": 0, "graph.ts": 0,
           "home.ts": 0, "apps.ts": 0, "settings.ts": 0, "shared.ts": 0, "files.ts": 0, "calendar.ts": 0, "vault.ts": 0, "board.ts": 0, "reports.ts": 0, "tree.ts": 0, "todo.ts": 0, "chat.ts": 0, "onkey.ts": 0, "blog.ts": 0, "block.ts": 0, "write.ts": 0, "look.ts": 0, "offers.ts": 0,
           "browse.ts": 0, "book.ts": 0, "kit.ts": 0, "reader.ts": 0, "folders.ts": 0, "lib.ts": 0, "libraries.ts": 0, "lens.ts": 0, "make.ts": 0, "paths.ts": 0, "look-worker.ts": 0, "policy.ts": 0, "same.ts": 0, "sort.ts": 0, "why.ts": 0, "names.ts": 0, "offer.ts": 0, "put.ts": 0, "signs.ts": 0, "review-setting.ts": 0, "list.ts": 0, "read.ts": 0, "paper.ts": 0, "rules.ts": 0, "phrases.ts": 0, "boxes.ts": 0, "connect.ts": 0, "entry.ts": 0,
           "day.ts": 0, "page.ts": 0, "pieces.ts": 0, "waiting.ts": 0, "notices.ts": 0}
EXPLANATION = re.compile(r"h\('p',\s*\{\s*class:\s*'(?:muted small|muted)'")


def test_a_page_head_carries_no_explanation():
    """What the page is for stands behind the i (`about`), not in the open: a sentence on every page is a page to rename."""
    for p in front.pages():
        for m in re.finditer(r"pageHead\(([^;]*?)\)\s*[,;)]", p.read_text(), re.S):
            args = re.sub(r"\babout: .*", "", m.group(1), flags=re.S)
            assert not re.search(r"\bt\('[^']{40,}'", args), f"{p.name}: pageHead carries a sentence: {args[:80]}"


FIELDS = re.compile(r"h\('div',\s*\{\s*class:\s*'fields'")


def _call(text: str, at: int) -> str:
    """The call that opens at `at`, to its closing parenthesis; what is quoted is passed over."""
    depth, quote, i = 0, "", at
    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\":
                i += 1
            elif c == quote:
                quote = ""
        elif c in "'`\"":
            quote = c
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return text[at:i + 1]
        i += 1
    return text[at:]


def test_a_text_field_is_never_a_cell_of_a_fields_grid():
    """docs/frame.md §1.7 R31: `.fields` sets short values side by side in columns, so a field of text set in it is cut to a
    column; it stands in a row of its own, and one for a paragraph and more is the long field (textarea.long: as wide as the
    dialog, which widens for it). The chat's settings and the calendar's event had theirs in the grid (2026-12-30)."""
    bad = []
    for p in front.sources():
        text = p.read_text()
        held = set(re.findall(r"const (\w+) = h\('textarea'", text))
        for m in FIELDS.finditer(text):
            call = _call(text, m.start())
            if "h('textarea'" in call or any(re.search(rf"\b{name}\b", call) for name in held):
                bad.append(f"{p.relative_to(ROOT)}:{text[:m.start()].count(chr(10)) + 1}")
    assert not bad, "a textarea in a .fields grid — give it a row of its own (class 'long' for a paragraph and more): " + ", ".join(bad)


# what a thing is at the moment, or which way it goes: said of a thing, never the name of one
STATE = frozenset("up down left right in out on off open shut closed now here new old late over under near far first last done past next "
                  "active current selected picked today other same more less wide low high ok bad warn".split())


def test_a_word_of_state_is_never_a_name_by_itself():
    """docs/frame.md §1.7 R33: a class that a shared sheet draws wherever it is met is the name of one thing, so a word many things
    may say of themselves stands with what says it (tr.up, .chip.warn). The way back to a list was `.up`, and the row to the folder
    above in every list of files (tr.up) was drawn as that link: one letter wide, its words one letter under another."""
    bad = []
    for sheet in sorted(STATIC.glob("*.css")):
        text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m[0].count("\n"), sheet.read_text(), flags=re.S)
        for m in re.finditer(r"([^{};]+)\{", text):
            for one in re.split(r",(?![^()]*\))", m[1]):
                name = re.fullmatch(r"\.([\w-]+)(?:::?[\w-]+(?:\([^)]*\))?)*", one.strip())
                if name and name[1] in STATE:
                    bad.append(f"{sheet.name}:{text[:m.end()].count(chr(10)) + 1} .{name[1]}")
    assert not bad, "a word of state drawn by itself — say it with its part, or give the part a name: " + ", ".join(bad)



def test_a_pair_never_sits_in_a_cell_of_a_fields_grid():
    """docs/frame.md §1.7 R32: a pair (.cols, 15rem a field) set in a cell of .fields (6.875rem) runs past the dialog's edge;
    it stands beside the grid. The calendar's event had its times in one (2026-12-30)."""
    bad = []
    for p in front.sources():
        text = p.read_text()
        held = set(re.findall(r"const (\w+) = h\('div',\s*\{\s*class:\s*'cols'", text))
        for m in FIELDS.finditer(text):
            call = _call(text, m.start())
            if re.search(r"class:\s*'cols'", call) or any(re.search(rf"\b{name}\b", call) for name in held):
                bad.append(f"{p.relative_to(ROOT)}:{text[:m.start()].count(chr(10)) + 1}")
    assert not bad, "a .cols pair in a .fields grid — set it beside the grid: " + ", ".join(bad)


def test_a_step_of_the_windows_history_is_the_frames():
    """docs/frame.md §1.7 R37: each step keeps where its page stood. A step taken past the frame keeps nothing of the one that is left, and an
    address written anew with no state forgets what its step was called: one came back to the top of the page, and of the list beside it."""
    bad = []
    for p in front.sources():
        text = p.read_text()
        if p.name != "place.ts" and "history.pushState(" in text:
            bad.append(f"{p.relative_to(ROOT)}: history.pushState — step(), go(), or ctx.move()")
        if "history.replaceState(null" in text:
            bad.append(f"{p.relative_to(ROOT)}: history.replaceState(null, …) — history.replaceState(history.state, …)")
    assert not bad, "\n".join(bad)


def test_explanations_only_go_down():
    counts = {p.name: len(EXPLANATION.findall(p.read_text())) for p in front.pages()}
    assert set(counts) == set(RATCHET), f"a page is missing from the ratchet: {sorted(set(counts) ^ set(RATCHET))}"
    over = {k: (v, RATCHET[k]) for k, v in counts.items() if v > RATCHET[k]}
    assert not over, f"explanatory paragraphs grew (page: now, allowed): {over}"


def test_no_link_is_dressed_as_a_button_on_the_rewritten_pages():
    pages = {p.name: p for p in front.pages()}
    for name in ("home.ts", "apps.ts", "settings.ts", "calendar.ts", "vault.ts"):
        text = pages[name].read_text()
        assert "class: 'button" not in text and "buttonLink(" not in text, f"{name}: a link dressed as a button"


def test_the_main_page_is_never_the_store():
    """The main page shows widgets or the app menu; turning apps on and off is the store's (/apps). With nothing on,
    the page is one action that goes there (docs/frame.md §4.2)."""
    text = (PAGES / "home.ts").read_text()
    assert "from './apps'" not in text and "catalog(" not in text
    assert "primaryLink('/apps'" in text


# ── §1.3: the open fonts ──────────────────────────────────────────────────

FONTS = WEB / "fonts.json"
FAMILY_TOKEN = {"type": "sans", "heading": "serif", "mono": "mono"}


def _look() -> dict:
    import tomllib
    return site.load(SITE, facts(str(SITE))).look


def _face(kind: str, c: dict) -> str:
    """The font list a choice sets its role to: its token, theme.css's own for a choice that redeclares nothing,
    a var(--role-default) read as theme.css's value."""
    role = FAMILY_TOKEN[kind]
    value = c["tokens"].get(role) or f"var(--{role}-default)"
    theme = (STATIC / "theme.css").read_text()
    for r in ("sans", "serif", "mono"):
        m = re.search(rf"--{r}-default:\s*([^;]+);", theme)
        value = value.replace(f"var(--{r}-default)", m.group(1) if m else "")
    return value


def test_the_open_fonts_are_declared_once():
    """§1.3: web/fonts.json is what the pages app ships (built from npm packages it depends on); a choice of the look
    names a font by its id and its family; nothing shipped is left unused, nothing named is missing."""
    import json
    catalog = {f["id"]: f for f in json.loads(FONTS.read_text())["fonts"]}
    deps = json.loads((WEB / "package.json").read_text())["devDependencies"]
    assert all(f["package"] in deps for f in catalog.values()), "a font whose package the pages app does not depend on"
    assert all(re.fullmatch(r"\d+\.\d+\.\d+", deps[f["package"]]) for f in catalog.values()), "a font package not pinned"
    assert "fonts: () => import('./scripts/fonts.mjs')" in (WEB / "build.mjs").read_text()
    look = _look()
    used = set()
    for kind in site.FONT_KINDS:
        for c in look[kind]:
            for f in c["fonts"]:
                assert f in catalog, f"look.{kind}.{c['id']} names {f}, which web/fonts.json does not ship"
                assert catalog[f]["family"] in " ".join([_face(kind, c), *c["tokens"].values()]), f"look.{kind}.{c['id']}: its tokens do not name {catalog[f]['family']}"
                used.add(f)
    assert set(catalog) == used, f"shipped and never offered: {sorted(set(catalog) - used)}"
    assert look["fonts"] == "/apps/site/fonts/"  # the pages app publishes its dist at /apps/site/


def test_a_font_choice_keeps_its_fallback_and_the_first_is_the_themes():
    """A font choice redeclares its role's token (--sans, --serif, --mono) with its own family first and the role's
    fallback after (or another role's token); the first choice of each kind is theme.css's own: it redeclares
    nothing and loads the open font theme.css names first (U15: the defaults load what they name, open fonts)."""
    theme = (STATIC / "theme.css").read_text()
    for role in ("sans", "serif", "mono"):
        assert f"--{role}-fallback:" in theme and f"--{role}-default:" in theme and f"--{role}: var(--{role}-default)" in theme
    look = _look()
    for kind in site.FONT_KINDS:
        import json
        catalog = {f["id"]: f for f in json.loads(FONTS.read_text())["fonts"]}
        first, *rest = look[kind]
        assert not first["tokens"], f"look.{kind}: the first choice is theme.css's own"
        lead = _face(kind, first).split(",")[0].strip().strip('"')
        assert [catalog[f]["family"] for f in first["fonts"]] == [lead], f"look.{kind}: the first choice loads {lead}, what theme.css names first"
        for c in rest:
            v = c["tokens"].get(FAMILY_TOKEN[kind], "")
            assert v, f"look.{kind}.{c['id']} does not redeclare --{FAMILY_TOKEN[kind]}"
            assert not c["fonts"] or re.search(r"var\(--(?:sans|serif|mono)-fallback\)$", _face(kind, c)), f"look.{kind}.{c['id']}: an open font keeps the fallback"


@pytest.mark.parametrize("bad,message", [
    ('[[look.type]]\nid = "a"\nlabel = "A"\n[[look.type]]\nid = "b"\nlabel = "B"\ngroup = "fancy"\n', "group is one of"),
    ('[[look.type]]\nid = "a"\nlabel = "A"\ngroup = "sans"\nfonts = ["Bad Id"]\n', "fonts are ids"),
    ('fonts = "https://cdn.example/fonts/"\n[[look.type]]\nid = "a"\nlabel = "A"\ngroup = "sans"\n', "an address of this site"),
    ('[[look.type]]\nid = "a"\nlabel = "A"\ngroup = "sans"\nfonts = ["x"]\n', "say where they are served"),
    ('[[look.palette]]\nid = "a"\nlabel = "A"\nfonts = ["x"]\n', "a choice has an id"),
])
def test_a_bad_font_choice_is_refused(bad, message):
    import tomllib
    with pytest.raises(site.SiteError, match=message):
        site._look(tomllib.loads("[look]\n" + bad))


# ── §4.2: the widgets' parts ──────────────────────────────────────────────

PARTS = ("items", "groupHead", "stats", "meter", "dayStrip", "monthGrid", "bars", "activity", "fit", "ago", "dayKey")


def test_widgets_draw_with_the_frames_parts():
    """§4.2: the parts a widget draws with are the frame's (exported from site.js, styled by widgets.css); the site's
    widgets write no list markup of their own and take how much to show from the cell's size."""
    exported = (STATIC / "site.d" / "index.d.ts").read_text()
    assert all(re.search(rf"\b{p}\b", exported) for p in PARTS), "a part is not exported from site.js"
    assert "--cell-items:" in (STATIC / "theme.css").read_text() and '@import url("widgets.css")' in (STATIC / "parts.css").read_text()
    for p in sorted((WEB / "widgets").glob("*.ts")):
        if not _ours(p):
            continue
        text = p.read_text()
        assert not re.search(r"h\(\s*'(?:ul|ol|li)'", text), f"{p.name} writes list markup of its own"
        assert "from '/auth/static/site.js'" in text and re.search(r"\b(?:items|bars|monthGrid|dayStrip)\b", text), f"{p.name} draws without the frame's parts"
    home = (WEB / "src" / "pages" / "home.ts").read_text()
    assert "mount(el, c, w, size, p)" in home  # the module learns the cell's size, and the place's settings


def test_where_a_line_may_end_is_one_inherited_rule():
    """A line ends at a space, not inside a word (Korean breaks between any two syllables unless
    told otherwise). The rule is theme.css's, on the root, so the pages and an app with parts of its own inherit it;
    no part sets it again, and 'break anywhere' stays on code, addresses and values, never on prose or a title."""
    theme = (STATIC / "theme.css").read_text()
    assert re.search(r":root\s*\{[^}]*word-break:\s*keep-all;[^}]*overflow-wrap:\s*break-word;", theme)
    anywhere = {"dd", ".secret", "code.address", "pre", "ol.history li", ".branches code", "dialog code.root", ".kg-meta",
                ".kg-text", ".kg-links dd"}
    offenders = []
    for sheet in front.sheets():
        for rule in re.finditer(r"([^{}]+)\{([^{}]*)\}", sheet.read_text()):
            selector, body = " ".join(rule.group(1).split("*/")[-1].split()), rule.group(2)
            if "word-break: keep-all" in body and sheet.name != "theme.css":
                offenders.append(f"{sheet.name}: {selector} repeats the rule")
            if "overflow-wrap: anywhere" in body and not set(selector.split(", ")) <= anywhere:
                offenders.append(f"{sheet.name}: {selector} breaks anywhere")
    assert not offenders, "\n".join(offenders)



def test_no_service_writes_a_document_of_its_own_every_page_takes_the_frame():
    """docs/frame.md §1: the theme and the layout are the site's, on every page. A page a service renders itself
    comes from one of four shells, and each takes the frame the way the site's pages do (web/index.html):
    theme.js before the stylesheet, the header's skeleton, the frame's script. The fourth is the public host's
    (docs/blog.md), which no page of the site's own can be: another host, and nobody signed in on it. A new hand-made
    document (a fifth `<!doctype html>` in the code) fails here: that is how the approvals, while a service drew them, lost
    the theme. A page beside a post that comes with the site is a figure, and takes the look its own way (below)."""
    src = ROOT / "src"
    made = sorted(str(p.relative_to(src)) for p in src.rglob("*")
                  if p.suffix in (".py", ".html") and "<!doctype html" in p.read_text(encoding="utf-8").lower())
    figures = [x for x in made if x.startswith("portal/given/")]
    # a page of an MCP App (refhandbook/ui, docs/handbook.md "Panels") is drawn by the client in its own sandboxed frame,
    # not by the site: it reaches nothing of the site's (its ui:// resource is the whole page) and takes the client's look
    # (hostContext.styles), so it is a document of its own by what it is
    panels = [x for x in made if x.startswith("refhandbook/ui/")]
    assert [x for x in made if x not in figures and x not in panels] == ["portal/templates/base.html", "portal/templates/blog_base.html", "portal/templates/sso_base.html", "refhandbook/page.py"], made
    for x in panels:
        text = (src / x).read_text(encoding="utf-8")
        assert "http://" not in text and "https://" not in text and "/auth/static/" not in text, f"{x} asks another place"
        assert "hostContext" in text and "styles" in text, f"{x} does not take the client's look"
    for x in figures:
        text = (src / x).read_text(encoding="utf-8")
        assert text.index("/auth/static/style.css") < text.index("/auth/static/figure.css") < text.index("/auth/static/figure.js"), x
        assert "http://" not in text and "https://" not in text, f"{x} asks another place"
    for name, script in (("base.html", "shell.js"), ("sso_base.html", "shell.js"), ("blog_base.html", "blog.js")):
        text = (src / "portal" / "templates" / name).read_text(encoding="utf-8")
        assert text.index("/static/theme.js") < text.index("/static/style.css") < text.index(f"/static/{script}"), name
        assert 'id="brand"' in text and '<nav id="nav">' in text and '<main id="main">' in text, name
        assert "<style" not in text and " style=" not in text, name
    for name in sorted(p.name for p in (src / "portal" / "templates").glob("*.html")):
        if name not in ("base.html", "sso_base.html", "blog_base.html"):  # every other template is a body in one of the three
            assert '{% extends "' in (src / "portal" / "templates" / name).read_text(encoding="utf-8"), name
    shell = (src / "portal" / "static" / "shell.js").read_text(encoding="utf-8")
    assert "from './site.js'" in shell and "await load();" in shell and "chrome();" in shell
    index = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert index.index("/auth/static/theme.js") < index.index("/auth/static/style.css") and 'id="nav"' in index


def test_the_widths_a_page_is_laid_out_by_are_one_scale():
    """docs/frame.md §1.5: a page is laid out by ranges of the window's width — phone up to 560px, narrow to 760px,
    middle to 1100px, wide to 1600px, widest past it — and every @media of the site's sheets that names a width names
    one of those bounds (max-width: the bound, min-width: one past it). A bound of a page's own is how the site came to
    fold at 560, 640, 720, 760 and 860 px, each page where its first author stopped."""
    bounds = {560, 760, 1100, 1600}
    stray = []
    for sheet in front.sheets():
        for q in re.findall(r"@media[^{]*", sheet.read_text()):
            for kind, n in re.findall(r"(max|min)-width:\s*(\d+)px", q):
                if (int(n) if kind == "max" else int(n) - 1) not in bounds:
                    stray.append(f"{sheet.name}: {q.strip()}")
    assert not stray, stray
    parts = (STATIC / "parts.css").read_text()
    assert "max-width: var(--page-width)" in parts and "var(--page-width" in (STATIC / "chrome.css").read_text()


def test_the_widths_of_the_pages_are_said_once():
    """One width of a page, of a line, of a form, of a column beside a page: for every app, and not by what a page has drawn
    (site-frame U41, 2026-12-28: two widths of a page, chosen by a :has(), moved the header from one app to the next)."""
    said = {}
    for sheet in front.sheets():
        for name in re.findall(r"(--page-width|--measure|--form|--side)\s*:", re.sub(r"/\*.*?\*/", "", sheet.read_text(), flags=re.S)):
            said.setdefault(name, []).append(sheet.name)
    assert said == {n: ["theme.css"] for n in ("--page-width", "--measure", "--form", "--side")}
