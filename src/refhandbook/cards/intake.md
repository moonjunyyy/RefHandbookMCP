# Intake: a user's message, taken in as items
WHEN: the user wrote a message: pop(session, said=…) queues this card first
KEYS: intake; a new message; the user wrote; take in the message; 접수; 새 메시지; 사용자의 말
GOAL: every part of the message is a node or a queued item, so nothing of it is left to memory

* Read the message whole, in the order it was written, before doing anything.
1. IF it asks, decides or corrects something no node holds yet: its intents become directives, by the card >> sys-intent
2. IF a node already holds what it asks (said again, narrowed): that node is changed, nothing added >> sys-restatement
3. IF it rejects or corrects a node or a result: exactly what it corrects is changed >> sys-correction
4. IF it asks why, says look, or asks about a step: the process is answered first >> sys-process-question
5. Push each piece of work the message needs, one item each: push(session, text). What only the user can settle: push(lane='wait').
6. ack this item with branch = the numbers of the steps whose IF held (e.g. '2,4'): their cards come next.
