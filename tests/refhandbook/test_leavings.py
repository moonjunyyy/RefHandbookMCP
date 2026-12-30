"""What a conversation leaves in /work is said at its end, and what is old there is asked about (leavings.py)."""

import os
import time

import pytest

from refhandbook import graphs, leavings, server, work_api, workqueue

from .conftest import token


@pytest.fixture
def there(tmp_path, monkeypatch):
    """A store on disk, whose sandbox has a /work with something in it from before."""
    from refhandbook.store import Handbook

    hb = Handbook(str(tmp_path / "u.db"))
    monkeypatch.setattr(server, "_handbook", hb)
    graphs.bind(hb)
    work = tmp_path / "u.db.sandbox" / "work"
    (work / "before").mkdir(parents=True)
    yield work
    graphs.bind(None)


def made(work, name: str, days: float = 0, size: int = 5000):
    (work / name).mkdir()
    f = work / name / "a.bin"
    f.write_bytes(b"x" * size)
    at = time.time() - days * leavings.DAY
    for p in (f, work / name):
        os.utime(p, (at, at))


def test_end_names_what_was_not_there_when_the_conversation_began(there):
    s = token(work_api.start())
    assert "LEFT IN /work" not in work_api.end(s)
    s = token(work_api.start())
    made(there, "clone")
    (there / ".cache").mkdir()  # a program's own, no work's
    out = work_api.end(s)
    assert "LEFT IN /work since this conversation began: clone (1 MB)" in out and " · " not in out.split("LEFT IN")[1] and leavings.CARD in out


def test_a_conversation_that_goes_on_in_another_session_is_still_told_of_what_it_made_in_the_first(there):
    s = token(work_api.start())
    made(there, "clone")
    work_api.end(s)
    went_on = token(work_api.start(s, said="and now?"))
    assert went_on != s and "clone" in work_api.end(went_on)
    assert "LEFT IN" not in work_api.end(token(work_api.start()))  # another conversation: it stood there when that one began


def test_what_was_unpacked_today_is_not_old_whatever_dates_its_files_say(there):
    made(there, "node-v24", days=300)
    assert leavings.old(there, time.time()) == [] and [n for n, _ in leavings.old(there, time.time() + 8 * leavings.DAY)] == ["before", "node-v24"]


def test_what_nothing_has_written_in_for_a_week_is_an_item_once_a_day_with_the_card_that_judges_it(there, monkeypatch):
    monkeypatch.setattr(leavings, "_changed", lambda st: st.st_mtime)  # the one time a test can set
    made(there, "toolchain", days=9)
    made(there, "in-use", days=9)
    (there / "in-use" / "today").write_text("x")
    made(there, "recent", days=2)
    s = token(work_api.start())
    items = [dict(r) for r in graphs.G().db.execute("SELECT * FROM k_queue WHERE ref = ?", (leavings.CARD,))]
    assert [i["session"] for i in items] == [s] and items[0]["text"].startswith("toolchain") and not items[0]["mandatory"]
    assert "in-use" not in items[0]["text"] and "recent" not in items[0]["text"]
    work_api.start()
    assert graphs.G().db.execute("SELECT count(*) FROM k_queue WHERE ref = ?", (leavings.CARD,)).fetchone()[0] == 1


def test_a_look_that_takes_too_long_or_fails_stops_nothing(there, monkeypatch):
    s = token(work_api.start())
    made(there, "big")
    monkeypatch.setattr(leavings, "LOOK", -1)
    assert "big" in work_api.end(s)
    monkeypatch.setattr(leavings, "names", lambda work: (_ for _ in ()).throw(PermissionError()))
    assert work_api.end(token(work_api.start())).startswith("ENDED")


def test_the_card_is_there_and_a_store_without_a_sandbox_says_nothing(there, hb):
    assert "without asking" in server.open_entry(leavings.CARD)
    graphs.bind(hb)
    assert leavings.folder(hb.path) is None and "LEFT IN" not in work_api.end(token(work_api.start()))
