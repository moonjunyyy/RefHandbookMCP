# The site's files: one file view, uploads in pieces

Every place the site shows files is drawn by one part, and files come in from the person's computer by one protocol.
A place gives only how its folders are listed and how a thing is made, moved, deleted, downloaded and sent there; what
a person can do with files is then the same everywhere. The places: the agents' workspace (`/work`, the Files page of
MCP), a vault (the notes' tree), and a person's or a project's storage (the files app, §3). On the server the places
that are pages of files (/work, a storage) share one file core too (`src/portal/filecore.py`): walked on descriptors, no
symlink followed, the same operations and the same downloads.

## 1. The file view (`web/src/lib/explorer.ts`)

A page gives a `Source`; the part draws the tree (folders first, opened where they stand, the open folders kept for the
tab), a row's menu under its ⋯ and its right-click, the dialogs, and what follows a change (the page is told, the tree is
listed again).

| what | how |
|---|---|
| open | the row's link; a file the page cannot show opens raw in a new tab |
| new folder · the place's new file | the tree's head (in the folder that is open) and a folder's menu |
| rename · move | the menu (a path, folder/name), or dragging the row onto a folder: a mouse after 6px, a finger or a pen after a long press of 450ms; the row's name follows the pointer as a ghost |
| delete | the menu; where it goes (`.trash` of a vault, gone in `/work`) is said in the dialog |
| download | the menu; a folder as a zip |
| upload | the tree's head ("올리기"), a folder's menu ("여기에 올리기…", "여기에 폴더 올리기…"), or files dropped from the desktop onto a folder (§2) |

A page's own folder takes drops too when it carries `data-dir` and `data-explorer` (the Files page's open folder and
its folder rows).

## 2. Uploads in pieces (`src/portal/uploads.py`, `web/src/lib/upload.ts`)

The site's body limit is 4m (`client_max_body_size` of the site and of the router in front of it), and a request that
breaks off should not cost the whole file. So a file is sent as pieces of at most `CHUNK` bytes (2 MiB), each one
request:

    POST   <place>/upload              {path, size, rename?}  → 201 {id, path, size, chunk, offset: 0}
    GET    <place>/upload/<id>                                → {id, path, size, offset}: where to go on from
    PUT    <place>/upload/<id>?offset=N   the next piece (raw)  → {id, offset} — the last: {path, size, done: true}
    DELETE <place>/upload/<id>                                the pieces so far are thrown away

- **Nothing is overwritten.** A name that is taken is refused at the start (409); the page asks, and the person puts the
  file beside it under the first free `name (2).ext` (`rename: true`) or leaves it. A name taken while the pieces were
  on their way: the file stands beside it.
- **Where the pieces gather.** In a part file the place chooses on the filesystem the file will stand on, so the last
  piece is a rename: beside the file, hidden (a vault: `.name.<id>.part`, which the tree and the index leave out), or a
  folder of the service's own (the workspace: `<store>.sandbox/uploads/`, which the sandbox does not see). An upload is
  its owner's (and its vault's); a part with no piece for a day is thrown away at the next upload of the place.
- **A piece lost or sent twice.** A piece at another offset than the part's length is refused (409); the page asks where
  the part stands and goes on from there (three tries).
- **No execute bit.** An uploaded file is plain: read and write, never execute, whatever it holds (portal-projects A15).
  Leaving the bit off only for "binaries" would let a script with a `#!` line through; a program uploaded to run is made
  runnable in the sandbox by a `chmod +x` said in so many words. (`/Workspace` and `/Vault` are mounted `noexec` in the
  sandbox anyway; the decision matters for `/work`.) A folder made on the way is an ordinary folder.
- **Routes.** `deploy/site.toml` lets a piece through on each place's route: `/agents/api/v1/files/upload` (4m), the
  vaults' API (5m). `tests/portal/test_uploads.py` checks that each is at least `CHUNK`.

The pages show what is being sent in a panel at the window's lower right: a row per file, how far it is, and a stop.

## 3. The files app: a person's storage and their projects' (`/files`)

The way into one's storage from the web, besides SMB and ssh (portal-projects E54). Its first screen is the list SMB
shows on connecting to the server: the person's own storage, then each project's they are in — a project with no
storage yet, or that the system does not list them in yet, is in the list with why, not openable (the vault's places:
`no-storage`, `not-member`, `not-offered`). A place opens on the site's one folder page (`web/src/lib/folder.ts`), the
same page as /work: the tree beside the folder, each entry's menu, several picked at once, uploads (§2), a folder or a
pick downloaded as a zip; a file the browser can show opens in a new tab ("브라우저에서 열기").

- **Which places.** The vault service's offered roots (`PORTAL_VAULT_ROOTS`, docs/vault.md): an offer without `{group}`
  is the person's own, one with `{group}` gives each group of theirs whose directory is there. A `:ro` offer is a
  read-only place: listed and downloaded, never written.
- **How the service reaches them.** As a vault's folder: root stages each root for the person through the vault
  reconciler (`refhandbook mounts --picks vault`), idmapped, under `PORTAL_VAULT_STAGE` — a project's root with every id
  as itself and the member and the group changed places with the service's, so what the web writes is the member's
  with the project's gid. Whose roots are staged: those who have opened the files page or the notes (the registry's
  `storage` table; `mounts.ROOTS` is that pick); the first visit asks root at once (the `.path` unit), and the list says
  "준비 중" until the stage is there (it looks again by itself).
- **Hidden names.** A name with a dot first is neither listed nor reached, as in a vault (and as SMB hides it).
- **Deleting** moves the entry to the root's `.trash/` (a second of the same name beside the first); it is emptied over
  SMB or ssh.
- **In a project's storage** what the web makes is the group's the way SMB makes it there: a folder 2770, a file 0660.
- **The API** (the vault service, `/vault/api/v1/storage`): `GET /storage` → `{places: [{id, path, group, ready, why, ro,
  status, reason}]}` (`id`: a digest of the root's path); on `/storage/<id>/files`: `GET ?path=` (a folder's entries, or
  a file's text — `null` when it is not text), `GET /download?path=[&path=…]`, `GET /raw?path=`, `POST /mkdir {path}`,
  `POST /move {from, to}` or `{from: [...], into}`, `DELETE ?path=[&path=…]`, and the upload of §2. A place that is not
  the person's is not found (404).

The vault's "만들까요?" stands on the same stage: adding a vault whose folder is not there under a reached root is answered
`404 {error: {code: "missing"}}`; the page asks, and `create: true` makes it (in a project's storage as the group's), then
registers it. A vault already in error because its folder went offers "폴더 만들기" (`POST /vaults/<id>/create`).

SMB lists the same: each project's share is listed to its members alone (`access based share enum`, portal/provision.py),
and the SMB app gives the server's own address (`smb://<server>:<port>/`), which opens on that list.
