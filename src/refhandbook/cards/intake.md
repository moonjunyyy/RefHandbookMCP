# Intake: a user's message, taken in as items
WHEN: the user wrote a message: pop(session, said=…) queues this card first (start(session, said=…) when a new chat begins)
KEYS: intake; a new message; the user wrote; take in the message; 접수; 새 메시지; 사용자의 말
GOAL: every part of the message is a node or a queued item, so nothing of it is left to memory

* Read the message whole, in the order it was written, before doing anything. An ability under CAN (start) whose situation this is: push(card=<its id>).
1. IF it asks, decides or corrects something no node holds yet: its intents become directives, by the card; what it says of the user themself, to the topic person >> sys-intent
2. IF a node already holds what it asks (said again, narrowed): that node is changed, nothing added >> sys-restatement
3. IF it rejects or corrects a node or a result: exactly what it corrects is changed >> sys-correction
4. IF it asks why, says look, or asks about a step: the process is answered first >> sys-process-question
5. IF its work rests on what can be looked up (a standard, prior work, a version, an earlier record), or it says to search: the search goes beside the work >> sys-search
6. List its work, one line a piece, in the order to do it: what it asks, what that needs first, what is to be checked after. What only the user can settle: push(lane='wait'). Each piece names what it is about: push(…, on=[<the nodes, cards or topic it is for>]).
7. ack this item: branch = the numbers of the steps whose IF held (e.g. '2,4'), queue = the list. One piece is a list of one.
