# A statement to try to break
WHEN: a statement said to hold always is to be tested by looking for a case where it does not
KEYS: counterexample; always true; disprove; try to break it; inequality; conjecture; brute force; z3; 반례; 항상 성립; 깨지는 경우; 부등식; 추측; 전수 검사
GOAL: a smallest case that breaks it, checked exactly, or the range in which none was found
TAGS: skill math

1. Write it with every quantifier and domain. Its negation is what is searched for.
2. The ends first: zero, one, empty, equal, negative, the border of each condition, the degenerate, the huge.
3. Then all small cases, in exact arithmetic (integers, Fraction). Say up to where.
4. Finite, linear or polynomial: give the negation to a solver (`pip install --target /work/py z3-solver`). unsat is a proof within its theory; unknown is nothing.
5. Then climb: maximize the violation from many random starts. The nearest miss says where to look closer.
6. A hit: check it again exactly, then take away from it until nothing can go.
7. Found: put it to whoever made the statement, with the condition it seems to lack; changing it is theirs. Not found: give the range that was searched, not "true".
