# A fault whose cause is not known
WHEN: something fails or gives a wrong result, and what causes it has not been observed
KEYS: 까닭; 왜 안 되는지; bug; error; exception; crash; build fails; no idea why; stopped working; worked yesterday; debug; root cause; 버그; 오류; 에러; 고장; 되던 것이 안 된다; 어제까지 되던; 원인을 모르겠다; 디버깅; 500
GOAL: the cause is seen, not supposed, before anything is changed; then one change removes it where it begins
TAGS: skill code
SOURCE: systematic-debugging (obra/superpowers, MIT) and the Google SRE Book, ch. 12, reworded.

* No fix before the cause has been observed on the system that fails. A copy that fails the same way gives a lead, not the cause.
1. Read the whole message and trace: the first error, not the last. Write what was expected and what came.
2. Make it fail by one command, every time. If it cannot be done, collect what differs between the times it fails and the times it does not.
3. IF it worked at an earlier commit: the history is halved until the commit is found >> sys-bisect
4. Follow the wrong value back across each boundary (what went in, what came out) to the first place where it is wrong. Compare with a neighbor that works, difference by difference.
5. IF more than one cause fits what is seen: they are told apart by an observation >> sys-causes
6. State the cause and what would refute it, and look. Then change one thing, where the wrong value begins, and keep the failing command as a test. Search for the same fault elsewhere.
7. After three changes that did not hold, stop changing: the design, or the picture of it, is wrong. Say so.
