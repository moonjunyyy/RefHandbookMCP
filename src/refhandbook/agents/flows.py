"""Flows: a run drawn as blocks and arrows (docs/agents.md "Flows").

A block is one agent: a title, a key and model of the user's, and a command (what it is told to do).
A plain block's agent works alone. A team block's leads: it may split its command among helpers it
spawns, and returns one result. The user says what the helpers run on (`helper_key`, `helper_model`):
nothing said, the block's own key and model; "*", any model of the flow, by the agent's own choice.
An arrow from A to B is a next action, named (a label, e.g. "검토 필요", "완료"); one that leads nowhere
(`to`: "") leads to the end of the run. When a block's agent finishes, it chooses which of its arrows
to follow (finish(next=<label>)); with one arrow there is nothing to choose, with none the flow ends
there. The block the arrow leads to gets the previous block's result (its text, and the notes it
carried) after its own command. Arrows may lead back: a block runs at most `max_visits` times in a
run, and the flow stops when one would run once more. A flow drawn with no end at all (`endless`) can
be ended by any block that has come round again: it is offered the end beside its arrows (`ways`).
A block may set how hard its agent thinks (`effort`), and a team block that of its helpers
(`helper_effort`); one that does not leaves it to the run's (team.effort_of).

A run with a flow is conducted, not led: its root agent is the crew's conductor, which never calls a
model. The run's routing is the blocks' keys and models; the user sets only the limits and levels.
The limits on agents are the helpers' and the blocks' at work: the conductor has a place of its own,
and every block has a ticket for each time it may run (`own_tickets`), which no helper can take.

Every preset is a flow; a goal with a routing table (a preset or run of before flows, or a run Claude
asked for) reads as a flow of one team block (from_grant), so all of them open in the same editor.
"""

from __future__ import annotations

import datetime as dt
import math
import re
from typing import Any

from portal.i18n import t

from .providers import GEMINI_IMAGE, GEMINI_SAFETY
from .team import ROLES, TeamError, check_effort, check_grant

STEP_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
MAX_STEPS = 32
MAX_VISITS = 20
EFFORT_FIELDS = ("effort", "helper_effort")  # kept on a block only where it sets one
ANY = "*"  # a team block's helper_model: whichever of the flow's models its agent names
END = "end"  # what an agent may call the end of the run, whatever the arrow to it is named


def check(flow: Any, keys: set[str] | None = None) -> dict[str, Any]:
    """The flow as it is kept: every block and arrow checked against each other (and, given the user's
    keys, every block's key)."""
    if not isinstance(flow, dict):
        raise TeamError("a flow is {steps, edges, start}")
    steps_in, edges_in = flow.get("steps"), flow.get("edges") or []
    if not isinstance(steps_in, list) or not steps_in:
        raise TeamError("a flow has at least one block")
    if len(steps_in) > MAX_STEPS:
        raise TeamError(f"at most {MAX_STEPS} blocks")
    steps, ids = [], set()
    for i, s in enumerate(steps_in):
        if not isinstance(s, dict):
            raise TeamError(f"block {i + 1}: an object")
        sid = str(s.get("id", "")).strip()
        if not STEP_ID.match(sid) or sid in ids:
            raise TeamError(f"block {i + 1}: a unique id (lowercase letters, digits, _ -)")
        ids.add(sid)
        title = str(s.get("title", "")).strip()[:80] or sid
        key = str(s.get("key", "")).strip()
        if "/" not in key:
            raise TeamError(f"block {title}: a key")
        if keys is not None and key not in keys:
            raise TeamError(f"block {title}: {key} is not a key you registered")
        model = str(s.get("model", "")).strip()
        if not model or len(model) > 200 or any(c.isspace() for c in model):
            raise TeamError(f"block {title}: a model")
        command = str(s.get("command", "")).strip()
        if not command:
            raise TeamError(f"block {title}: a command (what it is told to do)")
        levels = {k: check_effort(s.get(k), f"block {title}: ") for k in EFFORT_FIELDS}
        handbook = _handbook(s.get("handbook"), title)
        pictures = _pictures(s.get("pictures"), title)
        reply = _reply(s.get("reply"), title)
        safety = _safety(s.get("safety"), title)
        image = _image(s.get("image"), title)
        sampling = _sampling(s.get("sampling"), title)
        steps.append({"id": sid, "title": title, "key": key, "model": model, "command": command[:8000],
                      "team": bool(s.get("team")), "x": _num(s.get("x")), "y": _num(s.get("y")),
                      **{k: v for k, v in levels.items() if v}, **(_helpers(s, title, keys) if s.get("team") else {}),
                      **({"handbook": handbook} if handbook is not None else {}),
                      **({"reply": reply} if reply is not None else {}), **({"pictures": pictures} if pictures else {}),
                      **({"safety": safety} if safety else {}), **({"image": image} if image else {}),
                      **({"sampling": sampling} if sampling else {})})
    titles = {s["id"]: s["title"] for s in steps}
    edges, seen = [], set()
    for e in edges_in if isinstance(edges_in, list) else []:
        a, b = str((e or {}).get("from", "")), str((e or {}).get("to") or "")
        if a not in ids or (b and b not in ids):
            raise TeamError(f"an arrow {a or '?'} → {b or '?'} joins blocks that are not in the flow")
        label = " ".join(str((e or {}).get("label", "")).split())[:60] or (titles[b] if b else t("끝"))
        if (a, label.lower()) in seen:
            raise TeamError(f"two arrows out of {titles[a]} are both named {label!r}")
        seen.add((a, label.lower()))
        edges.append({"from": a, "to": b, "label": label})
    start = str(flow.get("start") or steps[0]["id"])
    if start not in ids:
        raise TeamError(f"the start block {start!r} is not in the flow")
    try:
        visits = int(flow.get("max_visits") or 3)
    except (TypeError, ValueError) as e:
        raise TeamError("max_visits: a number") from e
    if not 1 <= visits <= MAX_VISITS:
        raise TeamError(f"max_visits: 1–{MAX_VISITS}")
    return {"steps": steps, "edges": edges, "start": start, "max_visits": visits}


SESSION_ID = re.compile(r"^S\d+-[0-9a-f]{6}$")  # kernel/sessions.open
MAX_SAID = 2000


def _handbook(v: Any, title: str) -> dict[str, str] | None:
    """Whether the block's agent works in a RefHandbook session (agents/crew.py: the runner opens it as start does, and ends
    it when the agent ends): not said or false, none; true, a new conversation; {session, said}, going on from that
    conversation's last session, with the user's words for its intake (the site's chat, docs/inference.md §6)."""
    if v is None or v is False:
        return None
    if v is True:
        return {}
    if not isinstance(v, dict) or set(v) - {"session", "said"}:
        raise TeamError(f"block {title}: handbook is true, or {{session, said}}")
    session, said = str(v.get("session") or "").strip(), str(v.get("said") or "").strip()
    if session and not SESSION_ID.match(session):
        raise TeamError(f"block {title}: handbook's session is a session's id (S12-ab34cd), or nothing")
    return {**({"session": session} if session else {}), **({"said": said[:MAX_SAID]} if said else {})}


def _reply(v: Any, title: str) -> dict[str, Any] | None:
    """Whether the block is a chat's (docs/agents.md: its answer shown by the reply tool, its turns streamed), and how:
    every, the seconds between two writes of what it has written so far (0: at each piece); thinking, whether it is
    asked to show its thinking; reply_by, the model turn from which a block that has not replied is asked for its answer
    with every result (0: never). The caller says them (the chat: its app's [values] and the conversation's settings,
    docs/inference.md §6); the runner has none of its own (local-inference U69)."""
    if v is None or v is False:
        return None
    if v is True:
        v = {}
    if not isinstance(v, dict) or set(v) - {"every", "thinking", "reply_by"}:
        raise TeamError(f"block {title}: reply is true, or {{every, thinking, reply_by}}")
    every, thinking = v.get("every", 0), v.get("thinking", False)
    if isinstance(every, bool) or not isinstance(every, (int, float)) or not math.isfinite(every) or every < 0:
        raise TeamError(f"block {title}: reply's every is the seconds between two writes, 0 or more")
    if not isinstance(thinking, bool):
        raise TeamError(f"block {title}: reply's thinking is true or false")
    turns = {}
    for k in ("reply_by",):
        n = v.get(k, 0)
        if isinstance(n, bool) or not isinstance(n, (int, float)) or not float(n).is_integer() or n < 0:
            raise TeamError(f"block {title}: reply's {k} is a number of model turns, 0 (none) or more")
        turns[k] = int(n)
    return {"every": float(every), "thinking": thinking, **turns}


MAX_PICTURES = 8  # the runner's bound on what one block is shown with its brief, as MAX_STEPS is on a flow's blocks


def _safety(v: Any, title: str) -> dict[str, str]:
    """What the block asks of Gemini's safety filters (providers.GEMINI_SAFETY): a threshold for each category it sets,
    the others left to the model's default. A provider other than Gemini has nothing of the kind, and is sent none."""
    if not v:
        return {}
    cats, levels = GEMINI_SAFETY["categories"], GEMINI_SAFETY["thresholds"]
    if not isinstance(v, dict) or not all(c in cats and x in levels for c, x in v.items()):
        raise TeamError(f"block {title}: safety is {{category: threshold}}, of {', '.join(cats)} and {', '.join(levels)}")
    return {c: v[c] for c in cats if c in v}


def _image(v: Any, title: str) -> dict[str, str]:
    """What the block asks of the pictures its model makes (providers.GEMINI_IMAGE): the aspect ratio and the size it sets,
    the others left to the model's default (local-inference T117). A provider other than Gemini is sent none."""
    if not v:
        return {}
    if not isinstance(v, dict) or not all(k in GEMINI_IMAGE and x in GEMINI_IMAGE[k] for k, x in v.items()):
        raise TeamError(f"block {title}: image is {{" + ", ".join(f"{k}: {' | '.join(xs)}" for k, xs in GEMINI_IMAGE.items()) + "}")
    return {k: v[k] for k in GEMINI_IMAGE if k in v}


SAMPLING = {"temperature": (0.0, 2.0), "top_p": (0.0, 1.0), "max_output": (1, 200_000)}


def _sampling(v: Any, title: str) -> dict[str, float | int]:
    """How the block's model samples (the site's chat: its settings' temperature, top_p and most tokens, docs/inference.md
    §6): the ones it sets, in their ranges; one not set is the provider's own (max_output: providers.Options'). A model
    that refuses one (a 400 naming it) is sent the others (providers.Adapter._yielded)."""
    if not v:
        return {}
    if not isinstance(v, dict) or set(v) - set(SAMPLING):
        raise TeamError(f"block {title}: sampling is {{temperature, top_p, max_output}}")
    out: dict[str, float | int] = {}
    for k, (lo, hi) in SAMPLING.items():
        x = v.get(k)
        if x is None:
            continue
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or not lo <= x <= hi \
                or (k == "max_output" and x != int(x)):
            raise TeamError(f"block {title}: sampling's {k} is a {'whole ' if k == 'max_output' else ''}number from {lo} to {hi}")
        out[k] = int(x) if k == "max_output" else float(x)
    return out


def _pictures(v: Any, title: str) -> list[str]:
    """The workspace's files the block's agent is shown with its brief (the site's chat: what a turn attached,
    docs/inference.md §6), at most MAX_PICTURES: a path of /work, or one relative to the run's directory."""
    if not v:
        return []
    if not isinstance(v, list) or len(v) > MAX_PICTURES or not all(isinstance(x, str) and x.strip() for x in v):
        raise TeamError(f"block {title}: pictures is a list of at most {MAX_PICTURES} paths")
    out = [x.strip() for x in v]
    if any(".." in x.split("/") or (x.startswith("/") and not x.startswith("/work/")) for x in out):
        raise TeamError(f"block {title}: a picture is a path of the workspace (/work/…)")
    return out


def _helpers(s: dict[str, Any], title: str, keys: set[str] | None) -> dict[str, str]:
    """What a team block's helpers run on, as it is kept: nothing where it is the block's own."""
    key, model = str(s.get("helper_key") or "").strip(), str(s.get("helper_model") or "").strip()
    if model == ANY:
        return {"helper_model": ANY}
    if not key and not model:
        return {}
    if "/" not in key:
        raise TeamError(f"block {title}: a key for its helpers")
    if keys is not None and key not in keys:
        raise TeamError(f"block {title}: {key} is not a key you registered")
    if not model or len(model) > 200 or any(c.isspace() for c in model):
        raise TeamError(f"block {title}: a model for its helpers")
    return {"helper_key": key, "helper_model": model}


def fill(goal: str, at: dt.datetime) -> str:
    """The goal with {date}, {time} and {datetime} filled in (only these: a goal is not a format string)."""
    for k, v in (("{datetime}", at.strftime("%Y-%m-%d %H:%M")), ("{date}", at.strftime("%Y-%m-%d")),
                 ("{time}", at.strftime("%H:%M"))):
        goal = goal.replace(k, v)
    return goal


def dated(flow: dict[str, Any], at: dt.datetime) -> dict[str, Any]:
    """The flow as it runs at `at`: each block's command with {date}, {time} and {datetime} filled in."""
    return {**flow, "steps": [{**s, "command": fill(s.get("command", ""), at)} for s in flow["steps"]]}


def from_grant(goal: str, grant: dict[str, Any] | None) -> dict[str, Any]:
    """A goal and a routing table as a flow: one team block on the route that leads (the first route
    serving the lead, else the first), told the goal. Not checked: a grant with no route gives a
    block with no key or model, for the user to choose."""
    routes = (grant or {}).get("routes") or []
    serves = lambda role: next((r for r in routes if role in r.get("roles", []) or "*" in r.get("roles", [])), {})  # noqa: E731
    lead = serves("lead") or (routes[0] if routes else {})
    worker = serves("worker")
    levels = {"effort": lead.get("effort"), "helper_effort": worker.get("effort")}
    if worker and (worker.get("key"), worker.get("model")) != (lead.get("key"), lead.get("model")):
        levels.update(helper_key=worker.get("key"), helper_model=worker.get("model"))
    return {"steps": [{"id": "main", "title": t("실행"), "key": lead.get("key", ""), "model": lead.get("model", ""),
                       "command": goal.strip(), "team": True, "x": 40.0, "y": 60.0, **{k: v for k, v in levels.items() if v}}],
            "edges": [], "start": "main", "max_visits": 3}


def limits(grant: dict[str, Any] | None) -> dict[str, Any]:
    """A grant without its routing and its bookkeeping: what a flow's run is given besides its blocks."""
    return {k: v for k, v in (grant or {}).items() if k not in ("routes", "run", "approved")}


def _num(v: Any) -> float:
    try:
        return round(float(v), 1)
    except (TypeError, ValueError):
        return 0.0


def routes(flow: dict[str, Any]) -> list[dict[str, Any]]:
    """The run's routing: each distinct key and model of the blocks and their helpers, for any role. It lists
    what may be used; which agent runs on which is each block's own to say (helpers)."""
    out, seen = [], set()
    for s in flow["steps"]:
        for key, model in ((s["key"], s["model"]), (s.get("helper_key"), s.get("helper_model"))):
            if key and (key, model) not in seen:
                seen.add((key, model))
                out.append({"key": key, "model": model, "roles": list(ROLES)})
    return out


def helpers(s: dict[str, Any]) -> dict[str, Any] | None:
    """What the agents a block's agent spawns run on: {key, model}, with any=True where it may name another of
    the flow's models; None for a plain block, which works alone."""
    if not s.get("team"):
        return None
    if s.get("helper_key"):
        return {"key": s["helper_key"], "model": s["helper_model"]}
    return {"key": s["key"], "model": s["model"], **({"any": True} if s.get("helper_model") == ANY else {})}


def own_tickets(flow: dict[str, Any]) -> int:
    """The agents a flow opens by itself: its conductor, and each block as often as it may run."""
    return len(flow["steps"]) * flow["max_visits"] + 1


def fit(grant: dict[str, Any], flow: dict[str, Any]) -> dict[str, Any]:
    """The grant a flow runs under, checked: its blocks' routing, and room for a block (one level below the
    conductor) and, where one is a team, a helper beside it. The user's limits stand where they are larger;
    the conductor's place and the blocks' tickets come on top of them (Team.approve), so fitting a grant
    that was fitted changes nothing."""
    cfg = check_grant({**grant, "routes": routes(flow)})
    least = 2 if any(s.get("team") for s in flow["steps"]) else 1
    return check_grant({**cfg, "max_agents": max(cfg["max_agents"], least), "max_depth": max(cfg["max_depth"], least)})


def step(flow: dict[str, Any], sid: str) -> dict[str, Any]:
    return next(s for s in flow["steps"] if s["id"] == sid)


def outs(flow: dict[str, Any], sid: str) -> list[dict[str, str]]:
    return [e for e in flow["edges"] if e["from"] == sid]


def endless(flow: dict[str, Any]) -> bool:
    """Whether no block that can be reached ends the run: each has an arrow out, and none leads to the end."""
    seen, todo = set(), [flow["start"]]
    while todo:
        sid = todo.pop()
        if sid in seen:
            continue
        seen.add(sid)
        out = outs(flow, sid)
        if not out or any(not e["to"] for e in out):
            return False
        todo += [e["to"] for e in out]
    return True


def ways(flow: dict[str, Any], sid: str, visit: int = 1) -> list[dict[str, str]]:
    """Where a block's agent may go on its `visit`-th time: its arrows, and the end of the run when the flow is
    drawn with none and has come round to it again."""
    out = outs(flow, sid)
    if visit > 1 and endless(flow):
        label = t("끝")
        while any(e["label"].lower() == label.lower() for e in out):  # an arrow has the word already
            label += "!"
        return [*out, {"from": sid, "to": "", "label": label}]
    return out


def choose(flow: dict[str, Any], sid: str, choice: str | None, visit: int = 1) -> dict[str, str] | None:
    """The way out of a block its agent named; with nothing said, its only arrow; None: no such way, or no arrow."""
    want = " ".join((choice or "").split()).lower()
    if want:
        got = next((e for e in ways(flow, sid, visit) if e["label"].lower() == want), None)
        if got is not None:
            return got
    out = outs(flow, sid)
    return out[0] if len(out) == 1 else None
