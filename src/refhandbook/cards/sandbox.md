# Sandbox: computing in the user's sandbox
KIND: reference
WHEN: something is to be computed, built or run
KEYS: sandbox; shell; compute; run a script; job; promise; workspace; files; 샌드박스; 쉘; 명령; 계산; 실행; 파일
TAGS: skill

| tool | does |
|---|---|
| shell | a command line in a container: list, find, move, delete, git, python, build |
| files | what crosses its edge, by the paths the container sees (/work/…, /Workspace/…): read (a folder: what is in it; a picture: seen) · write · upload · download |
| job | what a command or a script came to: list · check (the result, or the promise: it never waits) · output · cancel |
| run | a script kept under a name (or an alias of one) |
| cap | the capability records: policies, units, scripts, forms |

What does not end within `wait` seconds gives its promise. The graph keeps it: with `session` and `topic` (`basis`, `why`) a plan awaits the job, turns queued when it ends, and start lists it under DUE, in this conversation or a later one. Never wait for a job or check it again in the same turn: go on, or end the turn and say it is running. When it is due: job(check), record what it shows, set the plan done.

What is done once is a line of shell. A script is kept and run again, and fills a form (test, inspect, edit): spec={form, inputs {name: type or {type, at, from}}, outputs {name: type}, condition, stdout, counts, args_from, interpreter, policy}; it sees its inputs (/work/in/<name>) and leaves /work/out/values.json, /work/out/<name>. One without a form waits for the user. More: lookup "sandbox policy", "capability records".
