# A long computation: in pieces that leave what they found
WHEN: a computation or a build is to run for minutes or hours, or one was cut off, or ended and left nothing
KEYS: long job; build; nohup; background; killed; exit 143; exit 137; Terminated; timeout; no output; parameter sweep; grid scan; 오래 걸리는 계산; 종료됨; 출력 없음; 격자 계산; 중간 결과
GOAL: whatever stops it, what was found so far is on disk, and the rest can go on from there
TAGS: skill running

1. Time one case first. What the whole takes is that times the number of cases: say it before starting.
2. One case a unit, each with its own `timeout`: a case that hangs or dies costs only itself. Independent cases run side by side, as many as the container has CPUs.
3. Write each result as it comes (a line appended to a file under /work, flushed), with its inputs beside it. At the start skip the cases already there.
4. Print progress with flush=True (python3 -u). Input of tens of KB goes in a file, not in the arguments.
! With `session` it writes into that session's fork of /work: another conversation sees its files only after it has ended and the fork is merged (lookup "forks of /work").
5. Start it with shell(…, wait=0, session=…, why=…) and go on with the work: its end comes up in the queue. Never sleep or loop to wait for it. A process sent to the background inside a command (nohup, &) dies when that command ends: the command itself is the job.
6. IF a case neither ends nor fails: its integration may be at a boundary between two outcomes >> sys-ode-stall
