"""People's storage roots and homes (src/portal/provision.py): what root makes, what it leaves, and a
directory from before turned into its dataset. ZFS is stood in for by directories under the parent's
mount point; the copy and the comparison run for real."""
import dataclasses
import grp
import os
import pwd
import sqlite3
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
            return self.create(cmd[-1], "-p" in cmd)
        if cmd[:2] == ["zfs", "get"]:
            return 0, self.sets[cmd[-1]][0]
        if cmd[:2] == ["zfs", "set"]:
            child, new = cmd[-1], cmd[2].partition("=")[2]
            os.rename(self.sets[child][0], new)
            self.sets[child] = (new, True)
            return 0, ""
        if cmd[:2] == ["zfs", "mount"]:
            if "mount" in self.fail:
                return 1, "cannot mount: busy"
            Path(self.sets[cmd[-1]][0]).mkdir(exist_ok=True)
            self.sets[cmd[-1]] = (self.sets[cmd[-1]][0], True)
            return 0, ""
        if cmd[0] == "umount":
            return 0, ""
        return 1, f"unexpected: {cmd}"


def _create(self, child, above=False):
    """A dataset under its parent's mount point; with `above`, the ones missing above it first (zfs create -p)."""
    parent = child.rpartition("/")[0]
    if parent not in self.sets:
        if not above or "/" not in parent:
            return 1, f"cannot create '{child}': parent does not exist"
        self.create(parent, True)
    at = Path(self.sets[parent][0]) / child.rpartition("/")[2]
    at.mkdir()
    self.sets[child] = (str(at), True)
    return 0, ""


Zfs.create = _create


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


def test_the_peoples_directory_is_made_when_it_is_missing_and_the_roots_in_the_same_run(tmp_path):
    where = tmp_path / "nodata" / "all"  # the category, and a directory missing above it
    r = site(tmp_path, storage=str(where / "{uid}"))
    two = [Person(n, 20001 + i, 20001 + i, str(tmp_path / "nohome" / n)) for i, n in enumerate(("alice", "bob"))]
    p = provision.plan(r, two, never)
    assert [(s.what, s.person.name, s.path, s.mode) for s in p.steps] == [
        ("category", "", str(where), 0o755), ("directory", "alice", str(where / "alice"), 0o750),
        ("directory", "bob", str(where / "bob"), 0o750)]
    # a home's directory above is the entry's own path, no category of the storage: said, as before
    assert p.notes == [f"{tmp_path / 'nohome'} does not exist — no home is made in it"]
    owned = []
    said = provision.apply(p, r, never, chown=lambda path, uid, gid: owned.append((path, uid, gid)))
    assert said == [f"made the directory {where}, where the storage roots are",
                    f"made the storage root {where / 'alice'} for alice", f"made the storage root {where / 'bob'} for bob"]
    for d in (tmp_path / "nodata", where):  # root's, as the directory above is; everyone passes through
        assert stat.S_IMODE(d.stat().st_mode) == 0o755 and (str(d), ME, MINE) in owned
    assert (str(where / "alice"), 20001, 20001) in owned and stat.S_IMODE((where / "alice").stat().st_mode) == 0o750
    again = provision.plan(r, [Person("alice", ME, MINE, ""), Person("bob", ME, MINE, "")], never)
    assert again.steps == [] and again.notes == []
    # with no one to make a root for, nothing of the kind is made
    assert provision.plan(site(tmp_path, storage=str(tmp_path / "unused" / "{uid}")), [], never).steps == []
    # a template that puts the account elsewhere has no one directory for everyone: said, as before
    odd = provision.plan(site(tmp_path, storage=str(tmp_path / "per" / "{uid}" / "files")), [Person("alice", 20001, 20001, "")], never)
    assert odd.steps == [] and odd.notes == [f"{tmp_path / 'per' / 'alice'} does not exist — no storage root is made in it"]


def test_a_category_that_cannot_be_made_is_said_once_and_nothing_is_tried_in_it(tmp_path):
    loose = tmp_path / "loose"  # anyone may write here: root makes nothing in it
    loose.mkdir()
    os.chmod(loose, 0o777)
    r = site(tmp_path, storage=str(loose / "data" / "{uid}"))
    p = provision.plan(r, [Person("alice", 20001, 20001, ""), Person("bob", 20002, 20002, "")], never)
    assert [s.what for s in p.steps] == ["category", "directory", "directory"]
    said = provision.apply(p, r, never, chown=lambda *a: None)
    assert len(said) == 1 and "was not made" in said[0] and "is not root's alone to create in" in said[0]
    assert not (loose / "data").exists()


def test_the_peoples_dataset_is_made_when_zfs_does_not_list_it_and_the_roots_in_the_same_run(tmp_path):
    r = site(tmp_path, "pool/store/data", "50G")
    (tmp_path / "poolmnt").mkdir()
    z = Zfs("pool", tmp_path / "poolmnt")  # the pool is there; neither pool/store nor pool/store/data is
    where = tmp_path / "data"
    alice = Person("alice", 20001, 20001, "")
    p = provision.plan(r, [alice], z)
    assert [(s.what, s.person.name, s.path, s.dataset) for s in p.steps] == [
        ("category", "", str(where), "pool/store/data"), ("dataset", "alice", str(where / "alice"), "pool/store/data/alice")]
    assert not p.notes
    owned = []
    said = provision.apply(p, r, z, lambda path, uid, gid: owned.append((path, uid, gid)))
    assert said == [f"made the dataset pool/store/data at {where}, where the storage roots are",
                    f"made the dataset pool/store/data/alice at {where / 'alice'} for alice"]
    assert ["zfs", "create", "-p", "pool/store/data"] in z.calls  # the category takes no quota: that is each owner's
    assert ["zfs", "set", f"mountpoint={where}", "pool/store/data"] in z.calls
    assert ["zfs", "create", "-o", "refquota=50G", "pool/store/data/alice"] in z.calls
    assert stat.S_IMODE(where.stat().st_mode) == 0o755 and (str(where), ME, MINE) in owned
    again = provision.plan(r, [Person("alice", ME, MINE, "")], z)
    assert again.steps == [] and again.notes == []


def test_a_directory_with_things_in_it_is_never_mounted_over(tmp_path):
    r = site(tmp_path, "pool/data")
    (tmp_path / "poolmnt").mkdir()
    z = Zfs("pool", tmp_path / "poolmnt")
    (tmp_path / "data" / "carol").mkdir()  # someone's files, in a plain directory where the dataset would mount
    alice = Person("alice", 20001, 20001, "")
    p = provision.plan(r, [alice], z)
    assert p.steps == [] and p.notes == [f"{tmp_path / 'data'} has things in it and is not the dataset pool/data: "
                                         "left as it is — no storage root is made in it"]
    assert provision.apply(p, r, z) == [] and not any(c[:2] == ["zfs", "create"] for c in z.calls)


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


def test_without_the_pool_nothing_is_made_and_a_parent_that_is_not_mounted_is_mounted(tmp_path):
    r = site(tmp_path, "nopool/absent")
    z = Zfs("pool/data", tmp_path / "data")
    alice = Person("alice", 20001, 20001, str(tmp_path / "home" / "alice"))
    p = provision.plan(r, [alice], z)
    assert [s.what for s in p.steps] == ["home"] and "nopool/absent: zfs does not list it" in p.notes[0]
    z.sets["nopool/absent"] = (str(tmp_path / "data"), False)  # there, and not mounted (after a boot)
    p = provision.plan(r, [alice], z)
    assert [(s.what, s.person.name, s.dataset) for s in p.steps] == [
        ("mount", "", "nopool/absent"), ("dataset", "alice", "nopool/absent/alice"), ("home", "alice", "")]
    assert provision.apply(p, r, z, lambda *a: None)[0] == f"mounted nopool/absent at {tmp_path / 'data'}"
    assert z.sets["nopool/absent"][1] and (tmp_path / "data" / "alice").is_dir()
    z.sets["nopool/absent"] = (str(tmp_path / "data"), False)  # not mounted again, and its bare mount point was written into
    q = provision.plan(r, [Person("bob", 20002, 20002, "")], z)
    assert q.steps == [] and "is not mounted and" in q.notes[0] and "has things in it" in q.notes[0]


def test_a_parent_that_cannot_be_mounted_is_said_once_and_nothing_is_tried_in_it(tmp_path):
    r = site(tmp_path, "pool/data")
    z = Zfs("pool/data", tmp_path / "data")
    z.sets["pool/data"] = (str(tmp_path / "data"), False)
    z.fail.add("mount")
    p = provision.plan(r, [Person("alice", 20001, 20001, ""), Person("bob", 20002, 20002, "")], z)
    assert [s.what for s in p.steps] == ["mount", "dataset", "dataset"]
    assert provision.apply(p, r, z, lambda *a: None) == ["could not mount pool/data: cannot mount: busy"]
    assert not any(c[:2] == ["zfs", "create"] for c in z.calls)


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


# ── a project's storage: the group's, as a person's is their private group's ──────────────


def psite(tmp_path, dataset="", quota=""):
    """The people's site with a directory for the projects' roots, a record of them and a Samba directory."""
    (tmp_path / "project").mkdir(exist_ok=True)
    os.chmod(tmp_path / "project", 0o755)
    (tmp_path / "samba").mkdir(exist_ok=True)
    return dataclasses.replace(site(tmp_path), projects_root=str(tmp_path / "project"), projects_dataset=dataset,
                               project_quota=quota, gid_min=30000, gid_max=39999, projects_db=str(tmp_path / "projects.db"),
                               smb_conf=str(tmp_path / "samba" / "site-projects.conf"))


def record(tmp_path, **archived):
    """The portal's record, as far as the provisioner reads it: which projects are archived."""
    con = sqlite3.connect(tmp_path / "projects.db")
    con.execute("CREATE TABLE IF NOT EXISTS projects (cn TEXT PRIMARY KEY, archived REAL NOT NULL DEFAULT 0)")
    for cn, when in archived.items():
        con.execute("INSERT OR REPLACE INTO projects VALUES (?, ?)", (cn, when))
    con.commit()
    con.close()


def test_projects_are_the_groups_in_the_portals_gid_range(tmp_path):
    groups = [grp.struct_group(g) for g in (("alpha", "x", 30001, ["alice", "bob"]), ("admin", "x", 10000, []),
                                            ("beta", "x", 39999, []), ("alice", "x", 20001, []), ("Bad name", "x", 30002, []))]
    assert provision.projects(psite(tmp_path), lambda: groups) == [Person("alpha", 0, 30001, ""), Person("beta", 0, 39999, "")]


def test_a_project_gets_a_root_that_is_roots_with_its_group(tmp_path):
    r = psite(tmp_path)
    alpha = Person("alpha", 0, 30001, "")
    p = provision.plan(r, [], never, [alpha])
    root = tmp_path / "project" / "alpha"
    assert [(s.what, s.path, s.mode) for s in p.steps] == [("directory", str(root), 0o2770)] and not p.notes
    owned = []
    done = provision.apply(p, r, never, chown=lambda path, uid, gid: owned.append((path, uid, gid)))
    assert done == [f"made the storage root {root} for alpha"] and owned == [(str(root), 0, 30001)]
    assert stat.S_IMODE(os.stat(root).st_mode) == 0o2770 and os.listdir(root) == []  # no skeleton: it is no home
    # there now, and here the test's own group's: a project of that gid has nothing left to make, another is told
    assert provision.plan(r, [], never, [Person("alpha", 0, MINE, "")]).steps == []
    said = provision.plan(r, [], never, [alpha])
    assert said.steps == [] and said.notes == [f"alpha: {root} belongs to gid {MINE}: left as it is"]
    # nothing where the site keeps no projects' storage, and one line where its directory is not there
    assert provision.plan(dataclasses.replace(r, projects_root=""), [], never, [alpha]).steps == []
    # where the projects' directory is not there, it is made first; with no project nothing is
    gone = dataclasses.replace(r, projects_root=str(tmp_path / "nowhere"))
    p = provision.plan(gone, [], never, [alpha, Person("beta", 0, 30002, "")])
    assert [(s.what, s.person.name) for s in p.steps] == [("category", ""), ("directory", "alpha"), ("directory", "beta")]
    assert not p.notes and provision.plan(gone, [], never, []).steps == []


def test_the_projects_category_is_made_as_the_peoples_is(tmp_path):
    alpha = Person("alpha", 0, 30001, "")
    where = tmp_path / "shared" / "project"
    r = dataclasses.replace(psite(tmp_path), projects_root=str(where))
    owned = []
    said = provision.apply(provision.plan(r, [], never, [alpha]), r, never, chown=lambda path, uid, gid: owned.append((path, uid, gid)))
    assert said == [f"made the directory {where}, where the storage roots are", f"made the storage root {where / 'alpha'} for alpha"]
    assert stat.S_IMODE(where.stat().st_mode) == 0o755 and (str(where), ME, MINE) in owned
    assert (str(where / "alpha"), 0, 30001) in owned and stat.S_IMODE((where / "alpha").stat().st_mode) == 0o2770
    # as datasets: the projects' own, with what is missing above it, mounted at the projects' directory
    d = dataclasses.replace(psite(tmp_path), projects_root=str(tmp_path / "pj"), projects_dataset="tank/site/project")
    (tmp_path / "tankmnt").mkdir()
    z = Zfs("tank", tmp_path / "tankmnt")
    p = provision.plan(d, [], z, [alpha])
    assert [(s.what, s.dataset) for s in p.steps] == [("category", "tank/site/project"), ("dataset", "tank/site/project/alpha")]
    provision.apply(p, d, z, chown=lambda *a: None)
    assert ["zfs", "create", "-p", "tank/site/project"] in z.calls
    assert ["zfs", "set", f"mountpoint={tmp_path / 'pj'}", "tank/site/project"] in z.calls
    assert stat.S_IMODE((tmp_path / "pj" / "alpha").stat().st_mode) == 0o2770
    again = provision.plan(d, [], z, [Person("alpha", 0, MINE, "")])
    assert again.steps == [] and again.notes == []
    # one run makes both kinds' categories: a person's and a project's, each before its roots
    both = dataclasses.replace(site(tmp_path, storage=str(tmp_path / "a" / "{uid}")), projects_root=str(tmp_path / "b"),
                               gid_min=30000, gid_max=39999)
    q = provision.plan(both, [Person("alice", 20001, 20001, "")], never, [alpha])
    assert [(s.what, s.person.name) for s in q.steps] == [("category", ""), ("directory", "alice"), ("category", ""), ("directory", "alpha")]


def test_with_a_dataset_a_project_gets_a_child_of_it(tmp_path):
    r = psite(tmp_path, "tank/project", "50G")
    z = Zfs("tank/project", tmp_path / "project")
    (tmp_path / "project" / "old").mkdir()  # a directory from before is said, never turned into a dataset here
    p = provision.plan(r, [], z, [Person("alpha", 0, 30001, ""), Person("old", 0, 30002, "")])
    root = tmp_path / "project" / "alpha"
    assert [(s.what, s.dataset, s.mode, s.quota) for s in p.steps] == [("dataset", "tank/project/alpha", 0o2770, "50G")]
    assert p.notes == [f"old: {tmp_path / 'project' / 'old'} is a directory, not the dataset tank/project/old: left as it is"]
    owned = []
    provision.apply(p, r, z, chown=lambda path, uid, gid: owned.append((uid, gid)))
    assert ["zfs", "create", "-o", "refquota=50G", "tank/project/alpha"] in z.calls
    assert owned == [(0, 30001)] and stat.S_IMODE(os.stat(root).st_mode) == 0o2770
    # the people's quota and mode are their own: one plan makes both kinds
    both = provision.plan(r, [Person("alice", 20001, 20001, "")], z, [Person("beta", 0, 30003, "")])
    assert [(s.person.name, s.what, s.mode, s.quota) for s in both.steps] == [("alice", "directory", 0o750, ""),
                                                                              ("beta", "dataset", 0o2770, "50G")]
    # the parent is not there: said, and nothing made
    lost = provision.plan(dataclasses.replace(r, projects_dataset="tank/none"), [], z, [Person("beta", 0, 30003, "")])
    assert lost.steps == [] and "tank/none: zfs does not list it" in lost.notes[0]


def test_each_live_project_with_its_root_has_a_share_and_the_file_is_written_only_when_it_differs(tmp_path):
    r = psite(tmp_path)
    for cn in ("alpha", "gamma", "other"):
        (tmp_path / "project" / cn).mkdir()
    groups = [Person("alpha", 0, MINE, ""), Person("beta", 0, MINE, ""), Person("gamma", 0, MINE, ""), Person("other", 0, MINE + 1, "")]
    record(tmp_path, alpha=0, gamma=1_700_000_000.0)  # gamma is archived; beta has no root yet; other's root is not its own
    conf = tmp_path / "samba" / "site-projects.conf"
    calls = []
    sh = lambda cmd: (calls.append(cmd), (0, ""))[1]  # noqa: E731
    assert provision.shares(r, groups, sh, check=True) == [f"would write {conf}: 1 project share(s)"] and not conf.exists()
    assert provision.shares(r, groups, sh) == [f"wrote {conf}: 1 project share(s)"]
    text = conf.read_text()
    assert text.count("[") == 1 and f"[alpha]\n    path = {tmp_path / 'project' / 'alpha'}\n    valid users = @alpha\n    force group = alpha\n" in text
    assert "read only = no" in text and "create mask = 0660" in text and "directory mask = 2770" in text
    assert "access based share enum = yes" in text  # the server's list shows a project's share to its members alone
    assert calls == [["smbcontrol", "all", "reload-config"]] and stat.S_IMODE(os.stat(conf).st_mode) == 0o644
    assert provision.shares(r, groups, sh) == [] and len(calls) == 1  # as it is: not written, smbd not told
    record(tmp_path, gamma=0)  # restored: its share comes back; archived again: withdrawn, the files stay
    assert provision.shares(r, groups, sh) == [f"wrote {conf}: 2 project share(s)"] and "[gamma]" in conf.read_text()
    record(tmp_path, gamma=1_700_000_001.0)
    provision.shares(r, groups, sh)
    assert "[gamma]" not in conf.read_text() and (tmp_path / "project" / "gamma").is_dir() and len(calls) == 3
    # smbd not there to be told: the file is written and it is said
    record(tmp_path, alpha=5.0)
    assert "smbd was not told to reload" in provision.shares(r, groups, lambda cmd: (127, "not found"))[0]
    # no Samba on this host, or no file named: nothing
    assert provision.shares(dataclasses.replace(r, smb_conf=str(tmp_path / "none" / "x.conf")), groups, never) == []
    assert provision.shares(dataclasses.replace(r, smb_conf=""), groups, never) == []


def test_check_prints_a_projects_root_and_the_shares_too(tmp_path, monkeypatch, capsys):
    r = psite(tmp_path)
    (tmp_path / "project" / "beta").mkdir()
    monkeypatch.setattr(provision, "rules", lambda: r)
    monkeypatch.setattr(provision, "people", lambda rules: [])
    monkeypatch.setattr(provision, "projects", lambda rules: [Person("alpha", 0, 30001, ""), Person("beta", 0, MINE, "")])
    monkeypatch.setattr(provision, "run", never)
    assert provision.main(["--check"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"alpha: would make the storage root {tmp_path / 'project' / 'alpha'}",
        f"would write {tmp_path / 'samba' / 'site-projects.conf'}: 1 project share(s)"]
    assert not (tmp_path / "project" / "alpha").exists() and not (tmp_path / "samba" / "site-projects.conf").exists()
