"""People's storage roots and homes, made by root (docs/projects.md "People's storage").

The portal makes an account as a directory entry: a name, a uid, the path of a home. It makes no
directory — it is not root, and what it made would be its own. Nothing else makes one either: a home
made at sign-in (pam_mkhomedir) is made only when a PAM session opens, and people come in by the
web, SMB and NFS, which open none; and the storage root is not the entry's home at all.

So root makes the difference true, as it stages mounts (refhandbook/agents/mounts.py): for every
account NSS lists in the uid range the portal gives people (PORTAL_UID_MIN..PORTAL_UID_MAX),

    the storage root   PORTAL_STORAGE_FORMAT ({uid}: the account's name), the person's and their
                       private group's. Where PORTAL_STORAGE_DATASET names a ZFS dataset, a child of
                       it named as the account and mounted there — a dataset per owner: its own
                       quota (PORTAL_STORAGE_QUOTA, a refquota given once, when it is made), its own
                       snapshots, sent and destroyed by itself. Unset: a directory.
    the home           the entry's home, with /etc/skel in it, when it is another path.

Only what is missing is made. Nothing is removed, overwritten or given to another owner: a deleted
account keeps its files (as the portal says), and a path that exists is left as it is — reported
when it is not the person's.

The roots of one kind of owner are in one place, their category: the directory they are in (/data for
/data/{uid}; PORTAL_PROJECTS_ROOT for the projects') and, where one is named, the dataset theirs are
children of (PORTAL_STORAGE_DATASET, PORTAL_PROJECTS_DATASET). The category is made as a root is — by
the same maker, under the same guard, in the same two forms — when an owner of the kind needs a root
and it is missing: the dataset (with the datasets missing above it, under a pool that is there) mounted
at that directory, or mounted when it is there and is not; else the directory, with the directories
missing above it. Root's, 0755, as the directory above it is root's. A directory with things in it is
never mounted over: it is said and left, and no root of that kind is made until root has looked.

A project is a group of more than one, and its storage is the group's as a person's is their private
group's (docs/projects.md). For every project group NSS lists (a gid in PORTAL_PROJECT_GID_MIN..MAX):

    the storage root   <PORTAL_PROJECTS_ROOT>/<cn>, root's with the project's group, mode 2770 (what a
                       member makes in it is the group's). A child of PORTAL_PROJECTS_DATASET where one
                       is named (PORTAL_PROJECT_QUOTA its refquota), else a directory.
    the share          a section [<cn>] in PORTAL_PROJECTS_SMB_CONF for every project that has its root
                       and is not archived (the portal's record says which): valid users = @<cn>,
                       force group = <cn>. The file is written only when it differs, and smbd is told
                       to reload; the host's admin includes it once from smb.conf. An archived or
                       deleted project loses its section and keeps its files.

`python -m portal.provision` does it, as root, from <name>-provision.service: started when the
portal makes an account or a project, or archives, restores or deletes one (it writes
<state>/provision-requests, which <name>-provision.path watches) and every minute by
<name>-provision.timer. --check prints what it would do and changes nothing.

Directories from before. Where a storage root is still a plain directory of the parent dataset, it
stays one until root says so: `--adopt NAME…` (or `--adopt-all`) turns it into the dataset. The
directory is renamed aside (<parent>/.before-dataset/NAME, root's alone), the dataset is made in its
place, everything is copied in as it is (owners, modes, times, hard links, extended attributes; the
kernel clones the blocks where the pool allows) and the two trees are compared. The directory aside
is kept: root removes it after a look. Run again, it goes on where it stopped and never writes over
what the dataset already has. A mount staged from the old directory (the sandbox's, the vault's)
would go on writing there, so adopting refuses while one is mounted, or with --unstage unmounts
them first (their reconcilers stage them again within a minute, from the dataset). Do it while the
person is not connected: a file left open over SMB or NFS keeps writing to the directory aside.

Standard library only: this runs as root.
"""

from __future__ import annotations

import argparse
import grp
import os
import pwd
import re
import sqlite3
import stat
import subprocess
import sys
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

NAME_RE = re.compile(r"^[a-z_][a-z0-9_.-]{0,63}$")  # an account's name; it also names the dataset
ASIDE = ".before-dataset"  # in the parent dataset: the directories adopted, kept until root removes them
PART = ".~provision~"  # a file being copied, until it is whole (one at a time in a directory)
SKEL = "/etc/skel"
LOGIN_DEFS = "/etc/login.defs"
MOUNTINFO = "/proc/self/mountinfo"
PROJECT_MODE = 0o2770  # a project's storage root: the group's, and what is made in it stays the group's
CATEGORY_MODE = 0o755  # the directory the roots of one kind are in: root's, and everyone passes through it
ACCOUNT = ("{uid}", "{user}")  # how the storage template names the account: the portal's word, the mounts'
SHARES_HEAD = ("# Written by the provisioner (portal/provision.py): a share for each project that has its storage root.\n"
               "# Not to be edited: it is written again when the projects change. Include it once from smb.conf.\n")

Sh = Callable[[list[str]], tuple[int, str]]  # a command: its exit status, and what it printed (its error when it failed)
Chown = Callable[[str, int, int], None]


class ProvisionError(Exception):
    pass


def request(path: str) -> None:
    """Ask root to provision now (the portal, when it makes an account): <name>-provision.path watches
    this file. Best effort: the timer comes by within a minute anyway."""
    try:
        Path(path).write_text(f"{time.time()}\n")
    except OSError:
        pass


def home_mode(path: str = LOGIN_DEFS) -> int:
    """What this system gives a new home (login.defs HOME_MODE); the person's alone where it says nothing."""
    try:
        for line in Path(path).read_text().splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] == "HOME_MODE":
                return int(parts[1], 8) & 0o7777
    except (OSError, ValueError):
        pass
    return 0o700


@dataclass(frozen=True)
class Rules:
    uid_min: int  # the accounts the portal gives a uid: PORTAL_UID_MIN..PORTAL_UID_MAX
    uid_max: int
    storage: str  # PORTAL_STORAGE_FORMAT
    dataset: str = ""  # PORTAL_STORAGE_DATASET: the parent of each owner's dataset; "": directories
    quota: str = ""  # PORTAL_STORAGE_QUOTA: a new dataset's refquota; "": none
    mode: int = 0o700  # of a new storage root and a new home
    skel: str = SKEL
    trusted: int = 0  # root creates only in directories that are this uid's alone to write in
    projects_root: str = ""  # PORTAL_PROJECTS_ROOT: the directory of the projects' storage roots; "": none is made
    projects_dataset: str = ""  # PORTAL_PROJECTS_DATASET: the parent of each project's dataset; "": directories
    project_quota: str = ""  # PORTAL_PROJECT_QUOTA: a new project dataset's refquota; "": none
    gid_min: int = 0  # the groups that are projects: PORTAL_PROJECT_GID_MIN..PORTAL_PROJECT_GID_MAX
    gid_max: int = -1
    projects_db: str = ""  # the portal's record of projects (which are archived), read-only
    smb_conf: str = ""  # PORTAL_PROJECTS_SMB_CONF: the projects' share sections; "": none is written


def rules() -> Rules:
    """The portal's own settings (portal/config.py): one place says where a person's storage is."""
    from .config import Settings

    s = Settings()
    return Rules(s.uid_min, s.uid_max, s.storage_format, s.storage_dataset, s.storage_quota, home_mode(),
                 projects_root=s.projects_root, projects_dataset=s.projects_dataset, project_quota=s.project_quota,
                 gid_min=s.project_gid_min, gid_max=s.project_gid_max, projects_db=s.projects_db,
                 smb_conf=s.projects_smb_conf)


@dataclass(frozen=True)
class Person:
    name: str
    uid: int
    gid: int
    home: str


def people(r: Rules, accounts: Callable[[], Iterable[pwd.struct_passwd]] = pwd.getpwall) -> list[Person]:
    """The accounts NSS lists with a uid the portal gave."""
    found: dict[str, Person] = {}
    for pw in accounts():
        if r.uid_min <= pw.pw_uid <= r.uid_max and NAME_RE.match(pw.pw_name):
            found.setdefault(pw.pw_name, Person(pw.pw_name, pw.pw_uid, pw.pw_gid, pw.pw_dir))
    return sorted(found.values(), key=lambda p: p.name)


def projects(r: Rules, groups: Callable[[], Iterable[grp.struct_group]] = grp.getgrall) -> list[Person]:
    """The project groups NSS lists (a gid in the portal's project range), each as the owner of its
    storage: root's, with the group's gid."""
    found: dict[str, Person] = {}
    for g in groups():
        if r.gid_min <= g.gr_gid <= r.gid_max and NAME_RE.match(g.gr_name):
            found.setdefault(g.gr_name, Person(g.gr_name, 0, g.gr_gid, ""))
    return sorted(found.values(), key=lambda p: p.name)


def project_root(r: Rules, cn: str) -> str:
    return os.path.normpath(os.path.join(r.projects_root, cn))


def archived(db: str) -> set[str]:
    """The projects the portal's record holds as archived (read-only; none where it cannot be read)."""
    if not db or not os.path.exists(db):
        return set()
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=10)
    except sqlite3.Error:
        return set()
    try:
        return {row[0] for row in con.execute("SELECT cn FROM projects WHERE archived != 0")}
    except sqlite3.Error:
        return set()
    finally:
        con.close()


def storage_of(r: Rules, name: str) -> str:
    try:
        path = os.path.normpath(r.storage.format(uid=name, user=name))
    except (KeyError, IndexError, ValueError) as e:
        raise ProvisionError(f"PORTAL_STORAGE_FORMAT: bad template {r.storage!r}: {e}") from e
    if not path.startswith("/") or path.count("/") < 2:
        raise ProvisionError(f"PORTAL_STORAGE_FORMAT: {r.storage!r} must give a path below a directory, such as /data/{{uid}}")
    return path


def run(cmd: list[str]) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True)
    except OSError as e:
        return 127, str(e)
    return r.returncode, (r.stdout if r.returncode == 0 else (r.stderr or r.stdout)).rstrip("\n")


# ── ZFS ───────────────────────────────────────────────────────────────


def datasets(parent: str, sh: Sh) -> dict[str, tuple[str, bool]] | None:
    """The parent dataset and its children: name → (mount point, mounted). None: zfs cannot say."""
    rc, out = sh(["zfs", "list", "-H", "-r", "-d", "1", "-o", "name,mountpoint,mounted", parent])
    if rc != 0:
        return None
    found = {}
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) == 3:
            found[parts[0]] = (parts[1], parts[2] == "yes")
    return found


def make_dataset(child: str, at: str, quota: str, sh: Sh, above: bool = False) -> str | None:
    """A new dataset mounted at `at` — with `above`, the datasets missing above it too (zfs create -p).
    None, or why it is not there."""
    rc, out = sh(["zfs", "create", *(["-p"] if above else []), *(["-o", f"refquota={quota}"] if quota else []), child])
    if rc != 0:
        return f"zfs create {child}: {out or rc}"
    rc, out = sh(["zfs", "get", "-H", "-o", "value", "mountpoint", child])
    if rc == 0 and out.strip() != at:  # not where the parent's mount point puts it: said outright
        rc, out = sh(["zfs", "set", f"mountpoint={at}", child])
        if rc != 0:
            return f"zfs set mountpoint={at} {child}: {out or rc}"
    now = datasets(child.rpartition("/")[0], sh) or {}
    if now.get(child) != (at, True):
        return f"{child} was made but is not mounted at {at}"
    return None


def aside_of(parent: str, name: str) -> tuple[Path, Path]:
    """Where an adopted directory is kept, and the mark that its copy was whole."""
    d = Path(parent) / ASIDE
    return d / name, d / f"{name}.done"


# ── what should be, and making it so ───────────────────────────────────────


@dataclass(frozen=True)
class Step:
    what: str  # "category" | "dataset" | "directory" | "mount" | "home" | "adopt"
    person: Person  # the owner: a person, or a project (root's, with the group's gid)
    path: str
    dataset: str = ""
    mode: int = 0o700  # of what is made (the owner's alone where nothing says more)
    quota: str = ""  # a new dataset's refquota


@dataclass
class Plan:
    steps: list[Step] = field(default_factory=list)
    adopt: list[Step] = field(default_factory=list)  # directories where a dataset should be: left until --adopt
    notes: list[str] = field(default_factory=list)  # what is not as it should be, and is left alone
    kept: list[str] = field(default_factory=list)  # directories aside after an adoption, for root to remove


def _lstat(path: str | Path) -> os.stat_result | None:
    try:
        return os.lstat(path)
    except OSError:
        return None


def _once(notes: list[str], note: str) -> None:
    if note not in notes:
        notes.append(note)


KEEPER = Person("", 0, 0, "")  # a category has no owner of its own: it is root's, as the directory above it is


def _empty(path: str) -> bool:
    """Nothing is there, or a directory with nothing in it: a dataset mounted there hides nothing."""
    try:
        with os.scandir(path) as it:
            return next(it, None) is None
    except FileNotFoundError:
        return True
    except OSError:
        return False


def people_dir(r: Rules) -> str:
    """The directory the people's storage roots are in — the people's category — where the template's last
    part is the account alone (/data/{uid} → /data). "" where the template puts the account elsewhere:
    there is no one directory for everyone then, and none is made."""
    head, _, last = r.storage.rstrip("/").rpartition("/")
    return os.path.normpath(head) if last in ACCOUNT and head.startswith("/") and "{" not in head else ""


def _category(out: Plan, directory: str, dataset: str, sh: Sh) -> tuple[dict[str, tuple[str, bool]] | None, str, bool]:
    """The category of one kind of owner, in a run where an owner of the kind needs a root: what is missing
    of it is planned, to be made as a root is; what cannot be is said in `out.notes`. Returns the dataset
    as zfs lists it with its children (None: directories), its mount point, and whether roots of the kind
    can be planned in this run."""
    if not dataset:
        if directory and _lstat(directory) is None:
            out.steps.append(Step("category", KEEPER, directory, "", CATEGORY_MODE))
        return None, "", True
    known = datasets(dataset, sh)
    if known and dataset in known:
        at, is_mounted = known[dataset]
        if not is_mounted:
            if not _empty(at):
                out.notes.append(f"{dataset} is not mounted and {at} has things in it: left as it is — "
                                 "no storage root is made until it is mounted")
                return None, "", False
            out.steps.append(Step("mount", KEEPER, at, dataset))
        if directory and at != directory and _lstat(directory) is None:  # mounted elsewhere: the roots' own directory
            out.steps.append(Step("category", KEEPER, directory, "", CATEGORY_MODE))
        return known, at, True
    pool = dataset.partition("/")[0]
    if not directory or pool == dataset or datasets(pool, sh) is None:  # nowhere to mount it, or no pool to make it in
        out.notes.append(f"{dataset}: zfs does not list it — no storage root is made until it does")
        return None, "", False
    if not _empty(directory):
        out.notes.append(f"{directory} has things in it and is not the dataset {dataset}: left as it is — "
                         "no storage root is made in it")
        return None, "", False
    out.steps.append(Step("category", KEEPER, directory, dataset, CATEGORY_MODE))
    return {dataset: (directory, True)}, directory, True  # as it will be: no child yet


def _coming(out: Plan, directory: str) -> bool:
    return any(s.person is KEEPER and s.path == directory for s in out.steps)


def plan(r: Rules, who: list[Person], sh: Sh = run, projects: Iterable[Person] = ()) -> Plan:
    """What is missing now: each person's storage root (a dataset, or a directory) and home, and each
    project's storage root — the group's, as a person's is their private group's — and before the roots
    of a kind, what is missing of their category."""
    out = Plan()
    known, parent, ok = _category(out, people_dir(r), r.dataset, sh) if who else (None, "", True)
    for p in who:
        try:
            root = storage_of(r, p.name)
        except ProvisionError as e:
            out.notes.append(str(e))
            break
        st = _lstat(root)
        above = os.path.dirname(root)
        if not ok:
            pass  # the category's own line says why
        elif st is None and not os.path.isdir(above) and not _coming(out, above):
            _once(out.notes, f"{above} does not exist — no storage root is made in it")
        elif known is not None:
            child = f"{r.dataset}/{p.name}"
            aside, done = aside_of(parent, p.name)
            if aside.is_dir() and not done.exists():
                out.notes.append(f"{p.name}: the move of {root} into {child} is not finished — run --adopt {p.name}")
            elif child in known:
                at, is_mounted = known[child]
                if at != root:
                    out.notes.append(f"{p.name}: {child} is mounted at {at}, not at {root}: left as it is")
                elif not is_mounted:
                    out.steps.append(Step("mount", p, root, child))
                elif st is not None and st.st_uid != p.uid:
                    out.notes.append(f"{p.name}: {root} belongs to uid {st.st_uid}: left as it is")
                if aside.is_dir():
                    out.kept.append(f"{p.name}: the directory from before {child} is kept at {aside} — remove it after a look")
            elif st is None:
                out.steps.append(Step("dataset", p, root, child, r.mode, r.quota))
            elif stat.S_ISDIR(st.st_mode) and st.st_dev == os.stat(parent).st_dev:
                out.adopt.append(Step("adopt", p, root, child))
            else:
                out.notes.append(f"{p.name}: {root} is not a directory of {r.dataset}: left as it is")
        elif not r.dataset:
            if st is None:
                out.steps.append(Step("directory", p, root, "", r.mode))
            elif not stat.S_ISDIR(st.st_mode):
                out.notes.append(f"{p.name}: {root} is not a directory: left as it is")
            elif st.st_uid != p.uid:
                out.notes.append(f"{p.name}: {root} belongs to uid {st.st_uid}: left as it is")
        home = os.path.normpath(p.home) if p.home.startswith("/") else ""
        if home.count("/") >= 2 and home != root and _lstat(home) is None:
            if os.path.isdir(os.path.dirname(home)):
                out.steps.append(Step("home", p, home, "", r.mode))
            else:
                _once(out.notes, f"{os.path.dirname(home)} does not exist — no home is made in it")
    groups = list(projects) if r.projects_root else []
    known, parent, ok = (_category(out, os.path.normpath(r.projects_root), r.projects_dataset, sh) if groups
                         else (None, "", True))
    for p in groups if ok else []:
        root = project_root(r, p.name)
        st = _lstat(root)
        above = os.path.dirname(root)
        if st is None and not os.path.isdir(above) and not _coming(out, above):
            _once(out.notes, f"{above} does not exist — no project's storage root is made in it")
        elif st is not None and not stat.S_ISDIR(st.st_mode):
            out.notes.append(f"{p.name}: {root} is not a directory: left as it is")
        elif known is not None:
            child = f"{r.projects_dataset}/{p.name}"
            if child in known:
                at, is_mounted = known[child]
                if at != root:
                    out.notes.append(f"{p.name}: {child} is mounted at {at}, not at {root}: left as it is")
                elif not is_mounted:
                    out.steps.append(Step("mount", p, root, child))
                elif st is not None and st.st_gid != p.gid:
                    out.notes.append(f"{p.name}: {root} belongs to gid {st.st_gid}: left as it is")
            elif st is None:
                out.steps.append(Step("dataset", p, root, child, PROJECT_MODE, r.project_quota))
            else:
                out.notes.append(f"{p.name}: {root} is a directory, not the dataset {child}: left as it is")
        elif not r.projects_dataset:
            if st is None:
                out.steps.append(Step("directory", p, root, "", PROJECT_MODE))
            elif st.st_gid != p.gid:
                out.notes.append(f"{p.name}: {root} belongs to gid {st.st_gid}: left as it is")
    return out


def share_sections(r: Rules, live: list[Person]) -> str:
    """smb.conf sections, one share a project: the group's, and what is made through it stays the group's. The list a
    client shows on connecting to the server holds a project's share only for its members (access based share enum:
    Samba checks valid users as it lists) — one's own storage and one's projects, as the site's files page lists them."""
    out = [SHARES_HEAD]
    for p in live:
        out.append(f"[{p.name}]\n    path = {project_root(r, p.name)}\n    valid users = @{p.name}\n"
                   f"    force group = {p.name}\n    read only = no\n    create mask = 0660\n    directory mask = 2770\n"
                   f"    access based share enum = yes\n")
    return "\n".join(out)


def shares(r: Rules, projects: Iterable[Person], sh: Sh = run, check: bool = False) -> list[str]:
    """Keep the projects' share sections as the projects are: a section for each that is not archived and
    has its storage root with its own group. Written only when it differs, then smbd is told to reload.
    Nothing where the file's directory is absent (no Samba on this host). Returns what it did — with
    `check`, what it would do."""
    if not r.smb_conf or not r.projects_root:
        return []
    conf = Path(r.smb_conf)
    if not conf.parent.is_dir():
        return []
    gone = archived(r.projects_db)
    live = []
    for p in projects:
        st = _lstat(project_root(r, p.name))
        if p.name not in gone and st is not None and stat.S_ISDIR(st.st_mode) and st.st_gid == p.gid:
            live.append(p)
    text = share_sections(r, live)
    try:
        old = conf.read_text()
    except OSError:
        old = None
    if old == text:
        return []
    if check:
        return [f"would write {conf}: {len(live)} project share(s)"]
    tmp = conf.with_name(conf.name + ".new")
    tmp.write_text(text)
    os.chmod(tmp, 0o644)
    tmp.replace(conf)
    rc, out = sh(["smbcontrol", "all", "reload-config"])
    return [f"wrote {conf}: {len(live)} project share(s)" + ("" if rc == 0 else f" (smbd was not told to reload: {out or rc})")]


def _may_create_in(path: str, trusted: int) -> str | None:
    """Why root should not create `path`: None when the directory above is root's alone to write in
    (anyone else who could write there could put something else in the path's place)."""
    above = os.path.dirname(path)
    try:
        st = os.stat(above)
    except OSError:
        return f"{above} does not exist"
    if not stat.S_ISDIR(st.st_mode):
        return f"{above} is not a directory"
    if st.st_uid != trusted or (st.st_mode & 0o022 and not st.st_mode & stat.S_ISVTX):
        return f"{above} is not root's alone to create in (its owner, or its mode {stat.S_IMODE(st.st_mode):04o})"
    return None


def describe(s: Step) -> str:
    if s.what == "category":
        return (f"the dataset {s.dataset} at {s.path}" if s.dataset else f"the directory {s.path}") + ", where the storage roots are"
    return {"dataset": f"the dataset {s.dataset} at {s.path}", "directory": f"the storage root {s.path}",
            "home": f"the home {s.path}", "mount": f"{s.dataset} mounted at {s.path}",
            "adopt": f"{s.path}, a directory, into the dataset {s.dataset}"}[s.what]


def whose(s: Step) -> str:
    """How a line about a step begins: the owner's name, and nothing for a category (it is no one's)."""
    return f"{s.person.name}: " if s.person.name else ""


def make_category(s: Step, r: Rules, sh: Sh, chown: Chown) -> str | None:
    """The category of a kind — the directory the storage roots are in, or the dataset mounted there — made
    as a root is: only where the directory above is root's alone to write in, and root's as that directory
    is. What is missing above it is made on the way. None, or why it is not there."""
    top = s.path
    while os.path.dirname(top) != top and _lstat(os.path.dirname(top)) is None:
        top = os.path.dirname(top)  # the highest directory that is missing
    why = _may_create_in(top, r.trusted)
    if why:
        return why
    keeper = os.stat(os.path.dirname(top))
    made = [s.path]
    while made[-1] != top:
        made.append(os.path.dirname(made[-1]))
    if s.dataset:
        why = make_dataset(s.dataset, s.path, "", sh, above=True)
        if why:
            return why
    else:
        for d in reversed(made):
            try:
                os.mkdir(d, 0o700)
            except OSError as e:
                return f"{d}: {e.strerror or e}"
    for d in made:
        if os.path.isdir(d):
            chown(d, keeper.st_uid, keeper.st_gid)
            os.chmod(d, s.mode)
    return None


def apply(p: Plan, r: Rules, sh: Sh = run, chown: Chown = os.lchown) -> list[str]:
    """Make what is missing. Returns what it did."""
    done = []
    lacking: set[str] = set()  # the categories that are not there after all: nothing is tried in them
    for s in p.steps:
        who = s.person
        if os.path.dirname(s.path) in lacking:
            continue
        if s.what == "mount":
            rc, out = sh(["zfs", "mount", s.dataset])
            if rc != 0 and who is KEEPER:
                lacking.add(s.path)
            done.append(f"mounted {s.dataset} at {s.path}" if rc == 0 else f"{whose(s)}could not mount {s.dataset}: {out or rc}")
            continue
        if s.what == "category":
            why = make_category(s, r, sh, chown)
            if why:
                lacking.add(s.path)
            done.append(f"{describe(s)} was not made: {why} — no storage root is made in it" if why else f"made {describe(s)}")
            continue
        why = _may_create_in(s.path, r.trusted)
        if why is None and s.what == "dataset":
            why = make_dataset(s.dataset, s.path, s.quota, sh)
        elif why is None:
            try:
                os.mkdir(s.path, 0o700)
            except OSError as e:
                why = e.strerror or str(e)
        if why:
            done.append(f"{who.name}: {describe(s)} was not made: {why}")
            continue
        lost: list[str] = []
        if (s.what == "home" or os.path.normpath(who.home) == s.path) and os.path.isdir(r.skel):
            lost = copy_tree(r.skel, s.path)  # a new home starts as the system's skeleton, the person's
            for base, dirs, files in os.walk(s.path):
                for n in dirs + files:
                    chown(os.path.join(base, n), who.uid, who.gid)
        chown(s.path, who.uid, who.gid)
        os.chmod(s.path, s.mode)
        done.append(f"made {describe(s)} for {who.name}" + (f" ({len(lost)} of {r.skel} not copied: {lost[0]})" if lost else ""))
    return done


# ── a tree as it is, into another ───────────────────────────────────────


def _meta(a: str, b: str, st: os.stat_result, lost: list[str]) -> None:
    """The owner, then the mode (a change of owner drops set-id bits), the extended attributes, the times."""
    os.lchown(b, st.st_uid, st.st_gid)
    if not stat.S_ISLNK(st.st_mode):
        os.chmod(b, stat.S_IMODE(st.st_mode))
    try:
        names = os.listxattr(a, follow_symlinks=False)
    except OSError:
        names = []
    for n in names:
        try:
            os.setxattr(b, n, os.getxattr(a, n, follow_symlinks=False), follow_symlinks=False)
        except OSError as e:
            lost.append(f"{a}: the attribute {n}: {e.strerror or e}")
    os.utime(b, ns=(st.st_atime_ns, st.st_mtime_ns), follow_symlinks=False)


def _contents(a: str, b: str) -> None:
    src = os.open(a, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        dst = os.open(b, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            try:
                while os.copy_file_range(src, dst, 1 << 30):  # in the kernel: cloned where the pool allows
                    pass
            except OSError:  # not between these two: read and write on from where it stopped
                while chunk := os.read(src, 1 << 20):
                    view = memoryview(chunk)
                    while view:
                        view = view[os.write(dst, view):]
        finally:
            os.close(dst)
    finally:
        os.close(src)


def copy_tree(src: str, dst: str) -> list[str]:
    """Everything in `src` into `dst` (a directory that exists), as it is: kinds, owners, modes, times,
    hard links, extended attributes. What `dst` already has is left (an earlier run's, or its owner's
    since). Returns what could not be carried over."""
    lost: list[str] = []
    links: dict[tuple[int, int], str] = {}
    later = [(src, dst, os.lstat(src))]  # directories take their times last, after what goes into them
    for base, dirs, files in os.walk(src):
        out = os.path.normpath(os.path.join(dst, os.path.relpath(base, src)))
        for n in dirs + files:
            a, b = os.path.join(base, n), os.path.join(out, n)
            st = os.lstat(a)
            there = _lstat(b)
            if stat.S_ISDIR(st.st_mode):
                if there is not None and not stat.S_ISDIR(there.st_mode):
                    lost.append(f"{a}: {b} is in its place and is not a directory")
                    dirs.remove(n)
                    continue
                try:
                    if there is None:
                        os.mkdir(b, 0o700)
                    later.append((a, b, st))
                except OSError as e:
                    lost.append(f"{a}: {e.strerror or e}")
                    dirs.remove(n)
                continue
            many = (st.st_dev, st.st_ino) if st.st_nlink > 1 else None
            if there is not None:
                if many:
                    links.setdefault(many, b)
                continue
            try:
                if many and many in links:
                    os.link(links[many], b, follow_symlinks=False)
                    continue
                if stat.S_ISREG(st.st_mode):
                    part = os.path.join(out, PART)
                    if os.path.lexists(part):
                        os.unlink(part)
                    _contents(a, part)
                    _meta(a, part, st, lost)
                    os.rename(part, b)
                elif stat.S_ISLNK(st.st_mode):
                    os.symlink(os.readlink(a), b)
                    _meta(a, b, st, lost)
                else:  # a fifo, a socket, a device
                    os.mknod(b, st.st_mode, st.st_rdev)
                    _meta(a, b, st, lost)
                if many:
                    links[many] = b
            except OSError as e:
                lost.append(f"{a}: {e.strerror or e}")
    for a, b, st in reversed(later):
        try:
            _meta(a, b, st, lost)
        except OSError as e:
            lost.append(f"{a}: {e.strerror or e}")
    return lost


def compare(old: str, new: str, limit: int = 20) -> list[str]:
    """What of `old` the copy `new` lacks or holds otherwise: kinds, owners, modes, a file's size and
    time, a link's target. What `new` has besides, and a file written there since, is its owner's and is
    not counted."""
    out: list[str] = []
    for base, dirs, files in os.walk(old):
        rel = os.path.relpath(base, old)
        for n in dirs + files:
            name = os.path.normpath(os.path.join(rel, n))
            a, b = os.lstat(os.path.join(base, n)), _lstat(os.path.join(new, name))
            if b is None:
                out.append(f"{name} is not in the copy")
            elif stat.S_ISREG(a.st_mode) and stat.S_ISREG(b.st_mode) and b.st_mtime_ns > a.st_mtime_ns:
                pass  # written since
            elif (stat.S_IFMT(a.st_mode) != stat.S_IFMT(b.st_mode) or (a.st_uid, a.st_gid) != (b.st_uid, b.st_gid)
                  or (not stat.S_ISLNK(a.st_mode) and stat.S_IMODE(a.st_mode) != stat.S_IMODE(b.st_mode))
                  or (stat.S_ISREG(a.st_mode) and (b.st_mtime_ns, b.st_size) != (a.st_mtime_ns, a.st_size))
                  or (stat.S_ISLNK(a.st_mode) and os.readlink(os.path.join(base, n)) != os.readlink(os.path.join(new, name)))):
                out.append(f"{name} differs in the copy")
            if len(out) >= limit:
                return out
    return out


# ── a directory from before, into its dataset ──────────────────────────────────


def binds_into(dataset: str, inside: str, mountinfo: str = MOUNTINFO) -> list[str]:
    """The mount points whose root is at or below `inside`, a path within `dataset`'s own file system:
    binds into a person's directory, such as the ones staged for the sandbox and the vault. Deepest first."""
    def plain(s: str) -> str:
        return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), s)

    out = []
    for line in Path(mountinfo).read_text().splitlines():
        left, sep, right = line.partition(" - ")
        a, b = left.split(), right.split()
        if sep and len(a) > 4 and len(b) > 1 and b[1] == dataset:
            root = plain(a[3])
            if root == inside or root.startswith(inside.rstrip("/") + "/"):
                out.append(plain(a[4]))
    return sorted(out, key=len, reverse=True)


def adopt(name: str, r: Rules, who: list[Person], sh: Sh = run, *, unstage: bool = False,
          mountinfo: str = MOUNTINFO) -> list[str]:
    """Turn a person's storage root from a directory of the parent dataset into a dataset of its own,
    or go on with a move that stopped. Returns what it did; ProvisionError says why it did not."""
    if not r.dataset:
        raise ProvisionError("PORTAL_STORAGE_DATASET is not set: storage roots are directories here")
    if not any(p.name == name for p in who):
        raise ProvisionError("no such account in the portal's uid range")
    known = datasets(r.dataset, sh)
    if not known or not known.get(r.dataset, ("", False))[1]:
        raise ProvisionError(f"{r.dataset} is not there, or not mounted")
    parent = known[r.dataset][0]
    root, child = storage_of(r, name), f"{r.dataset}/{name}"
    aside, done = aside_of(parent, name)
    said = []
    if child not in known:
        if _lstat(aside) is None:  # the directory is in its place: aside it goes
            st = _lstat(root)
            if st is None or not stat.S_ISDIR(st.st_mode) or st.st_dev != os.stat(parent).st_dev:
                raise ProvisionError(f"{root} is not a directory of {r.dataset}")
            why = _may_create_in(root, r.trusted)
            if why:
                raise ProvisionError(why)
            held = binds_into(r.dataset, "/" + os.path.relpath(root, parent), mountinfo)
            if held and not unstage:
                raise ProvisionError(f"{root} is mounted at {', '.join(held)}: what is written there would stay in the old "
                                     "directory — stop what uses it, or pass --unstage")
            for m in held:
                rc, out = sh(["umount", "--lazy", m])
                if rc != 0:
                    raise ProvisionError(f"could not unmount {m}: {out or rc}")
                said.append(f"unmounted {m}")
            aside.parent.mkdir(mode=0o700, exist_ok=True)
            os.chmod(aside.parent, 0o700)
            os.rename(root, aside)
        elif _lstat(root) is not None:
            raise ProvisionError(f"both {root} and {aside} are there and {child} is not: look before going on")
        why = make_dataset(child, root, r.quota, sh)
        if why:
            if _lstat(root) is None:
                os.rename(aside, root)  # as it was
            raise ProvisionError(why)
    elif known[child] != (root, True) or not aside.is_dir() or done.exists():
        raise ProvisionError(f"{child} is a dataset already" + (f" (the directory from before is kept at {aside})"
                                                                if aside.is_dir() else ""))
    lost = copy_tree(str(aside), root)  # the root itself takes the directory's owner, mode and times
    lost += compare(str(aside), root)
    if lost:
        raise ProvisionError(f"{len(lost)} thing(s) did not come over, the first: {lost[0]} — {aside} still holds "
                             f"everything; run --adopt {name} again")
    done.write_text(time.strftime("%Y-%m-%dT%H:%M:%S%z\n"))
    said.append(f"{name}: {root} is now the dataset {child}; the directory from before is kept at {aside} — remove it "
                "after a look")
    return said


def unfinished(r: Rules, who: list[Person], sh: Sh = run) -> list[str]:
    """The people whose move stopped half-way: a directory aside with no mark that its copy was whole."""
    known = datasets(r.dataset, sh) if r.dataset else None
    if not known or r.dataset not in known:
        return []
    parent = known[r.dataset][0]
    return [p.name for p in who if aside_of(parent, p.name)[0].is_dir() and not aside_of(parent, p.name)[1].exists()]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m portal.provision", description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="print what would be made and what waits for --adopt; change nothing")
    ap.add_argument("--adopt", nargs="+", metavar="NAME", default=[],
                    help="turn these people's storage roots from directories into datasets")
    ap.add_argument("--adopt-all", action="store_true", help="every directory that waits, and every move that stopped")
    ap.add_argument("--unstage", action="store_true",
                    help="with --adopt: first unmount what is staged from the directory (it is staged again from the dataset)")
    a = ap.parse_args(argv)
    try:
        r = rules()
    except Exception as e:  # noqa: BLE001 — whatever the settings refuse, said in one line
        print(f"error: {e}")
        return 2
    who = people(r)
    groups = projects(r) if r.projects_root else []
    p = plan(r, who, run, groups)
    for line in p.notes:
        print(line)
    if a.check:
        for s in p.steps:
            print(f"{whose(s)}would make {describe(s)}")
        for s in p.adopt:
            print(f"{s.person.name}: {s.path} is a directory; --adopt {s.person.name} makes it the dataset {s.dataset}")
        for line in p.kept + shares(r, groups, run, check=True):
            print(line)
        return 0
    if os.geteuid() != 0:
        print("error: provisioning needs root (or run with --check)")
        return 1
    for line in apply(p, r, run) + shares(r, groups, run):
        print(line)
    names = sorted({s.person.name for s in p.adopt} | set(unfinished(r, who, run))) if a.adopt_all else a.adopt
    failed = 0
    for name in names:
        try:
            for line in adopt(name, r, who, run, unstage=a.unstage):
                print(line)
        except (ProvisionError, OSError) as e:
            print(f"{name}: not adopted: {e}")
            failed = 1
    return failed


if __name__ == "__main__":
    sys.exit(main())
