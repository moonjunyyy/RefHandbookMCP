"""Uploads in pieces (portal/uploads.py): the protocol itself, a vault's upload over HTTP, and the site's routes that
let a piece through (deploy/site.toml)."""
import os
import re
import stat
import time
import tomllib

import pytest

from portal import uploads
from portal.uploads import CHUNK, UploadError, Uploads, free

from .conftest import SITE
from .test_vault import JSON, as_user, client, home, key, register  # noqa: F401 — fixtures


def test_a_free_name_beside_a_taken_one():
    taken = {"a.txt", "a (2).txt", "d/archive.tar.gz", ".bashrc", "notes"}
    assert free("b.txt", taken.__contains__) == "b.txt"
    assert free("a.txt", taken.__contains__) == "a (3).txt"
    assert free("d/archive.tar.gz", taken.__contains__) == "d/archive.tar (2).gz"
    assert free(".bashrc", taken.__contains__) == ".bashrc (2)"
    assert free("notes", taken.__contains__) == "notes (2)"


def test_pieces_gather_at_their_offsets_and_nothing_else(tmp_path):
    ups = Uploads(tmp_path / "state")
    up = ups.begin("alice", "doc.bin", 6, lambda i: tmp_path / f"{i}.part")
    assert up.answer() == {"id": up.id, "path": "doc.bin", "size": 6, "offset": 0, "chunk": CHUNK}
    assert ups.append("alice", up.id, 0, b"abc")[1] == 3
    with pytest.raises(UploadError) as e:  # a piece sent twice: the part says where it stands
        ups.append("alice", up.id, 0, b"abc")
    assert e.value.status == 409 and "3" in e.value.message
    with pytest.raises(UploadError) as e:  # more than was said
        ups.append("alice", up.id, 3, b"defg")
    assert e.value.status == 400
    for who, uid in (("bob", up.id), ("alice", "../../etc"), ("alice", "0" * 24)):  # another's, a path, none
        with pytest.raises(UploadError) as e:
            ups.append(who, uid, 3, b"d")
        assert e.value.status == 404
    assert ups.append("alice", up.id, 3, b"def")[1] == 6
    assert (tmp_path / f"{up.id}.part").read_bytes() == b"abcdef"
    mode = stat.S_IMODE(os.stat(up.part).st_mode)
    assert not mode & 0o111  # a file uploaded is never executable (A15)
    ups.cancel("alice", up.id)
    assert not os.path.exists(up.part) and not list((tmp_path / "state").glob("*.json"))


def test_a_part_left_behind_is_thrown_away(tmp_path):
    ups = Uploads(tmp_path / "state")
    old = ups.begin("alice", "a", 5, lambda i: tmp_path / f"{i}.part")
    new = ups.begin("alice", "b", 5, lambda i: tmp_path / f"{i}.part")
    past = time.time() - uploads.STALE - 10
    os.utime(ups.state / f"{old.id}.json", (past, past))
    assert ups.sweep() == 1
    assert not os.path.exists(old.part) and os.path.exists(new.part)


def test_a_vault_takes_a_file_of_any_kind_in_pieces(client, key, home):  # noqa: F811 — fixtures
    alice = as_user(key)
    vid = register(client, alice, "storage/Obsidian/Research").json()["id"]
    api, post = f"/vault/api/v1/vaults/{vid}", {**alice, **JSON, "X-Requested-With": "fetch"}
    vault = home / "data" / "alice" / "Obsidian" / "Research"
    raw = {**alice, "Content-Type": "application/octet-stream"}
    data = bytes(range(256)) * 3
    r = client.post(f"{api}/upload", headers=post, json={"path": "Papers/2026/scan.pdf", "size": len(data)})
    assert r.status_code == 201, r.text
    up = r.json()
    assert up["offset"] == 0 and up["chunk"] == CHUNK and up["path"] == "Papers/2026/scan.pdf"
    # the part is hidden beside where the file will stand: the tree does not show it
    assert [p.name for p in (vault / "Papers" / "2026").iterdir()] == [f".scan.pdf.{up['id']}.part"]
    assert "Papers/2026/scan.pdf" not in str(client.get(f"{api}/tree", headers=alice).json())
    assert client.put(f"{api}/upload/{up['id']}?offset=0", headers=raw, content=data[:500]).json() == {"id": up["id"], "offset": 500}
    again = client.put(f"{api}/upload/{up['id']}?offset=0", headers=raw, content=data[:500])  # the same piece twice
    assert again.status_code == 409
    assert client.get(f"{api}/upload/{up['id']}", headers=alice).json()["offset"] == 500  # where to go on from
    assert client.get(f"{api}/upload/{up['id']}", headers=as_user(key, "bob")).status_code == 404  # alice's only
    done = client.put(f"{api}/upload/{up['id']}?offset=500", headers=raw, content=data[500:]).json()
    assert done == {"path": "Papers/2026/scan.pdf", "size": len(data), "done": True}
    f = vault / "Papers" / "2026" / "scan.pdf"
    assert f.read_bytes() == data and not stat.S_IMODE(f.stat().st_mode) & 0o111
    assert [p.name for p in f.parent.iterdir()] == ["scan.pdf"]
    # a name taken is refused, or, asked for, the file stands beside it
    assert client.post(f"{api}/upload", headers=post, json={"path": "Papers/2026/scan.pdf", "size": 1}).status_code == 409
    beside = client.post(f"{api}/upload", headers=post, json={"path": "Papers/2026/scan.pdf", "size": 0, "rename": True})
    assert beside.status_code == 201 and beside.json() == {"path": "Papers/2026/scan (2).pdf", "size": 0, "done": True}
    assert (vault / "Papers" / "2026" / "scan (2).pdf").read_bytes() == b""
    for bad in ("../out", ".hidden/x", ""):
        assert client.post(f"{api}/upload", headers=post, json={"path": bad, "size": 1}).status_code == 400, bad
    assert client.post(f"{api}/upload", headers=post, json={"path": "x.bin", "size": -1}).status_code == 400
    # a piece past the size of one, and a name taken meanwhile: the file stands beside it, nothing overwritten
    up = client.post(f"{api}/upload", headers=post, json={"path": "notes.txt.bak", "size": 3}).json()
    assert client.put(f"{api}/upload/{up['id']}?offset=0", headers=raw, content=b"x" * (CHUNK + 1)).status_code == 413
    (vault / "notes.txt.bak").write_text("theirs")
    assert client.put(f"{api}/upload/{up['id']}?offset=0", headers=raw, content=b"new").json()["path"] == "notes.txt (2).bak"
    assert (vault / "notes.txt.bak").read_text() == "theirs"
    # thrown away: the part goes
    up = client.post(f"{api}/upload", headers=post, json={"path": "big.iso", "size": 10}).json()
    assert client.delete(f"{api}/upload/{up['id']}", headers=post).json() == {"cancelled": up["id"]}
    assert not any(p.name.endswith(".part") for p in vault.iterdir())


def _bytes(size: str) -> int:
    n, unit = re.fullmatch(r"(\d+)([kmg]?)", size).groups()
    return int(n) << {"": 0, "k": 10, "m": 20, "g": 30}[unit]


def test_the_routes_of_uploads_let_a_piece_through():
    site = tomllib.loads(SITE.read_text())
    routes = {r["path"]: r for a in site["app"] for r in a.get("route", [])}
    for path in ("/agents/api/v1/files/upload", "/agents/api/v1/places/", "/vault/api/"):
        assert _bytes(routes[path]["body"]) >= CHUNK, path
