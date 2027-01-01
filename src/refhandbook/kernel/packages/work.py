"""Knowledge work as a kernel package: the types a statement can be, the states of each, the one basis
edge, and the rules that say what is open in a topic, what is wrong in it, and what keeps a session open.

Nothing here knows a subject. A topic is an entry node, and what belongs to it is what it routes to (`ref`).
A node holds one statement; it rests on other nodes by `basis` and on nothing else. Every check is a rule."""

from __future__ import annotations

import hashlib
import json

from ..graph import Graph

PKG = "work"
BASIS = "basis"  # the source rests on the target: the only link a check follows

# type -> (the letter its short names start with, what one node of it states, its states: the first is the default)
TYPES: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "directive": ("U", "one thing the user is after (an ask, a decision, a correction): its intent, inferred, not their wording",
                  ("active", "question", "answered", "done", "blocked", "superseded")),
    "criterion": ("C", "one criterion a judgment is made by", ("mandatory", "free", "superseded")),
    "reading": ("R", "one reading of a term the user uses, or one possible intent of what they said", ("proposed", "confirmed", "superseded", "refuted")),
    "symbol": ("S", "one symbol and what it denotes", ("proposed", "confirmed", "superseded")),
    "assumption": ("A", "one premise", ("proposed", "on", "off", "superseded", "stale")),
    "unknown": ("Z", "one unknown, isolated so that nothing rests on its value", ("isolated", "superseded")),
    "result": ("T", "one result taken from outside, with its source", ("proposed", "on", "superseded", "refuted", "stale")),
    "object": ("E", "one object or structure, defined", ("proposed", "established", "open", "superseded", "stale", "history")),
    "claim": ("H", "one claim that is true or false",
              ("open", "true", "false", "undecided", "supports", "contradicts", "inconclusive", "superseded",
               "refuted", "stale", "history", "proposed")),
    "approximation": ("X", "one approximation and where it holds", ("proposed", "on", "off", "superseded", "stale")),
    "parked": ("P", "one byproduct set aside", ("parked", "superseded")),
    "plan": ("K", "one next action", ("queued", "running", "blocked", "done", "dropped", "superseded", "stale")),
}
LETTER = {t: v[0] for t, v in TYPES.items()}
DOCUMENT, DOC_LETTER = "document", "D"
DOC_ROLES = ("working", "deliverable", "source")
VERDICTS = ("open", "true", "false", "undecided", "stale", "supports", "contradicts", "inconclusive")

# state classes: what a rule asks of a state
CLASSES: dict[str, set[str]] = {
    "live": {"active", "question", "open", "proposed", "stale", "queued", "running", "blocked"},
    "invalidating": {"off", "superseded", "refuted", "stale", "false"},
    "finished": {"done", "dropped", "superseded", "refuted", "history"},
    "not_basis": {"off", "superseded", "refuted", "stale", "false", "question", "proposed", "history", "dropped"},
    "not_citable": {"superseded", "stale", "dropped"},
    "withdrawn": {"superseded", "refuted", "stale"},  # what a model-origin node may not rest on
    "verdict_exempt": {"superseded", "refuted", "history", "stale"},  # a main verdict need not match these
    "rejudge": {"stale", "proposed", "open"},
    "k_live": {"queued", "running", "blocked"},
    "u_open": {"active", "question"},
}
AWAITS = "awaits"  # a plan waits for its target to end (a job): its next action is due when the target is finished
AWAITING, DUE = "running", "queued"  # a plan's state while what it awaits is in flight, and once that has ended
EDGES = (
    ("on", "worked_on_by", "A plan or a directive works on the target (where it works, not what it rests on)."),
    (AWAITS, "awaited_by",
     "A plan waits for the target to end (a job): its next action is due when the target is finished."),
    ("replaces", "replaced_by", "The source stands in place of the target; it does not rest on it."),
    # what two statements held side by side are to each other (near.py): no check rests on these but the ones below
    ("same", "same_as", "The two say one thing: one of them is kept."),
    ("contradicts", "contradicted_by", "The two cannot both stand."),
    ("narrows", "narrowed_by", "The source holds in a part of where the target holds; both stand."),
    ("apart", "apart_from", "Held side by side and found to share words only."),
    ("member", "member_of", "A configuration contains this premise."),
    ("of", "has_verdict", "A verdict cell judges this claim."),
    ("under", "judges", "A verdict cell is judged under this configuration."),
)


def _states(states: tuple[str, ...]) -> dict[str, list[str]]:
    return {s: sorted(c for c, members in CLASSES.items() if s in members) for s in states}


def key(*words: str) -> str:
    """A regex for 'the text starts with this word', case-insensitively, spelled with ASCII classes
    (`(?i)` would also fold Unicode letters)."""
    alts = "|".join("".join(f"[{c.upper()}{c.lower()}]" for c in w) for w in words)
    return rf"^\s*(?:{alts})(?![A-Za-z])"


def _r(id: str, phase: str, body: str, message: str = "", applies_to: str = "*", severity: str = "block") -> dict:
    return dict(id=id, phase=phase, body=body, message=message, applies_to=applies_to, severity=severity, pkg=PKG)


RULES = [
    # ── vocabulary ───────────────────────────────────────────────────────
    # a statement node X routed from topic E, by the short name R it has (attr rid)
    _r("w_row", "derive",
       "w_row(E, X, R, T) :- edge(E, ref, X), node(E, entry, _), node(X, T, _), tclass(T, row), attr(X, rid, R)."),
    _r("w_model", "derive", 'w_model(X) :- origin(X, O), prefix(lower(O), "model").'),
    _r("w_rests", "derive", "w_rests(X, D) :- edge(X, Rel, D), tclass(Rel, dep)."),
    _r("w_target", "derive", "w_target(X, Dn, D) :- w_rests(X, Dn), attr(Dn, rid, D)."),
    # what can be a basis and is still in use: not a directive or a plan, not finished, not stale
    _r("w_knows", "derive",
       "w_knows(E, X, R) :- w_row(E, X, R, T), T != plan, T != directive, not class(X, finished), not node(X, _, stale)."),
    _r("w_verdict", "derive",
       "w_verdict(V, H, C, HC, CN) :- node(V, verdict, _), edge(V, of, H), edge(V, under, C),"
       " attr(V, claim, HC), attr(V, config, CN)."),
    _r("w_v_ok", "derive",
       "w_v_ok(V, H, C, HC, CN) :- w_verdict(V, H, C, HC, CN), not node(H, missing, _), not node(C, missing, _)."),
    _r("w_v_true", "derive", "w_v_true(V, H, C, HC, CN) :- w_v_ok(V, H, C, HC, CN), node(V, _, true)."),
    _r("w_member", "derive", """
        w_member(C, M) :- edge(C, member, M).
        w_member(C, M) :- node(C, config, _), attr(C, synthetic, 1), edge(E, ref, C), w_row(E, M, _, assumption), node(M, _, on).
        w_member(C, M) :- node(C, config, _), attr(C, synthetic, 1), edge(E, ref, C), w_row(E, M, _, result), node(M, _, on).
    """),
    _r("w_doc", "derive",
       "w_doc(E, Dn, D, Role) :- edge(E, ref, Dn), node(E, entry, _), node(Dn, document, _), attr(Dn, rid, D), attr(Dn, role, Role)."),
    _r("w_doc_planned", "derive", 'w_doc_planned(Dn) :- attr(Dn, plan, P), P != null, P != "".'),
    # a session and the topics it worked in; a directive another open session has in hand
    _r("w_s_topic", "derive", """
        w_s_topic(S, E) :- node(S, session, _), edge(S, touched, X), not node(X, entry, _), edge(E, ref, X), node(E, entry, _).
        w_s_topic(S, E) :- node(S, session, _), edge(S, touched, E), node(E, entry, _).
    """),
    _r("w_held", "derive", "w_held(S, X) :- node(S, session, _), edge(T, touched, X), node(T, session, open), T != S."),
    _r("w_wrote", "derive", "w_wrote(S) :- edge(S, touched, X), node(X, T, _), tclass(T, row)."),
    _r("w_touched_u", "derive", """
        w_touched_u(S) :- edge(S, touched, X), node(X, directive, _).
        w_touched_u(S) :- edge(S, carry, X), node(X, directive, _).
    """),
    _r("w_idle", "derive", 'w_idle(S) :- attr(S, idle, I), I != null, I != "".'),

    # ── check: what is wrong in a topic (Self). An error keeps a session that worked in it from ending ──
    _r("w_c_state", "check", "w_c_state(R, S) :- w_row(Self, X, R, T), node(X, T, S), not state_decl(T, S).",
       "{R}: {S!r} is not a state of its type", "entry"),
    _r("w_c_model_on", "check", "w_c_model_on(R) :- w_row(Self, X, R, assumption), node(X, _, on), w_model(X).",
       "{R}: a premise the model wrote is on; only the user adopts it (then set its by to 'user(adopted)')", "entry"),
    _r("w_c_sourced", "check",
       f'w_c_sourced(R) :- w_row(Self, X, R, _), attr(X, evidence, E), match(E, "{key("sourced")}"),'
       ' not match(lower(E), "chat:|file:|https?://").',
       "{R}: 'sourced' without a locator (chat:<uuid>, file:<path>, or a URL)", "entry"),
    _r("w_c_recall", "check",
       r'w_c_recall(R) :- w_row(Self, X, R, _), attr(X, evidence, E), match(lower(E), "\brecall"),'
       r' not match(lower(E), "\[unverified\]").',
       "{R}: recall is not evidence: retrieve it, or mark it [unverified]", "entry"),
    _r("w_c_not_found", "check",
       r'w_c_not_found(R) :- w_row(Self, X, R, _), attr(X, evidence, E), match(lower(E), "not found:\s*($|[·;])").',
       "{R}: 'not found:' must name the calls that were made", "entry"),
    _r("w_c_closure", "check",
       'w_c_closure(R) :- w_row(Self, X, R, T), T != plan, node(X, _, proposed), w_model(X),'
       ' attr(X, evidence, E), not match(lower(E), "closure:").',
       "{R}: the model proposes it without 'closure: <which of the user's givens it was checked against>'", "entry"),
    # several turns each quoted under one chat locator (turn 2 "…", turn 4 "…") are one locator, not a history
    _r("w_w_accreting", "check", """
        w_w_accreting(R) :- w_row(Self, X, R, _), attr(X, evidence, E), match(lower(E), "(?s)(correction|addendum|update[ds]?|revised|edit(ed)?|was|정정|추가|수정|갱신)\\s*[:：].*(correction|addendum|update[ds]?|revised|edit(ed)?|was|정정|추가|수정|갱신)\\s*[:：]").
        w_w_accreting(R) :- w_row(Self, X, R, _), attr(X, evidence, E), match(lower(E), "(?s)\\b(turn|session)\\s*\\d+\\b(?!\\s*[\\x22“]).*\\b(turn|session)\\s*\\d+\\b|\\b(turn|session)\\s*\\d+\\b.*\\b(turn|session)\\s*\\d+\\b(?!\\s*[\\x22“])").
    """, "{R}: its evidence holds a history; replace it with the current state (the log keeps the history)", "entry", "warn"),
    _r("w_c_missing", "check",
       "w_c_missing(R, D) :- w_knows(Self, X, R), w_target(X, Dn, D), node(Dn, missing, _).",
       "{R}: rests on {D}, which does not exist", "entry"),
    _r("w_c_model_basis", "check",
       "w_c_model_basis(R, D, O) :- w_knows(Self, X, R), w_target(X, Dn, D), not node(Dn, missing, _),"
       " w_model(Dn), not w_model(X), origin(X, O).",
       "{R}: rests on {D}, which the model wrote; a {O} node cannot (set {R} by model, or have the user adopt {D})", "entry"),
    _r("w_c_bad_basis", "check", """
        w_c_bad_basis(R, D, S) :- w_knows(Self, X, R), not w_model(X), w_target(X, Dn, D),
            not node(Dn, missing, _), class(Dn, not_basis), node(Dn, _, S).
        w_c_bad_basis(R, D, S) :- w_knows(Self, X, R), w_model(X), w_target(X, Dn, D),
            not node(Dn, missing, _), class(Dn, withdrawn), node(Dn, _, S).
    """, "{R}: rests on {D}, which is {S}: re-derive {R}, set it stale, or unlink that basis", "entry"),
    _r("w_c_pointer", "check",
       'w_c_pointer(R, D) :- w_knows(Self, X, R), w_target(X, Dn, D), not node(Dn, missing, _),'
       f' attr(Dn, evidence, DE), match(DE, "{key("pointer")}").',
       "{R}: rests on {D}, which is only a pointer: retrieve the original", "entry"),
    _r("w_w_unknown", "check",
       "w_w_unknown(R, D) :- w_knows(Self, X, R), w_target(X, Dn, D), node(Dn, unknown, _).",
       "{R}: uses the isolated unknown {D}: confirm it appears only as a symbol", "entry", "warn"),
    _r("w_w_unverified", "check",
       r'w_w_unverified(R, E, D) :- w_knows(Self, X, R), w_target(X, Dn, D), not node(Dn, missing, _),'
       r' attr(Dn, evidence, DE), match(DE, "(?i)^\s*\[?unverified\b"), attr(X, evidence, E),'
       f' match(E, "{key("computed", "followed", "sourced")}").',
       "{R}: evidence {E!r} rests on [unverified] {D}; the conclusion is at most [unverified]", "entry", "warn"),
    # two statements held side by side (near.py): what was found between them stays an error until it is settled
    _r("w_used", "derive", "w_used(X) :- node(X, T, _), tclass(T, row), not class(X, finished), not class(X, invalidating)."),
    _r("w_pair", "derive", """
        w_pair(E, X, Y, Rel) :- edge(E, ref, X), node(E, entry, _), edge(X, Rel, Y), Rel = contradicts, w_used(X).
        w_pair(E, X, Y, Rel) :- edge(E, ref, X), node(E, entry, _), edge(X, Rel, Y), Rel = same, w_used(X).
        w_pair(E, X, Y, Rel) :- edge(E, ref, X), node(E, entry, _), edge(Y, Rel, X), Rel = contradicts, w_used(X), not edge(E, ref, Y).
    """),
    _r("w_c_contradicts", "check",
       "w_c_contradicts(R, D) :- w_pair(Self, X, Y, contradicts), w_used(Y), attr(X, rid, R), attr(Y, xref, D).",
       "{R}: contradicts {D}, and both are in use: withdraw one (set state), or narrow one; what the user stated "
       "gives way only to what the user said later", "entry"),
    _r("w_c_same", "check",
       "w_c_same(R, D) :- w_pair(Self, X, Y, same), w_used(Y), attr(X, rid, R), attr(Y, xref, D).",
       "{R}: says what {D} says, and both are in use: keep the first (route it here with ref), withdraw the other", "entry"),
    _r("w_c_revived", "check",
       "w_c_revived(R, D, S) :- w_pair(Self, X, Y, same), node(Y, _, S), class(Y, invalidating), attr(X, rid, R), attr(Y, xref, D).",
       "{R}: says again what {D} said, which is {S}: withdraw it, or say in its evidence what is new since", "entry"),
    _r("w_c_v_unknown", "check", """
        w_c_v_unknown(HC, CN) :- w_verdict(V, H, C, HC, CN), edge(Self, ref, V), node(H, missing, _).
        w_c_v_unknown(HC, CN) :- w_verdict(V, H, C, HC, CN), edge(Self, ref, V), node(C, missing, _).
    """, "verdict {HC}@{CN}: its claim or its configuration does not exist", "entry"),
    _r("w_c_external", "check",
       "w_c_external(HC, CN, D) :- w_v_true(V, H, C, HC, CN), edge(Self, ref, V), w_target(H, Dn, D),"
       " edge(Self, ref, Dn), node(Dn, result, _), not w_member(C, Dn).",
       "{HC}@{CN}: true, but it rests on the outside result {D}, which is not in configuration {CN!r}", "entry"),
    _r("w_c_main_status", "check",
       'w_c_main_status(HC, HK, VV) :- w_v_ok(V, H, C, HC, "main"), edge(Self, ref, V), node(V, _, VV),'
       " node(H, _, HK), HK != VV, not class(H, verdict_exempt).",
       "{HC}: its state {HK!r} disagrees with its main verdict {VV!r}", "entry"),
    _r("w_c_cfg_missing", "check",
       "w_c_cfg_missing(CN, M) :- edge(Self, ref, C), node(C, config, _), attr(C, name, CN),"
       " edge(C, member, Mn), node(Mn, missing, _), attr(Mn, rid, M).",
       "configuration {CN}: its member {M} does not exist", "entry"),

    # ── obligation: what is open in a topic (Self); start and the topic's own view list it ──
    _r("w_o_directive", "obligation", "w_o_directive(R) :- w_row(Self, X, R, directive), class(X, u_open).",
       "DIRECTIVE {R}: do it, or carry it with a reason", "entry", "info"),
    _r("w_o_plan", "obligation", "w_o_plan(R) :- w_row(Self, X, R, plan), class(X, k_live).",
       "PLAN {R}: queued, running or waiting", "entry", "info"),
    _r("w_o_rejudge", "obligation",
       "w_o_rejudge(R) :- w_row(Self, X, R, T), T != plan, T != directive, class(X, rejudge).",
       "RE-JUDGE {R}", "entry", "info"),
    _r("w_o_stale_verdict", "obligation",
       "w_o_stale_verdict(R) :- edge(Self, ref, V), node(V, verdict, stale), attr(V, rid, R).",
       "STALE VERDICT {R}: recheck it", "entry", "info"),
    _r("w_o_doc_plan", "obligation", 'w_o_doc_plan(D) :- w_doc(Self, Dn, D, "deliverable"), w_doc_planned(Dn).',
       "DOCUMENT {D}: its planned changes are not written into it", "entry", "info"),
    _r("w_o_doc_behind", "obligation", """
        w_o_doc_behind(D) :- w_doc(Self, Dn, D, "deliverable"), not w_doc_planned(Dn), attr(Dn, sync_clock, C),
            C != 0, w_row(Self, X, _, T), T != plan, T != directive, attr(X, clock, K), K > C.
    """, "DOCUMENT {D}: the topic changed after it was last synced", "entry", "info"),
    _r("w_o_review", "obligation",
       "w_o_review(N) :- node(Self, entry, _), attr(Self, sessions, T), attr(Self, reviewed, R), N = T - R, N >= 7.",
       "REVIEW: {N} sessions since this topic's procedure was last reviewed (lookup('review'))", "entry", "info"),

    # ── close: what a session (Self) leaves; said at end, never holding it open (the work queue carries it) ──
    _r("w_b_directive", "close",
       "w_b_directive(R) :- w_s_topic(Self, E), w_row(E, X, R, directive), class(X, u_open),"
       " not edge(Self, touched, X), not edge(Self, carry, X), not w_held(Self, X).",
       "DIRECTIVE {R} is open: this session neither changed it (set) nor carried it (carry)", "session", "warn"),
    _r("w_b_no_directive", "close",
       "w_b_no_directive(Self) :- w_wrote(Self), not w_touched_u(Self), not w_idle(Self).",
       "NO DIRECTIVE: nodes were written but none says what the user asked: add it as a directive, "
       'or end(session, idle="<why nothing was asked>")', "session", "warn"),
]


def digest() -> str:
    """The package's version: a hash of its rules and vocabulary (runtime.upgrade_packages installs on a change)."""
    spec = json.dumps([RULES, TYPES, {s: sorted(v) for s, v in CLASSES.items()}, EDGES, BASIS, VERDICTS, DOC_ROLES],
                      sort_keys=True, default=sorted)
    return hashlib.sha256(spec.encode()).hexdigest()[:16]


def vocabulary(g: Graph, actor: str = "kernel") -> None:
    """Define the types and the links alone (idempotent): what a store's nodes need to be read and written,
    whether or not the rules can be installed beside the store's own (graph_only.migrate, when they cannot)."""
    with g.tx():
        g.define_type("session", "scope", actor=actor, pkg=PKG, binding="manual",
                      description="One conversation's span of work: opened by start, closed by end.")
        for t, (letter, what, states) in TYPES.items():
            g.define_type(t, "node", actor=actor, pkg=PKG, states=_states(states),
                          classes=["row"] + (["premise"] if t in ("assumption", "result") else []),
                          description=f"{letter}: {what}")
        g.define_type("verdict", "node", actor=actor, pkg=PKG, states=_states(VERDICTS),
                      description="The verdict of one claim under one configuration.")
        g.define_type("config", "node", actor=actor, pkg=PKG, description="A set of premises a claim is judged under.")
        g.define_type(DOCUMENT, "node", actor=actor, pkg=PKG, states={r: [] for r in DOC_ROLES},
                      description=f"{DOC_LETTER}: one document, by its role (source: the user's original; "
                                  "deliverable: written for the user; working: the model's own).")
        g.define_type(BASIS, "edge", actor=actor, pkg=PKG, inverse="basis_of", classes=["dep", "basis"],
                      description="The source rests on the target: the only link a check follows.")
        for name, inverse, desc in EDGES:
            g.define_type(name, "edge", actor=actor, pkg=PKG, inverse=inverse, description=desc)


def install(g: Graph, actor: str = "kernel", skip: set[str] | frozenset[str] = frozenset()) -> None:
    """Define the vocabulary and the rules (idempotent). Rules named in `skip` are left as the store has
    them (a user's change, kept across an upgrade). The entry vocabulary is installed before this one:
    the topic rules apply to `entry`."""
    with g.tx():
        vocabulary(g, actor)
        g.define_rules([r for r in RULES if r["id"] not in skip], actor=actor)
