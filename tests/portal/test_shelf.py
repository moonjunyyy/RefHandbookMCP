"""Apps that stand in the site without an install (portal/shelf.py): what may be handed in, who sees what until an administrator
takes it, what is served then, and that nothing of an installed app is within their reach."""
import re

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from portal import shelf, site, tokens
from portal.apps import SITE as SITE_AUDIENCE, Store, create_app
from portal.config import Settings
from portal.facts import facts

from .conftest import SITE

ISS = "https://www.m00nny.kr"
API = "/apps/site/api/v1"
LABLOG = """
id = "lablog"
icon = "🧪"
tags = ["연구"]
module = "app.js"
storage = true
widgets = "widgets.js"

[widget]
today = { size = "1x2" }

[kind]
entry = "/apps/lablog/?e={id}"

[ko]
title = "실험 일지"
description = "오늘 한 실험을 한 줄씩"

[ko.widget]
today = { title = "오늘의 실험", description = "오늘 적은 것" }

[en]
title = "Lab log"
"""
APP = b"""import { h } from "/auth/static/site.js"; fetch(`/calendar/api/v1/events?from=${1}`); fetch('https://api.example.org/v1/x');
export default host => host.append(h('p'));"""
FILES = {"app.js": APP, "widgets.js": b"export default {}", "assets/a-12345678.css": b"p{}"}


@pytest.fixture
def key():
    return Ed25519PrivateKey.generate()


@pytest.fixture
def made(tmp_path, key):
    """The service, and what it holds; anna administers."""
    s = Settings(session_secret="x" * 40, audit_log=str(tmp_path / "a.log"), sso_issuer=ISS, site_file=str(SITE),
                 blog_db=str(tmp_path / "b.db"), shelf_db=str(tmp_path / "s.db"))
    held = shelf.Shelf(s.shelf_db, s.site(), facts(str(SITE)), lambda app, dist: [])
    return TestClient(create_app(s, Store(":memory:"), key.public_key(), offered=held,
                                 groups_of=lambda uid: {"admin"} if uid == "anna" else {"users"})), held


@pytest.fixture
def client(made):
    return made[0]


@pytest.fixture
def asks(client, key):
    def ask(method, path, uid="mina", json=None, content=None, aud=SITE_AUDIENCE, **headers):
        return client.request(method, path, json=json, content=content, follow_redirects=False, headers={
            "X-Auth-Token": tokens.issue(key, ISS, aud, uid), "X-Requested-With": "fetch", **headers})
    return ask


@pytest.fixture
def hand_in(asks):
    def go(text=LABLOG, files=FILES, uid="mina", note=""):
        r = asks("POST", f"{API}/offers", uid, {"declaration": text, "note": note})
        assert r.status_code == 200, r.text
        name = r.json()["id"]
        for path, data in files.items():
            assert asks("PUT", f"{API}/offers/{name}/files/{path}", uid, content=data).status_code == 200
        r = asks("POST", f"{API}/offers/{name}/hand-in", uid)
        assert r.status_code == 200, r.text
        return asks("GET", f"{API}/offers/{name}", uid).json()["versions"][0]["n"]
    return go


def take(asks, n, name="lablog", **more):
    return asks("POST", f"{API}/decisions/{name}", "anna", {"n": n, "take": True, **more})


def test_nobody_has_it_until_an_administrator_takes_it(asks, hand_in):
    n = hand_in()
    for uid in ("mina", "anna", "joon"):
        assert asks("GET", f"{API}/shelf", uid).json()["cards"] == []
        assert asks("GET", "/apps/lablog/app.js", uid).status_code == 404
    assert asks("GET", f"{API}/shelf", "anna").json()["waits"] == 1 and asks("GET", f"{API}/shelf", "joon").json()["waits"] == 0
    assert asks("POST", f"{API}/decisions/lablog", "mina", {"n": n, "take": True}).status_code == 403  # not one's own to take
    assert take(asks, n).status_code == 200
    said = asks("GET", f"{API}/shelf", "joon", **{"Accept-Language": "en"}).json()
    assert [(c["id"], c["title"], c["by"], c["href"], c["optional"], c["default"]) for c in said["cards"]] == [("lablog", "Lab log", "mina", "/apps/lablog/", True, False)]
    assert said["pages"] == [{"app": "lablog", "module": "/apps/lablog/app.js", "paths": ["/apps/lablog/"]}]
    assert said["cards"][0]["widgets"][0]["href"] == "/apps/lablog/widgets.js" and said["kinds"] == {"lablog.entry": "/apps/lablog/?e={id}"}
    r = asks("GET", "/apps/lablog/app.js", "joon")
    assert r.content == APP and r.headers["content-type"].startswith("text/javascript") and r.headers["x-content-type-options"] == "nosniff"
    assert asks("GET", "/apps/lablog/app.js", "joon", **{"If-None-Match": r.headers["etag"]}).status_code == 304
    page = asks("GET", "/apps/lablog/some/page", "joon")  # what is no file is a page: the shell's
    assert page.headers["x-accel-redirect"] == "/apps/site/index.html" and page.content == b""
    assert asks("GET", "/apps/lablog/gone.js", "joon").status_code == 404  # but a module that is not there is not a page


def test_who_did_not_hand_it_in_does_not_learn_of_it(client, asks, hand_in):
    n = hand_in()
    assert asks("GET", f"{API}/offers", "joon").json()["offers"] == []
    for method, path in (("GET", "/offers/lablog"), ("DELETE", "/offers/lablog"), ("GET", "/offers/lablog/files/app.js"), ("POST", "/offers/lablog/hand-in")):
        assert asks(method, API + path, "joon").status_code == 404, path
    assert asks("GET", f"/apps/lablog/~{n}/app.js", "joon").status_code == 404
    assert asks("GET", f"/apps/lablog/~{n}/app.js").content == APP == asks("GET", f"/apps/lablog/~{n}/app.js", "anna").content  # to try
    assert client.get("/apps/lablog/app.js").status_code == 401 == client.get(f"{API}/offers").status_code
    assert asks("GET", f"{API}/offers", aud="wordgen").status_code == 401  # another app's token opens nothing here


def test_what_is_not_the_authors_to_change(asks, hand_in):
    hand_in()
    assert asks("POST", f"{API}/offers", "joon", {"declaration": LABLOG}).json()["error"]["code"] == "taken"
    asks("POST", f"{API}/offers", "mina", {"declaration": LABLOG})
    assert asks("PUT", f"{API}/offers/lablog/files/app.js", "anna", content=b"1").status_code == 403  # an administrator decides, and writes nothing
    assert asks("POST", f"{API}/offers/lablog/hand-in", "anna").status_code == 403


@pytest.mark.parametrize("line, said", [
    ('id = "wordgen"', "사이트의 앱"), ('id = "site"', "사이트의 앱"), ('id = "offers"', "사이트의 앱"), ('id = "Lab Log"', "앱의 이름"),
    ('service = "portal"', "service"), ('upstream = "http://127.0.0.1:8080"', "upstream"), ('audience = "account"', "audience"),
    ('pages = ["/calendar"]', "pages"), ('groups = ["admin"]', "groups"), ('default = true', "default"), ('public = true', "public"),
    ('optional = false', "optional"), ('module = "/apps/todo/app.js"', "module"), ('icon = "@@domain@@"', "@@"),
    ('storage = { items = 99999999 }', "저장소"), ('provides = "/apps/todo/parts.js"', None)])
def test_what_an_install_is_for_is_refused(asks, line, said):
    name = line.split(" = ")[0]
    text = line + "\n" + "\n".join(x for x in LABLOG.splitlines() if not x.startswith(name + " ="))
    r = asks("POST", f"{API}/offers", json={"declaration": text})
    if said is None:  # an address of another's is a name like any other: what it lends is not in the build
        assert r.status_code == 200
        return
    assert r.status_code in (400, 409) and said in r.json()["error"]["message"], r.text


def test_a_kind_of_an_app_with_no_install_is_answered_by_no_service(asks):
    """Or its author would have a model write by another app's address, under this one's name and its person's word for it."""
    kind = LABLOG.replace('entry = "/apps/lablog/?e={id}"', 'entry = { href = "/apps/lablog/?e={id}", api = "/calendar/api/v1/events" }')
    assert kind != LABLOG
    r = asks("POST", f"{API}/offers", json={"declaration": kind + '\n[ko.kind.entry]\ntitle = "일지"\nfields = { text = "글" }\n'})
    assert r.status_code == 400 and "api" in r.json()["error"]["message"], r.text


def test_a_route_or_an_nginx_line_is_refused(asks):
    r = asks("POST", f"{API}/offers", json={"declaration": LABLOG + '\n[route]\n"/x/" = { nginx = "return 200;" }\n'})
    assert r.status_code == 400 and "route" in r.json()["error"]["message"]


def test_a_kind_is_called_by_the_apps_name_and_opens_in_the_app(asks):
    r = asks("POST", f"{API}/offers", json={"declaration": LABLOG.replace('"/apps/lablog/?e={id}"', '"/calendar?e={id}"')})
    assert r.status_code == 400 and "kind lablog.entry" in r.json()["error"]["message"]


@pytest.mark.parametrize("path", ["../app.js", "a//b.js", "/etc/x.js", ".hidden.js", "page.html", "run.sh", "x", "a/../../b.js", "%2e%2e/x.js"])
def test_what_is_no_file_of_a_build_is_not_kept(made, asks, path):
    asks("POST", f"{API}/offers", json={"declaration": LABLOG})
    with pytest.raises(shelf.ShelfError):
        made[1].put("lablog", path, b"1")


def test_a_build_without_what_it_names_is_not_handed_in(made, asks):
    asks("POST", f"{API}/offers", json={"declaration": LABLOG})
    asks("PUT", f"{API}/offers/lablog/files/app.js", content=APP)
    r = asks("POST", f"{API}/offers/lablog/hand-in")
    assert r.status_code == 400 and "widgets.js" in r.json()["error"]["message"]
    asks("PUT", f"{API}/offers/lablog/files/widgets.js", content=b"1")
    made[1].lacks = lambda app, dist: ["gone of /auth/static/site.js"] if (dist / "app.js").read_bytes() == APP else []
    r = asks("POST", f"{API}/offers/lablog/hand-in")
    assert "gone of /auth/static/site.js" in r.json()["error"]["message"]


def test_an_administrator_is_shown_what_it_asks_for_and_what_changed(asks, hand_in):
    take(asks, hand_in())
    hand_in(files={**FILES, "app.js": b"eval('1')", "new.js": b"//"} | {"assets/a-12345678.css": b"p{}"}, note="고침")
    d = asks("GET", f"{API}/offers/lablog", "anna").json()
    assert {f["path"]: f["change"] for f in d["files"]} == {"app.js": "changed", "new.js": "new", "widgets.js": "same", "assets/a-12345678.css": "same"}
    assert d["asks"] == {"site": [], "outside": [], "runs": ["app.js"]} and d["versions"][0]["note"] == "고침" and d["before"] == LABLOG
    assert asks("GET", "/apps/lablog/app.js", "joon").content == APP  # people have the one that was taken
    d = shelf.asks({"app.js": APP, "x.js": b'a("http://www.w3.org/2000/svg"); b("/apps/lablog/api/store")'}, "/apps/lablog/", site.load(SITE))
    assert d == {"site": [{"path": "/calendar/api/v1/events", "app": "calendar"}], "outside": ["api.example.org"], "runs": []}
    r = asks("GET", f"{API}/offers/lablog/files/app.js", "anna")
    assert r.text == "eval('1')" and r.headers["content-type"].startswith("text/plain")


def test_the_one_before_is_kept_and_put_back(asks, hand_in):
    body = lambda: asks("GET", "/apps/lablog/app.js", "joon").content  # noqa: E731
    for i in range(3):
        take(asks, hand_in(files=FILES | {"app.js": b"// %d" % i}))
    assert body() == b"// 2"
    assert asks("POST", f"{API}/decisions/lablog", "anna", {"back": True}).status_code == 200 and body() == b"// 1"
    assert asks("POST", f"{API}/decisions/lablog", "anna", {"back": True}).status_code == 200 and body() == b"// 2"
    assert [v["state"] for v in asks("GET", f"{API}/offers/lablog").json()["versions"]] == ["on", "kept", "over"]


def test_a_decision_is_about_the_version_that_was_looked_at(asks, hand_in):
    old = hand_in()
    new = hand_in(files=FILES | {"app.js": b"// other"})
    assert take(asks, old).status_code == 409 and take(asks, new).status_code == 200 and take(asks, new).status_code == 409
    n = hand_in()
    assert asks("POST", f"{API}/decisions/lablog", "anna", {"n": n, "take": False}).status_code == 400  # a refusal says why
    asks("POST", f"{API}/decisions/lablog", "anna", {"n": n, "take": False, "why": "글자가 작아요"})
    v = asks("GET", f"{API}/offers/lablog").json()["versions"][0]
    assert (v["state"], v["why"], v["decided_by"]) == ("refused", "글자가 작아요", "anna")
    assert asks("GET", "/apps/lablog/app.js", "joon").content == b"// other"


def test_what_people_keep_in_it_is_theirs(asks, hand_in):
    put = lambda uid, aud=SITE_AUDIENCE: asks("PUT", "/apps/lablog/api/store/day", uid, content=b'{"a": 1}', aud=aud, **{"Content-Type": "application/json"}).status_code  # noqa: E731
    n = hand_in()
    assert put("joon") == 404 and put("mina") == 204  # its author tries it
    take(asks, n)
    assert put("joon") == 204 and put("joon", "wordgen") == 401
    assert asks("GET", "/apps/lablog/api/store/day", "anna").status_code == 404
    assert asks("PUT", "/apps/wordgen/api/store/day", "joon", content=b"1", **{"Content-Type": "application/json"}).status_code == 401  # an installed app's store asks its own token
    asks("DELETE", f"{API}/offers/lablog")
    assert asks("GET", f"{API}/shelf", "joon").json()["cards"] == [] and put("joon") == 404
    take(asks, hand_in())
    assert asks("GET", "/apps/lablog/api/store/day", "joon").json() == {"a": 1}  # it is there when the app is


def test_a_file_is_never_a_page_of_the_site(made, asks, hand_in):
    """A drawing opened by its address runs nothing, and nothing of an app stays in the browser once the app is gone."""
    n = hand_in()
    held = made[1]
    with held.db:
        held.db.execute("INSERT INTO files VALUES ('lablog', ?, 'x.svg', 'a', ?)", (n, b"<svg xmlns='http://www.w3.org/2000/svg'><script>1</script></svg>"))
    r = asks("GET", f"/apps/lablog/~{n}/x.svg", "mina")
    assert r.headers["content-security-policy"].startswith("sandbox;") and "allow-scripts" not in r.headers["content-security-policy"]
    take(asks, n)
    assert asks("GET", "/apps/lablog/app.js", "joon").headers["x-content-type-options"] == "nosniff"
    assert asks("GET", "/apps/lablog/app.js", "joon", **{"Service-Worker": "script"}).status_code == 403


def test_an_app_installed_under_the_same_name_goes_first(made, asks, hand_in):
    take(asks, hand_in())
    held = made[1]
    held.site = type("S", (), {"apps": (*held.site.apps, site.App(id="lablog", title="설치한 것"))})()
    held._on = None
    assert asks("GET", f"{API}/shelf", "joon").json()["cards"] == [] and asks("GET", "/apps/lablog/app.js", "joon").status_code == 404
    assert "problem" in asks("GET", f"{API}/offers").json()["offers"][0]


def test_nginx_leads_to_the_shelf_only_what_is_nobody_elses(fresh=None):
    f = facts(str(SITE))
    s = site.load(SITE, f)
    lines = [re.match(r"\s+~(\S+)\s+(\S+);", x).groups() for x in site.render_map(s, "m").split("$auth_audience {")[1].split("}")[0].splitlines() if "~" in x]
    whose = lambda uri: next((a for p, a in lines if re.search(p, uri)), "")  # noqa: E731 — a map takes the first line that fits
    assert whose("/apps/wordgen/api/store") == "wordgen" and whose("/apps/eq-sandbox/api/store?x=1") == "eq-sandbox"
    assert whose("/apps/lablog/api/store") == "site" == whose("/apps/lablog/") == whose(f"{API}/offers/lablog")
    assert whose("/calendar/api/v1/events") == "calendar"
    text = site.render_locations(s, "m")
    paths = re.findall(r"^location (\S+ )?(/apps/\S*) \{", text, re.M)
    assert ("", "/apps/") in paths and all(m.strip() in ("", "=") for m, _ in paths)  # the longest path wins: none is a pattern
    fresh = site.render_map(s, "m").split("$auth_fresh {")[1].split("}")[0]
    assert "/apps/site/api/v1/decisions" in fresh and "offers" not in fresh
    sending = text.split("location /apps/site/api/v1/offers/ {")[1].split("}")[0]
    assert "zone=m_send" in sending and "zone=m_api" not in sending  # a build of many files uses up none of what the pages ask with
