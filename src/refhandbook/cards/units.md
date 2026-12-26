# Quantities with units
WHEN: an equation, a formula in code or a list of physical quantities is to be checked or reduced by its units
KEYS: dimensional analysis; units; dimensionless; Buckingham; Reynolds number; scaling; unit conversion; 차원 해석; 차원이 맞나; 단위; 무차원; 차원 분석; 단위 변환
GOAL: every term of the same dimension, and the groups without units that govern the problem
TAGS: skill math
SOURCE: Buckingham's π theorem.

1. Write each symbol's dimension in M, L, T (and current, temperature), constants included. If something was set to 1, say what, and how it comes back.
2. Check each term of a sum, both sides of each equation, and that what stands in exp, log or sin has none.
3. run(name='unit-groups', inputs={'quantities': 'dp: M L^-1 T^-2\nv: L T^-1\nrho: M L^-3'}): the independent groups without units, and the quantities that enter none.
4. A quantity that enters no group: it does not matter, or something is missing from the list.
5. Put in the numbers of the case: the size of each group says which effect is large.
6. In code: units turned at the edges, one system inside, the unit in the name.
! Matching units do not make a formula right: a factor without units is never seen.
