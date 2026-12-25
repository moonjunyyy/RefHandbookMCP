"""The approvals' JSON API (/approvals/api/v1, refhandbook/agents/approvals.py): the user's channel — a proposal, a wider
capability, a policy, a record, a run a model asked for. Only the signed-in user of this server decides, from the site's own
pages (the write header and the origin), and what is written is written as `user`."""

from __future__ import annotations

import json
import re

import pytest

from refhandbook import server
from refhandbook.agents import keys as K
from refhandbook.agents.team import Team
from refhandbook.agents.workspace import DEFAULT_POLICY, Workspace

from .test_agents import _grant, keyed, pair  # noqa: F401 — fixtures
from .test_remote import BASE, accounts, built, cfg, client, key, site_token  # noqa: F401 — fixtures

V1 = "/approvals/api/v1"


def call(c, method, path, json=None, uid="moon", write_header=True, origin=BASE):
    h = {"X-Auth-Token": site_token(c.key, uid)}
    if write_header:
        h["X-Requested-With"] = "fetch"
    if origin:
        h["Origin"] = origin
    return c.request(method, V1 + path, json=json, headers=h)


def ws_of(uid="moon"):
    return Workspace(server._user_store(uid))


def test_the_approvals_need_the_site_sign_in_and_an_allowed_account(client):
    assert client.get(V1 + "/overview").status_code == 401
    assert call(client, "GET", "/overview", uid="nobody").status_code == 401  # signed in, but not an account of this server
    d = call(client, "GET", "/overview").json()
    assert d["uid"] == "moon" and d["grants"] == d["rules"] == d["runs"] == [] and d["policies"] == len(ws_of().policies())
    assert client.get("/approvals").status_code == 404  # the pages are the site's pages app's


def test_a_proposal_is_approved_only_by_the_user(client):
    from refhandbook.kernel import proposals, runtime

    g = runtime.attach(server._user_store("moon")).g
    with g.tx():
        g.define_rule("rv_page", "check", "rv_page(R) :- w_row(Self, X, R, claim).", actor="model",
                      applies_to="entry", message="{R}")
    r = call(client, "GET", "/overview").json()["rules"][0]
    assert r["record"] is False  # proposed in the kernel itself: no capability record to lead to
    assert r["id"] == "rv_page" and r["approval"] == proposals.approval_sha(g, "rv_page")[:12] and "w_row" in r["body"]
    yes = {"decision": "approve", "seen": r["approval"]}
    assert call(client, "POST", "/rules/rv_page", yes, write_header=False).status_code == 403  # a form of another site
    assert call(client, "POST", "/rules/rv_page", yes, origin="https://evil.example").status_code == 403
    assert call(client, "POST", "/rules/rv_page", yes, uid="nobody").status_code == 401
    assert call(client, "POST", "/rules/rv_page", {**yes, "seen": "0" * 12}).status_code == 400  # not the text that was read
    assert call(client, "POST", "/rules/rv_page", {"decision": "maybe"}).status_code == 400
    assert g.get_rule("rv_page")["authority"] == "proposed"
    assert "rv_page" in call(client, "POST", "/rules/rv_page", yes).json()["said"]
    assert g.get_rule("rv_page")["authority"] == "sealed"


def test_a_policy_is_set_by_its_fields(client):
    r = call(client, "PUT", "/policies/net", {"commands": ["sh", "cat"], "network": True, "timeout": "30"})
    assert r.status_code == 200, r.text
    w = ws_of()
    a = w.policy("net")["attrs"]
    assert w.caps.get("policy", "net")["author"] == "user" and a["network"] is True and a["commands"] == ["sh", "cat"] and a["exec_work"] is False
    # a field that is not named stays as it is
    d = call(client, "PUT", "/policies/net", {"exec_work": True}).json()
    assert d["exec_work"] is True and d["network"] is True and w.policy("net")["attrs"]["exec_work"] is True
    # numbers as a person writes them; a refusal says why and changes nothing
    d = call(client, "PUT", "/policies/net", {"timeout": "30.0", "memory_mb": "1,024"}).json()
    assert d["timeout"] == 30 and d["memory_mb"] == 1024
    for change, why in (({"memory_mb": "1.5"}, "정수로 적어 주세요"), ({"timeout": "soon"}, "숫자로 적어 주세요"), ({"ports": "80 x"}, "포트"),
                        ({"commands": "no-such-tool-xyz"}, "no-such-tool-xyz"), ({"network": "on"}, "true or false"),
                        ({"mounts": [{"source": "/data/moon/ws", "target": ""}]}, "마운트")):
        r = call(client, "PUT", "/policies/net", change)
        assert r.status_code == 400 and why in r.json()["error"]["message"], (change, r.text)
    assert call(client, "GET", "/policies/net").json()["timeout"] == 30
    got = call(client, "GET", "/policies").json()
    assert {"net", DEFAULT_POLICY} <= {p["name"] for p in got["policies"]} and got["base"]["commands"] and got["offered"]["error"] == ""
    assert call(client, "GET", "/policies/nope").status_code == 404


def test_a_policys_image_egress_and_layers_are_chosen_from_what_there_is(client, tmp_path, monkeypatch):
    from refhandbook.agents.layers import LayerStore

    shared = tmp_path / "shared"
    monkeypatch.setenv("RHB_SANDBOX_SYSTEM_LAYERS", str(shared))
    for name, base, created in (("python.v1", "host", "2026-12-01"), ("python.v2", "small", "2026-12-02"), ("node.v1", "host", "2026-12-01")):
        d = shared / "layers" / name
        (d / "tree").mkdir(parents=True)
        (d / "layer.json").write_text(json.dumps({"name": name, "base": base, "parents": [], "description": "", "created": created, "network": False}))
    assert LayerStore(shared).list()
    offered = call(client, "GET", "/policies").json()["offered"]
    assert offered["images"] == [] and {"github", "web"} <= set(offered["egress"])
    # the server's layers too, each with the base its newest build stands on: a policy on another cannot stack it
    assert offered["layers"] == [{"name": "sys:node", "image": "host"}, {"name": "sys:python", "image": "sys:small"}]
    d = call(client, "PUT", "/policies/out", {"commands": ["sh", "cat"], "image": "host", "egress": ["github", "pypi"]}).json()
    assert (d["image"], d["egress"]) == ("host", ["github", "pypi"])
    r = call(client, "PUT", "/policies/out", {"image": "sys:none"})
    assert r.status_code == 400 and "sys:none" in r.text and ws_of().policy("out")["attrs"]["image"] == "host"


def test_a_policys_mounts_say_where_they_stand_and_which_place_they_are(client, tmp_path, monkeypatch):
    ws = tmp_path / "home" / "moon" / "work space"
    ws.mkdir(parents=True)
    monkeypatch.setenv("RHB_SANDBOX_MOUNTS", str(tmp_path / "home" / "{user}"))
    r = call(client, "PUT", "/policies/dev", {"commands": ["sh"], "mounts": [{"source": str(ws), "target": "/Workspace", "rw": True}]})
    assert r.status_code == 200, r.text  # a path with a space is a path: nothing to quote
    d = call(client, "GET", "/policies/dev").json()
    assert d["mounts"] == [{"source": str(ws), "target": "/Workspace", "rw": True, "place": d["mounts"][0]["place"], "status": "ok", "reason": ""}]
    assert d["offered"]["roots"][0]["path"] == str(tmp_path / "home" / "moon")
    h = {"X-Auth-Token": site_token(client.key)}
    assert d["mounts"][0]["place"] in {p["id"] for p in client.get("/agents/api/v1/places", headers=h).json()["places"]}
    ws_of().put_script("probe", "cat /etc/hostname", actor="model", policy="dev", description="x")
    assert call(client, "GET", "/policies/dev").json()["used_by"] == [{"kind": "script", "name": "probe"}]


def test_the_policies_open_without_the_default_one(client):
    """The user may retire the default policy and keep others: a new one then starts from the default's definition."""
    w = ws_of()
    w.set_policy("dev", actor="user", commands=["sh", "cat"])
    w.caps.remove("policy", DEFAULT_POLICY, actor="user")
    d = call(client, "GET", "/policies").json()
    assert [p["name"] for p in d["policies"]] == ["dev"] and d["base"]["timeout"] == Workspace.default_policy_spec()["timeout"]


def test_a_wider_capability_the_model_asked_for_is_granted_or_refused(client):
    w = ws_of()
    for name in ("wider", "other"):
        w.caps.add("policy", name, spec={"network": True, "commands": ["sh", "cat"]}, actor="model")
    grants = {g["name"]: g for g in call(client, "GET", "/overview").json()["grants"]}
    assert set(grants) == {"wider", "other"}
    g = grants["wider"]
    assert (g["kind"], g["version"], g["current"], g["author"]) == ("policy", 1, None, "model") and any("network" in x for x in g["widens"])
    yes = {"version": 1, "decision": "approve"}
    assert call(client, "POST", "/grants/policy/wider", yes, origin="https://evil.example").status_code == 403
    assert call(client, "POST", "/grants/policy/wider", {**yes, "version": "1"}).status_code == 400
    assert call(client, "POST", "/grants/policy/wider", yes).status_code == 200
    assert ws_of().policy("wider")["attrs"]["network"] is True
    assert call(client, "POST", "/grants/policy/wider", yes).status_code == 400  # nothing waits any more
    assert call(client, "POST", "/grants/policy/other", {**yes, "decision": "reject"}).status_code == 200
    assert "other" not in ws_of().policies() and call(client, "GET", "/overview").json()["grants"] == []


def test_a_record_is_shown_in_full_and_changed(client):
    w = ws_of()
    w.set_policy("dev", actor="user", commands=["sh", "cat"])
    w.put_script("probe", "cat /etc/hostname", actor="model", policy="dev", description="line one\nline two")
    line = next(r for r in call(client, "GET", "/records").json()["records"] if r["name"] == "probe")
    assert (line["kind"], line["state"], line["version"], line["author"], line["description"]) == ("script", "active", 1, "model", "line one\nline two")
    full = call(client, "GET", "/records/script/probe").json()
    assert full["body"] == "cat /etc/hostname" and full["spec"]["policy"] == "dev" and full["actions"] == ["rename", "deprecate", "review", "remove", "edit"]
    assert [h["version"] for h in full["history"]] == [1] and call(client, "GET", "/records/script/nope").status_code == 404

    def change(kind, name, **d):
        return call(client, "POST", f"/records/{kind}/{name}", d)

    # a rename is a copy and a pointer: the old policy points to the new one, its script moves along
    r = change("policy", "dev", action="rename", new="work")
    assert r.status_code == 200 and "script probe" in r.json()["said"]
    assert "work" in w.policies() and w.caps.get("policy", "work")["author"] == "user"
    old = w.caps.get("policy", "dev")
    assert old["state"] == "deprecated" and old["attrs"]["replaced_by"] == "work"
    probe = w.caps.get("script", "probe")
    assert w.caps.version(probe)["spec"]["policy"] == "work" and probe["author"] == "model"
    assert change("policy", "work", action="rename", new="work").status_code == 400  # the same name
    assert change("script", "probe", action="deprecate", why="superseded").status_code == 200 and w.caps.get("script", "probe")["state"] == "deprecated"
    assert change("script", "probe", action="remove").status_code == 200 and w.caps.get("script", "probe")["state"] == "retired"
    gone = next(r for r in call(client, "GET", "/records").json()["records"] if r["name"] == "probe")
    assert gone["state"] == "retired" and call(client, "GET", "/records/script/probe").json()["actions"] == ["restore"]
    assert change("script", "probe", action="restore").status_code == 200 and w.caps.get("script", "probe")["state"] == "active"
    # a new version, as typed in the page
    spec = {"interpreter": "sh", "policy": "work", "description": "by hand"}
    assert change("script", "probe", action="edit", spec=spec, body="cat /etc/os-release\n", note="typed").status_code == 200
    v = w.caps.version(w.caps.get("script", "probe"))
    assert v["body"] == "cat /etc/os-release\n" and v["author"] == "user" and v["note"] == "typed"
    assert change("script", "probe", action="edit", spec="{not json").status_code == 400
    assert change("policy", "work", action="edit", spec={}).status_code == 400  # a policy: its own form
    assert change("script", "probe", action="nonsense").status_code == 400


def test_a_job_is_shown_with_its_output(client):
    w = ws_of()
    w.put_script("probe", "echo hi", actor="model", description="x")
    jid = w.submit("probe", ["a b"], actor="model")
    w.g.update_node(jid, actor="kernel", state="done", attrs={"exit": 0, "stdout": w.g.put_blob("hi\n"), "started": 10.0, "finished": 12.5})
    line = call(client, "GET", "/jobs").json()["jobs"][0]
    assert (line["id"], line["state"], line["script"], line["args"], line["exit"]) == (jid, "done", "probe", ["a b"], 0)
    d = call(client, "GET", f"/jobs/{jid}").json()
    assert d["stdout"] == "hi\n" and d["ended"] - d["started"] == 2.5 and d["record"] == {"kind": "script", "name": "probe"}
    assert call(client, "GET", "/jobs/job:0000000000").status_code == 404
    other = w.submit("probe", [], actor="model")
    assert call(client, "POST", f"/jobs/{other}/cancel").json()["state"] == "cancelled"


LIMITS = {"max_agents": 2, "max_spawns": 4, "max_depth": 1, "max_steps": 10, "max_tokens": 0,
          "context": "trim", "handoff": "digest", "retention": "verified", "policy": "default", "effort": ""}


def test_a_run_the_model_asked_for_is_approved_or_refused(client, keyed, cfg):
    """Prefilled from the preset it was asked from, or from the routes it proposes; the user sets the limits, and the
    keys and models when it has no flow of its own."""
    from refhandbook import agents_api
    from refhandbook.agents.presets import Presets

    ws, store = ws_of(), K.KeyStore.for_web(cfg.data_dir)
    store.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop", models=["claude-opus-5-5", "claude-haiku-5-5"])
    store.put("moon", "custom", "gpu", "", fmt="openai-chat", base_url="https://models.example.org/v1", models=["qwen3"])
    routes = [{"key": "anthropic/main", "model": "claude-opus-5-5", "roles": ["lead"]}] + [
        {"key": "custom/gpu", "model": "qwen3", "roles": ["worker"]}] * 5
    Presets(ws.g).save("weekly", "summarize the week", {**_grant(), "routes": routes})
    agents_api.configure(lambda: server._user_store("moon"), server._CALLS)
    out = agents_api.agent_run("request", preset="weekly")
    asked = re.search(r"run (run:[0-9a-f]+)", out).group(1)
    assert f"/approvals/runs/{asked}" in out
    assert [r["id"] for r in call(client, "GET", "/overview").json()["runs"]] == [asked]
    d = call(client, "GET", f"/runs/{asked}").json()
    assert d["waits"] is True and d["input"] == "" and "summarize the week" in d["flow"]["steps"][0]["command"] and d["preset"] == "weekly"
    assert call(client, "POST", f"/runs/{asked}", {"decision": "approve", "grant": LIMITS}).status_code == 200
    t = Team(ws.g)
    assert [(x["key"], x["model"]) for x in t.grant(asked)["routes"]] == [("anthropic/main", "claude-opus-5-5")]
    assert t.g.node(asked)["attrs"]["flow"]["steps"][0]["team"]
    # asked for with routes of its own
    asked = t.request_run("survey it", actor="model", proposal={"routes": routes})
    d = call(client, "GET", f"/runs/{asked}").json()
    assert len(d["proposal"]["routes"]) == 6 and not d["flow"]
    for grant, why in (({**LIMITS, "routes": [{"key": "openai/none", "model": "x", "roles": ["lead"]}]}, "경로 1"),
                       ({**LIMITS, "routes": [{**routes[0], "roles": []}]}, "역할"), ({**LIMITS, "routes": routes, "max_steps": 0}, "max_steps")):
        r = call(client, "POST", f"/runs/{asked}", {"decision": "approve", "grant": grant})
        assert r.status_code == 400 and why in r.json()["error"]["message"], r.text
    assert call(client, "POST", f"/runs/{asked}", {"decision": "approve", "grant": {**LIMITS, "routes": routes}}).status_code == 200
    assert len(t.grant(asked)["routes"]) == 6 and t.g.node(asked)["attrs"]["phase"] == "approved"
    assert call(client, "GET", f"/runs/{asked}").json()["waits"] is False  # nothing to approve any more: the run's own page
    other = t.request_run("no", actor="model")
    assert call(client, "POST", f"/runs/{other}", {"decision": "approve", "grant": LIMITS}, origin="https://evil.example").status_code == 403
    assert call(client, "POST", f"/runs/{other}", {"decision": "reject"}).status_code == 200
    assert t.g.node(other)["attrs"]["phase"] == "cancelled" and call(client, "GET", "/runs/run:nope").status_code == 404


def test_the_keys_whose_thinking_no_limit_bounds_are_named(client, keyed, cfg):
    store = K.KeyStore.for_web(cfg.data_dir)
    store.put("moon", "gemini", "g", "test-secret-0002", models=["gemini-a"])
    store.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop", models=["claude-opus-5-5"])
    asked = Team(ws_of().g).request_run("look", actor="model")
    assert call(client, "GET", f"/runs/{asked}").json()["unbounded"] == ["gemini/g"]


@pytest.mark.parametrize("path", ["/overview", "/policies", "/records", "/jobs"])
def test_no_answer_tells_how_the_site_is_built(client, path):
    from tests.portal.test_app import BACKEND_WORDS

    text = call(client, "GET", path).text
    found = BACKEND_WORDS.search(text)
    assert not found, (path, found and text[max(0, found.start() - 80):found.end() + 40])
