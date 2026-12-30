# Tests to write
WHEN: code has no tests, or what its tests would catch is not known
KEYS: what tests; tests should; write tests; unit test; what to test; test coverage; property-based; hypothesis; fuzz; edge cases; 테스트를 붙여; 테스트 작성; 단위 테스트; 경계값; 시험 코드
GOAL: tests that go red when the code is wrong, seen to do so
TAGS: skill code
SOURCE: property-based-testing (Trail of Bits skills), reworded.

1. Write what must never break, a line each, from what the code is for and not from how it is written.
2. Look for a rule over all inputs: there and back gives the same, doing it twice changes nothing, something is kept, order does not matter, a slow plain version agrees. Take the strongest that holds.
3. Let a generator hunt for the exception: `pip install --target /work/py hypothesis`. Build valid inputs in the generator; if a filter throws most away, nothing is tested.
4. Where there is no rule: the edges (none, one, many, largest, malformed, repeated) and every fault that once happened.
5. An expected value comes from outside the code: by hand, a published case, another program. The same formula copied tests nothing.
6. Break the code on purpose, one line at a time (a sign, a bound, a return), and run only the new tests against each. A test that stays green is not one.
7. Keep the smallest input of each failure as a test of its own.
