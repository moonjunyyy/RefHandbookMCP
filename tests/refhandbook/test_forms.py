"""Forms (agents/forms.py): a script fills a form's blanks — its inputs, its outputs, a pass condition fixed when it
is registered — sees only its declared inputs, and leaves only its declared outputs."""

import json
import os
import sys
import threading
from pathlib import Path

import pytest

from refhandbook import Handbook, cap_api, graphs
from refhandbook.agents import forms
from refhandbook.agents import workspace as wsmod
from refhandbook.agents.forms import FormError
from refhandbook.agents.workspace import Runner, WorkspaceError
from refhandbook.kernel.capabilities import CapError
from refhandbook.kernel.packages import work

from .conftest import Work


@pytest.fixture(autouse=True)
def _forms_on(monkeypatch):
    monkeypatch.setattr(forms, "REQUIRED", True)


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setenv("RHB_RUNNER", "external")  # nothing runs unless a test runs it
    hb = Handbook(tmp_path / "u.db")
    cap_api.configure(lambda: hb, threading.RLock())
    cap_api._spaces.clear()
    yield cap_api.W()
    cap_api._runners.clear()
    graphs.bind(None)


TEST_SPEC = {"form": "test", "interpreter": "sh", "inputs": {"suite": "dir", "note": "text"},
             "outputs": {"passed": "integer", "failed": "integer", "report": "file"}, "condition": "failed == 0"}


# ── the condition ────────────────────────────────────────────────────────

def test_a_condition_is_read_never_executed():
    assert forms.evaluate("failed == 0 and passed >= 3", {"failed": 0, "passed": 3})
    assert not forms.evaluate("abs(loss - 0.1) < 1e-3 or ok == true", {"loss": 0.5, "ok": False})
    for bad in ("__import__('os')", "a.b", "[1]", "lambda: 1", "x if y else z", "2 ** 3", "open('f')"):
        with pytest.raises(FormError):
            forms.parse_condition(bad)
    with pytest.raises(FormError, match="arithmetic in a condition is on numbers"):
        forms.evaluate("name * 1000000 == ''", {"name": "x"})


# ── the forms, and scripts that fill them ───────────────────────────────

def test_the_test_and_compute_forms_are_seeded_and_a_models_form_waits_for_the_user(ws):
    assert "form compute" in cap_api.cap("list", kind="form") and "form test" in cap_api.cap("list", kind="form")
    out = cap_api.cap("add", kind="form", name="convert", spec={"inputs": ["file"], "outputs": ["file"]})
    assert "PROPOSED" in out and "only the user sets one" in out


def test_a_script_without_a_form_waits_for_the_user_and_one_that_fills_a_form_is_in_force_at_once(ws):
    out = cap_api.cap("add", kind="script", name="loose", body="python3 -c 'print(1)'\n")
    assert "PROPOSED" in out and "without a form" in out
    out = cap_api.cap("add", kind="script", name="suite", spec=dict(TEST_SPEC), body="true\n")
    assert "added" in out and "PROPOSED" not in out
    assert ws.script("suite")["attrs"]["condition"] == "failed == 0"


@pytest.mark.parametrize("change, said", [
    ({"condition": ""}, "pass condition is fixed now"),
    ({"condition": "1 == 1"}, "reads none of them"),
    ({"condition": "missing == 0"}, "not a value output"),
    ({"outputs": {}}, "declares what it leaves"),
    ({"inputs": {"Suite": "dir"}}, "a lowercase letter"),
    ({"inputs": {"suite": "socket"}}, "not a type this form takes"),
    ({"test": {"args": [], "expect": "ok"}}, "no self-test"),
])
def test_a_script_that_does_not_fill_its_form_is_refused(ws, change, said):
    with pytest.raises(CapError, match=said):
        ws.caps.add("script", "bad", spec={**TEST_SPEC, **change}, body="true\n", actor="model")


def test_a_one_shot_form_is_not_kept_under_a_name(ws):
    with pytest.raises(CapError, match="run once and not kept under a name"):
        ws.caps.add("script", "calc", spec={"form": "compute", "outputs": {"x": "number"}}, body="true\n", actor="model")


# ── a run: declared inputs in ────────────────────────────────────────────

def _suite(ws):
    ws.caps.add("script", "suite", spec=dict(TEST_SPEC), body="true\n", actor="model")
    (ws.work / "repo").mkdir()
    (ws.work / "repo" / "t.py").write_text("x = 1\n")


def test_a_run_gives_every_declared_input_by_name_and_nothing_else(ws):
    _suite(ws)
    with pytest.raises(WorkspaceError, match="missing note"):
        ws.submit("suite", actor="model", inputs={"suite": "repo"})
    with pytest.raises(WorkspaceError, match="not declared extra"):
        ws.submit("suite", actor="model", inputs={"suite": "repo", "note": "n", "extra": "x"})
    with pytest.raises(WorkspaceError, match="takes its inputs by name"):
        ws.submit("suite", ["repo"], actor="model", inputs={"suite": "repo", "note": "n"})
    with pytest.raises(WorkspaceError, match="is a file, not a dir"):
        ws.submit("suite", actor="model", inputs={"suite": "repo/t.py", "note": "n"})
    jid = ws.submit("suite", actor="model", inputs={"suite": "@repo", "note": "the quick run"})
    a = ws.job(jid)["attrs"]
    assert a["form"] == "test" and a["condition"] == "failed == 0"
    assert sorted(a["inputs"], key=lambda i: i["name"]) == [{"name": "note", "type": "text", "value": "the quick run"},
                                                          {"name": "suite", "type": "dir", "value": "repo"}]


def test_a_formed_run_has_its_own_work_its_inputs_under_in_and_no_mount_of_the_policy(ws, tmp_path):
    _suite(ws)
    jid = ws.submit("suite", actor="model", inputs={"suite": "repo", "note": "the quick run"})
    r = Runner(ws)
    try:
        spec = r._spec(ws.job(jid), tmp_path / "job")
    finally:
        r.close()
    assert spec.work == str(tmp_path / "job" / "work") and spec.work != str(ws.work)
    assert (tmp_path / "job" / "work" / "in" / "note").read_text() == "the quick run"
    assert (tmp_path / "job" / "work" / "out").is_dir()
    assert (str(ws.work / "repo"), "/work/in/suite") in spec.binds_ro
    assert "/work/in/suite" in spec.bind_ids and spec.env["OUT"] == "/work/out" and spec.argv[2:] == []
    assert not spec.binds_rw


# ── a run: declared outputs out ──────────────────────────────────────────

def _out(tmp_path: Path, files: dict[str, bytes]) -> str:
    work_ = tmp_path / "w"
    (work_ / "out").mkdir(parents=True)
    for name, data in files.items():
        (work_ / "out" / name).write_bytes(data)
    return str(work_)


def test_what_a_run_leaves_is_read_against_its_outputs_and_judged_by_the_server(tmp_path):
    w = _out(tmp_path, {"values.json": json.dumps({"passed": 7, "failed": 0, "extra": 1}).encode(),
                        "report.txt": b"ok\n", "scratch.bin": b"\0"})
    got = forms.collect(w, {"passed": "integer", "failed": "integer", "report": "file"}, "failed == 0")
    assert got["errors"] == [] and got["values"] == {"passed": 7, "failed": 0}
    assert got["verdict"] == {"passed": True, "condition": "failed == 0"}
    assert got["files"] == {"report": ("report.txt", b"ok\n")} and set(got["dropped"]) == {"extra", "scratch.bin"}


def test_a_run_that_did_not_fill_its_outputs_says_what_is_missing(tmp_path):
    w = _out(tmp_path, {"values.json": json.dumps({"passed": 1.5}).encode()})
    got = forms.collect(w, {"passed": "integer", "failed": "integer", "report": "file"}, "failed == 0")
    assert got["verdict"] is None
    assert any("not a integer" in e for e in got["errors"]) and any("no failed" in e for e in got["errors"])
    assert any("file output report: none" in e for e in got["errors"])


def test_a_link_left_in_out_is_not_followed(tmp_path):
    secret = tmp_path / "secret"
    secret.write_text('{"failed": 0}')
    w = _out(tmp_path, {})
    os.symlink(secret, Path(w) / "out" / "values.json")
    got = forms.collect(w, {"failed": "integer"}, "failed == 0")
    assert got["values"] == {} and got["errors"] and "not a regular file" in got["errors"][0]


EMULATOR = r"""
import json, os, sys
spec = json.load(open(sys.argv[1]))
out = os.path.join(spec["work"], "out")
assert os.path.exists(os.path.join(spec["work"], "in", "note"))
json.dump({"passed": 3, "failed": 1}, open(os.path.join(out, "values.json"), "w"))
open(os.path.join(out, "report.md"), "w").write("# 3 passed, 1 failed\n")
open(os.path.join(spec["work"], "stray.txt"), "w").write("left behind")
print("anything the script printed")
"""


def test_the_runner_keeps_the_declared_outputs_and_the_servers_verdict_and_drops_the_rest(ws, monkeypatch):
    _suite(ws)
    w = Work(ws.hb)
    w.E = w.topic()
    out = cap_api.run("suite", inputs={"suite": "repo", "note": "n"}, wait=0, session=w.s, topic="geo",
                      why="does the suite pass")
    jid = out.split()[0]
    monkeypatch.setattr(wsmod.sandbox, "command", lambda p: [sys.executable, "-I", "-c", EMULATOR, p])
    r = Runner(ws)
    try:
        j = r.run_now(jid)
    finally:
        r.close()
    a = j["attrs"]
    assert j["state"] == "done" and a["values"] == {"passed": 3, "failed": 1}
    assert a["verdict"] == {"passed": False, "condition": "failed == 0"}
    assert "stdout" not in a and "stderr" not in a and a["files"]["report"]["name"] == "report.md"
    assert ws.g.get_blob(a["files"]["report"]["blob"]) == b"# 3 passed, 1 failed\n"
    shown = cap_api.job("check", jid)
    assert "VERDICT FAILED — failed == 0 (judged by the server)" in shown and "anything the script printed" not in shown
    plan = ws.g.node(ws.g.edges(type_=work.AWAITS, dst=jid)[0]["src"])
    assert plan["attrs"]["status"].endswith("done — failed: failed == 0")
    assert not (ws.work / "stray.txt").exists()


# ── a one-shot ───────────────────────────────────────────────────────────

def test_a_one_shot_leaves_no_record_and_run_again_it_asks_for_a_name(ws):
    (ws.work / "data.csv").write_text("1\n2\n")
    body = "python3 -c 'print(1)'\n"
    out = cap_api.run("compute", body=body, inputs={"data": "@data.csv", "k": "3"}, outputs={"mean": "number"}, wait=0)
    jid = out.split()[0]
    a = ws.job(jid)["attrs"]
    assert a["form"] == "compute" and a["policy"] == "default" and a["inputs"][0] == {
        "name": "data", "type": "file", "value": "data.csv"} and a["inputs"][1]["type"] == "text"
    assert "compute" not in cap_api.cap("list", kind="script")
    out = cap_api.run("", body=body, outputs={"mean": "number"}, wait=0)
    assert out.startswith("AGAIN: the one-shot compute:") and "has run 2 times" in out
    with pytest.raises(CapError, match="not a one-shot"):
        cap_api.run("test", body=body, outputs={"ok": "bool"}, wait=0)
