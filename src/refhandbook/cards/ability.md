# A way of working worth keeping
WHEN: what was done here will be done again, or the user says to keep how it was done
KEYS: reusable procedure; workflow; make it a skill; next time; keep this method; automate; 절차로 남겨; 앞으로도; 다음에도 쓰게; 스킬로; 매번 하는 일; 자동화; 카드로 만들어
GOAL: a card that is found by the words people use, and that says what a model would not have done by itself
TAGS: skill running
SOURCE: SkillsBench (arXiv 2602.12670) and Anthropic's skill authoring best practices.

* Keep only what worked on a real task. A procedure a model writes from recall gives it nothing on average.
1. Write three requests that should find it, as the user would say them. lookup each: a card that is near is changed, and no second one is made.
2. One situation, and the steps: the exact command, the number that decides, the trap that was met. What every model knows stays out.
3. What is computed or checked each time becomes a script (cap, a form), tried on a case whose answer is known. The card calls it.
4. save_entry(…, tags=['skill', '<kind>']): code, data, math, papers, words, choice or running. start lists it under that kind. In English; the keywords in the user's language too.
5. lookup the three requests again: it comes among the first three, or its keywords are changed.
6. When a use shows that something was missing, change the card then. All of them together: lookup "review the abilities".
