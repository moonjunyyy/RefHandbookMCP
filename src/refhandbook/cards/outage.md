# A service that is down
WHEN: something people are using has stopped, or fails for many of them, now
KEYS: site is down; server down; cannot connect; outage; not responding; incident; 502; timeout; 서버가 죽었다; 접속이 안 돼; 먹통; 장애; 사이트가 안 열려; 서비스 중단
GOAL: it serves again first; what is needed to find the cause was saved before it was erased
TAGS: skill running
SOURCE: Google SRE Book, ch. 14 (Managing Incidents), reworded.

* Commands on a machine that is not the sandbox are the user's to run: one at a time, with what it shows, what it changes and how to undo it.
1. What do its users see, since when, all of them or some? What changed just before: a release, a setting, a certificate, the load?
2. Look from outside inward: name, certificate, port, process, then what it stands on (disk full, memory, clock, database, the network behind it).
3. Save the logs and the state before restarting: a restart erases them.
4. Bring it back by the smallest safe way: undo the last change, restart, or switch the broken part off.
5. Write as it goes: the time, what was seen, what was done. One hand on the controls.
6. Check as a user, from outside, and again after a while.
7. IF the cause is not known yet: it is found now, without the hurry >> sys-fault
