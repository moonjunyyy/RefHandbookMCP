# Verify a claim by execution
WHEN: a claim is to be decided true or false
KEYS: verify; check; prove; is it true; 검증; 확인해라; 맞는지
GOAL: the claim's state follows an executed check against a criterion declared beforehand

* Anything a tool can decide is decided by the tool.
1. Choose the engine: computer algebra, numerics, a proof assistant, a search. Hand reasoning only interprets results; a conclusion on hand reasoning alone is [unverified].
2. Declare the pass criterion before running.
3. Run the check that fits the claim's shape (lookup "check by claim shape"). Dependent steps go one per message (lookup "derivation chain"); independent claims may go in one batch.
4. set the claim's state: true with evidence "computed: <where>"; false with "cex: <the counterexample>"; undecided with "tried: <what>", only after an attempt.
5. A state that changed, or a counterexample, is a correction (lookup "correction").
6. A measurement supports or contradicts over its range; it never makes a claim true.
