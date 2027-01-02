"""Forks of the sandbox's /work: each conversation's commands see /work through a fork of their own, and what a fork wrote
reaches /work (the trunk) only when it is merged (site-frame U94 · U95, design E106–E110; conflicts by rule, U72).

    fork     made for whoever asks for a command (cap_api.asker: a session, or a connection) when its first command runs.
             What it shows is what /work was at that moment (its fork point), with what its own commands wrote over it:
             another fork's merge does not show through, and a second conversation working on the same files has a fork
             of its own. A command mounts /work as an overlay: its own upper over the fork's layers (newest first), the
             fork's base and the trunk.
    layers   one a command, an overlay upper moved in when the command ended. They are folded into one whenever none
             of the fork's commands runs (a layer is never changed while a running command has it as a lower).
    base     what the trunk was at the fork point, for each path the trunk changed since: the trunk's old version is
             linked (or copied) there before the trunk changes it, and a path the trunk gains gets a whiteout there, so
             the fork goes on seeing its fork point. The paths recorded are listed in `preserved`.
    close    when the session ends (work_api.end), or the fork has been idle IDLE: merge (the default), keep (it becomes
             a kept fork, merged or discarded later) or discard. A fork closes once none of its commands runs, and merges
             once none of another fork's commands runs (the trunk is a lower of theirs and is not changed under them).
    merge    path by path, its fork point (base), its side (the folded layer) and the trunk's side now. A path the trunk
             did not change since the fork point takes the fork's side; one only the trunk changed keeps the trunk's; a
             text both changed is merged three ways (git merge-file); what does not merge is not asked about: the side
             merged first stays at the path and this fork's goes beside it as <name>.conflict-<fork>, and the list goes
             to the model's queue to be reconciled (U72).

Writers of the trunk itself (the site's file view and the files tool without a session, uploads; agents' runs and
commands asked by no one still bind the trunk) call `preserve` before they change a path, so that open forks keep their
fork point. Two processes (the MCP server and the runner) share the forks: every change is made under a file lock."""

from __future__ import annotations

import contextlib
import errno
import fcntl
import filecmp
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from ..store import HandbookError

ON = os.environ.get("RHB_FORKS", "1") != "0"  # 0: every command binds the trunk, as before forks
IDLE = 2 * 3600.0       # a fork no command has used for this long is closed as merged
MAX_LAYERS = 24         # layers one command may stand on (the mount's options have a length)
STATES = ("open", "closing", "kept")
ACTIONS = ("merge", "keep", "discard")
OPAQUE = ("user.overlay.opaque", "trusted.overlay.opaque")
XWHITEOUT = ("user.overlay.whiteout", "trusted.overlay.whiteout")
CONFLICT = ".conflict-"


class ForkError(HandbookError):
    pass


def name_of(asker: str) -> str:
    """A fork's folder name for whoever asked: letters, digits and . _ - only (overlay options take no ':' or ',')."""
    safe = re.sub(r"[^A-Za-z0-9._-]", "-", asker or "").strip(".-")[:48]
    if safe == asker and safe:
        return safe
    return f"{safe or 'fork'}-{hashlib.sha256((asker or '').encode()).hexdigest()[:8]}"


# ── what an entry of a layer is ──────────────────────────────────────────

def _xattr(path: str, names: tuple[str, ...]) -> bytes | None:
    for n in names:
        try:
            return os.getxattr(path, n, follow_symlinks=False)
        except OSError:
            continue
    return None


def is_whiteout(path: str, st: os.stat_result | None = None) -> bool:
    """A character device 0/0 (what overlayfs makes), or an empty regular file with the whiteout xattr."""
    try:
        st = st or os.lstat(path)
    except FileNotFoundError:
        return False
    if stat.S_ISCHR(st.st_mode) and st.st_rdev == 0:
        return True
    return stat.S_ISREG(st.st_mode) and st.st_size == 0 and _xattr(path, XWHITEOUT) is not None


def is_opaque(path: str) -> bool:
    return _xattr(path, OPAQUE) == b"y"


def kind(path: str) -> str | None:
    """None (nothing there), 'wh', 'dir', 'link', 'file' or 'other'."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return None
    if is_whiteout(path, st):
        return "wh"
    if stat.S_ISDIR(st.st_mode):
        return "dir"
    if stat.S_ISLNK(st.st_mode):
        return "link"
    return "file" if stat.S_ISREG(st.st_mode) else "other"


def make_whiteout(path: str) -> None:
    """A whiteout at `path`: a 0/0 device where the kernel allows it to whoever runs this (Linux 5.8 on), else the
    xattr form, which overlayfs honours in a lower layer whose directory says so."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        os.mknod(path, stat.S_IFCHR | 0o600, os.makedev(0, 0))
        return
    except PermissionError:
        pass
    with open(path, "wb"):
        pass
    os.setxattr(path, XWHITEOUT[0], b"y")
    parent = os.path.dirname(path)
    if not is_opaque(parent):
        os.setxattr(parent, OPAQUE[0], b"x")


def _rm(path: str) -> None:
    """Remove whatever is at `path`, a tree too (an overlay work directory's mode-000 part as well)."""
    k = kind(path)
    if k is None:
        return
    if k != "dir":
        os.unlink(path)
        return
    for d, _, _ in os.walk(path):
        with contextlib.suppress(OSError):
            os.chmod(d, 0o700)
    shutil.rmtree(path)


def _same(a: str | None, b: str | None) -> bool:
    """Two versions of a path the same: both missing, or the same kind with the same bytes or target."""
    ka, kb = (kind(a) if a else None), (kind(b) if b else None)
    ka, kb = (None if ka == "wh" else ka), (None if kb == "wh" else kb)
    if ka != kb:
        return False
    if ka is None:
        return True
    if ka == "link":
        return os.readlink(a) == os.readlink(b)
    if ka == "file":
        return filecmp.cmp(a, b, shallow=False)
    return False  # two folders, or devices: not the same thing to compare whole


def _text(path: str | None) -> bool:
    if path is None or kind(path) != "file":
        return False
    with open(path, "rb") as f:
        return b"\0" not in f.read(8192)


def _link_tree(src: str, dst: str, copy: bool) -> None:
    """`src` (a file, a link or a tree) at `dst`, hard-linked file by file (copied, where the trunk's writer will
    change the file in place); what is already at `dst` is kept (it is older, so it is the fork point's)."""
    k = kind(src)
    if k is None or os.path.lexists(dst) and kind(dst) != "dir":
        return
    if k == "dir":
        os.makedirs(dst, exist_ok=True)
        for e in os.scandir(src):
            _link_tree(e.path, os.path.join(dst, e.name), copy)
        with contextlib.suppress(OSError):
            shutil.copystat(src, dst)
        return
    if os.path.lexists(dst):
        return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if k == "link":
        os.symlink(os.readlink(src), dst)
    elif copy or k != "file":
        shutil.copy2(src, dst, follow_symlinks=False)
    else:
        try:
            os.link(src, dst, follow_symlinks=False)
        except OSError:
            shutil.copy2(src, dst, follow_symlinks=False)


def _clean(path: str) -> None:
    """A tree of a layer made plain, to stand in the trunk: no whiteouts, no overlay xattrs."""
    if kind(path) != "dir":
        return
    for d, dirs, files in os.walk(path):
        for n in files + dirs:
            p = os.path.join(d, n)
            if is_whiteout(p):
                os.unlink(p)
        for x in OPAQUE + ("user.overlay.origin", "user.overlay.impure", "user.overlay.redirect"):
            with contextlib.suppress(OSError):
                os.removexattr(d, x)


def _parts(rel: str) -> list[str]:
    parts = [p for p in (rel or "").split("/") if p not in ("", ".")]
    if ".." in parts:
        raise ForkError(f"{rel!r}: a path without '..'")
    return parts


# ── the forks ────────────────────────────────────────────────────────────

class Forks:
    """The forks of one store's /work. `sandbox` is the store's sandbox folder (<store>.sandbox), whose work/ is the trunk."""

    def __init__(self, sandbox: Path | str):
        self.sandbox = Path(sandbox)
        self.trunk = self.sandbox / "work"
        self.root = self.sandbox / "forks"
        self._thread = threading.RLock()
        self._depth = 0                       # how deep this process is in the lock (flock is not reentrant)
        self._pcache: dict[str, set[str]] = {}  # each fork's recorded paths, while the lock is held

    # the lock and the records

    @contextlib.contextmanager
    def lock(self) -> Iterator[None]:
        """The forks' one lock: a file lock shared with the other process (server or runner), reentrant within this one."""
        with self._thread:
            if self._depth:
                self._depth += 1
                try:
                    yield
                finally:
                    self._depth -= 1
                return
            self.root.mkdir(parents=True, exist_ok=True)
            fd = os.open(self.root / ".lock", os.O_RDWR | os.O_CREAT, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                self._depth, self._pcache = 1, {}
                yield
            finally:
                self._depth, self._pcache = 0, {}
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)

    def _dir(self, name: str) -> Path:
        return self.root / name

    def meta(self, name: str) -> dict[str, Any] | None:
        try:
            return json.loads((self._dir(name) / "meta.json").read_text())
        except (FileNotFoundError, ValueError):
            return None

    def _save(self, m: dict[str, Any]) -> None:
        d = self._dir(m["name"])
        tmp = d / "meta.json.tmp"
        tmp.write_text(json.dumps(m))
        os.replace(tmp, d / "meta.json")

    def names(self) -> list[str]:
        if not self.root.is_dir():
            return []
        return sorted(e.name for e in os.scandir(self.root) if e.is_dir() and (Path(e.path) / "meta.json").exists())

    def _preserved(self, name: str) -> set[str]:
        if name in self._pcache:
            return self._pcache[name]
        try:
            got = set((self._dir(name) / "preserved").read_text().splitlines())
        except FileNotFoundError:
            got = set()
        if self._depth:
            self._pcache[name] = got
        return got

    # opening, and the commands

    # a conversation goes on in a new session each turn (work_api.open_session): what its fork has not merged yet goes along

    def _aliases(self) -> dict[str, str]:
        try:
            return json.loads((self.root / "aliases.json").read_text())
        except (FileNotFoundError, ValueError):
            return {}

    def _set_aliases(self, a: dict[str, str]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.root / "aliases.json.tmp"
        tmp.write_text(json.dumps(a))
        os.replace(tmp, self.root / "aliases.json")

    def _unalias(self, name: str) -> None:
        a = self._aliases()
        left = {k: v for k, v in a.items() if v != name}
        if left != a:
            self._set_aliases(left)

    def name(self, asker: str) -> str:
        """The fork whose /work `asker`'s commands see: its own, or the one its conversation carried from an earlier session."""
        n = name_of(asker)
        to = self._aliases().get(n)
        return to if to and (self._dir(to) / "meta.json").exists() else n

    def carry(self, old: str, new: str) -> str | None:
        """The conversation of session `old` goes on in `new`: old's fork, if it is not merged yet (its commands still run),
        is new's too, and open again — new's end closes it. Returns its name; None where there is nothing to carry."""
        with self.lock():
            name, own = self.name(old), name_of(new)
            m = self.meta(name)
            if m is None or m["state"] == "kept" or self.meta(own) is not None or name == own:
                return None
            if m["state"] == "closing":
                m["state"], m["action"] = "open", "merge"
            m["last"] = time.time()
            self._save(m)
            a = self._aliases()
            a[own] = name
            self._set_aliases(a)
            return name

    def _open(self, asker: str, now: float) -> dict[str, Any]:
        name = self.name(asker)
        m = self.meta(name)
        if m is not None and m["state"] == "kept":  # the asker's name is free again: a kept fork is renamed when kept
            m = None
        if m is None:
            d = self._dir(name)
            _rm(str(d))
            (d / "base").mkdir(parents=True)
            (d / "layers").mkdir()
            m = {"name": name, "asker": asker, "state": "open", "action": "merge", "opened": now, "last": now,
                 "running": [], "layers": [], "seq": 0}
        elif m["state"] == "closing":  # a command came after its session ended: it is open again
            m["state"], m["action"] = "open", "merge"
        return m

    def begin(self, asker: str, jid: str, jobdir: Path | str, now: float | None = None) -> dict[str, Any]:
        """A command of `asker` is about to run: its mount of /work. {name, lowers (the trunk last), upper, workdir}."""
        now = time.time() if now is None else now
        jobdir = Path(jobdir)
        with self.lock():
            m = self._open(asker, now)
            if len(m["layers"]) >= MAX_LAYERS:
                raise ForkError(f"fork {m['name']}: {len(m['layers'])} layers wait to be folded until its other commands "
                                "end; run this one when they have")
            if jid not in m["running"]:
                m["running"].append(jid)
            m["last"] = now
            self._save(m)
            d = self._dir(m["name"])
            upper, work = jobdir / "fork-upper", jobdir / "fork-work"
            upper.mkdir(parents=True, exist_ok=True)
            work.mkdir(parents=True, exist_ok=True)
            lowers = [str(d / "layers" / n) for n in reversed(m["layers"])] + [str(d / "base"), str(self.trunk)]
            return {"name": m["name"], "lowers": lowers, "upper": str(upper), "workdir": str(work)}

    def end(self, asker: str, jid: str, jobdir: Path | str, alive: set[str] | None = None) -> dict[str, Any]:
        """A command of `asker` has ended: what it wrote becomes the fork's newest layer. Returns what settling did."""
        jobdir = Path(jobdir)
        with self.lock():
            m = self.meta(self.name(asker))
            if m is None:
                return {}
            if jid in m["running"]:
                m["running"].remove(jid)
            upper = jobdir / "fork-upper"
            if upper.is_dir() and any(os.scandir(upper)):
                m["seq"] += 1
                n = f"{m['seq']:05d}"
                os.rename(upper, self._dir(m["name"]) / "layers" / n)
                m["layers"].append(n)
            m["last"] = time.time()
            self._save(m)
            return self._settle_all(alive)

    # closing

    def close(self, asker: str, action: str = "merge", alive: set[str] | None = None) -> dict[str, Any]:
        """The session of `asker` ended: its fork is merged, kept or discarded once its commands have ended."""
        if action not in ACTIONS:
            raise ForkError(f"a fork is closed by {' · '.join(ACTIONS)}, not {action!r}")
        with self.lock():
            m = self.meta(self.name(asker))
            if m is None or m["state"] == "kept":
                return {}
            m["state"], m["action"] = "closing", action
            self._save(m)
            return self._settle_all(alive)

    def tick(self, alive: set[str] | None = None, now: float | None = None) -> dict[str, Any]:
        """What waits: idle forks closed as merged, closings that can go on. `alive`: the jobs running now, if known
        (a fork does not wait on a command of a runner that died)."""
        now = time.time() if now is None else now
        with self.lock():
            for name in self.names():
                m = self.meta(name)
                if m and m["state"] == "open" and not self._running(m, alive) and now - m["last"] > IDLE:
                    m["state"], m["action"] = "closing", "merge"
                    self._save(m)
            return self._settle_all(alive)

    @staticmethod
    def _running(m: dict[str, Any], alive: set[str] | None) -> list[str]:
        return [j for j in m["running"] if alive is None or j in alive]

    def _settle_all(self, alive: set[str] | None) -> dict[str, Any]:
        """Under the lock: fold every fork none of whose commands runs; close what is closing and may."""
        done: dict[str, Any] = {}
        metas = [m for n in self.names() if (m := self.meta(n))]
        for m in metas:
            if alive is not None and m["running"] != self._running(m, alive):
                m["running"] = self._running(m, alive)
                self._save(m)
        busy = {m["name"] for m in metas if m["running"]}
        for m in metas:
            if m["running"]:
                continue
            if len(m["layers"]) > 1:
                self._fold(m)
            if m["state"] != "closing":
                continue
            if m["action"] == "discard":
                _rm(str(self._dir(m["name"])))
                done[m["name"]] = {"discarded": True}
            elif m["action"] == "keep":
                name = m["name"]  # the result goes under the fork's own name, not the one it is kept as
                done[name] = {"kept": self._keep(m)}
            elif not (busy - {m["name"]}):  # the trunk is a lower of every running command of another fork
                done[m["name"]] = self._merge(m)
                busy.discard(m["name"])
            else:
                done[m["name"]] = {"waits": sorted(busy - {m["name"]})}
        for name, d in done.items():  # a fork that is gone, or kept under another name, is no conversation's any more
            if "waits" not in d:
                self._unalias(name)
        return done

    def _keep(self, m: dict[str, Any]) -> str:
        kept = f"{m['name']}.kept-{time.strftime('%Y%m%d-%H%M%S')}"
        os.rename(self._dir(m["name"]), self._dir(kept))
        m.update(name=kept, state="kept")
        self._save(m)
        return kept

    def kept(self) -> list[dict[str, Any]]:
        return [m for n in self.names() if (m := self.meta(n)) and m["state"] == "kept"]

    def settle_kept(self, name: str, action: str) -> dict[str, Any]:
        """A kept fork merged or discarded."""
        if action not in ("merge", "discard"):
            raise ForkError("a kept fork is merged or discarded")
        with self.lock():
            m = self.meta(name)
            if m is None or m["state"] != "kept":
                raise ForkError(f"no kept fork {name!r}: {', '.join(k['name'] for k in self.kept()) or 'there is none'}")
            m["state"], m["action"] = "closing", action
            self._save(m)
            return self._settle_all(None).get(name, {})

    # folding layers

    def _fold(self, m: dict[str, Any]) -> None:
        """The fork's layers as one (the oldest takes the others, newest last), none of its commands running."""
        d = self._dir(m["name"]) / "layers"
        first = str(d / m["layers"][0])
        for n in m["layers"][1:]:
            over(str(d / n), first, lambda rel: self._below(m["name"], rel))
            _rm(str(d / n))
        m["layers"] = m["layers"][:1]
        self._save(m)

    # what the trunk's writers call

    def preserve(self, rel: str, copy: bool = False, but: str = "") -> None:
        """The trunk is about to change `rel`: each fork (but `but`) that has not yet recorded it keeps the trunk's
        version as its fork point (or a whiteout where the trunk has none). `copy` where the writer will change the
        file in place (a hard link would follow the change)."""
        parts = _parts(rel)
        if not parts:
            return
        rel = "/".join(parts)
        with self.lock():
            for name in self.names():
                if name != but:
                    self._record(name, rel, copy)

    def _known(self, preserved: set[str], rel: str) -> str | None:
        """The recorded path `rel` is at or under, if any."""
        parts = rel.split("/")
        for i in range(1, len(parts) + 1):
            if (p := "/".join(parts[:i])) in preserved:
                return p
        return None

    def _record(self, name: str, rel: str, copy: bool) -> None:
        if self._known(self._preserved(name), rel):
            return
        base = self._dir(name) / "base"
        src, dst = str(self.trunk / rel), str(base / rel)
        if kind(dst) == "wh" or (os.path.lexists(dst) and kind(dst) != "dir"):
            return
        if os.path.lexists(src):
            _link_tree(src, dst, copy)
        else:
            make_whiteout(dst)
        with open(self._dir(name) / "preserved", "a") as f:
            f.write(rel + "\n")
        self._preserved(name).add(rel)

    def base_of(self, name: str, rel: str) -> tuple[bool, str | None]:
        """(the trunk changed `rel` since the fork point, the fork point's version of it or None where it had none)."""
        at = self._known(self._preserved(name), rel)
        if at is None:
            return False, None
        path = str(self._dir(name) / "base" / rel)
        # a whiteout at the recorded path or above it: nothing was there at the fork point
        parts = rel.split("/")
        for i in range(len(at.split("/")), len(parts) + 1):
            if kind(str(self._dir(name) / "base" / "/".join(parts[:i]))) in ("wh", None):
                return True, None
        return True, path

    def _below(self, name: str, rel: str) -> bool:
        """Whether the fork's base over the trunk shows anything at `rel`: what a whiteout of its layers still hides."""
        changed, base = self.base_of(name, rel)
        if changed:
            return base is not None
        return os.path.lexists(self.trunk / rel)

    # merging

    def _merge(self, m: dict[str, Any]) -> dict[str, Any]:
        """Under the lock, no command of another fork running: the fork's (one) layer into the trunk, path by path."""
        name, d = m["name"], self._dir(m["name"])
        report: dict[str, Any] = {"applied": 0, "merged": 0, "kept_theirs": 0, "conflicts": []}
        if m["layers"]:
            layer = str(d / "layers" / m["layers"][0])
            self.trunk.mkdir(parents=True, exist_ok=True)
            self._merge_dir(name, layer, "", report)
        _rm(str(d))
        return report

    def _conflict(self, name: str, rel: str, ours: str, report: dict[str, Any]) -> None:
        """This fork's side of `rel` beside the trunk's: <rel>.conflict-<fork>, and the path in the report."""
        to = f"{rel}{CONFLICT}{name}"
        dst = str(self.trunk / to)
        self.preserve(to, but=name)
        _rm(dst)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        _clean(ours)
        os.rename(ours, dst)
        report["conflicts"].append((rel, to))

    def _place(self, name: str, rel: str, ours: str) -> None:
        """This fork's side of `rel` in the trunk, the trunk's old one kept for the other forks first."""
        dst = str(self.trunk / rel)
        self.preserve(rel, but=name)
        parent = os.path.dirname(dst)
        if kind(parent) not in ("dir", None):  # the trunk has a file where this fork has a folder above `rel`
            raise ForkError(f"{rel}: the trunk has a file where a folder is needed")
        os.makedirs(parent, exist_ok=True)
        _rm(dst)
        _clean(ours)
        os.rename(ours, dst)

    def _merge_dir(self, name: str, layer: str, rel: str, report: dict[str, Any]) -> None:
        here = os.path.join(layer, rel) if rel else layer
        for e in sorted(os.scandir(here), key=lambda e: e.name):
            r = f"{rel}/{e.name}" if rel else e.name
            ours, k = e.path, kind(e.path)
            theirs = str(self.trunk / r)
            changed, base = self.base_of(name, r)
            if k == "dir" and not is_opaque(ours) and kind(theirs) in ("dir", None) and not (changed and kind(theirs) is None and base):
                if kind(theirs) is None:
                    self.preserve(r, but=name)
                    os.makedirs(theirs, exist_ok=True)
                    with contextlib.suppress(OSError):
                        shutil.copystat(ours, theirs)
                self._merge_dir(name, layer, r, report)
                continue
            if k == "dir" and not is_opaque(ours):  # the trunk has a file there now, or removed the folder since
                if changed:
                    self._conflict(name, r, ours, report)
                else:
                    self._place(name, r, ours)
                    report["applied"] += 1
                continue
            mine = None if k == "wh" else ours
            if not changed:  # the trunk did not touch it since the fork point: this fork's side
                if mine is None:
                    if os.path.lexists(theirs):
                        self.preserve(r, but=name)
                        _rm(theirs)
                        report["applied"] += 1
                else:
                    if k == "dir" and self._changed_under(name, r):  # replaced whole, but the trunk changed inside
                        self._conflict(name, r, ours, report)
                        continue
                    self._place(name, r, ours)
                    report["applied"] += 1
                continue
            now = theirs if os.path.lexists(theirs) else None
            if _same(mine, base) or _same(mine, now):
                report["kept_theirs"] += 1
            elif _same(now, base):
                if mine is None:
                    self.preserve(r, but=name)
                    _rm(theirs)
                else:
                    self._place(name, r, ours)
                report["applied"] += 1
            elif mine is not None and now is not None and base is not None and all(map(_text, (mine, now, base))):
                merged = merge_text(mine, base, now)
                if merged is None:
                    self._conflict(name, r, ours, report)
                else:
                    with open(ours, "wb") as f:
                        f.write(merged)
                    self._place(name, r, ours)
                    report["merged"] += 1
            elif mine is None:  # this fork removed what the trunk changed since: the trunk's stays
                report["conflicts"].append((r, ""))
            else:
                self._conflict(name, r, ours, report)

    def _changed_under(self, name: str, rel: str) -> bool:
        return any(p == rel or p.startswith(rel + "/") for p in self._preserved(name))

    # what a fork shows, for the files tool

    def view(self, asker: str) -> View:
        with self.lock():
            m = self._open(asker, time.time())
            self._save(m)
        return View(self, m["name"])

    def layers_of(self, name: str) -> list[str]:
        m = self.meta(name) or {"layers": []}
        d = self._dir(name)
        return [str(d / "layers" / n) for n in reversed(m["layers"])] + [str(d / "base"), str(self.trunk)]

    def add_layer(self, name: str, layer: Path) -> None:
        """A layer made beside the fork (a file the files tool wrote) put on top of it."""
        with self.lock():
            m = self.meta(name)
            if m is None:
                raise ForkError(f"no fork {name!r}")
            m["seq"] += 1
            n = f"{m['seq']:05d}"
            os.rename(layer, self._dir(name) / "layers" / n)
            m["layers"].append(n)
            m["last"] = time.time()
            self._save(m)
            if not m["running"] and len(m["layers"]) > 1:
                self._fold(m)


def over(src: str, dst: str, below: Callable[[str], bool] | None = None, rel: str = "") -> None:
    """Layer `src` folded onto the older layer `dst`, as an overlay would show `src` over `dst`. `below(rel)` says whether
    a layer under `dst` shows anything at `rel`: a whiteout that hides nothing there is dropped, not moved in, since in a
    folder only the folded layer holds the kernel lists it as a bare device (feedback 9fa5604b57d4). None: keep them all."""
    for e in list(os.scandir(src)):
        s, t = e.path, os.path.join(dst, e.name)
        r = f"{rel}/{e.name}" if rel else e.name
        k, kt = kind(s), kind(t)
        if k == "dir" and not is_opaque(s) and kt == "dir":
            over(s, t, (lambda _: False) if below is not None and is_opaque(t) else below, r)
            continue
        _rm(t)
        if k == "wh" and below is not None and not below(r):
            os.unlink(s)
            continue
        os.rename(s, t)
        if k == "dir" and kt in ("wh", "file", "link", "other"):  # it covered something gone below: it hides what is lower
            os.setxattr(t, OPAQUE[0], b"y")


def merge_text(ours: str, base: str, theirs: str) -> bytes | None:
    """Three-way merge of texts (git merge-file); None when the two sides changed the same lines differently."""
    with tempfile.TemporaryDirectory() as tmp:
        files = []
        for i, p in enumerate((ours, base, theirs)):
            q = os.path.join(tmp, str(i))
            shutil.copyfile(p, q)
            files.append(q)
        try:
            r = subprocess.run(["git", "merge-file", "-p", *files], capture_output=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return r.stdout if r.returncode == 0 else None


# ── a fork as the files tool sees it ─────────────────────────────────────

class View:
    """A fork's /work for the files tool (agents/fs.py): its layers, its base and the trunk, as the overlay shows them.
    What is written goes into a layer of its own, put on top when the write is done."""

    WHAT = "the workspace"
    ALIAS = "/work"

    def __init__(self, forks: Forks, name: str):
        self.forks, self.name = forks, name

    def _find(self, rel: str) -> tuple[str | None, str | None]:
        """(the host path that shows at `rel`, its kind) by overlay lookup: the first layer that has it, a whiteout or a
        file on the way stopping it, an opaque folder on the way hiding the layers below."""
        parts = _parts(rel)
        if not parts:
            return str(self.forks.trunk), "dir"
        for layer in self.forks.layers_of(self.name):
            path, stop = layer, False
            for i, p in enumerate(parts):
                path = os.path.join(path, p)
                k = kind(path)
                if k is None:
                    break
                if k == "wh":
                    return None, None
                if i < len(parts) - 1 and k != "dir":
                    return None, None
                if i < len(parts) - 1 and is_opaque(path):
                    stop = True
            else:
                return path, kind(path)
            if stop:
                return None, None
        return None, None

    def kind(self, rel: str) -> str:
        path, k = self._find(rel)
        if path is None:
            from .workspace import WorkspaceError

            raise WorkspaceError(f"no {rel or '.'!r} in /work")
        return "dir" if k == "dir" else "file" if k == "file" else "special"

    def taken(self, rel: str) -> bool:
        return self._find(rel)[0] is not None

    def entries(self, rel: str = ".") -> list[tuple[str, str, int, float]]:
        """(name, kind, size, mtime) of what a folder holds, as the overlay merges it."""
        self.kind(rel)
        parts = _parts(rel)
        seen: dict[str, tuple[str, str, int, float] | None] = {}
        for layer in self.forks.layers_of(self.name):
            d = os.path.join(layer, *parts)
            if kind(d) != "dir":
                if kind(d) in ("wh", "file", "link", "other"):
                    break
                continue
            for e in os.scandir(d):
                if e.name in seen:
                    continue
                if is_whiteout(e.path):
                    seen[e.name] = None
                    continue
                st = os.lstat(e.path)
                k = "dir" if stat.S_ISDIR(st.st_mode) else "file" if stat.S_ISREG(st.st_mode) else "special"
                seen[e.name] = (e.name, k, st.st_size if k == "file" else 0, st.st_mtime)
            if is_opaque(d):
                break
        return sorted((v for v in seen.values() if v), key=lambda r: (r[1] != "dir", r[0]))

    def open_file(self, rel: str) -> tuple[Any, int]:
        path, k = self._find(rel)
        if path is None or k != "file":
            from .workspace import WorkspaceError

            raise WorkspaceError(f"{rel!r}: no file in /work")
        f = open(path, "rb")  # noqa: SIM115 — the caller closes it
        return f, os.fstat(f.fileno()).st_size

    @contextlib.contextmanager
    def open_put(self, rel: str) -> Iterator[Any]:
        """The file at `rel` to write, in a new layer: what it holds now first (an upload goes on from it)."""
        parts = _parts(rel)
        if not parts:
            raise ForkError("name a file")
        tmp = Path(tempfile.mkdtemp(prefix=".put-", dir=self.forks.root))
        dst = tmp.joinpath(*parts)
        dst.parent.mkdir(parents=True, exist_ok=True)
        path, k = self._find(rel)
        if path is not None and k == "file":
            shutil.copy2(path, dst)
        try:
            with open(dst, "r+b" if dst.exists() else "w+b") as f:
                yield f
            self.forks.add_layer(self.name, tmp)
        finally:
            _rm(str(tmp))



# ── what settling came to, in words ──────────────────────────────────────

def report(done: dict[str, Any]) -> dict[str, list[str]]:
    """{lines: for the end of a session, tasks: for the model's queue} from what settling forks did."""
    lines: list[str] = []
    tasks: list[str] = []
    for name, d in done.items():
        if d.get("discarded"):
            lines.append(f"FORK {name}: discarded")
        elif d.get("kept"):
            lines.append(f"FORK {name}: kept as {d['kept']} — fork(action='merge' or 'discard', name='{d['kept']}') later")
        elif "waits" in d:
            lines.append(f"FORK {name}: merges into /work once the commands of {len(d['waits'])} other conversation(s) end")
        elif "applied" in d:
            c = d["conflicts"]
            lines.append(f"FORK {name}: merged into /work — {d['applied']} path(s) taken, {d['merged']} merged three ways"
                         + (f", {len(c)} in conflict" if c else ""))
            if c:
                listed = "; ".join(f"{r} (this fork's side at {to})" if to else f"{r} (this fork removed it; the trunk's change stays)"
                                   for r, to in c[:20])
                tasks.append(f"fork {name}: {len(c)} path(s) did not merge with what another conversation merged first; the trunk "
                             f"keeps that side at the path, and this fork's stands beside it: {listed}. Reconcile each (keep "
                             "what both meant), then remove the .conflict- copies.")
    return {"lines": lines, "tasks": tasks}


def at_store(path: str) -> Forks | None:
    """The forks of the store at `path` (its <path>.sandbox), None where it has no sandbox or forks are off."""
    box = Path(f"{path}.sandbox")
    return Forks(box) if ON and path != ":memory:" and (box / "work").is_dir() else None
