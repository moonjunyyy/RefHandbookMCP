# The to-dos, and what is linked to what (src/portal/todo.py)

What a person has to do: on their own list, assigned to them, and on their projects' lists. The page
is `/todo` (`apps/todo/src/todo.ts`), an app of its own (`apps/todo/app.toml`); its API and its rows
are the calendar service's (`/calendar/api/v1`, the same database), because a to-do and the time taken
for it are looked at together and travel to a phone over the same CalDAV (docs/calendar.md). Two
widgets for the main page: `tasks` (the list, written and checked in place) and `late` (what is past
its day, a bar as long as each is late).

## A to-do

| Field | |
|---|---|
| `text` · `note` | what, at most 200 characters; more about it, at most 4000 |
| `day` | the day the person **means to do it** |
| `due` · `due_at` | the day it **must be done by**; the instant on that day when an hour matters |
| `est` | the minutes it is thought to take; 0: not said |
| `state` | of one not done: `''` to do, `doing` |
| `began` | the instant it was begun: when it was first put to `doing`, or what the person says |
| `star` · `rank` | important; its place in the order of its list |
| `parent` | the to-do it lies under: the same list, one level deep |
| `rrule` | the service's RRULE subset (docs/calendar.md "Time"), counted from `due`, else `day` |
| `group` · `assignee` | the project whose list it is on; that project's 담당 for it (docs/projects.md) |
| `done` · `done_at` | and when |
| `moved` | the days it had before, read only: `[{field: day or due, was, at, by}]`, the first first |

`day` and `due` are kept apart because they answer two questions: planning moves the first and never
the second. Nothing is made up: a to-do written without a day has none, and is under 언젠가.

A to-do is **done with what lies under it**. One that repeats leaves a done copy of itself — with the
time already taken for it — and stands again at its next day, its steps to do again; the next day is
the first one after today, so a daily one left for a week stands once. The day is the person's: the
page says `today`, since the server's day may be another.

## The page

On the left what to look at: 오늘 (meant for or due by today, and what is being done; the late ones
first), 앞으로 (by day), 언젠가 (no day), 맡은 것, 모두, 끝난 것, and each project's list. Everything is
read once (`list=every`) and looked at from there. In the middle a line to write on — it gives the day
or the project of the view it is written in — and the to-dos, as a list by when they come up or as a
board by how they stand (할 것 · 하는 중 · 끝남) or as bars (below); the choice is the browser's. A to-do pressed opens
beside them (`?t=<id>`; from below on a phone); each field is kept as it is left. A drag puts one onto
a view (that day), a column (that state) or before another of its own day (that order); the same is on
its menu, so nothing needs a mouse. The keys are in `?`.

The to-dos of a day also stand on the page of today, where what is left is put off (docs/today.md).

## Planned and done

The third look, 계획과 실제 (`?as=plan`): a row a to-do, the bar of its plan over the bar of what came of it, on one scale of days
(`apps/todo/src/lib/plan.ts`; the drawing is `apps/todo/src/lib/spans.ts`, docs/frame.md §1.7 R21). Beside what the view holds stands what was
finished in the last 30 days; the line over them says how many of those were later than planned, and by how much.

| Bar | |
|---|---|
| planned | from the day it was **first** meant for (else the day it was written) to the day it was **first** due (else the day it was meant for) |
| put off by | from there to where its plan ends now |
| done | from the day it was begun to the day it was finished, or today; the days past its due day are striped, in the colour of a warning |
| past it, not begun | an empty bar from its due day to today |

What the two come to stands at the row's end: against the first plan of one that is finished, what is left or how late of one that is
not. The particulars come up over a row under the pointer, with the focus, or at a tap.

**The first plan, not the last.** What is left of a day is put off with one press, so a to-do always looks as if it were in time. The
days it had are kept when `day` or `due` is changed or taken away (`moved`; at most 20 of each, the first and the latest). Not kept:
a day changed within an hour of being put down (`SETTLING`: it was still being written), a move taken back within the hour, and the step of a repeat to its next day —
what came of a time goes with the done copy it leaves.

**When it was begun** is the first of `began` and the first time taken for it on the calendar that has come. 하는 중 taken back within the hour was
a slip, and is forgotten. What is not known is not drawn: one finished, or being done, without either is a dot on its last day.

A to-do that was there before 0.36.0 has the days it had then as its first plan.

## Time on the calendar

`POST /tasks/<id>/block {start, end?, cal?, day?}` takes time for a to-do: an event of the person's own
(their main calendar unless they name one), as long as `est`, else an hour, **linked** to the to-do. On
the calendar's page the to-dos stand beside the grid when 할 일 in the head is on: dragged onto an hour
one takes that hour, onto a day it is meant for that day (`day`; `due` stays). The block says how the
to-do stands (☐, ☑ struck through), a day's to-dos are in its all-day row, a month's cell counts them.
A block is an ordinary event: moved, shortened or deleted as one; deleting it leaves the to-do.

## Links

A link says that two things belong together, and has no direction. Each end is an address:

- `task:<id>` · `event:<id>` · `note:<vault>/<path>`

One end at least is a to-do or an event; notes link to notes by their own wikilinks, which stay in the
files. What is linked to a thing is drawn the same wherever it is (`apps/todo/src/lib/linked.ts`, which the calendar and the notes
borrow from this app: `apps/todo/src/parts.ts`, `docs/frame.md` §1.9): beside the
to-do, on the event's card, under the note's head. Taken out on one side it is gone on the other.

- **Who sees one**: whoever may see both ends. A note is the vault service's, so a link to one shows to
  who made it, and to a project's members when it was made for that project (a note of the project's
  vault: `group`).
- **Deleting** a to-do or an event deletes its links, by whichever way it went (SQLite triggers).
- **A note that moves** takes its links along: the notes page says so after a rename or a move
  (`POST /links/moved {from, to}`, a folder's address ends in `/`). One moved in Obsidian or over SMB
  is not known here: its link stays at the old address and opens "no such note" there.

## The API

| | |
|---|---|
| `GET /tasks[?list=]` | `mine` (the default) · `assigned` · `all` (both) · `every` (mine and every list of my projects) · `@<project>`; open ones in the list's order, then the done, latest first; each with `blocks`, the time taken for it on the calendars the person sees |
| `POST /tasks` `{text, group?, parent?, …}` · `GET` · `PATCH` · `DELETE /tasks/<id>` | the fields above; a `PATCH` with `done` takes `today` (the person's day); deleting takes what lies under it; at most 1000 on one list |
| `POST /tasks/<id>/block` `{start, end?, cal?, day?}` | → 201 `{event, task}` |
| `POST /tasks/several` `{changes?: [{id, …}], remove?: [id]}` | several at once, at most 200: all of it or, when one may not be, none → `{tasks, removed}` |
| `POST /tasks/clear-done[?group=]` | takes out the done ones of a list; one with something open under it stays → `{removed}` |
| `GET /tasklists` · `GET /members?group=` | the lists a widget may show; who a project's to-do may be assigned to |
| `GET /links?of=<address>` | `{links: [{address, kind, …}]}`, as far as this person may see |
| `POST /links` `{a, b, group?}` · `DELETE /links?a=&b=` | at most 100 of one thing |
| `POST /links/moved` `{from, to}` | → `{moved}` |

To-dos are within a model's reach, as events are (docs/calendar.md, "The API"; `portal/things.py`): what is on a project's list takes `share`, and
what a deletion takes along is said before it is one. `/several`, `/block`, `/clear-done` and the links answer the person alone.

`GET /events` gives each event the to-dos linked to it (`tasks: [{id, text, done}]`).

## On a phone

A list is a CalDAV collection of `VTODO`s beside the calendars: `tasks/` the person's own,
`tasks.<project>/` a project's (`portal/vtodo.py`, `portal/caldav.py`). `SUMMARY`, `DESCRIPTION`,
`DUE`, `DTSTART` (the day it is meant for), `STATUS`, `PRIORITY` (1–4: starred), `RRULE` and
`RELATED-TO` go both ways. What a client writes besides — its alarms above all — is kept as it came
and given back: a change made on the page does not silence a phone, and an alarm set at an instant
moves with the hour of its to-do. The 담당, the estimate and the links are the site's: they are not
sent, and a phone's write leaves them as they were.

A calendar account already on a phone finds the lists by itself at its next look at the home; an app
that asks which components an account has takes them as reminders. Which of a phone's own apps do is
that app's: Apple's Reminders is known to be uneven with accounts other than iCloud.

## Tests

`tests/portal/test_todo.py` (the fields, repeats, links and who sees them, CalDAV both ways),
`apps/todo/e2e/todo.js` (the page, the calendar's side, the note's side, a phone's width), `apps/todo/e2e/plan.js` (the bars).

## Not here (on purpose)

Alarms of the site's own (a phone rings; the site does not yet), to-dos in the public feed, more than
one level of steps, and to-dos found by reading notes' `- [ ]` lines: those stay the note's.
