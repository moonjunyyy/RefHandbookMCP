# The tests, and which of them to run

```sh
python3 tests/touched              # the suites of Python that what changed reaches
npm run build -w apps/budget       # … what was changed of the pages, built
sh web/e2e/run.sh                  # the screens' suites that what changed reaches
python3 tests/touched --list       # which, and why: nothing is run
python3 tests/touched budget       # of those with the name in their path
python3 tests/touched --all        # every one (sh web/e2e/run.sh --all): once a night on dev, not for each branch
```

A suite is a file: `tests/*/test_*.py`, or a script of `web/e2e` and `apps/*/e2e` that no other script asks for. It is run in a
process of its own, and while it runs what it touches is written down (`tests/touched/record/`): each function it enters, each file it
reads, each folder it lists, in the processes it starts too. That is kept with how it ended. A suite is **due** when no run that is kept
passed on all of that as it stands in this tree. So:

- a change in `portal/money.py` runs the three suites that enter what was changed, and one in a paragraph of a document none;
- what passed once is not run again on the same code, whichever tree or conversation it was;
- a suite that fails, on code this branch did not change, is said to be the base's (`not this branch's`) and not run again.

## What counts as a change

| of | it is |
|---|---|
| a function | its own text without comments; not that of the functions within it, which are entered by themselves |
| a constant | of the suites that enter a function that names it, or what is made of it; a word of a table of words is a constant of its own |
| the rest of what runs when a module is imported (a class and its fields, a decorator, a call) | of every suite that imports the module |
| a function, a constant or a word that was not there before | of none yet, unless a decorator puts it on somebody's list |
| a function that is handed on and not called (a tool, a route) | its arguments and its first words too: they are read without entering it |
| any other file | what is in it |
| a folder that is listed | the names in it |
| the packages | the names and versions of the lock file, not the version this tree calls itself |

## The screens

The equations' repository stands beside the tree (a link will do). They are tried on what is built, so a change is one when it changes the build: an app's own files, or those of the shared modules
(`docs/frame.md` §1.10). The tool stops when something was built before its sources changed. A script says in its first lines what
it cannot be seen doing:

| line | it |
|---|---|
| `// touched: by page` | takes the pages one at a time (`fluid.js`, `rhythm.js`): each page is a suite |
| `// touched: SCHEME light dark` | is a suite for each value of the variable |
| `// touched: rests on GLOB …` | tries what it does not read (`alone.mjs`, the builder): it is due when one of these changed |

## Where it is kept

In `.touched/` of the tree, or in `TOUCHED_STORE`: one file a run, for three weeks. Trees that share the folder share
what passed. Delete it and every suite is due once.

## What it does not see

A file that is looked for and not read, the time of day, another program than Python or Node reading the tree, and a process started
with an environment of its own (of that, the files its command names). A test that rests on one of those can be left out when it
should have run: the night's run of all of them is what finds it, and nothing that passed is believed for longer than three weeks.
