# Open step: a step of the user's line will not close in the formal system
WHEN: a theorem or have that carries a step of the user's line keeps its sorry, and you are about to report it, rename it, narrow it, move it, or say why it cannot close
KEYS: remaining sorry; will not close; stopped line; open step; 남은 sorry; 안 닫힌다; 멈춘 줄; 미완 보고; 왜 멈췄냐; 판정하지 마; 니 판정 말고; 이름만 바꿨다
GOAL: the statement stays the user's, the machine's output is reported as printed, and nothing is said of the line that the compiler did not say
TAGS: signal

* The statement is the user's line as written. Leave the sorry where it is; never rewrite the target so that it closes.
1. Quote the user's node the statement carries, beside the statement as it stands in the file.
2. Put the goal to the machine (exact?, apply?, aesop, simp?; a job beside the work) and keep what it printed.
! No new name, no narrower or special form, no split into lemmas, no sorry moved to another lemma or file, no hypothesis, no node calling the line a gap, circular or not implied.
3. Closed: write the term in that place, build, commit. Not closed: the sorry stays there.
4. Report the machine's output as printed and "proof term not written for <name>; statement unchanged", with git diff of that statement since the last commit (empty unless the user asked).
5. A correction aimed at the line changes exactly what it names, then step 2 again. A renamed or reworded line is not a change.
6. No verdict and no question about the line in the reply: the compiler judges (the topic's criterion, e.g. NNG C15).
