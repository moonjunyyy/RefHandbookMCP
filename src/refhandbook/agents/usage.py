"""How much the sandbox is used, as its page shows it (/sandbox/use, over GET /sandbox/api/v1/use): what /work holds
and how near it is to where a run is stopped, what each container ran these days, and what the runs of this moment take.

A folder is measured beside the page and never waited for (workspace.Size): the page gets the last measure with its time,
and asks again while a new one is on its way. What a run took is written with the run when it ends (workspace.Runner);
what it takes now is read from its cgroup, whose path is in the spec the runner left in the job's folder."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from collections import OrderedDict
from typing import Any

from portal.filecore import Storage

from . import cores, walk
from .workspace import Size, Workspace

DAYS = 7      # what "these days" are
EVERY = 60.0  # seconds a folder's measure stands before one who looks starts another
HELD = 64     # folders whose last measure is kept, over everyone
APART = 0.3   # seconds between the two readings a run's use of the processors is told by
_held: OrderedDict[tuple[str, str], Folder] = OrderedDict()
_lock = threading.Lock()


class Folder(Size):
    """A folder of a workspace, by name: what each thing in it holds and when it last changed (agents/walk.py)."""

    def __init__(self, ws: Workspace, rel: str):
        super().__init__(ws.work, every=EVERY)
        self.files, self.rel, self.at = Storage(ws.work, ro=True), rel, 0.0

    def measure(self) -> Any:
        fd = self.files._dir_fd(self.files._parts(self.rel))  # no link of the workspace's leads the walk out of it
        try:
            p = subprocess.run([sys.executable, "-S", "-E", walk.__file__, f"/proc/self/fd/{fd}"], pass_fds=(fd,),
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True)
        finally:
            os.close(fd)
        self.at = time.time()
        return json.loads(p.stdout)


def folder(ws: Workspace, rel: str = "") -> dict[str, Any]:
    """The last measure of a folder of /work: {size, files, names, more, at, busy}; only {busy} while there is none."""
    rel = "/".join(ws._parts(rel or "."))
    os.close(ws._dir_fd(ws._parts(rel or ".")))  # it is there, and a folder
    with _lock:
        f = _held.get(key := (str(ws.work), rel)) or Folder(ws, rel or ".")
        _held[key] = f
        _held.move_to_end(key)
        while len(_held) > HELD:
            _held.popitem(last=False)
    found = f.last()
    return {**(found or {}), "path": rel, "busy": f.busy, **({"at": f.at} if found else {})}


def containers(ws: Workspace, now: float) -> list[dict[str, Any]]:
    """Each container's limits, and what it ran these DAYS: how many runs, how long, with how much of the processors and
    the most memory one of them had. A run from before that was written says how long it was and no more."""
    ran = {r[0]: r[1:] for r in ws.g.db.execute(
        "WITH j AS (SELECT coalesce(json_extract(attrs, '$.policy'), json_extract(attrs, '$.under')) AS c, json_extract(attrs, '$.started') AS s,"
        " CASE state WHEN 'running' THEN ? ELSE coalesce(json_extract(attrs, '$.finished'), json_extract(attrs, '$.started')) END AS e, json_extract(attrs, '$.cpu_s') AS cpu, json_extract(attrs, '$.memory') AS m"
        " FROM k_nodes WHERE type = 'job') SELECT c, count(*), sum(e - s), sum(cpu), max(m) FROM j WHERE s >= ? GROUP BY c",
        (now, now - DAYS * 86400))}
    out = []
    for name in ws.policies():
        a = ws.policy(name)["attrs"]
        n, wall, cpu, memory = ran.get(name, (0, 0, None, None))
        out.append({"name": name, "disk_mb": a["disk_mb"], "memory_mb": a["memory_mb"], "cpus": a["cpus"], "runs": n, "wall_s": wall,
                    "cpu_s": cpu, "memory": memory})
    return sorted(out, key=lambda x: (-(x["wall_s"] or 0), x["name"]))


def running(ws: Workspace) -> list[dict[str, Any]]:
    """The runs of now, each with where its use is read (`leaf`) and what it is held to."""
    out = []
    for r in ws.g.db.execute("SELECT id FROM k_nodes WHERE type = 'job' AND state = 'running' ORDER BY created").fetchall():
        try:
            spec = json.loads((ws.base / "jobs" / r[0][4:] / "spec.json").read_text())
        except (OSError, ValueError):
            spec = {}
        j = ws.g.node(r[0])
        out.append({"job": j, "leaf": spec.get("cgroup"), "limits": {k: (spec.get("limits") or {}).get(k) for k in ("memory_mb", "cpus")}})
    return out


def taken(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What each of `runs` takes now: {cpus (how many processors' worth), cpu_s (in all), memory}. None where the server
    has no cgroups to read. It waits APART, so not under the store's lock."""
    first = [(cores.usage(r["leaf"]), time.monotonic()) for r in runs]
    if any(x[0] is not None for x in first):
        time.sleep(APART)
    out = []
    for r, (was, at) in zip(runs, first, strict=True):
        cpu = cores.usage(r["leaf"])
        out.append({"cpus": (cpu - was) / (time.monotonic() - at) if cpu is not None and was is not None else None, "cpu_s": cpu,
                    "memory": cores.memory(r["leaf"])})
    return out


def disk(ws: Workspace) -> dict[str, int]:
    """The filesystem /work is on: {total, free}."""
    d = shutil.disk_usage(ws.work)
    return {"total": d.total, "free": d.free}


def whole(ws: Workspace, now: float) -> dict[str, Any]:
    return {"work": folder(ws), "disk": disk(ws), "containers": containers(ws, now), "days": DAYS}
