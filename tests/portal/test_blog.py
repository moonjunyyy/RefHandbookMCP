"""The blog (portal/blog.py, docs/blog.md): what is written, what of it is read by anyone, and what the public host is not."""
import json
import re
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from portal import blog, deploy, site, tokens
from portal.apps import Store, create_app
from portal.config import Settings
from portal.facts import facts, local_file

from .conftest import SITE

ROOT = Path(__file__).resolve().parents[2]

ISS, HERE = "https://www.m00nny.kr", "https://blog.m00nny.kr"
JSON = {"Content-Type": "application/json"}


@pytest.fixture
def key():
    return Ed25519PrivateKey.generate()


@pytest.fixture
def posts():
    return blog.Blog(":memory:", given=None)


@pytest.fixture
def client(tmp_path, key, posts):
    s = Settings(session_secret="x" * 40, audit_log=str(tmp_path / "a.log"), sso_issuer=ISS, site_file=str(SITE))
    groups = {"alice": {s.admin_group}, "root2": {s.admin_group}}
    return TestClient(create_app(s, Store(":memory:"), key.public_key(), posts=posts, groups_of=lambda uid: groups.get(uid, set())), follow_redirects=False)


@pytest.fixture
def write(client, key):
    """A call of the writing side, as a person."""
    def call(method, path, body=None, uid="alice", **more):
        headers = {"X-Auth-Token": tokens.issue(key, ISS, "blog", uid), **(JSON if body is not None else {}), "X-Requested-With": "fetch"} | more.pop("headers", {})
        return client.request(method, f"/blog/api/v1{path}", headers=headers, content=json.dumps(body) if body is not None else more.pop("content", None))
    return call


def read(client, path, **headers):
    return client.get(f"/blog/public{path}", headers=headers)


def test_a_draft_is_nobodys_to_read_and_what_is_published_is_a_copy(client, write):
    p = write("POST", "/posts", {"title": "첫 글: 하나와 둘"}).json()
    assert p["slug"] == "첫-글-하나와-둘" and p["state"] == "draft"
    assert write("PUT", f"/posts/{p['id']}", {"body": "처음", "tags": ["회로"], "version": p["version"]}).json()["body"] == "처음"
    assert write("PUT", f"/posts/{p['id']}/files/plane.html", content=b"<p>1</p>").status_code == 200
    for at in ("/첫-글-하나와-둘", "/첫-글-하나와-둘/plane.html"):
        assert read(client, at).status_code == 404
    assert "첫 글" not in read(client, "/").text and "첫 글" not in read(client, "/feed.xml").text
    assert write("POST", f"/posts/{p['id']}/publish").json()["state"] == "shown"
    assert "처음" in read(client, "/첫-글-하나와-둘").text and read(client, "/첫-글-하나와-둘/plane.html").text == "<p>1</p>"
    assert "첫 글" in read(client, "/?tag=회로").text and "첫 글" in read(client, "/feed.xml").text
    # changed and saved, not published: what is read stays, its files too
    now = write("PUT", f"/posts/{p['id']}", {"body": "나중", "version": 2}).json()
    write("PUT", f"/posts/{p['id']}/files/plane.html", content=b"<p>2</p>")
    assert now["state"] == "changed" and "처음" in read(client, "/첫-글-하나와-둘").text
    assert read(client, "/첫-글-하나와-둘/plane.html").text == "<p>1</p>"
    write("DELETE", f"/posts/{p['id']}/files/plane.html")
    assert read(client, "/첫-글-하나와-둘/plane.html").text == "<p>1</p>"  # the copy has its own
    assert write("POST", f"/posts/{p['id']}/publish").json()["state"] == "shown"
    assert "나중" in read(client, "/첫-글-하나와-둘").text and read(client, "/첫-글-하나와-둘/plane.html").status_code == 404
    assert write("POST", f"/posts/{p['id']}/withdraw").json()["state"] == "draft" and read(client, "/첫-글-하나와-둘").status_code == 404


def test_an_address_that_was_read_leads_on(client, write, posts):
    p = write("POST", "/posts", {"title": "옛 이름"}).json()
    write("POST", f"/posts/{p['id']}/publish")
    v = write("PUT", f"/posts/{p['id']}", {"slug": "new-name", "version": 1}).json()
    r = read(client, "/옛-이름")
    assert r.status_code == 301 and r.headers["location"] == f"{HERE}/new-name"
    # nobody else takes it, and its own post may have it back
    assert write("POST", "/posts", {"title": "옛 이름"}).json()["slug"] == "옛-이름-2"
    other = write("POST", "/posts", {"title": "다른"}).json()
    assert write("PUT", f"/posts/{other['id']}", {"slug": "옛-이름", "version": 1}).status_code == 409
    write("PUT", f"/posts/{p['id']}", {"slug": "옛-이름", "version": v["version"]})
    assert read(client, "/옛-이름").status_code == 200 and read(client, "/new-name").headers["location"].endswith("/%EC%98%9B-%EC%9D%B4%EB%A6%84")


def test_two_pages_do_not_write_over_each_other(write):
    p = write("POST", "/posts", {"title": "글"}).json()
    assert write("PUT", f"/posts/{p['id']}", {"body": "하나", "version": 1}).status_code == 200
    r = write("PUT", f"/posts/{p['id']}", {"body": "둘", "version": 1})
    assert r.status_code == 409 and write("GET", f"/posts/{p['id']}").json()["body"] == "하나"


@pytest.mark.parametrize(("what", "status"), [({"title": ""}, 400), ({"title": "x" * 121}, 400), ({"body": "x" * 200_001}, 400), ({"tags": ["a b"]}, 400), ({"tags": list("abcdefghi")}, 400),
                                              ({"lang": "fr"}, 400), ({"slug": "A b"}, 400), ({"slug": "apps"}, 400), ({"slug": "auth"}, 400), ({"slug": "../x"}, 400)])
def test_what_a_post_may_not_be(write, what, status):
    p = write("POST", "/posts", {"title": "글"}).json()
    assert write("PUT", f"/posts/{p['id']}", {**what, "version": 1}).status_code == status
    assert write("GET", f"/posts/{p['id']}").json()["version"] == 1


@pytest.mark.parametrize("name", ["x.exe", "x.php", ".html", "a/b.png", "x", "..svg", "x.html.sh"])
def test_a_file_is_of_a_kind_that_is_known(write, name):
    p = write("POST", "/posts", {"title": "글"}).json()
    assert write("PUT", f"/posts/{p['id']}/files/{name.replace('/', '%2F')}", content=b"1").status_code in (400, 404)
    assert write("GET", f"/posts/{p['id']}").json()["files"] == []


def test_files_are_as_large_and_as_many_as_said(write, monkeypatch):
    p = write("POST", "/posts", {"title": "글"}).json()
    assert write("PUT", f"/posts/{p['id']}/files/a.png", content=b"1" * (blog.FILE_MAX + 1)).status_code == 413
    monkeypatch.setattr(blog, "FILES_MAX", 1)
    assert write("PUT", f"/posts/{p['id']}/files/a.png", content=b"1").status_code == 200
    assert write("PUT", f"/posts/{p['id']}/files/b.png", content=b"1").status_code == 400
    assert write("PUT", f"/posts/{p['id']}/files/a.png", content=b"22").json()["files"] == [{"name": "a.png", "size": 2, "type": "image/png"}]


def test_what_nothing_names_is_not_kept(write, posts):
    p = write("POST", "/posts", {"title": "글"}).json()
    count = lambda: posts.db.execute("SELECT count(*) FROM blobs").fetchone()[0]  # noqa: E731
    write("PUT", f"/posts/{p['id']}/files/a.png", content=b"1")
    write("POST", f"/posts/{p['id']}/publish")
    write("PUT", f"/posts/{p['id']}/files/a.png", content=b"2")
    assert count() == 2  # one is written, one is read
    write("POST", f"/posts/{p['id']}/publish")
    assert count() == 1
    write("DELETE", f"/posts/{p['id']}")
    assert count() == 0 and posts.db.execute("SELECT count(*) FROM files").fetchone()[0] == 0


def test_who_writes(client, key, write):
    p = write("POST", "/posts", {"title": "앨리스의 글"}).json()
    assert client.get("/blog/api/v1/posts").status_code == 401
    assert client.get("/blog/api/v1/posts", headers={"X-Auth-Token": tokens.issue(key, ISS, "calendar", "alice")}).status_code == 401
    assert write("GET", "/posts", uid="bob").status_code == 403 and write("POST", "/posts", {"title": "밥"}, uid="bob").status_code == 403
    assert write("GET", f"/posts/{p['id']}", uid="bob").status_code == 403
    assert write("PUT", f"/posts/{p['id']}", {"body": "관리자가", "version": 1}, uid="root2").status_code == 200  # an administrator's too


def test_where_everyone_may_write_a_post_is_its_writers(tmp_path, key, posts):
    """`groups` left empty: whoever is signed in writes, their own posts; an administrator, anyone's."""
    mine = tmp_path / "blog"
    mine.mkdir()
    declared = (ROOT / "apps/blog/app.toml").read_text()
    mine.joinpath("app.toml").write_text(declared.replace('groups  = ["@@admin_group@@"]', "groups  = []", 1))
    file = tmp_path / "site.toml"
    file.write_text(SITE.read_text())
    local_file(file).write_text(f'[source]\nblog = {{ path = "{mine}" }}\n')
    s = Settings(session_secret="x" * 40, audit_log=str(tmp_path / "a.log"), sso_issuer=ISS, site_file=str(file))
    c = TestClient(create_app(s, Store(":memory:"), key.public_key(), posts=posts, groups_of=lambda uid: {s.admin_group} if uid == "root2" else set()))
    as_ = lambda uid: {"X-Auth-Token": tokens.issue(key, ISS, "blog", uid), "X-Requested-With": "fetch", **JSON}  # noqa: E731
    made = {uid: c.post("/blog/api/v1/posts", headers=as_(uid), content=json.dumps({"title": uid})).json() for uid in ("alice", "bob")}
    seen = {uid: {p["title"] for p in c.get("/blog/api/v1/posts", headers=as_(uid)).json()["posts"]} for uid in ("alice", "bob", "root2")}
    assert seen == {"alice": {"alice"}, "bob": {"bob"}, "root2": {"alice", "bob"}}
    at = f"/blog/api/v1/posts/{made['alice']['id']}"
    for method, path, body in (("GET", at, None), ("PUT", at, '{"body": "x", "version": 1}'), ("POST", f"{at}/publish", "{}"), ("DELETE", at, None), ("PUT", f"{at}/files/a.png", "1")):
        assert c.request(method, path, headers=as_("bob"), content=body).status_code == 403, (method, path)
    assert c.get(at, headers=as_("root2")).status_code == 200 and c.post(f"{at}/publish", headers=as_("alice"), content="{}").json()["state"] == "shown"


def test_a_page_beside_a_post_is_in_a_box_and_nothing_else_runs(client, write):
    p = write("POST", "/posts", {"title": "글"}).json()
    for name, data in (("a.html", b"<script>1</script>"), ("a.svg", b"<svg/>"), ("a.pdf", b"%PDF"), ("a.js", b"1")):
        write("PUT", f"/posts/{p['id']}/files/{name}", content=data)
    write("POST", f"/posts/{p['id']}/publish")
    for host, get in ((HERE, lambda n: read(client, f"/글/{n}")), (ISS, lambda n: write("GET", f"/posts/{p['id']}/files/{n}"))):
        page = get("a.html").headers["content-security-policy"]
        assert page.startswith("sandbox allow-scripts") and "allow-same-origin" not in page and "connect-src" not in page
        assert f"script-src 'self' {host} 'unsafe-inline'" in page and "default-src 'none'" in page
        assert get("a.svg").headers["content-security-policy"].startswith("sandbox; default-src 'none'")
        assert all(get(n).headers["x-content-type-options"] == "nosniff" and get(n).headers["x-frame-options"] == "SAMEORIGIN" for n in ("a.html", "a.svg", "a.pdf", "a.js"))
        assert get("a.js").headers["content-security-policy"].startswith("sandbox;")


def test_a_file_is_asked_for_again_and_in_pieces(client, write):
    p = write("POST", "/posts", {"title": "글"}).json()
    write("PUT", f"/posts/{p['id']}/files/a.mp4", content=b"0123456789")
    write("POST", f"/posts/{p['id']}/publish")
    whole = read(client, "/글/a.mp4")
    assert read(client, "/글/a.mp4", **{"If-None-Match": whole.headers["etag"]}).status_code == 304
    for asked, got in (("bytes=0-3", b"0123"), ("bytes=7-", b"789"), ("bytes=-2", b"89"), ("bytes=8-99", b"89")):
        r = read(client, "/글/a.mp4", Range=asked)
        assert (r.status_code, r.content) == (206, got) and r.headers["content-range"].endswith("/10")
    assert read(client, "/글/a.mp4", Range="bytes=10-").status_code == 416


def test_the_words_of_a_post_are_words(client, write):
    p = write("POST", "/posts", {"title": "<b>글</b>"}).json()
    write("PUT", f"/posts/{p['id']}", {"body": "</pre><script>alert(1)</script>", "summary": '"><img src=x>', "version": 1})
    write("POST", f"/posts/{p['id']}/publish")
    for text in (read(client, f"/{p['slug']}").text, read(client, "/").text, read(client, "/feed.xml").text):
        assert "<script>alert" not in text and "<img src=x" not in text and "<b>글" not in text
    policy = read(client, "/").headers["content-security-policy"]
    assert "script-src" not in policy and "default-src 'self'" in policy  # no script in the page's own words runs


def test_the_public_host_knows_nobody_and_says_what_is_open(client, key):
    me = client.get("/blog/public/auth/api/v1/me", headers={"X-Auth-Token": tokens.issue(key, ISS, "blog", "alice"), "Cookie": "m00nny_sso=x"}).json()
    assert me["uid"] is None and me["signin"] == f"{ISS}/auth" and me["home"] == f"{ISS}/" and "cards" not in me
    assert [(a["id"], a["href"]) for a in me["open"]] == [("blog", "/"), ("eq-sandbox", "/apps/eq-sandbox/")]  # the blog first
    assert me["open"][1]["opens"] == {"board.json": "/apps/eq-sandbox/?from={file}"} and "opens" not in me["open"][0]
    assert client.get("/blog/public/auth/api/v1/prefs").status_code == 404
    assert client.get("/blog/public/auth/static/site.js").status_code == 200


def test_the_posts_that_come_with_the_site_are_taken_in_once(tmp_path):
    path = str(tmp_path / "blog.db")
    b = blog.Blog(path)
    said = b.read()
    assert [p["slug"] for p in said] == ["conjugate-planes", "duality-fourier", "field-equations"]
    beside = {p["slug"]: set(p["files"]) for p in said}
    for p in said:  # what a post names is there, and what is there is named
        named = set(re.findall(r"\]\(([\w.-]+\.\w+)\)", p["body"]))
        assert named == beside[p["slug"]], p["slug"]
        for to in re.findall(r"\]\(/([\w-]+)\)", p["body"]):
            assert to in beside, f"{p['slug']} leads to {to}"
    gone = next(p for p in b.posts() if p["slug"] == "field-equations")
    b.remove(gone["id"])
    b.save(next(p["id"] for p in b.posts() if p["slug"] == "conjugate-planes"), {"title": "내가 고친 제목"}, 1)
    b.db.close()
    again = blog.Blog(path)
    assert sorted(p["title"] for p in again.posts())[0] == "내가 고친 제목" and len(again.posts()) == 2


def test_the_host_is_the_sites_to_name_and_may_be_left_out(tmp_path):
    """`public_host` names it ([site]); without the blog in `apps` there is no such server and nothing that leads there."""
    text = SITE.read_text()
    named = tmp_path / "site.toml"
    named.write_text(text.replace("[site]\n", '[site]\npublic_host = "글.example"\n', 1))
    facts.cache_clear()
    with pytest.raises(site.SiteError, match="host"):
        site.load(named, facts(str(named)))
    named.write_text(text.replace("[site]\n", '[site]\npublic_host = "notes.example.org"\n', 1))
    facts.cache_clear()
    f = facts(str(named))
    conf = deploy.rendered(f, named)[f"/etc/nginx/sites-available/{f.domain}.conf"][0]
    assert conf.count("server_name notes.example.org;") == 2 and "return 301 https://notes.example.org$request_uri;" in conf  # its https, and what sends http there
    assert site.load(named, f).address == "https://notes.example.org"
    named.write_text(text.replace('  "blog",\n', "", 1))
    facts.cache_clear()
    f = facts(str(named))
    s = site.load(named, f)
    assert s.public is None and s.address == "" and s.for_anyone("ko") == []
    assert "blog." not in deploy.rendered(f, named)[f"/etc/nginx/sites-available/{f.domain}.conf"][0]
    facts.cache_clear()
