"""A run stands on as many processors as it was given and is told that number (agents/cores.py); one conversation that sends
many commands at once leaves the others a place (Runner.kept), and no call that waits keeps another from being answered
(remote.Calls)."""

import asyncio
import os
import threading
import time

import pytest

from refhandbook import Handbook, cap_api, remote, server
from refhandbook.agents import cores, sandbox
from refhandbook.agents.workspace import Runner, Workspace

USERNS = dict((n, ok) for n, ok, _ in sandbox.check()).get("user namespaces", False)
needs_sandbox = pytest.mark.skipif(not USERNS, reason="user namespaces are not available here")


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


def eight(clock=None):
    """Eight processors, two to a physical core: 0 and 4, 1 and 5 …"""
    return cores.Cores(range(8), core=lambda c: str(c % 4), clock=clock or Clock())


def test_runs_stand_apart_while_there_is_room():
    m = eight()
    assert m.take("a", 2) == [0, 1] and m.take("b", 1.5) == [2, 3]  # a physical core each, before a second thread of one
    assert m.take("c", 4) == [4, 5, 6, 7]
    m.give("b")
    assert m.take("d", 2) == [2, 3]


def test_a_run_given_the_whole_machine_is_put_nowhere():
    assert eight().take("a", 8) is None and eight().take("a", 64) is None
    assert len(eight().take("a", 0.2)) == 1


def test_who_works_does_not_share_with_who_works():
    clock, used = Clock(), {"works": 0.0, "sleeps": 0.0}
    m = eight(clock)
    works, sleeps = m.take("works", 4, lambda: used["works"]), m.take("sleeps", 4, lambda: used["sleeps"])
    clock.now, used["works"], used["sleeps"] = 10.0, 39.0, 0.01
    assert m.take("new", 4) == sleeps != works
    clock.now, used["sleeps"] = 20.0, 40.0  # it is the other way round since
    m.give("new")
    assert m.take("new", 4) == works


def test_processors_are_listed_as_the_kernel_does():
    assert cores.listed([3, 0, 1, 2, 8]) == "0-3,8" and cores.listed([5]) == "5"


@needs_sandbox
@pytest.mark.skipif(len(os.sched_getaffinity(0)) < 2, reason="one processor is all there is")
def test_what_asks_how_many_processors_there_are_is_told_its_own(tmp_path):
    (tmp_path / "root").mkdir(), (tmp_path / "work").mkdir()
    ask = "nproc; getconf _NPROCESSORS_ONLN; python3 -c 'import os; print(os.cpu_count(), len(os.sched_getaffinity(0)))'; ls /sys; touch /sys/x"
    one = [max(os.sched_getaffinity(0))]
    path = tmp_path / "spec.json"
    path.write_text(sandbox.Spec(argv=["/bin/sh", "-c", ask], root=str(tmp_path / "root"), work=str(tmp_path / "work"), cpus=one).to_json())
    import subprocess
    r = subprocess.run(sandbox.command(str(path)), capture_output=True, text=True, timeout=30)
    assert r.stdout.split() == ["1", "1", "1", "1", "devices"], r.stderr
    assert "x" in r.stderr  # nothing is written there


@pytest.fixture
def ws(tmp_path):
    ws = Workspace(Handbook(tmp_path / "u.db"))
    ws.set_policy("dev", actor="user", concurrent=4)
    return ws


@pytest.fixture
def runner(ws, monkeypatch):
    """A runner whose jobs last until they are told to end."""
    r, ends = Runner(ws, cgroups=False), {}

    def execute(j):
        ends.setdefault(j["id"], threading.Event()).wait(20)
        with r.lock:
            ws.g.update_node(j["id"], actor="kernel", state="done", attrs={"finished": time.time()})

    def end(jid):
        ends.setdefault(jid, threading.Event()).set()
        deadline = time.monotonic() + 10
        while jid in r.held and time.monotonic() < deadline:
            time.sleep(0.005)

    monkeypatch.setattr(r, "_execute", execute)
    r.end = end
    yield r
    for jid in list(r.held):
        end(jid)
    r.close()


def test_one_that_sends_many_leaves_the_next_one_a_place(ws, runner):
    def on():
        return [who for _, who, _ in runner._running()]

    many = [ws.submit_command("true", actor="model", asker="many") for _ in range(10)]
    runner.poll()
    assert on() == ["many"] * 4  # alone, it has them all
    few = ws.submit_command("ls", actor="model", asker="few")
    runner.poll()
    assert ws.job(few)["state"] == "queued"  # none is taken from who has it
    runner.end(many[0])
    runner.poll()
    assert ws.job(few)["state"] == "running" and sorted(on()) == ["few"] + ["many"] * 3  # the next goes to who has none
    runner.end(few)
    runner.poll()
    assert on() == ["many"] * 3  # and then one stays free
    again = ws.submit_command("ls", actor="model", asker="few")
    runner.poll()
    assert ws.job(again)["state"] == "running"
    ws.set_policy("dev", actor="user", concurrent=1)  # a container of one place keeps none
    assert runner.kept(1, "many", time.time()) == 0 == runner.kept(3, "many", time.time())


def test_jobs_nobody_is_named_for_go_in_the_order_they_came(ws, runner):
    ids = [ws.submit_command("true", actor="model") for _ in range(6)]
    runner.poll()
    assert [ws.job(i)["state"] for i in ids] == ["running"] * 4 + ["queued"] * 2


def test_calls_that_wait_keep_no_other_from_being_answered(tmp_path, monkeypatch):
    """More of them than the library has threads for by itself (40), over the wire; and each job knows by which connection
    it was asked for."""
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    monkeypatch.setenv("RHB_RUNNER", "unit")  # none runs here: every job waits
    monkeypatch.setattr(server, "_handbook", Handbook(tmp_path / "h.db"))
    monkeypatch.setattr(server, "_user_store", None)
    cap_api.configure(server.handbook, server._CALLS)  # as the server does it: the lock a call lets go of is the one it holds
    app = remote.Calls(server.make().streamable_http_app(json_response=True, host="127.0.0.1"))

    async def talk():
        async with app.app.router.lifespan_context(app.app), httpx.AsyncClient(
                transport=httpx.ASGITransport(app), base_url="http://127.0.0.1:8000", timeout=30) as http:
            async with streamable_http_client("http://127.0.0.1:8000/mcp", http_client=http) as wire, ClientSession(*wire[:2]) as c:
                await c.initialize()
                waits = [asyncio.create_task(c.call_tool("shell", {"command": "true", "wait": 4})) for _ in range(60)]
                await asyncio.sleep(1)
                t = time.monotonic()
                await c.call_tool("relation_types", {})
                took = time.monotonic() - t
                await asyncio.gather(*waits)
                return took

    took = asyncio.run(talk())
    ws = cap_api._spaces[id(server._handbook)]
    askers = {ws.job(f"job:{m.name}")["attrs"]["asker"] for m in (ws.base / "queue").iterdir()}
    assert took < 1.5 and len(askers) == 1 and "" not in askers


def test_a_cache_that_is_dropped_time_and_again_is_said():
    said = "drop_pagecache 123\ndrop_slab 123\n"
    name, ok, why = sandbox._cache_kept(said, 150000.0, "6.18.35.2-WSL-ZFS")
    assert (name, ok) == ("file cache", False) and "123 times in 42 h" in why and "autoMemoryReclaim=disabled" in why
    assert "WSL" not in sandbox._cache_kept(said, 150000.0, "6.18.0-generic")[2]
    assert sandbox._cache_kept("drop_pagecache 1\ndrop_slab 1\n", 150000.0, "6.18")[1] and sandbox._cache_kept("", 60.0, "6.18")[1]


def test_the_runs_together_leave_the_machine_some_memory(tmp_path):
    (tmp_path / "cgroup.procs").touch()
    (tmp_path / "cgroup.controllers").write_text("cpu io memory pids\n")
    assert sandbox.Cgroups.prepare(str(tmp_path)) is not None
    total = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    assert 0.7 * total < int((tmp_path / "sandboxes/memory.max").read_text()) < 0.9 * total


def test_the_runs_together_stand_on_a_part_of_the_machine():
    """Eight processors, two to a physical core (0 and 4, 1 and 5 …); four of them are the runs': two whole cores, from the far end."""
    m = cores.Cores(range(8), core=lambda c: str(c % 4), clock=Clock(), room=4)
    assert m.cpus == [2, 3, 6, 7] and m.held == 4 and not m.whole
    assert m.take("a", 2) == [2, 3] and m.take("b", 2) == [6, 7]  # a physical core each first, as on a whole machine
    assert m.take("c", 4) == [2, 3, 6, 7] == m.take("d", 64)  # one given more than their part has the part, not the machine
    assert eight().held is None and eight().whole
    assert cores.Cores(range(8), core=lambda c: str(c % 4), clock=Clock(), room=8).take("a", 8) is None
    assert cores.Cores(range(8), core=lambda c: str(c % 4), clock=Clock(), room=1).cpus == [7]


def test_how_much_of_the_machine_the_runs_have_is_the_administrators_to_say(monkeypatch, caplog):
    monkeypatch.delenv("RHB_SANDBOX_CPUS", raising=False)
    assert cores.room(32) == 16 and cores.room(3) == 1 and cores.room(1) == 1  # half of them, and at least one
    for said, n in (("8", 8), (" 12 ", 12), ("all", 32), ("ALL", 32), ("64", 32)):
        monkeypatch.setenv("RHB_SANDBOX_CPUS", said)
        assert cores.room(32) == n
    assert "RHB_SANDBOX_CPUS" not in caplog.text
    for said in ("0", "-2", "half", "0.5"):  # a slip is said and takes no one's container away
        monkeypatch.setenv("RHB_SANDBOX_CPUS", said)
        assert cores.room(32) == 16
    assert caplog.text.count("RHB_SANDBOX_CPUS") == 4


def test_the_runs_together_leave_the_machine_some_processors(tmp_path):
    (tmp_path / "cgroup.procs").touch()
    (tmp_path / "cgroup.controllers").write_text("cpu io memory pids\n")
    assert sandbox.Cgroups.prepare(str(tmp_path), cpus=12) is not None
    assert (tmp_path / "sandboxes/cpu.max").read_text() == "1200000 100000"
    assert sandbox.Cgroups.prepare(str(tmp_path)) is not None  # the runs have the machine: the box has no limit of its own
    assert (tmp_path / "sandboxes/cpu.max").read_text() == "max 100000"


def test_the_runner_holds_all_the_runs_to_their_part(ws, monkeypatch):
    seen = {}
    monkeypatch.setattr(cores, "_shared", cores.Cores(range(8), core=lambda c: str(c % 4), clock=Clock(), room=4))
    monkeypatch.setattr(sandbox.Cgroups, "prepare", classmethod(lambda cls, base=None, cpus=None: seen.update(cpus=cpus)))
    Runner(ws, cgroups=True).close()
    assert seen == {"cpus": 4}


def test_the_check_says_how_many_processors_the_runs_have():
    name, ok, why = next(r for r in sandbox.check() if r[0] == "processors of the runs")
    assert ok and "RHB_SANDBOX_CPUS" in why and f" of {len(os.sched_getaffinity(0))} " in why
