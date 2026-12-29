# The scope-graph kernel

Status (0.11): the graph is the store. What is known is written to it directly (`work_api`: `add`, `set`,
`link`) and judged by the rules of the installed packages; there is no second store behind it. The cards
are the one thing still kept beside it (`store.py`): the graph holds their image, redrawn when one changes.

## Running on a server

Opening a store brings it to the current schema, once, and records the schema in `k_meta`:

| step | what it does |
|---|---|
| schema 3 | graph only (`kernel/graph_only.py`). A store of schema 2 kept every statement in ledger tables (`rl_*`) with the graph as their image. The image is first checked against the tables (every row; where the two differ the table stands, since 0.10 wrote the tables first: a node that differs takes its row's text, a row with no node is drawn from the table, and so are the rows of a quarantined ledger; what cannot be drawn is logged as `migration v3: …` and is in the backup. Nothing the store holds stops the move). Then each ledger's topic (the entry node that routed to it, else a new one) takes the ledger's name, question and map and a `ref` to everything the ledger contained, labelled with its short name there; `dep` edges become `basis`; the ledgers' session nodes, pending hits and write claims are deleted and open sessions closed; the research package's rules are deleted, and a rule of the store that named one of them or applied to a ledger is retired and logged; the tables are dropped. The store is copied to `users/<uid>.db.pre-graph` first. |
| older stores | a store below schema 2 that still has ledger tables is not touched and gets no graph: every call that needs one is refused with that reason (refhandbook 0.10, the last version that reads the tables, brings it to schema 2). The server and the other stores go on. |
| packages | every open compares the installed package rules with the code's: a rule still as installed (its last writer is the kernel) is replaced; a rule the user changed in any field or retired is kept, and if the package changed it too the conflict is logged (`package conflict`). |
| cards | the cards that come with the server are loaded when their files changed (`cards.py`); the cards of the research pages (`rs-*`) are removed. |
| newer schema | a store whose schema is newer than the code is not touched and gets no graph: every call that needs one is refused with that reason (upgrade the server). |
| a move that fails | for a reason nobody foresaw: it is undone whole, the store stays at schema 2 and is opened for reading (queries, cards, the sandbox work); a write to its graph is refused with the reason. The next start of the server tries again. |
| a stage that fails | every stage of opening runs by itself: one that fails is undone, logged, shown by `start` (`STORE: opening skipped …`) and skipped; the others run. Opening a store never raises. |
| old vocabulary | a type the research package left in a store is deleted when no node and no link has it, and kept under the package name `legacy` when one does; a store moved before this existed is swept at open. |

Before the switch, `refhandbook --db users/<uid>.db migrate-check` runs all of this on a copy and says what
it did (what was moved, each topic's check errors afterwards, the rules retired) or why the store would not be moved;
the store itself is only read. To undo the migration, stop the service, install 0.10, and put
`users/<uid>.db.pre-graph` back in place.

## Reviewing the rules

The rules are data, so they are reviewed like data (card `sys-review`):

- **When.** `w_o_review` lists REVIEW in a topic once 7 sessions have worked in it since its last review
  (`open_node(<topic>)`); `set(<topic>, "reviewed", <finding>)` records one. The threshold is the rule's
  text, so revising the rule retunes it.
- **Proposals.** A rule change is a rule capability record (below):
  `cap(kind="rule", action="add"|"update", name=<id>, spec=…)`. A rule the model writes has authority
  `proposed`: it runs at once on every topic of the store, its findings shown as warnings, and it never
  blocks. The write prints its trial findings on every topic, so overconstraint shows before adoption.
- **Adoption.** Only the user's channel approves (`/agents`, or `refhandbook proposals` and
  `refhandbook approve rule <id> --seen <approval>` on the server). The rules a proposal replaces
  are recorded as data beside it (`replaces`), never read from the model's prose, and the approval
  hash covers the proposal and each rule it retires: anything changed since the user looked is
  refused. `refhandbook reject <id>` retires a proposal for good (the model cannot propose that id
  again). A sealed rule may not rest on a proposed one.
- **Cost.** Every evaluation is bounded: a proposed rule gets 1 s per evaluation, and one that
  exceeds it is refused at proposal or retired by the kernel when it meets a large topic; the
  sealed rules of a phase together get 30 s, past which the call fails instead of hanging.

## Sessions

A session (`kernel/sessions.py`, table `k_sessions`) is one participant's span of work on a scope:
a chat session per user message, an agent session per delegated run. Its token is stable for the
whole session. Sessions run side by side: a write names the objects it changes and is refused
(CONFLICT) only if another session changed one of them concurrently (that session is still open,
or wrote after this one opened) and this one has not read it since (`k_writes`; `k_seen` holds
what each session was shown, and only that: a view acks the rows it prints). A session closes over what it opened (the
pending hits it raised, the K it runs, the document plans it committed); a chat session also answers
for the user's directives and the continuation. A session is resumed by its token, or by its
label (the client's conversation id, passed by the prompt hook), never by another participant.

## Capabilities

Everything added to what the system does is a capability record (`kernel/capabilities.py`): a
script, a sandbox policy, a layer, a rule, a card, an alias. One tool family, `cap`, for every kind.

- **Records and versions.** `cap:<kind>:<name>` is a node with its owner (the author), the version in
  force, and a TTL; `k_cap_versions` holds every version, immutable (spec as JSON, a body for scripts
  and layers, author, note). `update` writes a new version; `restore` brings back an old one as a
  new version; history is never rewritten.
- **Widening** is measured against what is in force: the record's own version, or for a new policy
  the user's default as it stands (none: everything widens). The kernel seeds its own records (the
  default policy, the old-tool aliases) once per store; one the user removed stays removed.
- **States.** proposed → active → deprecated (still works, warns, names what replaces it) → retired
  (out of force, history kept) → purged after 90 days. A proposal nobody approves expires after the
  kind's grace.
- **Who.** The owner changes a record; the model changes only its own, and never in a way it could
  not change what the record governs (a rule the user approved is the user's to change or retire,
  whoever's record it is). Edits are deltas on what is in force: the user's edit supersedes a
  waiting version, never carries it. A retired record comes back only through `restore`, checked
  like a new grant; a version the user rejected cannot be proposed again. A version the model writes
  that widens a grant (each kind says what widens: a policy's commands, network, ports, limits,
  layers, mounts; a layer built with the network) waits for the user's approval on `/approvals` (or
  `refhandbook cap approve <kind> <name> --version N`), with the version in force kept meanwhile.
  Everything else is in force at once.
- **TTL.** When `review_after` passes, the sweep (at most once a minute: on the cap tools, and in
  the runner loop) runs the kind's check on the version in force: a pass renews the TTL, a failure
  deprecates the record with the reason and counts a review signal (`cap:signals`). The kernel's own
  records repair themselves where the kind knows how (the default policy drops a command the host
  no longer has). A script's check can run its own self-test as a job.
- **Kinds** are registered by packages: `rule`, `alias`, `card` (`kernel/capkinds.py`); `policy`,
  `script`, `layer` (`agents/capkinds.py`). A kind validates a spec, says what widens, applies a
  version (writes what the rest of the system reads: the policy and script nodes the runner reads,
  the kernel rule, the handbook card) and checks it.
- **Old tool names** (`sandbox_*`) are kernel-owned alias records,
  deprecated from the start: they work with a warning and stop when the alias retires (30 days).

## The sandbox workspace

One sandbox per user, shared by Chat sessions and agents (`agents/workspace.py`). Policies, scripts and
layers are capability records (`cap`); what is done with them is one shell and one filesystem:

| tool | what it is | what is strict | what is not |
|---|---|---|---|
| `shell` | a command line in a container | the container: what it holds, mounts and reaches | the line: nothing is declared, no record is made |
| `files` | read · write · upload · download, by the paths the container sees (`agents/fs.py`) | only `/work` and the mounts, written only where the container may, no link followed, an upload in order and as its checksum says | relative paths, missing folders, writing over a file |
| `job` | what a command or a script came to | | |
| `run` | a script kept under a name | its form: declared inputs and outputs, a condition judged by the server | |

- **Policy** — the sandbox itself, a container: the image it stands on, the units it stacks, what it may
  reach (egress), the limits, and mounts of the user's own data. The kernel installs `default` and `dev`
  on the server's image. The user grants on the site (`/sandbox`) or with `refhandbook policy <name> …`
  on the server; the model may propose one. On a server without an image, and in the policies from
  before it had one, a policy borrows the host's userland (`image: host`) and names the commands it
  shows of it (its `/usr/bin` holds only those; `["*"]` shows every command of the host and its layers)
  and the host's network and ports. Once there is an image nothing new stands on the host, and a policy
  that was moved does not go back; a container's record holds none of those three fields
  (`capkinds.HOST_FIELDS`).
- **Mounts** — `{source, target, rw}`. A user picks a directory of theirs by its path
  (`/data/moon/workspace /mnt/ws rw` in the policy form). The administrator says only where users
  may pick from, `RHB_SANDBOX_MOUNTS`: comma-separated `FROM[=NAME][:ro]` (`{user}`, `{uid}` name
  the user; NAME a short way to write a source, NAME/sub/path; `:ro` never read-write; with `{group}`
  in a FROM, a root for each group the user is in — a project's storage, `<projects_root>/{group}=project`,
  a source then `project/<group>/sub/path`); unset, `/home/{user}`. Root (`<name>-mounts.service`, `agents/mounts.py`) reads every user's policies and
  mounts each picked directory as an idmapped bind (the user's files read as the service's, writes
  stay the user's), when a policy is saved (`<name>-mounts.path`) and every minute: if it lies,
  symlinks resolved, inside a FROM of theirs and belongs to them — under a group's root, to the
  group, and then every id is mapped with the user and the group changed places with the service's
  (docs/projects.md). What it refused, and why, the
  policy form shows beside each mount. Read-only unless `rw`; a read-write mount is noexec like
  every writable mount.
- **Layer** — a unit of function (기능 단위 on the site) a policy stacks on its base: a build script run as root inside a sandbox of a
  policy the model already holds (that policy's commands, network, ports, limits and timeout: a
  build is never a wider sandbox), whose changes become a read-only tree
  (`<db>.sandbox/layerstore/`): on the host's userland those under `/usr/local`, `/opt` and `/etc`,
  on an image any. It stands on the base its policy had when the version was written (`image` in its
  spec, set by the kernel), and only a policy on the same base stacks it. Built as a job. A policy pins each layer to a build
  (`name@N`): what the user approved is that build, and a newer one reaches the policy only through
  a new policy version (a widening). Units are picked in no order: two that hold one path differently
  (`images.clashes`) are refused together unless one was built over the other (its `parents`, which come
  along and lie beneath it), so nothing hides anything unsaid. A policy resolves its commands from its layers first: a file
  the layer itself holds, every symlink resolved inside the layer (a link out of it resolves to
  nothing); it may execute beneath `/usr/local` and `/opt`.
- **Egress** — the only way out. A sandbox has a network namespace of its own with loopback only;
  a policy's `egress` profiles (capability kind `egress`: named hosts and ports; the kernel seeds
  `pypi`, `npm`, `crates`, `github`, `huggingface`, `arxiv`, `python-tools`, `nodejs`, `rustup`, and
  `web`: any public host by name)
  make the runner open one unix socket per job (`agents/egress.py`), bound at `/run/egress`. A relay
  inside listens on `127.0.0.1:3128` and the job's environment names it as the HTTP(S) proxy, so
  pip, uv, npm, cargo, git and curl work unchanged; Landlock lets the command connect to that port
  only, and the relay itself runs with no capabilities, no file access and no TCP of its own. The
  supervisor speaks HTTP CONNECT and nothing else (TLS stays end to end), admits a profile's host
  and port, resolves the host itself and refuses any address that is not public or carries a
  non-public IPv4 address (NAT64, 6to4, Teredo, mapped), and requires the tunnel to open with a
  TLS ClientHello whose server name is that same host (on a shared CDN address another name would
  reach another site; an encrypted ClientHello is refused). Every job is bounded (32 tunnels at
  once, 512 in all, bytes, idle time, lookups, a ring of its latest 200 requests), so none can
  starve another or the process the supervisor lives in. Adding a profile to a policy, or a host to a profile, is a widening. A
  policy on the host's userland may still grant the host's whole network (`network`), port-limited by
  Landlock; one on an image may not.
- **Image** — a policy's `image` (`sys:<name>`, the administrator's: `refhandbook images import`; unset
  or `host`: the host's userland) makes its sandbox a container: the whole root is the image's, every
  command it holds can run (`commands` is `*`), its network is its own and reaches out by egress only.
  With `exec_work` the whole root is the run's to write, and goes with the run. Choosing one, another,
  or going back to the host's userland is a widening (docs/agents.md "Images").
- **The server's layers** — `refhandbook layers build` (the administrator's terminal, with the
  host's network once) builds the bundled recipes (`agents/recipes/`: `python` = uv and a
  uv-managed CPython, `python-sci`, `node`, `rust`) into `<data dir>/layers`, shared read-only by
  every user as `sys:<name>@N`, each with the environment a sandbox stacking it needs (layer
  `env`: `UV_CACHE_DIR`, `CARGO_HOME`, `PATH` with the `/work` directories last, …). A build
  reaches out as a sandbox does, through the supervisor to its recipe's profiles only, and every
  download is checked against its publisher's checksum list. Rebuilding a layer rebuilds what
  stands on it; an old build stays while any store pins it or a running job stacks it. The kernel
  seeds a `dev` and a `default` policy per store, which follow what the server gives everyone while
  the kernel still owns them; a user's edit stops that. On an image: the server's newest layers, the
  usual package hosts, room to build ([agents.md](agents.md), "What everyone gets"). On the host's
  userland `dev` grants only what the administrator named: the server's layers (with every command),
  the egress profiles in `RHB_SANDBOX_EGRESS`, and `exec_work` with `RHB_SANDBOX_DEV_EXEC=1`. A layer's `env` may not set what makes
  programs load or run something else (`LD_*`, `BASH_ENV`, `PYTHONSTARTUP`, `NODE_OPTIONS`, proxies,
  certificate paths, …). An interpreter a layer keeps under `/opt` is linked into the command
  view, so it finds its own prefix.
- **exec_work** — a policy grant: `/work` and the job's own `/tmp` without noexec, so what is
  built there (a native extension in a virtual environment, a cargo build, a build helper written
  to `$TMPDIR`) runs. A widening: the user turns it on in the policy form on `/agents` (or
  `refhandbook policy <name> --exec-work on`); the model proposes a policy of its own with it. A job
  refused with "Permission denied" under a policy without it says so (a HINT line in its result).
- **Script** — a body that fills a form (`agents/forms.py`, since 2026-12-20): the model adds, revises,
  deprecates and removes one with no approval; `requires` names the commands it needs, checked at every
  write and review. A user's script cannot be overwritten by the model. A script without a form runs
  whatever its policy allows, so a version of one the model writes is a widening and waits for the user
  (`RHB_FORMS=off` lifts it). Scripts had become a general executor: a named record for every calculation,
  its result whatever it printed. The ones made before forms were moved into forms once per store (the
  forms upgrade, at the workspace's first opening; the body unchanged, a new version by the kernel): one
  that reads nothing of the user's and takes no arguments is a calculation — a `test` when it prints PASS
  and FAIL marks (counted, condition `failed == 0 and passed > 0`), else `inspect` — and keeps its output
  as the file `log`; any other is `edit` with what it could reach before, declared (the workspace as its
  /work, each mount of its policy where it stood, its arguments as the text input `args`). The user's
  scripts are left as they are. A later session is told what moved, and to narrow each edit script.
- **Form** — what a script may be, the user's (kind `form`: a version the model writes waits for the
  user): the input types it may declare (file, dir, text), the output types (number, integer, bool,
  text, file), whether a pass condition is fixed when the script is registered, and the policies it may
  run under. Seeded: `test` (a condition over measured values), `inspect` (a named reading or
  calculation, no verdict) and `edit` (a named change: the folders it may change are declared, `dir_rw`). A script of a form declares
  `inputs` ({name: type} or {name: {type, at, from}}: `at` where the run sees it, default
  `/work/in/<name>`, so a folder may stand where the body has always read it, as /Vault, and a `dir_rw`
  at /work is the run's /work itself; `from` what it is when the run names none: a path of the workspace
  or one under a mount of the script's policy, changeable only where the mount is), `outputs` {name:
  type}, `condition` (over the value outputs: comparisons, arithmetic, and/or/not, abs/min/max, read and
  never executed), and how its standard streams and arguments count: `stdout` (the file output its
  standard output is kept as), `counts` ({integer output: pattern}, the matching lines of its standard
  output), `args_from` (the text input whose words are its arguments). Its run sees only what it
  declared: its own /work (the job's, gone with it), each input where it stands (read-only unless
  `dir_rw`; a text as a file), no other mount of the policy. It writes `/work/out/values.json` and `/work/out/<name>[.ext]`; the
  runner reads them with no link followed, checks each against its type, judges the condition (the
  verdict is the server's, and goes into the status of the plan that awaits the job), keeps files as
  blobs, and drops the rest: its standard output always, its standard error unless it failed. What is
  run once and not kept is a line of `shell` (until 2026-12-26 it was a form of its own, `compute`).
- **Job** — one command line, or one run of one script version, queued by `shell` or `run`. The tool waits up to 50 s and
  otherwise returns the job's promise at once, so long computations run while the conversation goes
  on; while it waits it releases the server's call lock. The graph keeps the promise: given a session
  and a topic, a plan in that topic awaits the job (`awaits`), the runner makes the plan due
  (`queued`) when the job ends, and `start` lists it under DUE, so the result comes back even to a
  later conversation. Nothing else waits: `job` `check` gives the result or the promise at once. A local server runs jobs in process; a remote one
  queues them for `refhandbook-runner.service`, the only unit that may create namespaces. Runners
  claim jobs by compare-and-swap; a job whose runner died is reaped as `lost`.

The sandbox (`agents/sandbox.py`) is user, mount, pid, net, ipc, uts and cgroup namespaces, a
pivot_root onto a tmpfs root, Landlock, and seccomp: a deny-list of dangerous calls, and ENOSYS for
any syscall newer than its table. `tests/test_sandbox_escape.py` runs real sandboxes against each
rule below.

- **Nothing written runs as code**, except through an allowed interpreter (or under `exec_work`, in
  `/work` and `/tmp`): every writable mount is noexec, `/dev` is read-only and noexec, and memfds are noexec (`vm.memfd_noexec=2` in the
  sandbox's pid namespace; where that cannot be set, `memfd_create` is refused).
- **What runs is the view**: with a command list, Landlock grants execution only beneath `/usr/bin`
  (the view) and the dynamic loader. The loader can still map any readable ELF, so the view bounds
  the vocabulary and the namespaces bound the capability.
- **The network is a list of ports**: a policy that grants the network shares the host's network,
  and Landlock (ABI 4+) lets TCP connect only to the policy's `ports` (default 80 and 443) and
  never bind, so the host's loopback services stay out of reach. UDP is not limited.
- **Limits**: memory and cpu through a delegated cgroup leaf per job (the runner unit has
  `Delegate=yes`), else RLIMIT_AS; the workspace's size is watched during a run and a job that takes
  it over the policy's `disk_mb` is stopped (one that is over it already may not grow it: it is in the
  shell that files are removed). It is measured beside the jobs, by one `du` at a time however many run,
  and no job waits for it: a workspace of a million files takes seconds to walk, minutes on a slow disk.
- **Processors** (`agents/cores.py`): a run stands on as many processors as its policy's `cpus`, those the other runs use
  least, and what asks how many there are (`nproc`, `os.cpu_count()`, `make -j$(nproc)`, a test runner's `auto`) is told that
  number. A share of time alone is not something a program can read: told the machine's 32 while it may use 8, it starts 32
  workers, which use the share up in the first quarter of every tenth of a second and stand still for the rest (a matrix
  product took 2.2 s instead of 0.36, everything beside it was up to 70 ms late). All the runs together leave the machine a
  fifth of its memory.
- **Side by side**: a job is a process of its own, and a thread of the runner that waits for it. How many
  of one container run at once is its policy's `concurrent`, over all of the user's conversations; the
  next ones are `queued`, and their promise says what they wait for (`WAITS`). A place that comes free goes to the
  conversation (or run of agents) that has the fewest, and while more than one asks, a quarter of the places (of four or
  more) is not for one that has some: thirty commands sent at once leave another's `ls` a place. One alone has them all.
  A store runs at most 32
  (`refhandbook runner --workers`). A tool call holds the server's lock while it reads or writes the
  store and lets go of it while it waits for a job. A client may still send the calls of one message one
  after the other: those that need not wait for each other are given `wait=0`. A call that waits has a thread of the server,
  of which there are 512 (`remote.Calls`; the library's own 40 were for all users together, and one client could take them).
- **The host never follows a name the sandbox can write**: `files` walks paths on directory
  descriptors with O_NOFOLLOW and opens only regular files (O_NONBLOCK, then fstat).

Open: every user's jobs run as the runner's uid outside the namespaces. `Spec.outside_uid` maps a
per-user id, but it needs a runner with CAP_SETUID and per-user ownership of the workspaces.

## Forks of /work

Each conversation's commands see `/work` through a fork of their own (`agents/forks.py`; site-frame U94 · U95), so
two conversations on one sandbox do not write over each other while they work. The fork is the asker's (the session
named, else the connection: `cap_api.asker`), opened by its first command.

- **Mount** — a command of a fork mounts `/work` as an overlay: its own upper (`<job>/fork-upper`) over the fork's
  layers (newest first), the fork's base and the trunk (`<db>.sandbox/work`) last. When the command ends its upper
  becomes the fork's newest layer; the layers fold into one while none of the fork's commands runs. An agent's
  commands (it has its branches), a layer build's and a form's bind the trunk as before. `RHB_FORKS=0` turns forks off.
- **Fork point** — what a fork sees of the trunk stays as it was when the fork opened. Before a merge changes the
  trunk, and before the trunk's own writers do (the site's file view, `files` with no session, uploads: the
  `Workspace` overrides of the file core), every other open fork keeps the path's old version in its base (a hard
  link, or a copy for a write in place), or a whiteout where the path is new.
- **Close** — `end(fork=…)`: merge (the default) into the trunk, keep (renamed `<name>.kept-<stamp>`, settled later
  with `fork(action='merge' | 'discard', name=…)`) or discard. A fork whose commands still run closes when they end;
  one idle for two hours closes as merged (`Runner.poll`). A conversation ends its session each turn: what its fork
  has not merged by then (its commands still run) goes on with it into the next session (`Forks.carry`, site-frame
  E110), whose commands write the same fork and whose end closes it.
- **Merge** — only while no other fork has a command running (the trunk is a lower of each). Path by path against
  the fork's base: what only the fork changed is taken; a text both changed is merged three ways
  (`git merge-file`); otherwise the side merged first stays at the path and this fork's goes beside it as
  `<path>.conflict-<fork>`, and a task to reconcile it goes to the shared lane. Nothing is asked of the user: a
  conflict between conversations is the model's to resolve (site-frame U72).
- **Files** — `files(session=…)` reads and writes the session's fork (its writes are a layer of it), as its commands
  see it; without a session, the trunk.

## The approval page

`/approvals`, pages of the site's own (`apps/refhandbook/src/approvals.ts`) over the API `/approvals/api/v1`
(`agents/approvals.py`), behind the site sign-in (nginx passes the SSO's X-Auth-Token for the audience `refhandbook`,
and asks for the password again on a remembered device). Two views, and a page of its own for each thing they name:

- **기다리는 것** (`/approvals`): runs the model asked for (`/approvals/runs/<id>`: keys, models, limits, then approve), each
  capability version that widens what the model may do — what it widens, and the fields that differ from the version in
  force — and rule proposals, approved with the hash of what each says.
- **기능 기록** (`/approvals/records`, `/approvals/records/<kind>/<name>`): every capability record, its settings, body, who uses it
  and its history; rename, review, deprecate, remove, restore, a new version.

The sandbox itself has a menu of its own, `/sandbox` (`apps/refhandbook/src/sandbox.ts` over `/sandbox/api/v1`,
`agents/containers.py`; the same channel, sign-in and checks). It says the records by what they are — a policy on an image
is a container, a layer built on one a unit — and asks for nothing a container does not have:

- **컨테이너** (`/sandbox`, `/sandbox/containers/<name>`, `/sandbox/new-container`): an image, the units picked on it, the ways
  out, the person's folders and where each stands, limits, and what runs in it. Under them **옮길 것**: the policies and layers from
  before there were images. Nothing new comes there; each leaves when it is moved onto an image (the form names what it leaves
  behind and which of its units are not on the image yet), built again, or removed. When it is empty on every server the host
  base (`HOST`, `HOST_FIELDS`, `sandbox._host_root`) can go from the code.
- **이미지** (`/sandbox/images`): what each is and what stands on it. The administrator brings one in (docs/agents.md "Images").
- **기능 단위** (`/sandbox/units`, `/sandbox/units/<name>`, `/sandbox/new-unit`): by image; what a unit holds over what is beneath
  it, its builds and which container takes each, and its script, from which it is built again.
- **작업** (`/sandbox/jobs`, `/sandbox/jobs/<id>`): what ran, a command as it was typed, its output, and the plan that waits for it.

The addresses these had among the approvals (`/approvals/policies…`, `/approvals/jobs…`) lead here.

A write carries the pages' header and must come from the site's own origin (`portal/api.py`). What it writes is written as
`user`.

## Large arguments

A long text (a script's body, a file) is sent once with `blob` (put, then append for the pieces), stored
by its sha256 in `k_blobs`, and passed to `cap` and `files` as `ref` (12 or more hex digits of the hash).
An append consumes the blob it extends, so a text sent in pieces is stored once, and blobs older than 7
days are pruned when a store opens.

## What is fixed, and what is data

The kernel fixes only:

- the meta-schema (`k_types`, `k_type_class`, `k_states`, `k_state_class`, `k_transitions`,
  `k_nodes`, `k_edges`, `k_rules`, `k_log`);
- the rule evaluator (`kernel/rules.py`);
- the scope gates (`kernel/scopes.py`);
- the authority model (`kernel/graph.py`).

Everything else is rows: node, edge and scope types, the states a type may be in and the classes
those states belong to, who may make which transition, and every obligation, gate and integrity
check. Knowledge work is one package of such rows (`kernel/packages/work.py`); the
handbook cards are another.

## One relation between statements

A statement rests on others by one edge type, `basis` (classes `dep`, `basis`): the checks follow every
such edge and nothing else. The target may be routed from any topic: there is no "inside" and "across".
A reference to a node that does not exist is kept as an edge to a `missing` node, so the rules can report
it. When a node's state withdraws it (superseded, refuted, false, off, stale), `set` prints the nodes that
rest on it, and until each is re-derived, set stale or unlinked, the topic's check says so
(`w_c_bad_basis`) and a session that worked in the topic does not end. Other links say other things and
license nothing: `replaces` (a replacement does not rest on what it replaces), `on` (where a plan works),
`awaits` (what a plan waits to end: a job),
a topic's `ref`, a tag.

## Scopes, not turns

A scope is a node of a scope type. It opens if the type's `pre` rules find no block, and closes if:

- the `close` rules of its type find no block;
- every attached child scope is closed, carried with a reason, or detached to an enclosing scope;
- the `check` rules of every enclosing scope find no block.

A conversation's session is one scope type (`session`). The kernel knows none of them by
name. A background run is a child scope that is detached outward, so the turn that started it can
close while the enclosing scope keeps the duty.

## Authority

| authority | written by | effect | changed or removed by |
|---|---|---|---|
| kernel | code | — | a release |
| sealed | the user, or a package the user installed | a `block` blocks | the user |
| proposed | the model | a `block` is reported as `warn` | the model or the user |

The actor of a write is decided by the server, not by the caller's arguments. A tool call is
`model`. `user` must come from a channel the model cannot drive: the approval page.

What the model cannot do, whatever the arguments:

- write unvalidated data;
- set a scope's state, or delete a scope;
- write the scope edges `contains`, `carry` and `touched` directly (those go through
  `open_scope`, `carry`, `touch` and `detach`);
- delete a node it did not write;
- change what a sealed rule means.

The last point holds in two ways. A sealed rule may not rest on a proposed rule, and
`class`/`tclass` ignore proposed types.

`origin` is the provenance a row claims. `author` is who actually wrote the node, and rules read it
with `author(Id, A)`.

A proposed rule that fails at evaluation becomes a warning about itself. The sealed rules are
evaluated apart from it.

## The rule language

A Datalog fragment, compiled to SQLite. The full grammar is in the docstring of
`kernel/rules.py`.

```
rs_c_bad_basis(R, D, S) :- rs_basis_row(Self, X, R), not rs_model(X), rs_dep(X, _, Dn),
    not node(Dn, missing, _), class(Dn, not_basis), attr(Dn, rid, D), attr(Dn, status, S).
```

- **Graph atoms:** `node`, `class`, `tclass`, `edge`, `attr`, `origin`, `content`, `state_decl`.
- **Builtins:** `match` (regex), `prefix`, comparisons, `+` `-` and `len`.
- **Evaluation:** rules are safety-checked and stratified, then evaluated to a fixpoint.
- **Messages:** a gate rule's message formats its head variables.
- **Null and ordering:** `=` and `!=` are null-safe, and ordering applies only between two numbers.
- **Refused at definition time:** a rule that could only fail later (a non-string pattern, a
  format spec, an out-of-range number) is refused when it is defined.

## How it is tested

`tests/refhandbook/test_graph_only.py` holds what "the graph is the store" means as things that can be
counted (no research command, module, page or rule; no code that reads a ledger table; instructions that
arrive whole) and opens a store built by 0.10 (`data/store_v2.sql.gz`) to check that everything its
ledgers held is in the topics afterwards. `test_work.py` tests the commands and the rules they meet;
`test_kernel.py` the kernel by itself.

## Next

1. Make the graph the write path. Rows, edges and verdicts would be written as graph rows, and
   the dep, status and evidence cells would become renderings of that structure.
2. Replace the global tool-call lock with a per-store lock, and deploy on free-threaded 3.14t.
3. The agent runner (docs/agents.md P3): agents use the same workspace and policies as Chat,
   with a shell (`sh`) as an extra tool.
