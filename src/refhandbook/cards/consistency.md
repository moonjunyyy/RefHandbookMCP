# Premise consistency: every premise laid on one object at once
WHEN: work rests on two or more premises not yet checked together: a premise was added, a symbol's sense seems to shift, two conclusions part, or the user asks for the check
KEYS: premise consistency check; conflicting premises; hidden assumption; new premise; 전제 일관성; 전제 충돌; 전제끼리 모순; 숨은 전제; 새 전제; 앞뒤가 안 맞
GOAL: whether the premises hold together on one object is decided; a conflict is named by its smallest set, each premise with its origin
TAGS: skill math

* The premises are several observations of one object. Taking one alone and showing it insufficient is not this check.
1. State in one line the object they speak of. Read them in the original, each with its origin: user, entailed, model.
2. Name the premise each step rests on. A step with none rests on a hidden one: add it as the model's (lookup "premises").
3. For each symbol two premises share, compare sense, domain and dependence. Where they differ, write the transformation; with none, the objects differ.
4. Lay all the premises on that object at once: one instance that satisfies them all, or one pair of conclusions that part.
5. IF they part: premises are dropped one at a time, down to the smallest set that still conflicts >> sys-explore
6. From that set withdraw the model's premises and readings first, then repeat 4. If only the user's remain, show the originals and where they part: the user decides.
7. Record the verdict: together (the instance), conflict (the smallest set) or undecided (what would decide it). Finding no contradiction is undecided.
