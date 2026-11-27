# PAGE RV — Review the rules
KIND: checklist
TAGS: research, normal
TRIGGERS: REVIEW; review the rules; rule gap; the rules got in the way; propose a rule; device change; loophole; 규칙 점검; 절차 개선; 절차가 놓쳤다; 규칙의 구멍; 카드를 고친다
OBJECTIVE: Judge the device's rules against what happened since the last review, and propose the smallest rule change that removes a class of failure.

ENTRY — obligation: `REVIEW` in research_begin (7 sessions since the last review, or 3 signals: refusals, UNAFFECTED disposals, carries, drops).
ENTRY — object: a K routed `@RV`, from X2 or X3 when a diagnosis exposes a missing, ambiguous, conflicting or stale rule.
◆ The rule, not the instance. Propose; never patch around it.

1. Read what happened since the last review: `research_show(recent=…)` over
   those sessions and the log lines `refused:`, `UNAFFECTED`, `carry`, `dropped`.
   `cap(kind="rule")` lists the rule records, with the ones still awaiting
   approval and any a review deprecated.
2. For each signal, name the **generating rule**: the rule (or its absence)
   that produced the refusal, the drop or the carry. Group signals that one rule
   explains. A signal the rules handled as intended is not a gap: say so.
3. For a real gap, write the **smallest** change that removes the class of
   failure:
   - a kernel rule (check, obligation, close) in the rule language, as a rule
     record: `cap(kind="rule", action="add", name=<id>, spec={phase, body,
     message, severity, replaces})`; revise it with `action="update"` (a new
     version; the old ones stay in its history), and withdraw it with
     `action="remove"`; prefer revising one rule (`replaces`) over adding a
     second that overlaps it;
   - or a card wording change, made at once and recorded as an `E` row that
     names the card and what carries the change: a handbook card that is the
     machine's own is saved with `save_entry` and linked with `relate`; a
     research page (`rs-*`: the pages in the server's repository are their
     single source, and a saved copy is replaced at the next load) is changed
     on a topic branch of that repository. A `P` row (`proposal: <card> …`) is
     only for a change the user must judge first: one that widens what the
     model may do, or changes what the user is shown or asked.

   The body is a Datalog clause, `name(Head…) :- atom, atom.` (several clauses
   with one head may follow each other); the rule's name is its head predicate.
   Graph atoms: `node(Id, Type, State)`, `edge(Src, Type, Dst)`, `attr(Id, Key, V)`,
   `origin(Id, O)`, `class(Id, Class)`, `tclass(Type, Class)`; `Self` is the scope
   under evaluation (a `ledger` for `check`/`obligation`, a `session` for `close`).
   The research package derives the vocabulary a proposal normally uses:
   `rs_row(L, X, Rid, Sec)` (a row of ledger L), `rs_model(X)`, `rs_dep(X, Rel, Dn)`
   and `rs_target(X, Dn, Name)` (what a row rests on, and the name it is reported
   by), `rs_basis_row(L, X, Rid)` (a live non-K row), `rs_verdict(V, H, C, Hid, Cn)`,
   `rs_v_ok`, `rs_v_true`, `rs_member(C, M)`, `rs_doc(L, Dn, Did, Role)`,
   `rs_session_ledger(T, L)`, `rs_chat(T)`. Row types are `claim`, `object`,
   `result`, `assumption`, `directive`, `reading`, `symbol`, `criterion`,
   `unknown`, `approximation`, `parked`, `plan`; state classes include `live`,
   `invalidating`, `finished`, `not_basis`, `rejudge` (stale, proposed, open),
   `withdrawn`, `k_live`, `u_open`. Severity is `block`, `warn` or `info`; phase
   `check`, `obligation`, `close`, `pre` or `derive`. The full grammar is the
   docstring of `kernel/rules.py`.

   State the expected benefit and the plausible overconstraint (which correct
   work it would also stop). A one-off slip does not become a rule.
4. Read the trial: a proposal runs at once on every ledger as a **warning**.
   Its findings on the ledgers are printed. A finding on correct work is
   overconstraint: revise the proposal (same id) before asking for adoption.
5. Record the review with `research_review(why=…)`, even when no gap was
   found: `why` holds the finding, or "no gap: <signals read>". This resets
   the REVIEW obligation.
6. Only the user adopts a proposal: the approval page (`/agents` on the server's
   site), or on the server
   `refhandbook proposals`, then `refhandbook approve rule <id> --seen <sha>`
   (or `reject`). An approval names the version shown, and a rejected id cannot
   be proposed again. Never phrase a proposal as already in force.
7. A proposal must be cheap: it runs on every ledger at every call. One that
   takes over its budget (1 s) is refused, or retired when it meets a large
   ledger later.

**EXITS** (each exit returns objects; `<caller>` = the page of the K that routed here)

A REVIEW from research_begin needs no K: N1 runs these steps at SETTLE and takes no exit, except
that exit b's object is still pushed when a proposal was made.

- **a**: reviewed, no gap → push `resume` @<caller>
- **b**: rule or card changes proposed → push `await adoption of <rule ids / P#>` @USER
