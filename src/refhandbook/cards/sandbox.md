# Sandbox: computing in the user's sandbox
KIND: reference
WHEN: something is to be computed, built or run
KEYS: sandbox; compute; run a script; job; workspace; 샌드박스; 계산; 실행

| tool | does |
|---|---|
| cap | every capability record: kinds · list · show · add · update · deprecate · remove · restore · history · review |
| run | runs a script (or an alias of one) as a background job; waits up to `wait` seconds |
| job | list · status · wait · output · cancel |
| files | the workspace, /work inside the sandbox: ls · read · write · remove |

A script is a record: cap(kind="script", action="add", name, body, spec={interpreter, policy, requires, test}); no approval is needed, since it can use only what its policy shows. More: lookup "sandbox policy", "sandbox network", "capability records".
