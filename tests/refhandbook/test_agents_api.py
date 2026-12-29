"""The agents' JSON API (/agents/api/v1): the same powers as the pages, as JSON, behind the same
sign-in; writes need the pages' header and origin."""

from __future__ import annotations

import pytest

from refhandbook import Handbook, server
from refhandbook.agents import keys as K
from refhandbook.agents.presets import Presets
from refhandbook.agents.team import Team
from refhandbook.agents.workspace import Workspace

from .test_agents import keyed, pair  # noqa: F401 — fixtures
from .test_remote import BASE, accounts, built, cfg, client, key, site_token  # noqa: F401 — fixtures

V1 = "/agents/api/v1"


def call(c, method, path, json=None, uid="moon", write_header=True, origin=BASE):
    h = {"X-Auth-Token": site_token(c.key, uid)}
    if write_header:
        h["X-Requested-With"] = "fetch"
    if origin:
        h["Origin"] = origin
    return c.request(method, V1 + path, json=json, headers=h)


def grant(*routes, **kw):
    g = {"routes": [{"key": k, "model": m, "roles": r} for k, m, r in routes] or
         [{"key": "anthropic/main", "model": "claude-opus-5-5", "roles": ["lead", "worker", "verifier"]}],
         "max_agents": 2, "max_spawns": 4, "max_steps": 10}
    g.update(kw)
    return g


@pytest.fixture
def api(client, keyed):
    checked, _ = keyed
    # two keys, each with its own models (the provider's list, checked at registration)
    from refhandbook.agents import providers

    async def models_of(provider, secret, fmt, base):
        listed = {"anthropic": ["claude-opus-5-5", "claude-haiku-5-5"]}.get(provider, ["qwen3-32b", "llama4"])
        return {m: {} for m in listed}, "ok"  # the provider's catalog: model -> what it says of it

    pages_check = providers.check_key
    providers.check_key = models_of
    r = call(client, "POST", "/keys", {"provider": "anthropic", "label": "main", "secret": "sk-ant-api03-abcdefghijklmnop"})
    assert r.status_code == 201, r.text
    r = call(client, "POST", "/keys", {"provider": "custom", "label": "gpu", "secret": "", "format": "openai-chat",
                                       "base_url": "https://models.example.org/v1"})
    assert r.status_code == 201, r.text
    yield client
    providers.check_key = pages_check


def test_the_api_needs_the_sign_in_and_the_pages_own_writes(client, keyed):
    r = client.get(V1 + "/me")
    assert r.status_code == 401 and r.json() == {"error": {"code": "unauthorized", "message": "sign in first"}}
    assert call(client, "GET", "/me").json() == {"uid": "moon"}
    r = call(client, "POST", "/runs", {"goal": "x", "grant": grant()}, write_header=False)
    assert r.status_code == 403 and "x-requested-with" in r.json()["error"]["message"]
    r = call(client, "POST", "/runs", {"goal": "x", "grant": grant()}, origin="https://evil.example")
    assert r.status_code == 403 and r.json()["error"]["message"] == "a request from another site"
    assert call(client, "GET", "/keys", uid="nobody").status_code == 401  # not an account here
    r = client.request("POST", V1 + "/runs", content=b"[1, 2]",
                       headers={"X-Auth-Token": site_token(client.key), "X-Requested-With": "fetch"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid"


def test_each_key_lists_its_own_models(api):
    keys = {k["ref"]: k for k in call(api, "GET", "/keys").json()}
    assert keys["anthropic/main"]["models"] == ["claude-haiku-5-5", "claude-opus-5-5"]
    assert keys["custom/gpu"]["models"] == ["llama4", "qwen3-32b"] and keys["custom/gpu"]["format"] == "openai-chat"
    assert "secret" not in str(keys) and "sk-ant-api03-abcdefghij" not in str(keys)
    assert call(api, "GET", "/keys", uid="kim").json() == []  # one's keys are one's own
    assert call(api, "DELETE", "/keys/custom/gpu").json() == {"deleted": "custom/gpu"}
    assert call(api, "DELETE", "/keys/custom/gpu").status_code == 404
    opts = call(api, "GET", "/options").json()
    assert opts["max_routes"] == 16 and "default" in opts["policies"] and opts["roles"] == ["lead", "worker", "verifier"]


def test_a_run_is_given_a_container_that_is_in_force_or_none(api, cfg):
    """The form starts on the development one; a grant under one that is out of force is refused, since which one a run
    may reach is the user's to choose."""
    ws = Workspace(Handbook(cfg.data_dir / "users" / "moon.db"))
    call(api, "GET", "/options")
    assert call(api, "GET", "/options").json()["defaults"]["policy"] == ws.container() == "dev"
    ws.caps.remove("policy", "default", actor="user")
    route = ("anthropic/main", "claude-opus-5-5", ["lead"])
    r = call(api, "POST", "/runs", {"goal": "survey", "grant": {**grant(route), "policy": "default"}})
    assert r.status_code == 400 and "container 'default' is not in force: choose one of dev" in r.text
    assert call(api, "POST", "/runs", {"goal": "survey", "grant": {**grant(route), "policy": "dev"}}).status_code == 201


def test_a_run_takes_as_many_routes_as_it_needs(api, cfg):
    routes = [("anthropic/main", "claude-opus-5-5", ["lead"]), ("anthropic/main", "claude-haiku-5-5", ["worker"]),
              ("custom/gpu", "qwen3-32b", ["worker"]), ("custom/gpu", "llama4", ["worker"]),
              ("anthropic/main", "claude-opus-5-5", ["verifier"]), ("custom/gpu", "qwen3-32b", ["verifier"])]
    r = call(api, "POST", "/runs", {"goal": "survey", "title": "s", "grant": grant(*routes), "save_as": "survey"})
    assert r.status_code == 201, r.text
    run = r.json()["id"]
    assert r.json()["phase"] == "approved"
    assert (cfg.data_dir / "users" / "moon.db.sandbox" / "runs" / run.split(":")[1]).exists()  # the runner's marker
    d = call(api, "GET", f"/runs/{run}").json()
    # a goal with a routing table, as before flows: one team block on the route that leads
    assert d["flow"]["steps"][0]["command"] == "survey" and d["flow"]["steps"][0]["team"]
    assert d["grant"]["routes"][0]["model"] == "claude-opus-5-5" and d["approve_url"] is None
    assert d["recipe"]["flow"] == d["flow"] and d["recipe"]["input"] == "" and "routes" not in d["recipe"]["grant"]
    assert [x["id"] for x in call(api, "GET", "/runs").json()] == [run]
    assert [p["name"] for p in call(api, "GET", "/presets").json()] == ["survey"]  # kept as a preset too
    r = call(api, "POST", "/runs", {"goal": "x", "grant": grant(("openai/theirs", "gpt", ["lead"]))})
    assert r.status_code == 400 and "not a key you registered" in r.json()["error"]["message"]
    keys = {k["ref"]: k["used_by"] for k in call(api, "GET", "/keys").json()}
    assert keys == {"anthropic/main": ["survey"], "custom/gpu": []}  # which presets a key would take with it
    assert call(api, "GET", f"/runs/{run}", uid="kim").status_code == 404  # another's store
    assert call(api, "GET", f"/runs/{run}/handed/p1").status_code == 404  # nothing handed in yet
    assert call(api, "POST", f"/runs/{run}/cancel").json()["id"] == run
    t = Team(Workspace(server._user_store("moon")).g)
    assert t.g.node(run)["attrs"]["cancel"] == "cancelled by the user"
    # a run the model asked for: the API shows it and where to approve it, and cannot approve it
    asked = t.request_run("look", actor="model", proposal={"max_agents": 2})
    d = call(api, "GET", f"/runs/{asked}").json()
    assert d["phase"] == "requested" and d["approve_url"] == f"/approvals/runs/{asked}" and d["proposal"]["max_agents"] == 2


def test_presets_and_schedules(api):
    r = call(api, "PUT", "/presets/daily", {"goal": "report for {date}", "title": "daily", "grant": grant()})
    assert r.status_code == 200 and r.json()["name"] == "daily"
    r = call(api, "POST", "/presets/daily/schedules", {"cron": "0 9 * * mon-fri"})
    assert r.status_code == 201 and r.json()["enabled"] and r.json()["next_at"]
    sid = r.json()["id"]
    assert call(api, "POST", "/presets/daily/schedules", {"cron": "0 9 31 2 *"}).status_code == 400
    assert call(api, "PATCH", f"/schedules/{sid}", {"enabled": False}).json()["enabled"] is False
    assert call(api, "PATCH", f"/schedules/{sid}", {"enabled": "no"}).status_code == 400
    assert call(api, "GET", "/presets").json()[0]["schedules"][0]["id"] == sid
    r = call(api, "POST", "/presets/daily/run")
    assert r.status_code == 201 and r.json()["preset"] == "daily" and r.json()["phase"] == "approved"
    p = call(api, "POST", "/cron", {"cron": "*/15 * * * *"}).json()
    assert len(p["next"]) == 5 and p["next"][1] - p["next"][0] == 900
    assert call(api, "POST", "/cron", {"cron": "nope"}).status_code == 400
    assert call(api, "DELETE", f"/schedules/{sid}").json() == {"deleted": sid}
    assert call(api, "DELETE", "/presets/daily").json() == {"deleted": "daily"}
    assert Presets(Workspace(server._user_store("moon")).g).list() == []
    assert call(api, "PUT", "/presets/Bad Name", {"goal": "x", "grant": grant()}).status_code == 400


def test_the_workspace_read_only(api):
    ws = Workspace(server._user_store("moon"))
    ws.write("out/a.txt", "hello")
    d = call(api, "GET", "/files").json()
    out = next(e for e in d["entries"] if e["name"] == "out")
    assert d["kind"] == "dir" and d["ro"] is False and (out["kind"], out["size"], out["items"]) == ("dir", 0, 1) and out["mtime"] > 0
    assert call(api, "GET", "/files?path=out/a.txt").json() == {"path": "out/a.txt", "kind": "file", "ro": False, "size": 5,
                                                                 "text": "hello"}
    info = call(api, "GET", "/files/info?path=out").json()
    assert info["where"] == "/work/out" and info["total"] == {"files": 1, "folders": 0, "bytes": 5, "more": False}
    assert call(api, "GET", "/files/raw?path=out/a.txt").headers["content-disposition"] == "inline"
    some = api.get(f"{V1}/files/raw?path=out/a.txt", headers={"X-Auth-Token": site_token(api.key, "moon"), "Range": "bytes=1-3"})
    assert (some.status_code, some.text, some.headers["content-range"]) == (206, "ell", "bytes 1-3/5")
    ws.write("out/page.html", "<script>1</script>")
    assert call(api, "GET", "/files/raw?path=out/page.html").headers["content-disposition"].startswith("attachment")  # never a page here
    assert call(api, "GET", "/files?path=../../etc/passwd").status_code == 404
    assert str(ws.work) not in call(api, "GET", "/files").text  # no server paths


def test_the_directories_the_policies_mount_are_places_too(api, tmp_path, monkeypatch):
    """/places: the workspace, then what the user's policies mount under the path the sandbox sees it at — each with the
    same files API; one no policy mounts rw is not written, and a deletion goes to the directory's own .trash."""
    from portal.uploads import CHUNK

    ws = Workspace(server._user_store("moon"))
    assert [p["id"] for p in call(api, "GET", "/places").json()["places"]] == ["work"]
    home = tmp_path / "home" / "moon"
    for d in ("workspace/src", "papers", "elsewhere"):
        (home / d).mkdir(parents=True)
    (home / "workspace" / "src" / "a.py").write_text("print(1)\n")
    (home / "papers" / "p.txt").write_text("p\n")
    monkeypatch.setenv("RHB_SANDBOX_MOUNTS", str(tmp_path / "home" / "{user}"))
    ws.set_policy("dev", actor="user", mounts=[{"source": str(home / "workspace"), "target": "/Workspace", "rw": True},
                                               {"source": str(home / "papers"), "target": "/Papers"}])
    ws.set_policy("more", actor="user", mounts=[{"source": str(home / "workspace"), "target": "/ws"}])
    got = {p["name"]: p for p in call(api, "GET", "/places").json()["places"]}
    assert list(got) == ["/work", "/Papers", "/Workspace"]
    w, p = got["/Workspace"], got["/Papers"]
    assert w["targets"] == ["/Workspace", "/ws"] and w["policies"] == ["dev", "more"] and w["ro"] is False and w["status"] == "ok"
    assert p["ro"] is True and p["source"] == str(home / "papers")
    at, ro = f"/places/{w['id']}/files", f"/places/{p['id']}/files"
    assert [e["name"] for e in call(api, "GET", at).json()["entries"]] == ["src"]
    assert call(api, "GET", at + "?path=src/a.py").json()["text"] == "print(1)\n"
    assert call(api, "GET", at + "/info?path=src/a.py").json()["where"] == "/Workspace/src/a.py"
    assert "Workspace.zip" in call(api, "GET", at + "/download").headers["content-disposition"]
    assert call(api, "POST", at + "/mkdir", {"path": "out"}).status_code == 201 and (home / "workspace" / "out").is_dir()
    assert call(api, "POST", at + "/move", {"from": ["src/a.py"], "into": "out"}).json()["moved"] == [{"from": "src/a.py", "path": "out/a.py"}]
    assert call(api, "DELETE", at + "?path=out/a.py").json() == {"deleted": "out/a.py", "trash": [".trash/out/a.py"]}
    assert (home / "workspace" / ".trash" / "out" / "a.py").is_file()
    raw = {"X-Auth-Token": site_token(api.key, "moon"), "X-Requested-With": "fetch", "Origin": BASE, "Content-Type": "application/octet-stream"}
    up = call(api, "POST", at + "/upload", {"path": "out/new.bin", "size": 3}).json()
    assert up["chunk"] == CHUNK
    assert call(api, "GET", f"/files/upload/{up['id']}").status_code == 404  # another place's
    done = api.put(f"{V1}{at}/upload/{up['id']}?offset=0", headers=raw, content=b"abc")
    assert done.json() == {"path": "out/new.bin", "size": 3, "done": True} and (home / "workspace" / "out" / "new.bin").read_bytes() == b"abc"
    # read-only: listed and downloaded, never written
    assert call(api, "GET", ro).json()["ro"] is True
    for r in (call(api, "POST", ro + "/mkdir", {"path": "x"}), call(api, "DELETE", ro + "?path=p.txt"),
              call(api, "POST", ro + "/move", {"from": "p.txt", "to": "q.txt"}), call(api, "POST", ro + "/upload", {"path": "u", "size": 1})):
        assert r.status_code == 400 and "read-only" in r.text
    assert (home / "papers" / "p.txt").is_file()
    # a directory of the user's that no policy mounts is not a place, whatever id is asked for
    from refhandbook.agents import mounts
    for pid in (mounts.key(str(home / "elsewhere")), "nope", "..%2f"):
        assert call(api, "GET", f"/places/{pid}/files").status_code == 404
    assert call(api, "GET", at + "?path=../papers/p.txt").status_code == 404


def test_the_workspace_is_managed_from_the_pages(api):
    import io
    import os
    import zipfile

    ws = Workspace(server._user_store("moon"))
    ws.write("runs/r1/report.md", "# done\n")
    ws.write("runs/r1/data/x.csv", "1,2\n")
    os.symlink("/etc", ws.work / "runs" / "r1" / "etc")
    # a file as it is, saved under its own name
    r = call(api, "GET", "/files/download?path=runs/r1/report.md")
    assert r.status_code == 200 and r.content == b"# done\n"
    assert r.headers["content-disposition"] == "attachment; filename=\"report.md\"; filename*=UTF-8''report.md"
    # a folder as a zip of what it holds; the symlink is left out
    r = call(api, "GET", "/files/download?path=runs/r1")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert "r1.zip" in r.headers["content-disposition"]
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert sorted(z.namelist()) == ["data/", "data/x.csv", "report.md"] and z.read("data/x.csv") == b"1,2\n"
    assert "work.zip" in call(api, "GET", "/files/download").headers["content-disposition"]  # the workspace itself
    assert call(api, "GET", "/files/download?path=runs/r1/etc").status_code == 400  # a link: not followed
    assert call(api, "GET", "/files/download?path=../../etc/passwd").status_code == 404
    assert call(api, "GET", "/files/download?path=nope").status_code == 404
    # a new folder, a move into it (its folders made), and nothing overwritten
    assert call(api, "POST", "/files/mkdir", {"path": "keep"}).json() == {"path": "keep"}
    assert call(api, "POST", "/files/mkdir", {"path": "keep"}).status_code == 400
    assert call(api, "POST", "/files/move", {"from": "runs/r1/report.md", "to": "keep/2026/report.md"}).json() == \
        {"from": "runs/r1/report.md", "path": "keep/2026/report.md"}
    assert ws.read("keep/2026/report.md") == "# done\n"
    ws.write("keep/other.md", "x")
    assert call(api, "POST", "/files/move", {"from": "keep/other.md", "to": "keep/2026/report.md"}).status_code == 400
    assert ws.read("keep/2026/report.md") == "# done\n"
    assert call(api, "POST", "/files/move", {"from": "keep", "to": "keep/inside"}).status_code == 400
    assert call(api, "POST", "/files/move", {"from": "keep", "to": "../out"}).status_code == 400
    # a folder deleted with what it holds; the workspace itself stays
    assert call(api, "DELETE", "/files?path=runs").json() == {"deleted": "runs"}
    assert not (ws.work / "runs").exists() and ws.work.is_dir()
    assert call(api, "DELETE", "/files?path=").status_code == 400
    assert call(api, "DELETE", "/files?path=/").status_code == 400
    # writes are the pages' own: without the header they are refused
    assert call(api, "DELETE", "/files?path=keep", write_header=False).status_code == 403
    assert (ws.work / "keep").is_dir()


def test_a_selection_is_downloaded_moved_and_deleted_together(api):
    import io
    import zipfile

    ws = Workspace(server._user_store("moon"))
    for rel in ("in/a.txt", "in/b.txt", "in/d/c.txt", "in/keep.txt"):
        ws.write(rel, rel)
    # several path= : one zip, each under its own name, named after their folder
    r = call(api, "GET", "/files/download?path=in/a.txt&path=in/d")
    assert r.status_code == 200 and 'filename="in.zip"' in r.headers["content-disposition"]
    assert sorted(zipfile.ZipFile(io.BytesIO(r.content)).namelist()) == ["a.txt", "d/", "d/c.txt"]
    assert call(api, "GET", "/files/download?path=in/a.txt&path=nope").status_code == 404
    # several into one folder: all checked first — one clash, and none moves
    ws.write("out/b.txt", "there")
    assert call(api, "POST", "/files/move", {"from": ["in/a.txt", "in/b.txt"], "into": "out"}).status_code == 400
    assert ws.read("in/a.txt") == "in/a.txt" and ws.read("out/b.txt") == "there"
    assert call(api, "POST", "/files/move", {"from": ["in", "in/a.txt"], "into": "in/d"}).status_code == 400  # into itself
    r = call(api, "POST", "/files/move", {"from": ["in/a.txt", "in/d"], "into": "out/new"})
    assert r.json() == {"moved": [{"from": "in/a.txt", "path": "out/new/a.txt"}, {"from": "in/d", "path": "out/new/d"}]}
    assert ws.read("out/new/d/c.txt") == "in/d/c.txt"
    # several deleted: every one there before any goes
    assert call(api, "DELETE", "/files?path=in/b.txt&path=nope").status_code == 400
    assert ws.read("in/b.txt") == "in/b.txt"
    assert call(api, "DELETE", "/files?path=in/b.txt&path=out/new").json() == {"deleted": ["in/b.txt", "out/new"]}
    assert not (ws.work / "out" / "new").exists() and (ws.work / "in" / "keep.txt").exists()


def test_a_flow_preset_and_a_flow_run(api):
    """A flow is blocks (each its own key, model and command) and named arrows; its routing comes from
    the blocks, so the request needs no routes; a block's key must be one the user registered."""
    flow = {"steps": [{"id": "plan", "title": "계획", "key": "anthropic/main", "model": "claude-opus-5-5",
                       "command": "plan it", "x": 10, "y": 20},
                      {"id": "do", "title": "실행", "key": "custom/gpu", "model": "qwen3-32b", "command": "do it",
                       "x": 200}],
            "edges": [{"from": "plan", "to": "do", "label": "진행"}]}
    r = call(api, "PUT", "/presets/pipeline", {"goal": "", "grant": {"max_agents": 1}, "flow": flow})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["flow"]["steps"][0] == {"id": "plan", "title": "계획", "key": "anthropic/main",
                                     "model": "claude-opus-5-5", "command": "plan it", "team": False, "x": 10.0, "y": 20.0}
    assert p["flow"]["start"] == "plan" and p["flow"]["max_visits"] == 3
    assert [(x["key"], x["model"]) for x in p["grant"]["routes"]] == [("anthropic/main", "claude-opus-5-5"),
                                                                       ("custom/gpu", "qwen3-32b")]
    assert p["grant"]["max_agents"] == 1  # as set: the conductor's place and the blocks' tickets come on top
    bad = {**flow, "steps": [*flow["steps"][:1], {**flow["steps"][1], "key": "openai/none"}]}
    r = call(api, "PUT", "/presets/pipeline", {"grant": {}, "flow": bad})
    assert r.status_code == 400 and "not a key you registered" in r.json()["error"]["message"]
    r = call(api, "POST", "/presets/pipeline/run")
    run = r.json()["id"]
    d = call(api, "GET", f"/runs/{run}").json()
    assert d["flow"]["edges"] == [{"from": "plan", "to": "do", "label": "진행"}] and d["phase"] == "approved"
    assert d["flow_path"] == [] and d["goal"].startswith("pipeline · ") and d["input"] == ""  # no input: named for the preset
    r = call(api, "POST", "/runs", {"goal": "ad hoc", "flow": flow, "save_as": "again"})
    assert r.status_code == 201 and call(api, "GET", "/presets").json()[0]["name"] == "again"


def test_move_preserves_a_concurrently_created_destination(api, monkeypatch):
    from refhandbook.agents import sandbox

    ws = Workspace(server._user_store("moon"))
    ws.write("source.txt", "source")
    rename = sandbox.rename_noreplace

    def interleave(src, dst, src_fd, dst_fd):
        ws.write("destination.txt", "concurrent write")
        rename(src, dst, src_fd, dst_fd)

    monkeypatch.setattr(sandbox, "rename_noreplace", interleave)
    r = call(api, "POST", "/files/move", {"from": "source.txt", "to": "destination.txt"})
    assert r.status_code == 400
    assert (ws.work / "source.txt").read_text() == "source"
    assert (ws.work / "destination.txt").read_text() == "concurrent write"


def test_batch_move_rejects_a_folder_with_its_child_before_moving(api):
    ws = Workspace(server._user_store("moon"))
    ws.write("folder/item.txt", "item")
    r = call(api, "POST", "/files/move", {"from": ["folder", "folder/./item.txt"], "into": "out"})
    assert r.status_code == 400
    assert (ws.work / "folder/item.txt").is_file()
    assert not (ws.work / "out").exists()


def test_download_rejects_duplicate_archive_names_before_streaming(api):
    ws = Workspace(server._user_store("moon"))
    ws.write("a/item.txt", "first")
    ws.write("b/item.txt", "second")
    r = call(api, "GET", "/files/download?path=a/item.txt&path=b/item.txt")
    assert r.status_code == 400
    assert "two of them have one name" in r.json()["error"]["message"]


def test_a_file_is_uploaded_into_the_workspace_in_pieces(api):
    import os
    import stat

    from portal.uploads import CHUNK

    ws = Workspace(server._user_store("moon"))
    ws.write("keep/notes.md", "mine")
    raw = {"X-Auth-Token": site_token(api.key, "moon"), "X-Requested-With": "fetch", "Origin": BASE,
           "Content-Type": "application/octet-stream"}
    data = os.urandom(3000)
    r = call(api, "POST", "/files/upload", {"path": "keep/in/tool.bin", "size": len(data)})
    assert r.status_code == 201, r.text
    up = r.json()
    assert up["chunk"] == CHUNK and up["offset"] == 0
    assert not ws.taken("keep/in/tool.bin") and ws.taken("keep")  # nothing stands there until the last piece
    assert api.put(f"{V1}/files/upload/{up['id']}?offset=0", headers=raw, content=data[:1000]).json()["offset"] == 1000
    assert api.put(f"{V1}/files/upload/{up['id']}?offset=0", headers=raw, content=data[:1000]).status_code == 409
    assert call(api, "GET", f"/files/upload/{up['id']}").json()["offset"] == 1000
    done = api.put(f"{V1}/files/upload/{up['id']}?offset=1000", headers=raw, content=data[1000:]).json()
    assert done == {"path": "keep/in/tool.bin", "size": len(data), "done": True}
    f, size = ws.open_file("keep/in/tool.bin")
    with f:
        assert f.read() == data and size == len(data)
        assert not stat.S_IMODE(os.fstat(f.fileno()).st_mode) & 0o111  # never executable (A15)
    # a name taken: refused, or beside it when asked; nothing of the parts is left in sight
    assert call(api, "POST", "/files/upload", {"path": "keep/notes.md", "size": 1}).status_code == 409
    assert call(api, "POST", "/files/upload", {"path": "keep/notes.md", "size": 0, "rename": True}).json() == \
        {"path": "keep/notes (2).md", "size": 0, "done": True}
    assert ws.read("keep/notes.md") == "mine"
    assert call(api, "POST", "/files/upload", {"path": "../out", "size": 1}).status_code == 400
    assert call(api, "POST", "/files/upload", {"path": "x", "size": 1}, write_header=False).status_code == 403
    up = call(api, "POST", "/files/upload", {"path": "big.iso", "size": 9}).json()
    assert call(api, "DELETE", f"/files/upload/{up['id']}").json() == {"cancelled": up["id"]}
    assert call(api, "GET", f"/files/upload/{up['id']}").status_code == 404
    assert sorted(n for n, _, _ in ws.ls("keep")) == ["in", "notes (2).md", "notes.md"]


def test_the_review_panels_expert_is_chosen_on_the_settings_page_from_ones_own_keys(api):
    """handbook-entry-graph U72: a chat seat by default; a model of one's own keys, with a cost limit, by one's choice."""
    assert call(api, "GET", "/review").json() == {"mode": "chat"}
    r = call(api, "PUT", "/review", {"mode": "model", "key": "anthropic/main", "model": "claude-haiku-5-5"})
    assert r.status_code == 400 and "cost limit" in r.json()["error"]["message"]  # none is chosen for the user
    r = call(api, "PUT", "/review", {"mode": "model", "key": "openai/main", "model": "gpt", "max_cost": 1})
    assert r.status_code == 400 and "not one of your keys" in r.json()["error"]["message"]
    r = call(api, "PUT", "/review", {"mode": "model", "key": "custom/gpu", "model": "qwen3-32b", "max_cost": 0})
    assert r.status_code == 200, r.text
    assert r.json() == {"mode": "model", "key": "custom/gpu", "model": "qwen3-32b", "max_cost": 0.0}
    assert call(api, "PUT", "/review", {"mode": "chat"}, write_header=False).status_code == 403  # the pages' own writes
    assert call(api, "GET", "/review", uid="kim").json() == {"mode": "chat"}  # one's choice is one's own
    call(api, "DELETE", "/keys/custom/gpu")
    assert call(api, "GET", "/review").json()["key_gone"] is True  # until another is chosen, a chat seat
    assert call(api, "PUT", "/review", {"mode": "chat"}).json() == {"mode": "chat"}
