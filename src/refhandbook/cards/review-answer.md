# Review comments to take in
WHEN: someone has reviewed the work and left comments to act on
KEYS: 리뷰들; 리뷰를 읽고; reviewer; review comments; address the comments; requested changes; feedback on my code; 리뷰 반영; 리뷰어가 남긴 코멘트; 지적 사항; 수정 요청
GOAL: each comment is either carried out and tested, or answered with the reason it does not hold
SOURCE: receiving-code-review (obra/superpowers, MIT), reworded.

1. Read all of them before changing anything: one may undo another. Ask at once about those that are not clear.
2. Check each against the code as it is. Is it true here? What is the present form there for? What would the change break?
3. Order: what breaks, then what is small, then what restructures. Run the tests after each.
4. Where a comment is wrong, say so with the line or the run that shows it. No praise and no thanks in place of an answer.
5. Before adding what a comment calls proper or complete, look for a use of it. Nothing uses it: propose to leave it out.
6. Where a comment goes against what the user decided, the decision stands and the conflict is put to them.
7. Answer every comment: the commit that settles it, or why there is none.
