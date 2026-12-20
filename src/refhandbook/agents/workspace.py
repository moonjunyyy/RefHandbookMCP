"""A user's sandbox workspace, shared by Chat sessions (the MCP tools) and agents (the runner):
policies, scripts and jobs as kernel nodes, files in a work tree, and the runner that executes jobs.

Policies, scripts and layers are capability records (kernel/capabilities.py, kinds in
agents/capkinds.py): versioned, owned, reviewed on a TTL, deprecated and retired the same way as
every other capability. The rule the kinds follow is the kernel's: the model writes freely what
cannot widen what the sandbox may do; a grant that widens it waits for the user.

    policy  the sandbox itself: the commands it shows, network, limits, layers, mounts. The default
            is the kernel's; a widening version waits for the user's approval. Granted once, it covers
            every script that runs under it, so nothing asks again per script or per run.
    script  an interpreter (a command of its policy) and a body; the model adds, revises, deprecates
            and removes its own freely, since it can do nothing its policy does not already allow.
    layer   what a policy can stack on the base (toolchains, wheels, datasets), built as a job.
    job     one run of one script version: queued by a tool call, executed by a runner (in this
            process for a local server, the runner unit for a remote one), its output kept as blobs.

The runner reads the version in force from plain nodes the kinds write: policy:<name>, script:<name>.

Layout next to the store (<db> is the store's file, so local and remote stores alike get one):

    <db>.sandbox/work/            the workspace, /work inside the sandbox
    <db>.sandbox/jobs/<id>/       one job's root mount point, script and captured output
    <db>.sandbox/hostetc/         the host base's /etc (sandbox.prepare_hostetc)
    <db>.sandbox/layerstore/      the user's built layers (agents/layers.py)
    <db>.sandbox/queue/<id>       a marker per queued job, so a runner finds work without opening
                                  every store
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import secrets
import shlex
import shutil
import signal
import socket
import sqlite3
import stat
import subprocess
import tempfile
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import IO, Any

from portal.uploads import Uploads, move_across

from ..kernel import capabilities, capkinds  # noqa: F401 — registers the kernel's kinds
from ..kernel.graph import Conflict, Graph, KernelError
from ..kernel.packages import work
from ..store import Handbook, HandbookError
from . import capkinds as _sandbox_kinds  # noqa: F401 — registers policy, script, layer
from . import forms, sandbox
from .layers import LayerStore

PKG = "sandbox"
VERSION = "1"
DEFAULT_POLICY = "default"
# The default policy's vocabulary: a coreutils-like set, a shell and Python for computation, no network.
# Only the commands installed on the host are kept.
DEFAULT_COMMANDS = (
    "sh bash cat ls head tail wc grep egrep sed awk sort uniq cut tr paste join comm fold fmt nl tac rev "
    "find xargs diff cmp date env echo printf test true false sleep timeout seq expr factor bc "
    "mkdir cp mv rm rmdir touch ln basename dirname realpath readlink stat du tee split csplit "
    "md5sum sha1sum sha256sum sha512sum base64 od hexdump tar gzip gunzip zcat xz bzip2 "
    "nproc id uname python3 jq"
).split()
JOB_STATES = {"queued": ["live"], "running": ["live"], "done": ["finished"], "failed": ["finished"],
              "cancelled": ["finished"], "lost": ["finished"]}
OUTPUT_CAP = 1 << 20  # bytes of stdout / stderr kept per job (the rest is cut from the middle)
NAME_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789-_."


class WorkspaceError(HandbookError):
    pass


def system_root(hb: Handbook) -> Path:
    """The server's shared layers: RHB_SANDBOX_SYSTEM_LAYERS, else <data dir>/layers next to the
    users' stores (remote), else layers/ next to the store (local)."""
    env = os.environ.get("RHB_SANDBOX_SYSTEM_LAYERS")
    if env:
        return Path(env)
    p = Path(str(hb.path))
    return (p.parent.parent if p.parent.name == "users" else p.parent) / "layers"


def system_layers(hb: Handbook) -> LayerStore | None:
    if hb.path == ":memory:":
        return None
    root = system_root(hb)
    return LayerStore(root) if (root / "layers").is_dir() else None


def _owner(hb: Handbook) -> tuple[str, int]:
    """The store's owner: users/<uid>.db on a remote server, else the local account."""
    import getpass
    import pwd

    p = Path(str(hb.path))
    name = p.stem if p.parent.name == "users" else getpass.getuser()
    try:
        return name, pwd.getpwnam(name).pw_uid
    except KeyError:
        return name, os.getuid()


def _name(name: str, what: str) -> str:
    n = (name or "").strip().lower()
    if not n or len(n) > 64 or any(c not in NAME_CHARS for c in n) or n[0] in "-.":
        raise WorkspaceError(f"{what} name {name!r}: lowercase letters, digits, - _ . (up to 64)")
    return n


def install(g: Graph) -> None:
    if g.db.execute("SELECT value FROM k_meta WHERE key = 'pkg:sandbox'").fetchone() == (VERSION,):
        return
    with g.tx():
        g.define_type("policy", "node", actor="kernel", pkg=PKG,
                      description="What a sandbox is: its commands, network and limits. Written by the user.")
        g.define_type("script", "node", actor="kernel", pkg=PKG,
                      states={"active": ["live"], "retired": ["finished"]},
                      description="An interpreter of its policy and a body (a blob); runs as jobs.")
        g.define_type("job", "node", actor="kernel", pkg=PKG, states=JOB_STATES,
                      transitions=[("queued", "cancelled", "any")],
                      description="One run of one script version, executed by a runner.")
        g.db.execute("INSERT OR REPLACE INTO k_meta VALUES ('pkg:sandbox', ?)", (VERSION,))


def _du(path: Path) -> int:
    total = 0
    for root, dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.lstat(os.path.join(root, f)).st_size
            except OSError:
                pass
    return total


class Workspace:
    """One store's sandbox: its policies, scripts, layers, jobs and files. Every method that touches
    the store expects the caller to serialize access to the store's connection (the server's lock)."""

    DEFAULT = DEFAULT_POLICY

    def __init__(self, hb: Handbook, base: str | Path | None = None):
        from ..kernel import runtime

        self.hb = hb
        self.g = runtime.attach(hb).g
        install(self.g)
        if base is None:
            base = (Path(tempfile.mkdtemp(prefix="rhb-sandbox-")) if hb.path == ":memory:"
                    else Path(f"{hb.path}.sandbox"))
        self.base = Path(base)
        for d in ("work", "jobs", "queue"):
            (self.base / d).mkdir(parents=True, exist_ok=True)
        self.work = self.base / "work"
        self.owner, self.owner_uid = _owner(hb)
        self.on_queue = lambda: None  # the in-process runner's wake-up (sandbox_api)
        self.caps = capabilities.Registry(self.g, {"ws": self, "hb": hb})
        self._adopt()
        self._seed()

    def kick(self) -> None:
        self.on_queue()

    def layer_store(self) -> LayerStore:
        return LayerStore(self.base / "layerstore", system=system_layers(self.hb))

    # ── the version in force, as the runner reads it ─────────────────────

    def materialize(self, type_: str, name: str, attrs: dict[str, Any], content: str, state: str = "") -> None:
        nid = f"{type_}:{name}"
        if self.g.get_node(nid) is None:
            self.g.put_node(nid, type_, actor="kernel", state=state, content=content, attrs=attrs)
        else:
            self.g.update_node(nid, actor="kernel", state=state or None, content=content, attrs=attrs,
                               replace_attrs=True)

    def dematerialize(self, type_: str, name: str) -> None:
        nid = f"{type_}:{name}"
        n = self.g.get_node(nid)
        if n is None:
            return
        if type_ == "script":
            self.g.update_node(nid, actor="kernel", state="retired")
        else:
            self.g.delete_node(nid, actor="kernel")

    # ── adoption: the default policy, and records for what came before the registry ──

    @staticmethod
    def default_policy_spec() -> dict[str, Any]:
        return {"commands": [c for c in DEFAULT_COMMANDS if shutil.which(c, path=sandbox.HOST_PATH)],
                "network": False, "ports": [80, 443], "timeout": 120.0, "memory_mb": 2048, "cpus": 2.0,
                "tmp_mb": 512, "disk_mb": 2048, "concurrent": 2, "mounts": [], "layers": [],
                "description": "the default: computation, no network"}

    DEV = "dev"

    def dev_policy_spec(self) -> dict[str, Any]:
        """The kernel's policy for development work. It grants only what the server's administrator
        decided: the server's layers they built (every command with them), the egress profiles named
        in RHB_SANDBOX_EGRESS (unset: none), and exec_work when RHB_SANDBOX_DEV_EXEC=1. Without any
        of that it is the default."""
        from .capkinds import EGRESS_PROFILES

        spec = self.default_policy_spec()
        names = [n for n in os.environ.get("RHB_SANDBOX_EGRESS", "").split() if n in EGRESS_PROFILES]
        sys_layers = self.layer_store().system
        latest: dict[str, int] = {}
        for lay in sys_layers.list() if sys_layers else []:
            base, _, n = lay.name.rpartition(".v")
            if n.isdigit():
                latest[base] = max(latest.get(base, 0), int(n))

        def current(b: str) -> bool:  # the newest build, standing on the newest builds all the way down
            return all(p.rpartition(".v")[0] in latest and p == f"{p.rpartition('.v')[0]}.v{latest[p.rpartition('.v')[0]]}"
                       and current(p.rpartition(".v")[0]) for p in sys_layers.get(f"{b}.v{latest[b]}").parents)

        good = [b for b in latest if current(b)]
        below = {p for b in good for p in sys_layers.get(f"{b}.v{latest[b]}").parents}
        tops = [b for b in good if f"{b}.v{latest[b]}" not in below]  # each stack once, by its top
        spec.update(egress=names, exec_work=os.environ.get("RHB_SANDBOX_DEV_EXEC") == "1",
                    layers=[f"sys:{b}@{latest[b]}" for b in sorted(tops)],
                    description="development: the server's layers and the egress the administrator configured")
        if tops or names:
            spec["commands"] = ["*"]
        return spec

    def _seed(self) -> None:
        """The kernel's records, each once per store (one the user removed stays removed): the known
        egress profiles, and the development policy, which then follows the server's configuration
        while the kernel still owns it."""
        from .capkinds import EGRESS_PROFILES

        for name, (hosts, desc) in EGRESS_PROFILES.items():
            if not self.g.db.execute("SELECT 1 FROM k_meta WHERE key = ?", (f"cap:seeded:egress:{name}",)).fetchone():
                self.caps.seed("egress", name, spec={"hosts": hosts, "ports": [443], "description": desc})
        for name, spec in forms.SEEDS.items():  # what a script may be: the user's from here on
            if not self.g.db.execute("SELECT 1 FROM k_meta WHERE key = ?", (f"cap:seeded:form:{name}",)).fetchone():
                self.caps.seed("form", name, spec=dict(spec))
        self._upgrade_forms()
        try:
            if not self.g.db.execute("SELECT 1 FROM k_meta WHERE key = ?", (f"cap:seeded:policy:{self.DEV}",)).fetchone():
                self.caps.seed("policy", self.DEV, spec=self.dev_policy_spec())
            else:
                self.refresh_dev()
        except KernelError as e:
            self.g.log("kernel", f"dev policy not seeded or refreshed: {e}", f"policy:{self.DEV}")

    def _policy_mounts(self, name: str | None) -> list[dict[str, Any]]:
        try:
            return list(self.policy(name or self.DEFAULT)["attrs"].get("mounts") or [])
        except WorkspaceError:
            return []

    def _upgrade_forms(self) -> None:
        """The scripts made before forms, moved into one once (forms.upgrade); a later session is told what moved,
        and that the edit scripts carry their old reach until narrowed. Never stops the workspace from opening."""
        try:
            lines = forms.upgrade(self.caps, self._policy_mounts, time.time())
            if lines:
                from .. import workqueue

                with self.g.tx():
                    workqueue.put(self.g, lane="user", kind="task", priority=1.5, why="the forms upgrade",
                                  text="the scripts made before forms were moved into forms — " + " · ".join(lines)[:450]
                                  + " — an edit script still reaches what it reached before: narrow each to what it uses")
        except Exception as e:  # noqa: BLE001 — the log says what the upgrade missed; it is tried again next time
            with contextlib.suppress(Exception):
                self.g.log("kernel", f"forms upgrade not done: {type(e).__name__}: {e}", forms.FORMS_UPGRADE)

    def refresh_dev(self) -> str | None:
        """Bring the kernel's development policy to the server's configuration and newest layers:
        only while the kernel still owns its versions (a user's edit is left alone)."""
        rec = self.caps.find("policy", self.DEV)
        if rec is None or rec["author"] != "kernel" or rec["state"] != "active" or not rec["attrs"].get("version"):
            return None
        if self.caps.version(rec)["author"] != "kernel":
            return None
        _, msg = self.caps.update("policy", self.DEV, spec=self.dev_policy_spec(), actor="kernel", replace=True,
                                  note="the server's configuration or layers changed")
        return None if msg.endswith("unchanged") else msg

    def _adopt(self) -> None:
        """Records for what came before the registry, once per store, by one rule: nothing stays in
        force without a record. A legacy row is adopted as its author's record (a row the model wrote
        is the model's, so a widening one waits for the user like any other); a row that cannot be
        adopted is taken out of force and logged once. The default policy is seeded once: removed by
        the user, it stays removed."""
        from .capkinds import POLICY_FIELDS

        caps = self.caps
        if self.g.db.execute("SELECT 1 FROM k_meta WHERE key = 'cap:adopted:sandbox'").fetchone():
            return
        legacy = {r[0]: self.g.node(r[0]) for r in self.g.db.execute(
            "SELECT id FROM k_nodes WHERE type IN ('policy', 'script') ORDER BY type DESC, id")}  # scripts after policies
        with self.g.tx():
            self.g.db.execute("INSERT INTO k_meta VALUES ('cap:adopted:sandbox', ?)", (repr(time.time()),))
            old = legacy.pop(f"policy:{DEFAULT_POLICY}", None)
            spec = self.default_policy_spec()
            if old is not None:
                spec.update({k: v for k, v in old["attrs"].items() if k in POLICY_FIELDS})
                spec["description"] = old["content"] or spec["description"]
                spec["commands"] = [c for c in spec["commands"] if shutil.which(c, path=sandbox.HOST_PATH)]
                self.g.delete_node(old["id"], actor="kernel")  # the record's apply writes it again
            caps.seed("policy", DEFAULT_POLICY, spec=spec,
                      actor=old["author"] if old is not None and old["author"] == "user" else "kernel",
                      note="adopted" if old is not None else "")
            for nid in sorted(legacy, key=lambda x: (not x.startswith("policy:"), x)):
                n = legacy[nid]
                type_, name = nid.split(":", 1)
                actor = n["author"] if n["author"] in ("user", "model") else "kernel"
                try:
                    with self.g.tx():
                        if type_ == "policy":
                            spec = {k: v for k, v in n["attrs"].items() if k in POLICY_FIELDS}
                            spec["description"] = n["content"] or name
                            self.g.delete_node(nid, actor="kernel")
                            caps.add("policy", name, spec=spec, actor=actor, note="adopted")
                        elif n["state"] == "active":
                            body = self.g.get_blob(n["attrs"]["blob"]).decode()
                            self.dematerialize("script", name)
                            caps.add("script", name, spec={"interpreter": n["attrs"]["interpreter"],
                                                           "policy": n["attrs"]["policy"], "description": n["content"]},
                                     body=body, actor=actor, note="adopted")
                except KernelError as e:
                    if type_ == "policy" and self.g.get_node(nid) is not None:
                        self.g.delete_node(nid, actor="kernel")
                    elif type_ == "script":
                        self.dematerialize("script", name)
                    self.g.log("kernel", f"not adopted, taken out of force: {nid}: {e}", nid)

    # ── policies: the user's grant ───────────────────────────────────────

    def set_policy(self, name: str, *, actor: str, **attrs: Any) -> dict[str, Any]:
        """Grant or change a policy (a new version of its record). The user's version takes effect
        at once; the model's, if it widens the policy, waits for the user's approval."""
        name = _name(name, "policy")
        if self.caps.find("policy", name) is None:
            self.caps.add("policy", name, spec=attrs, actor=actor)
        else:
            self.caps.update("policy", name, spec=attrs, actor=actor)
        if attrs.get("mounts"):
            self.request_mounts()
        return self.policy(name) if self.g.get_node(f"policy:{name}") else self.caps.get("policy", name)

    def request_mounts(self) -> None:
        """Root stages what a policy picks (agents/mounts.py): now, not at the next minute."""
        from . import mounts

        p = Path(str(self.hb.path))
        if p.parent.name == "users":
            mounts.request(p.parent.parent)

    def rename(self, kind: str, name: str, new: str, *, actor: str, why: str = "",
               move: bool = True) -> tuple[str, list[str], list[str]]:
        """A capability under a new name (Registry.rename), and what refers to it moved along when `move`:
        a renamed policy's scripts run under the new name, an alias of the record points to the new one.
        (message, moved, kept): kept names what still uses the old name: what the actor may not change,
        what was not to be moved, and the policies using a renamed layer (a policy pins a layer's versions,
        which the new name does not have: the user picks there)."""
        _, msg = self.caps.rename(kind, name, new, actor=actor, why=why)
        if not self.caps.get(kind, new)["attrs"].get("version"):  # waits for the user: the old name stays in use
            move = False
        users: list[tuple[str, str, str, str]] = []
        if kind == "policy":
            users += [("script", r["attrs"]["name"], "policy", new) for r in self.caps.list("script")
                      if r["attrs"].get("version") and self.caps.version(r)["spec"].get("policy") == name]
        users += [("alias", r["attrs"]["name"], "target", f"{kind}:{new}") for r in self.caps.list("alias")
                  if r["attrs"].get("version") and self.caps.version(r)["spec"].get("target") == f"{kind}:{name}"]
        moved: list[str] = []
        kept: list[str] = []
        for k, n, key, value in users:
            if not move:
                kept.append(f"{k} {n}")
                continue
            try:
                self.caps.update(k, n, spec={key: value}, actor=actor, note=f"{kind} {name} renamed to {new}")
                moved.append(f"{k} {n}")
            except KernelError:  # the model moves only its own
                kept.append(f"{k} {n}")
        if kind == "layer":
            kept += [f"policy {p}" for p in self.policies()
                     if any(str(x).split("@", 1)[0] == name for x in self.policy(p)["attrs"].get("layers") or [])]
        if kind == "policy":
            rec = self.caps.get("policy", new)
            if rec["attrs"].get("version") and self.caps.version(rec)["spec"].get("mounts"):
                self.request_mounts()
        return msg, moved, kept

    def policy(self, name: str) -> dict[str, Any]:
        n = self.g.get_node(f"policy:{_name(name, 'policy')}")
        if n is None:
            raise WorkspaceError(f"no policy {name!r} in force; policies: {', '.join(self.policies()) or 'none'}")
        return n

    def base_policy(self) -> dict[str, Any]:
        """What a new policy starts from: the default policy as it is in force, or, if the user took it
        out of force, its definition."""
        return self.policy(DEFAULT_POLICY)["attrs"] if DEFAULT_POLICY in self.policies() else self.default_policy_spec()

    def policies(self) -> list[str]:
        return [r[0].split(":", 1)[1] for r in
                self.g.db.execute("SELECT id FROM k_nodes WHERE type = 'policy' ORDER BY id")]

    # ── scripts: the model's, freely, within a policy ────────────────────

    def put_script(self, name: str, body: str, *, actor: str, interpreter: str = "sh", description: str = "",
                   policy: str = DEFAULT_POLICY, requires: list[str] | None = None,
                   test: dict[str, Any] | None = None) -> dict[str, Any]:
        name = _name(name, "script")
        spec: dict[str, Any] = {"interpreter": interpreter, "policy": _name(policy, "policy"), "description": description}
        if requires is not None:
            spec["requires"] = requires
        if test is not None:
            spec["test"] = test
        rec = self.caps.find("script", name)
        if rec is None:
            self.caps.add("script", name, spec=spec, body=body, actor=actor)
        else:
            if rec["state"] == "retired":
                self.caps._may(rec, actor)
                self.caps.restore("script", name, actor=actor)
            self.caps.update("script", name, spec=spec, body=body, actor=actor)
        return self.script(name)

    def script(self, name: str) -> dict[str, Any]:
        n = self.g.get_node(f"script:{_name(name, 'script')}")
        if n is None or n["state"] != "active":
            raise WorkspaceError(f"no script {name!r} in force; scripts: {', '.join(self.scripts()) or 'none'}")
        return n

    def scripts(self) -> list[str]:
        return [r[0].split(":", 1)[1] for r in self.g.db.execute(
            "SELECT id FROM k_nodes WHERE type = 'script' AND state = 'active' ORDER BY id")]

    def retire_script(self, name: str, *, actor: str) -> None:
        self.caps.remove("script", _name(name, "script"), actor=actor)

    # ── jobs ─────────────────────────────────────────────────────────────

    def submit(self, name: str, args: list[str] | None = None, *, actor: str, timeout: float | None = None,
               inputs: dict[str, str] | None = None) -> str:
        self.caps.in_force("script", _name(name, "script"))
        s = self.script(name)
        pol = self.policy(s["attrs"]["policy"])
        args = [] if args is None else args
        if not isinstance(args, (list, tuple)) or not all(isinstance(a, str) for a in args):
            raise WorkspaceError("args is a list of strings")
        formed = self._formed(s["attrs"], args, inputs)
        limit = float(pol["attrs"]["timeout"])
        t = limit if timeout is None else float(timeout)
        if not 0 < t <= limit:
            raise WorkspaceError(f"timeout must be in (0, {limit:g}] s under policy {pol['id'][7:]!r}")
        used = _du(self.work) // (1 << 20)
        if used > int(pol["attrs"]["disk_mb"]):
            raise WorkspaceError(f"the workspace uses {used} MB, over the policy's {pol['attrs']['disk_mb']} MB: "
                                 "remove files first")
        jid = f"job:{secrets.token_hex(5)}"
        self.g.put_node(jid, "job", actor=actor, state="queued", content=name,
                        attrs={"script": name, "blob": s["attrs"]["blob"], "interpreter": s["attrs"]["interpreter"],
                               "policy": s["attrs"]["policy"], "args": list(args or []), "timeout": t,
                               "version": s["attrs"].get("version"), "submitted": time.time(), **formed})
        (self.base / "queue" / jid[4:]).touch()
        return jid

    def _formed(self, spec: dict[str, Any], args: list[str] | None, given: dict[str, str] | None) -> dict[str, Any]:
        """A run of a script of a form: each declared input given (a file or a folder of the workspace by its
        path, a text as it is), nothing else; what the job records of it. {} for a script without a form."""
        if not spec.get("form"):
            if given:
                raise WorkspaceError("inputs are for a script of a form; this one takes args")
            return {}
        if args:
            raise WorkspaceError(f"a {spec['form']} script takes its inputs by name (inputs), not args")
        want, given = forms.inputs_of(spec), dict(given or {})
        miss = sorted(k for k, d in want.items() if k not in given and "from" not in d)
        extra = sorted(set(given) - set(want))
        if miss or extra:
            said = "; ".join(w for w in (miss and f"missing {', '.join(miss)}", extra and f"not declared {', '.join(extra)}")
                             if w)
            takes = ", ".join(f"{k}: {d['type']}" + (" (has a default)" if "from" in d else "") for k, d in want.items())
            raise WorkspaceError(f"inputs: {said} (it takes {takes or 'none'})")
        ins = []
        for k, d in want.items():
            v = given.get(k, d.get("from"))
            if not isinstance(v, str):
                raise WorkspaceError(f"input {k} is a string")
            if d["type"] == "text":
                if len(v.encode()) > forms.MAX_TEXT_IN:
                    raise WorkspaceError(f"input {k}: a text of at most {forms.MAX_TEXT_IN} bytes")
            else:
                v = v.removeprefix("@")
                self.resolve_input(v, d["type"], spec.get("policy"))
            ins.append({"name": k, "type": d["type"], "value": v, "at": d.get("at") or f"{forms.IN}/{k}"})
        said = {k: spec[k] for k in ("stdout", "counts", "args_from") if spec.get(k)}
        return {"form": spec["form"], "inputs": ins, "outputs": dict(spec["outputs"]),
                "condition": spec.get("condition") or None, **said}

    def resolve_input(self, value: str, type_: str, policy: str | None) -> str:
        """The host path of a file or folder given as an input: a path of the workspace (relative, or under /work),
        or one under a mount of the script's policy (a folder to change only where the mount may be changed). No
        link anywhere on the way."""
        from .capkinds import mount_resolve

        v = value
        if v == forms.WORK or v.startswith(forms.WORK + "/"):
            v = v[len(forms.WORK):].lstrip("/")
        if not v.startswith("/"):
            return self.input_path(v, "dir" if type_ == "dir_rw" else type_)
        for m in self._policy_mounts(policy):
            t = m["target"].rstrip("/")
            if v != t and not v.startswith(t + "/"):
                continue
            src, ro = mount_resolve(self, m["source"])
            if type_ == "dir_rw" and (ro or not m.get("rw")):
                raise WorkspaceError(f"{value!r}: the mount at {t} is read-only, so it is no folder to change")
            host = os.path.join(src, *[p for p in v[len(t):].split("/") if p])
            base = os.path.realpath(src)
            if os.path.realpath(host) != os.path.normpath(os.path.join(base, *[p for p in v[len(t):].split("/") if p])):
                raise WorkspaceError(f"{value!r} goes through a link")
            try:
                st = os.lstat(host)
            except FileNotFoundError:
                raise WorkspaceError(f"no {value!r} under the mount at {t}") from None
            got = "dir" if stat.S_ISDIR(st.st_mode) else "file" if stat.S_ISREG(st.st_mode) else "special"
            if got != ("dir" if type_ == "dir_rw" else type_):
                raise WorkspaceError(f"{value!r} is a {got}, not a {type_}")
            return host
        raise WorkspaceError(f"{value!r} is neither a path of the workspace nor under a mount of policy {policy!r}")

    def input_path(self, rel: str, type_: str) -> str:
        """The host path of a file or a folder of the workspace given as an input: no link anywhere on the way."""
        got = self.kind(rel)
        if got != type_:
            raise WorkspaceError(f"{rel!r} is a {got}, not a {type_}")
        host = str(self.work.joinpath(*self._parts(rel)))
        if os.path.realpath(host) != os.path.realpath(self.work) + host[len(str(self.work)):]:
            raise WorkspaceError(f"{rel!r} reaches outside the workspace through a link")
        return host

    def submit_once(self, form: str, body: str, *, interpreter: str, inputs: dict[str, str] | None,
                    outputs: dict[str, str] | None, actor: str, timeout: float | None = None) -> str:
        """A one-shot of a form that is run once (forms.py): no record; the job holds its body and its result. An
        input that starts with @ is a path of the workspace (a file or a folder), any other a text."""
        if not (body or "").strip():
            raise WorkspaceError("a one-shot needs its body")
        given = {k: str(v) for k, v in (inputs or {}).items()}
        decl = {k: (self.kind(v[1:]) if v.startswith("@") else "text") for k, v in given.items()}
        pol_name = forms.form(self.caps, form)["policies"][0]
        if pol_name == "*":
            pol_name = self.DEFAULT
        spec = forms.fill(self.caps, {"form": form, "inputs": decl, "outputs": dict(outputs or {}), "policy": pol_name},
                          named=False)
        pol = self.policy(pol_name)
        interp = interpreter or "sh"
        cmds = pol["attrs"]["commands"]
        if cmds != ["*"] and interp not in cmds:
            raise WorkspaceError(f"{interp!r} is not a command of policy {pol_name!r} (its commands: {' '.join(cmds)})")
        limit = float(pol["attrs"]["timeout"])
        t = limit if timeout is None else float(timeout)
        if not 0 < t <= limit:
            raise WorkspaceError(f"timeout must be in (0, {limit:g}] s under policy {pol_name!r}")
        formed = self._formed(spec, [], given)
        sha = hashlib.sha256(f"{interp}\0{body}".encode()).hexdigest()
        jid = f"job:{secrets.token_hex(5)}"
        self.g.put_node(jid, "job", actor=actor, state="queued", content=f"{form} {sha[:8]}",
                        attrs={"script": f"{form}:{sha[:8]}", "blob": self.g.put_blob(body), "interpreter": interp,
                               "policy": pol_name, "args": [], "timeout": t, "submitted": time.time(), "once": sha,
                               **formed})
        (self.base / "queue" / jid[4:]).touch()
        return jid

    def runs_of(self, sha: str) -> list[str]:
        """The one-shot jobs with this body, oldest first."""
        return [r[0] for r in self.g.db.execute(
            "SELECT id FROM k_nodes WHERE type = 'job' AND json_extract(attrs, '$.once') = ? ORDER BY created", (sha,))]

    def submit_build(self, name: str, ver: dict[str, Any]) -> str:
        """A layer build as a job: the runner builds it and records the result on the layer's record."""
        jid = f"job:{secrets.token_hex(5)}"
        self.g.put_node(jid, "job", actor="kernel", state="queued", content=f"layer {name}",
                        attrs={"build": name, "version": ver["version"], "script": f"layer:{name}", "args": [],
                               "blob": self.g.put_blob(ver["body"]), "policy": None,
                               "timeout": float(self.policy(ver["spec"]["policy"])["attrs"]["timeout"]),
                               "submitted": time.time()})
        (self.base / "queue" / jid[4:]).touch()
        return jid

    def job(self, jid: str) -> dict[str, Any]:
        jid = jid if jid.startswith("job:") else f"job:{jid}"
        n = self.g.get_node(jid)
        if n is None or n["type"] != "job":
            raise WorkspaceError(f"no job {jid!r}")
        return n

    def jobs(self, limit: int = 20) -> list[dict[str, Any]]:
        return [self.g.node(r[0]) for r in self.g.db.execute(
            "SELECT id FROM k_nodes WHERE type = 'job' ORDER BY created DESC LIMIT ?", (limit,))]

    def cancel(self, jid: str, *, actor: str) -> dict[str, Any]:
        j = self.job(jid)
        if j["state"] == "queued":
            self.g.update_node(j["id"], actor=actor, state="cancelled", expect=j["version"])
            (self.base / "queue" / j["id"][4:]).unlink(missing_ok=True)
            self.ended(j["id"])
        elif j["state"] == "running":
            self.g.update_node(j["id"], actor=actor, attrs={"cancel": True})
        return self.job(jid)

    def output(self, j: dict[str, Any], which: str = "stdout") -> str:
        sha = j["attrs"].get(which)
        return self.g.get_blob(sha).decode(errors="replace") if sha else ""

    def awaiting(self, jid: str) -> list[dict[str, Any]]:
        """The plans that await this job (work package: plan --awaits--> job), in any state."""
        return [self.g.node(e["src"]) for e in self.g.edges(type_=work.AWAITS, dst=jid)]

    def ended(self, jid: str) -> list[str]:
        """What follows a job's end: each plan still awaiting it becomes due, its status saying how the job
        ended. Returns those plans. Never fails its caller: the job's own record stands whatever the plans do."""
        try:
            j = self.job(jid)
            state, v = j["state"], j["attrs"].get("verdict")
            said = f" — {'passed' if v['passed'] else 'failed'}: {v['condition']}" if v else ""
            due = [p["id"] for p in self.awaiting(jid) if p["state"] == work.AWAITING]
            for pid in due:
                self.g.update_node(pid, actor="kernel", state=work.DUE,
                                   attrs={"status": f"{work.DUE}: {jid} {state}{said}"[:300], "clock": self.g.clock()})
            return due
        except Exception as e:  # noqa: BLE001 — the job has ended either way; the log says what the plans missed
            with contextlib.suppress(Exception):
                self.g.log("kernel", f"the plans awaiting {jid} were not made due: {type(e).__name__}: {e}", jid)
            return []

    # ── files ────────────────────────────────────────────────────────────
    # The sandbox writes the workspace, so the host never follows a name in it: every path is walked
    # one component at a time on directory descriptors, with no symlink followed (O_NOFOLLOW), and
    # only regular files are opened (O_NONBLOCK, then fstat), so a symlink swapped in by a running
    # job, or a FIFO, cannot steer or stall a call.

    @staticmethod
    def _parts(rel: str) -> list[str]:
        rel = (rel or ".").strip()
        rel = rel[len("/work"):] if rel == "/work" or rel.startswith("/work/") else rel
        parts = [p for p in rel.split("/") if p not in ("", ".")]
        if "\x00" in rel:
            raise WorkspaceError("a workspace path cannot contain NUL")
        if any(p == ".." for p in parts):
            raise WorkspaceError(f"{rel!r} is outside the workspace (no '..')")
        return parts

    def _dir_fd(self, parts: list[str], create: bool = False) -> int:
        """A descriptor of the directory parts[...] beneath the workspace, symlinks refused."""
        fd = os.open(self.work, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            for name in parts:
                if create:
                    try:
                        os.mkdir(name, 0o755, dir_fd=fd)
                    except FileExistsError:
                        pass
                try:
                    nxt = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
                except (NotADirectoryError, OSError) as e:
                    raise WorkspaceError(f"{'/'.join(parts)!r}: {name!r} is not a directory of the workspace "
                                         f"(or is a symlink)") from e
                os.close(fd)
                fd = nxt
            return fd
        except BaseException:
            os.close(fd)
            raise

    def _open_file(self, rel: str, flags: int, mode: int = 0o644) -> int:
        parts = self._parts(rel)
        if not parts:
            raise WorkspaceError("name a file")
        d = self._dir_fd(parts[:-1], create=bool(flags & os.O_CREAT))
        try:
            fd = os.open(parts[-1], flags | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, mode, dir_fd=d)
        except OSError as e:
            raise WorkspaceError(f"{rel!r}: {e.strerror} (a symlink, a special file, or missing)") from e
        finally:
            os.close(d)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise WorkspaceError(f"{rel!r} is not a regular file")
        os.set_blocking(fd, True)
        return fd

    def ls(self, rel: str = ".") -> list[tuple[str, str, int]]:
        d = self._dir_fd(self._parts(rel))
        try:
            out = []
            with os.scandir(d) as it:
                for e in sorted(it, key=lambda e: e.name):
                    st = e.stat(follow_symlinks=False)
                    kind = _kind(st.st_mode)
                    out.append((e.name, kind, st.st_size if kind == "file" else 0))
            return out
        finally:
            os.close(d)

    def read(self, rel: str, limit: int = 200_000) -> str:
        fd = self._open_file(rel, os.O_RDONLY)
        with os.fdopen(fd, "rb") as f:
            size = os.fstat(f.fileno()).st_size
            data = f.read(limit + 1)
        text = data[:limit].decode(errors="replace")
        return text + (f"\n… (cut at {limit} bytes of {size})" if len(data) > limit else "")

    def write(self, rel: str, text: str) -> int:
        fd = self._open_file(rel, os.O_WRONLY | os.O_CREAT)
        with os.fdopen(fd, "w") as f:
            f.truncate(0)
            return f.write(text)

    def remove(self, rel: str) -> None:
        """Removes the name itself: a symlink is unlinked, never followed; a directory is removed with
        its contents (shutil.rmtree on descriptors, which follows no symlink)."""
        parts = self._parts(rel)
        if not parts:
            raise WorkspaceError("the workspace itself cannot be removed")
        d = self._dir_fd(parts[:-1])
        try:
            st = os.stat(parts[-1], dir_fd=d, follow_symlinks=False)
            if stat.S_ISDIR(st.st_mode):
                shutil.rmtree(parts[-1], dir_fd=d)
            else:
                os.unlink(parts[-1], dir_fd=d)
        except FileNotFoundError as e:
            raise WorkspaceError(f"no {rel!r} in the workspace") from e
        finally:
            os.close(d)

    def kind(self, rel: str) -> str:
        """What the name is, not following it: 'dir', 'file', 'link' or 'special' (the workspace itself is a dir)."""
        parts = self._parts(rel)
        if not parts:
            return "dir"
        d = self._dir_fd(parts[:-1])
        try:
            st = os.stat(parts[-1], dir_fd=d, follow_symlinks=False)
        except FileNotFoundError as e:
            raise WorkspaceError(f"no {rel!r} in the workspace") from e
        finally:
            os.close(d)
        return _kind(st.st_mode)

    def mkdir(self, rel: str) -> str:
        """A new folder (with the folders above it that are missing); an existing name is refused."""
        parts = self._parts(rel)
        if not parts:
            raise WorkspaceError("name a folder")
        d = self._dir_fd(parts[:-1], create=True)
        try:
            os.mkdir(parts[-1], 0o755, dir_fd=d)
        except FileExistsError as e:
            raise WorkspaceError(f"{rel!r} already exists") from e
        finally:
            os.close(d)
        return "/".join(parts)

    def move(self, src: str, dst: str) -> str:
        """Renames `src` to `dst`, both inside the workspace: a file, or a folder with what it holds; a
        symlink moves as itself, never followed. `dst` is the new path (folder/name), its missing folders
        made; a name already there is refused atomically,
        and so is a folder moved into itself. The new path is returned."""
        a, b = self._parts(src), self._parts(dst)
        if not a:
            raise WorkspaceError("the workspace itself cannot be moved")
        if not b:
            raise WorkspaceError("name the new path")
        if b[:len(a)] == a:
            raise WorkspaceError(f"{dst!r} is {src!r} itself or inside it")
        sd = self._dir_fd(a[:-1])
        try:
            try:
                os.stat(a[-1], dir_fd=sd, follow_symlinks=False)
            except FileNotFoundError as e:
                raise WorkspaceError(f"no {src!r} in the workspace") from e
            dd = self._dir_fd(b[:-1], create=True)
            try:
                try:
                    sandbox.rename_noreplace(a[-1], b[-1], sd, dd)
                except FileExistsError as e:
                    raise WorkspaceError(f"{dst!r} already exists") from e
                except OSError as e:
                    raise WorkspaceError(f"cannot move {src!r} to {dst!r}: {e.strerror}") from e
            finally:
                os.close(dd)
        finally:
            os.close(sd)
        return "/".join(b)

    def uploads(self) -> Uploads:
        """The uploads into the workspace (portal/uploads.py): their parts gather beside it, in the store's own
        folder the sandbox does not see, and the last piece moves the whole in."""
        return Uploads(self.base / "uploads")

    def taken(self, rel: str) -> bool:
        """Whether something stands at `rel`; a path that leaves the workspace is refused, never 'free'."""
        parts = self._parts(rel)
        if not parts:
            return True
        try:
            self.kind("/".join(parts))
        except WorkspaceError:
            return False
        return True

    def place(self, part: Path, rel: str) -> str:
        """Puts an uploaded part at `rel` (its missing folders made), never over a name that is there: the
        new path. The part is a file of the store's own (uploads()); what lies under the workspace is reached
        by descriptors as everywhere here, no symlink followed."""
        parts = self._parts(rel)
        if not parts:
            raise WorkspaceError("name a file")
        d = self._dir_fd(parts[:-1], create=True)
        try:
            move_across(part, d, parts[-1], sandbox.rename_noreplace)
        except FileExistsError as e:
            raise WorkspaceError(f"{rel!r} already exists") from e
        except OSError as e:
            raise WorkspaceError(f"cannot put the upload at {rel!r}: {e.strerror}") from e
        finally:
            os.close(d)
        return "/".join(parts)

    def open_file(self, rel: str) -> tuple[IO[bytes], int]:
        """A regular file of the workspace to read as bytes, and its size (a symlink or a special file is refused)."""
        f = os.fdopen(self._open_file(rel, os.O_RDONLY), "rb")
        return f, os.fstat(f.fileno()).st_size

    def move_into(self, srcs: list[str], into: str) -> list[str]:
        """Moves each of `srcs` into the folder `into` under its own name (the folder made if missing). Every
        move is checked before any is made — a source missing, a name already there, two sources with one
        name, a folder moved into itself — so a refusal leaves everything where it was. The new paths."""
        dest = self._parts(into)
        sources = [tuple(self._parts(s)) for s in srcs]
        if not sources or any(not p for p in sources):
            raise WorkspaceError("name what to move (not the workspace itself)")
        selected = set(sources)
        if any(p[:i] in selected for p in sources for i in range(1, len(p))):
            raise WorkspaceError("select a folder or its contents, not both")
        flat = [p[-1] for p in sources]
        if len(set(flat)) != len(flat):
            raise WorkspaceError("two of them have one name: move them one at a time")
        targets = ["/".join(dest + [n]) for n in flat]
        for s, t in zip(srcs, targets):
            a = self._parts(s)
            if dest[:len(a)] == a:
                raise WorkspaceError(f"{into!r} is {s!r} itself or inside it")
            self.kind(s)  # missing → refused
            try:
                self.kind(t)
            except WorkspaceError:
                continue
            raise WorkspaceError(f"{t!r} already exists")
        return [self.move(s, t) for s, t in zip(srcs, targets)]

    def zip_dir(self, rel: str, out: IO[bytes]) -> int:
        """Writes the folder `rel` (the workspace itself when empty) to `out` as a zip of what it holds, paths
        relative to it. It walks descriptors as the rest of the class does: no symlink is followed, and only
        folders and regular files are packed (a link or a special file is left out). `out` may be a pipe:
        the zip is written as a stream. The number of files packed is returned."""
        top = self._dir_fd(self._parts(rel))
        try:
            with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
                return _zip_walk(z, top, "")
        finally:
            os.close(top)

    def zip_selection(self, rels: list[str]) -> list[list[str]]:
        """Normalize archive paths and reject colliding names before a response starts."""
        parts = [self._parts(r) for r in rels]
        if any(not p for p in parts):
            raise WorkspaceError("name the entries (the workspace itself is zip_dir)")
        if len({p[-1] for p in parts}) != len(parts):
            raise WorkspaceError("two of them have one name")
        return parts

    def zip_paths(self, rels: list[str], out: IO[bytes]) -> int:
        """Writes several entries to `out` as one zip, each under its own name: a file as itself, a folder with
        what it holds (a link or a special file is left out, as in zip_dir). Two entries with one name are refused."""
        parts = self.zip_selection(rels)
        packed = 0
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for p in parts:
                d = self._dir_fd(p[:-1])
                try:
                    packed += _zip_entry(z, d, p[-1], "")
                finally:
                    os.close(d)
        return packed


def _zip_entry(z: zipfile.ZipFile, fd: int, name: str, prefix: str) -> int:
    """Packs the entry `name` of the folder `fd` as `prefix + name`: a folder with what it holds, a regular file
    as itself, anything else (a link, a special file, one gone since it was listed) left out. Files packed."""
    try:
        st = os.stat(name, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return 0
    arc = prefix + name
    if stat.S_ISDIR(st.st_mode):
        try:
            sub = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
        except OSError:
            return 0  # swapped for a link since it was listed
        try:
            z.writestr(_zip_info(arc + "/", st, folder=True), b"")
            return _zip_walk(z, sub, arc + "/")
        finally:
            os.close(sub)
    if not stat.S_ISREG(st.st_mode):
        return 0
    try:
        f = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=fd)
    except OSError:
        return 0
    with os.fdopen(f, "rb") as src:
        fst = os.fstat(src.fileno())
        if not stat.S_ISREG(fst.st_mode):
            return 0
        os.set_blocking(src.fileno(), True)
        info = _zip_info(arc, fst)
        info.file_size = fst.st_size
        with z.open(info, "w", force_zip64=fst.st_size >= zipfile.ZIP64_LIMIT) as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
    return 1


def _zip_walk(z: zipfile.ZipFile, fd: int, prefix: str) -> int:
    """Packs what the folder `fd` holds under `prefix`, in name order. Files packed."""
    with os.scandir(fd) as it:
        names = sorted(e.name for e in it)
    return sum(_zip_entry(z, fd, n, prefix) for n in names)


def _kind(mode: int) -> str:
    return ("link" if stat.S_ISLNK(mode) else "dir" if stat.S_ISDIR(mode) else "file" if stat.S_ISREG(mode)
            else "special")


def _zip_info(name: str, st: os.stat_result, folder: bool = False) -> zipfile.ZipInfo:
    """A zip entry for `name` with the file's time (a zip holds none before 1980) and mode; a folder's is
    stored, with the MS-DOS directory bit as zip readers expect."""
    info = zipfile.ZipInfo(name, time.localtime(max(st.st_mtime, 315532800))[:6])
    info.external_attr = (st.st_mode & 0xFFFF) << 16 | (0x10 if folder else 0)
    info.compress_type = zipfile.ZIP_STORED if folder else zipfile.ZIP_DEFLATED
    return info


# ── the runner ───────────────────────────────────────────────────────────


def _cap(data: bytes) -> bytes:
    if len(data) <= OUTPUT_CAP:
        return data
    half = OUTPUT_CAP // 2
    return data[:half] + f"\n… ({len(data) - OUTPUT_CAP} bytes cut) …\n".encode() + data[-half:]


class Runner:
    """Executes a store's queued jobs. Claiming is a compare-and-swap on the job's state, so two
    runners (or a runner and a restarted one) never run a job twice; a job a dead runner held is
    `lost` when its lease expires. Store access goes through `lock` (the server's call lock in the
    MCP process, a private one in the runner unit)."""

    def __init__(self, ws: Workspace, lock: threading.RLock | None = None, workers: int = 2, rid: str | None = None,
                 cgroups: bool | None = None):
        self.ws, self.lock = ws, lock or threading.RLock()
        if cgroups is None:
            cgroups = os.environ.get("RHB_CGROUPS", "1") != "0"
        # memory and cpu limits: a delegated cgroup subtree (the runner unit has Delegate=yes);
        # without one, rlimits (RLIMIT_AS for memory; no cpu share)
        self.cg = sandbox.Cgroups.prepare() if cgroups else None
        self.rid = rid or f"runner:{os.getpid()}:{secrets.token_hex(3)}"
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="rhb-job")
        self.hostetc = ws.base / "hostetc"
        if not self.hostetc.exists():
            sandbox.prepare_hostetc(self.hostetc)

    def _claim(self) -> dict[str, Any] | None:
        with self.lock:
            for marker in sorted((self.ws.base / "queue").iterdir(), key=lambda p: p.stat().st_mtime):
                jid = f"job:{marker.name}"
                j = self.ws.g.get_node(jid)
                if j is None or j["state"] != "queued":
                    marker.unlink(missing_ok=True)
                    continue
                if j["attrs"].get("build"):  # one layer build at a time per store
                    running = self.ws.g.db.execute("SELECT count(*) FROM k_nodes WHERE type = 'job' AND state = "
                                                   "'running' AND json_extract(attrs, '$.build') IS NOT NULL").fetchone()[0]
                    limit = 1
                else:
                    running = self.ws.g.db.execute("SELECT count(*) FROM k_nodes WHERE type = 'job' AND state = "
                                                   "'running' AND json_extract(attrs, '$.policy') = ?",
                                                   (j["attrs"]["policy"],)).fetchone()[0]
                    try:
                        limit = int(self.ws.policy(j["attrs"]["policy"])["attrs"].get("concurrent", 2))
                    except WorkspaceError as e:  # its policy went out of force while it waited
                        self.ws.g.update_node(jid, actor="kernel", state="failed", expect=j["version"],
                                              attrs={"error": str(e), "finished": time.time()})
                        marker.unlink(missing_ok=True)
                        continue
                if running >= limit:
                    continue
                try:
                    self.ws.g.update_node(jid, actor="kernel", state="running", expect=j["version"],
                                          attrs={"runner": self.rid, "started": time.time(),
                                                 "lease": time.time() + j["attrs"]["timeout"] + 60})
                except Conflict:
                    continue
                marker.unlink(missing_ok=True)
                return self.ws.g.node(jid)
        return None

    def reap_lost(self) -> int:
        """Running jobs whose lease ran out belong to a runner that died."""
        n = 0
        with self.lock:
            for (jid,) in self.ws.g.db.execute("SELECT id FROM k_nodes WHERE type = 'job' AND state = 'running' "
                                               "AND json_extract(attrs, '$.lease') < ?", (time.time(),)).fetchall():
                self.ws.g.update_node(jid, actor="kernel", state="lost", attrs={"finished": time.time()})
                self.ws.ended(jid)
                n += 1
        return n

    def poll(self) -> int:
        """Start every job that can start now; returns how many."""
        started = 0
        while (j := self._claim()) is not None:
            self.pool.submit(self._execute, j)
            started += 1
        return started

    def run_now(self, jid: str) -> dict[str, Any]:
        """Claim and execute one job in this thread (tests, `script test`)."""
        while True:
            j = self._claim()
            if j is None:
                break
            if j["id"] == jid:
                self._execute(j)
                break
            self.pool.submit(self._execute, j)
        with self.lock:
            return self.ws.job(jid)

    def _egress(self, key: str, pol: dict[str, Any]) -> dict[str, Any]:
        """Spec fields for a policy's egress profiles: the job's socket directory bound at
        /run/egress, the relay's port and the proxy environment. Empty without profiles."""
        if not pol.get("egress") or pol.get("network"):
            return {}
        from . import egress
        from .capkinds import egress_rules

        with self.lock:
            rules = egress_rules(self.ws.caps, pol["egress"])
        d = egress.supervisor().open(key, rules, egress.socket_root())
        return {"binds_ro": [(str(d), "/run/egress")], "env": egress.proxy_env(), "egress_port": egress.PORT}

    @staticmethod
    def _egress_done(key: str) -> dict[str, Any]:
        from . import egress

        return egress.supervisor().close(key) if egress._sup is not None else {}

    def _spec(self, j: dict[str, Any], jobdir: Path) -> sandbox.Spec:
        from .capkinds import layer_env, layer_trees, mount_resolve, resolve_command

        with self.lock:
            pol = self.ws.policy(j["attrs"]["policy"])["attrs"]
            trees = layer_trees(self.ws.caps, pol.get("layers") or []) if pol.get("layers") else []
            env = layer_env(self.ws.caps, pol.get("layers") or []) if pol.get("layers") else {}
            mounts = []
            for m in pol.get("mounts") or []:
                src, ro = mount_resolve(self.ws, m["source"])
                if m["rw"] and ro:  # offered read-only since the policy was granted
                    raise WorkspaceError(f"mount {m['source']}: now offered read-only; "
                                         "grant the policy again without rw")
                mounts.append((src, m["target"], m["rw"]))
        formed = bool(j["attrs"].get("form"))
        if formed:
            mounts = []  # a script of a form sees its declared inputs and nothing else of the user's
        ids = {}
        for src, dst, _ in mounts:
            st = os.stat(src)
            ids[dst] = [st.st_dev, st.st_ino]
        # an agent's command: the run's worktrees over the repositories of its read-write mounts (agents/branches.py)
        rw_mounts = [(src, dst) for src, dst, rw in mounts if rw]
        if agent := j["attrs"].get("agent"):
            rw_mounts, branch_ids = self._branch_views(agent, pol, rw_mounts)
            ids.update(branch_ids)
        (jobdir / "root").mkdir(parents=True, exist_ok=True)
        work_dir, ins, argv_more = str(self.ws.work), [], []
        if formed:  # its own /work: the inputs under in/, what it leaves under out/; it goes with the job
            wd = jobdir / "work"
            (wd / "in").mkdir(parents=True, exist_ok=True)
            (wd / "out").mkdir(exist_ok=True)
            work_dir = str(wd)
            for inp in j["attrs"]["inputs"]:
                inside = inp.get("at") or f"{forms.IN}/{inp['name']}"
                if inp["type"] == "text":
                    (wd / "in" / inp["name"]).write_text(inp["value"])
                    if inp["name"] == j["attrs"].get("args_from"):
                        argv_more = shlex.split(inp["value"])
                    continue
                with self.lock:
                    host = self.ws.resolve_input(inp["value"], inp["type"], j["attrs"]["policy"])
                if inside == forms.WORK:  # a folder of the user's is the run's /work, as before forms
                    work_dir = host
                    continue
                st = os.stat(host)
                ids[inside] = [st.st_dev, st.st_ino]
                (rw_mounts if inp["type"] == "dir_rw" else ins).append((host, inside))
        script = jobdir / "script"
        with self.lock:
            script.write_bytes(self.ws.g.get_blob(j["attrs"]["blob"]))
        interp = j["attrs"]["interpreter"]
        limits = sandbox.Limits(memory_mb=int(pol["memory_mb"]), cpus=float(pol["cpus"]), tmp_mb=int(pol["tmp_mb"]),
                                address_space=self.cg is None)
        leaf = str(self.cg.leaf(j["id"][4:], limits)) if self.cg is not None else None
        every = pol["commands"] == ["*"]
        paths = None if every else {c: p for c in pol["commands"] if (p := resolve_command(c, trees))}
        argv0 = f"/usr/bin/{interp}"
        if every:  # no command view: the interpreter where a layer or the host has it, by its full path
            found = resolve_command(interp, trees)
            under = next((t for t in trees if found and found.startswith(os.path.realpath(t).rstrip("/") + "/")), None)
            argv0 = (found[len(os.path.realpath(under)):] if under else found) or interp
        out = self._egress(j["id"][4:], pol)
        env = {**env, **out.get("env", {})} | ({"IN": forms.IN, "OUT": forms.OUT} if formed else {})
        return sandbox.Spec(
            argv=[argv0, "/job/script", *j["attrs"]["args"], *argv_more],
            root=str(jobdir / "root"), work=work_dir, hostetc=str(self.hostetc),
            binds_ro=[(str(script), "/job/script")] + [(src, dst) for src, dst, rw in mounts if not rw]
            + ins + out.get("binds_ro", []), egress_port=out.get("egress_port"),
            binds_rw=rw_mounts,
            layers=trees, network=bool(pol["network"]),
            ports=(None if pol.get("ports") in ("any", None) else list(pol["ports"])) if pol["network"] else None,
            timeout=float(j["attrs"]["timeout"]), commands=None if every else list(paths or {}),
            command_paths=paths, bind_ids=ids, limits=limits, cgroup=leaf, env=env,
            work_exec=bool(pol.get("exec_work")))

    # ── a run's branches (agents/branches.py) ──────────────────────────────────────────────────────────

    def _branch_views(self, agent: str, pol: dict[str, Any], rw: list[tuple[str, str]]) -> tuple[list[tuple[str, str]], dict[str, list[int]]]:
        """The command's read-write mounts with the run's worktrees substituted for their repositories; the run's
        first command makes them. A run whose branches cannot be made works in place, as before; why is kept."""
        from .branches import Branches
        from .crew import run_dir

        if not rw:
            return rw, {}
        with self.lock:
            a = self.ws.g.get_node(agent)
        run = a["attrs"].get("run") if a else None
        if not run:
            return rw, {}
        offers = pol["commands"] == ["*"] or {"sh", "git"} <= set(pol["commands"])
        return Branches(run_dir(self.ws, run), run).views(
            rw, lambda binds, ids, script, env: self._git(pol, binds, ids, script, env, run),
            "" if offers else "the policy offers no git (sh and git): the repositories are written in place")

    def end_branches(self, run: str, policy: str, outcome: str, goal: str) -> dict[str, Any] | None:
        """At a run's end: its branches committed, merged when it ended done (agents/branches.py). None when the
        run had none."""
        from .branches import BranchError, Branches
        from .crew import run_dir

        b = Branches(run_dir(self.ws, run), run)
        if not b.path.exists():
            return None
        try:
            with self.lock:
                pol = self.ws.policy(policy)["attrs"]
            launch = lambda binds, ids, script, env: self._git(pol, binds, ids, script, env, run)  # noqa: E731
        except WorkspaceError as e:
            def launch(*_: Any, why: str = str(e)) -> tuple[int, str]:
                raise BranchError(f"the run's policy is no longer in force ({why}): the branch is left as it was")
        head = next((ln.strip() for ln in goal.splitlines() if ln.strip()), "")[:72] or "agents"
        got = b.finish(outcome, f"{head}\n\nagents run {run.split(':', 1)[1]}", launch)
        return got if got["repos"] or got["why"] else None

    def _git(self, pol: dict[str, Any], binds: list[tuple[str, str]], ids: dict[str, list[int]], script: str,
             env: dict[str, str], run: str) -> tuple[int, str]:
        """A script of git commands in the sandbox: the run's policy's commands (sh and git only), layers and limits,
        no network, no /work of the workspace, these read-write binds only. A repository's config and hooks are an
        agent's to write; this is where they run, if anywhere."""
        from .branches import MARK, BranchError
        from .capkinds import layer_env, layer_trees, resolve_command

        with self.lock:
            trees = layer_trees(self.ws.caps, pol.get("layers") or []) if pol.get("layers") else []
            lenv = layer_env(self.ws.caps, pol.get("layers") or []) if pol.get("layers") else {}
        paths = {c: p for c in ("sh", "git") if (p := resolve_command(c, trees))}
        if len(paths) < 2:
            raise BranchError("sh or git is on neither the policy's layers nor the host")
        every = pol["commands"] == ["*"]
        argv0 = "/usr/bin/sh"
        if every:  # no command view: sh where a layer or the host has it, by its path inside
            under = next((t for t in trees if paths["sh"].startswith(os.path.realpath(t).rstrip("/") + "/")), None)
            argv0 = paths["sh"][len(os.path.realpath(under)):] if under else paths["sh"]
        key = f"git-{run.split(':', 1)[1]}-{secrets.token_hex(3)}"
        jobdir = self.ws.base / "jobs" / key
        (jobdir / "root").mkdir(parents=True, exist_ok=True)
        (jobdir / "work").mkdir(exist_ok=True)
        (jobdir / "script").write_text(script)
        limits = sandbox.Limits(memory_mb=int(pol["memory_mb"]), cpus=float(pol["cpus"]), tmp_mb=int(pol["tmp_mb"]),
                                address_space=self.cg is None)
        leaf = str(self.cg.leaf(key, limits)) if self.cg is not None else None
        who = f"agents run {run.split(':', 1)[1]}"
        mail = f"{self.ws.owner}@{socket.getfqdn()}"
        spec = sandbox.Spec(
            argv=[argv0, "/job/script"], root=str(jobdir / "root"), work=str(jobdir / "work"), hostetc=str(self.hostetc),
            binds_ro=[(str(jobdir / "script"), "/job/script")], binds_rw=list(binds), layers=trees, network=False,
            timeout=float(pol["timeout"]), commands=None if every else list(paths), command_paths=None if every else paths,
            bind_ids=dict(ids), limits=limits, cgroup=leaf,
            env={**lenv, "GIT_AUTHOR_NAME": who, "GIT_COMMITTER_NAME": who, "GIT_AUTHOR_EMAIL": mail,
                 "GIT_COMMITTER_EMAIL": mail, **env})
        try:
            (jobdir / "spec.json").write_text(spec.to_json())
            p = subprocess.run(sandbox.command(str(jobdir / "spec.json")), capture_output=True, stdin=subprocess.DEVNULL,
                               timeout=float(pol["timeout"]) + 60, start_new_session=True)
        except subprocess.TimeoutExpired as e:
            raise BranchError(f"git did not finish within the policy's {pol['timeout']} s") from e
        finally:
            if self.cg is not None:
                sandbox.Cgroups.remove(self.cg.base / key)
            shutil.rmtree(jobdir, ignore_errors=True)
        out = p.stdout.decode(errors="replace")
        if p.returncode != 0 and MARK not in out:  # the sandbox did not start, or the script did not get far
            raise BranchError((p.stderr.decode(errors="replace").strip().splitlines() or [f"exit {p.returncode}"])[-1][:300])
        return p.returncode, out

    def _build(self, j: dict[str, Any]) -> None:
        """A layer build: a sandbox of the layer's policy (its commands, network, ports, limits and
        timeout), root inside it, over the pinned parents; its changes become the layer's tree. The
        layer's record learns the result (built, or the build's error)."""
        from .capkinds import PIN_RE, layer_dir, layer_trees, prune_layers, resolve_command

        name, v = j["attrs"]["build"], j["attrs"]["version"]
        result: dict[str, Any] = {}
        out = ""
        try:
            with self.lock:
                ver = self.ws.caps.version(self.ws.caps.get("layer", name), v)
                pol = self.ws.policy(ver["spec"]["policy"])["attrs"]
                layer_trees(self.ws.caps, ver["spec"]["parents"])  # each pinned build is still there
                parents = [layer_dir(m.group(1), int(m.group(2))) for p in ver["spec"]["parents"]
                           for m in [PIN_RE.match(p)]]
                body = self.ws.g.get_blob(j["attrs"]["blob"]).decode()
            store = self.ws.layer_store()
            d = layer_dir(name, v)
            if (store.root / "layers" / d).exists():
                store.remove(d)
            every = pol["commands"] == ["*"]
            limits = sandbox.Limits(memory_mb=int(pol["memory_mb"]), cpus=float(pol["cpus"]), tmp_mb=int(pol["tmp_mb"]),
                                    address_space=self.cg is None)
            eg = self._egress(j["id"][4:], pol)
            _, code, out = store.build(
                d, body, parents=parents, network=bool(pol["network"]),
                ports=None if pol.get("ports") in ("any", None) else list(pol["ports"]),
                description=ver["spec"]["description"], timeout=float(pol["timeout"]), limits=limits,
                commands=None if every else {c: p for c in pol["commands"] if (p := resolve_command(c, []))},
                build_env=eg.get("env"), env=ver["spec"].get("env") or {},
                extra={k: v for k, v in eg.items() if k in ("binds_ro", "egress_port")})
            result["exit"] = code
            state = "done" if code == 0 else "failed"
        except Exception as e:  # noqa: BLE001 — a runner never dies of one job
            state, result["error"] = "failed", f"{type(e).__name__}: {e}"
        if (log := self._egress_done(j["id"][4:])):
            result["egress"] = log
        with self.lock:
            data = out.encode()
            result.update(stdout=self.ws.g.put_blob(_cap(data)), stdout_bytes=len(data), finished=time.time())
            self.ws.g.update_node(j["id"], actor="kernel", state=state, attrs=result)
            self.ws.ended(j["id"])
            rec = self.ws.caps.find("layer", name)
            if rec is not None and rec["attrs"].get("building") == j["id"]:
                if state == "done":
                    self.ws.g.update_node(rec["id"], actor="kernel", attrs={"built": v, "building": None,
                                                                            "build_error": None})
                    prune_layers(self.ws.caps, name)
                else:
                    err = result.get("error") or f"exit {result.get('exit')}: {out[-400:].strip()}"
                    self.ws.g.update_node(rec["id"], actor="kernel", attrs={"building": None, "build_error": err})

    def _execute(self, j: dict[str, Any]) -> None:
        if j["attrs"].get("build"):
            self._build(j)
            return
        jobdir = self.ws.base / "jobs" / j["id"][4:]
        jobdir.mkdir(parents=True, exist_ok=True)
        result: dict[str, Any] = {}
        try:
            spec = self._spec(j, jobdir)
            (jobdir / "spec.json").write_text(spec.to_json())
            with self.lock:
                disk_mb = int(self.ws.policy(j["attrs"]["policy"])["attrs"]["disk_mb"])
            with open(jobdir / "stdout", "wb") as out, open(jobdir / "stderr", "wb") as err:
                p = subprocess.Popen(sandbox.command(str(jobdir / "spec.json")), stdout=out, stderr=err,
                                     stdin=subprocess.DEVNULL, start_new_session=True)
                ticks = 0
                while True:
                    try:
                        code = p.wait(timeout=0.5)
                        break
                    except subprocess.TimeoutExpired:
                        ticks += 1
                        with self.lock:
                            cancel = self.ws.g.node(j["id"])["attrs"].get("cancel")
                        if cancel and not result.get("cancelled"):
                            p.send_signal(signal.SIGTERM)  # the launcher kills the namespace's pid 1
                            result["cancelled"] = True
                        if ticks % 10 == 0 and _du(self.ws.work) > disk_mb << 20 and not result.get("error"):
                            p.send_signal(signal.SIGTERM)  # the workspace is over the policy's disk
                            result["error"] = f"stopped: the workspace went over the policy's {disk_mb} MB"
            result["exit"] = code
            state = ("cancelled" if result.get("cancelled") else "failed" if result.get("error")
                     else "done" if code == 0 else "failed")
        except Exception as e:  # noqa: BLE001 — a runner never dies of one job
            state, result["error"] = "failed", f"{type(e).__name__}: {e}"
        if (log := self._egress_done(j["id"][4:])):
            result["egress"] = log
        left = None
        if j["attrs"].get("form") and state != "cancelled":
            a = j["attrs"]
            replaced = any(i.get("at") == forms.WORK for i in a.get("inputs") or [])
            so = (jobdir / "stdout").read_bytes() if (jobdir / "stdout").exists() else b""
            left = forms.collect(None if replaced else str(jobdir / "work"), a["outputs"], a.get("condition"),
                                 stdout=so, stdout_to=a.get("stdout"), counts=a.get("counts"))
            result["values"], result["verdict"] = left["values"], left["verdict"]
            result["dropped"] = left["dropped"][:20]
            if left["errors"] and state == "done":
                state, result["error"] = "failed", "the form was not filled: " + "; ".join(left["errors"][:5])
        if self.cg is not None:
            sandbox.Cgroups.remove(self.cg.base / j["id"][4:])
        for attempt in range(5):  # the result must land: a busy store is waited out, not dropped
            try:
                with self.lock:
                    for which in ("stdout", "stderr"):
                        f = jobdir / which
                        if j["attrs"].get("form") and (which == "stdout" or state == "done"):
                            continue  # a script of a form leaves its declared outputs only (a failure, its error)
                        if f.exists():
                            data = f.read_bytes()
                            if j["attrs"].get("form"):
                                data = data[-forms.STDERR_KEPT:]
                            result[which] = self.ws.g.put_blob(_cap(data))
                            result[f"{which}_bytes"] = len(data)
                    if left is not None:
                        result["files"] = {k: {"name": fn, "blob": self.ws.g.put_blob(data), "bytes": len(data)}
                                           for k, (fn, data) in left["files"].items()}
                    result["finished"] = time.time()
                    self.ws.g.update_node(j["id"], actor="kernel", state=state, attrs=result)
                    self.ws.ended(j["id"])
                break
            except KernelError:
                break  # the job moved on (reaped as lost): nothing to record
            except sqlite3.OperationalError:
                time.sleep(1 + attempt)
        shutil.rmtree(jobdir, ignore_errors=True)

    def close(self) -> None:
        self.pool.shutdown(wait=True)
