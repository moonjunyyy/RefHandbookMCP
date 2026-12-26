# Digits that cannot be trusted
WHEN: a computed value may be rounding: it changes with precision, order or compiler, or is the small difference of large numbers
KEYS: floating point; precision; rounding; cancellation; ill-conditioned; float32; numerical error; mpmath; 유효숫자; 반올림 오차; 정밀도; 부동소수점; 상쇄; 뺄셈에서 날아가
GOAL: how many digits of the value are there, and by what they were checked

1. Compute it at two precisions: mpmath at 30 and at 60 digits, or float32 against float64. The digits that agree are the ones there are.
2. Find where they go: near equals subtracted, terms far larger than their sum, a matrix near singular (about log10 of its condition number in digits).
3. Rewrite the formula exactly before raising the precision: log1p, expm1, a conjugate, math.fsum, a solve in place of an inverse. It stays the same quantity: nothing is dropped as small.
4. Still short: raise the precision through the whole computation, inputs included. Constants typed at 16 digits stay at 16.
5. Give the value to the digits that agree, with the two precisions.
