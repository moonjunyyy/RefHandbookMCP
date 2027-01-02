"""The files the services keep (SQLite): the form each is in, the steps from one form to the next, the copy made
before a step, and the way back.

A store's form is declared once, beside the store (`FORM = Form("calendar", Step(…), …)`): the first step makes it, each
later one changes it and names the release that brought it. Nothing else changes a store's tables. `connect` opens the
file, and when it is in an earlier form

  1. holds every other writer off and copies the file as it is into `copies/` beside it; the copy counts once it has
     been opened again, found whole, and holds as many rows as the file;
  2. runs the steps it lacks in one transaction and looks at what they left: the rows of each table, the references;
  3. writes the form's number into the file (`PRAGMA user_version`) with them. If anything failed, nothing is written:
     the file is as it was, and what was wrong is raised.

The newest copies stay (KEEP, DAYS); the older ones go when the store is opened.

A file in a later form than this version knows is not opened: going back is `back`, by the version that made it.

For the host's admin (`refhandbook stores …`, docs/site.md "The stores"): `list`; `check`, every step on a copy, up and
back, the store only read — the installer asks it before it touches a unit; `copy`; `back --before RELEASE`; `restore`."""
from __future__ import annotations

import argparse
import hashlib
import importlib
import logging
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import quote

from .facts import INSTANCES, Facts, facts

log = logging.getLogger(__name__)

COPIES = "copies"  # the directory beside a store its copies are in
KEEP = 5  # copies of each store: the newest ones,
DAYS = 30  # and none older: what a person had deleted is not kept in them for good
WAIT = 30.0  # seconds a move waits for another process that is writing


class StoreError(RuntimeError):
    """A store that is not opened, moved or copied, and why. The file is as it was."""


# ── what a step changes ───────────────────────────────────────────────────

CREATE = re.compile(r"(?:\s|--[^\n]*\n)*CREATE\s+(?:UNIQUE\s+|VIRTUAL\s+)?(TABLE|INDEX|TRIGGER|VIEW)\s+IF\s+NOT\s+EXISTS\s+(\w+)", re.I)


def _statements(sql: str) -> Iterator[str]:
    """A script's statements one by one: `executescript` would end the transaction a step runs in."""
    part = ""
    for line in sql.splitlines(keepends=True):
        part += line
        if sqlite3.complete_statement(part):
            yield part.strip()
            part = ""
    if re.sub(r"--[^\n]*", "", part).strip():
        raise ValueError(f"a statement has no end: {part.strip()[:80]}")


class Change(Protocol):
    tables: tuple[str, ...]  # whose rows it may make fewer or more
    reversible: bool

    def missing(self, db: sqlite3.Connection) -> bool: ...
    def up(self, db: sqlite3.Connection) -> None: ...
    def down(self, db: sqlite3.Connection) -> None: ...
    def loses(self, db: sqlite3.Connection) -> list[tuple[str, int]]: ...


@dataclass(frozen=True)
class Objects:
    """Tables, indexes and triggers: `CREATE … IF NOT EXISTS …;`, in the order they are made."""
    sql: str
    tables = ()
    reversible = True

    def __post_init__(self) -> None:
        for s in _statements(self.sql):
            if not CREATE.match(s):
                raise ValueError(f"not CREATE … IF NOT EXISTS: {s[:80]}")

    def made(self) -> list[tuple[str, str]]:
        return [(m[1].upper(), m[2]) for s in _statements(self.sql) if (m := CREATE.match(s))]

    def missing(self, db: sqlite3.Connection) -> bool:
        have = {r[0] for r in db.execute("SELECT name FROM sqlite_master")}
        return any(name not in have for _, name in self.made())

    def up(self, db: sqlite3.Connection) -> None:
        for s in _statements(self.sql):
            db.execute(s)

    def down(self, db: sqlite3.Connection) -> None:
        for kind, name in reversed(self.made()):
            db.execute(f'DROP {kind} IF EXISTS "{name}"')

    def loses(self, db: sqlite3.Connection) -> list[tuple[str, int]]:
        rows = _rows(db)
        return [(name, rows[name]) for kind, name in self.made() if kind == "TABLE" and rows.get(name)]


@dataclass(frozen=True)
class Columns:
    """Columns added to a table: (name, declaration), each with the default the rows already there take."""
    table: str
    columns: tuple[tuple[str, str], ...]
    tables = ()
    reversible = True

    def _have(self, db: sqlite3.Connection) -> dict[str, str | None]:
        return {r[1]: r[4] for r in db.execute(f'PRAGMA table_info("{self.table}")')}

    def missing(self, db: sqlite3.Connection) -> bool:
        have = self._have(db)
        return any(name not in have for name, _ in self.columns)

    def up(self, db: sqlite3.Connection) -> None:
        have = self._have(db)
        for name, declaration in self.columns:
            if name not in have:
                db.execute(f'ALTER TABLE "{self.table}" ADD COLUMN {name} {declaration}')

    def down(self, db: sqlite3.Connection) -> None:
        have = self._have(db)
        for name, _ in reversed(self.columns):
            if name in have:
                db.execute(f'ALTER TABLE "{self.table}" DROP COLUMN {name}')

    def loses(self, db: sqlite3.Connection) -> list[tuple[str, int]]:
        have = self._have(db)
        out = []
        for name, _ in self.columns:
            if name in have and (n := db.execute(f'SELECT count(*) FROM "{self.table}" WHERE {name} IS NOT {have[name] or "NULL"}').fetchone()[0]):
                out.append((f"{self.table}.{name}", n))
        return out


@dataclass(frozen=True)
class Rows:
    """What the rows hold, moved by a function: `run(db)`. `due(db)`: whether a file with no number still needs it.
    `tables`: whose rows it may make fewer or more. `back`: what the release before can read again of what they hold;
    with none, its way back is the copy. `part`: the columns, and in how many rows, of which it can read only a part."""
    run: Callable[[sqlite3.Connection], None]
    due: Callable[[sqlite3.Connection], bool]
    tables: tuple[str, ...] = ()
    back: Callable[[sqlite3.Connection], None] | None = None
    part: Callable[[sqlite3.Connection], list[tuple[str, int]]] | None = None

    @property
    def reversible(self) -> bool:
        return self.back is not None

    def missing(self, db: sqlite3.Connection) -> bool:
        return self.due(db)

    def up(self, db: sqlite3.Connection) -> None:
        self.run(db)

    def down(self, db: sqlite3.Connection) -> None:
        if self.back is None:
            raise StoreError("what the rows held before is in the copy only")
        self.back(db)

    def loses(self, db: sqlite3.Connection) -> list[tuple[str, int]]:
        return self.part(db) if self.part else []


@dataclass(frozen=True)
class Step:
    since: str  # the release that brought it
    what: str
    changes: tuple[Change, ...]

    def missing(self, db: sqlite3.Connection) -> bool:
        return any(c.missing(db) for c in self.changes)


def release(text: str) -> tuple[int, ...]:
    if not re.fullmatch(r"\d+(\.\d+)*", text):
        raise StoreError(f"{text!r} is not a release (like 0.15.0)")
    return tuple(int(x) for x in text.split("."))


@dataclass(frozen=True)
class Form:
    """A store's form: its steps in order. A form's number is how many of them a file has had."""
    name: str
    steps: tuple[Step, ...]

    def __post_init__(self) -> None:
        if not self.steps or [s.since for s in self.steps] != [s.since for s in sorted(self.steps, key=lambda s: release(s.since))]:
            raise ValueError(f"{self.name}: a form has a first step, and its steps are in the order of their releases")

    @property
    def number(self) -> int:
        return len(self.steps)

    def lacks(self, db: sqlite3.Connection) -> list[Step]:
        """The steps a file has not had. One that was made before forms had numbers is looked at step by step."""
        n = number_of(db)
        return list(self.steps[n:]) if n else [s for s in self.steps if s.missing(db)]

    def had(self, db: sqlite3.Connection) -> int:
        """The form a file is in: its number, or, of one with no number, the last step it shows."""
        return number_of(db) or max((i for i, s in enumerate(self.steps, 1) if not s.missing(db)), default=0)

    def before(self, version: str) -> int:
        """The form's number in the releases before `version` (never less than the first)."""
        return max(1, sum(release(s.since) < release(version) for s in self.steps))


# ── looking at a file ─────────────────────────────────────────────────────

def number_of(db: sqlite3.Connection) -> int:
    return db.execute("PRAGMA user_version").fetchone()[0]


def _tables(db: sqlite3.Connection) -> list[str]:
    return [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite\\_%' ESCAPE '\\' ORDER BY name")]


def _rows(db: sqlite3.Connection) -> dict[str, int]:
    return {t: db.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in _tables(db)}


def content(db: sqlite3.Connection) -> dict[str, tuple[tuple[str, ...], str]]:
    """Each table's columns and a digest of its rows: two files that agree in this hold the same."""
    out = {}
    for t in _tables(db):
        cur = db.execute(f'SELECT * FROM "{t}"')
        rows = sorted(repr(r) for r in cur)
        out[t] = (tuple(c[0] for c in cur.description), hashlib.sha256("\n".join(rows).encode()).hexdigest())
    return out


def _same(a: Path, b: Path) -> bool:
    try:
        with closing(_reading(a)) as x, closing(_reading(b)) as y:
            return not _whole(x) and content(x) == content(y)
    except sqlite3.Error:
        return False


def _whole(db: sqlite3.Connection) -> str:
    """'' for a file whose pages and indexes agree, else what SQLite finds wrong."""
    said = db.execute("PRAGMA integrity_check(1)").fetchone()[0]
    return "" if said == "ok" else said


def _loose(db: sqlite3.Connection) -> set[tuple[Any, ...]]:
    return {tuple(r) for r in db.execute("PRAGMA foreign_key_check")}


def _reading(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{quote(str(path))}?mode=ro", uri=True, timeout=WAIT)


# ── copies ────────────────────────────────────────────────────────────────

def copies(path: Path) -> list[Path]:
    """A store's copies, newest first."""
    name = re.compile(re.escape(path.stem) + r"\.form\d+\.\d{8}T\d{6}(-\d+)?" + re.escape(path.suffix))
    folder = path.parent / COPIES
    return sorted((p for p in folder.iterdir() if name.fullmatch(p.name)), key=lambda p: (p.stat().st_mtime_ns, p.name), reverse=True) if folder.is_dir() else []


def copy(path: Path, to: Path | None = None) -> Path:
    """A copy of a store as it is now, whoever is using it: into its `copies/`, or to `to`. It is read again before
    it has its name: what is there under a copy's name is whole."""
    with closing(_reading(path)) as src:
        src.execute("BEGIN")  # what is read below is one moment of it, whoever writes on
        src.execute("SELECT count(*) FROM sqlite_master").fetchone()
        if to is None:
            folder = path.parent / COPIES
            folder.mkdir(mode=0o700, exist_ok=True)
            stem = f"{path.stem}.form{number_of(src)}.{time.strftime('%Y%m%dT%H%M%S', time.gmtime())}"
            tries = (folder / f"{stem}{f'-{n}' if n else ''}{path.suffix}" for n in range(1000))
            to = next(p for p in tries if not p.exists())
        part = to.with_name(f"{to.name}.part")
        part.unlink(missing_ok=True)
        os.close(os.open(part, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        try:
            with closing(sqlite3.connect(part)) as dst:
                src.backup(dst)
                dst.execute("PRAGMA journal_mode = DELETE")  # one file, whatever the store's own journal is
            with closing(_reading(part)) as again:
                if wrong := _whole(again):
                    raise StoreError(f"the copy of {path} is not whole: {wrong}")
                if _rows(again) != _rows(src):
                    raise StoreError(f"the copy of {path} does not hold what the store does")
            with open(part, "rb+") as f:
                os.fsync(f.fileno())
            os.replace(part, to)
        except BaseException:
            for x in to.parent.glob(f"{to.name}.part*"):  # with SQLite's own file beside it
                x.unlink(missing_ok=True)
            raise
    return to


def _thin(path: Path) -> None:
    for i, old in enumerate(copies(path)):
        if i >= KEEP or old.stat().st_mtime < time.time() - DAYS * 86400:
            old.unlink(missing_ok=True)
    for left in (path.parent / COPIES).glob(f"{path.stem}.form*.part*"):  # by a process that was ended while it copied
        if left.stat().st_mtime < time.time() - 86400:
            left.unlink(missing_ok=True)


# ── moving ────────────────────────────────────────────────────────────────

@contextmanager
def _alone(db: sqlite3.Connection) -> Iterator[None]:
    """One transaction nobody else writes beside, on a connection put back as it was. References are looked at after,
    not on the way (a step may take a table apart)."""
    was = db.isolation_level, db.execute("PRAGMA busy_timeout").fetchone()[0], db.execute("PRAGMA foreign_keys").fetchone()[0]
    db.isolation_level = None
    db.execute(f"PRAGMA busy_timeout = {int(WAIT * 1000)}")
    db.execute("PRAGMA foreign_keys = OFF")
    try:
        db.execute("BEGIN IMMEDIATE")
        try:
            yield
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
    finally:
        db.execute(f"PRAGMA foreign_keys = {was[2]}")
        db.execute(f"PRAGMA busy_timeout = {was[1]}")
        db.isolation_level = was[0]


def _run(db: sqlite3.Connection, changes: list[Callable[[], None]], may_differ: set[str], number: int) -> None:
    rows, loose = _rows(db), _loose(db)
    for change in changes:
        change()
    now = _rows(db)
    for t, n in rows.items():
        if t not in may_differ and now.get(t) != n:
            raise StoreError(f"the table {t} had {n} rows and has {now.get(t, 'gone')}")
    if new := _loose(db) - loose:
        raise StoreError(f"{len(new)} rows name rows that are not there, the first in {next(iter(new))[0]}")
    if wrong := _whole(db):
        raise StoreError(wrong)
    db.execute(f"PRAGMA user_version = {number}")


def ready(db: sqlite3.Connection, form: Form, path: Path | None) -> Path | None:
    """The file brought to the form this version knows; the copy made for it, if one was. `path` None: a store in memory."""
    if number_of(db) == form.number:
        return None
    where, kept, steps, had = path or f"{form.name} (in memory)", None, [], form.had(db)
    try:
        with _alone(db):
            n = number_of(db)  # another process may have been first
            if n == form.number:
                return None
            if n > form.number:
                raise StoreError(f"it is in form {n}, made by a later version; this one knows form {form.number}. That version takes it "
                                 f"back (`refhandbook stores back`), or a copy from {COPIES}/ is restored")
            steps = form.lacks(db)
            if steps and path and _tables(db):  # a file just made has nothing to keep
                kept = copy(path)
            _run(db, [lambda c=c: c.up(db) for s in steps for c in s.changes], {t for s in steps for c in s.changes for t in c.tables}, form.number)
    except (sqlite3.Error, OSError, StoreError) as e:
        if kept and _same(path, kept):  # it says nothing the store does not: a service that is started again and again would heap them up
            kept.unlink(missing_ok=True)
            kept = None
        raise StoreError(f"{where} was not moved to form {form.number} and is as it was: {e}" + (f" (its copy: {kept})" if kept else "")) from e
    if kept:
        log.warning("%s: form %s -> %s (%s); as it was: %s", path, had, form.number, "; ".join(s.what for s in steps), kept)
    return kept


def connect(path: str | Path, form: Form, **options: Any) -> sqlite3.Connection:
    """A store's file, open and in the form this version knows (the module's text). `options`: sqlite3.connect's."""
    file = None if str(path) == ":memory:" else Path(path)
    if file:
        file.parent.mkdir(parents=True, exist_ok=True)
        if not file.exists():
            os.close(os.open(file, os.O_CREAT | os.O_WRONLY, 0o600))
        elif (st := file.stat()).st_mode & 0o077 and st.st_uid == os.geteuid():
            file.chmod(0o600)
    db = sqlite3.connect(path, **{"check_same_thread": False, **options})
    try:
        ready(db, form, file)
    except BaseException:
        db.close()
        raise
    if file:
        _thin(file)
    return db


def back(path: Path, form: Form, to: int) -> Path | None:
    """The file taken back to form `to`, by the steps' own ways back; what only the later form holds stays in the copy."""
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        ready(db, form, path)  # an unnumbered or earlier one first has a number to count from
        steps = list(reversed(form.steps[max(to, 1):]))
        if not steps:
            return None
        if fixed := next((s for s in steps if not all(c.reversible for c in s.changes)), None):
            raise StoreError(f"{path}: the step of {fixed.since} ({fixed.what}) has no way back; restore a copy: {', '.join(p.name for p in copies(path)) or 'there is none'}")
        kept = None
        try:
            with _alone(db):
                kept = copy(path)
                gone = {name for s in steps for c in s.changes if isinstance(c, Objects) for _, name in c.made()}
                _run(db, [lambda c=c: c.down(db) for s in steps for c in reversed(s.changes)], gone | {t for s in steps for c in s.changes for t in c.tables}, max(to, 1))
        except (sqlite3.Error, OSError, StoreError) as e:
            raise StoreError(f"{path} was not taken back and is as it was: {e}") from e
    _thin(path)
    return kept


def restore(path: Path, source: Path) -> Path | None:
    """A copy put back in the store's place; the store as it was is copied first. The copy itself stays."""
    with closing(_reading(source)) as src:
        if wrong := _whole(src):
            raise StoreError(f"{source} is not whole: {wrong}")
        kept = copy(path) if path.exists() else None
        with closing(sqlite3.connect(path, timeout=WAIT)) as dst:
            src.backup(dst)
        with closing(_reading(path)) as now:
            if content(now) != content(src):
                raise StoreError(f"{path} does not hold what {source} does after the restore; as it was before: {kept}")
    return kept


def check(path: Path, form: Form) -> list[str]:
    """Every step a store lacks, on a copy of it, up and back again: what was done, or StoreError. The store is only read."""
    with tempfile.TemporaryDirectory(prefix="stores-") as d:
        trial = copy(path, Path(d) / path.name)
        with closing(_reading(trial)) as db:
            n, had, steps, was, rows = number_of(db), form.had(db), form.lacks(db), content(db), sum(_rows(db).values())
        connect(trial, form).close()  # one in a later form than this version's ends here
        if not steps:
            return [f"form {form.number}, nothing to move ({rows} rows)"]
        said = [f"form {n or f'{had} (no number)'} -> {form.number}: " + "; ".join(f"{s.what} ({s.since})" for s in steps) + f"; its {rows} rows kept"]
        if had and steps == list(form.steps[had:]) and all(c.reversible for s in steps for c in s.changes):
            back(trial, form, had)
            with closing(_reading(trial)) as db:
                if content(db) != was:
                    raise StoreError(f"{path}: taken back to form {had}, a copy of it does not hold what it held")
            said.append(f"and back to form {had}: the same as before")
        return said


# ── the host's stores ─────────────────────────────────────────────────────

@dataclass(frozen=True)
class Kept:
    """A store on the host: the role whose state directory it is in, its file, the setting that puts it elsewhere
    (in the role's /etc/<unit>/*.env: the file, or with `folder` its directory), where its form is, who else opens it."""
    role: str
    file: str
    setting: str
    form: str
    folder: bool = False
    also: tuple[str, ...] = ()

    @property
    def name(self) -> str:
        return self.load().name

    def load(self) -> Form:
        module, _, attr = self.form.partition(":")
        return getattr(importlib.import_module(module), attr)

    def place(self, f: Facts, root: Path = Path("/")) -> Path:
        said = ""
        for env in sorted((root / f.conf_dir(self.role).lstrip("/")).glob("*.env")):
            for line in env.read_text().splitlines():
                key, eq, value = line.partition("=")
                if eq and key.strip() == self.setting and value.strip():
                    said = value.strip().strip("'\"")
        path = Path(said or f"{f.state_dir(self.role)}/{'' if self.folder else self.file}")
        return root / str(path / self.file if self.folder else path).lstrip("/")


STORES = (
    Kept("portal", "requests.db", "PORTAL_REQUESTS_DB", "portal.requests:FORM"),
    Kept("portal", "invites.db", "PORTAL_INVITES_DB", "portal.invites:FORM"),
    Kept("portal", "projects.db", "PORTAL_PROJECTS_DB", "portal.projects:FORM"),
    Kept("sso", "devices.db", "PORTAL_SSO_DEVICES_DB", "portal.devices:FORM"),
    Kept("sso", "acting.db", "PORTAL_ACTING_DB", "portal.acting:FORM"),
    Kept("apps", "store.db", "PORTAL_APPS_DB", "portal.apps:FORM"),
    Kept("apps", "blog.db", "PORTAL_BLOG_DB", "portal.blog:FORM"),
    Kept("apps", "shelf.db", "PORTAL_SHELF_DB", "portal.shelf:FORM"),
    Kept("apps", "push.db", "PORTAL_PUSH_DB", "portal.notices:FORM"),
    Kept("vault", "vault.db", "PORTAL_VAULT_DB", "portal.vault:FORM"),
    Kept("calendar", "calendar.db", "PORTAL_CALENDAR_DB", "portal.calendar:FORM"),
    Kept("mail", "mail.db", "PORTAL_MAIL_DB", "portal.mail:FORM"),
    Kept("handbook", "auth.db", "RHB_DATA_DIR", "refhandbook.remote:AUTH_FORM", folder=True),
    Kept("handbook", "board.db", "RHB_DATA_DIR", "refhandbook.board:FORM", folder=True),
    Kept("handbook", "acts.db", "RHB_DATA_DIR", "refhandbook.acts:FORM", folder=True),
    Kept("handbook", "agent-keys.db", "RHB_DATA_DIR", "refhandbook.agents.keys:FORM", folder=True, also=("runner",)),
)


@contextmanager
def _as_owner(path: Path) -> Iterator[None]:
    """Root works on a store as the user it is of: what SQLite makes beside it stays that user's."""
    if os.geteuid() != 0:
        yield
        return
    st = path.stat()
    os.setegid(st.st_gid)
    os.seteuid(st.st_uid)
    try:
        yield
    finally:
        os.seteuid(0)
        os.setegid(0)


def _units(f: Facts, kept: list[Kept], root: Path) -> tuple[list[str], list[str]]:
    """The units that open these stores, the sockets that would start them first: to stop them, and to start them again. Of a
    role with instances every one there is stops, and the one that is enabled starts."""
    roles = dict.fromkeys(r for k in kept for r in (k.role, *k.also))
    sockets, wants = [f"{f.unit(r)}.socket" for r in roles if f.ports.get(r)], root / "etc/systemd/system/multi-user.target.wants"
    many = [r for r in roles if r in INSTANCES]
    one = [f.service(r) for r in roles if r not in INSTANCES]
    return (sockets + one + [f"{f.unit(r)}@*.service" for r in many],
            sockets + one + sorted(x.name for r in many for x in wants.glob(f"{f.unit(r)}@*.service")))


def _unknown(f: Facts, version: str, root: Path) -> dict[str, list[Path]]:
    """The roles no release before `version` has (all they keep began with it or later), and the unit files of theirs that are here:
    an earlier installer does not know them, and would leave them to fail."""
    out = {}
    for role in dict.fromkeys(k.role for k in STORES):
        if all(release(k.load().steps[0].since) >= release(version) for k in STORES if k.role == role):
            there = [p for kind in ("socket", "service") if (p := root / "etc/systemd/system" / f"{f.unit(role)}.{kind}").exists()]
            if there:
                out[role] = there
    return out


def main(argv: list[str] | None = None, root: Path = Path("/"), sh: Callable[[list[str]], int] = lambda c: subprocess.run(c).returncode) -> int:
    p = argparse.ArgumentParser(prog="refhandbook stores", description="The files the site's services keep: their form, their copies, and the way back.")
    p.add_argument("--site", help="the site file (default: $PORTAL_SITE)")
    sub = p.add_subparsers(dest="action", required=True)
    for name, text in (("list", "each store: where it is, its form, its copies"),
                       ("check", "what this version would change, tried on a copy, up and back; the stores are only read"),
                       ("copy", "copy the stores as they are now")):
        sub.add_parser(name, help=text).add_argument("store", nargs="*", help="default: all")
    b = sub.add_parser("back", help="take the stores back to the form of the releases before one, to install one of them")
    b.add_argument("store", nargs="*", help="default: all")
    b.add_argument("--before", required=True, metavar="RELEASE")
    r = sub.add_parser("restore", help="put a copy back in a store's place")
    r.add_argument("store")
    r.add_argument("copy", help="its name in the store's copies/, or a path")
    for x in (b, r):
        x.add_argument("--yes", action="store_true", help="do it, with the services that open them stopped (without: say what it would do)")
    a = p.parse_args(argv)
    log.setLevel(logging.ERROR)  # what is moved and copied is printed here
    f = facts(a.site)
    names = {k.name: k for k in STORES}
    asked = [a.store] if a.action == "restore" else a.store
    if unknown := [n for n in asked if n not in names]:
        print(f"no store {', '.join(unknown)}; there are {', '.join(names)}", file=sys.stderr)
        return 2
    try:
        to = release(a.before) and a.before if a.action == "back" else ""
    except StoreError as e:
        print(e, file=sys.stderr)
        return 2
    chosen = [(k, k.load(), path) for n, k in names.items() if (not asked or n in asked) and (path := k.place(f, root)).is_file()]
    unknown_: dict[str, list[Path]] = {}
    if a.action == "back":
        chosen = [(k, form, path) for k, form, path in chosen if _later(form, path, to)]
        unknown_ = {} if asked else _unknown(f, to, root)
        for role, files in unknown_.items():
            print(f"{role:<11} no release before {to} has it: its units go, and what it keeps stays where it is, for when it comes again")
            if a.yes:
                sh(["systemctl", "disable", "--now", *(p.name for p in files)])
                for p in files:
                    p.unlink()
                sh(["systemctl", "daemon-reload"])
    acts = {"list": _list, "check": lambda form, path: check(path, form), "copy": _copy,
            "back": lambda form, path: _back(form, path, form.before(to), a.yes), "restore": lambda form, path: _restore(path, a.copy, a.yes)}
    changes = a.action in ("back", "restore")
    if changes and not chosen:
        if unknown_:
            print(f"{'Those units went' if a.yes else 'Nothing was changed; --yes does it'}. No store is in a later form than the releases before {to} know.")
            return 0
        print(f"No store is in a later form than the releases before {to} know." if to else f"no {a.store} here", file=sys.stderr if a.action == "restore" else sys.stdout)
        return int(a.action == "restore")
    units, again = _units(f, [k for k, _, _ in chosen], root)
    if changes and a.yes:  # nothing may write on, or bring them forward again, meanwhile
        sh(["systemctl", "stop", *units])
    failed = 0
    for _, form, path in chosen:
        try:
            with _as_owner(path):
                said = acts[a.action](form, path)
        except (StoreError, sqlite3.Error, OSError) as e:
            failed, said = 1, [f"NO: {e}"]
        for line in said:
            print(f"{form.name:<11} {line}")
    if changes and not a.yes:
        print(f"Nothing was changed. --yes stops {' '.join(units)} and does it.")
    elif a.action == "back" and not failed:
        print(f"Stopped: {' '.join(units)}. Install a version before {to} now: its deploy/install.sh starts them.")
    elif changes:  # this version goes on: what did go back it brings forward again
        sh(["systemctl", "start", *again])
    return failed


def _later(form: Form, path: Path, version: str) -> bool:
    with _as_owner(path), closing(_reading(path)) as db:
        return form.had(db) > form.before(version)


def _list(form: Form, path: Path) -> list[str]:
    with closing(_reading(path)) as db:
        n, kept = form.had(db), copies(path)
    return [f"form {n} of {form.number}  {path}  {path.stat().st_size} bytes  {len(kept)} copies" + (f", the last {kept[0].name}" if kept else "")]


def _copy(form: Form, path: Path) -> list[str]:
    made = copy(path)
    _thin(path)
    return [str(made)]


def _back(form: Form, path: Path, to: int, do: bool) -> list[str]:
    with closing(_reading(path)) as db:
        n, lost = form.had(db), [x for s in form.steps[to:] for c in s.changes for x in c.loses(db)]
    said = [f"form {n} -> {to}: " + (f"only its copy keeps {', '.join(f'{name} ({rows})' for name, rows in lost)}" if lost else "nothing is lost")]
    return said + ([f"as it was: {back(path, form, to)}"] if do else [])


def _restore(path: Path, name: str, do: bool) -> list[str]:
    source = Path(name) if "/" in name else path.parent / COPIES / name
    if not source.is_file():
        raise StoreError(f"no copy {source}; there are: {', '.join(p.name for p in copies(path)) or 'none'}")
    return [f"{path} holds what {source} does; as it was: {restore(path, source)}" if do else f"{path} would hold what {source} does"]
