"""The shared sandbox workspace: the user grants a policy once; the model adds, revises and runs
scripts within it as background jobs, with no approval per script or run."""

import asyncio
import base64
import hashlib
import os
import subprocess
import threading
import time
from pathlib import Path

import pytest

from refhandbook import Handbook, cap_api, cli, graphs, server, work_api
from refhandbook.agents import fs, sandbox, workspace
from refhandbook.agents.workspace import TYPES, Runner, Workspace, WorkspaceError
from refhandbook.kernel.graph import Forbidden, KernelError
from refhandbook.kernel.packages import work
from refhandbook.work_api import WorkError

from .conftest import Work, token

USERNS = dict((n, ok) for n, ok, _ in sandbox.check()).get("user namespaces", False)
needs_sandbox = pytest.mark.skipif(not USERNS, reason="user namespaces are not available here")


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setenv("RHB_RUNNER", "inprocess")
    hb = Handbook(tmp_path / "u.db")
    cap_api.configure(lambda: hb, threading.RLock())
    cap_api._spaces.clear()
    yield cap_api.W()
    for runner, _ in cap_api._runners.values():
        runner.close()
    cap_api._runners.clear()


@pytest.fixture
def conv(ws, monkeypatch):
    """A conversation on the sandbox's store (its session and the topic `geo`), with no runner in this process:
    a submitted job stays queued until the test ends it."""
    monkeypatch.setenv("RHB_RUNNER", "external")
    w = Work(ws.hb)
    w.E = w.topic()
    yield w
    graphs.bind(None)


def _until_ended(jid: str, within: float = 30) -> str:
    """A test waits for a job; the tools never do (check answers at once)."""
    deadline = time.monotonic() + within
    out = cap_api.job("check", jid)
    while cap_api.BESIDE in out and time.monotonic() < deadline:
        time.sleep(0.2)
        out = cap_api.job("check", jid)
    return out


def _end_as_lost(ws, jid):
    """End a job as a dead runner's is ended (reaped as lost): what any end does to the plans that await it."""
    r = Runner(ws)
    try:
        j = ws.job(jid)
        ws.g.update_node(jid, actor="kernel", state="running", expect=j["version"],
                         attrs={"started": time.time(), "lease": time.time() - 1})
        assert r.reap_lost() == 1
    finally:
        r.close()


def test_a_run_that_outlasts_its_window_gives_a_promise_a_plan_keeps(ws, conv):
    cap_api.cap("add", kind="script", name="slow", body="sleep 60\n")
    t = time.monotonic()
    out = cap_api.run("slow", ["--fast"], wait=0, session=conv.s, topic="geo", why="the check of E1")
    assert time.monotonic() - t < 5
    jid = out.split()[0]
    assert out.splitlines()[0].startswith(f"{jid} slow --fast: queued for ")
    assert "PROMISE: plan K1 (geo) awaits it: when the job ends the plan turns queued" in out and cap_api.BESIDE in out
    plan = conv.g.node(conv.g.edges(type_=work.AWAITS, dst=jid)[0]["src"])
    assert plan["type"] == "plan" and plan["state"] == work.AWAITING and plan["attrs"]["status"] == f"running: {jid}"
    assert plan["content"] == "read back the run of `slow --fast`: the check of E1"
    assert "→ K1 (geo)" in cap_api.job("list")
    _end_as_lost(ws, jid)
    plan = conv.g.node(plan["id"])
    assert plan["state"] == work.DUE and plan["attrs"]["status"] == f"queued: {jid} lost"
    later = work_api.start()  # a later conversation: start says what has come back
    due = later.split(f"{work_api.DUE_HEADING}:")[1].splitlines()
    assert due[1] == f"  K1 (geo) read back the run of `slow --fast`: the check of E1 — {jid} lost"
    out = cap_api.job("check", jid)
    assert f"{jid} slow --fast: lost" in out and "PLAN K1 (geo) awaited this run: record what it shows" in out
    work_api.set_field(token(later), "geo/K1", "state", "done")
    assert f"{work_api.DUE_HEADING}:" not in work_api.start()


def test_check_never_waits_and_binds_a_job_no_plan_awaits(ws, conv):
    cap_api.cap("add", kind="script", name="s", body="true\n")
    jid = cap_api.run("s", wait=0).split()[0]
    t = time.monotonic()
    out = cap_api.job("check", jid)
    assert time.monotonic() - t < 1
    assert "PROMISE" not in out and f"{cap_api.BESIDE}, and ask after it between one piece and the next: job(action='check', id='{jid}')" in out
    out = cap_api.job("check", jid, session=conv.s, topic="geo")
    assert "PROMISE: plan K1 (geo) awaits it" in out
    assert "NOT BOUND: plan K1 (geo) already awaits" in cap_api.job("check", jid, session=conv.s, topic="geo")
    assert cap_api.job("check", jid).startswith(f"{jid} s: queued for ")


def test_a_promise_names_session_and_topic_together_and_a_refusal_runs_nothing(ws, conv):
    cap_api.cap("add", kind="script", name="s", body="true\n")
    with pytest.raises(WorkspaceError, match="needs both session and topic"):
        cap_api.run("s", wait=0, topic="geo")
    with pytest.raises(WorkspaceError, match="needs both session and topic"):
        cap_api.run("s", wait=0, session=conv.s, why="the count")
    with pytest.raises(WorkError, match="no topic 'nope'"):
        cap_api.run("s", wait=0, session=conv.s, topic="nope")
    assert cap_api.job("list") == "No jobs yet."


def test_a_command_is_not_refused_for_the_words_of_its_plan(ws, conv):
    """A plan is one statement: a `why` that says more is kept to what fits, and the answer says so."""
    cap_api.cap("add", kind="script", name="s", body="true\n")
    for why, kept in (("First. Second. Third.", ": First."), ("the count of " + "x" * 600, "…"), ("- one\n- two\n- three", None), ("a; b; c; d", None)):
        out = cap_api.run("s", wait=0, session=conv.s, topic="geo", why=why)
        plan = conv.g.node(conv.g.edges(type_=work.AWAITS, dst=out.split()[0])[0]["src"])
        assert plan["content"].startswith("read back the run of `s`") and len(plan["content"]) <= work_api.MAX_TEXT
        assert kept is None or plan["content"].endswith(kept)
        assert "first statement of `why`" in out or plan["content"].endswith(" ".join(why.split()))
    out = cap_api.shell("printf '%s' " + "y" * 900, wait=0, session=conv.s, topic="geo", why="z" * 300)
    assert "PROMISE: plan" in out


@needs_sandbox
def test_what_a_running_job_has_said_so_far_is_read_while_it_runs(ws):
    out = cap_api.shell("echo begun; echo a warning >&2; sleep 6; echo ended", wait=2)
    jid = out.split()[0]
    assert "running" in out.splitlines()[0] and "--- stdout so far (6 bytes)\nbegun" in out and "--- stderr so far" in out
    seen = cap_api.job("output", jid)
    assert seen.startswith("begun\n") and f"… {jid} still runs" in seen
    done = _until_ended(jid)
    assert "ended" in done and "so far" not in done and "still runs" not in cap_api.job("output", jid)


@needs_sandbox
def test_a_word_the_shell_ran_out_of_back_quotes_is_told_from_a_command_that_is_missing(ws):
    out = cap_api.shell('echo "closes the `sorry` of S4"')
    assert "HINT: the shell ran `sorry`" in out and "<<'EOF'" in out
    assert "HINT" not in cap_api.shell("no-such-tool-here")


def test_a_path_that_is_not_there_is_refused_with_how_far_it_goes_and_what_is_near(ws):
    f = fs.FileSystem(ws)
    f.write("/work/notes/reading.md", b"x")
    with pytest.raises(WorkspaceError, match=r"/work/notes is there, without 'readings.md'\. Near it: reading.md\."):
        f.read("/work/notes/readings.md")
    with pytest.raises(WorkspaceError, match=r"/work is there, without 'note'\. Near it: notes\."):
        f.read("note/reading.md")
    with pytest.raises(WorkspaceError, match="is there, without"):
        f.download("/work/notes/none/deep.md")


def test_a_session_named_alone_says_whose_queue_the_answer_ends_with(ws, conv):
    cap_api.cap("add", kind="script", name="s", body="true\n")
    out = cap_api.run("s", wait=0, session=conv.s)
    assert cap_api.BESIDE in out and out.splitlines()[-1].startswith("HAVE (") and "running 1: " in out.splitlines()[-1]
    assert cap_api.job("check", out.split()[0], session=conv.s).splitlines()[-1].startswith("HAVE (")
    assert cap_api.run("s", wait=0, session="S9-gone").splitlines()[-1] == "no open session 'S9-gone': start opens one"


def test_a_job_is_no_item_while_it_runs_and_its_read_back_comes_up_when_it_has_ended(ws, conv):
    """Nobody asks after it and no turn ends for it: the work goes on, and pop hands out what the job came to."""
    from refhandbook import workqueue

    cap_api.cap("add", kind="script", name="s", body="true\n")
    with conv.g.tx():
        workqueue.ensure(conv.g)
        conv.g.db.execute("UPDATE k_queue SET state = 'done'")
    workqueue.push(conv.s, ["draw the chart", "check its origin"])
    out = cap_api.run("s", wait=0, session=conv.s)
    jid = out.split()[0]
    assert workqueue.job_item(conv.g, jid) is None and "its read-back comes up" in out and "end the turn" not in out
    out = workqueue.pop(conv.s)  # while it runs, the work
    assert "DO         draw the chart" in out and "running 1: " in out.splitlines()[-1]
    chart = int(out.split("ITEM ", 1)[1].split()[0])
    assert "\n  running      " in workqueue.pop(conv.s, peek=True)
    _end_as_lost(ws, jid)
    out = workqueue.ack(conv.s, chart, response="drawn")  # it has ended: its read-back, before the ordinary work that is left
    n = workqueue.job_item(conv.g, jid)
    assert f"ITEM {n} · job {jid}" in out and f"{jid} s: lost" in out and "running" not in out.splitlines()[-1]
    out = workqueue.ack(conv.s, n, response="the runner died")
    assert "DO         check its origin" in out
    # read by hand before its turn comes: done, and not handed out again
    jid = cap_api.run("s", wait=0, session=conv.s).split()[0]
    _end_as_lost(ws, jid)
    assert ": lost" in cap_api.job("check", jid, session=conv.s) and workqueue.job_item(conv.g, jid) is None


def test_a_job_still_running_when_the_session_ends_is_handed_on(ws, conv):
    from refhandbook import workqueue

    cap_api.cap("add", kind="script", name="s", body="true\n")
    with conv.g.tx():
        workqueue.ensure(conv.g)
        conv.g.db.execute("UPDATE k_queue SET state = 'done'")
    alone = cap_api.run("s", wait=0, session=conv.s).split()[0]
    kept = cap_api.run("s", wait=0, session=conv.s, topic="geo").split()[0]
    assert "still running: " in workqueue.pop(conv.s)  # nothing else is queued: the reply says so
    work_api.end(conv.s)
    assert workqueue.job_item(conv.g, kept) is None  # the plan in the topic keeps it
    _end_as_lost(ws, alone)
    later = token(work_api.start())
    assert f"{alone} s: lost" in workqueue.pop(later, lane="user")


def test_the_default_policy_is_the_kernels_and_a_models_widening_waits_for_the_user(ws):
    p = ws.policy("default")
    rec = ws.caps.get("policy", "default")
    assert rec["author"] == "kernel" and "sh" in p["attrs"]["commands"] and p["attrs"]["network"] is False
    out = cap_api.cap("add", kind="policy", name="wide", spec={"network": True})
    assert "v1 PROPOSED" in out and "the network" in out
    with pytest.raises(WorkspaceError, match="no policy 'wide' in force"):
        ws.policy("wide")
    narrow = cap_api.cap("add", kind="policy", name="narrow", spec={"commands": ["sh", "cat"], "timeout": 10})
    assert "v1 added" in narrow and ws.policy("narrow")["attrs"]["commands"] == ["sh", "cat"]  # narrower: at once
    with pytest.raises(Forbidden, match="only the user approves"):
        ws.caps.approve("policy", "wide", 1, actor="model")
    assert "approved" in ws.caps.approve("policy", "wide", 1, actor="user")
    assert ws.policy("wide")["attrs"]["network"] is True
    with pytest.raises(Forbidden, match="the kernel's"):
        cap_api.cap("update", kind="policy", name="default", spec={"timeout": 5})
    assert "default" in cap_api.cap("list", kind="policy")


def test_the_user_grants_on_the_server(ws, capsys):
    assert cli.main(["--db", ws.hb.path, "policy", "net", "--network", "on", "--timeout", "30",
                     "--description", "fetch data"]) == 0
    w = Workspace(Handbook(ws.hb.path))
    p = w.policy("net")
    assert w.caps.get("policy", "net")["author"] == "user" and p["attrs"]["network"] is True
    assert p["attrs"]["timeout"] == 30
    assert cli.main(["--db", ws.hb.path, "policy", "net", "--add", "no-such-tool-xyz"]) == 1
    assert "not installed on the host" in capsys.readouterr().err


def test_scripts_are_versioned_and_the_users_stay_the_users(ws):
    out = cap_api.cap("add", kind="script", name="count", body="wc -l \"$1\"\n", spec={"description": "count lines"})
    assert out.startswith("script count v1 added")
    assert "v2 in force" in cap_api.cap("update", kind="script", name="count", body="wc -w \"$1\"\n")
    assert "wc -w" in cap_api.cap("show", kind="script", name="count")
    hist = cap_api.cap("history", kind="script", name="count")
    assert "v1 " in hist and "v2 " in hist and "(in force)" in hist
    assert "v3 in force" in cap_api.cap("restore", kind="script", name="count", version=1)
    assert "wc -l" in cap_api.cap("show", kind="script", name="count")
    ws.put_script("mine", "echo user\n", actor="user")
    with pytest.raises(Forbidden, match="the user's"):
        cap_api.cap("update", kind="script", name="mine", body="echo model\n")
    with pytest.raises(KernelError, match="not a command of policy"):
        cap_api.cap("add", kind="script", name="x", body="1", spec={"interpreter": "no-such-interp"})
    with pytest.raises(KernelError, match="not a command of policy"):
        cap_api.cap("add", kind="script", name="y", body="curl x", spec={"requires": ["curl"]})


def test_deprecate_warns_then_retires_and_remove_keeps_the_history(ws):
    cap_api.cap("add", kind="script", name="old", body="echo old\n")
    cap_api.cap("add", kind="script", name="new", body="echo new\n")
    out = cap_api.cap("deprecate", kind="script", name="old", why="superseded", replaced_by="new")
    assert "deprecated" in out
    rec, _, warn = ws.caps.in_force("script", "old")
    assert warn.startswith("DEPRECATED script old: superseded; use new")
    events = ws.caps.sweep(now=rec["attrs"]["retire_at"] + 1, force=True)
    assert "script old: retired (superseded)" in events
    with pytest.raises(KernelError, match="retired"):
        cap_api.run("old")
    assert "retired" in cap_api.cap("list", kind="script", retired=True)
    assert "v2 in force" in cap_api.cap("restore", kind="script", name="old")
    assert cap_api.cap("remove", kind="script", name="new", why="tidy").startswith("script new retired")
    assert len(ws.caps.history("script", "new")) == 1


def test_a_review_renews_what_passes_and_deprecates_what_fails(ws):
    cap_api.cap("add", kind="policy", name="tools", spec={"commands": ["sh", "cat"]})
    cap_api.cap("add", kind="script", name="cat-it", body="cat \"$1\"\n", spec={"policy": "tools", "requires": ["cat"]})
    rec = ws.caps.get("script", "cat-it")
    due = rec["attrs"]["review_after"] + 1
    assert "script cat-it: renewed" in ws.caps.sweep(now=due, force=True)
    # the user narrows the policy: the script's requirement is gone, and its next review says so
    ws.set_policy("tools", actor="user", commands=["sh"])
    rec = ws.caps.get("script", "cat-it")
    events = ws.caps.sweep(now=rec["attrs"]["review_after"] + 1, force=True)
    assert any(e.startswith("script cat-it: deprecated (failed its review: not a command of policy 'tools': cat")
               for e in events)
    assert ws.g.db.execute("SELECT value FROM k_meta WHERE key = 'cap:signals'").fetchone()[0] == "1"
    # the owner answers with a new version: active again
    out = cap_api.cap("update", kind="script", name="cat-it", body="while read l; do echo $l; done < \"$1\"\n",
                      spec={"requires": []})
    assert "v2 in force" in out and ws.caps.get("script", "cat-it")["state"] == "active"


def test_the_kernels_default_repairs_itself(ws, monkeypatch):
    rec = ws.caps.get("policy", "default")
    import refhandbook.agents.capkinds as ck

    real = ck.Stack.command
    monkeypatch.setattr(ck.Stack, "command", lambda on, n: None if n == "jq" else real(on, n))
    if "jq" not in ws.policy("default")["attrs"]["commands"]:
        pytest.skip("jq is not installed here")
    events = ws.caps.sweep(now=rec["attrs"]["review_after"] + 1, force=True)
    assert any(e.startswith("policy default: repaired") for e in events)
    assert "jq" not in ws.policy("default")["attrs"]["commands"]


def test_an_alias_runs_its_script_with_fixed_arguments(ws):
    cap_api.cap("add", kind="script", name="echo-all", body="echo \"$@\"\n")
    cap_api.cap("add", kind="alias", name="greet", spec={"target": "script:echo-all", "args": ["hello"]})
    assert "alias greet" in cap_api.cap("list", kind="alias")
    if USERNS:
        out = cap_api.run("greet", ["world"], wait=30)
        assert "hello world" in out


def test_files_are_read_and_written_by_the_paths_the_container_sees(ws):
    assert cap_api.files("write", "data/a.txt", text="1\n2\n3\n") == "wrote 6 bytes to /work/data/a.txt"
    assert cap_api.files("read", "/work/data/a.txt") == cap_api.files("read", "data/a.txt") == "1\n2\n3\n"
    assert cap_api.files("read", "data/a.txt", offset=2, limit=2) == "2\n\n… 2 more bytes: offset=4"
    assert "a.txt" in cap_api.files("read", "data") and "data/" in cap_api.files("read", "/work")  # a folder: what is in it
    for bad in ("../u.db", "data/../../u.db"):
        with pytest.raises(WorkspaceError, match="outside the workspace"):
            cap_api.files("read", bad)
    with pytest.raises(WorkspaceError, match="without '..'"):
        cap_api.files("read", "/work/../../etc/passwd")
    with pytest.raises(WorkspaceError, match=r"not among the files of container 'dev': /work \(rw\)"):
        cap_api.files("read", "/etc/passwd")
    os.symlink("/etc", ws.work / "etc-link")
    with pytest.raises(WorkspaceError, match="symlink"):
        cap_api.files("read", "etc-link/hostname")
    with pytest.raises(WorkspaceError, match="unknown action 'remove'"):
        cap_api.files("remove", "data")


PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


def test_a_picture_is_read_as_a_picture_from_a_file_or_from_what_a_run_left(ws, monkeypatch):
    cap_api.files("upload", "shots/sheet", data=base64.b64encode(PNG).decode())  # by its bytes, not by its name
    assert cap_api.files("read", "shots/sheet") == f"/work/shots/sheet: image/png, {len(PNG)} bytes"
    ref = ws.g.put_blob(PNG)
    for given in ({"path": "shots/sheet"}, {"ref": ref}):
        text, seen = asyncio.run(server.make().call_tool("files", {"action": "read", **given})).content
        assert "image/png" in text.text and base64.b64decode(seen.data) == PNG and seen.mime_type == "image/png"
    assert cap_api.files("read", ref=ws.g.put_blob("measured: 3")) == "measured: 3"
    with pytest.raises(WorkspaceError, match="not a text"):
        cap_api.files("read", ref=ws.g.put_blob(b"a\0b"))
    monkeypatch.setattr(fs, "PICTURE_MAX", 20)
    with pytest.raises(WorkspaceError, match="make it smaller in the shell"):
        cap_api.files("read", "shots/sheet")


def test_bytes_go_in_and_out_whole_or_in_pieces(ws):
    raw = bytes(range(256)) * 40
    sha = hashlib.sha256(raw).hexdigest()
    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    assert cap_api.files("upload", "x/raw.bin", data=b64(raw), sha256=sha) == f"/work/x/raw.bin: {len(raw)} bytes, sha256 {sha}"
    head, got = cap_api.files("download", "x/raw.bin", limit=1000).split("\n")
    assert f"of {len(raw)}, sha256 {sha}, next offset 1000" in head and base64.b64decode(got) == raw[:1000]
    assert cap_api.files("download", "x/raw.bin", offset=10_000).split("\n")[0].endswith("the end")
    with pytest.raises(WorkspaceError, match="not a text"):
        cap_api.files("read", "x/raw.bin")
    # in pieces: in order, and what arrived is what was sent
    cap_api.files("upload", "y.bin", data=b64(raw[:5000]))
    with pytest.raises(WorkspaceError, match="the next piece begins at offset 5000, not 6000"):
        cap_api.files("upload", "y.bin", data=b64(raw[6000:]), offset=6000)
    assert sha in cap_api.files("upload", "y.bin", data=b64(raw[5000:]), offset=5000, sha256=sha)
    with pytest.raises(WorkspaceError, match="not what was sent"):
        cap_api.files("upload", "y.bin", data=b64(raw), sha256="0" * 64)
    with pytest.raises(WorkspaceError, match="begins at offset 0"):
        cap_api.files("upload", "z.bin", data=b64(raw), offset=10)
    cap_api.files("upload", "kept.bin", ref=ws.g.put_blob(raw))  # what a run left
    assert (ws.work / "kept.bin").read_bytes() == raw
    with pytest.raises(WorkspaceError, match="one source for a file, not text and data"):
        cap_api.files("write", "a", text="a", data="YQ==")


def test_a_mounted_folder_is_read_by_its_path_and_written_where_the_container_may(ws, tmp_path, monkeypatch):
    mine = tmp_path / "data" / ws.owner
    for d in ("workspace/deep", "vault"):
        (mine / d).mkdir(parents=True)
    (mine / "vault/n.md").write_text("a note\n")
    monkeypatch.setenv("RHB_SANDBOX_MOUNTS", str(tmp_path / "data" / "{user}"))
    src = str(tmp_path / "data" / "{user}")
    ws.set_policy("dev", actor="user", mounts=[{"source": f"{src}/workspace", "target": "/Workspace", "rw": True},
                                               {"source": f"{src}/vault", "target": "/Vault"},
                                               {"source": f"{src}/vault", "target": "/Workspace/deep"}])
    assert cap_api.files("read", "/Vault/n.md") == cap_api.files("read", "/Workspace/deep/n.md") == "a note\n"  # the nearer mount
    assert cap_api.files("write", "/Workspace/new/a.txt", text="x") == "wrote 1 bytes to /Workspace/new/a.txt"
    assert (mine / "workspace/new/a.txt").read_text() == "x"
    with pytest.raises(WorkspaceError, match="/Vault is read-only"):
        cap_api.files("write", "/Vault/n.md", text="x")
    with pytest.raises(WorkspaceError, match=r"container 'default': /work \(rw\)\."):
        cap_api.files("read", "/Vault/n.md", container="default")
    assert (mine / "vault/n.md").read_text() == "a note\n"


@needs_sandbox
def test_a_command_line_runs_in_the_container_and_declares_nothing(ws):
    kept = cap_api.cap("list", kind="script")  # the ones everyone is given
    out = cap_api.shell("mkdir -p a/b && echo hi > a/b/f\ncat a/b/f; pwd", wait=30)
    assert "$ mkdir -p a/b && echo hi > a/b/f …: done (exit 0" in out and "hi\n/work" in out
    out = cap_api.shell("ls; rm -r /work/a; exit 3", cwd="a/b", wait=30)
    assert "failed (exit 3" in out and "\nf\n" in out and not (ws.work / "a").exists()
    assert cap_api.cap("list", kind="script") == kept  # no record is made
    assert "$ ls; rm -r /work/a; exit 3" in cap_api.job("list")
    a = ws.jobs(1)[0]["attrs"]
    assert (a["policy"], a["script"]) == ("dev", "shell") and "form" not in a
    assert ws.job(cap_api.shell("true", container="default", timeout=10_000, wait=0).split()[0])["attrs"]["timeout"] == 120
    with pytest.raises(WorkspaceError, match="no policy 'nope'"):
        cap_api.shell("true", container="nope")


@needs_sandbox
def test_a_workspace_over_its_limit_is_cleaned_in_the_shell(ws):
    ws.set_policy("dev", actor="user", disk_mb=1)
    (ws.work / "big").write_bytes(b"x" * (3 << 20))
    out = cap_api.shell("sleep 6; rm big; ls | wc -l", wait=30)  # past the first look at its size
    assert "done (exit 0" in out and "\n0\n" in out, out


@needs_sandbox
def test_jobs_run_side_by_side_and_wait_for_no_walk_of_the_workspace(ws, monkeypatch):
    walks = []

    def walk(path):  # a workspace of a million files on a slow disk
        walks.append(path)
        time.sleep(3)
        return 0

    monkeypatch.setattr(workspace, "_walk", walk)
    ws.set_policy("dev", actor="user", concurrent=4)
    t = time.monotonic()
    ids = [cap_api.shell("date +%s.%N; sleep 1; date +%s.%N", wait=0).split()[0] for _ in range(4)]
    ends = [_until_ended(jid) for jid in ids]
    assert time.monotonic() - t < 2.8, ends  # before the first walk is over
    spans = [[float(x) for x in e.split("bytes)\n")[1].split()[:2]] for e in ends]
    assert max(a for a, _ in spans) < min(b for _, b in spans), spans  # all four at one time
    assert sum(p == ws.work for p in walks) == 1  # one walk, however many jobs


@needs_sandbox
def test_a_queued_job_says_what_it_waits_for(ws):
    ws.set_policy("dev", actor="user", concurrent=1)
    one = cap_api.shell("sleep 2; echo one", wait=0).split()[0]
    deadline = time.monotonic() + 10
    while ws.job(one)["state"] == "queued" and time.monotonic() < deadline:
        time.sleep(0.05)
    two, out = cap_api.shell("echo two", wait=0), cap_api.shell("echo three", wait=0)
    assert f"WAITS: container 'dev' runs 1 at once, over all of the user's conversations: {one} $ sleep 2; echo one" in two
    assert "1 more wait before this one" in out and "more wait before" not in two
    assert "\nthree\n" in _until_ended(out.split()[0]) and "WAITS" not in cap_api.job("check", one)


def test_a_store_claims_no_job_it_has_no_thread_for(ws, monkeypatch):
    ws.set_policy("dev", actor="user", concurrent=8)
    r, go = Runner(ws, workers=2, cgroups=False), threading.Event()
    monkeypatch.setattr(r, "_execute", lambda j: go.wait(10))
    ids = [ws.submit_command("true", actor="model") for _ in range(3)]
    try:
        assert r.poll() == 2 and sorted(ws.job(i)["state"] for i in ids) == ["queued", "running", "running"]
    finally:
        go.set()
        r.close()


def test_a_line_that_sleeps_first_is_told_what_it_holds(ws):
    assert "HINT: a line that begins by sleeping holds one of the places" in cap_api.shell("sleep 48; date", wait=0)
    assert "HINT" not in cap_api.shell("sleep 1; date", wait=0)


@needs_sandbox
def test_a_job_that_fills_the_workspace_is_stopped(ws, monkeypatch):
    monkeypatch.setattr(workspace.Size.__init__, "__defaults__", (0.5,))
    ws.size.every = 0.5
    ws.set_policy("dev", actor="user", disk_mb=2)
    out = _until_ended(cap_api.shell("sleep 2; head -c 5000000 /dev/zero > big; sleep 20", wait=0).split()[0])
    assert "stopped: the workspace went over the policy's 2 MB" in out


def _unboxed(monkeypatch, ws, leaf):
    """Runs of this store on the host itself, where no sandbox can stand inside another: the runner's own part is the real
    one. `leaf`: a folder in place of the run's cgroup."""
    made = Runner._spec

    def spec(self, j, jobdir):
        s = made(self, j, jobdir)
        s.cgroup = str(leaf)
        return s
    monkeypatch.setattr(Runner, "_spec", spec)
    monkeypatch.setattr(workspace.launcher, "start", lambda path, out, err: subprocess.Popen(
        ["sh", str(Path(path).parent / "script")], cwd=ws.work, stdout=out, stderr=err, start_new_session=True))


def test_a_run_leaves_what_it_took_and_how_near_the_disk_is_to_its_limit(ws, monkeypatch, tmp_path):
    from refhandbook.agents import usage

    for name, text in {"cpu.stat": "usage_usec 1500000\n", "memory.stat": "anon 1\ninactive_file 100\n", "memory.current": "4196", "memory.peak": "9000"}.items():
        (tmp_path / name).write_text(text)
    _unboxed(monkeypatch, ws, tmp_path)
    ws.set_policy("dev", actor="user", disk_mb=2)
    r = Runner(ws, cgroups=False)

    def ran(command):
        return ws.job(r.run_now(ws.submit_command(command, actor="model"))["id"])
    try:
        j = ran("sleep 0.7; echo hi")
        assert "error" not in j["attrs"], j["attrs"]["error"]
        assert (j["state"], j["attrs"]["cpu_s"], j["attrs"]["memory"]) == ("done", 1.5, 4096) and "DISK" not in cap_api._render(ws, j)
        assert ran("true")["attrs"]["memory"] == 9000  # over before it was looked at: the most the cgroup ever had
        (ws.work / "kept").write_bytes(b"x" * 1_800_000)
        ws.size._ended = float("-inf")  # the next measure is due
        ws.size.last()
        while ws.size.busy:
            time.sleep(0.02)
        j = ran("true")
        used, limit, age = j["attrs"]["disk"]
        assert used >= 1_800_000 and limit == 2 << 20 and age >= 0
        out = cap_api._render(ws, j)
        assert "DISK: /work holds 0.0 GB of the 0" in out and "(86%, measured" in out and "sys-leavings" in out
        # the site knows it before it has measured anything itself, and says it by container
        monkeypatch.setattr(usage, "_held", usage.OrderedDict())
        d = usage.disk(ws, time.time())
        assert (d["size"], d["busy"], d["full"], d["container"], d["limit"], d["by"]["dev"]) == (used, True, "near", "dev", 2 << 20, "near")
    finally:
        r.close()


@needs_sandbox
def test_a_script_runs_as_a_job_on_the_users_files(ws):
    cap_api.files("write", "nums.txt", text="3\n1\n2\n")
    cap_api.cap("add", kind="script", name="sum", spec={"interpreter": "python3"},
                               body="import sys\nprint(sum(int(x) for x in open(sys.argv[1])))\n"
                                    "open('/work/out.txt', 'w').write('ok')\n")
    out = cap_api.run("sum", ["/work/nums.txt"], wait=30)
    assert ": done (exit 0" in out and "--- stdout" in out and "\n6\n" in out + "\n"
    assert cap_api.files("read", "out.txt") == "ok"


@needs_sandbox
def test_a_script_calls_only_what_its_policy_shows(ws):
    cap_api.cap("add", kind="script", name="fetch", body="curl --version || echo no-curl; ls /usr/bin | wc -l\n")
    out = cap_api.run("fetch", wait=30)
    assert "no-curl" in out
    assert int(out.split("--- stdout")[1].split("\n")[2]) == len(ws.policy("default")["attrs"]["commands"])


@needs_sandbox
def test_a_long_job_runs_on_while_the_conversation_does_other_work(ws):
    cap_api.cap("add", kind="script", name="slow", body="sleep 2; echo finished\n")
    out = cap_api.run("slow", wait=0)
    jid = out.split()[0]
    assert ": queued" in out or ": running" in out
    assert "PROMISE" not in out and cap_api.BESIDE in out and f"job(action='check', id='{jid}')" in out
    cap_api.files("write", "meanwhile.txt", text="other work")
    out = _until_ended(jid)
    assert ": done" in out and "finished" in out
    assert jid in cap_api.job("list")


@needs_sandbox
def test_a_job_can_be_cancelled(ws):
    cap_api.cap("add", kind="script", name="forever", body="sleep 60\n")
    jid = cap_api.run("forever", wait=0).split()[0]
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        with cap_api._lock:  # the runner's threads share the store's connection
            if ws.job(jid)["state"] == "running":
                break
        time.sleep(0.1)
    cap_api.job("cancel", jid)
    out = _until_ended(jid, 20)
    assert ": cancelled" in out


def test_a_run_takes_at_most_what_its_policy_gives(ws):
    cap_api.cap("add", kind="script", name="s", body="true\n")
    assert ws.job(ws.submit("s", [], actor="model", timeout=1000))["attrs"]["timeout"] == 120
    with pytest.raises(WorkspaceError, match="above 0"):
        cap_api.run("s", timeout=0)


@needs_sandbox
def test_the_runner_unit_runs_jobs_queued_by_the_server(tmp_path, monkeypatch):
    monkeypatch.setenv("RHB_RUNNER", "external")
    users = tmp_path / "users"
    users.mkdir()
    hb = Handbook(users / "moonny.db")
    cap_api.configure(lambda: hb, threading.RLock())
    cap_api._spaces.clear()
    cap_api.cap("add", kind="script", name="hi", body="echo hi from the runner\n")
    out = cap_api.run("hi", wait=0.5)
    assert ": queued" in out  # nothing runs jobs in this process
    jid = out.split()[0]
    assert cli.main(["runner", "--data-dir", str(tmp_path), "--once"]) == 0
    w = Workspace(Handbook(users / "moonny.db"))
    assert w.job(jid)["state"] == "done" and w.output(w.job(jid)) == "hi from the runner\n"


@needs_sandbox
def test_an_update_starts_the_next_runner_beside_the_one_whose_job_goes_on_to_its_end(tmp_path):
    """What portal/deploy.py does with the runner's unit: the next one says it is at work, the one before is told to take
    nothing more (SIGUSR1). A job of its own runs on; what is asked for meanwhile the next one does at once."""
    import signal
    import socket
    import subprocess
    import sys

    users = tmp_path / "users"
    users.mkdir()
    w = Workspace(Handbook(users / "moonny.db"))
    ran = []

    def runner():
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.bind(str(tmp_path / f"ready{len(ran)}"))
            s.settimeout(30)
            ran.append(subprocess.Popen([sys.executable, "-m", "refhandbook.cli", "runner", "--data-dir", str(tmp_path)],
                                        env={**os.environ, "NOTIFY_SOCKET": s.getsockname()}, stderr=subprocess.DEVNULL))
            assert s.recv(100) == b"READY=1"
        return ran[-1]

    def state(jid, was, seconds=20):
        end = time.time() + seconds
        while time.time() < end and w.job(jid)["state"] in was:
            time.sleep(0.05)
        return w.job(jid)
    try:
        first = runner()
        long = w.submit_command("sleep 4; echo to the end", actor="model")
        assert state(long, ["queued"])["state"] == "running"
        second = runner()
        first.send_signal(signal.SIGUSR1)
        time.sleep(0.6)
        short = w.submit_command("echo at once", actor="model")
        done = state(short, ["queued", "running"])
        assert done["state"] == "done" and w.output(done) == "at once\n"
        assert w.job(long)["state"] == "running" and first.poll() is None  # neither waited for the other
        done = state(long, ["running"])
        assert done["state"] == "done" and w.output(done) == "to the end\n" and w.job(short)["attrs"]["runner"] != done["attrs"]["runner"]
        assert first.wait(10) == 0 and second.poll() is None  # it went by itself: nothing failed, so nothing starts it again
    finally:
        for p in ran:
            p.terminate()
            p.wait(20)


def test_a_call_that_waits_for_a_job_answers_at_once_when_the_server_is_replaced(ws, monkeypatch):
    jid = ws.submit_command("sleep 60", actor="model")
    monkeypatch.setattr(cap_api, "LEAVING", threading.Event())
    threading.Timer(0.3, cap_api.LEAVING.set).start()
    began = time.monotonic()
    with cap_api._lock:  # as a call holds it
        assert cap_api._wait(ws, jid, 50)["state"] == "queued"
    assert time.monotonic() - began < 2


def test_a_job_whose_runner_died_is_lost(ws):
    cap_api.cap("add", kind="script", name="s", body="true\n")
    jid = ws.submit("s", [], actor="model")
    r = Runner(ws)
    j = ws.job(jid)
    ws.g.update_node(jid, actor="kernel", state="running", expect=j["version"], attrs={"lease": time.time() - 1})
    assert r.reap_lost() == 1 and ws.job(jid)["state"] == "lost"
    r.close()


@needs_sandbox
def test_through_the_server_a_waiting_run_does_not_hold_up_other_calls(tmp_path, monkeypatch):
    import asyncio

    from refhandbook import server

    monkeypatch.setenv("RHB_RUNNER", "inprocess")
    hb = Handbook(tmp_path / "s.db")
    monkeypatch.setattr(server, "_handbook", hb)
    cap_api.configure(server.handbook, server._CALLS)
    cap_api._spaces.clear()
    tools = {t.name for t in asyncio.run(server.make().list_tools())}
    assert {"cap", "shell", "files", "job", "run"} <= tools and not any(t.startswith("sandbox_") for t in tools)

    async def call(tool, **arguments):
        return (await server.make().call_tool(tool, arguments)).content[0].text

    asyncio.run(call("cap", action="add", kind="script", name="slow", body="sleep 2; echo done-slow\n"))
    done = {}

    def slow():
        done["run"] = asyncio.run(call("run", name="slow", wait=20))
        done["run_at"] = time.monotonic()

    t = threading.Thread(target=slow)
    t.start()
    time.sleep(0.5)
    asyncio.run(call("files", action="read"))
    other_at = time.monotonic()
    t.join(30)
    assert "done-slow" in done["run"] and other_at < done["run_at"]
    for runner, _ in cap_api._runners.values():
        runner.close()
    cap_api._runners.clear()


def test_a_name_swapped_to_a_symlink_never_leads_the_host_outside(ws, tmp_path):
    """The sandbox writes the workspace while the host reads it: a job swapping a file for a symlink
    (the review's race) must never make read/write/remove act outside."""
    outside = tmp_path / "secret"
    outside.write_text("SECRET")
    (tmp_path / "outdir").mkdir()
    stop = threading.Event()

    def swapper():
        f, link, tmp = ws.work / "f", ws.work / "f.link", ws.work / "f.tmp"
        d, dlink = ws.work / "d", ws.work / "d.link"
        while not stop.is_set():
            for real, l, target in ((f, link, outside), (d, dlink, tmp_path / "outdir")):
                try:
                    if not l.is_symlink():
                        os.symlink(target, l)
                    if real.is_dir() or not real.exists():
                        real.mkdir(exist_ok=True) if real == d else real.write_text("inside")
                    os.rename(l, tmp)
                    os.rename(real, l)
                    os.rename(tmp, real)
                except OSError:
                    pass

    t = threading.Thread(target=swapper)
    t.start()
    try:
        for _ in range(3000):
            try:
                assert "SECRET" not in ws.read("f")
            except WorkspaceError:
                pass
            try:
                ws.write("d/planted", "x")
            except WorkspaceError:
                pass
    finally:
        stop.set()
        t.join()
    assert outside.read_text() == "SECRET"
    assert not (tmp_path / "outdir" / "planted").exists()


def test_a_fifo_or_device_is_refused_at_once(ws):
    os.mkfifo(ws.work / "p")
    t0 = time.monotonic()
    with pytest.raises(WorkspaceError, match="not a regular file|special"):
        ws.read("p")
    with pytest.raises(WorkspaceError):
        ws.write("p", "x")
    assert time.monotonic() - t0 < 1


def test_removing_a_symlink_removes_the_link(ws, tmp_path):
    target = tmp_path / "keep"
    target.write_text("keep")
    os.symlink(target, ws.work / "l")
    ws.remove("l")
    assert target.read_text() == "keep" and not (ws.work / "l").is_symlink()


@needs_sandbox
def test_what_a_build_makes_runs_only_under_exec_work_and_the_refusal_says_why(ws, monkeypatch):
    monkeypatch.setenv("RHB_CGROUPS", "0")
    body = ("cd /work; printf '#!/bin/sh\\necho ran-work\\n' > x; chmod +x x; ./x; "
            "printf '#!/bin/sh\\necho ran-tmp\\n' > /tmp/y; chmod +x /tmp/y; /tmp/y\n")
    ws.set_policy("build", actor="user", commands=["*"])
    cap_api.cap("add", kind="script", name="b", spec={"policy": "build"}, body=body)
    out = cap_api.run("b", wait=30)
    assert "ran-work" not in out and "ran-tmp" not in out and "HINT: policy 'build'" in out
    assert "./x: Permission denied" in out and "/tmp/y: Permission denied" in out
    assert "action='add'" in out  # the user's policy: the model proposes one of its own
    out = cap_api.cap("add", kind="policy", name="build-exec", spec={"commands": ["*"], "exec_work": True})
    assert "PROPOSED" in out and "running what is built" in out  # the model asks; the user decides
    ws.set_policy("build", actor="user", commands=["*"], exec_work=True)
    out = cap_api.run("b", wait=30)
    assert "ran-work" in out and "ran-tmp" in out and "HINT" not in out


def test_a_recipe_unpacks_with_modes_as_roots_files(tmp_path, monkeypatch):
    """A layer build runs as root of a namespace mapping uid 0 alone: chown to the publisher's uid
    fails there, and must not cost the files their modes (a node that cannot run)."""
    import importlib.util
    import io
    import tarfile
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "fetch", Path(__file__).resolve().parents[2] / "src/refhandbook/agents/recipes/fetch.py")
    fetch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fetch)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        data = b"#!/bin/sh\necho hi\n"
        ti = tarfile.TarInfo("node-v1/bin/node")
        ti.size, ti.mode, ti.uid, ti.gid, ti.uname = len(data), 0o755, 1001, 1001, "build"
        tf.addfile(ti, io.BytesIO(data))
    buf.seek(0)
    owners = []

    def chown(path, uid, gid, *a, **k):  # what an unmapped uid gets in the build's namespace
        owners.append(uid)
        if uid != 0:
            raise OSError(22, "Invalid argument")

    monkeypatch.setattr(os, "geteuid", lambda: 0)
    monkeypatch.setattr(os, "chown", chown)
    monkeypatch.setattr(os, "lchown", chown, raising=False)
    fetch.unpack(buf, str(tmp_path / "node"), 1)
    assert owners == [0]
    assert os.stat(tmp_path / "node" / "bin" / "node").st_mode & 0o777 == 0o755


def test_recipe_json_selector_rejects_code_and_selects_lts(monkeypatch, capsys):
    import importlib.util
    import io
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "fetch_json", Path(__file__).resolve().parents[2] / "src/refhandbook/agents/recipes/fetch.py")
    fetch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fetch)
    monkeypatch.setattr(fetch, "get", lambda url: io.BytesIO(
        b'[{"version":"v1","lts":false},{"version":"v2","lts":"Active"}]'))
    monkeypatch.setattr(fetch.sys, "argv", ["fetch.py", "--json", "https://example.test", "latest-lts-version"])
    fetch.main()
    assert capsys.readouterr().out.strip() == "v2"
    monkeypatch.setattr(fetch.sys, "argv", ["fetch.py", "--json", "https://example.test", "__import__('os').system('false')"])
    with pytest.raises(SystemExit, match="JSON key"):
        fetch.main()



def test_recipe_rejects_links_outside_extraction_root(tmp_path):
    import importlib.util
    import io
    import tarfile
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "fetch_links", Path(__file__).resolve().parents[2] / "src/refhandbook/agents/recipes/fetch.py")
    fetch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fetch)
    for kind, link in ((tarfile.SYMTYPE, "../../../outside"), (tarfile.LNKTYPE, "pkg/../../outside")):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tf:
            member = tarfile.TarInfo("pkg/bin/escape")
            member.type, member.linkname = kind, link
            tf.addfile(member)
        buf.seek(0)
        with pytest.raises(ValueError, match="escapes destination"):
            fetch.unpack(buf, str(tmp_path / "out"), 1)
        assert not (tmp_path / "outside").exists()



def test_recipe_keeps_safe_relative_links(tmp_path):
    import importlib.util
    import io
    import tarfile
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "fetch_safe_links", Path(__file__).resolve().parents[2] / "src/refhandbook/agents/recipes/fetch.py")
    fetch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fetch)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        data = b"node binary"
        file = tarfile.TarInfo("pkg/bin/node")
        file.size = len(data)
        tf.addfile(file, io.BytesIO(data))
        symlink = tarfile.TarInfo("pkg/bin/npm")
        symlink.type, symlink.linkname = tarfile.SYMTYPE, "node"
        tf.addfile(symlink)
        hardlink = tarfile.TarInfo("pkg/bin/npx")
        hardlink.type, hardlink.linkname = tarfile.LNKTYPE, "pkg/bin/node"
        tf.addfile(hardlink)
    buf.seek(0)
    fetch.unpack(buf, str(tmp_path / "layer"), 1)
    assert (tmp_path / "layer/bin/npm").read_bytes() == b"node binary"
    assert (tmp_path / "layer/bin/npx").read_bytes() == b"node binary"


def test_what_names_no_container_is_under_the_development_one(ws):
    """The default policy may be out of force: a script or a unit that names none goes where a line of the shell does."""
    assert ws.container() == "dev"
    ws.caps.remove("policy", "default", actor="user")
    cap_api.cap("add", kind="script", name="plain", spec={"interpreter": "sh"}, body="echo hi\n")
    ws.put_script("put", "echo hi\n", actor="user")
    cap_api.cap("add", kind="layer", name="unit", body="true\n")
    for kind, name in (("script", "plain"), ("script", "put"), ("layer", "unit")):
        assert ws.caps.history(kind, name)[-1]["spec"]["policy"] == "dev", name
    with pytest.raises(WorkspaceError, match="no policy 'default' in force"):  # one that is named is never replaced
        cap_api.cap("add", kind="script", name="named", spec={"interpreter": "sh", "policy": "default"}, body="echo hi\n")


def test_a_build_seen_before_it_is_committed_is_not_forgotten(ws, tmp_path, monkeypatch):
    """A unit's build is queued inside the change of its record; the runner, another process, may see the marker first."""
    monkeypatch.setenv("RHB_RUNNER", "external")
    r = Runner(Workspace(Handbook(tmp_path / "u.db")), cgroups=False)
    with ws.g.tx():
        cap_api.cap("add", kind="layer", name="unit", body="true\n", spec={"policy": "dev"})
        jid = ws.caps.get("layer", "unit")["attrs"]["building"]
        marker = ws.base / "queue" / jid[4:]
        assert marker.exists() and r._claim() is None and marker.exists()
    assert (r._claim() or {}).get("id") == jid
    # and one whose marker went is found again from the store
    cap_api.job("cancel", jid)
    again = ws.submit_command("true", actor="model")
    (ws.base / "queue" / again[4:]).unlink()
    assert r._claim() is None
    r.reap_lost()
    assert (r._claim() or {}).get("id") == again
    r.close()


def _give(monkeypatch, **scripts):
    monkeypatch.setattr(workspace, "given_scripts", lambda: {
        n.replace("_", "-"): ({"interpreter": "sh", "policy": "dev", "description": n, "form": "inspect", "inputs": {}, "outputs": {"n": "integer"}}, b)
        for n, b in scripts.items()})


def test_a_script_everyone_has_follows_the_server_until_the_user_changes_it(ws, monkeypatch):
    _give(monkeypatch, look="echo 1\n", count="echo 1\n", gone="echo 1\n")
    ws.follow()
    body = lambda n: ws.g.get_blob(ws.script(n)["attrs"]["blob"]).decode()  # noqa: E731
    assert [ws.caps.find("script", n)["author"] for n in ("look", "count", "gone")] == ["kernel"] * 3
    ws.caps.update("script", "count", body="echo mine\n", actor="user")
    ws.caps.remove("script", "gone", actor="user", why="not wanted")
    _give(monkeypatch, look="echo 2\n", count="echo 2\n", gone="echo 2\n")
    ws.follow()
    assert (body("look"), body("count")) == ("echo 2\n", "echo mine\n")
    assert ws.caps.find("script", "gone")["state"] == "retired"


def test_a_script_whose_container_has_not_what_it_needs_waits_and_is_said_once(ws, monkeypatch):
    monkeypatch.setattr(workspace, "given_scripts", lambda: {"look": ({"interpreter": "no-such-interpreter", "policy": "dev"}, "x\n")})
    said = lambda: ws.g.db.execute("SELECT count(*) FROM k_log WHERE event LIKE 'script look not given%'").fetchone()[0]  # noqa: E731
    ws.follow()
    assert ws.caps.find("script", "look") is None and said() == 1
    now = time.time()
    monkeypatch.setattr(workspace.time, "time", lambda: now + 3700)
    ws.follow()
    assert said() == 1


def test_the_scripts_that_are_given_are_whole():
    given = workspace.given_scripts()
    spec, body = given["screen-check"]
    assert set(spec["outputs"]) >= {"overflow", "contrast", "focus", "report", "sheet"} and "chromium" in body


def test_a_store_that_is_opened_again_is_not_written(ws):
    """What a package defines is written once, and again only when it says something else: each time was four lines of the log and
    every rule read anew, at every command."""
    g = ws.g
    seen = lambda: (g.rules_rev(), g.db.execute("SELECT count(*), max(rowid) FROM k_log").fetchone()[:], g.db.total_changes)  # noqa: E731
    before = seen()
    Workspace(ws.hb)
    assert seen() == before
    g.package("sandbox", lambda: g.define_type("policy", "node", actor="kernel", pkg="sandbox", description="Another."), "another")
    assert g.get_type("policy")["description"] == "Another."
    Workspace(ws.hb)
    assert g.get_type("policy")["description"] == TYPES["policy"]["description"]
