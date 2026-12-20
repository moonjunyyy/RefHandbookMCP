# Sandbox: computing in the user's sandbox
KIND: reference
WHEN: something is to be computed, built or run
KEYS: sandbox; compute; run a script; job; promise; workspace; 샌드박스; 계산; 실행

| tool | does |
|---|---|
| cap | every capability record: kinds · list · show · add · update · deprecate · remove · restore · history · review |
| run | runs a script (or an alias of one) as a background job: its result if it ends within `wait` seconds, else its promise at once; with `session` and `topic` (`basis`, `why`) a plan in that topic awaits it |
| job | list · check (the result, or the promise: it never waits) · output · cancel |
| files | the workspace, /work inside the sandbox: ls · read · write · remove |

A promise is kept by the graph: when the job ends its plan turns queued and start lists it under DUE, in this conversation or a later one. Never wait for a job or check it again in the same turn: go on, or end the turn and say it is running. When it is due: job(check), record what it shows, set the plan done.

A script fills a form (cap kind form: test, compute, inspect, edit): spec={form, inputs {name: type or {type, at, from}}, outputs {name: type}, condition, stdout, counts, args_from, interpreter, policy}; it sees its inputs (default /work/in/<name>) and leaves /work/out/values.json, /work/out/<name>, or its declared output. One without a form waits for the user. A one-off calculation: run(name='compute', body, inputs, outputs), no record. More: lookup "sandbox policy", "capability records".
