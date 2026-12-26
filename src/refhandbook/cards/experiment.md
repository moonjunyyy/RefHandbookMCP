# An experiment to design
WHEN: something is to be found out by trying it, and how to vary, assign and count is not settled
KEYS: experimental design; design an experiment; sample size; control group; randomize; hypothesis test; factorial; replicate; 실험 설계; 실험을 어떻게; 표본 수; 표본은 몇 개; 대조군; 무작위
GOAL: a design whose result can only be read one way, fixed before the first run
TAGS: skill data
SOURCE: NIST/SEMATECH e-Handbook, ch. 5 (public domain) and experimental-design (K-Dense, MIT), reworded.

1. For each way it can come out, "nothing happened" included, write what you will then say. If all say the same, do not run it.
2. Name the unit, what is varied, what is measured, what is held fixed, and what varies by itself.
3. What varies by itself and is known (day, batch, machine): compare within it. What is not known: assign at random by a script with its seed, the order of runs too.
4. Include a case that must do nothing and one that must work.
5. Several factors: vary them together (2^k), or what they do jointly is never seen. Many factors and few runs: a fraction of them first.
6. How many: simulate the analysis on made-up data with the smallest difference that matters, and raise n until it is found 8 times in 10.
7. Write the analysis and when to stop before the first run.
