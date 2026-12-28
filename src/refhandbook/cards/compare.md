# Is the difference real
WHEN: groups, methods or runs are compared by numbers, and chance could explain what is seen
KEYS: significant; significance; p-value; better than; group; A/B test; t-test; confidence interval; effect size; 유의미; 유의한가; 통계 검정; 차이가 있나; 성능 차이; 신뢰구간; 두 방법
GOAL: how large the difference is, how sure, and over which cases, in place of a yes or no
TAGS: skill data
SOURCE: Kass et al., Ten Simple Rules for Effective Statistical Practice (PLOS Comput. Biol. 2016, CC BY), reworded.

1. Before the numbers: which unit was varied by itself (a person, a seed, a batch)? Many readings of one unit are one unit. And how large a difference would matter?
2. Draw every point, by group.
3. run(name='compare-groups', inputs={'table': '<csv>', 'columns': 'group value'}), or 'group value pair' when the same unit was measured in both: the difference, its 95 % interval, its size in spreads, p by permutation.
4. Read the interval: does it hold zero, does it hold what would matter? "No difference was seen" and "there is none" are told apart by its width.
5. Count every comparison that was tried, the dropped ones too, and correct for them (Holm).
6. Say how much, how sure, over which cases. Between groups that were not assigned at random it is a difference, not yet an effect.
