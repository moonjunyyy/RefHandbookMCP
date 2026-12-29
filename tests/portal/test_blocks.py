"""What an administrator blocks (portal/blocks.py, docs/blocking.md): held back from others only, for a reason the one whose
it is reads and may answer, and over by itself."""
import json

import pytest

from portal import blocks

from .test_blog import client, key, posts, read, write  # noqa: F401 — fixtures

WHY = {"kind": "rights", "why": "사진 속 사람이  내려 달라고 함"}


def test_a_block_says_why_and_ends_by_itself():
    b = json.loads(blocks.made(WHY, "root", now=1000.0))
    assert b == {"kind": "rights", "why": "사진 속 사람이 내려 달라고 함", "by": "root", "at": 1000.0, "until": 1000.0 + 30 * 86400}
    kept = json.dumps(b)
    assert blocks.standing(kept, now=b["until"] - 1) == b and blocks.standing(kept, now=b["until"]) is None and blocks.standing("") is None
    for bad in ({"kind": "rights"}, {"kind": "rights", "why": "  "}, {"kind": "taste", "why": "x"}, {}, WHY | {"why": "x" * 501},
                WHY | {"days": 31}, WHY | {"days": 0}, WHY | {"days": True}, WHY | {"days": "7"}, {"kind": "spam", "why": "x", "days": 0}):  # for somebody's rights: 30 days at most
        with pytest.raises(blocks.BlockError):
            blocks.made(bad, "root")
    assert blocks.standing(blocks.made({"kind": "unlawful", "why": "x", "days": 0}, "root", now=1.0), now=1e12)["until"] == 0
    assert "by" not in blocks.shown(b) and blocks.shown(b, admin=True)["by"] == "root" and blocks.shown(None) is None


@pytest.fixture
def post(write, client):  # noqa: F811
    """alice's, published, with a file and one older than it."""
    write("POST", f"/posts/{write('POST', '/posts', {'title': '먼저'}).json()['id']}/publish")
    p = write("POST", "/posts", {"title": "글"}).json()
    write("PUT", f"/posts/{p['id']}/files/a.txt", content=b"1")
    write("POST", f"/posts/{p['id']}/publish")
    assert read(client, "/@a/글").status_code == read(client, "/@a/글/a.txt").status_code == 200
    return p["id"]


def test_a_blocked_post_is_nobodys_to_read_and_stays_its_writers(post, client, write):  # noqa: F811
    at = f"/posts/{post}"
    assert write("PUT", f"{at}/block", WHY, uid="bob").status_code == 403 and write("PUT", f"{at}/block", WHY, uid="alice").status_code == 400  # her own, an administrator too
    assert write("PUT", f"{at}/block", {"kind": "rights"}, uid="root2").status_code == 400
    assert write("PUT", f"{at}/block", WHY, uid="root2").json() == {"ok": True}  # none of its words
    # nowhere anyone reads: its page, which says that it is blocked and none of its title; its files; the lists, the feeds; its neighbour
    r = read(client, "/@a/글")
    assert r.status_code == 403 and "막아 두었습니다" in r.text and "글</title>" not in r.text.replace("막아 둔 글", "") and WHY["kind"] not in r.text
    assert read(client, "/@a/글/a.txt").status_code == 404
    assert all("/@a/글" not in read(client, x).text for x in ("/", "/@a", "/feed.xml", "/@a/feed.xml")) and "다음 글" not in read(client, "/@a/먼저").text
    # the writer has it whole, reads why and until when, puts in its place what will be read instead, and says a word
    mine = write("GET", at).json()
    assert mine["state"] == "shown" and mine["blocked"]["why"] == "사진 속 사람이 내려 달라고 함" and mine["blocked"]["until"] and "by" not in mine["blocked"]
    assert write("PUT", at, {"body": "고침", "version": mine["version"]}).status_code == 200
    # who judges it reads what was, and then what will be read: the draft never, and nobody else either
    held = lambda uid="root2": write("GET", f"{at}/held", uid=uid)  # noqa: E731
    assert held().json()["body"] == "" and held("bob").status_code == 403
    assert write("GET", f"{at}/held/a.txt", uid="root2").content == b"1" and write("GET", f"{at}/held/a.txt", uid="bob").status_code == 403
    assert write("POST", f"{at}/publish").json()["blocked"] and held().json()["body"] == "고침" and read(client, "/@a/글").status_code == 403
    assert write("POST", f"{at}/answer", {"text": ""}).status_code == 400 and write("POST", f"{at}/answer", {"text": "x"}, uid="root2").status_code == 403
    assert write("POST", f"{at}/answer", {"text": "사진을 뺐습니다"}).json()["blocked"]["answer"] == "사진을 뺐습니다"
    seen = write("GET", "/posts", uid="root2").json()
    assert [(x["title"], x["author"], x["blocked"]["by"], x["blocked"]["answer"]) for x in seen["blocked"]] == [("글", "alice", "root2", "사진을 뺐습니다")]
    assert [x["title"] for x in seen["others"]] == ["먼저"] and seen["blocks"]["days"] == 30 and "blocked" not in write("GET", "/posts", uid="bob").json()
    # let through: read as its writer put it meanwhile
    assert write("DELETE", f"{at}/block", uid="root2").status_code == 200
    assert read(client, "/@a/글").status_code == 200 and "고침" in read(client, "/@a/글").text and write("POST", f"{at}/publish").status_code == 200


def test_a_blocks_time_is_over_without_anybody(post, client, write, posts):  # noqa: F811
    write("PUT", f"/posts/{post}/block", WHY | {"days": 1}, uid="root2")
    kept = json.loads(posts.db.execute("SELECT blocked FROM posts WHERE id = ?", (post,)).fetchone()[0])
    posts.db.execute("UPDATE posts SET blocked = ? WHERE id = ?", (json.dumps(kept | {"until": blocks.time.time() - 1}), post))
    assert read(client, "/@a/글").status_code == 200 and write("GET", f"/posts/{post}").json()["blocked"] is None
    assert write("GET", "/posts", uid="root2").json()["blocked"] == [] and write("POST", f"/posts/{post}/answer", {"text": "x"}).status_code == 409


def test_a_draft_is_not_there_to_be_blocked(client, write):  # noqa: F811
    p = write("POST", "/posts", {"title": "초안"}).json()
    assert write("PUT", f"/posts/{p['id']}/block", WHY, uid="root2").json()["error"]["code"] == "not_shown"
    assert write("PUT", "/posts/none/block", WHY, uid="root2").status_code == 404


def test_how_a_post_is_reported_is_said_where_there_is_an_address(tmp_path, monkeypatch, key, posts):  # noqa: F811
    from fastapi.testclient import TestClient

    from portal.apps import Store, create_app
    from portal.config import Settings

    from .conftest import SITE
    from .test_blog import ISS
    p = posts.new("alice", {"title": "글"})
    posts.publish(p["id"])
    for contact, link in (("", ""), ("abuse@example.org", 'href="mailto:abuse@example.org"'), ("https://sample.test/report", 'href="https://sample.test/report"'), ("전화 1234", "<b>전화 1234</b>")):
        monkeypatch.setenv("PORTAL_CONTACT", contact)
        s = Settings(session_secret="x" * 40, audit_log=str(tmp_path / "a.log"), sso_issuer=ISS, site_file=str(SITE))
        c = TestClient(create_app(s, Store(":memory:"), key.public_key(), posts=posts, groups_of=lambda uid: set()))
        # every page of the host leads to the one that says how a post is reported; without an address to write to there is none
        assert all(('href="/_/report"' in c.get(f"/blog/public{x}").text) == bool(contact) for x in ("/", "/@a", "/@a/글", "/none"))
        r = c.get("/blog/public/_/report")
        assert (r.status_code, link in r.text) == ((200, True) if contact else (404, True))
        if contact:  # what it says is what a block is
            assert f"길어도 {blocks.DAYS}일" in r.text and f"{blocks.DAYS} days at most" in c.get("/blog/public/_/report", headers={"Accept-Language": "en"}).text
