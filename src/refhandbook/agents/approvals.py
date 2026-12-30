"""The approvals' JSON API (/approvals/api/v1; docs/kernel.md "Reviewing the rules", docs/agents.md §9): the user's channel,
where a model's proposal becomes a rule that blocks, where a capability that widens what the model may do is granted,
and where a run the model asked for gets its grant. What is written here is written as `user`. The sandbox itself — its
containers, images, units and jobs — is /sandbox's (agents/containers.py). The pages are the site's pages app's (/approvals…, apps/refhandbook/src/approvals.ts), of the same parts as every other.

Behind the site sign-in: nginx asks the SSO, which mints an X-Auth-Token for the audience `refhandbook`, and every
request verifies it (`who`); the route is `fresh`: a session a remembered device opened gives the password once more
first. A write carries the pages' header and this origin (portal/api.py), as the administration of accounts does. No
tool of the model's reaches this API: its own channel is /mcp.

    GET    overview                      what waits: {acts, grants, rules, runs} and how many containers, records there are
    POST   grants/{kind}/{name}          {version, decision: approve | reject}: the version that waits
    POST   acts/{id}                     {decision}: what a model asked to do in an app of the site (refhandbook/acts.py)
    POST   asks                          {ids, answer}: the person's word on what a model put to them; empty: put away
    POST   rules/{id}                    {decision, seen}: `seen` is the approval hash of the text the user read
    GET    runs/{id}                     a run the model asked for: goal, what it proposes, its flow, the keys to pick from
    POST   runs/{id}                     {decision, grant}
    GET    records                       every capability record in a line, the retired ones too
    GET    records/{kind}/{name}         one in full: spec, body, versions, what uses it, what may be done with it
    POST   records/{kind}/{name}         {action: rename | deprecate | remove | restore | review | edit, …}
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import anyio
from starlette.requests import Request

from portal import i18n
from portal.api import bad, body, endpoint, missing, unauthorized
from portal.i18n import N_, t

from .. import apps_api, workqueue
from ..kernel import proposals
from ..store import Handbook, HandbookError
from . import costs, crew
from . import keys as K
from .fs import FileSystem
from .providers import ADAPTERS
from .team import Team
from .workspace import Workspace

PREFIX = "/approvals/api/v1"
MOST_SAID = 2000  # characters of an answer
SHOWN = 200_000  # characters of a body or a job's output the pages show (the end of an output, the start of a body)
KIND_LABELS = {"policy": N_("컨테이너"), "script": N_("스크립트"), "layer": N_("기능 단위"), "egress": N_("외부 접속"),
               "alias": N_("별칭"), "card": N_("카드"), "rule": N_("규칙"), "form": N_("틀")}
log = logging.getLogger("refhandbook.agents.approvals")


def _kind(kind: str) -> str:
    return t(KIND_LABELS[kind]) if kind in KIND_LABELS else kind


def _version(ws: Workspace, rec: dict[str, Any]) -> dict[str, Any] | None:
    """The version a record is shown by: the one in force, else the one that waits, else the last that was."""
    a = rec["attrs"]
    v = a.get("version") or a.get("pending") or a.get("last_in_force")
    try:
        return ws.caps.version(rec, v) if v else None
    except HandbookError:
        return None


def _line(ws: Workspace, rec: dict[str, Any]) -> dict[str, Any]:
    """A record as a list shows it: what it is, its version and state, who wrote it and when, and why it is not in use."""
    a, ver = rec["attrs"], _version(ws, rec)
    return {"kind": a["kind"], "name": a["name"], "state": rec["state"], "version": ver["version"] if ver else None,
            "pending": a.get("pending") if a.get("version") else None, "author": rec["author"],
            "changed_by": ver["author"] if ver else None, "changed": ver["created"] if ver else None,
            "review_after": a.get("review_after") if rec["state"] == "active" else None,
            "retire_at": a.get("retire_at") if rec["state"] in ("deprecated", "proposed") else a.get("retired_at"),
            "replaced_by": a.get("replaced_by"), "reason": a.get("reason") if rec["state"] != "active" else None,
            "description": rec.get("content") or ""}


def waiting(uid: str, ws: Workspace) -> dict[str, Any]:
    """Everything that waits for the person's word: acts in the apps, runs, what widens, rules, and what a model asked them."""
    caps, team = ws.caps, Team(ws.g)
    grants = []
    for r in caps.list():
        a = r["attrs"]
        if not a.get("pending"):
            continue
        ver, now = caps.version(r, a["pending"]), caps.version(r) if a.get("version") else None
        grants.append({"kind": a["kind"], "name": a["name"], "version": a["pending"], "current": a.get("version") or None,
                       "author": ver["author"], "asked": ver["created"], "note": ver["note"],
                       "widens": caps.kind(a["kind"]).widens(caps, now["spec"] if now else None, ver["spec"]),
                       "spec": ver["spec"], "now": now["spec"] if now else None, "body": (ver["body"] or "")[:SHOWN]})
    rules = [{"id": r["id"], "record": ws.caps.find("rule", r["id"]) is not None, "phase": r["phase"], "severity": r["severity"], "message": r["message"], "why": r["why"],
              "body": r["body"], "approval": r["approval"],
              "replaces": [{"id": o["id"], "message": o.get("message", ""), "body": o.get("body", "")} for o in r["replaces"]]}
             for r in proposals.open_proposals(ws.g)]
    runs = [{"id": r["id"], "title": r["attrs"].get("title", ""), "goal": r["content"], "preset": r["attrs"].get("preset"),
             "requested": r["attrs"].get("requested"), "by": r.get("origin") or r["author"]}
            for r in team.runs() if r["attrs"].get("phase") == "requested" and r["state"] == "open"]
    return {"acts": [_act(a) for a in apps_api.waiting(uid)], "grants": grants, "rules": rules, "runs": runs, "asks": workqueue.asks(ws.g)}


def _act(a: dict[str, Any]) -> dict[str, Any]:
    """An act as a page shows it: what it would do, and what is there now."""
    act = a["act"]
    if of := apps_api.shown(act, i18n.current()):  # a thing of an app's: the fields that change, in its words
        return {"id": a["id"], "asked": a["asked"], "why": a["why"], **{k: act[k] for k in ("kind", "app", "deed", "what")}, **of}
    text = lambda v: json.dumps(v, ensure_ascii=False, indent=1)[:SHOWN]  # noqa: E731
    return {"id": a["id"], "asked": a["asked"], "why": a["why"], **{k: act[k] for k in ("kind", "app", "deed", "what", "title", "folder", "files", "size", "declaration") if k in act},
            **({"value": text(act["value"])} if "value" in act else {}), **({"before": text(act["before"])} if act.get("rev") else {})}


def _actions(ws: Workspace, rec: dict[str, Any]) -> list[str]:
    """What the user may do with a record as it stands (the user changes any record)."""
    k, state = ws.caps.kind(rec["attrs"]["kind"]), rec["state"]
    out = []
    if state in ("active", "deprecated") and k.renamable:
        out.append("rename")
    if state == "active":
        out += ["deprecate", "review"]
    if state in ("deprecated", "retired"):
        out.append("restore")
    if state != "retired":
        out.append("remove")
        if rec["attrs"]["kind"] not in ("policy", "rule"):  # a policy has its own form; a rule is a proposal's
            out.append("edit")
    return out


def _used_by(ws: Workspace, kind: str, name: str) -> list[dict[str, str]]:
    """The records in force that name this one: the scripts under a policy, the policies on a layer or an egress
    profile, the aliases of any."""
    out = []
    for r in ws.caps.list():
        if not r["attrs"].get("version"):
            continue
        spec, k = ws.caps.version(r)["spec"], r["attrs"]["kind"]
        names = [str(x).split("@", 1)[0] for x in spec.get("layers" if kind == "layer" else "egress") or []] \
            if kind in ("layer", "egress") and isinstance(spec.get("layers" if kind == "layer" else "egress"), list) else []
        if (kind == "policy" and spec.get("policy") == name) or name in names or spec.get("target") == f"{kind}:{name}":
            out.append({"kind": k, "name": r["attrs"]["name"]})
    return out


def change_record(ws: Workspace, kind: str, name: str, d: dict[str, Any]) -> str:
    """The user's change of a record; what it came to, in words."""
    what, who, caps = str(d.get("action", "")), f"{_kind(kind)} {name}", ws.caps
    why = str(d.get("why", "")).strip()
    if what == "rename":
        new = str(d.get("new", "")).strip()
        was = caps.get(kind, name)["state"]
        _, moved, kept = ws.rename(kind, name, new, actor="user", why=why, move=d.get("move") is not False or kind != "policy")
        out = (t("{what} → {new}: 마지막으로 쓰던 버전으로 새 기록을 만들었습니다. 옛 기록은 은퇴한 채 남습니다.", what=who, new=new)
               if was == "retired" else
               t("{what} → {new}: 이름을 바꿨습니다. 옛 이름은 폐기 예정으로 남아 새 이름을 가리키다 은퇴합니다.", what=who, new=new))
        if moved:
            out += " " + t("함께 옮긴 것: {names}", names=", ".join(moved))
        if kept:
            out += " " + t("아직 옛 이름을 쓰는 것: {names}", names=", ".join(kept))
        return out
    if what == "deprecate":
        caps.deprecate(kind, name, actor="user", why=why or "deprecated by the user")
        return t("{what}: 폐기 예정으로 표시했습니다. 유예 기간 동안 경고와 함께 동작합니다.", what=who)
    if what == "remove":
        caps.remove(kind, name, actor="user", why=why)
        return t("{what}: 은퇴시켰습니다. 이력은 남아 있어 복원할 수 있습니다.", what=who)
    if what == "restore":
        caps.restore(kind, name, actor="user")
        if kind == "policy":
            ws.request_mounts()
        return t("{what}: 복원했습니다.", what=who)
    if what == "review":
        return t("{what}: 점검했습니다 ({result})", what=who, result=caps.review_now(kind, name, actor="user"))
    if what == "edit":
        if kind in ("policy", "rule"):
            raise HandbookError(t("{what}: 이 종류는 여기서 고치지 않습니다", what=who))
        spec, text = d.get("spec"), d.get("body")
        if not isinstance(spec, dict):
            raise HandbookError(t("설정은 JSON 객체여야 합니다"))
        if text is not None and not isinstance(text, str):
            raise bad("body: text")
        _, msg = caps.update(kind, name, spec=spec, body=text, actor="user", note=str(d.get("note", "")).strip(), replace=True)
        return t("{what}: 새 버전을 저장했습니다 ({result})", what=who, result=msg.splitlines()[0])
    raise HandbookError(t("모르는 동작입니다: {action}", action=what))


def install(m: Any, *, stores: Callable[[str], Handbook], who: Callable[[Request], str | None], data_dir: Path,
            public_url: str, lock: Any) -> None:
    """Register the API's routes on the MCP server `m` (remote.build)."""
    from urllib.parse import urlparse

    api = endpoint(origin="{0.scheme}://{0.netloc}".format(urlparse(public_url)), user_errors=(HandbookError, K.KeyError_))

    def route(path: str, methods: list[str]) -> Callable[..., Any]:
        def deco(fn: Callable[..., Any]) -> Callable[..., Any]:
            m.custom_route(PREFIX + path, methods=methods)(api(fn))
            return fn
        return deco

    async def on(request: Request, fn: Callable[[str, Workspace], Any]) -> Any:
        """Runs `fn` on the signed-in user's store, under the store's lock."""
        uid = who(request)
        if uid is None:
            raise unauthorized()

        def run() -> Any:
            with lock:
                return fn(uid, Workspace(stores(uid)))
        return await anyio.to_thread.run_sync(run)

    def decision_of(d: dict[str, Any]) -> bool:
        if d.get("decision") not in ("approve", "reject"):
            raise bad("decision: approve or reject")
        return d["decision"] == "approve"

    # ── what waits ───────────────────────────────────────────────────────

    @route("/overview", ["GET"])
    async def overview(request: Request) -> Any:
        def get(uid: str, ws: Workspace) -> Any:
            return {"uid": uid, **waiting(uid, ws), "containers": len(ws.policies()), "records": len(ws.caps.list())}
        return await on(request, get)

    @route("/grants/{kind}/{name}", ["POST"])
    async def grant_decide(request: Request) -> Any:
        d, (kind, name) = await body(request), (request.path_params["kind"], request.path_params["name"])
        yes, version = decision_of(d), d.get("version")
        if not isinstance(version, int):
            raise bad(t("버전이 숫자가 아닙니다"))
        return await on(request, lambda uid, ws: {"said": (ws.caps.approve if yes else ws.caps.reject)(kind, name, version, actor="user")})

    @route("/acts/{act}", ["POST"])
    async def act_decide(request: Request) -> Any:
        """The person's word on one: the token their browser came with goes along, and the sign-in gives one for the act."""
        d, uid = await body(request), who(request)
        if uid is None:
            raise unauthorized()
        yes, there = decision_of(d), request.headers.get("x-auth-token", "")

        def files() -> Any:
            with lock:
                return FileSystem(Workspace(stores(uid)))
        return await anyio.to_thread.run_sync(lambda: apps_api.decide(uid, request.path_params["act"], yes, there, files))

    @route("/asks", ["POST"])
    async def asks_answer(request: Request) -> Any:
        d = await body(request)
        ids, words = d.get("ids"), d.get("answer", "")
        if not isinstance(ids, list) or not ids or not all(type(i) is int for i in ids) or not isinstance(words, str) or len(words) > MOST_SAID:
            raise bad(t("ids 는 물음의 번호들, answer 는 {n}자까지의 글입니다", n=MOST_SAID))

        def act(uid: str, ws: Workspace) -> Any:
            with ws.g.tx():
                return {"settled": workqueue.answer(ws.g, ids, words)}
        return await on(request, act)

    @route("/rules/{rule}", ["POST"])
    async def rule_decide(request: Request) -> Any:
        d, rule = await body(request), request.path_params["rule"]
        yes = decision_of(d)

        def act(uid: str, ws: Workspace) -> Any:
            if not yes:
                proposals.reject(ws.g, rule, actor="user")
                return {"said": t("규칙 {rule} 거절", rule=rule)}
            retired = proposals.approve(ws.g, rule, str(d.get("seen", "")), actor="user")
            return {"said": t("규칙 {rule} 승인, {retired} 은퇴", rule=rule, retired=" ".join(retired)) if retired
                    else t("규칙 {rule} 승인", rule=rule)}
        return await on(request, act)

    # ── a run the model asked for ────────────────────────────────────────

    def the_run(ws: Workspace, run: str) -> dict[str, Any]:
        n = ws.g.get_node(run) if run.startswith("run:") and len(run) <= 40 else None
        if n is None or n["type"] != "run":
            raise missing(t("그런 실행이 없습니다"))
        return n

    @route("/runs/{run}", ["GET"])
    async def run_asked(request: Request) -> Any:
        def get(uid: str, ws: Workspace) -> Any:
            r = the_run(ws, request.path_params["run"])
            a, ks = r["attrs"], K.KeyStore.for_web(data_dir).list(uid)
            waits = a.get("phase") == "requested" and r["state"] == "open"
            return {"id": r["id"], "title": a.get("title", ""), "goal": r["content"], "phase": a.get("phase"), "waits": waits,
                    "by": r.get("origin") or r["author"], "requested": a.get("requested"), "preset": a.get("preset"),
                    "error": a.get("error"), "input": "" if a.get("no_input") else r["content"], "flow": a.get("flow"), "proposal": a.get("proposal") or {},
                    # a provider whose thinking no limit bounds: said for the keys the run could go by
                    "unbounded": [k.ref for k in ks if getattr(ADAPTERS.get(k.format), "thinking_unbounded", False)]}
        return await on(request, get)

    @route("/runs/{run}", ["POST"])
    async def run_decide(request: Request) -> Any:
        d, run = await body(request), request.path_params["run"]
        yes = decision_of(d)

        def act(uid: str, ws: Workspace) -> Any:
            the_run(ws, run)
            team = Team(ws.g)
            if not yes:
                team.request_cancel(run, "rejected by the user", by="user")
                return {"said": t("요청을 거절했습니다.")}
            ks = K.KeyStore.for_web(data_dir).list(uid)
            grant = d.get("grant")
            if not isinstance(grant, dict):
                raise bad("grant: an object (routes, limits, levels, policy, effort)")
            mine = {k.ref for k in ks}
            for i, x in enumerate(grant.get("routes") or [], 1):
                if not isinstance(x, dict) or x.get("key") not in mine:
                    raise bad(t("경로 {n}: 등록된 키를 고르세요", n=i))
                if not x.get("model"):
                    raise bad(t("경로 {n}: 모델을 적으세요", n=i))
                if not x.get("roles"):
                    raise bad(t("경로 {n}: 역할을 하나 이상 고르세요", n=i))
            team.approve(run, grant, actor="user")
            crew.mark(ws, run)
            return {"said": t("승인했습니다. 곧 시작합니다."),
                    "warnings": costs.limit_warnings(team.grant(run), ks, costs.Prices(data_dir))}
        return await on(request, act)

    # ── the records ──────────────────────────────────────────────────────

    @route("/records", ["GET"])
    async def records(request: Request) -> Any:
        return await on(request, lambda uid, ws: {"records": [_line(ws, r) for r in (*ws.caps.list(), *ws.caps.list(states=("retired",)))]})

    @route("/records/{kind}/{name}", ["GET"])
    async def record(request: Request) -> Any:
        kind, name = request.path_params["kind"], request.path_params["name"]

        def get(uid: str, ws: Workspace) -> Any:
            rec = ws.caps.find(kind, name)
            if rec is None:
                raise missing(t("그런 기록이 없습니다: {name}", name=f"{_kind(kind)} {name}"))
            ver = _version(ws, rec)
            return {**_line(ws, rec), "spec": ver["spec"] if ver else {}, "body": (ver["body"] or "")[:SHOWN] if ver else "",
                    "has_body": ws.caps.kind(kind).has_body, "actions": _actions(ws, rec), "used_by": _used_by(ws, kind, name),
                    "history": [{k: h.get(k) for k in ("version", "author", "created", "note")}
                                for h in reversed(ws.caps.history(kind, name))]}
        return await on(request, get)

    @route("/records/{kind}/{name}", ["POST"])
    async def record_change(request: Request) -> Any:
        d, (kind, name) = await body(request), (request.path_params["kind"], request.path_params["name"])
        return await on(request, lambda uid, ws: {"said": change_record(ws, kind, name, d)})
