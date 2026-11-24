"""People's storage roots and homes (src/portal/provision.py): what root makes, what it leaves, and a
directory from before turned into its dataset. ZFS is stood in for by directories under the parent's
mount point; the copy and the comparison run for real."""
import dataclasses
import os
import pwd
import stat
from pathlib import Path

import pytest

from portal import deploy, provision
from portal.accounts import Accounts
from portal.facts import facts
from portal.provision import Person, ProvisionError, Rules
from portal.security import Throttle

from .conftest import SITE
from .test_app import env  # noqa: F401 — the fixture

ME, MINE = os.getuid(), os.getgid()


class Zfs:
    """zfs as the reconciler asks it: a dataset is a directory under its parent's mount point."""

    def __init__(self, parent: str, at: Path):
        self.parent, self.sets, self.calls, self.fail = parent, {parent: (str(at), True)}, [], set()

    def __call__(self, cmd):
        self.calls.append(cmd)
        if cmd[:2] == ["zfs", "list"]:
            name = cmd[-1]
            if name not in self.sets:
                return 1, f"cannot open '{name}': dataset does not exist"
            rows = [n for n in self.sets if n == name or n.rpartition("/")[0] == name]
            return 0, "\n".join(f"{n}\t{self.sets[n][0]}\t{'yes' if self.sets[n][1] else 'no'}" for n in rows)
        if cmd[:2] == ["zfs", "create"]:
            if "create" in self.fail:
                return 1, "cannot create: out of space"
            child = cmd[-1]
            at = Path(self.sets[self.parent][0]) / child.rpartition("/")[2]
            at.mkdir()
            self.sets[child] = (str(at), True)
            return 0, ""
        if cmd[:2] == ["zfs", "get"]:
            return 0, self.sets[cmd[-1]][0]
        if cmd[:2] == ["zfs", "set"]:
            child, new = cmd[-1], cmd[2].partition("=")[2]
            os.rename(self.sets[child][0], new)
            self.sets[child] = (new, True)
            return 0, ""
        if cmd[:2] == ["zfs", "mount"]:
            self.sets[cmd[-1]] = (self.sets[cmd[-1]][0], True)
            return 0, ""
        if cmd[0] == "umount":
            return 0, ""
        return 1, f"unexpected: {cmd}"


def never(cmd):
    raise AssertionError(f"no command is needed here: {cmd}")


def site(tmp_path, dataset="", quota="", storage=None):
    """A data directory, a home directory and a skeleton, all the test's own (it stands in for root)."""
    for d in ("data", "home", "skel"):
        (tmp_path / d).mkdir(exist_ok=True)
        os.chmod(tmp_path / d, 0o755)
    (tmp_path / "skel" / ".profile").write_text("hello\n")
    (tmp_path / "skel" / "sub").mkdir(exist_ok=True)
    (tmp_path / "skel" / "sub" / "f").write_text("x")
    return Rules(10001, 59999, storage or str(tmp_path / "data" / "{uid}"), dataset, quota, mode=0o750,
                 skel=str(tmp_path / "skel"), trusted=ME)


def tree(root: Path) -> None:
    """A person's directory as it may be: a private file, a hard link, links, a pipe, old times."""
    root.mkdir()
    os.chmod(root, 0o750)
    notes = root / "notes"
    notes.mkdir()
    os.chmod(notes, 0o700)
    a = notes / "a.md"
    a.write_text("alpha")
    os.chmod(a, 0o640)
    try:
        os.setxattr(a, "user.tag", b"t")
    except OSError:
        pass
    os.utime(a, ns=(1_600_000_000_123_456_789, 1_600_000_000_123_456_789))
    os.link(a, root / "same.md")
    os.symlink("notes/a.md", root / "link")
    os.symlink("/nowhere", root / "dangling")
    os.mkfifo(root / "pipe")
    (root / ".hidden").write_bytes(b"\0" * 70000)
    os.utime(notes, ns=(1_500_000_000_000_000_000, 1_500_000_000_000_000_000))


def test_people_are_the_accounts_in_the_portals_uid_range():
    def pw(name, uid, home="/home/x"):
        return pwd.struct_passwd((name, "x", uid, uid, "", home, "/bin/sh"))

    got = provision.people(Rules(10001, 59999, "/data/{uid}"), lambda: [
        pw("root", 0), pw("moon", 20001, "/home/moon"), pw("svc", 999), pw("Bad Name", 20002), pw("zed", 59999),
        pw("late", 60000), pw("moon", 20001, "/elsewhere")])
    assert [(p.name, p.uid, p.gid, p.home) for p in got] == [("moon", 20001, 20001, "/home/moon"), ("zed", 59999, 59999, "/home/x")]


def test_the_storage_path_is_the_templates_and_must_lie_below_a_directory():
    assert provision.storage_of(Rules(1, 2, "/data/{uid}"), "moon") == "/data/moon"
    assert provision.storage_of(Rules(1, 2, "/data/{user}/"), "moon") == "/data/moon"  # the mounts' spelling of the name
    for bad in ("/{uid}", "data/{uid}", "/data/{who}"):
        with pytest.raises(ProvisionError, match="PORTAL_STORAGE_FORMAT"):
            provision.storage_of(Rules(1, 2, bad), "moon")


def test_a_new_home_takes_the_systems_mode(tmp_path):
    defs = tmp_path / "login.defs"
    defs.write_text("# comment\nUID_MIN\t\t 1000\nHOME_MODE\t0750\n")
    assert provision.home_mode(str(defs)) == 0o750
    assert provision.home_mode(str(tmp_path / "none")) == 0o700


def test_without_a_dataset_the_root_is_a_directory_and_the_home_takes_the_skeleton(tmp_path):
    r = site(tmp_path)
    alice = Person("alice", 20001, 20001, str(tmp_path / "home" / "alice"))
    p = provision.plan(r, [alice], never)
    root, home = tmp_path / "data" / "alice", tmp_path / "home" / "alice"
    assert [(s.what, s.path) for s in p.steps] == [("directory", str(root)), ("home", str(home))] and not p.notes
    owned = []
    said = provision.apply(p, r, never, lambda path, uid, gid: owned.append((path, uid, gid)))
    assert said == [f"made the storage root {root} for alice", f"made the home {home} for alice"]
    assert stat.S_IMODE(root.stat().st_mode) == 0o750 and not list(root.iterdir())  # storage starts empty
    assert stat.S_IMODE(home.stat().st_mode) == 0o750
    assert (home / ".profile").read_text() == "hello\n" and (home / "sub" / "f").read_text() == "x"
    for made in (root, home, home / ".profile", home / "sub", home / "sub" / "f"):
        assert (str(made), 20001, 20001) in owned
    again = provision.plan(r, [Person("alice", ME, MINE, alice.home)], never)  # nothing is missing now (here the test owns it)
    assert again.steps == [] and again.notes == []


def test_a_home_that_is_the_storage_root_is_made_once_with_the_skeleton_in_it(tmp_path):
    r = site(tmp_path)
    root = tmp_path / "data" / "alice"
    alice = Person("alice", 20001, 20001, str(root) + "/")
    p = provision.plan(r, [alice], never)
    assert [(s.what, s.path) for s in p.steps] == [("directory", str(root))]
    provision.apply(p, r, never, lambda *a: None)
    assert (root / ".profile").exists()


def test_what_exists_is_left_and_said_when_it_is_not_the_persons(tmp_path):
    r = site(tmp_path)
    (tmp_path / "data" / "bob").mkdir()
    (tmp_path / "data" / "carol").write_text("a file where a directory should be")
    mine = Person("alice", ME, MINE, "relative/home")  # an entry without a usable home: no home is made
    (tmp_path / "data" / "alice").mkdir()
    p = provision.plan(r, [mine, Person("bob", ME + 1, ME + 1, str(tmp_path / "data" / "bob")),
                           Person("carol", ME + 2, ME + 2, str(tmp_path / "data" / "carol"))], never)
    assert p.steps == []
    assert p.notes == [f"bob: {tmp_path / 'data' / 'bob'} belongs to uid {ME}: left as it is",
                       f"carol: {tmp_path / 'data' / 'carol'} is not a directory: left as it is"]


def test_a_missing_directory_above_is_said_once_for_everyone(tmp_path):
    r = site(tmp_path, storage=str(tmp_path / "nodata" / "{uid}"))
    two = [Person(n, 20001 + i, 20001 + i, str(tmp_path / "nohome" / n)) for i, n in enumerate(("alice", "bob"))]
    p = provision.plan(r, two, never)
    assert p.steps == [] and p.notes == [f"{tmp_path / 'nodata'} does not exist — no storage root is made in it",
                                         f"{tmp_path / 'nohome'} does not exist — no home is made in it"]


def test_root_creates_only_where_no_one_else_may_write(tmp_path):
    r = site(tmp_path)
    os.chmod(tmp_path / "data", 0o777)  # anyone could put something else in the new path's place
    alice = Person("alice", 20001, 20001, str(tmp_path / "data" / "alice"))
    said = provision.apply(provision.plan(r, [alice], never), r, never, lambda *a: None)
    assert "was not made" in said[0] and "not root's alone to create in" in said[0]
    assert not (tmp_path / "data" / "alice").exists()
    os.chmod(tmp_path / "data", 0o1777)  # a sticky directory: only the owner of an entry may replace it
    assert provision.apply(provision.plan(r, [alice], never), r, never, lambda *a: None)[0].startswith("made the storage root")


def test_with_a_dataset_a_new_person_gets_a_child_of_it(tmp_path):
    r = site(tmp_path, "pool/data", "50G")
    z = Zfs("pool/data", tmp_path / "data")
    alice = Person("alice", 20001, 20001, str(tmp_path / "home" / "alice"))
    p = provision.plan(r, [alice], z)
    root = tmp_path / "data" / "alice"
    assert [(s.what, s.path, s.dataset) for s in p.steps] == [("dataset", str(root), "pool/data/alice"),
                                                              ("home", str(tmp_path / "home" / "alice"), "")]
    owned = []
    said = provision.apply(p, r, z, lambda path, uid, gid: owned.append((path, uid, gid)))
    assert said[0] == f"made the dataset pool/data/alice at {root} for alice"
    assert ["zfs", "create", "-o", "refquota=50G", "pool/data/alice"] in z.calls
    assert not any(c[:2] == ["zfs", "set"] for c in z.calls)  # where the parent's mount point puts it: inherited
    assert root.is_dir() and (str(root), 20001, 20001) in owned and stat.S_IMODE(root.stat().st_mode) == 0o750
    again = provision.plan(r, [Person("alice", ME, MINE, alice.home)], z)
    assert again.steps == [] and again.adopt == [] and again.notes == []


def test_a_dataset_is_mounted_where_the_storage_path_says(tmp_path):
    (tmp_path / "elsewhere").mkdir()
    os.chmod(tmp_path / "elsewhere", 0o755)
    r = site(tmp_path, "pool/data", storage=str(tmp_path / "elsewhere" / "{uid}"))
    z = Zfs("pool/data", tmp_path / "data")
    alice = Person("alice", ME, MINE, str(tmp_path / "elsewhere" / "alice"))
    provision.apply(provision.plan(r, [alice], z), r, z, lambda *a: None)
    at = tmp_path / "elsewhere" / "alice"
    assert ["zfs", "set", f"mountpoint={at}", "pool/data/alice"] in z.calls and at.is_dir()
    z.sets["pool/data/alice"] = (str(at), False)  # after a boot that did not mount it
    p = provision.plan(r, [alice], z)
    assert [(s.what, s.dataset) for s in p.steps] == [("mount", "pool/data/alice")]
    assert provision.apply(p, r, z) == [f"mounted pool/data/alice at {at}"]


def test_without_the_parent_dataset_no_storage_root_is_made_and_it_is_said(tmp_path):
    r = site(tmp_path, "pool/absent")
    z = Zfs("pool/data", tmp_path / "data")
    alice = Person("alice", 20001, 20001, str(tmp_path / "home" / "alice"))
    p = provision.plan(r, [alice], z)
    assert [s.what for s in p.steps] == ["home"] and "zfs does not list it" in p.notes[0]
    z.sets["pool/absent"] = (str(tmp_path / "data"), False)
    assert "is not mounted" in provision.plan(r, [alice], z).notes[0]


def test_a_directory_from_before_waits_until_root_adopts_it(tmp_path):
    r = site(tmp_path, "pool/data")
    z = Zfs("pool/data", tmp_path / "data")
    root = tmp_path / "data" / "alice"
    tree(root)
    alice = Person("alice", ME, MINE, str(root))
    info = tmp_path / "mountinfo"
    info.write_text("")
    p = provision.plan(r, [alice], z)
    assert p.steps == [] and [(s.what, s.path, s.dataset) for s in p.adopt] == [("adopt", str(root), "pool/data/alice")]
    assert provision.apply(p, r, z) == [] and "pool/data/alice" not in z.sets  # the reconciler leaves it

    said = provision.adopt("alice", r, [alice], z, mountinfo=str(info))
    aside = tmp_path / "data" / ".before-dataset" / "alice"
    assert said == [f"alice: {root} is now the dataset pool/data/alice; the directory from before is kept at {aside} — "
                    "remove it after a look"]
    assert z.sets["pool/data/alice"] == (str(root), True) and aside.is_dir() and aside.with_name("alice.done").exists()
    assert stat.S_IMODE(aside.parent.stat().st_mode) == 0o700  # root's alone: no one reads another's files there
    assert provision.compare(str(aside), str(root)) == []
    a = root / "notes" / "a.md"
    assert a.read_text() == "alpha" and stat.S_IMODE(a.stat().st_mode) == 0o640
    assert a.stat().st_mtime_ns == 1_600_000_000_123_456_789
    assert os.lstat(root / "same.md").st_ino == os.lstat(a).st_ino  # still one file under two names
    assert os.readlink(root / "link") == "notes/a.md" and os.readlink(root / "dangling") == "/nowhere"
    assert stat.S_ISFIFO(os.lstat(root / "pipe").st_mode) and (root / ".hidden").read_bytes() == b"\0" * 70000
    assert stat.S_IMODE(root.stat().st_mode) == 0o750 and stat.S_IMODE((root / "notes").stat().st_mode) == 0o700
    assert (root / "notes").stat().st_mtime_ns == 1_500_000_000_000_000_000  # a directory keeps its time too
    if "user.tag" in os.listxattr(aside / "notes" / "a.md"):
        assert os.getxattr(a, "user.tag") == b"t"
    assert not list(root.rglob(provision.PART))

    after = provision.plan(r, [alice], z)
    assert after.steps == [] and after.adopt == [] and after.notes == []
    assert after.kept == [f"alice: the directory from before pool/data/alice is kept at {aside} — remove it after a look"]
    with pytest.raises(ProvisionError, match="is a dataset already"):
        provision.adopt("alice", r, [alice], z, mountinfo=str(info))


def test_adopting_refuses_while_the_directory_is_staged_elsewhere(tmp_path):
    r = site(tmp_path, "pool/data")
    data = tmp_path / "data"
    z = Zfs("pool/data", data)
    tree(data / "alice")
    alice = Person("alice", ME, MINE, str(data / "alice"))
    info = tmp_path / "mountinfo"
    info.write_text(f"36 25 0:40 / {data} rw,relatime shared:1 - zfs pool/data rw,xattr\n"
                    "90 25 0:40 /alice/work\\040space /run/m-mounts/alice/ab12 rw,idmapped shared:9 - zfs pool/data rw\n"
                    "91 25 0:40 /alicia /run/m-mounts/alicia/cd34 rw - zfs pool/data rw\n"
                    "92 25 0:41 /alice /mnt/other rw - zfs pool/other rw\n")
    assert provision.binds_into("pool/data", "/alice", str(info)) == ["/run/m-mounts/alice/ab12"]
    with pytest.raises(ProvisionError, match="/run/m-mounts/alice/ab12.*--unstage"):
        provision.adopt("alice", r, [alice], z, mountinfo=str(info))
    assert (data / "alice" / "notes" / "a.md").exists() and "pool/data/alice" not in z.sets  # as it was
    said = provision.adopt("alice", r, [alice], z, unstage=True, mountinfo=str(info))
    assert said[0] == "unmounted /run/m-mounts/alice/ab12"
    assert [c for c in z.calls if c[0] == "umount"] == [["umount", "--lazy", "/run/m-mounts/alice/ab12"]]
    assert z.sets["pool/data/alice"] == (str(data / "alice"), True)


def test_a_dataset_that_cannot_be_made_leaves_the_directory_where_it_was(tmp_path):
    r = site(tmp_path, "pool/data")
    data = tmp_path / "data"
    z = Zfs("pool/data", data)
    tree(data / "alice")
    alice = Person("alice", ME, MINE, str(data / "alice"))
    info = tmp_path / "mountinfo"
    info.write_text("")
    z.fail.add("create")
    with pytest.raises(ProvisionError, match="zfs create pool/data/alice: cannot create"):
        provision.adopt("alice", r, [alice], z, mountinfo=str(info))
    assert (data / "alice" / "notes" / "a.md").read_text() == "alpha"
    assert not (data / ".before-dataset" / "alice").exists()
    for who, why in (("nobody", "no such account"), ("alice", "PORTAL_STORAGE_DATASET is not set")):
        with pytest.raises(ProvisionError, match=why):
            provision.adopt(who, r if who == "nobody" else site(tmp_path), [alice], z, mountinfo=str(info))


def test_a_move_that_stopped_goes_on_and_never_writes_over_what_the_dataset_has(tmp_path, monkeypatch):
    r = site(tmp_path, "pool/data")
    data = tmp_path / "data"
    z = Zfs("pool/data", data)
    root = data / "alice"
    tree(root)
    alice = Person("alice", ME, MINE, str(root))
    info = tmp_path / "mountinfo"
    info.write_text("")
    whole = provision.copy_tree

    def half(src, dst):
        os.mkdir(os.path.join(dst, "notes"))
        raise OSError("the power went")

    monkeypatch.setattr(provision, "copy_tree", half)
    with pytest.raises(OSError, match="the power went"):
        provision.adopt("alice", r, [alice], z, mountinfo=str(info))
    monkeypatch.setattr(provision, "copy_tree", whole)
    p = provision.plan(r, [alice], z)  # the reconciler says so, and makes nothing in its place
    assert p.steps == [] and p.adopt == [] and p.notes == [f"alice: the move of {root} into pool/data/alice is not "
                                                           "finished — run --adopt alice"]
    assert provision.unfinished(r, [alice], z) == ["alice"]
    (root / "notes" / "a.md").write_text("newer, the person's own")  # written into the dataset meanwhile
    (root / "mine.txt").write_text("new")
    said = provision.adopt("alice", r, [alice], z, mountinfo=str(info))
    assert "is now the dataset pool/data/alice" in said[-1]
    assert (root / "notes" / "a.md").read_text() == "newer, the person's own" and (root / "mine.txt").read_text() == "new"
    assert (root / ".hidden").stat().st_size == 70000 and os.readlink(root / "link") == "notes/a.md"
    assert (data / ".before-dataset" / "alice" / "notes" / "a.md").read_text() == "alpha"  # the directory aside: untouched
    assert provision.unfinished(r, [alice], z) == []


def test_a_copy_that_lacks_something_is_not_called_whole(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    tree(old)
    new.mkdir()
    assert provision.copy_tree(str(old), str(new)) == [] and provision.compare(str(old), str(new)) == []
    (new / ".hidden").write_bytes(b"short")
    os.utime(new / ".hidden", ns=((old / ".hidden").stat().st_atime_ns, (old / ".hidden").stat().st_mtime_ns))
    os.unlink(new / "dangling")
    os.chmod(new / "notes" / "a.md", 0o644)
    assert sorted(provision.compare(str(old), str(new))) == [".hidden differs in the copy", "dangling is not in the copy",
                                                             "notes/a.md differs in the copy", "same.md differs in the copy"]
    (new / "extra").write_text("the owner's since")  # more in the copy, or newer there, is not a lack
    os.chmod(new / "notes" / "a.md", 0o640)
    os.symlink("/nowhere", new / "dangling")
    (new / ".hidden").write_bytes(b"rewritten later")
    assert provision.compare(str(old), str(new)) == []


def test_check_prints_what_would_be_done_and_changes_nothing(tmp_path, monkeypatch, capsys):
    r = site(tmp_path, "pool/data")
    z = Zfs("pool/data", tmp_path / "data")
    tree(tmp_path / "data" / "bob")
    alice = Person("alice", 20001, 20001, str(tmp_path / "home" / "alice"))
    bob = Person("bob", ME, MINE, str(tmp_path / "data" / "bob"))
    monkeypatch.setattr(provision, "rules", lambda: r)
    monkeypatch.setattr(provision, "people", lambda rules: [alice, bob])
    monkeypatch.setattr(provision, "run", z)
    assert provision.main(["--check"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out == [f"alice: would make the dataset pool/data/alice at {tmp_path / 'data' / 'alice'}",
                   f"alice: would make the home {tmp_path / 'home' / 'alice'}",
                   f"bob: {tmp_path / 'data' / 'bob'} is a directory; --adopt bob makes it the dataset pool/data/bob"]
    assert not (tmp_path / "data" / "alice").exists() and not any(c[:2] == ["zfs", "create"] for c in z.calls)
    if ME != 0:  # anything else is root's to do
        assert provision.main([]) == 1 and "needs root" in capsys.readouterr().out


def test_the_portal_asks_when_it_makes_an_account_and_never_fails_for_it(env, tmp_path):  # noqa: F811
    s, d, k, ka, _app, _ = env
    asked = tmp_path / "state" / "provision-requests"
    acc = Accounts(dataclasses.replace(s, provision_requests=str(asked)), d, k, ka, None, None, Throttle(5, 900))
    acc.make_account("moon", "newbie", "New", "", "/bin/bash", "a-long-password-1", True, "127.0.0.1")  # no such directory
    assert "newbie" in d.users and not asked.exists()
    asked.parent.mkdir()
    acc.make_account("moon", "second", "", "", "/bin/bash", "a-long-password-2", True, "127.0.0.1")
    assert float(asked.read_text()) > 0


def test_the_provisioner_has_its_units_and_runs_before_the_mounts():
    f = facts(str(SITE))
    files = deploy.rendered(f, SITE)
    unit = files[f"/etc/systemd/system/{f.name}-provision.service"][0]
    assert [x for x in unit.splitlines() if x.startswith("ExecStart=")][0].endswith("/.venv/bin/python -m portal.provision")
    assert f"EnvironmentFile=-/etc/{f.unit('portal')}/portal.env" in unit and f"Environment=PORTAL_SITE={f.site_file}" in unit
    assert "User=" not in unit and "Protect" not in unit  # root: it creates for others
    assert f"Before={f.name}-mounts.service {f.name}-vault-mounts.service" in unit
    path = files[f"/etc/systemd/system/{f.name}-provision.path"][0]
    assert f"PathChanged=/var/lib/{f.unit('portal')}/provision-requests" in path and f"Unit={f.name}-provision.service" in path
    assert "OnUnitActiveSec=1min" in files[f"/etc/systemd/system/{f.name}-provision.timer"][0]
    assert "@@" not in unit + path
