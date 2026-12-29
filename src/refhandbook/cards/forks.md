# Forks of /work: what a conversation's commands see
KIND: reference
WHEN: a file written in the sandbox is not where another conversation looks for it, a path ends in .conflict-<fork>, or work under /work is to be kept apart or thrown away
KEYS: fork; forks of /work; overlay; conflict copy; .conflict-; kept fork; 포크; 다른 대화에서 안 보여; 충돌 사본; 세션 포크; 따로 남기기

- With `session`, shell and files see /work through that session's fork: /work as it was when the fork opened, with what the session wrote since. What others change later is not seen in it.
- end(session) merges the fork into everyone's /work. end(fork='keep') leaves it apart, to be merged or discarded later with fork(action=…, name=…); end(fork='discard') drops it. One idle for two hours is merged.
- A command still running keeps its fork open: the conversation's next session writes the same fork.
- What two forks both changed: a text is merged three ways; otherwise the side merged first stays, the other stands beside it as <path>.conflict-<fork>, and a task to reconcile them is queued. That is the model's to do, not the user's.
- files without a session writes /work itself, at once. The mounted folders (/Workspace, /Vault) are not forked: a write there is direct.
- fork(action='list'): the open and the kept forks.
