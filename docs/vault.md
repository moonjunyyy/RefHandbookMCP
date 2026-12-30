# The notes: a person's markdown vaults, in the browser (src/portal/vault.py)

A vault is a directory of markdown notes — the thing Obsidian opens — in a person's storage. The
notes app reads and writes it from the browser: the first thing on the page is the note (Home when
there is one), under its title alone: the heading the note opens with, else its file's name. Beside it a
side that stays by the reader (docs/frame.md R16): a search, the way to the open note (Home, a line a folder,
the note; a folder pressed brings the tree to it, and takes what is dropped on it), the tree, and at its foot
the text's top and bottom. The view/edit
switch edits in place; wikilinks go to notes, `$…$` is set as mathematics, backlinks are one line
under the head. The files stay what they are — the same directory, the same `.md`, Obsidian over
SMB and the browser on one vault at once — so nothing is imported and nothing is exported. The
service is `<name>-vault` (port 8110, `facts.ROLES`), behind the site sign-in; the app draws
it (`/vault`, `/vault/<vault>/<path>`, `apps/vault/src/vault.ts`, markdown and mathematics in
`web/shared/1/markdown.ts`) and its widgets (`apps/vault/src/widgets.ts`: the notes last changed; Home).

## Whose files, and how the service reaches them

The service runs as its own user and **cannot see a person's files by itself**. What it sees is
what root stages for it: `<name>-vault-mounts` (`deploy/templates/vault-mounts.{service,path,timer}`)
is the handbook's sandbox-mounts reconciler (`refhandbook/agents/mounts.py`, run as
`refhandbook mounts --picks vault --roots-env PORTAL_VAULT_ROOTS`) reading the vault registry
instead of the sandbox policies: for each registered directory it makes an **idmapped bind** under
`/run/<name>-vault-mounts/<uid>/…`, through which the files read and write as the service's user and
stay the person's (owner, mode, quota). It runs when a vault is registered (the `.path` unit watches
the request file the service touches) and every minute (`.timer`); the service's unit starts after
it and may write only there (`ReadWritePaths=-/run/<name>-vault-mounts`). A vault just registered is
`pending` until the stage is there. The page shows a vault that is not ready as a card: its standing
(준비 중 · 오류), the reason in the person's words with what to do (the folder is missing, is not a
folder, is not theirs, is outside where a vault may be, read-only), and the actions — retry (root looks
again now), rename, take it off, add another.

Where a vault may be is `PORTAL_VAULT_ROOTS` (`/etc/<name>-vault/vault.env`; the syntax of
`RHB_SANDBOX_MOUNTS`, `FROM[=NAME][:ro]`, `{user}` and `{uid}` for the person; unset:
`/data/{user}=storage`): a registered path must lie under one of the offered roots, resolved for
that person, which is also the list the page shows beside "볼트 추가". Up to 20 vaults a person.

**A project's vault.** Unset, `PORTAL_VAULT_ROOTS` is what the units carry: the person's storage and
`<projects_root>/{group}=project` (docs/projects.md), and "볼트 추가" lists those places to choose
from — 내 저장소, 프로젝트 <name> (`places` in the list's JSON). The list is drawn whatever it holds, and
every project of the person is in it: one where no vault can be put yet is shown, not choosable, with why
(`ready: false`, `why`: `no-storage` — its storage root is not there yet; `not-member` — it is there and
the system does not list the person in the group yet; `not-offered` — the site offers no project storage
for notes). With `{group}` in a FROM (the projects' storage:
docs/projects.md) each group the person is in has a root there, shown in the list when its directory
exists. A directory registered under a group's root is the group's: the registry keeps it under
`@<group>` instead of a person, so it is registered once and every member lists, opens, renames,
retries and takes it off (`group` in a vault's JSON; the page names it "name · group"; up to 20 a
group). Membership is what NSS says at the request (kept 30 seconds). Root stages it for each member
through a mount of their own (`mounts.py`: every id mapped, the member and the group changed places
with the service's), so what a member writes in the browser is theirs with the group's gid, as over
SMB. The directory must have the group's gid ("프로젝트의 것이 아닌 폴더입니다" otherwise). Each
member has an index of their own for it.

Without a stage root (`PORTAL_VAULT_STAGE` unset: a local run, the tests) the real path is used.

**A person's whole storage.** Opening the notes or the files page records the person (the registry's `storage` table);
the reconciler then also stages each offered root of theirs that is there — their own and each project's — as it stages a
vault's folder (`mounts.ROOTS`). That is what the files app (docs/files.md §3) and a vault's "만들까요?" write through.

## The API (`/vault/api/v1`)

| | |
|---|---|
| `GET /vaults` | `{vaults: [{id, name, path, status, reason, created}], roots: [...]}` — `status` is `ok`, `pending` or `error`; `reason` says why, in the person's language, with what to do (empty when ok) |
| `POST /vaults` `{path, name, create?}` | register a directory of their storage (name empty: the directory's) → 201; a path outside the offered roots is refused with where a vault may be (400); a folder that is not there, under a root the service reaches, is asked about first — `404 {error: {code: "missing", message}}` — and made with `create: true` (docs/files.md §3) |
| `POST /vaults/<id>/create` | the vault's folder went ('does not exist'): make it, as the person, then root looks again |
| `PATCH /vaults/<id>` `{name}` | call it something else |
| `POST /vaults/<id>/retry` | after fixing the folder: root looks again now; the vault as it stands |
| `DELETE /vaults/<id>` | forget it; the files stay |
| `GET /vaults/<id>/tree` | folders and notes (`type`: `dir`, `note`, `text`, `file`; `.obsidian`, `.git`, `.trash` hidden), at most 20000 entries |
| `GET /vaults/<id>/file?path=` | `{path, text, sha256, mtime, size}` of a text file (`.md .txt .json .canvas .csv`, up to 4 MB) |
| `PUT /vaults/<id>/file?path=` `{text}` with `If-Match: <sha256>` | the save; `409` when the note exists and no hash was given, `412` when it changed meanwhile |
| `GET /vaults/<id>/raw?path=` | an attachment a note shows (an image; `svg`, `html`, `xml` are sent as downloads, not rendered) |
| `POST /vaults/<id>/move` `{from, to}` · `DELETE /vaults/<id>/file?path=` | rename or move a note or a folder (a folder with what it holds; never into itself, never onto a name taken); move to `.trash/` (Obsidian's own trash folder), a folder whole |
| `POST /vaults/<id>/mkdir` `{path}` | a new folder (`201`; `409` when a folder or a note has the name); an empty folder stands in the tree |
| `POST /vaults/<id>/upload` `{path, size, rename?}`, `GET`/`PUT`/`DELETE /vaults/<id>/upload/<up>` | a file of any kind from the person's computer, in pieces (docs/files.md §2): the part gathers hidden beside where it will stand; never over a name (`409`, or `rename` for `name (2).ext`); no execute bit |
| `GET /vaults/<id>/search?q=` | full text (SQLite FTS5, unicode61) with snippets |
| `GET /vaults/<id>/links?path=` | `{links: [{path, text}], backlinks: [path]}`; `GET /vaults/<id>/tags` |
| `GET /vaults/<id>/recent?n=` | the notes last changed |
| `GET /day?at=2026-12-29T21:30[&vault=]` | the note of a day (`portal/daily.py`): where Obsidian's daily notes of that vault keep it (`.obsidian/daily-notes.json`: `folder`, `format` in Moment's letters, `template`) → `{vault, vaults, path, there, text, sha256?}`; one that is not there comes with what a new one begins with, and is not made |

What a note is linked to besides notes — to-dos and events — is the calendar service's (docs/todo.md
"Links"): the page shows 이어진 것 under the head, and tells that service when it renames or moves a note.

A path is relative to the vault, cleaned (`clean()`: no `.` or `..` segments, no empty ones, each
segment ≤ 255 bytes); anything else is `400`. A write must say `Content-Type: application/json`.
Errors are `{error}` with the status.

**A save never overwrites a change made elsewhere.** The page reads a note with its `sha256` and
sends it back as `If-Match`; the service compares it with the file as it is now (Obsidian may have
written it over SMB meanwhile) and refuses with `412` — the page shows one line and keeps the
person's text in the editor. A new note is a `PUT` without `If-Match`; one over an existing path
without a hash is `409`.

**Within a model's reach** (docs/apps.md, "모델이 앱을 다루는 길"; `src/portal/things.py`): `/vault/api/v1/notes`, every
note at one address, `<vault id>/<path>`, whichever vault it is in. `OPTIONS` says what a note is and which vaults there are,
`GET ?q=&vault=&folder=&tag=&n=` finds or lists, `GET /<vault>/<path>` is the note with its links and its rev (the sha256 of the
file), `POST` makes one, `PATCH` takes the whole `text`, or `edits` (`[{old, new}]`, each `old` standing there once), or `append`,
and `DELETE` puts it into `.trash`. A project's vault takes `share` beside the deed. Nothing else of this service answers a
model's token: not the registry, nor the tree, the files, a move, an upload. A container that mounts the vault to write is
another way to the same files, which its person lets or not on `/approvals/apps`.

## The index

Search, links and tags come from the service's own SQLite per vault
(`PORTAL_VAULT_DATA/index/<uid>-<id>.db`: `notes`, `fts`, `links`, `tags`), refreshed from the
files' mtimes when a request needs it (a walk at most every 2 s, only the changed notes re-read).
Wikilinks are Obsidian's (`[[note]]`, `[[note#heading]]`, `[[note|alias]]`, `![[image.png]]`),
resolved as Obsidian does: the path as written, then with `.md`, then any note of that name
anywhere in the vault; tags are `#word`. The index is a cache: deleting it costs one walk.

The budget app keeps one table more there, `money`: which notes have tables of money, and of which months (docs/budget.md).

## Units, settings

| | |
|---|---|
| `PORTAL_VAULT_DB` | the registry, `/var/lib/<name>-vault/vault.db` (0600) |
| `PORTAL_VAULT_DATA` | the index files, `/var/lib/<name>-vault/` |
| `PORTAL_VAULT_ROOTS` | where a vault may be registered from (above) |
| `PORTAL_VAULT_STAGE` | the stage root, `/run/<name>-vault-mounts` (set in the unit) |

`deploy/templates/vault.service` (`uvicorn portal.vault:create_app --factory --fd 3`, no keytab, no
secret: the SSO's token for the audience `vault`), `vault.env` (made once, never overwritten),
`vault-mounts.service/.path/.timer`; `portal/deploy.py` installs and enables them with the rest.
The site file declares the app (`apps/vault/app.toml`: title `노트`, `service = "vault"`, route
`/vault/api/` with a 5 MB body, pages `/vault` and `/vault/`, widgets `recent` and `home` 2x2).
`tests/portal/test_vault.py` covers the paths, the tree, If-Match, trash, search, links and
backlinks, and the staged-path rule.

## What comes next

Git history of a vault, and the handbook's `files` reaching a vault through the policy mounts
(docs/projects.md names them). The Home widget renders markdown without the page's
mathematics (that module is heavier than a widget should be): a formula shows as written there.
