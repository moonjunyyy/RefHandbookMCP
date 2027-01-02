"""Runs, agents and their knowledge on the kernel graph (docs/agents.md §3–5).

Everything the runner, the MCP tools and the approval page do to a team goes through `Team`. The
actor is the caller's to say and the server's to decide: a write that follows from a model's tool
call is `model`; the runner's bookkeeping (leases, usage, slot and ticket claims, cancellation) is
`kernel`; a grant and its slots and tickets come only from the approval page, as `user`.

Knowledge moves by reference: a note exists once per run (deduplicated by content hash), and
transfer, share, split and clone add edges to it, never copies.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import time
from typing import Any

from ..kernel import scopes
from ..kernel.graph import CONTAINS, Forbidden, Graph, KernelError
from . import package
from .providers import EFFORT_SCALE

K = "kernel"
CONTEXT_LEVELS = ("full", "trim", "digest", "minimal")
HANDOFF_LEVELS = ("refs", "digest", "full")
RETENTION_LEVELS = ("all", "verified", "exits", "purge")
NOTE_KINDS = ("fact", "finding", "plan", "decision", "question", "digest", "artifact")
AGENT_LIVE = ("ready", "running", "waiting")
ROLES = ("lead", "worker", "verifier")
MAX_ROUTES = 16
EFFORTS = ("", *EFFORT_SCALE)  # "": not set here (each provider's default, or what the run sets)

DEFAULT_GRANT: dict[str, Any] = {
    "max_agents": 4,  # slots: agents open at once
    "max_spawns": 16,  # tickets: agents over the whole run (a flow's: over its blocks', which have their own)
    "max_depth": 3,
    "max_steps": 60,  # model turns per agent
    "max_tokens": 0,  # input + output tokens over the run; 0: only counted
    "max_cost": 0,  # USD over the run (costs.py: the models' prices); 0: only counted
    # the routing policy: which key and model serve which roles, in order of preference. An agent
    # starts on the first route for its role; on a refused key or a provider that keeps failing it
    # moves to the next route for the role (docs/agents.md §6, "Routing"). A route may set the effort of
    # the agents on it ("effort"); one that does not leaves it to the run's.
    "routes": [],  # [{"key": "anthropic/main", "model": "claude-opus-5-5", "roles": ["lead", "verifier"]}]
    "policy": "default",  # the sandbox policy the agents' sh runs under
    # a level of providers.EFFORT_SCALE, put where each provider takes it; a model that refuses it gets
    # the nearest level it takes (the agent's `effort` is the one sent); "" leaves each provider's default.
    # It is the run's: what a block, its helpers or a route sets for itself comes first (effort_of)
    "effort": "",
    "context": "trim",
    "handoff": "digest",
    "retention": "verified",
    "limits": {},  # sandbox.Limits fields
    "disk_mb": 4096,
    # seconds an agent's sh waits on a command it gives no wait before handing it back as a job that goes on; 0: as long
    # as the command's own bound (agent-providers T19: a turn held 36120 s, the run's page still). The person's, on the
    # approval page; a chat's from its [values] (local-inference U69)
    "sh_wait": 300,
}


class TeamError(KernelError):
    pass


def _now() -> float:
    return round(time.time(), 3)


def _sha(text: str) -> str:
    return hashlib.sha256(" ".join(text.split()).encode()).hexdigest()[:20]


def _written(n: dict[str, Any]) -> tuple[Any, ...]:
    """When a note, a packet or a file of a run came to be: its number in the run (ids as text put n10 before n2)."""
    head, num = re.match(r"(.*?)(\d*)$", n["id"]).groups()
    return (_attr(n, "at") or 0, head, int(num or 0))


def _attr(n: dict[str, Any], key: str, default: Any = None) -> Any:
    return n["attrs"].get(key, default)


class Team:
    def __init__(self, g: Graph):
        self.g = g
        package.install(g)

    # ── ids ──────────────────────────────────────────────────────────────

    def _seq(self, run: str, kind: str) -> int:
        """The run's next number of a kind. In a tx of its own (a savepoint inside a caller's): a bare
        write would open Python's implicit transaction and, with nothing to commit it, keep the store's
        write lock for good, so every other process's write fails "database is locked"."""
        key = f"agseq:{run}:{kind}"
        with self.g.tx():
            self.g.db.execute("INSERT OR IGNORE INTO k_meta VALUES (?, '0')", (key,))
            self.g.db.execute("UPDATE k_meta SET value = CAST(value AS INTEGER) + 1 WHERE key = ?", (key,))
            return int(self.g.db.execute("SELECT value FROM k_meta WHERE key = ?", (key,)).fetchone()[0])

    def _run_of(self, node_id: str) -> str:
        n = self.g.node(node_id)
        if n["type"] == "run":
            return node_id
        r = _attr(n, "run")
        if not r:
            raise TeamError(f"{node_id} belongs to no run")
        return r

    def _nodes(self, type_: str, run: str, state: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT id FROM k_nodes WHERE type = ? AND json_extract(attrs, '$.run') = ?"
        args: list[Any] = [type_, run]
        if state is not None:
            sql += " AND state = ?"
            args.append(state)
        return [self.g.node(r[0]) for r in self.g.db.execute(sql + " ORDER BY created, id", args)]

    # ── runs ─────────────────────────────────────────────────────────────

    def request_run(self, goal: str, *, actor: str = "model", proposal: dict[str, Any] | None = None,
                    title: str = "", ledger: str | None = None) -> str:
        """Open a run awaiting the user's approval. `proposal` is what the requester suggests for
        the grant; the approval page shows it, and the user decides."""
        if not goal.strip():
            raise TeamError("a run needs a goal")
        run = f"run:{secrets.token_hex(4)}"
        with self.g.tx():
            scopes.open_scope(self.g, run, "run", actor=actor, content=goal.strip(), attrs={
                "phase": "requested", "title": title or goal.strip().splitlines()[0][:80],
                "proposal": proposal or {}, "ledger": ledger, "requested": _now()})
        return run

    def approve(self, run: str, grant: dict[str, Any], *, actor: str = "user") -> dict[str, Any]:
        """Write the grant, its slots and its tickets, as the user. Only the approval page calls this
        with actor 'user'; the gates refuse slots and tickets anyone else wrote."""
        if actor != "user":
            raise Forbidden("only the user approves a run (through the approval page, not a tool call)")
        r = self.g.node(run)
        if r["type"] != "run" or r["state"] != "open":
            raise TeamError(f"{run} is not an open run")
        if _attr(r, "phase") != "requested":
            raise TeamError(f"{run} is {_attr(r, 'phase')}, not awaiting approval")
        own = 0
        if _attr(r, "flow"):  # its blocks' keys and models are the routing
            from . import flows

            cfg, own = flows.fit(flows.limits(grant), _attr(r, "flow")), flows.own_tickets(_attr(r, "flow"))
        else:
            cfg = check_grant(grant)
        self._container(cfg["policy"])
        g = f"{run}:grant"
        with self.g.tx():
            self.g.put_node(g, "grant", actor="user", attrs={**cfg, "run": run, "approved": _now()})
            self.g.link(run, "governed_by", g, actor="user")
            for i in range(cfg["max_agents"]):
                self.g.put_node(f"{run}:slot:{i}", "slot", actor="user", attrs={"run": run})
            for i in range(cfg["max_spawns"]):
                self.g.put_node(f"{run}:ticket:{i}", "ticket", actor="user", attrs={"run": run})
            if own:  # what the flow opens by itself: no helper can take a place or a ticket of these
                self.g.put_node(f"{run}:slot:own", "slot", actor="user", attrs={"run": run, "of": "flow"})
                for i in range(own):
                    self.g.put_node(f"{run}:ticket:own{i}", "ticket", actor="user", attrs={"run": run, "of": "flow"})
            self.g.update_node(run, actor=K, attrs={"phase": "approved", "approved": _now()})
            self.g.log(actor, "run approved", run)
        return cfg

    def _container(self, name: str) -> None:
        """Refuse a grant under a policy that is not in force: its agents would have no shell, and another one is
        the user's to choose, never taken in its place."""
        there = [r[0].split(":", 1)[1] for r in self.g.db.execute("SELECT id FROM k_nodes WHERE type = 'policy' ORDER BY id")]
        if there and name not in there:
            raise TeamError(f"container {name!r} is not in force: choose one of {', '.join(there)}")

    def begin(self, goal: str, grant: dict[str, Any], *, title: str = "", flow: dict[str, Any] | None = None,
              at: Any = None, actor: str = "user", **attrs: Any) -> str:
        """Open a run and approve it at once, as the user (a run the user starts: the pages, a preset, a
        schedule). With a flow (agents/flows.py) the run is conducted along it: its routing is the
        blocks' keys and models, and the grant is raised to what the flow needs."""
        from . import flows

        if flow is not None:
            import datetime as dt

            # the input and the commands say when it ran ({date}, {time}, {datetime})
            at = at or dt.datetime.now()
            flow, goal = flows.dated(flows.check(flow), at), flows.fill(goal, at)
            cfg = flows.fit(grant, flow)
            if not goal.strip():  # a flow's input may be none: the run is named, and says it had none
                goal, attrs = title.strip() or flow["steps"][0]["title"], {**attrs, "no_input": True}
        else:
            cfg = check_grant(grant)
        run = self.request_run(goal, actor=actor, title=title)
        if flow is not None or attrs:  # before the approval, which gives the flow's blocks their tickets
            self.g.update_node(run, actor=K, attrs={**({"flow": flow} if flow is not None else {}), **attrs})
        try:
            self.approve(run, cfg, actor=actor)
        except TeamError:
            self.cancel_run(run, "the grant was refused", actor=actor)
            raise
        return run

    def grant(self, run: str) -> dict[str, Any]:
        n = self.g.get_node(f"{run}:grant")
        if n is None or n["author"] != "user":
            raise TeamError(f"{run} has no grant")
        return n["attrs"]

    def runs(self, phase: str | None = None) -> list[dict[str, Any]]:
        out = [self.g.node(r[0]) for r in self.g.db.execute(
            "SELECT id FROM k_nodes WHERE type = 'run' ORDER BY created DESC")]
        return [r for r in out if phase is None or _attr(r, "phase") == phase]

    def set_phase(self, run: str, phase: str, **attrs: Any) -> None:
        self.g.update_node(run, actor=K, attrs={"phase": phase, **attrs})

    def cancel_run(self, run: str, why: str, *, actor: str) -> None:
        """Cancel every open agent (deepest first), then close the run with a result saying so."""
        with self.g.tx():
            r = self.g.node(run)
            if r["state"] != "open":
                return
            root = self.root(run)
            if root and self.g.node(root)["state"] == "open":
                self.cancel_agent(root, why, actor=actor)
            if not self._result(run):
                self._packet(run, frm=run, to=None, kind="exit", text=f"cancelled: {why}", refs=[],
                             actor=K, audience="user", outcome="cancelled")
            self.g.update_node(run, actor=K, attrs={"phase": "cancelled", "ended": _now()})
            self._close(run, actor)

    def request_cancel(self, run: str, why: str, *, by: str) -> None:
        """Ask for a run to stop: one still awaiting approval closes at once; a live one is cancelled
        by the runner, which holds its agents' leases."""
        r = self.g.node(run)
        if r["type"] != "run" or r["state"] != "open":
            raise TeamError(f"{run} is not an open run")
        if _attr(r, "phase") == "requested":
            self.cancel_run(run, why, actor=by)
            return
        self.g.update_node(run, actor=K, attrs={"cancel": why or "cancelled", "cancel_by": by})

    def _close(self, scope: str, actor: str) -> list[Any]:
        return scopes.close(self.g, scope, actor=actor)

    def close_run(self, run: str, *, actor: str = K) -> list[Any]:
        """Close the run (the gates decide) and apply the grant's retention."""
        with self.g.tx():
            warnings = self._close(run, actor)
            if _attr(self.g.node(run), "phase") not in ("cancelled", "failed"):
                self.g.update_node(run, actor=K, attrs={"phase": "done", "ended": _now()})
            self.retain(run)
        return warnings

    def _result(self, run: str) -> str | None:
        r = self.g.db.execute(
            "SELECT id FROM k_nodes WHERE type = 'packet' AND json_extract(attrs, '$.run') = ?"
            " AND json_extract(attrs, '$.audience') = 'user' ORDER BY created DESC LIMIT 1", (run,)).fetchone()
        return r[0] if r else None

    def result(self, run: str) -> dict[str, Any] | None:
        p = self._result(run)
        return self.g.node(p) if p else None

    # ── agents ───────────────────────────────────────────────────────────

    def root(self, run: str) -> str | None:
        for c in scopes.children(self.g, run):
            if c["type"] == "agent":
                return c["id"]
        return None

    def agents(self, run: str, state: str | None = None) -> list[dict[str, Any]]:
        return self._nodes("agent", run, state)

    def crewed(self, run: str) -> list[dict[str, Any]]:
        """The run's agents that call a model: all but a flow's conductor."""
        flow = _attr(self.g.node(run), "flow")
        return [a for a in self.agents(run) if not (flow and _attr(a, "parent") is None)]

    def free_slot(self, run: str, of: str = "") -> str | None:
        """A place no open agent holds; `of` "flow": the one kept for a flow's conductor."""
        r = self.g.db.execute(
            "SELECT s.id FROM k_nodes s WHERE s.type = 'slot' AND s.author = 'user'"
            " AND json_extract(s.attrs, '$.run') = ? AND coalesce(json_extract(s.attrs, '$.of'), '') = ?"
            " AND NOT EXISTS (SELECT 1 FROM k_edges e JOIN k_nodes a"
            " ON a.id = e.src WHERE e.type = 'occupies' AND e.dst = s.id AND a.state = 'open') ORDER BY s.id",
            (run, of)).fetchone()
        return r[0] if r else None

    def free_tickets(self, run: str, of: str = "") -> list[str]:
        """The tickets not used yet; `of` "flow": those kept for what a flow opens by itself."""
        return [r[0] for r in self.g.db.execute(
            "SELECT t.id FROM k_nodes t WHERE t.type = 'ticket' AND t.author = 'user'"
            " AND json_extract(t.attrs, '$.run') = ? AND coalesce(json_extract(t.attrs, '$.of'), '') = ?"
            " AND NOT EXISTS (SELECT 1 FROM k_edges e"
            " WHERE e.type = 'consumes' AND e.dst = t.id) ORDER BY t.id", (run, of))]

    @staticmethod
    def helper_on(up: dict[str, Any], model: str | None) -> tuple[str | None, str | None]:
        """The model and key of an agent that `up` spawns, naming `model` or none: what its block says
        (flows.helpers), or, outside a flow, the model named, on whichever route serves it."""
        on = _attr(up, "helpers")
        if not on:
            return model, None
        if not model or model == on["model"]:
            return on["model"], on["key"]
        if on.get("any"):
            return model, None
        raise TeamError(f"the agents you spawn run on {on['model']}: the user set that, so leave model out")

    def open_agent(self, run: str, *, role: str, goal: str, parent: str | None = None, model: str | None = None,
                   mode: str = "fresh", give: list[str] | None = None, context: str | None = None,
                   handoff: str | None = None, actor: str = "model", variant: str = "", key: str | None = None,
                   effort: str = "", helper_effort: str = "", helpers: dict[str, Any] | None = None,
                   own: bool = False) -> str:
        """Open an agent scope, claiming a free slot and an unused ticket. The kernel's gates decide:
        no slot, no ticket, too deep, or no grant raise ScopeRefused with the reasons. The agent
        starts on the first of the grant's routes for its role (with `model`, the first that runs it; with
        `key` too, on that key only). `effort` is its own level and `helper_effort` that of the agents it
        spawns, `helpers` what those run on (flows.helpers; a flow's block sets them); a spawned agent's
        come from its parent, never from the model. `own`: the flow opens it, on a ticket kept for that."""
        grant = self.grant(run)
        up = None if parent is None else self.g.node(parent)
        if up is not None and _attr(up, "helpers"):
            helpers = helpers or _attr(up, "helpers")
            if key is None:
                model, key = self.helper_on(up, model)
        if mode not in ("fresh", "split", "clone", "root"):
            raise TeamError("mode: fresh, split or clone")
        if role not in ROLES:
            raise TeamError(f"role: {', '.join(ROLES)}")
        routes = routes_for(grant, role, model, key)
        if not routes:
            have = ", ".join(f"{r['model']} ({'/'.join(r['roles'])})" for r in grant["routes"])
            raise TeamError(f"no route of the grant serves a {role}{' on ' + model if model else ''}; routes: {have}")
        i = routes[0]
        route = grant["routes"][i]
        ctx = context or grant["context"]
        ho = handoff or grant["handoff"]
        if ctx not in CONTEXT_LEVELS or ho not in HANDOFF_LEVELS:
            raise TeamError(f"context: {'|'.join(CONTEXT_LEVELS)}; handoff: {'|'.join(HANDOFF_LEVELS)}")
        depth = 0 if up is None else int(_attr(up, "depth", 0)) + 1
        if up is not None and _attr(up, "helper_effort"):  # its helpers', and theirs
            effort, helper_effort = effort or _attr(up, "helper_effort"), helper_effort or _attr(up, "helper_effort")
        # (a run approved before flows had their own places and tickets takes the ordinary ones)
        slot = (self.free_slot(run, "flow") if own and up is None else None) or self.free_slot(run)
        tickets = (self.free_tickets(run, "flow") if own else []) or self.free_tickets(run)
        aid = f"{run}:a{self._seq(run, 'a')}"
        links = ([("occupies", slot)] if slot else []) + ([("consumes", tickets[0])] if tickets else [])
        provider, label = route["key"].split("/", 1)
        with self.g.tx():
            scopes.open_scope(self.g, aid, "agent", actor=actor, parent_id=parent or run, content=goal.strip(),
                              links=links, attrs={
                                  "run": run, "role": role, "depth": depth, "parent": parent, "mode": mode,
                                  "variant": variant, "route": i, "routes": routes, "provider": provider,
                                  "key": label, "model": route["model"], "context": ctx, "handoff": ho,
                                  **{k: v for k, v in (("effort_own", effort), ("helper_effort", helper_effort),
                                                       ("helpers", helpers)) if v},
                                  "status": "ready", "steps": 0, "usage": {}, "created_at": _now(), "segment": 0,
                                  "transcript": f"transcripts/{aid.rsplit(':', 1)[1]}.jsonl"})
            if parent:
                self.g.link(parent, "spawned", aid, actor=K, attrs={"mode": mode})
                if mode == "clone":
                    for e in self.g.edges(src=parent, type_="holds"):
                        self.g.link(aid, "holds", e["dst"], actor=K, attrs=e["attrs"])
            for nid in give or []:
                self.hold(aid, nid, actor=K)
            if self.g.node(run)["attrs"].get("phase") == "approved":
                self.g.update_node(run, actor=K, attrs={"phase": "running", "started": _now()})
        return aid

    def queue_spawn(self, run: str, parent: str, spec: dict[str, Any], *, actor: str = "model") -> str:
        """A spawn while no slot is free: kept until one frees (the scheduler starts it)."""
        queued = len(self._nodes("spawn_request", run, "queued"))
        if queued >= len(self.free_tickets(run)):
            raise TeamError("no ticket left for another spawn: the grant's number of spawns is used up")
        rid = f"{run}:q{self._seq(run, 'q')}"
        self.g.put_node(rid, "spawn_request", actor=actor, state="queued",
                        attrs={"run": run, "parent": parent, "spec": spec, "queued_at": _now()})
        return rid

    def queued(self, run: str) -> list[dict[str, Any]]:
        return self._nodes("spawn_request", run, "queued")

    def mark_request(self, rid: str, state: str, **attrs: Any) -> None:
        self.g.update_node(rid, actor=K, state=state, attrs=attrs)

    def update_agent(self, aid: str, *, expect: int | None = None, **attrs: Any) -> dict[str, Any]:
        return self.g.update_node(aid, actor=K, expect=expect, attrs=attrs)

    def add_usage(self, aid: str, usage: dict[str, int]) -> dict[str, int]:
        n = self.g.node(aid)
        cur = dict(_attr(n, "usage", {}))
        for k, v in usage.items():
            if isinstance(v, (int, float)):
                cur[k] = cur.get(k, 0) + int(v)
        self.g.update_node(aid, actor=K, attrs={"usage": cur, "steps": int(_attr(n, "steps", 0)) + 1})
        return cur

    def run_usage(self, run: str) -> dict[str, int]:
        tot: dict[str, int] = {}
        for a in self.agents(run):
            for k, v in _attr(a, "usage", {}).items():
                tot[k] = tot.get(k, 0) + int(v)
        return tot

    def lease(self, aid: str, owner: str, ttl: float = 120.0) -> bool:
        """Take or renew the agent's lease (compare-and-swap); False if another runner holds it."""
        n = self.g.node(aid)
        held, until = _attr(n, "lease_owner"), float(_attr(n, "lease_until", 0) or 0)
        if held and held != owner and until > time.time():
            return False
        try:
            self.g.update_node(aid, actor=K, expect=n["version"],
                               attrs={"lease_owner": owner, "lease_until": time.time() + ttl})
        except KernelError:
            return False
        return True

    def release(self, aid: str, owner: str) -> None:
        n = self.g.node(aid)
        if _attr(n, "lease_owner") == owner:
            self.g.update_node(aid, actor=K, attrs={"lease_owner": None, "lease_until": None})

    def finish(self, aid: str, outcome: str, text: str, refs: list[str] | None = None, *,
               actor: str = "model") -> tuple[str, list[Any]]:
        """Write the exit packet (to the parent, or to the user for the root) and close the agent.
        If the gates refuse, nothing is written: the refusal says what is missing."""
        n = self.g.node(aid)
        run, parent = _attr(n, "run"), _attr(n, "parent")
        with self.g.tx():
            p = self._packet(run, frm=aid, to=parent, kind="exit", text=text, refs=refs or [], actor=actor,
                             audience=None if parent else "user", outcome=outcome)
            warnings = self._close(aid, actor)
            self.g.update_node(aid, actor=K, attrs={"status": "done" if outcome != "failed" else "failed",
                                                    "outcome": outcome, "ended": _now(),
                                                    "lease_owner": None, "lease_until": None})
        return p, warnings

    def cancel_agent(self, aid: str, why: str, *, actor: str) -> None:
        """Close an agent and its open descendants, deepest first, each with an exit packet saying it
        was cancelled (and its unread packets marked read, so nothing holds it open)."""
        with self.g.tx():
            for c in scopes.children(self.g, aid):
                if c["type"] == "agent" and c["state"] == "open":
                    self.cancel_agent(c["id"], why, actor=actor)
            n = self.g.node(aid)
            if n["state"] != "open":
                return
            for p in self.inbox(aid):
                self.g.update_node(p["id"], actor=K, state="read")
            q = self._nodes("spawn_request", _attr(n, "run"), "queued")
            for r in q:
                if _attr(r, "parent") == aid:
                    self.mark_request(r["id"], "dropped", why=f"parent cancelled: {why}")
            parent = _attr(n, "parent")
            self._packet(_attr(n, "run"), frm=aid, to=parent, kind="exit", text=f"cancelled: {why}", refs=[],
                         actor=K, audience=None if parent else "user", outcome="cancelled")
            self._close(aid, actor)
            self.g.update_node(aid, actor=K, attrs={"status": "cancelled", "outcome": "cancelled", "ended": _now(),
                                                    "lease_owner": None, "lease_until": None})

    def children(self, aid: str) -> list[dict[str, Any]]:
        return [self.g.node(e["dst"]) for e in self.g.edges(src=aid, type_="spawned")]

    def tree(self, run: str) -> list[dict[str, Any]]:
        """The agents as a nested list, each beside its siblings in the order they were opened: {id, role, status,
        provider, model, effort, asked, steps, usage, children}; effort is the level sent to the provider (None:
        none was set, "": the model took none) and asked the one set for the agent (effort_of): the two differ
        where its model has no such level. In a flow the top one is the conductor (`conductor`: it calls no
        model), and those under it the blocks as they ran: `block` its title, `visit` the how-manieth time,
        `team` whether it leads helpers, which are the agents under it. `began` and `ended` are when; `handed` what
        it handed in when it ended: {id, outcome, text (its first line), more}, the whole of it by `handin`."""
        try:
            grant = self.grant(run)
        except TeamError:
            grant = {}
        handed = {_attr(p, "from"): p for p in self._nodes("packet", run) if _attr(p, "kind") == "exit"}
        flow = _attr(self.g.node(run), "flow")
        titles = {s["id"]: s for s in (flow or {}).get("steps", [])}
        visits: dict[str, int] = {}

        def walk(scope: str) -> list[dict[str, Any]]:
            out = []
            kids = [self.g.node(c["id"]) for c in scopes.children(self.g, scope) if c["type"] == "agent"]
            for n in sorted(kids, key=lambda n: (len(n["id"]), n["id"])):  # a2 before a10
                step = titles.get(_attr(n, "step")) if flow else None
                if step:
                    visits[step["id"]] = visits.get(step["id"], 0) + 1
                out.append({"id": n["id"], "role": _attr(n, "role"), "state": n["state"],
                            "conductor": bool(flow and _attr(n, "parent") is None),
                            "block": step["title"] if step else None, "visit": visits[step["id"]] if step else None,
                            "team": bool(step and step.get("team")),
                            "status": _attr(n, "status"), "provider": _attr(n, "provider"),
                            "model": _attr(n, "model"), "effort": _attr(n, "effort"),
                            "asked": effort_of(grant, n), "steps": _attr(n, "steps", 0),
                            "usage": _attr(n, "usage", {}),
                            "goal": n["content"][:200], "began": _attr(n, "created_at"), "ended": _attr(n, "ended"),
                            "handed": first(handed.get(n["id"])), "children": walk(n["id"]),
                            # a chat's block (flows: reply): what it has written so far, its answer once shown, what it is
                            # at, what it has shown of its thinking, and the files of its answer — the pictures its model
                            # made — as a chat's turn has the files attached to it (local-inference U63 T112, site-frame C27)
                            **({"live": _attr(n, "live") or "", "reply": _attr(n, "reply"), "doing": _attr(n, "doing") or "",
                                "thinking": _attr(n, "thinking") or "", "files": _files(n)} if _attr(n, "chat") else {})})
            return out

        def first(p: dict[str, Any] | None) -> dict[str, Any] | None:
            if p is None:
                return None
            text = p["content"].strip()
            line = next((x.strip(" #*") for x in text.splitlines() if x.strip(" #*")), "")
            return {"id": p["id"].rsplit(":", 1)[1], "outcome": _attr(p, "outcome"), "text": line[:200], "more": line[:200] != text}

        return walk(run)

    def handin(self, run: str, pid: str) -> dict[str, Any]:
        """What one agent of the run handed in, whole: {id, from, at, outcome, text, notes}."""
        p = self.g.get_node(f"{run}:{pid}")
        if p is None or p["type"] != "packet" or _attr(p, "run") != run:
            raise TeamError(f"{pid} is not something handed in in this run")
        return {"id": pid, "from": _attr(p, "from"), "at": _attr(p, "at"), "outcome": _attr(p, "outcome"), "text": p["content"],
                "notes": self.carried(p["id"])}

    # ── knowledge ────────────────────────────────────────────────────────

    def note(self, run: str, by: str, text: str, *, kind: str = "finding", refs: list[str] | None = None,
             pin: bool = False, post: bool = False, actor: str = "model", title: str = "") -> str:
        """Record a note (or find the identical one already in the run), put it in the author's
        working set, and optionally share it on the run's board."""
        if kind not in NOTE_KINDS:
            raise TeamError(f"note kind: {'|'.join(NOTE_KINDS)}")
        if not text.strip():
            raise TeamError("an empty note")
        sha = _sha(text)
        r = self.g.db.execute(
            "SELECT id FROM k_nodes WHERE type = 'note' AND json_extract(attrs, '$.run') = ?"
            " AND json_extract(attrs, '$.sha') = ?", (run, sha)).fetchone()
        with self.g.tx():
            if r:
                nid = r[0]
            else:
                nid = f"{run}:n{self._seq(run, 'n')}"
                a = self.g.node(by) if by != run else None
                self.g.put_node(nid, "note", actor=actor, state="proposed", content=text.strip(), attrs={
                    "run": run, "by": by, "kind": kind, "sha": sha, "title": title or _title(text),
                    "provider": _attr(a, "provider") if a else None, "model": _attr(a, "model") if a else None,
                    "at": _now()})
                for ref in refs or []:
                    if self.g.get_node(ref) is not None:
                        self.g.link(nid, "derived_from", ref, actor=actor)
            if by != run:
                self.hold(by, nid, pin=pin, actor=K)
            if post:
                self.g.link(nid, "posted", run, actor=actor)
        return nid

    def hold(self, aid: str, nid: str, *, pin: bool = False, actor: str = K) -> None:
        if self.g.node(nid)["type"] not in ("note", "artifact"):
            raise TeamError(f"{nid} is not a note or artifact")
        if self._run_of(nid) != self._run_of(aid):
            raise TeamError(f"{nid} belongs to another run")
        old = [e for e in self.g.edges(src=aid, type_="holds", dst=nid)]
        keep_pin = bool(old and old[0]["attrs"].get("pin"))
        self.g.link(aid, "holds", nid, actor=actor, attrs={"pin": pin or keep_pin, "at": _now()})

    def unhold(self, aid: str, nid: str) -> None:
        self.g.unlink(aid, "holds", nid, actor=K)

    def pin(self, aid: str, nid: str, pin: bool = True) -> None:
        self.g.link(aid, "holds", nid, actor=K, attrs={"pin": pin, "at": _now()})

    def held(self, aid: str) -> list[tuple[dict[str, Any], bool]]:
        out = []
        for e in self.g.edges(src=aid, type_="holds"):
            n = self.g.get_node(e["dst"])
            if n is not None and n["state"] not in ("retired", "superseded"):
                out.append((n, bool(e["attrs"].get("pin"))))
        out.sort(key=lambda x: _written(x[0]))
        return out

    def post(self, nid: str, *, actor: str = "model") -> None:
        self.g.link(nid, "posted", self._run_of(nid), actor=actor)

    def board(self, run: str) -> list[dict[str, Any]]:
        """The notes shared with the run, in the order they were written."""
        notes = [self.g.node(e["src"]) for e in self.g.edges(dst=run, type_="posted")]
        return sorted((n for n in notes if n["state"] not in ("retired", "superseded")), key=_written)

    def rests_on(self, nid: str) -> list[dict[str, Any]]:
        """The notes (and files) a note was written from, in the order they were written."""
        return sorted((self.g.node(e["dst"]) for e in self.g.edges(src=nid, type_="derived_from")), key=_written)

    def verify(self, nid: str, by: str, verdict: str, evidence: str, *, actor: str = "model") -> dict[str, Any]:
        if verdict not in ("verified", "disputed"):
            raise TeamError("verdict: verified or disputed")
        n = self.g.node(nid)
        if n["type"] != "note":
            raise TeamError(f"{nid} is not a note")
        if verdict == "verified" and _attr(n, "by") == by:
            raise TeamError(f"{nid} was written by {by}: another agent must verify it")
        return self.g.update_node(nid, actor=actor, state=verdict,
                                  attrs={"verified_by": by, "evidence": evidence, "verified_at": _now()})

    def retire(self, nid: str, why: str, *, actor: str = "model", superseded_by: str | None = None) -> None:
        self.g.update_node(nid, actor=actor, state="superseded" if superseded_by else "retired",
                           attrs={"retired_why": why, "superseded_by": superseded_by})

    def recall(self, run: str, query: str, *, agent: str | None = None, limit: int = 8,
               include_retired: bool = False) -> list[dict[str, Any]]:
        """Notes of the run ranked by how many query words they contain (title counts double);
        held notes of `agent` first among equals."""
        words = [w for w in re.findall(r"\w{2,}", query.lower())]
        held = {n["id"] for n, _ in self.held(agent)} if agent else set()
        scored = []
        for n in self._nodes("note", run):
            if not include_retired and n["state"] in ("retired", "superseded"):
                continue
            text, title = n["content"].lower(), str(_attr(n, "title", "")).lower()
            score = sum(text.count(w) + 2 * title.count(w) for w in words) if words else 1
            if score:
                scored.append((-score, n["id"] not in held, n["id"], n))
        scored.sort(key=lambda x: x[:3])
        return [x[3] for x in scored[:limit]]

    # ── messages ─────────────────────────────────────────────────────────

    def _packet(self, run: str, *, frm: str, to: str | None, kind: str, text: str, refs: list[str], actor: str,
                audience: str | None = None, outcome: str | None = None, handoff: str | None = None) -> str:
        pid = f"{run}:p{self._seq(run, 'p')}"
        self.g.put_node(pid, "packet", actor=actor, state="sent", content=text, attrs={
            "run": run, "from": frm, "kind": kind, "audience": audience, "outcome": outcome,
            "handoff": handoff, "at": _now()})
        if to:
            self.g.link(pid, "to", to, actor=actor)
        for ref in refs:
            n = self.g.get_node(ref)
            if n is None or n["type"] not in ("note", "artifact"):
                raise TeamError(f"{ref} is not a note or artifact of this run")
            self.g.link(pid, "carries", ref, actor=actor)
        return pid

    def send(self, frm: str, to: str, text: str, refs: list[str] | None = None, *, handoff: str = "refs",
             actor: str = "model") -> str:
        run = self._run_of(frm)
        if self._run_of(to) != run:
            raise TeamError(f"{to} is in another run")
        if self.g.node(to)["type"] != "agent":
            raise TeamError(f"{to} is not an agent")
        with self.g.tx():
            return self._packet(run, frm=frm, to=to, kind="message", text=text, refs=refs or [], actor=actor,
                                handoff=handoff)

    def inbox(self, aid: str, *, unread: bool = True) -> list[dict[str, Any]]:
        out = []
        for e in self.g.edges(dst=aid, type_="to"):
            p = self.g.node(e["src"])
            if p["type"] == "packet" and (not unread or p["state"] == "sent"):
                out.append(p)
        out.sort(key=lambda p: p["created"])
        return out

    def read(self, aid: str, pid: str) -> dict[str, Any]:
        """Mark a packet read and put the notes it carries in the reader's working set."""
        p = self.g.node(pid)
        if not any(e["dst"] == aid for e in self.g.edges(src=pid, type_="to")):
            raise TeamError(f"{pid} is not addressed to {aid}")
        with self.g.tx():
            for e in self.g.edges(src=pid, type_="carries"):
                self.hold(aid, e["dst"], actor=K)
            self.g.update_node(pid, actor=K, state="read")
        return p

    def carried(self, pid: str) -> list[dict[str, Any]]:
        return sorted((self.g.node(e["dst"]) for e in self.g.edges(src=pid, type_="carries")), key=_written)

    # ── artifacts ────────────────────────────────────────────────────────

    def artifact(self, run: str, by: str, path: str, sha256: str, size: int, *, actor: str = "model") -> str:
        fid = f"{run}:f{self._seq(run, 'f')}"
        with self.g.tx():
            self.g.put_node(fid, "artifact", actor=actor, content=path, attrs={
                "run": run, "by": by, "path": path, "sha256": sha256, "size": size, "at": _now()})
            self.hold(by, fid, actor=K)
        return fid

    # ── retention ────────────────────────────────────────────────────────

    def retain(self, run: str, level: str | None = None) -> dict[str, int]:
        """After a run: keep what the retention level keeps live, retire (or, for purge, delete)
        the rest. Returns counts."""
        try:
            level = level or self.grant(run)["retention"]
        except TeamError:
            level = level or "verified"
        exits = {p["id"] for p in self._nodes("packet", run) if _attr(p, "kind") == "exit"}
        carried = {e["dst"] for p in exits for e in self.g.edges(src=p, type_="carries")}
        pinned = {r[0] for r in self.g.db.execute(
            "SELECT e.dst FROM k_edges e JOIN k_nodes n ON n.id = e.dst WHERE e.type = 'holds'"
            " AND json_extract(e.attrs, '$.pin') = 1 AND json_extract(n.attrs, '$.run') = ?", (run,))}
        counts = {"kept": 0, "retired": 0, "deleted": 0}
        with self.g.tx():
            for n in self._nodes("note", run):
                if n["state"] in ("retired", "superseded"):
                    continue
                keep = (level == "all" or n["id"] in carried
                        or (level == "verified" and (n["state"] == "verified" or n["id"] in pinned)))
                if keep:
                    counts["kept"] += 1
                elif level == "purge":
                    self.g.delete_node(n["id"], actor=K)
                    counts["deleted"] += 1
                else:
                    self.g.update_node(n["id"], actor=K, state="retired", attrs={"retired_why": f"retention {level}"})
                    counts["retired"] += 1
            self.g.update_node(run, actor=K, attrs={"retention": {"level": level, **counts}})
        return counts


def _files(n: dict[str, Any]) -> list[dict[str, Any]]:
    """The files of a chat's block's answer, as a chat's turn has its files: {path under /work, name, type, size}. An agent
    kept before 0.45 names its pictures as paths (`drawn`): they are read in that form, the size not known (0)."""
    if _attr(n, "files"):
        return [dict(x) for x in _attr(n, "files")]
    out = []
    for p in _attr(n, "drawn") or []:
        name = str(p).rsplit("/", 1)[-1]
        end = name.rsplit(".", 1)[-1].lower() if "." in name else "png"
        out.append({"path": str(p).removeprefix("/work/"), "name": name, "type": f"image/{'jpeg' if end == 'jpg' else end}", "size": 0})
    return out


def check_grant(grant: dict[str, Any]) -> dict[str, Any]:
    """A grant as it would be approved: the defaults filled in, every value checked (a preset is
    checked the same way when it is saved, so a schedule never fires a grant that cannot be)."""
    cfg = {**DEFAULT_GRANT, **{k: v for k, v in grant.items() if k in DEFAULT_GRANT}}
    for k in ("max_agents", "max_spawns", "max_depth", "max_steps", "max_tokens", "disk_mb"):
        try:
            v = float(str(cfg[k]).strip().replace(",", ""))  # 4, "4", "4.0" and "1,024" are all whole numbers
        except (TypeError, ValueError) as e:
            raise TeamError(f"{k}: a number") from e
        if not v.is_integer():
            raise TeamError(f"{k}: a whole number")
        cfg[k] = int(v)
    if not 1 <= cfg["max_steps"] <= 1000 or cfg["max_tokens"] < 0:
        raise TeamError("max_steps 1–1000; max_tokens 0 (no limit) or more")
    for k, what in (("max_cost", "USD"), ("sh_wait", "seconds; 0: the command's own bound")):
        try:
            cfg[k] = float(str(cfg[k]).strip().replace(",", "") or 0)
        except (TypeError, ValueError) as e:
            raise TeamError(f"{k}: a number ({what})") from e
        if not 0 <= cfg[k] < float("inf"):
            raise TeamError(f"{k}: 0 or more ({what})")
    cfg["effort"] = check_effort(cfg["effort"])
    cfg["routes"] = check_routes(cfg["routes"])
    if not (1 <= cfg["max_agents"] <= 64 and 1 <= cfg["max_spawns"] <= 1024 and 0 <= cfg["max_depth"] <= 16):
        raise TeamError("limits out of range: 1–64 agents at once, 1–1024 spawns, depth 0–16")
    if cfg["max_spawns"] < cfg["max_agents"]:
        cfg["max_spawns"] = cfg["max_agents"]
    if cfg["context"] not in CONTEXT_LEVELS or cfg["handoff"] not in HANDOFF_LEVELS \
            or cfg["retention"] not in RETENTION_LEVELS:
        raise TeamError("pruning levels: context " + "|".join(CONTEXT_LEVELS) + ", handoff "
                        + "|".join(HANDOFF_LEVELS) + ", retention " + "|".join(RETENTION_LEVELS))
    return cfg


def check_effort(level: Any, where: str = "") -> str:
    """An effort level as it is kept, or "" (not set there)."""
    level = str(level or "").strip().lower()
    if level not in EFFORTS:
        raise TeamError(f"{where}effort: {'|'.join(e or '(default)' for e in EFFORTS)}")
    return level


def effort_of(grant: dict[str, Any], agent: dict[str, Any], route: int | None = None) -> str:
    """The effort level set for an agent: its own (its block's, or its block's for helpers), else that of the
    route it is on, else the run's; "" leaves the provider's default. What is sent is the nearest the model takes."""
    routes = grant.get("routes") or []
    i = int(_attr(agent, "route", 0)) if route is None else route
    on = routes[i] if 0 <= i < len(routes) else {}
    return _attr(agent, "effort_own") or on.get("effort") or grant.get("effort") or ""


def check_routes(routes: Any) -> list[dict[str, Any]]:
    """The routing policy as the grant keeps it: each route a key ('provider/label'), a model, the roles it
    serves ('*' for all) and, where it sets one, their effort; at least one serves the lead (the root agent)."""
    from .keys import KeyError_, split_ref

    if not isinstance(routes, list) or not routes:
        raise TeamError("a grant names at least one route: a key, a model and the roles it serves")
    if len(routes) > MAX_ROUTES:
        raise TeamError(f"at most {MAX_ROUTES} routes")
    out = []
    for r in routes:
        if not isinstance(r, dict):
            raise TeamError("a route is {key, model, roles}")
        try:
            split_ref(str(r.get("key", "")))
        except KeyError_ as e:
            raise TeamError(str(e)) from e
        model = str(r.get("model", "")).strip()
        if not model or len(model) > 200 or any(c.isspace() for c in model):
            raise TeamError(f"route {r.get('key')}: a model name")
        roles = r.get("roles") or ["*"]
        roles = list(ROLES) if "*" in roles else [x for x in ROLES if x in roles]
        if not roles:
            raise TeamError(f"route {r['key']} {model}: roles among {', '.join(ROLES)}")
        effort = check_effort(r.get("effort"), f"route {r['key']} {model}: ")
        out.append({"key": r["key"], "model": model, "roles": roles, **({"effort": effort} if effort else {})})
    if not any("lead" in r["roles"] for r in out):
        raise TeamError("no route serves the lead (the agent that starts the run)")
    return out


def routes_for(grant: dict[str, Any], role: str, model: str | None = None, key: str | None = None) -> list[int]:
    """The grant's routes for a role, in order (indices); with `model` (and `key`), those that run it."""
    return [i for i, r in enumerate(grant["routes"]) if role in r["roles"] and (model is None or r["model"] == model)
            and (key is None or r["key"] == key)]


def _title(text: str) -> str:
    line = text.strip().splitlines()[0]
    return line[:80]


def render_note(n: dict[str, Any], *, full: bool = True) -> str:
    a = n["attrs"]
    head = f"[{n['id']}] ({a.get('kind')}, {n['state']}, by {a.get('by', '?').rsplit(':', 1)[-1]})"
    return f"{head} {n['content'] if full else a.get('title', '')}"


def dumps(x: Any) -> str:
    return json.dumps(x, ensure_ascii=False, indent=1, default=str)


__all__ = ["CONTAINS", "Team", "TeamError", "render_note"]
