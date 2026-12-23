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
    assert sorted(a["inputs"], key=lambda i: i["name"]) == [
        {"name": "note", "type": "text", "value": "the quick run", "at": "/work/in/note"},
        {"name": "suite", "type": "dir", "value": "repo", "at": "/work/in/suite"}]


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
        "name": "data", "type": "file", "value": "data.csv", "at": "/work/in/data"} and a["inputs"][1]["type"] == "text"
    assert "compute" not in cap_api.cap("list", kind="script")
    out = cap_api.run("", body=body, outputs={"mean": "number"}, wait=0)
    assert out.startswith("AGAIN: the one-shot compute:") and "has run 2 times" in out
    with pytest.raises(CapError, match="not a one-shot"):
        cap_api.run("test", body=body, outputs={"ok": "bool"}, wait=0)


# ── where an input stands, the standard streams, the arguments ──────────────────────────

EDIT_SPEC = {"form": "edit", "interpreter": "sh", "outputs": {"log": "file"}, "stdout": "log",
             "inputs": {"vault": {"type": "dir_rw", "at": "/Vault", "from": "/Vault"},
                        "args": {"type": "text", "from": ""}}, "args_from": "args"}


@pytest.mark.parametrize("change, said", [
    ({"inputs": {"x": {"type": "dir", "at": "/etc"}}}, "the system's"),
    ({"inputs": {"x": {"type": "dir", "at": "/work/out/x"}}}, "the run's in or out folder"),
    ({"inputs": {"x": {"type": "dir", "at": "/work"}}}, "only a folder it may change"),
    ({"inputs": {"x": {"type": "dir", "at": "../up"}}}, "absolute path"),
    ({"inputs": {"x": {"type": "text", "at": "/Vault"}}}, "a text is read from"),
    ({"stdout": "passed"}, "stdout names a file output"),
    ({"counts": {"report": "PASS"}}, "an integer output is counted"),
    ({"counts": {"passed": "("}}, "counts passed"),
    ({"args_from": "suite"}, "args_from names a text input"),
    ({"inputs": {"x": "dir_rw"}}, "not a type this form takes"),
])
def test_where_an_input_stands_and_what_the_streams_give_are_checked(ws, change, said):
    with pytest.raises(CapError, match=said):
        ws.caps.add("script", "bad", spec={**TEST_SPEC, **change}, body="true\n", actor="model")


def test_a_folder_of_a_policys_mount_stands_where_the_body_reads_it_and_a_changeable_one_only_where_the_mount_is(
        ws, tmp_path, monkeypatch):
    from refhandbook.agents import capkinds

    vault = tmp_path / "vault"
    (vault / "notes").mkdir(parents=True)
    ro = {"value": False}
    monkeypatch.setattr(ws, "_policy_mounts", lambda name: [{"source": "v", "target": "/Vault", "rw": True}])
    monkeypatch.setattr(capkinds, "mount_resolve", lambda w, source: (str(vault), ro["value"]))
    ws.caps.add("script", "tidy", spec=dict(EDIT_SPEC), body="true\n", actor="model")
    assert ws.resolve_input("/Vault/notes", "dir", "default") == str(vault / "notes")
    jid = ws.submit("tidy", actor="model", inputs={"args": "--dry 'two words'"})
    r = Runner(ws)
    try:
        spec = r._spec(ws.job(jid), tmp_path / "job")
    finally:
        r.close()
    assert (str(vault), "/Vault") in spec.binds_rw and spec.argv[2:] == ["--dry", "two words"]
    ro["value"] = True
    with pytest.raises(WorkspaceError, match="is read-only"):
        ws.submit("tidy", actor="model")
    with pytest.raises(WorkspaceError, match="neither a path of the workspace nor under a mount"):
        ws.resolve_input("/Elsewhere", "dir", "default")


COUNTED = r'''
import json, sys
spec = json.load(open(sys.argv[1]))
print("A1 holds: PASS"); print("A2 holds: PASS"); print("B1 off by 1e-3: FAIL"); print("done")
'''


def test_a_test_counted_from_its_output_is_judged_by_the_server_and_keeps_its_output_as_a_file(ws, monkeypatch):
    ws.caps.add("script", "marks", body="true\n", actor="model", spec={
        "form": "test", "interpreter": "sh", "outputs": {"log": "file", "passed": "integer", "failed": "integer"},
        "stdout": "log", "counts": dict(forms.VERDICT), "condition": "failed == 0 and passed > 0"})
    jid = ws.submit("marks", actor="model")
    monkeypatch.setattr(wsmod.sandbox, "command", lambda p: [sys.executable, "-I", "-c", COUNTED, p])
    r = Runner(ws)
    try:
        a = r.run_now(jid)["attrs"]
    finally:
        r.close()
    assert a["values"] == {"passed": 2, "failed": 1} and a["verdict"]["passed"] is False
    assert ws.g.get_blob(a["files"]["log"]["blob"]).decode().endswith("FAIL\ndone\n")


def test_a_run_that_keeps_its_output_as_a_file_shows_that_file_as_its_output(ws, monkeypatch):
    ws.caps.add("script", "marks", body="true\n", actor="model", spec={
        "form": "test", "interpreter": "sh", "outputs": {"log": "file", "passed": "integer", "failed": "integer"},
        "stdout": "log", "counts": dict(forms.VERDICT), "condition": "failed == 0 and passed > 0"})
    jid = ws.submit("marks", actor="model")
    assert ws.output(ws.job(jid)) == ""  # queued: the declared name is on the job, and it is not a blob
    monkeypatch.setattr(wsmod.sandbox, "command", lambda p: [sys.executable, "-I", "-c", COUNTED, p])
    r = Runner(ws)
    try:
        j = r.run_now(jid)
    finally:
        r.close()
    assert j["attrs"]["stdout"] == "log"  # what the script declared: the name of a file output
    assert ws.output(j).endswith("FAIL\ndone\n") and ws.output(j, "stderr") == ""
    shown = cap_api.job("check", jid)
    assert "B1 off by 1e-3: FAIL" in shown and "FILE log: stdout.txt" in shown
    assert cap_api.job("output", jid).endswith("FAIL\ndone\n")


# ── the scripts made before forms ───────────────────────────────────────────────────────

MOUNTS = [{"source": "v", "target": "/Vault", "rw": True}, {"source": "w", "target": "/Workspace", "rw": False}]


def test_an_old_script_goes_to_test_inspect_or_edit_by_what_its_body_shows():
    calc = 'from mpmath import zeta\nprint("s=2 PASS" if 1 else "s=2 FAIL")\n'
    t = forms.legacy_filling({"interpreter": "python3", "policy": "dev", "test": {"args": []}}, calc, MOUNTS)
    assert t["form"] == "test" and t["counts"] == forms.VERDICT and "test" not in t and "inputs" not in t
    assert forms.legacy_filling({}, "print(sum(range(10)))\n", MOUNTS)["form"] == "inspect"
    tool = forms.legacy_filling({}, 'import sys\nroots = sys.argv[1:] or ["/Vault"]\n', MOUNTS)
    assert tool["form"] == "edit" and tool["args_from"] == "args"
    assert tool["inputs"] == {"work": {"type": "dir_rw", "at": "/work", "from": "/work"},
                              "vault": {"type": "dir_rw", "at": "/Vault", "from": "/Vault"},
                              "workspace": {"type": "dir", "at": "/Workspace", "from": "/Workspace"},
                              "args": {"type": "text", "from": ""}}
    assert forms.legacy_filling({}, "cat /work/x.txt\n", MOUNTS)["form"] == "edit"


def test_the_upgrade_moves_every_formless_script_of_the_models_once_and_says_what_moved(ws, monkeypatch):
    monkeypatch.setattr(forms, "REQUIRED", False)  # the old scripts, as they were made
    ws.caps.add("script", "zeta-check", body='print("PASS")\nprint("FAIL" if 0 else "ok")\n', actor="model",
                spec={"interpreter": "python3", "test": {"args": [], "expect": "PASS"}})
    ws.caps.add("script", "grep-it", body='grep -rn "$1" /work\n', actor="model")
    ws.caps.add("script", "users", body="echo hi\n", actor="user")
    ws.g.db.execute("DELETE FROM k_meta WHERE key = ?", (forms.FORMS_UPGRADE,))
    ws._upgrade_forms()
    assert ws.script("zeta-check")["attrs"]["form"] == "test" and ws.script("grep-it")["attrs"]["form"] == "edit"
    assert not ws.script("users")["attrs"].get("form")  # the user's own is the user's
    assert ws.caps.version(ws.caps.get("script", "grep-it"))["body"] == 'grep -rn "$1" /work\n'
    item = ws.g.db.execute("SELECT text FROM k_queue WHERE lane = 'user' AND why = 'the forms upgrade'").fetchone()[0]
    assert "edit: 1 — grep-it" in item and "test: 1 — zeta-check" in item
    assert forms.upgrade(ws.caps, ws._policy_mounts, 0.0) == []  # once


def test_an_edit_script_whose_work_is_the_workspace_runs_there_as_before(ws, tmp_path, monkeypatch):
    monkeypatch.setattr(forms, "REQUIRED", False)
    ws.caps.add("script", "grep-it", body='grep -rn "$1" /work\n', actor="model")
    ws.g.db.execute("DELETE FROM k_meta WHERE key = ?", (forms.FORMS_UPGRADE,))
    ws._upgrade_forms()
    jid = ws.submit("grep-it", actor="model", inputs={"args": "needle"})
    r = Runner(ws)
    try:
        spec = r._spec(ws.job(jid), tmp_path / "job")
    finally:
        r.close()
    assert spec.work == str(ws.work) and spec.argv[2:] == ["needle"]
