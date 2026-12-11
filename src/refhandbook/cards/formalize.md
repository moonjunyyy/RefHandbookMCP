# Formalize: read first, build only if reading fails
WHEN: a target object or equation is to be put in checkable form
KEYS: formalize; construct; define the operator; 정식화; 구성
GOAL: the target is read from what is established, or built with the reason reading failed

* The established equations come before any new construction.
1. Try to read the target from the established objects, results and the user's nodes. Quote what was read; add it as an object by "entailed(<those nodes>)", resting on them.
2. Build only if reading fails, and say in one line why. Never route through an intermediate object when an established equation already gives the target.
3. From the given relations take the form of the operator or map: what it acts on, what it preserves, whether it is linear.
4. Leave unspecified functions and values as symbols; stay at the level of structure unless asked to descend.
5. Import no machinery (multipliers, an extra functional, a background metric) when what is given already does the job.
