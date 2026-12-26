# Agent team: a task too big for one conversation
KIND: reference
WHEN: a task is too big for one conversation
KEYS: agent team; agents; delegate; too big; 에이전트; 위임; 큰 작업
TAGS: skill running

- agent_run(action="request", goal=…) asks for a team of agents on the user's own API keys.
- The user approves the request on the approval page. Never ask the user in the chat to approve a run.
- What the team finds comes back as nodes and files like any other work: it is read and checked before anything rests on it.
