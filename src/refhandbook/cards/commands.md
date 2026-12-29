# The commands
KIND: reference
WHEN: unsure which command does a thing
KEYS: commands; tools; how do I; which tool; 명령; 도구; 어떻게

| to | call |
|---|---|
| open the session: what you have, what to do when | start(said) |
| take the next thing to do, with its card | pop(session, said) — said: on each new user message |
| report it, queue what it opened, take a branch | ack(session, item, response, queue, branch, outcome) |
| queue work as it turns up | push(session, text or a list, card, priority, lane: session · user · wait · feedback) |
| see what you have | the HAVE line of every answer; pop(session, peek=True) |
| add one statement | add(session, type, text, topic, basis, state, by, evidence, parts) |
| change one field | set(session, node, field, value) |
| make or remove one link | link / unlink(session, src, type, dst) |
| keep a directive open | carry(session, node, why) |
| close the session (what is left is handed on) | end(session) |
| make a topic, route it to a node | entry_node · ref · unref · bookmark · tag |
| read one node or a topic | open_node; its links: refs |
| read many nodes | query (one SELECT) |
| find a card or an ability; write one | lookup, open_entry; save_entry (tag skill: start lists it), relate |
| read so that it counts as read | the same, with session |
| keep a short note of your own | memo |
| do anything in the sandbox | shell (a command line in a container); read what it came to: job |
| move a file in or out of it | files: read · write · upload · download |
| run a script kept under a name; keep one | run; cap (lookup "sandbox") |
