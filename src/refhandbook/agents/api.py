"""The agents' JSON API, /agents/api/v1 (docs/site.md "APIs and pages"; docs/agents.md §9).

Behind the site sign-in as the pages are: nginx asks the sign-in for a token for the audience
`refhandbook`, and every request is the user's it names. What this writes is written as `user`, as
the pages do. Approving a run the model asked for is not here: that stays on the server-rendered
approval page (`approve_url`), the user's channel with no script on it.

    GET    me                         who is signed in
    GET    options                    the vocabulary a form needs: roles, levels, efforts, policies,
                                      the grant's defaults, the models each provider suggests
    POST   lean                       {text}: one Lean file, checked in the user's own container apart from their files
                                      (agents/prove.py) → {report}; 504 when Lean has not answered in time
    GET    keys                       the user's keys, each with its own models
    POST   keys                       {provider, label, secret, format?, base_url?}: checked, sealed
    DELETE keys/{provider}/{label}
    GET    review                     who sits in the review panel's expert seat (review.py): {mode, key?, model?,
                                      max_cost?, key_gone?}
    PUT    review                     {mode: chat | model, key?, model?, max_cost?}: the user's choice, from the settings page
    GET    waiting                    what waits for the person's word (approvals.py): read here, for the pages that show it beside
                                      other things; the word itself is given over /approvals/api, which asks who it is once more
    GET    runs                       newest first
    POST   runs                       {goal, title?, grant, save_as?}: started at once (the user's own)
    GET    runs/{run}                 phase, goal, grant, agents, usage, result, shared notes
    POST   runs/{run}/cancel
    GET    presets                    each with its schedules
    PUT    presets/{name}             {goal, title?, grant}
    DELETE presets/{name}
    POST   presets/{name}/run
    POST   presets/{name}/schedules   {cron}
    PATCH  schedules/{id}             {enabled}
    DELETE schedules/{id}
    POST   cron                       {cron}: the next five times it fires (for a form to show)
    GET    places                     the places the files page shows: the workspace, and every directory a policy
                                      mounts (agents/places.py): {places: [{id, name, targets, source, ro, …, status}]}
    …/files                           one place's files: files/… is the workspace's, places/{id}/files/… a place's
    GET    …/files?path=              a directory's entries (name, kind, size, mtime, mode, items) or a file's text
    GET    …/files/info?path=         one entry in full; a folder: what is in it all the way down
    GET    …/files/raw?path=          a file opened in the browser (HTML and SVG are only downloaded)
    GET    …/files/download?path=     a file as it is, or a folder (the place itself when path is empty) as a zip;
                                      several path= as one zip, each under its own name
    POST   …/files/move               {from, to}: rename or move a file or a folder; nothing is overwritten;
                                      {from: [..], into}: several into one folder, all checked before any moves
    POST   …/files/mkdir              {path}: a new folder
    DELETE …/files?path=              a file, or a folder with what it holds (the place itself stays); several path=.
                                      In the workspace for good; in a mounted directory into its .trash
    POST   …/files/upload             {path, size, rename?}: a file sent in pieces (portal/uploads.py; docs/files.md §2):
    GET    …/files/upload/{id}          where it stands · PUT …/files/upload/{id}?offset= the next piece (raw bytes);
    DELETE …/files/upload/{id}          the last puts it at path · DELETE throws it away

The files page is the user's way to their sandbox's files: the workspace (/work: the scripts' and the runs') and what is
mounted beside it. Every name is resolved on descriptors (portal/filecore.py), no symlink followed.
"""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Callable
from pathlib import Path
from typing import IO, Any

import anyio
from starlette.requests import Request
from starlette.responses import StreamingResponse

from portal import filecore
from portal.api import ApiError, answer, bad, body, endpoint, missing, unauthorized
from portal.i18n import t
from portal.uploads import UploadError, Uploads, free, piece

from ..store import Handbook, HandbookError
from . import approvals, costs, cron, crew, flows
from . import providers as P
from . import keys as K
from . import places, prove
from .branches import Branches
from .presets import Presets
from .team import (CONTEXT_LEVELS, DEFAULT_GRANT, EFFORTS, HANDOFF_LEVELS, MAX_ROUTES, RETENTION_LEVELS, ROLES,
                   Team, TeamError)
from .workspace import Workspace, WorkspaceError

PREFIX = "/agents/api/v1"
log = logging.getLogger("refhandbook.agents.api")


def _key(k: K.KeyInfo) -> dict[str, Any]:
    return {"ref": k.ref, "provider": k.provider, "label": k.label, "format": k.format, "base_url": k.base_url,
            "fingerprint": k.fingerprint, "status": k.status, "created": k.created, "last_used": k.last_used,
            "models": k.offered, "levels": k.levels,
            "models_listed": bool(k.models)}


def _schedule(s: dict[str, Any]) -> dict[str, Any]:
    a = s["attrs"]
    return {"id": s["id"], "preset": a["preset"], "cron": a["cron"], "enabled": bool(a.get("enabled")),
            "next_at": a.get("next_at") if a.get("enabled") else None, "last_at": a.get("last_at"),
            "last_run": a.get("last_run"), "note": a.get("last_note", ""), "skipped": a.get("skipped", 0)}


def _preset(p: dict[str, Any], schedules: list[dict[str, Any]]) -> dict[str, Any]:
    a = p["attrs"]
    return {"name": a["name"], "title": a["title"], "goal": p["content"], "grant": a["grant"], "flow": a.get("flow"),
            "saved": a.get("saved"),
            "schedules": [_schedule(s) for s in schedules if s["attrs"]["preset"] == a["name"]]}


def _run_summary(t: Team, r: dict[str, Any]) -> dict[str, Any]:
    a = r["attrs"]
    u = t.run_usage(r["id"])
    return {"id": r["id"], "title": a.get("title", ""), "phase": a.get("phase"), "state": r["state"],
            "requested_by": r.get("origin") or r["author"], "preset": a.get("preset"), "schedule": a.get("schedule"),
            "agents": len(t.crewed(r["id"])), "tokens": u.get("input", 0) + u.get("output", 0),
            "requested": a.get("requested"), "ended": a.get("ended")}


def _named(n: dict[str, Any]) -> dict[str, Any]:
    """A note or a file another note rests on: whose it is and what it is called."""
    a = n["attrs"]
    return {"id": n["id"], "by": a.get("by"), "title": a.get("title") or a.get("path") or n["content"].strip().split("\n")[0][:120]}


BOARD = 50  # the shared notes a run's page shows: the latest


def _note(n: dict[str, Any]) -> dict[str, Any]:
    a = n["attrs"]
    return {"id": n["id"], "kind": a.get("kind"), "state": n["state"], "by": a.get("by"), "title": a.get("title"),
            "at": a.get("at"), "verified_by": a.get("verified_by"), "text": n["content"]}


# a download: a file's bytes, or a zip as it is packed — the site's one file core's (portal/filecore.py), the explorer's too
_attachment, _file_chunks, _piped = filecore.attachment, filecore.file_chunks, filecore.piped


def install(m: Any, *, stores: Callable[[str], Handbook], who: Callable[[Request], str | None], data_dir: Path,
            public_url: str, lock: Any) -> None:
    """Register the API's routes on the MCP server `m` (remote.build)."""
    from urllib.parse import urlparse

    origin = "{0.scheme}://{0.netloc}".format(urlparse(public_url))
    api = endpoint(origin=origin, user_errors=(HandbookError, K.KeyError_, cron.CronError))

    def route(path: str, methods: list[str]) -> Callable[..., Any]:
        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            m.custom_route(PREFIX + path, methods=methods)(api(fn))
            return fn
        return deco

    def user(request: Request) -> str:
        uid = who(request)
        if uid is None:
            raise unauthorized()
        return uid

    async def locked(fn: Callable[[], Any]) -> Any:
        def run() -> Any:
            with lock:
                return fn()
        return await anyio.to_thread.run_sync(run)

    def keystore() -> K.KeyStore:
        return K.KeyStore.for_web(data_dir)

    def space(uid: str) -> tuple[Workspace, Team, Presets]:
        ws = Workspace(stores(uid))
        return ws, Team(ws.g), Presets(ws.g, crew.schedules_marker(ws))

    def grant_of(data: dict[str, Any], uid: str) -> tuple[dict[str, Any], dict[str, Any], str]:
        """What a run or preset is given, from a request: the limits, the flow (its blocks' keys checked
        to be the user's) and the input. A goal with a routing table, as before flows, reads as a flow
        of one team block told that goal (flows.from_grant), with no input."""
        g = data.get("grant") or {}
        if not isinstance(g, dict):
            raise bad("grant: an object (limits, levels, policy, effort)")
        flow, given = data.get("flow"), str(data.get("goal", ""))
        if flow is None:
            if not given.strip():
                raise bad("a goal, or a flow")
            flow, given = flows.from_grant(given, g), ""
        mine = {k.ref for k in keystore().list(uid)}
        try:
            flow = flows.check(flow, mine)
        except TeamError as e:
            raise bad(str(e)) from e
        return flows.limits(g), flow, given

    def approve_url(run: str) -> str:
        return f"/approvals/runs/{run}"

    # ── who, and the vocabulary ──────────────────────────────────────────

    @route("/me", ["GET"])
    async def me(request: Request) -> Any:
        return {"uid": user(request)}

    @route("/options", ["GET"])
    async def options(request: Request) -> Any:
        uid = user(request)
        policies, usual = await locked(lambda: (lambda ws: (ws.policies(), ws.container()))(Workspace(stores(uid))))
        return {"roles": list(ROLES), "context": list(CONTEXT_LEVELS), "handoff": list(HANDOFF_LEVELS),
                "retention": list(RETENTION_LEVELS), "efforts": list(EFFORTS), "policies": policies,
                # a level → those sent in its place, the nearest first: the first a model takes is what it gets
                "effort_order": {e: P.effort_order(e) for e in EFFORTS if e},
                "defaults": {k: v for k, v in DEFAULT_GRANT.items() if k != "routes"} | {"policy": usual}, "max_routes": MAX_ROUTES,
                "providers": list(K.PROVIDERS), "formats": list(K.FORMATS),
                # what a block may set of a provider's safety filters (flows: safety): Gemini's categories and thresholds
                "safety": {"gemini": {k: list(v) for k, v in P.GEMINI_SAFETY.items()}},
                # what a block may set of the pictures its model makes (flows: image): Gemini's ratios and sizes
                "image": {"gemini": {k: list(v) for k, v in P.GEMINI_IMAGE.items()}}}

    # ── what the user has said of themselves (local-inference U64): for a chat's site model, in front of its first turn ──

    @route("/person", ["GET"])
    async def person(request: Request) -> Any:
        from .. import graphs, query_api

        uid = user(request)

        def read() -> str:
            with graphs.within(stores(uid)):
                return query_api.person()
        return {"text": await locked(read), "topic": query_api.PERSON}

    # ── a Lean file, checked ─────────────────────────────────────────────

    @route("/lean", ["POST"])
    async def lean(request: Request) -> Any:
        uid = user(request)
        text = (await body(request)).get("text")
        if not isinstance(text, str):
            raise bad("text: the Lean file")
        ws = await locked(lambda: Workspace(stores(uid)))
        jid = await locked(lambda: prove.ask(ws, text))
        with anyio.move_on_after(prove.WAIT):
            while True:
                j = await locked(lambda: ws.job(jid))
                if j["state"] in prove.ENDED:
                    return {"report": await locked(lambda: prove.report(ws, j))}
                await anyio.sleep(prove.STEP)
        await locked(lambda: ws.cancel(jid, actor="user"))
        raise ApiError(504, "late", t("Lean 이 {n}초 안에 답하지 않았습니다", n=int(prove.WAIT)))

    # ── keys ─────────────────────────────────────────────────────────────

    @route("/keys", ["GET"])
    async def keys_list(request: Request) -> Any:
        uid = user(request)

        def get() -> Any:
            _, _, ps = space(uid)
            used: dict[str, list[str]] = {}
            for p in ps.list():
                for st in (p["attrs"].get("flow") or {}).get("steps", []):
                    for ref in {st.get("key", ""), st.get("helper_key", "")} - {""}:
                        names = used.setdefault(ref, [])
                        if p["attrs"]["name"] not in names:
                            names.append(p["attrs"]["name"])
            return [{**_key(k), "used_by": used.get(k.ref, [])} for k in keystore().list(uid)]
        return await locked(get)

    @route("/keys", ["POST"])
    async def keys_add(request: Request) -> Any:
        uid = user(request)
        d = await body(request)
        provider, label = str(d.get("provider", "")), str(d.get("label", "")).strip()
        secret, fmt, base = str(d.get("secret", "")).strip(), str(d.get("format", "")), str(d.get("base_url", "")).strip()
        ks = keystore()
        if ks.public is None:
            raise ApiError(503, "unavailable", "keys cannot be registered until the administrator finishes the setup")
        catalog, status = await P.check_key(provider, secret, fmt, base)
        info = await anyio.to_thread.run_sync(lambda: ks.put(uid, provider, label, secret, fmt=fmt, base_url=base,
                                                             models=list(catalog), model_info=catalog))
        if status != "ok":
            await anyio.to_thread.run_sync(lambda: ks.mark(uid, provider, label, status))
            info.status = status
        return answer(_key(info), 201)

    # ── the review panel's expert seat: the user's choice (review.py; handbook-entry-graph U72) ──

    def review_of(uid: str, ws: Workspace) -> dict[str, Any]:
        from .. import review

        c = review.choice(ws.g)
        if c["mode"] == "model" and c["key"] not in {k.ref for k in keystore().list(uid)}:
            c["key_gone"] = True  # the key was deleted: the seat is a chat seat until another is chosen
        return c

    @route("/review", ["GET"])
    async def review_get(request: Request) -> Any:
        uid = user(request)
        return await locked(lambda: review_of(uid, space(uid)[0]))

    @route("/review", ["PUT"])
    async def review_put(request: Request) -> Any:
        from .. import review

        uid = user(request)
        d = await body(request)
        mine = [k.ref for k in keystore().list(uid)]

        def act() -> Any:
            ws = space(uid)[0]
            try:
                with ws.g.tx():
                    review.choose(ws.g, str(d.get("mode", "")), key=str(d.get("key", "")), model=str(d.get("model", "")),
                                  max_cost=d.get("max_cost"), mine=mine, actor="user")
            except review.ReviewError as e:
                raise bad(str(e)) from e
            return review_of(uid, ws)
        return await locked(act)

    @route("/keys/{provider}/{label}", ["DELETE"])
    async def keys_delete(request: Request) -> Any:
        uid = user(request)
        provider, label = K.split_ref(f"{request.path_params['provider']}/{request.path_params['label']}")
        if not await anyio.to_thread.run_sync(lambda: keystore().delete(uid, provider, label)):
            raise missing(f"no key {provider}/{label}")
        return {"deleted": f"{provider}/{label}"}

    # ── runs ─────────────────────────────────────────────────────────────

    def branches_of(ws: Workspace, run: str, a: dict[str, Any]) -> dict[str, Any] | None:
        """What became of the run's branches (kept on the run at its end), or, while it runs, what they are."""
        if a.get("branches"):
            return a["branches"]
        got = Branches(crew.run_dir(ws, run), run).listing()
        return got if got["repos"] or got["why"] else None

    def the_run(t: Team, run: str) -> dict[str, Any]:
        n = t.g.get_node(run) if run.startswith("run:") and len(run) <= 40 else None
        if n is None or n["type"] != "run":
            raise missing(f"no run {run}")
        return n

    @route("/waiting", ["GET"])
    async def waiting(request: Request) -> Any:
        uid = user(request)
        return await locked(lambda: approvals.waiting(uid, Workspace(stores(uid))))

    @route("/runs", ["GET"])
    async def runs_list(request: Request) -> Any:
        uid = user(request)

        def get() -> Any:
            _, t, _ = space(uid)
            return [_run_summary(t, r) for r in t.runs()[:200]]
        return await locked(get)

    @route("/runs", ["POST"])
    async def runs_start(request: Request) -> Any:
        uid = user(request)
        d = await body(request)
        grant, flow, given = grant_of(d, uid)

        def act() -> Any:
            ws, t, ps = space(uid)
            if str(d.get("save_as", "")).strip():
                ps.save(str(d["save_as"]), given, grant, title=str(d.get("title", "")), flow=flow)
            run = t.begin(given, grant, title=str(d.get("title", "")).strip(), flow=flow)
            crew.mark(ws, run)
            return _run_summary(t, t.g.node(run))
        return answer(await locked(act), 201)

    @route("/runs/{run}", ["GET"])
    async def run_detail(request: Request) -> Any:
        uid = user(request)
        run = request.path_params["run"]

        def get() -> Any:
            ws, t, _ = space(uid)
            r = the_run(t, run)
            a = r["attrs"]
            try:
                grant = t.grant(run)
            except TeamError:
                grant = None
            res = t.result(run)
            root = t.root(run)
            ra = t.g.node(root)["attrs"] if root else {}
            given = "" if a.get("no_input") else r["content"]
            # what it was started with, to start it again or keep as a preset, always as a flow
            recipe = ({"input": given, "flow": a["flow"]} if a.get("flow")
                      else {"input": "", "flow": flows.from_grant(r["content"], grant or a.get("proposal"))})
            recipe.update(title=a.get("title", ""), grant=flows.limits(grant))
            return {**_run_summary(t, r), "goal": r["content"], "input": given, "recipe": recipe,
                    "error": a.get("error"), "stuck": a.get("stuck"), "grant": grant,
                    "warnings": costs.limit_warnings(grant, keystore().list(uid), costs.Prices(data_dir)),
                    "flow": a.get("flow"), "flow_path": ra.get("flow_path") or [], "flow_end": ra.get("flow_end"),
                    "session": a.get("session"),  # the RefHandbook session its last block that opened one worked in
                    "proposal": a.get("proposal") if a.get("phase") == "requested" else None,
                    "approve_url": approve_url(run) if a.get("phase") == "requested" else None,
                    "usage": t.run_usage(run), "tree": t.tree(run),
                    "result": ({"outcome": res["attrs"].get("outcome"), "text": res["content"],
                                "notes": [_note(n) for n in t.carried(res["id"])]} if res else None),
                    "board": [{**_note(n), "on": [_named(x) for x in t.rests_on(n["id"])]} for n in t.board(run)[-BOARD:]], "board_all": len(t.board(run)), "branches": branches_of(ws, run, a)}
        return await locked(get)

    @route("/runs/{run}/handed/{pid}", ["GET"])
    async def run_handed(request: Request) -> Any:
        uid = user(request)
        run, pid = request.path_params["run"], request.path_params["pid"]

        def get() -> Any:
            _, t, _ = space(uid)
            the_run(t, run)
            try:
                got = t.handin(run, pid)
            except TeamError as e:
                raise missing(str(e)) from e
            return {**got, "notes": [_note(n) for n in got["notes"]]}
        return await locked(get)

    @route("/runs/{run}/cancel", ["POST"])
    async def run_cancel(request: Request) -> Any:
        uid = user(request)
        run = request.path_params["run"]

        def act() -> Any:
            _, t, _ = space(uid)
            the_run(t, run)
            t.request_cancel(run, "cancelled by the user", by="user")
            return _run_summary(t, t.g.node(run))
        return await locked(act)

    # ── presets and schedules ────────────────────────────────────────────

    @route("/presets", ["GET"])
    async def presets_list(request: Request) -> Any:
        uid = user(request)

        def get() -> Any:
            _, _, ps = space(uid)
            sched = ps.schedules()
            return [_preset(p, sched) for p in ps.list()]
        return await locked(get)

    @route("/presets/{name}", ["PUT"])
    async def preset_put(request: Request) -> Any:
        uid = user(request)
        d = await body(request)
        grant, flow, given = grant_of(d, uid)

        def act() -> Any:
            _, _, ps = space(uid)
            p = ps.save(request.path_params["name"], given, grant, title=str(d.get("title", "")), flow=flow)
            return _preset(p, ps.schedules())
        return await locked(act)

    @route("/presets/{name}", ["DELETE"])
    async def preset_delete(request: Request) -> Any:
        uid = user(request)

        def act() -> Any:
            _, _, ps = space(uid)
            ps.delete(request.path_params["name"])
            return {"deleted": request.path_params["name"]}
        return await locked(act)

    @route("/presets/{name}/run", ["POST"])
    async def preset_run(request: Request) -> Any:
        uid = user(request)

        def act() -> Any:
            ws, t, ps = space(uid)
            run = ps.start(request.path_params["name"])
            crew.mark(ws, run)
            return _run_summary(t, t.g.node(run))
        return answer(await locked(act), 201)

    @route("/presets/{name}/schedules", ["POST"])
    async def preset_schedule(request: Request) -> Any:
        uid = user(request)
        d = await body(request)

        def act() -> Any:
            _, _, ps = space(uid)
            return _schedule(ps.schedule(request.path_params["name"], str(d.get("cron", ""))))
        return answer(await locked(act), 201)

    def the_schedule(ps: Presets, sid: str) -> dict[str, Any]:
        s = next((x for x in ps.schedules() if x["id"] == sid), None)
        if s is None:
            raise missing(f"no schedule {sid}")
        return s

    @route("/schedules/{sid}", ["PATCH"])
    async def schedule_patch(request: Request) -> Any:
        uid = user(request)
        d = await body(request)
        if not isinstance(d.get("enabled"), bool):
            raise bad("enabled: true or false")

        def act() -> Any:
            _, _, ps = space(uid)
            the_schedule(ps, request.path_params["sid"])
            ps.set_enabled(request.path_params["sid"], d["enabled"])
            return _schedule(the_schedule(ps, request.path_params["sid"]))
        return await locked(act)

    @route("/schedules/{sid}", ["DELETE"])
    async def schedule_delete(request: Request) -> Any:
        uid = user(request)

        def act() -> Any:
            _, _, ps = space(uid)
            the_schedule(ps, request.path_params["sid"])
            ps.unschedule(request.path_params["sid"])
            return {"deleted": request.path_params["sid"]}
        return await locked(act)

    @route("/cron", ["POST"])
    async def cron_preview(request: Request) -> Any:
        user(request)
        d = await body(request)
        c = cron.parse(str(d.get("cron", "")))
        t, out = dt.datetime.now(), []
        for _ in range(5):
            t = c.next_after(t)
            out.append(t.timestamp())
        return {"cron": c.text, "next": out}

    # ── files: the workspace, and the directories the policies mount (agents/places.py) ──
    # One set of handlers for every place: /files is the workspace's, /places/<id>/files a place's by its id.

    def files_route(path: str, methods: list[str]) -> Callable[..., Any]:
        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            route("/files" + path, methods)(fn)
            route("/places/{place}/files" + path, methods)(fn)
            return fn
        return deco

    def in_place(request: Request, fn: Callable[[Any], Any]) -> Any:
        """Runs `fn` on the place the request names, under the store's lock; a missing name is a 404."""
        uid = user(request)
        pid = request.path_params.get("place", places.WORK)

        def run() -> Any:
            try:
                return fn(places.place(Workspace(stores(uid)), pid))
            except WorkspaceError as e:
                if e.kind == filecore.MISSING and request.method == "GET":
                    raise missing(str(e)) from e
                raise
        return locked(run)

    def rel_of(request: Request) -> str:
        return request.query_params.get("path", "").strip("/")[:1000]

    def named(value: Any) -> str:
        if not isinstance(value, str) or not value.strip("/ "):
            raise bad("a path in the place")
        return value.strip().strip("/")[:1000]

    @route("/places", ["GET"])
    async def places_list(request: Request) -> Any:
        uid = user(request)
        return {"places": await locked(lambda: places.listed(Workspace(stores(uid))))}

    @files_route("", ["GET"])
    async def files(request: Request) -> Any:
        """A folder's entries, or a file's text (None when it is not text)."""
        rel = rel_of(request)

        def get(at: filecore.Files) -> Any:
            ro = getattr(at, "ro", False)
            try:
                kind = at.kind(rel)
                if kind == "dir":
                    return {"path": rel, "kind": "dir", "ro": ro, "entries": at.listing(rel), "room": at.room()}
                if kind == "file":
                    f, size = at.open_file(rel)
                    f.close()
                    text = at.read(rel, limit=500_000)
                    return {"path": rel, "kind": "file", "ro": ro, "size": size, "text": None if "\x00" in text[:8000] else text}
            except (HandbookError, OSError):
                pass
            raise missing(f"{rel}: no such file or directory")
        return await in_place(request, get)

    @files_route("/info", ["GET"])
    async def files_info(request: Request) -> Any:
        """One entry in full (a folder: what is in it all the way down), and where it is in the sandbox."""
        rel = rel_of(request)
        return await in_place(request, lambda at: {**at.info(rel), "where": "/".join(x for x in (at.ALIAS, rel) if x)})

    @files_route("/raw", ["GET"])
    async def files_raw(request: Request) -> Any:
        """A file to open in the browser, or the range of it that is asked for; one that could run as a page of this site is
        only ever downloaded."""
        rel = rel_of(request)
        f, size = await in_place(request, lambda at: at.open_file(rel))
        status, more, chunks = filecore.part(f, size, request.headers.get("range", ""))
        return StreamingResponse(chunks, status_code=status, headers={**filecore.shown(rel.rsplit("/", 1)[-1]), **more})

    @files_route("/download", ["GET"])
    async def files_download(request: Request) -> Any:
        """A file as it is; a folder (the place itself when path is empty), or several entries, as one zip, streamed as
        it is packed and named after the folder they are in."""
        many = [p.strip("/")[:1000] for p in request.query_params.getlist("path")]
        rel = many[0] if many else ""

        def open_(at: filecore.Files) -> tuple[Any, str, IO[bytes] | None, int]:
            top = at.ALIAS.strip("/").rsplit("/", 1)[-1]
            for r in many if len(many) > 1 else [rel]:
                try:
                    kind = at.kind(r)
                except WorkspaceError as e:
                    raise missing(f"{r}: no such file or directory") from e
                if kind not in ("dir", "file") or (len(many) > 1 and not r):
                    raise bad(f"{r or at.ALIAS}: a {kind} is not downloaded (only files and folders)")
            if len(many) > 1:
                at.zip_selection(many)
                parents = {r.rpartition("/")[0] for r in many}
                return at, ((parents.pop().rsplit("/", 1)[-1] if len(parents) == 1 else "") or top) + ".zip", None, 0
            if kind == "dir":
                return at, (rel.rsplit("/", 1)[-1] or top) + ".zip", None, 0
            f, size = at.open_file(rel)
            return at, rel.rsplit("/", 1)[-1], f, size
        at, name, f, size = await in_place(request, open_)
        headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Content-Disposition": _attachment(name)}
        if f is not None:
            return StreamingResponse(_file_chunks(f), media_type="application/octet-stream",
                                     headers={**headers, "Content-Length": str(size)})
        pack = (lambda out: at.zip_paths(many, out)) if len(many) > 1 else (lambda out: at.zip_dir(rel, out))
        return StreamingResponse(_piped(pack), media_type="application/zip", headers=headers)

    @files_route("/move", ["POST"])
    async def files_move(request: Request) -> Any:
        d = await body(request)
        if isinstance(d.get("from"), list):
            srcs, into = [named(x) for x in d["from"]], d.get("into")
            if not isinstance(into, str):
                raise bad("into: the folder to move them into ('' for the place itself)")
            dest = into.strip().strip("/")[:1000]
            return await in_place(request, lambda at: {"moved": [{"from": s, "path": p}
                                                                 for s, p in zip(srcs, at.move_into(srcs, dest))]})
        src, dst = named(d.get("from")), named(d.get("to"))
        return await in_place(request, lambda at: {"from": src, "path": at.move(src, dst)})

    @files_route("/mkdir", ["POST"])
    async def files_mkdir(request: Request) -> Any:
        rel = named((await body(request)).get("path"))
        return answer(await in_place(request, lambda at: {"path": at.mkdir(rel)}), 201)

    @files_route("", ["DELETE"])
    async def files_delete(request: Request) -> Any:
        """In the workspace, for good; in a mounted directory, into its .trash (`trash`: where each now is)."""
        rels = [named(p) for p in request.query_params.getlist("path")] or [named("")]

        def act(at: filecore.Files) -> Any:
            for rel in rels:
                at.kind(rel)  # every one there before any goes
            out: dict[str, Any] = {"deleted": rels[0] if len(rels) == 1 else rels}
            if isinstance(at, filecore.Storage):
                return {**out, "trash": [at.discard(rel) for rel in rels]}
            for rel in rels:
                at.remove(rel)
            return out
        return await in_place(request, act)

    # an upload, in pieces (portal/uploads.py): the store's lock is held to look at names and to put the whole in
    # place, never while a piece is written (that is the part's own, under its own lock). The parts of every place
    # gather in the store's own folder; the last piece moves the whole across

    def refused(e: UploadError) -> ApiError:
        return ApiError(e.status, "conflict" if e.status == 409 else "upload", e.message)

    def ups_of(uid: str) -> Uploads:
        return Workspace(stores(uid)).uploads()

    def owner_of(request: Request) -> str:
        """Whose upload it is: the user's, in that place."""
        pid = request.path_params.get("place", places.WORK)
        return user(request) + ("" if pid == places.WORK else f"/{pid}")

    def put_in_place(at: filecore.Files, ups: Uploads, up: Any) -> dict[str, Any]:
        path = at.place(Path(up.part), free(up.path, at.taken))  # a name taken meanwhile: the file stands beside it
        ups.done(up)
        return {"path": path, "size": up.size, "done": True}

    @files_route("/upload", ["POST"])
    async def upload_begin(request: Request) -> Any:
        uid, owner = user(request), owner_of(request)
        d = await body(request)
        rel = named(d.get("path"))

        def act(at: filecore.Files) -> Any:
            if isinstance(at, filecore.Storage):
                at.writable()
            ups = ups_of(uid)
            try:
                target = free(rel, at.taken) if d.get("rename") is True else rel
                if target == rel and at.taken(rel):
                    raise UploadError(409, t("이미 있는 이름입니다: {path}", path=rel))
                up = ups.begin(owner, target, d.get("size"), lambda i: ups.state / f"{i}.part")
                if up.size == 0:  # nothing to send: the empty file is in place at once
                    return put_in_place(at, ups, up)
                return up.answer()
            except UploadError as e:
                raise refused(e) from e
        return answer(await in_place(request, act), 201)

    @files_route("/upload/{up}", ["GET"])
    async def upload_where(request: Request) -> Any:
        uid, owner = user(request), owner_of(request)
        try:
            return (await locked(lambda: ups_of(uid))).get(owner, request.path_params["up"]).answer()
        except UploadError as e:
            raise refused(e) from e

    @files_route("/upload/{up}", ["PUT"])
    async def upload_piece(request: Request) -> Any:
        uid, owner = user(request), owner_of(request)
        at = request.query_params.get("offset", "")
        if not at.isdigit():
            raise bad("offset: where the piece goes (the bytes sent so far)")
        try:
            data = await piece(request)
            ups = await locked(lambda: ups_of(uid))
            up, now = await anyio.to_thread.run_sync(ups.append, owner, request.path_params["up"], int(at), data)
        except UploadError as e:
            raise refused(e) from e
        if now < up.size:
            return {"id": up.id, "offset": now}
        return await in_place(request, lambda place: put_in_place(place, ups, up))

    @files_route("/upload/{up}", ["DELETE"])
    async def upload_cancel(request: Request) -> Any:
        uid, owner = user(request), owner_of(request)
        try:
            await locked(lambda: ups_of(uid).cancel(owner, request.path_params["up"]))
        except UploadError as e:
            raise refused(e) from e
        return {"cancelled": request.path_params["up"]}
