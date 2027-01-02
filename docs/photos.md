# The photo folders (src/portal/photos.py, apps/photos)

A person says of one folder of their storage, or of a project's, that it is a photo folder. The page `/photos` then shows
what is in it as photos, folder by folder, reads a folder of comics or of a scanned book page after page, finds photos by a
photo, and says which folder each new one would go to, and which of those put away are in the wrong one, by rules the person puts
together. The photos stay the files they were, in the folders they were in: nothing is copied, and nothing
moves until the person says so. They are the files app's too, and the two are two views of one thing (§6).

| Where | What |
|---|---|
| `apps/photos/` | the app: its pages, its words, its sheet, its tour (`e2e/`) and the model it brings (`model.json`, `model.mjs`) |
| `src/portal/photos.py` | the API (`/photos/api/v1`), which folders are looked after, what was moved. Part of the vault service: that one reaches people's storage |
| `src/portal/photoindex.py` | what is known of a library's photos: a row each, a small picture, a vector. Made from the photos and made again when it is gone |
| `src/portal/photowork.py` | the process that reads and looks |
| `src/portal/photorules.py` | the policy: a flow and a photo in, folders out. Touches no file |
| `src/portal/photonames.py` | what a photo is called in a folder where its name is taken (§8) |
| `src/portal/photoeye.py` | how a person's folders teach the site to look at their photos (§3) |
| `src/portal/blockflow.py`, `variables.py`, `names.py` | what a flow of blocks is, whatever goes down it (docs/blockflow.md) |
| `web/shared/1/whole.ts` | a picture in the whole window, one after another (the files app's too) |
| `web/shared/1/hold.ts` | the hand it is held by, and a book's pages are: closer, moved, swept, pressed |
| `web/shared/1/fine.ts`, `finer.ts`, `finer-net.ts`, `finer-gl.ts`, `fineset.ts` | how it looks there, worked out by the person's own device (§7) |

The app is off until a person adds it (`/apps`), and has no page, process or file for one who has no photo folder.

## 1. A library

A library is a folder of a place the files app shows. **Any folder in it is two things at once**: what is in it is the example of what
belongs there, and is itself asked again and again whether it does (§3). Nothing need be said for that. What can be said is an
exception to it:

- **inbox**: the folders whose photos are no examples and all wait to be put away. At first the folder's own photos, the ones in none
  of its folders. A folder outside the library may be one too (a phone's uploads).
- **leave**: folders that are shown, never suggested, and not asked about.
- **books**: folders whose pictures are the pages of books, with all that is under them (the library itself, when it is chosen
  as one of books). They are not looked at, and nothing is suggested into them (§5). A zip of scans is one without being named.
- **policy**: §3.

What is said of a folder holds for all that is under it, so of folders in one another the page sends the outermost alone. The
settings (`apps/photos/src/folders.ts`) show the folders as the tree they are, and any number of them are picked and set with one
press (`web/shared/1/many.ts`; docs/frame.md §1.7 R19); one request carries the lists, and taking it back is one more. A list
holds up to 5000 folders (`FOLDERS`), and a folder is held to a list by walking up its own way, not down the list.

**Several folders become libraries at once** (`POST /libraries {place, paths}`): the page picks them from a list (R19, R34), from any level of a
storage, and each is one of its own by its folder's name. An owner may have 200. Every page of a library has the way to the list of them
and to the others under its name.

It is its owner's, and an owner is a person or a project (`@<group>`), as a vault's is. What is kept of it is six tables of
the vault service's file: `libraries`, `photo_put` (the photos whose folder was decided and whose files are not there yet), `photo_right` (the photos the person said are where they belong), `photo_moves` (what was moved from the pages, for 90 days, so that it can be
taken back), and of each person `photo_reading` (the page they are at in each book) and `photo_ways` (how they read). Removing a library forgets the index and leaves the photos.

A move goes through the one file core (`filecore.py`): never over a name that is taken (the photo gets another, §8), never through
a link, and only where the person may write. What could not be moved stays, and the page says which and why.

## 2. Reading and looking

A **worker**, a process of its own, walks the folders when a library is opened (once a minute at most, and no more often than twenty
times as long as the walk took) and once an hour, and ends when nothing is left. There is one at a time, and the libraries **take
turns** (`Hands`): one that was worked on for 20 seconds while another waits is told to end, and goes on where it was when its turn
comes again. So a folder of forty zips is read at once, whatever is still to be done for one of 400,000 photos. What a page of the site does to the files is known without a walk (§6). For each new photo it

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
runs behind everything else (nice 19). When all is read, and before it is looked at, it finds the photos that are there more than once (§5); when it is
looked at, it holds what was put away to the policy (§3). A file that ends the process is written down as the one and not opened again until it changes; the page lists the
files that could not be read. A photo that only moved keeps its row and what was made of it. An index that cannot be read
(the machine went off) is begun again.

**A library of 400,000.** What the service holds of a library at hand is its rows as columns (`Shelf`). It is not made again when a few
rows change, which they do every second while the worker goes on: each row has the turn it changed in, and those that changed since are
put in place (`Index._since`; 0.24 s instead of 1.3). The page of all libraries asks each index four small questions (`glance`) and makes no
shelf, and counts are kept until something changed.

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
| `weigh` | gives every folder a score by its rules, and suggests the highest first. `among`: only those in some folder; with `{folder}`, those in the one the photo is in, or, where that has none, those beside it | `unsure`: where a photo goes on to when the first is under the block's `level` (or there is none). `then`: where it goes on to with the folder that was picked, as the variable `picked` |

What a photo is told is what the blocks on its way said, in that order; after an `unsure`, what is said further down comes
first and what was weighed too lightly after it, and a folder named there is no surer than what sent the photo to it. After a `then` it
is the same: `견주어 고르기` → `{picked}/{yyyy}-{mm}` puts a photo into the month's folder of the subject it looks like. An arrow
that leads nowhere is an end. One that leads back is refused, so a photo passes a block once. A block nothing leads to is kept
and does nothing. A policy kept as a list of rules (before 0.25.0) is moved over by the store's step: each folder that was
named outright asks in its turn, then the rules that score stand in one block (`flow_of`).

**What is asked** (`FIELDS`): the name, the look, when, where, which camera, which kind of file, which shape, how large, which
folder it is in, whether a folder is there already; all of them or any of them, and any variable against another. The same
conditions narrow the search. A name or a folder may be held to a **regular expression**, Python's. A short one can take longer
than anybody waits, and the service is everybody's, so it is held to the names in a process of its own that has three seconds
(`names.py`). Large and small letters are the same, and a name's letters are put together first (a Mac writes 한글 down in its parts).

**What a photo says of itself** (`OWN`): `yyyy`, `mm`, `dd`, `hh`, `camera`, `kind`, `name` (without its ending), `number` (the last one in
the name), `folder` (the one it is in, with its way), `picked` (the one a block that weighs came to), `width`, `height`.

**Into the folder it is in.** `{folder}/{yyyy}-{mm}` divides a folder: what is in `제주` goes to `제주/2024-05`. A policy is asked
of photos again when they have been sorted by it, so there it has to say the same: a photo in `제주/2024-05` stays, and one of May
in `제주/2024-06` goes to the folder beside it, not into another inside (`_inside`). What such a text makes is known by its shape: the last
folders of the way are taken off first when they look like it (four digits for a year, a camera there is, the words as they stand).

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

**The page** (`policy.ts`) has the site's editor of flows (`web/shared/1/blocks.ts`; how it is drawn and laid out by hand is in
docs/blockflow.md), and brings it what is a photo's (`kit.ts`):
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

### The round that goes on

Sorting is a circle: a few photos are decided, what was decided speaks for the rest, the rest is said anew, and there is always a next
photo worth asking about. Four things keep it going.

**What waits is asked about as a whole** (`pool` in `photos.py`, `guess` and `kin` in `photorules.py`), and stands in the order in which a person can do something
about it, not by its time:

| Kind of group | What it is |
|---|---|
| `folder` | the policy names a folder, the sure ones first |
| `kin` | photos like each other, taken within a month of each other, for which no folder is likely (`MAYBE`): three at the least (`KIN`). One press makes a folder of them; its name begins as the person's other folders do (`begins`), and the nearest folders there are stand beside |
| `weak` | a folder that is hardly one; or one that a **must** of the policy puts out though the photos like these are in it, and then that rule is named |
| `none` | nothing is known of it: it is like nothing, or was not looked at yet |

Of up to 400 waiting photos (`DIRECT`) this is worked out as the page asks. Of more the worker does it and keeps it (table `guess`), and after a change asks anew only those
it concerns. It does so **before it reads on, and again and again between** (`between` in `photowork.py`: once ten times as long has gone by as it took, and a minute at the least), for reading a large
library and looking at it takes days. What is kept is the word of **one policy** (`photorules.told`: the policy, the folders photos come to, those left alone): once that is another, nothing of it is shown or
gone by, in whichever process it is noticed first, and a worker that still has the one before can write nothing more. Until the worker comes to them, 400 more are asked about each time the page asks, and
the rest are said to be still to come (`later`), not to be unknown; an open page takes them in as they are asked. **확실한 것 모두 정하기** takes all that are sure, not only the 120 of a folder that are
shown. With 370,000 photos of which 20,000 wait, a policy that was changed has its first word after 2.6 s and the last after 36 s (four threads, 2027-01-02, made-up vectors). 60,000 photos of which 20,000 waited took 22 s the first time and 8 s after 20 were decided, with four threads (2027-01-01, made-up vectors). Before 0.42.0 only the 600
newest were asked about, and the ones without a folder stood before the others.

**What is decided counts at once, and is not on the disk yet** (table `photo_put`). `POST …/decide` says where photos are to go; from then on they are examples of
that folder, also of one that is not there (`Shelf.placed`), and are asked about no more. The files are where they were. The pile **정한 것** shows them by from where to where, each can be
undecided, and **디스크에 반영** (`POST …/apply`) moves them, a thousand at a time under one number, by the same way as every move (§8). Taking that back brings the files back
and the decisions with them. When nothing decided is left the page goes on to what waits, its tab and its address with it. A photo that is moved or renamed elsewhere takes its decision along; one that is moved into that folder by hand has none any more.

**When nothing is plainly out of place, the doubtful ones are next** (`DOUBT`): those for which another folder is ahead at all, the largest difference first. The page says how many of the last
40 answers (`ANSWERS`) sent a photo elsewhere, and when that is one in ten or fewer, that one may stop here.

**An answer is kept.** One that was said to be where it belongs is not asked about again (below).

### What was put away, asked again

A policy is run over the folders as a mailbox's rules are over the mail that is in it: in place, as often as one likes. Of every photo in an ordinary folder the worker asks the policy where it would put it, had it not been put anywhere yet, the photo
itself taken out of what the rules see (`photorules.judged`), and keeps the folder that came first, how much that had of it, how much
the one it is in had, and which rules spoke for the first (`judged` and `asked` in the index).

**What is said follows the folders.** Each folder is what is in it, so what was said of a photo holds only while the folders stay as
they are. The index counts, folder by folder, the photos that came, went or look otherwise (`stirred`, by triggers, so that whatever
writes a row is counted), and the worker, which is told of every move on any page of the site, asks in rounds (`photowork.judge`):

- **at once** those it concerns: the photos that moved, those that are in such a folder or were sent to one, and all that are shown as out of
  place, these first;
- **all of them**, with an eye taught anew: when the policy or what the folders are for changed, when more than one in fifty moved
  (200 at the least; no sooner than 3 times as long after the last time as that took), when the person asks for it (**모두 다시 매기기**), and else once 20 times as long has gone by as asking all of them took
  (`AGAIN_AFTER`). A library of 40,000 takes 11 s with four cores and is asked whole at most every four minutes; a small one each time.

What was said before stays on the page until the photo is asked again, and a round that is cut short goes on where it was. Before 0.41.1 the
moved photos were counted anew in each run, so one who moved fewer than 200 at a time never had the others asked again, and was sent
on to folders that were empty. On the page the groups are asked for anew after each move and when the window is come back to; one that is
what it was stays as it stands, and so does one somebody is picking in. The suggestions for photos that wait are told of above. How good the policy is on what is put away, from which comes what is called sure, is counted anew after each whole round.

It is **out of place** (`STRAY`) when another folder came first with three times what its own has, and with as much as that folder has of
its own photos, one with another — 0.7 at the most, 0.3 at the least. So a folder whose photos are hard to tell asks for less than one
whose photos are all alike (after Northcutt, Jiang and Chuang, *Confident Learning*, 2021). A folder that a block names outright counts
as it was named; what was weighed before a `then` does not speak against what it led to. One in a folder of three photos or fewer is not
named by likeness: nothing there says what belongs.

**Why is said.** A group says by which rules it was put together and how much the two folders have of its photos; **근거 보기** (`why.ts`,
`photorules.because`) says of one photo what each rule gives either folder, how many of the photos near it are in each, and shows
those of each that are most like it. It is asked of the folders as they are then.

The page **정리** has these piles: what waits; what is out of place, together by from where to where; the photos that are there twice
(§5); what was decided, while there is any; and a folder sorted again, from the folder's menu, everywhere or only into the folders in it. In each group one press decides for all that
are picked, or says of them **지금 폴더가 맞음**: that is kept (`photo_right`), goes with the folder when it is renamed, ends when the
photo is moved, and the photo is not asked about again. So it is for a photo the person put into another folder than the policy said.

### What the folders teach

What the model sees in a picture is 384 numbers made to tell any two pictures of the world apart. A person's folders differ in a few of
them, and within a folder photos differ in others that say nothing of where they belong. So before the photos are judged, the folders
teach the eye (`photoeye.py`): the directions in which photos of one folder scatter are pressed together, and the 96 are kept in which the
folders lie furthest apart (Fisher's linear discriminant, the classes being the folders). There is no training in rounds: it is worked out
at once, 1.8 s for 400,000 photos, by the folders as they stand; and once photos were put right it is worked out anew, from purer ones. It is
used by the rule by look, there alone, and only where photos it was not taught by find their folder by it more often. The search by a photo
stays with what the model sees. A trial asks of an eye that was not taught by the photos it asks about.

Tried on two public sets, a quarter of the photos asked, and with one photo in twenty put into another folder on purpose:

| | Folders | First folder right: the model | taught | Misplaced ones found | of what was named, misplaced |
|---|---|---|---|---|---|
| Caltech 101 (8,677 photos) | 101 | 93.4 % | 97.1 % | 95 % | 87 % |
| Oxford flowers (8,189) | 102 | 99.8 % | 99.8 % | 99 % | 96 % |

(Some folders of the first hold the same things under two names, faces and faces cut close, so some of what it names there is no mistake of its own.)
Judging all of 400,000 photos takes six and a half minutes with four cores, behind everything else.

Before 0.33.0 a `weigh` knew neither `among` nor `then`. The store's step adds them, saying nothing (`led`), and the way back gives
the policy as it was, to the letter, or what 0.32.0 can say of one that was changed (`unled`).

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
- at its end the next book, by its cover — or, where that looks the same as the cover of the one that was read (a series whose every
  part begins with one page), by the first page of its own (`faceOf` in `book.ts`);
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
- Not read, and listed with why among the files that could not be: a zip with no picture in it (one that holds zips, say), a zip with a password, one packed otherwise than Deflate
  (or not at all), one that is cut off, one of more than 10,000 pictures (data, not a
  book) or with a list of names over 32 MB; a page over 200 MB.
- Nothing is moved into or out of one. *Show in files* leads to the zip.

`.rar`, `.cbr` and `.7z` are not read, each needs a program of its own; they are listed there too, so a folder of them does not look empty for no reason.

The address of an open book is the folder's with `&read=1`, so the way back (a phone's, too) closes the book and nothing else.

### Photos that are there more than once

**A photo is its picture, and two are the same when every bit of it is** — not when they look alike or show the same thing, and not only when the
files are the same to the last byte. Beside the picture a file says when, where and by what it was taken, which way up it is shown and by which profile
its colours are meant, and has room for words, small pictures and a film on its end; a program that sends it on may leave any of that out or write it anew. None
of it has a part in this, nor has the name, its ending, the folder or the time of the file. One that was made smaller or pressed again has other bits, and is another photo.

The worker finds them in two steps (`photowork.py`), and opens as little as it can:

- **The same file** (`same`, `hashed`): only files as large as another are opened, first the 64 KB at either end, and to the end only those that are alike
  there (BLAKE2). What the two ends came to is kept of a file that was read whole too (`ends` in the index), so that a copy that comes later, or is read in
  another batch, is held to those that were found before it.
- **The same picture in another file** (`pictures`; table `faces`): each file is opened once, where its picture's own data begin: what the picture is made of and the first 64 KB of it,
  with all that stands beside it passed over (`begins`: JPEG, PNG, WebP). Those that begin alike, and those whose small pictures are the same (so the other kinds of file are
  found too), are unpacked and held to each other point for point (`pictured`), as the file holds them, before they are turned. It takes a second at a time, between what comes in and what is looked at.

One that could not be read, because it was being moved, is tried again in the next run. Two zips are the same when the files are.

Of a PNG that was made of a JPEG the points are the same as well, but it begins otherwise, and its small picture is mostly not the same to the last bit (a JPEG is opened at a part of its size for
it): it is found only where the photo is small.

The pages of a book are left out: a book has its empty pages. Zips are not, so a library of books has this pile too, and no other.

The page shows them in sets with the one that would be kept: by one rule for all (the one that says the most of itself — when, where, by which camera — and of
those that say as much one in a sorted folder; or one in a sorted folder, the oldest, the one with the shortest way), or another by a press on its mark. Where the files of a set differ, each says what is written in it. One press sends all the others to the trash of the storage (`Storage.discard`), a thousand at a
time, each looked at once more first: one that is not what it was stays. It is a move like any other, and taken back like one. Photos that are
nearly alike are no matter of this: the search by a photo finds those.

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
in it is not shown here, so there is no 새 폴더: a folder comes with what is moved or sent into it. Folders and photos are picked
together (a folder by its way with a stroke before it), and go, or are deleted, together, and come back together. A cover is carried by
a mouse at once as long as nothing is picked, as its row in the tree is; a folder that 폴더 찾기 found is that row (`found`).

**Where a photo goes that is moved by hand** is asked of the policy whether or not it waits, and whether or not anything is wrong with where it is
(`POST …/offers`, `offered` in `photorules.py`, `offer.ts`). Only what waits and what is out of place had suggestions before, for only 정리 asked. The
window a folder is picked in (`web/shared/1/into.ts`) has first the folders the policy names, the one it is in among them, which cannot be picked;
where that one is the first, those it would go to if that folder were not (지금 폴더가 아니라면); then the folders photos were put into lately;
then all of them. Of more than `SPOKEN` photos as many are asked about, evenly among them, and the window says of how many a folder is said.

**One hand.** A photo is the same cell wherever it stands (`cell`, `hand` in `lib.ts`, over `web/shared/1/picks.ts`; docs/frame.md §1.7
R34): in the grid, among the pages of a book, in the piles of 정리, among the photos that are there twice, beside a policy, and where a folder is spoken for.

| What the hand does | The person is not picking | The person has begun to pick |
|---|---|---|
| a press | it is seen large (a book: read from there) | it is picked, or let go |
| its mark, at the corner | it is picked; where all come picked (정리), let go; where one is (똑같은 사진, the one followed down a policy), that one | the same |
| a drag over them | they are picked, from where it began (정리: let go) | from one that is not picked: more are; from one that is: they are carried to a folder (정리: let go) |
| a drag that stays over a folder | the one it began at is carried there | all that is picked is |
| a finger's long rest | it is picked, and drawing on picks to there | on one that is picked: its menu, or it is carried; sideways, without the rest, picks |
| Ctrl, Shift, Ctrl+A, Esc | one more; all from the last one to it: picked where that one was picked, let go where it was let go (where all stand so already, the other way); all; none | the same |
| two presses, the glass at its corner, the menu's first line | | it is seen large, and the pick stays |

**One menu.** A right press, a long one and the sign at its corner give the same (`menuOf`): 크게 보기; what the page it stands on is for (in 정리 where it goes, of two the one that
is kept); then 내려받기 and 옮기기…; 폴더에서 보기, 비슷한 사진, 파일에서 보기; and apart, 지우기… where it can be done. In the folders' own page it is the files app's menu with 크게 보기 before it,
in the same order (docs/frame.md §1.7 R39).
Once the person has begun to pick, a menu opened on one that is picked is for all of them, and says how many (`several` in `sort.ts`, `menuOf` of the file view): where the policy would have
them, another folder, right where they are, a download, the trash. In 정리, where all come picked, one that was taken out opens it for all that were; before
anything was taken out a menu is for the one photo, with what can be done with the whole group below. What was decided (정한 것) comes with none picked, and is picked and sent elsewhere or undecided the same way.

**One window.** A photo and a page of a book are seen in the same one: 보기 다듬기, 옮기기 (`M`), 비슷한 사진, 파일에서 보기, 지우기, 내려받기, 전체 화면 (`F`), 닫기, in this order (`actsOf`), and on a phone as many of them as a line holds; a page is moved or deleted from among the pages of its folder. A book has
besides what only a book has: how it is read (from which side, how many pages, how wide), its slider, and the next volume at its end. In 정리 the window has the answers too, each with a key (`Y` into the folder, `C` right where it
is), and goes on to the next photo.

**The list of photo folders** has a menu on each (a right press, a long one, the sign at its corner; `libraries.ts`): open it, sort it, bring what was decided to the disk, its policy, its name, whether it is of
books, look through it again, show it in the files, and off the list.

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

## 7. How a picture looks

In the whole window and in the reader of books **보기 다듬기** has what is seen worked out by the graphics of the device it is seen on
(WebGL 2, `web/shared/1/fine.ts`). The file stays as it is, nothing is sent, and the site does nothing for it. With nothing chosen none of it is
there. What was chosen holds for the next pictures, on this device, apart for pictures and for books.

- **Larger and smaller**: nearest, bilinear, bicubic (Catmull-Rom), Lanczos (3). Made larger in the colours as they are written down, smaller
  in the light itself, from the level of the picture that is at most twice as fine.
- **Light**: light, shadows, contrast, colour, warmth, sharpness, and from its darkest to its lightest.
- **Colour maps** of its brightness or of one colour: grey, negative, viridis, magma, inferno, cividis, turbo, ice.
- **For scans**, folded away: the paper white, with the shade of a fold or a lamp taken off it; warm or dark at night.
- **AI** (`finer.ts`): what is seen larger than it is, is drawn by a small network, a piece of 176 px at a time, the middle first. What it draws
  is likely, not what was there, and the page says so. Nine are offered by what they are for (`web/larger.json`; the page's words for them are in `fineset.ts` `SAYS`):

  | id | For | Who made it | Times | Layers × numbers | MB |
  |---|---|---|---|---|---|
  | `photo` | noise and compression out, outlines firm; how much noise goes is set (two files, mixed) | Real-ESRGAN general v3, BSD-3-Clause | 4 | 34 × 64 | 4.9 |
  | `photo-near` | compression out, else as it is | Philip Hofmann, 2xNomosUni_compact_multijpg_ldl, CC BY 4.0 | 2 | 18 × 64 | 1.2 |
  | `photo-clean` | fine detail of a clean photo | the same, 4xLSDIRCompactN3 | 4 | 18 × 64 | 1.2 |
  | `photo-strong` | texture into a blurred one | the same, 2xNomosUni_compact_otf_medium | 2 | 18 × 64 | 1.2 |
  | `drawing` | smooth lines, even faces | Real-ESRGAN animevideo v3, BSD-3-Clause | 4 | 18 × 64 | 1.2 |
  | `drawing-pressed` | comics smeared by JPEG | Philip Hofmann, 2xHFA2k_compact_multijpg, CC BY 4.0 | 2 | 18 × 64 | 1.2 |
  | `drawing-near` | a clean drawing, as it is | ArtCNN R8F64 (João Chrisóstomo), MIT | 2 | 27 × 64 | 1.9 |
  | `drawing-light` | the same, the lightest | ArtCNN C4F32, MIT | 2 | 7 × 32 | 0.1 |
  | `drawing-sharp` | the same, smeared lines tightened | ArtCNN C4F32 DS, MIT | 2 | 7 × 32 | 0.1 |

  Left out: those that may not be used for gain (NC), one for scanned pages (1x-Book-Compact) that turned small letters into others, and two whose colours came out of a made-up
  drawing other than they went in (2xHFA2kCompact, 4xDrawimation-compact). **Another one** of the two shapes the build knows is an entry of `larger.json` and its two words in `SAYS`; an id stays what it is, since it is kept on the devices.
- The build fetches them from those who made them, each by its checksum (`web/scripts/larger.mjs`), reads names and numbers of the PyTorch or ONNX file without running any of it, and goes without
  those it cannot have. What they are given away under goes with them (`web/larger.LICENSE.txt`), and the sheet names who made the one in use.
- **Two ways to the graphics**: WebGPU (`finer.ts`; in 16-bit numbers where the graphics have them) and WebGL 2 (`finer-gl.ts`) for a browser that has not that: Firefox on Android (Mozilla's bug 2077114, open on 2027-01-02), Chrome on some phones.
  Each network was held to what PyTorch and ONNX Runtime make of its makers' file, on a piece of 72 × 64: by WebGPU 1 of 255 off at the most, in 16 bits 5, by WebGL 2 3, in Chromium and in Firefox 162 on Linux alike, with a processor in the place of the graphics. Where a device has both, the first pieces are
  drawn by turns and the faster way is kept (`localStorage` `finer:way`); the sheet can say one. What is drawn of a small known picture is looked at first: a way that comes out wrong is not taken. No phone was at hand.
- **Set** on the device: how much of what the network draws is seen (over the picture made larger plainly); whether it is used also where a picture is seen smaller than it is; whether the next page, or the pictures beside, are drawn when
  what is seen is done (as much as a third of the room that is held).
- The original while a button is pressed, and a PNG of the whole picture as it looks.

## 8. A name that is taken

A photo that is moved to a folder where its name is taken gets another (`src/portal/photonames.py`); the file that is there stays as it is. The
name is a text with the photo's variables in it, as a policy's folders are (§3), and `{n}`, the first number that is free, from 2. Each
photo folder has its own (`libraries.taken`): one of `RULES`, or one the person writes, in the settings, where each rule shows what it
makes of a photo there is (`names.ts`). One of them is to have no other name: then the photo is left where it is.

- A text without `{n}` gets one at its end when that name is taken too; one with a variable the photo does not have is no name, and then it is
  `{name} ({n})`. The ending stays. A name longer than a folder can hold is cut in its own part, not in what the rule adds.
- **Large and small letters tell two names apart**, as on the site's disks: `Abc.jpg` comes in beside `abc.jpg` under its own name. The two ways
  a syllable is written down do not: the disk keeps them apart, but to the eye they are one name.
- Over SMB the disk's names are served as they are where the share has `case sensitive = yes` (smb.conf; `auto`, its default, is `no` to Windows).
  Which of two such files a program on the other side then opens is its own matter.
- Taking a move back gives the photos their old names; where one of those is taken meanwhile, the rule is asked again.

## 9. Tried by

`tests/portal/test_photos.py` (the rules, the index, the worker, zips, the API; a model of a few bytes stands for the real one),
`tests/portal/test_photos_names.py` (a name that is taken, §8),
`tests/portal/test_photos_again.py` (what was put away asked again and what is said of it following the folders, what the folders teach, a shelf brought up to date held to one made anew, files that are the same, turns),
`apps/photos/e2e/again.js` (the piles, several folders at once, the way to the others), `apps/photos/e2e/follows.js` (suggestions that follow the folders and say why, a name that is taken, large and small letters in a condition), `apps/photos/e2e/fine.js` (how a picture looks, by its dots on the screen; the networks by both ways, held to the same worked out plainly, and how they are chosen and set),
`apps/photos/e2e/books.js` (the tree and the reader, on books drawn for it, some of them zips), `apps/photos/e2e/folders.js` (many folders set at once; covers that stay in their squares under names without a space and pictures of any shape), `apps/photos/e2e/chart.js` (the policy's flow, its variables), `apps/photos/e2e/files.js` (the photos and the files' pages over one storage, both ways), `apps/photos/e2e/places.js` (the list and the page where they were left, a folder that was found, the window a folder is picked in with 260 of them and what is offered in it, the menus held to each other, folders and photos picked together), `apps/photos/e2e/photos.js` (the pages, with the browser looking at pictures itself; `PHOTO_MODEL=<a build's model
folder>` runs it with the real model).
