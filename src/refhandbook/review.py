"""Review: a sample of what was written as the user's is checked by a panel of other conversations, like a pull request.

handbook-entry-graph U69 (the panel: two thesis, two antithesis, one expert), U68 (part of the shared work assigned,
mandatory: shared items are passed on and never taken), C7 (a verdict stands on a clause and the human turn), C8 (a few
small items a session), P15 (a sample, taken by the user's parallel chats). The numbers are to be tuned as it runs.

A write of a node by the user (add, or its text set) is sampled one in SAMPLE. A sampled write opens a case: a row in
the lane 'review' that no session draws on, holding the node and the conversation that wrote it, and one item per seat
of the panel. A session that opens is handed up to PER_SESSION of them, mandatory: never of a case its own conversation
wrote, never two seats of one case to one conversation. The expert's seat opens when the other seats have answered.

A seat answers by ack with its verdict: 'pass' or 'flag', 'clause: <a node of the topic, a node id or a card>' and
'turn: chat:<where the user said it>'. An ack that lacks one, or names a clause that is no node or card, keeps the item.
The expert's flag marks the node disputed and queues its correction for the conversation that wrote it (it comes back
to it when that conversation goes on). Where the node was taken in from an answer on the site, its evidence names the
item, and the seat is shown the question and the user's words from the queue (source; turn: approvals:<item>), since
no conversation holds that turn. A review is no approval: a pass is 'nothing found to stop it', and what the user
said is changed only on their word. A seat left undone when its session ends goes back to be handed to another.

Who sits in the expert's seat is the user's choice, made on the settings page and nowhere else (U72, U71): a chat seat,
handed as the others are (the default, at no charge), or a model on one of the user's own keys (the site's inference
server through a custom key, a free tier, a paid key), with a cost limit the user sets. The choice is a node only the
user writes (setting:review-expert, from /agents/api/v1/review): like a schedule (agents/presets.py), it is the user's
approval given ahead of time, and when the expert's seat opens the run begins on that route alone, its goal the case.
Its answer is judged by the same form as an ack; one without its pointers, a run that fails, or a key that is gone
puts the seat back as a chat seat, so a case never waits on a model."""

from __future__ import annotations

import hashlib
import os
import re
import time
from typing import Any

from . import graphs
from .kernel.graph import Graph

ENABLED = os.environ.get("RHB_REVIEW", "on").strip().lower() not in ("off", "0", "false", "no")
SAMPLE = 3        # one write in SAMPLE is reviewed
PER_SESSION = 3   # review items a session is handed at most when it opens
LANE = "review"   # the lane the cases and their unassigned seats wait in: no session draws on it
CASE = "review-case"
REF = "review:"   # a seat's ref: review:<role>
# The panel: its seats, in order; each role's focus, taken in turn by its seats. Tuned as it runs.
PANEL = (("thesis", 2), ("antithesis", 2), ("expert", 1))
ROLES = tuple(role for role, _ in PANEL)  # the roles a reviewer's session may name (start review_role)
FOCUS = {
    "thesis": ("Find the grounds that it says what the user said: the human turn its evidence locates "
               "(conversation_search, kind=conversation), and the clause of the topic it keeps.",),
    "antithesis": ("Find where it departs from the human turn by substitution: a reading, name, formula or frame of "
                   "the model's written as the user's line.",
                   "Find where it departs from the human turn by loss: a part of what the user said left out, or "
                   "several pieces packed into one node."),
    "expert": ("Read the other seats' verdicts (pop shows them) and the topic's frame (its bookmarked cards); decide.",),
}
VERDICT = re.compile(r"\b(pass|flag)\b", re.I)
CLAUSE = re.compile(r"clause:\s*([^\s·,;]+)", re.I)
TURN = re.compile(r"turn:\s*(chat\S*\s*\S+|approvals:\s*\d+)", re.I)  # a chat turn, or a site answer by its item
TAIL = " — correct it by the clause, or put the dispute to the user"  # the end of a correction item
SETTING = "setting:review-expert"  # the user's choice of the expert's seat (written only from the page)
MODES = ("chat", "model")
EXPERT_STEPS = 6  # model turns the expert's run may take
ANSWERING = "answering"  # an expert's seat while a model answers it (its response: the run); not a job's 'running'
SAY = ("ack(item, response='pass | flag · clause: <the node or card it is held to> · turn: chat:<where the user said "
       "it> (or approvals:<item> for an answer given on the site, as SOURCE gives it) · <why, in a line>')")
# A node taken in from an answer on the site names its item in the evidence (https://…/approvals (asks) item N, or the
# intake item that carried it): the answer itself is kept on that item of the queue, and a seat is shown it (SOURCE).
SITE = re.compile(r"(?:approvals|사이트 답)", re.I)  # i18n: data (words of the ledger's evidence)
ITEM = re.compile(r"(?:\bitem|항목)\s*(\d+)", re.I)  # i18n: data
THE_USER = "the user: "  # how workqueue.answer keeps the person's words on the item they answered


def _conversation(g: Graph, sid: str) -> str:
    r = g.db.execute("SELECT id, label FROM k_sessions WHERE id = ?", (sid,)).fetchone()
    return ((r[1] or "") or r[0]) if r else ""


def _sampled(nid: str, clock: int) -> bool:
    return int(hashlib.sha256(f"{nid}:{clock}".encode()).hexdigest(), 16) % max(1, SAMPLE) == 0


def _name(g: Graph, nid: str) -> str:
    n = g.get_node(nid)
    a = (n or {}).get("attrs") or {}
    return a.get("xref") or a.get("rid") or nid


def _topic(g: Graph, nid: str) -> str:
    r = g.db.execute("SELECT e.src FROM k_edges e JOIN k_nodes t ON t.id = e.src AND t.type = 'entry'"
                     " WHERE e.dst = ? AND e.type = 'ref' ORDER BY e.clock LIMIT 1", (nid,)).fetchone()
    return r[0] if r else ""


def wrote(g: Graph, sid: str, nid: str, now: float) -> int | None:
    """A node by the user was written (added, or its text set): one in SAMPLE opens a review case. Its id, or None."""
    from . import workqueue

    if not ENABLED or not sid:
        return None
    n = g.get_node(nid)
    if n is None or not (n.get("origin") or "").lower().startswith("user") or not _sampled(nid, g.clock()):
        return None
    workqueue.ensure(g)
    conv, name, topic = _conversation(g, sid), _name(g, nid), _topic(g, nid)
    case = g.db.execute("INSERT INTO k_queue (lane, session, kind, ref, text, why, topic, priority, mandatory, ready, created, state)"
                        " VALUES (?, '', ?, ?, ?, ?, ?, 1, 0, ?, ?, 'open')",
                        (LANE, CASE, nid, conv, f"written by {sid}", topic, now, now)).lastrowid
    for role, count in PANEL:
        for i in range(count):
            focus = FOCUS[role][i % len(FOCUS[role])]
            text = (f"Review {name} ({nid}), seat {role} {i + 1}: {focus} Then {SAY}. A pass is 'nothing found to stop "
                    "it', never an approval of what the user decides.")[:workqueue.MAX_TEXT]
            g.db.execute("INSERT INTO k_queue (lane, session, kind, ref, text, why, topic, priority, mandatory, ready, parent, created, state)"
                         " VALUES (?, '', 'task', ?, ?, ?, ?, 2, 1, ?, ?, ?, ?)",
                         (LANE, f"{REF}{role}", text, f"review case {case}", topic, now, case, now,
                          "held" if role == "expert" else "ready"))
    return int(case)


def assign(g: Graph, sid: str, now: float, role: str = "") -> list[str]:
    """A session opens: it is handed up to PER_SESSION seats of other conversations' cases, mandatory. Lines saying so.

    `role`: a reviewer's session (one of ROLES, handbook-entry-graph U86) is handed that role's seats first; seats of the
    other roles still fill it up to PER_SESSION, so naming a role spares no session its share (U67)."""
    from . import workqueue

    if not ENABLED:
        return []
    workqueue.ensure(g)
    told = collect(g, now)
    stranded(g)
    conv = _conversation(g, sid)
    handed = []
    for r in g.db.execute("SELECT q.id, q.parent FROM k_queue q JOIN k_queue c ON c.id = q.parent"
                          " WHERE q.lane = ? AND q.state = 'ready' AND c.kind = ? AND c.state = 'open' AND c.text != ?"
                          " ORDER BY (q.ref = ?) DESC, q.id", (LANE, CASE, conv, f"{REF}{role}" if role else "")).fetchall():
        if len(handed) >= PER_SESSION:
            break
        if g.db.execute("SELECT 1 FROM k_queue q JOIN k_queue_conversation c ON c.item = q.id WHERE q.parent = ? AND c.conversation = ?",
                        (r[1], conv)).fetchone():
            continue  # one seat of a case to a conversation
        g.db.execute("UPDATE k_queue SET lane = 'session', session = ?, ready = ? WHERE id = ?", (sid, now, r[0]))
        workqueue.keep_for(g, r[0], conv)
        handed.append(r[0])
    return told + ([f"REVIEW: {len(handed)} seat(s) of other conversations' review cases are this session's, mandatory "
                    f"({', '.join(map(str, handed))})"] if handed else [])


def give_back(g: Graph, row: dict[str, Any]) -> bool:
    """A session ends with a seat undone: it goes back to be handed to another conversation. Whether the row was one."""
    if not (row.get("ref") or "").startswith(REF):
        return False
    from . import workqueue

    workqueue.keep_for(g, row["id"], "")
    g.db.execute("UPDATE k_queue SET lane = ?, session = '', state = 'ready', lease_session = NULL,"
                 " lease_until = NULL WHERE id = ?", (LANE, row["id"]))
    return True


def stranded(g: Graph) -> int:
    """Seats still held in the lane 'session' of a session that is over (one that ran out, not ended by end, or is gone):
    each goes back as end gives it back, so the next session is handed it. How many went back."""
    rows = g.db.execute("SELECT q.* FROM k_queue q LEFT JOIN k_sessions s ON s.id = q.session"
                        " WHERE q.lane = 'session' AND q.ref LIKE ? AND q.state IN ('ready', 'leased')"
                        " AND (s.id IS NULL OR s.closed IS NOT NULL)", (f"{REF}%",)).fetchall()
    for r in rows:
        give_back(g, dict(r))
    return len(rows)


def _clause_is(g: Graph, nid: str, token: str) -> bool:
    """Whether the clause names something there is: a node id, a short name of the node's topic (or topic/short), a card."""
    from . import gates

    if token.startswith("n:"):
        return g.get_node(token) is not None
    if "/" in token:
        topic, _, rid = token.partition("/")
        r = g.db.execute("SELECT id FROM k_nodes WHERE type = 'entry' AND json_extract(attrs, '$.name') = ?", (topic,)).fetchone()
        return bool(r and gates._by_rid(g, r[0], rid))
    if any(gates._by_rid(g, E, token) for E in gates._entries_of(g, nid)):
        return True
    try:
        return graphs.hb().db.execute("SELECT 1 FROM entries WHERE id = ?", (token,)).fetchone() is not None
    except Exception:  # noqa: BLE001
        return False


def source(g: Graph, nid: str) -> list[str]:
    """What the user said, for a node written as theirs: the items that carried it (item_links 'wrote', U87), and the
    item of a site answer its evidence names. A site answer gives the question put and the user's words, read from the
    queue where workqueue.answer kept them; a chat message's intake gives only the words it was taken in by, which are
    the model's (its turn is read in the conversation: conversation_search)."""
    from . import workqueue

    n = g.get_node(nid)
    ev = (((n or {}).get("attrs") or {}).get("evidence") or "")
    ids = [int(r[0]) for r in g.db.execute("SELECT item FROM k_queue_about WHERE target = ? AND how = 'wrote' ORDER BY item",
                                           (nid,))] if _has_about(g) else []
    if SITE.search(ev):
        ids += [int(m) for m in ITEM.findall(ev)]
    out: list[str] = []
    for i in dict.fromkeys(ids):
        r = g.db.execute("SELECT id, lane, kind, ref, text, response, why, closed FROM k_queue WHERE id = ?", (i,)).fetchone()
        if r is None:
            continue
        if r["lane"] == "wait" and (r["response"] or "").startswith(THE_USER):
            asked, words, ask = r["text"] or "", r["response"][len(THE_USER):], i
        elif (r["text"] or "").startswith(workqueue.ANSWERED + ": "):
            words, _, asked = r["text"][len(workqueue.ANSWERED) + 2:].partition("\n  to what was put to them: ")
            answered = workqueue.abouts(g, i, "answers")
            ask = int(answered[0][len(workqueue.ITEM):]) if answered else i
        elif r["kind"] == "card" and r["ref"] == workqueue.INTAKE:
            out.append(f"SOURCE     a message taken in by item {i}, in the model's words: {' '.join((r['text'] or '').split())[:300]}"
                       " — its turn is read in the conversation")
            continue
        else:
            continue
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(r["closed"])) if r["closed"] else ""
        out += [f"SOURCE     the site answer, item {ask}{f' (answered {when})' if when and r['lane'] == 'wait' else ''}"
                f" — cite it as turn: approvals:{ask}",
                f"  asked:   {' '.join(asked.split())[:400]}",
                f"  said:    {' '.join(words.split())[:600]}"]
    return list(dict.fromkeys(out))


def verdicts(g: Graph, case: int) -> list[str]:
    """What the expert's seat is shown when it is popped: the other seats' verdicts of its case, as _goal gives them to
    the model route (FOCUS['expert']: 'pop shows them')."""
    out = [f"- {r[0][len(REF):]}: {(r[1] or '')[:400]}" for r in g.db.execute(
        "SELECT ref, response FROM k_queue WHERE parent = ? AND ref != ? AND state = 'done' ORDER BY id",
        (case, f"{REF}expert"))]
    return ["OTHER SEATS (their verdicts: thesis: its grounds; antithesis: substitution, then loss or packing):", *out] if out else []


def _has_about(g: Graph) -> bool:
    return g.db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'k_queue_about'").fetchone() is not None


def judged(g: Graph, row: dict[str, Any], response: str, now: float) -> tuple[bool, list[str]]:
    """The ack of a seat: (whether it is answered, lines). A verdict without its pointers keeps the item."""
    from . import workqueue

    text = response or ""
    v, c, t = VERDICT.search(text), CLAUSE.search(text), TURN.search(text)
    case = g.db.execute("SELECT * FROM k_queue WHERE id = ?", (row["parent"],)).fetchone()
    nid = case["ref"] if case else ""
    missing = [w for w, m in (("pass or flag", v), ("clause: <node or card>", c), ("turn: chat:<where> or approvals:<item>", t)) if not m]
    if not missing and not _clause_is(g, nid, c.group(1)):
        missing = [f"a clause that is a node or a card ({c.group(1)!r} is neither)"]
    if missing:
        return False, [f"  a verdict stands on its pointers: {', '.join(missing)} — {SAY}"]
    lines = [f"  verdict {v.group(1).lower()} on {_name(g, nid)}, held to {c.group(1)}"]
    if case is None:
        return True, lines
    role = row["ref"][len(REF):]
    if role != "expert":
        left = g.db.execute("SELECT count(*) FROM k_queue WHERE parent = ? AND ref != ? AND id != ? AND state NOT IN ('done', 'dropped')",
                            (case["id"], f"{REF}expert", row["id"])).fetchone()[0]
        if left == 0:
            g.db.execute("UPDATE k_queue SET state = 'ready' WHERE parent = ? AND ref = ? AND state = 'held'",
                         (case["id"], f"{REF}expert"))
            lines.append("  the other seats have answered: the expert's seat is open")
            lines += _to_model(g, case, {row["id"]: text}, now)
        return True, lines
    g.db.execute("UPDATE k_queue SET state = 'done', closed = ?, response = ? WHERE id = ?", (now, text[:300], case["id"]))
    if v.group(1).lower() == "flag":
        n = g.get_node(nid)
        name = _name(g, nid)
        before = ((n or {}).get("attrs") or {}).get("disputed") or ""
        if n is not None:
            said = f"review case {case['id']}: {text[:200]}"
            g.update_node(nid, actor="kernel", attrs={"disputed": f"{before} ‖ {said}"[-600:] if before else said},
                          validate=False)
        opened = g.db.execute("SELECT id, text FROM k_queue WHERE kind = 'task' AND state IN ('ready', 'leased')"
                              " AND why LIKE 'review case %' AND text LIKE ? ORDER BY id LIMIT 1",
                              (f"Review case% flagged {name}: %",)).fetchone()
        if opened is not None:  # one dispute a node: the second flag joins the correction that is open, both clauses in it
            body = opened["text"][:-len(TAIL)] if opened["text"].endswith(TAIL) else opened["text"]
            head = body.replace("Review case ", "Review cases ", 1).replace(" flagged ", f", {case['id']} flagged ", 1)
            more = f" ‖ case {case['id']}: {text}"[:max(0, workqueue.MAX_TEXT - len(head) - len(TAIL))]
            g.db.execute("UPDATE k_queue SET text = ?, why = ? WHERE id = ?",
                         ((head + more + TAIL)[:workqueue.MAX_TEXT],
                          f"review case {case['id']} (and earlier)", opened["id"]))
            lines.append(f"  the expert flagged it: {name} was disputed already; this flag joins its open correction "
                         f"({opened['id']})")
            return True, lines
        i = g.db.execute("INSERT INTO k_queue (lane, session, kind, ref, text, why, topic, priority, mandatory, ready, created)"
                         " VALUES ('user', '', 'task', '', ?, ?, ?, 3, 0, ?, ?)",
                         ((f"Review case {case['id']} flagged {name}: {text[:300]}" + TAIL)[:workqueue.MAX_TEXT],
                          f"review case {case['id']}", case["topic"], now, now)).lastrowid
        workqueue.keep_for(g, int(i), case["text"])  # it comes back to the conversation that wrote it
        lines.append(f"  the expert flagged it: {name} is disputed, its correction queued ({i}) for the conversation "
                     "that wrote it")
    return True, lines


# ── the expert's seat: the user's choice (U72) ────────────────────────────


class ReviewError(ValueError):
    """A choice of the expert's seat that is refused, said to the person."""


def choice(g: Graph) -> dict[str, Any]:
    """Who sits in the expert's seat: {mode: chat} unless the user chose a model ({mode: model, key, model, max_cost})."""
    n = g.get_node(SETTING)
    a = (n or {}).get("attrs") or {}
    if n is None or n["type"] != "setting" or n["author"] != "user" or a.get("mode") != "model":
        return {"mode": "chat"}
    return {"mode": "model", "key": a.get("key", ""), "model": a.get("model", ""), "max_cost": float(a.get("max_cost") or 0)}


def choose(g: Graph, mode: str, *, key: str = "", model: str = "", max_cost: Any = None, mine: Any = (),
           actor: str = "user") -> dict[str, Any]:
    """The user's choice of the expert's seat, from the settings page (actor user; never a tool's). `mine`: the user's
    keys ('provider/label'). A model needs one of them, a model name, and a cost limit in USD (0: only counted)."""
    from .agents.team import TeamError, check_routes

    if actor != "user":
        raise ReviewError("only the user chooses who sits in the expert's seat (on the settings page)")
    if mode not in MODES:
        raise ReviewError(f"mode: one of {', '.join(MODES)}")
    attrs: dict[str, Any] = {"mode": mode}
    if mode == "model":
        if key not in set(mine):
            raise ReviewError(f"{key or '(none)'} is not one of your keys")
        try:
            cost = float(max_cost)
        except (TypeError, ValueError):
            raise ReviewError("a cost limit in USD (0: only counted)") from None
        if not 0 <= cost <= 1000:
            raise ReviewError("a cost limit from 0 to 1000 USD")
        try:
            route = check_routes([{"key": key, "model": str(model).strip(), "roles": ["lead"]}])[0]
        except TeamError as e:
            raise ReviewError(str(e)) from e
        attrs |= {"key": route["key"], "model": route["model"], "max_cost": cost}
    from .agents import package

    package.install(g)  # the type 'setting' is the agents vocabulary's
    if g.get_node(SETTING) is None:
        g.put_node(SETTING, "setting", actor="user", attrs=attrs)
    else:
        g.update_node(SETTING, actor="user", attrs={"key": None, "model": None, "max_cost": None, **attrs})
    return choice(g)


def _goal(g: Graph, case: Any, verdicts: list[str]) -> str:
    """What the expert's run is told: the node, what it rests on, the other seats' verdicts, and the form of its answer."""
    nid = case["ref"]
    n = g.get_node(nid) or {}
    a = n.get("attrs") or {}
    basis = [g.get_node(e["dst"]) for e in g.edges(src=nid, type_="basis")][:6]
    lines = [
        "You are the expert in a review panel of a research ledger. Nothing is to be run or written: read what follows "
        "and answer once. A pass is 'nothing found to stop it', never an approval of what the user decides.",
        f"The node under review, {_name(g, nid)} ({nid}), written as the user's: {n.get('content', '')}",
        f"Its evidence: {a.get('evidence', '') or '(none)'}",
        *source(g, nid),
        *[f"It rests on {_name(g, b['id'])}: {b['content'][:300]}" for b in basis if b],
        "The other seats' verdicts (thesis: its grounds; antithesis: substitution, then loss or packing):",
        *[f"- {v[:400]}" for v in verdicts],
        FOCUS["expert"][0].replace("(pop shows them)", "(above)"),
        "Answer with one line and nothing else: 'pass | flag · clause: <a node id or short name it is held to> · "
        "turn: chat:<where the user said it, as a seat above gives it> (or approvals:<item>, as SOURCE gives it) · <why, in a line>'.",
    ]
    return "\n".join(lines)


def _to_model(g: Graph, case: Any, given: dict[int, str], now: float) -> list[str]:
    """The expert's seat has opened: where the user chose a model, its run begins (the user's approval given ahead).
    `given`: verdicts acked in this very call (their rows are written after). Lines saying so."""
    c = choice(g)
    if c["mode"] != "model":
        return []
    seat = g.db.execute("SELECT id FROM k_queue WHERE parent = ? AND ref = ? AND state = 'ready'", (case["id"], f"{REF}expert")).fetchone()
    if seat is None:
        return []
    if c["key"] not in _keys():
        return [f"  the expert's seat stays a chat seat: the key you chose ({c['key']}) is no longer yours; choose again in the settings"]
    verdicts = [given.get(r[0]) or r[1] or "" for r in g.db.execute(
        "SELECT id, response FROM k_queue WHERE parent = ? AND ref != ? ORDER BY id", (case["id"], f"{REF}expert"))]
    try:
        run = _begin(g, _goal(g, case, verdicts), c, case["id"])
    except Exception as e:  # noqa: BLE001 — a key gone, a grant refused: the seat stays a chat seat
        return [f"  the expert's seat stays a chat seat: the model you chose could not start ({str(e)[:160]})"]
    g.db.execute("UPDATE k_queue SET state = ?, lane = ?, response = ? WHERE id = ?", (ANSWERING, LANE, run, seat[0]))
    return [f"  the expert's seat is taken by {c['model']} on {c['key']} (run {run}), as you chose in the settings"]


def _keys() -> set[str]:
    """The keys the store's user has now ('provider/label'), never the keys themselves."""
    from .agents_api import keystore, owner

    uid, data = owner(graphs.hb())
    return {k.ref for k in keystore(data).list(uid)}


def _begin(g: Graph, goal: str, c: dict[str, Any], case: int) -> str:
    """One agent on the chosen route, at most EXPERT_STEPS turns and the chosen cost; the runner is told."""
    from .agents import crew
    from .agents.team import Team
    from .agents.workspace import Workspace

    ws = Workspace(graphs.hb())
    run = Team(ws.g).begin(goal, {"routes": [{"key": c["key"], "model": c["model"], "roles": ["lead"]}], "max_agents": 1,
                                  "max_spawns": 1, "max_depth": 1, "max_steps": EXPERT_STEPS, "max_cost": c["max_cost"]},
                           title=f"Review case {case}: the expert's seat", actor="user", review_case=case)
    crew.mark(ws, run)
    return run


def _outcome(g: Graph, run: str) -> tuple[str, str | None]:
    """A run's phase and its result's text (None while it has none)."""
    from .agents.team import Team

    n = g.get_node(run)
    if n is None:
        return "gone", None
    res = Team(g).result(run)
    return str((n.get("attrs") or {}).get("phase") or ""), (res["content"] if res else None)


def collect(g: Graph, now: float) -> list[str]:
    """The experts' runs that ended: each answer is judged as an ack is; one without its pointers, or a run that ended
    without one, puts the seat back as a chat seat. Lines saying so."""
    from . import workqueue

    out = []
    for r in g.db.execute("SELECT * FROM k_queue WHERE ref = ? AND state = ?", (f"{REF}expert", ANSWERING)).fetchall():
        row = dict(r)
        phase, text = _outcome(g, row["response"] or "")
        if text is None and phase not in ("done", "failed", "cancelled", "gone"):
            continue  # still at work
        ok, said = judged(g, row, text or "", now) if text is not None else (False, [])
        if ok:
            g.db.execute("UPDATE k_queue SET state = 'done', closed = ?, response = ? WHERE id = ?", (now, (text or "")[:300], row["id"]))
            out.append(f"REVIEW: case {row['parent']}: the expert ({row['response']}) answered: " + (said[0].strip() if said else ""))
            out += said[1:]
        else:
            g.db.execute("UPDATE k_queue SET state = 'ready', lane = ?, session = '', response = NULL WHERE id = ?", (LANE, row["id"]))
            workqueue.keep_for(g, row["id"], "")
            out.append(f"REVIEW: case {row['parent']}: the model's answer did not stand ({phase}); its seat is a chat seat again")
    return out
