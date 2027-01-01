# refhandbook

A quick reference handbook (QRH) for coding agents, served over MCP. It runs as part of the site
(docs/site.md): Claude connects to `https://<domain>/mcp` as a custom connector, the user signs in
with the site's sign-in and allows the client, and every chat, Cowork and Claude Code session then
reaches that user's own store.

A QRH is the book a flight crew reaches for when something goes wrong: short cards, found by
symptom, each saying how to confirm it applies and what to do, in order. This project keeps that
card discipline and replaces the parts a printed book fixes at press time (tabs, index,
cross-references) with a relational store that changes at runtime.

The same store is a **knowledge graph**: what is known is a node that holds one statement (what the
user asked, a premise, a definition, a claim, a next action …), rests on other nodes by `basis`, and is
routed from the topics it belongs to. A conversation works on it through one session and seven atomic
commands (`start`, `add`, `set`, `link`, `unlink`, `carry`, `end`), so it continues from stored state
instead of from the model's memory. The procedures that go with it are cards like any other (`sys-*`).

Status: prototype.

## Try it

The CLI works on one handbook database (`--db`, or `$REFHANDBOOK_DB`, or `~/.refhandbook/handbook.db`),
the same kind of file each user of the server has (`<data>/users/<uid>.db`):

```bash
uv sync
uv run refhandbook seed                        # five example cards
uv run refhandbook lookup "CONFLICT (content): could not apply"
uv run refhandbook show rebase-conflict
uv run refhandbook show sys-correction         # a card that comes with the server (loaded automatically)
uv run refhandbook work list                   # the graph's commands, callable with JSON arguments
uv run refhandbook work start                  # a session: its token, the procedure, what is open
uv run python tests/touched refhandbook        # the tests that what changed reaches (docs/tests.md)
```

`refhandbook export` and `refhandbook import` move a handbook through JSON, so it can be reviewed and
versioned in git.

## Design

### The card

Card fields come from the UK CAA's guidance on emergency and abnormal checklists, CAP 676.
Paragraph numbers refer to its Chapter 7.

| Card part | Why it is there |
| :- | :- |
| Title | Must fully reflect the failure condition and be unambiguous (2.3) |
| Condition, cues | Repeating the alert and failure state confirms the right card was picked (2.4) |
| Objective | States the expected outcome and is a second confirmation (2.5) |
| Memory items | Done first; kept to six, preferably four or fewer (2.6) |
| Cautions, notes | Placed before the action they concern (2.7, 2.9) |
| Numbered steps | Numbering mitigates skipped steps and losing one's place (1.11) |
| Conditional steps | Set apart from plain actions, because embedded conditionals are error prone (2.10) |
| Deferred items | Grouped at the end, labelled, each with the moment it applies (2.12) |
| End marker | Present at every point the card can finish, including inside branches (3.2) |

**One card, one topic.** A card is a procedure (one situation, one outcome, one sequence of at most
ten steps, branching only to other cards), a set (one list or one table), or an index of its parts.
`store.decomposition()` names the parts a card holds beyond that; the model's writes (`save_entry`,
`cap kind=card`) are refused with those parts, `open_entry` marks such a card SPLIT BEFORE USE
(card `sys-split` says how), and `audit` reports it. The cards that come with the server are held to the
same rule, and to a size ("The session, the graph's writes and the server's cards").

CAP 676's table of checklist errors puts "complete the wrong checklist" beside "provide index,
objective, description of the failure conditions". That is why `lookup` returns the condition
and objective of each candidate and no steps: the reader confirms first, then opens.

### What is dynamic

| Paper QRH | Here |
| :- | :- |
| Tabs and section dividers | `tags` rows; `index` groups by tag, kind, or title on request |
| Alphabetical and alert indexes | `triggers` rows in a full-text index, ranked above title and body |
| "Go to page 4.12" | `items.goto`, a foreign-key-like reference that `audit` checks and the card resolves to a title |
| Fixed "see also" | `relations(src, type, dst)` with types that are themselves rows |
| Reissue of the whole book | Per-entry `revision`; a `supersedes` relation retires a card without deleting it |

Relation types are data. Each has a name and an inverse (`escalates_to` / `escalated_from`), so
an edge is stored once and read correctly from either end. A type whose inverse is its own name
is symmetric. New types are added at runtime with `define_relation_type`.

A step's `goto` and an explicit relation are the same thing to a reader, so the `edges` view
unions them. The card's RELATED block and `traverse` see both.

CAP 676 warns that cross-references are error prone and should be minimised on paper (3.5). The
risk it names is not knowing which step or page is meant and losing one's place. Resolved links
remove the first; the server's instructions tell the agent to reopen and resume for the second.

```
entries ──< items      position, phase (memory|action|deferred), kind (step|caution|note),
        │              text, response, when, goto, ends
        ──< triggers
        ──< tags
relation_types(name, inverse, description)
relations(src, type, dst, note)
edges = relations ∪ items.goto        (view)
search                                (FTS5: title, triggers, condition, body)
```

### Revisions and merging

A card is rewritten whole, so a save made from an older reading would undo what another conversation saved
in between, unseen. A save through the tool therefore works as a push does in version control. It names its
base, the revision its writer read (`open_entry` shows `rev N`); an update without one is refused. On the
current revision it goes in as it is. On an older one it is merged three ways (what was read, what is sent,
what is saved now): one-line fields as a whole, the body line by line, the items item by item, cues and
tags as sets. What does not overlap is merged and saved, and the result says what was merged. Where both
sides changed the same place nothing is written: the save comes back as `CONFLICT` with every field it
sent as it stands on the current revision, the overlapping places between `<<<<<<< yours`, `||||||| rev N`,
`=======` and `>>>>>>> rev M`. Resolving is settling those places and saving again with the current
revision as base; a text that still carries marks is refused.

Each replaced revision is kept (`entry_revisions`, written when the next save replaces it), which is what a
merge starts from; `open_entry(id, rev=N)` reads one. A base older than the first kept revision has nothing
to merge from, and every field that differs is a conflict. The store's own writers (the server's cards, a
card capability record, an import) save without a base and replace what is stored, as before.

### MCP tools

| Tool | Purpose |
| :- | :- |
| `lookup` | Symptom to candidate cards, with condition and objective |
| `start` | Open the conversation's session: the first call of every conversation. Returns the session every write names, the procedure, the signal cards, and the topics with what is open in each; under DUE, the plans whose awaited job has ended; under NEXT, the first item of the work queue (the intake of the user's message). `start(session=<the conversation's last session>)` goes on with an earlier conversation in a new chat ("Conversations" below); a `REVIEW` line names the review seats handed to the session ("Review" below) |
| `pop`, `ack`, `push` | The work queue ("The work queue" below): take the next item with its card, report it done (naming the branches taken), queue anything to do at once. `push` is never refused; `push(lane='feedback')` leaves word of what of the service itself stood in the way, and an administrator's `pop(lane='feedback')` takes it up (docs/board.md, "Reports") |
| `add` | One node: one piece of information of one type, routed from one topic, resting on its basis. Refused when the text holds more than one piece or runs long; `parts` takes the other pieces, each written as its own node of the same type, by, state and evidence and linked (`on`) to the first |
| `set` | Replace one field of one node (text, state, by, evidence; a topic's map, question, reviewed; a document's synced). A state that withdraws a node prints what rests on it |
| `link`, `unlink` | One edge between two nodes: `basis` (the only link a check follows), `on`, `replaces`, `same`, `contradicts`, `narrows`, `apart` (what two statements held side by side are to each other: "Near statements" below), `member`, `of`, `under`, `awaits` (a plan waits for a job to end) |
| `carry` | Keep one open directive open past the session, with the reason |
| `end` | Close the session. Nothing holds it open: what it pushed and did not do goes to the shared lane, a check error of a topic it worked in is queued there for that topic's next session, and the open directives of those topics are named. Its fork of /work is merged (`fork='merge'`, the default), kept apart (`keep`) or discarded (docs/kernel.md "Forks of /work") |
| `entry_node`, `ref`, `unref`, `bookmark`, `tag` | Topics (entry nodes), their routes and bookmarks, and tags (docs/entry-graph.md); a new topic whose words overlap an existing topic's is refused without `why_new` |
| `refs`, `open_node` | List a node's links; open one node (a topic: what is open in it, and its check) |
| `tree` | The graph read as a tree, reading only: one line a node, under the first node it rests on (a topic: its statements; `direction='up'`: what a node rests on, across topics); what else it rests on is marked on its line, a node met again is marked, and `live=true` leaves out what is finished |
| `open_entry` | The card, plus related entries, and the topics that route to it (`TOPIC`); `rev=N` shows a kept earlier revision |
| `index` | Contents list grouped by tag, kind, or letter |
| `query` | One read-only SELECT (SQLite syntax) over the graph laid out as tables: `rows` (the statements by topic, short name, type and state), `nodes`, `links`, `verdicts`, `cards`, `uses` (how often each card was opened, and when). For a question about many nodes at once; it changes nothing and reads no other table of the store |
| `traverse` | Walk relations outward from a card |
| `save_entry` | Create or update a card; an update names the revision it was written against (`base`) and is merged with what was saved since, or refused as a conflict ("Revisions and merging") |
| `delete_entry` | Remove a card and its relations |
| `relate`, `unrelate` | Typed edges between cards |
| `delete_node` | Delete a topic (an entry node) or a tag (docs/entry-graph.md): refused while it still has links, unless forced; only the caller's own nodes |
| `dispose` | Take cards and statements out of the store (a copy is kept 30 days), keep them with the reason they stay, or restore one ("Upkeep" below). Each target is judged alone: one still in use is refused with what uses it. Of what the kernel wrote, only a finished plan (done or dropped) may go |
| `define_relation_type`, `relation_types` | The relation vocabulary |
| `audit` | CAP 676 assessment checks over the whole handbook |
| `memo` | The model's quick notes, kept the way a cache is: a key, overwritten without asking, expiring, and stale once a node it was read from has changed. Never a basis: what the user said is a node, a procedure a card |
| `cap` | Capability records of every kind (script, policy, layer, alias, rule, card): versioned, owned, reviewed on a TTL, deprecated and retired; a widening grant waits for the user (docs/kernel.md "Capabilities") |
| `blob` | Send a long text once and name it by its hash; `cap` and `files` take the ref |
| `shell`, `files`, `job` | A command line in the user's sandbox, a container (its result within the call's window; one that goes on is an item of the session's queue, which comes up by itself once it has ended with what it came to — nothing waits for it, no turn ends for it — and, with a topic, a plan that awaits it); reading (a picture is sent as a picture, so that a model sees the screen or the chart it made), writing, uploading and downloading files by the paths the container sees; what a command came to (`job` `check` never waits; of one that still runs it gives the end of what it has said so far, and `output` all of it). No network of its own: a policy's egress profiles (pypi, npm, crates, github, …) reach out through the egress supervisor, HTTPS only, to those hosts only. A conversation's commands, and `files` with its `session`, see /work through the session's fork |
| `fork` | The forks of /work: list the open and the kept ones; merge or discard a kept one. A merge leaves what conflicts beside the path as `<path>.conflict-<fork>` and queues it (docs/kernel.md "Forks of /work") |
| `app_read`, `app_write` | The apps of the site the server stands in: which there are, handing in one built in the sandbox, what an app keeps for the person. How far a model may go is the person's choice, app by app (docs/apps.md "모델이 앱을 다루는 길") |
| `run` | A script kept under a name: one that fills a form takes its declared `inputs` and leaves its declared outputs (docs/kernel.md "Form") |
| `approvals` | What waits for the person's word on the site (what a model put to them, runs a model asked for, what would widen, proposed rules, acts in the apps), as a panel in the conversation where the client draws MCP Apps ("Panels" below), else as text. It decides nothing |

A write that names no session (`save_entry`, `relate`, `entry_node`, `ref`, `tag`, a `memo` write …) is
refused unless a session of the store was used in the last 30 minutes (`server.GATED`, `work_api.in_use`):
no conversation changes the store before it has called `start`. The graph's own writes name their session
and are refused without an open one. Reads are never refused.

Read tools are annotated `readOnlyHint`, and deletes `destructiveHint`, so a client can ask for
confirmation on the right ones. Tools return the rendered card as text, since the reader is a
model. Failures a caller can fix come back as tool errors (`isError`), not protocol errors.

The entity/relation shape follows the MCP reference memory server (directed, active-voice
relations between named nodes). It differs in that a node is a structured card, relation types
are declared with inverses, and search ranks alerting cues above free text.

### Panels

A client that draws MCP Apps (the ext-apps extension, 2026-01-26: Claude on the web, the desktop and phones) shows some
tools' results as a page in the conversation. The tool names its page in `_meta.ui.resourceUri` (on its listing and on its
result); the page is a resource of its own, `ui://refhandbook/<name>-<hash>.html`, `text/html;profile=mcp-app`
(`src/refhandbook/ui/`): the hash of its text is in its address, so a host that keeps pages by address never shows an
older one. It declares no domain, so it reaches nothing by itself: no script, style or font from elsewhere, no request. It
speaks to the host by postMessage: `ui/initialize`, then `ui/notifications/initialized` whether the host answered or not
(a host keeps the frame hidden until it hears it); it draws the tool's `structuredContent` from
`ui/notifications/tool-result`, asks the host to call the tool again (`tools/call`) and to open an address
(`ui/open-link`), takes the host's colours (`hostContext.styles.variables`) and says its size
(`ui/notifications/size-changed`). A client that draws no panel reads the text beside it, as the model does.

`approvals` is the first: the site's approval page in the conversation. Each thing has a button that opens it on the site
(`/approvals`, a run at `/approvals/runs/<id>`), and there it is decided, behind the site's sign-in: the approvals API
is reached by no tool of a model's (agents/approvals.py), and the panel has no tool that approves, rejects or answers.
The page is tried in a browser against a host that plays the spec (apps/refhandbook/e2e/panel.js).

### The session, the graph's writes and the server's cards

**What a conversation is given at load.** The server's instructions are one order and what it leads to,
under 900 characters (`server.MAX_INSTRUCTIONS`, tested): `start` is the first tool call of every
conversation. A client shows only the first few thousand characters of a server's instructions and may
load tool descriptions late, so nothing a conversation must know before its first call is anywhere else.
Everything else is the result of `start`, in this order: the session; `HAVE`, what the conversation holds (the
item in hand, what is on hold, what comes next, what waits for the reply, plans whose awaited work came back);
`DO`, a line a situation, what is seen on the left and what is done on the right; the signal cards as
`situation → card`; `CAN`, the abilities; `KNOW`, the topics with what is open in each; the memos; and the item
in hand, whole.

**Abilities stand beside knowledge.** The graph is there so that nothing stands between what is known, what can be
done and what is remembered. `start` used to list topics alone, so a conversation began from the ledger and never
met a procedure it had not already thought to look up. A card tagged `skill` is the first card of a way of working:
its condition says when, its steps send (`>>`) to the cards of its parts, and those name the script or the line of
shell and what it runs in. `start` lists such cards as `title → card`, a line a kind of work, a store's own before the
server's, with what the development container holds and how many scripts are kept. Any conversation adds one:
`save_entry` with the tag and a kind (`work_api.KINDS`: code, data, math, papers, words, choice, running); one without
a kind stands under `yours`. An ability is taken as work, `push(card=<id>)`: a step that sends on (`>>`) under no condition is a part, and the
ack of the card queues its parts in order; under an `IF` it is a branch, queued when named. A card that only says
where things are is knowledge: it is routed from its topic and is not tagged.

**Why that order, and where it is from.** Until 2026-12-26 `start` began with five sentences on how to work and a
paragraph on how the queue is ordered, and `push` was for "anything you might forget". Models read it and queued
nothing: a description is not an instrument, and nobody notices that they are about to forget. The shape is now the
one a flight deck's quick reference handbook has. From CAA CAP 676: a drill opens with what it is for and how to
know it is the right one, then the actions, the situation on the left and the action on the right. From CAP 708
(electronic checklists): what is outstanding is in view in one place, with how far along it is; a list put aside for
a more urgent one keeps its state and comes back; what is unfinished is shown again before the end. From Degani and
Wiener (NASA CR 177549): a response says the value, never "checked", and what matters most comes first, since
interruptions come later. Not taken over: conditions as yes/no questions (CAP 708 5.3.1) — the cards say `IF`.

**What the abilities cover, and how that is known.** Until 2026-12-27 the abilities were eleven, nearly all on how a
model is to conduct research; of 111 things people say when they want something done
(`tests/refhandbook/data/situations.tsv`), `lookup` brought a fitting card for 4 and a card for something else, or
nothing, for the rest. A conversation that looks and finds nothing stops looking. The abilities added then follow four
findings from outside. (1) Procedures chosen by people raise what an agent gets done, those a model writes from recall
do not (SkillsBench, arXiv 2602.12670): so each card restates a source that was read (`SOURCE`), or calls a tool, and
its commands were run in the container. (2) Picking from a flat list fails with its length and with how alike its
entries are, and picking a kind first repairs it (arXiv 2601.04748): so `CAN` is by kind of work, and a part is a card
without the tag, reached from its first card. (3) Short ones with two or three parts do better than complete ones: a card
stays within 1,600 characters. (4) Evaluate before writing (Anthropic's authoring guide): the 111 sentences stood before
the cards did. Set a was in view while the keywords were written, b and c were not: at the first measurement a gave
49 of 49, b 49 of 50, c (what one user had asked for, in others' words) 9 of 12. The sentences keep every later
change of a card honest (`test_cards.py`). Whether conversations take an ability up is another question, and its answer
is in the store: `query("SELECT card, times, last FROM uses ORDER BY times DESC")`.

**The work queue** (`workqueue.py`). The model runs a checklist; it does not keep one in mind. `pop` gives
the next item and the card that says how; the model does it and `ack`s it with what it came to and the work
it opened (`queue=[…]`, a piece a line), and `ack` hands it the next. Every user message begins with
`pop(said=…)`, which queues the intake card (`sys-intake`) first; the item then in hand is on hold. Every
answer to a call that names the session ends with a `HAVE` line: how many of its items are done, what is in
hand, what is next. An ack with no real response, a message none of whose work was queued, and a write with
nothing in hand are told so there, and go through. A card's step that begins `IF` is a branch: `ack(branch=…)` names the steps whose
condition held, and only their cards are queued, after the choice. What turns up on the way (a failure, a
fix, a job to read back) is `push`ed in the same message; `push` is never refused (without a session it goes to the shared lane). An item lives in
a lane: `session` (this conversation), `user` (shared by every session of the store; a session takes the
ones of the topics it worked in, or any with `pop(lane='user')`), `wait` (only the user can settle it:
never popped, put to the user in the reply), or `upkeep` (disposal candidates, below; taken like the shared
lane, a week's half-life). Order: mandatory items first, in the order queued; then the
weight `k = priority · exp(−α · (now − ready))`, α = ln 2 / the lane's half-life (an hour for a session,
three days for the shared lane). Within a lane the order of two items never changes as time passes (their
ratio has no t), so the decay orders new items against old ones and marks an item whose weight fell under
5 % of its priority as faded: listed, never dropped without a word. A popped item is leased for 30
minutes; one never acked goes back. A card that requires another the session has not read queues that one
first. At `end`, what the session pushed and did not do moves to the shared lane.

**Upkeep** (`upkeep.py`). A store that only grows outgrows its reader: models add cards and statements and
never take one away (2026-12-19). Each object's idleness is measured in its own rate of use: a card is used
when a session opens it, a statement when a session reads it (a query that returned k nodes counts 1/k for
each); being made is the first use, being kept a use; uses count from the store's first recorded read. With n
uses, a the span from birth to the last use, t the time since and G the grace (7 days),
`λ̂ = (n + 1) / (a + G)` and `s = λ̂ · t`; the object is a candidate when `e^(−s) < ε` (ε = 0.05). One never used
is a candidate after G·ln(1/ε) ≈ 21 days, one used daily never is, s grows with silence alone and a use resets
it. (The rate over the whole life, n / (a + t), caps s at n: a card used twice could never be a candidate.)
Never offered: the server's own cards, the user's statements other than a finished directive (answered, done,
superseded: the user's word, 2026-12-20), a statement a live one rests on, a card another card's step goes to or that
one requires. At most once a day `start` sweeps (in its own transaction, within
five seconds, never stopping `start`): one item per topic in the `upkeep` lane, the card `sys-dispose` with the
topic's twelve idlest, at most twenty items open. `dispose` takes targets out and keeps a copy for 30 days
(`restore` brings one back with the links whose other end is still there), or keeps them with the reason
(required). A topic never gives a disposed statement's short name to another (`names_top`).

**Leavings** (`leavings.py`). The same for the files: what a work makes in the sandbox's `/work` (a clone, a
build, a script run once) outlives the conversation, and nobody after it can tell whose it was; by 2026-12-29 it
held 65 GB, 10 of them anything's only copy. `end` names what stands at the top of `/work` that did not when the conversation began
(over all the sessions it went on in), and the model removes what is done with before it replies. At most once a day
`start` puts what nothing has written in for 7 days into that conversation's queue, behind its own work, with the card
`sys-leavings`: doubled, or made again at will, or a step that is over, goes unasked; the only copy of something is
moved where it belongs. The server itself removes nothing. How much of it is used, by folder, the person sees at
`/sandbox/use` (docs/agents.md §9).

**What a write needed** (`gates.py`). The steps of the procedure whose occasion the server can see —
the card a write's occasion needs (intent, types, correction, evidence …), the topic's reading and frame
before a statement in it, a directive's lookup, settling a lookup, a reading before a verdict on a
document, an absence's search, a finished directive's check line — are not refusals: the write goes
through and each is queued, mandatory, so the next pop takes it first. They were refusals until
2026-12-19; a refusal comes after the work is composed, so the model read to get past it and each refusal
asked for one more read. The queued item holds the same pair (a write, the read it waits for) placed
before the next step instead of after the work. A write refused for what it holds (two statements, a long
text, a missing node, a conflict) is still refused, and queues `sys-refusal`. `RHB_GATES=off` queues none.

**Near statements** (`near.py`). A statement that is added or reworded comes back with the ones to hold it
against, and one mandatory item (kind `near`) that is done only when each of them has its word in the `ack`:
`same`, `contradicts`, `narrows`, `replaces` or `apart`. The word is the link that is made, so a judged pair is
not asked about again until one of the two is reworded. Two that contradict each other (or say the same) and
are both in use are an error of their topics, queued at every `end` until one gives way; so is a statement that
says again what was withdrawn. Near is by shared letters, three at a time (SQLite's trigram index, bm25): the
whole text against every statement of the store, the withdrawn ones too, at most five; and, inside the topic,
each short denial ("…은 없다", "not …") against the statements that speak of what it denies, both ways, at most
three each. Measured on the ledger of 2026-12-28 (5,000 statements): of 45 pairs where one statement had
replaced another, the old one is shown for 32; a write shows 2.4 on average, none for one in five, and takes
80 ms. A contradiction that shares no words is not found, and the judgment itself is the model's.

**Nodes.** A node holds one statement. Its type says what kind (directive, criterion, reading, symbol,
assumption, unknown, result, object, claim, approximation, parked, plan, document), its state where it
stands, `by` whose statement it is (user, entailed(<step>), model), and its evidence how it is known.
`add` refuses a text that holds more than one piece of information or more than 400 characters, and says how
to split it. The pieces (`work_api.statements`) are its paragraphs, its list items or an inline enumeration
((1) … (2) …), three or more clauses joined by semicolons, three or more sentences (a bare acknowledgement
such as "ok" is not counted), or three or more statements joined by dashes, each ending in a finite predicate
(an aside between two dashes is not one); a statement and its qualifier are one piece. The other pieces go in
`parts` of the same `add`: each becomes its own node, linked `on` to the first, so the whole is read back by
following the links. Evidence is a method and a locator, at most 400 characters. A statement is never deleted:
it is closed by its state.

**Basis.** `basis` is the one link a check follows: a node rests on what it names there. The work
package's rules (`kernel/packages/work.py`, Datalog) say what is wrong in a topic (`check`: a node resting
on a withdrawn or proposed node, a user's node resting on the model's, an evidence word without what earns
it …), what is open in it (`obligation`: open directives, live plans, what is to re-judge, a document
behind its topic, a review due) and what a session leaves (`close`: said at `end`, never holding it open).

**Topics.** A topic is an entry node; what belongs to it is what it routes to. `add` routes the new node
from its topic under a short name (E3, H2), and a node may be routed from several topics.
`open_node(<topic>)` shows what is open in it and its check.

**Sessions.** One per conversation, on the whole store. A write that meets another session's later change
of the same node is refused once, with what the node says now (CONFLICT); repeated with that in view, it
goes through. A session not used for 12 hours is over; what it left open is open in the topics.
A conversation ends its session before each reply, and the user may write again: `pop(said=…)`, the call every message begins
with, then opens the next session, says its name and shows what `start` shows (what to do when, signals, abilities,
topics, memos), so the entry commands are in front at every message; so does `start` given a session that is over. Nothing
else takes a session that has ended: its refusal says when it did.

**Conversations.** A conversation is the chain of its sessions (`kernel/sessions.py`): each new session carries
the id of the chain's first one. `pop(said=…)` goes on in the same chain; a new chat that continues earlier work
calls `start(session=<its last session>)`. A conversation goes on only from the chain's last session: a session
already gone on from begins a new conversation, and the answer names the session to name instead. Going on, what
the conversation read counts (a card unless it changed since, a node unless another conversation wrote it since),
its fork of `/work` goes along, and what it handed on to the shared lane comes back to its own lane. A new
conversation begins from nothing.

**Review** (`review.py`). A sample of what is written as the user's is checked by other conversations, like a pull
request: one in three writes of a user's node (`add`, or its text set) opens a case, with a panel of two thesis
seats, two antithesis seats and one expert seat. Cases and unassigned seats wait in a lane of their own (`review`)
that no session draws on. A session that opens is handed up to three seats, mandatory (the `REVIEW` line of
`start`): never of a case its own conversation wrote, never two seats of one case. A seat answers by its ack:
`pass` or `flag`, `clause: <a node or a card>` and `turn: chat:<where the user said it>`; an ack that lacks one
keeps the item, and a seat left undone when its session ends goes back to be handed to another conversation. The
expert's seat opens when the others have answered; its flag marks the node disputed and queues the correction for
the conversation that wrote it. A pass is "nothing found to stop it", never an approval: what the user said is
changed only on their word. Who sits in the expert's seat is the user's choice on the settings page
(docs/agents.md). A reviewer's run that the user set up (a scheduled task) opens with
`start(review_role=thesis|antithesis|expert)`: that role's seats are handed first and the other roles' still fill
its share, so naming a role spares no session its seats; the seats of other roles it leaves go back when it ends.

**Names.** Every command takes a node by its id (or the beginning of one that no other begins with), by `<topic>/<short name>`, or
by its short name where the call has a topic; a topic also by its name (`naming.py`). A name that finds nothing is refused
with what is near it: the topics that have such a short name, the names spelled alike.

**The cards that come with the server.** `src/refhandbook/cards/*.md` is their only source (`cards.py`):
one file a card, loaded as `sys-<name>`, each a situation (`WHEN`), keywords (`KEYS`), what to do at once
(`* `) and numbered steps; a step `IF <condition>: <text> >> sys-<card>` is a branch (`ack(branch=…)`
queues that card). A file over 1,600 characters, with more than 7 steps or a line over 280
characters, or holding more than one topic, is not loaded: it is split. The signal cards (tag `signal`)
are the ones `start` lists, and those tagged `skill` the abilities it lists under CAN: each the first card of
one way of working, whose steps send to the others (`design`: a screen made in seven parts; `fault`, whose parts are
`bisect` and `causes`). A card whose matter comes from elsewhere says so (`SOURCE`), restated in this handbook's words:
`design` is Anthropic's frontend-design skill (Apache License 2.0), divided and reworded. The scripts such a card runs are
given with it: `src/refhandbook/agents/scripts/` (`scripts.toml` declares them), put in every store once as the kernel's
records and brought to what stands there while the user has not changed them. Each is tried on a case whose answer is known
(`tests/refhandbook/test_given_scripts.py`): `screen-check` (a page in a browser), `repo-map` (a repository at a glance),
`table-look` (a table before it is used), `compare-groups` (is a difference real), `grid-order` (what refinement says of a
computed value), `identify-number` (forms a number could have), `mathlib-find` (is the lemma there), `unit-groups`
(the groups without units), `paper-find` (papers by words, and what an identifier really is), `log-shapes` (a log by
the shapes of its lines), `file-twins` (the same content under any name), `same-facts` (what an edit or a translation
lost). What one cannot do in a container (no network, no numpy, no Mathlib) it says; it never says "not found" for it. A card saved through `save_entry` is held to the same idea: one topic, at most
3,200 characters of text and 280 per line. A keyword a user adds to a `sys-` card survives a reload.

**From a store of 0.10.** Opening a store that kept ledgers in tables moves it once (`kernel/graph_only.py`;
docs/kernel.md "Running on a server"): each ledger's topic takes what the ledger held, the tables are
dropped, and the file is backed up to `<db>.pre-graph` first. What the old loop did and this does not:
verdict cells per named configuration and their matrix (existing ones stay readable through `query`; a
claim under a premise set is now a claim node whose basis is that set, card `sys-explore`); a document's
change list and lint (a document is a node with a role and a `synced` mark, card `sys-document`); plan
objects bound to card exits (a plan is a node with a state); export and import of one topic.

### Server

`refhandbook serve` serves the tools over Streamable HTTP at `https://<domain>/mcp`. It is its own
OAuth authorization server, which is what Claude expects of a connector, and it checks no passwords:
the site's sign-in does (portal/sso.py).

1. Claude calls `/mcp` without a token and gets `401` with a pointer to
   `/.well-known/oauth-protected-resource/mcp`, which names this server as the authorization server.
2. Claude registers itself at `/register` (dynamic client registration). Only the redirect URIs in
   `RHB_REDIRECT_ALLOW` are accepted, each compared exactly (a loopback entry `http://localhost:*`
   takes any port): by default claude.ai's and claude.com's callbacks, and loopback for Claude Code.
   Setting the variable (in `handbook.env`, then a restart) **replaces** that list, so it names the
   defaults it keeps as well as the new callback. Every authorization response names this server
   (RFC 9207): `iss`, exactly the metadata's `issuer`, on the code and on every error redirect, and
   the metadata says `authorization_response_iss_parameter_supported`. A client that keys its
   callback on that uses one stable callback: ChatGPT sends
   `https://chatgpt.com/connector_platform_oauth_redirect` to such a server, and to one without it a
   callback with a per-connection id (`https://chatgpt.com/connector/oauth/<id>`), which no exact
   entry can allow.
3. The browser opens `/authorize`, which forwards to `/login`. nginx puts `/login` behind the site
   sign-in (`auth_request`); the sign-in vouches for the user with `X-Auth-Token`, an EdDSA JWT for
   this app's audience valid for a minute, which this server checks with the sign-in's public key
   (portal/tokens.py, the same check every backend of the site uses). Someone not signed in is sent
   to the sign-in page. The page names the requesting client and where it returns to, and asks
   "allow it as <uid>?". The account must resolve through NSS (and be in `RHB_REQUIRE_GROUP`, if
   set). A consent POST from another origin is refused.
4. The server issues a one-time code, bound to the PKCE challenge (S256) and to this server as the
   resource, and `/token` exchanges it for an access token (1 h) and a refresh token. Tokens carry the
   uid as their subject; codes and tokens are stored hashed in `<data>/auth.db`.
5. Every tool call opens the signed-in user's own database. The server's cards are loaded into each
   store.

**Sessions.** A grant starts a token family. Each refresh rotates the refresh token, and first
re-checks that the account still exists and is still in the group. A rotated token presented again
revokes the whole family. The family ends `RHB_SESSION_TTL` (90 days) after the grant, whatever the
refreshes; revoking any of its tokens ends it at once. Clients that never complete a grant are
deleted after a day; a pending request lasts 10 minutes. Calls to `/mcp` whose `Host` is not the
public host are refused. Rate limits on the sign-in and the OAuth endpoints are the site's (nginx).

**Running it.** The handbook is two roles of the site, installed with everything else by
`deploy/install.sh` (docs/site.md): `<name>-handbook` (this server) and `<name>-runner@<when>` (the sandbox
runner, the only unit that creates namespaces; docs/agents.md). Both run as `<name>-handbook` on
`/var/lib/<name>-handbook`. Every setting comes from the site's facts, rendered into the unit: the
site's URL and issuer, the sign-in's key and path, the port, and the audience of the site file's apps
that reach it. `/etc/<name>-handbook/handbook.env` holds local overrides only (`RHB_REQUIRE_GROUP`,
token lifetimes). The server is built on `mcp` 2.x (`MCPServer`); it runs sync tools on worker
threads, so tool calls are serialized, and a refusal is raised as `ToolError` so its text reaches
the model.

**Connect.** In Claude, add `https://<domain>/mcp` as a custom connector and press Connect: the site's
sign-in, then "allow". Claude Code signs in the same way through a loopback redirect.

## Not built yet

- Run state for ordinary cards: recording which steps of an open card are done, so an interrupted
  run resumes at the right step. CAP 676 lists "fail to complete a step after an interruption" as
  a standing error. A plan node says what is to be done next, but not which step of an open card was
  reached.
- Scopes: one store per user today (one database per signed-in user). A project-level handbook shared by a group and layered over each personal one is the
  obvious next shape; the directory's groups could define it.
- Typed attributes on entries and relations beyond `kind`, `tags` and `note`.

## References

- UK CAA, [CAP 676: Guidance on the Design, Presentation and Use of Emergency and Abnormal Checklists](https://www.caa.co.uk/our-work/publications/documents/content/cap-676) (Issue 3, 2006). The CAA notes parts are out of date with respect to EASA regulation; the human-factors guidance used here is not regulatory.
- Model Context Protocol, [Tools specification](https://modelcontextprotocol.io/specification/2025-06-18/server/tools).
- Model Context Protocol, [Knowledge Graph Memory Server](https://github.com/modelcontextprotocol/servers/tree/main/src/memory).
- Further reading, not consulted directly for this prototype: Burian, Barshi and Dismukes (NASA Ames), work on emergency and abnormal checklist design; Degani and Wiener (1990), cockpit checklist human factors.

