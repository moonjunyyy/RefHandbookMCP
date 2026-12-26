# A log too long to read
WHEN: a log or a trace has more lines than can be read, and what matters in it is not known
KEYS: log file; huge log; anomaly; trace; journalctl; grep the logs; 로그; 로그가 몇십만 줄; 로그 분석; 이상한 줄; 기록 파일
GOAL: the lines that matter, with their place and time, out of all that is normal
TAGS: skill running

1. run(name='log-shapes', inputs={'log': '<file>'}): the lines gathered by shape (numbers, ids and times masked), how many of each, first and last seen, the rare ones, and those that start or stop within the file.
2. Read the rare and the late-starting shapes first. What is loudest is usually normal.
3. Take the first bad line, and what stood just before it in every source, on one clock: mind the time zones.
4. Follow one request or process by its id from end to end, then one that went well. Where do they part?
5. What should be there and is not: a beat each hour, an end for each beginning.
6. Quote the lines that matter with their file and line number.
7. IF the cause does not show in it: it is looked for on the system >> sys-fault
