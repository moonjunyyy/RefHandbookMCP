"""The sandbox's JSON API (/sandbox/api/v1, refhandbook/agents/containers.py): the containers, the images they stand on, the
units they stack, the jobs. It is the user's channel: only the signed-in user of this server, from the site's own pages."""

from __future__ import annotations

import json

import pytest

from refhandbook.agents.layers import LayerStore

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
    # the development one is still the server's own, and follows it onto the image by itself
    assert [c["name"] for c in d["containers"]] == ["dev"] and {"old", "default"} == {c["name"] for c in d["moving"]["containers"]}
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
    assert call(client, "GET", "/containers/dev").json()["used_by"] == [{"kind": "script", "name": "probe"}]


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
    assert units["sys:tool"]["containers"] == [{"container": "box", "build": 1}, {"container": "dev", "build": 2}]  # the server's own follows
    u = call(client, "GET", "/units/sys:tool").json()
    assert [(b["build"], b["containers"]) for b in u["builds"]] == [(2, ["dev"]), (1, ["box"])] and u["needs"] == ["sys:base@1"]
    # what it holds, over the unit it was built over and the image beneath both
    assert u["holds"] == [{"path": "/opt/base/lib", "how": "changed"}, {"path": "/opt/tool", "how": "new"}, {"path": "/usr/bin/sh", "how": "changed"}]
    s = call(client, "GET", "/sizes").json()
    assert s["units"]["sys:tool@1"] == len("tool.v1 opt/tool/bin/a") and s["images"]["sys:small"] > 0
    assert call(client, "GET", "/units/nope").status_code == 404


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
