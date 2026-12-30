# Flows of blocks

A person says what is to be done with their things by putting blocks together: a condition that sends some one way and the
rest another, a value found out or made, what comes of it. The photo folders' policy was the first of them (docs/photos.md §3);
what is said here is what any place of the site can have, and knows nothing of photos.

| Where | What |
|---|---|
| `src/portal/blockflow.py` | the engine: what a place declares (`Kit`), a flow read, walked, tried, and told to the page (`tables`) |
| `src/portal/variables.py` | texts with variables in them, the forms a value can take, how two texts compare, sums |
| `src/portal/names.py` | regular expressions held to texts, in a process of its own that has three seconds |
| `web/shared/1/blocks.ts` | the editor: the drawing, the block that is picked, taking back |
| `web/shared/1/chart.ts` | the drawing, laid out by itself |
| `web/shared/1/conditions.ts` | conditions as rows; also by themselves, for a search or for what mail is received (docs/mail.md), where there are no variables |
| `web/shared/1/words.ts` | the field a text with variables is written in |
| `src/portal/static/blocks.css` | their sheet, which an app that has a flow wears |
| `tests/portal/test_blockflow.py`, `web/e2e/blocks.js` | both held to a place that is made up: letters put into boxes |

## Variables

What a block finds out goes down with the thing, and can be put into **any text below it**: a name to compare with, a regular
expression, a folder, a sum. A condition can also ask about a variable itself. The model is Apple's Shortcuts, where what each
step gives is there for all the later ones.

A thing's variables are

- what it has of its own (`Kit.own`: of a photo the year, the camera, the folder it is in);
- what the brackets of a **regular expression** caught, by number (`{1}`) and by name (`(?P<title>…)` is `{title}`), once the
  condition it stands in held;
- what a **make** block made.

A name that comes again stands for the last one on the way, and one that was caught or made comes before the thing's own.

| Written | Is |
|---|---|
| `{title}` | what the variable holds |
| `{3:2}` | the same in a form (`variables.FORMS`): `n` a number (002 → 2), `2` and `3` so many digits, `a` the first letter, `c` its first sound (ㄱ, A), `low`, `up` |
| `{{title}}` | the letters `{title}` |
| `{$1}` | in a regular expression, the variable 1: there `{1}` is how many times. A brace after a backslash is a letter |

In a regular expression a variable stands for itself (`.` in it is a dot), in a pattern of `*` too. A text one of whose variables
holds nothing is no text: a condition with it does not hold, and no folder is named by half. So "is not {title}" does not hold
either where there is no title; `none` asks for that.

**Comparing** (`variables.CHECKS`): two numbers compare as numbers (002 is 2), anything else as a person puts names in order
(9권 before 10권, 2024-5-1 before 2024-05-12). Large and small letters are the same, and so are the two ways a syllable can be
written down.

**Making** (the block `make`): a text put together; what is found in a text by a regular expression (the first bracket that
caught, or all that matched); a text with what is found in it replaced; a sum of numbers with `+ - * / // %` and brackets, which
is read by the engine and never run. What cannot be made is nothing.

## What a place declares

```python
KIT = Kit(
    fields={"subject": Field("Subject", compare("has", "starts", "re"), texts=lambda s: s.subjects),       # compared as all texts are
            "pages": Field("Pages", {"least": Op("{} or more", "number", lambda s, v: s.pages >= int(v))})},  # asked of all at once
    own={"from": Own("From", lambda s, rows: [s.senders[r] for r in rows])},
    blocks={"ask": ASK, "make": MAKE,                                                                       # everybody's
            "box": Block("Into a box", "…", {"then": "next"}, {"box": Param("Box", "text", empty="Name a box.")}, run=box)},
    types={})                                                                                               # kinds of value of its own
```

A field, a signal, a variable or a block more is a line in such a table, with its words in the locale, and nothing in the page.

- `Param.type` is one of `TYPES` (text, regex, number, date, choice, name, sum, where) or the kit's own, which says how it is read
  (`Kit.types`) and, on the page, how it is filled in (a `Drawer`). `only` hides one until another is chosen, or until an arrow
  leads on; `empty` is what is said while it is not filled in.
- `Block.run` gets the things that came to it and says which leave by which exit. `shows` says what it makes of each, which the
  page asks while the block is being written; `gives` names the variables below it; `quick` is the exit all take when only the way
  to another block is asked, for a block that costs much (or the first of its exits that leads there), and `skip` says what it is taken to
  have come to then.
- The things are whatever the kit's functions take, with a length and `keep(key, make)`. A condition without variables is worked
  out for all of them at once and kept; one with variables is asked of those that came to it.

A flow is kept as `{start, blocks: [{id, kind, …what was filled in, …exit: id}]}`. `read` takes it from a page and gives it back
whole, or says what is wrong and in which block. An arrow that leads back is refused; a block nothing leads to is kept.

On the page, an app brings its drawers and hears of changes:

```ts
const flow = editor({ kit: { tables, thing: t('편지'), drawers }, flow: kept, counted, way, changed, drawn, tried, foot });
```

`tried` answers for the block that is being written: which of the things that come to it it is about, and what its variables
hold in an example. These examples stand beside the variables that are offered. `changed` is called when the flow says something
else and can be read. A variable that gets another name has it in every text below.
