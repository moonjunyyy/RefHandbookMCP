# The photo folders (src/portal/photos.py, apps/photos)

A person says of one folder of their storage, or of a project's, that it is a photo folder. The page `/photos` then shows
what is in it as photos, folder by folder, reads a folder of comics or of a scanned book page after page, finds photos by a
photo, and says which folder each new one would go to, by rules the person puts together. The photos stay the files they were, in the folders they were in: nothing is copied, and nothing
moves until the person says so. They are the files app's too, and the two are two views of one thing (§6).

| Where | What |
|---|---|
| `apps/photos/` | the app: its pages, its words, its sheet, its tour (`e2e/`) and the model it brings (`model.json`, `model.mjs`) |
| `src/portal/photos.py` | the API (`/photos/api/v1`), which folders are looked after, what was moved. Part of the vault service: that one reaches people's storage |
| `src/portal/photoindex.py` | what is known of a library's photos: a row each, a small picture, a vector. Made from the photos and made again when it is gone |
| `src/portal/photowork.py` | the process that reads and looks |
| `src/portal/photorules.py` | the policy: a flow and a photo in, folders out. Touches no file |
| `src/portal/blockflow.py`, `variables.py`, `names.py` | what a flow of blocks is, whatever goes down it (docs/blockflow.md) |
| `web/shared/1/whole.ts` | a picture in the whole window, one after another (the files app's too) |
| `web/shared/1/hold.ts` | the hand it is held by, and a book's pages are: closer, moved, swept, pressed |

The app is off until a person adds it (`/apps`), and has no page, process or file for one who has no photo folder.

## 1. A library

A library is a folder of a place the files app shows, with four things said of it:

- **inbox**: the folders whose photos wait to be put away. At first the folder's own photos, the ones in none of its folders.
  A folder outside the library may be one too (a phone's uploads).
- **leave**: folders that are shown but never suggested.
- **books**: folders whose pictures are the pages of books, with all that is under them (the library itself, when it is chosen
  as one of books). They are not looked at, and nothing is suggested into them (§5). A zip of scans is one without being named.
- **policy**: §3.

What is said of a folder holds for all that is under it, so of folders in one another the page sends the outermost alone. The
settings (`apps/photos/src/folders.ts`) show the folders as the tree they are, and any number of them are picked and set with one
press (`web/shared/1/many.ts`; docs/frame.md §1.7 R19); one request carries the lists, and taking it back is one more. A list
holds up to 5000 folders (`FOLDERS`), and a folder is held to a list by walking up its own way, not down the list.

It is its owner's, and an owner is a person or a project (`@<group>`), as a vault's is. What is kept of it is four tables of
the vault service's file: `libraries`, `photo_moves` (what was moved from the pages, for 90 days, so that it can be
taken back), and of each person `photo_reading` (the page they are at in each book) and `photo_ways` (how they read). Removing a library forgets the index and leaves the photos.

A move goes through the one file core (`filecore.py`): never over a name that is taken, never through a link, and only
where the person may write. What could not be moved stays, and the page says which and why.

## 2. Reading and looking

A **worker**, a process of its own, walks the folders when a library is opened (once a minute at most) and once an hour, and
ends when nothing is left. What a page of the site does to the files is known without a walk (§6). For each new photo it

1. reads the file once: when, where and by what it was taken (EXIF; else the date in its name; else the file's own), how large;
2. makes a small picture (jpeg, the short side 256 px, upright, sRGB) in `<data>/photos/<library>/small/`. Of one longer than eight
   times its short side only a part is kept: the middle of a wide one, the beginning of a tall one (a strip of a webtoon);
3. looks at it: a vector of 384 numbers of 8 bits, for which pictures alike point the same way.

It takes first what a page shows and has no picture of yet: the page's request for small pictures says which, its answer names
those still to come (`later`), and the page asks for them again while they are in sight. Then the rest of the folder that is open,
then each folder's first page (its cover), then the photos waiting to be put away, then the newest. That line is put in order once
a run, not for each batch: sorted anew for every 32 photos, a library of 60,000 took three times as long to read. Looking takes ten
times as long as reading, so it begins when every photo has been read. The first walk of a library tells what it has found every
second, so its folders show while it goes on; and a page that stays open asks how far it is (`/now`), not for the library again. It
runs behind everything else (nice 19), one library at a time. A file that ends the process is written down as the one and not opened again until it changes; the page lists the
files that could not be read. A photo that only moved keeps its row and what was made of it. An index that cannot be read
(the machine went off) is begun again.

The **model** is DINOv2-small with 8-bit weights (24 MB, Apache 2.0), a file of the app's build: `model.mjs` fetches it once,
holds it to the digest in `model.json`, and keeps it in `apps/photos/.model/`. Without it — a build with no way out — the
rest works: only the rule by look, the search by a photo and the condition by look are missing, and the pages say so.

| `vault.env` | |
|---|---|
| `PORTAL_PHOTO_THREADS` | how many cores look at pictures: a quarter of the host's when unset; 0: the site looks at none, only people's devices do (§4) |
| `PORTAL_PHOTO_MODEL` | where the model is; unset: in the app's build |

## 3. The policy: a flow the person puts together

Which folder a photo goes to is not one method with settings but a **flow**: blocks with arrows between them, down which each
photo goes one way, from the start to an end. What such a flow is, with its variables and conditions, is no matter of photos and
is told in docs/blockflow.md; here is what a photo adds. There are four kinds of block (`BLOCKS`):

| Block | What it does | Its arrows |
|---|---|---|
| `ask` | asks a condition of the photo | `yes`, `no` |
| `make` | makes a variable: a text put together, found in another, replaced, or a sum | `then` |
| `folder` | names this folder, with variables in it: `만화/{title}/{3:2}권`. One that is there by that name is taken, however its letters are written down; one that is not is made with the move | `then`: more to suggest after it |
| `weigh` | gives every folder a score by its rules, and suggests the highest first | `unsure`: where a photo goes on to when the first is under the block's `level` (or there is none) |

What a photo is told is what the blocks on its way said, in that order; after an `unsure`, what is said further down comes
first and what was weighed too lightly after it, and a folder named there is no surer than what sent the photo to it. An arrow
that leads nowhere is an end. One that leads back is refused, so a photo passes a block once. A block nothing leads to is kept
and does nothing. A policy kept as a list of rules (before 0.25.0) is moved over by the store's step: each folder that was
named outright asks in its turn, then the rules that score stand in one block (`flow_of`).

**What is asked** (`FIELDS`): the name, the look, when, where, which camera, which kind of file, which shape, how large, which
folder it is in, whether a folder is there already; all of them or any of them, and any variable against another. The same
conditions narrow the search. A name or a folder may be held to a **regular expression**, Python's. A short one can take longer
than anybody waits, and the service is everybody's, so it is held to the names in a process of its own that has three seconds
(`names.py`). Large and small letters are the same, and a name's letters are put together first (a Mac writes 한글 down in its parts).

**What a photo says of itself** (`OWN`): `yyyy`, `mm`, `dd`, `hh`, `camera`, `kind`, `name` (without its ending), `number` (the last one in
the name), `folder` (the one it is in, with its way), `width`, `height`.

**What is weighed** is rules, each of which looks at one thing and gives every folder a number from 0 to 1, or says nothing.
None is above the others: the likeness of two pictures is one rule, a date another.

| Kind (`KINDS`) | What it says |
|---|---|
| `near` | the folders the nearest of the photos already put away are in, near **by** (`SIGNALS`): look, time taken, place taken, or the number in the file's name (`IMG_0412` beside `IMG_0410`) |
| `dated` | the folders whose name holds the day, the month or the year of the photo, with some days to spare. `2024-05-01`, `20240501`, `2024년 5월` and `2024/05` are read |
| `used` | the folders the person put photos into lately |
| `named` | the folders whose own name goes with a text (`{name}`, `{title}`): is in it, has it in it, or is it. Spaces and signs do not count; a folder in one that fits counts half |

A rule may be only for photos that hold to a condition. How it counts is the person's: **must** (weight 2, and the folders it
gives 0 are out), **much** 3, **some** 2, **little** 1.

    a folder's score = the sum of weight × what the rule says, over the rules that say something, by their weights

A rule that says nothing (a photo without a place, for a rule by place) is not counted against the folder. When a `must`
puts folders out, the rules by nearness ask again among what is left, so the first and the 2,000th nearest are heard alike.

**The page** (`policy.ts`) has the site's editor of flows (`web/shared/1/blocks.ts`), and brings it what is a photo's (`kit.ts`):
how a folder and the rules are filled in. A block that is being written says of the photos that come to it how many it is
about, and shows a few with what it caught, made or named. Every change is tried at once (below), and each arrow says how many
went by it, each block how often it was right. A photo that waits can be followed down. Nothing is kept until the person keeps it.

The page draws the editor from the tables (`tables()`), so a new signal, field, variable, kind or block is a line in
`photorules.py`, with its words in the locale, and nothing in the page.

Before 0.30.0 a brace in a condition was a letter like any other. The store's step sets those apart (`worded`), and the way back
gives the policy as it was, to the letter; of one that was changed since, what 0.29.0 can say (`unworded`).

**How good a policy is** is measured on the person's own folders, as they change it: `trial` takes 400 photos already put
away, hides each one, asks the policy, and says how often the folder it is in came first and how often among the five shown.
A second number hides with it every photo of the same day, which is what a new day's photos are like. The score from which
the first folder was right 95 times in 100 is what the page calls **sure**: those are marked before the person looks.

**Made for my folders** (`fit`) puts a policy together: from none, the rule that makes it right most often is added, while
one still does; then how much each counts is settled; then conditions that already say a folder ("a name like this → that
folder") are taken from the folders themselves. It is drawn in the editor, and kept only when the person keeps it.

What came of it on one library (42,288 photos in 544 folders, most named by a day or a span of days; 2026-12-29):

| Policy | Its folder first | Among five | First photos of a day: first | among five |
|---|---|---|---|---|
| look alone | 52 % | 70 % | | |
| what a library begins with (look, time) | 80 % | 88 % | 31 % | 50 % |
| what `fit` made (look, the day a little, the month or the next must hold) | 83–86 % | 97 % | 75 % | 94 % |
| look much, month or the next must hold, time a little, day a little | 88 % | 96 % | 74 % | 94 % |

A library of other habits gives other numbers; that is what the trial on the page is for.

## 4. A device's part

A person may let the device they are on do some of the looking (**⋯ › 이 기기에서 살펴보기**; kept by the device). Then

- a photo they search by is looked at there, and only its 384 numbers are sent;
- while a photo page is open and photos are left to look at, the device takes them sixteen at a time, from the other end of
  the line than the worker's.

`look-worker.ts` runs the same model file (ONNX Runtime Web, WebAssembly) in Web Workers: half of the device's cores and three at
most, one on a phone.
Both sides give it the same: the whole small picture squeezed to 224 × 224 (its middle alone put 41 % of the photos
in their folder first by look, all of it 52 %), one picture at a time, with the same arithmetic for the squeezing.

The numbers are not equal to the last bit: over 300 pictures the likeness of the two vectors was 0.992 in the middle and
0.984 at the least, and mixing them moved the results above by less than one in a hundred. So that a device whose
arithmetic is off spoils nothing, every sixteen come with one the site has seen, and a device whose vector of it is less like
than 0.9 is sent away. A person's device sees only photos of libraries they may open, and only the small pictures.

How fast, measured: the server 11 photos a second with one core, 20 with two, 40 with four; a browser about 4–5 a second a thread.

## 5. Folders, and books

**Folders are walked as the tree they are.** A folder shows the folders in it — also one that holds nothing but folders — each
by its first picture, then its own pictures in the order of their names as a person counts (2 before 10, `natural`). The tree
stands beside it. Going up, one stands at the folder one came from. **All** (`?all`) is the other way to see the same: everything
under the folder at once, the newest first; a search is flat as well. The service names only folders that hold photos
(`folders`, in the tree's order); what stands between is made by the page (`tree.ts`).

**A folder is read as a book** when it is one (`books`), when the person has read it so before, or when they say so in its menu.
The reader shows

- one page, two beside each other, or the pages one under another; *automatic* is two where the window is wide enough;
- from the left or from the right: the arrows, a press on the left or right third and a sweep all follow it;
- the whole page, or as wide as the window, moved down in by the wheel or a finger;
- the cover alone, a picture of two pages alone, or — where one page is shown at a time — cut in two.

After the last page stands the next book: the next folder of pictures in the tree's order. **Where the person is** is kept as
they turn the pages, by the page's name, so pages that come in before it do not move it; the folder says it on the cover, and
*read on* goes to the book read last, or to the one after it. **How they read** is kept with the folder a book is in, so all
the volumes of a series are read one way; another series begins as its nearest neighbour in the tree is read. Both are the
person's own: two who read one project's books are each at their own page.

**A zip of scans is a folder of pages** (`photozip.py`): `.zip`, and `.cbz`, which is the same file. It stands in the tree by its
name without the ending, with `zip` beside the count, always a book. It is not unpacked anywhere and never written to:

- The worker reads its list of names when the zip is new or has changed (its size and time, table `zips` of the index), and
  gives each picture a row as `<the zip>/<the way in it>`. From there on a page is a photo like any other: its small picture,
  its place in the order, where a person is.
- A page in full is taken out of it when it is asked for (`GET …/page?path=`), that page alone.
- One folder that holds all of it is left out (`1권.zip` of `1권/001.jpg` … is the volume itself); several are its chapters.
- Names that do not say what letters they are in are read as UTF-8, else as Korean or Japanese Windows wrote them, whichever
  leaves fewer letters that hardly anyone writes. Chinese ones come out as wrong letters; the pages and their order stand.
- Not read, and listed with why among the files that could not be: a zip with a password, one packed otherwise than Deflate
  (or not at all), one that is cut off, one of more than 10,000 pictures (data, not a
  book) or with a list of names over 32 MB; a page over 200 MB.
- Nothing is moved into or out of one. *Show in files* leads to the zip.

`.rar`, `.cbr` and `.7z` are not read: each needs a program of its own.

The address of an open book is the folder's with `&read=1`, so the way back (a phone's, too) closes the book and nothing else.

## 6. The same files in the files app

A photo is a file of the storage place its library is in, and that place is the files app's (docs/files.md §3). So that a person need not
think of which of the two they are in:

**From one to the other.** The photos lend the files' pages what a file is here (`apps/photos/src/parts.ts`, `lens.ts`; docs/frame.md
§1.9), and the folder page draws it (`Lens` of `web/shared/1/folder.ts`) without knowing whose it is: a word beside a folder that is a
photo folder; a picture's own small one in the place of its mark; a folder in one opens here at that folder, a picture at its place
among the others (`?folder=&at=<name>`), a zip as the book it is; and a folder that is in none is made one from its menu. The other way
every photo and folder has 파일에서 보기 in its menu. The address left behind names the photo, so going back is to it. `GET /photos/api/v1/at?place=` says which libraries are in a place, from the
kept rows alone: it is asked with every folder.

**What can be done.** The tree, the covers and the photos are entries of the site's one file view (`web/shared/1/explorer.ts`), given the
library's own names for its folders and the storage's API to act with. So the menus, the dragging, the uploads and the trash are those of
the files app, and a new one there is one here. What is the photos' own: photos moved to another folder go by `POST …/move`, which can
be taken back from 옮긴 기록 for 90 days; and nothing is put into a zip, nor is what is in one changed (`sealed`). A folder with no photo
in it is not shown here, so there is no 새 폴더: a folder comes with what is moved or sent into it.

**What is done is known at once.** The vault service tells the photo folders of every move, rename, deletion and upload its pages make, the
notes' included (`told` in `vault.py`, `Photos.follow`). Rows go with their files, with the small pictures and the vectors (`Index.follow`);
a new file has its row before it is read; only what is in a folder or a zip that came from outside the library waits for the worker. What is
said of a folder by its name goes with the folder (`Kept.follow`, `photorules.renamed`): inbox, leave, books, the folders a policy names (in a
text with variables, those written before the first), a person's place in a book, the list of what was moved — and the library's own folder.
Nothing of it can fail the act itself: the files are where they are, and the next walk sets right what was missed. A walk that was under
way when they were moved has seen what is so no more, or nothing where the library's folder was: what it comes back with is not taken
(`Index.stir`, `meet`), and there is another.

**What no page saw** (SMB, ssh, an agent) is found by the walk, which knows a photo again by its size and time, but not that a folder has
another name. A library whose own folder is not there says so (`there`), keeps what it knows, and is given its folder again (`PATCH {path}`).

## 7. Tried by

`tests/portal/test_photos.py` (the rules, the index, the worker, zips, the API; a model of a few bytes stands for the real one),
`apps/photos/e2e/books.js` (the tree and the reader, on books drawn for it, some of them zips), `apps/photos/e2e/folders.js` (many folders set at once; covers that stay in their squares under names without a space and pictures of any shape), `apps/photos/e2e/chart.js` (the policy's flow, its variables), `apps/photos/e2e/files.js` (the photos and the files' pages over one storage, both ways), `apps/photos/e2e/photos.js` (the pages, with the browser looking at pictures itself; `PHOTO_MODEL=<a build's model
folder>` runs it with the real model).
