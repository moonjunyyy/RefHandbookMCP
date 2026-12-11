# Check by claim shape
KIND: reference
WHEN: choosing the executed check that decides a claim
KEYS: check pattern; claim shape; which check; 어떤 검사

| claim shape | executed check |
|---|---|
| equality or cancellation | the difference simplifies to 0 |
| invariance or conservation | the derivative along the flow is 0 |
| correspondence | the limit or substitution minus the known form is 0 |
| type agreement | the dimension or type signatures match |
| boundary behavior | substitution at the degenerate locus gives the defined value |
| generality (symbolic check stalls) | randomized substitution over many trials: measured, not proof |
| dependence on premises | the claim stated per premise set (lookup "explore premises") |

Long symbolic runs are split into steps, with intermediate results saved to files.
