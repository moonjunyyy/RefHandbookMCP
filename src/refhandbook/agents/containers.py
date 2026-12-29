"""The sandbox's JSON API (/sandbox/api/v1; docs/agents.md §9): the user's containers, what they stand on, what they
stack, and what ran in them. The pages are the site's pages app's (/sandbox…, apps/refhandbook/src/sandbox.ts).

A container is a policy that stands on an image, and a unit (기능 단위) a layer built on one: the same capability records
(agents/capkinds.py), said by what they are. A policy or a layer from before the server had an image stands on the host's
userland and is not a container: it is in `moving`, where nothing new comes, until it is moved onto an image or removed.

It is the user's channel, as the approvals are (agents/approvals.py): the same sign-in (`who`, a `fresh` route), the same
write header and origin, and what is written is written as `user`.

    GET    containers             {containers, moving: {containers, units}, offered, disk}: each in a line, what a new one is
                                  made of, how near /work is to its limit
    GET    containers/{name}      one in full: its fields, its mounts and where each stands, what runs in it
    PUT    containers/{name}      {description, image, egress, exec_work, units, mounts, limits}: set it; what is not named stays
    GET    images                 the images, what stands on each
    GET    units                  the units, by the image each stands on
    GET    units/{name}           one in full: what it holds, its script, its builds and what stacks each
    PUT    units/{name}           {container, needs, description, env, script, note}: a new version, built at once
    POST   units/{name}/share     an administrator's: the unit, with what it needs, becomes the server's and everyone's
    GET    sizes                  {images: {name: bytes}, units: {name@build: bytes}}: measured apart, a tree being large
    GET    use                    how much of the sandbox is used (agents/usage.py): /work by folder, the containers, now
    GET    use/disk               how near /work is to where runs are stopped: {size, limit, full, container, by, at, busy}
    GET    use/folder?path=       one folder of /work by name, as last measured; `busy` while a new measure is on its way
    GET    use/now                the runs of this moment and what each takes
    GET    jobs?limit=            the last jobs · GET jobs/{id}: one in full, with its output · POST jobs/{id}/cancel
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import anyio
from starlette.requests import Request

from portal.api import ApiError, bad, body, endpoint, missing, unauthorized
from portal.i18n import t

from ..store import Handbook, HandbookError
from . import images, places, usage
from .approvals import SHOWN, _actions, _line, _used_by
from .capkinds import SYS, layer_dir, mount_roots, share_unit
from .layers import LayerError, LayerStore, split_build
from .sandbox import HOST
from .workspace import Workspace, _du

PREFIX = "/sandbox/api/v1"
LIMITS = {"timeout": float, "memory_mb": int, "cpus": float, "disk_mb": int, "tmp_mb": int, "concurrent": int}
HOLDS_SHOWN = 40  # paths of what a unit holds, at most
log = logging.getLogger("refhandbook.agents.containers")
_sizes: dict[str, int] = {}  # a tree's path → its bytes: an image or a build never changes under its name


# ── reading ──────────────────────────────────────────────────────────────

def container_line(ws: Workspace, name: str) -> dict[str, Any]:
    a, rec = ws.policy(name)["attrs"], ws.caps.find("policy", name)
    image = a.get("image") or HOST
    line = {"name": name, "description": ws.policy(name)["content"] or "", "image": image, "egress": a.get("egress") or [],
            "exec_work": bool(a.get("exec_work")), "units": a.get("layers") or [], "mounts": a.get("mounts") or [],
            **{k: a.get(k) for k in LIMITS}, "record": _line(ws, rec) if rec else None}
    if image == HOST:  # what it takes of the host, which it leaves behind when it is moved
        line["host"] = {"commands": a["commands"], "network": bool(a["network"]), "ports": a.get("ports") or "any"}
    return line


def _builds(store: LayerStore | None, name: str) -> list[dict[str, Any]]:
    """The builds of a layer that are there, the newest first: {build, image, created, needs, network}."""
    out = []
    for x in store.list() if store else []:
        if (of := split_build(x.name)) and of[0] == name:
            out.append({"build": of[1], "image": x.base, "created": x.created, "needs": x.parents})
    return sorted(out, key=lambda b: -b["build"])


def units(ws: Workspace) -> list[dict[str, Any]]:
    """Every layer in use, the user's and the server's: {name, image (of the build a container would take, else of the
    version that is being built), build, state (built | building | failed | gone), job, error, description, needs, record}."""
    store, out = ws.layer_store(), []
    for rec in ws.caps.list("layer"):
        a = rec["attrs"]
        if not a.get("version"):
            continue
        spec, built = ws.caps.version(rec)["spec"], a.get("built")
        try:
            image = store.get(layer_dir(a["name"], built)).base if built else spec.get("image") or HOST
        except LayerError:
            image, built = spec.get("image") or HOST, None
        state = "building" if a.get("building") else "failed" if a.get("build_error") else "built" if built else "gone"
        # a version on an image whose build is not there yet, over an older build on the host: it is on its way
        out.append({"name": a["name"], "image": image, "to": spec.get("image") or HOST, "build": built, "state": state,
                    "job": a.get("building"), "error": a.get("build_error") or "", "description": rec["content"] or "",
                    "needs": spec.get("parents") or [], "env": spec.get("env") or {}, "server": False, "record": _line(ws, rec)})
    system = store.system
    for name in sorted({of[0] for x in system.list() if (of := split_build(x.name))}) if system else []:
        newest = _builds(system, name)[0]
        lay = system.get(f"{name}.v{newest['build']}")
        out.append({"name": SYS + name, "image": HOST if lay.base == HOST else SYS + lay.base, "to": HOST if lay.base == HOST else SYS + lay.base,
                    "build": newest["build"], "state": "built", "job": None, "error": "", "description": lay.description,
                    "needs": [SYS + p.replace(".v", "@") for p in lay.parents], "env": lay.env, "server": True, "record": None})
    return out


def _on_image(u: dict[str, Any]) -> bool:
    return u["image"] != HOST or u["to"] != HOST


def _stacked_by(ws: Workspace) -> dict[str, list[dict[str, Any]]]:
    """For each unit's name, the containers that stack it and at which build."""
    out: dict[str, list[dict[str, Any]]] = {}
    for p in ws.policies():
        for pin in ws.policy(p)["attrs"].get("layers") or []:
            name, _, build = pin.partition("@")
            out.setdefault(name, []).append({"container": p, "build": int(build) if build else None})
    return out


def _offered(ws: Workspace) -> dict[str, Any]:
    """What a container's form offers by name: the images, the units on each, the ways out, the directories to mount from."""
    store = ws.layer_store()
    out = {"images": store.images(), "image": store.newest_image(),
           "units": [{k: u[k] for k in ("name", "image", "build", "description", "needs")} for u in units(ws)
                     if u["build"] and u["image"] != HOST],
           "egress": [{"name": r["attrs"]["name"], "description": r["content"] or ""} for r in ws.caps.list("egress", states=("active",))]}
    try:
        return {**out, "roots": [{"path": r.host, "ro": r.ro, "name": r.name} for r in mount_roots(ws)], "error": ""}
    except HandbookError as e:
        log.warning("mount settings: %s", e)
        return {**out, "roots": [], "error": t("마운트 설정에 문제가 있습니다(관리자에게 알려 주세요)")}


def container(ws: Workspace, name: str) -> dict[str, Any]:
    if name not in ws.policies():
        raise missing(t("그런 컨테이너가 없습니다: {name}", name=name))
    stand = {p["source"]: p for p in places.listed(ws)}
    line = container_line(ws, name)
    for mount in line["mounts"]:
        p = next((x for x in stand.values() if name in x["policies"] and mount["target"] in x["targets"]), None)
        mount |= {"place": p["id"], "status": p["status"], "reason": p["reason"]} if p else {}
    rec = ws.caps.find("policy", name)
    return {**line, "used_by": _used_by(ws, "policy", name), "actions": _actions(ws, rec) if rec else [], "offered": _offered(ws)}


def unit(ws: Workspace, name: str) -> dict[str, Any]:
    """A unit in full: beside its line, what its build holds over what is beneath it, its script, and its builds."""
    u = next((x for x in units(ws) if x["name"] == name), None)
    if u is None:
        raise missing(t("그런 기능 단위가 없습니다: {name}", name=name))
    store, plain = ws.layer_store(), name.removeprefix(SYS)
    at = store.system if u["server"] else store
    by = _stacked_by(ws).get(name, [])
    builds = [{**b, "containers": [x["container"] for x in by if x["build"] == b["build"]]} for b in _builds(at, plain)]
    holds: list[dict[str, str]] = []
    if u["build"]:
        d = (SYS if u["server"] else "") + layer_dir(plain, u["build"])
        below = [str(store.tree(x)) for x in store.resolve([d])[1][1:]] + ([store.base_path(u["image"])] if u["image"] != HOST else [])
        for path, how in images.holds(str(store.tree(d)), below):
            holds.append({"path": "/" + path, "how": how})
            if len(holds) > HOLDS_SHOWN:
                break
    rec = None if u["server"] else ws.caps.find("layer", name)
    ver = ws.caps.version(rec) if rec else None
    return {**u, "builds": builds, "holds": holds[:HOLDS_SHOWN], "more": len(holds) > HOLDS_SHOWN,
            "container": ver["spec"].get("policy") if ver else None, "script": (ver["body"] or "")[:SHOWN] if ver else "",
            "containers": by, "used_by": _used_by(ws, "layer", name) if rec else [], "actions": _actions(ws, rec) if rec else [],
            "offered": {"containers": [p for p in ws.policies() if (ws.policy(p)["attrs"].get("image") or HOST) != HOST], **_offered(ws)}}


def shared_as(ws: Workspace, u: dict[str, Any]) -> str:
    """The name the build in use of a user's unit has among the server's ('' when it is not there)."""
    store = ws.layer_store()
    if u["server"] or not u["build"] or store.system is None:
        return ""
    at = store.given()(d := layer_dir(u["name"], u["build"]))
    return "@".join(at.rsplit(".v", 1)) if at != d else ""


def listed_images(ws: Workspace) -> list[dict[str, Any]]:
    store, all_units = ws.layer_store(), units(ws)
    out = []
    for name in store.images():
        im = store.image(name)
        out.append({"name": name, "description": im.description, "created": im.created, "sha256": im.sha256,
                    "current": name == store.newest_image(),
                    "containers": [p for p in ws.policies() if ws.policy(p)["attrs"].get("image") == name],
                    "units": [u["name"] for u in all_units if u["image"] == name]})
    return sorted(out, key=lambda x: x["created"], reverse=True)


def trees(ws: Workspace) -> tuple[dict[str, str], dict[str, str]]:
    """Where each image and each build of a unit is, to be measured outside the store's lock."""
    store = ws.layer_store()
    builds = {f"{of[0]}@{of[1]}": str(store.tree(x.name)) for x in store.list() if (of := split_build(x.name))}
    if store.system:
        builds |= {f"{SYS}{of[0]}@{of[1]}": str(store.system.tree(x.name)) for x in store.system.list() if (of := split_build(x.name))}
    return {name: store.base_path(name) for name in store.images()}, builds


def measured(paths: dict[str, str]) -> dict[str, int]:
    for p in paths.values():
        if p not in _sizes:
            _sizes[p] = _du(Path(p))
    return {k: _sizes[p] for k, p in paths.items()}


# ── a request's fields ───────────────────────────────────────────────────

def _number(value: Any, name: str, as_: type) -> int | float:
    """A number as a person writes it: 120, "120.0" or "1,024" (a whole number where one is needed)."""
    try:
        v = float(str(value).strip().replace(",", ""))
    except ValueError as e:
        raise bad(t("{label}: 숫자로 적어 주세요 ({text})", label=name, text=repr(value))) from e
    if as_ is int and not v.is_integer():
        raise bad(t("{label}: 정수로 적어 주세요 ({text})", label=name, text=repr(value)))
    return int(v) if v.is_integer() else v


def _names(d: dict[str, Any], key: str) -> list[str]:
    v = d[key].split() if isinstance(d[key], str) else d[key]
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        raise bad(f"{key}: a list of names")
    return v


def container_of(d: dict[str, Any]) -> dict[str, Any]:
    """A policy's fields from a container's: only the ones the request names (the rest stay as they are)."""
    out: dict[str, Any] = {}
    for key, field in (("units", "layers"), ("egress", "egress")):
        if key in d:
            out[field] = _names(d, key)
    if "exec_work" in d:
        if not isinstance(d["exec_work"], bool):
            raise bad("exec_work: true or false")
        out["exec_work"] = d["exec_work"]
    if "description" in d:
        out["description"] = str(d["description"]).strip()
    if d.get("image"):
        out["image"] = str(d["image"])
        if out["image"] != HOST:
            out["network"] = False  # moved off the host, it leaves the host's network
    if "mounts" in d:
        if not isinstance(d["mounts"], list):
            raise bad("mounts: a list of {source, target, rw}")
        out["mounts"] = [{"source": str(m.get("source", "")).strip(), "target": str(m.get("target", "")).strip(), "rw": m.get("rw") is True}
                         for m in d["mounts"] if isinstance(m, dict) and (m.get("source") or m.get("target"))]
        for m in out["mounts"]:
            if not m["source"] or not m["target"]:
                raise bad(t("마운트: 원본 경로와 샌드박스 안의 경로를 모두 적어 주세요"))
    for k, as_ in LIMITS.items():
        if d.get(k) not in (None, ""):
            out[k] = _number(d[k], k, as_)
    return out


def set_unit(ws: Workspace, name: str, d: dict[str, Any]) -> str:
    """A unit made, or built again: its container, what it needs, its environment, its script."""
    spec: dict[str, Any] = {"policy": str(d.get("container") or ""), "parents": _names(d, "needs") if "needs" in d else [],
                            "description": str(d.get("description") or "").strip()}
    env = d.get("env") or {}
    if isinstance(env, str):  # NAME=value, a line each
        lines = [x.strip() for x in env.splitlines() if x.strip()]
        if any("=" not in x for x in lines):
            raise bad(t("환경: 한 줄에 이름=값 하나씩 적어 주세요"))
        env = dict(x.split("=", 1) for x in lines)
    spec["env"] = env
    script, note = str(d.get("script") or ""), str(d.get("note") or "").strip()
    rec = ws.caps.find("layer", name)
    if rec is not None and rec["state"] == "retired":
        raise HandbookError(t("{name} 은(는) 은퇴한 이름입니다. 다른 이름을 쓰거나, 기록에서 먼저 복원해 주세요.", name=name))
    if rec is None:
        ws.caps.add("layer", name, spec=spec, body=script, actor="user", note=note)
    else:
        ws.caps.update("layer", name, spec=spec, body=script, actor="user", note=note, replace=True)
    return t("{name}: 짓기 시작했습니다.", name=name)


# ── the jobs ─────────────────────────────────────────────────────────────

def job_line(j: dict[str, Any]) -> dict[str, Any]:
    a = j["attrs"]
    return {"id": j["id"], "state": j["state"], "script": a.get("script"), "command": a.get("command"), "unit": a.get("build"),
            "args": a.get("args") or [], "exit": a.get("exit"),
            "container": a.get("policy") or a.get("under"), "author": j["author"], "submitted": a.get("submitted") or j.get("created"),
            "started": a.get("started"), "ended": a.get("finished"), "verdict": a.get("verdict"),
            "cpu_s": a.get("cpu_s"), "memory": a.get("memory")}


def job_full(ws: Workspace, jid: str) -> dict[str, Any]:
    try:
        j = ws.job(jid)
    except HandbookError as e:
        raise missing(t("그런 작업이 없습니다")) from e
    a, name = j["attrs"], str(j["attrs"].get("script") or "")
    out = {w: ws.output(j, w) for w in ("stdout", "stderr")}
    return {**job_line(j), "interpreter": a.get("interpreter"), "timeout": a.get("timeout"), "form": a.get("form"), "cwd": a.get("cwd"),
            "values": a.get("values"), "why": a.get("error") or a.get("reason") or "",
            # the record it ran, when it is one (a command line and a build have none of a script's name)
            "record": {"kind": "script", "name": name} if ws.caps.find("script", name) else None,
            "awaited_by": [{"id": p["id"], "text": p["content"], "state": p["state"]} for p in ws.awaiting(j["id"])],
            **{w: x[-SHOWN:] for w, x in out.items()}, "cut": {w: max(0, len(x) - SHOWN) for w, x in out.items()},
            "now": time.time()}


def install(m: Any, *, stores: Callable[[str], Handbook], who: Callable[[Request], str | None], public_url: str, lock: Any,
            is_admin: Callable[[str], bool] = lambda _: False) -> None:
    """Register the API's routes on the MCP server `m` (remote.build)."""
    from urllib.parse import urlparse

    api = endpoint(origin="{0.scheme}://{0.netloc}".format(urlparse(public_url)), user_errors=(HandbookError, LayerError))

    def route(path: str, methods: list[str]) -> Callable[..., Any]:
        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            m.custom_route(PREFIX + path, methods=methods)(api(fn))
            return fn
        return deco

    async def on(request: Request, fn: Callable[[Workspace], Any]) -> Any:
        """Runs `fn` on the signed-in user's store, under the store's lock."""
        uid = who(request)
        if uid is None:
            raise unauthorized()

        def run() -> Any:
            with lock:
                return fn(Workspace(stores(uid)))
        return await anyio.to_thread.run_sync(run)

    @route("/containers", ["GET"])
    async def containers(request: Request) -> Any:
        def get(ws: Workspace) -> Any:
            lines = [container_line(ws, n) for n in ws.policies()]
            waiting = [{"kind": r["attrs"]["kind"], "name": r["attrs"]["name"]} for r in ws.caps.list()
                       if r["attrs"]["kind"] in ("policy", "layer", "egress") and r["attrs"].get("pending")]
            base = ws.base_policy()
            return {"containers": [x for x in lines if x["image"] != HOST],
                    "moving": {"containers": [x for x in lines if x["image"] == HOST], "units": [u for u in units(ws) if not _on_image(u)]},
                    "disk": usage.disk(ws, time.time()), "waiting": waiting, "base": {k: base.get(k) for k in LIMITS}, "offered": _offered(ws)}
        return await on(request, get)

    @route("/containers/{name}", ["GET"])
    async def container_get(request: Request) -> Any:
        return await on(request, lambda ws: container(ws, request.path_params["name"]))

    @route("/containers/{name}", ["PUT"])
    async def container_set(request: Request) -> Any:
        name, changes = request.path_params["name"], container_of(await body(request))

        def act(ws: Workspace) -> Any:
            ws.set_policy(name, actor="user", **changes)
            return {**container_line(ws, name), "said": t("컨테이너 {name} 저장", name=name)}
        return await on(request, act)

    @route("/images", ["GET"])
    async def images_get(request: Request) -> Any:
        return await on(request, lambda ws: {"images": listed_images(ws)})

    @route("/units", ["GET"])
    async def units_get(request: Request) -> Any:
        def get(ws: Workspace) -> Any:
            by = _stacked_by(ws)
            return {"units": [{**u, "containers": by.get(u["name"], [])} for u in units(ws) if _on_image(u)],
                    "images": ws.layer_store().images(), "moving": sum(1 for u in units(ws) if not _on_image(u))}
        return await on(request, get)

    @route("/units/{name}", ["GET"])
    async def unit_get(request: Request) -> Any:
        admin = is_admin(who(request) or "")

        def get(ws: Workspace) -> Any:
            u = unit(ws, request.path_params["name"])
            # shared: the server's build that this one is; to_share: whether this person may make it so
            shared = shared_as(ws, u)
            return {**u, "shared": shared, "to_share": admin and not u["server"] and bool(u["build"]) and u["image"].startswith(SYS) and not shared}
        return await on(request, get)

    @route("/units/{name}/share", ["POST"])
    async def unit_share(request: Request) -> Any:
        name = request.path_params["name"]
        if (uid := who(request)) is not None and not is_admin(uid):
            raise ApiError(403, "forbidden", t("관리자만 할 수 있습니다"))
        bring = await on(request, lambda ws: share_unit(ws, name))
        at = await anyio.to_thread.run_sync(bring)  # without the lock: a large unit has many files
        return {"said": t("{name}: 이제 모든 사용자의 개발 컨테이너에 있습니다.", name=at)}

    @route("/units/{name}", ["PUT"])
    async def unit_set(request: Request) -> Any:
        d, name = await body(request), request.path_params["name"]
        return await on(request, lambda ws: {"said": set_unit(ws, name, d)})

    @route("/sizes", ["GET"])
    async def sizes(request: Request) -> Any:
        ims, builds = await on(request, trees)
        return await anyio.to_thread.run_sync(lambda: {"images": measured(ims), "units": measured(builds)})

    @route("/use", ["GET"])
    async def use(request: Request) -> Any:
        return await on(request, lambda ws: usage.whole(ws, time.time()))

    @route("/use/disk", ["GET"])
    async def use_disk(request: Request) -> Any:
        return await on(request, lambda ws: usage.disk(ws, time.time()))

    @route("/use/folder", ["GET"])
    async def use_folder(request: Request) -> Any:
        return await on(request, lambda ws: usage.folder(ws, request.query_params.get("path", "")))

    @route("/use/now", ["GET"])
    async def use_now(request: Request) -> Any:
        runs = await on(request, usage.running)
        took = await anyio.to_thread.run_sync(lambda: usage.taken(runs))  # without the lock: it reads twice, a moment apart
        return {"runs": [{**job_line(r["job"]), "limits": r["limits"], "takes": x} for r, x in zip(runs, took, strict=True)], "at": time.time()}

    @route("/jobs", ["GET"])
    async def jobs(request: Request) -> Any:
        limit = request.query_params.get("limit", "50")
        n = min(500, max(1, int(limit))) if limit.isdigit() else 50
        return await on(request, lambda ws: {"jobs": [job_line(j) for j in ws.jobs(n)]})

    @route("/jobs/{job}", ["GET"])
    async def job(request: Request) -> Any:
        return await on(request, lambda ws: job_full(ws, request.path_params["job"]))

    @route("/jobs/{job}/cancel", ["POST"])
    async def job_cancel(request: Request) -> Any:
        return await on(request, lambda ws: job_line(ws.cancel(request.path_params["job"], actor="user")))
