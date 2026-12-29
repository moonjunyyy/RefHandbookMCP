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
    <db>.sandbox/bells/           what the runner and a waiting call are told by (agents/bell.py)
    <db>.sandbox/queue/<id>       a marker per queued job, so a runner finds work without opening
                                  every store
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import json
import logging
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
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from portal.filecore import Files
from portal.uploads import Uploads

from .. import naming
from . import forks
from ..kernel import capabilities, capkinds  # noqa: F401 — registers the kernel's kinds
from ..kernel.graph import Conflict, Graph, KernelError
from ..kernel.packages import work
from ..store import Handbook, HandbookError
from . import capkinds as _sandbox_kinds  # noqa: F401 — registers policy, script, layer
from . import bell, cores, forms, launcher, sandbox
from .layers import LayerStore

log = logging.getLogger("refhandbook.workspace")

PKG = "sandbox"
VERSION = "1"
DEFAULT_POLICY = "default"
WORKERS = 32  # jobs a store runs at once, over all its containers: each has a thread that waits for it; how many of one container run at once is its policy's
RECENT = 30.0  # seconds a measure of the workspace stands for what a job began with
UNSEEN = 3600.0  # seconds a marker may stand for a job the store does not show yet
# The default policy's vocabulary: a coreutils-like set, a shell and Python for computation, no network.
# Only the commands installed on the host are kept.
DEFAULT_COMMANDS = (
    "sh bash cat ls head tail wc grep egrep sed awk sort uniq cut tr paste join comm fold fmt nl tac rev "
    "find xargs diff cmp date env echo printf test true false sleep timeout seq expr factor bc "
    "mkdir cp mv rm rmdir touch ln basename dirname realpath readlink stat du tee split csplit "
    "md5sum sha1sum sha256sum sha512sum base64 od hexdump tar gzip gunzip zcat xz bzip2 "
    "nproc id uname python3 jq"
).split()
# What everyone's containers get on a server with an image, unless its administrator says otherwise (deploy/templates/
# handbook.env): where packages, sources and models come from (not `web`, any host at all), and limits that let a
# build end and leave room for the others.
GIVEN_EGRESS = "arxiv conda-forge crates github huggingface mathlib-cache nodejs npm pypi python-tools rustup"
GIVEN_LIMITS = {"timeout": 3600.0, "memory_mb": 4096, "cpus": 2.0, "tmp_mb": 4096, "disk_mb": 20480, "concurrent": 2}
JOB_STATES = {"queued": ["live"], "running": ["live"], "done": ["finished"], "failed": ["finished"],
              "cancelled": ["finished"], "lost": ["finished"]}
OUTPUT_CAP = 1 << 20  # bytes of stdout / stderr kept per job (the rest is cut from the middle)
NAME_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789-_."


class WorkspaceError(HandbookError):
    """A refusal of the sandbox; of its files, `kind` says which (portal/filecore.py: BAD, MISSING, EXISTS)."""

    def __init__(self, message: str, kind: str = "bad"):
        super().__init__(message)
        self.kind = kind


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
    return LayerStore(root) if (root / "layers").is_dir() or (root / "images").is_dir() else None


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


@functools.cache
def given_scripts() -> dict[str, tuple[dict[str, Any], str]]:
    """The scripts everyone has, by name: (their record, their body). agents/scripts/scripts.toml declares them."""
    here = Path(__file__).parent / "scripts"
    out = {}
    for name, d in tomllib.loads((here / "scripts.toml").read_text(encoding="utf-8")).items():
        body = (here / d.pop("body")).read_text(encoding="utf-8")
        out[name] = (d, body)
    return out


def _walk(path: Path) -> int:
    """How many bytes are under a folder, by `du`: a process of its own, so that the walk of a million files takes no
    turn of the threads that look after the jobs. Where there is no `du`, by this one."""
    try:
        p = subprocess.run(["du", "-s", "-x", "--apparent-size", "--block-size=1", "--", str(path)],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        return int(p.stdout.split(None, 1)[0])  # it exits 1 over a file that went meanwhile, and still says the sum
    except (OSError, ValueError, IndexError):
        return _du(path)


class Size:
    """How much is under a folder, measured beside the work and never waited for: one walk at a time, however many jobs
    ask, and the next no sooner than ten times what the last one took."""

    def __init__(self, path: Path, every: float = 5.0):
        self.path, self.every = path, every
        self.value: Any = None
        self._lock = threading.Lock()
        self._begun = self._ended = float("-inf")
        self._busy = False

    def measure(self) -> Any:
        return _walk(self.path)

    @property
    def busy(self) -> bool:
        return self._busy

    def due(self) -> None:
        """The next who asks starts a measure, however short ago the last one was."""
        with self._lock:
            self._ended = float("-inf")

    @property
    def age(self) -> float:
        """Seconds since the last measure was begun: it says nothing of what was written or removed after."""
        return time.monotonic() - self._begun

    def last(self, since: float = float("-inf")) -> Any:
        """The last measure, None while there is none begun at `since` (time.monotonic()) or later: one is then begun
        at once."""
        with self._lock:
            fresh = self.value is not None and self._begun >= since
            due = time.monotonic() >= self._ended + max(self.every, 10 * (self._ended - self._begun))
            if not self._busy and (due or not fresh):
                self._busy = True
                threading.Thread(target=self._measure, name="rhb-size", daemon=True).start()
            return self.value if fresh else None

    def _measure(self) -> None:
        begun, value = time.monotonic(), self.value
        try:
            value = self.measure()
        except Exception as e:  # noqa: BLE001 — a folder that went meanwhile: the last measure stands
            log.info("%s was not measured: %s", self.path, e)
        finally:
            with self._lock:
                self.value, self._begun, self._ended, self._busy = value, begun, time.monotonic(), False


class Workspace(Files):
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
        self.work, self.bells = self.base / "work", self.base / "bells"
        self.forks = forks.Forks(self.base)  # each conversation's fork of /work (agents/forks.py)
        self.size = Size(self.work)
        self.owner, self.owner_uid = _owner(hb)
        self.on_queue = lambda: None  # sees to it that a runner is there, for a store whose runner is this process (cap_api)
        self.caps = capabilities.Registry(self.g, {"ws": self, "hb": hb})
        self._adopt()
        self._seed()

    def kick(self) -> None:
        """Something is queued: the runner looks now, not when it next would."""
        self.on_queue()
        bell.ring(self.bells / bell.RUNNER)

    def bell(self, jid: str) -> bell.Bell:
        """A bell that rings when the job ends. Hang it before the first look at the job."""
        return bell.Bell(self.bells / bell.name_for(jid))

    def layer_store(self) -> LayerStore:
        return LayerStore(self.base / "layerstore", system=system_layers(self.hb), owner=self.owner)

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
        return {"image": sandbox.HOST, "commands": [c for c in DEFAULT_COMMANDS if shutil.which(c, path=sandbox.HOST_PATH)],
                "network": False, "ports": [80, 443], "timeout": 120.0, "memory_mb": 2048, "cpus": 2.0,
                "tmp_mb": 512, "disk_mb": 2048, "concurrent": 2, "mounts": [], "layers": [],
                "description": "the default: computation, no network"}

    DEV = "dev"

    def fresh_policy_spec(self) -> dict[str, Any]:
        """The default policy while it is the kernel's: on a server with an image the development container without
        its ways out (the same tools, for what is to be worked out and reaches nothing), else a few of the host's
        commands. It is what a new policy starts from and is measured against, so what it holds a model may give a
        container of its own unasked, and a network, a folder or a larger limit it may not."""
        spec = self.dev_policy_spec()
        if spec["image"] == sandbox.HOST:
            return self.default_policy_spec()
        return {**spec, "egress": [], "description": "the default: the development container's tools, no way out"}

    @staticmethod
    def given_limits() -> dict[str, float | int]:
        """GIVEN_LIMITS as the administrator set them (RHB_SANDBOX_LIMITS: "memory_mb=8192 timeout=36000"). What
        cannot be read is said in the log and left as it was: a slip there takes no one's container away."""
        out: dict[str, float | int] = dict(GIVEN_LIMITS)
        for part in os.environ.get("RHB_SANDBOX_LIMITS", "").replace(",", " ").split():
            k, _, v = part.partition("=")
            try:
                n = type(GIVEN_LIMITS[k])(v)
                if not n > 0:
                    raise ValueError(v)
                out[k] = n
            except (KeyError, ValueError):
                log.warning("RHB_SANDBOX_LIMITS: %r is not one of %s with a number above 0", part, ", ".join(GIVEN_LIMITS))
        return out

    def dev_policy_spec(self) -> dict[str, Any]:
        """The kernel's policy for development work: what the server gives everyone. It stands on what the newest of
        the server's layers was built on, with the layers built on the same: once the server has an image, on an
        image (the one brought in last while no layer is built on one). There, its ways out are GIVEN_EGRESS, its
        limits GIVEN_LIMITS, and what is built in it runs, unless the administrator says otherwise
        (RHB_SANDBOX_EGRESS: profiles, "none" for none; RHB_SANDBOX_LIMITS; RHB_SANDBOX_DEV_EXEC=0). A folder of
        the user's is never among it: that is theirs to give. On the host's userland it grants only what those name."""
        from .capkinds import EGRESS_PROFILES

        spec = self.default_policy_spec()
        sys_layers = self.layer_store().system
        latest: dict[str, int] = {}
        built = sys_layers.list() if sys_layers else []
        if image := sys_layers.newest_image() if sys_layers else None:
            built = [x for x in built if x.base != sandbox.HOST]
        on = max(built, key=lambda x: x.created).base if built else image or sandbox.HOST
        for lay in built:
            if lay.base != on:
                continue
            base, _, n = lay.name.rpartition(".v")
            if n.isdigit():
                latest[base] = max(latest.get(base, 0), int(n))

        def current(b: str) -> bool:  # the newest build, standing on the newest builds all the way down
            return all(p.rpartition(".v")[0] in latest and p == f"{p.rpartition('.v')[0]}.v{latest[p.rpartition('.v')[0]]}"
                       and current(p.rpartition(".v")[0]) for p in sys_layers.get(f"{b}.v{latest[b]}").parents)

        good = [b for b in latest if current(b)]
        for b in sorted(set(latest) - set(good)):
            log.warning("the server's layer %s is not given to everyone: it stands on an older build of another", b)
        below = {p for b in good for p in sys_layers.get(f"{b}.v{latest[b]}").parents}
        tops = [b for b in good if f"{b}.v{latest[b]}" not in below]  # each stack once, by its top
        if sys_layers and tops and sys_layers.clash([f"{b}.v{latest[b]}" for b in tops]):
            # two of them hold one path differently: the ones that agree are given, the older first, not none at all
            agreed: list[str] = []
            for b in sorted(tops, key=lambda b: sys_layers.get(f"{b}.v{latest[b]}").created):
                if found := sys_layers.clash([f"{x}.v{latest[x]}" for x in (*agreed, b)]):
                    log.warning("the server's layer %s is not given to everyone: %s and %s both hold /%s", b, *found)
                else:
                    agreed.append(b)
            tops = agreed
        given = on != sandbox.HOST
        reach = os.environ.get("RHB_SANDBOX_EGRESS", GIVEN_EGRESS if given else "")
        names = [n for n in reach.split() if n in EGRESS_PROFILES]
        if given:
            spec.update(self.given_limits())
        spec.update(image=f"sys:{on}" if given else on, egress=names,
                    exec_work=os.environ.get("RHB_SANDBOX_DEV_EXEC", "1" if given else "") == "1",
                    layers=[f"sys:{b}@{latest[b]}" for b in sorted(tops)],
                    description="development: the server's units, and the ways out its administrator gives")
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
        self._retire_once()
        self._upgrade_forms()
        self.follow()

    def _given(self) -> str:
        """What the kernel's policies and scripts are made from, as a mark: they are worked out again only when it changes."""
        root = system_root(self.hb) if self.hb.path != ":memory:" else None
        seen = [str(p.stat().st_mtime_ns) if root and (p := root / d).is_dir() else "" for d in ("images", "layers")]
        env = [os.environ.get(k, "-") for k in ("RHB_SANDBOX_EGRESS", "RHB_SANDBOX_LIMITS", "RHB_SANDBOX_DEV_EXEC")]
        return hashlib.sha256(json.dumps([str(root), seen, env, GIVEN_EGRESS, GIVEN_LIMITS, given_scripts()]).encode()).hexdigest()[:16]

    def follow(self) -> None:
        """The development and the default policy, and the scripts everyone has (agents/scripts), made once per store
        (one the user removed stays removed), and brought to what the server gives everyone whenever that has changed, while the kernel still owns them: a
        user's edit is left alone. Also a policy whose record says it is in force and that is not there is put back."""
        mark = self._given()
        failed = f"{mark} failed {int(time.time() // 3600)}"  # what did not go is tried again in an hour, or when it changed
        gone = [r for r in self.caps.list("policy", states=("active", "deprecated"))
                if r["attrs"].get("version") and self.g.get_node(f"policy:{r['attrs']['name']}") is None]
        for rec in gone:
            try:
                self.caps.kind("policy").apply(self.caps, rec, self.caps.version(rec))
                self.g.log("kernel", f"policy {rec['attrs']['name']} was in force by its record only: put back", rec["id"])
            except KernelError as e:
                self.g.log("kernel", f"policy {rec['attrs']['name']} could not be put back: {e}", rec["id"])
        if (row := self.g.db.execute("SELECT value FROM k_meta WHERE key = 'policies:given'").fetchone()) and row[0] in (mark, failed):
            return
        told = bool(row) and row[0].startswith(f"{mark} failed")  # what does not go is said once, not every hour
        for name, spec in ((self.DEV, self.dev_policy_spec), (DEFAULT_POLICY, self.fresh_policy_spec)):
            try:
                if name == self.DEV and self.caps.seed("policy", name, spec=spec()):
                    continue
                self._refresh("policy", name, spec())
            except KernelError as e:
                mark = failed
                self.g.log("kernel", f"{name} policy not seeded or refreshed: {e}", f"policy:{name}")
        for name, (spec, body) in given_scripts().items():  # after the policies: a script stands on what one shows
            try:
                if not self.caps.seed("script", name, spec=dict(spec), body=body):
                    self._refresh("script", name, dict(spec), body)
            except KernelError as e:  # its container has not what it needs yet
                mark = failed
                if not told:
                    self.g.log("kernel", f"script {name} not given: {e}", f"script:{name}")
        with self.g.tx():
            self.g.db.execute("INSERT INTO k_meta VALUES ('policies:given', ?) ON CONFLICT(key) DO UPDATE SET"
                              " value = excluded.value", (mark,))

    def _policy_mounts(self, name: str | None) -> list[dict[str, Any]]:
        try:
            return list(self.policy(name or self.container())["attrs"].get("mounts") or [])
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

    def _retire_once(self) -> None:
        """The seeded form of what was run once and not kept, taken out of force once: that is a line of the shell."""
        mark = f"cap:retired:form:{forms.ONCE}"
        if self.g.db.execute("SELECT 1 FROM k_meta WHERE key = ?", (mark,)).fetchone():
            return
        rec = self.caps.find("form", forms.ONCE)
        with self.g.tx():
            if self.g.once(mark) and rec is not None and rec["state"] != "retired" and rec["author"] == "kernel":
                self.caps.remove("form", forms.ONCE, actor="kernel", why="what is run once is a line of the container's shell (shell)")

    def _refresh(self, kind: str, name: str, spec: dict[str, Any], body: str | None = None) -> str | None:
        """Bring one of the kernel's records to `spec` (and `body`): only while the kernel still owns its versions."""
        rec = self.caps.find(kind, name)
        if rec is None or rec["author"] != "kernel" or rec["state"] != "active" or not rec["attrs"].get("version"):
            return None
        if self.caps.version(rec)["author"] != "kernel":
            return None
        _, msg = self.caps.update(kind, name, spec=spec, body=body, actor="kernel", replace=True,
                                  note="what the server gives everyone changed")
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
            if not self.g.once("cap:adopted:sandbox"):
                return
            old = legacy.pop(f"policy:{DEFAULT_POLICY}", None)
            spec = self.fresh_policy_spec() if old is None else self.default_policy_spec()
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
            raise WorkspaceError(f"no policy {name!r} in force.{naming.offer(naming.near(name, self.policies()))} "
                                 f"policies: {', '.join(self.policies()) or 'none'}")
        return n

    def base_policy(self) -> dict[str, Any]:
        """What a new policy starts from: the default policy as it is in force, or, if the user took it
        out of force, its definition."""
        return self.policy(DEFAULT_POLICY)["attrs"] if DEFAULT_POLICY in self.policies() else self.fresh_policy_spec()

    def policies(self) -> list[str]:
        return [r[0].split(":", 1)[1] for r in
                self.g.db.execute("SELECT id FROM k_nodes WHERE type = 'policy' ORDER BY id")]

    # ── scripts: the model's, freely, within a policy ────────────────────

    def put_script(self, name: str, body: str, *, actor: str, interpreter: str = "sh", description: str = "",
                   policy: str = "", requires: list[str] | None = None,
                   test: dict[str, Any] | None = None) -> dict[str, Any]:
        name = _name(name, "script")
        spec: dict[str, Any] = {"interpreter": interpreter, "description": description}
        if policy:
            spec["policy"] = _name(policy, "policy")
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
            raise WorkspaceError(f"no script {name!r} in force.{naming.offer(naming.near(name, self.scripts()))} "
                                 f"scripts: {', '.join(self.scripts()) or 'none'}")
        return n

    def scripts(self) -> list[str]:
        return [r[0].split(":", 1)[1] for r in self.g.db.execute(
            "SELECT id FROM k_nodes WHERE type = 'script' AND state = 'active' ORDER BY id")]

    def retire_script(self, name: str, *, actor: str) -> None:
        self.caps.remove("script", _name(name, "script"), actor=actor)

    # ── jobs ─────────────────────────────────────────────────────────────

    def submit(self, name: str, args: list[str] | None = None, *, actor: str, timeout: float | None = None,
               inputs: dict[str, str] | None = None, **attrs: Any) -> str:
        self.caps.in_force("script", _name(name, "script"))
        s = self.script(name)
        pol = self.policy(s["attrs"]["policy"])
        args = [] if args is None else args
        if not isinstance(args, (list, tuple)) or not all(isinstance(a, str) for a in args):
            raise WorkspaceError("args is a list of strings")
        formed = self._formed(s["attrs"], args, inputs)
        t = self._bound(pol, timeout)
        return self._enqueue(name, actor, {
            "script": name, "blob": s["attrs"]["blob"], "interpreter": s["attrs"]["interpreter"],
            "policy": s["attrs"]["policy"], "args": list(args or []), "timeout": t, "version": s["attrs"].get("version"), **formed, **attrs})

    @staticmethod
    def _bound(pol: dict[str, Any], timeout: float | None) -> float:
        """How long a run may take: what was asked for, at most what its policy gives."""
        limit = float(pol["attrs"]["timeout"])
        if timeout is not None and not float(timeout) > 0:
            raise WorkspaceError("timeout is a number of seconds above 0")
        return limit if timeout is None else min(float(timeout), limit)

    def _enqueue(self, content: str, actor: str, attrs: dict[str, Any]) -> str:
        jid = f"job:{secrets.token_hex(5)}"
        self.g.put_node(jid, "job", actor=actor, state="queued", content=content, attrs={**attrs, "submitted": time.time()})
        (self.base / "queue" / jid[4:]).touch()
        return jid

    SHELL = "shell"  # what a job says it ran when it ran a command line

    def container(self, name: str = "") -> str:
        """The policy a command line, a path, or a script or unit that names none is under: the named one, else the
        development one, else the default."""
        if name:
            self.policy(name)
            return _name(name, "policy")
        return self.DEV if self.DEV in self.policies() else self.DEFAULT

    def submit_command(self, command: str, *, actor: str, container: str = "", cwd: str = "", timeout: float | None = None,
                       **attrs: Any) -> str:
        """A command line as a job, in the container's shell (bash where it has one): everything the container holds
        and reaches is there, nothing is declared beforehand, and no record is made. What it may do is the container's
        grant; a full workspace does not stop it, since it is in the shell that files are removed."""
        if not (command or "").strip():
            raise WorkspaceError("name the command to run")
        name = self.container(container)
        pol = self.policy(name)
        cmds = pol["attrs"]["commands"]
        from .capkinds import stack

        have = (lambda c: stack(self.caps, pol["attrs"]).command(c) is not None) if cmds == ["*"] else cmds.__contains__
        shell = next((c for c in ("bash", "sh") if have(c)), None)
        if shell is None:
            raise WorkspaceError(f"container {name!r} has no shell")
        line = command.strip().splitlines()[0]
        return self._enqueue(line[:200], actor, {
            "script": self.SHELL, "command": command.strip()[:2000], "blob": self.g.put_blob(command.rstrip() + "\n"),
            "interpreter": shell, "policy": name, "args": [], "cwd": os.path.normpath(os.path.join("/work", cwd or ".")),
            "timeout": self._bound(pol, timeout), **attrs})

    def _formed(self, spec: dict[str, Any], args: list[str] | None, given: dict[str, str] | None) -> dict[str, Any]:
        """A run of a script of a form: each declared input given (a file or a folder of the workspace by its
        path, a text as it is), nothing else; what the job records of it. {} for a script without a form."""
        if not spec.get("form"):
            if given:
                raise WorkspaceError("inputs are for a script of a form; this one takes args")
            return {}
        want, given = forms.inputs_of(spec), dict(given or {})
        if args:
            raise WorkspaceError(f"a script of a form ({spec['form']}) takes its inputs by name, not args: inputs={{"
                                 + ", ".join(f"{k!r}: <{d['type']}>" for k, d in want.items() if "from" not in d) + "}")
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

    def submit_build(self, name: str, ver: dict[str, Any]) -> str:
        """A layer build as a job: the runner builds it and records the result on the layer's record."""
        jid = f"job:{secrets.token_hex(5)}"
        self.g.put_node(jid, "job", actor="kernel", state="queued", content=f"layer {name}",
                        attrs={"build": name, "version": ver["version"], "script": f"layer:{name}", "args": [],
                               "blob": self.g.put_blob(ver["body"]), "policy": None, "under": ver["spec"]["policy"],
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
        """A job's standard output or error. A job of a form keeps no stream of its own under `stdout`: what
        stands there is what its script declared (forms: the name of the file output its standard output is
        kept as), so its output is that file's text, and none when the script declared none."""
        a = j["attrs"]
        sha = a.get(which)
        if a.get("form") and which == "stdout":
            kept = (a.get("files") or {}).get(sha) if sha else None
            sha = kept["blob"] if kept else None
        return self.g.get_blob(sha).decode(errors="replace") if sha else ""

    def so_far(self, j: dict[str, Any], which: str = "stdout", keep: int = OUTPUT_CAP) -> tuple[str, int]:
        """(the end of what a job that still runs has said, `keep` bytes at most; how many bytes it has said). A script of
        a form says nothing on the way: what it leaves is what it declared."""
        if j["state"] != "running" or j["attrs"].get("form"):
            return "", 0
        try:
            with open(self.base / "jobs" / j["id"][4:] / which, "rb") as f:
                size = f.seek(0, os.SEEK_END)
                f.seek(max(0, size - keep))
                return f.read(keep).decode(errors="replace"), size
        except OSError:  # it has only just begun, or has just ended
            return "", 0

    def awaiting(self, jid: str) -> list[dict[str, Any]]:
        """The plans that await this job (work package: plan --awaits--> job), in any state."""
        return [self.g.node(e["src"]) for e in self.g.edges(type_=work.AWAITS, dst=jid)]

    def ended(self, jid: str) -> list[str]:
        """What follows a job's end: whoever waits for it hears it, and each plan still awaiting it becomes due, its
        status saying how the job ended. Returns those plans. Never fails its caller: the job's own record stands
        whatever the plans do."""
        bell.ring_for(self.bells, jid)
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
    # The sandbox writes the workspace, so the host never follows a name in it: the file operations are the site's one
    # file core (portal/filecore.py), on descriptors, over /work — the same as a person's storage in the explorer.

    WHAT = "the workspace"
    ALIAS = "/work"
    Error = WorkspaceError

    @property
    def top(self) -> Path:
        return self.work

    def _fail(self, kind: str, message: str, path: str = "") -> Exception:
        return WorkspaceError(message, kind)

    def room(self) -> dict[str, Any]:
        """Not the filesystem's: a run is stopped at its container's disk limit (agents/usage.py)."""
        from . import usage

        return usage.disk(self, time.time())

    def uploads(self) -> Uploads:
        """The uploads into the workspace (portal/uploads.py): their parts gather beside it, in the store's own
        folder the sandbox does not see, and the last piece moves the whole in."""
        return Uploads(self.base / "uploads")

    # The trunk's own writers (the site's file view, the files tool asked by no conversation, uploads) change /work in
    # place: each open fork keeps the old version first, so that it goes on seeing its fork point (agents/forks.py).

    def write(self, rel: str, text: str) -> int:
        self.forks.preserve(rel, copy=True)
        return super().write(rel, text)

    def remove(self, rel: str) -> None:
        from . import usage

        self.forks.preserve(rel)
        super().remove(rel)
        usage.changed(self)  # what is removed counts at once (topic/disk-in-sight)

    def mkdir(self, rel: str) -> str:
        self.forks.preserve(rel)
        return super().mkdir(rel)

    def move(self, src: str, dst: str) -> str:
        self.forks.preserve(src)
        self.forks.preserve(dst)
        return super().move(src, dst)

    def place(self, part: Path, rel: str) -> str:
        self.forks.preserve(rel)
        return super().place(part, rel)

    def open_put(self, rel: str) -> Any:
        self.forks.preserve(rel, copy=True)
        return super().open_put(rel)

    def move_into(self, srcs: list[str], into: str) -> list[str]:
        for s in srcs:
            self.forks.preserve(s)
            self.forks.preserve(f"{into.rstrip('/')}/{s.rstrip('/').rsplit('/', 1)[-1]}")
        return super().move_into(srcs, into)


# ── the runner ───────────────────────────────────────────────────────────


def _cap(data: bytes) -> bytes:
    if len(data) <= OUTPUT_CAP:
        return data
    half = OUTPUT_CAP // 2
    return data[:half] + f"\n… ({len(data) - OUTPUT_CAP} bytes cut) …\n".encode() + data[-half:]


OTHERS = 600.0  # seconds after it last asked that a conversation is still counted among those a place is kept for


def asker_of(attrs: dict[str, Any]) -> str:
    """Who asked for a job: a conversation (cap_api.asker), or a run of agents. '' when it was not said."""
    return attrs.get("asker") or ""


class Runner:
    """Executes a store's queued jobs. Claiming is a compare-and-swap on the job's state, so two
    runners (or a runner and a restarted one) never run a job twice; a job a dead runner held is
    `lost` when its lease expires. Store access goes through `lock` (the server's call lock in the
    MCP process, a private one in the runner unit)."""

    def __init__(self, ws: Workspace, lock: threading.RLock | None = None, workers: int = WORKERS, rid: str | None = None,
                 cgroups: bool | None = None):
        self.ws, self.lock = ws, lock or threading.RLock()
        if cgroups is None:
            cgroups = os.environ.get("RHB_CGROUPS", "1") != "0"
        # memory and cpu limits: a delegated cgroup subtree (the runner unit has Delegate=yes);
        # without one, rlimits (RLIMIT_AS for memory; no cpu share)
        self.cg = sandbox.Cgroups.prepare(cpus=cores.machine().held) if cgroups else None
        self.rid = rid or f"runner:{os.getpid()}:{secrets.token_hex(3)}"
        self.workers = workers
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="rhb-job")
        self.askers: dict[str, float] = {}  # who asked for something, and when last (kept())
        self.held: set[str] = set()  # the jobs it runs: none is claimed that no thread is free for
        self.bell = bell.Bell(ws.bells / bell.RUNNER)  # rung when something is queued, and when a place comes free
        self._ticked = float("-inf")
        self.hostetc = ws.base / "hostetc"
        if not self.hostetc.exists():
            sandbox.prepare_hostetc(self.hostetc)

    def _claim(self) -> dict[str, Any] | None:
        if len(self.held) >= self.workers:
            return None
        with self.lock:
            best: tuple[int, dict[str, Any], Path] | None = None
            now, on = time.time(), self._running()
            waits = [(self.ws.g.get_node(f"job:{m.name}"), m) for m in (self.ws.base / "queue").iterdir()]
            # as they came, by what each says itself: the files of one message's calls are of one tick of the clock
            for j, marker in sorted(waits, key=lambda w: (w[0]["attrs"].get("submitted") or 0) if w[0] else 0):
                if j is None:  # its writer has not committed it yet (a build is queued inside its record's change)
                    if time.time() - marker.stat().st_mtime > UNSEEN:
                        marker.unlink(missing_ok=True)
                    continue
                jid = j["id"]
                if j["state"] != "queued":
                    marker.unlink(missing_ok=True)
                    continue
                asker, own = asker_of(j["attrs"]), 0
                if j["attrs"].get("build"):  # one layer build at a time per store
                    if any(build for _, _, build in on):
                        continue
                else:
                    if asker:
                        self.askers = {who: at for who, at in self.askers.items() if now - at < OTHERS} | {asker: now}
                    try:
                        limit = int(self.ws.policy(j["attrs"]["policy"])["attrs"].get("concurrent", 2))
                    except WorkspaceError as e:  # its policy went out of force while it waited
                        self.ws.g.update_node(jid, actor="kernel", state="failed", expect=j["version"],
                                              attrs={"error": str(e), "finished": time.time()})
                        marker.unlink(missing_ok=True)
                        continue
                    there = [who for policy, who, build in on if policy == j["attrs"]["policy"] and not build]
                    own = there.count(asker)
                    if len(there) >= limit or (own and asker and limit - len(there) <= self.kept(limit, asker, now)):
                        continue
                if best is None or own < best[0]:  # who has the fewest there goes first; of those, who came first
                    best = (own, j, marker)
                    if not own:
                        break
            if best is not None:
                _, j, marker = best
                jid = j["id"]
                try:
                    self.ws.g.update_node(jid, actor="kernel", state="running", expect=j["version"],
                                          attrs={"runner": self.rid, "started": time.time(),
                                                 "lease": time.time() + j["attrs"]["timeout"] + 60})
                except Conflict:  # another runner of the store has it
                    return self._claim()
                marker.unlink(missing_ok=True)
                self.held.add(jid)
                return self.ws.g.node(jid)
        return None

    def _running(self) -> list[tuple[str, str, bool]]:
        """What runs now, of the whole store: (container, who asked, is it a layer build)."""
        return [(a.get("policy") or "", asker_of(a), bool(a.get("build"))) for (raw,) in self.ws.g.db.execute(
            "SELECT attrs FROM k_nodes WHERE type = 'job' AND state = 'running'") for a in [json.loads(raw)]]

    def kept(self, limit: int, asker: str, now: float) -> int:
        """How many of a container's places are not for one who has some already: a quarter, while others ask too. So one
        conversation that sends thirty commands at once leaves the next one's `ls` a place, and one that is alone has
        them all."""
        return limit // 4 if any(who != asker and now - at < OTHERS for who, at in self.askers.items()) else 0

    def _run(self, j: dict[str, Any]) -> None:
        try:
            self._execute(j)
        finally:
            self.held.discard(j["id"])
            bell.ring(self.bell.path)

    def reap_lost(self) -> int:
        """Running jobs whose lease ran out belong to a runner that died. A queued job whose marker is gone gets
        it back: the store says what waits, the marker only where to look."""
        n = 0
        with self.lock:
            for (jid,) in self.ws.g.db.execute("SELECT id FROM k_nodes WHERE type = 'job' AND state = 'queued'").fetchall():
                marker = self.ws.base / "queue" / jid[4:]
                if not marker.exists():
                    marker.touch()
            for (jid,) in self.ws.g.db.execute("SELECT id FROM k_nodes WHERE type = 'job' AND state = 'running' "
                                               "AND json_extract(attrs, '$.lease') < ?", (time.time(),)).fetchall():
                self.ws.g.update_node(jid, actor="kernel", state="lost", attrs={"finished": time.time()})
                self.ws.ended(jid)
                n += 1
        return n

    def poll(self) -> int:
        """Start every job that can start now; returns how many."""
        started = 0
        self.forks_tick()
        while (j := self._claim()) is not None:
            self.pool.submit(self._run, j)
            started += 1
        return started

    def run_now(self, jid: str) -> dict[str, Any]:
        """Claim and execute one job in this thread (tests, `script test`)."""
        while True:
            j = self._claim()
            if j is None:
                break
            if j["id"] == jid:
                self._run(j)
                break
            self.pool.submit(self._run, j)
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

    def _mounts(self, pol: dict[str, Any]) -> list[tuple[str, str, bool]]:
        """A policy's mounts as they are now: (source on the host, target inside, may be written)."""
        from .capkinds import mount_resolve

        out = []
        for m in pol.get("mounts") or []:
            src, ro = mount_resolve(self.ws, m["source"])
            if m["rw"] and ro:  # offered read-only since the policy was granted
                raise WorkspaceError(f"mount {m['source']}: now offered read-only; "
                                     "grant the policy again without rw")
            out.append((src, m["target"], m["rw"]))
        return out

    def _spec(self, j: dict[str, Any], jobdir: Path) -> sandbox.Spec:
        from .capkinds import stack

        with self.lock:
            pol = self.ws.policy(j["attrs"]["policy"])["attrs"]
            on = stack(self.ws.caps, pol)
            mounts = self._mounts(pol)
        formed = bool(j["attrs"].get("form"))
        apart = formed or bool(j["attrs"].get("apart"))
        if apart:
            mounts = []  # a script of a form sees its declared inputs and nothing else of the user's; a run set apart, nothing
        if apart and not formed:  # nor a way out: the container's tools alone (agents/prove.py)
            pol = {**pol, "egress": [], "network": False}
        ids = {}
        for src, dst, _ in mounts:
            st = os.stat(src)
            ids[dst] = [st.st_dev, st.st_ino]
        # an agent's command: the run's worktrees over the repositories of its read-write mounts (agents/branches.py)
        rw_mounts = [(src, dst) for src, dst, rw in mounts if rw]
        over: list[tuple[str, str]] = []
        if agent := j["attrs"].get("agent"):
            rw_mounts, branch_ids, over = self._branch_views(agent, pol, rw_mounts)
            ids.update(branch_ids)
        (jobdir / "root").mkdir(parents=True, exist_ok=True)
        work_dir, ins, argv_more = str(self.ws.work), [], []
        if apart:  # its own /work, which goes with the job
            work_dir = str(jobdir / "work")
            Path(work_dir).mkdir(parents=True, exist_ok=True)
        if formed:  # the inputs under in/, what it leaves under out/
            wd = jobdir / "work"
            (wd / "in").mkdir(exist_ok=True)
            (wd / "out").mkdir(exist_ok=True)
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
        out = self._egress(j["id"][4:], pol)
        env = {**on.env, **out.get("env", {})} | ({"IN": forms.IN, "OUT": forms.OUT} if formed else {})
        fork = self._fork(j, jobdir) if not apart else {}
        return sandbox.Spec(
            argv=[self._program(on, pol, interp), "/job/script", *j["attrs"]["args"], *argv_more],
            root=str(jobdir / "root"), work=work_dir, **self._stands(on, pol["commands"]), **fork,
            # a container's root is the run's to write where what it writes may run; it goes with the job
            upper=str(jobdir / "upper") if on.base != sandbox.HOST and pol.get("exec_work") else None,
            binds_ro=[(str(script), "/job/script")] + [(src, dst) for src, dst, rw in mounts if not rw]
            + ins + out.get("binds_ro", []), egress_port=out.get("egress_port"),
            binds_rw=rw_mounts, binds_over=over,
            network=bool(pol["network"]),
            ports=(None if pol.get("ports") in ("any", None) else list(pol["ports"])) if pol["network"] else None,
            timeout=float(j["attrs"]["timeout"]), bind_ids=ids, env=env, **self._room(j["id"][4:], pol),
            cwd=j["attrs"].get("cwd") or "/work",
            work_exec=bool(pol.get("exec_work")))

    def _fork(self, j: dict[str, Any], jobdir: Path) -> dict[str, Any]:
        """Spec fields for the fork of /work a command of a conversation sees (agents/forks.py); {} for one asked by no
        conversation, an agent's (it has its branches), a layer build's, or with forks turned off."""
        a = j["attrs"]
        who = asker_of(a)
        if not forks.ON or not who or a.get("agent") or a.get("build") or a.get("form"):
            return {}
        f = self.ws.forks.begin(who, j["id"], jobdir)
        return {"work_lowers": f["lowers"], "work_upper": f["upper"], "work_workdir": f["workdir"]}

    def alive(self) -> set[str]:
        """The jobs running now, of the whole store."""
        with self.lock:
            return {r[0] for r in self.ws.g.db.execute("SELECT id FROM k_nodes WHERE type = 'job' AND state = 'running'")}

    def forks_done(self, done: dict[str, Any]) -> None:
        """What settling forks came to: the conflicts it left go to the shared lane, for the model to reconcile (U72)."""
        lines = forks.report(done)
        if not lines["tasks"]:
            return
        from .. import workqueue

        with self.lock, self.ws.g.tx():
            for text in lines["tasks"]:
                workqueue.put(self.ws.g, lane="user", kind="task", text=text, why="a fork's merge", priority=2.0)

    def forks_tick(self) -> None:
        """Idle forks closed as merged, closings that can go on: at most once a minute, never stopping the runner."""
        now = time.monotonic()
        if now - self._ticked < 60:
            return
        self._ticked = now
        try:
            self.forks_done(self.ws.forks.tick(alive=self.alive()))
        except Exception:  # noqa: BLE001 — a fork's trouble never stops the runner
            logging.getLogger(__name__).exception("forks")

    def _room(self, key: str, pol: dict[str, Any]) -> dict[str, Any]:
        """Spec fields for how much a run may use, and where it does: its limits, its cgroup, its processors. Until
        _leave(key)."""
        limits = sandbox.Limits(memory_mb=int(pol["memory_mb"]), cpus=float(pol["cpus"]), tmp_mb=int(pol["tmp_mb"]),
                                address_space=self.cg is None)
        leaf = str(self.cg.leaf(key, limits)) if self.cg is not None else None
        return {"limits": limits, "cgroup": leaf, "cpus": cores.machine().take(key, limits.cpus, lambda: cores.usage(leaf))}

    def _leave(self, key: str) -> None:
        cores.machine().give(key)
        if self.cg is not None:
            sandbox.Cgroups.remove(self.cg.base / key)

    def _stands(self, on: Any, commands: list[str]) -> dict[str, Any]:
        """Spec fields for what a sandbox stands on (capkinds.Stack) and the commands it shows of it."""
        out: dict[str, Any] = {"base": on.base, "layers": on.trees}
        if on.base == sandbox.HOST:
            out["hostetc"] = str(self.hostetc)
            if commands != ["*"]:
                found = {c: p[1] for c in commands if (p := on.command(c))}
                out.update(commands=list(found), command_paths=found)
        return out

    @staticmethod
    def _program(on: Any, pol: dict[str, Any], name: str) -> str:
        """The path a sandbox runs a command by: where the command view shows it, or where it is."""
        if pol["commands"] != ["*"]:
            return f"/usr/bin/{name}"
        found = on.command(name)
        return found[0] if found else name

    # ── a run's branches (agents/branches.py) ──────────────────────────────────────────────────────────

    def _branch_views(self, agent: str, pol: dict[str, Any], rw: list[tuple[str, str]]
                      ) -> tuple[list[tuple[str, str]], dict[str, list[int]], list[tuple[str, str]]]:
        """The command's read-write mounts with the run's worktrees in place of the repositories it took. Then what is
        shown read-only over them: the repositories it did not take. A run whose policy offers no git works in place;
        why is kept."""
        from .branches import Branches, offers_git
        from .crew import run_dir

        if not rw:
            return rw, {}, []
        with self.lock:
            a = self.ws.g.get_node(agent)
        run = a["attrs"].get("run") if a else None
        if not run:
            return rw, {}, []
        return Branches(run_dir(self.ws, run), run).views(rw, "" if offers_git(pol) else self.NO_GIT)

    NO_GIT = "the policy offers no git (sh and git): the repositories are written in place"

    def branch(self, run: str, policy: str, paths: list[str]) -> list[str]:
        """Put the repositories that hold these paths on the run's branch (agents/branches.py): what came of each."""
        from .branches import Branches, offers_git
        from .crew import run_dir

        with self.lock:
            pol = self.ws.policy(policy)["attrs"]
            rw = [(src, dst) for src, dst, rw in self._mounts(pol) if rw]
        return Branches(run_dir(self.ws, run), run).take(
            paths, rw, lambda binds, ids, script, env: self._git(pol, binds, ids, script, env, run),
            "" if offers_git(pol) else self.NO_GIT)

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
        from .capkinds import stack

        with self.lock:
            on = stack(self.ws.caps, pol)
        if on.missing(["sh", "git"]):
            raise BranchError("sh or git is in none of what the policy's sandbox stands on")
        key = f"git-{run.split(':', 1)[1]}-{secrets.token_hex(3)}"
        jobdir = self.ws.base / "jobs" / key
        (jobdir / "root").mkdir(parents=True, exist_ok=True)
        (jobdir / "work").mkdir(exist_ok=True)
        (jobdir / "script").write_text(script)
        who = f"agents run {run.split(':', 1)[1]}"
        mail = f"{self.ws.owner}@{socket.getfqdn()}"
        spec = sandbox.Spec(
            argv=[self._program(on, pol, "sh"), "/job/script"], root=str(jobdir / "root"), work=str(jobdir / "work"),
            **self._stands(on, pol["commands"] if pol["commands"] == ["*"] else ["sh", "git"]),
            binds_ro=[(str(jobdir / "script"), "/job/script")], binds_rw=list(binds), network=False,
            timeout=float(pol["timeout"]), bind_ids=dict(ids), **self._room(key, pol),
            env={**on.env, "GIT_AUTHOR_NAME": who, "GIT_COMMITTER_NAME": who, "GIT_AUTHOR_EMAIL": mail,
                 "GIT_COMMITTER_EMAIL": mail, **env})
        try:
            (jobdir / "spec.json").write_text(spec.to_json())
            p = subprocess.run(sandbox.command(str(jobdir / "spec.json")), capture_output=True, stdin=subprocess.DEVNULL,
                               timeout=float(pol["timeout"]) + 60, start_new_session=True)
        except subprocess.TimeoutExpired as e:
            raise BranchError(f"git did not finish within the policy's {pol['timeout']} s") from e
        finally:
            self._leave(key)
            shutil.rmtree(jobdir, ignore_errors=True)
        out = p.stdout.decode(errors="replace")
        if p.returncode != 0 and MARK not in out:  # the sandbox did not start, or the script did not get far
            raise BranchError((p.stderr.decode(errors="replace").strip().splitlines() or [f"exit {p.returncode}"])[-1][:300])
        return p.returncode, out

    def _build(self, j: dict[str, Any]) -> None:
        """A layer build: a sandbox of the layer's policy (its commands, network, ports, limits and
        timeout), root inside it, over the pinned parents; its changes become the layer's tree. The
        layer's record learns the result (built, or the build's error)."""
        from .capkinds import PIN_RE, Stack, layer_dir, prune_layers, stack

        name, v = j["attrs"]["build"], j["attrs"]["version"]
        result: dict[str, Any] = {}
        out = ""
        try:
            with self.lock:
                ver = self.ws.caps.version(self.ws.caps.get("layer", name), v)
                pol = self.ws.policy(ver["spec"]["policy"])["attrs"]
                image = ver["spec"].get("image") or sandbox.HOST  # what its policy stood on when it was written
                stack(self.ws.caps, {"image": image, "layers": ver["spec"]["parents"]})  # each pinned build is still there
                parents = [layer_dir(m.group(1), int(m.group(2))) for p in ver["spec"]["parents"]
                           for m in [PIN_RE.match(p)]]
                body = self.ws.g.get_blob(j["attrs"]["blob"]).decode()
            store = self.ws.layer_store()
            d = layer_dir(name, v)
            if (store.root / "layers" / d).exists():
                store.remove(d)
            room = self._room(j["id"][4:], pol)
            eg = self._egress(j["id"][4:], pol)
            _, code, out = store.build(
                d, body, base=image, parents=parents, network=bool(pol["network"]) and image == sandbox.HOST,
                ports=None if pol.get("ports") in ("any", None) else list(pol["ports"]),
                description=ver["spec"]["description"], timeout=float(pol["timeout"]), limits=room.pop("limits"),
                commands=None if image != sandbox.HOST or pol["commands"] == ["*"] else {
                    c: p[1] for c in pol["commands"] if (p := Stack(sandbox.HOST, [], {}).command(c))},
                build_env=eg.get("env"), env=ver["spec"].get("env") or {},
                extra={**room, **{k: v for k, v in eg.items() if k in ("binds_ro", "egress_port")}})
            result["exit"] = code
            state = "done" if code == 0 else "failed"
        except Exception as e:  # noqa: BLE001 — a runner never dies of one job
            state, result["error"] = "failed", f"{type(e).__name__}: {e}"
        self._leave(j["id"][4:])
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
        forked = False
        try:
            spec = self._spec(j, jobdir)
            forked = spec.work_upper is not None
            (jobdir / "spec.json").write_text(spec.to_json())
            with self.lock:
                disk_mb = int(self.ws.policy(j["attrs"]["policy"])["attrs"]["disk_mb"])
            began, room, own, peak = time.monotonic(), None, Size(jobdir), 0  # its root's upper, and its fork's
            with open(jobdir / "stdout", "wb") as out, open(jobdir / "stderr", "wb") as err:
                p = launcher.start(str(jobdir / "spec.json"), out.fileno(), err.fileno())
                while True:
                    try:
                        code = p.wait(timeout=0.5)
                        break
                    except subprocess.TimeoutExpired:
                        peak = max(peak, cores.memory(spec.cgroup) or 0)
                        with self.lock:
                            cancel = self.ws.g.node(j["id"])["attrs"].get("cancel")
                        if cancel and not result.get("cancelled"):
                            p.send_signal(signal.SIGTERM)  # the launcher kills the namespace's pid 1
                            result["cancelled"] = True
                        if room is None:  # over it already: it may not grow, and is there to be cleaned
                            if (size := self.ws.size.last(began - RECENT)) is not None:
                                room = max(disk_mb << 20, size)
                        elif (self.ws.size.last() or 0) + (own.last() or 0) > room and not result.get("error"):
                            p.send_signal(signal.SIGTERM)  # the workspace (and the run's own root) is over the policy's disk
                            result["error"] = f"stopped: the workspace went over the policy's {disk_mb} MB: remove what is done with (card sys-leavings), then run it again"
            held = self.ws.size.last()
            result |= {"exit": code, "cpu_s": cores.usage(spec.cgroup), "memory": peak or cores.memory(spec.cgroup, most=True),
                       "disk": None if held is None else [held, disk_mb << 20, round(self.ws.size.age, 1)]}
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
        self._leave(j["id"][4:])
        if forked or (jobdir / "fork-upper").exists():  # what it wrote becomes its fork's newest layer
            try:
                self.forks_done(self.ws.forks.end(asker_of(j["attrs"]), j["id"], jobdir, alive=self.alive() - {j["id"]}))
            except Exception as e:  # noqa: BLE001 — the job's own result still lands
                result.setdefault("error", f"its fork: {type(e).__name__}: {e}")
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
        with contextlib.suppress(OSError):
            sandbox.rmtree(jobdir)  # an overlay's work directory too

    def close(self) -> None:
        self.pool.shutdown(wait=True)
        self.bell.close()
