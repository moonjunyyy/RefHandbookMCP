# Lifecycles: account, session, job, task

The user, 2026-12-31 03:52–04:12 KST (handbook-entry-graph U93–U102): task, session, review and job are different
things; each starts and ends on its own, and the end of one ends none of the others; the rebuild does not mix
procedure into guidance. Models are to think of them as account, process, thread, procedure (U102; the mapping
below is the model's reading R20, waiting for the user's word).

| | is | starts | ends |
|---|---|---|---|
| **account** | the user's store: the graph, the shared queue, the review cases | — | — |
| review case | a case on a user's node: 2 thesis, 2 antithesis, 1 expert seats (U69) | the write that samples it (one in three writes of a user's node) | when its seats have judged |
| **session** (process) | the memory one process unit uses: a conversation, a run (U98); its fork of /work is its own (U99) | `start`: the first call of a conversation, or of a new chat going on with an earlier one (`session=<its id>`) | `end` when the process ends, or 12 h unused; not at every reply (U98) |
| **job** (thread) | a sandbox command | its launch (`shell`, `run`) | its process ends; no session's end touches it |
| **task** (procedure call) | one atomic item of the queue, run by its card (U100) | being queued: push, ack(queue), the intake of a message (`pop(session, said=…)`), the reads a write needs | its ack |

## How each meets the others

- Every user message to an open session: `pop(session, said=…)` queues its intake. `pop` takes tasks; it opens no session.
- A session that is over can be read: `pop(session=<it>)` shows its record (the items it held and what each came to)
  and takes, queues and opens nothing (U76). It is not taken over: `start(session=<it>)` opens a new session.
- Every session takes its share of review seats at start (U97); a reviewer run (`start(review_role=…)`) its role's first.
  A seat held when the session ends goes back to be handed again.
- A session's end lets go of what it held. Every unfinished task stays in the queue, one rule for all (U96, U101): in the
  shared lane for another session to take, its conversation first if it goes on.
- A job is no item while it runs. The conversation that launched it watches it (`k_job_watch`); when it ends, one
  task "read it back" is queued in that conversation's open session, or in the shared lane if that session is over.
- The fork of /work merges when its session ends, once the session's jobs have ended. It is not carried to the next
  session of the conversation (U99).

## Guidance and procedure (U94)

- Guidance: the server's instructions and the tools' descriptions say what the four are and where each starts and ends.
- Procedure: the cards; the DO table indexes them by situation.

## Changed on this branch (from dev b8cc160)

1. `pop` opened sessions (9ab4e81): undone; on a session that is over it shows the record.
2. `end_session` dropped mandatory tasks and cards and moved the rest: now one rule, every unfinished task to the shared lane.
3. A running job was mirrored by a queue item (kind job, state running): now a watch; the item comes when the job ends.
4. The fork was carried along the conversation (`_carry_fork`): removed.
5. Sessions ended before every reply (instructions, DO, REPLY line, `end`): now open across replies until the process ends.
