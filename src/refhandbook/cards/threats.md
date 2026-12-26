# What could be attacked
WHEN: a service, a login, an upload, a key or a permission is to be exposed, or judged for safety
KEYS: security review; threat model; attack surface; expose to the internet; login flow; vulnerability; permissions; 보안; 보안 점검; 밖에 열어도; 안전한가; 취약점; 외부 공개; 인증
GOAL: each way in is named, with what stops it now and what is to be done about it
TAGS: skill code
SOURCE: OWASP Threat Modeling Cheat Sheet, reworded.

! Only the user's own systems, and what holds or not is tried on a copy.
1. What is it: who talks to what, over which line. Mark each place where what arrives comes from someone less trusted.
2. What can go wrong at each mark: posing as another, altering what passes, denying it was done, reading what is not theirs, stopping it for others, gaining rights.
3. For each, read what the code does now. Tell apart what was seen and what is supposed.
4. Rank by what would be lost and how easily.
5. Answer each: remove the thing, narrow it (fewer rights, shorter life, limits), notice it, or accept it. Accepting is the user's.
6. Secrets: none in the repository and its history, in logs, or in an address.
7. Try each answered one again. Say what was not looked at.
