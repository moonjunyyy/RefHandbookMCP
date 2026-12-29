# The user's events, to-dos and notes on their site
WHEN: the user asks what is on their calendar or list or in their notes on this site, or wants something put there, changed, checked off or removed; or a talk came to things to do, a date or a text to keep
KEYS: app_read; app_write; calendar; event; to-do; task; note; vault; Obsidian; deadline; 일정; 캘린더; 할 일; 마감; 노트; 옵시디언; 회의 잡아; 넣어 줘; 적어 둬; 끝냈어
GOAL: it stands as they meant it, where they meant, and nothing was made up or done unasked
TAGS: skill running

1. app_read('event'), ('task') or ('note'): its fields, whose calendars, lists and vaults there are, how a list is asked for. Then the list: 'event?from=…&to=…', 'task?list=every', 'note?q=…'.
2. IF they keep such things elsewhere too (Google, Notion) and did not say which >> ask, or read both.
3. A time is UTC there: turn it from the user's zone, say the local one. A repeating event is all its times; one is taken out with exdates.
4. Write only what they said: no date, place or assignee of your own. What a talk came to is offered first, unless they asked.
5. New ones in one call: app_write('task', value=[{…}, {…}], why='<a line for the user>'). A change: app_read('<kind>:<id>') for its rev, then the fields that change; of a note's text, edits=[{old, new}] or append.
6. IF it is many notes at once, and a container mounts the vault to write >> work on the files there. On what is a project's, say which project in the reply.
7. WAITS act:… is no error: give the address, go on, never ask for the yes in chat. REFUSED: say whose choice it is and stop.
