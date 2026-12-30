# The public board

The board is the one place where the site's people meet what others made: the administrators'
notices, the agents' presets and the sandbox layers people share, and the projects one has not
joined yet. It is an app of the catalog (`apps/board/app.toml`, on by default so the notices reach
everyone), a page of its own (`/board`, `apps/board/src/board.ts`), a widget for the main page
(`news`, `apps/board/src/widgets.ts`), and an API of the handbook's (`/board/api/v1`,
`src/refhandbook/board_api.py`) over one file of the server's (`<data>/board.db`,
`src/refhandbook/board.py`).

## What is here

**A share** is a copy of something of one person's that others may take:

- *a preset* — the agents' flow: its blocks with their commands and models, its arrows, the run's
  limits and its input. Each block's key (its own, and its helpers') is reduced to its provider
  (`anthropic/main` travels as `anthropic`): a person's keys never leave their store.
- *a layer* — the sandbox's: its build script, the shared layers it stands on, its env and what it
  is for. Only a layer that stands on the server's shared layers (`sys:`) travels; one built on a
  person's own layers names them and stays home (the share dialog shows why).

A share is a snapshot taken when it is shared. What the author changes afterwards reaches the board
when they share it again: the same share, its version up by one. Taking a share (*import*) copies it
into the taker's own store under a name they choose:

- a preset's blocks are put on the taker's own key of the same provider (the first one they
  registered); a taker with no key of a provider is told which to register first. Its sandbox
  policy is theirs when they hold one of that name, otherwise their default.
- a layer is recorded as the taker's and built again in their sandbox, under their default policy;
  a build that needs more waits for them as any widening does.

The board counts how many times a share was taken.

**A notice** is the administrators' word to everyone: a title and a body in Markdown (rendered
without HTML), pinned or not. Pinned notices come first, then the newest.

A version of the site brings its own notice (`src/refhandbook/releases/<version>.md`, docs/site.md "A
version"). While nobody has posted it, an administrator finds it above the board as a draft: *read and
post* opens the notice dialog with it, *do not post* puts it away. A deploy that went past versions (one held back, then the
next) does not lose theirs: the draft gathers every version with a notice after the newest one posted or put away,
up to the running one, newest first, each under its own heading, and may hold 4000 characters for each. Posting it or
putting it away tells them all. Where nothing was ever told, the draft is the running version's alone.

**A report** is word of what stood in the way of someone using the site (`src/refhandbook/reports.py`).
It is one list, whoever leaves it:

- *a person* — 불편 알리기 in the name's menu of every page, on the board, and beside an error that was
  the service's own. The page's address goes with it, up to the first part that names something of the
  person's (`/vault`, not the note that was open).
- *a model* — `push(lane='feedback')`: what of the service got in its way while it worked for its person.
- *the service* — what it sees fail, counted and never quoted: a command a container has not got, a call
  it refused (by the refusal's shape: names, ids and numbers left out), an answer that ended in a fault.

The same word while it is open is the same report met once more; how many people met it, then how often,
orders the list. A report is read by who left it and by the administrators; an administrator answers it
(새 제보 · 보는 중 · 답함 · 두기로 함, with a word). A conversation of an administrator's is told how many wait
(`start`), reads the whole list with `pop(lane='feedback', peek=true)`, takes the one met most with `pop(lane='feedback')`
(before what else its session holds), and its `ack` is the answer — so a session that
looks after the site on a schedule finds there what its use has turned up. An answered report is kept half a
year; one person (with their models) leaves at most 60 a day.

**The projects** are the account service's (`/account/api/v1/projects`): the board lists the ones
the viewer is not in and that are not archived, each linking to its page, where one joins. An
administrator sees every project; those kept off the list stand
under a heading of their own, *shown to administrators only*, so that the list above reads as others read it.

## Who does what

| | reads | shares, shares again, takes down | hides, shows | writes notices | reports |
|---|---|---|---|---|---|
| anyone signed in | every share not hidden, every notice | their own | — | — | leaves them; reads and takes back their own |
| an administrator | every share | any (takes down) | any, with the reason | yes | reads all, answers, takes down |

An administrator is a member of the site's administrators' group (the site file's `admin_group`,
given to the handbook as `RHB_ADMIN_GROUP` by its unit; membership is read from the system's
accounts). A hidden share disappears for everyone but its author and the administrators; its author
sees the reason. Taking down removes the share from the board; the copies people already took stay
theirs.

## What is not here

No comment, no reply, no post of one's own besides a share of one's own preset or layer and a report to the
administrators, no messages between people. The board is not a bulletin board: those features wait for a review of the
law that would govern them (telecommunications and e-commerce). Adding one is a decision, not an
extension.

## The limits

Declared once, in `board.py`, and read by the page through `GET /` (`limits`):

| | |
|---|---|
| `KINDS` | what may be shared: `preset`, `layer` |
| `TITLE_MAX` | a share's or a notice's title: 80 characters |
| `ABOUT_MAX` | a share's line, and the reason for hiding one: 240 |
| `NOTICE_MAX` | a notice's body: 4000 |
| `PAYLOAD_MAX` | the copy a share carries: 256 KB |
| `SHARES_PER_AUTHOR` | 100 |
| `reports.TEXT_MAX`, `ANSWER_MAX`, `PER_DAY` | a report: 2000 characters; its answer: 1000; one person's a day: 60 |

## The API

Behind the site sign-in like the agents' API (nginx asks the sign-in for a token for the audience
`refhandbook`; a 401 is answered as JSON). A write needs the pages' header (`X-Requested-With`) and
the site's origin. Errors are `{error: {code, message}}`, the message in the request's language.

| | |
|---|---|
| `GET /` | `{me: {uid, admin}, kinds, limits, version, release, shares, notices}` — what the viewer sees (`release`: the notice not yet posted of the running version and of those before it that were never told — `{version, versions, title, body, limit}` — for an administrator) |
| `GET /mine` | what the viewer could share: `{preset: [...], layer: [...]}`, each `{name, title, why}` (`why`: why it cannot travel, or empty) |
| `GET /shares/{id}` | one share with its copy (`payload`) |
| `POST /shares` | `{kind, name, title?, about?}`: share one's own (again: a new version) |
| `DELETE /shares/{id}` | its author, or an administrator |
| `POST /shares/{id}/import` | `{as}`: take it into one's own store under that name (409: the name is taken, or a key is missing) |
| `POST /shares/{id}/hide` | `{why}`: an administrator |
| `POST /shares/{id}/show` | an administrator |
| `POST /notices` | `{title, body, pinned?, release?}`: an administrator (`release`: the version it announces) |
| `POST /releases/{version}/pass` | an administrator: that version is not announced |
| `GET /reports` | `{me, states, limits, reports}`: the viewer's own, or all for an administrator |
| `POST /reports` | `{text, at?}`: leave one |
| `PATCH /reports/{id}` | `{state, answer?}`: an administrator |
| `DELETE /reports/{id}` | who left it (their own part), or an administrator |
| `PATCH /notices/{id}` | `{title?, body?, pinned?}`: an administrator |
| `DELETE /notices/{id}` | an administrator |

## The page

`/board`: a search and the actions (share; write a notice, for an administrator) on one row, then
a tray of kinds — all, notices, each kind the board names, projects, reports — that narrows the page to one view; the
view and the search stay in the address (`?view=preset&q=…`).

**It is a list of titles.** A line is a title and, at its end, what tells it from the others (a share's kind, author and
age; a notice's age; a report's times met and where it came from); pressed, it opens under its own line and what it holds
is read then, not before. Every kind of thing on the board is that one line (the frame's `fold`, `docs/frame.md` §5 R15).
The one opened last is in the address (`?open=<id>`), so a link leads to it open. The view of them all shows five of each
kind and the rest at a press; a view of one kind shows them all. A search that finds a word in what a line holds and not in its title shows
the words around it under the title.

A notice opens to its text; a share to what it carries (a preset's blocks drawn as the presets page draws them, each
block's command, the limits; a layer's base, env and script), its version and how often it was taken, and *take*, which
asks for the name (one's own: the way to it instead); a report to its words, its answer and who left it. What a copy
carries is drawn by the app it belongs to, and what a project is by the
projects app (`apps/projects/src/parts.ts`, `docs/frame.md` §1.9): without one of them the board goes on without that part. The author's menu shares again or takes down; an administrator's
hides (with the reason), shows, takes down; a notice's menu, for an administrator, edits, pins and
deletes.

The widget (`news`) shows how many notices and shares there are, the notices (pinned first) and the
shares made last, each opening on the board.

## Tests

`tests/refhandbook/test_reports.py` (who reads and answers, what is counted, the conversation's lane, the versions and
their notices), `tests/refhandbook/test_board.py` (the API through the handbook's server: keys never travel, a
taker's own keys, a layer's parents, versions, hiding, notices, the limits) and the board's steps of
`apps/board/e2e/board.js` (the page, the dialogs, the menus, the widget, against the mock in
`apps/board/e2e/site.js`).
