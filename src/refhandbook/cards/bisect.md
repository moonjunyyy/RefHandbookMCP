# The commit that broke it
WHEN: a thing worked at an earlier commit and fails now, and one command can tell which
KEYS: git bisect; regression; which commit; introduced; since when; 언제부터 깨졌는지; 어느 커밋; 커밋을 찾아; 회귀
GOAL: the first bad commit, found by halving, with the user's checkout untouched
SOURCE: the git-bisect documentation.

1. Work in a clone: `git clone -q <repo> /work/bisect`. Bisecting moves the checkout, so never do it in the user's.
2. Write the check as a script outside the tree: exit 0 good, 1 bad, 125 when this commit cannot be judged (it does not build).
3. Run the check at both ends first. If it does not say good at the good end and bad at the bad end, it finds nothing.
4. `git bisect start <bad> <good> && git bisect run sh /work/check.sh`. It takes about log2(n) runs; if each is long, start it with wait=0.
5. Read the commit it names. The behavior changed there; that commit may have uncovered the cause and not be it. Confirm: revert it alone at the bad end and run the check.
6. Give the commit, its line that matters, and the confirming run. Remove the clone.
