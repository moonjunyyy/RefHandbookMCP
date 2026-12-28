"""The apps the site hosts: generated routes (portal/site.py), each user's storage (portal/apps.py),
and publishing their built files (portal/deploy.py)."""
import pytest
from .conftest import SITE
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from portal import deploy, site, tokens
from portal.apps import Store, create_app
from portal.config import Settings
from portal.facts import facts, local_file

ISS = "https://www.m00nny.kr"


@pytest.fixture
def key():
    return Ed25519PrivateKey.generate()


@pytest.fixture
def client(tmp_path, key):
    """The site with room for little: three items, a kilobyte each."""
    small = tmp_path / "site.toml"
    small.write_text(SITE.read_text())
    local_file(small).write_text('[storage]\nitems = 3\nsize = "1k"\n')
    s = Settings(session_secret="x" * 40, audit_log=str(tmp_path / "a.log"), sso_issuer=ISS, site_file=str(small))
    return TestClient(create_app(s, Store(":memory:"), key.public_key()))


def as_user(key, uid="alice", aud="wordgen"):
    return {"X-Auth-Token": tokens.issue(key, ISS, aud, uid)}


JSON = {"Content-Type": "application/json"}


def test_each_user_has_their_own_values(client, key):
    alice, bob = as_user(key), as_user(key, "bob")
    assert client.get("/apps/wordgen/api/me", headers=alice).json() == {"uid": "alice"}
    assert client.put("/apps/wordgen/api/store/saved-sets", headers={**alice, **JSON},
                      content='[{"title": "첫 세트"}]').status_code == 204
    assert client.get("/apps/wordgen/api/store/saved-sets", headers=alice).json() == [{"title": "첫 세트"}]
    assert client.get("/apps/wordgen/api/store/saved-sets", headers=bob).status_code == 404  # alice's alone
    assert [k["key"] for k in client.get("/apps/wordgen/api/store", headers=alice).json()["keys"]] == ["saved-sets"]
    assert client.delete("/apps/wordgen/api/store/saved-sets", headers=alice).status_code == 204
    assert client.get("/apps/wordgen/api/store/saved-sets", headers=alice).status_code == 404


def test_a_token_opens_only_its_own_app(client, key):
    assert client.get("/apps/wordgen/api/me").status_code == 401
    assert client.get("/apps/wordgen/api/me", headers=as_user(key, aud="account")).status_code == 401
    assert client.get("/apps/agents/api/me", headers=as_user(key, aud="agents")).status_code == 404  # no storage
    forged = {"X-Auth-Token": tokens.issue(Ed25519PrivateKey.generate(), ISS, "wordgen", "alice")}
    assert client.get("/apps/wordgen/api/me", headers=forged).status_code == 401


def test_writes_are_json_small_and_few(client, key):
    alice = as_user(key)
    put = lambda k, body, h=JSON: client.put(f"/apps/wordgen/api/store/{k}", headers={**alice, **h}, content=body)  # noqa: E731
    assert put("a", "{}", {"Content-Type": "text/plain"}).status_code == 415  # what a cross-site form sends
    assert put("a", "not json").status_code == 400
    assert put("a", '"' + "x" * 2000 + '"').status_code == 413
    assert put("Bad Key", "1").status_code == 400
    for k in ("a", "b", "c"):
        assert put(k, "1").status_code == 204
    r = put("d", "1")
    assert r.status_code == 409 and "at most 3 " in r.json()["error"]
    assert put("a", "2").status_code == 204  # replacing one is fine
    assert put("b", '"가나다"').status_code == 204  # what a list says of its size is bytes, not letters
    assert {k["key"]: k["size"] for k in client.get("/apps/wordgen/api/store", headers=alice).json()["keys"]} == {"a": 1, "b": 11, "c": 1}


def test_a_hosted_app_gets_its_routes(tmp_path):
    f = facts(str(SITE))
    wordgen = next(a for a in site.load(SITE, f).apps if a.id == "wordgen")
    assert wordgen.audience == "wordgen" and wordgen.links[0].href == "/apps/wordgen/"
    out = site.render_locations(site.load(SITE, f), "m00nny")
    assert "alias /var/www/m00nny/apps/wordgen/;" in out and "proxy_pass http://127.0.0.1:8100;" in out
    bad = tmp_path / "site.toml"
    bad.write_text('[storage]\nitems = 1\nsize = "1k"\n[[app]]\nid = "x"\ntitle = "X"\nstorage = true\naudience = "account"\n')
    with pytest.raises(site.SiteError, match="audience of an app with a storage is its id"):
        site.load(bad, f)
    bad.write_text('[[app]]\nid = "x"\ntitle = "X"\nstatic = "relative/dir"\n')
    with pytest.raises(site.SiteError, match="absolute"):
        site.load(bad, f)


def test_publishing_replaces_the_apps_files(tmp_path):
    f = facts(str(SITE))
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<h1>v1</h1>")
    root = tmp_path / "root"
    assert deploy.install_app(f, SITE, "wordgen", dist, root) == 1  # a build without the module its pages need
    (dist / "app.js").write_text("export default () => {}")
    (dist / "assets" / "old.js").write_text("1")
    target = root / "var/www/m00nny/apps/wordgen"
    (target / "assets").mkdir(parents=True)  # the layout before symlinks: a plain directory
    (target / "index.html").write_text("<h1>v0</h1>")
    assert deploy.install_app(f, SITE, "wordgen", dist, root) == 0
    assert target.is_symlink() and (target / "index.html").read_text() == "<h1>v1</h1>"
    (dist / "assets" / "old.js").unlink()
    (dist / "index.html").write_text("<h1>v2</h1>")
    assert deploy.install_app(f, SITE, "wordgen", dist, root) == 0
    assert (target / "index.html").read_text() == "<h1>v2</h1>" and not (target / "assets/old.js").exists()
    builds = lambda: sorted((x / "index.html").read_text() for x in target.parent.iterdir() if x.name.startswith(".wordgen."))  # noqa: E731
    assert builds() == ["<h1>v1</h1>", "<h1>v2</h1>"]  # this one and the one before
    assert deploy.install_app(f, SITE, "wordgen", dist, root) == 0  # the same again (every install does): nothing is published
    assert builds() == ["<h1>v1</h1>", "<h1>v2</h1>"] and (target / "index.html").read_text() == "<h1>v2</h1>"
    assert deploy.install_app(f, SITE, "smb", dist, root) == 1  # an app of a card alone: nothing is built of it
    assert deploy.install_app(f, SITE, "wordgen", tmp_path, root) == 1  # no build there


def _build(at, text="", **files):
    at.mkdir(parents=True, exist_ok=True)
    for name, said in {"app.js": f"export default () => {{}}\n{text}", **{k.replace("__", "/").replace("_js", ".js"): v for k, v in files.items()}}.items():
        (at / name).parent.mkdir(parents=True, exist_ok=True)
        (at / name).write_text(said)
    return at


def test_the_publication_before_is_put_back(tmp_path, capsys):
    """docs/site.md "Building and publishing": one app goes back to what it was, whatever was installed since; what is kept is
    what was served before the one that is, not the build that was made before it."""
    f, root = facts(str(SITE)), tmp_path / "root"
    app = root / "var/www/m00nny/apps/wordgen/app.js"
    dist = lambda n: _build(tmp_path / f"v{n}", f"// v{n}")  # noqa: E731
    assert deploy.put_back(f, SITE, "wordgen", root) == 1  # nothing is there yet
    assert deploy.install_app(f, SITE, "wordgen", dist(1), root) == 0
    assert deploy.put_back(f, SITE, "wordgen", root) == 1 and "v1" in app.read_text()
    assert deploy.install_app(f, SITE, "wordgen", dist(2), root) == 0
    for _ in range(3):  # an install that changed nothing leaves v1 to go back to
        assert deploy.install_app(f, SITE, "wordgen", dist(2), root) == 0
    assert deploy.put_back(f, SITE, "wordgen", root) == 0 and "v1" in app.read_text()
    assert deploy.put_back(f, SITE, "wordgen", root) == 0 and "v2" in app.read_text()
    assert deploy.put_back(f, SITE, "wordgen", root) == 0 and "v1" in app.read_text()
    assert deploy.install_app(f, SITE, "wordgen", dist(3), root) == 0  # the mended one; v2, which was put away, is not what comes back
    assert deploy.put_back(f, SITE, "wordgen", root) == 0 and "v1" in app.read_text()
    assert deploy.install_app(f, SITE, "wordgen", dist(3), root) == 0
    (app.parent.parent / next(x.name for x in app.parent.parent.iterdir() if x.name.startswith(".wordgen.") and "v1" in (x / "app.js").read_text()) / "app.js").unlink()
    assert deploy.put_back(f, SITE, "wordgen", root) == 1 and "v3" in app.read_text()  # one the site's files could not open
    assert deploy.put_back(f, SITE, "account", root) == 1  # an app with no build of its own
    assert "older declaration" in capsys.readouterr().err


def test_a_build_that_asks_the_site_for_what_it_lacks_is_not_published(tmp_path, capsys):
    """An app is built by itself, so it can be newer than the site it is put in (docs/frame.md §1.10): the page would say that
    its files did not come. What it asks for is read off the build."""
    f, root = facts(str(SITE)), tmp_path / "root"
    static, shared = root / f.code.lstrip("/") / "src/portal/static", root / "var/www/m00nny/apps/site/shared/1"
    _build(static, app_js="", site_js="function inner() {}\nexport function plain() {}\nexport {\n  inner as h,\n  other\n};\n")
    _build(shared, app_js="const e=1;export{e as app};")
    good = _build(tmp_path / "good", 'import{h as a,plain}from"/auth/static/site.js";import{app as b}from"/apps/site/shared/1/app.js";import("/apps/site/shared/1/app.js");import"./x.js"')
    assert deploy.install_app(f, SITE, "wordgen", good, root) == 0
    for asks, said in [('import{h,brandNew as z}from"/auth/static/site.js"', "brandNew of /auth/static/site.js"), ('import{inner}from"/auth/static/site.js"', "inner of"),
                       ('export{gone}from"/apps/site/shared/1/app.js"', "gone of /apps/site/shared/1/app.js"), ("const m=await import('/apps/site/shared/2/app.js')", "/apps/site/shared/2/app.js")]:
        assert deploy.install_app(f, SITE, "wordgen", _build(tmp_path / "bad", asks), root) == 1
        assert said in capsys.readouterr().err
    assert "brandNew" not in (root / "var/www/m00nny/apps/wordgen/app.js").read_text()
    # what the build has itself is not asked of the site: the shell's modules import each other at their addresses
    whole = _build(tmp_path / "whole", index_html="", assets__main_js='import{t}from"/apps/site/shared/1/y.js"', shared__1__y_js="export const t = 1")
    (whole / "index.html").write_text("<p>")
    assert deploy.install_app(f, SITE, "site", whole, root) == 0
