"""The directories users mount into their sandbox, staged by root (docs/kernel.md "Mounts").

A user picks what to mount in a sandbox policy: a directory of their own, by its real path
(/data/moon/workspace), at a path inside the sandbox (/mnt/ws), read-only unless `rw`. The
administrator only says where users may pick from (RHB_SANDBOX_MOUNTS, below).

The sandbox runs as the handbook's service user, and the user's files are the user's: a plain bind
would let the sandbox read only what the world may and write nothing. So root stages each picked
directory as an idmapped bind mount: through it the user's uid and gid read as the service's, and
what the sandbox writes lands as the user's own. Nothing else is mapped.

    <stage>/<user>/<key>            the picked directory (key: a digest of its path), idmapped
    <stage>/<user>/.status.json     per picked path: "ok", or why it was not staged

`refhandbook mounts` does it, as root, from <name>-mounts.service: started when a policy is saved
(the handbook writes <data>/mount-requests, which <name>-mounts.path watches) and every minute by
<name>-mounts.timer. It reads each user's policies from their store, read-only. The stage is root's
(/run/<name>-mounts), never under the service's own directory.

What is staged: for users with a store whose account has a uid of at least UID_MIN (login.defs) and is
in RHB_REQUIRE_GROUP if one is set, each directory a policy of theirs names that lies, symlinks
resolved, under one of their offered roots and belongs to them — or, under a group's root, to that
group. With --picks vault: each folder registered as a vault, and the whole storage (ROOTS: every offered
root of theirs that is there) of each person who uses the web's way into it (portal/vault.py, docs/files.md §3).

RHB_SANDBOX_MOUNTS, comma-separated, each FROM[=NAME][:ro]:
    FROM   a directory users may pick inside ({user} and {uid} name the user), e.g. /data/{user};
           with {group} in it, one root for each group the user is in (NSS), e.g. /project/{group}
    NAME   a short name for it, so a source may also be written NAME/sub/path (optional; under a
           group's root NAME/<group>/sub/path)
    :ro    never mounted read-write
Unset: /home/{user}.

A group's directory (docs/projects.md: a project's storage root, root's with the group, 2770) holds
its members' files, each its writer's own with the group's gid. A mount that mapped only the user and
the group would show every other member's file as nobody's, and the kernel refuses to write where an
id is unmapped — the root of the directory included. So a directory under a group's root is staged
with every id mapped as itself and two pairs changed places: the user with the service's user, the
group with the service's group. Through it the service reads and writes what this member may, the
others' files keep their owners, and what it writes lands as the member's with the group's gid.
Such a mount is nosuid and nodev: files of other owners are in it.

Standard library only: this runs as root before anything else of the handbook is needed.
"""

from __future__ import annotations

import grp
import hashlib
import json
import os
import pwd
import re
import sqlite3
import subprocess
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
UID_RE = re.compile(r"^[a-z_][a-z0-9_.-]{0,63}$")
STATE = ".staged.json"
STATUS = ".status.json"
DEFAULT = "/home/{user}"
REQUESTS = "mount-requests"  # in the handbook's data directory: written when a policy is saved


class MountError(ValueError):
    pass


@dataclass(frozen=True)
class Offer:
    """One entry of RHB_SANDBOX_MOUNTS: where users may pick from (FROM), its optional NAME."""
    template: str
    name: str = ""
    ro: bool = False


def parse(text: str) -> list[Offer]:
    """RHB_SANDBOX_MOUNTS: comma-separated FROM[=NAME][:ro]."""
    out: list[Offer] = []
    for entry in filter(None, (x.strip() for x in text.split(","))):
        ro = entry.endswith(":ro")
        body = entry[:-3] if ro else entry
        frm, sep, name = body.partition("=")
        frm, name = frm.strip(), name.strip().strip("/")
        if not frm.startswith("/") or (sep and not NAME_RE.match(name)) or ":" in name:
            raise MountError(f"RHB_SANDBOX_MOUNTS: {entry!r} is not FROM[=NAME][:ro] (FROM an absolute path, NAME "
                             "letters, digits, . _ -)")
        if name and any(o.name == name for o in out):
            raise MountError(f"RHB_SANDBOX_MOUNTS: the name {name!r} is used twice")
        out.append(Offer(frm, name, ro))
    return out


def offers(var: str = "RHB_SANDBOX_MOUNTS") -> list[Offer]:
    return parse(os.environ.get(var) or DEFAULT)


def stage_root() -> Path | None:
    """Where the staged mounts are (RHB_SANDBOX_MOUNT_STAGE, set in the handbook's units); None: no
    staging (a local server), the sandbox binds the directory itself."""
    v = os.environ.get("RHB_SANDBOX_MOUNT_STAGE", "")
    return Path(v) if v else None


def is_group(o: Offer) -> bool:
    """Whether the offer is of groups' directories ({group} in FROM): one root for each group of the user."""
    return "{group}" in o.template


def expand(template: str, user: str, uid: int, group: str = "") -> str:
    if "{group}" in template and not group:
        raise MountError(f"RHB_SANDBOX_MOUNTS: {template!r} is a root of each group; it has none without a group")
    try:
        return os.path.normpath(template.format(user=user, uid=uid, group=group))
    except (KeyError, IndexError, ValueError) as e:
        raise MountError(f"RHB_SANDBOX_MOUNTS: bad template {template!r}: {e}") from e


def _under(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("/") + "/")


def groups_of(pw: pwd.struct_passwd) -> list[tuple[str, int]]:
    """The groups an account is in (NSS), each with its gid: what {group} in an offer stands for."""
    try:
        gids = os.getgrouplist(pw.pw_name, pw.pw_gid)
    except OSError:
        gids = [pw.pw_gid]
    out = set()
    for gid in gids:
        try:
            name = grp.getgrgid(gid).gr_name
        except KeyError:
            continue
        if UID_RE.match(name):  # it becomes a part of a path
            out.add((name, gid))
    return sorted(out)


def group_names(user: str, offered: list[Offer]) -> list[str]:
    """The names of the user's groups, for a process that knows the user by name; none is asked for
    where no offer is of groups."""
    if not any(is_group(o) for o in offered):
        return []
    try:
        return [name for name, _ in groups_of(pwd.getpwnam(user))]
    except KeyError:
        return []


def roots_of(o: Offer, user: str, uid: int, groups: Iterable[str] = (), existing: bool = False) -> list[str]:
    """An offer's roots for this user: one — or, of an offer of groups, one for each group they are in
    (`existing`: only those that are there; a group without a directory is most of them)."""
    if not is_group(o):
        return [expand(o.template, user, uid)]
    roots = [expand(o.template, user, uid, g) for g in groups]
    return [r for r in roots if os.path.isdir(r)] if existing else roots


def root_under(host: str, o: Offer, user: str, uid: int, groups: Iterable[str] = ()) -> tuple[str, str]:
    """The root of the offer that the path lies under, and the group whose root it is ("": the user's own)."""
    if not is_group(o):
        return expand(o.template, user, uid), ""
    for g in groups:
        root = expand(o.template, user, uid, g)
        if _under(host, root):
            return root, g
    raise MountError(f"{host} is not in a directory of a group you are in")


def source_path(source: str, offered: list[Offer], user: str, uid: int, groups: Iterable[str] = ()) -> tuple[str, Offer]:
    """A policy's mount source as a host path (lexically: no file is looked at), and the offered root
    it lies under. A source is a path (/data/moon/ws) or NAME/sub/path of a named offer — of an offer
    of groups, NAME/<group>/sub/path. `groups`: the names of the groups the user is in."""
    groups = list(groups)
    try:
        s = source.strip().format_map({"user": user, "uid": uid}) if "{" in source else source.strip()
    except (KeyError, IndexError, ValueError) as e:
        raise MountError(f"{source}: {e}") from e
    if not s:
        raise MountError("an empty mount source")
    if s.startswith("/"):
        if ".." in s.split("/"):
            raise MountError(f"{source}: no '..'")
        host = os.path.normpath(s)
        for o in offered:
            if any(_under(host, root) for root in roots_of(o, user, uid, groups)):
                return host, o
        where = ", ".join(r for o in offered for r in roots_of(o, user, uid, groups)) or "nowhere"
        raise MountError(f"{source} is not in a directory you may mount from ({where})")
    name, _, sub = s.partition("/")
    o = next((x for x in offered if x.name and x.name == name), None)
    if o is None:
        where = ", ".join(r for x in offered for r in roots_of(x, user, uid, groups)) or "nowhere"
        raise MountError(f"{source}: write the directory's path, inside {where}")
    if ".." in sub.split("/"):
        raise MountError(f"{source}: no '..'")
    group = ""
    if is_group(o):
        group, _, sub = sub.partition("/")
        if group not in groups:
            raise MountError(f"{source}: write it as {o.name}/<group>/…, with a group you are in")
    root = expand(o.template, user, uid, group)
    return (os.path.normpath(os.path.join(root, sub)) if sub else root), o


def key(host: str) -> str:
    return hashlib.sha256(host.encode()).hexdigest()[:16]


def staged_path(stage: Path, user: str, host: str) -> Path:
    return stage / user / key(host)


def status_of(stage: Path, user: str) -> dict[str, str]:
    """What root said of each path the user picked: "ok", or why it is not staged."""
    try:
        return json.loads((stage / user / STATUS).read_text())
    except (OSError, ValueError):
        return {}


def request(data_dir: Path) -> None:
    """Ask root to stage again now (the handbook, when a policy is saved): <name>-mounts.path watches
    this file. Best effort: the timer comes by within a minute anyway."""
    import time

    try:
        (data_dir / REQUESTS).write_text(f"{time.time()}\n")
    except OSError:
        pass


def uid_min(path: str = "/etc/login.defs") -> int:
    try:
        for line in Path(path).read_text().splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] == "UID_MIN":
                return int(parts[1])
    except (OSError, ValueError):
        pass
    return 1000


@dataclass(frozen=True)
class Stage:
    user: str
    uid: int
    gid: int
    host: str
    target: str
    ro: bool
    whole: bool = False  # a group's directory: every id mapped, `gid` the group's (idmap)


@dataclass
class Plan:
    stages: list[Stage] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)  # whole users, and why
    status: dict[str, dict[str, str]] = field(default_factory=dict)  # user → picked path → "ok" | why


def _in_group(pw: pwd.struct_passwd, group: str) -> bool:
    try:
        gid = grp.getgrnam(group).gr_gid
    except KeyError:
        return False
    return pw.pw_gid == gid or gid in os.getgrouplist(pw.pw_name, pw.pw_gid)


def picked(db: Path) -> list[tuple[str, bool]]:
    """The mount sources the store's policies name (source, rw), read-only."""
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=10)
    except sqlite3.Error:
        return []
    try:
        rows = con.execute("SELECT attrs FROM k_nodes WHERE type = 'policy'").fetchall()
    except sqlite3.Error:
        return []
    finally:
        con.close()
    out = []
    for (attrs,) in rows:
        try:
            for m in json.loads(attrs).get("mounts") or []:
                if isinstance(m, dict) and isinstance(m.get("source"), str):
                    out.append((m["source"], bool(m.get("rw"))))
        except ValueError:
            continue
    return out


Picks = list[tuple[str, list[tuple[str, bool]]]]  # (user, [(source, rw)]) — what each user asked to have staged

ROOTS = "{roots}"  # a pick of the user's whole storage: each offered root of theirs (the web's explorer, portal/vault.py)


def whole(offered: list[Offer], user: str, uid: int, groups: Iterable[str]) -> list[tuple[str, bool]]:
    """What ROOTS stands for: every root offered to the user — their own, and the root of each group of theirs that
    is there (a group without a directory has no storage yet) — read-write unless the offer is :ro."""
    groups = list(groups)
    return [(r, not o.ro) for o in offered for r in roots_of(o, user, uid, groups, existing=is_group(o))]


def handbook_picks(data_dir: Path, sources: Callable[[Path], list[tuple[str, bool]]] = picked) -> Picks:
    """What the handbook's users picked in their policies: one store per user under <data>/users/."""
    return [(db.stem, sources(db)) for db in sorted(p for p in (data_dir / "users").glob("*.db") if not p.name.startswith("._"))]


def members_of(group: str) -> list[str]:
    """The accounts in a group (NSS) — and of a private group, the account it is the primary group of."""
    try:
        g = grp.getgrnam(group)
    except KeyError:
        return []
    out = set(g.gr_mem)
    try:
        if pwd.getpwnam(group).pw_gid == g.gr_gid:
            out.add(group)
    except KeyError:
        pass
    return sorted(out)


def vault_picks(data_dir: Path, members: Callable[[str], list[str]] = members_of) -> Picks:
    """What the vault service asks for (portal/vault.py: <data>/vault.db): the folders people registered as vaults,
    each read-write — a vault kept under @<group> is the group's: it is staged for every member, each through their
    own mapping — and, for each person who has opened the files page or the notes, their whole storage (ROOTS)."""
    db = data_dir / "vault.db"
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=10)
    except sqlite3.Error:
        return []
    try:
        rows = con.execute("SELECT uid, path FROM vaults ORDER BY uid, path").fetchall()
    except sqlite3.Error:
        return []
    try:
        users = [u for (u,) in con.execute("SELECT uid FROM storage ORDER BY uid").fetchall()]
    except sqlite3.Error:  # a registry from before the explorer: no one's storage yet
        users = []
    finally:
        con.close()
    by: dict[str, list[tuple[str, bool]]] = {}
    for uid, path in rows:
        for user in (members(uid[1:]) if uid.startswith("@") else [uid]):
            if (path, True) not in by.setdefault(user, []):
                by[user].append((path, True))
    for user in users:
        if (ROOTS, True) not in by.setdefault(user, []):
            by[user].append((ROOTS, True))
    return sorted((user, sorted(wanted)) for user, wanted in by.items())


PICKS: dict[str, Callable[[Path], Picks]] = {"handbook": handbook_picks, "vault": vault_picks}


def plan(data_dir: Path, stage: Path, service_uid: int, offered: list[Offer], *, min_uid: int | None = None,
         group: str | None = None, getpw: Callable[[str], pwd.struct_passwd] = pwd.getpwnam,
         in_group: Callable[[pwd.struct_passwd, str], bool] = _in_group,
         sources: Callable[[Path], list[tuple[str, bool]]] = picked,
         picks: Callable[[Path], Picks] | None = None,
         groups: Callable[[pwd.struct_passwd], list[tuple[str, int]]] = groups_of) -> Plan:
    """What should be staged now: every directory a user picked (a policy's mounts, a registered vault)
    that is theirs to pick — their own, or under a group's root the group's."""
    of_groups = any(is_group(o) for o in offered)
    min_uid = uid_min() if min_uid is None else min_uid
    out = Plan()
    for user, wanted in (picks(data_dir) if picks else handbook_picks(data_dir, sources)):
        if not UID_RE.match(user):
            out.skipped.append(f"{user}: not an account name")
            continue
        try:
            pw = getpw(user)
        except KeyError:
            out.skipped.append(f"{user}: no such account")
            continue
        if pw.pw_uid < min_uid or pw.pw_uid == service_uid:
            out.skipped.append(f"{user}: uid {pw.pw_uid} is a system account's")
            continue
        if group and not in_group(pw, group):
            out.skipped.append(f"{user}: not in {group}")
            continue
        status: dict[str, str] = {}
        gids = dict(groups(pw)) if of_groups else {}
        wanted = [x for source, rw in wanted
                  for x in (whole(offered, user, pw.pw_uid, gids) if source == ROOTS else [(source, rw)])]
        for source, rw in wanted:
            try:
                host, offer = source_path(source, offered, user, pw.pw_uid, gids)
                shown, theirs = root_under(host, offer, user, pw.pw_uid, gids)  # theirs: the group whose root it is under
            except MountError as e:
                status[source] = str(e)
                continue
            if host in status:
                continue
            real = os.path.realpath(host)
            root = os.path.realpath(shown)
            if not _under(real, root):  # a symlink inside leads out
                status[host] = f"{host} leads outside {shown}"
                continue
            try:
                st = os.stat(real)
            except OSError:
                status[host] = f"{host} does not exist"
                continue
            if not os.path.isdir(real):
                status[host] = f"{host} is not a directory"
            elif theirs and st.st_gid != gids[theirs]:
                status[host] = f"{host} is not the group {theirs}'s (it belongs to gid {st.st_gid})"
            elif not theirs and st.st_uid != pw.pw_uid:
                status[host] = f"{host} is not yours (it belongs to uid {st.st_uid})"
            elif rw and offer.ro:
                status[host] = f"{host} may only be mounted read-only"
            else:
                status[host] = "ok"
                out.stages.append(Stage(user, pw.pw_uid, gids[theirs] if theirs else pw.pw_gid, real,
                                        str(staged_path(stage, user, host)), offer.ro, bool(theirs)))
        out.status[user] = status
    return out


def mounted(under: Path, mountinfo: str = "/proc/self/mountinfo") -> set[str]:
    """The mount points at or below `under`."""
    out = set()
    root = str(under).rstrip("/")
    for line in Path(mountinfo).read_text().splitlines():
        parts = line.split()
        if len(parts) > 4:
            point = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), parts[4])
            if point == root or point.startswith(root + "/"):
                out.add(point)
    return out


def idmap(s: Stage, service_uid: int, service_gid: int) -> str:
    """The user's uid and gid read as the service's through the mount, and the service's writes land as
    the user's. The kernel looks a file's owner on disk up in the mapping's first column and shows the
    second (map_id_down over the mount's user namespace, whose uid_map util-linux writes as given), so
    the user's id comes first: u:<on disk>:<seen in the mount>:1. (mount(8) names the columns the other
    way round; the other order leaves every file of the user unmapped, as nobody.)
    A group's directory (s.whole): every id as itself, with the user and the service's user, the group and
    the service's group, each pair for one another — the other members' files keep their owners, and no id
    is unmapped (the kernel refuses a write where the file's or the directory's is)."""
    if s.whole:
        return f"{_swapped('u', s.uid, service_uid)} {_swapped('g', s.gid, service_gid)}"
    return f"u:{s.uid}:{service_uid}:1 g:{s.gid}:{service_gid}:1"


IDS = 4294967295  # the ids a file can have: 0 … IDS - 1 (the last 32-bit value is no id)


def _swapped(kind: str, a: int, b: int) -> str:
    """Every id mapped to itself, but `a` and `b` to each other: the same read either way round."""
    if a == b:
        return f"{kind}:0:0:{IDS}"
    lo, hi = sorted((a, b))
    parts = [(0, 0, lo), (lo, hi, 1), (lo + 1, lo + 1, hi - lo - 1), (hi, lo, 1), (hi + 1, hi + 1, IDS - hi - 1)]
    return " ".join(f"{kind}:{x}:{y}:{n}" for x, y, n in parts if n > 0)


def apply(p: Plan, stage: Path, service_uid: int, service_gid: int,
          run: Callable[[list[str]], int] = lambda c: subprocess.run(c).returncode,
          mountinfo: str = "/proc/self/mountinfo") -> list[str]:
    """Make the stage match the plan: mount what is missing or changed, unmount what is no longer
    picked, and write each user's status. Returns what it did."""
    stage.mkdir(mode=0o755, parents=True, exist_ok=True)
    os.chmod(stage, 0o755)
    state_file = stage / STATE
    try:
        before = json.loads(state_file.read_text())
    except (OSError, ValueError):
        before = {}
    now = mounted(stage, mountinfo)
    want = {s.target: s for s in p.stages}

    def record(s: Stage) -> dict:  # what a mount was made with: a change of any of it mounts it again
        made = {**asdict(s), "idmap": idmap(s, service_uid, service_gid)}
        if not s.whole:
            del made["whole"]  # as the mounts made before there were groups' were recorded: they stay
        return made

    done, after = [], {}
    for target in sorted(now - {str(stage)}, key=len, reverse=True):
        rec = want.get(target)
        if rec is None or before.get(target) != record(rec):
            if run(["umount", "--lazy", target]) == 0:
                done.append(f"unmounted {target}")
                now.discard(target)
    for target, s in want.items():
        if target in now:
            after[target] = record(s)
            continue
        user_dir = Path(target).parent
        user_dir.mkdir(mode=0o755, exist_ok=True)
        Path(target).mkdir(mode=0o755, exist_ok=True)
        opts = f"X-mount.idmap={idmap(s, service_uid, service_gid)}" + (",ro" if s.ro else "") + (",nosuid,nodev" if s.whole else "")
        if run(["mount", "--bind", "-o", opts, s.host, target]) == 0:
            done.append(f"mounted {s.host} at {target}" + (" (ro)" if s.ro else ""))
            after[target] = record(s)
        else:
            done.append(f"could not mount {s.host} at {target}")
            for user, st in p.status.items():
                for host, v in st.items():
                    if v == "ok" and str(staged_path(stage, user, host)) == target:
                        st[host] = "the mount failed (see the server's log)"
    for user, st in p.status.items():  # what became of each picked path, for the policy page
        d = stage / user
        d.mkdir(mode=0o755, exist_ok=True)
        tmp = d / (STATUS + ".new")
        tmp.write_text(json.dumps(st, indent=1, sort_keys=True, ensure_ascii=False))
        os.chmod(tmp, 0o644)
        tmp.replace(d / STATUS)
    for d in sorted(stage.iterdir()) if stage.exists() else []:  # empty leftovers of what is no longer picked
        if d.is_dir() and not d.is_symlink():
            for t in sorted(d.iterdir()):
                if t.is_dir() and str(t) not in after and str(t) not in now:
                    t.rmdir()
            if d.name not in p.status and not any(x for x in d.iterdir() if x.name != STATUS):
                for x in d.iterdir():
                    x.unlink()
                d.rmdir()
    tmp = state_file.with_suffix(".new")
    tmp.write_text(json.dumps(after, indent=1, sort_keys=True))
    tmp.replace(state_file)
    return done


def main(data_dir: str, service_user: str, stage: str, check: bool = False, picks: str = "handbook",
         roots_var: str = "RHB_SANDBOX_MOUNTS") -> int:
    """`refhandbook mounts`: stage what the users picked (root), or with --check print the plan. `picks`
    says whose picks: the handbook's policies, or the vault service's registrations (--picks vault, the
    offered roots then in PORTAL_VAULT_ROOTS)."""
    pw = pwd.getpwnam(service_user)
    try:
        offered = offers(roots_var)
    except MountError as e:
        print(f"error: {e}")
        return 2
    p = plan(Path(data_dir), Path(stage), pw.pw_uid, offered, group=os.environ.get("RHB_REQUIRE_GROUP") or None,
             picks=PICKS[picks])
    for line in p.skipped:
        print(f"skipped {line}")
    for user, st in p.status.items():
        for host, v in st.items():
            if v != "ok":
                print(f"{user}: not staged: {v}")
    if check:
        for s in p.stages:
            print(f"{s.host} -> {s.target} as {s.user} ({idmap(s, pw.pw_uid, pw.pw_gid)}){' ro' if s.ro else ''}")
        return 0
    if os.geteuid() != 0:
        print("error: staging mounts needs root (or run with --check)")
        return 1
    for line in apply(p, Path(stage), pw.pw_uid, pw.pw_gid):
        print(line)
    return 0
