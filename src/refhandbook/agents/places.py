"""The places the user's files page shows of the sandbox (/agents/files; docs/files.md §4): the workspace (/work), and
every directory of theirs a policy of theirs mounts, under the path the sandbox sees it at (/Workspace, /Vault).

A mounted directory is reached as the sandbox reaches it: root's staged, idmapped mount of it (agents/mounts.py), so
what the page writes is the user's own, or a project's. It may be written here when some policy mounts it `rw` and the
administrator offers it so; otherwise it is listed and downloaded only. Its operations are the site's one file core
(portal/filecore.py), a deletion going to its .trash, as in the files app.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from portal import filecore

from ..kernel.capabilities import CapError
from . import mounts
from .capkinds import mount_check, mount_resolve, mount_shared
from .workspace import Workspace, WorkspaceError

WORK = "work"  # the workspace's own id
PLACE_ID = re.compile(r"^[0-9a-f]{16,64}$")  # a mounted directory's: the digest of its path (mounts.key)


class Mounted(filecore.Storage):
    """A directory a policy mounts, as the service reaches it; `alias` is the path the sandbox sees it at."""

    Error = WorkspaceError

    def __init__(self, root: Path, alias: str, ro: bool, shared: bool):
        super().__init__(root, ro, shared)
        self.ALIAS = self.WHAT = alias

    def _fail(self, kind: str, message: str, path: str = "") -> Exception:
        return WorkspaceError(message, kind)


def listed(ws: Workspace) -> list[dict[str, Any]]:
    """Every place, the workspace first, then the mounted directories by the path the sandbox sees them at: {id, name,
    targets, source, ro, shared, policies, status (ok | pending | error), reason}."""
    out = [{"id": WORK, "name": ws.ALIAS, "targets": [ws.ALIAS], "source": "", "ro": False, "shared": False,
            "policies": ws.policies(), "status": "ok", "reason": ""}]
    by: dict[str, dict[str, Any]] = {}
    for name in ws.policies():
        for m in ws.policy(name)["attrs"].get("mounts") or []:
            try:
                host, status, reason = mount_check(ws, m["source"]), "ok", ""
            except CapError as e:  # not offered any more, or not there: said, under the source as it was written
                host, status, reason = m["source"], "error", str(e)
            p = by.setdefault(host, {"id": mounts.key(host), "name": "", "targets": [], "source": host, "ro": True,
                                     "shared": False, "policies": [], "status": status, "reason": reason})
            if m["target"] not in p["targets"]:
                p["targets"].append(m["target"])
            p["policies"].append(name)
            if status == "ok":
                p["ro"] = p["ro"] and not m.get("rw")
    for host, p in by.items():
        p["name"] = p["targets"][0]
        if p["status"] != "ok":
            continue
        try:
            _, offered_ro = mount_resolve(ws, host)
            p["ro"], p["shared"] = p["ro"] or offered_ro, mount_shared(ws, host)
        except CapError as e:  # root has not staged it (yet): waiting, or why not
            stage = mounts.stage_root()
            said = mounts.status_of(stage, ws.owner).get(host) if stage is not None else None
            p["status"], p["reason"] = ("error", str(said)) if said and said != "ok" else ("pending", str(e))
    return out + sorted(by.values(), key=lambda p: p["name"])


def place(ws: Workspace, pid: str) -> filecore.Files:
    """The place of that id: the workspace, or a mounted directory that is ready."""
    if pid == WORK:
        return ws
    p = next((x for x in listed(ws) if x["id"] == pid), None) if PLACE_ID.match(pid) else None
    if p is None:
        raise WorkspaceError(f"no place {pid!r}: a policy mounts what the files page shows", filecore.MISSING)
    if p["status"] != "ok":
        raise WorkspaceError(f"{p['name']}: {p['reason']}")
    return Mounted(Path(mount_resolve(ws, p["source"])[0]), p["name"], p["ro"], p["shared"])
