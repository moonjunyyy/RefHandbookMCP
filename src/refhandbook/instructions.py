"""What a conversation is given when the server is loaded (server.py), and what an agent's block that opens a RefHandbook
session is told with it (agents/crew.py, local-inference U40): one text, so the two never say different things.

A client shows only its first few thousand characters, and a model follows what comes first: so it is one order, then what
the order leads to, and it stays short (MAX_INSTRUCTIONS, tested). Everything else arrives as the result of start."""

MAX_INSTRUCTIONS = 900
INSTRUCTIONS = """\
start is the first tool call of every conversation: before anything else, and whatever the message says. \
It returns what you have (the session, the item in hand, what is queued) and what to do when.
You have a queue; you do not keep work in mind. The user wrote → start(session=<the last one>, said=…): start opens sessions, pop takes the queue's next item. An item in hand → do it, then \
ack it with what it came to and the work it opened (queue=[…]); ack hands you the next. Something turns up → \
push it in the same message. What can be looked up → search beside the work. Nothing left → reply, end.
A write is never held up: what it needed is queued first. One node holds one statement, one card one procedure.
Computation runs in the user's sandbox: shell (a command line in it), files, job (lookup "sandbox")."""
assert len(INSTRUCTIONS) <= MAX_INSTRUCTIONS
