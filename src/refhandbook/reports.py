"""Word of what stood in the way of someone using the site (docs/board.md, "Reports"): one list, whoever leaves it.

Three leave it, and it is one record:

    person   from any page (the name's menu, an error's 알리기): what they write, and the page they were on.
    model    push(lane='feedback'): what of this service got in its way while it worked for its person.
    service  what the service itself sees fail in use, counted and never quoted: a command a container has not got, a
             call it refused, an answer that ended in a fault. The key names the thing; what was typed is not kept.

The same word from anyone, while it is open, is the same report met once more: how often, by how many and when last is
what orders the list. A report is read by who left it and by the administrators, who say what comes of it (the state and
an answer); a conversation of an administrator's takes the one met most with pop(lane='feedback'), and its ack answers it.

The list is the board's (board.db). A server of one person, with no board, has none: a push there goes to the queue."""

from __future__ import annotations

import logging
import re
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from portal import stores
from portal.i18n import t

from .board import FORM, BoardError
from .store import HandbookError

log = logging.getLogger("refhandbook.reports")

SOURCES = ("person", "model", "service")
STATES = ("open", "doing", "done", "aside")  # waiting to be looked at · being worked on · fixed or answered · left as it is, with why
OPEN = ("open", "doing")
TEXT_MAX = 2000
ANSWER_MAX = 1000
AT_MAX = 200
KEPT = 180 * 86400.0      # an answered report is kept this long after its answer
PER_DAY = 60              # one person's reports a day (their models' with them): more than a use of the site makes

_COLS = "id, source, text, at, state, answer, answered_by, answered, version, n, first, last"


def key_of(source: str, text: str, at: str) -> str:
    """What makes two words the same one: the words, whatever their spaces and case; what is counted has a key of its own."""
    return f"{'said' if source != 'service' else 'seen'}:{at if source != 'service' else ''}:{' '.join(text.lower().split())}"


class Reports:
    """The list. Every method takes the store's own lock: callers need none."""

    def __init__(self, path: Path | str, version: Callable[[], str] = lambda: ""):
        self._db = stores.connect(path, FORM, timeout=10)
        self._db.execute("PRAGMA foreign_keys = ON")
        self._lock = threading.Lock()
        self._version = version

    def _json(self, row: tuple[Any, ...], uid: str, admin: bool) -> dict[str, Any]:
        out = dict(zip(_COLS.split(", "), row))
        by = self._db.execute("SELECT uid FROM report_by WHERE report = ? ORDER BY last DESC", (out["id"],)).fetchall()
        out["people"] = len(by)
        out["mine"] = any(u == uid for (u,) in by)
        out["by"] = [u for (u,) in by[:5]] if admin else []
        return out

    def leave(self, uid: str, source: str, text: str, at: str = "", now: float | None = None) -> dict[str, Any]:
        """Leave a word, or meet one that is open once more."""
        now = time.time() if now is None else now
        text = str(text or "").strip()
        if source not in SOURCES or not text:
            raise BoardError(t("무엇이 걸렸는지 적으세요."))
        text, at = text[:TEXT_MAX], " ".join(str(at or "").split())[:AT_MAX]
        key = key_of(source, text, at)
        with self._lock, self._db:
            if source != "service" and self._db.execute(
                    "SELECT COALESCE(SUM(b.n), 0) FROM report_by b JOIN reports r ON r.id = b.report WHERE b.uid = ? AND b.last > ?"
                    " AND r.source != 'service'", (uid, now - 86400)).fetchone()[0] >= PER_DAY:
                raise BoardError(t("오늘은 제보를 더 받지 않습니다."), 429)
            old = self._db.execute(f"SELECT id FROM reports WHERE key = ? AND state IN ({','.join('?' * len(OPEN))})", (key, *OPEN)).fetchone()
            rid = old[0] if old else secrets.token_hex(6)
            if old:
                self._db.execute("UPDATE reports SET n = n + 1, last = ? WHERE id = ?", (now, rid))
            else:
                self._db.execute("INSERT INTO reports (id, source, key, text, at, first, last, version) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                 (rid, source, key, text, at, now, now, self._version()))
                self._db.execute("DELETE FROM reports WHERE answered IS NOT NULL AND answered < ?", (now - KEPT,))
            self._db.execute("INSERT INTO report_by (report, uid, last) VALUES (?, ?, ?)"
                             " ON CONFLICT (report, uid) DO UPDATE SET n = n + 1, last = excluded.last", (rid, uid, now))
            row = self._db.execute(f"SELECT {_COLS} FROM reports WHERE id = ?", (rid,)).fetchone()
            return self._json(row, uid, False)

    def list(self, uid: str, admin: bool, states: tuple[str, ...] = STATES) -> list[dict[str, Any]]:
        """What the viewer may read, the open ones first, the ones met most (by people, then in all) before the rest."""
        with self._lock:
            rows = self._db.execute(f"SELECT {_COLS} FROM reports WHERE state IN ({','.join('?' * len(states))})", states).fetchall()
            all_ = [self._json(r, uid, admin) for r in rows]
        seen = [r for r in all_ if admin or r["mine"]]
        return sorted(seen, key=lambda r: (r["state"] not in OPEN, -(r["answered"] or 0) if r["state"] not in OPEN else 0, -r["people"], -r["n"], -r["last"]))

    def get(self, rid: str, uid: str, admin: bool) -> dict[str, Any]:
        r = next((x for x in self.list(uid, admin) if x["id"] == rid), None)
        if r is None:
            raise BoardError(t("그런 제보가 없습니다."), 404)
        return r

    def settle(self, rid: str, by: str, admin: bool, state: str, answer: str | None = None, now: float | None = None) -> dict[str, Any]:
        """What comes of a report: its state, and a word to who left it."""
        if not admin:
            raise BoardError(t("제보에는 관리자가 답합니다."), 403)
        r = self.get(rid, by, True)
        if state not in STATES:
            raise BoardError(t("그런 상태가 없습니다: {state}", state=state))
        said = r["answer"] if answer is None else str(answer).strip()[:ANSWER_MAX]
        now = time.time() if now is None else now
        with self._lock, self._db:
            self._db.execute("UPDATE reports SET state = ?, answer = ?, answered_by = ?, answered = ? WHERE id = ?",
                             (state, said, by, None if state in OPEN else now, rid))
        return self.get(rid, by, True)

    def remove(self, rid: str, uid: str, admin: bool) -> None:
        """An administrator takes a report down; who left it takes back their own part of it."""
        self.get(rid, uid, admin)
        with self._lock, self._db:
            self._db.execute("DELETE FROM report_by WHERE report = ? AND (? OR uid = ?)", (rid, admin, uid))
            self._db.execute("DELETE FROM reports WHERE id = ? AND id NOT IN (SELECT report FROM report_by)", (rid,))


# ── what the service sees fail ───────────────────────────────────────────

# a shell's own line for a command it has not got ("/job/script: line 1: /usr/bin/time: No such file or directory",
# "sh: 1: foo: not found"): only that form, so a program's words about its own files are not taken for it
_MISSING = re.compile(rb"^\S+: (?:line )?\d+: ([\w./+-]{1,60}): (?:command not found|not found|No such file or directory)\r?$", re.M)
_NOT_A_COMMAND = re.compile(r"^(?:-|\.|/(?!usr/|bin/|sbin/|opt/))|\.\w{1,4}$")  # an option (`$PY -m x` with $PY empty), a path of the person's own, a file by its suffix
_PATH = re.compile(r"(?<![\w'\"`])(?:~|\.{1,2})?/?(?:[\w.@+-]+/)+[\w.@+-]*|(?<!\S)/[\w.@+-]+|(?<!\S)[\w-]+(?:\.[\w-]+)*\.[A-Za-z]\w{0,4}(?=[:,; ])")  # a file or a folder
_ERR_TO_OUT = re.compile(r"2>&1|\|&|&>|>&\s*/dev/stdout")  # the error sent where the output goes
_WORD = re.compile(r"[^\W\d_]{2,}")
_IDS = re.compile(r"'[^']*'|\"[^\"]*\"|`[^`]*`|\b(?:job:|n:|S)?[0-9a-f]*\d[\w:.-]*\b")


def missing_commands(output: bytes, line: str = "") -> list[str]:
    """The commands a run's shell said it has not got, each once. `line`: what was run — a word the shell took for a
    command because it stood in back quotes there (`sorry` in a message in double quotes) is no command that is missing."""
    found = (m.group(1).decode("ascii", "replace") for m in _MISSING.finditer(output))
    return list(dict.fromkeys(c for c in found if not _NOT_A_COMMAND.search(c) and c not in in_back_quotes(line)))


def streams_of_the_shell(line: str) -> tuple[str, ...]:
    """Where a run's shell said what it has not got: its standard error, and its standard output only where the command
    line sends the error there (2>&1, |&) or is a script's ('': not known). A file a command prints (cat, sed, git diff of
    a test that holds such lines) is in the output, and is no word of the shell's."""
    return ("stdout", "stderr") if not line or _ERR_TO_OUT.search(line) else ("stderr",)


def in_back_quotes(line: str) -> set[str]:
    """The first words of what stands in back quotes in a command line: what the shell runs there."""
    return {m.group(1) for m in re.finditer(r"`\s*([\w./+-]+)[^`\n]*`", line)}


def shape_of(message: str, of: str = "") -> str:
    """A refusal without what it was about: its first words that say something, with names in quotes, ids, numbers and
    paths left out. `of`: the call it refused, which stands before it already."""
    text = " ".join(message.replace("REFUSED:", "").split())
    text = text.removeprefix(f"{of}: ") if of else text
    shape = lambda s: _IDS.sub("…", _PATH.sub("…", s) if " " in message.strip() else s)  # noqa: E731 — a message, or an address of the site's
    said, rest = "", re.split(r"(?<=[.:;]) ", text)
    while rest and len(_WORD.findall(said)) < 2:  # a label alone ("notes.md:") says nothing of what went wrong
        said = f"{said} {shape(rest.pop(0))}".strip()
    return said[:140].rstrip(" .:;")


# ── what a conversation and the runner reach it by ───────────────────────

@dataclass(frozen=True)
class Reach:
    """The list as the server holds it (remote.build), and who is asking in a tool call."""
    reports: Reports
    uid: Callable[[], str]
    is_admin: Callable[[str], bool]


reach: Reach | None = None


def here() -> tuple[Reports, str, bool] | None:
    """The list, who is asking in this tool call and whether they are an administrator; None where there is no list
    (a server of one person) or nobody signed in."""
    if reach is None:
        return None
    try:
        uid = reach.uid()
    except HandbookError:
        return None
    return reach.reports, uid, reach.is_admin(uid)


def seen(text: str, uid: str | None = None, at: str = "") -> None:
    """Count what the service saw fail. It never fails its caller, nor says anything to them."""
    if reach is None or not text:
        return
    try:
        reach.reports.leave(uid or reach.uid(), "service", text, at)
    except Exception as e:  # noqa: BLE001 — a word about a failure must not be another
        log.warning("a report was not kept: %s", e)
