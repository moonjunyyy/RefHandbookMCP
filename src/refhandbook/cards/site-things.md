# The user's events and to-dos on their site
WHEN: the user asks what is on their calendar or list on this site, or wants an event or a to-do put there, changed, checked off or removed; or a talk came to things to do or a date to keep
KEYS: app_read; app_write; calendar; event; to-do; task; schedule; deadline; 일정; 캘린더; 할 일; 오늘 할 일; 마감; 회의 잡아; 넣어 줘; 옮겨 줘; 끝냈어
GOAL: it stands as they meant it, on the calendar or list they meant, and nothing was made up or done unasked
TAGS: skill running

1. app_read('event') or app_read('task'): its fields, whose calendars and lists there are, how a list is asked for. Then the list: app_read('event?from=…&to=…'), app_read('task?list=every').
2. IF they have a calendar elsewhere too (Google) and did not say which >> ask, or read both.
3. A time is UTC there. Turn it from the user's zone and say the local time in the reply; a day has no zone.
4. Write only what they said: no date, place or assignee of your own. What a talk came to is offered first, unless they asked for it.
5. New ones in one call: app_write('task', value=[{…}, {…}], why='<a line for the user>'). A change: app_read('<kind>:<id>') for its rev, then only the fields that change.
6. A repeating event is all its times: one time is taken out with exdates. On a project's calendar or list its members see it: say which project in the reply.
7. WAITS act:… is no error: give the address, go on, never ask for the yes in chat. REFUSED: say whose choice it is and stop.
