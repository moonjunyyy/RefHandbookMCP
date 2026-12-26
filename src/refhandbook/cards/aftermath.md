# What went wrong, once it is over
WHEN: a failure or a run of mistakes is over, and it should not come again
KEYS: 기여요인; 유발요인; 개선대책; 대책; postmortem; retrospective; lessons learned; root cause analysis; write-up of the incident; prevent recurrence; 재발 방지; 왜 그랬는지 정리; 회고; 장애 보고서; 원인 분석; 장애가 끝났으니
GOAL: a few changes to the system or the procedure, each of which would have stopped it or shown it sooner
TAGS: skill running
SOURCE: Google SRE Book, ch. 15 (Postmortem Culture), reworded.

1. Its course by the clock, from the records and not from memory: what was seen, done and known at each point.
2. What it did, to whom, for how long.
3. Three questions: why could it happen, why was it not seen sooner, why did it take that long? Ask on until something that can be changed.
4. No person is the cause: whoever acted did what looked right with what they saw. What made it look right?
5. What went well, and what was only luck.
6. Few changes, each with who does it and when. "Be more careful" is not one. For a model: the card, the check or the script that would have caught it.
7. Make the first of them now, and queue the others.
