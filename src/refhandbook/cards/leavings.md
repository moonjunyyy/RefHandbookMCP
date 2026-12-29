# Leavings: what a work left in /work
WHEN: a work is over and what it made still stands in the sandbox; or an item names folders of /work nothing has written in for days; or a run was stopped because the workspace is full; or a clone or a build is about to be made there
KEYS: clean up; leftover; disk full; went over the policy; duplicate files; worktree; merged branch; 뒷정리; 작업 폴더; 머지된 가지; 브랜치 삭제; 파기; 중복 파일; 만료; 임시 파일; 용량; 끝나면 지우기
GOAL: /work holds what is in use and the only copies, nothing twice

* What is doubled or done with is removed without asking, whoever made it: judge what it is, not whose it was.
1. IF the same stands elsewhere (a toolchain /opt has; a clean clone whose `git log --branches --not --remotes` prints nothing): remove it. A worktree goes by `git worktree remove`, its merged branch by `git branch -d`.
2. IF it can be made again (a build, node_modules, .venv, a cache, a download): remove it.
3. IF it is a script, a log or a copy of a step that is over: query statements and cards for its path; named by none, remove it.
4. IF it holds the only copy of something (commits not pushed, files changed, a result a statement cites): move that where it belongs, or keep that part alone; the rest goes.
5. IF it was written in today and not by you: leave it, another conversation is at work.
6. Before a new clone or environment look for the one that is there (ls /work, /opt), and keep all you make in one folder of your own.
7. Tell the user in one line what went, how much, and what stayed as the only copy.
