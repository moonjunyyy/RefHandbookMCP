"""What a conversation is given when the server is loaded (server.py), and what an agent's block that opens a RefHandbook
session is told with it (agents/crew.py, local-inference U40): one text, so the two never say different things.

A client shows only its first few thousand characters, and a model follows what comes first: so it is one order, then what
the order leads to, and it stays short (MAX_INSTRUCTIONS, tested). Everything else arrives as the result of start."""

MAX_INSTRUCTIONS = 900
INSTRUCTIONS = """\
start opens a session: the first call of a conversation, or of a new chat going on with an earlier one (session=<its id>), \
whatever the message says; each later message is pop(session, said=…). It returns what you have and what to do when.
Four things, as account, process, thread, procedure; each starts and ends on its own, and no end ends another:
account: the user's store, graph, shared queue, review cases (opened by a write, ended when their seats have judged);
session, a process: one conversation's memory and fork of /work, open across replies until end or 12 h unused;
job, a thread: a sandbox command from launch to its end, read back as a task;
task, a procedure call: one atomic queue item, run by its card, from being queued to its ack.
A session that is over can be read (pop with its id), not taken over. One node holds one statement."""
assert len(INSTRUCTIONS) <= MAX_INSTRUCTIONS
