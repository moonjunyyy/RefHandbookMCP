"""One Lean file checked for a page of the site (agents/prove.py, POST /agents/api/v1/lean): in the person's own container,
apart from their files, and read back so that nothing Lean did not prove is taken as proved."""

from __future__ import annotations

import base64
import hashlib
import threading
import time

import pytest

from refhandbook import Handbook, cap_api, graphs
from refhandbook.agents import prove
from refhandbook.agents.workspace import Runner, Workspace, WorkspaceError

from .test_agents_api import call
from .test_remote import accounts, built, cfg, client, key  # noqa: F401 — fixtures

TEXT = "theorem a : (1 : Nat) = 1 := by rfl\n"


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setenv("RHB_RUNNER", "external")
    hb = Handbook(tmp_path / "u.db")
    cap_api.configure(lambda: hb, threading.RLock())
    cap_api._spaces.clear()
    yield cap_api.W()
    cap_api._runners.clear()
    graphs.bind(None)


def ended(ws, jid, code, out="", **attrs):
    ws.g.update_node(jid, actor="kernel", state="done" if code == 0 else "failed",
                     attrs={"exit": code, "stdout": ws.g.put_blob(out.encode()), **attrs})
    return ws.job(jid)


def test_the_file_is_checked_in_the_usual_container_with_none_of_the_persons_folders_and_no_way_out(ws, tmp_path, monkeypatch):
    held = tmp_path / "data" / ws.owner / "workspace"
    held.mkdir(parents=True)
    monkeypatch.setenv("RHB_SANDBOX_MOUNTS", str(tmp_path / "data" / "{user}"))
    ws.set_policy("dev", actor="user", commands=["sh", "base64", "cat", "head"], network=True,
                  mounts=[{"source": str(held), "target": "/Workspace", "rw": True}])
    runner = Runner(ws, cgroups=False)
    try:
        plain = runner._spec(ws.job(ws.submit_command("true", actor="user")), tmp_path / "plain")
        apart = runner._spec(ws.job(prove.ask(ws, TEXT)), tmp_path / "apart")
    finally:
        runner.close()
    assert plain.binds_rw and plain.network and plain.work == str(ws.work)  # what a command of theirs has
    assert not apart.binds_rw and not apart.network and apart.egress_port is None
    assert apart.work == str(tmp_path / "apart" / "work") and [d for _, d in apart.binds_ro] == ["/job/script"]


def test_the_command_carries_the_file_byte_for_byte(ws):
    text = "-- EOF\nEOF\n'\"$(x)` · ∀ x, x ∈ S\n"
    j = ws.job(prove.ask(ws, text))
    script = ws.g.get_blob(j["attrs"]["blob"]).decode()
    body = script.split("<<'EOF'\n", 1)[1].split("\nEOF\n", 1)[0]
    assert base64.b64decode(body).decode() == text
    assert j["attrs"]["asks"] == hashlib.sha256(text.encode()).hexdigest()
    for bad, why in (("  \n", "the Lean file"), ("x" * (prove.MAX_TEXT + 1), "at most")):
        with pytest.raises(WorkspaceError, match=why):
            prove.ask(ws, bad)


def test_the_report_names_the_file_and_keeps_every_line_that_refuses(ws):
    sha = hashlib.sha256(TEXT.encode()).hexdigest()
    assert prove.report(ws, ended(ws, prove.ask(ws, TEXT), 0, "ask.lean:1:2: warning: unused\n")) == f"# checked {sha} exit=0\n"
    out = ("ask.lean:5:2: warning: 'rfl' tactic does nothing\nask.lean:10:31: error: unsolved goals\na b : ℤ\n⊢ a + b = a\n"
           "ask.lean:12:4: error(lean.unknownIdentifier): Unknown identifier `foo`\n")
    assert prove.report(ws, ended(ws, prove.ask(ws, TEXT), 1, out)).splitlines() == [
        f"# checked {sha} exit=1", "ask.lean:10:31: error: unsolved goals",
        "ask.lean:12:4: error(lean.unknownIdentifier): Unknown identifier `foo`"]
    # a proof left open ends well, and proves nothing
    assert "sorry" in prove.report(ws, ended(ws, prove.ask(ws, TEXT), 0, "ask.lean:2:8: warning: declaration uses 'sorry'\n"))
    # refused with no line that says where: still refused
    assert "error: Lean ended with 1" in prove.report(ws, ended(ws, prove.ask(ws, TEXT), 1, "something else\n"))


def test_what_lean_did_not_say_is_not_reported(ws):
    with pytest.raises(WorkspaceError, match="Lean 이 없습니다"):
        prove.report(ws, ended(ws, prove.ask(ws, TEXT), prove.NO_LEAN))
    for code, more in ((124, {}), (137, {}), (0, {"error": "stopped: over the disk"}), (None, {"cancelled": True})):
        with pytest.raises(WorkspaceError, match="끝까지 돌지 못했습니다"):
            prove.report(ws, ended(ws, prove.ask(ws, TEXT), code, **more))


def test_a_page_asks_and_is_answered_with_the_report(client, cfg, monkeypatch):  # noqa: F811
    assert call(client, "POST", "/lean", {"text": TEXT}, write_header=False).status_code == 403
    assert call(client, "POST", "/lean", {"text": 3}).status_code == 400
    db = cfg.data_dir / "users" / "moon.db"

    def runner():  # the runner's unit is another process: it answers the first job it finds
        for _ in range(200):
            time.sleep(0.05)
            space = Workspace(Handbook(db))
            live = [j for j in space.jobs() if j["state"] == "queued"]
            if live:
                ended_ = {"exit": 1, "stdout": space.g.put_blob(b"ask.lean:1:4: error: no\n")}
                space.g.update_node(live[0]["id"], actor="kernel", state="running", attrs={})
                space.g.update_node(live[0]["id"], actor="kernel", state="failed", attrs=ended_)
                return
    th = threading.Thread(target=runner)
    th.start()
    r = call(client, "POST", "/lean", {"text": TEXT})
    th.join()
    assert r.status_code == 200, r.text
    assert r.json()["report"].splitlines()[1:] == ["ask.lean:1:4: error: no"]
    monkeypatch.setattr(prove, "WAIT", 0.1)
    r = call(client, "POST", "/lean", {"text": TEXT})
    assert r.status_code == 504 and r.json()["error"]["code"] == "late"
    assert Workspace(Handbook(db)).jobs()[0]["state"] == "cancelled"  # nothing goes on that no one waits for
