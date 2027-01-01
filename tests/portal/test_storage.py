"""The explorer (portal/vault.py, docs/files.md §3): a person's storage and their projects' as places, like SMB's list
of shares, and the files in each reached through the site's one file core (portal/filecore.py) — and what root stages
for it (refhandbook/agents/mounts.py ROOTS)."""
import io
import os
import stat
import pwd
import zipfile

import pytest
from .conftest import SITE
from .test_vault import ISS, JSON, as_user
from .test_vault import key as _signing_key
from fastapi.testclient import TestClient

from portal.config import Settings
from portal.vault import Registry, create_app
from refhandbook.agents import mounts

API = "/vault/api/v1/storage"
key = _signing_key  # the fixture `key`: the sign-in's signing key, the vault tests' own


@pytest.fixture
def site(tmp_path):
    """alice's storage, a project's (lab, hers) and another (ops, not hers, its storage there all the same)."""
    me = tmp_path / "data" / "alice"
    (me / "Papers").mkdir(parents=True)
    (me / "Papers" / "draft.md").write_text("# Draft\n")
    (me / "photo.png").write_bytes(b"\x89PNG\r\n\x1a\n...")
    (me / "data.bin").write_bytes(b"\x00\x01\x02" * 10)
    (me / ".bashrc").write_text("hidden\n")
    (tmp_path / "project" / "lab").mkdir(parents=True)
    (tmp_path / "project" / "lab" / "plan.txt").write_text("the plan\n")
    (tmp_path / "project" / "ops").mkdir(parents=True)
    (tmp_path / "data" / "bob").mkdir(parents=True)
    return tmp_path


def app_for(tmp_path, key, site, registry=None, roots=None, groups=("lab",), projects=("lab", "dead")):
    s = Settings(audit_log=str(tmp_path / "a.log"), sso_issuer=ISS, site_file=str(SITE))  # the vault service keeps no session
    return TestClient(create_app(s, registry or Registry(":memory:"), key.public_key(),
                                 roots=roots or f"{site}/data/{{user}}=storage,{site}/project/{{group}}=project",
                                 data_dir=str(tmp_path / "state"), groups_of=lambda uid: list(groups) if uid == "alice" else [],
                                 projects_of=lambda uid: set(projects) if uid == "alice" else set()))


@pytest.fixture
def client(tmp_path, key, site):
    return app_for(tmp_path, key, site)


def places(client, h):
    return {(p["group"] or "me"): p for p in client.get(API, headers=h).json()["places"]}


def test_the_first_screen_is_the_list_of_places_like_smbs_shares(client, key, site):
    alice = as_user(key)
    assert client.get(API).status_code == 401
    ps = places(client, alice)
    assert set(ps) == {"me", "lab", "dead"}
    assert ps["me"]["path"] == f"{site}/data/alice" and ps["me"]["ready"] and ps["me"]["status"] == "ok" and ps["me"]["id"]
    assert ps["lab"]["path"] == f"{site}/project/lab" and ps["lab"]["status"] == "ok"
    # a project of hers with no storage yet is listed with why, not reachable
    assert ps["dead"]["ready"] is False and ps["dead"]["why"] == "no-storage" and ps["dead"]["status"] == ""
    # bob has his own place, never hers
    bob = places(client, as_user(key, "bob"))
    assert set(bob) == {"me"} and bob["me"]["path"] == f"{site}/data/bob"
    assert client.get(f"{API}/{ps['me']['id']}/files", headers=as_user(key, "bob")).status_code == 404
    assert client.get(f"{API}/{ps['lab']['id']}/files", headers=as_user(key, "bob")).status_code == 404
    assert client.get(f"{API}/nothing/files", headers=alice).status_code == 404


def test_a_folder_is_listed_and_a_file_shown_downloaded_or_opened(client, key, site):
    alice = as_user(key)
    pid = places(client, alice)["me"]["id"]
    top = client.get(f"{API}/{pid}/files", headers=alice).json()
    assert top["kind"] == "dir" and top["path"] == "" and top["ro"] is False
    # every name is listed, a hidden one too: the page leaves those out until the person asks to see them
    assert {(e["name"], e["kind"]) for e in top["entries"]} == {("Papers", "dir"), ("photo.png", "file"), ("data.bin", "file"), (".bashrc", "file")}
    papers = next(e for e in top["entries"] if e["name"] == "Papers")
    assert papers["items"] == 1 and papers["mode"] == stat.S_IMODE(os.stat(site / "data" / "alice" / "Papers").st_mode) and papers["mtime"] > 0
    note = client.get(f"{API}/{pid}/files?path=Papers/draft.md", headers=alice).json()
    assert note["kind"] == "file" and note["text"] == "# Draft\n" and note["size"] == 8
    assert client.get(f"{API}/{pid}/files?path=data.bin", headers=alice).json()["text"] is None  # not text: none shown
    assert client.get(f"{API}/{pid}/files?path=nope", headers=alice).status_code == 404
    assert client.get(f"{API}/{pid}/files?path=.bashrc", headers=alice).json()["text"] == "hidden\n"
    for bad in ("../bob", "Papers/../../bob"):
        assert client.get(f"{API}/{pid}/files?path={bad}", headers=alice).status_code == 400, bad
    raw = client.get(f"{API}/{pid}/files/raw?path=photo.png", headers=alice)
    assert raw.status_code == 200 and raw.headers["content-type"] == "image/png" and raw.headers["content-disposition"] == "inline"
    one = client.get(f"{API}/{pid}/files/download?path=Papers/draft.md", headers=alice)
    assert one.content == b"# Draft\n" and "draft.md" in one.headers["content-disposition"]
    z = zipfile.ZipFile(io.BytesIO(client.get(f"{API}/{pid}/files/download?path=Papers", headers=alice).content))
    assert z.read("draft.md") == b"# Draft\n"
    both = zipfile.ZipFile(io.BytesIO(client.get(f"{API}/{pid}/files/download?path=Papers&path=photo.png", headers=alice).content))
    assert set(both.namelist()) >= {"Papers/draft.md", "photo.png"}
    # a symlink is shown as itself and never followed
    os.symlink("/etc", site / "data" / "alice" / "out")
    assert ("out", "link") in {(e["name"], e["kind"]) for e in client.get(f"{API}/{pid}/files", headers=alice).json()["entries"]}
    assert client.get(f"{API}/{pid}/files?path=out/hostname", headers=alice).status_code in (400, 404)
    assert client.get(f"{API}/{pid}/files/raw?path=out", headers=alice).status_code == 400



@pytest.mark.parametrize("asked, status, start, end", [
    ("", 200, 0, 30), ("bytes=0-9", 206, 0, 10), ("bytes=10-", 206, 10, 30), ("bytes=-5", 206, 25, 30), ("bytes=20-999", 206, 20, 30),
    ("bytes=-999", 206, 0, 30), ("bytes=30-", 416, 0, 0), ("bytes=-0", 416, 0, 0),
    ("bytes=0-1,4-5", 200, 0, 30), ("bytes=9-3", 200, 0, 30), ("bytes=-", 200, 0, 30), ("lines=1-2", 200, 0, 30)])
def test_a_file_is_read_by_the_range_that_is_asked_for(client, key, site, asked, status, start, end):
    alice = as_user(key)
    data = bytes(range(30))
    (site / "data" / "alice" / "film.mp4").write_bytes(data)
    r = client.get(f"{API}/{places(client, alice)['me']['id']}/files/raw?path=film.mp4", headers={**alice, **({"Range": asked} if asked else {})})
    assert (r.status_code, r.content) == (status, data[start:end])
    assert r.headers["accept-ranges"] == "bytes" and r.headers["content-length"] == str(end - start)
    assert r.headers.get("content-range") == {200: None, 206: f"bytes {start}-{end - 1}/30", 416: "bytes */30"}[status]
    if status != 416:
        assert r.headers["content-type"] == "video/mp4" and r.headers["content-disposition"] == "inline"


def test_two_names_that_differ_in_large_and_small_letters_alone_are_two(client, key, site):
    """Everything the page does with a name keeps to its letters, as the disk does: made, sent, moved, renamed, opened, deleted."""
    alice = as_user(key)
    post, me = {**alice, **JSON}, site / "data" / "alice"
    if (me / "PAPERS").exists():
        pytest.skip("this disk does not tell large and small letters apart")
    at = f"{API}/{places(client, alice)['me']['id']}/files"
    def names(path=""):
        return sorted(e["name"] for e in client.get(at, headers=alice, params={"path": path}).json()["entries"] if not e["name"].startswith("."))
    def send(path, data, **more):
        begun = client.post(f"{at}/upload", headers=post, json={"path": path, "size": len(data), **more})
        assert begun.status_code == 201, begun.text
        return client.put(f"{at}/upload/{begun.json()['id']}?offset=0", headers={**alice, "Content-Type": "application/octet-stream"}, content=data).json()["path"]
    # sent beside the other: its own name, whether or not it may be given another
    assert send("Photo.PNG", b"large") == "Photo.PNG" and send("PHOTO.png", b"larger", rename=True) == "PHOTO.png"
    assert client.get(f"{at}?path=Photo.PNG", headers=alice).json()["text"] == "large" and client.get(f"{at}?path=PHOTO.png", headers=alice).json()["text"] == "larger"
    assert client.get(f"{at}?path=photo.PNG", headers=alice).status_code == 404  # no name that is merely like it
    # folders, and into the one that is meant
    assert client.post(f"{at}/mkdir", headers=post, json={"path": "papers"}).status_code == 201
    assert client.post(f"{at}/move", headers=post, json={"from": ["Photo.PNG", "PHOTO.png", "photo.png"], "into": "papers"}).status_code == 200
    assert names("papers") == ["PHOTO.png", "Photo.PNG", "photo.png"] and names("Papers") == ["draft.md"]
    # the letters alone changed, of a file and of a folder; not onto one that is there
    assert client.post(f"{at}/move", headers=post, json={"from": "papers/photo.png", "to": "papers/pHoTo.png"}).json()["path"] == "papers/pHoTo.png"
    assert client.post(f"{at}/move", headers=post, json={"from": "papers", "to": "PAPERS"}).json()["path"] == "PAPERS"
    assert client.post(f"{at}/move", headers=post, json={"from": "PAPERS", "to": "Papers"}).status_code == 409
    assert names() == ["PAPERS", "Papers", "data.bin"]
    # downloaded together, and one deleted without the other
    z = zipfile.ZipFile(io.BytesIO(client.get(f"{at}/download", headers=alice, params={"path": ["PAPERS/Photo.PNG", "PAPERS/PHOTO.png"]}).content))
    assert sorted(z.namelist()) == ["PHOTO.png", "Photo.PNG"]
    assert client.delete(at, headers=alice, params={"path": "PAPERS/Photo.PNG"}).status_code == 200
    assert names("PAPERS") == ["PHOTO.png", "pHoTo.png"] and (me / "PAPERS" / "PHOTO.png").read_bytes() == b"larger"


def test_folders_are_made_moved_and_deleted_to_the_roots_trash(client, key, site):
    alice = as_user(key)
    pid = places(client, alice)["me"]["id"]
    post, me = {**alice, **JSON}, site / "data" / "alice"
    assert client.post(f"{API}/{pid}/files/mkdir", headers=post, json={"path": "Notes/2026"}).status_code == 201
    assert (me / "Notes" / "2026").is_dir()
    assert client.post(f"{API}/{pid}/files/mkdir", headers=post, json={"path": "Notes"}).status_code == 409
    assert client.post(f"{API}/{pid}/files/mkdir", headers=post, json={"path": "../bob/in"}).status_code == 400
    assert client.post(f"{API}/{pid}/files/mkdir", headers=post, json={"path": ""}).status_code == 400
    r = client.post(f"{API}/{pid}/files/move", headers=post, json={"from": "Papers", "to": "Notes/Papers"})
    assert r.json() == {"from": "Papers", "path": "Notes/Papers"} and (me / "Notes" / "Papers" / "draft.md").is_file()
    assert client.post(f"{API}/{pid}/files/move", headers=post, json={"from": "Notes", "to": "Notes/In"}).status_code == 400
    assert client.post(f"{API}/{pid}/files/move", headers=post, json={"from": "photo.png", "to": "data.bin"}).status_code == 409
    r = client.post(f"{API}/{pid}/files/move", headers=post, json={"from": ["photo.png", "data.bin"], "into": "Notes"})
    assert [m["path"] for m in r.json()["moved"]] == ["Notes/photo.png", "Notes/data.bin"]
    gone = client.delete(f"{API}/{pid}/files?path=Notes/Papers&path=Notes/photo.png", headers=alice).json()
    assert gone["trash"] == [".trash/Notes/Papers", ".trash/Notes/photo.png"] and (me / ".trash" / "Notes" / "Papers" / "draft.md").is_file()
    assert client.delete(f"{API}/{pid}/files?path=Notes/Papers", headers=alice).status_code == 404  # every one there first
    # a second one of the same name goes beside the first in the trash
    client.post(f"{API}/{pid}/files/mkdir", headers=post, json={"path": "Notes/Papers"})
    second = client.delete(f"{API}/{pid}/files?path=Notes/Papers", headers=alice).json()["trash"][0]
    assert second.startswith(".trash/Notes/Papers.") and (me / second).is_dir()
    # what is in the trash comes back by a move, and is deleted from there for good
    back = client.post(f"{API}/{pid}/files/move", headers=post, json={"from": ".trash/Notes/photo.png", "to": "photo.png"})
    assert back.status_code == 200 and (me / "photo.png").is_file()
    assert client.delete(f"{API}/{pid}/files?path=.trash/Notes", headers=alice).json()["trash"] == [""]
    assert not (me / ".trash" / "Notes").exists()


def test_one_entry_is_said_in_full(client, key, site):
    alice = as_user(key)
    pid, me = places(client, alice)["me"]["id"], site / "data" / "alice"
    (me / "Papers" / "deep").mkdir()
    (me / "Papers" / "deep" / "a.bin").write_bytes(b"12345")
    d = client.get(f"{API}/{pid}/files/info?path=Papers", headers=alice).json()
    assert d["kind"] == "dir" and d["items"] == 2 and d["total"] == {"files": 2, "folders": 1, "bytes": 13, "more": False}
    assert d["where"] == f"{me}/Papers"  # as ssh knows it
    f = client.get(f"{API}/{pid}/files/info?path=Papers/draft.md", headers=alice).json()
    assert f["kind"] == "file" and f["size"] == 8 and "total" not in f
    os.symlink("/etc", me / "out")
    assert client.get(f"{API}/{pid}/files/info?path=out", headers=alice).json()["target"] == "/etc"  # said, not followed
    assert client.get(f"{API}/{pid}/files/info?path=nope", headers=alice).status_code == 404
    assert client.get(f"{API}/{pid}/files/info", headers=alice).json()["kind"] == "dir"  # the place itself


def test_an_upload_comes_in_pieces_and_never_overwrites(client, key, site):
    alice = as_user(key)
    pid = places(client, alice)["me"]["id"]
    post = {**alice, **JSON}
    begun = client.post(f"{API}/{pid}/files/upload", headers=post, json={"path": "In/hello.txt", "size": 5})
    assert begun.status_code == 201
    up = begun.json()["id"]
    r = client.put(f"{API}/{pid}/files/upload/{up}?offset=0", headers={**alice, "Content-Type": "application/octet-stream"}, content=b"hello")
    assert r.json() == {"path": "In/hello.txt", "size": 5, "done": True}
    f = site / "data" / "alice" / "In" / "hello.txt"
    assert f.read_bytes() == b"hello" and not os.stat(f).st_mode & 0o111  # no execute bit
    assert not [p for p in f.parent.iterdir() if p.name.endswith(".part")]
    assert client.post(f"{API}/{pid}/files/upload", headers=post, json={"path": "In/hello.txt", "size": 1}).status_code == 409
    again = client.post(f"{API}/{pid}/files/upload", headers=post, json={"path": "In/hello.txt", "size": 0, "rename": True}).json()
    assert again["path"] == "In/hello (2).txt" and (site / "data" / "alice" / "In" / "hello (2).txt").exists()


def test_what_the_web_makes_in_a_projects_storage_is_the_groups(client, key, site):
    alice = as_user(key)
    pid = places(client, alice)["lab"]["id"]
    post, lab = {**alice, **JSON}, site / "project" / "lab"
    assert {e["name"] for e in client.get(f"{API}/{pid}/files", headers=alice).json()["entries"]} == {"plan.txt"}
    client.post(f"{API}/{pid}/files/mkdir", headers=post, json={"path": "Shared/Data"})
    assert oct((lab / "Shared").stat().st_mode & 0o7777) == "0o2770" and oct((lab / "Shared" / "Data").stat().st_mode & 0o7777) == "0o2770"
    up = client.post(f"{API}/{pid}/files/upload", headers=post, json={"path": "Shared/new/x.csv", "size": 3}).json()["id"]
    client.put(f"{API}/{pid}/files/upload/{up}?offset=0", headers={**alice, "Content-Type": "application/octet-stream"}, content=b"a,b")
    assert oct((lab / "Shared" / "new").stat().st_mode & 0o7777) == "0o2770"
    assert oct((lab / "Shared" / "new" / "x.csv").stat().st_mode & 0o777) == "0o660"
    client.delete(f"{API}/{pid}/files?path=plan.txt", headers=alice)
    assert oct((lab / ".trash").stat().st_mode & 0o7777) == "0o2770"  # every member's trash, as SMB's folders are


def test_a_read_only_place_refuses_writes(tmp_path, key, site):
    c = app_for(tmp_path, key, site, roots=f"{site}/data/{{user}}=storage:ro")
    alice = as_user(key)
    pid = places(c, alice)["me"]["id"]
    assert c.get(f"{API}/{pid}/files", headers=alice).json()["ro"] is True
    assert c.post(f"{API}/{pid}/files/mkdir", headers={**alice, **JSON}, json={"path": "x"}).status_code == 403
    assert c.delete(f"{API}/{pid}/files?path=photo.png", headers=alice).status_code == 403
    assert c.get(f"{API}/{pid}/files/download?path=photo.png", headers=alice).status_code == 200


def test_root_stages_the_whole_storage_of_those_who_use_it(tmp_path, key, site):
    """A person who opens the files page (or the notes) is recorded; the reconciler then stages each offered root of
    theirs that is there — their own, and each project's — through the same mapping as a vault's folder."""
    reg = Registry(str(tmp_path / "state" / "vault.db"))
    assert mounts.vault_picks(tmp_path / "state") == []
    c = app_for(tmp_path, key, site, registry=reg)
    c.get(API, headers=as_user(key))
    assert mounts.vault_picks(tmp_path / "state") == [("alice", [(mounts.ROOTS, True)])]
    me = pwd.getpwuid(os.getuid())
    lab_gid = os.stat(site / "project" / "lab").st_gid

    def getpw(user):
        if user != "alice":
            raise KeyError(user)
        return pwd.struct_passwd((user, "x", me.pw_uid, me.pw_gid, "", "/", "/bin/sh"))

    offered = mounts.parse(f"{site}/data/{{user}}=storage,{site}/project/{{group}}=project")
    p = mounts.plan(tmp_path / "state", tmp_path / "stage", 999, offered, min_uid=0, getpw=getpw, picks=mounts.vault_picks,
                    groups=lambda pw: [("lab", lab_gid), ("nolab", lab_gid + 1)])
    assert sorted(s.host for s in p.stages) == sorted([str((site / "data" / "alice").resolve()), str((site / "project" / "lab").resolve())])
    lab = next(s for s in p.stages if s.host.endswith("/lab"))
    assert lab.whole and lab.gid == lab_gid and lab.target == str(mounts.staged_path(tmp_path / "stage", "alice", f"{site}/project/lab"))
    assert set(p.status["alice"]) == {f"{site}/data/alice", f"{site}/project/lab"}  # a group with no storage: nothing to stage
    # an offer read-only is staged read-only
    ro = mounts.plan(tmp_path / "state", tmp_path / "stage", 999, mounts.parse(f"{site}/data/{{user}}=storage:ro"), min_uid=0,
                     getpw=getpw, picks=mounts.vault_picks)
    assert [s.ro for s in ro.stages] == [True] and ro.status["alice"][f"{site}/data/alice"] == "ok"


def test_a_place_says_how_near_it_is_to_where_it_holds_no_more(tmp_path, monkeypatch):
    import os
    from types import SimpleNamespace

    from portal import filecore

    mb = 1 << 20
    assert [filecore.fullness(x, 10 * mb) for x in (None, 0, 8 * mb - 1, 8 * mb, 10 * mb, 10 * mb + 1)] == ["", "", "", "near", "near", "over"]
    assert filecore.fullness(5, None) == ""
    # a dataset of 100 blocks, 90 taken; what the filesystem keeps for root (5) is no room of anyone's
    monkeypatch.setattr(os, "statvfs", lambda at: SimpleNamespace(f_blocks=100, f_bfree=10, f_bavail=5, f_frsize=4096))
    assert filecore.Storage(tmp_path).room() == {"size": 90 * 4096, "limit": 95 * 4096, "full": "near"}
