"""What runs a command is kept loaded, and what waits is told (agents/launcher.py, agents/bell.py). A command must not be
able to tell the kept launcher from a fresh interpreter, one that was given up must not run, and no wait may last until
the next look: the looks are set far apart here, so a test that passes was rung."""

import asyncio
import os
import signal
import socket
import subprocess
import sys
import threading
import time

import pytest

from refhandbook import Handbook, cap_api
from refhandbook.agents import bell, launcher, sandbox, workspace
from refhandbook.agents.workspace import Workspace

USERNS = dict((n, ok) for n, ok, _ in sandbox.check()).get("user namespaces", False)
needs_sandbox = pytest.mark.skipif(not USERNS, reason="user namespaces are not available here")
FAR = 30.0  # seconds between two looks, here


@pytest.fixture
def kept(monkeypatch):
    it = launcher.Launcher()
    yield it
    it.close()


def spec(tmp_path, script, name="spec", **more):
    root, work = tmp_path / f"root-{name}", tmp_path / "work"
    root.mkdir(exist_ok=True)
    work.mkdir(exist_ok=True)
    path = tmp_path / f"{name}.json"
    path.write_text(sandbox.Spec(argv=["/bin/sh", "-c", script], root=str(root), work=str(work), **{"timeout": 20, **more}).to_json())
    return str(path)


def ends(tmp_path, start, path):
    """(exit code, output, errors) of a spec run by `start(path, out, err)`."""
    with open(tmp_path / "out", "wb") as out, open(tmp_path / "err", "wb") as err:
        code = start(path, out.fileno(), err.fileno()).wait(timeout=30)
    return code, (tmp_path / "out").read_text(), (tmp_path / "err").read_text()


def fresh(path, out, err):
    return subprocess.Popen(sandbox.command(path), stdout=out, stderr=err, stdin=subprocess.DEVNULL, start_new_session=True)


# what a command can see of what started it: who it is, where it stands, what it holds, what is left to it
SEES = r"""
id; pwd; umask; env | sort; ulimit -a; tty
ls -l /proc/self/fd | sed 's/.* \([0-9]*\) -> \([^:]*\).*/\1 \2/' | grep -v '/proc/\|out\|err'
grep -E '^(Sig|Shd|Cap|NoNewPrivs|Seccomp|Uid|Gid|Groups|NS)' /proc/self/status
cat /proc/self/uid_map /proc/self/oom_score_adj /proc/self/timerslack_ns; nice; ls /; mount | sed 's/size=[^,)]*//'; ps -ef 2>/dev/null | wc -l
echo $$; cat /proc/$$/sessionid /proc/$$/cgroup; cut -d' ' -f4-8 /proc/$$/stat
"""


@needs_sandbox
def test_a_command_cannot_tell_it_from_a_fresh_interpreter(tmp_path, kept):
    seen = []
    for start in (fresh, kept.start, kept.start):  # the second of the kept one finds nothing of the first
        code, out, err = ends(tmp_path, start, spec(tmp_path, SEES))
        assert code == 0, err
        seen.append((out, err))
    assert "NoNewPrivs:\t1" in seen[0][0] and "Seccomp:\t2" in seen[0][0]
    assert seen[1] == seen[0] and seen[2] == seen[0]


@needs_sandbox
def test_one_process_serves_every_command_and_each_has_its_own_namespaces(tmp_path, kept):
    pids, spaces = set(), []
    for _ in range(3):
        spaces.append(ends(tmp_path, kept.start, spec(tmp_path, "readlink /proc/self/ns/user /proc/self/ns/mnt /proc/self/ns/pid"))[1])
        pids.add(kept.proc.pid)
    assert len(pids) == 1 and kept.proc.poll() is None
    assert ends(tmp_path, kept.start, spec(tmp_path, "exit 7"))[0] == 7
    assert ends(tmp_path, kept.start, spec(tmp_path, "sleep 9", timeout=0.3))[0] == 124
    assert ends(tmp_path, kept.start, str(tmp_path / "none.json"))[0] == 125  # no spec: said as before, and it goes on
    # side by side, as many as are asked for
    out, err = os.open(os.devnull, os.O_WRONLY), os.open(os.devnull, os.O_WRONLY)
    began = time.monotonic()
    runs = [kept.start(spec(tmp_path, "sleep 1", f"s{i}"), out, err) for i in range(8)]
    assert [r.wait(20) for r in runs] == [0] * 8 and time.monotonic() - began < 6
    assert pids == {kept.proc.pid}


@needs_sandbox
def test_a_command_is_stopped_through_it_and_outlives_it(tmp_path, kept):
    out, err = os.open(os.devnull, os.O_WRONLY), os.open(os.devnull, os.O_WRONLY)
    r = kept.start(spec(tmp_path, "sleep 60"), out, err)
    with pytest.raises(subprocess.TimeoutExpired):
        r.wait(0.2)
    r.send_signal(signal.SIGTERM)
    assert r.wait(10) == 128 + signal.SIGKILL  # the launcher kills the namespace's first process, and says so
    r.send_signal(signal.SIGTERM)  # nobody there: nothing
    r = kept.start(spec(tmp_path, "sleep 1; exit 3"), out, err)
    old = kept.proc
    old.kill()
    old.wait()
    assert ends(tmp_path, kept.start, spec(tmp_path, "echo again", "b"))[:2] == (0, "again\n")  # started again
    assert kept.proc.pid != old.pid and r.wait(20) == 3


@needs_sandbox
def test_without_it_a_command_is_started_by_a_fresh_interpreter(tmp_path, kept, monkeypatch):
    began = []
    real = subprocess.Popen

    def popen(argv, *a, **k):
        if "refhandbook.agents.launcher" in argv:
            raise OSError("no process to be had")
        began.append(argv)
        return real(argv, *a, **k)

    monkeypatch.setattr(launcher.subprocess, "Popen", popen)
    assert ends(tmp_path, kept.start, spec(tmp_path, "echo here"))[:2] == (0, "here\n")
    assert len(began) == 1 and "refhandbook.agents.sandbox" in began[0]


@needs_sandbox
def test_a_command_that_was_given_up_is_not_run_as_well(tmp_path, kept, monkeypatch):
    """The kept process answers too late: the command is started otherwise, and must not run a second time."""
    kept.warm()
    monkeypatch.setattr(launcher, "PATIENCE", 0.3)
    os.kill(kept.proc.pid, signal.SIGSTOP)
    late = kept.proc.pid
    monkeypatch.setattr(kept, "_drop", lambda sock: None)  # it is not taken away: it wakes, and finds what was asked of it
    assert ends(tmp_path, kept.start, spec(tmp_path, "echo x >> /work/ran"))[0] == 0
    os.kill(late, signal.SIGCONT)
    time.sleep(1)
    assert (tmp_path / "work" / "ran").read_text() == "x\n"


@needs_sandbox
def test_a_command_waits_for_the_word_to_go_on(tmp_path, kept):
    """Given up after it has answered: it was not told to go on, so it does not run."""
    out = os.open(os.devnull, os.O_WRONLY)
    here, there = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    with here, there, kept.lock:
        socket.send_fds(kept._have(), [spec(tmp_path, "echo x >> /work/ran").encode()], [out, out, there.fileno()])
        there.close()
        said, fds = launcher._take(here, 1, 1)
        assert said == launcher.HELLO and len(fds) == 1
    time.sleep(0.5)
    assert not (tmp_path / "work" / "ran").exists()
    assert ends(tmp_path, kept.start, spec(tmp_path, "echo x >> /work/ran"))[0] == 0
    assert (tmp_path / "work" / "ran").read_text() == "x\n"


@needs_sandbox
def test_each_commands_launcher_leads_a_session_of_its_own(tmp_path, kept):
    """As a fresh one does: what is sent to the runner's group or terminal is not sent to it."""
    out = os.open(os.devnull, os.O_WRONLY)
    r = kept.start(spec(tmp_path, "sleep 60"), out, out)
    pid = next(int(line.split()[1]) for line in open(f"/proc/self/fdinfo/{r.pidfd}") if line.startswith("Pid:"))
    assert os.getsid(pid) == pid != kept.proc.pid
    r.send_signal(signal.SIGTERM)
    r.wait(10)


def test_the_kept_process_ends_with_who_started_it():
    code = ("import os, sys, time\nfrom refhandbook.agents import launcher\nlauncher.warm()\n"
            "print(launcher._shared.proc.pid, flush=True)\ntime.sleep(0.5)\nos._exit(0)")
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
    pid = int(p.stdout)
    for _ in range(100):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        if open(f"/proc/{pid}/stat").read().split(")")[1].split()[0] == "Z":  # nobody buries it here
            break
        time.sleep(0.05)
    else:
        raise AssertionError("it outlived the runner")


# ── bells ────────────────────────────────────────────────────────────────


def test_a_ring_ends_a_wait_and_many_are_one(tmp_path):
    path = tmp_path / "bells" / "runner"
    assert bell.ring(path) is False  # none hangs there yet
    with bell.Bell(path) as b:
        for _ in range(3000):  # more than it holds: whoever rings never waits
            assert bell.ring(path)
        began = time.monotonic()
        b.wait(FAR)
        assert time.monotonic() - began < 5
        began = time.monotonic()
        b.wait(0.2)  # those before are heard: one look answers them all
        assert 0.15 < time.monotonic() - began < 5
        threading.Timer(0.2, bell.ring, [path]).start()
        began = time.monotonic()
        asyncio.run(b.heard(FAR))
        assert 0.1 < time.monotonic() - began < 5
    assert not path.exists()


def test_a_bell_lies_deep_and_one_left_behind_is_taken_down(tmp_path):
    deep = tmp_path / ("d" * 90) / ("e" * 90)
    b = bell.Bell(deep / "job.1")
    assert b.sock is not None and bell.ring(deep / "job.1")
    b.sock.close()  # who hung it died
    b.sock = None
    assert (deep / "job.1").exists() and bell.ring(deep / "job.1") is False and not (deep / "job.1").exists()
    old, new = bell.Bell(deep / "runner"), bell.Bell(deep / "runner")  # one hung in its place
    old.close()
    assert bell.ring(deep / "runner")
    new.close()


def test_where_no_bell_can_be_hung_a_wait_is_a_sleep(tmp_path):
    (tmp_path / "file").write_text("")
    b = bell.Bell(tmp_path / "file" / "runner")
    began = time.monotonic()
    b.wait(0.1)
    asyncio.run(b.heard(0.1))
    assert b.sock is None and 0.15 < time.monotonic() - began < 5
    b.close()


# ── a command, from the call to its answer ───────────────────────────────


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setenv("RHB_RUNNER", "inprocess")
    monkeypatch.setattr(cap_api, "LOOK", FAR)
    hb = Handbook(tmp_path / "u.db")
    cap_api.configure(lambda: hb, threading.RLock())
    cap_api._spaces.clear()
    yield cap_api.W()
    for runner, _ in cap_api._runners.values():
        runner.close()
    cap_api._runners.clear()


@needs_sandbox
def test_no_part_of_a_command_waits_for_the_next_look(ws):
    call = cap_api._locked(cap_api.shell)
    began = time.monotonic()
    for i in range(3):
        assert f"\n{i}\n" in call(f"echo {i}", wait=50)
    assert time.monotonic() - began < 10
    assert [p.name for p in ws.bells.iterdir()] == [bell.RUNNER]  # the calls' own are taken down


@needs_sandbox
def test_a_place_that_comes_free_is_taken_at_once(ws):
    pol = ws.container()
    ws.g.update_node(f"policy:{pol}", actor="kernel", attrs={"concurrent": 1})
    call = cap_api._locked(cap_api.shell)
    began = time.monotonic()
    first = call("sleep 0.5; echo first", wait=0)
    assert "\nsecond\n" in call("echo second", wait=50) and time.monotonic() - began < 10
    assert ws.job(first.split()[0])["state"] == "done"


@needs_sandbox
def test_the_runner_unit_hears_another_process(tmp_path, monkeypatch):
    """The deployed form: the server queues, the runner's unit runs, and each tells the other."""
    monkeypatch.setenv("RHB_RUNNER", "external")
    monkeypatch.setattr(cap_api, "LOOK", FAR)
    (tmp_path / "users").mkdir()
    hb = Handbook(tmp_path / "users" / "u.db")
    cap_api.configure(lambda: hb, threading.RLock())
    cap_api._spaces.clear()
    r = subprocess.Popen([sys.executable, "-c", "import refhandbook.cli as c, refhandbook.agents.bell as b\n"
                          "w = b.wait_any\nb.wait_any = lambda bells, t: w(bells, 30.0 if (bells := list(bells)) else t)\n"
                          f"c.main(['runner', '--data-dir', {str(tmp_path)!r}])"])
    try:
        call = cap_api._locked(cap_api.shell)
        assert "\nready\n" in call("echo ready", wait=50)
        began = time.monotonic()
        for i in range(3):
            assert f"\n{i}\n" in call(f"echo {i}", wait=50)
        assert time.monotonic() - began < 10
    finally:
        r.terminate()
        bell.ring(Workspace(hb).bells / bell.RUNNER)
        r.wait(20)
        cap_api._spaces.clear()


def test_the_runner_starts_commands_by_it():
    assert workspace.launcher.start is launcher.start
