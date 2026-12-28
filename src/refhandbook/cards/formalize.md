# Formalize: read first, build only if reading fails
WHEN: a target object or equation is to be put in checkable form
KEYS: formalize; construct; define the operator; rebuild; rewrite the formalization; 정식화; 구성; 다시 써; 옮겨
GOAL: the target is read from what is established, or built with the reason reading failed

* The established equations come before any new construction.
1. Before building or rebuilding, read the topic's user nodes in every state but superseded and refuted: a directive marked done still binds the new artifact.
2. Try to read the target from the established objects, results and the user's nodes. Quote what was read; add it as an object by "entailed(<those nodes>)", resting on them.
3. Build only if reading fails, and say in one line why. Never route through an intermediate object when an established equation already gives the target.
4. Terms come from the user's nodes and the topic's glossary. A name the model gave in its own code, docstrings or nodes is not the user's term; build no reading on it.
5. From the given relations take the form of the operator or map: what it acts on, what it preserves, whether it is linear. Leave unspecified functions and values as symbols.
6. Import no machinery (multipliers, an extra functional, a background metric) when what is given already does the job.
7. A statement written from a user's node is not changed afterwards without the user's word (lookup "open step").
