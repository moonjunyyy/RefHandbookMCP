"""The capability tools: `cap` for every kind of record, and for the sandbox its shell and its files —

    shell   a command line in a container, everything that is done there: look, find, move, build, compute
    files   read, write, upload, download: what crosses its edge, by the paths the container sees
    job     what a command line or a script that is still going, or has ended, came to
    run     a script that is kept under a name (cap kind script), its inputs and outputs declared by its form

What is strict is what others rely on: a container reaches what the user granted it and no more, a wider grant
waits for them, a named test is judged by the server on a condition fixed beforehand. A command line declares
nothing, and how a path or a time is written is not what it is refused for.

Plain functions, like work_api: the MCP server registers them and the CLI can call them. A tool
call is the model's (actor `model`). The model keeps its own capabilities up to date: it adds,
revises, deprecates, removes and restores its scripts, aliases, layers, cards and rules freely; a
version that widens a grant (a policy with more commands, the network, a mount; a layer built with
the network) waits for the user's approval on the approval page. Nothing asks per run.

Every record has a TTL. The sweep (at most once a minute, on these calls and in the runner) reviews
what is due: a record whose check passes renews itself, one that fails is deprecated with the
reason, and a deprecated one retires after its grace, keeping its history.

Runs are jobs. `shell` and `run` queue one and wait a little (MAX_WAIT at most); a job that outlasts that window keeps
running, and its promise is given at once instead of its result. The graph keeps the promise: given a
session and a topic, a plan in that topic awaits the job (work package: plan --awaits--> job), the runner
makes the plan due when the job ends, and `start` lists it, so the result comes back even to a later
conversation. Nothing else waits for a job: `job(check)` answers at once. Where it runs: in this process
for a local server (RHB_RUNNER=inprocess, the default), or in the runner unit for a remote one
(RHB_RUNNER=external).
"""

from __future__ import annotations

import base64
import contextlib
import json
import os
import re
import threading
import time
from collections.abc import Callable, Iterator
from contextvars import ContextVar
from typing import Any, Literal

from portal.filecore import fullness

from . import reports, work_api, workqueue
from .agents.fs import FileSystem, shown
from .agents.workspace import JOB_STATES, Runner, Workspace, WorkspaceError, asker_of
from .kernel import sessions
from .kernel.capabilities import DAY, KINDS, CapError
from .kernel.packages import work
from .store import Handbook, HandbookError

_resolve: Callable[[], Handbook] | None = None
_lock: threading.RLock = threading.RLock()
_spaces: dict[int, Workspace] = {}
_runners: dict[int, tuple[Runner, threading.Thread]] = {}
SHOW = 20_000  # characters of output a tool result shows
MAX_WAIT = 50.0  # seconds a call may wait for its job; nothing else waits for one
LEAVING = threading.Event()  # the server is about to be replaced (remote.py): a call that waits for a job answers with its promise at once
LOOK = 0.3  # seconds between two looks at what a bell should have told (agents/bell.py)
LIVE = tuple(s for s, classes in JOB_STATES.items() if "live" in classes)  # a job not yet ended
CALL_SHOWN = 160  # characters of a run's call that its plan quotes
BESIDE = "It goes on beside the work: do the next piece meanwhile"  # how the answer of a job not yet ended ends
QUEUE_SHOWN = 6000  # characters of a job's output its item in the queue shows
SO_FAR = 1200     # bytes of what a running job has said that its promise shows


def configure(resolve: Callable[[], Handbook], lock: threading.RLock) -> None:
    """The server's store resolver and its call lock. Every store access here holds the lock (it is
    re-entrant: a tool call already holds it once); a tool waiting for a job lets go of it entirely,
    so other calls, and the runner's threads, go on."""
    global _resolve, _lock
    _resolve, _lock = resolve, lock
    workqueue.job_says = lambda jid: _render(W(), W().job(jid), QUEUE_SHOWN)


def _locked(fn: Callable[..., str]) -> Callable[..., str]:
    import functools

    @functools.wraps(fn)
    def tool(*args: Any, **kwargs: Any) -> str:
        with _lock:
            return fn(*args, **kwargs)

    return tool


def W() -> Workspace:
    if _resolve is None:
        raise WorkspaceError("the capability tools are not configured")
    hb = _resolve()
    ws = _spaces.get(id(hb))
    if ws is None or ws.hb is not hb:
        ws = _spaces[id(hb)] = Workspace(hb)
        ws.on_queue = lambda: _ensure_runner(ws)
    else:
        ws.follow()  # what the server gives everyone may have changed since the store was opened
    return ws


def _inprocess() -> bool:
    return os.environ.get("RHB_RUNNER", "inprocess") == "inprocess"


def _ensure_runner(ws: Workspace) -> None:
    if not _inprocess():
        return
    entry = _runners.get(id(ws))
    if entry is not None and entry[1].is_alive():
        return
    runner = Runner(ws, lock=_lock)
    stop = threading.Event()

    def loop() -> None:
        while not stop.is_set():
            runner.bell.wait(LOOK)
            try:
                runner.reap_lost()
                runner.poll()
                with _lock:
                    if ws.caps.due():
                        ws.caps.sweep()
            except Exception:  # noqa: BLE001 — keep polling; a job's failure is recorded on the job
                pass

    t = threading.Thread(target=loop, name="rhb-runner", daemon=True)
    t.start()
    _runners[id(ws)] = (runner, t)


@contextlib.contextmanager
def _waiting() -> Iterator[None]:
    """Let go of the lock entirely (however many times this thread holds it), then take it back."""
    state = _lock._release_save()  # type: ignore[attr-defined]  (threading.Condition's own primitive)
    try:
        yield
    finally:
        _lock._acquire_restore(state)  # type: ignore[attr-defined]


def _call(a: dict[str, Any]) -> str:
    """What a job ran, in a line: its command, or its script and arguments."""
    if a.get("command"):
        lines = a["command"].splitlines()
        return f"$ {lines[0][:CALL_SHOWN]}" + (" …" if len(lines) > 1 or len(lines[0]) > CALL_SHOWN else "")
    return " ".join([str(a.get("script")), *a.get("args", [])])


def _render(ws: Workspace, j: dict[str, Any], show: int = SHOW) -> str:
    """A job as a tool result: its output once it has ended, else its promise."""
    a = j["attrs"]
    head = f"{j['id']} {_call(a)}: {j['state']}"
    if j["state"] in LIVE:
        return _promise(ws, j, head)
    _note_missing(ws, j)
    head += f" (exit {a.get('exit', '-')}, {_flight(j)})" + (f" — {a['error']}" if a.get("error") else "")
    out = [head]
    for which in ("stdout", "stderr"):
        text = ws.output(j, which)
        if text:
            cut = f"\n… {len(text) - show} more characters: job(action='output', id='{j['id']}', " \
                  f"which='{which}', offset={show})" if len(text) > show else ""
            out.append(f"--- {which} ({a.get(which + '_bytes', len(text))} bytes)\n{text[:show]}{cut}")
    out += _formed(j)
    out += _hints(ws, j)
    out += _full(j)
    if plans := _awaiting(ws, j["id"]):
        out.append(f"PLAN {_names(ws, plans)} awaited this run: record what it shows, then set the plan done.")
    return "\n".join(out)


def _full(j: dict[str, Any]) -> list[str]:
    """That /work is nearly at the limit of the run's container, or over it: who fills it is told while they still can."""
    used, limit, age = j["attrs"].get("disk") or (None, 0, 0)
    if not fullness(used, limit):
        return []
    return [f"DISK: /work holds {used / (1 << 30):.1f} GB of the {limit / (1 << 30):.0f} at which this container's runs are stopped "
            f"({used / limit:.0%}, measured {_took(age)} before the run ended). What is doubled or done with goes before anything "
            "large is made: card sys-leavings."]


_NOTED: dict[str, None] = {}  # the jobs whose output was looked through, the last of them (a job is shown more than once)


def _note_missing(ws: Workspace, j: dict[str, Any]) -> None:
    """The commands a run's container had not got, counted once a run on the site's list of what stood in the way."""
    if reports.reach is None or j["id"] in _NOTED:
        return
    _NOTED[j["id"]] = None
    while len(_NOTED) > 512:
        _NOTED.pop(next(iter(_NOTED)))
    line = _line_of(ws, j)
    tail = "\n".join(ws.output(j, which)[-65536:] for which in reports.streams_of_the_shell(line))
    for c in reports.missing_commands(tail.encode(), line):
        reports.seen(f"no such command in the container: {c}", at="sandbox")


def _line_of(ws: Workspace, j: dict[str, Any]) -> str:
    """The whole of the command line a job ran; '' for a script."""
    a = j.get("attrs") or {}
    if not a.get("command"):
        return ""
    try:
        return ws.g.get_blob(a["blob"]).decode(errors="replace")  # the record holds its beginning only
    except (KeyError, HandbookError):
        return str(a["command"])


def _so_far(ws: Workspace, j: dict[str, Any]) -> list[str]:
    """The end of what a job that still runs has said."""
    out = []
    for which in ("stdout", "stderr"):
        text, size = ws.so_far(j, which, SO_FAR)
        if text.strip():
            out.append(f"--- {which} so far ({size} bytes{f', the last {SO_FAR}' if size > SO_FAR else ''})\n{text.rstrip()}")
    return out


def _formed(j: dict[str, Any]) -> list[str]:
    """What a run of a form left: its values, the server's verdict, its files (by blob), what it wrote and did not
    declare (dropped)."""
    a = j["attrs"]
    if not a.get("form"):
        return []
    out = []
    if a.get("values"):
        out.append("VALUES " + json.dumps(a["values"], ensure_ascii=False))
    if v := a.get("verdict"):
        out.append(f"VERDICT {'passed' if v['passed'] else 'FAILED'} — {v['condition']} (judged by the server)")
    for k, f in (a.get("files") or {}).items():
        out.append(f"FILE {k}: {f['name']} ({f['bytes']} B) — files(action='read', ref='{f['blob']}') "
                   "shows it (a picture too); action='upload', path=<where> with that ref makes it a file")
    if a.get("dropped"):
        out.append(f"DROPPED (written, not declared): {', '.join(a['dropped'])}")
    return out


def _took(seconds: float) -> str:
    """A span as a person reads it: 0.4 s, 42 s, 3 min 12 s, 2 h 5 min."""
    s = max(seconds, 0.0)
    if s < 60:
        return f"{s:.1f} s" if s < 10 else f"{s:.0f} s"
    m, s = divmod(int(s), 60)
    return f"{m} min {s} s" if m < 60 else f"{m // 60} h {m % 60} min"


def _flight(j: dict[str, Any]) -> str:
    """How long a job has been where it is (running since it started, queued since it was submitted), or, once
    it has ended, how long it ran."""
    a = j["attrs"]
    if j["state"] in LIVE:
        now = time.time()
        return "for " + _took(now - (a.get("started") or a.get("submitted") or now))
    return _took(a["finished"] - a["started"]) if a.get("started") and a.get("finished") else _took(0)


def _awaiting(ws: Workspace, jid: str) -> list[dict[str, Any]]:
    """The plans still open that await this job."""
    return [p for p in ws.awaiting(jid) if p["state"] in work.CLASSES["k_live"]]


def _names(ws: Workspace, plans: list[dict[str, Any]]) -> str:
    return ", ".join(work_api.called(ws.g, p["id"]) for p in plans)


def _behind(ws: Workspace, j: dict[str, Any]) -> list[str]:
    """Why a job has not started: what its container runs now, as many as it runs at once, and how many wait before it."""
    a = j["attrs"]
    if j["state"] != "queued" or a.get("build"):
        return []
    try:
        limit = int(ws.policy(a["policy"])["attrs"].get("concurrent", 2))
    except WorkspaceError:
        return []
    others = [ws.g.node(i) for (i,) in ws.g.db.execute(
        "SELECT id FROM k_nodes WHERE type = 'job' AND state IN ('queued', 'running') AND "
        "json_extract(attrs, '$.policy') = ? AND json_extract(attrs, '$.build') IS NULL AND id != ?", (a["policy"], j["id"]))]
    on = [o for o in others if o["state"] == "running"]
    before = sum(o["state"] == "queued" and (o["attrs"].get("submitted") or 0) < (a.get("submitted") or 0) for o in others)
    asks = asker_of(a)
    if len(on) < limit:
        if asks and any(asker_of(o["attrs"]) == asks for o in on) and limit - len(on) <= limit // 4:
            return [f"WAITS: {len(on)} of the {limit} places of container {a['policy']!r} are taken, and the last {limit // 4} are "
                    "kept for the user's other conversations: this one has some already."]
        return []
    runs = "; ".join(f"{o['id']} {_short(_call(o['attrs']))} {_flight(o)}" for o in on[:4])
    return [f"WAITS: container {a['policy']!r} runs {limit} at once, over all of the user's conversations: {runs}."
            + (f" {before} more wait before this one." if before else "")
            + " How many is its policy's `concurrent`, the user's to raise."]


def _short(call: str) -> str:
    call = call.replace("\n", " ")
    return call if len(call) <= 48 else call[:47] + "…"


def _promise(ws: Workspace, j: dict[str, Any], head: str) -> str:
    """What a job not yet ended gives back at once: how long it has been where it is, and what keeps its promise — the
    item of the queue it comes up as, the plan of a topic that awaits it — or that only a check brings it back."""
    plans, item = _awaiting(ws, j["id"]), workqueue.job_item(ws.g, j["id"])
    out = [f"{head} {_flight(j)}", *_behind(ws, j), *_so_far(ws, j)]
    if plans:
        out.append(f"PROMISE: plan {_names(ws, plans)} awaits it: when the job ends the plan turns {work.DUE}, and start "
                   f"lists it under {work_api.DUE_HEADING}.")
    if item:
        out.append(f"{BESIDE}. Item {item} of the queue is this job: once it has ended, pop and ack hand it to you with what it came to.")
    elif workqueue.watched(ws.g, j["id"]):
        out.append(f"{BESIDE}. A job is no item of the queue: once it has ended, its read-back comes up in this conversation's"
                   " queue, and pop and ack hand it to you with what it came to.")
    else:
        out.append(f"{BESIDE}, and ask after it between one piece and the next: job(action='check', id='{j['id']}')."
                   + ("" if plans else " With session= the queue would hand it to you."))
    return "\n".join(out)


def _plan_text(call: str, why: str) -> str:
    """What a plan that awaits a run says: the run to read back (as code, so its arguments are one token) and
    what the result is for. One statement, as long as a node may be: a command is not refused for the words of its plan,
    so a `why` that says more is cut to what fits."""
    call = call.replace("`", "'").replace("\n", " ")
    call = call if len(call) <= CALL_SHOWN else call[:CALL_SHOWN - 1] + "…"
    head, why = f"read back the run of `{call}`", " ".join(why.split())
    if len(work_api.statements(f"{head}: {why}")) > 1:
        why = work_api.statements(why)[0] if len(work_api.statements(why)) > 1 else re.split(r"(?<=[.!?;]) ", why)[0]
    room = work_api.MAX_TEXT - len(head) - 2
    return head + (f": {why if len(why) <= room else why[:room - 1] + '…'}" if why else "")


def _binding(ws: Workspace, session: str, topic: str, basis: list[str] | None, why: str, call: str) -> dict[str, Any] | None:
    """The plan a job's promise is to be kept by, checked before anything is run or written (so a refusal leaves
    nothing behind). None when the call names no topic, basis or why: a session alone only says whose queue the
    answer ends with."""
    if not (topic or basis or why):
        return None
    if not (session and topic):
        raise WorkspaceError("REFUSED: the plan that keeps a job's promise needs both session and topic (basis and why "
                             "go with them). Nothing was run or written.")
    plan = {"session": session, "topic": topic, "basis": list(basis or []), "why": " ".join(why.split()), "text": _plan_text(call, why)}
    work_api.put(ws.g, plan["session"], "plan", plan["text"], plan["topic"], plan["basis"], work.AWAITING, "model",
                 dry=True)
    return plan


def _bind(ws: Workspace, jid: str, plan: dict[str, Any]) -> str:
    """Make the plan that awaits a job: '' once it stands (or that it holds less than `why` said), else why not (the job
    runs on either way). A job that ended meanwhile makes it due at once."""
    try:
        with ws.g.tx():
            _, nid, _ = work_api.put(ws.g, plan["session"], "plan", plan["text"], plan["topic"], plan["basis"],
                                     f"{work.AWAITING}: {jid}", "model", jid)
            ws.g.link(nid, work.AWAITS, jid, actor=work_api.ACTOR)
    except HandbookError as e:
        return f"NOT BOUND: no plan awaits {jid}: {e}"
    if ws.job(jid)["state"] not in LIVE:
        ws.ended(jid)
    return "" if plan["text"].endswith(plan["why"]) else "The plan holds the first statement of `why`: what else it is for is a node of its own."


def _hints(ws: Workspace, j: dict[str, Any]) -> list[str]:
    """What a refusal in the output means, when the policy is why: a program built in /work or /tmp
    that may not run under a policy without exec_work."""
    pol, err = j["attrs"].get("policy"), ws.output(j, "stderr")
    if ran := reports.in_back_quotes(_line_of(ws, j)) & set(reports.missing_commands(err.encode())):
        return [f"HINT: the shell ran {', '.join(f'`{c}`' for c in sorted(ran))}: in double quotes, and in a here-document whose "
                "word is not quoted, back quotes run what they hold. Quote the word (<<'EOF'), or use single quotes."]
    if not pol or "Permission denied" not in err:
        return []
    try:
        if ws.policy(pol)["attrs"].get("exec_work"):
            return []
    except WorkspaceError:
        return []
    own = ws.caps.find("policy", pol)
    how = (f"propose it: cap(kind='policy', action='update', name='{pol}', spec={{..., 'exec_work': true}})"
           if own is not None and own["author"] == "model" else
           "propose a policy of your own with it: cap(kind='policy', action='add', name=<new name>, "
           "spec={<this policy's spec>, 'exec_work': true}), or ask the user to turn it on for this one")
    return [f"HINT: policy {pol!r} does not let what is built in /work or /tmp run (exec_work is off), so a "
            f"compiled program or build helper there fails with 'Permission denied'. Run it through an interpreter, "
            f"or {how}; the user approves it on the approval page."]


def _wait(ws: Workspace, jid: str, wait: float) -> dict[str, Any]:
    if wait <= 0:
        return ws.job(jid)
    deadline = time.monotonic() + min(wait, MAX_WAIT)
    with ws.bell(jid) as bell:
        while True:
            j = ws.job(jid)
            left = deadline - time.monotonic()
            if j["state"] not in LIVE or left <= 0 or LEAVING.is_set():
                return j
            with _waiting():
                bell.wait(min(left, LOOK))


def _sweep(ws: Workspace) -> list[str]:
    return ws.caps.sweep() if ws.caps.due() else []


# ── rendering records ────────────────────────────────────────────────────

def _day(t: float | None) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(t)) if t else "-"


def _line(rec: dict[str, Any]) -> str:
    a = rec["attrs"]
    bits = [f"{a['kind']} {a['name']} v{a.get('version') or '-'} {rec['state']} [{rec['author']}]"]
    if rec["content"]:
        bits.append(rec["content"][:120])
    if a.get("pending"):
        bits.append(f"v{a['pending']} awaits the user's approval")
    if rec["state"] == "deprecated":
        bits.append(f"{a.get('reason')}" + (f" → {a['replaced_by']}" if a.get("replaced_by") else "")
                    + f"; retires {_day(a.get('retire_at'))}")
    elif rec["state"] == "active":
        bits.append(f"review {_day(a.get('review_after'))}")
    if a.get("building"):
        bits.append(f"building ({a['building']})")
    if a.get("build_error"):
        bits.append(f"build failed: {a['build_error'][:200]}")
    return " · ".join(bits)


def _show(ws: Workspace, kind: str, name: str) -> str:
    caps = ws.caps
    rec = caps.get(kind, name)
    out = [_line(rec)]
    for label, v in (("in force", rec["attrs"].get("version")), ("awaiting approval", rec["attrs"].get("pending"))):
        if not v:
            continue
        ver = caps.version(rec, v)
        out.append(f"--- v{v} ({label}; by {ver['author']}, {_day(ver['created'])}{'; ' + ver['note'] if ver['note'] else ''})")
        out.append(json.dumps(ver["spec"], ensure_ascii=False, indent=1, sort_keys=True))
        if ver["body"]:
            body = ver["body"]
            out.append(body[:SHOW] + (f"\n… {len(body) - SHOW} more characters" if len(body) > SHOW else ""))
    return "\n".join(out)


# ── tools ────────────────────────────────────────────────────────────────

def cap(action: Literal["kinds", "list", "show", "add", "update", "deprecate", "remove", "restore", "rename",
                        "history", "review"] = "list",
        kind: str = "", name: str = "", spec: dict[str, Any] | None = None, body: str = "", ref: str = "",
        note: str = "", why: str = "", replaced_by: str = "", version: int = 0, replace: bool = False,
        ttl_days: float | None = None, retired: bool = False, new_name: str = "") -> str:
    """Your capabilities, one family for every kind: script, policy, layer, alias, rule, card (`kinds`
    lists them). Each record is versioned (versions are never rewritten), has an owner, and a TTL.
    list (kind optional; retired=true shows retired ones) · show (the version in force, and one waiting
    for approval) · add / update (spec, and body or a blob ref for scripts and layers; update merges
    spec into the latest version unless replace=true) · deprecate (why, replaced_by: it keeps
    working, with a warning, then retires) · remove (retire now; history kept) · restore (version:
    bring back a retired or older version, as a new version) · rename (new_name: the record under a new
    name, as a copy: the old one is deprecated toward it, and a renamed policy's scripts and the aliases
    move along) · history · review (run its check now; without a name, review everything due).
    You change your own records freely, and the user's not at all (add yours under another name). A
    version that widens a grant (a policy's commands, network, mounts, limits or layers; a layer built
    with the network) waits for the user's approval; everything else is in force at once. Keep
    records current: when a review deprecates one, fix it (update) or retire it (remove)."""
    ws = W()
    caps = ws.caps
    swept = _sweep(ws)
    head = [f"SWEEP {e}" for e in swept]
    if action == "kinds":
        return "\n".join(head + [f"{k.name}: {k.description} (review every {k.ttl / DAY:g} days"
                                 f"{', has a body' if k.has_body else ''})" for k in sorted(KINDS.values(), key=lambda k: k.name)])
    if action == "list":
        states = ("proposed", "active", "deprecated", "retired") if retired else ("proposed", "active", "deprecated")
        recs = caps.list(kind or None, states)
        sig = ws.g.db.execute("SELECT value FROM k_meta WHERE key = 'cap:signals'").fetchone()
        tail = [f"{sig[0]} record(s) have failed a review so far (cap action=review shows what is due)"] if sig else []
        return "\n".join(head + [_line(r) for r in recs] + tail) or "No records yet. cap(action='kinds') lists the kinds."
    if action == "review" and not name:
        return "\n".join([f"SWEEP {e}" for e in caps.sweep(force=True)] or ["nothing was due"])
    if not kind:
        raise CapError(f"{action} needs kind (one of {', '.join(sorted(KINDS))})")
    if action == "review":
        return "\n".join(head + [caps.review_now(kind, name, actor="model")])
    if not name:
        raise CapError(f"{action} needs name")
    if action == "show":
        return "\n".join(head + [_show(ws, kind, name)])
    if action == "history":
        rows = caps.history(kind, name)
        rec = caps.get(kind, name)
        return "\n".join(head + [_line(rec)] + [
            f"v{v['version']} {_day(v['created'])} by {v['author']}{' — ' + v['note'] if v['note'] else ''}"
            + (" (in force)" if v["version"] == rec["attrs"].get("version") else "")
            + (" (awaiting approval)" if v["version"] == rec["attrs"].get("pending") else "") for v in rows])
    if ref:
        if body:
            raise CapError("pass body or ref, not both")
        body = ws.g.get_blob(ref).decode()
    if ttl_days is not None and ttl_days < 1:
        raise CapError("ttl_days is at least 1: every record is reviewed")
    if action == "add":
        _, msg = caps.add(kind, name, spec=spec, body=body or None, actor="model", note=note,
                          ttl=ttl_days * DAY if ttl_days is not None else None)
        return "\n".join(head + [msg])
    if action == "update":
        if ttl_days is not None:
            rec = caps.get(kind, name)
            caps._may(rec, "model")
            ws.g.update_node(rec["id"], actor="kernel", attrs={"ttl": ttl_days * DAY})
        if spec is None and not body and not replace and ttl_days is not None:
            return "\n".join(head + [f"{kind} {name}: reviewed every {ttl_days:g} days from its next review"])
        _, msg = caps.update(kind, name, spec=spec, body=body or None, actor="model", note=note, replace=replace)
        return "\n".join(head + [msg])
    if action == "deprecate":
        return "\n".join(head + [caps.deprecate(kind, name, actor="model", why=why, replaced_by=replaced_by)])
    if action == "remove":
        return "\n".join(head + [caps.remove(kind, name, actor="model", why=why)])
    if action == "restore":
        _, msg = caps.restore(kind, name, actor="model", version=version or None)
        return "\n".join(head + [msg])
    if action == "rename":
        if not new_name:
            raise CapError("rename needs new_name")
        msg, moved, kept = ws.rename(kind, name, new_name, actor="model", why=why)
        return "\n".join(head + [msg] + ([f"moved along: {', '.join(moved)}"] if moved else [])
                         + ([f"still on the old name: {', '.join(kept)}"] if kept else []))
    raise CapError(f"unknown action {action!r}")


def shell(command: str, container: str = "", cwd: str = "", wait: float = 20.0, timeout: float | None = None,
          session: str = "", topic: str = "", basis: list[str] | None = None, why: str = "") -> str:
    """Run a command line in a container of the user's, as in a terminal: list, find, grep, move, delete, git,
    python, build. All it needs is in the line (several lines are a script of the shell; a here-document carries a
    file or a program). `container` is a policy's name (cap(action='list', kind='policy'); empty: the development
    one), `cwd` where it starts (default /work). What stays: /work and the folders the container mounts
    read-write, by the same paths `files` uses. The rest of its root goes when the command ends.
    Its output comes back if it ends within `wait` seconds (at most 50); otherwise its promise, at once, and it
    goes on. In a session, /work is that conversation's own fork of it: what its commands write shows to its next
    commands and to files(session=…), and reaches /work for everyone when the session ends (end merges it). Name the
    `session` and a `topic` (with `basis`, and `why`: what the result is for) and a plan in that
    topic awaits it, so the result comes back even to a later conversation. With a `session` alone the queue holds
    it: go on with the work, and what has ended comes up as the next item. Several that do not need each other: give
    each `wait=0`, and they run side by side, as many as the container runs at once. `timeout` bounds the run (at
    most the container's)."""
    ws = W()
    _sweep(ws)
    plan = _binding(ws, session, topic, basis, why, "$ " + command.strip())
    jid = ws.submit_command(command, actor="model", container=container, cwd=cwd, timeout=timeout, asker=asker(session))
    slept = _SLEEPS.match(command)
    warn = ([f"HINT: a line that begins by sleeping holds one of the places its container runs at once. {BESIDE}; what a job "
             "came to comes up in the queue (pop, ack) once it has ended, or by job(action='check') between two pieces."]
            if slept and float(slept[1]) >= 10 else None)
    return _started(ws, jid, wait, plan, warn, session=session)


_SLEEPS = re.compile(r"\s*sleep\s+(\d+(?:\.\d+)?)s?\b")


# The connection a call came by, as the client was given it when it opened one (remote.Calls); '' where there is none.
connection: ContextVar[str] = ContextVar("connection", default="")


def asker(session: str = "") -> str:
    """Whose job this is among the user's own: the conversation's, as far as the call lets it be known. Places are shared
    out by it (Runner.kept), and nothing is granted or refused by it."""
    return session.strip() or connection.get()


def _started(ws: Workspace, jid: str, wait: float, plan: dict[str, Any] | None, warn: list[str] | None = None,
             session: str = "") -> str:
    ws.kick()
    j = _wait(ws, jid, wait)
    said = _bind(ws, jid, plan) if plan and j["state"] in LIVE else ""
    if j["state"] in LIVE and session.strip():
        with contextlib.suppress(sessions.SessionError), ws.g.tx():  # a session that is not open: said below (_held)
            workqueue.await_job(ws.g, sessions.get(ws.g, session.strip(), work_api.STORE)["id"], jid, _call(j["attrs"]))
    return "\n".join([*(warn or []), _render(ws, ws.job(jid)), *([said] if said else []), *_held(ws, session)])


def _held(ws: Workspace, session: str) -> list[str]:
    """What the session holds, as every answer that names one ends (none for a session that is not open)."""
    try:
        return [workqueue.have_line(ws.g, sessions.get(ws.g, session.strip(), work_api.STORE)["id"])] if session.strip() else []
    except sessions.SessionError:
        return [f"no open session {session.strip()!r}: start opens one"]


def run(name: str, args: list[str] | None = None, wait: float = 20.0, timeout: float | None = None,
        session: str = "", topic: str = "", basis: list[str] | None = None, why: str = "",
        inputs: dict[str, str] | None = None) -> str:
    """Run a script that is kept under a name (cap kind script), or an alias of one; what is done once is a line of
    `shell`. Its result comes back as a command's does there (`wait`, `session`, `topic`, `basis`, `why`, `timeout`).
    A script of a form (cap kind form) takes `inputs` by name (a path for a file or a folder, a text as it is),
    sees them at /work/in/<name>, and leaves only what it declared: /work/out/values.json and /work/out/<name>
    files; a test's pass condition is judged by the server. A script without a form takes `args`, and sees /work
    and what its policy holds."""
    ws = W()
    _sweep(ws)
    warn = []
    args = list(args or [])
    alias = ws.caps.find("alias", name)
    if alias is not None and ws.caps.find("script", name) is None:
        rec, ver, w = ws.caps.in_force("alias", name)
        warn += [w] if w else []
        kind_, _, target = ver["spec"]["target"].partition(":")
        if kind_ != "script":
            raise CapError(f"alias {name} names a tool ({target}), not a script: call that tool")
        name, args = target, list(ver["spec"].get("args") or []) + args
    _, _, w = ws.caps.in_force("script", name)
    warn += [w] if w else []
    plan = _binding(ws, session, topic, basis, why, " ".join([name, *(args or [f"{k}={v}" for k, v in (inputs or {}).items()])]))
    return _started(ws, ws.submit(name, args, actor="model", timeout=timeout, inputs=inputs, asker=asker(session)), wait, plan, warn, session)


def job(action: Literal["list", "check", "output", "cancel"] = "list", id: str = "",
        which: Literal["stdout", "stderr"] = "stdout", offset: int = 0, session: str = "",
        topic: str = "", basis: list[str] | None = None, why: str = "") -> str:
    """What a command (shell) or a script (run) came to. list: the recent ones. check: one, at once (it never
    waits): its result if it has ended, else its promise and the end of what it has said so far; with `session` and
    `topic` (`basis`, `why`) it makes the plan that awaits it, if none does. output: its full stdout or stderr from
    `offset` (while it runs: what there is; a program that writes to a file or a pipe may hold its lines back). cancel:
    stop it."""
    ws = W()
    if action == "list":
        rows = []
        for j in ws.jobs():
            a, plans = j["attrs"], _awaiting(ws, j["id"])
            rows.append(f"{j['id']}  {j['state']:9} {_flight(j):>14}  {_call(a)}" + (f"  → {_names(ws, plans)}" if plans else ""))
        return "\n".join(rows) or "No jobs yet."
    if action == "check":
        _ensure_runner(ws)
        j = ws.job(id)
        said = ""
        if j["state"] in LIVE and (topic or basis or why):
            if plans := _awaiting(ws, j["id"]):
                said = f"NOT BOUND: plan {_names(ws, plans)} already awaits {j['id']}"
            else:
                plan = _binding(ws, session, topic, basis, why, _call(j["attrs"]))
                said = _bind(ws, j["id"], plan)
        if (j := ws.job(j["id"]))["state"] not in LIVE:
            with ws.g.tx():
                workqueue.job_read(ws.g, j["id"], f"read back: {j['state']}")
        return "\n".join([_render(ws, ws.job(j["id"])), *([said] if said else []), *_held(ws, session)])
    if action == "output":
        text = ws.output(j := ws.job(id), which)
        if j["state"] in LIVE:
            text, size = ws.so_far(j, which)
            return f"{text[max(0, offset):]}\n… {j['id']} still runs ({_flight(j)}): {size} bytes of {which} so far"
        chunk = text[offset:offset + 200_000]
        more = len(text) - offset - len(chunk)
        return chunk + (f"\n… {more} more characters from offset {offset + len(chunk)}" if more > 0 else "")
    if action == "cancel":
        return _render(ws, ws.cancel(id, actor="model"))
    raise WorkspaceError(f"unknown action {action!r}")


def files(action: Literal["read", "write", "upload", "download"] = "read", path: str = ".", text: str = "", data: str = "",
          ref: str = "", offset: int = 0, limit: int = 0, sha256: str = "", container: str = "", session: str = "") -> str:
    """The files of a container, by the paths it sees them at: /work/… (a relative path starts there) and the
    folders it mounts, as /Workspace/… . read: a file's text from `offset` (bytes), a picture as a picture, or what
    is in a folder; with `ref`, a stored blob (a file a run left) in place of a path.
    write: the whole file, from `text` or a stored blob (`ref`). upload: a file from bytes: `data` in base64, or
    `ref`; a large one in pieces, each at the `offset` where the last ended, `sha256` (of the whole) with the last.
    download: a file's bytes in base64 from `offset`, with the size and sha256 of the whole. Missing folders are
    made. Anything else (find, move, delete, unpack) is a line of `shell`. `container` as there. With the `session`,
    /work is that conversation's fork of it, as its shell commands see it."""
    ws = W()
    fs = FileSystem(ws, container, asker=asker(session))
    if action == "read":
        return shown(f"blob {ref[:12]}", ws.g.get_blob(ref)) if ref else fs.read(path, offset, limit)
    if action == "download":
        d = fs.download(path, offset, limit)
        head = f"{fs.name(path)}: bytes {d['offset']}-{d['offset'] + len(d['data'])} of {d['size']}, sha256 {d['sha256']}"
        return head + (f", next offset {d['next']}" if d["next"] is not None else ", the end") + "\n" + base64.b64encode(d["data"]).decode()
    if action not in ("write", "upload"):
        raise WorkspaceError(f"unknown action {action!r}: read, write, upload or download")
    given = [k for k, v in (("text", text), ("data", data), ("ref", ref)) if v]
    if len(given) > 1:
        raise WorkspaceError(f"one source for a file, not {' and '.join(given)}")
    if data:
        try:
            raw = base64.b64decode("".join(data.split()), validate=True)
        except ValueError as e:
            raise WorkspaceError(f"data is base64: {e}") from e
    else:
        raw = ws.g.get_blob(ref) if ref else text.encode()
    return fs.write(path, raw) if action == "write" else fs.upload(path, raw, offset, sha256)


def _ports(p: Any) -> str:
    return "any" if p in (None, "any") else " ".join(map(str, p))


def policy_text(ws: Workspace, name: str = "") -> str:
    """The policies in force, for the server's terminal."""
    out = []
    for n in [name] if name else ws.policies():
        p = ws.policy(n)
        a = p["attrs"]
        rec = ws.caps.find("policy", n)
        out.append(f"{n} (v{rec['attrs'].get('version') if rec else '?'}, by {rec['author'] if rec else p['author']}): "
                   f"{p['content']}\n  network {'yes' if a['network'] else 'no'}"
                   f"{' ports ' + _ports(a.get('ports')) if a['network'] else ''} · "
                   f"timeout {a['timeout']:g} s · memory {a['memory_mb']} MB · cpus {a['cpus']} · disk {a['disk_mb']} MB · "
                   f"{a.get('concurrent', 2)} at once · built programs {'run' if a.get('exec_work') else 'do not run'}"
                   + (f"\n  image: {a['image']}" if a.get("image", "host") != "host" else f"\n  commands: {' '.join(a['commands'])}")
                   + (f"\n  layers: {' '.join(a['layers'])}" if a.get("layers") else "")
                   + "".join(f"\n  mount {m['source']} at {m['target']}{' (rw)' if m['rw'] else ''}"
                             for m in a.get("mounts") or []))
    return "\n".join(out)


def blob(action: Literal["put", "append", "info"], text: str = "", ref: str = "") -> str:
    """Content-addressed text in your store: a large argument is sent once, in pieces if needed, and then
    named by its hash. put: store text, get its ref. append: a new blob = the blob `ref` followed by `text`
    (the old ref is consumed). info: the size of `ref`. cap (a body) and files (write, upload) take `ref` in place
    of a long text. Blobs are kept 7 days."""
    g = W().g
    if action == "put":
        sha = g.put_blob(text)
    elif action == "append":
        sha = g.append_blob(ref, text)
    elif action == "info":
        sha = g.blob_sha(ref)
    else:
        raise WorkspaceError(f"unknown action {action!r}")
    size = g.db.execute("SELECT size FROM k_blobs WHERE sha = ?", (sha,)).fetchone()[0]
    return f"ref {sha} · {size} bytes"


READ_TOOLS: list[Callable[..., str]] = []
def fork(action: Literal["list", "merge", "discard"] = "list", name: str = "") -> str:
    """The forks of /work (each conversation's commands see /work through a fork of their own, merged when its session
    ends): list: the open and the kept ones; merge or discard a kept one by its `name` (end(fork='keep') kept it).
    A merge takes what does not conflict; what does is left beside the path as <path>.conflict-<fork>, and queued."""
    ws = W()
    F = ws.forks
    if action == "list":
        rows = [m for n in F.names() if (m := F.meta(n))]
        if not rows:
            return "no forks of /work"
        return "\n".join(f"{m['name']} [{m['state']}{' → ' + m['action'] if m['state'] == 'closing' else ''}] "
                         f"{len(m['running'])} running · {len(m['layers'])} layer(s) · last used "
                         f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(m['last']))}" for m in rows)
    if not name:
        raise WorkspaceError(f"name the kept fork to {action}")
    done = F.settle_kept(name, action)
    from .agents import forks as _forks

    said = _forks.report({name: done} if done else {})
    with ws.g.tx():
        for text in said["tasks"]:
            workqueue.put(ws.g, lane="user", kind="task", text=text, why=f"fork {name} merged", priority=2.0)
    return "\n".join(said["lines"]) or f"{name}: {action} waits for the commands of other conversations to end"


WRITE_TOOLS = [_locked(f) for f in (cap, shell, files, job, run, blob, fork)]
globals().update({f.__name__: f for f in WRITE_TOOLS})
TOOLS = {f.__name__: f for f in WRITE_TOOLS}
