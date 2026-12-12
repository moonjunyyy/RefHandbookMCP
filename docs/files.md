# The site's files: one file view, uploads in pieces

Every place the site shows files is drawn by one part, and files come in from the person's computer by one protocol.
A place gives only how its folders are listed and how a thing is made, moved, deleted, downloaded and sent there; what
a person can do with files is then the same everywhere. The places: the agents' workspace (`/work`, the Files page of
MCP) and a vault (the notes' tree).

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
