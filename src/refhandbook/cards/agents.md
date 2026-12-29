# Agent team: a task too big for one conversation
KIND: reference
WHEN: a task is too big for one conversation, or a run of agents asked for earlier is to be read back
KEYS: agent team; agents; delegate; too big; agent_run; preset; run branch; 에이전트; 위임; 큰 작업; 에이전트 돌려; 실행 결과; 프리셋
TAGS: skill running

- agent_run(action="request", goal=…) asks for a team of agents on the user's own API keys; the goal says what done looks like. agent_run(action="presets") lists the runs the user keeps ready, and request(preset=…) starts from one.
- The user approves the request on the approval page, choosing keys, models and limits. Give the address and go on: never ask the user in the chat to approve a run.
- While it runs: status, tree (its agents), log (their messages and shared notes), cancel. Once it is over: result (what the lead returned).
- A run reads and writes no topic. What it found is in its notes, each with who wrote it and who checked it, and in its files: it is read and checked before anything rests on it, and what is to stay is written as nodes by you.
- It takes a branch run/<id> only in the repositories it changes. A run that ended done has merged them into the user's checkout; one that failed or was cancelled leaves them on run/<id>, for the user to take or drop.
