"""A store's form changes in declared steps, with a copy made first and a way back (portal/stores.py)."""
import ast
import hashlib
import os
import re
import sqlite3
import threading
import time
import tomllib
from contextlib import closing
from pathlib import Path

import pytest

from portal import calendar, stores
from portal.config import Settings
from portal.facts import facts
from refhandbook.board import RELEASES
from portal.stores import Columns, Form, Objects, Rows, Step, StoreError

REPO = Path(__file__).resolve().parents[2]
MADE = REPO / "tests/stores"  # <release>/<store>.sql: as that release's own code made it (make.py); <release>/people/: as people left it (docs/bed.md)
NAMES = {Path(k.file).stem if k.file != "store.db" else k.role: k for k in stores.STORES}
OLD = [(str(s.parent.relative_to(MADE)), s.stem) for s in sorted(MADE.rglob("*.sql"))]

BASE = Step("1.0", "words", (Objects("CREATE TABLE IF NOT EXISTS words (id INTEGER PRIMARY KEY, text TEXT NOT NULL);"),))
MARK = Step("1.1", "a mark", (Columns("words", (("mark", "TEXT NOT NULL DEFAULT ''"),)),
                              Objects("""CREATE TABLE IF NOT EXISTS marks (mark TEXT PRIMARY KEY);
CREATE TRIGGER IF NOT EXISTS word_gone AFTER DELETE ON words BEGIN
    DELETE FROM marks WHERE mark = OLD.mark; END;""")))
ONE, TWO = Form("words", (BASE,)), Form("words", (BASE, MARK))


def old(tmp_path: Path, release: str, name: str) -> Path:
    path = tmp_path / NAMES[name].file
    with closing(sqlite3.connect(path)) as db:
        db.executescript((MADE / release / f"{name}.sql").read_text())
    return path


def held(path: Path) -> dict:
    with closing(sqlite3.connect(path)) as db:
        return stores.content(db)


def words(path: Path, form: Form = ONE, n: int = 3) -> Path:
    with closing(stores.connect(path, form)) as db, db:
        db.executemany("INSERT INTO words (text) VALUES (?)", [(f"말 {i}",) for i in range(n)])
    return path


@pytest.mark.parametrize(("release", "name"), OLD, ids=lambda x: x)
def test_every_store_an_earlier_release_made_comes_up_and_goes_back(tmp_path, release, name):
    path, form = old(tmp_path, release, name), NAMES[name].load()
    before, bytes_ = held(path), path.read_bytes()
    with closing(sqlite3.connect(path)) as db:
        had, lacks, objects = form.had(db), form.lacks(db), {r[0] for r in db.execute("SELECT name FROM sqlite_master")}
        columns = {t: ", ".join(c) for t, (c, _) in before.items()}
        rows = {t: db.execute(f"SELECT {c} FROM {t}").fetchall() for t, c in columns.items()}
    assert had == sum(stores.release(s.since) <= stores.release(release.partition("/")[0]) for s in form.steps)  # a step names the release that brought it
    said = stores.check(path, form)
    assert path.read_bytes() == bytes_ and not (tmp_path / "copies").exists()  # only read
    assert ("nothing to move" in said[0]) == (not lacks) and (not lacks or "the same as before" in said[1])
    with closing(stores.connect(path, form)) as db:
        assert stores.number_of(db) == form.number and not form.lacks(db)
        now = {t: db.execute(f"SELECT {c} FROM {t}").fetchall() for t, c in columns.items()}
        said_anew = any(isinstance(c, Rows) for s in lacks for c in s.changes)  # what its rows hold was moved: as many are there
        assert {t: len(r) for t, r in now.items()} == {t: len(r) for t, r in rows.items()} if said_anew else now == rows
    kept = stores.copies(path)
    assert len(kept) == bool(lacks)
    for c in kept:
        assert held(c) == before and c.stat().st_mode & 0o777 == 0o600 and c.parent.stat().st_mode & 0o777 == 0o700
    stores.back(path, form, had)
    assert held(path) == before
    with closing(sqlite3.connect(path)) as db:
        assert {r[0] for r in db.execute("SELECT name FROM sqlite_master")} == objects
    stores.connect(path, form).close()  # and up again
    assert before.keys() <= held(path).keys()


def test_the_calendar_of_the_release_before_works_in_both_directions(tmp_path):
    path = old(tmp_path, "0.13.0", "calendar")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("DELETE FROM tasks")
        db.execute("INSERT INTO tasks VALUES ('t1', 'ada', '장보기', 0, '2026-12-28', 1.0, 1.0, 1.0, '', '', '')")
    s = calendar.Store(str(path))
    assert [(t.text, t.due, t.note, t.star) for t in s.tasks_of("ada")] == [("장보기", "2026-12-28", "", False)]
    s.db.execute("UPDATE tasks SET note = '우유' WHERE id = 't1'")
    s.db.close()
    with closing(sqlite3.connect(path)) as db:
        assert ("tasks.note", 1) in [x for c in calendar.FORM.steps[1].changes for x in c.loses(db)]
    kept = stores.back(path, calendar.FORM, calendar.FORM.before("0.15.0"))
    with closing(sqlite3.connect(path)) as db, db:  # as 0.13.0 writes one: by position
        db.execute("INSERT INTO tasks VALUES ('t2', 'ada', '빨래', 0, '', 2.0, 2.0, 2.0, '', '', '')")
        assert [r[0] for r in db.execute("SELECT text FROM tasks ORDER BY rank")] == ["장보기", "빨래"]
    with closing(sqlite3.connect(kept)) as db:
        assert db.execute("SELECT note FROM tasks").fetchone() == ("우유",)


def test_a_new_store_has_no_copy_and_one_that_is_current_is_left_alone(tmp_path):
    path = words(tmp_path / "in" / "words.db", TWO)
    assert path.stat().st_mode & 0o777 == 0o600 and not (path.parent / "copies").exists()
    was = path.read_bytes()
    stores.connect(path, TWO).close()
    assert path.read_bytes() == was
    assert stores.number_of(stores.connect(":memory:", TWO)) == 2


def broken(db):
    db.execute("INSERT INTO words (text) VALUES ('반쯤')")
    raise sqlite3.OperationalError("the disk went away")


@pytest.mark.parametrize(("step", "why"), [
    (Rows(broken, due=lambda db: True, tables=("words",)), "the disk went away"),
    (Rows(lambda db: db.execute("DELETE FROM words WHERE id = 1"), due=lambda db: True), "had 3 rows and has 2"),
    (Objects("CREATE TABLE IF NOT EXISTS bad (id INTEGER, id INTEGER);"), "duplicate column"),
])
def test_a_step_that_fails_leaves_the_store_as_it_was(tmp_path, step, why):
    path = words(tmp_path / "words.db")
    was, form = path.read_bytes(), Form("words", (BASE, MARK, Step("1.2", "a bad one", (step,))))
    with pytest.raises(StoreError, match=why):
        stores.check(path, form)
    for _ in range(3):  # a service that is started again and again does not heap copies up
        with pytest.raises(StoreError, match=f"is as it was: .*{why}"):
            stores.connect(path, form)
    assert path.read_bytes() == was and not stores.copies(path)
    stores.connect(path, ONE).close()  # the version before opens it as ever


def test_the_copy_stays_when_the_store_is_not_what_it_was(tmp_path, monkeypatch):
    path = words(tmp_path / "words.db")
    monkeypatch.setattr(stores, "_same", lambda a, b: False)
    with pytest.raises(StoreError, match="its copy: .*words.form1"):
        stores.connect(path, Form("words", (BASE, Step("1.1", "a bad one", (Rows(broken, due=lambda db: True, tables=("words",)),)))))
    assert held(stores.copies(path)[0]) == held(path)


def test_a_reference_a_step_breaks_is_found(tmp_path):
    first = Step("1.0", "two", (Objects("CREATE TABLE IF NOT EXISTS a (id INTEGER PRIMARY KEY);\n"
                                        "CREATE TABLE IF NOT EXISTS b (a INTEGER REFERENCES a(id));"),))
    path = tmp_path / "two.db"
    with closing(stores.connect(path, Form("two", (first,)))) as db, db:
        db.execute("INSERT INTO a VALUES (1)")
        db.execute("INSERT INTO b VALUES (1)")
    bad = Step("1.1", "renumbered", (Rows(lambda db: db.execute("UPDATE a SET id = 7"), due=lambda db: True),))
    with pytest.raises(StoreError, match="name rows that are not there"):
        stores.connect(path, Form("two", (first, bad)))
    assert sqlite3.connect(path).execute("SELECT id FROM a").fetchall() == [(1,)] and not stores.copies(path)


def test_without_a_whole_copy_nothing_is_moved(tmp_path, monkeypatch):
    path = words(tmp_path / "words.db")
    was = path.read_bytes()
    monkeypatch.setattr(stores, "_whole", lambda db: "row 3 missing from index")
    with pytest.raises(StoreError, match="the copy of .* is not whole"):
        stores.connect(path, TWO)
    assert path.read_bytes() == was and not list((tmp_path / "copies").iterdir())


def test_a_store_of_a_later_version_is_not_opened(tmp_path):
    path = words(tmp_path / "words.db", TWO)
    was = path.read_bytes()
    for look in (lambda: stores.connect(path, ONE), lambda: stores.check(path, ONE)):
        with pytest.raises(StoreError, match="in form 2, made by a later version; this one knows form 1"):
            look()
    assert path.read_bytes() == was


@pytest.mark.parametrize("journal", ["DELETE", "WAL"])
def test_two_that_open_it_at_once_move_it_once(tmp_path, journal):
    path = words(tmp_path / "words.db", n=2000)
    with closing(sqlite3.connect(path)) as db:
        db.execute(f"PRAGMA journal_mode = {journal}")
    at_once, failed = threading.Barrier(6), []

    def one():
        at_once.wait()
        try:
            stores.connect(path, TWO).close()
        except StoreError as e:
            failed.append(e)
    threads = [threading.Thread(target=one) for _ in range(6)]
    [t.start() for t in threads], [t.join() for t in threads]
    assert not failed and len(stores.copies(path)) == 1 and len(held(stores.copies(path)[0])["words"][0]) == 2


def test_what_was_written_last_is_in_the_copy_of_a_store_with_a_log_beside_it(tmp_path):
    path = words(tmp_path / "words.db")
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA journal_mode = WAL")
        db.execute("INSERT INTO words (text) VALUES ('방금')")
        db.commit()
        kept = stores.copy(path)
        assert held(kept) == held(path) and not list(kept.parent.glob("*-wal"))


@pytest.mark.parametrize("journal", ["DELETE", "WAL"])
def test_a_store_in_use_is_copied_as_of_one_moment(tmp_path, journal):
    path, stop = words(tmp_path / "words.db"), threading.Event()
    with closing(sqlite3.connect(path)) as db:
        db.execute(f"PRAGMA journal_mode = {journal}")

    def write():
        with closing(sqlite3.connect(path, timeout=30)) as db:
            while not stop.wait(0.002):
                with db:
                    db.execute("INSERT INTO words (text) VALUES ('또')")
    writer = threading.Thread(target=write)
    writer.start()
    try:
        had = [len(sqlite3.connect(stores.copy(path, tmp_path / f"{i}.db")).execute("SELECT id FROM words").fetchall()) for i in range(40)]
    finally:
        stop.set()
        writer.join()
    assert had == sorted(had) and had[-1] > had[0]


def test_the_newest_copies_are_kept(tmp_path):
    path = words(tmp_path / "words.db")
    made = [stores.copy(path) for _ in range(stores.KEEP + 3)]
    (tmp_path / "copies" / "mine.db").write_bytes(b"")
    stores.connect(path, TWO).close()
    assert len(stores.copies(path)) == stores.KEEP and made[-1] in stores.copies(path) and made[0] not in stores.copies(path)
    assert (tmp_path / "copies" / "mine.db").exists()
    for i, c in enumerate(stores.copies(path)):
        os.utime(c, times=(0, time.time() - (0 if i < 2 else stores.DAYS + 1) * 86400))
    stores.connect(path, TWO).close()  # what was deleted since is not kept in them for good
    assert len(stores.copies(path)) == 2
    left = tmp_path / "copies" / "words.form1.20261227T000000.db.part"  # a copy that was not finished is no copy
    left.write_bytes(b"half")
    os.utime(left, times=(0, time.time() - 2 * 86400))
    assert left not in stores.copies(path)
    stores.connect(path, TWO).close()
    assert not left.exists()


def test_a_step_with_no_way_back_names_the_copies(tmp_path):
    path = words(tmp_path / "words.db")
    form = Form("words", (BASE, Step("1.1", "upper case", (Rows(lambda db: db.execute("UPDATE words SET text = upper(text)"), due=lambda db: True),))))
    before = held(path)
    stores.connect(path, form).close()
    with pytest.raises(StoreError, match=rf"has no way back; restore a copy: {stores.copies(path)[0].name}"):
        stores.back(path, form, 1)
    was = held(path)
    kept = stores.restore(path, stores.copies(path)[0])
    assert held(path) == before and held(kept) == was


# ── the host's ────────────────────────────────────────────────────────────


@pytest.fixture
def host(tmp_path, monkeypatch):
    """A host of 0.13.0: every store it had, where its service keeps it."""
    f = facts()
    monkeypatch.setattr(stores, "facts", lambda site=None: f)
    for name, k in NAMES.items():
        if not (MADE / "0.13.0" / f"{name}.sql").exists():
            continue
        path = k.place(f, tmp_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db:
            db.executescript((MADE / "0.13.0" / f"{name}.sql").read_text())
    return tmp_path


def run(host, *args):
    calls = []
    return stores.main(list(args), root=host, sh=lambda c: calls.append(c) or 0), calls


def test_the_way_back_takes_the_units_of_a_service_the_release_before_has_not(host, capsys):
    """The mail came with 0.34.0: an earlier installer knows none of its units. What it keeps stays."""
    f, units = facts(), host / "etc/systemd/system"
    units.mkdir(parents=True)
    mine = [units / f"{f.unit('mail')}.{x}" for x in ("socket", "service")]
    for u in (*mine, units / f"{f.unit('calendar')}.service"):
        u.write_text("[Unit]\n")
    kept = NAMES["mail"].place(f, host)
    kept.parent.mkdir(parents=True, exist_ok=True)
    stores.connect(kept, NAMES["mail"].load()).close()
    assert run(host, "back", "--before", "0.34.0") == (0, []) and all(u.exists() for u in mine)
    assert "mail        no release before 0.34.0 has it" in capsys.readouterr().out
    assert run(host, "back", "--before", "0.35.0", "--yes") == (0, []) and all(u.exists() for u in mine)  # that one has it
    code, calls = run(host, "back", "--before", "0.34.0", "--yes")
    assert code == 0 and ["systemctl", "disable", "--now", *(u.name for u in mine)] in calls and not any(u.exists() for u in mine)
    assert kept.is_file() and (units / f"{f.unit('calendar')}.service").exists()


def test_the_host_goes_back_to_the_release_before_and_a_copy_is_restored(host, capsys):
    f, k = facts(), NAMES["calendar"]
    path = k.place(f, host)
    here = {name: x for name, x in NAMES.items() if x.place(f, host).exists()}
    before = {name: held(x.place(f, host)) for name, x in here.items()}
    assert run(host, "check") == (0, []) and {name: held(x.place(f, host)) for name, x in here.items()} == before
    said = capsys.readouterr().out
    assert re.search(r"calendar +form 1 \(no number\) -> 4: .*\(0\.15\.0\).*\(0\.36\.0\).*\(0\.43\.0\); its \d+ rows kept\ncalendar +and back to form 1: the same as before", said)
    assert re.search(r"requests +form 1, nothing to move", said)
    for x in NAMES.values():
        stores.connect(x.place(f, host), x.load()).close()
    assert run(host, "back", "--before", "0.15.0") == (0, [])  # says, and does nothing
    said = capsys.readouterr().out
    assert "form 3 -> 1" in said and "Nothing was changed" in said and "board" not in said
    assert run(host, "back", "--before", "0.15.0", "--yes") == (
        0, [["systemctl", "stop", *(f"{f.unit(x)}.{kind}" for kind in ("socket", "service") for x in ("apps", "vault", "calendar"))]])
    assert held(path) == before["calendar"] and "Install a version before 0.15.0 now" in capsys.readouterr().out
    assert run(host, "back", "--before", "0.15.0", "--yes") == (0, [])
    assert run(host, "back", "--before", "0.14.0", "--yes")[1][0][2:] == [
        f"{f.unit('handbook')}.socket", f"{f.unit('handbook')}.service", f"{f.unit('runner')}@*.service"]  # every one there is
    copy = stores.copies(path)[0]
    code, calls = run(host, "restore", "calendar", copy.name, "--yes")
    assert code == 0 and [c[1] for c in calls] == ["stop", "start"] and held(path) == held(copy)
    assert run(host, "restore", "calendar", "none.db")[0] == 1 and run(host, "list", "nothing")[0] == 2
    assert run(host, "back", "--before", "soon")[0] == 2


def test_what_does_not_go_back_leaves_this_version_running(host, monkeypatch, capsys):
    k = NAMES["calendar"]
    stores.connect(k.place(facts(), host), k.load()).close()
    monkeypatch.setattr(stores, "back", lambda *a: (_ for _ in ()).throw(StoreError("the disk is full")))
    code, calls = run(host, "back", "--before", "0.15.0", "--yes")
    said = capsys.readouterr().out
    assert code == 1 and [c[1] for c in calls] == ["stop", "start"] and "NO: the disk is full" in said and "Install" not in said


def test_a_store_that_cannot_be_moved_is_named_and_the_check_says_no(host, capsys):
    NAMES["requests"].place(facts(), host).write_bytes(b"not a database, whatever its name" * 40)
    assert run(host, "check")[0] == 1
    assert re.search(r"requests +NO: .*not a database", capsys.readouterr().out)


def test_a_store_kept_elsewhere_is_found_there(tmp_path):
    f = facts()
    for role, line in (("calendar", 'PORTAL_CALENDAR_DB="/srv/cal/mine.db"'), ("handbook", "RHB_DATA_DIR=/srv/handbook")):
        conf = tmp_path / f.conf_dir(role).lstrip("/") / f"{role}.env"
        conf.parent.mkdir(parents=True)
        conf.write_text(f"# PORTAL_CALENDAR_DB=/no\n{line}\n")
    assert NAMES["calendar"].place(f, tmp_path) == tmp_path / "srv/cal/mine.db"
    assert NAMES["board"].place(f, tmp_path) == tmp_path / "srv/handbook/board.db"
    assert NAMES["apps"].place(f, tmp_path) == tmp_path / f.state_dir("apps").lstrip("/") / "store.db"


def test_the_list_of_stores_is_where_the_services_keep_them(monkeypatch):
    for k in stores.STORES:
        monkeypatch.delenv(k.setting, raising=False)
    monkeypatch.delenv("STATE_DIRECTORY", raising=False)
    said = {str(v) for v in vars(Settings()).values() if isinstance(v, str) and v.endswith(".db")}
    assert {str(k.place(facts(), Path("/nowhere"))).removeprefix("/nowhere") for k in stores.STORES if k.role != "handbook"} == said
    assert [k.name for k in stores.STORES] == list(NAMES)


# ── the rule ──────────────────────────────────────────────────────────────

ELSEWHERE = {  # what else opens an SQLite file to write, and why it is not one of these stores
    "portal/vault.py": "a vault's index: made again from the notes",
    "portal/photoindex.py": "a photo folder's index: made again from the photos",
    "refhandbook/store.py": "a person's handbook: its own copy and migration (kernel/runtime.py)",
    "refhandbook/cli.py": "the copy migrate-check tries that migration on",
}
WIDENED = {  # of those, what is given a column where it is, because making it again takes long; an earlier release passes over the column
    "portal/photoindex.py": "400,000 photos are hours of reading",
}
FORMS = {  # each step that is out, as it was written: a file that has had it is never asked again
    # the last of vault went out in 0.41.1 as 0.42.0 and was named by its own release after: nothing it does is another
    "requests": ["2583f9dc7d84"],
    "invites": ["7c989ad82680"],
    "projects": ["9710672e8b3e"],
    "devices": ["7bee3fcac59e"],
    "apps": ["ac92e0111664"],
    "vault": ["536f41e394ea", "d3caff231f94", "31099c805ff6", "e8f372fb26bc", "ee04d0cdc937", "cdfe79d993d8", "217cc342f95c", "0a2223e97a0a", "3299509484ef"],
    "calendar": ["6066b58fb524", "a4c1798be0c3", "7b2b1bed8d3c", "09d84299b73a"],
    "mail": ["144ba26dfb3f"],
    "auth": ["93f34492f35d"],
    "board": ["63fc8d850bd3", "a06cdd83a0fa"],
    "agent-keys": ["add8080c6eaa", "01f05b84ac18"],
    "blog": ["f1c3a2b9aac2", "dbdb134fc41c", "f0e7b5cbcb61"],
    "shelf": ["0331b70751ce"],
    "acting": ["a46f9afe614e"],
    "acts": ["fd56c91ca699"],
    "push": ["26bbab7da97b"],
}


def written(step: Step) -> str:
    said = [step.since]
    for c in step.changes:
        match c:
            case Objects(sql):
                said += [" ".join(re.sub(r"--[^\n]*", "", s).split()) for s in stores._statements(sql)]
            case Columns(table, columns):
                said += [f"{table}.{name} {ddl}" for name, ddl in columns]
            case Rows(run, tables=tables):
                said.append(f"{run.__name__} {tables}")
    return hashlib.sha256("\n".join(said).encode()).hexdigest()[:12]


def test_every_release_that_is_out_has_its_stores_here():
    """A version is raised with the stores of the one before it: tests/stores/make.py, run with that one's code."""
    now = tomllib.loads((REPO / "pyproject.toml").read_text())["project"]["version"]
    out = {f.stem for f in RELEASES.glob("*.md") if stores.release(f.stem) < stores.release(now)}
    assert out <= {release for release, _ in OLD}


def test_a_step_that_is_out_is_not_rewritten():
    """What a store is to change to is a new Step, at the end of its form, with the release that brings it. Its line is
    added here; a line that is there is changed only while its release is not out."""
    assert {k.name: [written(s) for s in k.load().steps] for k in stores.STORES} == FORMS


def test_nothing_changes_a_stores_form_but_a_step():
    wrong = []
    for file in sorted((REPO / "src").rglob("*.py")):
        name = str(file.relative_to(REPO / "src"))
        if name == "portal/stores.py":
            continue
        for n in ast.walk(ast.parse(file.read_text())):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and re.search(r"\bALTER\s+TABLE\s+\w|\bDROP\s+COLUMN\b", n.value) and name not in WIDENED:
                wrong.append(f"{name}:{n.lineno} changes a table")
            if isinstance(n, ast.Call) and ast.unparse(n.func) == "sqlite3.connect" and "mode=ro" not in ast.unparse(n) and name not in ELSEWHERE:
                wrong.append(f"{name}:{n.lineno} opens a file to write, past stores.connect")
    assert not wrong


def test_a_form_is_declared_in_order_and_made_only_of_what_may_be_run_twice():
    with pytest.raises(ValueError, match="order of their releases"):
        Form("x", (MARK, BASE))
    with pytest.raises(ValueError, match="IF NOT EXISTS"):
        Objects("CREATE TABLE a (b);")
    with pytest.raises(ValueError, match="has no end"):
        Objects("CREATE TABLE IF NOT EXISTS a (b)")
