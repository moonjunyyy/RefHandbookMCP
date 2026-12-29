"""The sandbox's JSON API (/sandbox/api/v1, refhandbook/agents/containers.py): the containers, the images they stand on, the
units they stack, the jobs. It is the user's channel: only the signed-in user of this server, from the site's own pages."""

from __future__ import annotations

import json
import os
import shutil
import time

import pytest

from refhandbook.agents import workspace as W
from refhandbook.agents.layers import LayerStore
from refhandbook.agents.workspace import system_root

from .test_approvals import ws_of
from .test_remote import BASE, accounts, built, cfg, client, key, site_token  # noqa: F401 — fixtures

V1 = "/sandbox/api/v1"


def call(c, method, path, json=None, uid="moon", write_header=True, origin=BASE):
    h = {"X-Auth-Token": site_token(c.key, uid)}
    if write_header:
        h["X-Requested-With"] = "fetch"
    if origin:
        h["Origin"] = origin
    return c.request(method, V1 + path, json=json, headers=h)


@pytest.fixture
def shared(tmp_path, monkeypatch):
    """The server's shared store: `put(name)` brings an image in, `put(name, base)` a layer built on one."""
    root = tmp_path / "shared"
    monkeypatch.setenv("RHB_SANDBOX_SYSTEM_LAYERS", str(root))

    def put(name, base=None, created="2026-12-01T00:00:00+0900", files=(), parents=()):
        d = root / ("layers" if base else "images") / name
        for f in ("usr/bin/bash", "usr/bin/sh") if base is None else files:
            p = d / "tree" / f
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f"{name} {f}")
            p.chmod(0o755)
        (d / "tree").mkdir(parents=True, exist_ok=True)
        meta = {"name": name, "description": f"about {name}", "created": created}
        meta |= {"sha256": "0" * 64} if base is None else {"base": base, "parents": list(parents), "network": False}
        (d / ("layer.json" if base else "image.json")).write_text(json.dumps(meta))
        return LayerStore(root)

    return put


def test_the_sandbox_needs_the_site_sign_in_and_writes_come_from_its_pages(client):
    assert client.get(V1 + "/containers").status_code == 401 and call(client, "GET", "/containers", uid="nobody").status_code == 401
    assert call(client, "PUT", "/containers/x", {}, write_header=False).status_code == 403
    assert call(client, "PUT", "/containers/x", {}, origin="https://evil.example").status_code == 403


def measured(c, path=""):
    for _ in range(200):
        d = call(c, "GET", "/use/folder" + (f"?path={path}" if path else "")).json()
        if not d["busy"]:
            return d
        time.sleep(0.05)
    raise AssertionError("never measured")


def test_how_much_the_workspace_holds_is_said_by_folder_with_when_each_last_changed(client, monkeypatch):
    from refhandbook.agents import usage

    work = ws_of().work
    for name, n in (("forks/a/x.bin", 3000), ("forks/b.bin", 1000), ("notes.txt", 10)):
        (work / name).parent.mkdir(parents=True, exist_ok=True)
        (work / name).write_bytes(b"x" * n)
        os.utime(work / name, (1e9, 1e9))  # an old date of whoever packed it
    os.link(work / "forks/b.bin", work / "again.bin")  # one file under two names is one file's room
    (work / "out").symlink_to("/usr")
    first = call(client, "GET", "/use").json()
    assert first["work"] == {"path": "", "busy": True} and first["filesystem"]["total"] >= first["filesystem"]["free"] > 0  # nobody waits for the walk
    d = measured(client)
    by = {x["name"]: x for x in d["names"]}
    assert set(by) == {"forks", "notes.txt", "again.bin", "out"} and d["files"] == 4 and by["out"]["size"] < 100 and not by["out"]["dir"]
    assert by["forks"]["dir"] and by["forks"]["size"] + by["again.bin"]["size"] == pytest.approx(4000, abs=40000) and time.time() - by["notes.txt"]["last"] < 60
    assert d["names"][0]["name"] == "forks" and d["more"] == {"n": 0, "size": 0}
    assert [x["name"] for x in measured(client, "forks")["names"]] != [] and measured(client, "forks")["path"] == "forks"
    assert call(client, "GET", "/use/folder?path=out").status_code == 400 and call(client, "GET", "/use/folder?path=../..").status_code == 400
    assert call(client, "GET", "/use").json()["work"]["size"] == d["size"]  # the last measure, at once
    monkeypatch.setattr(usage.walk, "NAMED", 1)
    assert usage.walk.walk(str(work))["more"]["n"] == 3


def test_the_file_view_says_how_near_its_place_is_to_its_limit_and_what_is_removed_there_counts_at_once(client):
    files = lambda method, path="": client.request(method, f"/agents/api/v1/files?path={path}", headers={  # noqa: E731
        "X-Auth-Token": site_token(client.key, "moon"), "X-Requested-With": "fetch", "Origin": BASE})
    ws = ws_of()
    ws.set_policy("default", actor="user", disk_mb=2)
    (ws.work / "big").write_bytes(b"x" * 1_800_000)
    first = files("GET").json()["room"]
    assert first["size"] is None and first["busy"] and first["limit"] == 2 << 20  # nothing is known yet, and it says so
    measured(client)
    room = files("GET").json()["room"]
    assert (room["size"], room["full"], room["container"]) == (1_800_000, "near", "default") and not room["busy"]
    assert files("DELETE", "big").status_code == 200
    assert files("GET").json()["room"]["busy"]
    measured(client)
    assert files("GET").json()["room"] | {"at": 0} == {**room, "size": 0, "full": "", "at": 0, "by": {k: "" for k in room["by"]}}


def test_what_ran_these_days_is_summed_by_container_and_what_runs_now_is_read_where_it_runs(client, tmp_path):
    ws, now = ws_of(), time.time()

    def ran(jid, state="done", **attrs):
        ws.g.put_node(jid, "job", actor="kernel", state="queued", content="", attrs={"policy": "default", **attrs})
        ws.g.db.execute("UPDATE k_nodes SET state = ? WHERE id = ?", (state, jid))
    ran("job:a", started=now - 100, finished=now - 40, cpu_s=90.0, memory=5 << 20)
    ran("job:b", started=now - 30, finished=now - 20)               # from before a run's use was written
    ran("job:c", state="lost", started=now - 5000)                  # nobody knows how long
    ran("job:d", started=now - 30 * 86400, finished=now - 29 * 86400)  # not of these days
    whole = call(client, "GET", "/use").json()
    assert whole["disk"]["container"] == "default" and whole["disk"]["limit"] == call(client, "GET", "/containers").json()["disk"]["limit"]  # the one that ran most
    [c] = [x for x in whole["containers"] if x["name"] == "default"]
    assert (c["runs"], round(c["wall_s"]), c["cpu_s"], c["memory"]) == (3, 70, 90.0, 5 << 20) and c["disk_mb"] > 0
    leaf = tmp_path / "leaf"
    leaf.mkdir()
    (leaf / "cpu.stat").write_text("usage_usec 2000000\nuser_usec 1\n")
    (leaf / "memory.stat").write_text("anon 5\ninactive_file 1000\nactive_file 7\n")
    (leaf / "memory.current").write_text("5000\n")
    ran("job:now", state="running", started=now - 10)
    ran("job:bare", state="running", started=now - 5)
    (ws.base / "jobs" / "now").mkdir(parents=True)
    (ws.base / "jobs" / "now" / "spec.json").write_text(json.dumps({"cgroup": str(leaf), "limits": {"memory_mb": 64, "cpus": 2.0}}))
    a, b = call(client, "GET", "/use/now").json()["runs"]
    assert a["id"] == "job:now" and a["takes"] == {"cpus": 0.0, "cpu_s": 2.0, "memory": 4000} and a["limits"] == {"memory_mb": 64, "cpus": 2.0}
    assert b["takes"] == {"cpus": None, "cpu_s": None, "memory": None}  # no cgroup to read: said as unknown, not as nothing


def test_a_container_is_an_image_with_units_a_way_out_and_limits(client, shared):
    shared("small")
    shared("node.v1", "small", files=["opt/node/bin/node"])
    r = call(client, "PUT", "/containers/box", {"egress": ["github", "pypi"], "units": ["sys:node"], "exec_work": True, "timeout": "1,200"})
    assert r.status_code == 200, r.text
    d = call(client, "GET", "/containers/box").json()
    assert (d["image"], d["egress"], d["units"], d["exec_work"], d["timeout"]) == ("sys:small", ["github", "pypi"], ["sys:node@1"], True, 1200)
    assert "host" not in d and "commands" not in d
    # what is not named stays; a number is read as a person writes it, and a refusal changes nothing
    assert call(client, "PUT", "/containers/box", {"memory_mb": "4096.0"}).json()["units"] == ["sys:node@1"]
    for change, why in (({"memory_mb": "1.5"}, "정수로 적어 주세요"), ({"timeout": "soon"}, "숫자로 적어 주세요"), ({"units": ["nope"]}, "nope"),
                        ({"exec_work": "on"}, "true or false"), ({"image": "sys:none"}, "sys:none"), ({"image": "host"}, "a container on it"),
                        ({"mounts": [{"source": "/data/moon/ws", "target": ""}]}, "마운트")):
        r = call(client, "PUT", "/containers/box", change)
        assert r.status_code == 400 and why in r.json()["error"]["message"], (change, r.text)
    listed = call(client, "GET", "/containers").json()
    assert {"box", "default", "dev"} == {c["name"] for c in listed["containers"]} and listed["moving"] == {"containers": [], "units": []}
    assert listed["offered"]["image"] == "sys:small" and [u["name"] for u in listed["offered"]["units"]] == ["sys:node"]
    assert call(client, "GET", "/containers/nope").status_code == 404


def test_what_stands_on_the_host_is_to_be_moved_and_nothing_new_comes_there(client, shared):
    ws_of().set_policy("old", actor="user", commands=["sh", "cat"], network=True, ports=[443])  # before there was an image
    assert call(client, "GET", "/containers").json()["offered"]["images"] == []
    shared("small")
    shared("python.v1", "host")
    d = call(client, "GET", "/containers").json()
    # the two that are still the server's own follow it onto the image by themselves
    assert [c["name"] for c in d["containers"]] == ["default", "dev"] and ["old"] == [c["name"] for c in d["moving"]["containers"]]
    assert [u["name"] for u in d["moving"]["units"]] == ["sys:python"] and d["offered"]["units"] == []
    old = call(client, "GET", "/containers/old").json()
    assert old["host"] == {"commands": ["sh", "cat"], "network": True, "ports": [443]}
    assert call(client, "PUT", "/containers/old", {"timeout": 60}).json()["host"]["commands"] == ["sh", "cat"]  # changed where it stands
    moved = call(client, "PUT", "/containers/old", {"image": "sys:small", "units": []}).json()
    assert moved["image"] == "sys:small" and "host" not in moved
    assert "old" in {c["name"] for c in call(client, "GET", "/containers").json()["containers"]}
    assert call(client, "PUT", "/containers/fresh", {"image": "host"}).status_code == 400


def test_a_containers_folders_say_where_they_stand_and_which_place_they_are(client, tmp_path, monkeypatch):
    ws = tmp_path / "home" / "moon" / "work space"
    ws.mkdir(parents=True)
    monkeypatch.setenv("RHB_SANDBOX_MOUNTS", str(tmp_path / "home" / "{user}"))
    r = call(client, "PUT", "/containers/dev", {"mounts": [{"source": str(ws), "target": "/Workspace", "rw": True}]})
    assert r.status_code == 200, r.text  # a path with a space is a path: nothing to quote
    d = call(client, "GET", "/containers/dev").json()
    assert d["mounts"] == [{"source": str(ws), "target": "/Workspace", "rw": True, "place": d["mounts"][0]["place"], "status": "ok", "reason": ""}]
    assert d["offered"]["roots"][0]["path"] == str(tmp_path / "home" / "moon")
    h = {"X-Auth-Token": site_token(client.key)}
    assert d["mounts"][0]["place"] in {p["id"] for p in client.get("/agents/api/v1/places", headers=h).json()["places"]}
    ws_of().put_script("probe", "cat /etc/hostname", actor="model", policy="dev", description="x")
    used = call(client, "GET", "/containers/dev").json()["used_by"]
    assert {"kind": "script", "name": "probe"} in used and {"kind": "script", "name": "grid-order"} in used  # its own, and what everyone is given


def test_the_containers_open_without_the_default_one(client):
    """The user may retire the default policy and keep others: a new one then starts from the default's definition."""
    w = ws_of()
    w.caps.remove("policy", w.DEFAULT, actor="user")
    d = call(client, "GET", "/containers").json()
    assert [c["name"] for c in d["moving"]["containers"]] == ["dev"] and d["base"]["timeout"] == w.default_policy_spec()["timeout"]


def test_the_images_and_the_units_say_what_stands_on_what(client, shared):
    shared("small")
    shared("newer", created="2026-12-20T00:00:00+0900")
    shared("base.v1", "newer", files=["opt/base/lib"])
    shared("tool.v1", "newer", files=["opt/tool/bin/a"])
    shared("tool.v2", "newer", created="2026-12-21T00:00:00+0900", files=["opt/tool/bin/a", "opt/base/lib", "usr/bin/sh"], parents=["base.v1"])
    call(client, "PUT", "/containers/box", {"image": "sys:newer", "units": ["sys:tool@1"]})
    ims = {i["name"]: i for i in call(client, "GET", "/images").json()["images"]}
    assert list(ims) == ["sys:newer", "sys:small"] and ims["sys:newer"]["current"] and ims["sys:newer"]["units"] == ["sys:base", "sys:tool"]
    assert "box" in ims["sys:newer"]["containers"] and ims["sys:small"]["containers"] == []
    units = {u["name"]: u for u in call(client, "GET", "/units").json()["units"]}
    assert (units["sys:tool"]["image"], units["sys:tool"]["build"], units["sys:tool"]["server"]) == ("sys:newer", 2, True)
    assert units["sys:tool"]["containers"] == [{"container": "box", "build": 1}, {"container": "default", "build": 2},
                                             {"container": "dev", "build": 2}]  # the server's own follow
    u = call(client, "GET", "/units/sys:tool").json()
    assert [(b["build"], b["containers"]) for b in u["builds"]] == [(2, ["default", "dev"]), (1, ["box"])] and u["needs"] == ["sys:base@1"]
    # what it holds, over the unit it was built over and the image beneath both
    assert u["holds"] == [{"path": "/opt/base/lib", "how": "changed"}, {"path": "/opt/tool", "how": "new"}, {"path": "/usr/bin/sh", "how": "changed"}]
    s = call(client, "GET", "/sizes").json()
    assert s["units"]["sys:tool@1"] == len("tool.v1 opt/tool/bin/a") and s["images"]["sys:small"] > 0
    assert call(client, "GET", "/units/nope").status_code == 404


def test_a_layer_of_the_servers_that_is_no_build_of_a_unit_hides_none_of_them(client, shared):
    shared("small")
    shared("tool.v1", "small", files=["opt/tool/bin/a"])
    for odd in ("bare", "tool.vim"):  # brought in by hand, under a name that says no build
        shared(odd, "small", files=[f"opt/{odd}/x"])
    assert [u["name"] for u in call(client, "GET", "/units").json()["units"]] == ["sys:tool"]
    assert list(call(client, "GET", "/sizes").json()["units"]) == ["sys:tool@1"]
    assert ws_of().policy("dev")["attrs"]["layers"] == ["sys:tool@1"]


def test_everyone_starts_with_the_servers_units_a_way_to_packages_and_room_to_build(client, shared, monkeypatch):
    """Whoever comes to a server with an image has two containers that work without a choice of theirs: the development
    one, and the default, the same without a way out. Neither has a folder of theirs: that is theirs to give."""
    shared("small")
    shared("node.v1", "small", files=["opt/node/bin/node"])
    shared("web.v1", "small", files=["opt/web/lib"], parents=["node.v1"])
    dev, default = (ws_of().policy(n)["attrs"] for n in ("dev", "default"))
    assert dev["image"] == default["image"] == "sys:small" and dev["layers"] == default["layers"] == ["sys:web@1"]  # node with it
    assert dev["egress"] == sorted(W.GIVEN_EGRESS.split()) and "web" not in dev["egress"] and default["egress"] == []
    assert dev["exec_work"] and default["exec_work"] and dev["mounts"] == default["mounts"] == []
    assert {k: dev[k] for k in W.GIVEN_LIMITS} == {k: default[k] for k in W.GIVEN_LIMITS} == W.GIVEN_LIMITS
    # the administrator's say (handbook.env); what cannot be read is left as it was, and nobody loses a container over it
    monkeypatch.setenv("RHB_SANDBOX_EGRESS", "none")
    monkeypatch.setenv("RHB_SANDBOX_LIMITS", "memory_mb=8192, timeout=-3 cores=9 cpus=many")
    monkeypatch.setenv("RHB_SANDBOX_DEV_EXEC", "0")
    dev = ws_of().policy("dev")["attrs"]
    assert (dev["egress"], dev["memory_mb"], dev["timeout"], dev["cpus"], dev["exec_work"]) == ([], 8192, 3600.0, 2.0, False)
    # a user's own edit is theirs from then on; a unit the server gets later comes to the rest
    assert call(client, "PUT", "/containers/dev", {"timeout": 99}).status_code == 200
    shared("late.v1", "small", files=["opt/late/x"])
    w = ws_of()
    assert w.policy("dev")["attrs"]["layers"] == ["sys:web@1"] and w.policy("default")["attrs"]["layers"] == ["sys:late@1", "sys:web@1"]


def test_two_of_the_servers_units_that_disagree_leave_everyone_the_first_not_nothing(client, shared, caplog):
    shared("small")
    shared("one.v1", "small", files=["usr/lib/x"])
    shared("two.v1", "small", created="2026-12-02T00:00:00+0900", files=["usr/lib/x"])
    shared("three.v1", "small", created="2026-12-03T00:00:00+0900", files=["opt/three/x"])
    assert ws_of().policy("dev")["attrs"]["layers"] == ["sys:one@1", "sys:three@1"]
    assert "two is not given to everyone" in caplog.text and "usr/lib/x" in caplog.text


def test_a_policy_in_force_by_its_record_only_is_put_back(client, shared):
    shared("small")
    w = ws_of()
    w.set_policy("mine", actor="user", timeout=50)
    for name in ("default", "mine"):
        w.g.delete_node(f"policy:{name}", actor="kernel")
    assert {"default", "mine"} <= set(ws_of().policies()) and ws_of().policy("mine")["attrs"]["timeout"] == 50


def own(name, base="sys:small", files=("opt/tool/bin/a",), parents=(), uid="moon"):
    """A unit of a user's, built: its record, and its tree in their store."""
    w = ws_of(uid)
    d = w.layer_store().root / "layers" / f"{name}.v1"
    for f in files:
        p = d / "tree" / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"{name} {f}")
    (d / "layer.json").write_text(json.dumps({"name": f"{name}.v1", "base": base, "parents": list(parents), "description": f"about {name}",
                                              "created": "2026-12-05T00:00:00+0900", "network": False, "env": {"PATH": f"/opt/{name}/bin:$PATH"}}))
    rec, _ = w.caps.add("layer", name, spec={"policy": "dev", "parents": [p.replace(".v", "@") for p in parents]}, body="true\n", actor="user")
    w.g.update_node(rec["id"], actor="kernel", attrs={"built": 1, "building": None})
    return d / "tree"


def test_an_administrator_gives_everyone_a_unit_of_theirs(client, accounts, shared, monkeypatch):  # noqa: F811
    monkeypatch.setenv("RHB_RUNNER", "external")
    accounts.present |= {"ann"}
    accounts.admins |= {"moon"}
    shared("small")
    base, tool = own("base", files=["opt/base/lib"]), None
    tool = own("tool", files=["opt/tool/bin/a", "opt/tool/gone"], parents=["base.v1"])
    os.setxattr(tool / "opt/tool", "user.overlay.opaque", b"y")
    os.symlink("a", tool / "opt/tool/bin/b")
    u = call(client, "GET", "/units/tool").json()
    assert u["to_share"] is True and u["shared"] == ""
    assert call(client, "GET", "/units/tool", uid="ann").status_code == 404  # another user's store has none of it
    r = call(client, "POST", "/units/tool/share")
    assert r.status_code == 200 and "sys:tool@1" in r.json()["said"], r.text
    at = LayerStore(system_root(ws_of().hb))
    lay = at.get("tool.v1")
    assert (lay.base, lay.parents, lay.origin, lay.env) == ("small", ["base.v1"], "moon/tool.v1", {"PATH": "/opt/tool/bin:$PATH"})
    there = at.tree("tool.v1")
    assert (there / "opt/tool/bin/a").stat().st_ino == (tool / "opt/tool/bin/a").stat().st_ino  # the same file, not a copy
    assert os.readlink(there / "opt/tool/bin/b") == "a" and os.getxattr(there / "opt/tool", "user.overlay.opaque") == b"y"
    # it is everyone's, with what it stands on; its maker's own container, which they had not touched, has it too
    assert ws_of("ann").policy("dev")["attrs"]["layers"] == ws_of().policy("dev")["attrs"]["layers"] == ["sys:tool@1"]
    u = call(client, "GET", "/units/tool").json()
    assert (u["to_share"], u["shared"]) == (False, "sys:tool@1")
    call(client, "POST", "/units/tool/share")
    assert sorted(x.name for x in at.list()) == ["base.v1", "tool.v1"]  # not twice
    shutil.rmtree(tool.parent), shutil.rmtree(base.parent)
    assert (there / "opt/tool/bin/a").read_text() == "tool opt/tool/bin/a"  # its maker's may go


def test_a_unit_and_the_servers_of_it_are_one_whichever_is_given_first(client, accounts, shared, monkeypatch):  # noqa: F811
    """The one built over another is given with it. The other is then the server's under another store's name: it is not
    set against what was built over it, nor is what else its maker built over it."""
    monkeypatch.setenv("RHB_RUNNER", "external")
    accounts.admins |= {"moon"}
    shared("small")
    shared("fonts.v4", "small", files=["opt/old/x"])  # the server's builds are numbered by themselves
    own("fonts", files=["usr/share/fonts/list", "etc/fonts/conf"])
    own("browser", files=["usr/share/fonts/list", "opt/browser/x"], parents=["fonts.v1"])
    own("tex", files=["etc/fonts/conf", "opt/tex/x"], parents=["fonts.v1"])
    for name, at in (("browser", "sys:browser@1"), ("fonts", "sys:fonts@5"), ("tex", "sys:tex@1"), ("fonts", "sys:fonts@5")):
        r = call(client, "POST", f"/units/{name}/share")
        assert r.status_code == 200 and at in r.json()["said"], (name, r.text)
    there = LayerStore(system_root(ws_of().hb))
    assert sorted(x.name for x in there.list()) == ["browser.v1", "fonts.v4", "fonts.v5", "tex.v1"] and there.get("tex.v1").parents == ["fonts.v5"]
    assert ws_of().policy("dev")["attrs"]["layers"] == ["sys:browser@1", "sys:tex@1"]
    # a stack of theirs and the server's: what both stand on is there once, below both, so neither hides what the other changed
    store = ws_of().layer_store()
    assert store.resolve(["sys:browser.v1", "tex.v1"])[1] == ["sys:browser.v1", "sys:tex.v1", "sys:fonts.v5"]
    assert call(client, "PUT", "/containers/box", {"units": ["sys:browser", "tex", "fonts"]}).status_code == 200


def test_what_everyone_gets_is_an_administrators_to_say_and_stands_on_the_servers_image(client, accounts, shared, monkeypatch):  # noqa: F811
    monkeypatch.setenv("RHB_RUNNER", "external")
    accounts.present |= {"ann"}
    accounts.admins |= {"moon"}
    shared("small")
    shared("held.v1", "small", files=["usr/lib/x"])
    own("hosts", base="host")
    own("clash", files=["usr/lib/x"])
    own("anns", uid="ann")
    r = call(client, "POST", "/units/anns/share", uid="ann")
    assert r.status_code == 403 and call(client, "GET", "/units/anns", uid="ann").json()["to_share"] is False
    assert call(client, "GET", "/units/hosts").json()["to_share"] is False
    for name, why in (("hosts", "not on an image of the server"), ("clash", "both hold /usr/lib/x"), ("sys:held", "the server's already"), ("nope", "nope")):
        r = call(client, "POST", f"/units/{name}/share")
        assert r.status_code == 400 and why in r.json()["error"]["message"], (name, r.text)
    assert [x.name for x in LayerStore(system_root(ws_of().hb)).list()] == ["held.v1"]


def test_a_unit_is_written_and_built_again_from_its_page(client, shared, monkeypatch):
    monkeypatch.setenv("RHB_RUNNER", "external")  # the build stays queued
    shared("small")
    new = {"container": "dev", "description": "a tool", "env": "PATH=/opt/hi/bin:$PATH", "script": "mkdir -p /opt/hi/bin\n"}
    assert "짓기 시작" in call(client, "PUT", "/units/hi", new).json()["said"]
    u = call(client, "GET", "/units/hi").json()
    assert (u["state"], u["image"], u["build"], u["container"], u["env"]) == ("building", "sys:small", None, "dev", {"PATH": "/opt/hi/bin:$PATH"})
    j = call(client, "GET", f"/jobs/{u['job']}").json()
    assert (j["unit"], j["container"], j["command"]) == ("hi", "dev", None)
    assert call(client, "PUT", "/units/hi", {**new, "script": "true\n", "note": "again"}).status_code == 200
    assert ws_of().caps.version(ws_of().caps.get("layer", "hi"))["note"] == "again"
    for change, why in (({"env": "PATH"}, "이름=값"), ({"env": "LD_PRELOAD=x"}, "LD_PRELOAD"), ({"script": " "}, "needs a body"), ({"container": "nope"}, "nope")):
        r = call(client, "PUT", "/units/other", {**new, **change})
        assert r.status_code == 400 and why in r.json()["error"]["message"], r.text


def test_a_job_is_shown_with_what_it_ran_and_its_output(client):
    w = ws_of()
    w.put_script("probe", "echo hi", actor="model", description="x")
    jid = w.submit("probe", ["a b"], actor="model")
    w.g.update_node(jid, actor="kernel", state="done", attrs={"exit": 0, "stdout": w.g.put_blob("hi\n"), "started": 10.0, "finished": 12.5})
    line = call(client, "GET", "/jobs").json()["jobs"][0]
    assert (line["id"], line["state"], line["script"], line["args"], line["exit"]) == (jid, "done", "probe", ["a b"], 0)
    d = call(client, "GET", f"/jobs/{jid}").json()
    assert d["stdout"] == "hi\n" and d["ended"] - d["started"] == 2.5 and d["record"] == {"kind": "script", "name": "probe"}
    assert call(client, "GET", "/jobs/job:0000000000").status_code == 404
    other = w.submit_command("ls -l\npwd", actor="model", cwd="/work/x")
    assert call(client, "POST", f"/jobs/{other}/cancel").json()["state"] == "cancelled"
    d = call(client, "GET", f"/jobs/{other}").json()
    assert (d["command"], d["cwd"], d["container"], d["record"]) == ("ls -l\npwd", "/work/x", "dev", None)


@pytest.mark.parametrize("path", ["/containers", "/containers/dev", "/images", "/units", "/jobs", "/sizes"])
def test_no_answer_tells_how_the_site_is_built(client, shared, path):
    from tests.portal.test_app import BACKEND_WORDS

    shared("small")
    text = call(client, "GET", path).text
    found = BACKEND_WORDS.search(text)
    assert not found, (path, found and text[max(0, found.start() - 80):found.end() + 40])
