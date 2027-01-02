# Autonomous agents

Status: built and tested (P0–P4), with the differences listed under "Where the build differs" at the
end. The sandbox and the workspace it shares with Chat sessions are in `docs/kernel.md`
("Capabilities", "The sandbox workspace"). The agents: `team.py` (runs, agents, notes, packets on the
kernel graph), `crew.py` (the runner's planner and agent loop), `providers.py` (one adapter per wire
format), `keys.py` (sealed per-user keys), `api.py`, `approvals.py` and `containers.py` (the JSON behind the pages /agents/…,
/approvals/… and /sandbox/…), `fs.py` (a container's files by the paths it sees),
`agents_api.py` (the `agent_run` and `agent_keys` tools); tests in `tests/refhandbook/test_agents.py`.

A user who has registered their own API keys (Anthropic, OpenAI, Google, or any server that speaks one
of their formats) asks for a **run**: a goal,
a grant (how many agents, how deep, how much), and a pruning policy. On the remote server, a
**runner** spawns agents for it. Each agent is an LLM loop that may use a **sandbox**, the
user's store, and the other agents. The agents pass knowledge to each other, share it, split work,
and clone themselves. The run ends when the kernel's gates let it close, not when a model says it
is done.

The philosophy is the one the handbook already follows:

| Principle (today) | Here |
|---|---|
| State lives in the store, not in the model's context | An agent is a scope node. Its knowledge is note nodes, its messages are packet nodes, and its transcript is a file the node points to. A killed runner resumes every agent from the store. |
| Gates decide the end (`end` refuses) | `finish` closes the agent's scope, so it runs the `close` rules. A run closes only when its own rules pass. |
| The server decides the actor | Every write that follows from a model's tool call is `model`, which means `proposed`. Grants, slots and tickets are written by `user`, and only from the approval page. |
| Model origin taints | Each note records the agent, provider and model that wrote it. A note is `verified` only by a different agent. |
| Limits are data | The number of agents is the number of slot and ticket nodes the user sealed. A rule, not code, refuses the next spawn. |
| Cards, found by symptom | Agent procedures are `ag-*` cards (lead, worker, verifier, abnormal). An agent stuck on a symptom calls `lookup`. |

## 1. Processes

```
                     internet
                        │  TLS (the site's nginx, or a router in front)
                        ▼
 ┌──────────────────────────────────────────┐      ┌─────────────────────────────────────────────┐
 │ <name>-handbook.service                   │      │ <name>-runner@<when>.service                 │
 │  MCP tools, OAuth, /login                 │      │  scheduler (asyncio), one task per agent     │
 │  + agent_run tool (request/status/cancel) │      │  provider adapters: anthropic|openai|gemini  │
 │  + /agents pages: keys, approve, runs     │      │  context compiler (pruning)                  │
 │  holds the PUBLIC key for API keys only   │      │  holds the PRIVATE key (LoadCredential)      │
 └───────────────┬──────────────────────────┘      │  spawns the sandbox  ─────────────┐          │
                 │                                 └──────────────┬────────────────────│──────────┘
                 │   both open users/<uid>.db (WAL), CAS writes   │                    ▼
                 └──────────► /var/lib/<name>-handbook ◄──────────┘     ┌─────────────────────────┐
                                  users/<uid>.db                        │ sandbox (per tool call)  │
                                  runs/<uid>/<run>/…                    │ userns+mntns+pidns+netns │
                                  agent-keys.db (sealed API keys)       │ Landlock, seccomp, cgroup│
                                                                        │ no network, no keys      │
                                                                        └─────────────────────────┘
```

- **The runner is a separate unit.** The MCP service keeps its current hardening
  (`RestrictNamespaces=yes`, `@system-service`), which a sandbox launcher cannot run under. The
  runner unit is the only one that may create namespaces, the only one that holds decrypted API
  keys, and the only one that speaks to the providers. Its configuration is in §7.
- **The two processes share the store, and a bell.** A run request is a node. The runner finds open
  runs that have a grant and takes a lease on each agent (`attrs.lease = runner id + expiry`,
  written by compare-and-swap). If the runner dies, the lease expires and the next runner resumes
  the agent at its last completed step. What one waits for of the other it is told by a bell (`bell.py`: a datagram
  socket in `<store>.sandbox/bells/`): the runner that something is queued, a call that its job has ended. A bell carries
  nothing and is no promise: whoever hears it reads the store, and both look there every half second or less all the same.
- **Prerequisite: the store becomes multi-process.** `Handbook` opens SQLite in the default rollback
  journal (`store.py:132`). It needs to move to `journal_mode=WAL` and `busy_timeout`, and the
  runner keeps its write transactions short: it never holds one across an LLM call or a sandbox
  exec. The in-process `_CALLS` lock (`server.py:45`) is untouched by the runner, and replacing it
  with a per-store lock (`docs/kernel.md`, Next 2) still helps the MCP side.

## 2. API keys: registered per user

The model never sees a key, the sandbox never holds one, and the internet-facing process cannot
decrypt one.

- **Registration** happens on the page `/agents/keys`, behind the site sign-in as `/login` is
  (nginx `auth_request` vouches for the user with the sign-in's token).

  The page takes a provider, a label and the key. It checks the key once with the provider's
  model-list call (a refused key is not stored; a provider that cannot be reached now stores it as
  `unchecked`), keeps the model list for the run form, encrypts the key, and drops the plaintext.
- **Providers:** `anthropic`, `openai`, `gemini`, and `custom`: a base URL of the user's that speaks
  one of the four wire formats (`keys.FORMATS`): Anthropic Messages, OpenAI Responses, OpenAI Chat
  Completions (vLLM, Ollama, OpenRouter, …) or Gemini generateContent. A custom key may be empty (a
  server without authentication). Its endpoint must be https to a public address unless the
  administrator lists the host (or host:port) in `RHB_AGENT_PRIVATE_ENDPOINTS` (handbook.env, read
  by both units); the page checks this before the model-list call and the runner before every call,
  since a name can resolve elsewhere later.
- **Encryption** is a sealed box made from what `cryptography` already provides (pulled in by
  `pyjwt[crypto]`): an ephemeral X25519 key, then HKDF-SHA256, then AES-256-GCM.
  - The associated data is `uid | provider | label | format | base_url`, so a row moved to another
    user or provider fails to decrypt, and so does a custom key whose endpoint was rewritten (it
    cannot be redirected to another server by whoever can write the table).
  - The installer makes the pair once in `/etc/<name>-handbook/` (`python -m
    refhandbook.agents.keys gen <dir>`). The web process has only `agent-keys.pub`.
  - The runner receives the private key through systemd `LoadCredential=`. The root file is
    `/etc/<name>-handbook/agent-keys` (0400), and no other unit can read the credential.
- **Storage:** an `api_keys` table in `<data>/agent-keys.db` holding uid, provider, label, format,
  base URL, ephemeral public key, nonce, ciphertext, a fingerprint (`sk-ant…abcd`), the model list,
  created, last_used, and status (`ok`, `unchecked`, `rejected` once a provider refuses it).
- **Use:** the runner decrypts a key per call and keeps it only in local variables. Any exception
  text is scrubbed of the key before it reaches a log, a note or the model.
- **Revocation:** a key can be deleted on the page. An agent whose key is gone or refused moves to
  its next route (§6, "Routing"), or ends with the reason when none is left. The MCP tool
  `agent_keys` lists only providers, labels, formats, endpoints and fingerprints.

## 3. The kernel package `agents`

Like `kernel/packages/work.py`, this package is vocabulary and rules, with no Python logic
about agents.

### Types

| type | kind | what it is |
|---|---|---|
| `run` | scope | One goal. It may sit inside another scope, detached from the session that asked for it, so the session can close while the run goes on. |
| `agent` | scope | One LLM loop. Children are `contains`-attached to their parent agent. The root agent is attached to the run. |
| `grant` | node | The user's approval of a run: providers and models allowed, budgets, pruning defaults, `max_depth`. Written by `user` only. |
| `slot` | node | One unit of concurrency, reusable. Written by `user` only. |
| `ticket` | node | One spawn, consumed for good. Written by `user` only. |
| `note` | node | A unit of knowledge. States: `proposed`, `verified`, `disputed` (all live), and `retired`, `superseded` (finished). |
| `packet` | node | A message: who sent it, to whom, a digest, and the notes it carries. States: `sent`, `read`. |
| `artifact` | node | A file published from a workspace: path and sha256. |
| `transcript` | node | Points at `transcripts/<agent>.jsonl`: provider, model, bytes, tokens, and the parent prefix for a clone (§4). |
| `governed_by` | edge | run → grant |
| `occupies` | edge, kernel authority | agent → slot |
| `consumes` | edge, kernel authority | agent → ticket |
| `spawned` | edge | parent agent → child, `attrs.mode = fresh \| split \| clone` |
| `holds` | edge | agent → note: its working set, `attrs.pin` |
| `posted` | edge | note → run: shared on the run's board |
| `carries`, `to` | edge | packet → note, packet → agent |
| `derived_from` | edge | note → note, artifact |

`occupies` and `consumes` have kernel authority. A model cannot write them, so it cannot pick its
own slot.

### Limits as rows: slots and tickets

The rule language has no aggregates (`kernel/rules.py`), so "at most N live agents" cannot be a
count. Instead, the user seals N slot nodes and M ticket nodes with the grant. Opening an agent
scope claims one of each inside the same transaction, and the `pre` rules check the claim:

```
ag_pre_no_slot(A)    :- node(Self, agent, _), A = Self, not ag_has_slot(Self).
ag_has_slot(X)       :- edge(X, occupies, _).
ag_pre_slot_busy(S, B) :- edge(Self, occupies, S), edge(B, occupies, S), B != Self, node(B, agent, open).
ag_pre_ticket_used(T, B) :- edge(Self, consumes, T), edge(B, consumes, T), B != Self.
ag_pre_forged(S)     :- edge(Self, occupies, S), author(S, A), A != user.
ag_pre_foreign(S)    :- edge(Self, occupies, S), attr(S, run, R1), attr(Self, run, R2), R1 != R2.
ag_pre_too_deep(D, M) :- attr(Self, depth, D), attr(Self, run, R), edge(R, governed_by, G),
                         author(G, user), attr(G, max_depth, M), D > M.
```

- **Slots** bound concurrency. A closed agent no longer holds its slot, because
  `ag_pre_slot_busy` reads only open holders.
- **Tickets** bound the total number of spawns, because `ag_pre_ticket_used` reads holders in any
  state.
- **Forgery is impossible**, because `author(S, user)` must hold.
- **A flow's own** (§6, "Flows"): what a flow opens by itself is sealed beside the user's numbers, marked `of: flow`:
  one slot for its conductor, and a ticket for the conductor and for each time each block may run
  (`flows.own_tickets`). Nothing an agent spawns can take one (`Team.free_slot`, `free_tickets`), so
  `max_spawns` is the helpers' number and a loop never runs out of blocks because of them. The grant keeps
  the numbers as the user set them, so a run started again gets the same.

**Budgets are the exception.** Summing tokens and cost needs aggregation, so v1 enforces them in
the runner against the grant's numbers, which are still data. The usage counters are written
by the runner as `kernel`. If the kernel's rule language later gains `count`/`sum`, budgets move
into rules too.

### Close rules

- `agent` (Self = the agent):
  - a packet from one of its children is still `sent` (the parent has not read a child's
    result) → block;
  - no exit packet → block;
  - an open child that is neither carried nor detached is already blocked by the kernel.
- `run`:
  - the root agent is not closed → block;
  - no exit packet addressed to `user` → block;
  - a note `verified` by its own author (`attr(N, by, A), attr(N, verified_by, A)`) → block, as a
    check rule on every scope within the run.

### The review panel's expert: a model only by the user's choice

The review panel (src/refhandbook/review.py) seats other conversations; its expert's seat is a chat seat unless the
user chose otherwise on the settings page (the connector lends that section to the site's settings, docs/frame.md §1.9):
a model on one of their own keys, with a cost limit they type (0: only counted). The choice is the node
`setting:review-expert` (type `setting`, written by `user` from `PUT /agents/api/v1/review`, never by a tool: `set`
refuses what is not a statement). Like a schedule it is the user's approval given ahead: when the expert's seat opens,
one agent runs on that route, at most a few turns and that cost, its goal the case (the node, what it rests on, the
four verdicts). Its answer is judged as an ack is; an answer without its pointers, a run that ends without one, or a
key deleted since puts the seat back as a chat seat. A custom key on the site's own inference server costs the user
nothing; a free tier's provider may train on what is sent, which the settings say.

## 4. Knowledge: transfer, share, split, clone

Knowledge moves **by reference**. A note exists once in the graph. Transferring it adds edges,
not text, and each receiver renders it to text under its own pruning level (§5). Notes are deduped
by content hash.

| operation | tool | what happens in the graph | cost |
|---|---|---|---|
| **share** | `note(…, post=true)` / `post(id)` | `posted` edge to the run. Every agent's `recall` sees it. | O(1) |
| **transfer** | `send(to, text, refs, handoff)` | `packet` → `to` agent, plus `carries` → notes. The receiver is woken. | O(refs) |
| **split** | `spawn(mode="split", parts=[{goal, give}], join="all"\|"race")` | One child per part. Each `holds` only the notes it was given and starts from a fresh transcript. | O(parts) |
| **clone** | `spawn(mode="clone", n, variants)` | Each child copies the parent's `holds` edges and starts from the parent's transcript prefix (below). | O(n), cached prefix |
| **fresh** | `spawn(mode="fresh", role, goal, give)` | A new agent, given only what is passed to it. | O(refs) |
| **join** | `wait(ids, any\|all)` | The parent sleeps without making LLM calls until child exit packets arrive. | 0 tokens while waiting |
| **verify** | `verify(note, verdict, evidence)` | `proposed` → `verified`/`disputed`. The verifier must be another agent. | |

- **Join modes:**
  - `all`: the parent resumes when every child has exited.
  - `race`: the first child whose exit passes its close rules wins, and the runner cancels the
    siblings. Each cancelled sibling writes a short digest packet first, so its findings are not
    lost.
  - A verifier agent comparing clone exits gives a vote.
- **Clone and providers:**
  - A clone **within one provider** copies the transcript by reference (`transcript.attrs.parent
    = <agent>@<offset>`), so the clone's first call shares the parent's prompt prefix. Anthropic
    serves that prefix from the cache marked with `cache_control`, and OpenAI and Gemini cache
    long prefixes on their own.
  - A clone **across providers** cannot reuse the transcript, because reasoning items, thinking
    blocks and thought signatures are provider-specific. It falls back to a digest (§5), as
    `transfer` does.
- **Handoff level** (`handoff=` on send, spawn, and the exit packet):
  - `refs`: note ids only; the receiver opens what it needs;
  - `digest`: a structured digest note (goal, done, open, decisions, refs);
  - `full`: the whole transcript, within the same provider only.

## 5. Pruning: chosen per run, overridable per agent

Pruning applies in three places. Each has its own level, and the user picks the defaults in the
grant. A spawn may override them for its child; whatever the level, the budget bounds the cost.

**(a) Context: what one LLM call sees.** The context compiler builds each call in a fixed order,
so the prefix stays stable for the provider's cache:

```
[system: ag-role card · tool schemas] [run brief · grant summary] [pinned notes, by id] [last digest] [transcript tail]
```

| level | transcript tail | when it compacts |
|---|---|---|
| `full` | everything | only when the window is nearly full (forced digest) |
| `trim` (default) | old tool outputs are replaced by a stub (`[output elided: spill/s41.txt, 3.2 KB, sha…]`) that `read` can recover. Model text is kept. | at the same forced point |
| `digest` | after N steps or T tokens, the agent writes a digest note (by card `ag-x-digest`) and its tail restarts from it | every checkpoint |
| `minimal` | only the last step. Everything else is fetched through `recall` / `open` on demand. | every step |

Compaction happens **only at checkpoints**, never a little on every call, so the cached prefix
survives between checkpoints.

**(b) Handoff:** `refs`, `digest` or `full`, as described in §4.

**(c) Retention: what remains in the store after the run closes.**

| level | kept as live notes | the rest |
|---|---|---|
| `all` | every note | |
| `verified` (default) | verified and pinned notes, and the exit packets | → `retired` (still searchable with `recall(include_retired)`) |
| `exits` | the exit packets and the notes they carry | → `retired` |
| `purge` | the exit packets only | deleted, and the workspace is removed |

Transcripts and spill files follow retention: kept under `all`, and removed under `exits` and
`purge`.

## 6. The runner loop

Each agent is one asyncio task:

```
loop:
  lease(agent)                                  # CAS on attrs.lease; lost lease → stop
  if waiting and no new packet: sleep until woken (no LLM call)
  ctx  = compile(agent, pruning)                # §5
  resp = adapter[provider].step(ctx, tools)     # one model turn
  append transcript; usage += resp.usage         # one short write transaction
  for call in resp.tool_calls:
      result = dispatch(call)                   # sandbox | knowledge | team tools
      spill large output to runs/…/spill/, return head + tail + path
  if budget low:   inject card ag-x-budget (digest, finish)
  if one turn is left: say so; that turn offers finish alone (and a chat's reply), and a turn with
                   no call is taken as finish 'partial' with the text it wrote (Ctx.closing)
  if no progress for K steps: inject ag-x-stuck
  if finish() succeeded (close rules passed): free slot, wake parent, end
```

- **Tools offered to an agent:**
  - sandbox: `sh(cmd, timeout)`, `read(path, range)`, `write(path, text)`, `ls(path)`, and
    `publish(path)` (creates an artifact and copies it into `shared/`);
  - knowledge: `note`, `recall`, `open`, `pin`, `retire`, `verify`, and `lookup` / `open_entry`
    for handbook cards;
  - team: `spawn`, `send`, `wait`, `cancel` (its own descendants only), `checkpoint`, `finish`.
- **Scheduling:**
  - at most one model call in flight per agent;
  - per-provider concurrency limits, with backoff on 429 and 529 responses;
  - agents waiting on `wait` cost nothing;
  - a spawn while no slot is free does not fail. It records a `queued` spawn request, which
    still consumes a ticket, and the scheduler opens it when a slot frees;
  - when every agent at work is in `wait` and none of what they wait for can start (it is queued, and they hold
    all the slots), the last request is dropped, and its asker's `wait` returns saying to do that part itself
    (`Crew._unjam`);
  - a run whose planning fails holds no other run up: the reason stands on the run (`stuck`, on its page and in
    `agent_run status`) until it plans again.
- **Efficiency guidance** in the `ag-lead` card:
  - spawn for independent, context-heavy subtasks;
  - give children `refs`, not transcripts;
  - prefer cheaper models for workers where the choice is the agent's (the brief lists each model with its price);
  - use `race` only while slots are idle.
- **Provider adapters** are plain `httpx` against the three REST APIs (Anthropic Messages, OpenAI
  Responses, Gemini `generateContent`), with no SDKs; `httpx` is already present through `mcp`.
  - Each adapter maps one neutral shape (messages, tool schemas, tool calls, tool results, usage)
    onto its API.
  - The provider-native turn is stored verbatim in the transcript, so the reasoning state is passed
    back exactly as the API requires.
  - How hard an agent thinks (`team.effort_of`): its own level (a flow's block sets its agent's, and a
    team block that of the agents it hands work to, `helper_effort`, which theirs inherit), else its
    route's, else the run's. The model never sets one: a spawn has no such parameter.
  - An `effort` is a level of one scale (`providers.EFFORT_SCALE`: none < minimal < low <
    medium < high < xhigh < max), put where each wire format takes it: Anthropic
    `output_config.effort`, OpenAI Responses `reasoning.effort`, Chat Completions
    `reasoning_effort`, Gemini `generationConfig.thinkingConfig.thinkingLevel`. Which levels a
    model takes is the model's own and is not listed: a 400 that names the field marks the level
    refused by that model, and the call goes again with the nearest level not refused (the lower
    first at the same distance), or without the field once every level is refused. The adapter
    keeps what each model refused; the agent's `effort` (in the tree) is the level last sent, and
    `asked` the one set for it: the page shows both where they differ (xhigh → high).
  - Each adapter reads its provider's model list (`catalog`) for what it says of each model, kept
    with the key: Anthropic lists the effort levels a model takes (they are sent as listed, so no
    400 is needed to find them), Gemini whether it thinks at all (one that does not gets no level),
    OpenAI nothing. Gemini's levels are read from the API's own description (the values its discovery
    document names for the field, found along `effort_path`): which of them one model takes is not said
    there. Where nothing is said, the 400 above finds the levels, and the runner keeps them with the key
    (`refused`), so the next agent starts from them.
  - **What a model refuses of a request, by one rule** (2027-01-02, agent-providers U14 · local-inference U63):
    every field a request carries that a model may refuse is one row of `Adapter.fields` (`providers.Field`: its
    place, how the provider's errors name it, its rank, and what is done — left out; the next level, for effort;
    the named items of a list, for Gemini's safety; another name, for Chat Completions' `max_tokens` →
    `max_completion_tokens`). One reader, `Adapter._yielded`, holds a 400 against the fields sent: of those it names,
    the lowest rank yields — a level down (0), top_p (1), temperature (2), being shown the thinking (3), the adapter's
    own (4–5: safety, fallbacks, include, stream_options), the output's bound (6), the tools (7) — and stays so for
    that model (`left_out`, `refused`). What was refused is kept with the key (`refuses` beside `refused`, while the
    provider says the same of the model), so the next agent asks as the model takes from its first call. Gemini's
    image models (Nano Banana) refuse `maxOutputTokens` and function calling: they are asked without them, and a model
    that takes no tools says so (`Step.no_tools`): its text, and the pictures it made (`Step.pictures`, kept as the
    run's files `drawn/`, named on the agent as `files` — path under /work, name, type, size — as a chat's turn names the files attached to it), is its answer — a chat's reply — and it finishes there. The
    runner knows it from then on: its brief has no steps to call, and no handbook session is opened for it.
  - A key's model list is read again by the runner, the one process that can open the key, when it is
    older than `keys.RELIST` (a day): new models and levels come in without the key being registered again.
  - A `fake` adapter replays scripted turns for tests.
- **Prices and budget** (agents/costs.py): each call's tokens, counted once by kind
  (`Adapter.billable`), are priced at the model's price: the one its provider's list gives
  (OpenRouter), else the LiteLLM catalog's (`RHB_AGENT_PRICES`: a URL or a file, fetched by the runner
  once a day; empty turns it off), with its tiers by prompt size. The run's usage keeps the cost
  (`usd_micro`) and the calls no price counted (`unpriced`). The grant's `max_cost` (USD; 0 only
  counts) stops the run once it is spent, as `max_tokens` does with tokens. Gemini's thinking is not
  set from either limit: the approval form and the run page say that it cannot be limited, and
  that a route with no price is not counted by a cost limit.
- **Crash safety:** a step is committed after the model's turn and after each tool result. A
  resumed agent re-sends its compiled context, and tool calls are not replayed.

### Routing

The grant's `routes` are the routing policy: an ordered list of `{key: "provider/label", model,
roles}`, roles among `lead`, `worker`, `verifier` (at least one route serves the lead, which starts
the run). An agent starts on the first route for its role; `spawn(model=…)` picks the first route
for the child's role that runs that model, so a lead can put workers on a cheaper model the grant
offers. In a flow the routes only list what may be used: which agent runs on which is each block's to
say ("Flows"), never the order of the list.

A call is retried with backoff on 408/409/429/5xx/529 and network errors (honouring `retry-after`).
When it keeps failing, or the provider refuses the key (401/403: the key is marked `rejected`), or
the key is gone, or a custom endpoint is refused, the agent moves to its next route for the role.
On the same wire format it keeps its transcript; on another one it starts a new segment from its
brief and notes, since reasoning state is provider-specific. With no route left it is cancelled with
the reason, which its parent (or the user) reads. Error text is scrubbed of the key before it goes
anywhere. Model calls per key are limited to four in flight.

On the Claude API, requests to the models that take it carry the server-side refusal fallback
(`fallbacks: "default"`), dropped for a model or account that refuses it.

### Flows

Every preset, and every run started from the pages, is a flow drawn on the pages (`/agents/presets`,
`agents/flows.py`); one block is the simple case.
A block is one agent: a title, one of the user's keys, a model on it, and a command (what it is
told to do). An arrow is a next action with a name ("고쳐", "통과"; unnamed, it is named for the
block it leads to); it leads to another block, or to the end of the run (`to`: ""). One block is the
start (the first, unless another is marked). A plain block's agent works alone: it has no `spawn`.

**Who starts whom.** Blocks do not call each other: the conductor opens them one after another, along the
arrows. Only a team block's agent spawns, and what it spawns are its helpers (role worker or verifier), on
the block's own key and model, or on the ones the block names for them (`helper_key`, `helper_model`), or,
with `helper_model` "*", on any model of the flow its agent names (its own when it names none). A helper
that spawns gives its own the same. A `spawn` naming another model than the block allows is refused with
the reason.

```
conductor (calls no model)
├─ Leader            block, alone         the block's model
├─ Worker            block, team          the block's model
│   ├─ worker        helper               the block's helper model (nothing said: the block's)
│   └─ verifier      helper               the same
├─ Reviewer          block, alone         the block's model
└─ Leader #2         the same block, come round again
```

The run's root agent is then the crew's conductor, which calls no model. It opens the start block;
when a block's agent finishes, it follows the arrow the agent chose, `finish(next=<name>)`. With one
arrow out there is nothing to choose; with several, finish is refused until the agent names one of
them (its brief lists them; a plain-text answer that names exactly one counts); with none, or along an
arrow to the end, the flow ends there. The next block's goal is its command, then the previous block's result text, and it
holds the notes that result carried. Arrows may lead back (a review that sends a draft back): a
block runs at most `max_visits` times (default 3), and the flow stops when one would run once more.
A failed block stops the flow unless its agent chose an arrow (a "실패" arrow is a choice too).

A flow may be drawn with no end: every block that can be reached has an arrow out, and none leads to the
end (`flows.endless`; the editor says so). It would go round to `max_visits` whatever its agents found, so
a block it has come round to again is offered the end beside its arrows (`flows.ways`: `finish(next="끝")`),
and told to choose it when the goal is met and another round would find nothing to do. Never on the first
round, and never in a flow that draws its own end.

**How a run ends.** Every way it stops leaves a result and, where it was not the drawn end, the reason
(`flow_end`, `error`):

| what happens | the run | its branches |
|---|---|---|
| a block with no arrow finishes, or an arrow to the end is taken | done | merged |
| a block would run more than `max_visits` times, or names no arrow it has | done, result `partial`, the reason | merged |
| a block's agent uses up its model turns without finishing, even in its last | done, result `partial` (what it last wrote), the reason | merged |
| a block cannot be opened (a refusal other than "no slot just now") | the same | merged |
| a block's agent fails | failed, the reason | left on `run/<hex>` |
| the run's tokens or cost are used up; the user cancels | cancelled | left on `run/<hex>` |

An agent at its turn limit that did not finish in its last turn (the one that offers finish alone) is ended with what it
last wrote, as `partial` — a chat's block that replied, with its reply, as `done` — and cancelled only where finishing is
refused (2027-01-02, agent-providers U15 T18: run:2d64514d failed at its last block with 13.75 USD spent and the blocks
before it lost from its result). A flow ends at such a block: no block after it spends more. A run cancelled, or ended
failed, stops its sandbox commands still queued or running (`crew._stop_jobs`, T20): none goes on to its bound unread.

"No slot just now" is the one refusal the conductor waits on: the block before is still giving its place
back.

The result is the last block's text after the path taken; the conductor keeps the path
(`flow_path`: step, agent, the arrow taken) and why it stopped (`flow_end`). The run's routing is
the blocks' keys and models, so a flow needs no route table; the grant is raised to what it needs
(a block at once, and a helper beside it where one is a team; as many levels), and the conductor's place and
the blocks' tickets come on top of it (§3, "Limits as rows"). A flow is kept in a preset
(`flow`), with an optional input (the goal), so it runs now or on a schedule as any preset does.

A goal with a routing table (a preset or a run from before flows, or a run Claude asked for with
routes) reads as a flow of one team block on the route that leads, its helpers on the workers' route
(`flows.from_grant`): presets are
migrated so when the store is opened, and a run's `recipe` (to start it again) is always a flow.
Claude asking for a run from a preset (`agent_run(preset=...)`) gets the preset's flow; its approval
shows the blocks and sets only the limits. `{date}`/`{time}` fill in the input and the commands.

**A block in a RefHandbook session** (2026-12-30, local-inference U44). A block may say `handbook`: `true`, or
`{session, said}` (`flows._handbook`). Its agent then works in the user's RefHandbook as a conversation of theirs does:

| when | what the runner does (agents/crew.py) |
|---|---|
| the agent's first brief | opens a session as `start` does (`work_api.opened`): going on from the run's last session, else the block's `session` (an earlier conversation's last, which is over), with `said` (the user's words) for its intake. It takes none of the other conversations' review seats (U40). The brief carries the server's orders (`instructions.py`, the text a conversation is given) and what start showed |
| each step | the agent has the handbook's tools beside its own: pop, ack, push, add, set, link, unlink, carry, refs, open_node, tree, query, entry_node, ref, unref, tag, bookmark, memo — the server's functions, run on the run's store (`graphs.within`) under the crew's lock, with the session filled in when the agent leaves it out. Not start, end or delete_node |
| the agent ends (finished, failed, cancelled) | ends the session (`hb_ended` on the agent): what it pushed and did not do goes to the shared lane, as at any conversation's end |

The agent keeps the session (`hb_session`) and the run the last one (`session`, on the run's page and in
`GET runs/{run}`), so the next run can go on from it: the site's chat does so turn by turn (docs/inference.md §6).
The flow editor does not draw the field yet; a preset saved there keeps none.

**A chat's block** (2026-12-30, local-inference U48 · U49 · U50 · U51). Two more fields of a block, both the site's chat's
(docs/inference.md §6); the flow editor draws neither yet.

| field | what follows (agents/crew.py, providers.py) |
|---|---|
| `reply: {every, thinking, reply_by}` (or `true`: `{every: 0, thinking: false, reply_by: 0}`) | the agent (attribute `chat`, the two) has the tool `reply(text)`: the text is the chat's answer, shown the moment it is called (`reply` on the agent), and the work left (the handbook's) goes on after it; `finish` with no text hands the reply in. Every turn of it is streamed (Options.live: server-sent events, `http.Client.stream`): what it has written so far — its text, or what it has written of reply's `text`, read out of the arguments as they come — is kept on the agent as `live`, at most every `every` seconds (0: at each piece), and the names of the step's calls as `doing`. With `thinking` its provider is asked to show its thinking (Options.think: Claude `thinking: {type: adaptive, display: summarized}`, OpenAI `reasoning.summary: auto`, Gemini `thinkingConfig.includeThoughts`; an OpenAI-compatible server sends its `reasoning_content` or `reasoning` unasked), and what it shows — a summary, as the provider writes it — is kept as `thinking`, the steps' one after another; a model that refuses the ask (a 400 that names the field) is not asked again. A stream that does not read as its provider's is asked again whole. `GET runs/{run}`'s tree gives the four on the block, and `files`, the files of its answer (the pictures its model made) in the shape a chat's turn has its attachments in, so the chat shows them as it shows the person's (local-inference T112: until 2027-01-02 they were kept as `drawn`, paths, and not given, so none showed; site-frame C27). An agent kept before names them as `drawn`: they are read in the same shape. The caller says both numbers (the chat: its app's `[values]`); the runner has none of its own |
| `safety: {category: threshold}` | Gemini's safety filters (providers.GEMINI_SAFETY: the categories and thresholds as its API names them, in the agents' options as `safety.gemini`; a category not set keeps the model's default, Off from Gemini 2.5 on). The block's agent and every helper under it are asked with them (Options.safety, Crew._safety); a category the model refuses (a 400 naming it) is left out for that model from then on. Another provider has none, and is sent none |
| `image: {aspect_ratio, image_size}` | What the pictures its model makes are (providers.GEMINI_IMAGE, in the agents' options as `image.gemini`: Gemini's `generationConfig.imageConfig` `aspectRatio` and `imageSize`, as its API names their values; local-inference T117, 2027-01-02). One not set is the model's default (1K). The block's agent and every helper under it are asked with them, as with `safety`; a model that refuses them (a text model, a size it has not) is sent the rest and is not sent them again (`Adapter._yielded`). A provider other than Gemini is sent none |
| `sampling: {temperature, top_p, max_output}` | How the block's model samples (the site's chat: its settings, docs/inference.md): `temperature` 0–2, `top_p` 0–1, `max_output` a whole number of tokens (unset: providers.Options' 16000); one not set is the provider's own. Sent under each provider's names (Adapter.sampling_paths: Gemini's `generationConfig.temperature`/`topP`). The block's agent and every helper under it are asked with them (Crew._nearest); a field the model refuses (a 400 naming it: Claude's newer models take temperature or top_p, not both, and with thinking on only temperature 1; OpenAI's reasoning models neither) is left out for that model from then on, and where both are named top_p goes |
| `pictures: [path, …]` | up to MAX_PICTURES (8: the runner's bound on one block, as MAX_STEPS is on a flow) files of the workspace (`/work/…`) shown to the agent as pictures with its first brief: png, jpg, gif, webp, PICTURE_BYTES (3.75 MB: 5 MB as base64, Claude's bound) each at most. What cannot be shown is said in the brief |

A chat's block is briefed in the order it works (2027-01-02, local-inference U65; `crew._chat_brief`): its steps first —
reply with the answer, then the open session's item in hand (the runner called start: neither start nor end), then
finish — then the app's words for the turn (the block's command), the conversation (the run's goal), its sandbox, and last
what it may look up: the orders every conversation gets (instructions.py) and what start showed, with the item in hand.
Before, the conversation came first and the orders' first words told it to call start, which it has not got.

An agent's `sh` waits on its command for the `wait` it gives, else for its grant's `sh_wait` (2027-01-02, local-inference
T104 · U69, agent-providers T19): the person's value, on the approval page (`team.DEFAULT_GRANT` says what the form starts
with, 300 s) and, for a chat's run, the chat's `[values]` `wait` (60 s) or the conversation's own; 0 is the command's own
bound. Never past that bound. A command still running then goes on beside the work, and `sh` hands back its job:
`sh(job=…)` waits on it again and reads it (a job of the same run only). A chat's turn was held once for the whole of dev's
36000 s by one Lean build, with no answer shown.
A chat's block whose `reply.reply_by` names a turn (the chat's `[values]` `reply_by`, or the conversation's; 0, the default:
never) and has not called reply by it is told with every result after it to reply now with what it has — the answer, or
what it found so far and what it is still doing (U66: 42 turns of reading, no answer).

The runner has no turn or wait of its own beside these (U69: a limit of the runner's own, 4 turns to answer, stood over
the 128 the person gave), and it ends no block's work of its own accord (T115). Once a chat's block has replied, the turn
is answered and the block goes on with its work — the handbook's, and what the person asked to be done, which the queue
carries — to its finish or its turns. The conversation's next turn may be sent meanwhile: its block goes on in the same
session (start's "resumed"), beside the block before, and neither ends it under the other — the one that ends first leaves
it open (`hb_ended` "left open: …"), the last ends it (`crew._end_handbook`; T109: the first ended it under the second).
From b81ebaf to this change the runner instead ended the block before and closed its session: the task it held
(local-inference T115, a Lean proof asked for) was left leased to a closed session, the work not done.

Any agent's `read`, `write` and `ls` reach /work alone (a relative path is under its run's directory): another absolute
path is refused with where it is — a folder of the user's that the run's policy mounts is in its shell (`sh`), anything
else is not in its sandbox — rather than read as runs/<id>/<path>; its brief names every mount of its policy, read-only
ones too (2026-12-31, local-inference U54, T86). Any agent's `read` of a picture file shows it the picture rather than its
bytes (the call's result says so). A
picture goes where the provider takes one: Claude an image block, inside the tool_result for a call's; Gemini an
inlineData part after the function responses; OpenAI (both formats) a user message after the tool outputs. The
pictures stay in the agent's transcript as the provider took them.

## 7. The sandbox: Linux primitives only

The sandbox needs no Docker, bubblewrap or gVisor: only the kernel, libc (through `ctypes`) and
the Python stdlib. The launcher is `python -I -m refhandbook.agents.sandbox SPEC.json`, one process for each tool
call. It is stateless. Files persist in the agent's workspace, and processes do not outlive the
call.

**It is kept loaded** (`launcher.py`). An interpreter that starts and reads the code anew costs some 70 ms a command, more
than all of the sandbox. So the runner starts one process that has read it, and that forks for each command; the fork is
the command's launcher, and does all of the sequence below as a fresh one would. A command cannot tell which started it
(`tests/refhandbook/test_launcher.py` compares what it sees). It is not the runner that forks: that one has threads, and
the keys in its memory. The kept process has one thread, is started by exec, reads the path of a spec and three
descriptors (stdout, stderr, and one to say the exit code on, which no command inherits), and ends with the runner. No
command begins before the runner has answered its launcher, so one that was given up is not run twice. Where it cannot be
had, each command is started by a fresh interpreter, and the runner's log says so.

```
runs/<uid>/<run>/
  work/<agent>/      the agent's RW tree, mounted at /work
  shared/            published artifacts, RO for every agent of the run, at /shared
  spill/             full tool outputs (the runner's; not mounted)
  transcripts/       (the runner's; not mounted)
```

Launch sequence (the child process, before `execve`):

1. **cgroup v2.** The runner unit has `Delegate=yes`, so it owns a subtree. The launcher creates
   `…/runs/<run>/<agent>/<call>`, sets `memory.max`, `memory.swap.max=0`, `pids.max` and
   `cpu.max`, and moves itself in. On timeout the runner writes `cgroup.kill`, which takes the
   whole tree. Without delegation, `setrlimit` stands in (`RLIMIT_AS`, `NPROC`, `CPU`, `FSIZE`,
   `NOFILE`), and `sandbox-check` says so.
2. **Namespaces.** `os.unshare(CLONE_NEWUSER | NEWNS | NEWPID | NEWNET | NEWIPC | NEWUTS |
   NEWCGROUP)` (Python ≥ 3.12), then the uid/gid maps (`agent` 1000 ↔ the service uid,
   `setgroups=deny`), then a fork, so the child is pid 1 of its namespace. The new network
   namespace has only a downed `lo`: **no network**.
3. **Filesystem.** A tmpfs root, with mounts made through `ctypes` `mount(2)`:
   - read-only binds of `/usr`, the `/lib*` symlinks, `/bin`, `/etc/ld.so.cache`, `/etc/ssl` and
     `/etc/alternatives`;
   - a synthesized `/etc/passwd` and `/etc/group`;
   - `/work` RW, and `/shared` RO;
   - tmpfs `/tmp` (with `size=`), a fresh `/proc`, and a minimal `/dev` (`null`, `zero`,
     `urandom`, `tty` bind-mounted).

   Then `pivot_root(2)`, unmount the old root, and remount `/` read-only. A tool directory
   (`RHB_SANDBOX_TOOLS`, prepared by root) can be mounted RO at `/opt/tools`.
4. **Landlock** (ABI ≥ 1; ABI 4+ adds TCP rules), applied as defence in depth over the mount
   namespace: write only under `/work` and `/tmp`, read-and-execute on the RO mounts, nothing
   else. The ruleset is made through `ctypes` `syscall(444–446)`.
5. **seccomp.** `PR_SET_NO_NEW_PRIVS`, then a classic-BPF deny list assembled in Python and loaded
   with `prctl(PR_SET_SECCOMP)`. It denies:
   - mounting and namespace syscalls: `mount`, `umount2`, `pivot_root`, `unshare`, `setns`, and
     namespace flags on `clone`/`clone3`;
   - `ptrace`, `process_vm_*`, `bpf`, `perf_event_open`, `userfaultfd`, `io_uring_*`;
   - `keyctl`, `add_key`, `request_key`, `kexec_*`, `*_module`, `reboot`, `swapon`/`swapoff`,
     `acct`, `quotactl`, `open_by_handle_at`.

   It also kills on a foreign architecture.
6. **Exec** with a clean environment (`PATH`, `HOME=/work`, `LANG`; nothing inherited), a
   timeout, and stdout and stderr capped. The full output goes to `spill/`.

- **Disk:** without root, there are no filesystem quotas. `RLIMIT_FSIZE` bounds a single file, and
  the runner checks the workspace size after each call (refusing further writes past the
  grant's `disk_mb`).
- **Cloning a workspace:** `cp -a --reflink=auto`. That is instant on OpenZFS 2.2+ block cloning,
  btrfs and XFS, and a plain copy elsewhere, counted against `disk_mb`. An overlay over a parent
  that keeps writing would be undefined, so clones snapshot.

`refhandbook sandbox-check` reports each capability and the fallback it will use:

- unprivileged userns (and, if the host forbids them through Ubuntu's
  `kernel.apparmor_restrict_unprivileged_userns=1`, the sysctl that lifts it);
- the Landlock ABI;
- seccomp;
- cgroup delegation and its controllers;
- whether the file cache is kept: where the kernel has counted `drop_caches` time and again, what a command reads comes from the
  disk after every pause (WSL does so by default when idle). On this site's disks the same 250 files took 6.1 s, and 0.01 s
  when they were still in memory. Limits of input and output are not among what a policy has: the cgroup's `io` does not
  reach a ZFS dataset, whose reads and writes are made by ZFS's own threads;
- reflink.

On this development machine (WSL 6.18, Python 3.14.7), userns works, the Landlock ABI is 7, and
cgroup v2 offers `cpuset cpu io memory pids`.

### Images (agents/images.py)

What is above describes a sandbox on the host's userland (`base host`): `/usr` borrowed read-only, a view of the
commands a policy names, layers over `/usr/local`, `/opt` and `/etc`. A policy that names an `image` gets a container
instead, from the same launcher and the same kernel primitives:

| | on the host's userland | on an image |
|---|---|---|
| the root | the host's `/usr`, overlays at three places | one overlay: the run's upper · the scaffold · the layers · the image |
| what runs | the commands the policy names (or all) | what the image and its layers hold |
| writes | `/work`, `/tmp` | those; with `exec_work` the whole root, thrown away with the run |
| network | none, the egress relay, or the host's (`network`) | its own namespace with loopback; out by the relay only |
| `/proc`, `/dev` | Landlock gives no write to `/proc` | the parts of `/proc` containers do not write are read-only, those they do not read are hidden; terminals of its own (`/dev/pts`) |

- **The scaffold** is what the launcher adds: the directories it mounts on, the sandbox's name, and the user `agent`. It
  is a layer of its own between the image's and the run's, so none of it is among what a layer build keeps.
- **One id.** The sandbox maps one id, the runner's, so every file of an image is its user's: `images import` gives the
  tree to whoever runs it, whatever the archive says. A package that gives a file to another user than root therefore
  does not install inside (`dpkg`: "error setting ownership … Invalid argument"); it is put in the image when that is made,
  or comes from a source that does not chown (conda, pip, npm, a build into `/opt`).
- **An archive** is a root filesystem's tar, or an OCI or `docker save` image archive (its layers applied in order, its
  blobs checked against their digests, the manifest for this machine picked from an index). An image never changes
  under its name: a newer one comes in under another, and the policies move to it as the user decides.

Making one of the host's own release, on the host (debootstrap needs root; the archive goes to the handbook's user):

```
sudo debootstrap --variant=minbase --include=ca-certificates,python3,git,curl,wget,jq,unzip,file,patch,procps,bc,xz-utils,bzip2 \
     "$(. /etc/os-release; echo "$VERSION_CODENAME")" /var/tmp/image
sudo tar -C /var/tmp/image -c . | sudo -u <handbook user> <code>/.venv/bin/refhandbook images import NAME - --data-dir /var/lib/<name>-handbook
```

Then a container on it (`/sandbox`, or `refhandbook policy NAME --image sys:NAME`) that reaches where the units are fetched
from, and the units built in it: a layer stands on the base it was built on and on no other. From the first image on,
nothing new stands on the host's userland; what does keeps the builds it pins until it is moved.

**Units.** What an image lacks is not added to it but kept beside it, one folder a function (`layerstore/layers/<name>.v<N>/tree`):
a compiler, a Lean toolchain, a Python stack. A container picks them by name and build, in no order. That holds because two
that would hide something of one another are refused together (`LayerStore.clash`: one path, held differently, neither built
over the other); when one is meant to change another, it is built over it (`parents`), comes with it, and lies above it. What a
system writes of itself while it works is no part of a unit (`images.TRACES`: `/var/log`, `/var/cache`, `/tmp`, apt's lists): it is
never compared, and what of it nobody reads again is not kept. And a unit is one, whichever store it is reached in: a user's that
was given to everyone and the server's of it are the same (`LayerStore.given`), and a stack holds it once. A
unit that keeps to `/opt/<name>` and puts its commands on the `PATH` through its `env` never clashes. So a chain of commits is a
special case (each needs the one before), and merging two is not needed: what would have to be merged is built again.

**What everyone gets.** A person who opens the handbook for the first time has two containers that work, with nothing
to choose (`Workspace.follow`): `dev`, where a line of the shell, a script or a unit that names none runs, and `default`,
the same without a way out, which a new container starts from and is measured against. Both are the kernel's until
their owner changes them, and until then they follow the server:

| | what they are given | the administrator's say |
|---|---|---|
| image | the server's newest one that units are built on | `refhandbook images import` |
| units | every unit of the server's | `refhandbook layers share [NAME …] --from USER`, or "모두에게 주기" on a unit's page; back with `layers remove NAME` |
| ways out (`dev`) | where packages, sources and models come from (`GIVEN_EGRESS`); not `web`, any host at all | `RHB_SANDBOX_EGRESS="pypi npm …"`, `none` for none |
| limits | an hour, 4 GB, two CPUs, 20 GB of `/work`, two at once (`GIVEN_LIMITS`) | `RHB_SANDBOX_LIMITS="memory_mb=8192 …"` |
| the machine | those limits hold one run, and runs go at once: all of them together stand on half of the machine's processors and take no more (`cores.SHARE`), and hold no more than 0.8 of its memory | `RHB_SANDBOX_CPUS=12` (a number of processors), `all` for every one |
| running what is built | yes | `RHB_SANDBOX_DEV_EXEC=0` |
| folders of theirs | none: that is theirs to give, on `/sandbox` | `RHB_SANDBOX_MOUNTS` says where they may pick from |

A unit is built once, by whoever needs it first, and given to everyone as it is: `share` links its files into the
server's store with what it stands on, under the maker's name and build number, so nothing is built or copied again
and the maker's own may go. Any order does, and what does not go keeps none of the others back. A bundled recipe
(`layers build`) never takes the place of a unit a user gave. One that holds a path of another of the server's differently is refused; should two such meet
anyway, the older is given and the log names the other. What cannot be read of the settings is said in the log and left as
it was: a slip there takes nobody's container away.

### Runner unit (deploy/templates/runner.service)

It differs from the handbook's unit (deploy/templates/handbook.service) in these lines:

```
ExecStart=<code>/.venv/bin/refhandbook runner --data-dir /var/lib/<name>-handbook
LoadCredential=agent-keys:/etc/<name>-handbook/agent-keys
Delegate=yes                                   # cgroup subtree for per-job limits
RestrictNamespaces=user mnt pid net ipc uts cgroup
SystemCallFilter=@system-service @mount @sandbox unshare pivot_root sethostname   # the launcher's, before its own seccomp
SystemCallErrorNumber=EPERM
RestrictAddressFamilies=AF_UNIX AF_NETLINK AF_INET AF_INET6
StateDirectory=<name>-handbook                 # the handbook's data; no ProtectKernelTunables: it blocks the sandbox's /proc
```

The unit uses kernel primitives and systemd only: no LSM profile, so it runs the same on WSL2 and on
distributions without AppArmor.

### Branches (agents/branches.py)

A person's folder holds many git repositories and folders that are none, and a run changes few of them. So a run takes
only the repositories it changes: an agent names them (its tool `branch`), each goes on a branch of the run's own, and
the branch is merged when the run ends done — the person's checkout changes only then, and runs side by side work on
branches side by side. The rest is read where it stands.

| what an agent sees in a read-write mount | before it is named to `branch` | after |
|---|---|---|
| a git repository | the person's checkout, read-only | a worktree on `run/<hex>`, to write, for every agent of the run; the person's checkout beside it at `/git/<slug>.tree`, read-only |
| a repository with no commit yet | the same, read-only | written in place: there is nothing to branch from |
| one in which git makes no worktree | the same, read-only | read-only still, and told why |
| a folder that is no repository | written in place | the same: there is no branch to take, and the answer says so |

- **Which repositories.** The mount itself when it holds a `.git` directory; otherwise the directories under it, down to
  `RHB_RUN_BRANCH_DEPTH` levels (2), that hold one — not descending into a repository, a hidden directory or a symbolic
  link. They are looked for before the run's first command, by reading directories: no git runs and nothing is made. One
  that lies deeper is found when it is named (until then it is written in place). A mount that is part of a repository
  (its `.git` above the mount) is not branched, nor a repository whose `.git` is a file (a submodule, another worktree).
- **Taking one.** `branch(repos=[...])` takes any path in a repository. It gets a worktree on `run/<hex>`
  (`RHB_RUN_BRANCH`), made from its HEAD at that moment.
  Every run's worktree stands at the same path for its agents, and git refuses a second one at a path that is
  registered, so it is made at a place of the run's own (`/git/<slug>@<hex>`) and registered at the path the agents see:
  a run begun beside another, or after one that was never finished, gets its own. The worktree is the runner's
  (`agents/<hex>/branches/<n>-<slug>`); an agent's command sees it bound over the repository's place in the mount, and the
  repository's git directory at `/git/<slug>` (where the worktree's `.git` points), so git works as in any worktree. It
  holds what git tracks: untracked and ignored files (node_modules, .venv, data) are read from `/git/<slug>.tree`.
- **How an agent knows.** Its brief says which folders it may write and what `branch` is for, and lists what the run has
  taken. A command that finds a repository read-only is answered with the call that takes it. The tool is offered only
  where the policy mounts a folder to write and offers `sh` and `git`. The person's own commands see the mount as it is.
- **No branch, no writing.** What a run has not taken, or cannot (`closed`), is bound read-only over the mount
  (`Spec.binds_over`), so the person's checkout is changed by a merge and by nothing else, and nothing is left behind in a
  repository the run did not name.
- **At the run's end** the crew hands the run to the runner, outside the store's lock: each worktree's changes are
  committed on the branch (an agent may also commit there itself); a run that ended done has its branch merged into the
  branch the repository has checked out (fast-forward when it can be). A merge that conflicts, or that would overwrite
  changes the person has not committed, is undone (`git merge --abort`) and the branch is left for them; a run that ended
  cancelled or failed keeps its work on the branch and merges nothing; a branch that gained nothing is deleted. The
  worktrees and their registrations are removed after successful finalization. If finalization fails before Git
  confirms the work is on the run branch, the worktree and its registration are preserved and the run reports
  its location for recovery. The run keeps what became of each repository (`branches` on the run:
  merged · kept · unchanged · closed · empty · failed · lost, the number of files, the branch it was merged into, what
  git said). Its page ("고친 저장소") says it in words, for the repositories the run changed or could not: where it was
  merged, or why it was not and how to merge it; the rest are a count.
- **Every git command on a repository runs in the sandbox**, under the run's policy (its `sh` and `git`, its layers and
  limits, no network, only the binds it needs): an agent can write a repository's config, attributes and hooks, and none
  of that may run outside the sandbox (hooks are also turned off, `core.hooksPath=/dev/null`). The runner itself only
  finds the repositories (reading directories, following no link), makes and removes its own directories, removes a
  worktree's registration by opening each directory without following links, and reads what the sandboxed git printed.
  Each bind carries the (device, inode) its source had when it was looked at, so a `.git` swapped for a link is refused.
  A policy without `sh` and `git` gives no branches: the run works in place, and its page says why.

## 8. Threat model

| threat | answer |
|---|---|
| Model-written code tries to escape | userns with no privileges on the host, pivot_root, Landlock, seccomp, cgroup. Nothing in the sandbox runs as the service uid outside the namespace. |
| A key leaks through the sandbox | Keys are never in the sandbox: not in env, not in files, and the namespace has no network. The runner's memory is not reachable from the sandbox, a separate pid namespace. |
| A key leaks through the web process | It holds only the public key. |
| Prompt injection raises authority | A model writes `proposed` only. It cannot write grants, slots or tickets, or the `occupies`/`consumes` edges. |
| Cross-user access | A store and a run directory per uid. The runner opens a run's store by the uid in the run's path, and the launcher binds only that run's tree. |
| An agent plants git config or hooks in a repository | Git runs on a repository only inside the sandbox (branches), with hooks off; the runner never runs git on a repository an agent could write. |
| Runaway cost | Budget in the grant, enforced by the runner before every call, plus tickets. `ag-x-budget` forces wrap-up at 90 %; the last turn offers finish alone, so a run out of turns hands in what it has (`partial`) instead of being cancelled with nothing. |
| Runaway resources | cgroup limits per call, `cgroup.kill` on timeout, `disk_mb`. |
| Data goes to a provider | Only to the providers the user registered and allowed in the grant. |

## 9. Surfaces

- **MCP** (for the user's interactive Claude):
  - `agent_run(action=request|status|tree|log|result|cancel, …)`. `request` creates the run with
    the model's suggestion (limits, a model per role) and returns the approval URL. Nothing runs
    before approval.
  - `agent_keys()`: the registered keys, without key material.
- **Pages** (behind the site sign-in; `apps/refhandbook/src/agents.ts`, `approvals.ts`, `sandbox.ts`):
  - `/agents/keys`: register (with the provider's model list as the check) and delete keys;
  - `/agents/runs`: the runs, and a new run (goal and grant, approved as it is made);
  - `/approvals/runs/<id>`: a requested run's grant form (routes, limits, pruning, sandbox policy, effort) prefilled
    from the suggestion, approve or reject;
  - `/approvals` shows what waits for the person, with the questions a model put to them (lane `wait`) and a box for the answer.
    It is also on the page of today and in a cell of the main page (`apps/refhandbook/src/waiting.ts`, docs/today.md).
    `GET /agents/api/v1/waiting` → `{acts, grants, rules, runs, asks}` reads it; `POST /approvals/api/v1/asks {ids, answer}`
    answers several or, with no answer, puts them away. An answer goes to the conversation that asked while that is open, else
    to the user's lane (`workqueue.answer`).
  - `/agents/runs/<id>`: the grant, the live tree with usage (in a flow: the blocks in the order they ran, by title
    and which time round, and under a team block its helpers by role; the conductor is not shown), each with when it worked
    and what it handed in (its first line; `GET runs/<id>/handed/<p>` the whole), the shared notes in the order they were
    written (the latest fifty), the result, the run's branches
    (§7 "Branches": each repository it took merged, left on the branch with what git said, or unchanged), and cancel.
    Every write is `user`, with the header and origin check of the site's APIs.
  - `/agents/presets`: presets (a goal and a grant, checked as a grant when saved; 지금 실행; edit;
    delete) and their schedules (cron, five fields or @daily/@weekly…, the server's time; on, off,
    delete). A schedule is the user's approval given ahead of time: when due, the runner opens the
    run and writes its grant as the user. It skips a firing while the previous run it started is
    still going, and after a stop fires once, not once per missed time. `{date}`, `{time}`,
    `{datetime}` in a goal become the run's time. (`agents/presets.py`, `agents/cron.py`)
  - `/agents/files`: the workspace (`/work`) — the user's only way to the sandbox's files — a folder's
    entries or a file's text, and each entry's menu (⋯, the right-click, Shift+F10): download (a folder as a
    zip, streamed as it is packed), rename or move (to a folder/name path; nothing is overwritten, a folder
    is not moved into itself), delete (a folder with what it holds); and a new folder. Every name is
    resolved on descriptors with no symlink followed (`Workspace.kind/mkdir/move/open_file/zip_dir`): a
    symlink is moved or deleted as itself, never downloaded through, and left out of a zip. Files come in
    from the person's computer (the head's 올리기, a folder's menu, or dropped from the desktop) in pieces, by the
    site's one upload protocol (docs/files.md §2): the parts gather in `<store>.sandbox/uploads/`, which the
    sandbox does not see, and the last piece renames the whole into `/work` (`Workspace.place`), never over a name;
    an uploaded file has no execute bit. The page is the site's one file view (docs/files.md §1).
    (`agents/api.py` `files*`)
  - The disk against its limit stands on top of `/sandbox`, `/sandbox/jobs`, `/sandbox/use` and the file view (docs/files.md §1),
    known at once: the last measure, or the one the last run left (`disk`, written with it). From 80% it is a warning, and the
    model is told with every command's result (`DISK:`, cap_api) while something can still be removed.
  - `/sandbox/use`: how much of the sandbox is used (`agents/usage.py`). `/work` by folder with when anything in it last changed, each folder opened in turn; the runs of this moment with the
    processors and the memory they take (read from their cgroups, `inactive_file` left out: what was read and may go is not
    what a run needs); each container's runs of the last 7 days; what the images and the units' builds take. A folder is
    walked by a process of its own (`agents/walk.py`) beside the page, which shows the last measure until the new one is
    there. A run's processor time and the most memory it held are written with it when it ends (`cpu_s`, `memory`).
  - The model sees presets with `agent_run(action="presets")` and asks for a run from one with
    `agent_run(action="request", preset=…)`: prefilled for the user's approval, never started.
- **A Lean file for a page of the site** (`agents/prove.py`): `POST /agents/api/v1/lean {text}` → `{report}`. An app
  that holds a statement and its proof as one Lean file (the equations' 묻기) has it checked in the person's own
  development container, by the Lean a layer of it brings (`/opt/<layer>/LEAN_BIN`, `LEAN_PATH`). A Lean file runs what
  it says, so the job is set *apart*: its own empty `/work`, none of the folders the container mounts, no way out
  (`apart` on a job, `Runner._spec`). The report says which file was checked (its sha256) and how Lean ended, then
  every line that refuses: an error, or a proof left open (`sorry`). A run that Lean did not finish is an error of the
  request, never a report; after 150 s it is cancelled (504).
- **CLI:** `refhandbook runner` (jobs and runs), `refhandbook sandbox-check`; `python -m refhandbook.agents.keys gen <dir>` makes the X25519 pair
  (the installer, once).

## 10. Build order

| phase | content | tests | state |
|---|---|---|---|
| P0 | `sandbox.py` (launcher, Landlock, seccomp, cgroup, rlimit fallback), `sandbox-check` | escape attempts: write outside `/work`, network, `mount`, `ptrace`, fork bomb, memory hog, timeout kill | built |
| P1 | Store in WAL, multi-process CAS; the `agents` package (types, slot, ticket, close rules) | every gate fires; forged slot; slot reuse; depth | built |
| P2 | Provider adapters plus `fake`; context compiler with the four pruning levels | golden contexts per level; cache-stable prefix | built (no golden-context tests) |
| P3 | Runner: leases, scheduler, tools, spawn/split/clone/race/wait, budgets, resume after a kill | scripted multi-agent runs on `fake` | built |
| P4 | Key sealing, `/agents` pages, `agent_run` / `agent_keys` tools, `ag-*` cards | page flows as in `test_remote.py` | built, without `ag-*` cards |
| P5 | Deploy: runner unit, `install.sh` key pair, nginx routes | `sandbox-check` on the server | built |

### Where the build differs

- **Role procedures** are the crew's system prompts (`crew.COMMON`, `crew.ROLE_TEXT`), not `ag-*`
  cards. Agents can still `lookup` and `open_entry` handbook cards.
- **Join modes:** `wait(ids, all|any)` and `cancel(id)`. There is no `race` mode that cancels the
  losers by itself: a parent waits for `any`, then cancels the rest.
- **Handoff levels** are recorded on agents and packets; every handoff is by note ids (`refs`).
  `digest` and `full` handoffs are not compiled differently yet.
- **Workspaces:** agents work in `/work/runs/<run>/` of the user's one workspace, shared by the run,
  under the grant's sandbox policy (its limits, cgroups and disk check apply per command); there is
  no per-agent tree and no reflink clone of it.
- **Context levels:** `trim` uses the provider's context editing (Anthropic) or elides old tool
  output (OpenAI, Gemini, Chat Completions); `digest` asks for a checkpoint every 12 turns and
  restarts the segment from it; `minimal` restarts every turn from the brief and a text rendering of
  the last step.

## Open choices

- **Whose uid runs the sandbox.** The sandbox runs as the service uid, mapped to `agent` inside a
  user namespace; it needs no root. The user's own data reaches it through the offered mount
  directories, which root stages as idmapped binds (user ↔ service uid; `docs/kernel.md`,
  "Mounts"), so files keep their owner. Running the sandbox itself as the user's POSIX uid would
  need a root helper per run (`systemd-run --uid`), and is left for later.
- **Network inside the sandbox.** None in v1. An allowlist (package indexes, git hosts) would need
  a proxy outside the namespace, reached through a socket bound into it.
- **Budget unit.** Tokens per provider is exact. USD needs a price table to maintain.
