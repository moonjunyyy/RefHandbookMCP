# The site's files: one file view, uploads in pieces

Every place the site shows files is drawn by one part, and files come in from the person's computer by one protocol.
A place gives only how its folders are listed and how a thing is made, moved, deleted, downloaded and sent there; what
a person can do with files is then the same everywhere. The places: the sandbox's workspace and the directories its
policies mount (the Files page of MCP, §4), a vault (the notes' tree), and a person's or a project's storage (the files
app, §3). On the server the places that are pages of files share one file core too (`src/portal/filecore.py`): walked on descriptors, no
symlink followed, the same operations and the same downloads.

## 1. The file view (`web/shared/1/explorer.ts`) and the folder page (`web/shared/1/folder.ts`)

A page gives a `Source`; the part gives a row's menu under its ⋯ and its right-click, the dialogs, dragging, and what
follows a change. The notes draw its tree beside the note (folders first, opened where they stand, a closed one's rows drawn when it is opened, the open folders kept
for the tab). A place whose files are pages of their own is drawn by the folder page: one list.

**One list, no tree beside it** (portal-projects U59, 2026-12-25). The tree repeated the names of the list and took a
quarter of the width; what it was for has its own way now: out of the folder — the path above the list and the first row
(상위 폴더); into any folder of a drag — a folder held over opens (below); to a folder far away — 옮기기… has the tree
to pick from. The notes keep their tree: there it stands beside a note, not beside the same list.

| what | how |
|---|---|
| room | over the folder, how near the place is to where it holds no more: what is left, a bar, `size / limit · %`, in the color of a warning from 80% (`web/shared/1/room.ts`). The service says it with the folder (`room`: `Files.room`, `src/portal/filecore.py`): a place on a filesystem or a dataset of its own by that one's size and quota; the sandbox's `/work` by the disk limit of the container that runs most, where its runs are stopped (`agents/usage.py`) |
| read | each entry has its mark (a folder a filled shape in the accent, a file a sheet with the sign of its kind), its kind in words, its size (a folder: how many entries) and its time; the kinds are one table (`web/shared/1/filekind.ts`). A phone shows the three in a line under the name |
| order | a press on a column, a press again the other way round (보기 holds the same); folders always first |
| hidden names | a name with a dot first is left out, and the line under the list says how many; 보기 there, in the 보기 menu, or `.` shows them, dimmed. The order and this are the person's, kept with their account (`prefs.files`) |
| details | 정보… : the exact size, what a folder holds all the way down, the mode, where it is (in the sandbox, or as ssh knows it) |
| open | the row's link, a double click, a finger's tap; ↑ ↓ go through the names, Alt+↑ to the folder above; a file's page shows what is in it (below) |
| pick | the boxes — a slide down them picks a run (a finger's too), Shift+click a run (let go, where the one before it was let go or all of it is picked), the head's box or Ctrl+A all; a press on a row (Ctrl or ⌘ one more, Shift a run, with Ctrl added or let go); a frame drawn with the mouse from anywhere that is not a name |
| new folder · the place's new file | the head (in the folder that is open) and a folder's menu |
| rename · move | the menu (한 단계 위로, 옮기기… with the one window a folder is picked in, all of them as the tree they are, or a new one; docs/frame.md §1.7 R36; or a path), or a drag: a mouse takes the name (or a picked row anywhere) after 6px, a finger or a pen any of the row after a long press of 450ms; what is picked goes along; the ghost says the name or how many |
| where a drag lands | a folder's row, the row up, a folder of the path, a folder of the tree. Held over for 700ms a folder opens and the drag goes on in it. Esc lets go of nowhere |
| delete | the menu, Delete; where it goes (the place's `.trash`, or gone for good in `/work` and from inside a `.trash`) is said in the dialog. 휴지통 열기 is in the folder's ⋯; what is moved out of it is restored |
| download | the menu; a folder or a pick as a zip. A pick may be longer than an address: its names are told to the place first (`POST /pack`, where it has that), and a deletion goes in turns (`web/shared/1/take.ts`) |
| what else a file is | another app may lend the page a `Lens`: a word beside a folder's name, ways to the same thing there in the menu and at the head (the photo folders, docs/photos.md §6). The page asks after it is drawn, and stands as it is without |
| upload | the head ("올리기"), a folder's menu ("여기에 올리기…", "여기에 폴더 올리기…"), or files dropped from the desktop onto a folder (§2) |

A thing of a page takes drags and drops as a folder when it carries `data-dir` (its path) and `data-explorer` (the
place's id): the folder's rows, the path's links, the open folder as a whole.

### What a file's page shows (`web/shared/1/viewer.ts`)

One table says which file is drawn by what; a new kind is a row of it and a module under `web/shared/1/show/`, fetched when
such a file is opened and not before. What is not in the table is its words when it is text, else a line that says it is not
shown here. Downloading and opening in the browser stand at the head for every file.

| file | drawn by | how |
|---|---|---|
| png jpg gif webp avif bmp ico svg (heic where the browser can) | `pictures.ts` | whole on its page; ‹ › and ← → go to the pictures beside it, in the person's order. A press, or F: as large as the window |
| pdf | `pdf.ts`, pdf.js | page by page, its words to be found and copied, its links; read by the parts that are looked at |
| hwp hwpx | `hwp.ts`, rhwp (WebAssembly) | page by page as the document is laid out, in the reader's own fonts |
| docx · pptx | `word.ts` docx-preview · `slides.ts` pptx-to-html | page by page · slide by slide; charts and some shapes are left out |
| xlsx · csv tsv | `sheet.ts` · `table.ts` | cells, as the workbook shows them (dates, percent, money, merged cells); nothing is computed. 5,000 rows by 100 columns at most, more of them drawn as they are scrolled to |
| md | `note.ts`, `markdown.ts` | as the notes read, with the pictures and files beside it |
| mp4 webm mov · mp3 wav … | `media.ts` | the browser's own player |

- **How a picture looks** there — made larger, its light, colour maps, by a network — is the device's to work out (docs/photos.md §7).
- **The whole window** (`whole.ts`; the photo folders' too, docs/photos.md) has imgsort's hands: the wheel, ← →, a finger's sweep, a mouse's back and forward go to the
  next; two presses, two fingers or + − look closer, and then a drag moves the picture and the wheel changes its size; one press
  (or I) hides the words; F is all of the screen; Esc, ✕ or a sweep down shuts it, and the page is the picture that was open last.
- **Documents** (`reel.ts`) scroll with the page under a bar that stays: the page read (write a number to go there), smaller, the
  first size, larger. A page is drawn when it is near and let go when it is far.
- **Nothing in a file is run.** Lists, tables and notes are built from text. What another program's reader makes (docx, pptx, hwp)
  is put into a frame that runs no script (`paper.ts`: `sandbox` without `allow-scripts`), and its links are the web's or none.
- **Words that are not UTF-8** are read again as CP949 (or UTF-16 by its mark): what Excel and older editors save here.
- A file is read whole but for a PDF, a film and a sound, so each kind has a largest size (`most`); past it the page says so.

## 2. Uploads in pieces (`src/portal/uploads.py`, `web/shared/1/upload.ts`)

A body has a limit (`client_max_body_size` of the site and of the router in front of it: the largest a route declares, the
notes' 5m), and a request that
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
- **While they are sent** a panel at the foot says of each how far it is, and under it what became of it; a name that was taken and was given another says which.
- **No execute bit.** An uploaded file is plain: read and write, never execute, whatever it holds (portal-projects A15).
  Leaving the bit off only for "binaries" would let a script with a `#!` line through; a program uploaded to run is made
  runnable in the sandbox by a `chmod +x` said in so many words. (`/Workspace` and `/Vault` are mounted `noexec` in the
  sandbox anyway; the decision matters for `/work`.) A folder made on the way is an ordinary folder.
- **Routes.** each app's `app.toml` lets a piece through on its place's route: `/agents/api/v1/files/upload` (4m), the
  vaults' API (5m). `tests/portal/test_uploads.py` checks that each is at least `CHUNK`.

The pages show what is being sent in a panel at the window's lower right: a row per file, how far it is, and a stop.

## 3. The files app: a person's storage and their projects' (`/files`)

The way into one's storage from the web, besides SMB and ssh (portal-projects E54). Its first screen is the list SMB
shows on connecting to the server: the person's own storage, then each project's they are in — a project with no
storage yet, or that the system does not list them in yet, is in the list with why, not openable (the vault's places:
`no-storage`, `not-member`, `not-offered`). A place opens on the site's one folder page (`web/shared/1/folder.ts`), the
same page as /work (§1).

- **Which places.** The vault service's offered roots (`PORTAL_VAULT_ROOTS`, docs/vault.md): an offer without `{group}`
  is the person's own, one with `{group}` gives each group of theirs whose directory is there. A `:ro` offer is a
  read-only place: listed and downloaded, never written.
- **How the service reaches them.** As a vault's folder: root stages each root for the person through the vault
  reconciler (`refhandbook mounts --picks vault`), idmapped, under `PORTAL_VAULT_STAGE` — a project's root with every id
  as itself and the member and the group changed places with the service's, so what the web writes is the member's
  with the project's gid. Whose roots are staged: those who have opened the files page or the notes (the registry's
  `storage` table; `mounts.ROOTS` is that pick); the first visit asks root at once (the `.path` unit), and the list says
  "준비 중" until the stage is there (it looks again by itself).
- **Hidden names.** A name with a dot first is listed and reached like any other — the page leaves it out until the person
  asks (§1), as SMB marks it hidden and Finder or Explorer shows it on asking.
- **Deleting** moves the entry to the root's `.trash/` (a second of the same name beside the first); deleting from inside
  the `.trash` is for good.
- **In a project's storage** what the web makes is the group's the way SMB makes it there: a folder 2770, a file 0660.
- **The API** (the vault service, `/vault/api/v1/storage`): `GET /storage` → `{places: [{id, path, group, ready, why, ro,
  status, reason}]}` (`id`: a digest of the root's path); on `/storage/<id>/files`: `GET ?path=` (a folder's entries —
  `{name, kind, size, mtime, mode, items?, target?}` — or a file's text, `null` when it is not text), `GET /info?path=` (one
  entry in full), `GET /download?path=[&path=…]`, `GET /raw?path=` (the file as its type, or the one range a `Range` header asks for), `POST /mkdir {path}`,
  `POST /move {from, to}` or `{from: [...], into}`, `DELETE ?path=[&path=…]`, `POST /pack {paths}` → `{pack}` for `GET /download?pack=`
  (two of one name are told apart by a number), and the upload of §2. What is moved, deleted or sent is told to the photo folders
  (docs/photos.md §6). A place that is not
  the person's is not found (404).

The vault's "만들까요?" stands on the same stage: adding a vault whose folder is not there under a reached root is answered
`404 {error: {code: "missing"}}`; the page asks, and `create: true` makes it (in a project's storage as the group's), then
registers it. A vault already in error because its folder went offers "폴더 만들기" (`POST /vaults/<id>/create`).

SMB lists the same: each project's share is listed to its members alone (`access based share enum`, portal/provision.py),
and the SMB app gives the server's own address (`smb://<server>:<port>/`), which opens on that list.

## 4. The sandbox's files: the workspace and what the policies mount (`/agents/files`)

The Files page of MCP shows the workspace (`/work`) and, beside it, every directory of the person's that a policy of
theirs mounts, a tab each under the path the sandbox sees it at (`/Workspace`, `/Vault`) — the same folder page (§1),
at `/agents/files/<id>` (`id`: the digest of the directory's path, as a storage place's).

- **Which directories** (`src/refhandbook/agents/places.py`): the mounts of every policy, a directory once however many
  policies mount it; its line says which, each a link to that policy. A directory of the person's that no policy mounts
  is not reached from here (the files app is that way).
- **How** the service reaches them: as the sandbox does, through root's staged, idmapped mount (`agents/mounts.py`), so
  what the page writes is the person's own, or a project's with its modes. Not staged yet: the page says so.
- **Writing.** Allowed where some policy mounts the directory `rw` and the administrator offers it so; otherwise the page
  has no way to change anything there.
- **Deleting** goes to the directory's own `.trash`; in `/work` it is for good.
- **The API**: `GET /agents/api/v1/places`; a place's files at `/places/<id>/files…`, the workspace's at `/files…` — one
  set of handlers, the calls of §3.
