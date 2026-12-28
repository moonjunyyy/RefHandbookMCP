# A symbolic derivation too slow to finish
WHEN: a step that derives equations symbolically (sympy: derivatives, a Hessian, equations of motion, a simplification) runs over a minute or into the time limit
KEYS: sympy slow; simplify hangs; lambdify; Euler-Lagrange; Hessian; Jacobian; symbolic; 기호 계산이 느리다; 운동방정식 유도; 심파이; 미분이 느리다
GOAL: symbols are differentiated once, and what is integrated or minimized calls only compiled functions

1. Take simplify, trigsimp, expand and solve out of every loop. Differentiation alone is what the symbolic stage needs.
2. Build each derivative once, as arrays, and turn them all into functions together: lambdify(args, [ … ], 'numpy', cse=True).
3. Solve numerically what is linear in the unknown: for M(q, v) a = f(q, v), numpy's solve at each call, not a symbolic inverse.
4. Check the compiled functions against finite differences at three random points before using them.
5. IF it is still slow: automatic differentiation (jax, torch) in place of symbols, the same check kept >> sys-verify
