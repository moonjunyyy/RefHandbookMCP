# A Lean proof to write
WHEN: a statement is to be proved in Lean 4
KEYS: Lean; Lean 4; prove in Lean; tactic; sorry; formal proof; theorem; Lean 으로 증명; 린으로 증명; 형식 증명; 형식화; 정리를 증명
GOAL: the user's statement proved, with nothing assumed that Lean does not list
TAGS: skill math
SOURCE: writing-lean-proofs (Trail of Bits skills), reworded.

1. The statement first, as the user has it, compiled with `sorry`. A hypothesis added to it makes it another theorem.
2. Lay out the proof as steps (`have`, `calc`, `suffices`), each with its own `sorry`, until the whole compiles. Each is now a small problem by itself.
3. IF a step is a known fact: it is looked up before it is proved >> sys-lemma
4. Fill one at a time and compile after each. Work from the goal Lean prints (`trace_state`), never from the one supposed.
5. A step that is long, or needs fewer hypotheses than the theorem, becomes a lemma.
6. IF a step does not close: the statement stays and the machine's output is reported >> sys-open-step
7. `#print axioms <name>` shows only propext, Classical.choice and Quot.sound. A green build may still hold a sorry, and a search for the word misses one inside a helper.
