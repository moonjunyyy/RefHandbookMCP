"""Forks of the sandbox's /work (agents/forks.py): a conversation's commands write their fork, a session's end merges it,
another fork's merge does not show through, and what does not merge stands beside the path and is queued (site-frame U94 ·
U95 · U72). The overlay itself is the kernel's: here a command's upper is written as overlayfs writes one (files, whiteouts,
opaque folders), and the mount is checked by its spec."""

import os
import shutil
import types
from pathlib import Path

import pytest

from refhandbook.agents import forks, sandbox
from refhandbook.agents.forks import Forks, View, is_whiteout, make_whiteout
from refhandbook.agents.workspace import Runner

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="three-way merge needs git merge-file")


@pytest.fixture
def F(tmp_path: Path) -> Forks:
    (tmp_path / "work").mkdir()
    (tmp_path / "jobs").mkdir()
    return Forks(tmp_path)


def put(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def command(F: Forks, who: str, jid: str, writes: dict[str, object], alive: set[str] | None = None) -> dict:
    """One command of `who`: its upper written as overlayfs would (text: a file, None: a whiteout, dict: an opaque
    folder with those files), then ended."""
    jobdir = F.sandbox / "jobs" / jid
    m = F.begin(who, f"job:{jid}", jobdir)
    upper = Path(m["upper"])
    for rel, what in writes.items():
        p = upper / rel
        if what is None:
            make_whiteout(str(p))
        elif isinstance(what, dict):
            p.mkdir(parents=True)
            os.setxattr(p, "user.overlay.opaque", b"y")
            for n, t in what.items():
                put(p / n, t)
        else:
            put(p, str(what))
    return F.end(who, f"job:{jid}", jobdir, alive=alive)


def trunk(F: Forks, rel: str) -> str | None:
    p = F.trunk / rel
    return p.read_text() if p.exists() else None


def test_a_command_writes_its_fork_not_the_trunk_and_the_sessions_end_merges_it(F):
    command(F, "S1", "a1", {"notes/a.txt": "one\n"})
    assert trunk(F, "notes/a.txt") is None and View(F, "S1").taken("notes/a.txt")
    done = F.close("S1")
    assert done["S1"]["applied"] >= 1 and trunk(F, "notes/a.txt") == "one\n"
    assert "S1" not in F.names()


def test_another_forks_merge_does_not_show_through_and_two_changes_merge_three_ways(F):
    put(F.trunk / "f.txt", "1\n2\n3\n4\n5\n")
    command(F, "A", "a1", {"f.txt": "ONE\n2\n3\n4\n5\n"})
    command(F, "B", "b1", {"other.txt": "b\n"})  # B is open, its fork point the old f.txt
    F.close("A")
    assert trunk(F, "f.txt") == "ONE\n2\n3\n4\n5\n"
    with View(F, "B").open_file("f.txt")[0] as f:  # B still sees its fork point
        assert f.read() == b"1\n2\n3\n4\n5\n"
    if shutil.which("git") is None:
        pytest.skip("three-way merge needs git merge-file")
    command(F, "B", "b2", {"f.txt": "1\n2\n3\n4\nFIVE\n"})
    done = F.close("B")
    assert done["B"]["merged"] == 1 and trunk(F, "f.txt") == "ONE\n2\n3\n4\nFIVE\n"


@needs_git
def test_what_does_not_merge_is_not_asked_about_the_first_merge_stands_and_this_side_goes_beside(F):
    put(F.trunk / "f.txt", "x\n")
    command(F, "A", "a1", {"f.txt": "from A\n"})
    command(F, "B", "b1", {"f.txt": "from B\n"})
    F.close("A")
    done = F.close("B")
    assert trunk(F, "f.txt") == "from A\n" and trunk(F, "f.txt.conflict-B") == "from B\n"
    assert done["B"]["conflicts"] == [("f.txt", "f.txt.conflict-B")]
    said = forks.report(done)
    assert said["tasks"] and "f.txt.conflict-B" in said["tasks"][0] and "Reconcile" in said["tasks"][0]


def test_a_path_the_trunk_gains_is_hidden_from_an_open_fork_and_both_adding_it_conflicts(F):
    command(F, "B", "b1", {"x.txt": "b\n"})
    command(F, "A", "a1", {"new.txt": "from A\n"})
    F.close("A")
    assert trunk(F, "new.txt") == "from A\n" and not View(F, "B").taken("new.txt")
    command(F, "B", "b2", {"new.txt": "from B\n"})
    F.close("B")
    assert trunk(F, "new.txt") == "from A\n" and trunk(F, "new.txt.conflict-B") == "from B\n"


def test_a_removal_and_a_folder_replaced_whole_reach_the_trunk(F):
    put(F.trunk / "gone.txt", "old\n")
    put(F.trunk / "d/keep.txt", "old\n")
    put(F.trunk / "d/drop.txt", "old\n")
    command(F, "S", "s1", {"gone.txt": None, "d": {"fresh.txt": "new\n"}})
    F.close("S")
    assert trunk(F, "gone.txt") is None
    assert sorted(os.listdir(F.trunk / "d")) == ["fresh.txt"] and trunk(F, "d/fresh.txt") == "new\n"
    assert not any(is_whiteout(str(p)) for p in F.trunk.rglob("*"))


def test_a_forks_layers_fold_into_one_when_none_of_its_commands_runs(F):
    command(F, "S", "s1", {"a.txt": "first\n", "b.txt": "b\n"})
    command(F, "S", "s2", {"a.txt": "second\n", "b.txt": None})
    m = F.meta("S")
    assert len(m["layers"]) == 1
    v = View(F, "S")
    assert not v.taken("b.txt")
    with v.open_file("a.txt")[0] as f:
        assert f.read() == b"second\n"


def test_a_fold_drops_a_whiteout_that_hides_nothing_below_and_keeps_one_over_the_trunk(F):
    # a folder only the fork's layers hold: its removed file must not stay as a bare device in the folded layer
    put(F.trunk / "t.txt", "trunk\n")
    command(F, "S", "s1", {"d/a.txt": "a\n", "d/b.txt": "b\n"})
    command(F, "S", "s2", {"d/a.txt": None, "t.txt": None})
    m = F.meta("S")
    assert len(m["layers"]) == 1
    layer = F._dir("S") / "layers" / m["layers"][0]
    assert sorted(os.listdir(layer / "d")) == ["b.txt"]
    assert is_whiteout(str(layer / "t.txt"))
    v = View(F, "S")
    assert not v.taken("d/a.txt") and not v.taken("t.txt") and v.taken("d/b.txt")
    F.close("S")
    assert trunk(F, "t.txt") is None and trunk(F, "d/b.txt") == "b\n" and trunk(F, "d/a.txt") is None


def test_a_merge_waits_while_another_forks_command_runs_and_goes_on_when_it_ends(F):
    a = F.begin("A", "job:a1", F.sandbox / "jobs" / "a1")  # A's command runs: the trunk is a lower of it
    command(F, "B", "b1", {"b.txt": "b\n"}, alive={"job:a1"})
    done = F.close("B", alive={"job:a1"})
    assert done["B"] == {"waits": ["A"]} and trunk(F, "b.txt") is None
    put(Path(a["upper"]) / "a.txt", "a\n")
    F.end("A", "job:a1", F.sandbox / "jobs" / "a1", alive=set())
    assert trunk(F, "b.txt") == "b\n" and trunk(F, "a.txt") is None  # A's own fork stays open


def test_a_fork_kept_apart_is_merged_or_discarded_later(F):
    command(F, "S", "s1", {"k.txt": "kept\n"})
    done = F.close("S", "keep")
    kept = done["S"]["kept"]
    assert trunk(F, "k.txt") is None and [m["name"] for m in F.kept()] == [kept]
    F.settle_kept(kept, "merge")
    assert trunk(F, "k.txt") == "kept\n" and not F.kept()
    command(F, "T", "t1", {"t.txt": "t\n"})
    F.close("T", "discard")
    assert trunk(F, "t.txt") is None and not F.names()


def test_the_trunks_own_writers_leave_open_forks_their_fork_point(F):
    put(F.trunk / "w.txt", "before\n")
    command(F, "S", "s1", {"other.txt": "o\n"})
    F.preserve("w.txt", copy=True)  # the site's file view writes w.txt in place
    (F.trunk / "w.txt").write_text("after\n")
    F.preserve("added.txt")
    put(F.trunk / "added.txt", "a\n")
    v = View(F, "S")
    with v.open_file("w.txt")[0] as f:
        assert f.read() == b"before\n"
    assert not v.taken("added.txt")
    assert [n for n, *_ in v.entries(".")] == ["other.txt", "w.txt"]


def test_the_files_tools_view_writes_a_layer_of_the_fork_and_never_the_trunk(F):
    put(F.trunk / "r.txt", "trunk\n")
    v = F.view("S")
    with v.open_put("dir/w.txt") as f:
        f.truncate(0)
        f.write(b"written\n")
    assert trunk(F, "dir/w.txt") is None and v.kind("dir") == "dir"
    with v.open_file("dir/w.txt")[0] as f:
        assert f.read() == b"written\n"
    with v.open_file("r.txt")[0] as f:
        assert f.read() == b"trunk\n"
    F.close("S")
    assert trunk(F, "dir/w.txt") == "written\n"


def test_an_idle_fork_closes_as_merged(F):
    command(F, "C", "c1", {"i.txt": "i\n"})
    F.tick(alive=set(), now=F.meta("C")["last"] + forks.IDLE + 1)
    assert trunk(F, "i.txt") == "i\n" and not F.names()


def test_a_conversations_command_mounts_its_fork_and_an_agents_binds_the_trunk(F, tmp_path):
    r = types.SimpleNamespace(ws=types.SimpleNamespace(forks=F))
    jobdir = tmp_path / "jobs" / "j1"
    got = Runner._fork(r, {"id": "job:j1", "attrs": {"asker": "S9"}}, jobdir)
    assert got["work_upper"] == str(jobdir / "fork-upper") and got["work_lowers"][-1] == str(F.trunk)
    assert Runner._fork(r, {"id": "job:j2", "attrs": {"asker": "S9", "agent": "a:1"}}, jobdir) == {}
    assert Runner._fork(r, {"id": "job:j3", "attrs": {}}, jobdir) == {}
    spec = sandbox.Spec(argv=["true"], root=str(tmp_path / "root"), work=str(F.trunk), **got)
    again = sandbox.Spec.from_json(spec.to_json())
    assert again.work_upper == got["work_upper"] and again.work_lowers == got["work_lowers"]


def test_a_forks_name_takes_nothing_an_overlays_options_cannot(F):
    for asker in ("S619-c44558", "conn:ab,cd:ef", ""):
        n = forks.name_of(asker)
        assert n and ":" not in n and "," not in n
    assert forks.name_of("S619-c44558") == "S619-c44558"


# ── through the tools: a conversation's files, its end, the trunk's own writers, kept forks ──


@pytest.fixture
def store(tmp_path, monkeypatch):
    """A store on disk with its sandbox, the tools bound to it, and no runner in this process."""
    import threading

    from refhandbook import cap_api, graphs, server
    from refhandbook.store import Handbook

    monkeypatch.setenv("RHB_RUNNER", "external")
    hb = Handbook(str(tmp_path / "u.db"))
    monkeypatch.setattr(server, "_handbook", hb)
    graphs.bind(hb)
    cap_api.configure(lambda: hb, threading.RLock())
    cap_api._spaces.clear()
    yield cap_api.W()
    for runner, _ in cap_api._runners.values():
        runner.close()
    cap_api._runners.clear()
    graphs.bind(None)


def test_a_conversations_files_write_its_fork_and_its_end_merges_it_and_says_so(store):
    from refhandbook import cap_api, work_api

    from .conftest import token

    s = token(work_api.start())
    cap_api.files("write", "notes/n.txt", text="mine\n", session=s)
    assert not (store.work / "notes" / "n.txt").exists()
    assert "mine" in cap_api.files("read", "notes/n.txt", session=s)
    out = work_api.end(s)
    assert f"FORK {s}: merged" in out and (store.work / "notes" / "n.txt").read_text() == "mine\n"


def test_the_sites_own_writes_leave_a_conversations_fork_its_fork_point_and_its_merge_keeps_them(store):
    from refhandbook import cap_api, work_api

    from .conftest import token

    store.write("w.txt", "before\n")
    s = token(work_api.start())
    cap_api.files("write", "mine.txt", text="m\n", session=s)
    store.write("w.txt", "after\n")  # the site's file view, in place
    assert "before" in cap_api.files("read", "w.txt", session=s) and "after" in cap_api.files("read", "w.txt")
    work_api.end(s)
    assert (store.work / "w.txt").read_text() == "after\n" and (store.work / "mine.txt").read_text() == "m\n"


def test_a_fork_kept_at_the_end_is_listed_and_merged_by_the_fork_tool(store):
    from refhandbook import cap_api, work_api
    from refhandbook.store import HandbookError

    from .conftest import token

    s = token(work_api.start())
    cap_api.files("write", "k.txt", text="k\n", session=s)
    out = work_api.end(s, fork="keep")
    kept = next(m["name"] for m in store.forks.kept())
    assert f"kept as {kept}" in out and not (store.work / "k.txt").exists()
    assert f"{kept} [kept]" in cap_api.fork("list")
    with pytest.raises(HandbookError):
        cap_api.fork("merge", "nothing-like-it")
    cap_api.fork("merge", kept)
    assert (store.work / "k.txt").read_text() == "k\n" and cap_api.fork("list") == "no forks of /work"


def test_a_fork_whose_command_still_runs_goes_on_with_the_conversation_and_its_next_end_merges_it(F):
    a = F.begin("S1", "job:l1", F.sandbox / "jobs" / "l1")  # a long command of the first turn
    assert F.close("S1", alive={"job:l1"}) == {} and F.meta("S1")["state"] == "closing"  # the turn ends; it still runs
    assert F.carry("S1", "S2") == "S1" and F.name("S2") == "S1" and F.meta("S1")["state"] == "open"
    put(Path(a["upper"]) / "built.txt", "b\n")
    F.end("S1", "job:l1", F.sandbox / "jobs" / "l1", alive=set())  # it ends: a layer of the fork, which stays open
    assert trunk(F, "built.txt") is None and View(F, F.name("S2")).taken("built.txt")
    command(F, "S2", "s2", {"next.txt": "n\n"})
    assert F.names() == ["S1"]  # the second turn's commands write the same fork
    F.close("S2")
    assert trunk(F, "built.txt") == "b\n" and trunk(F, "next.txt") == "n\n" and not F.names() and F.name("S2") == "S2"


def test_a_fork_with_nothing_running_merges_at_the_turns_end_and_nothing_is_carried(F):
    command(F, "S1", "a1", {"x.txt": "x\n"})
    F.close("S1")
    assert trunk(F, "x.txt") == "x\n" and F.carry("S1", "S2") is None and F.name("S2") == "S2"


def test_a_new_session_of_the_conversation_has_a_fork_of_its_own(store, monkeypatch):
    from refhandbook import work_api, workqueue

    from .conftest import token

    carried = []
    monkeypatch.setattr(forks.Forks, "carry", lambda self, old, new: carried.append((old, new)))
    s = token(work_api.start())
    work_api.end(s)
    went_on = token(work_api.start(s, said="and now?"))
    assert went_on != s and carried == []  # the fork is the session's (U99): the earlier one merges at its end
