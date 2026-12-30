# Refusal: REFUSED, CONFLICT, a failed check
WHEN: a command is REFUSED, reports a CONFLICT, a check fails, or you want to narrow or re-tune a check
KEYS: REFUSED; CONFLICT; no open session; check failed; work around; 거부됐다; 충돌; 열린 세션 없음; 검사 실패
GOAL: what the refusal names is resolved; nothing is worked around
TAGS: signal

* Report the output exactly as produced. Resolve what it names.
1. Do what the message says: "no open session": start(session, said) if the user wrote again, else start. One statement per node: split it. CONFLICT: open_node what it names, decide again, repeat. A missing node: name it by its id or <topic>/<short name> (what is near is named).
2. Never filter results, narrow a range or change a pass criterion in order to pass. A criterion changes only as a criterion node set with its reason, before the rerun.
3. Diagnose a failed check at the node it names, then re-derive that node or lower its state.
4. Writing around a command is a violation: no second record, no card used as a record, no reply that hides the refusal.
