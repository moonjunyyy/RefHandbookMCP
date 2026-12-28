# A lemma Mathlib may already have
WHEN: a step in Lean is a known fact, or a helper is about to be written, and whether Mathlib has it is not known
KEYS: mathlib; lemma; exact?; loogle; which theorem; library search; lemma name; called in mathlib; 보조정리; 이미 있나; 정리 이름; 매스립; 라이브러리에 있는지
GOAL: the name in the installed version, or the searches that did not find it
TAGS: skill math

1. State it alone as an `example`, with the types it needs, and ask Lean: `exact?`, then `apply?`, `rw?`, `simp?`.
2. run(name='mathlib-find', inputs={'words': 'log mul'}): the declarations of the installed Mathlib whose name or statement has all the words, with file and line. A project with a version of its own: rg over its .lake/packages/mathlib.
3. By its shape, where the web can be reached: curl -sG https://loogle.lean-lang.org/json --data-urlencode 'q=Real.log (_ * _)' | jq -r '.hits[].name'. That is the newest Mathlib: look the name up in the installed one.
4. A name is its statement read aloud: mul_comm, add_le_add_left, `_of_` before a hypothesis, `_iff`.
5. It is usually there in a more general form: a group, a module, a filter.
6. Say "not in Mathlib" only with the searches that failed.
