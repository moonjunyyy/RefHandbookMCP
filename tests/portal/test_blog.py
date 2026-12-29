"""The blog (portal/blog.py, docs/blog.md): what is written, what of it is read by anyone, and what the public host is not."""
import json
import re
from html import unescape
from pathlib import Path
from urllib.parse import unquote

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
    """The store, where alice has a blog of her own (`/@a`)."""
    b = blog.Blog(":memory:", given=None)
    b.set_blog("alice", {"name": "a", "title": "앨리스의 노트"})
    return b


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
    for at in ("/@a/첫-글-하나와-둘", "/@a/첫-글-하나와-둘/plane.html"):
        assert read(client, at).status_code == 404
    assert "첫 글" not in read(client, "/").text and "첫 글" not in read(client, "/feed.xml").text
    assert write("POST", f"/posts/{p['id']}/publish").json()["state"] == "shown"
    assert "처음" in read(client, "/@a/첫-글-하나와-둘").text and read(client, "/@a/첫-글-하나와-둘/plane.html").text == "<p>1</p>"
    assert "첫 글" in read(client, "/?tag=회로").text and "첫 글" in read(client, "/feed.xml").text
    # changed and saved, not published: what is read stays, its files too
    now = write("PUT", f"/posts/{p['id']}", {"body": "나중", "version": 2}).json()
    write("PUT", f"/posts/{p['id']}/files/plane.html", content=b"<p>2</p>")
    assert now["state"] == "changed" and "처음" in read(client, "/@a/첫-글-하나와-둘").text
    assert read(client, "/@a/첫-글-하나와-둘/plane.html").text == "<p>1</p>"
    write("DELETE", f"/posts/{p['id']}/files/plane.html")
    assert read(client, "/@a/첫-글-하나와-둘/plane.html").text == "<p>1</p>"  # the copy has its own
    assert write("POST", f"/posts/{p['id']}/publish").json()["state"] == "shown"
    assert "나중" in read(client, "/@a/첫-글-하나와-둘").text and read(client, "/@a/첫-글-하나와-둘/plane.html").status_code == 404
    assert write("POST", f"/posts/{p['id']}/withdraw").json()["state"] == "draft" and read(client, "/@a/첫-글-하나와-둘").status_code == 404


def test_an_address_that_was_read_leads_on(client, write, posts):
    p = write("POST", "/posts", {"title": "옛 이름"}).json()
    write("POST", f"/posts/{p['id']}/publish")
    v = write("PUT", f"/posts/{p['id']}", {"slug": "new-name", "version": 1}).json()
    r = read(client, "/@a/옛-이름")
    assert r.status_code == 301 and r.headers["location"] == f"{HERE}/@a/new-name"
    # nobody else takes it, and its own post may have it back
    assert write("POST", "/posts", {"title": "옛 이름"}).json()["slug"] == "옛-이름-2"
    other = write("POST", "/posts", {"title": "다른"}).json()
    assert write("PUT", f"/posts/{other['id']}", {"slug": "옛-이름", "version": 1}).status_code == 409
    write("PUT", f"/posts/{p['id']}", {"slug": "옛-이름", "version": v["version"]})
    assert read(client, "/@a/옛-이름").status_code == 200 and read(client, "/@a/new-name").headers["location"].endswith("/%EC%98%9B-%EC%9D%B4%EB%A6%84")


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


def test_a_blog_is_its_owners_alone(client, key, write):
    """Whoever is signed in has a blog of their own, and nobody writes in another's: an administrator neither."""
    p = write("POST", "/posts", {"title": "앨리스의 글"}).json()
    assert client.get("/blog/api/v1/posts").status_code == 401
    assert client.get("/blog/api/v1/posts", headers={"X-Auth-Token": tokens.issue(key, ISS, "calendar", "alice")}).status_code == 401
    r = write("POST", "/posts", {"title": "밥"}, uid="bob")
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_blog"  # first the blog, then what is in it
    assert write("PUT", "/blog", {"name": "bob", "title": "밥의 블로그"}, uid="bob").json()["href"] == "/@bob"
    assert write("POST", "/posts", {"title": "밥"}, uid="bob").status_code == 201
    at = f"/posts/{p['id']}"
    for uid in ("bob", "root2"):
        for method, path, body in (("GET", at, None), ("PUT", at, {"body": "x", "version": 1}), ("POST", f"{at}/publish", {}), ("DELETE", at, None),
                                   ("PUT", f"{at}/files/a.png", "1"), ("DELETE", f"{at}/files/a.png", None), ("POST", f"{at}/pin", {"on": True}), ("POST", f"{at}/take", {})):
            assert write(method, path, body, uid=uid).status_code == 403, (uid, method, path)
    seen = {uid: write("GET", "/posts", uid=uid).json() for uid in ("alice", "bob", "root2")}
    assert {uid: [x["title"] for x in d["posts"]] for uid, d in seen.items()} == {"alice": ["앨리스의 글"], "bob": ["밥"], "root2": []}
    assert "others" not in seen["bob"] and seen["root2"]["others"] == []  # a draft is nobody else's to know of


def test_an_administrator_takes_another_persons_post_off_the_page_and_does_no_more(client, write):
    p = write("POST", "/posts", {"title": "글"}).json()
    write("POST", f"/posts/{p['id']}/publish")
    assert write("POST", f"/posts/{p['id']}/withdraw", uid="bob").status_code == 403
    other = write("GET", "/posts", uid="root2").json()["others"]
    assert [(x["title"], x["author"], x["href"]) for x in other] == [("글", "alice", "/@a/글")]
    assert write("POST", f"/posts/{p['id']}/withdraw", uid="root2").json() == {"ok": True}  # none of its words
    assert read(client, "/@a/글").status_code == 404 and write("GET", f"/posts/{p['id']}").json()["state"] == "draft"


def test_where_a_group_is_named_only_its_people_have_blogs(tmp_path, key, posts):
    mine = tmp_path / "blog"
    mine.mkdir()
    declared = (ROOT / "apps/blog/app.toml").read_text()
    mine.joinpath("app.toml").write_text(declared.replace("groups  = []", 'groups  = ["writers"]', 1))
    file = tmp_path / "site.toml"
    file.write_text(SITE.read_text())
    local_file(file).write_text(f'[source]\nblog = {{ path = "{mine}" }}\n')
    s = Settings(session_secret="x" * 40, audit_log=str(tmp_path / "a.log"), sso_issuer=ISS, site_file=str(file))
    c = TestClient(create_app(s, Store(":memory:"), key.public_key(), posts=posts, groups_of=lambda uid: {"writers"} if uid == "alice" else set()))
    ask = lambda uid: c.get("/blog/api/v1/posts", headers={"X-Auth-Token": tokens.issue(key, ISS, "blog", uid)}).status_code  # noqa: E731
    assert (ask("alice"), ask("bob")) == (200, 403)


def test_two_blogs_have_the_same_address_for_a_post_and_a_name_is_one_blogs(client, write):
    write("PUT", "/blog", {"name": "b", "title": "밥"}, uid="bob")
    made = {uid: write("POST", "/posts", {"title": "안녕"}, uid=uid).json() for uid in ("alice", "bob")}
    assert {uid: p["href"] for uid, p in made.items()} == {"alice": "/@a/안녕", "bob": "/@b/안녕"} and made["bob"]["slug"] == "안녕"
    for uid, p in made.items():
        write("PUT", f"/posts/{p['id']}", {"body": f"{uid} 의 말", "version": 1}, uid=uid)
        write("POST", f"/posts/{p['id']}/publish", uid=uid)
    assert "alice 의 말" in read(client, "/@a/안녕").text and "bob 의 말" in read(client, "/@b/안녕").text
    front, one = read(client, "/").text, read(client, "/@b").text
    assert "/@a/" in front and "앨리스의 노트" in front and "/@b/" in front and "/@a/" not in one and ">밥<" in one
    assert "alice" not in front + one + read(client, "/@a").text + read(client, "/feed.xml").text  # a sign-in's name is not said to anyone
    for name, status in (("a", 409), ("A b", 400), ("", 400), ("x" * 31, 400), ("-x", 400)):
        assert write("PUT", "/blog", {"name": name}, uid="bob").status_code == status, name
    # a new name: the one before leads on, whole, and stays theirs
    write("PUT", "/blog", {"name": "밥집"}, uid="bob")
    for was, now in (("/@b", "/@밥집"), ("/@b/안녕", "/@밥집/안녕"), ("/@b/feed.xml", "/@밥집/feed.xml")):
        r = read(client, was)
        assert r.status_code == 301 and unquote(r.headers["location"]) == f"{HERE}{now}" and read(client, now).status_code == 200
    assert write("PUT", "/blog", {"name": "b"}).status_code == 409 and write("PUT", "/blog", {"name": "b"}, uid="bob").json()["name"] == "b"
    assert read(client, "/@nobody").status_code == 404 and read(client, "/@nobody/안녕").status_code == 404


def test_a_post_from_before_the_blogs_stands_where_it_stood_and_goes_into_one(tmp_path, client, write, posts):
    """What the release before had, and what came with the site: at the root, until it is somebody's; then that address leads on."""
    pid = posts.new("", {"title": "수업 자료"})["id"]
    posts.put_file(pid, "a.png", b"1")
    posts.publish(pid)
    assert read(client, "/수업-자료").status_code == 200 and "/수업-자료" in unquote(read(client, "/").text)
    assert [p["title"] for p in write("GET", "/posts").json()["loose"]] == ["수업 자료"] and "loose" not in write("GET", "/posts", uid="bob").json()
    assert write("PUT", f"/posts/{pid}", {"body": "관리자가 고친다", "version": 1}).status_code == 200
    assert write("POST", f"/posts/{pid}/take", {}, uid="bob").status_code == 403
    assert write("POST", f"/posts/{pid}/take", {}, uid="root2").status_code == 409  # into which blog?
    assert write("POST", f"/posts/{pid}/take", {}).json()["href"] == "/@a/수업-자료"
    for was, now in (("/수업-자료", "/@a/수업-자료"), ("/수업-자료/a.png", "/@a/수업-자료/a.png")):
        r = read(client, was)
        assert r.status_code == 301 and unquote(r.headers["location"]) == f"{HERE}{now}" and read(client, now).status_code == 200
    assert write("PUT", f"/posts/{pid}", {"body": "x", "version": 2}, uid="root2").status_code == 403  # it is alice's now
    # a writer of the release before, who has made no blog yet: at the root too, and theirs to write in
    old = posts.new("bob", {"title": "밥의 글"})
    posts.publish(old["id"])
    assert old["href"] == "/밥의-글" and read(client, "/밥의-글").status_code == 200
    write("PUT", "/blog", {"name": "b", "title": "밥"}, uid="bob")
    assert unquote(read(client, "/밥의-글").headers["location"]) == f"{HERE}/@b/밥의-글" and read(client, "/@b/밥의-글").status_code == 200


def test_how_a_blog_looks_is_its_owners_and_only_of_what_there_is(client, write):
    look = {"palette": "sea", "heading": "maruburi", "corner": "square"}
    b = write("PUT", "/blog", {"look": look, "list": "cards", "about": "첫 줄\n둘째 줄", "links": [{"label": "", "url": "https://github.com/a/"}]}).json()
    assert b["look"] == look and b["links"] == [{"label": "github.com/a", "url": "https://github.com/a/"}] and b["title"] == "앨리스의 노트"
    worn = json.loads(unescape(re.search(r'data-look="([^"]*)"', read(client, "/@a").text)[1]))
    assert worn["light"]["accent"] == "#1d4ed8" and worn["both"]["radius"] == "3px" and "MaruBuri" in worn["both"]["serif"]
    assert any(f.endswith("/maruburi.css") for f in worn["fonts"]) and "/maruburi.css" in read(client, "/@a").text
    assert 'data-look="' not in read(client, "/").text  # everyone's page is nobody's look
    p = write("POST", "/posts", {"title": "글"}).json()
    write("PUT", f"/posts/{p['id']}/files/a.png", content=b"1")
    write("PUT", f"/posts/{p['id']}", {"body": "![그림](a.png)", "version": 1})
    write("POST", f"/posts/{p['id']}/publish")
    page = unquote(read(client, "/@a").text)
    assert "blog-list cards" in page and 'src="/@a/글/a.png"' in page and 'data-look="' in read(client, "/@a/글").text
    own = {"accent": "#aa3355"}
    assert write("PUT", "/blog", {"look": own, "tones": {"light": {"accent": "#aa3355"}, "dark": {}}}).json()["tones"]["light"] == {"accent": "#aa3355"}
    for bad in ({"look": {"palette": "none"}}, {"look": {"image": "https://x.example/a.png"}}, {"look": {"accent": "red"}},
                {"look": own, "tones": {"light": {"accent": "url(//x)"}}}, {"look": own, "tones": {"light": {"display": "#aa3355"}}},
                {"list": "rows"}, {"links": [{"label": "x", "url": "javascript:alert(1)"}]}, {"links": [{"label": "x", "url": "https://x"}] * 7}, {"about": "x" * 301}, {"title": " "}):
        assert write("PUT", "/blog", bad).status_code == 400, bad
    assert write("PUT", "/blog", {"look": {}}).json()["look"] == {} and 'data-look="' not in read(client, "/@a").text


def test_the_pictures_of_a_blog_and_the_post_that_stands_first(client, write, posts):
    assert write("PUT", "/blog/pictures/cover/a.svg", content=b"<svg/>").status_code == 400 and write("PUT", "/blog/pictures/back/a.png", content=b"1").status_code == 404
    write("PUT", "/blog/pictures/cover/%EC%82%AC%EC%A7%84.JPG", content=b"cover")
    write("PUT", "/blog/pictures/face/a.png", content=b"face")
    r = read(client, "/@a/_/cover")
    assert (r.content, r.headers["content-type"]) == (b"cover", "image/jpeg") and read(client, "/@a/_/face").content == b"face"
    assert "/@a/_/cover?v=" in read(client, "/@a").text and read(client, "/@a/_/back").status_code == 404
    write("DELETE", "/blog/pictures/cover")
    assert read(client, "/@a/_/cover").status_code == 404 and posts.db.execute("SELECT count(*) FROM blobs").fetchone()[0] == 1
    made = [write("POST", "/posts", {"title": x}).json() for x in ("하나", "둘")]
    for p in made:
        write("POST", f"/posts/{p['id']}/publish")
    order = lambda at="/@a": re.findall(r"<h2><a[^>]*>([^<]+)", read(client, at).text)  # noqa: E731
    assert order() == ["둘", "하나"]
    write("POST", f"/posts/{made[0]['id']}/pin", {"on": True})
    assert order() == ["하나", "둘"] and order("/") == ["둘", "하나"] and write("GET", "/posts").json()["blog"]["pin"] == made[0]["id"]
    write("POST", f"/posts/{made[0]['id']}/pin", {"on": False})
    assert order() == ["둘", "하나"]


def test_a_blog_has_so_much_room(write, monkeypatch):
    monkeypatch.setattr(blog, "SPACE", 10)
    p = write("POST", "/posts", {"title": "글"}).json()
    assert write("PUT", f"/posts/{p['id']}/files/a.png", content=b"12345678").status_code == 200
    assert write("PUT", f"/posts/{p['id']}/files/b.png", content=b"12345678").status_code == 200  # the same bytes are kept once
    assert write("PUT", f"/posts/{p['id']}/files/c.png", content=b"abcd").status_code == 413
    write("PUT", "/blog", {"name": "b", "title": "밥"}, uid="bob")
    q = write("POST", "/posts", {"title": "글"}, uid="bob").json()
    assert write("PUT", f"/posts/{q['id']}/files/c.png", content=b"abcd", uid="bob").status_code == 200  # each has their own
    monkeypatch.setattr(blog, "POSTS_MAX", 1)
    assert write("POST", "/posts", {"title": "둘"}).status_code == 400


def test_the_public_host_is_told_who_reads_and_no_other_place_is(client, key, write, tmp_path):
    """The one thing of the site that host may ask (frame.ts askReader): answered to its pages' own origin."""
    asked = lambda origin, uid="alice": write("GET", "/reader", uid=uid, headers={"Origin": origin})  # noqa: E731
    r = asked(HERE)
    assert r.json() == {"uid": "alice", "admin": True, "blog": "a", "prefs": {}} and asked(HERE, "bob").json()["blog"] is None
    assert (r.headers["access-control-allow-origin"], r.headers["access-control-allow-credentials"], r.headers["cache-control"]) == (HERE, "true", "no-store")
    for origin in ("null", "https://evil.example", "https://blog.m00nny.kr.evil.example", ISS):
        assert "access-control-allow-origin" not in asked(origin).headers, origin
    assert client.get("/blog/api/v1/reader").status_code == 401
    # how they have the site look, and none of their other settings
    client.put("/apps/site/api/store/prefs", headers={"X-Auth-Token": tokens.issue(key, ISS, "site", "alice"), **JSON},
               content=json.dumps({"theme": "dark", "look": {"palette": "sea"}, "apps": ["calendar"], "home": []}))
    assert asked(HERE).json()["prefs"] == {"theme": "dark", "look": {"palette": "sea"}}
    assert f"connect-src 'self' {ISS};" in read(client, "/").headers["content-security-policy"]


def test_a_page_beside_a_post_is_in_a_box_and_nothing_else_runs(client, write):
    p = write("POST", "/posts", {"title": "글"}).json()
    for name, data in (("a.html", b"<script>1</script>"), ("a.svg", b"<svg/>"), ("a.pdf", b"%PDF"), ("a.js", b"1")):
        write("PUT", f"/posts/{p['id']}/files/{name}", content=data)
    write("POST", f"/posts/{p['id']}/publish")
    for host, get in ((HERE, lambda n: read(client, f"/@a/글/{n}")), (ISS, lambda n: write("GET", f"/posts/{p['id']}/files/{n}"))):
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
    whole = read(client, "/@a/글/a.mp4")
    assert read(client, "/@a/글/a.mp4", **{"If-None-Match": whole.headers["etag"]}).status_code == 304
    for asked, got in (("bytes=0-3", b"0123"), ("bytes=7-", b"789"), ("bytes=-2", b"89"), ("bytes=8-99", b"89")):
        r = read(client, "/@a/글/a.mp4", Range=asked)
        assert (r.status_code, r.content) == (206, got) and r.headers["content-range"].endswith("/10")
    assert read(client, "/@a/글/a.mp4", Range="bytes=10-").status_code == 416


def test_the_words_of_a_post_are_words(client, write):
    p = write("POST", "/posts", {"title": "<b>글</b>"}).json()
    write("PUT", f"/posts/{p['id']}", {"body": "</pre><script>alert(1)</script>", "summary": '"><img src=x>', "version": 1})
    write("POST", f"/posts/{p['id']}/publish")
    for text in (read(client, p["href"]).text, read(client, "/").text, read(client, "/@a").text, read(client, "/feed.xml").text, read(client, "/@a/feed.xml").text):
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
    assert [p["href"] for p in said] == ["/conjugate-planes", "/duality-fourier", "/field-equations"] and not any(p["blog"] for p in said)
    beside = {p["href"][1:]: set(p["files"]) for p in said}
    for p in said:  # what a post names is there, and what is there is named
        named = set(re.findall(r"\]\(([\w.-]+\.\w+)\)", p["body"]))
        assert named == beside[p["href"][1:]], p["href"]
        for to in re.findall(r"\]\(/([\w-]+)\)", p["body"]):
            assert to in beside, f"{p['href']} leads to {to}"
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


def test_a_page_not_written_for_a_post_is_made_to_fit_there_and_its_file_stays(client, write):
    """The frame of a post asks for it with ?fit (web/shared/1/post.ts); how it fits is tried in apps/blog/e2e/blog.js."""
    p = write("POST", "/posts", {"title": "글"}).json()
    plain, dressed = b"<p>1</p>", b'<p>1</p><script src="/auth/static/figure.js"></script>'
    for name, data in (("a.html", plain), ("b.html", dressed), ("a.svg", b"<svg/>")):
        write("PUT", f"/posts/{p['id']}/files/{name}", content=data)
    write("POST", f"/posts/{p['id']}/publish")
    for get in (lambda n, **k: read(client, f"/@a/글/{n}", **k), lambda n, **k: write("GET", f"/posts/{p['id']}/files/{n}", **k)):
        alone, framed = get("a.html"), get("a.html?fit")
        assert alone.content == plain and framed.content == plain + b'\n<script src="/auth/static/figure.js" data-fit></script>\n'
        assert framed.headers["content-security-policy"] == alone.headers["content-security-policy"]
        assert framed.headers["etag"] != alone.headers["etag"]
        assert get("b.html?fit").content == dressed and get("a.svg?fit").content == b"<svg/>"
