# Sandbox: computing in the user's sandbox
KIND: reference
WHEN: something is to be computed, built or run
KEYS: sandbox; shell; compute; run a script; job; promise; workspace; files; fork; 샌드박스; 쉘; 명령; 계산; 실행; 파일; 포크
TAGS: skill running

| tool | does |
|---|---|
| shell | a command line in a container: find, move, delete, git, python, build |
| files | what crosses its edge, by the paths the container sees (/work/…, /Workspace/…): read (a folder: what is in it; a picture: seen) · write · upload · download |
| job | what a command or a script came to: list · check (the result, or the promise: it never waits) · output · cancel |
| run | a script kept under a name |
| cap | the records: policies, units, scripts, forms |
| fork | with `session`, commands and files see /work through a fork: lookup "forks of /work" |

What does not end within `wait` seconds goes on beside the work. With `session` it is an item of the queue: do the next piece; once it has ended, pop and ack hand it to you. With `topic` too (`basis`, `why`) a plan awaits it, listed under DUE by a later conversation: record what it shows, set it done. Without either: job(check) between two pieces of work.

Done once: a line of shell. A script kept to run again fills a form (test, inspect, edit): spec={form, inputs {name: type or {type, at, from}}, outputs {name: type}, condition, stdout, counts, args_from, interpreter, policy}; it sees its inputs (/work/in/<name>) and leaves /work/out/values.json, /work/out/<name>. One without a form waits for the user. More: lookup "sandbox policy", "capability records".
