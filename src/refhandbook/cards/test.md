# Test ladder, and reading runs back
WHEN: a built artifact is to be run
KEYS: test; run; measure; experiment; 테스트; 실행; 측정
GOAL: each run is on record as evidence over its range, nothing more

* Declare each rung's pass criterion (metric, tolerance, range) before running it.
1. IF no known answer is at hand: a published one is looked for while the test is written >> sys-search
2. Known case: reproduce a computed or sourced answer. A failure here is a bug.
3. Invariants: the topic's invariances and boundary claims hold within tolerance.
4. Measurement: only after the known case and the invariants pass.
5. For each run record the premises, the run configuration, seeds, the result with its uncertainty, and the range.
6. set each affected claim supports, contradicts or inconclusive, evidence "measured: <where>". A measurement never makes a claim true and covers only its range.
7. A new stable pattern is a claim only if it bears on a mandatory criterion; else it is parked.
