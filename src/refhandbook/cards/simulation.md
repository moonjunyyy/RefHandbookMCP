# A simulation: is its number the equation's
WHEN: a number comes from a grid, a mesh, a time step or a sample, and it is to be relied on
KEYS: solver; grid convergence; mesh; time step; discretization; finite element; converge; order of accuracy; Richardson; 수치해석; 시뮬레이션; 격자; 유한요소; 시간 간격; 수렴 차수; 믿어도 되나
GOAL: the value with a band for what the step size does to it, and a method seen to have its order
TAGS: skill data
SOURCE: NASA Glenn, Examining Spatial (Grid) Convergence, reworded.

1. Solve a case whose exact answer is known first. If there is none, choose the solution and add the source term that makes it one.
2. Run the case itself at four step sizes, each finer by the same ratio, all else equal. Three give an order, and nothing to test it by.
3. run(name='grid-order', inputs={'runs': '<step value, a line a run>'}): the order observed, the value at step 0, the band of the finest, and whether the order holds between the finer and the coarser runs.
4. Order observed not the method's: a mistake in the code, a kink or a boundary, or not fine enough. Find which before going on.
5. Watch what must be conserved, its drift against the step.
6. IF the value moves with the number type and not with the step: digits are being lost >> sys-digits
7. Give the value, its band and the step sizes. Whether the equation is the right one is another question.
