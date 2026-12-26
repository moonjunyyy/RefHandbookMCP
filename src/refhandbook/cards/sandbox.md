# Sandbox: computing in the user's sandbox
KIND: reference
WHEN: something is to be computed, built or run
KEYS: sandbox; shell; compute; run a script; job; promise; workspace; files; 샌드박스; 쉘; 명령; 계산; 실행; 파일
TAGS: skill running

| tool | does |
|---|---|
| shell | a command line in a container: list, find, move, delete, git, python, build |
| files | what crosses its edge, by the paths the container sees (/work/…, /Workspace/…): read (a folder: what is in it; a picture: seen) · write · upload · download |
| job | what a command or a script came to: list · check (the result, or the promise: it never waits) · output · cancel |
| run | a script kept under a name (or an alias of one) |
| cap | the capability records: policies, units, scripts, forms |

What does not end within `wait` seconds goes on beside the work. With `session` it is an item of the queue: do the next piece, and once it has ended pop and ack hand it to you with what it came to. With `topic` too (`basis`, `why`) a plan awaits it, listed under DUE by a later conversation: record what it shows, set the plan done. Without either, ask after it between two pieces of work: job(check).

What is done once is a line of shell. A script is kept and run again, and fills a form (test, inspect, edit): spec={form, inputs {name: type or {type, at, from}}, outputs {name: type}, condition, stdout, counts, args_from, interpreter, policy}; it sees its inputs (/work/in/<name>) and leaves /work/out/values.json, /work/out/<name>. One without a form waits for the user. More: lookup "sandbox policy", "capability records".
