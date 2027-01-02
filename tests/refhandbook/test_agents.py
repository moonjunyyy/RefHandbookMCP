"""Agents at work: sealed per-user keys (any provider, or a custom server in a standard format), the
routing policy, the crew's runs on a scripted provider (spawn, wait, finish, route fallback, budgets,
resume, cancel), presets and schedules, the agent tools, and the approval of a run the model asked for."""

from __future__ import annotations

import asyncio
import json
import os
import re
import sqlite3
import threading
import time

import pytest

from refhandbook.agents import crew as C
from refhandbook.agents import sandbox
from refhandbook.agents import keys as K
from refhandbook.agents import providers as P
from refhandbook.agents.team import TeamError, check_routes, routes_for
from refhandbook.agents.workspace import Workspace
from refhandbook.kernel.graph import Forbidden
from refhandbook.store import Handbook

from .test_remote import BASE, accounts, built, cfg, client, key, site_token  # noqa: F401 — fixtures

NOTE = re.compile(r"\[(run:[0-9a-f]+:n\d+)\]")


@pytest.fixture
def pair(tmp_path):
    K.generate(tmp_path / "agent-keys", tmp_path / "agent-keys.pub")
    return K.load_public(tmp_path / "agent-keys.pub"), K.load_private(tmp_path / "agent-keys")


@pytest.fixture
def ks(tmp_path, pair):
    return K.KeyStore(tmp_path / "agent-keys.db", public=pair[0], private=pair[1])


# ── keys ─────────────────────────────────────────────────────────────────


def test_keys_are_sealed_per_user_provider_and_endpoint(ks, tmp_path, pair):
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    ks.put("moon", "custom", "lan", "", fmt="openai-chat", base_url="https://models.example.org/v1/",
           models=["qwen3", "llama4"])
    info = {k.ref: k for k in ks.list("moon")}
    assert info["anthropic/main"].format == "anthropic" and info["anthropic/main"].fingerprint == "sk-ant…mnop"
    assert info["custom/lan"].base_url == "https://models.example.org/v1" and info["custom/lan"].models == ["llama4", "qwen3"]
    assert ks.get("moon", "anthropic", "main").secret == "sk-ant-api03-abcdefghijklmnop"
    lan = ks.get("moon", "custom", "lan")
    assert (lan.secret, lan.format, lan.base_url) == ("", "openai-chat", "https://models.example.org/v1")
    assert ks.list("kim") == []
    with pytest.raises(K.KeyError_):
        ks.get("kim", "anthropic", "main")
    # the web process (public key only) can seal but not open
    web = K.KeyStore(tmp_path / "agent-keys.db", public=pair[0])
    with pytest.raises(K.KeyError_):
        web.get("moon", "anthropic", "main")
    # a row whose endpoint was rewritten (to send the key elsewhere) does not open
    db = sqlite3.connect(tmp_path / "agent-keys.db")
    with db:
        db.execute("UPDATE api_keys SET base_url = 'https://evil.example/v1' WHERE label = 'lan'")
        db.execute("UPDATE api_keys SET uid = 'kim' WHERE label = 'main'")
    db.close()
    with pytest.raises(Exception):
        ks.get("moon", "custom", "lan")
    with pytest.raises(Exception):
        ks.get("kim", "anthropic", "main")


def test_key_registration_refuses_what_it_cannot_use(ks):
    for args, kw in ((("moon", "anthropic", "main", ""), {}), (("moon", "openai", "bad label", "sk-123456789"), {}),
                     (("moon", "custom", "x", "k" * 10), {"fmt": "soap", "base_url": "https://a.example"}),
                     (("moon", "custom", "x", "k" * 10), {"fmt": "gemini", "base_url": "ftp://a.example"}),
                     (("moon", "custom", "x", "k" * 10), {"fmt": "gemini", "base_url": "https://u:p@a.example"}),
                     (("moon", "nope", "x", "k" * 10), {})):
        with pytest.raises(K.KeyError_):
            ks.put(*args, **kw)
    # a built-in provider ignores a format and base URL: its own endpoint only
    ks.put("moon", "openai", "w", "sk-proj-123456789", fmt="anthropic", base_url="https://evil.example")
    k = ks.get("moon", "openai", "w")
    assert (k.format, k.base_url) == ("openai", "")


def test_custom_endpoints_must_be_public_https_unless_listed(monkeypatch):
    async def check(url):
        await P.check_endpoint(url)

    for url in ("http://127.0.0.1:11434/v1", "https://localhost/v1", "https://10.1.2.3/v1", "https://[::1]/v1"):
        with pytest.raises(P.EndpointRefused):
            asyncio.run(check(url))
    monkeypatch.setenv("RHB_AGENT_PRIVATE_ENDPOINTS", "127.0.0.1:11434, gpu.lan")
    asyncio.run(check("http://127.0.0.1:11434/v1"))
    asyncio.run(check("http://gpu.lan/v1"))
    with pytest.raises(P.EndpointRefused):
        asyncio.run(check("http://127.0.0.1:8080/v1"))  # another port of a listed host


def test_every_format_has_an_adapter_at_its_base_url():
    assert set(P.ADAPTERS) == set(K.FORMATS)
    assert P.adapter("openai-chat", "http://gpu.lan:8000/v1").base == "http://gpu.lan:8000/v1"
    assert P.adapter("anthropic").base == P.ANTHROPIC_URL and not P.adapter("anthropic").custom


def test_the_chat_completions_adapter_round_trips_tool_calls():
    a = P.OpenAIChat("http://gpu.lan/v1")
    sent = {}

    class Http:
        async def post(self, url, json, headers):  # noqa: A002
            sent.update(url=url, body=json, headers=headers)
            import json as jsonlib  # the parameter `json` is the request body here

            from refhandbook.agents.http import Response

            return Response(200, {}, jsonlib.dumps({"choices": [{"finish_reason": "tool_calls", "message": {
                "role": "assistant", "content": None, "reasoning_content": "hmm",
                "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "note", "arguments": '{"text": "x"}'}}]}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 3}}).encode())

    step = asyncio.run(a.step(Http(), "", "qwen3", "sys", C.TOOLS[:2], a.user("hi"), P.Options()))
    assert sent["url"] == "http://gpu.lan/v1/chat/completions" and "authorization" not in sent["headers"]
    assert sent["body"]["messages"][0] == {"role": "system", "content": "sys"}
    assert step.calls[0].name == "note" and step.calls[0].args == {"text": "x"}
    assert "reasoning_content" not in step.native[0] and step.usage["input"] == 12
    res = a.results([(step.calls[0], "run:1:n1", False)], "mail")
    assert res[0] == {"role": "tool", "tool_call_id": "c1", "content": "run:1:n1"} and res[1]["role"] == "user"


# ── effort: the grant's level, as each provider takes it ─────────────────


def _ok(adapter):
    """A provider's 200 answer with no tool call, in the adapter's wire format."""
    return {"anthropic": {"content": [{"type": "text", "text": "ok"}], "usage": {}, "stop_reason": "end_turn"},
            "openai": {"output": [], "usage": {}, "status": "completed"},
            "openai-chat": {"choices": [{"message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}]},
            "gemini": {"candidates": [{"content": {"role": "model", "parts": [{"text": "ok"}]},
                                       "finishReason": "STOP"}]}}[adapter.name]


class ScriptedModel:
    """A model behind one adapter that takes the effort levels `takes` (None: any) and answers a level
    outside them as its provider does; records every request body."""

    def __init__(self, adapter, takes, refusal, path):
        self.adapter, self.takes, self.refusal, self.path, self.bodies = adapter, takes, refusal, path, []

    def level(self, body):
        for k in self.path:
            if not isinstance(body, dict) or k not in body:
                return None
            body = body[k]
        return body

    async def post(self, url, json, headers):  # noqa: A002 — the request body
        import copy
        import json as jsonlib

        from refhandbook.agents.http import Response

        self.bodies.append(copy.deepcopy(json))
        lv = self.level(json)
        if lv is not None and self.takes is not None and lv not in self.takes:
            return Response(400, {}, jsonlib.dumps({"error": {"message": self.refusal(lv)}}).encode())
        return Response(200, {}, jsonlib.dumps(_ok(self.adapter)).encode())

    def sent(self):
        return [self.level(b) for b in self.bodies]


def _step(adapter, http, model="m", effort="xhigh"):
    return asyncio.run(adapter.step(http, "", model, "sys", [], adapter.user("hi"), P.Options(effort=effort)))


def test_effort_levels_are_one_scale_tried_nearest_first():
    from refhandbook.agents.team import EFFORTS

    assert set(EFFORTS) - {""} <= set(P.EFFORT_SCALE)
    assert P.effort_order("xhigh") == ["xhigh", "high", "max", "medium", "low", "minimal", "none"]
    assert P.effort_order("low")[:3] == ["low", "minimal", "medium"]


def test_gemini_gets_the_nearest_thinking_level_its_model_takes_and_keeps_it():
    # the two refusals seen on the user's runs (gemini-3.1-pro-preview, gemini-pro-latest)
    for refusal in (lambda lv: f"Thinking level {lv.upper()} is not supported for this model. Please retry with "
                               "other thinking level.",
                    lambda lv: "Invalid value at 'generation_config.thinking_config.thinking_level' "
                               f"(type.googleapis.com/google.ai.generativelanguage.v1beta.ThinkingLevel), \"{lv}\""):
        a = P.Gemini()
        http = ScriptedModel(a, {"low", "medium", "high"}, refusal, a.effort_path)
        step = _step(a, http, "gemini-3.1-pro-preview")
        assert http.sent() == ["xhigh", "high"] and step.effort == "high" and step.text == "ok"
        assert all(b["generationConfig"]["maxOutputTokens"] == 16000 for b in http.bodies)
        _step(a, http, "gemini-3.1-pro-preview")  # the model's refusal is kept: no second 400
        assert http.sent()[2:] == ["high"]


def test_a_model_that_takes_no_level_runs_without_the_field():
    a = P.Gemini()
    http = ScriptedModel(a, set(), lambda lv: f"Invalid value at 'generation_config.thinking_config.thinking_level', "
                                              f"\"{lv}\"", a.effort_path)
    step = _step(a, http, "gemini-2.5-flash", "max")
    assert http.sent() == ["max", "xhigh", "high", "medium", "low", "minimal", "none", None]
    assert step.effort is None and "thinkingConfig" not in http.bodies[-1]["generationConfig"]
    _step(a, http, "gemini-2.5-flash", "low")
    assert http.sent()[8:] == [None]


def test_openai_steps_reasoning_effort_down_and_keeps_its_other_retries():
    refusal = lambda lv: f"Unsupported value: 'reasoning.effort' does not support '{lv}' with this model."  # noqa: E731
    a = P.OpenAI()
    http = ScriptedModel(a, {"low", "medium", "high"}, refusal, a.effort_path)
    step = _step(a, http, "gpt-x", "max")
    assert http.sent() == ["max", "xhigh", "high"] and step.effort == "high"
    assert all("include" in b for b in http.bodies)  # an effort refusal is not taken for the encrypted one
    c = P.OpenAIChat("http://gpu.lan/v1")
    http = ScriptedModel(c, {"low", "medium", "high"}, refusal, c.effort_path)
    assert _step(c, http, "qwen3").effort == "high" and http.sent() == ["xhigh", "high"]


def test_anthropic_sends_the_level_as_is_and_other_400s_are_not_retried():
    a = P.Anthropic()
    http = ScriptedModel(a, None, str, a.effort_path)
    assert _step(a, http, "claude-x").effort == "xhigh" and http.sent() == ["xhigh"]

    class Bad(ScriptedModel):
        async def post(self, url, json, headers):  # noqa: A002
            from refhandbook.agents.http import Response

            self.bodies.append(dict(json))
            return Response(400, {}, b'{"error": {"message": "messages: field required"}}')

    http = Bad(a, None, str, a.effort_path)
    with pytest.raises(P.ProviderError):
        _step(a, http, "claude-x")
    assert http.sent() == ["xhigh"]


def test_no_effort_puts_no_field():
    for a in (P.Anthropic(), P.OpenAI(), P.OpenAIChat(), P.Gemini()):
        http = ScriptedModel(a, None, str, a.effort_path)
        assert _step(a, http, effort=None).effort is None and http.sent() == [None]


def test_an_agents_effort_is_its_own_then_its_routes_then_the_runs():
    from refhandbook.agents.team import check_effort, check_grant, effort_of

    g = check_grant({"effort": "medium", "routes": [
        {"key": "anthropic/main", "model": "a", "roles": ["lead"], "effort": "XHigh"},
        {"key": "gemini/main", "model": "g", "roles": ["worker", "verifier"]}]})
    assert g["routes"][0]["effort"] == "xhigh" and "effort" not in g["routes"][1]
    agent = lambda route, **a: {"attrs": {"route": route, **a}}  # noqa: E731
    assert effort_of(g, agent(0)) == "xhigh" and effort_of(g, agent(1)) == "medium"
    assert effort_of(g, agent(0, effort_own="low")) == "low" and effort_of(g, agent(0), 1) == "medium"
    assert effort_of({"routes": []}, agent(3)) == ""
    assert check_effort(None) == "" and check_effort("minimal") == "minimal"
    for bad in ({"effort": "hard"}, {"routes": [{"key": "anthropic/main", "model": "a", "effort": "hard"}]}):
        with pytest.raises(TeamError):
            check_grant({"routes": [{"key": "anthropic/main", "model": "a"}], **bad})


def test_a_block_and_its_helpers_think_as_hard_as_each_is_set(tmp_path, ks):
    """A flow: a team block at high whose helpers are at low, then a block that sets nothing. Each call carries its own
    level, and what a model gave in its place is told apart from what was set."""
    ks.put("moon", "anthropic", "main", "test-secret-0002")
    asked = []

    class Told(P.Fake):
        async def step(self, http, key, model, system, tools, history, opts):  # noqa: ANN001
            asked.append((opts.agent["goal"].splitlines()[0], opts.effort))
            s = await super().step(http, key, model, system, tools, history, opts)
            s.effort = "medium" if opts.effort == "low" else opts.effort
            return s

    def policy(agent, history, system):
        if agent["goal"].startswith("lead it"):
            if not _turns(history):
                return {"calls": [("spawn", {"mode": "fresh", "role": "worker", "goal": "help"})]}
            if _turns(history) == 1:
                return {"calls": [("wait", {})]}
        return {"calls": [("finish", {"outcome": "done", "text": "ok"})]}

    crew = _crew(tmp_path, ks, None, adapter_for=lambda k: Told(policy))
    from refhandbook.agents import flows
    flow = flows.check({"steps": [
        {"id": "a", "title": "A", "key": "anthropic/main", "model": "m", "command": "lead it", "team": True,
         "effort": "high", "helper_effort": "low"},
        {"id": "b", "title": "B", "key": "anthropic/main", "model": "m", "command": "end it"}],
        "edges": [{"from": "a", "to": "b"}], "start": "a"})
    assert "effort" not in flow["steps"][1]
    with crew.lock:
        run = crew.team.begin("", {"effort": "medium", "max_agents": 4}, title="t", flow=flow)
        C.mark(crew.ws, run)
    asyncio.run(_drive(crew, run))
    assert set(asked) == {("lead it", "high"), ("help", "low"), ("end it", "medium")}
    root = crew.team.tree(run)[0]
    lead, last = root["children"]
    assert (lead["asked"], lead["effort"]) == ("high", "high") and (last["asked"], last["effort"]) == ("medium", "medium")
    assert (lead["children"][0]["asked"], lead["children"][0]["effort"]) == ("low", "medium")
    from refhandbook.agents_api import _tree
    assert any(" · effort medium (set low) · " in x for x in _tree([root]))


def test_a_routing_table_reads_as_a_block_with_its_levels():
    from refhandbook.agents import flows

    f = flows.from_grant("do it", {"routes": [{"key": "a/x", "model": "m", "roles": ["lead"], "effort": "high"},
                                              {"key": "a/x", "model": "n", "roles": ["worker"], "effort": "low"}]})
    assert f["steps"][0]["effort"] == "high" and f["steps"][0]["helper_effort"] == "low"
    assert "effort" not in flows.from_grant("do it", {"routes": [{"key": "a/x", "model": "m", "roles": ["*"]}]})["steps"][0]


# ── the routing policy ───────────────────────────────────────────────────


def test_routes_name_a_key_a_model_and_roles_and_one_serves_the_lead():
    r = check_routes([{"key": "anthropic/main", "model": "claude-opus-5-5", "roles": ["lead", "verifier"]},
                      {"key": "custom/lan", "model": "qwen3", "roles": ["*"]}])
    assert r[1]["roles"] == ["lead", "worker", "verifier"]
    g = {"routes": r}
    assert routes_for(g, "lead") == [0, 1] and routes_for(g, "worker") == [1] and routes_for(g, "lead", "qwen3") == [1]
    for bad in ([], [{"key": "anthropic/main", "model": "m", "roles": ["worker"]}],
                [{"key": "nope/x", "model": "m"}], [{"key": "anthropic/main", "model": ""}]):
        with pytest.raises(TeamError):
            check_routes(bad)


# ── the crew, on a scripted provider ─────────────────────────────────────


def _turns(history):
    return sum(1 for h in history if h.get("role") == "assistant")


def _results(history):
    return [r for h in history if h.get("role") == "user" for r in h.get("results", [])]


def team_policy(agent, history, system):
    """A lead that splits the work in two, waits, and finishes with its workers' notes."""
    t = _turns(history)
    if agent["role"] == "lead":
        if t == 0:
            return {"calls": [("spawn", {"mode": "split", "parts": [{"goal": "count a"}, {"goal": "count b"}]})]}
        if t == 1:
            return {"calls": [("wait", {})]}
        notes = NOTE.findall(" ".join(r["text"] for r in _results(history)))
        return {"calls": [("finish", {"outcome": "done", "text": f"counted: {len(notes)} notes", "refs": notes})]}
    if t == 0:
        return {"calls": [("note", {"text": f"{agent['goal']}: 3", "post": True})]}
    nid = _results(history)[-1]["text"]
    return {"calls": [("finish", {"outcome": "done", "text": "3", "refs": [nid]})]}


def _grant(**kw):
    g = {"routes": [{"key": "anthropic/main", "model": "claude-opus-5-5", "roles": ["*"]}], "max_agents": 3,
         "max_spawns": 4, "max_steps": 10}
    g.update(kw)
    return g


def _crew(tmp_path, ks, policy, adapter_for=None):
    (tmp_path / "users").mkdir(exist_ok=True)
    hb = Handbook(tmp_path / "users" / "moon.db")
    ws = Workspace(hb)
    fake = P.Fake(policy)
    return C.Crew(ws, threading.RLock(), ks, adapter_for=adapter_for or (lambda k: fake))


def _start(crew, goal="count things", **grant):
    run = crew.team.request_run(goal, actor="user")
    crew.team.approve(run, _grant(**grant), actor="user")
    C.mark(crew.ws, run)
    return run


async def _drive(crew, run, ticks=400):
    try:
        for _ in range(ticks):
            await crew.tick()
            # the runner never leaves a write transaction open between steps: another process (the
            # handbook's pages and tools) must be able to write the store at any time
            assert not crew.g.db.in_transaction
            if crew.g.node(run)["state"] == "closed" and not crew.tasks:
                return
            await asyncio.sleep(0.01)
        raise AssertionError(f"run did not close: {crew.team.tree(run)}")
    finally:
        await asyncio.gather(*crew.tasks.values(), return_exceptions=True)
        await crew.http.aclose()


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(C, "POLL", 0.02)
    monkeypatch.setattr(C, "JOB_POLL", 0.02)


def test_a_run_splits_waits_and_returns_the_workers_notes(tmp_path, ks):
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    crew = _crew(tmp_path, ks, team_policy)
    run = _start(crew)
    asyncio.run(_drive(crew, run))
    t = crew.team
    assert crew.g.node(run)["attrs"]["phase"] == "done"
    res = t.result(run)
    assert res["attrs"]["outcome"] == "done" and res["content"] == "counted: 2 notes"
    assert {n["content"] for n in t.carried(res["id"])} == {"count a: 3", "count b: 3"}
    tree = t.tree(run)
    assert len(tree) == 1 and tree[0]["role"] == "lead" and len(tree[0]["children"]) == 2
    assert all(c["status"] == "done" for c in tree[0]["children"])
    assert t.run_usage(run)["output"] == 10 * 7  # 3 lead turns, 2 per worker
    assert not (crew.ws.base / "runs" / run.split(":")[1]).exists()  # the marker went with the run
    lines = C.Transcript(C.run_dir(crew.ws, run) / "transcripts" / "a1.jsonl").lines()
    assert [x["kind"] for x in lines] == ["user", "turn", "results", "turn", "results", "turn", "results"]
    assert "You lead the run" in lines[0]["entries"][0]["text"]


def test_the_tree_shows_the_effort_level_sent(tmp_path, ks):
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")

    class Stepped(P.Fake):
        async def step(self, http, key, model, system, tools, history, opts):  # noqa: ANN001
            s = await super().step(http, key, model, system, tools, history, opts)
            s.effort = "high" if opts.effort == "xhigh" else opts.effort
            return s

    fake = Stepped(lambda agent, history, system: {"calls": [("finish", {"outcome": "done", "text": "ok"})]})
    crew = _crew(tmp_path, ks, None, adapter_for=lambda k: fake)
    run = _start(crew, effort="xhigh")
    asyncio.run(_drive(crew, run))
    tree = crew.team.tree(run)
    assert tree[0]["effort"] == "high"
    from refhandbook.agents_api import _tree

    assert " · effort high (set xhigh) · " in _tree(tree)[0]  # both, where they differ
    (tmp_path / "b").mkdir()
    crew2 = _crew(tmp_path / "b", ks, lambda agent, history, system: {"calls": [("finish", {"outcome": "done",
                                                                                          "text": "ok"})]})
    run2 = _start(crew2)
    asyncio.run(_drive(crew2, run2))
    assert crew2.team.tree(run2)[0]["effort"] is None and "effort" not in _tree(crew2.team.tree(run2))[0]


def test_a_refused_key_moves_the_agent_to_the_next_route(tmp_path, ks):
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    ks.put("moon", "custom", "lan", "", fmt="openai-chat", base_url="https://models.example.org/v1")

    class Refused(P.Adapter):
        name = "anthropic"

        def user(self, text):
            return [{"role": "user", "text": text}]

        async def step(self, *a, **k):
            raise P.ProviderError("anthropic 401: invalid x-api-key sk-ant-api03-abcdefghijklmnop", status=401, auth=True)

    fake = P.Fake(lambda agent, history, system: {"calls": [("finish", {"outcome": "done", "text": "ok"})]})
    crew = _crew(tmp_path, ks, None, adapter_for=lambda k: Refused() if k.provider == "anthropic" else fake)
    crew_check = P.check_endpoint

    async def public(url):  # the custom endpoint is a name of the test, not a real address
        return None

    P.check_endpoint = public
    try:
        run = _start(crew, routes=[{"key": "gemini/none", "model": "gemini-x", "roles": ["lead"]},
                                   {"key": "anthropic/main", "model": "claude-opus-5-5", "roles": ["lead"]},
                                   {"key": "custom/lan", "model": "qwen3", "roles": ["lead"]}])
        asyncio.run(_drive(crew, run))
    finally:
        P.check_endpoint = crew_check
    lead = crew.g.node(crew.team.root(run))["attrs"]
    assert (lead["provider"], lead["key"], lead["model"]) == ("custom", "lan", "qwen3")
    assert "sk-ant-api03" not in lead["last_switch"] and "[key]" in lead["last_switch"]
    assert "gemini" not in [k.provider for k in ks.list("moon")]
    assert ks.info("moon", "anthropic", "main").status == "rejected"
    assert crew.team.result(run)["content"] == "ok" and crew.g.node(run)["attrs"]["phase"] == "done"


def test_with_no_route_left_the_run_fails_with_the_reason(tmp_path, ks):
    crew = _crew(tmp_path, ks, team_policy)
    run = _start(crew, routes=[{"key": "openai/none", "model": "gpt-x", "roles": ["*"]}])
    asyncio.run(_drive(crew, run))
    a = crew.g.node(run)["attrs"]
    assert a["phase"] == "failed" and "no route left" in a["error"] and "openai/none" in a["error"]


def test_the_step_budget_ends_an_agent_that_never_finishes(tmp_path, ks):
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    seen = []

    def chatty(agent, history, system):
        seen.append(_results(history)[-1]["text"] if _results(history) else "")
        return {"calls": [("recall", {"query": "anything"})]}

    crew = _crew(tmp_path, ks, chatty)
    run = _start(crew, max_steps=5)
    asyncio.run(_drive(crew, run))
    # it did not finish even in its last turn: it is ended with what it had, not cancelled with nothing (agent-providers T18)
    res = crew.team.result(run)
    assert crew.g.node(run)["attrs"]["phase"] == "done" and res["attrs"]["outcome"] == "partial"
    assert "5 model turns" in res["content"]
    assert len(seen) == 5


def test_an_agent_out_of_turns_hands_in_what_it_has_on_its_last_turn(tmp_path, ks):
    """The turn before the last says it is coming; the last offers finish alone (a chat's block: reply too), and what the
    agent writes there is what it hands in, as partial: a run that ran out of turns ends with something, not with nothing
    (agent-providers U13, T12: runs cancelled at their 24 and 240 turns with nothing handed in)."""
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    offered, told = [], []

    def busy(agent, history, system):
        told.append(history[-1].get("text", ""))  # what the runner said with the last results (the fake's entry)
        return {"calls": [("recall", {"query": "anything"})]}

    class Closing(P.Fake):
        async def step(self, http, key, model, system, tools, history, opts):  # noqa: ANN001
            offered.append({x.name for x in tools})
            if offered[-1] <= {"finish", "reply"}:  # what a model does with finish alone: it writes what it has
                told.append(history[-1].get("text", ""))
                return P.Step([{"role": "assistant", "text": "three of five done; the rest is open"}],
                              "three of five done; the rest is open", [], {"input": 1, "output": 1}, "end")
            return await super().step(http, key, model, system, tools, history, opts)

    fake = Closing(busy)
    crew = _crew(tmp_path, ks, busy, adapter_for=lambda k: fake)
    run = _start(crew, max_steps=4)
    asyncio.run(_drive(crew, run))
    res = crew.team.result(run)
    assert [len(x) > 1 for x in offered] == [True, True, True, False] and offered[-1] == {"finish"}
    assert any("Your next turn is your last (4/4)" in x for x in told), told
    assert res["attrs"]["outcome"] == "partial" and res["content"] == "three of five done; the rest is open"
    assert crew.g.node(run)["attrs"]["phase"] == "done"
    # a chat's block that answered and ran out of turns in the handbook's work hands in its reply
    offered.clear()

    def chat(agent, history, system):
        return {"calls": [("reply", {"text": "답은 42"})]} if _turns(history) == 0 else {"calls": [("recall", {"query": "x"})]}

    class Quiet(Closing):
        async def step(self, http, key, model, system, tools, history, opts):  # noqa: ANN001
            offered.append({x.name for x in tools})
            if offered[-1] <= {"finish", "reply"}:
                return P.Step([{"role": "assistant", "text": ""}], "", [], {"input": 1, "output": 1}, "end")
            return await P.Fake.step(self, http, key, model, system, tools, history, opts)

    fake2 = Quiet(chat)
    (tmp_path / "2").mkdir()
    crew2 = _crew(tmp_path / "2", ks, chat, adapter_for=lambda k: fake2)
    run2 = _flow_run(crew2, {"steps": [block("answer", "answer", reply=True)]}, {"max_steps": 3})
    asyncio.run(_drive(crew2, run2))
    assert offered[-1] == {"finish", "reply"} and crew2.team.result(run2)["content"].endswith("답은 42")


def test_plain_text_answers_are_nudged_then_taken_as_the_exit(tmp_path, ks):
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    crew = _crew(tmp_path, ks, lambda agent, history, system: {"text": "the answer is 42"})
    run = _start(crew)
    asyncio.run(_drive(crew, run))
    assert crew.team.result(run)["content"] == "the answer is 42"
    assert crew.g.node(crew.team.root(run))["attrs"]["steps"] == C.NUDGES + 1


def test_a_lead_cannot_finish_before_reading_its_children(tmp_path, ks):
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    refusals = []

    def hasty(agent, history, system):
        t = _turns(history)
        if agent["role"] == "worker":
            return {"calls": [("finish", {"outcome": "done", "text": "w"})]}
        if t == 0:
            return {"calls": [("spawn", {"mode": "fresh", "role": "worker", "goal": "w"})]}
        res = _results(history)
        if res and "REFUSED" in res[-1]["text"]:
            refusals.append(res[-1]["text"])
            return {"calls": [("wait", {})]}
        if t >= 3:
            return {"calls": [("finish", {"outcome": "done", "text": "after reading"})]}
        return {"calls": [("finish", {"outcome": "done", "text": "too soon"})]}

    crew = _crew(tmp_path, ks, hasty)
    run = _start(crew)
    asyncio.run(_drive(crew, run))
    # refused while the child is open (the kernel), or done but its result unread (the agents package)
    assert refusals and ("still open" in refusals[0] or "unread" in refusals[0])
    assert crew.team.result(run)["content"] == "after reading"


def test_the_web_process_can_write_while_a_run_is_going(tmp_path, ks):
    """The runner and the handbook's pages are two processes on one store: opening agents, queueing
    spawns and numbering notes must leave no write lock behind."""
    from refhandbook.agents.team import Team

    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    crew = _crew(tmp_path, ks, team_policy)
    run = _start(crew)
    with crew.lock:
        root = crew.team.open_agent(run, role="lead", goal="g", mode="root", actor="kernel")
        crew.team.queue_spawn(run, root, {"role": "worker", "goal": "w"})
        crew.team.artifact(run, root, "a.txt", "0" * 64, 1)
    assert not crew.g.db.in_transaction
    other = Handbook(tmp_path / "users" / "moon.db")  # another connection, as the web process has
    other.db.execute("PRAGMA busy_timeout = 200")
    t = Team(Workspace(other).g)
    t.request_run("from the page", actor="user")  # fails "database is locked" if the runner held it


def test_agents_go_over_to_the_next_runner_between_two_steps(tmp_path, ks):
    """An update of the site (portal/deploy.py): the crew that leaves ends the step each agent is in, the next one goes on
    from there, and no step is taken twice."""
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    asked = []

    def slow(who):
        class Slow(P.Fake):
            async def step(self, http, key, model, system, tools, history, opts):  # noqa: ANN001
                asked.append((who, opts.agent["id"], _turns(history)))
                await asyncio.sleep(0.05)
                return await super().step(http, key, model, system, tools, history, opts)
        return Slow(team_policy)
    here, there = slow("first"), slow("second")
    first = _crew(tmp_path, ks, None, adapter_for=lambda k: here)
    run = _start(first)

    async def go():
        for _ in range(400):  # until its workers are at work and the lead waits for them
            await first.tick()
            if first.waits and len(first.tasks) == 3:
                break
            await asyncio.sleep(0.01)
        second = _crew(tmp_path, ks, None, adapter_for=lambda k: there)
        first.leaving = True
        for _ in range(400):
            await asyncio.gather(first.tick(), second.tick())
            if not first.tasks and second.g.node(run)["state"] == "closed" and not second.tasks:
                break
            await asyncio.sleep(0.01)
        await asyncio.gather(*first.tasks.values(), *second.tasks.values(), return_exceptions=True)
        await first.http.aclose()
        await second.http.aclose()
        return second
    second = asyncio.run(go())
    assert second.team.result(run)["content"] == "counted: 2 notes"
    steps = [x[1:] for x in asked]
    assert {who for who, *_ in asked} == {"first", "second"} and len(steps) == len(set(steps)) == 7  # each agent's each step, once


def test_a_killed_runner_resumes_without_replaying_tool_calls(tmp_path, ks):
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    seen = []

    def resumed(agent, history, system):
        seen.append(_results(history))
        return {"calls": [("finish", {"outcome": "done", "text": "resumed"})]}

    crew = _crew(tmp_path, ks, resumed)
    run = _start(crew)
    with crew.lock:
        root = crew.team.open_agent(run, role="lead", goal="count things", mode="root", actor="kernel")
    tr = C.Transcript(C.run_dir(crew.ws, run) / "transcripts" / "a1.jsonl")
    tr.append(0, "user", [{"role": "user", "text": "brief"}])
    tr.append(0, "turn", [{"role": "assistant", "text": "", "calls": []}],
              [P.ToolCall("c9", "sh", {"cmd": "rm -rf build"})])
    asyncio.run(_drive(crew, run))
    assert seen[0][-1]["id"] == "c9" and seen[0][-1]["error"] and "not re-run" in seen[0][-1]["text"]
    assert crew.team.result(run)["content"] == "resumed" and root


def test_cancelling_a_run_stops_its_agents(tmp_path, ks):
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")

    def forever(agent, history, system):
        if agent["role"] == "lead" and _turns(history) == 0:
            return {"calls": [("spawn", {"mode": "fresh", "role": "worker", "goal": "spin"})]}
        return {"calls": [("wait", {})] if agent["role"] == "lead" else [("recall", {"query": "x"})]}

    crew = _crew(tmp_path, ks, forever)
    run = _start(crew, max_steps=500)

    async def go():
        for _ in range(30):
            await crew.tick()
            await asyncio.sleep(0.01)
        with crew.lock:
            crew.team.request_cancel(run, "enough", by="user")
        await _drive(crew, run)

    asyncio.run(go())
    assert crew.g.node(run)["attrs"]["phase"] == "cancelled"
    assert all(a["state"] == "closed" for a in crew.team.agents(run))


def test_a_clone_continues_from_its_parents_transcript(tmp_path, ks):
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    clone_saw = []

    def cloning(agent, history, system):
        t = _turns(history)
        if agent.get("variant"):
            clone_saw.append(_results(history)[-1]["text"])
            return {"calls": [("finish", {"outcome": "done", "text": agent["variant"]})]}
        if t == 0:
            return {"calls": [("note", {"text": "base fact", "pin": True})]}
        if t == 1:
            return {"calls": [("spawn", {"mode": "clone", "n": 2, "variants": ["try A", "try B"]})]}
        if t == 2:
            return {"calls": [("wait", {})]}
        return {"calls": [("finish", {"outcome": "done", "text": "picked"})]}

    crew = _crew(tmp_path, ks, cloning)
    run = _start(crew)
    asyncio.run(_drive(crew, run))
    assert sorted(clone_saw) == sorted([f"You are the clone {run}:a2, not the agent that spawned you. Continue the task "
                                        "on your own with this variant: try A; finish when done.",
                                        f"You are the clone {run}:a3, not the agent that spawned you. Continue the task "
                                        "on your own with this variant: try B; finish when done."])
    held = [n["content"] for n, _ in crew.team.held(f"{run}:a2")]
    assert held == ["base fact"]


# ── the agent tools ──────────────────────────────────────────────────────


def test_the_model_asks_for_a_run_and_only_the_user_approves_it(tmp_path, ks, monkeypatch):
    from refhandbook import agents_api

    monkeypatch.setenv("RHB_PUBLIC_URL", "https://www.example.org")
    (tmp_path / "users").mkdir()
    hb = Handbook(tmp_path / "users" / "moon.db")
    agents_api.configure(lambda: hb, threading.RLock())
    out = agents_api.agent_run("request", goal="survey the logs", suggest={"max_agents": 2, "roles": {"worker": "m"},
                                                                          "evil": 1})
    run = re.search(r"run (run:[0-9a-f]+)", out).group(1)
    assert f"https://www.example.org/approvals/runs/{run}" in out
    t = agents_api._team()
    assert t.g.node(run)["attrs"]["proposal"] == {"max_agents": 2, "roles": {"worker": "m"}}
    with pytest.raises(Forbidden):
        t.approve(run, _grant(), actor="model")
    assert "waiting for the user's approval" in agents_api.agent_run("status", run=run)
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    listed = agents_api.agent_keys()
    assert "anthropic/main" in listed and "sk-ant-api03-abcdefghijklmnop" not in listed
    agents_api.agent_run("cancel", run=run, why="not needed")
    assert t.g.node(run)["attrs"]["phase"] == "cancelled" and t.g.node(run)["state"] == "closed"


# ── the pages ────────────────────────────────────────────────────────────


@pytest.fixture
def keyed(monkeypatch, tmp_path, pair):

    K.generate(tmp_path / "k", tmp_path / "k.pub")
    monkeypatch.setenv("RHB_AGENT_KEYS_PUB", str(tmp_path / "k.pub"))
    checked = []

    async def fake_check(provider, secret, fmt, base):
        checked.append((provider, fmt, base))
        if secret == "sk-refused-0000":
            raise K.KeyError_("제공자가 키를 거부했습니다 (401)")
        return {"claude-opus-5-5": {}, "claude-haiku-5-5": {}}, "ok"  # the provider's catalog

    monkeypatch.setattr(P, "check_key", fake_check)
    return checked, K.load_private(tmp_path / "k")


def test_an_agents_sh_runs_in_the_sandbox_in_its_runs_directory(tmp_path, ks, monkeypatch):
    from refhandbook.agents.workspace import Runner

    monkeypatch.setenv("RHB_CGROUPS", "0")
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    out = []

    def shell(agent, history, system):
        t = _turns(history)
        if t == 0:
            return {"calls": [("sh", {"cmd": "echo hi > a.txt; pwd; cat a.txt; ls /work/runs"})]}
        if t == 1:
            out.append(_results(history)[-1]["text"])
            return {"calls": [("read", {"path": "a.txt"})]}
        out.append(_results(history)[-1]["text"])
        return {"calls": [("finish", {"outcome": "done", "text": "ok"})]}

    monkeypatch.setattr(C, "JOB_POLL", 30.0)  # the end of a command is heard, not looked for
    crew = _crew(tmp_path, ks, shell)
    crew.runner = Runner(crew.ws, lock=crew.lock)
    run, began = _start(crew), time.monotonic()
    try:
        asyncio.run(_drive(crew, run))
    finally:
        crew.runner.close()
    assert time.monotonic() - began < 15
    hexid = run.split(":")[1]
    assert out[0].startswith("done, exit 0") and f"/work/runs/{hexid}\nhi\n{hexid}" in out[0], out
    assert out[1] == "hi"
    assert (crew.ws.work / "runs" / hexid / "a.txt").read_text() == "hi\n"


# ── the HTTP client and what the installed code may import ───────────────


def test_the_http_client_returns_every_status_and_follows_no_redirect():
    import http.server
    import socket

    from refhandbook.agents.http import Client, HttpError

    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):  # noqa: N802
            body = self.rfile.read(int(self.headers["content-length"]))
            seen.append((self.path, self.headers.get("x-api-key"), json.loads(body)))
            if self.path == "/moved":
                self.send_response(302)
                self.send_header("location", "http://elsewhere.example/steal")
                self.end_headers()
                return
            code = 429 if self.path == "/busy" else 200
            self.send_response(code)
            self.send_header("retry-after", "3")
            self.end_headers()
            self.wfile.write(json.dumps({"ok": self.path}).encode())

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    async def go():
        async with Client(timeout=5) as c:
            r = await c.post(base + "/v1", json={"q": "한"}, headers={"x-api-key": "k"})
            busy = await c.post(base + "/busy", json={})
            moved = await c.post(base + "/moved", json={}, headers={"x-api-key": "k"})
            with socket.socket() as s:  # a port nobody listens on
                s.bind(("127.0.0.1", 0))
                dead = s.getsockname()[1]
            with pytest.raises(HttpError):
                await c.get(f"http://127.0.0.1:{dead}/")
            return r, busy, moved

    try:
        r, busy, moved = asyncio.run(go())
    finally:
        srv.shutdown()
    assert r.status_code == 200 and r.json() == {"ok": "/v1"} and seen[0] == ("/v1", "k", {"q": "한"})
    assert busy.status_code == 429 and busy.headers["retry-after"] == "3"
    assert moved.status_code == 302 and len(seen) == 3  # the key went nowhere else


def test_the_installed_code_imports_without_the_dev_packages():
    """The server installs with `uv sync --no-dev`: no module may need pytest or httpx (a dev
    dependency here, absent on the server)."""
    import pathlib
    import subprocess
    import sys

    src = pathlib.Path(__file__).resolve().parents[2] / "src"
    mods = sorted(".".join(p.relative_to(src).with_suffix("").parts).removesuffix(".__init__")
                  for p in src.rglob("*.py") if not p.name.startswith("._")
                  and not {"__pycache__", "recipes", "scripts"} & set(p.parts))  # these run in the sandbox, not in the server
    code = ("import sys, importlib\n"
            "for dev in ('httpx', 'pytest'): sys.modules[dev] = None\n"
            f"for m in {mods!r}:\n"
            "    if m.endswith('__main__'): continue\n"
            "    importlib.import_module(m)\n")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=src)
    assert r.returncode == 0, r.stderr[-2000:]


# ── presets and schedules ────────────────────────────────────────────────

import datetime as dt  # noqa: E402

from refhandbook.agents import cron  # noqa: E402
from refhandbook.agents.presets import Presets  # noqa: E402


def test_cron_fires_as_cron_does():
    t = dt.datetime(2026, 10, 24, 10, 30)  # a Saturday
    assert cron.parse("0 9 * * mon-fri").next_after(t) == dt.datetime(2026, 10, 26, 9, 0)
    assert cron.parse("*/15 * * * *").next_after(t) == dt.datetime(2026, 10, 24, 10, 45)
    assert cron.parse("30 10 * * *").next_after(t) == dt.datetime(2026, 10, 25, 10, 30)  # strictly after
    assert cron.parse("@monthly").next_after(t) == dt.datetime(2026, 11, 1, 0, 0)
    assert cron.parse("0 12 29 2 *").next_after(t) == dt.datetime(2028, 2, 29, 12, 0)
    # day-of-month and day-of-week both given: either day fires
    assert cron.parse("0 0 1 * sun").next_after(t) == dt.datetime(2026, 10, 25, 0, 0)
    assert cron.parse("0 0 * * 7").next_after(t) == dt.datetime(2026, 10, 25, 0, 0)  # 7 is Sunday too
    for bad in ("0 0 31 2 *", "60 * * * *", "* * *", "0 9 * * xyz", "*/0 * * * *"):
        with pytest.raises(cron.CronError):
            cron.parse(bad)


def _presets(tmp_path):
    (tmp_path / "users").mkdir(exist_ok=True)
    ws = Workspace(Handbook(tmp_path / "users" / "moon.db"))
    return Presets(ws.g, C.schedules_marker(ws)), ws


def test_a_schedule_fires_its_preset_once_per_time_and_not_over_a_running_one(tmp_path):
    ps, ws = _presets(tmp_path)
    with pytest.raises(TeamError):
        ps.save("daily", "x", {"routes": []})  # checked as a grant is
    with pytest.raises(TeamError):
        ps.save("daily", "x", _grant(), actor="model")  # the user's only
    ps.save("daily", "report for {date}", _grant(), title="daily report")
    t0 = dt.datetime(2026, 10, 24, 8, 59)
    s = ps.schedule("daily", "0 9 * * *", now=t0)
    assert C.schedules_marker(ws).exists()
    assert ps.due(t0) == []  # not yet
    runs = ps.due(dt.datetime(2026, 10, 24, 9, 0, 5))
    assert len(runs) == 1
    r = ws.g.node(runs[0])
    # a preset of before flows is a flow of one team block told its goal
    assert r["attrs"]["flow"]["steps"][0]["command"] == "report for 2026-10-24" and r["attrs"]["flow"]["steps"][0]["team"]
    assert r["attrs"]["phase"] == "approved" and r["attrs"]["no_input"]
    assert r["attrs"]["preset"] == "daily" and r["attrs"]["schedule"] == s["id"] and r["origin"] == "user"
    assert ps.due(dt.datetime(2026, 10, 24, 9, 0, 30)) == []  # once
    # the next day, the first run still going: skipped, and said so
    assert ps.due(dt.datetime(2026, 10, 25, 9, 0)) == []
    a = ws.g.node(s["id"])["attrs"]
    assert a["skipped"] == 1 and "still running" in a["last_note"]
    # after a long stop it fires once, then on time
    Team = __import__("refhandbook.agents.team", fromlist=["Team"]).Team
    Team(ws.g).cancel_run(runs[0], "done with it", actor="user")
    assert len(ps.due(dt.datetime(2026, 10, 30, 12, 0))) == 1
    assert ws.g.node(s["id"])["attrs"]["next_at"] == dt.datetime(2026, 10, 31, 9, 0).timestamp()
    # off: nothing fires, and the marker goes when no schedule is on
    ps.set_enabled(s["id"], False)
    assert not C.schedules_marker(ws).exists() and ps.due(dt.datetime(2026, 11, 5, 9, 0)) == []
    with pytest.raises(TeamError):
        ps.set_enabled(s["id"], True, actor="model")
    ps.delete("daily")
    assert ps.schedules() == [] and ps.list() == []


def test_the_runner_fires_a_due_schedule_and_runs_it(tmp_path, ks):
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    crew = _crew(tmp_path, ks, lambda agent, history, system: {"calls": [("finish", {"outcome": "done", "text": "ok"})]})
    crew.presets.save("ping", "say ok", _grant())
    s = crew.presets.schedule("ping", "* * * * *", now=dt.datetime.now() - dt.timedelta(minutes=5))

    async def go():
        await crew.tick()
        run = crew.g.node(s["id"])["attrs"]["last_run"]
        await _drive(crew, run)
        return run

    run = asyncio.run(go())
    assert crew.team.result(run)["content"] == "ok" and crew.g.node(run)["attrs"]["phase"] == "done"




# ── flows ──────────────────────────────────────────────────────────────

from refhandbook.agents import flows  # noqa: E402

KEY = "anthropic/main"


def block(sid, command, model="claude-opus-5-5", **kw):
    return {"id": sid, "title": sid.upper(), "key": KEY, "model": model, "command": command, **kw}


# write → review; review sends it back ("고쳐") or on ("통과") to publish
REVIEW = {"steps": [block("write", "write a draft"), block("review", "review the draft", model="claude-haiku-5-5"),
                    block("publish", "publish it")],
          "edges": [{"from": "write", "to": "review"}, {"from": "review", "to": "write", "label": "고쳐"},
                    {"from": "review", "to": "publish", "label": "통과"}]}


def test_a_flow_is_blocks_and_named_arrows():
    f = flows.check(REVIEW, {KEY})
    assert f["start"] == "write" and f["max_visits"] == 3
    assert f["edges"][0]["label"] == "REVIEW"  # an arrow with no name is named for where it leads
    assert flows.routes(f) == [{"key": KEY, "model": "claude-opus-5-5", "roles": ["lead", "worker", "verifier"]},
                               {"key": KEY, "model": "claude-haiku-5-5", "roles": ["lead", "worker", "verifier"]}]
    g = flows.fit({"max_agents": "1", "max_spawns": 1, "max_depth": 0}, f)
    assert (g["max_agents"], g["max_spawns"], g["max_depth"]) == (1, 1, 1) and flows.own_tickets(f) == 10
    assert flows.fit(flows.limits(g), f) == g  # fitted again (a run started again) it stays as it is
    assert flows.choose(f, "write", None)["to"] == "review"  # one arrow: nothing to choose
    assert flows.choose(f, "review", " 통과 ")["to"] == "publish" and flows.choose(f, "review", None) is None
    assert flows.choose(f, "publish", None) is None  # no arrow: the end
    for bad, why in (({"steps": []}, "at least one block"),
                     ({**REVIEW, "edges": [{"from": "write", "to": "zz"}]}, "not in the flow"),
                     ({**REVIEW, "edges": REVIEW["edges"] + [{"from": "review", "to": "publish", "label": "통과"}]},
                      "both named"),
                     ({"steps": [block("a", "x", key="other/k")]}, "not a key you registered"),
                     ({"steps": [block("a", "")]}, "a command"),
                     ({"steps": [block("a", "x", model="")]}, "a model"),
                     ({"steps": [block("A B", "x")]}, "unique id"),
                     ({**REVIEW, "start": "nope"}, "start block"),
                     ({**REVIEW, "max_visits": 99}, "max_visits")):
        with pytest.raises(TeamError, match=why):
            flows.check(bad, {KEY})


def review_policy(rounds=1, choose=True):
    """write: a note and a draft; review: sends it back `rounds` times, then on; publish: done."""
    seen = {"review": 0}

    def policy(agent, history, system):
        goal, t = agent["goal"], _turns(history)
        if goal.startswith("write"):
            if t == 0:
                return {"calls": [("note", {"text": f"draft v{seen['review'] + 1}"})]}
            return {"calls": [("finish", {"outcome": "done", "text": f"draft v{seen['review'] + 1}",
                                          "refs": [_results(history)[-1]["text"]]})]}
        if goal.startswith("review"):
            assert agent["model"] == "claude-haiku-5-5"  # each block on its own model
            if t == 0 and choose:  # finishing without a choice is refused, with the choices
                return {"calls": [("finish", {"outcome": "done", "text": "looked"})]}
            if t == 1 and choose:
                assert "next=" in _results(history)[-1]["text"] and "'통과'" in _results(history)[-1]["text"]
            seen["review"] += 1
            nxt = "고쳐" if seen["review"] <= rounds else "통과"
            return {"calls": [("finish", {"outcome": "done", "text": f"review {seen['review']}: {nxt}",
                                          **({"next": nxt} if choose else {})})]}
        return {"calls": [("finish", {"outcome": "done", "text": f"published ({goal.splitlines()[-1]})"})]}
    return policy


def test_a_flow_goes_where_each_blocks_model_chooses(tmp_path, ks):
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    crew = _crew(tmp_path, ks, review_policy(rounds=1))
    run = crew.team.begin("a post about otters", {}, flow=REVIEW)
    C.mark(crew.ws, run)
    asyncio.run(_drive(crew, run))
    t, g = crew.team, crew.g
    root = g.node(t.root(run))["attrs"]
    assert [(x["step"], x.get("next")) for x in root["flow_path"]] == [
        ("write", "REVIEW"), ("review", "고쳐"), ("write", "REVIEW"), ("review", "통과"), ("publish", None)]
    assert root["flow_end"] == "end"
    second = g.node(root["flow_path"][2]["agent"])
    assert second["content"].startswith("write a draft") and "previous step 'REVIEW' returned (done)" in second["content"]
    review = g.node(root["flow_path"][1]["agent"])
    assert {n["content"] for n, _ in t.held(review["id"])} == {"draft v1"}  # the notes came along
    assert review["attrs"]["model"] == "claude-haiku-5-5" and review["attrs"]["variant"] == "REVIEW"
    res = t.result(run)
    assert res["attrs"]["outcome"] == "done"
    assert res["content"].startswith("Path: WRITE → REVIEW → WRITE → REVIEW → PUBLISH") and "published" in res["content"]
    assert g.node(run)["attrs"]["phase"] == "done"


def test_a_loop_stops_at_its_visits_and_a_missing_choice_ends_it(tmp_path, ks):
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    crew = _crew(tmp_path, ks, review_policy(rounds=99))
    run = crew.team.begin("x", {}, flow={**REVIEW, "max_visits": 2})
    C.mark(crew.ws, run)
    asyncio.run(_drive(crew, run))
    res = crew.team.result(run)
    assert res["attrs"]["outcome"] == "partial" and "Stopped: 'WRITE' would run more than 2 times" in res["content"]
    # a plain-text answer that names one arrow chooses it; one that names none ends the flow
    tmp2 = tmp_path / "b"
    tmp2.mkdir()
    crew = _crew(tmp2, ks, lambda agent, h, s: {"text": "all fine, 통과" if agent["goal"].startswith("review")
                                                 else "done"})
    run = crew.team.begin("x", {}, flow=REVIEW)
    C.mark(crew.ws, run)
    asyncio.run(_drive(crew, run))
    path = crew.g.node(crew.team.root(run))["attrs"]["flow_path"]
    assert [x["step"] for x in path] == ["write", "review", "publish"]


# ── a block in a RefHandbook session (flows: handbook; docs/agents.md) ──

def test_a_blocks_handbook_is_true_or_the_session_to_go_on_from_with_the_users_words():
    from refhandbook.agents import flows

    one = lambda hb: flows.check({"steps": [block("a", "answer", handbook=hb)]})["steps"][0]  # noqa: E731
    assert "handbook" not in one(None) and "handbook" not in one(False) and one(True)["handbook"] == {}
    said = one({"session": " S12-ab34cd ", "said": " 안녕 " + "x" * 3000})["handbook"]
    assert said["session"] == "S12-ab34cd" and said["said"].startswith("안녕 x") and len(said["said"]) == flows.MAX_SAID
    assert flows.check(flows.check({"steps": [block("a", "answer", handbook={"session": "S1-abcdef"})]}))["steps"][0]["handbook"] \
        == {"session": "S1-abcdef"}  # what is kept checks the same again
    for bad in ({"session": "nope"}, {"who": "me"}, "yes", 3):
        with pytest.raises(TeamError, match="handbook"):
            one(bad)


def test_the_handbook_tools_are_said_as_every_provider_takes_them():
    """The server's own functions and argument models (mcp's func_metadata), each argument with a type: Gemini's subset
    has no anyOf, so one of several types is said as the first."""
    tools = C.handbook_tools()
    assert set(tools) == set(C.HB_TOOLS) and not set(tools) & {t.name for t in C.TOOLS}
    for name, (_, _, spec) in tools.items():
        g = P.gemini_schema(spec.schema)
        assert spec.schema["type"] == "object" and "$defs" not in spec.schema, name
        assert g["type"] == "OBJECT" and all("type" in v for v in g["properties"].values()), (name, g)
    assert P.gemini_schema(tools["push"][2].schema)["properties"]["text"]["type"] == "STRING"


def _names_missing(s, at=()):
    """Where a schema's `required` names an argument its `properties` do not have, at every depth."""
    if isinstance(s, list):
        return [m for i, x in enumerate(s) for m in _names_missing(x, (*at, i))]
    if not isinstance(s, dict):
        return []
    here = [(at, r) for r in s.get("required") or [] if r not in (s.get("properties") or {})]
    return here + [m for k, v in s.items() for m in _names_missing(v, (*at, k))]


def test_every_tool_requires_only_arguments_it_has_as_each_provider_is_sent_it():
    """Gemini refuses a request whose tool requires an argument it does not declare (400 "required[0]: property is not
    defined"); _plain once dropped entry_node's argument `title` as if it were the keyword, and every chat turn on a
    Gemini key with the handbook failed at its first call (run:699972cf, 2026-12-30)."""
    specs = [*C.TOOLS, *(spec for _, _, spec in C.handbook_tools().values())]
    bad = [(t.name, m) for t in specs for m in [*_names_missing(t.schema), *_names_missing(P.gemini_schema(t.schema))]]
    assert not bad, bad
    assert "title" in C.handbook_tools()["entry_node"][2].schema["properties"]


def test_a_block_that_opens_a_handbook_session_works_in_it_and_the_next_turn_goes_on_from_it(tmp_path, ks):
    """The runner opens the block's session at its first brief as start does (no review seats), gives its agent the
    handbook's tools with the session filled in, ends the session when the agent ends, and keeps it on the run: a run that
    names it goes on in the same conversation (the site's chat, docs/inference.md §6)."""
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    seen = {"briefs": [], "results": [], "tools": []}

    def policy(agent, history, system):
        t = _turns(history)
        if t == 0:
            seen["briefs"].append(history[0]["text"])
            return {"calls": [("push", {"text": "look at the otters again"}), ("query", {"q": "SELECT count(*) AS n FROM nodes"})]}
        seen["results"].append(_results(history)[-2:])
        return {"calls": [("finish", {"outcome": "done", "text": "answered"})]}

    class Seeing(P.Fake):
        async def step(self, http, key, model, system, tools, history, opts):  # noqa: ANN001
            seen["tools"].append({x.name for x in tools})
            return await super().step(http, key, model, system, tools, history, opts)

    fake = Seeing(policy)
    crew = _crew(tmp_path, ks, policy, adapter_for=lambda k: fake)
    run = _flow_run(crew, {"steps": [block("answer", "answer the last message", handbook={"said": "오소리 이야기"})]})
    asyncio.run(_drive(crew, run))
    g = crew.g
    sid = g.node(run)["attrs"]["session"]
    agent = g.node(g.node(crew.team.root(run))["attrs"]["flow_path"][0]["agent"])["attrs"]
    brief = seen["briefs"][0]
    assert agent["hb_session"] == sid and agent["hb_ended"].startswith(f"ENDED {sid}")
    assert f"session {sid}" in brief and f"SESSION {sid}" in brief and "오소리 이야기" in brief and "REVIEW:" not in brief
    assert "start opens a session" in brief  # the server's orders (instructions.py)
    assert {"pop", "ack", "push", "add", "query"} <= seen["tools"][0] and not seen["tools"][0] & {"start", "end", "delete_node"}
    pushed, read = seen["results"][0]
    assert not pushed["error"] and not read["error"] and "n" in read["text"], seen["results"]
    assert crew.team.result(run)["content"].endswith("answered")
    # the next turn names the session: it goes on in the same conversation, in a new session
    run2 = crew.team.begin("x", {}, flow={"steps": [block("answer", "answer the last message",
                                                          handbook={"session": sid, "said": "또 오소리"})]})
    C.mark(crew.ws, run2)
    crew.http = None
    asyncio.run(_drive(crew, run2))
    sid2 = g.node(run2)["attrs"]["session"]
    assert sid2 != sid and f"({sid} is over: this conversation goes on in {sid2})" in seen["briefs"][1]



# ── pictures and a chat's answer as it is written (docs/agents.md "A chat's block") ──

PIC = P.Picture("image/png", "iVBORw0KGgo=", "/work/chat/c1/cat.png")


def test_a_picture_goes_to_each_provider_where_it_takes_one():
    """Claude: an image block, in a user turn and inside a tool_result; Gemini: inlineData after the function responses;
    OpenAI (both formats): a user message after the tool outputs. With no picture, what is sent is as before."""
    call = P.ToolCall("t1", "read", {"path": "cat.png"})
    a = P.Anthropic()
    u = a.user("보아라", [PIC])[0]["content"]
    assert u[0] == {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": PIC.data}} and u[1] == {"type": "text", "text": "보아라"}
    r = a.results([(call, "cat.png: a picture", False)], None, {"t1": [PIC]})[0]["content"][0]
    assert r["type"] == "tool_result" and r["content"][0] == {"type": "text", "text": "cat.png: a picture"} and r["content"][1]["type"] == "image"
    assert a.results([(call, "x", False)])[0]["content"][0]["content"] == "x"
    g = P.Gemini()
    parts = g.results([(call, "x", False)], "mail", {"t1": [PIC]})[0]["parts"]
    assert "functionResponse" in parts[0] and parts[2] == {"inlineData": {"mimeType": "image/png", "data": PIC.data}} and parts[-1] == {"text": "mail"}
    assert g.user("보아라", [PIC])[0]["parts"][0] == {"inlineData": {"mimeType": "image/png", "data": PIC.data}}
    out = P.OpenAI().results([(call, "x", False)], None, {"t1": [PIC]})
    assert out[0]["type"] == "function_call_output" and out[1]["role"] == "user"
    assert out[1]["content"][0] == {"type": "input_image", "image_url": f"data:image/png;base64,{PIC.data}"}
    out = P.OpenAIChat().results([(call, "x", False)], None, {"t1": [PIC]})
    assert out[0]["role"] == "tool" and out[1]["content"][0] == {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{PIC.data}"}}
    assert P.OpenAIChat().user("hi") == [{"role": "user", "content": "hi"}] and len(P.OpenAI().results([(call, "x", False)])) == 1


def _stream(*events, done=False):
    from refhandbook.agents.http import Response

    lines = [x for ev in events for x in (f"event: {ev.get('type', 'chunk')}", "data: " + json.dumps(ev, ensure_ascii=False), "")]
    return Response(200, {}, "\n".join([*lines, *(["data: [DONE]"] if done else [])]).encode())


def _heard(adapter, r):
    heard = []
    live = P._Live(heard.append)
    for line in r.text.splitlines():
        adapter._heard(live, line)
    return heard


def test_a_streamed_turn_is_what_its_provider_gives_whole_and_the_reply_is_heard_as_it_is_written():
    """Each format's stream rebuilt into the answer step() reads (thinking and its signature kept, tool arguments
    parsed, usage), and what the user would be shown heard on the way: the text, then the reply tool's text."""
    a = P.Anthropic()
    r = _stream({"type": "message_start", "message": {"id": "m", "role": "assistant", "content": [], "usage": {"input_tokens": 9}}},
                {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": ""}},
                {"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "hm"}},
                {"type": "content_block_delta", "index": 0, "delta": {"type": "signature_delta", "signature": "sig"}},
                {"type": "content_block_stop", "index": 0},
                {"type": "content_block_start", "index": 1, "content_block": {"type": "tool_use", "id": "tu1", "name": "reply", "input": {}}},
                {"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": '{"text": "안'}},
                {"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": '녕\\n하세요"}'}},
                {"type": "content_block_stop", "index": 1},
                {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 5}},
                {"type": "message_stop"})
    d = a._streamed(r)
    assert d["content"] == [{"type": "thinking", "thinking": "hm", "signature": "sig"},
                            {"type": "tool_use", "id": "tu1", "name": "reply", "input": {"text": "안녕\n하세요"}}]
    assert d["stop_reason"] == "tool_use" and d["usage"] == {"input_tokens": 9, "output_tokens": 5}
    assert _heard(a, r) == ["안", "안녕\n하세요"]
    g = P.Gemini()
    r = _stream({"candidates": [{"content": {"role": "model", "parts": [{"text": "생각", "thought": True}]}}]},
                {"candidates": [{"content": {"parts": [{"text": "안"}]}}]},
                {"candidates": [{"content": {"parts": [{"text": "녕"}]}}]},
                {"candidates": [{"content": {"parts": [{"functionCall": {"name": "reply", "args": {"text": "안녕!"}}, "thoughtSignature": "s1"}]},
                                 "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 3, "candidatesTokenCount": 2}})
    d = g._streamed(r)
    assert d["candidates"][0]["content"]["parts"] == [{"text": "생각", "thought": True}, {"text": "안녕"},
                                                      {"functionCall": {"name": "reply", "args": {"text": "안녕!"}}, "thoughtSignature": "s1"}]
    assert d["candidates"][0]["finishReason"] == "STOP" and d["usageMetadata"]["promptTokenCount"] == 3
    assert _heard(g, r) == ["안", "안녕", "안녕!"]
    # a picture model's answer (local-inference H13, T118): the text before the picture one part with its signature,
    # whether the signature came with its first chunk or alone after it; the picture's own; a later text without one
    pic = {"inlineData": {"mimeType": "image/png", "data": "iVBO"}, "thoughtSignature": "B"}
    for first in ([{"text": "노을", "thoughtSignature": "A"}, {"text": "을 그렸어요"}],
                  [{"text": "노을"}, {"text": "을 그렸어요"}, {"text": "", "thoughtSignature": "A"}]):
        r = _stream(*({"candidates": [{"content": {"parts": [x]}}]} for x in
                      [{"text": "구도", "thought": True}, {"text": "를 잡는다", "thought": True}, *first, pic, {"text": " 더"}, {"text": " 필요해요?"}]))
        assert g._streamed(r)["candidates"][0]["content"]["parts"] == [
            {"text": "구도를 잡는다", "thought": True}, {"text": "노을을 그렸어요", "thoughtSignature": "A"}, pic, {"text": " 더 필요해요?"}], first
    # two signatures are two parts: each goes back on its own
    r = _stream(*({"candidates": [{"content": {"parts": [x]}}]} for x in [{"text": "a", "thoughtSignature": "A"}, {"text": "b", "thoughtSignature": "C"}]))
    assert g._streamed(r)["candidates"][0]["content"]["parts"] == [{"text": "a", "thoughtSignature": "A"}, {"text": "b", "thoughtSignature": "C"}]
    oc = P.OpenAIChat()
    r = _stream({"choices": [{"delta": {"role": "assistant", "content": "He"}}]}, {"choices": [{"delta": {"content": "llo"}}]},
                {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1", "function": {"name": "reply", "arguments": '{"te'}}]}}]},
                {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": 'xt": "Hi"}'}}]}, "finish_reason": "tool_calls"}]},
                {"choices": [], "usage": {"prompt_tokens": 4, "completion_tokens": 3}}, done=True)
    d = oc._streamed(r)
    assert d["choices"][0] == {"message": {"content": "Hello", "tool_calls": [{"id": "c1", "type": "function",
                                                                               "function": {"name": "reply", "arguments": '{"text": "Hi"}'}}]},
                               "finish_reason": "tool_calls"} and d["usage"]["completion_tokens"] == 3
    assert _heard(oc, r) == ["He", "Hello", "Hi"]
    o = P.OpenAI()
    whole = {"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": "A"}]}], "usage": {}}
    r = _stream({"type": "response.output_item.added", "output_index": 1, "item": {"type": "function_call", "name": "reply"}},
                {"type": "response.output_text.delta", "output_index": 0, "delta": "A"},
                {"type": "response.function_call_arguments.delta", "output_index": 1, "delta": '{"text": "B'},
                {"type": "response.completed", "response": whole})
    assert o._streamed(r) == whole and _heard(o, r) == ["A", "B"]
    with pytest.raises(P.StreamBroken):
        o._streamed(_stream({"type": "response.output_text.delta", "delta": "A"}))



def test_the_http_client_hears_a_stream_line_by_line_and_keeps_the_whole():
    import http.server

    from refhandbook.agents.http import Client

    class Events(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            self.rfile.read(int(self.headers.get("content-length") or 0))
            self.send_response(200 if self.path == "/s" else 429)
            self.send_header("content-type", "text/event-stream")
            self.end_headers()
            for x in ('data: {"a": 1}', "", 'data: {"a": 2}', ""):
                self.wfile.write((x + "\n").encode())
                self.wfile.flush()

        def log_message(self, *a):  # noqa: ANN002
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Events)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    heard = []

    async def go():
        async with Client(timeout=5, direct=True) as c:
            return await c.stream(base + "/s", json={}, line=heard.append), await c.stream(base + "/busy", json={}, line=heard.append)

    try:
        ok, busy = asyncio.run(go())
    finally:
        srv.shutdown()
    assert heard == ['data: {"a": 1}', "", 'data: {"a": 2}', ""] and ok.status_code == 200 and ok.text.count("data:") == 2
    assert busy.status_code == 429 and busy.text.count("data:") == 2  # another status: whole, nothing heard


def test_a_stream_that_breaks_is_asked_again_whole_and_what_was_shown_of_it_is_taken_back():
    class Once(P.Anthropic):
        async def _step(self, http, key, model, system, tools, history, opts, live):  # noqa: ANN001
            if live is not None:
                live.add_text("half")
                raise P.StreamBroken("cut")
            return P.Step([], "whole", [], {}, "end")

    heard = []
    step = asyncio.run(Once().step(None, "", "m", "", [], [], P.Options(live=heard.append)))
    assert step.text == "whole" and heard == ["half", ""]


def test_a_chat_block_sees_its_pictures_reads_one_and_its_reply_is_the_answer_shown_as_it_is_written(tmp_path, ks):
    """flows: reply offers the block the reply tool and streams its turns (live); pictures are shown with its brief; read
    hands a picture file as a picture; finish with no text hands in the reply; the run's tree says live, reply, doing."""
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    seen = {"tools": [], "live": []}

    def policy(agent, history, system):
        t = _turns(history)
        if t == 0:
            seen["brief"] = history[0]
            return {"text": "보는 중", "calls": [("read", {"path": "/work/chat/c1/dog.jpg"}), ("reply", {"text": "고양이와 개"})]}
        seen["results"] = _results(history)
        return {"calls": [("finish", {"outcome": "done", "text": ""})]}

    class Seeing(P.Fake):
        async def step(self, http, key, model, system, tools, history, opts):  # noqa: ANN001
            seen["tools"].append({x.name for x in tools})
            got = await super().step(http, key, model, system, tools, history, opts)
            seen["live"].append(opts.live is not None)
            return got

    fake = Seeing(policy)
    crew = _crew(tmp_path, ks, policy, adapter_for=lambda k: fake)
    (crew.ws.work / "chat" / "c1").mkdir(parents=True)
    (crew.ws.work / "chat" / "c1" / "cat.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")
    (crew.ws.work / "chat" / "c1" / "dog.jpg").write_bytes(b"\xff\xd8\xff fake")
    run = _flow_run(crew, {"steps": [block("answer", "answer the last message", reply=True, pictures=["/work/chat/c1/cat.png"])]})
    asyncio.run(_drive(crew, run))
    g = crew.g
    aid = g.node(crew.team.root(run))["attrs"]["flow_path"][0]["agent"]
    a = g.node(aid)["attrs"]
    assert seen["brief"]["pictures"] == ["/work/chat/c1/cat.png"]
    read = next(x for x in seen["results"] if x["name"] == "read")
    assert read["pictures"] == ["/work/chat/c1/dog.jpg"] and not read["error"] and "image/jpeg" in read["text"]
    assert "reply" in seen["tools"][0] and seen["live"] == [True, True]
    assert a["reply"] == "고양이와 개" and crew.team.result(run)["content"].endswith("고양이와 개")

    node = next(x for x in crew.team.tree(run)[0]["children"] if x["id"] == aid)
    assert node["reply"] == "고양이와 개" and "live" in node and "doing" in node
    # a block that is no chat's is offered no reply tool, and is not streamed
    with pytest.raises(TeamError):
        flows.check({"steps": [block("answer", "x", pictures=["/etc/passwd"])]}, None)


def test_a_chat_blocks_brief_says_its_steps_first_and_what_it_may_look_up_last(tmp_path, ks):
    """local-inference U65: a chat's block reads what to do, in order (reply, the open session's item, finish), before the
    app's words and the conversation; the handbook's orders and what start showed come last, as what to look up, and say
    that start is done for it."""
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    seen = {}

    def policy(agent, history, system):
        if _turns(history) == 0:
            seen["brief"] = history[0]["text"]
        return {"calls": [("reply", {"text": "네"}), ("finish", {"outcome": "done", "text": ""})]}

    crew = _crew(tmp_path, ks, policy)
    run = _flow_run(crew, {"steps": [block("answer", "answer in the language of the message", reply=True,
                                           handbook={"said": "오소리 이야기"})]}, goal="<user>오소리?</user>")
    asyncio.run(_drive(crew, run))
    b, sid = seen["brief"], crew.g.node(run)["attrs"]["session"]
    at = {k: b.index(k) for k in ("1. Call reply", f"2. Your RefHandbook session {sid} is already open", "3. Call finish",
                                  "answer in the language of the message", "<user>오소리?</user>", "start opens a session",
                                  f"SESSION {sid}", "IN HAND (taken for you")}
    assert list(at) == sorted(at, key=at.get), at
    assert b.startswith("You answer one turn of the user's chat") and "is done for you" in b
    # without a session, two steps
    seen.clear()
    run2 = _flow_run(crew, {"steps": [block("answer", "answer", reply=True)]})
    asyncio.run(_drive(crew, run2))
    assert "2. Call finish" in seen["brief"] and "RefHandbook session" not in seen["brief"]


def _at(body, path):
    for k in path:
        if not isinstance(body, dict) or k not in body:
            return None
        body = body[k]
    return body


class ThoughtsRefused:
    """A model that refuses to be asked for its thinking (a 400 that names the field, as `says`); records every body."""

    def __init__(self, adapter, says):
        self.adapter, self.says, self.bodies = adapter, says, []

    async def post(self, url, json, headers):  # noqa: A002 — the request body
        import copy
        import json as jsonlib

        from refhandbook.agents.http import Response

        self.bodies.append(copy.deepcopy(json))
        if _at(json, self.adapter.thoughts_path) is not None:
            return Response(400, {}, jsonlib.dumps({"error": {"message": self.says}}).encode())
        return Response(200, {}, jsonlib.dumps(_ok(self.adapter)).encode())


def test_each_provider_is_asked_to_show_its_thinking_and_one_that_refuses_is_not_asked_again():
    """Options.think: Claude adaptive thinking with its summary shown, OpenAI a summary of its reasoning, Gemini its
    thought summaries (an OpenAI-compatible server sends what it sends: nothing is asked); a 400 naming the field drops
    it, for that model from now on. Not asked for, nothing is added."""
    asked = {"anthropic": {"type": "adaptive", "display": "summarized"}, "openai": "auto", "gemini": True}
    says = {"anthropic": "thinking.type: Input tag 'adaptive' does not match any of the expected tags: 'disabled', 'enabled'",
            "openai": "Unsupported parameter: 'reasoning.summary' is not supported with this model.",
            "gemini": 'Invalid JSON payload received. Unknown name "includeThoughts" at \'generation_config.thinking_config\''}
    for a in (P.Anthropic(), P.OpenAI(), P.Gemini()):
        http = ThoughtsRefused(a, says[a.name])
        think = P.Options(think=True)
        step = asyncio.run(a.step(http, "", "m", "sys", [], a.user("hi"), think))
        assert [_at(b, a.thoughts_path) for b in http.bodies] == [asked[a.name], None], a.name
        assert step.stop in ("end_turn", "completed", "STOP"), a.name
        asyncio.run(a.step(http, "", "m", "sys", [], a.user("hi"), think))
        assert len(http.bodies) == 3 and _at(http.bodies[2], a.thoughts_path) is None  # not asked again
        asyncio.run(a.step(http, "", "m2", "sys", [], a.user("hi"), P.Options()))
        assert _at(http.bodies[3], a.thoughts_path) is None  # not asked for
    assert not P.OpenAIChat().thoughts_path


def test_what_a_provider_shows_of_its_thinking_is_the_steps_and_is_heard_as_it_comes():
    """Step.thinking from an answer whole: Claude's thinking blocks, OpenAI's reasoning summary, Gemini's thought parts,
    an OpenAI-compatible server's reasoning_content; streamed, each heard as it is written, apart from the text."""
    import json as jsonlib

    from refhandbook.agents.http import Response

    whole = {"anthropic": {"content": [{"type": "thinking", "thinking": "생각", "signature": "s"}, {"type": "text", "text": "ok"}],
                           "usage": {}, "stop_reason": "end_turn"},
             "openai": {"output": [{"type": "reasoning", "id": "r1", "summary": [{"type": "summary_text", "text": "생각"}]},
                                   {"type": "message", "content": [{"type": "output_text", "text": "ok"}]}],
                        "usage": {}, "status": "completed"},
             "gemini": {"candidates": [{"content": {"role": "model", "parts": [{"text": "생각", "thought": True}, {"text": "ok"}]},
                                        "finishReason": "STOP"}]},
             "openai-chat": {"choices": [{"message": {"role": "assistant", "content": "ok", "reasoning_content": "생각"},
                                          "finish_reason": "stop"}]}}

    class Whole:
        def __init__(self, name):
            self.name = name

        async def post(self, url, json, headers):  # noqa: A002
            return Response(200, {}, jsonlib.dumps(whole[self.name]).encode())

    for a in (P.Anthropic(), P.OpenAI(), P.Gemini(), P.OpenAIChat()):
        step = asyncio.run(a.step(Whole(a.name), "", "m", "sys", [], a.user("hi"), P.Options(think=True)))
        assert step.thinking == "생각" and step.text == "ok", a.name
    streams = {
        "anthropic": _stream({"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": ""}},
                             {"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "생"}},
                             {"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "각"}},
                             {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}},
                             {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": "ok"}}),
        "openai": _stream({"type": "response.reasoning_summary_text.delta", "delta": "생"},
                          {"type": "response.reasoning_summary_part.added", "summary_index": 1},
                          {"type": "response.reasoning_summary_text.delta", "delta": "각"},
                          {"type": "response.output_text.delta", "delta": "ok"}),
        "gemini": _stream({"candidates": [{"content": {"parts": [{"text": "생", "thought": True}]}}]},
                          {"candidates": [{"content": {"parts": [{"text": "각", "thought": True}]}}]},
                          {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}),
        "openai-chat": _stream({"choices": [{"delta": {"reasoning_content": "생"}}]}, {"choices": [{"delta": {"reasoning_content": "각"}}]},
                               {"choices": [{"delta": {"content": "ok"}}]}, done=True),
    }
    for a in (P.Anthropic(), P.OpenAI(), P.Gemini(), P.OpenAIChat()):
        heard, thought = [], []
        live = P._Live(heard.append, thought.append)
        for line in streams[a.name].text.splitlines():
            a._heard(live, line)
        assert heard == ["ok"], a.name
        assert thought == (["생", "생\n\n", "생\n\n각"] if a.name == "openai" else ["생", "생각"]), a.name


def test_a_chat_blocks_command_that_runs_long_is_handed_back_as_a_job_it_waits_on_again(tmp_path, ks, monkeypatch):
    """local-inference T104, U69: a chat's answer waits its grant's sh_wait on a command (the chat's [values] wait), not its
    ten-hour bound; the job goes on and sh(job=…) waits on it again; a job of another run is not its to read."""
    monkeypatch.setattr(C, "JOB_POLL", 0.05)
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    seen = []

    def policy(agent, history, system):
        t = _turns(history)
        if t == 0:
            return {"calls": [("sh", {"cmd": "lake build"})]}  # no runner here: it stays queued, as a long build runs on
        seen.append(_results(history)[-1]["text"])
        if t == 1:
            jid = re.search(r"job:\w+", seen[-1]).group(0)
            return {"calls": [("sh", {"job": jid, "wait": 0.2})]}
        if t == 2:
            return {"calls": [("sh", {"job": "job:elsewhere"}), ("sh", {})]}
        seen.append(_results(history)[-2]["text"])
        return {"calls": [("reply", {"text": "돌고 있어요"}), ("finish", {"outcome": "done", "text": ""})]}

    crew = _crew(tmp_path, ks, policy)
    run = _flow_run(crew, {"steps": [block("answer", "answer", reply=True)]}, {"sh_wait": 0.3})
    began = time.monotonic()
    asyncio.run(_drive(crew, run))
    assert time.monotonic() - began < 10
    assert seen[0].startswith("still queued: job:") and 'sh(job="job:' in seen[0], seen
    assert seen[1].startswith("still queued: job:") and re.search(r"job:\w+", seen[0]).group(0) in seen[1]
    assert "no job" in seen[3] or "not a job of this run" in seen[3], seen
    assert "a cmd to run" in seen[2], seen


def test_a_chat_block_that_has_not_replied_by_its_reply_by_is_asked_for_its_answer_and_by_nothing_else(tmp_path, ks):
    """local-inference U66, U69: from the turn its block's reply_by names (the person's value), a chat's block with no
    reply is told every turn to reply now; once it has replied, it is not; with none named, never."""
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    n = 3

    def runs(reply):
        told = []

        def policy(agent, history, system):
            t = _turns(history)
            if t:
                told.append("You have not replied yet" in (history[-1].get("text") or ""))
            if t < n + 2:
                return {"calls": [("ls", {"path": "."})]}
            if t == n + 2:
                return {"calls": [("reply", {"text": "여기까지 찾았어요"})]}
            if t == n + 3:
                return {"calls": [("ls", {"path": "."})]}
            return {"calls": [("finish", {"outcome": "done", "text": ""})]}

        d = tmp_path / str(len(reply))
        d.mkdir()
        crew = _crew(d, ks, policy)
        asyncio.run(_drive(crew, _flow_run(crew, {"steps": [block("answer", "answer", reply=reply)]})))
        return told

    assert runs({"reply_by": n}) == [False] * (n - 1) + [True] * 3 + [False, False]
    assert runs({}) == [False] * (n + 4)


def test_a_chat_block_that_replied_goes_on_with_its_work_until_it_finishes_it(tmp_path, ks):
    """local-inference U69, T115: after its reply a chat's block has its grant's turns for the rest of its work; the runner
    ends none of it of its own accord."""
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    calls = []

    def policy(agent, history, system):
        t = _turns(history)
        calls.append(t)
        if t == 0:
            return {"calls": [("reply", {"text": "답은 42"})]}
        if t < 20:
            return {"calls": [("ls", {"path": "."})]}  # the work the reply said would follow
        return {"calls": [("finish", {"outcome": "done", "text": ""})]}

    crew = _crew(tmp_path, ks, policy)
    run = _flow_run(crew, {"steps": [block("answer", "answer", reply=True)]}, {"max_steps": 40})
    asyncio.run(_drive(crew, run))
    res = crew.team.result(run)
    assert len(calls) == 21, calls
    assert crew.g.node(run)["attrs"]["phase"] == "done" and res["attrs"]["outcome"] == "done" and res["content"].endswith("답은 42")


def test_a_chat_blocks_next_turn_goes_on_in_its_session_beside_it_and_the_last_to_end_ends_it(tmp_path, ks, monkeypatch):
    """local-inference T109, T115: the next turn of a conversation may be sent once the block before has replied, while it
    still works; the new turn's block goes on in the same session, the block before goes on with its work to its finish,
    and the session is ended by whichever of them ends last, never under the other."""
    monkeypatch.setattr(C, "JOB_POLL", 0.02)
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    seen = {"briefs": [], "first": 0}

    def policy(agent, history, system):
        t = _turns(history)
        if "둘째" in history[0]["text"]:
            seen["briefs"].append(history[0]["text"])
            return {"calls": [("reply", {"text": "둘째 답"}), ("finish", {"outcome": "done", "text": ""})]}
        seen["first"] += 1
        if t == 0:
            return {"calls": [("reply", {"text": "첫 답"})]}
        if t < 6:
            return {"calls": [("sh", {"cmd": "lake build", "wait": 0.2})]}  # no runner here: it stays queued
        return {"calls": [("finish", {"outcome": "done", "text": ""})]}

    crew = _crew(tmp_path, ks, policy)
    run1 = _flow_run(crew, {"steps": [block("answer", "answer 첫째", reply=True, handbook={"said": "첫 말"})]}, {"max_steps": 40})
    g = crew.g

    async def both():
        run2 = None
        try:
            for _ in range(900):
                await crew.tick()
                blocks = g.node(crew.team.root(run1))["attrs"].get("flow_path") if crew.team.root(run1) else None
                a1 = g.node(blocks[0]["agent"])["attrs"] if blocks and "agent" in blocks[0] else {}
                if run2 is None and a1.get("reply") and a1.get("hb_session"):
                    run2 = crew.team.begin("x", {}, flow={"steps": [block("answer", "answer 둘째", reply=True,
                                                                          handbook={"session": a1["hb_session"], "said": "둘째 말"})]})
                    C.mark(crew.ws, run2)
                if run2 and all(g.node(r)["state"] == "closed" for r in (run1, run2)) and not crew.tasks:
                    return run2
                await asyncio.sleep(0.01)
            raise AssertionError(f"runs did not close: {crew.team.tree(run1)}")
        finally:
            await asyncio.gather(*crew.tasks.values(), return_exceptions=True)
            await crew.http.aclose()

    run2 = asyncio.run(both())
    a1 = g.node(g.node(crew.team.root(run1))["attrs"]["flow_path"][0]["agent"])["attrs"]
    a2 = g.node(g.node(crew.team.root(run2))["attrs"]["flow_path"][0]["agent"])["attrs"]
    sid = a1["hb_session"]
    assert a2["hb_session"] == sid and f"SESSION {sid} (resumed)" in seen["briefs"][0], seen["briefs"]
    assert seen["first"] == 7, seen  # the block before did all of its work
    assert a2["hb_ended"].startswith("left open") and a1["hb_ended"].startswith(f"ENDED {sid}"), (a1.get("hb_ended"), a2.get("hb_ended"))
    assert crew.team.result(run1)["content"].endswith("첫 답") and crew.team.result(run2)["content"].endswith("둘째 답")


def test_an_agents_command_is_handed_back_within_its_bound_and_a_cancelled_run_stops_its_commands(tmp_path, ks, monkeypatch):
    """agent-providers U15 T19, T20, local-inference U69: any agent waits its grant's sh_wait (the person's, on the approval
    page) on a command it gives no wait, and what it asks for when it does; a run cancelled while its commands go on stops
    them."""
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    seen = []

    def policy(agent, history, system):
        t = _turns(history)
        if t == 0:
            return {"calls": [("sh", {"cmd": "lake build"})]}  # no runner here: it stays queued, as a long build runs on
        seen.append(_results(history)[-1]["text"])
        if t == 1:
            return {"calls": [("sh", {"job": re.search(r"job:\w+", seen[-1]).group(0), "wait": 0.3})]}
        return {"calls": [("ls", {"path": "."})]}

    crew = _crew(tmp_path, ks, policy)
    run = _start(crew, max_steps=40, sh_wait=0.2)

    async def drive():
        began = time.monotonic()
        try:
            for _ in range(600):
                await crew.tick()
                if len(seen) >= 2 and not g_cancel:
                    crew.team.request_cancel(run, "stopped by the user", by="user")
                    g_cancel.append(time.monotonic() - began)
                if crew.g.node(run)["state"] == "closed" and not crew.tasks:
                    return
                await asyncio.sleep(0.01)
            raise AssertionError(f"run did not close: {crew.team.tree(run)}")
        finally:
            await asyncio.gather(*crew.tasks.values(), return_exceptions=True)
            await crew.http.aclose()

    g_cancel = []
    asyncio.run(drive())
    jid = re.search(r"job:\w+", seen[0]).group(0)
    assert seen[0].startswith("still queued: job:") and seen[1].startswith(f"still queued: {jid}"), seen
    assert g_cancel and g_cancel[0] < 5, g_cancel
    assert crew.ws.job(jid)["state"] == "cancelled" and crew.g.node(run)["attrs"]["phase"] == "cancelled"


def test_a_chat_block_says_how_often_it_is_written_and_whether_it_shows_its_thinking(tmp_path, ks):
    """flows: reply is true or {every, thinking} (the chat's [values]); its agent is asked to show its thinking where
    thinking says, and the run's tree gives what it showed, step after step."""
    checked = flows.check({"steps": [block("a", "x", reply={"every": 0.5, "thinking": True})]})
    assert checked["steps"][0]["reply"] == {"every": 0.5, "thinking": True, "reply_by": 0}
    assert flows.check({"steps": [block("a", "x", reply=True)]})["steps"][0]["reply"] == {"every": 0.0, "thinking": False, "reply_by": 0}
    assert "reply" not in flows.check({"steps": [block("a", "x")]})["steps"][0]
    for bad in ({"every": -1}, {"every": "1"}, {"every": True}, {"every": float("inf")}, {"thinking": "yes"}, {"often": 1}, 3,
                {"reply_by": -1}, {"reply_by": 1.5}, {"reply_by": True}):
        with pytest.raises(TeamError):
            flows.check({"steps": [block("a", "x", reply=bad)]})
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    asked = []

    def policy(agent, history, system):
        if _turns(history) == 0:
            return {"thinking": "그림을 본다", "calls": [("reply", {"text": "개"})]}
        return {"thinking": "핸드북에 적는다", "calls": [("finish", {"outcome": "done", "text": ""})]}

    class Seeing(P.Fake):
        async def step(self, http, key, model, system, tools, history, opts):  # noqa: ANN001
            asked.append((opts.think, opts.thought is not None))
            return await super().step(http, key, model, system, tools, history, opts)

    fake = Seeing(policy)
    crew = _crew(tmp_path, ks, policy, adapter_for=lambda k: fake)
    run = _flow_run(crew, {"steps": [block("answer", "answer the last message", reply={"every": 0, "thinking": True})]})
    asyncio.run(_drive(crew, run))
    aid = crew.g.node(crew.team.root(run))["attrs"]["flow_path"][0]["agent"]
    node = next(x for x in crew.team.tree(run)[0]["children"] if x["id"] == aid)
    assert asked == [(True, True), (True, True)] and node["reply"] == "개"
    assert node["thinking"] == "그림을 본다\n\n핸드북에 적는다"
    # not asked: none is shown
    asked.clear()
    run = _flow_run(crew, {"steps": [block("answer", "answer the last message", reply=True)]})
    asyncio.run(_drive(crew, run))
    aid = crew.g.node(crew.team.root(run))["attrs"]["flow_path"][0]["agent"]
    node = next(x for x in crew.team.tree(run)[0]["children"] if x["id"] == aid)
    assert asked == [(False, True), (False, True)] and node["thinking"] == ""


# ── a flow's shape: who runs on what, whose tickets are whose, and that it ends ──

ROUND = {"steps": [block("plan", "plan the work", model="claude-fable-5-1"),
                   block("work", "do the work", team=True)],
         "edges": [{"from": "plan", "to": "work"}, {"from": "work", "to": "plan"}]}  # round and round: no end drawn


def round_policy(rounds, spawn=None, seen=None):
    """plan: goes on until it has run `rounds` times, then says the end; work: spawns, waits, reports."""
    seen = {} if seen is None else seen

    def policy(agent, history, system):
        goal, t = agent["goal"], _turns(history)
        if goal.startswith("plan"):
            if t == 0:
                seen["plan"] = seen.get("plan", 0) + 1
            nxt = {"next": "끝"} if seen["plan"] > rounds else {"next": "WORK"} if seen["plan"] > 1 else {}
            return {"calls": [("finish", {"outcome": "done", "text": f"plan {seen['plan']}", **nxt})]}
        if goal.startswith("do the work"):
            if t == 0 and spawn:
                return {"calls": [("spawn", spawn)]}
            if t == 1 and spawn:
                seen.setdefault("spawned", []).append(_results(history)[-1]["text"])
                return {"calls": [("wait", {})]}
            again = {"next": "PLAN"} if re.search(r"for the \d+[a-z]{2} time", str(history)) else {}
            return {"calls": [("finish", {"outcome": "done", "text": "worked", **again})]}
        return {"calls": [("finish", {"outcome": "done", "text": f"part: {goal}"})]}
    return policy


def _flow_run(crew, flow, grant=None, goal="x"):
    run = crew.team.begin(goal, grant or {}, flow=flow)
    C.mark(crew.ws, run)
    return run


def _helpers(crew, run):
    blocks = {x["agent"] for x in crew.g.node(crew.team.root(run))["attrs"]["flow_path"]}
    return [a for a in crew.team.agents(run) if a["attrs"].get("parent") in blocks]


def test_a_flow_drawn_with_no_end_is_ended_by_a_block_that_comes_round(tmp_path, ks):
    """The user's 'Research and Validate': every block has an arrow out, so no agent could end the run."""
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    crew = _crew(tmp_path, ks, round_policy(2, spawn={"mode": "fresh", "goal": "a part"}))
    run = _flow_run(crew, {**ROUND, "max_visits": 15})
    asyncio.run(_drive(crew, run))
    root = crew.g.node(crew.team.root(run))["attrs"]
    assert [x["step"] for x in root["flow_path"]] == ["plan", "work", "plan", "work", "plan"]
    assert root["flow_end"] == "end" and root["flow_path"][-1]["next"] == "끝"
    assert crew.team.result(run)["attrs"]["outcome"] == "done"
    first, again = (crew.g.node(root["flow_path"][i]["agent"])["attrs"]["choices"] for i in (0, 2))
    assert [c["label"] for c in first] == ["WORK"]  # not before it has been round once
    assert again == [{"label": "WORK", "to": "WORK"}, {"label": "끝", "to": ""}]


def test_an_arrow_may_lead_to_the_end(tmp_path, ks):
    f = flows.check({**ROUND, "edges": [*ROUND["edges"], {"from": "plan", "to": "", "label": "충분"}]}, {KEY})
    assert f["edges"][-1] == {"from": "plan", "to": "", "label": "충분"} and not flows.endless(f)
    assert flows.check({**ROUND, "edges": [{"from": "plan", "to": ""}]})["edges"][0]["label"] == "끝"
    assert flows.endless(flows.check(ROUND)) and not flows.endless(flows.check(REVIEW))
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")

    def policy(agent, history, system):
        return {"calls": [("finish", {"outcome": "done", "text": "enough already", "next": "충분"})]}

    crew = _crew(tmp_path, ks, policy)
    run = _flow_run(crew, f)
    asyncio.run(_drive(crew, run))
    root = crew.g.node(crew.team.root(run))["attrs"]
    assert [(x["step"], x["next"]) for x in root["flow_path"]] == [("plan", "충분")] and root["flow_end"] == "end"
    assert crew.team.result(run)["content"] == "enough already"


def test_a_block_out_of_turns_stops_the_flow_with_that_reason(tmp_path, ks):
    """A block that did not finish even in its last turn hands in what it had (partial) and the flow ends there with that
    reason: no block after it spends more, and the run ends with something, not failed with nothing (agent-providers
    T18: run:2d64514d failed at its last block, 13.75 USD and the blocks before it lost from the result)."""
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    crew = _crew(tmp_path, ks, lambda a, h, s: {"text": "planned two of three", "calls": [("recall", {"query": "x"})]})
    run = _flow_run(crew, ROUND, {"max_steps": 3})
    asyncio.run(_drive(crew, run))
    a, root = crew.g.node(run)["attrs"], crew.g.node(crew.team.root(run))["attrs"]
    res = crew.team.result(run)
    assert a["phase"] == "done" and res["attrs"]["outcome"] == "partial", (a, res)
    assert [x["step"] for x in root["flow_path"]] == ["plan"]
    assert root["flow_end"] == "'PLAN' partial: its 3 model turns are used up", root["flow_end"]
    assert "planned two of three" in res["content"] and "its 3 model turns are used up" in res["content"]


def test_helpers_never_take_a_blocks_ticket(tmp_path, ks):
    """d150ec72: helpers used up what the loop's blocks needed, and the conductor waited for a slot for good."""
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    seen = {}
    crew = _crew(tmp_path, ks, round_policy(99, spawn={"mode": "split", "parts": [{"goal": f"part {i}"} for i in range(3)]},
                                            seen=seen))
    run = _flow_run(crew, {**ROUND, "max_visits": 4}, {"max_agents": 2, "max_spawns": 5})
    asyncio.run(_drive(crew, run))
    root = crew.g.node(crew.team.root(run))["attrs"]
    assert len(root["flow_path"]) == 8 and "'PLAN' would run more than 4 times" in root["flow_end"]
    assert len(_helpers(crew, run)) == 5  # the user's number, all of it the helpers'
    assert "used up" in seen["spawned"][-1]
    assert crew.team.grant(run)["max_spawns"] == 5  # kept as set: starting the run again does not grow it


def test_a_flow_that_cannot_open_a_block_ends_and_says_why(tmp_path, ks):
    """A run approved before blocks had tickets of their own: with none left it ends, instead of waiting for good."""
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    crew = _crew(tmp_path, ks, round_policy(99))
    run = _flow_run(crew, {**ROUND, "max_visits": 4})
    g = crew.g
    for (nid,) in g.db.execute("SELECT id FROM k_nodes WHERE type = 'ticket' AND json_extract(attrs, '$.run') = ?", (run,)).fetchall():
        if int("".join(c for c in nid.rsplit(":", 1)[1] if c.isdigit())) >= 4 or not nid.rsplit(":", 1)[1].isdigit():
            g.delete_node(nid, actor="kernel")
    asyncio.run(_drive(crew, run))
    root = g.node(crew.team.root(run))["attrs"]
    assert [x["step"] for x in root["flow_path"]] == ["plan", "work", "plan"]
    assert "'WORK' could not start" in root["flow_end"] and "no ticket left" in root["flow_end"]
    assert crew.team.result(run)["attrs"]["outcome"] == "partial"


@pytest.mark.parametrize("helper,asks,got", [
    ({}, None, "claude-opus-5-5"),  # nothing said: the block's own model, not the first block's
    ({"helper_key": KEY, "helper_model": "claude-haiku-5-5"}, None, "claude-haiku-5-5"),
    ({"helper_model": "*"}, None, "claude-opus-5-5"),  # left to the agent: its own unless it names one
    ({"helper_model": "*"}, "claude-fable-5-1", "claude-fable-5-1"),
])
def test_a_team_blocks_helpers_run_on_the_model_its_block_says(tmp_path, ks, helper, asks, got):
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    flow = {"steps": [ROUND["steps"][0], {**ROUND["steps"][1], **helper}], "edges": [{"from": "plan", "to": "work"}]}
    crew = _crew(tmp_path, ks, round_policy(99, spawn={"mode": "fresh", "goal": "a part", **({"model": asks} if asks else {})}))
    run = _flow_run(crew, flow)
    asyncio.run(_drive(crew, run))
    assert [a["attrs"]["model"] for a in _helpers(crew, run)] == [got]
    work = crew.g.node(crew.g.node(crew.team.root(run))["attrs"]["flow_path"][1]["agent"])
    brief = C.Transcript(C.run_dir(crew.ws, run) / work["attrs"]["transcript"]).lines()[0]["entries"][0]["text"]
    assert ("claude-fable-5-1" in brief) == (helper.get("helper_model") == "*") and got in brief


def test_a_blocks_safety_is_checked_and_reaches_its_agent_and_the_helpers_under_it(tmp_path, ks):
    """flows: safety (U57): Gemini's thresholds by category, kept in the API's order; the block's agent and its helpers
    are asked with them, the conductor is not."""
    cats = P.GEMINI_SAFETY["categories"]
    for bad in ({"HARM_CATEGORY_X": "OFF"}, {cats[0]: "SOMETIMES"}, ["OFF"]):
        with pytest.raises(TeamError):
            flows.check({"steps": [block("work", "x", safety=bad)]}, None)
    kept = flows.check({"steps": [block("work", "x", safety={cats[3]: "BLOCK_ONLY_HIGH", cats[0]: "OFF"})]}, None)
    assert list(kept["steps"][0]["safety"].items()) == [(cats[0], "OFF"), (cats[3], "BLOCK_ONLY_HIGH")]
    assert "safety" not in flows.check({"steps": [block("work", "x", safety={})]}, None)["steps"][0]
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    asked = []

    class Asked(P.Fake):
        async def step(self, http, key, model, system, tools, history, opts):  # noqa: ANN001
            asked.append((opts.agent["goal"].split("\n")[0], opts.safety, opts.image))
            return await super().step(http, key, model, system, tools, history, opts)

    fake = Asked(round_policy(99, spawn={"mode": "fresh", "goal": "a part"}))
    crew = _crew(tmp_path, ks, None, adapter_for=lambda k: fake)
    image = {"aspect_ratio": "9:16", "image_size": "4K"}  # the pictures' settings go the same way (local-inference T117)
    run = _flow_run(crew, {"steps": [block("work", "do the work", team=True, safety={cats[1]: "BLOCK_LOW_AND_ABOVE"}, image=image)]})
    asyncio.run(_drive(crew, run))
    want = {cats[1]: "BLOCK_LOW_AND_ABOVE"}
    assert len(_helpers(crew, run)) == 1
    assert {g: (x, i) for g, x, i in asked if g in ("do the work", "a part")} == {"do the work": (want, image), "a part": (want, image)}
    assert all(x is None and i is None for g, x, i in asked if g not in ("do the work", "a part"))


def test_gemini_is_sent_the_image_settings_asked_and_leaves_them_out_for_a_model_that_refuses_them():
    """local-inference T117: the pictures' aspect ratio and size a block sets (flows: image, of providers.GEMINI_IMAGE) go as
    generationConfig.imageConfig; a model that refuses them (a text model: a 400 naming it) is sent the rest, and kept so."""
    import copy
    import json as jsonlib

    from refhandbook.agents.http import Response

    bodies = []

    class Http:
        async def post(self, url, json, headers):  # noqa: A002 — the request body
            bodies.append(copy.deepcopy(json))
            if "text-model" in url and "imageConfig" in json.get("generationConfig", {}):
                return Response(400, {}, jsonlib.dumps({"error": {"message": "Invalid JSON payload received. Unknown name "
                    "\"imageConfig\" at 'generation_config': Cannot find field."}}).encode())
            return Response(200, {}, jsonlib.dumps(_ok(P.Gemini())).encode())

    a = P.Gemini()
    want = {"aspect_ratio": "16:9", "image_size": "2K"}
    asyncio.run(a.step(Http(), "", "picture-model", "sys", [], a.user("hi"), P.Options(image=want)))
    assert bodies[0]["generationConfig"]["imageConfig"] == {"aspectRatio": "16:9", "imageSize": "2K"}
    step = asyncio.run(a.step(Http(), "", "text-model", "sys", [], a.user("hi"), P.Options(image=want)))
    assert step.text == "ok" and "imageConfig" in bodies[1]["generationConfig"] and "imageConfig" not in bodies[2].get("generationConfig", {})
    asyncio.run(a.step(Http(), "", "text-model", "sys", [], a.user("hi"), P.Options(image=want)))
    assert "imageConfig" not in bodies[3].get("generationConfig", {})  # kept for that model: no second 400
    asyncio.run(a.step(Http(), "", "picture-model", "sys", [], a.user("hi"), P.Options()))
    assert "imageConfig" not in bodies[4].get("generationConfig", {})  # none asked: the model's defaults
    # a block says them of GEMINI_IMAGE's values, and nothing else
    assert flows.check({"steps": [block("a", "x", image=want)]})["steps"][0]["image"] == want
    for bad in ({"aspect_ratio": "7:5"}, {"image_size": "2k"}, {"size": "2K"}, "2K"):
        with pytest.raises(TeamError):
            flows.check({"steps": [block("a", "x", image=bad)]})


def test_gemini_is_sent_the_safety_asked_and_leaves_out_a_category_its_model_refuses():
    import copy
    import json as jsonlib

    from refhandbook.agents.http import Response

    cats = P.GEMINI_SAFETY["categories"]
    bodies = []

    class Http:
        async def post(self, url, json, headers):  # noqa: A002 — the request body
            bodies.append(copy.deepcopy(json))
            sent = [x["category"] for x in json.get("safetySettings", [])]
            if "HARM_CATEGORY_JAILBREAK" in sent:
                i = sent.index("HARM_CATEGORY_JAILBREAK")
                return Response(400, {}, jsonlib.dumps({"error": {"message": f"Invalid value at 'safety_settings[{i}].category' "
                    "(type.googleapis.com/google.ai.generativelanguage.v1beta.HarmCategory), \"HARM_CATEGORY_JAILBREAK\""}}).encode())
            return Response(200, {}, jsonlib.dumps(_ok(P.Gemini())).encode())

    a = P.Gemini()
    want = {cats[0]: "OFF", cats[4]: "BLOCK_ONLY_HIGH"}
    step = asyncio.run(a.step(Http(), "", "gemini-old", "sys", [], a.user("hi"), P.Options(safety=want)))
    assert step.text == "ok" and [b.get("safetySettings") for b in bodies] == [
        [{"category": cats[0], "threshold": "OFF"}, {"category": cats[4], "threshold": "BLOCK_ONLY_HIGH"}],
        [{"category": cats[0], "threshold": "OFF"}]]
    asyncio.run(a.step(Http(), "", "gemini-old", "sys", [], a.user("hi"), P.Options(safety=want)))
    assert bodies[2]["safetySettings"] == [{"category": cats[0], "threshold": "OFF"}]  # kept for that model: no second 400
    asyncio.run(a.step(Http(), "", "gemini-x", "sys", [], a.user("hi"), P.Options()))
    assert "safetySettings" not in bodies[3]  # none asked: the model's defaults
    # another provider has no such filters: nothing of it is sent
    c, sent = P.Anthropic(), []

    class Ant:
        async def post(self, url, json, headers):  # noqa: A002
            sent.append(json)
            return Response(200, {}, jsonlib.dumps(_ok(c)).encode())

    asyncio.run(c.step(Ant(), "", "claude-x", "sys", [], c.user("hi"), P.Options(safety=want)))
    assert "safety" not in jsonlib.dumps(sent[0]).lower()


def test_a_blocks_sampling_is_checked_and_reaches_its_agent_and_the_helpers_under_it(tmp_path, ks):
    """flows: sampling (U61): temperature, top_p and most tokens in their ranges; the block's agent and its helpers are
    asked with them, the conductor is not."""
    for bad in ({"temp": 1}, {"temperature": 3}, {"top_p": -0.1}, {"max_output": 1.5}, {"top_p": True}, [0.5]):
        with pytest.raises(TeamError):
            flows.check({"steps": [block("work", "x", sampling=bad)]}, None)
    kept = flows.check({"steps": [block("work", "x", sampling={"top_p": 0.9, "temperature": 1, "max_output": 4000.0})]},
                       None)
    assert kept["steps"][0]["sampling"] == {"temperature": 1.0, "top_p": 0.9, "max_output": 4000}
    assert "sampling" not in flows.check({"steps": [block("work", "x", sampling={})]}, None)["steps"][0]
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    asked = []

    class Asked(P.Fake):
        async def step(self, http, key, model, system, tools, history, opts):  # noqa: ANN001
            asked.append((opts.agent["goal"].split("\n")[0], (opts.temperature, opts.top_p, opts.max_output)))
            return await super().step(http, key, model, system, tools, history, opts)

    fake = Asked(round_policy(99, spawn={"mode": "fresh", "goal": "a part"}))
    crew = _crew(tmp_path, ks, None, adapter_for=lambda k: fake)
    run = _flow_run(crew, {"steps": [block("work", "do the work", team=True,
                                           sampling={"temperature": 0.7, "max_output": 4000})]})
    asyncio.run(_drive(crew, run))
    want = (0.7, None, 4000)
    assert len(_helpers(crew, run)) == 1
    assert {g: x for g, x in asked if g in ("do the work", "a part")} == {"do the work": want, "a part": want}
    assert all(x == (None, None, P.Options().max_output) for g, x in asked if g not in ("do the work", "a part"))


def test_each_provider_is_sent_the_sampling_asked_and_leaves_out_what_its_model_refuses():
    import copy
    import json as jsonlib

    from refhandbook.agents.http import Response

    def model(adapter, refuse):
        bodies = []

        class Http:
            async def post(self, url, json, headers):  # noqa: A002 — the request body
                bodies.append(copy.deepcopy(json))
                said = refuse(json)
                if said:
                    return Response(400, {}, jsonlib.dumps({"error": {"type": "invalid_request_error",
                                                                      "message": said}}).encode())
                return Response(200, {}, jsonlib.dumps(_ok(adapter)).encode())
        return Http(), bodies

    both = P.Options(temperature=0.5, top_p=0.9, max_output=3000)
    # where each provider takes them
    for a, where in ((P.Anthropic(), lambda b: (b.get("temperature"), b.get("top_p"), b["max_tokens"])),
                     (P.OpenAI(), lambda b: (b.get("temperature"), b.get("top_p"), b["max_output_tokens"])),
                     (P.OpenAIChat(), lambda b: (b.get("temperature"), b.get("top_p"), b["max_tokens"])),
                     (P.Gemini(), lambda b: (b["generationConfig"].get("temperature"), b["generationConfig"].get("topP"),
                                             b["generationConfig"]["maxOutputTokens"]))):
        http, bodies = model(a, lambda b: None)
        assert asyncio.run(a.step(http, "", "m", "sys", [], a.user("hi"), both)).text in ("ok", "")
        asyncio.run(a.step(http, "", "m", "sys", [], a.user("hi"), P.Options()))
        assert where(bodies[0]) == (0.5, 0.9, 3000), a.name
        assert where(bodies[1])[:2] == (None, None), a.name  # none set: the provider's own
    # Claude's newer models take one of the two: top_p goes, the temperature stays, and stays so for that model
    c = P.Anthropic()
    http, bodies = model(c, lambda b: "`temperature` and `top_p` cannot both be specified for this model. Please use only one."
                         if "temperature" in b and "top_p" in b else None)
    assert asyncio.run(c.step(http, "", "claude-new", "sys", [], c.user("hi"), both)).text == "ok"
    asyncio.run(c.step(http, "", "claude-new", "sys", [], c.user("hi"), both))
    assert [("temperature" in b, "top_p" in b) for b in bodies] == [(True, True), (True, False), (True, False)]
    # with thinking on, a temperature other than 1 is refused: the temperature goes, the thinking asked stays
    c = P.Anthropic()
    http, bodies = model(c, lambda b: "`temperature` may only be set to 1 when thinking is enabled."
                         if "thinking" in jsonlib.dumps(b) and b.get("temperature", 1) != 1 else None)
    asyncio.run(c.step(http, "", "claude-x", "sys", [], c.user("hi"), P.Options(temperature=0.5, think=True)))
    assert len(bodies) == 2 and "temperature" not in bodies[1] and jsonlib.dumps(bodies[0]).count("thinking") == \
        jsonlib.dumps(bodies[1]).count("thinking") > 0
    # a reasoning model that takes neither: each goes as it is named
    o = P.OpenAI()
    http, bodies = model(o, lambda b: next((f"Unsupported parameter: '{k}' is not supported with this model."
                                            for k in ("temperature", "top_p") if k in b), None))
    asyncio.run(o.step(http, "", "o-x", "sys", [], o.user("hi"), both))
    assert [("temperature" in b, "top_p" in b) for b in bodies] == [(True, True), (False, True), (False, False)]
    assert o.left_out["o-x"] == {"temperature", "top_p"}
    # a 400 about something else is not read as one of these
    g = P.Gemini()
    http, bodies = model(g, lambda b: "Request contains an invalid argument." if len(bodies) == 1 else None)
    with pytest.raises(Exception):
        asyncio.run(g.step(http, "", "gemini-x", "sys", [], g.user("hi"), both))
    assert g.left_out == {}


def test_a_field_a_model_refuses_is_left_out_by_one_rule_the_least_of_them_first():
    """agent-providers U14 · local-inference U63: every field a request carries that a model may refuse is in one table
    (Adapter.fields); a 400 naming one leaves it out (or takes its other name, or the next level) for that model, and of
    two it names the lower rank yields. An image model (Nano Banana) refuses maxOutputTokens and function calling: it is
    asked without them, answers in text with its pictures, and says it takes no tools."""
    import copy
    import json as jsonlib

    from refhandbook.agents.http import Response

    def model(adapter, refuse, ok=None):
        bodies = []

        class Http:
            async def post(self, url, json, headers):  # noqa: A002 — the request body
                bodies.append(copy.deepcopy(json))
                said = refuse(json)
                if said:
                    return Response(400, {}, jsonlib.dumps({"error": {"message": said}}).encode())
                return Response(200, {}, jsonlib.dumps(ok or _ok(adapter)).encode())
        return Http(), bodies

    tools = [P.ToolSpec("reply", "the answer", {"type": "object", "properties": {"text": {"type": "string"}}})]
    # Gemini's image model
    g = P.Gemini()
    answer = {"candidates": [{"content": {"role": "model", "parts": [
        {"text": "드렸어요", "thoughtSignature": "sig"}, {"inlineData": {"mimeType": "image/png", "data": "iVBO"}},
        {"inlineData": {"mimeType": "image/png", "data": "ZHJhZnQ="}, "thought": True}]}, "finishReason": "STOP"}]}

    def image_model(b):
        if "maxOutputTokens" in (b.get("generationConfig") or {}):
            return "max_output_tokens is not supported for this model."
        if "tools" in b:
            return "Function calling is not enabled for models/gemini-3.1-flash-image"
        return None

    http, bodies = model(g, image_model, answer)
    step = asyncio.run(g.step(http, "", "gemini-3.1-flash-image", "sys", tools, g.user("노을"), P.Options(max_output=4000)))
    assert len(bodies) == 3 and "tools" not in bodies[2] and "maxOutputTokens" not in (bodies[2].get("generationConfig") or {})
    assert step.text == "드렸어요" and [p.data for p in step.pictures] == ["iVBO"] and step.no_tools and not step.calls
    assert step.native[0]["parts"][0]["thoughtSignature"] == "sig"  # its turn goes back as it came
    assert g.left_out["gemini-3.1-flash-image"] == {"max_output", "tools"}
    asyncio.run(g.step(http, "", "gemini-3.1-flash-image", "sys", tools, g.user("또"), P.Options(max_output=4000)))
    assert len(bodies) == 4  # learned: asked right the first time
    asyncio.run(g.step(http, "", "gemini-x", "sys", tools, g.user("hi"), P.Options(max_output=4000)))
    assert "tools" in bodies[4]  # another model of the same key is asked as before
    # OpenAI-compatible: max_tokens → max_completion_tokens → left out; a server with no tool calls; no empty tools
    c = P.OpenAIChat()

    def server(b):
        if "max_tokens" in b:
            return "Unsupported parameter: 'max_tokens'. Use 'max_completion_tokens' instead."
        if "max_completion_tokens" in b:
            return "max_completion_tokens: not supported by this server"
        if "tools" in b:
            return '"auto" tool choice requires --enable-auto-tool-choice and --tool-call-parser to be set'
        return None

    http, bodies = model(c, server)
    step = asyncio.run(c.step(http, "", "m", "sys", tools, c.user("hi"), P.Options()))
    assert [sorted(k for k in b if k in ("max_tokens", "max_completion_tokens", "tools")) for b in bodies] == [
        ["max_tokens", "tools"], ["max_completion_tokens", "tools"], ["tools"], []]
    assert step.no_tools and c.left_out["m"] == {"max_output:alias", "max_output", "tools"}
    http, bodies = model(c, lambda b: None)
    asyncio.run(c.step(http, "", "n", "sys", [], c.user("hi"), P.Options()))
    assert "tools" not in bodies[0]
    # one refusal naming two fields: the lower rank yields (Claude: thinking with a temperature other than 1)
    a = P.Anthropic()
    http, bodies = model(a, lambda b: "`temperature` may only be set to 1 when thinking is enabled"
                         if "thinking" in b and b.get("temperature", 1) != 1 else None)
    asyncio.run(a.step(http, "", "claude-x", "sys", tools, a.user("hi"), P.Options(temperature=0.5, think=True)))
    assert "thinking" in bodies[1] and "temperature" not in bodies[1] and a.left_out["claude-x"] == {"temperature"}


def test_a_model_that_takes_no_tools_answers_the_chat_with_its_pictures_and_is_known_so_next_time(tmp_path, ks):
    """local-inference U63: an image model refuses the tools; its text is the chat's reply, the pictures it made are kept
    as the run's files and named on the agent as a turn's files are (files: path, name, type, size), and what it refused is kept with the key — the next turn briefs it
    without steps to call and opens no handbook session for it."""
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    briefs = []

    class Drawing(P.Fake):
        async def step(self, http, key, model, system, tools, history, opts):  # noqa: ANN001
            if len(history) == 1:
                briefs.append(history[0]["text"])
            self.left_out.setdefault(model, set()).update({"tools", "max_output"})
            return P.Step([{"role": "assistant", "text": "노을 그림이에요"}], "노을 그림이에요", [], {"input": 5, "output": 5}, "STOP",
                          pictures=[P.Picture("image/png", "iVBORw0KGgo=", "picture 1")], no_tools=True)

    fake = Drawing(lambda *a: {})
    crew = _crew(tmp_path, ks, None, adapter_for=lambda k: fake)
    run = _flow_run(crew, {"steps": [block("answer", "answer", reply=True, handbook={"said": "노을을 그려 줘"})]})
    asyncio.run(_drive(crew, run))
    g = crew.g
    aid = g.node(crew.team.root(run))["attrs"]["flow_path"][0]["agent"]
    a = g.node(aid)["attrs"]
    assert a["reply"] == "노을 그림이에요" and crew.team.result(run)["content"].endswith("노을 그림이에요")
    f = a["files"]
    assert len(f) == 1 and f[0]["path"].startswith(f"runs/{run.split(':', 1)[1]}/drawn/") and f[0]["type"] == "image/png"
    assert (crew.ws.work / f[0]["path"]).read_bytes().startswith(b"\x89PNG") and f[0]["size"] == len((crew.ws.work / f[0]["path"]).read_bytes())
    # what the chat reads of the run (GET /agents/api/v1/runs/{run}: its tree) names them (T112: kept, never sent)
    node = next(x for x in crew.team.tree(run)[0]["children"] if x["block"])
    assert node["files"] == a["files"], node
    # an agent kept before 0.45 named its pictures as paths (drawn): the tree gives them in the same form
    crew.team.update_agent(aid, files=None, drawn=["/work/runs/x/drawn/a2-1.jpg"])
    old = next(x for x in crew.team.tree(run)[0]["children"] if x["block"])
    assert old["files"] == [{"path": "runs/x/drawn/a2-1.jpg", "name": "a2-1.jpg", "type": "image/jpeg", "size": 0}], old
    info = ks.get("moon", "anthropic", "main").model_info
    assert set(next(iter(info.values()))["refuses"]) == {"tools", "max_output"}, info
    assert "1. Call reply" in briefs[0]  # not known yet the first time
    # the next turn: known to take no tools
    run2 = _flow_run(crew, {"steps": [block("answer", "answer", reply=True, handbook={"said": "또"})]})
    asyncio.run(_drive(crew, run2))
    a2 = g.node(g.node(crew.team.root(run2))["attrs"]["flow_path"][0]["agent"])["attrs"]
    assert briefs[1].startswith("You answer one turn of the user's chat, and you take no tools") and "Call reply" not in briefs[1]
    assert a2.get("toolless") and not a2.get("hb_session") and a2["reply"] == "노을 그림이에요"


def test_a_helpers_model_is_the_users_to_choose_and_a_plain_block_works_alone(tmp_path, ks):
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    seen = {}
    crew = _crew(tmp_path, ks, round_policy(99, spawn={"mode": "fresh", "goal": "a part", "model": "claude-fable-5-1"}, seen=seen))
    run = _flow_run(crew, {**ROUND, "edges": ROUND["edges"][:1]})
    asyncio.run(_drive(crew, run))
    assert not _helpers(crew, run) and "run on claude-opus-5-5" in seen["spawned"][0]
    tools = {}

    class Listing(P.Fake):
        async def step(self, http, secret, model, system, tools_, history, opts):
            tools[opts.agent["goal"].split()[0]] = {x.name for x in tools_}
            return await super().step(http, secret, model, system, tools_, history, opts)

    def policy(agent, history, system):
        if agent["goal"].startswith("plan") and _turns(history) == 0:
            return {"calls": [("spawn", {"mode": "fresh", "goal": "do it for me"})]}
        return {"calls": [("finish", {"outcome": "done", "text": (_results(history) or [{"text": ""}])[-1]["text"]})]}

    (tmp_path / "b").mkdir()
    fake = Listing(policy)
    crew = _crew(tmp_path / "b", ks, policy, adapter_for=lambda k: fake)
    run = _flow_run(crew, {**ROUND, "edges": ROUND["edges"][:1]})
    asyncio.run(_drive(crew, run))
    path = crew.g.node(crew.team.root(run))["attrs"]["flow_path"]
    assert len(crew.team.agents(run)) == 3  # the conductor and the two blocks
    assert "works alone" in crew._exit(crew.team.root(run), path[0]["agent"])["content"]
    assert not {"spawn", "wait", "cancel"} & tools["plan"] and {"spawn", "wait", "cancel"} <= tools["do"]


def test_a_block_names_what_its_helpers_run_on():
    lead = block("a", "lead it", team=True)
    f = flows.check({"steps": [{**lead, "helper_key": KEY, "helper_model": "claude-haiku-5-5"}]}, {KEY})
    assert {r["model"] for r in flows.routes(f)} == {"claude-opus-5-5", "claude-haiku-5-5"}
    assert "helper_model" not in flows.check({"steps": [{**lead, "team": False, "helper_model": "*"}]})["steps"][0]
    for bad, why in (({"helper_model": "claude-haiku-5-5"}, "a key"), ({"helper_key": KEY}, "a model"),
                     ({"helper_key": "other/k", "helper_model": "m"}, "not a key you registered")):
        with pytest.raises(TeamError, match=why):
            flows.check({"steps": [{**lead, **bad}]}, {KEY})
    g = flows.fit({"max_agents": 1, "max_spawns": 1, "max_depth": 0}, f)
    assert (g["max_agents"], g["max_spawns"], g["max_depth"]) == (2, 2, 2)  # room for one helper beside the block
    # a run of before flows, its workers on a cheaper route: the block keeps them there
    f = flows.from_grant("do it", {"routes": [{"key": KEY, "model": "claude-opus-5-5", "roles": ["lead"]},
                                              {"key": KEY, "model": "claude-haiku-5-5", "roles": ["worker"]}]})
    assert (f["steps"][0]["model"], f["steps"][0]["helper_model"]) == ("claude-opus-5-5", "claude-haiku-5-5")


def test_agents_that_all_wait_for_a_place_are_told_to_go_on(tmp_path, ks):
    """One agent at once, and it waits for one it asked for: nothing could ever start."""
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    seen = []

    def policy(agent, history, system):
        t = _turns(history)
        if t < 2:
            return {"calls": [("spawn", {"mode": "split", "parts": [{"goal": "a"}, {"goal": "b"}]}) if t == 0 else ("wait", {})]}
        seen.append(_results(history)[-1]["text"])
        return {"calls": [("finish", {"outcome": "done", "text": "did it myself"})]}

    crew = _crew(tmp_path, ks, policy)
    run = _start(crew, max_agents=1)
    asyncio.run(_drive(crew, run))
    assert crew.team.result(run)["content"] == "did it myself"
    assert seen[0].count("not started") == 2 and "do it yourself" in seen[0]


def test_a_run_that_cannot_be_planned_does_not_hold_the_others(tmp_path, ks, monkeypatch):
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    crew = _crew(tmp_path, ks, lambda a, h, s: {"calls": [("finish", {"outcome": "done", "text": "ok"})]})
    runs = sorted(_start(crew, goal=f"g{i}") for i in range(2))
    plan = crew._plan

    def broken(run):
        if run == runs[0]:
            raise RuntimeError("no such column")
        return plan(run)

    monkeypatch.setattr(crew, "_plan", broken)
    asyncio.run(_drive(crew, runs[1]))
    assert crew.g.node(runs[1])["attrs"]["phase"] == "done"
    assert "no such column" in crew.g.node(runs[0])["attrs"]["stuck"]


def test_the_tree_says_which_block_an_agent_is_and_whose_helper(tmp_path, ks):
    from refhandbook import agents_api
    from refhandbook.agents import api

    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    crew = _crew(tmp_path, ks, round_policy(1, spawn={"mode": "fresh", "goal": "a part"}))
    run = _flow_run(crew, {**ROUND, "max_visits": 5})
    asyncio.run(_drive(crew, run))
    top, = crew.team.tree(run)
    assert top["conductor"] and [(x["block"], x["visit"], x["team"]) for x in top["children"]] == [
        ("PLAN", 1, False), ("WORK", 1, True), ("PLAN", 2, False)]
    helper, = top["children"][1]["children"]
    assert helper["block"] is None and helper["role"] == "worker"
    lines = agents_api._tree([top])
    assert "conductor" in lines[0] and "claude" not in lines[0]
    assert "PLAN" in lines[1] and "helper" in lines[3] and "'PLAN' #2" in lines[4]
    assert api._run_summary(crew.team, crew.g.node(run))["agents"] == 4  # the conductor is no agent of the user's


def test_what_a_run_shared_and_handed_in_stands_in_the_order_it_was_written(tmp_path, ks):
    """Ids as text put n10 before n2: the page's list was out of order, and its last fifty were not the latest."""
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")

    def policy(agent, history, system):
        if _turns(history) == 0:
            return {"calls": [("note", {"text": f"step {i}", "post": True}) for i in range(1, 13)]}
        return {"calls": [("finish", {"outcome": "done", "text": "# All done\n\nin twelve steps",
                                      "refs": [r["text"] for r in reversed(_results(history))]})]}

    crew = _crew(tmp_path, ks, policy)
    run = _flow_run(crew, {"steps": [block("a", "do it")]})
    asyncio.run(_drive(crew, run))
    t, steps = crew.team, [f"step {i}" for i in range(1, 13)]
    assert [n["content"] for n in t.board(run)] == steps
    top, = t.tree(run)
    one, = top["children"]
    assert one["began"] <= one["ended"] and one["handed"]["outcome"] == "done"
    assert one["handed"]["text"] == "All done" and one["handed"]["more"]  # its first line; the rest is asked for
    got = t.handin(run, one["handed"]["id"])
    assert got["text"].endswith("in twelve steps") and [n["content"] for n in got["notes"]] == steps
    late = t.note(run, one["id"], "from two of them", refs=[got["notes"][11]["id"], got["notes"][1]["id"]])
    assert [n["content"] for n in t.rests_on(late)] == ["step 2", "step 12"]
    with pytest.raises(TeamError, match="not something handed in"):
        t.handin(run, "n1")


def test_an_agent_is_told_which_repositories_it_may_only_read(tmp_path, ks, monkeypatch):
    from refhandbook.agents import branches as B

    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    crew = _crew(tmp_path, ks, lambda a, h, s: {"calls": [("finish", {"outcome": "done", "text": "ok"})]})
    root = tmp_path / "data" / crew.ws.owner
    root.mkdir(parents=True)
    monkeypatch.setenv("RHB_SANDBOX_MOUNTS", str(tmp_path / "data" / "{user}"))
    with crew.lock:
        crew.ws.set_policy("dev", actor="user", commands=["*"], mounts=[{"source": str(root), "target": "/W", "rw": True}])
    run = _start(crew, policy="dev")
    with B.Branches(C.run_dir(crew.ws, run), run)._locked() as m:
        m.made, m.repos = True, [B.Repo("/x", "a", "/W/a", "a-1", state="closed", why="git said no")]
    asyncio.run(_drive(crew, run))
    brief = C.Transcript(C.run_dir(crew.ws, run) / "transcripts" / "a1.jsonl").lines()[0]["entries"][0]["text"]
    assert "Read-only in this run" in brief and "/W/a (git said no)" in brief and "switch to no other" in brief


@pytest.mark.skipif(not dict((n, ok) for n, ok, _ in sandbox.check()).get("user namespaces"), reason="user namespaces are not available here")
def test_a_run_takes_the_repository_it_changes_and_leaves_the_others_as_they_are(tmp_path, ks, monkeypatch):
    """The whole of it, in a real sandbox: a repository is read-only until the agent takes it, the refusal says how, a folder
    that is no repository is written in place, and only what was taken had a branch."""
    import subprocess

    from refhandbook.agents.workspace import Runner

    monkeypatch.setenv("RHB_CGROUPS", "0")
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    got = []

    def work(agent, history, system):
        t = _turns(history)
        if t:
            got.append(_results(history)[-1]["text"])
        return {"calls": [
            [("sh", {"cmd": "cat /W/a/f; cat /W/a/made; echo x >> /W/a/f; echo y >> /W/b/f; echo n >> /W/notes/n.md && echo in place"})],
            [("branch", {"repos": ["/W/a", "/W/notes"]})],
            [("sh", {"cmd": "cd /W/a && echo x >> f && git status --short; ls; cat /git/*.tree/made; echo z >> /git/*.tree/f; cat /W/b/f"})],
            [("branch", {"repos": "a"})],
            [("finish", {"outcome": "done", "text": "ok"})]][t]}

    crew = _crew(tmp_path, ks, work)
    root = tmp_path / "data" / crew.ws.owner / "w"
    env = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_AUTHOR_NAME": "me", "GIT_AUTHOR_EMAIL": "me@x",
           "GIT_COMMITTER_NAME": "me", "GIT_COMMITTER_EMAIL": "me@x"}

    def git(where, *args):
        return subprocess.run(["git", "-C", str(root / where), *args], check=True, capture_output=True, text=True, env=env).stdout.strip()

    for name in ("a", "b"):
        (root / name).mkdir(parents=True)
        (root / name / "f").write_text("first\n")
        git(name, "init", "-q", "-b", "main")
        (root / name / ".gitignore").write_text("made\n")
        git(name, "add", "-A")
        git(name, "commit", "-qm", "first")
        (root / name / "made").write_text("built\n")  # not tracked
    (root / "notes").mkdir()
    monkeypatch.setenv("RHB_SANDBOX_MOUNTS", str(tmp_path / "data" / "{user}"))
    crew.runner = Runner(crew.ws, lock=crew.lock)
    with crew.lock:
        crew.ws.set_policy("dev", actor="user", commands=["*"], mounts=[{"source": str(root), "target": "/W", "rw": True}])
    run = _start(crew, policy="dev")
    try:
        asyncio.run(_drive(crew, run))
    finally:
        crew.runner.close()
    assert "first\nbuilt\nin place" in got[0] and got[0].count("Read-only file system") == 2, got[0]
    assert 'Read-only until this run takes it: branch(repos=["/W/a", "/W/b"]).' in got[0]
    a, notes = got[1].splitlines()
    assert a.startswith("/W/a: on this run's branch") and notes.startswith("/W/notes: in no repository")
    assert "\n M f\n" in got[2] and "\nbuilt\nfirst\n" in got[2] and got[2].count("Read-only file system") == 1, got[2]
    assert "made" not in got[2].split("--- stderr")[0].split(" M f")[1]  # what is not tracked is not in the worktree
    assert "repos: the paths" in got[3]
    assert (root / "a" / "f").read_text() == "first\nx\n" and (root / "b" / "f").read_text() == "first\n"
    assert (root / "notes" / "n.md").read_text() == "n\n"
    assert [(x["repo"], x["state"]) for x in crew.g.node(run)["attrs"]["branches"]["repos"]] == [("/W/a", "merged")]
    for name in ("a", "b"):
        assert git(name, "branch", "--format=%(refname:short)") == "main"
    assert not (root / "b" / ".git" / "worktrees").exists()


def test_an_agent_keeps_its_lease_while_a_big_repository_is_taken(tmp_path, ks, monkeypatch):
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")

    class Slow:
        def branch(self, run, policy, paths):
            time.sleep(0.6)
            return [f"{p}: taken" for p in paths]

        def end_branches(self, *a):
            return None

    said = []

    def work(agent, history, system):
        if not _turns(history):
            return {"calls": [("branch", {"repos": ["/W/big"]})]}
        said.append(_results(history)[-1]["text"])
        return {"calls": [("finish", {"outcome": "done", "text": "ok"})]}

    crew = _crew(tmp_path, ks, work)
    crew.runner = Slow()
    (tmp_path / "data" / crew.ws.owner).mkdir(parents=True)
    monkeypatch.setenv("RHB_SANDBOX_MOUNTS", str(tmp_path / "data" / "{user}"))
    with crew.lock:
        crew.ws.set_policy("dev", actor="user", commands=["*"], mounts=[
            {"source": str(tmp_path / "data" / crew.ws.owner), "target": "/W", "rw": True}])
    monkeypatch.setattr(C, "LEASE", 0.4)
    real, kept = crew.team.lease, []
    monkeypatch.setattr(crew.team, "lease", lambda *a: kept.append(time.monotonic()) or real(*a))
    asyncio.run(_drive(crew, _start(crew, policy="dev")))
    assert said == ["/W/big: taken"] and max(b - a for a, b in zip(kept, kept[1:])) < 0.35


def test_only_an_agent_with_folders_to_write_by_branches_is_offered_them(tmp_path, ks, monkeypatch):
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    offered = []

    class Listing(P.Fake):
        async def step(self, http, key, model, system, tools, history, opts):  # noqa: ANN001
            offered.append({x.name for x in tools})
            return await super().step(http, key, model, system, tools, history, opts)

    fake = Listing(lambda agent, history, system: {"calls": [("finish", {"outcome": "done", "text": "ok"})]})
    crew = _crew(tmp_path, ks, None, adapter_for=lambda k: fake)
    (tmp_path / "data" / crew.ws.owner).mkdir(parents=True)
    monkeypatch.setenv("RHB_SANDBOX_MOUNTS", str(tmp_path / "data" / "{user}"))
    folder = {"source": str(tmp_path / "data" / crew.ws.owner), "target": "/W"}
    briefs = {}
    for policy, spec in {"none": {"mounts": []}, "read": {"mounts": [{**folder, "rw": False}]},
                         "write": {"mounts": [{**folder, "rw": True}], "commands": ["*"]},
                         "nogit": {"mounts": [{**folder, "rw": True}], "commands": ["sh"]}}.items():
        with crew.lock:
            crew.ws.set_policy(policy, actor="user", **spec)
        run = _start(crew, policy=policy)
        asyncio.run(_drive(crew, run))
        briefs[policy] = C.Transcript(C.run_dir(crew.ws, run) / "transcripts" / "a1.jsonl").lines()[0]["entries"][0]["text"]
    assert ["branch" in x for x in offered] == [False, False, True, False]
    assert ["The user's folders you may write" in x for x in briefs.values()] == [False, False, True, True]
    assert "changes in place, at once" in briefs["nogit"] and "branch" not in briefs["nogit"]


def test_an_agent_is_told_where_the_users_folders_are_and_its_file_tools_say_where_a_path_is(tmp_path, ks, monkeypatch):
    """A run's policy mounts the user's folders in its shell; read, write and ls reach /work alone: the brief names the
    mounts, and a path of a mount, or of nothing, is refused with where it is to be reached (not read as runs/<id>/<path>)."""
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")
    seen = {}

    def policy_(agent, history, system):
        if _turns(history) == 0:
            return {"calls": [("read", {"path": "/W/notes.md"}), ("ls", {"path": "/Elsewhere"})]}
        seen.setdefault(agent["run"], _results(history))
        return {"calls": [("finish", {"outcome": "done", "text": "ok"})]}

    fake = P.Fake(policy_)
    crew = _crew(tmp_path, ks, None, adapter_for=lambda k: fake)
    (tmp_path / "data" / crew.ws.owner).mkdir(parents=True)
    monkeypatch.setenv("RHB_SANDBOX_MOUNTS", str(tmp_path / "data" / "{user}"))
    folder = {"source": str(tmp_path / "data" / crew.ws.owner), "target": "/W"}
    briefs, results = {}, {}
    for name, spec in {"none": {"mounts": []}, "read": {"mounts": [{**folder, "rw": False}]}}.items():
        with crew.lock:
            crew.ws.set_policy(name, actor="user", **spec)
        run = _start(crew, policy=name)
        asyncio.run(_drive(crew, run))
        briefs[name] = C.Transcript(C.run_dir(crew.ws, run) / "transcripts" / "a1.jsonl").lines()[0]["entries"][0]["text"]
        results[name] = {x["text"].split(":", 1)[0]: x for x in seen[run]}
    assert "mounted in your sandbox: /W (read-only). They are in your shell (sh)" in briefs["read"]
    assert "mounted in your sandbox" not in briefs["none"]
    shell, elsewhere = results["read"]["/W/notes.md"], results["read"]["/Elsewhere"]
    assert shell["error"] and "are in your shell" in shell["text"] and "/W (read-only)" in shell["text"]
    assert elsewhere["error"] and "not in your sandbox" in elsewhere["text"] and "/W (read-only), in your shell" in elsewhere["text"]
    none = results["none"]["/W/notes.md"]
    assert none["error"] and "mounts no folder of the user's" in none["text"]


def test_a_run_that_ends_hands_its_branches_to_the_runner_and_keeps_what_became_of_them(tmp_path, ks, monkeypatch):
    """agents/branches.py: the crew tells the runner how each run ended (done, cancelled), outside the store's lock,
    and the run keeps the answer; a policy with a read-write mount tells the agents about their branch."""
    ks.put("moon", "anthropic", "main", "sk-ant-api03-abcdefghijklmnop")

    def quick(agent, history, system):
        return {"calls": [("finish", {"outcome": "done", "text": "ok"})]}

    class Runner:
        calls = []

        def end_branches(self, run, policy, outcome, goal):
            self.calls.append((run, policy, outcome, goal))
            return {"branch": "run/x", "why": "", "repos": [{"repo": "/W/a", "state": "merged", "files": 1, "why": ""}]}

    crew = _crew(tmp_path, ks, quick)
    crew.runner = Runner()
    root = tmp_path / "data"
    (root / crew.ws.owner / "w").mkdir(parents=True)
    monkeypatch.setenv("RHB_SANDBOX_MOUNTS", str(root / "{user}"))
    with crew.lock:
        crew.ws.set_policy("dev", actor="user", commands=["*"], mounts=[{"source": str(root / crew.ws.owner / "w"), "target": "/W", "rw": True}])
    run = _start(crew, goal="tidy", policy="dev")
    asyncio.run(_drive(crew, run))
    assert Runner.calls == [(run, "dev", "done", "tidy")]
    assert crew.g.node(run)["attrs"]["branches"]["repos"][0]["state"] == "merged"
    first = C.Transcript(C.run_dir(crew.ws, run) / "transcripts" / "a1.jsonl").lines()[0]["entries"][0]["text"]
    assert f"on this run's branch run/{run.split(':')[1]}" in first and "you may write are /W." in first and "branch(repos=" in first

    def forever(agent, history, system):
        return {"calls": [("recall", {"query": "x"})]}

    (tmp_path / "two").mkdir()
    crew2 = _crew(tmp_path / "two", ks, forever)
    crew2.runner = Runner()
    run2 = _start(crew2, max_steps=500)

    async def go():
        for _ in range(5):
            await crew2.tick()
            await asyncio.sleep(0.01)
        with crew2.lock:
            crew2.team.request_cancel(run2, "enough", by="user")
        await _drive(crew2, run2)

    asyncio.run(go())
    assert Runner.calls[-1][2] == "cancelled"


# ── what the providers' lists say, prices, and the cost limit ────────────


def _catalog(adapter, payload):
    import json as jsonlib

    from refhandbook.agents.http import Response

    class Http:
        async def get(self, url, headers=None):
            return Response(200, {}, jsonlib.dumps(payload).encode())

    return asyncio.run(adapter.catalog(Http(), ""))


def test_the_model_lists_say_what_each_model_takes():
    a = _catalog(P.Anthropic(), {"data": [
        {"id": "claude-x", "max_tokens": 64000, "max_input_tokens": 200000, "capabilities": {"effort": {
            "supported": True, "low": {"supported": True}, "medium": {"supported": True}, "high": {"supported": True},
            "xhigh": {"supported": False}, "max": {"supported": True}}}},
        {"id": "claude-old", "capabilities": None}]})
    assert a["claude-x"] == {"effort": ["low", "medium", "high", "max"], "max_input": 200000, "max_output": 64000}
    assert a["claude-old"] == {} and list(a) == ["claude-x", "claude-old"]  # the provider's order
    g = _catalog(P.Gemini(), {"models": [
        {"name": "models/gemini-a", "supportedGenerationMethods": ["generateContent"], "thinking": True,
         "outputTokenLimit": 65536},
        {"name": "models/gemini-b", "supportedGenerationMethods": ["generateContent"], "thinking": False},
        {"name": "models/embed", "supportedGenerationMethods": ["embedContent"]}]})
    assert g == {"gemini-a": {"max_output": 65536}, "gemini-b": {"effort": []}}
    c = _catalog(P.OpenAIChat("https://openrouter.ai/api/v1"), {"data": [
        {"id": "x/y", "pricing": {"prompt": "0.000001", "completion": "0.000004", "input_cache_read": "0.0000001",
                                  "internal_reasoning": "0"}},
        {"id": "auto", "pricing": {"prompt": "-1", "completion": "-1"}}]})
    assert c["x/y"]["price"] == {"input": 1e-06, "output": 4e-06, "cache_read": 1e-07} and c["auto"] == {}
    assert _catalog(P.OpenAI(), {"data": [{"id": "b"}, {"id": "a"}]}) == {"a": {}, "b": {}}


def test_gemini_says_its_levels_in_its_own_description():
    """Google's model list says whether a model thinks, not how: the levels are the values of the request's field in its
    discovery document, found along the path the adapter writes the level to."""
    import json as jsonlib

    from refhandbook.agents.http import Response

    seen = []
    described = {"schemas": {
        "GenerateContentRequest": {"properties": {"generationConfig": {"$ref": "GenerationConfig"}}},
        "GenerationConfig": {"properties": {"thinkingConfig": {"$ref": "ThinkingConfig"}}},
        "ThinkingConfig": {"properties": {"thinkingLevel": {"type": "string", "enum": [
            "THINKING_LEVEL_UNSPECIFIED", "MINIMAL", "LOW", "MEDIUM", "HIGH", "XHIGH"]}}}}}

    class Http:
        async def get(self, url, headers=None):
            seen.append(url)
            d = described if "discovery" in url else {"models": [
                {"name": "models/g3", "supportedGenerationMethods": ["generateContent"], "thinking": True},
                {"name": "models/old", "supportedGenerationMethods": ["generateContent"]}]}
            return Response(200, {}, jsonlib.dumps(d).encode())

    got = asyncio.run(P.Gemini().catalog(Http(), ""))
    assert got == {"g3": {"effort": ["minimal", "low", "medium", "high", "xhigh"]}, "old": {}}
    assert seen[1] == "https://generativelanguage.googleapis.com/$discovery/rest?version=v1beta"
    seen.clear()
    asyncio.run(P.Gemini("https://proxy.example.org/v1beta").catalog(Http(), ""))  # another server: its list alone
    assert len(seen) == 1


def test_an_old_model_list_is_read_again_and_keeps_what_was_learned(tmp_path, ks):
    ks.put("moon", "gemini", "main", "test-secret-0001", models=["g3"], model_info={"g3": {}})
    ks.learn("moon", "gemini", "main", "g3", ["xhigh"])
    assert ks.info("moon", "gemini", "main").levels["g3"] == [x for x in P.EFFORT_SCALE if x != "xhigh"]
    asked = []

    class Listing(P.Fake):
        async def catalog(self, http, key):  # noqa: ANN001
            asked.append(key)
            return {"g3": {"effort": ["low", "high", "xhigh"]}, "g4": {"effort": ["low"]}}

    crew = _crew(tmp_path, ks, None, adapter_for=lambda k: Listing(
        lambda agent, history, system: {"calls": [("finish", {"outcome": "done", "text": "ok"})]}))
    asyncio.run(_drive(crew, _start(crew, routes=[{"key": "gemini/main", "model": "g3", "roles": ["*"]}])))
    assert asked == []  # the list is of today
    with ks._db() as db:
        db.execute("UPDATE api_keys SET listed = 0")  # a key kept before the time was
    for _ in range(2):
        asyncio.run(_drive(crew, _start(crew, routes=[{"key": "gemini/main", "model": "g3", "roles": ["*"]}])))
    assert asked == ["test-secret-0001"]
    info = ks.info("moon", "gemini", "main")
    assert info.models == ["g3", "g4"] and info.levels == {"g3": ["low", "high"], "g4": ["low"]}
    assert ks.relist("moon", "gemini", "main", {"g3": {"effort": ["low", "high", "xhigh", "max"]}})["g3"] == {
        "effort": ["low", "high", "xhigh", "max"]}  # its provider says otherwise now: what was refused is asked again


def test_a_level_the_model_does_not_list_is_never_sent():
    a = P.Anthropic()
    http = ScriptedModel(a, None, str, a.effort_path)
    step = asyncio.run(a.step(http, "", "claude-x", "sys", [], a.user("hi"),
                              P.Options(effort="xhigh", takes=["low", "medium", "high", "max"])))
    assert http.sent() == ["high"] and step.effort == "high"  # no 400 needed to find it
    g = P.Gemini()
    http = ScriptedModel(g, None, str, g.effort_path)
    step = asyncio.run(g.step(http, "", "gemini-b", "sys", [], g.user("hi"), P.Options(effort="high", takes=[])))
    assert http.sent() == [None] and step.effort is None


def test_tokens_are_billed_once_by_kind():
    u = {"input": 1000, "cache_read": 600, "output": 300, "reasoning": 200}
    assert P.OpenAI().billable(u) == {"input": 400, "output": 100, "cache_read": 600, "cache_write": 0, "reasoning": 200}
    assert P.Gemini().billable(u) == {"input": 400, "output": 300, "cache_read": 600, "cache_write": 0, "reasoning": 200}
    assert P.Anthropic().billable(u) == {"input": 1000, "output": 300, "cache_read": 600, "cache_write": 0,
                                         "reasoning": 200}


def _catalog_file(tmp_path, entries):
    import json as jsonlib

    f = tmp_path / "catalog.json"
    f.write_text(jsonlib.dumps(entries))
    return f


CATALOG = {
    "gemini/gemini-a": {"litellm_provider": "gemini", "input_cost_per_token": 1e-06, "output_cost_per_token": 6e-06,
                        "input_cost_per_token_above_200k_tokens": 2e-06,
                        "output_cost_per_token_above_200k_tokens": 9e-06, "cache_read_input_token_cost": 1e-07},
    "gemini-a": {"litellm_provider": "vertex_ai-language-models", "input_cost_per_token": 5, "output_cost_per_token": 5},
    "claude-opus-5-5": {"litellm_provider": "anthropic", "input_cost_per_token": 5e-06, "output_cost_per_token": 2.5e-05},
    "sample_spec": {"litellm_provider": "one of the providers", "input_cost_per_token": 0.0},
}


def test_prices_come_from_the_catalog_by_provider_with_their_tiers(tmp_path):
    from refhandbook.agents import costs

    pr = costs.Prices(tmp_path, source=str(_catalog_file(tmp_path, CATALOG)))
    assert pr.stale() and asyncio.run(pr.refresh(None)) and not pr.stale()
    p = pr.lookup("gemini", "gemini-a")
    assert p["input"] == 1e-06 and p["tiers"] == [{"above": 200000, "input": 2e-06, "output": 9e-06}]
    assert pr.lookup("custom", "gemini-a") is None and pr.lookup("openai", "claude-opus-5-5") is None
    small = {"input": 1000, "output": 100, "cache_read": 0, "cache_write": 0, "reasoning": 50}
    assert costs.cost(p, small) == pytest.approx(1000 * 1e-06 + 150 * 6e-06)  # thoughts at the output price
    big = {**small, "input": 250_000}
    assert costs.cost(p, big) == pytest.approx(250_000 * 2e-06 + 150 * 9e-06)
    assert costs.Prices(tmp_path / "off", source="").stale() is False


def test_a_key_keeps_what_its_models_take_and_refused(ks):
    ks.put("moon", "anthropic", "main", "test-secret-0001", models=["claude-x"],
           model_info={"claude-x": {"effort": ["low", "high"]}, "elsewhere": {"effort": []}})
    assert ks.info("moon", "anthropic", "main").model_info == {"claude-x": {"effort": ["low", "high"]}}
    ks.learn("moon", "anthropic", "main", "claude-x", ["max"])
    ks.learn("moon", "anthropic", "main", "claude-x", ["xhigh", "max"])
    assert ks.get("moon", "anthropic", "main").model_info["claude-x"] == {"effort": ["low", "high"],
                                                                          "refused": ["max", "xhigh"]}


def test_the_crew_keeps_refusals_counts_cost_and_stops_at_the_cost_limit(tmp_path, ks):
    from refhandbook.agents import costs

    ks.put("moon", "anthropic", "main", "test-secret-0001")

    class Refusing(P.Fake):
        async def step(self, http, key, model, system, tools, history, opts):  # noqa: ANN001
            self.refused.setdefault(model, set()).add("xhigh")
            s = await super().step(http, key, model, system, tools, history, opts)
            s.usage = {"input": 100_000, "output": 1000}
            return s

    def busy(agent, history, system):  # never finishes: only a limit ends it
        return {"calls": [("note", {"text": f"step {_turns(history)}"})]}

    fake = Refusing(busy)
    (tmp_path / "users").mkdir(exist_ok=True)
    prices = costs.Prices(tmp_path, source=str(_catalog_file(tmp_path, CATALOG)))
    asyncio.run(prices.refresh(None))
    crew = C.Crew(Workspace(Handbook(tmp_path / "users" / "moon.db")), threading.RLock(), ks,
                  adapter_for=lambda k: fake, prices=prices)
    run = _start(crew, effort="xhigh", max_cost=1.5, max_steps=50)
    asyncio.run(_drive(crew, run))
    used = crew.team.run_usage(run)
    per_call = round((100_000 * 5e-06 + 1000 * 2.5e-05) * 1e6)  # 0.525 USD
    assert used["usd_micro"] == 3 * per_call  # the third call passed 1.5 USD: no fourth
    assert "1.5 USD are used up" in (crew.g.node(run)["attrs"].get("cancel") or "")
    assert ks.info("moon", "anthropic", "main").model_info["claude-opus-5-5"]["refused"] == ["xhigh"]


def test_limits_say_what_they_cannot_hold(tmp_path, ks):
    from refhandbook.agents import costs

    ks.put("moon", "gemini", "g", "test-secret-0002", models=["gemini-a"])
    ks.put("moon", "custom", "lan", "", fmt="openai-chat", base_url="https://models.example.org/v1", models=["qwen3"])
    keys = ks.list("moon")
    prices = costs.Prices(tmp_path, source=str(_catalog_file(tmp_path, CATALOG)))
    asyncio.run(prices.refresh(None))
    routes = [{"key": "gemini/g", "model": "gemini-a", "roles": ["lead"]},
              {"key": "custom/lan", "model": "qwen3", "roles": ["worker"]}]
    assert costs.limit_warnings({"routes": routes, "max_cost": 0, "max_tokens": 0}, keys, prices) == []
    w = costs.limit_warnings({"routes": routes, "max_cost": 2, "max_tokens": 0}, keys, prices)
    assert len(w) == 2 and w[0].startswith("gemini/g · gemini-a: Gemini") and w[1].startswith("custom/lan · qwen3:")
    assert len(costs.limit_warnings({"routes": routes, "max_tokens": 1000}, keys, prices)) == 1  # no price needed


def test_the_grant_takes_a_cost_limit_in_usd():
    from refhandbook.agents.team import check_grant

    r = [{"key": "anthropic/main", "model": "m", "roles": ["*"]}]
    assert check_grant({"routes": r, "max_cost": "1.25"})["max_cost"] == 1.25
    assert check_grant({"routes": r})["max_cost"] == 0
    for bad in ("-1", "lots", "nan"):
        with pytest.raises(TeamError):
            check_grant({"routes": r, "max_cost": bad})
