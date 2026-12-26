# The commands
KIND: reference
WHEN: unsure which command does a thing
KEYS: commands; tools; how do I; which tool; 명령; 도구; 어떻게

| to | call |
|---|---|
| open the session, see what is open | start(said) — it also takes the first item |
| take the next thing to do, with its card | pop(session, said) — said: on each new user message |
| report it done (or dropped, or later); take a branch | ack(session, item, response, branch, outcome) |
| queue anything you might forget, at once | push(session, text or card, priority, lane: session · user · wait) |
| add one statement | add(session, type, text, topic, basis, state, by, evidence) |
| change one field | set(session, node, field, value) |
| make or remove one link | link / unlink(session, src, type, dst) |
| keep a directive open | carry(session, node, why) |
| close the session (what was pushed and not done is handed on) | end(session) |
| make a topic, route it to a node | entry_node · ref · unref · bookmark · tag |
| read one node or a topic | open_node; its links: refs |
| read many nodes | query (one SELECT) |
| find and read a card | lookup, open_entry; write one: save_entry, relate |
| read so that the queue knows it was read | lookup · open_entry · open_node · refs · tree · query with session |
| keep a short note of your own | memo |
| do anything in the sandbox | shell (a command line in a container); read what it came to: job |
| move a file in or out of it | files: read · write · upload · download |
| run a script kept under a name; keep one | run; cap (lookup "sandbox") |
