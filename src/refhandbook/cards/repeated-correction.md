# Repeated correction: the same error again
WHEN: the same correction comes a second time, or the previous skeleton is reused
KEYS: again; same mistake; loop; repeated correction; previous skeleton; 또 틀렸다; 반복된다; 같은 실수; 같은 정정; 몇 번째; 바꿔 말하기; 빙글빙글; 다 했던 얘기; 몇십번; 또 빼먹
GOAL: the rule that generates the error is named, and the artifact in hand shows it no longer fires
TAGS: signal

* Stop producing. Name the generating rule, then find every place it fired in what is in hand.
1. In one line, name the rule that generated the error (not the instance) and the earliest invalid step it produced.
2. List the nodes the draft violated (open_node on the topic; query).
3. Search the artifact in hand for the rule's places (grep, git diff, query over the topic), fix each in this turn, and quote the command and its output showing none remain.
4. A note of the rule in a status card or a list of banned lines is not the fix. It is written after step 3, and names the error class, not the wording of this instance.
5. IF the error rewrote a step that will not close (a new name, a narrower form, a moved sorry): the statement goes back to the user's line >> sys-open-step
6. If what traps the work is a premise the model wrote, take it out of everything that rests on it (lookup "correction"), then compare the claim with and without it (lookup "explore premises"). A user's premise is never switched off without their consent.
