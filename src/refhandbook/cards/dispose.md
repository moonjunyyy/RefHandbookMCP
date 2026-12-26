# Disposal: an idle card or statement, kept with its reason or taken out
WHEN: an upkeep item names cards or statements that have gone unused for long, measured at their own rate of use; or you are about to take a card or a statement out of the store
KEYS: dispose; disposal; idle; unused; upkeep; disposal candidate; never read; 파기; 파기 후보; 안 쓰는 카드; 지우기; 정리
GOAL: what nothing uses any more leaves the store, and what stays says what it is still for

* Open each named target (open_node, open_entry) before judging it: judge what it says, not its name or its age.
1. IF it is still the way to do something, or the only record of a decision or a result: dispose(targets, action='keep', why=<what it is still for>).
2. IF another card or node already holds it (superseded, a duplicate, merged): dispose(targets, why=<the one that holds it now>).
3. IF it records work that is over and nothing rests on it (a done or dropped plan, a refuted or stale step, a superseded reading): dispose(targets, why=<why nothing needs it>).
4. A target refused names what still uses it (a statement resting on it, a card whose step goes to it): judge that one first, or keep this one.
5. A disposal is undone for 30 days by dispose(targets, action='restore').
6. ack the item with how many were disposed and how many kept.
