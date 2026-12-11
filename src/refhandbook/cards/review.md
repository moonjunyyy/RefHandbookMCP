# Review the rules
WHEN: a topic lists REVIEW, or a process question exposed a missing, ambiguous or stale rule
KEYS: review; rule change; propose a rule; 규칙 검토; 규칙 제안
GOAL: the smallest rule change that removes a class of failure is proposed, or "no gap" is recorded

* The rule, not the instance. Propose; never patch around it.
1. Read what happened since the last review: refusals, carries, repeated corrections (the topic's nodes; the user's words).
2. For each, name the generating rule, or its absence. One the rules handled as intended is not a gap: say so.
3. For a real gap write the smallest change: a card's wording (save_entry, at once), or a kernel rule as a record: cap(kind="rule", action="add", name, spec={phase, body, message, severity, replaces}) (lookup "rule language").
4. State its benefit and what correct work it would also stop. A rule the model adds runs as a warning on every topic at once: a finding on correct work means revise it.
5. Only the user adopts a rule (the approval page). Never treat a proposal as in force.
6. Record it: set(<topic>, "reviewed", <the finding, or "no gap: what was read">).
