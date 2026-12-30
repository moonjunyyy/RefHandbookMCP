# A repository not seen before
WHEN: work is to start in a code base whose layout, entry points and rules are not known yet
KEYS: codebase; code base; repository; overview; unfamiliar project; architecture; where is; onboarding; 저장소 구조; 처음 보는 코드; 구조 파악; 코드 파악; 어디에 뭐가 있는지
GOAL: what the program holds, where each thing is said once and who reads it, known from the files and not from their names
TAGS: skill code

1. run(name='repo-map', inputs={'repo': '<path>'}): languages and sizes, rules and build files, entry points, the files changed most, the ones that change together, tests. Read its report.
2. Read the rules files first (CLAUDE.md, AGENTS.md, CONTRIBUTING, README): they bind the work.
3. Find how one test is run alone, and how those that a change reaches are told. What fails now is the baseline: from a record of it where there is one, else all of them, once.
4. Follow one real request through the code from its entry to its end. Write each hop as file:line.
5. Read the files changed most before the others; ask of files that change together what they share that is said twice.
6. Say in ten lines what it holds and where. If the work will come back, keep that as a card (save_entry) routed from its topic.
