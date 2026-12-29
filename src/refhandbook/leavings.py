"""What a work leaves behind in the sandbox's /work: said to the conversation it was made in, and asked about once it is old.

A clone, a build, a downloaded toolchain, a script run once: each is made in /work, which outlives the conversation, and
nothing took one away. Whoever met them later took them for another's and left them too, until the folder was full and
every run was stopped (2026-12-29: 65 GB, of which 10 were anything's only copy). So the server says it, at the two times
somebody can still tell:

    at end      the names at the top of /work that were not there when the conversation began. A conversation goes on over
                several sessions (it ends one before each reply), so the first one's list goes on to the next.
    at start    at most once a day, what nothing has written in for IDLE: one item in the queue of that conversation,
                with the card that says what goes and what stays. What it does not do goes to the shared lane, as any item.

Nothing is removed here: a folder's name does not say whether it holds the only copy of something, and one look does.
Reading is bounded (LOOK) and its failure says nothing: it may never stop a conversation from starting or ending.
No MCP import here, so the server and its CLI run the same code."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Iterator
from pathlib import Path

from . import workqueue
from .kernel.graph import Graph

CARD = "sys-leavings"
DAY = 86400.0
IDLE = 7 * DAY    # what a file made in a session was given to live (the user, 2026-11-24)
EVERY = DAY       # how often a conversation is asked about what is old
LOOK = 0.5        # seconds one look over the folder may take
SHOWN = 12        # names one line lists, the largest first
BEGAN = "left:"   # k_meta, by session: the names that were there when its conversation began
ASKED = "left asked"


def folder(path: str) -> Path | None:
    """The sandbox's /work of the store at `path` (agents/workspace.py makes it), None where there is none."""
    work = Path(f"{path}.sandbox") / "work"
    return work if path != ":memory:" and work.is_dir() else None


def names(work: Path) -> list[str]:
    return sorted(e.name for e in os.scandir(work) if not e.name.startswith("."))


def _files(at: Path) -> Iterator[os.stat_result]:
    """The stat of `at` and of all that is in it, what is linked to left out."""
    stack = [str(at)]
    while stack:
        path = stack.pop()
        try:
            st = os.lstat(path)
            yield st
            if os.path.isdir(path) and not os.path.islink(path):
                stack += [e.path for e in os.scandir(path)]
        except OSError:
            continue


def _changed(st: os.stat_result) -> float:
    """When a file came to be as it is. Not st_mtime: what is unpacked today says the date of whoever packed it."""
    return st.st_ctime


def _seen(at: Path, until: float, since: float = float("inf")) -> tuple[int, float] | None:
    """(how many bytes, when anything in it last changed), None when the look ran out of time; it stops at the first
    thing changed after `since`, for who only asks whether there is one."""
    size, last = 0, 0.0
    for k, st in enumerate(_files(at)):
        size, last = size + st.st_blocks * 512, max(last, _changed(st))
        if last > since:
            break
        if k % 256 == 255 and time.monotonic() > until:
            return None
    return size, last


def _said(name: str, size: int | None) -> str:
    return name if size is None else f"{name} ({size / (1 << 30):.1f} GB)" if size >= 1 << 28 else f"{name} ({max(1, size >> 20)} MB)"


def _list(found: list[tuple[str, int | None]]) -> str:
    found = sorted(found, key=lambda x: -(x[1] if x[1] is not None else 1 << 62))
    return " · ".join(_said(*x) for x in found[:SHOWN]) + (f" · and {len(found) - SHOWN} more" if len(found) > SHOWN else "")


# ── a conversation ───────────────────────────────────────────────────────

def _kept(g: Graph, sid: str) -> list[str] | None:
    r = g.db.execute("SELECT value FROM k_meta WHERE key = ?", (BEGAN + sid,)).fetchone()
    return json.loads(r[0]) if r else None


def begin(g: Graph, work: Path | None, sid: str, before: str = "") -> None:
    """What stands in /work as this conversation begins; where it goes on from `before`, what stood there then."""
    if work is None:
        return
    try:
        was = _kept(g, before) if before else None
        g.db.execute("INSERT OR IGNORE INTO k_meta VALUES (?, ?)", (BEGAN + sid, json.dumps(names(work) if was is None else was)))
        g.db.execute("DELETE FROM k_meta WHERE key LIKE ? AND substr(key, ?) IN (SELECT id FROM k_sessions WHERE closed < ?)",
                     (BEGAN + "%", len(BEGAN) + 1, time.time() - IDLE))
    except (OSError, ValueError):
        pass


def end(g: Graph, work: Path | None, sid: str) -> list[str]:
    """Lines for end: what stands in /work that did not when the conversation began."""
    try:
        if work is None or (was := _kept(g, sid)) is None:
            return []
        new, until = [n for n in names(work) if n not in set(was)], time.monotonic() + LOOK
        found = [(n, s[0] if (s := _seen(work / n, until)) else None) for n in new]
    except (OSError, ValueError):
        return []
    return [f"LEFT IN /work since this conversation began: {_list(found)}",
            f"  What of it you made and are done with goes before the reply, unasked: shell(\"rm -rf …\"); card {CARD}. "
            "A later session cannot tell whose it was."] if found else []


# ── what is old ──────────────────────────────────────────────────────────

def old(work: Path, now: float) -> list[tuple[str, int | None]]:
    """What nothing has written in for IDLE. One the look had no time for is not named."""
    until = time.monotonic() + LOOK
    out: list[tuple[str, int | None]] = []
    for name in names(work):
        if (s := _seen(work / name, until, since=now - IDLE)) is not None and s[1] <= now - IDLE:
            out.append((name, s[0]))
    return out


def ask(g: Graph, work: Path | None, sid: str, now: float) -> None:
    """Once a day: what is old is an item of this conversation's queue, behind its own work."""
    try:
        r = g.db.execute("SELECT value FROM k_meta WHERE key = ?", (ASKED,)).fetchone()
        if work is None or (r is not None and now - float(r[0]) < EVERY):
            return
        found = old(work, now)
        g.db.execute("INSERT OR REPLACE INTO k_meta VALUES (?, ?)", (ASKED, repr(now)))
        open_ = g.db.execute("SELECT 1 FROM k_queue WHERE ref = ? AND state IN ('ready', 'leased')", (CARD,)).fetchone()
        if found and not open_:
            workqueue.put(g, lane="session", session=sid, kind="card", ref=CARD, text=_list(found)[:workqueue.MAX_TEXT], priority=0.2,
                          why=f"nothing has been written in these folders of /work for {IDLE / DAY:.0f} days", now=now)
    except (OSError, ValueError):
        pass
