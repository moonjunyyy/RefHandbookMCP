# Code too slow, or taking too much memory
WHEN: a program takes longer or more memory than it may
KEYS: slow; performance; optimize; profile; bottleneck; out of memory; OOM; takes the space; speed up; 느리다; 너무 느려; 최적화; 병목; 메모리 부족; 메모리를 많이 먹는다; 프로파일
GOAL: the part that costs is measured before it is changed, and the change is kept only if the number moved
TAGS: skill code

1. Fix the wanted number and one command that measures today's: hyperfine '<command>' for time, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss for peak memory.
2. Profile before reading the code: `python3 -m cProfile -s cumtime <script>`; tracemalloc for Python's memory; torch.profiler for a model.
3. A part that takes the fraction f of the time gives at most a factor 1/(1 − f), even at no cost. If that is not enough, it is the wrong part.
4. Look in this order: work that need not be done, growth worse than needed (time it at n, 2n, 4n), waiting (disk, network, locks), and only then the inner loop.
5. Memory: multiply out count × size for each large array, with what is kept for the gradient, before changing anything. The largest product is the place.
6. Change one thing, measure by the same command, compare the results with the old ones. No gain: take it back.
