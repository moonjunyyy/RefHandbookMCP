# Training runs to compare or tune
WHEN: a learning model is tuned, or a method is compared with baselines by training runs
KEYS: hyperparameter; tuning; baseline; ablation; learning rate; seeds; benchmark; deep learning; 하이퍼파라미터; 튜닝; 비교 기준; 베이스라인; 학습률; 어블레이션; 시드
GOAL: a difference between methods that is not a difference in how hard each was tuned
TAGS: skill data
SOURCE: Deep Learning Tuning Playbook (Google, CC BY 4.0) and the REFORMS checklist, reworded.

1. One question a round. Sort the settings: what is asked about; what has to be tuned again on each side to be fair (the learning rate nearly always); what is fixed, which limits what may be concluded.
2. Every side gets the same search: space, number of trials, length. A number copied from a paper is marked as copied, with its protocol.
3. Search the ones to tune at random over wide ranges, rates on a log scale. A best value at the edge of its range: widen it.
4. Read the curves before the final numbers: still falling, overfitting, unstable.
5. Look for leaks: the same item, subject or time on both sides of the split. The test set is opened once, at the end.
6. Run whatever will be claimed with several seeds, on every side the same number.
7. IF the gap between methods is near the spread of the seeds: chance is weighed >> sys-compare
