# The books (apps/budget)

What was planned to be spent and what was, `/budget`, read from the tables of a vault's notes. There is no store of its own and nothing is
declared: a note with such tables is a book, whoever wrote it and in whatever form, and what is written from the page goes into those
tables. A row changed in Obsidian and one written here are the same row.

| | |
|---|---|
| `apps/budget/` | the page and the widget |
| `src/portal/tables.py` | the tables of a markdown text, read and written in place |
| `src/portal/money.py` | what a table says of money: which it is, which column is what, what each row comes to; a typed line, a pasted statement |
| `src/portal/given/money-tables.toml` | the words it is known by, in Korean and English. One more word is one more word there |
| `src/portal/budget.py` | the service, in the notes' (`/budget/api/v1`, audience `vault`) |

## 1. A book

A folder of a vault that has notes with tables of money in them. A folder that only says when (`2026`, `2026년`, `12월`) is not one: its
notes are of the book above it. So `가계부/2026-12.md` and `가계부/2026/12월.md` are of `가계부`. A project's vault is its members' and so are
its books. The page lists the books there are and opens the one looked at last; `?book=<vault>/<folder>&at=2026-12&span=year`.

What a table is about in time is read from its note's folders and name, then from the headings over it, the nearest having the last word:
a note a month, a note a year with a heading a month, or one that goes on over the years are all read. A row is of the month its day is in.
What says no year (`12월`, `12/3`) is of the last one before the note was written, whenever it is read.

**A plan** is of a month, of a year, or names neither. Held against a month: that month's; where it has none, the one that names no time.
Held against a year: the year's; else its months' added up. Against all there is: the one that names no time; else all of them. The page
opens on what the plan is for: a month, a year, or, in a project whose plan names no time, all of it.

## 2. How a table is known

The site itself writes a note a month with two tables, the plan (분류, 금액) and what was spent (날짜, 분류, 내용, 금액). It reads any.

1. **What stands in the cells.** Every cell is tried as an amount and as a day. An amount: `12,000`, `12,000원`, `₩12,000`, `1.2만원`, `3만 5천`,
   `(12,000)`, `△1,200`, `$12.50`, `1.234,56`. A day: `2026-12-03`, `26.12.03`, `12/3`, `12월 3일(목)`, `3일`, `Dec 3`, `[[2026-12-03]]`,
   with an hour or a weekday beside it. Which of `3/12` is the month is told by the whole column and by the month the note is of.
2. **What the headings say.** `이용일자` ends in 일자, `가맹점명` has 가맹점 in it. What is in brackets is left out, but for a currency.
3. **Both together, over the whole table.** Each part (day, category, words, amount, out, in, which way, state) goes to one column so that
   all of them fit the best. So 항목 is the words where there is a 분류 beside it, and the category where there is none (unless hardly two of them are the same); columns stand in
   any order, and a table with no headings at all is read by its cells. A column whose heading says something else (잔액, 승인번호, 단가) is never
   taken for the amount.
4. **A plan, or what was spent.** What the heading or the line right over it says; else its columns (one called 예산 is a plan, one of days is
   not); else what stands further out. A table of categories and amounts that says nothing, beside one of what was spent, is the plan.

A table with 예산 and 집행 side by side is both; its sums give way to rows of what was spent, where the book has them for that time. A column of
출금 and one of 입금 are each their way. Where most amounts are below nothing, those are what was spent, as banks write it. A row that adds up
the others (합계, 소계, Total) is none of them, and is compared with what they come to. A row crossed out (`~~`), or whose state says 취소, is not
counted. An empty day is the one above it. Without a column for the category a `#tag` at the end of the words is it.

**What cannot be told is said**, above the bars: a row whose amount or day could not be read; a sum that does not come to what its rows do;
a table that may be a plan or not; a column that was taken where another would have done as well. The last two are answered there with a press, and
the answer is written into the note, as a heading over the table or as the usual word before the column's own (`금액 (결제 A)`), so that it is
seen in Obsidian and nothing is remembered elsewhere. `읽은 표` at the foot of the page says how each table was read.

A note is not a book for having numbers in it: they have to say that they are money, by the column's heading (금액, 출금), a currency, or what the
table, its note or its folder is called (예산, 가계부). A plan, a target or a use of something else, as notes of a laboratory have, is none, and `$-1$` is mathematics. Two currencies are never added; the one most used is the book's, and the others are named beside it.

## 3. How it is written

A row goes into the table of its month: one that is of that month, else one that has rows of it, else one that goes on over the months; where
there is none, the note of the month is begun. It is called as the others are (`2026-12.md`, `12월 가계부.md`, `2026/12월.md`) and has the tables of the
last month before it, with their headings, their columns and the plan, and no rows of what was spent.

In the table it stands by its day where the others do (the newest first, if so), in an empty row left at the end, before the row that adds
up. The day and the amount are written as the column writes them (`12/3` or `2026.12.03`, `12000` or `12,000원`). Every other character of the note
stays. A row that added up right does so again; one that did not is left as it is.

A row is changed or taken off by its line and what stood in it: where the note changed meanwhile it is looked for, and refused with `412` where it
is not there once. Every write answers with the notes as they were, and `undo` puts them back if nobody has written since.

**A typed line** (`점심 12,000 식비`, `어제 택시 만원`, `+50000 용돈`) and **a pasted statement** (from a sheet, a bank's page, a CSV) are read by the
same reader and shown before they are written. A category that was not given is the one last given to what is called the same. A row that is there
already (its day, its amount, its words) is not written again unless it is picked.

## 4. The API (`/budget/api/v1`)

Every request but the first names `vault`, `folder` and `today` (the person's day: the service does not know where they are).

| | |
|---|---|
| `GET /books` | the books, and the vaults a new one may be in |
| `GET /book?span=month\|year\|all&at=2026-12` | by category what was planned and spent, with the rows; what could not be read; the tables as they were read; each month |
| `POST /read` `{text, take?}` | a line or a statement, read. `take`: the column that is the amount |
| `POST /rows` `{rows: [{day, category, what, amount, side}]}` | written |
| `PATCH /rows` `{path, line, was, to}` · `POST /off` `{path, line, was}` | changed; taken off |
| `PUT /plan` `{at, span, category, amount, side}` | what is planned for a category; `null`: it is planned no more |
| `POST /month` `{at}` | the note of a month, begun |
| `POST /say` `{path, line, was, column, role}` | what a table is (`column: null`; `plan`, `spent`) or a column of it |
| `POST /undo` `{undo}` | as an answer gave it |

Only notes of the book named are written. Which notes have tables of money is kept beside the vault's index and made again for a note that
changed (`money.READER` is one more whenever notes may be read otherwise than before), so a vault is read whole once. A model has no way in here: it
reads and writes the notes themselves (docs/vault.md "Within a model's reach").

## 5. Tests

`tests/portal/test_money.py`: amounts, days and names as they are written; tables in many forms; what cannot be told; garbage.
`tests/portal/test_budget.py`: the books over real files; in each form a row is put in, read back and taken off, and the note is to the letter what it
was. `apps/budget/e2e/budget.js`: the page on the service itself (`budget-host.py`).

## 6. What comes next

Rows from mail (docs/mail.md) offered for writing. A receipt linked from a row. Sums in a note's own cells, as a sheet has them.
