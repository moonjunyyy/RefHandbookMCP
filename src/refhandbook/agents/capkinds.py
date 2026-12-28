"""The sandbox's capability kinds: policy, script, layer (kernel/capabilities.py has the life cycle).

    policy  what a sandbox is: a container on an image (the whole root is the image's and what it holds
            can run), the units stacked on it, what it may reach through egress, the limits, and mounts
            of the user's own data. A grant: a version the model writes that widens one waits for the
            user's approval; narrowing takes effect at once. Before there were images a policy borrowed
            the host's userland and named the commands and the network it shows of it: once the server
            has an image no new policy or layer stands on the host, and what does keeps working until
            it is moved.
    script  an interpreter of its policy, a body, the commands it requires (checked against the
            policy at every write and every review) and an optional self-test (args, expected output)
            that its review runs as a job.
    layer   a build script run as root inside a sandbox over its policy's base (and parent layers);
            what it changes (on an image anywhere, on the host's userland under /usr/local, /opt and
            /etc) becomes a read-only layer a policy on the same base can stack: a unit of function
            (기능 단위 on the site's pages), kept as a folder and chosen by name. Units have no order: two
            that hold one path differently are stacked together only when one was built over the other
            (its parents, which come along with it). Built as a job; a build with the network is a grant.

What a version in force is, the runner reads from plain nodes the kinds write when a version comes
into force: policy:<name> and script:<name> (as before the registry), and the layer's built tree.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..kernel.capabilities import DAY, CapError, Kind, Registry, register
from . import forms, images, sandbox
from .layers import ENV_HOOKS
from .sandbox import HOST

log = logging.getLogger("refhandbook.agents.capkinds")

NUMBERS = {"timeout": float, "memory_mb": int, "cpus": float, "tmp_mb": int, "disk_mb": int, "concurrent": int}
POLICY_FIELDS = {"image", "commands", "network", "ports", "mounts", "layers", "exec_work", "egress", "description", *NUMBERS}
RESERVED = ("/", "/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32", "/etc", "/opt", "/proc", "/dev",
            "/work", "/tmp", "/run", "/job", "/root", "/sys", "/var")
CMD_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")
# What only a policy on the host's userland says: which of the host's commands it shows, and the host's network. A
# container's version holds none of them; where a sandbox is made they read as what a container is.
HOST_FIELDS = ("commands", "network", "ports")
CONTAINER = {"commands": ["*"], "network": False, "ports": "any"}
FORMED = forms.FILLED  # what a script of a form declares


def _ws(reg: Registry) -> Any:
    ws = reg.ctx.get("ws")
    if ws is None:
        raise CapError("the sandbox kinds need the workspace")
    return ws


# ── mounts ───────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class MountRoot:
    """A directory the user may mount from (theirs, as the administrator offers it: agents/mounts.py)."""
    host: str
    name: str = ""
    ro: bool = False


def _offers() -> list[Any]:
    from . import mounts

    try:
        return mounts.offers()
    except mounts.MountError as e:  # the administrator's settings: the detail is for the server's log
        log.warning("mount settings: %s", e)
        raise CapError("this server's mount settings are invalid; tell the administrator") from e


def mount_roots(ws: Any) -> list[MountRoot]:
    """Where this user may pick directories to mount from."""
    from . import mounts

    offered = _offers()
    groups = mounts.group_names(ws.owner, offered)
    return [MountRoot(root, o.name, o.ro) for o in offered
            for root in mounts.roots_of(o, ws.owner, ws.owner_uid, groups, existing=True)]


def mount_check(ws: Any, source: str, rw: bool = False) -> str:
    """A mount source as the policy keeps it, checked as far as the web process can (where it points,
    lexically): the host path. Root stages it after the policy is saved (agents/mounts.py); with no
    staging (a local server) it must exist here."""
    from . import mounts

    offered = _offers()
    groups = mounts.group_names(ws.owner, offered)
    try:
        host, offer = mounts.source_path(source, offered, ws.owner, ws.owner_uid, groups)
        shown, _ = mounts.root_under(host, offer, ws.owner, ws.owner_uid, groups)
    except mounts.MountError as e:
        raise CapError(f"mount source: {e}") from e
    if rw and offer.ro:
        raise CapError(f"mount source {source!r}: {host} may only be mounted read-only")
    if mounts.stage_root() is None:
        root = os.path.realpath(shown)
        real = os.path.realpath(host)
        if not (real == root or real.startswith(root.rstrip("/") + "/")):
            raise CapError(f"mount source {source!r} leads outside {root}")
        if not os.path.isdir(real):
            raise CapError(f"mount source {source!r} is not a directory here")
    return host


def mount_resolve(ws: Any, source: str) -> tuple[str, bool]:
    """What the sandbox binds for a source, and whether it is read-only: root's staged, idmapped mount
    of it (or, with no staging, the directory itself). Not staged: why, as root said."""
    from . import mounts

    host = mount_check(ws, source)
    offered = _offers()
    groups = mounts.group_names(ws.owner, offered)
    ro = next((o.ro for o in offered
               if any(mounts._under(host, r) for r in mounts.roots_of(o, ws.owner, ws.owner_uid, groups))), False)
    stage = mounts.stage_root()
    if stage is None:
        return os.path.realpath(host), ro
    staged = mounts.staged_path(stage, ws.owner, host)
    if os.path.ismount(staged):
        return str(staged), ro
    why = mounts.status_of(stage, ws.owner).get(host)
    raise CapError(f"mount source {source!r}: " + (why if why and why != "ok" else
                   "not ready yet: the server mounts what a policy picks within a minute of its saving"))


def mount_shared(ws: Any, host: str) -> bool:
    """Whether a mountable directory is a project's: one of a group of the user's, not the user's own."""
    from . import mounts

    offered = _offers()
    groups = mounts.group_names(ws.owner, offered)
    return any(mounts.is_group(o) and any(mounts._under(host, r) for r in mounts.roots_of(o, ws.owner, ws.owner_uid, groups))
               for o in offered)


def mount_source(ws: Any, source: str) -> str:
    return mount_resolve(ws, source)[0]


def _mounts(ws: Any, mounts: Any) -> list[dict[str, Any]]:
    if not isinstance(mounts, list):
        raise CapError("mounts is a list of {source, target, rw}")
    out, targets = [], set()
    for m in mounts:
        if not isinstance(m, dict) or set(m) - {"source", "target", "rw"} or not m.get("source") or not m.get("target"):
            raise CapError(f"a mount is {{source, target, rw}}, not {m!r}")
        target = os.path.normpath(str(m["target"]))
        if not target.startswith("/") or any(c in target for c in ":,\n") or any(
                target == r or (r != "/" and target.startswith(r + "/")) for r in RESERVED):
            raise CapError(f"mount target {m['target']!r}: an absolute path outside the sandbox's own directories "
                           f"({' '.join(RESERVED)}); e.g. /data or /mnt/papers")
        if target in targets:
            raise CapError(f"mount target {target} is used twice")
        targets.add(target)
        mount_check(ws, str(m["source"]), bool(m.get("rw")))
        out.append({"source": str(m["source"]), "target": target, "rw": bool(m.get("rw", False))})
    return out


# ── layers ───────────────────────────────────────────────────────────────
#
# A policy pins each layer it stacks to a built version ("name@N"): what the user approved is that
# build. A new version of the layer does not reach the policy until a new version of the policy
# moves the pin, which is a widening like any other. Pinned trees are kept.

PIN_RE = re.compile(r"^((?:sys:)?[a-z0-9][a-z0-9._-]{0,63})(?:@(\d+))?$")
SYS = "sys:"


def layer_dir(name: str, version: int) -> str:
    return f"{name}.v{version}"


def _store(reg: Registry) -> Any:
    return _ws(reg).layer_store()


def pin(reg: Registry, entry: str, keep: dict[str, int] | None = None) -> str:
    """"name" or "name@N" → "name@N": the given build, else the one already pinned, else the latest
    built version of the layer."""
    m = PIN_RE.match(entry or "")
    if not m:
        raise CapError(f"layer {entry!r}: a name, or name@version")
    name, v = m.group(1), m.group(2)
    if name.startswith(SYS):  # the server's shared layers: built by its administrator, no record here
        store = _store(reg).system
        if store is None:
            raise CapError(f"layer {name}: this server has no system layers (`refhandbook layers build`)")
        plain = name[len(SYS):]
        built = sorted(int(x.name.rsplit(".v", 1)[1]) for x in store.list()
                       if re.fullmatch(rf"{re.escape(plain)}\.v\d+", x.name))
        n = int(v) if v else (keep or {}).get(name) or (built[-1] if built else 0)
        if n not in built:
            raise CapError(f"layer {name}@{n or '?'} is not built on this server; built: "
                           f"{', '.join(f'{name}@{b}' for b in built) or 'none'}")
        return f"{name}@{n}"
    rec = reg.get("layer", name)
    if rec["state"] == "retired":
        raise CapError(f"layer {name} is retired")
    n = int(v) if v else (keep or {}).get(name) or rec["attrs"].get("built")
    if not n:
        a = rec["attrs"]
        state = (f"its build failed: {a['build_error']}" if a.get("build_error")
                 else f"it is still building ({a.get('building') or 'no job'})")
        raise CapError(f"layer {name} is not built: {state}")
    if not Path(_store(reg).tree(layer_dir(name, n))).is_dir():
        raise CapError(f"layer {name}@{n} is not built (or was removed)")
    return f"{name}@{n}"


@dataclass(frozen=True)
class Stack:
    """What a policy's sandbox stands on: its base (sandbox.Spec.base), the trees of its layers and their
    parents (top first), and the environment they ask for."""
    base: str
    trees: list[str]
    env: dict[str, str]

    def command(self, name: str) -> tuple[str, str] | None:
        """(where a command is inside the sandbox, the file that runs); None: there is no such command.
        On an image it is found as a shell there would find it; on the host's userland it is a file a
        layer holds (top first), else the host's own command of that name."""
        if not CMD_RE.match(name):
            raise CapError(f"command {name!r}: a bare name (letters, digits, . _ + -)")
        if self.base != HOST:
            for d in self.env["PATH"].split(":"):
                p = _file([*self.trees, self.base], f"{d}/{name}")
                if p:
                    return f"{d}/{name}", p
            return None
        for tree in self.trees:
            for d in sandbox.COMMAND_DIRS:
                p = _file([tree], f"{d}/{name}")  # a link out of the layer resolves to nothing
                if p:
                    return p[len(tree.rstrip("/")):], p
        host = shutil.which(name, path=sandbox.HOST_PATH)
        return (os.path.realpath(host),) * 2 if host else None

    def missing(self, names: list[str]) -> list[str]:
        return [n for n in names if self.command(n) is None]


def _file(trees: list[str], rel: str) -> str | None:
    """The executable file `rel` names where the trees (top first) are the root."""
    try:
        p = images.resolve(trees, rel)[1]
    except OSError:
        return None
    return p if p and os.path.isfile(p) and os.access(p, os.X_OK) else None


def stack(reg: Registry, spec: dict[str, Any]) -> Stack:
    """The stack a policy's spec names: its image (the host's userland when it names none), its pinned
    layers and their pinned parents, and the environment they make (LayerStore.environment)."""
    store, image, pins = _store(reg), spec.get("image") or HOST, spec.get("layers") or []
    try:
        dirs = [layer_dir(m.group(1), int(m.group(2))) for p in pins for m in [PIN_RE.match(p)]]
        on, names = store.resolve(dirs)
        if names and on != image:
            raise CapError(f"layers {' '.join(pins)} are built on {_base_name(on)}, not on {_base_name(image)}: "
                           "build them again under a policy on it")
        return Stack(store.base_path(image), [os.path.realpath(store.tree(d)) for d in names],
                     store.environment(image, names))
    except (ValueError, TypeError, AttributeError) as e:  # LayerError is a ValueError
        raise CapError(f"image {image}: {e}" if not pins else f"layers {' '.join(pins)}: {e}") from e


def agree(reg: Registry, pins: list[str]) -> None:
    """Refuse layers that would make the order they are named in matter (LayerStore.clash)."""
    dirs = [layer_dir(m.group(1), int(m.group(2))) for p in pins for m in [PIN_RE.match(p)]]
    if found := _store(reg).clash(dirs):
        a, b = (f"{x.rpartition('.v')[0]}@{x.rpartition('.v')[2]}" for x in found[:2])
        raise CapError(f"layers {a} and {b} both hold /{found[2]}, and differently: choose one of them, or build "
                       "one over the other (its parents)")


def host_closed(reg: Registry) -> str | None:
    """The image to stand on instead, once the server has one: nothing new stands on the host's userland."""
    return _store(reg).newest_image()


def _base_name(base: str) -> str:
    return "the host's userland" if base == HOST else f"image {base}"


def pinned_dirs(reg: Registry) -> set[str]:
    """Every layer build some policy or layer version still in force (or waiting) names."""
    out = set()
    for rec in reg.list(kind=None):
        a = rec["attrs"]
        if a["kind"] not in ("policy", "layer"):
            continue
        for v in {a.get("version"), a.get("pending")} - {None, 0}:
            spec = reg.version(rec, v)["spec"]
            for p in (spec.get("layers") or []) + (spec.get("parents") or []):
                m = PIN_RE.match(p)
                if m and m.group(2):
                    out.add(layer_dir(m.group(1), int(m.group(2))))
        if a["kind"] == "layer" and a.get("built"):
            out.add(layer_dir(a["name"], a["built"]))
    return out


def in_use(reg: Registry) -> set[str]:
    """Every layer build this store needs kept: what its records pin (pinned_dirs) and what a job
    running now stacks."""
    out = pinned_dirs(reg)
    for (pol,) in reg.g.db.execute("SELECT json_extract(attrs, '$.policy') FROM k_nodes WHERE type = 'job' "
                                   "AND state = 'running'").fetchall():
        n = reg.g.get_node(f"policy:{pol}") if pol else None
        for p in (n["attrs"].get("layers") or []) if n else []:
            m = PIN_RE.match(p)
            if m and m.group(2):
                d = layer_dir(m.group(1), int(m.group(2)))
                out |= {d, _store(reg).given()(d)}  # what it stacks goes by the one name (LayerStore.resolve)
    return out


def share_unit(ws: Any, entry: str) -> Callable[[], str]:
    """Give everyone a unit of this store (LayerStore.share): it becomes the server's, which the development container
    of every user stacks while the kernel owns it. The administrator's act. Refused when it holds a path of another
    of the server's differently, since then one of the two would be given to nobody. What is left to do is returned,
    to be called without the store's lock (it touches files only, and there may be many); it gives the server's name."""
    from .layers import LayerStore
    from .workspace import system_root

    name, _, n = pin(ws.caps, entry).partition("@")
    if name.startswith(SYS):
        raise CapError(f"{name} is the server's already")
    d, store = layer_dir(name, int(n)), ws.layer_store()
    base, was = store.get(d).base, store.given()(d)
    if was != d:  # given before
        return lambda: "@".join(was.rsplit(".v", 1))
    given = [layer_dir(p, int(v)) for x in ws.dev_policy_spec()["layers"] for p, _, v in [x.partition("@")] if p != SYS + name]
    if found := store.clash([d, *(x for x in given if store.get(x).base == base)]):
        raise CapError(f"{name}@{n}: {found[0]} and {found[1]} both hold /{found[2]}, and differently: build one over the "
                       "other, or take the server's away first (layers remove)")
    shared, owner = LayerStore(system_root(ws.hb)), ws.owner

    def bring() -> str:
        at = shared.share(store, d, owner)
        return f"{SYS}{at.rpartition('.v')[0]}@{at.rpartition('.v')[2]}"
    return bring


def prune_layers(reg: Registry, name: str | None = None) -> list[str]:
    """Remove builds nothing pins (of one layer, or all)."""
    store, keep, gone = _store(reg), in_use(reg), []
    pat = re.compile(rf"^{re.escape(name)}\.v\d+$" if name else r"^.+\.v\d+$")
    for lay in store.list():
        if pat.match(lay.name) and lay.name not in keep and not any(lay.name in o.parents for o in store.list()):
            try:
                store.remove(lay.name)
                gone.append(lay.name)
            except (ValueError, OSError) as e:  # LayerError is a ValueError
                reg.g.log("kernel", f"layer build {lay.name} not removed: {e}", lay.name)
    return gone


# ── policy ───────────────────────────────────────────────────────────────

class PolicyKind(Kind):
    name = "policy"
    description = ("what a sandbox is, a container: image (sys:<name>: its whole root, every command it holds, a "
                   "network of its own that reaches out by egress only), egress (profiles it may reach through the "
                   "supervisor: pypi, npm, github, …), layers (name@build; sys:name for the server's; their order "
                   "says nothing), limits (timeout, memory_mb, cpus, tmp_mb, disk_mb, concurrent), mounts [{source, "
                   "target, rw}], exec_work (what is built in it may run, and its root is writable until the run "
                   "ends). On a server without an image, and in the policies from before it had one, image 'host' is "
                   "the host's userland, with commands (a list, or ['*']), network (the host's) and ports")
    ttl = 30 * DAY

    def in_force_default(self, reg: Registry) -> dict[str, Any] | None:
        ws = _ws(reg)
        rec = reg.find("policy", ws.DEFAULT)
        return reg.version(rec)["spec"] if rec is not None and rec["attrs"].get("version") else None

    def defaults(self, reg: Registry) -> dict[str, Any]:
        """What a new policy starts from: the user's default as it is in force, on the server's image when
        that one still stands on the host."""
        spec = {**_ws(reg).default_policy_spec(), **(self.in_force_default(reg) or {})}
        if (spec.get("image") or HOST) == HOST and (image := host_closed(reg)):
            spec |= {"image": image, "layers": []}
        return spec

    def _was_on_host(self, reg: Registry, name: str) -> bool:
        """Whether a policy of this name stands on the host as it is (or as it last was)."""
        rec = reg.find("policy", name)
        if rec is None:
            return False
        last = reg.version(rec) if rec["attrs"].get("version") else reg.history("policy", name)[-1]
        return (last["spec"].get("image") or HOST) == HOST

    def validate(self, reg: Registry, name: str, spec: dict[str, Any], body: str | None) -> dict[str, Any]:
        ws = _ws(reg)
        bad = set(spec) - POLICY_FIELDS
        if bad:
            raise CapError(f"unknown policy fields {sorted(bad)}; known: {', '.join(sorted(POLICY_FIELDS))}")
        named = "description" in spec
        spec = {**self.defaults(reg), **spec}
        if not named:
            spec["description"] = name
        layers = spec.get("layers") or []
        if not isinstance(layers, list) or not all(isinstance(x, str) for x in layers):
            raise CapError("layers is a list of layer names (name, or name@version)")
        keep = {}
        rec = reg.find("policy", name)
        if rec is not None and rec["attrs"].get("version"):
            for p in reg.version(rec)["spec"].get("layers") or []:
                m = PIN_RE.match(p)
                if m and m.group(2):
                    keep[m.group(1)] = int(m.group(2))
        spec["image"] = str(spec.get("image") or HOST)
        if spec["image"] == HOST and (image := host_closed(reg)) and not self._was_on_host(reg, name):
            raise CapError(f"this server has an image: a new policy is a container on it (image {image}); only the "
                           "policies from before stand on the host's userland, until they are moved")
        # their order says nothing (agree), so it is written one way
        spec["layers"] = sorted({pin(reg, x, keep) for x in layers})
        on = stack(reg, spec)
        agree(reg, spec["layers"])
        if spec["image"] != HOST:
            if spec.get("network"):
                raise CapError("a policy on an image has a network of its own, not the host's: set network false and "
                               "name egress profiles for what it may reach (web: any public host over https)")
            for k in HOST_FIELDS:
                spec.pop(k, None)
        else:
            spec["network"] = bool(spec.get("network"))
            cmds = list(dict.fromkeys(spec.get("commands") or []))
            if cmds == ["*"]:
                pass
            elif "*" in cmds:
                raise CapError("commands is ['*'] (every command) or a list of names, not both")
            elif missing := on.missing(cmds):
                raise CapError(f"not installed on the host{' or its layers' if layers else ''}: {', '.join(missing)}")
            spec["commands"], spec["ports"] = cmds, self._ports(spec.get("ports"))
        spec["exec_work"] = bool(spec.get("exec_work"))
        eg = spec.get("egress") or []
        if not isinstance(eg, list) or not all(isinstance(x, str) for x in eg):
            raise CapError("egress is a list of egress profile names (cap kind=egress lists them)")
        for x in eg:
            reg.in_force("egress", x)
        spec["egress"] = sorted(set(eg))
        for k, cast in NUMBERS.items():
            try:
                spec[k] = cast(spec[k])
            except (TypeError, ValueError, KeyError) as e:
                raise CapError(f"{k} is a number") from e
            if spec[k] <= 0:
                raise CapError(f"{k} must be positive")
        spec["mounts"] = _mounts(ws, spec.get("mounts") or [])
        spec["description"] = str(spec.get("description") or name)
        return spec

    @staticmethod
    def _ports(ports: Any) -> str | list[int]:
        if ports in (None, "any", ["any"]):
            return "any"
        try:
            out = sorted({int(p) for p in ports})
        except (TypeError, ValueError) as e:
            raise CapError("ports are TCP port numbers") from e
        if not all(0 < p < 65536 for p in out):
            raise CapError("ports are TCP port numbers (1-65535)")
        return out

    def widens(self, reg: Registry, old: dict[str, Any] | None, new: dict[str, Any]) -> list[str]:
        """Against what is in force: the policy's own version, or for a new policy the user's default
        as it is in force (none: everything widens)."""
        if old is None:
            old = self.in_force_default(reg) or {"commands": [], "network": False, "mounts": [], "layers": [],
                                                 **{k: 0 for k in NUMBERS}}
        why = []
        oc, nc = set(old.get("commands") or []), set(new.get("commands") or [])
        if new["image"] != (old.get("image") or HOST):
            why.append(f"a container on image {new['image']}" if new["image"] != HOST else "the host's userland")
        elif new["image"] != HOST:
            pass  # the same image: its commands are what it holds
        elif "*" in nc and "*" not in oc:
            why.append("every command")
        elif "*" not in nc and "*" not in oc and nc - oc:
            why.append("commands " + " ".join(sorted(nc - oc)))
        if new.get("network") and not old.get("network"):
            why.append("the network")
        if new.get("exec_work") and not old.get("exec_work"):
            why.append("running what is built in /work and /tmp")
        reach = set(new.get("egress") or []) - set(old.get("egress") or [])
        if reach:
            why.append("egress " + " ".join(sorted(reach)))
        if new.get("network") and old.get("network"):
            op, np_ = old.get("ports"), new.get("ports")
            if op != "any" and (np_ == "any" or set(np_) - set(op or [])):
                why.append(f"ports {'any' if np_ == 'any' else ' '.join(map(str, sorted(set(np_) - set(op or []))))}")
        for k in NUMBERS:
            if float(new[k]) > float(old.get(k, 0)):
                why.append(f"{k} {old.get(k)} → {new[k]}")
        om = {(m["source"], m["target"], m["rw"]) for m in old.get("mounts") or []}
        for m in new["mounts"]:
            if (m["source"], m["target"], m["rw"]) not in om and (m["source"], m["target"], True) not in om:
                why.append(f"mount {m['source']} at {m['target']}{' read-write' if m['rw'] else ''}")
        added = set(new["layers"]) - set(old.get("layers") or [])
        if added:  # a layer, or another build of one: what the user approved is a build
            why.append("layers " + " ".join(sorted(added)))
        return why

    def apply(self, reg: Registry, rec: dict[str, Any], ver: dict[str, Any]) -> None:
        spec = ver["spec"]
        if (spec.get("image") or HOST) != HOST:
            spec = {**spec, **CONTAINER}
        _ws(reg).materialize("policy", rec["attrs"]["name"], spec, spec["description"])

    def unapply(self, reg: Registry, rec: dict[str, Any]) -> None:
        _ws(reg).dematerialize("policy", rec["attrs"]["name"])

    def check(self, reg: Registry, rec: dict[str, Any], ver: dict[str, Any]) -> tuple[str, str]:
        try:
            self.validate(reg, rec["attrs"]["name"], dict(ver["spec"]), None)
        except CapError as e:
            return "fail", str(e)
        return "pass", ""

    def repair(self, reg: Registry, rec: dict[str, Any], ver: dict[str, Any], detail: str) -> dict[str, Any] | None:
        spec = dict(ver["spec"])
        if spec.get("commands", ["*"]) == ["*"]:
            return None
        try:
            on = stack(reg, spec)
        except CapError:
            return None  # a layer the user approved is gone: that is for the user to answer
        gone = on.missing(spec["commands"])
        spec["commands"] = [c for c in spec["commands"] if c not in gone]
        try:
            return self.validate(reg, rec["attrs"]["name"], spec, None)
        except CapError:
            return None

    def summary(self, spec: dict[str, Any]) -> str:
        return spec.get("description", "")


# ── script ───────────────────────────────────────────────────────────────

class ScriptKind(Kind):
    name = "script"
    description = ("a body that fills a form (agents/forms.py): spec {form, inputs {name: file|dir|text}, outputs "
                   "{name: number|integer|bool|text|file}, condition (when the form asks), interpreter, policy, "
                   "requires [commands], description}. One without a form waits for the user's approval")
    ttl = 30 * DAY
    has_body = True

    def validate(self, reg: Registry, name: str, spec: dict[str, Any], body: str | None) -> dict[str, Any]:
        bad = set(spec) - {"interpreter", "policy", "requires", "description", "test", *FORMED}
        if bad:
            raise CapError(f"unknown script fields {sorted(bad)}")
        ws = _ws(reg)
        spec.setdefault("interpreter", "sh")
        spec["policy"] = ws.container(spec.get("policy") or "")  # none named: where a line of the shell runs
        reqs = spec.get("requires") or []
        if isinstance(reqs, str):
            reqs = reqs.split()
        spec["requires"] = list(dict.fromkeys(reqs))
        pol = ws.policy(spec["policy"])["attrs"]
        cmds = pol["commands"]
        need = [spec["interpreter"], *spec["requires"]]
        missing = stack(reg, pol).missing(need) if cmds == ["*"] else [c for c in need if c not in cmds]
        if missing:
            raise CapError(f"not a command of policy {spec['policy']!r}: {', '.join(missing)} (its commands: "
                           f"{' '.join(cmds)}); ask the user to grant them, or propose a policy with them")
        t = spec.get("test")
        if t is not None:
            if not isinstance(t, dict) or set(t) - {"args", "expect"} or not all(isinstance(a, str) for a in t.get("args", [])):
                raise CapError("test is {args: [strings], expect: text the output must contain}")
        spec["description"] = str(spec.get("description", ""))
        if spec.get("form"):
            spec = forms.fill(reg, spec)
        elif set(spec) & set(FORMED):
            raise CapError(f"{', '.join(sorted(set(spec) & set(FORMED)))} belong to a form: name the form (spec.form)")
        return spec

    def widens(self, reg: Registry, old: dict[str, Any] | None, new: dict[str, Any]) -> list[str]:
        """A script without a form runs whatever its policy allows: that is the user's to grant."""
        if forms.REQUIRED and not new.get("form"):
            return ["a script without a form runs whatever its policy allows: only the user grants that "
                    "(fill a form instead: cap(kind='form', action='list') lists them, and a filled one is in force "
                    "at once)"]
        return []

    def apply(self, reg: Registry, rec: dict[str, Any], ver: dict[str, Any]) -> None:
        ws = _ws(reg)
        s = ver["spec"]
        ws.materialize("script", rec["attrs"]["name"], {
            "interpreter": s["interpreter"], "blob": ws.g.put_blob(ver["body"]), "policy": s["policy"],
            "size": len(ver["body"].encode()), "requires": s["requires"], "version": ver["version"],
            **{k: s[k] for k in FORMED if k in s}},
            s["description"], state="active")

    def unapply(self, reg: Registry, rec: dict[str, Any]) -> None:
        _ws(reg).dematerialize("script", rec["attrs"]["name"])

    def check(self, reg: Registry, rec: dict[str, Any], ver: dict[str, Any]) -> tuple[str, str]:
        ws = _ws(reg)
        try:
            reg.in_force("policy", ver["spec"]["policy"])
            self.validate(reg, rec["attrs"]["name"], dict(ver["spec"]), ver["body"])
        except CapError as e:
            return "fail", str(e)
        t = ver["spec"].get("test")
        if not t:
            return "pass", ""
        jid = rec["attrs"].get("checking")
        if not jid:
            jid = ws.submit(rec["attrs"]["name"], list(t.get("args", [])), actor="kernel")
            reg.g.update_node(rec["id"], actor="kernel", attrs={"checking": jid})
            ws.kick()
            return "pending", ""
        j = ws.job(jid)
        if j["state"] in ("queued", "running"):
            return "pending", ""
        out = ws.output(j, "stdout")
        if j["state"] != "done":
            return "fail", f"its self-test {jid} ended {j['state']} (exit {j['attrs'].get('exit')})"
        if t.get("expect") and t["expect"] not in out:
            return "fail", f"its self-test {jid} did not print {t['expect']!r}"
        return "pass", f"self-test {jid}"

    def summary(self, spec: dict[str, Any]) -> str:
        return spec.get("description", "")


# ── layer ────────────────────────────────────────────────────────────────

class LayerKind(Kind):
    name = "layer"
    description = ("a unit of function for the sandbox (tools, libraries, data): a build script (body) run as root "
                   "inside a sandbox of a policy you already hold (its image, egress, limits and timeout), over its "
                   "parents; spec {policy, parents, env, description}. What it changes is kept as a folder; a policy on "
                   "the same image picks the ones it wants (name@version), in no order: two that hold one path "
                   "differently go together only when one has the other among its parents. Best under a directory of "
                   "its own (/opt/<name>).")
    ttl = 90 * DAY
    has_body = True

    def validate(self, reg: Registry, name: str, spec: dict[str, Any], body: str | None) -> dict[str, Any]:
        bad = set(spec) - {"policy", "image", "parents", "description", "env"}
        if bad:
            raise CapError(f"unknown layer fields {sorted(bad)} (a build runs under its policy: its network, "
                           "limits and timeout)")
        ws = _ws(reg)
        spec["policy"] = ws.container(spec.get("policy") or "")  # none named: where a line of the shell runs
        pol = ws.policy(spec["policy"])["attrs"]  # in force: the build is a sandbox of that grant, never a wider one
        parents = spec.get("parents") or []
        if any(PIN_RE.match(p) and PIN_RE.match(p).group(1) == name for p in parents):
            raise CapError("a layer is not its own parent")
        spec["parents"] = [pin(reg, p) for p in parents]
        spec["image"] = pol.get("image") or HOST  # what this version is built on, whatever the policy does later
        if spec["image"] == HOST and (image := host_closed(reg)):
            raise CapError(f"this server has an image: a layer is built under a policy on it ({image}), not on the "
                           f"host's userland, which policy {spec['policy']!r} still stands on")
        stack(reg, {"image": spec["image"], "layers": spec["parents"]})
        agree(reg, spec["parents"])
        spec["description"] = str(spec.get("description", ""))
        env = spec.get("env") or {}
        if not isinstance(env, dict) or not all(re.fullmatch(r"[A-Z_][A-Z0-9_]*", k) and isinstance(v, str)
                                                for k, v in env.items()):
            raise CapError("env is {NAME: value}; $PATH (any $NAME) in a value expands to what is below")
        hooks = sorted(k for k in env if ENV_HOOKS.match(k))
        if hooks:
            raise CapError(f"env {' '.join(hooks)}: a layer may not set what makes every program load or run "
                           "something (loader, shell, interpreter start-up, certificates, proxies)")
        spec["env"] = env
        return spec

    def apply(self, reg: Registry, rec: dict[str, Any], ver: dict[str, Any]) -> None:
        ws = _ws(reg)
        jid = ws.submit_build(rec["attrs"]["name"], ver)
        reg.g.update_node(rec["id"], actor="kernel", attrs={"building": jid, "build_error": None})
        ws.kick()

    def unapply(self, reg: Registry, rec: dict[str, Any]) -> None:
        reg.g.update_node(rec["id"], actor="kernel", attrs={"built": None})
        prune_layers(reg, rec["attrs"]["name"])  # what a policy still pins is kept

    def check(self, reg: Registry, rec: dict[str, Any], ver: dict[str, Any]) -> tuple[str, str]:
        a = rec["attrs"]
        if a.get("built") == ver["version"]:
            tree = _store(reg).tree(layer_dir(a["name"], ver["version"]))
            return ("pass", "") if Path(tree).is_dir() else ("fail", "its built tree is gone")
        if a.get("build_error"):
            return "fail", f"its build failed: {a['build_error']}"
        return "pending", ""

    def summary(self, spec: dict[str, Any]) -> str:
        return spec.get("description", "")


# ── egress ───────────────────────────────────────────────────────────────

# The protocols the kernel knows: package registries and source hosts a computation commonly needs.
# Seeded once per store (the user may change or remove them; the model may propose its own).
EGRESS_PROFILES = {
    "pypi": (["pypi.org", "files.pythonhosted.org"], "Python packages (pip, uv)"),
    "npm": (["registry.npmjs.org", "registry.yarnpkg.com"], "Node packages (npm, yarn, pnpm)"),
    "crates": (["crates.io", "index.crates.io", "static.crates.io"], "Rust crates (cargo)"),
    "github": (["github.com", "api.github.com", "codeload.github.com", "objects.githubusercontent.com",
                "raw.githubusercontent.com", "release-assets.githubusercontent.com"], "GitHub: git over https, releases"),
    "huggingface": (["huggingface.co", "cdn-lfs.huggingface.co", "cdn-lfs-us-1.hf.co", "*.hf.co"],
                    "Hugging Face models and datasets"),
    "arxiv": (["arxiv.org", "export.arxiv.org"], "arXiv papers and metadata"),
    "python-tools": (["astral.sh", "github.com", "objects.githubusercontent.com",
                      "release-assets.githubusercontent.com"], "uv and its managed Pythons"),
    "nodejs": (["nodejs.org"], "Node.js releases"),
    "rustup": (["static.rust-lang.org", "sh.rustup.rs"], "the Rust toolchain (rustup)"),
    "conda-forge": (["conda.anaconda.org", "repo.anaconda.com", "binstar-cio-packages-prod.s3.amazonaws.com"],
                    "conda-forge packages (micromamba, conda)"),
    "mathlib-cache": (["mathlib4.lean-cache.cloud", "lakecache.blob.core.windows.net"], "Mathlib's built files (lake exe cache get)"),
    "web": (["*"], "any public host over https: reading pages, downloading sources"),
}


class EgressKind(Kind):
    name = "egress"
    description = ("a protocol the sandbox may use to reach out, through the egress supervisor: hosts (exact, or "
                   "*.domain, or * for any public host) and ports (default 443), https only (CONNECT); a policy lists "
                   "the profiles it may use")
    ttl = 90 * DAY

    def validate(self, reg: Registry, name: str, spec: dict[str, Any], body: str | None) -> dict[str, Any]:
        from .egress import host_ok

        bad = set(spec) - {"hosts", "ports", "description"}
        if bad:
            raise CapError(f"unknown egress fields {sorted(bad)}")
        hosts = [str(h).lower() for h in spec.get("hosts") or []]
        if not hosts or not all(host_ok(h) for h in hosts):
            raise CapError("hosts: one or more host names (a.b.c, or *.b.c, or * for any public host)")
        try:
            ports = sorted({int(p) for p in spec.get("ports") or [443]})
        except (TypeError, ValueError) as e:
            raise CapError("ports are TCP port numbers") from e
        if not all(0 < p < 65536 for p in ports):
            raise CapError("ports are TCP port numbers (1-65535)")
        return {"hosts": sorted(set(hosts)), "ports": ports, "description": str(spec.get("description") or name)}

    def widens(self, reg: Registry, old: dict[str, Any] | None, new: dict[str, Any]) -> list[str]:
        oh, op = set((old or {}).get("hosts") or []), set((old or {}).get("ports") or [])
        why = []
        if set(new["hosts"]) - oh:
            why.append("hosts " + " ".join(sorted(set(new["hosts"]) - oh)))
        if set(new["ports"]) - op:
            why.append("ports " + " ".join(map(str, sorted(set(new["ports"]) - op))))
        return why

    def summary(self, spec: dict[str, Any]) -> str:
        return f"{spec.get('description', '')}: {' '.join(spec.get('hosts', []))}"


def egress_rules(reg: Registry, names: list[str]) -> Any:
    """What a job under these profiles may reach (only profiles in force count)."""
    from .egress import Rules

    allow, used = [], []
    for n in names:
        try:
            _, ver, _ = reg.in_force("egress", n)
        except CapError:
            continue
        used.append(n)
        allow += [(h, tuple(ver["spec"]["ports"])) for h in ver["spec"]["hosts"]]
    return Rules(allow=allow, names=used)


for _k in (PolicyKind(), ScriptKind(), LayerKind(), EgressKind()):
    register(_k)
