# The page of today (apps/today)

A day on one page, `/today` (`?d=2026-12-30` for another), from top to bottom: what waits for the person's word; how full the
week is; the hours that are taken beside what there is to do; the day's note. The same in a cell of the main page (`today/day`,
2×2) without the two that need the room, the week and the note.

The app has no service and no data of its own but the person's choices, and it names no other app. What stands on the page is
lent: an app that has something for a day says so in what it lends.

## A piece of a day

`apps/<id>/src/parts.ts` (`provides`, docs/frame.md §1.9) exports `day: DayPiece[]` (the types: `web/frame/index.ts`):

    export const day: DayPiece[] = [
      { id: 'hours', place: 'main', draw: async (host, d) => (await import('./day')).hours(host, d) },
    ];

| | |
|---|---|
| `place` | `first` (it waits for the person) · `top` · `main` and `side`, beside each other · `foot`; within a place, the site's order of the apps |
| `page: true` | too much for a cell of the main page |
| `draw(host, d)` | draws into its own host. A host left empty is not shown. What it answers, if anything, asks the piece again |
| `d.day`, `d.today`, `d.small` | the day, today, whether this is the cell |
| `d.go(day)` | to another day |
| `d.changed()` | something was changed here that others may show: the others are asked again |
| `d.says(numbers)` | what the day comes to by this piece: the numbers at the head |
| `d.get(key)`, `d.put(key, value)` | the person's choices for this piece, kept in the account under `<app>.<piece>.<key>` |

`draw` fetches its code when it is called: every app's `parts.js` is read by whoever borrows anything, so it stays small.
The page draws the pieces of the apps the person has on. One that fails says so where it stands, with a way to try again.

A heading says the answer, not the name of the thing: "지금 주간 회의", "할 것 4개", "가장 바쁜 날은 수요일". So what a piece draws
under it does not count again (`taskList`'s `drawn`).

## What is lent now

| App | Piece | What it says | What is done there |
|---|---|---|---|
| MCP | `waits` (first, today only) | what a model wants to do in the apps, what it asked, and the runs, permissions and rules that wait | an act allowed or not; a question answered or put away, one or all; the rest is a line to the approvals |
| Calendar | `week` (top) | the time taken each day, events and to-dos' on one another; what overlaps counts once | a column leads to its day; "하루에 둘 만큼": a line, and what goes over it in the colour of a warning |
| Calendar | `hours` (main) | what is on now or next; the day by its hours, side by side where two overlap | an event opens; a to-do dropped on an hour takes it |
| To-dos | `tasks` (side) | today: late, due, meant for it, being done, and finished on it | the list of the to-dos' own widget; what is written is meant for the day; "남은 것 넘기기…" |
| Notes | `note` (foot) | the file Obsidian's daily notes would open (`.obsidian/daily-notes.json`: folder, form, template) | a line goes to its end; the first makes the note, begun as the template begins one |

**Putting off** changes the day a to-do is meant for and never the day it is due: tomorrow, next week, no day, or deleted. All of
it is one request (`POST /tasks/several`), so it is all done or none, and one press takes it back. What is due stands on the
page still, and that is said. One that repeats needs a day, so "언젠가" leaves it.

**An answer** goes to the conversation that asked while that is open, else to the queue every conversation takes from
(`workqueue.answer`). It is given over `/approvals/api`, which asks a remembered device for the password first; what was typed
until then is kept by the tab.

## Tests

`apps/today/e2e/today.js` (each piece on the page, the cell saying the same, an app off, an app that fails, a phone),
`tests/portal/test_daily.py`, `tests/portal/test_todo.py`, `tests/refhandbook/test_queue.py`, `test_approvals.py`.

## Not here yet

How a week changed over months: it needs what the person measures or keeps (모음), which has no app yet. Planned against done stands on
the to-dos' page (docs/todo.md).
