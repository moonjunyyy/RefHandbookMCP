# Lifecycles: session, task, review, job

The user, 2026-12-31 03:52 KST (handbook-entry-graph U93, U94): task, session, review and job are four
different things; each gets its own start point and end point, the server is rebuilt on that, and the
rebuild does not mix procedure into guidance. This page is the design for that rebuild. A line marked
**[proposal]** is the model's and waits for the user's word; every other line cites what the user said.

## The four

| | what it is | starts | ends | ended by nothing else |
|---|---|---|---|---|
| **session** | one reply's span of work: from the user's message to the reply. A conversation is the chain of its sessions. | `start(session=<the conversation's last>, said=…)` when the user writes; `start()` for a new conversation. Only start opens one (03:45 "pop 은 큐를 관리하는 기능"; U70). | `end`, before the reply (01:36: closed once the answer is out; 03:44). A session never ended is over after 12 h unused. | a session's end releases what it leased and nothing more: it ends no task, job or review (U93). |
| **task** | one piece of work in a lane (`card`, `task`, `near` items): the conversation's (session lane), the shared lane for dividing work (U73), the user's (wait), upkeep, feedback. | queued: push, ack(queue=…), the intake that start(said) or pop(said) queues, the reads a write needs, a card's branches (U41, U45, U46). | ack: done or dropped; later puts it back (U41). A taken task not acked in 30 min goes back to its lane. | **[proposal]** a task belongs to the conversation, not the session: unacked at end, it is in hand when the conversation's next session starts; it reaches the shared lane only by push(lane='user'), or when the conversation has not gone on for 12 h. |
| **job** | a process in the sandbox, with its own record (node of type job: running, then done or failed). | shell(command) or run launches it. | the process exits or is stopped. | **[proposal]** a session's end neither waits for it nor moves it; the job is not a queue item. When it ends, one task "read job X back" is queued for the conversation that launched it, or for the plan that awaits it (sandbox-job-async U2: plan-based check or promise). Long jobs: keep working on the queue meanwhile, do not poll (site-frame U65). |
| **review** | a case on a user's node, judged by seats: 2 thesis, 2 antithesis, 1 expert (U69). | the write that samples it (one in three writes of a user's node). | its seats have judged; the expert opens after the others. | judged by the reviewer runs the user set up, one per role (U86); the hourly worker takes none (U92); the expert seat is the user's choice in settings (U72) and works without a paid model (U71). Whether ordinary chats take seats: Q1. |

## Where the server mixes them now (dev b8cc160 + fix/start-opens-sessions)

1. `workqueue.pop` opened sessions (9ab4e81, 2026-12-28, from board reports, not the user's design). **Undone** in f4649ab.
2. `workqueue.end_session` decides the end of the other three when a session ends: it drops the mandatory tasks and cards not done ("the session ended"), moves unacked tasks and job items to the shared lane, and gives review seats back.
3. A job is mirrored by a queue item of kind `job` whose state follows the process (running, ready); 67 such items from ended sessions wait in the shared lane.
4. `work_api.open_session` hands up to three review seats to every new session (mandatory), and `start(review_role=…)` puts a scheduled run's review role into the session's opening.
5. `work_api._close_fork`: the fork of /work merges at end only once the session's commands have ended (a job's end decides a session's leftovers).

## Guidance and procedure (U94)

- **Guidance**: the server's instructions, the tools' descriptions and the head of start's output say what the four are, where each starts and ends, and which tool acts on which. No steps.
- **Procedure**: cards. The DO table indexes them by situation; each line names one of the four.
- Mixed now: the second paragraph of the server instructions is a procedure ("The user wrote → …; an item in hand → …"); the descriptions of `pop` and `end` carry steps ("every user message starts with…", "close the session, before the reply").

## For the user to settle

- **Q1** Do ordinary chat sessions still take review seats (C8, 2026-12-29: three per session when the units are small), or only the reviewer runs (U86, 2026-12-30)?
- **Q2** A conversation's unacked tasks at a session's end: stay with the conversation (the proposal above), or go to the shared lane for other sessions (now)?
- **Q3** The fork of /work: one per conversation, carried along its sessions (now), or one per session as site-frame U94 is worded?
- **Q4** "Task" is read here as the queue's work item; or did it mean the scheduled runs (hourly worker, reviewers)?

Nothing here is built beyond item 1 until these are settled; then the rebuild cuts items 2–5 and rewrites the guidance and the cards to match.
