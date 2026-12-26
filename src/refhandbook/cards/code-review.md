# A change to judge before it goes in
WHEN: a diff, a branch or a pull request is to be judged
KEYS: code review; pull request; PR; diff; before I merge; approve; 코드 리뷰; 머지해도 되는지; 브랜치 검토; 풀 리퀘스트; 리뷰해 줘
GOAL: every fault named with the line, the input that shows it and how sure it is, the worst first
TAGS: skill code
SOURCE: Google Engineering Practices, What to look for in a code review (CC BY 3.0), reworded.

1. Read what the change is for, then the whole diff against its merge base: every line written by hand. Say which parts were not read.
2. The design first: does it belong here, is it one change, is it more general than anything needs now? If that is wrong, the rest can wait.
3. For each line that decides something, look for the input that breaks it: none, huge, twice, out of order, at the same time, half done, refused. Run what can be run.
4. Follow each changed name to its readers outside the diff.
5. Undo the change and run its tests: one that still passes does not test it.
6. Report file:line, the input, what happens, and confirmed or suspected. What is taste is marked as taste.
7. IF the change is your own and the comments are someone else's: they are taken in one at a time >> sys-review-answer
