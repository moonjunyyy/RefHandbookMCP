"""What stands in the way of someone using the site is one list (reports.py), whoever leaves it — a person on a page, a
model in its work, the service that sees a thing fail — read by who left it and the administrators, taken up by an
administrator's conversation; and a version is raised with the notice that announces it (board.py, releases/)."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

from refhandbook import board, cap_api, graphs, reports, server, work_api, workqueue
from refhandbook.board import NOTICE_MAX, TITLE_MAX, Board, BoardError
from refhandbook.reports import Reach, Reports, missing_commands, shape_of

from .test_agents import keyed, pair  # noqa: F401 — fixtures
from .test_agents_api import api  # noqa: F401 — fixture
from .test_board import accounts, board as ask  # noqa: F401 — fixture
from .test_remote import built, cfg, client, key  # noqa: F401 — fixtures

REPO = Path(__file__).resolve().parents[2]


def test_a_person_leaves_a_word_and_reads_the_answer_and_nobody_elses(api):
    r = ask(api, "POST", "/reports", {"text": "위젯이 겹칩니다", "at": "/"})
    assert r.status_code == 201 and r.json()["state"] == "open" and r.json()["mine"] is True
    rid = r.json()["id"]
    assert ask(api, "POST", "/reports", {"text": " 위젯이  겹칩니다 ", "at": "/"}, uid="kim").json()["id"] == rid  # the same word: met once more
    mine = ask(api, "GET", "/reports").json()
    assert [(x["id"], x["n"], x["people"], x["by"]) for x in mine["reports"]] == [(rid, 2, 2, [])]  # who else left it is the administrators' to see
    other = ask(api, "POST", "/reports", {"text": "딴 이야기"}, uid="kim").json()["id"]
    assert other not in [x["id"] for x in ask(api, "GET", "/reports").json()["reports"]]
    assert ask(api, "PATCH", f"/reports/{rid}", {"state": "done"}).status_code == 403
    r = ask(api, "PATCH", f"/reports/{rid}", {"state": "done", "answer": "0.12 에서 고쳤습니다"}, uid="root")
    assert r.status_code == 200 and set(r.json()["by"]) == {"moon", "kim"}
    seen = ask(api, "GET", "/reports").json()["reports"][0]
    assert (seen["state"], seen["answer"]) == ("done", "0.12 에서 고쳤습니다")
    again = ask(api, "POST", "/reports", {"text": "위젯이 겹칩니다", "at": "/"}).json()  # after its answer: a new one
    assert again["id"] != rid and again["n"] == 1
    assert ask(api, "DELETE", f"/reports/{again['id']}", uid="kim").status_code == 404
    assert ask(api, "DELETE", f"/reports/{again['id']}").status_code == 200
    assert ask(api, "POST", "/reports", {"text": "  "}).status_code == 400
    assert api.get("/board/api/v1/reports").status_code == 401


def test_what_a_shell_has_not_got_is_told_from_a_file_that_is_not_there():
    out = b"""== C1Coupling
/job/script: line 1: /usr/bin/time: No such file or directory
/job/script: line 7: rsync: command not found
sh: 1: less: not found
/job/script: line 9: ./build.sh: No such file or directory
/job/script: line 9: /work/x/run: No such file or directory
cat: notes.txt: No such file or directory
/job/script: line 2: rsync: command not found
"""
    assert missing_commands(out) == ["/usr/bin/time", "rsync", "less"]
    # a word in back quotes inside double quotes is run by the shell: it is no command the container should have had
    out = b"/job/script: line 1: sorry: command not found\n/job/script: line 2: rsync: command not found\n"
    assert missing_commands(out, 'git commit -m "closes the `sorry` of S4"\nrsync -a a b') == ["rsync"]
    # an option the shell ran as a command because the variable before it was empty ($PY -m pytest): no command is missing
    out = b"/job/script: line 3: -m: command not found\n/job/script: line 4: --version: command not found\n"
    assert missing_commands(out, "$PY -m pytest -q\n$TOOL --version") == []


def test_a_refusal_is_counted_by_its_shape_not_by_what_it_was_about():
    a, b = (shape_of(f"REFUSED: no topic '{x}'. start lists the topics.") for x in ("geo", "n:3fc0"))
    assert a == b == "no topic …"
    assert shape_of("/board/api/v1/shares/9f3a11") == "/board/api/v1/shares/…"
    # a label alone says nothing of what went wrong, and what stands after it may be somebody's
    assert shape_of("query: no such column: foo. One SELECT …", "query") == "no such column"
    assert shape_of('query: near "FORM": syntax error. One SELECT', "query") == "near …: syntax error"
    for path in ("/Vault/my diary/secret.md", "/Vault/notes/secret.md", "secret.md", "'/work/x y'"):
        said = shape_of(f"{path}: not a text (912 bytes): download it, or look at it in the shell")
        assert "not a text" in said and "secret" not in said and "/work" not in said, said
    assert shape_of("no script 'x' in force. scripts: mine, yours") == "no script … in force"


@pytest.fixture
def desk(hb, tmp_path, monkeypatch):
    """A conversation of `who`'s on a server with a list."""
    monkeypatch.setattr(server, "_handbook", hb)
    graphs.G()
    who = {"uid": "root"}
    kept = Reports(tmp_path / "board.db", lambda: "0.12.0")
    monkeypatch.setattr(reports, "reach", Reach(kept, lambda: who["uid"], lambda u: u == "root"))
    return kept, who


def _said(out: str) -> int:
    return int(out.split("ITEM ", 1)[1].split()[0])


def test_a_model_leaves_a_word_and_an_administrators_conversation_takes_the_one_met_most(desk):
    kept, who = desk
    who["uid"] = "moon"
    s = work_api.start().split()[1]
    out = workqueue.push(s, "asked for a table of three topics; query cuts every cell at 120", lane="feedback")
    assert out.startswith("LEFT on the site's list of reports") and "FEEDBACK" not in work_api.start()
    assert "administrator's to take from" in workqueue.pop(s, lane="feedback")
    for _ in range(3):
        reports.seen("no such command in the container: /usr/bin/time", at="sandbox")
    assert [(r["source"], r["n"]) for r in kept.list("root", True)] == [("service", 3), ("model", 1)]

    who["uid"] = "root"
    out = work_api.start()
    assert "FEEDBACK: 2 report(s) wait" in out
    s = out.split()[1]
    g = graphs.G()
    with g.tx():
        g.db.execute("UPDATE k_queue SET state = 'done' WHERE session = ?", (s,))
    out = workqueue.pop(s, lane="feedback")
    assert "DO         no such command in the container: /usr/bin/time" in out and "WHY        feedback · service · 3×" in out
    out = workqueue.ack(s, _said(out), response="the unit tool-sys has it")
    assert "the report is answered" in out and "query cuts every cell" in out  # the next one in the same call
    assert kept.list("moon", False)[-1]["answer"] == "the unit tool-sys has it"
    work_api.end(s)  # what was taken and not answered is on the list still
    assert [r["source"] for r in kept.list("root", True, ("open",))] == ["model"]
    assert not g.db.execute("SELECT 1 FROM k_queue WHERE lane = 'user' AND ref LIKE 'report:%'").fetchone()


def test_the_reports_are_taken_before_the_sessions_own_items_and_the_whole_list_is_read_without_taking(desk):
    kept, who = desk
    for i in range(12):
        reports.seen(f"no such command in the container: tool-{chr(97 + i)}", at="sandbox")
    s = work_api.start(said="look at the reports").split()[1]  # its intake is mandatory, and in hand
    workqueue.push(s, "a piece of its own")
    g = graphs.G()
    before = g.db.execute("SELECT COUNT(*) FROM k_queue").fetchone()[0]
    listed = workqueue.pop(s, lane="feedback", peek=True)
    assert "REPORTS (12 open)" in listed and all(f"tool-{chr(97 + i)}" in listed for i in range(12))
    assert g.db.execute("SELECT COUNT(*) FROM k_queue").fetchone()[0] == before  # read, not taken
    workqueue.put(g, session=s, kind="card", ref="sys-types", mandatory=True)
    assert "report:" in workqueue.pop(s, lane="feedback").split("\n", 1)[0]
    who["uid"] = "moon"
    assert "administrator's to take from" in workqueue.pop(s, lane="feedback", peek=True)


def test_where_there_is_no_list_a_word_waits_in_the_shared_queue(hb, monkeypatch):
    monkeypatch.setattr(server, "_handbook", hb)
    monkeypatch.setattr(reports, "reach", None)
    s = work_api.start().split()[1]
    assert "· user ·" in workqueue.push(s, "the shell has no time", lane="feedback")
    reports.seen("nothing to keep it")  # and never fails


def test_a_run_that_calls_what_its_container_has_not_got_is_counted_once(desk, monkeypatch):
    kept, _ = desk

    class Ws:
        def output(self, j, which):
            return "/job/script: line 1: /usr/bin/time: No such file or directory\n" if which == "stdout" else ""

    monkeypatch.setattr(cap_api, "_NOTED", {})
    for _ in range(2):
        cap_api._note_missing(Ws(), {"id": "job:1"})
    cap_api._note_missing(Ws(), {"id": "job:2"})
    assert [(r["text"], r["n"], r["at"]) for r in kept.list("root", True)] == [("no such command in the container: /usr/bin/time", 2, "sandbox")]


def test_a_file_a_command_printed_is_no_word_of_the_shell():
    # sed of a test that holds the shell's lines: they are in the output only; what the shell says is in the error
    assert reports.streams_of_the_shell("sed -n 40,62p tests/refhandbook/test_reports.py") == ("stderr",)
    assert reports.streams_of_the_shell("make 2>&1 | tail -5") == ("stdout", "stderr")
    assert reports.streams_of_the_shell("make |& tail") == ("stdout", "stderr")
    assert reports.streams_of_the_shell("") == ("stdout", "stderr")  # a script: not known


def test_one_persons_reports_a_day_have_an_end_and_what_is_counted_does_not_use_them_up(tmp_path, monkeypatch):
    monkeypatch.setattr(reports, "PER_DAY", 3)
    r = Reports(tmp_path / "b.db")
    for i in range(5):
        r.leave("moon", "service", "seen")
    for i in range(3):
        r.leave("moon", "person", f"word {i}", now=1000.0 + i)
    with pytest.raises(BoardError):
        r.leave("moon", "person", "one more", now=1010.0)
    r.leave("moon", "person", "the day after", now=1000.0 + 90000)


# ── versions ─────────────────────────────────────────────────────────────

def test_the_version_is_raised_with_the_notice_that_announces_it():
    """A version is one number in three places (the project, its lock, its notice): raising it means writing what changed
    for the people who use the site (docs/site.md, "A version")."""
    version = tomllib.loads((REPO / "pyproject.toml").read_text())["project"]["version"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", version)
    lock = next(p for p in tomllib.loads((REPO / "uv.lock").read_text())["package"] if p["name"] == "refhandbookmcp")
    assert lock["version"] == version
    title, body = board.release_notice(version) or ("", "")
    assert title and len(title) <= TITLE_MAX and version in title and 0 < len(body) <= NOTICE_MAX
    order = [tuple(map(int, f.stem.split("."))) for f in board.RELEASES.glob("*.md")]
    assert max(order) == tuple(map(int, version.split(".")))  # the running one is the newest told of


def test_a_new_versions_notice_is_the_administrators_draft_until_it_is_posted_or_passed_over(tmp_path, monkeypatch):
    monkeypatch.setattr(board, "RELEASES", tmp_path)
    (tmp_path / "1.2.0.md").write_text("# 1.2.0 업데이트\n\n- 하나\n")
    b = Board(tmp_path / "board.db")
    assert b.unannounced("1.1.0") is None  # it has no notice of its own
    assert b.unannounced("1.2.0") == {"version": "1.2.0", "versions": ["1.2.0"], "title": "1.2.0 업데이트", "body": "- 하나",
                                      "limit": board.NOTICE_MAX}
    b.post("root", True, "1.2.0 업데이트", "- 하나", release="1.2.0")
    assert b.unannounced("1.2.0") is None
    (tmp_path / "1.3.0.md").write_text("# 1.3.0\n\n작은 고침\n")
    with pytest.raises(BoardError):
        b.pass_over("1.3.0", "moon", False)
    b.pass_over("1.3.0", "root", True)
    assert b.unannounced("1.3.0") is None and board.release_notice("../1.3.0") is None


def test_the_notices_of_versions_a_deploy_went_past_are_gathered_into_the_next_draft(tmp_path, monkeypatch):
    """site-frame U100: a deploy held back, then the next, does not lose the notice of the version between."""
    monkeypatch.setattr(board, "RELEASES", tmp_path)
    for v, line in (("1.2.0", "- 둘"), ("1.3.0", "- 셋"), ("1.4.0", "- 넷"), ("1.10.0", "- 열")):
        (tmp_path / f"{v}.md").write_text(f"# {v} 업데이트\n\n{line}\n")
    b = Board(tmp_path / "board.db")
    b._db.execute("INSERT INTO releases_passed VALUES ('글 1', '글 1', 1.5)")  # a store's word that is no version
    assert b.unannounced("1.4.0")["versions"] == ["1.4.0"]  # nothing told yet: the running one's alone, not its history
    b.post("root", True, "1.2.0 업데이트", "- 둘", release="1.2.0")
    d = b.unannounced("1.4.0")  # 1.3.0 was never deployed alone: it comes with 1.4.0, the newest first
    assert d["version"] == "1.4.0" and d["versions"] == ["1.3.0", "1.4.0"] and d["limit"] == 2 * board.NOTICE_MAX
    assert d["body"] == "## 1.4.0 업데이트\n\n- 넷\n\n## 1.3.0 업데이트\n\n- 셋" and "1.3.0" in d["title"] and "1.4.0" in d["title"]
    long = "가" * (board.NOTICE_MAX + 10)  # what is gathered may be as long as a notice for each version
    with pytest.raises(BoardError):
        b.post("root", True, d["title"], long, release="")
    n = b.post("root", True, d["title"], long, release="1.4.0")
    assert b.unannounced("1.4.0") is None and b.unannounced("1.3.0") is None  # posting the newest told them both
    assert b.edit(n.id, True, body=long + "나").body.endswith("나")  # and it can still be mended at its length
    assert b.unannounced("1.10.0")["versions"] == ["1.10.0"]  # versions in their order, not as words ("1.10" > "1.4")
    b.pass_over("1.10.0", "root", True)
    assert b.unannounced("1.10.0") is None


def test_a_board_made_before_the_versions_opens(tmp_path):
    import sqlite3

    db = sqlite3.connect(tmp_path / "board.db")
    db.execute("CREATE TABLE notices (id TEXT PRIMARY KEY, title TEXT NOT NULL, body TEXT NOT NULL, author TEXT NOT NULL,"
               " pinned INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL, updated REAL NOT NULL)")
    db.execute("INSERT INTO notices VALUES ('a', 'old', 'words', 'root', 0, 1, 1)")
    db.commit()
    db.close()
    b = Board(tmp_path / "board.db")
    assert b.notices()[0].title == "old"
    b.post("root", True, "new", "words", release="9.9.9")
