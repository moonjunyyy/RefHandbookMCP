# An ODE integration that stalls for some initial conditions
WHEN: an integrator does not return, or its step collapses, for particular initial conditions, while the neighboring ones end normally
KEYS: solve_ivp hangs; step size becomes too small; stiff; separatrix; stall; blow-up; 적분이 멈춘다; 정체; 분리선; 스텝이 줄어든다
GOAL: a stall is one outcome among the others, and the whole grid of initial conditions ends in finite time

! Never read the long-time behavior from a run that stalled.
1. Guard the right-hand side by the wall clock (a few seconds a case): past it raise an exception, and class the case as stalled.
2. Look at the case: does the step collapse at a singular point of the equations, by stiffness (try an implicit method: Radau, BDF), or beside a boundary between two outcomes?
3. Class the outcomes by a quantity that settles, not by the last value reached, with a threshold in the gap between the clusters.
4. Report the stalled cells by themselves, as candidates of the boundary, with how the values of the cells on both sides approach it.
