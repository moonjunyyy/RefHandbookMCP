"""The vaults (portal/vault.py): a person's markdown directories, read and written through the service,
with an index for search and links; and what root would stage for it (refhandbook/agents/mounts.py)."""
import os

import pytest
from .conftest import SITE
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from portal import tokens
from portal.config import Settings
from portal.vault import Registry, Vault, VaultError, clean, create_app
from refhandbook.agents import mounts

ISS = "https://www.m00nny.kr"
JSON = {"Content-Type": "application/json"}


@pytest.fixture
def key():
    return Ed25519PrivateKey.generate()


@pytest.fixture
def home(tmp_path):
    """alice's storage, with a vault in it as Obsidian leaves one."""
    v = tmp_path / "data" / "alice" / "Obsidian" / "Research"
    (v / ".obsidian").mkdir(parents=True)
    (v / ".obsidian" / "app.json").write_text("{}")
    (v / "Home.md").write_text("# Home\n\nStart at [[Ideas/Operators]] and [[Lie algebras|the algebras]]. #math\n")
    (v / "Ideas").mkdir()
    (v / "Ideas" / "Operators.md").write_text("# Operators\n\nAn operator $T$ on the chain. See [[Home]] and [[Missing note]]. #math #draft\n")
    (v / "Lie algebras.md").write_text("The algebras: $[x, y]$, a bracket. Back to [[Ideas/Operators#Chain]].\n")
    (v / "Ideas" / "figure.png").write_bytes(b"\x89PNG\r\n\x1a\n...")
    (v / "notes.txt").write_text("plain text\n")
    (tmp_path / "data" / "bob").mkdir()
    return tmp_path


@pytest.fixture
def client(tmp_path, key, home):
    s = Settings(session_secret="x" * 40, audit_log=str(tmp_path / "a.log"), sso_issuer=ISS, site_file=str(SITE))
    return TestClient(create_app(s, Registry(":memory:"), key.public_key(), roots=f"{home}/data/{{user}}=storage",
                                 data_dir=str(tmp_path / "state")))


def as_user(key, uid="alice", aud="vault"):
    return {"X-Auth-Token": tokens.issue(key, ISS, aud, uid)}


def register(client, h, path, name="Research"):
    return client.post("/vault/api/v1/vaults", headers={**h, **JSON}, json={"path": path, "name": name})


def test_paths_inside_a_vault_are_clean():
    assert clean("Ideas/Operators.md") == "Ideas/Operators.md" and clean("/Ideas//x.md/") == "Ideas/x.md"
    for bad in ("", "../x.md", "a/../b.md", ".obsidian/app.json", "a/.hidden.md", "a\0b"):
        with pytest.raises(VaultError):
            clean(bad)


def test_a_person_registers_a_directory_of_their_storage(client, key, home):
    alice, bob = as_user(key), as_user(key, "bob")
    assert client.get("/vault/api/v1/vaults").status_code == 401
    assert client.get("/vault/api/v1/vaults", headers=as_user(key, aud="calendar")).status_code == 401
    r = client.get("/vault/api/v1/vaults", headers=alice).json()
    assert r["vaults"] == [] and r["roots"] == [f"{home}/data/alice"]
    r = register(client, alice, f"{home}/data/alice/Obsidian/Research")
    assert r.status_code == 201 and r.json()["status"] == "ok" and r.json()["reason"] == "" and r.json()["name"] == "Research"
    vid = r.json()["id"]
    assert register(client, alice, f"{home}/data/alice/Obsidian/Research").status_code == 409  # once
    assert register(client, alice, f"{home}/data/bob").status_code == 400  # not hers to register
    r = register(client, alice, "/etc")
    assert r.status_code == 400 and f"{home}/data/alice" in r.json()["error"]  # the refusal says where a vault may be
    r = register(client, alice, "storage/Obsidian/../..")
    assert r.status_code == 400 and ".." in r.json()["error"]
    # a folder that is not there is asked about first ('make it?'), and made when the person says so
    asked = register(client, alice, "storage/Nowhere")
    assert asked.status_code == 404 and asked.json()["error"]["code"] == "missing" and "만들까요" in asked.json()["error"]["message"]
    assert not (home / "data" / "alice" / "Nowhere").exists() and client.get("/vault/api/v1/vaults", headers=alice).json()["vaults"][1:] == []
    made = client.post("/vault/api/v1/vaults", headers={**alice, **JSON}, json={"path": "storage/Nowhere", "create": True}).json()
    assert made["status"] == "ok" and (home / "data" / "alice" / "Nowhere").is_dir()
    # a vault whose folder went: the card says so, and what to do — make it again
    (home / "data" / "alice" / "Nowhere").rmdir()
    gone = next(v for v in client.get("/vault/api/v1/vaults", headers=alice).json()["vaults"] if v["id"] == made["id"])
    assert gone["status"] == "error" and "폴더가 없습니다" in gone["reason"] and gone["missing"] is True
    assert client.get(f"/vault/api/v1/vaults/{gone['id']}/tree", headers=alice).status_code == 404
    assert client.post(f"/vault/api/v1/vaults/{gone['id']}/create", headers=bob).status_code == 404  # not bob's
    again = client.post(f"/vault/api/v1/vaults/{gone['id']}/create", headers=alice).json()
    assert again["status"] == "ok" and again["reason"] == "" and again["missing"] is False and (home / "data" / "alice" / "Nowhere").is_dir()
    # or made by the person elsewhere (over SMB): a retry finds it
    (home / "data" / "alice" / "Nowhere").rmdir()
    (home / "data" / "alice" / "Nowhere").mkdir()
    again = client.post(f"/vault/api/v1/vaults/{gone['id']}/retry", headers=alice).json()
    assert again["status"] == "ok" and again["reason"] == ""
    assert client.patch(f"/vault/api/v1/vaults/{gone['id']}", headers={**alice, **JSON}, json={"name": "Somewhere"}).json()["name"] == "Somewhere"
    assert client.patch(f"/vault/api/v1/vaults/{gone['id']}", headers={**alice, **JSON}, json={"name": " "}).status_code == 400
    assert client.patch(f"/vault/api/v1/vaults/{gone['id']}", headers={**bob, **JSON}, json={"name": "x"}).status_code == 404
    assert client.post(f"/vault/api/v1/vaults/{gone['id']}/retry", headers=bob).status_code == 404
    assert [v["id"] for v in client.get("/vault/api/v1/vaults", headers=bob).json()["vaults"]] == []
    assert client.get(f"/vault/api/v1/vaults/{vid}/tree", headers=bob).status_code == 404
    assert client.delete(f"/vault/api/v1/vaults/{vid}", headers=bob).status_code == 404
    assert client.delete(f"/vault/api/v1/vaults/{vid}", headers=alice).status_code == 204
    assert (home / "data" / "alice" / "Obsidian" / "Research" / "Home.md").exists()  # the files stay


def test_the_tree_the_notes_and_the_attachments(client, key, home):
    alice = as_user(key)
    vid = register(client, alice, "storage/Obsidian/Research").json()["id"]
    tree = client.get(f"/vault/api/v1/vaults/{vid}/tree", headers=alice).json()
    names = {(c["path"], c["type"]) for c in tree["children"]}
    assert names == {("Home.md", "note"), ("Lie algebras.md", "note"), ("notes.txt", "text"), ("Ideas", "dir")}  # .obsidian hidden
    ideas = next(c for c in tree["children"] if c["path"] == "Ideas")
    assert {(c["path"], c["type"]) for c in ideas["children"]} == {("Ideas/Operators.md", "note"), ("Ideas/figure.png", "file")}
    note = client.get(f"/vault/api/v1/vaults/{vid}/file?path=Ideas/Operators.md", headers=alice).json()
    assert note["text"].startswith("# Operators") and len(note["sha256"]) == 64 and note["size"] > 0
    assert client.get(f"/vault/api/v1/vaults/{vid}/file?path=Ideas/figure.png", headers=alice).status_code == 415
    assert client.get(f"/vault/api/v1/vaults/{vid}/file?path=Nope.md", headers=alice).status_code == 404
    assert client.get(f"/vault/api/v1/vaults/{vid}/file?path=../../bob/x.md", headers=alice).status_code == 400
    assert client.get(f"/vault/api/v1/vaults/{vid}/file?path=.obsidian/app.json", headers=alice).status_code == 400
    raw = client.get(f"/vault/api/v1/vaults/{vid}/raw?path=Ideas/figure.png", headers=alice)
    assert raw.status_code == 200 and raw.headers["content-type"] == "image/png" and raw.content.startswith(b"\x89PNG")
    # a symlink leading out of the vault is refused
    os.symlink("/etc/hostname", home / "data" / "alice" / "Obsidian" / "Research" / "out.md")
    assert client.get(f"/vault/api/v1/vaults/{vid}/file?path=out.md", headers=alice).status_code == 400


def test_folders_are_made_moved_and_trashed_like_notes(client, key, home):
    alice = as_user(key)
    vid = register(client, alice, "storage/Obsidian/Research").json()["id"]
    api, post = f"/vault/api/v1/vaults/{vid}", {**alice, **JSON}
    vault = home / "data" / "alice" / "Obsidian" / "Research"
    made = client.post(f"{api}/mkdir", headers=post, json={"path": "Drafts/2026"})
    assert made.status_code == 201 and made.json() == {"path": "Drafts/2026"} and (vault / "Drafts" / "2026").is_dir()
    # a folder that holds nothing yet stands in the tree
    tree = client.get(f"{api}/tree", headers=alice).json()
    drafts = next(c for c in tree["children"] if c["path"] == "Drafts")
    assert drafts["type"] == "dir" and [(c["path"], c["type"], c["children"]) for c in drafts["children"]] == [("Drafts/2026", "dir", [])]
    for taken in ("Drafts", "Home.md", "Home.md/Sub"):  # a folder has the name; a note has it; a note stands where a parent would
        assert client.post(f"{api}/mkdir", headers=post, json={"path": taken}).status_code == 409, taken
    for bad in ("../out", ".hidden", ""):
        assert client.post(f"{api}/mkdir", headers=post, json={"path": bad}).status_code == 400, bad
    # a folder moves with what it holds, never into itself, never onto a name that is taken
    assert client.post(f"{api}/move", headers=post, json={"from": "Ideas", "to": "Ideas/Old"}).status_code == 400
    assert client.post(f"{api}/move", headers=post, json={"from": "Ideas", "to": "Drafts"}).status_code == 409
    assert client.post(f"{api}/move", headers=post, json={"from": "Ideas", "to": "Drafts/Ideas"}).json() == {"path": "Drafts/Ideas"}
    assert client.get(f"{api}/file?path=Drafts/Ideas/Operators.md", headers=alice).status_code == 200
    found = {h["path"] for h in client.get(f"{api}/search?q=operator", headers=alice).json()["hits"]}
    assert "Drafts/Ideas/Operators.md" in found and not any(p.startswith("Ideas/") for p in found)  # the index follows the move
    # and goes to the trash whole
    gone = client.delete(f"{api}/file?path=Drafts", headers=alice).json()
    assert gone["trash"] == ".trash/Drafts" and (vault / ".trash" / "Drafts" / "Ideas" / "Operators.md").is_file()
    assert "Drafts" not in {c["path"] for c in client.get(f"{api}/tree", headers=alice).json()["children"]}


def test_writes_are_guarded_by_the_hash_they_read(client, key, home):
    alice = as_user(key)
    vid = register(client, alice, "storage/Obsidian/Research").json()["id"]
    url = f"/vault/api/v1/vaults/{vid}/file?path=Home.md"
    note = client.get(url, headers=alice).json()
    # without the hash an existing note is not overwritten; with a stale one neither
    assert client.put(url, headers={**alice, **JSON}, json={"text": "x"}).status_code == 409
    assert client.put(url, headers={**alice, **JSON, "If-Match": "0" * 64}, json={"text": "x"}).status_code == 412
    r = client.put(url, headers={**alice, **JSON, "If-Match": note["sha256"]}, json={"text": "# Home\n\nchanged\n"})
    assert r.status_code == 200 and r.json()["sha256"] != note["sha256"]
    assert (home / "data" / "alice" / "Obsidian" / "Research" / "Home.md").read_text() == "# Home\n\nchanged\n"
    # a new note needs no hash, and makes its folders; a hash for a note that is not there is a 412
    new = f"/vault/api/v1/vaults/{vid}/file?path=Daily/2026-11-02.md"
    assert client.put(new, headers={**alice, **JSON, "If-Match": note["sha256"]}, json={"text": "x"}).status_code == 412
    assert client.put(new, headers={**alice, **JSON}, json={"text": "- [ ] write\n"}).status_code == 200
    assert (home / "data" / "alice" / "Obsidian" / "Research" / "Daily" / "2026-11-02.md").read_text() == "- [ ] write\n"
    assert client.put(new, headers={**alice, "Content-Type": "text/plain"}, content="x").status_code == 415
    assert client.put(f"/vault/api/v1/vaults/{vid}/file?path=Ideas/figure.png", headers={**alice, **JSON}, json={"text": "x"}).status_code == 415
    assert client.put(f"/vault/api/v1/vaults/{vid}/file?path=a.md", headers={**alice, **JSON}, json={"text": 5}).status_code == 400
    # move, and to the trash
    r = client.post(f"/vault/api/v1/vaults/{vid}/move", headers={**alice, **JSON}, json={"from": "Daily/2026-11-02.md", "to": "Daily/today.md"})
    assert r.status_code == 200 and (home / "data" / "alice" / "Obsidian" / "Research" / "Daily" / "today.md").exists()
    assert client.post(f"/vault/api/v1/vaults/{vid}/move", headers={**alice, **JSON}, json={"from": "Daily/today.md", "to": "Home.md"}).status_code == 409
    r = client.delete(f"/vault/api/v1/vaults/{vid}/file?path=Daily/today.md", headers=alice)
    assert r.status_code == 200 and r.json()["trash"] == ".trash/Daily/today.md"
    assert (home / "data" / "alice" / "Obsidian" / "Research" / ".trash" / "Daily" / "today.md").exists()
    assert client.delete(f"/vault/api/v1/vaults/{vid}/file?path=Daily/today.md", headers=alice).status_code == 404
    tree = client.get(f"/vault/api/v1/vaults/{vid}/tree", headers=alice).json()
    assert ".trash" not in {c["name"] for c in tree["children"]}


def test_search_links_backlinks_recent_and_tags(client, key, home):
    alice = as_user(key)
    vid = register(client, alice, "storage/Obsidian/Research").json()["id"]
    hits = client.get(f"/vault/api/v1/vaults/{vid}/search?q=bracket", headers=alice).json()["hits"]
    assert [h["path"] for h in hits] == ["Lie algebras.md"] and "[bracket]" in hits[0]["snippet"]
    assert {h["path"] for h in client.get(f"/vault/api/v1/vaults/{vid}/search?q=oper", headers=alice).json()["hits"]} == {"Ideas/Operators.md", "Home.md", "Lie algebras.md"}  # the links name it too
    assert client.get(f"/vault/api/v1/vaults/{vid}/search?q=", headers=alice).json()["hits"] == []
    assert client.get(f"/vault/api/v1/vaults/{vid}/search?q=%22unbalanced", headers=alice).status_code == 200
    links = client.get(f"/vault/api/v1/vaults/{vid}/links?path=Home.md", headers=alice).json()
    assert links["links"] == [{"path": "Ideas/Operators.md", "text": "Ideas/Operators"}, {"path": "Lie algebras.md", "text": "Lie algebras"}]
    assert links["backlinks"] == ["Ideas/Operators.md"]
    ops = client.get(f"/vault/api/v1/vaults/{vid}/links?path=Ideas/Operators.md", headers=alice).json()
    assert ops["links"] == [{"path": "Home.md", "text": "Home"}, {"path": None, "text": "Missing note"}]
    assert ops["backlinks"] == ["Home.md", "Lie algebras.md"]  # a heading link and a path link both count
    tags = client.get(f"/vault/api/v1/vaults/{vid}/tags", headers=alice).json()["tags"]
    assert tags == [{"tag": "math", "notes": 2}, {"tag": "draft", "notes": 1}]
    # a change is seen on the next look: the note is recent, its new link counts
    url = f"/vault/api/v1/vaults/{vid}/file?path=Lie algebras.md"
    h = client.get(url, headers=alice).json()["sha256"]
    client.put(url, headers={**alice, **JSON, "If-Match": h}, json={"text": "Now about [[Home]] only.\n"})
    recent = client.get(f"/vault/api/v1/vaults/{vid}/recent?n=2", headers=alice).json()["notes"]
    assert recent[0]["path"] == "Lie algebras.md" and len(recent) == 2
    assert client.get(f"/vault/api/v1/vaults/{vid}/links?path=Home.md", headers=alice).json()["backlinks"] == ["Ideas/Operators.md", "Lie algebras.md"]
    assert [h["path"] for h in client.get(f"/vault/api/v1/vaults/{vid}/search?q=bracket", headers=alice).json()["hits"]] == []


def test_root_stages_what_people_registered(tmp_path):
    """The reconciler reads the vault registry (--picks vault) and plans the same idmapped stage as for
    the handbook's policy mounts: a registered directory of theirs, under an offered root."""
    reg = Registry(str(tmp_path / "state" / "vault.db"))
    (tmp_path / "data" / "alice" / "Research").mkdir(parents=True)
    reg.add("alice", "Research", str(tmp_path / "data" / "alice" / "Research"))
    reg.add("alice", "Nowhere", str(tmp_path / "data" / "alice" / "Nowhere"))
    reg.add("bob", "Research", str(tmp_path / "data" / "bob" / "Research"))
    picks = mounts.vault_picks(tmp_path / "state")
    assert picks == [("alice", [(str(tmp_path / "data" / "alice" / "Nowhere"), True), (str(tmp_path / "data" / "alice" / "Research"), True)]),
                     ("bob", [(str(tmp_path / "data" / "bob" / "Research"), True)])]
    import pwd

    me = pwd.getpwuid(os.getuid())

    def getpw(user):
        if user != "alice":
            raise KeyError(user)
        return pwd.struct_passwd((user, "x", me.pw_uid, me.pw_gid, "", "/", "/bin/sh"))

    p = mounts.plan(tmp_path / "state", tmp_path / "stage", 999, mounts.parse(f"{tmp_path}/data/{{user}}=storage"),
                    min_uid=0, getpw=getpw, picks=mounts.vault_picks)
    assert [s.host for s in p.stages] == [str((tmp_path / "data" / "alice" / "Research").resolve())]
    assert p.status["alice"][str(tmp_path / "data" / "alice" / "Nowhere")].endswith("does not exist")
    assert p.skipped == ["bob: no such account"]
    assert mounts.vault_picks(tmp_path / "nothing") == []


def test_the_index_is_written_in_one_transaction(tmp_path):
    """A pass over the notes is one transaction. Statement by statement, the first index of a vault of 2,700 notes
    took seven minutes, and the service answered nothing else meanwhile."""
    for i in range(30):
        (tmp_path / f"n{i}.md").write_text(f"[[n{(i + 1) % 30}]] #t{i % 3}\n")
    v = Vault(tmp_path, ":memory:")
    said: list[str] = []
    v.index.set_trace_callback(said.append)
    v.refresh(force=True)
    v.index.set_trace_callback(None)
    assert said.count("BEGIN") == 1 and said.count("COMMIT") == 1
    begin, commit = said.index("BEGIN"), said.index("COMMIT")
    writes = [i for i, s in enumerate(said) if s.startswith(("INSERT", "DELETE", "REPLACE"))]
    assert sum(1 for s in said if s.startswith("INSERT INTO fts VALUES")) == 30 and all(begin < i < commit for i in writes)
    assert v.links("n0.md")["backlinks"] == ["n29.md"]


def test_a_bare_name_is_the_first_note_of_that_name(tmp_path):
    """[[Same]] with two notes of that name means the first path in order — the answer it had when every link was
    searched for among every note (twelve seconds for one note's backlinks on a vault of 2,700)."""
    for d in ("a", "b"):
        (tmp_path / d).mkdir()
        (tmp_path / d / "Same.md").write_text("x\n")
    (tmp_path / "c.md").write_text("[[Same]] and [[b/Same]] and [[SAME]] and [[Nowhere]]\n")
    v = Vault(tmp_path, ":memory:")
    assert v.links("c.md")["links"] == [{"path": "a/Same.md", "text": "Same"}, {"path": "b/Same.md", "text": "b/Same"}, {"path": None, "text": "Nowhere"}]
    assert v.links("a/Same.md")["backlinks"] == ["c.md"] and v.links("b/Same.md")["backlinks"] == ["c.md"]
    paths = {"a/Same.md", "b/Same.md", "c.md"}
    assert all(v.resolve_link(x, paths) == v.resolve_link(x, paths, v.names(paths)) for x in ("Same", "same", "b/Same", "a/Same.md", "Nowhere", "x/c", ""))


def test_reading_does_not_wait_for_the_index(client, home):
    """The handlers that read are plain functions — the framework runs those off the event loop — and a note's text
    and the tree do not take the index's lock: a note opens while another's backlinks are still being found."""
    import inspect
    import threading
    reads = {r.path.rsplit("/", 1)[1]: r.endpoint for r in client.app.routes if "GET" in (getattr(r, "methods", None) or ()) and "/vaults/{vid}/" in r.path}
    assert set(reads) == {"tree", "file", "raw", "search", "links", "recent", "tags", "{up}"}  # {up}: where an upload stands
    assert not [name for name, fn in reads.items() if inspect.iscoroutinefunction(fn)]
    v = Vault(home / "data" / "alice" / "Obsidian" / "Research", ":memory:")
    got: list = []
    with v._lock:  # the index is busy
        th = threading.Thread(target=lambda: got.append((v.read("Home.md")["path"], bool(v.tree()["children"]))))
        th.start()
        th.join(5)
    assert got == [("Home.md", True)]


# ── a project's vault: a directory under a group's root, every member's ───────────────────


def test_a_projects_vault_is_every_members(tmp_path, key):
    notes = tmp_path / "project" / "alpha" / "Notes"
    notes.mkdir(parents=True)
    (notes / "Plan.md").write_text("# Plan\n\nWhat we do next.\n")
    (tmp_path / "project" / "beta").mkdir()
    member = {"alice": ["alice", "alpha", "ghost"], "bob": ["alpha", "bob"], "carol": ["carol"]}
    s = Settings(session_secret="x" * 40, audit_log=str(tmp_path / "a.log"), sso_issuer=ISS, site_file=str(SITE))
    c = TestClient(create_app(s, Registry(":memory:"), key.public_key(), data_dir=str(tmp_path / "state"),
                              roots=f"{tmp_path}/data/{{user}}=storage,{tmp_path}/project/{{group}}=project",
                              groups_of=lambda uid: member.get(uid, []),
                              projects_of=lambda uid: {"alpha", "beta", "ghost"} if uid == "alice" else set()))
    alice, bob, carol = as_user(key, "alice"), as_user(key, "bob"), as_user(key, "carol")
    V = "/vault/api/v1/vaults"
    # where one may be: the person's own storage, and the root of each group of theirs that is there
    assert c.get(V, headers=alice).json()["roots"] == [f"{tmp_path}/data/alice", f"{tmp_path}/project/alpha"]
    # the list 'add a vault' offers: those, and every other project of theirs with why no vault can be put there yet —
    # its storage is there and the system does not list them in the group (beta), or its storage is not there (ghost)
    assert c.get(V, headers=alice).json()["places"] == [
        {"path": f"{tmp_path}/data/alice", "group": None, "ready": True, "why": "", "ro": False},
        {"path": f"{tmp_path}/project/alpha", "group": "alpha", "ready": True, "why": "", "ro": False},
        {"path": f"{tmp_path}/project/beta", "group": "beta", "ready": False, "why": "not-member", "ro": False},
        {"path": f"{tmp_path}/project/ghost", "group": "ghost", "ready": False, "why": "no-storage", "ro": False}]
    assert c.get(V, headers=carol).json()["places"] == [{"path": f"{tmp_path}/data/carol", "group": None, "ready": True, "why": "", "ro": False}]
    # a site that offers no project storage for notes says so for each project, and offers the person's own
    plain = TestClient(create_app(s, Registry(":memory:"), key.public_key(), data_dir=str(tmp_path / "state2"),
                                  roots=f"{tmp_path}/data/{{user}}=storage", projects_of=lambda uid: {"alpha"}))
    assert plain.get(V, headers=alice).json()["places"] == [
        {"path": f"{tmp_path}/data/alice", "group": None, "ready": True, "why": "", "ro": False},
        {"path": "", "group": "alpha", "ready": False, "why": "not-offered", "ro": False}]
    assert plain.get(V, headers=alice).json()["roots"] == [f"{tmp_path}/data/alice"]
    assert c.get(V, headers=carol).json()["roots"] == [f"{tmp_path}/data/carol"]
    r = register(c, alice, str(notes), "Notes")
    assert r.status_code == 201 and r.json()["group"] == "alpha" and r.json()["status"] == "ok"
    vid = r.json()["id"]
    # the other member has it without registering, reads and writes it; one outside does not see it
    assert [(v["id"], v["group"]) for v in c.get(V, headers=bob).json()["vaults"]] == [(vid, "alpha")]
    assert c.get(f"{V}/{vid}/file?path=Plan.md", headers=bob).json()["text"].startswith("# Plan")
    assert c.get(V, headers=carol).json()["vaults"] == [] and c.get(f"{V}/{vid}/tree", headers=carol).status_code == 404
    assert register(c, bob, str(notes)).status_code == 409  # registered once, for all
    assert register(c, carol, str(notes)).status_code == 400 and register(c, alice, f"{tmp_path}/project/beta").status_code == 400
    assert c.patch(f"{V}/{vid}", headers={**bob, **JSON}, json={"name": "Shared"}).json()["name"] == "Shared"
    assert c.get(V, headers=alice).json()["vaults"][0]["name"] == "Shared"
    # root stages it for each member (the registry keeps it under @alpha)
    reg = Registry(str(tmp_path / "state" / "vault.db"))
    reg.add("@alpha", "Notes", str(notes))
    reg.add("alice", "Own", f"{tmp_path}/data/alice/Own")
    who = {"alpha": ["alice", "bob"]}
    assert mounts.vault_picks(tmp_path / "state", members=lambda g: who.get(g, [])) == [
        ("alice", [(f"{tmp_path}/data/alice/Own", True), (str(notes), True)]), ("bob", [(str(notes), True)])]
    assert mounts.vault_picks(tmp_path / "state", members=lambda g: []) == [("alice", [(f"{tmp_path}/data/alice/Own", True)])]
    # one who leaves the project has it no more; a member takes it off for everyone, the files stay
    member["bob"] = ["bob"]
    assert c.get(V, headers=bob).json()["vaults"] == [] and c.delete(f"{V}/{vid}", headers=bob).status_code == 404
    assert c.delete(f"{V}/{vid}", headers=alice).status_code == 204 and (notes / "Plan.md").exists()
    # a person's own vault is no group's
    (tmp_path / "data" / "alice" / "Own").mkdir(parents=True)
    assert register(c, alice, f"{tmp_path}/data/alice/Own").json()["group"] is None
