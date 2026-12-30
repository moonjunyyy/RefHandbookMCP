"""The books (portal/budget.py): what the notes of a vault say of money, held together, and written back into them. The notes are the
only store, so each test looks at the file itself besides the answer."""
import os
from datetime import date, datetime

import pytest

from .test_money import OWN
from .test_vault import ISS, JSON, as_user, client, home, key, register  # noqa: F401
from portal import money, tables, tokens

API, TODAY = "/budget/api/v1", "2026-12-30"
WRITTEN = datetime(2026, 12, 30, 12).timestamp()  # what is said without a year is of the last one before the note was written


@pytest.fixture
def desk(client, key, home, monkeypatch):  # noqa: F811
    """alice's vault, with nothing of money in it yet, looked at anew each time."""
    monkeypatch.setattr("portal.vault.REFRESH_EVERY", 0)
    return Desk(client, as_user(key), home / "data" / "alice" / "Obsidian" / "Research", register(client, as_user(key), f"{home}/data/alice/Obsidian/Research").json()["id"])


class Desk:
    def __init__(self, client, who, root, vault):  # noqa: F811
        self.client, self.who, self.root, self.vault = client, who, root, vault

    def write(self, path, text):
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_bytes(text.encode())
        os.utime(self.root / path, (WRITTEN, WRITTEN))

    def text(self, path):
        return (self.root / path).read_bytes().decode()

    def books(self):
        return self.client.get(f"{API}/books?today={TODAY}", headers=self.who).json()["books"]

    def see(self, folder="가계부", at="2026-12", **q):
        r = self.client.get(f"{API}/book", headers=self.who, params={"vault": self.vault, "folder": folder, "at": at, "today": TODAY, **q})
        assert r.status_code == 200, r.text
        return r.json()

    def do(self, method, what, /, folder="가계부", ok=True, **d):
        r = self.client.request(method, f"{API}/{what}", headers={**self.who, **JSON}, json={"vault": self.vault, "folder": folder, "today": TODAY, **d})
        assert not ok or r.status_code < 300, r.text
        return r.json() if ok else r

    def add(self, *rows, **k):
        return self.do("POST", "rows", rows=[dict(zip(("day", "category", "what", "amount", "side"), r, strict=False)) for r in rows], **k)


def by(view, side="out"):
    return {g["category"]: (g["plan"], g["spent"]) for g in view[side]}


def test_only_who_is_signed_in_sees_a_book(desk, client, key):  # noqa: F811
    desk.write("가계부/2026-12.md", OWN)
    assert client.get(f"{API}/books?today={TODAY}").status_code == 401
    bob = client.get(f"{API}/book", headers=as_user(key, "bob"), params={"vault": desk.vault, "folder": "가계부", "today": TODAY})
    assert bob.status_code == 404
    model = tokens.issue(key, ISS, "vault", "alice", deeds=["read", "write"], act="agent")
    assert client.get(f"{API}/books?today={TODAY}", headers={"X-Auth-Token": model}).status_code == 401  # a model works on the notes themselves


def test_a_book_is_found_by_its_tables(desk):
    assert desk.books() == []
    desk.write("장비/견적.md", "| 품목 | 단가 | 수량 | 금액 |\n|---|---|---|---|\n| 렌즈 | 100,000 | 2 | 200,000 |\n")
    desk.write("일지/2026-12.md", "| 날짜 | 체중 |\n|---|---|\n| 12/1 | 70.2 |\n")
    assert desk.books() == []
    desk.write("돈/2026/12월.md", "## 예산\n|항목|한도|\n|-|-|\n|식비|300,000|\n\n## 지출\n|날짜|항목|금액|\n|-|-|-|\n|3일|식비|9,000|\n")
    desk.write("돈/2027/1월.md", "## 지출\n|날짜|항목|금액|\n|-|-|-|\n|3일|식비|8,000|\n")
    desk.write("여행/2026-08 오사카.md", "## 쓴 돈\n|날짜|내용|금액|\n|-|-|-|\n|8/3|라멘|¥1,200|\n")
    got = desk.books()
    assert [(b["folder"], b["months"], b["notes"], b["last"]) for b in got] == [("돈", 2, 2, "2027-01"), ("여행", 1, 1, "2026-08")]  # a year's folder is not another book
    assert by(desk.see("돈")) == {"식비": (300000, 9000)} and by(desk.see("돈", "2027-01")) == {"식비": (None, 8000)}
    assert desk.see("여행", "2026-08")["currency"] == "JPY"
    (desk.root / "여행" / "2026-08 오사카.md").unlink()
    assert [b["folder"] for b in desk.books()] == ["돈"]


def test_a_month_by_category(desk):
    desk.write("가계부/2026-12.md", OWN)
    v = desk.see()
    assert by(v) == {"식비": (400000, 12000), "교통": (80000, 12000)} and v["currency"] == "KRW" and v["plan_of"] == "month" and v["opens"] == "month"
    assert [i["what"] for i in v["out"][0]["items"]] == ["환불", "저녁", "점심 | 커피"] and v["unread"] == v["unknown"] == v["doubts"] == v["sums"] == []
    assert v["months"] == [{"month": "2026-12", "plan": 480000, "spent": 24000, "in": 0}] and v["categories"] == ["식비", "교통"] and v["note"] == {"path": "가계부/2026-12.md", "there": True}


def test_by_hand_and_from_the_page_come_to_the_same(desk):
    """The condition the design was given: a row written in Obsidian and one written here are the same row."""
    desk.write("가계부/2026-12.md", OWN)
    desk.add(("2026-12-08", "식비", "빵 | 우유", 5000))
    page, text = desk.see(), desk.text("가계부/2026-12.md")
    assert text == OWN.replace("| | | | |", "| 12/8 | 식비 | 빵 \\| 우유 | 5,000원 |".replace("원", ""))  # the empty row at the end was filled, and nothing else was touched
    desk.write("가계부/2026-12.md", OWN.replace("| | | | |", "| 2026년 12월 8일 | 식비 | 빵 | 5000원 |"))
    assert by(desk.see()) == by(page) == {"식비": (400000, 17000), "교통": (80000, 12000)}


def test_a_row_goes_where_its_day_is(desk):
    base = "## 쓴 것\n\n| 날짜 | 내용 | 금액 |\n|---|---|---|\n| 12/3 | 가 | 1,000 |\n| | 나 | 1,000 |\n| 12/9 | 다 | 1,000 |\n| 합계 | | 3,000 |\n\n끝.\n"
    desk.write("가계부/2026-12.md", base)
    desk.add(("2026-12-05", "", "라", 500), ("2026-12-10", "식비", "마", 250))
    assert desk.text("가계부/2026-12.md").split("\n")[4:12] == ["| 12/3 | 가 | 1,000 |", "| | 나 | 1,000 |", "| 12/5 | 라 | 500 |", "| 12/9 | 다 | 1,000 |", "| 12/10 | 마 #식비 | 250 |", "| 합계 | | 3,750 |", "", "끝."]
    assert by(desk.see()) == {"": (None, 3500), "식비": (None, 250)} and desk.see()["sums"] == []
    down = "| 거래일 | 내용 | 출금 | 입금 | 잔액 |\r\n|---|---|---|---|---|\r\n| 2026.12.09 | 다 | 1,000 | | 5 |\r\n| 2026.12.03 | 가 | 1,000 | | 6 |\r\n"
    desk.write("통장/2026-12.md", down)
    desk.add(("2026-12-05", "", "라", 500), ("2026-12-10", "", "월급", 9000, "in"), folder="통장")
    assert desk.text("통장/2026-12.md").split("\r\n")[2:6] == ["| 2026.12.10 | 월급 |  | 9,000 |  |", "| 2026.12.09 | 다 | 1,000 | | 5 |", "| 2026.12.05 | 라 | 500 |  |  |", "| 2026.12.03 | 가 | 1,000 | | 6 |"]


def test_a_sum_that_was_wrong_is_said_and_left(desk):
    desk.write("가계부/2026-12.md", "## 계획\n| 분류 | 금액 |\n|---|---|\n| 식비 | 1,000 |\n| 합계 | 9,000 |\n")
    assert [(s["said"], s["counted"]) for s in desk.see()["sums"]] == [(9000, 1000)]
    desk.do("PUT", "plan", at="2026-12", category="교통", amount=500)
    assert "| 합계 | 9,000 |" in desk.text("가계부/2026-12.md") and by(desk.see()) == {"식비": (1000, 0), "교통": (500, 0)}


def test_the_first_month_and_the_next(desk):
    v = desk.see()
    assert v["note"] == {"path": "가계부/2026-12.md", "there": False} and v["out"] == []
    desk.do("POST", "month", at="2026-12")
    text = desk.text("가계부/2026-12.md")
    assert text.startswith("# 2026년 12월 가계부\n\n## 계획\n\n| 분류 | 금액 |\n| --- | ---: |\n\n## 쓴 것\n") and [b["folder"] for b in desk.books()] == ["가계부"]
    assert desk.do("POST", "month", at="2026-12", ok=False).status_code == 409
    desk.do("PUT", "plan", at="2026-12", category="식비", amount=400000)
    desk.add(("2026-12-03", "식비", "점심", 12000), ("2027-01-02", "식비", "떡국", 9000))
    assert by(desk.see()) == {"식비": (400000, 12000)}
    assert by(desk.see(at="2027-01")) == {"식비": (400000, 9000)}  # the note of the next month was begun with the plan of the last
    assert desk.text("가계부/2027-01.md") == "# 2027년 1월 가계부\n\n## 계획\n\n| 분류 | 금액 |\n| --- | ---: |\n| 식비 | 400,000 |\n\n## 쓴 것\n\n| 날짜 | 분류 | 내용 | 금액 |\n| --- | --- | --- | ---: |\n| 2027-01-02 | 식비 | 떡국 | 9,000 |\n"


def test_a_month_is_begun_as_its_person_has_them(desk):
    desk.write("돈/2026년/12월 돈.md", "# 12월의 돈\n\n아껴 쓰자.\n\n## 예산\n\n|한도|항목|\n|-:|-|\n|400000원|식비|\n|400000원|합계|\n\n지출 내역\n\n|금액|어디서|언제|비목|\n|-|-|-|-|\n|12000원|김밥|12월 3일(목)|식비|\n")
    desk.add(("2027-01-04", "식비", "떡국", 9000), folder="돈")
    assert desk.text("돈/2027년/1월 돈.md") == "# 1월의 돈\n\n## 예산\n\n|한도|항목|\n|-:|-|\n|400000원|식비|\n|400000원|합계|\n\n지출 내역\n\n|금액|어디서|언제|비목|\n|-|-|-|-|\n|9,000|떡국|2027-01-04|식비|\n"
    desk.write("Budget/December 2026.md", "## Transactions\n| Date | Payee | Amount |\n|---|---|---|\n| Dec 3 | Bus | $1.50 |\n")
    desk.add(("2027-01-04", "", "Bus", 1.5), folder="Budget")
    assert "| 2027-01-04 | Bus | 1.50 |" in desk.text("Budget/January 2027.md")


def test_a_column_that_was_known_by_its_cells_says_what_it_is_when_it_is_empty(desk):
    desk.write("돈/2026-12.md", "## 쓴 돈\n| 어느 때 | 무어 | 얼마나 |\n|---|---|---|\n| 12/3 | 김밥 | 3,000 |\n")
    desk.add(("2027-01-04", "", "떡국", 9000), folder="돈")
    assert "| 날짜 (어느 때) | 내용 (무어) | 금액 (얼마나) |\n|---|---|---|\n| 2027-01-04 | 떡국 | 9,000 |" in desk.text("돈/2027-01.md")


def test_an_amount_out_that_is_written_below_nothing(desk):
    desk.write("통장/2026-12.md", "| Date | Description | Money Out | Money In |\n|---|---|---|---|\n| 03/12/2026 | Tea | -5.40 | |\n| 25/12/2026 | Pay | | 900.00 |\n")
    desk.add(("2026-12-26", "", "Bus", 2.75), folder="통장")
    assert "| 26/12/2026 | Bus | -2.75 |  |" in desk.text("통장/2026-12.md") and desk.see("통장")["out"][0]["spent"] == 8.15


def test_a_row_is_changed_and_taken_off(desk):
    desk.write("가계부/2026-12.md", OWN)
    row = next(i for i in desk.see()["out"][0]["items"] if i["what"] == "점심 | 커피")
    at = {k: row[k] for k in ("path", "line", "was")}
    desk.do("PATCH", "rows", **at, to={"day": "2026-12-04", "category": "식비", "what": "점심", "amount": 11000})
    lines = desk.text("가계부/2026-12.md").split("\n")
    assert lines[14:16] == ["| 12/4 | 식비 | 점심 | 11,000 |", "| 12/3 | 식비 | 저녁 | 9,500 |"]  # the next had its day from this one, and keeps it
    assert desk.do("PATCH", "rows", **at, to={"day": "2026-12-04", "category": "", "what": "", "amount": 1}, ok=False).status_code == 412
    row = next(i for i in desk.see()["out"][0]["items"] if i["what"] == "점심")
    undo = desk.do("POST", "off", **{k: row[k] for k in ("path", "line", "was")})["undo"]
    assert by(desk.see())["식비"] == (400000, 0)
    desk.do("POST", "undo", undo=undo)
    assert by(desk.see())["식비"] == (400000, 11000)
    # into another month: it leaves this note and goes into that one's
    done = desk.do("PATCH", "rows", **{k: row[k] for k in ("path", "line", "was")}, to={"day": "2026-11-30", "category": "식비", "what": "점심", "amount": 11000})
    assert set(done["notes"]) == {"가계부/2026-12.md", "가계부/2026-11.md"} and by(desk.see(at="2026-11"))["식비"][1] == 11000 and "11,000" not in desk.text("가계부/2026-12.md")
    desk.do("POST", "undo", undo=done["undo"])
    assert not (desk.root / "가계부/2026-11.md").exists() and by(desk.see())["식비"] == (400000, 11000)


def test_what_changed_since_is_not_undone(desk):
    desk.write("가계부/2026-12.md", OWN)
    undo = desk.add(("2026-12-08", "식비", "빵", 5000))["undo"]
    desk.write("가계부/2026-12.md", desk.text("가계부/2026-12.md") + "\n덧붙임\n")
    assert desk.do("POST", "undo", undo=undo, ok=False).status_code == 412 and "덧붙임" in desk.text("가계부/2026-12.md")
    undo = desk.do("POST", "month", at="2027-01")["undo"]
    desk.write("가계부/2027-01.md", desk.text("가계부/2027-01.md") + "\n그 사이 적은 것\n")
    assert desk.do("POST", "undo", undo=undo, ok=False).status_code == 412 and (desk.root / "가계부/2027-01.md").exists()


def test_of_two_rows_alike_none_is_guessed_at(desk):
    desk.write("가계부/2026-12.md", "## 쓴 것\n| 날짜 | 내용 | 금액 |\n|---|---|---|\n| 12/3 | 커피 | 4,500 |\n| 12/3 | 커피 | 4,500 |\n")
    row = desk.see()["out"][0]["items"][0]
    desk.write("가계부/2026-12.md", "머리말\n\n" + desk.text("가계부/2026-12.md"))
    assert desk.do("POST", "off", **{k: row[k] for k in ("path", "was")}, line=90, ok=False).status_code == 412
    desk.write("가계부/2026-12.md", desk.text("가계부/2026-12.md").replace("| 12/3 | 커피 | 4,500 |\n", "", 1))
    desk.do("POST", "off", **{k: row[k] for k in ("path", "line", "was")})  # one only: found where it is now
    assert "커피" not in desk.text("가계부/2026-12.md")


def test_a_plan_of_a_year_and_one_that_names_no_time(desk):
    desk.write("과제/2026 예산.md", "| 비목 | 예산 |\n|---|---|\n| 재료비 | 3,000,000 |\n")
    desk.write("과제/집행.md", "## 집행 내역\n| 날짜 | 비목 | 내용 | 금액 |\n|---|---|---|---|\n| 2026-03-02 | 재료비 | 렌즈 | 1,200,000 |\n| 2026-12-01 | 재료비 | 거울 | 300,000 |\n| 2027-01-05 | 재료비 | 판 | 50,000 |\n")
    v = desk.see("과제", span="year")
    assert by(v) == {"재료비": (3000000, 1500000)} and v["plan_of"] == "year" and v["opens"] == "year"
    assert by(desk.see("과제", span="month")) == {"재료비": (None, 300000)}  # a year's is not a month's
    desk.add(("2026-12-20", "여비", "기차", 60000), folder="과제")  # the table that goes on over the months takes it
    assert "| 2026-12-20 | 여비 | 기차 | 60,000 |\n| 2027-01-05" in desk.text("과제/집행.md")
    desk.write("살림/가계부.md", "## 한 달 예산\n| 분류 | 금액 |\n|---|---|\n| 식비 | 300,000 |\n\n## 내역\n| 날짜 | 분류 | 금액 |\n|---|---|---|\n| 2026-11-02 | 식비 | 200,000 |\n| 2026-12-02 | 식비 | 100,000 |\n")
    assert by(desk.see("살림")) == {"식비": (300000, 100000)} and desk.see("살림")["plan_of"] == "any"
    assert by(desk.see("살림", span="all")) == {"식비": (300000, 300000)}


def test_sums_beside_a_plan_give_way_to_the_rows(desk):
    both = "# 2026년 12월\n| 비목 | 예산 | 집행 |\n|---|---|---|\n| 재료비 | 3,000 | 1,000 |\n"
    desk.write("과제/2026-12.md", both)
    assert by(desk.see("과제")) == {"재료비": (3000, 1000)}
    desk.write("과제/2026-12.md", both + "\n## 내역\n| 날짜 | 비목 | 금액 |\n|---|---|---|\n| 12/3 | 재료비 | 700 |\n")
    v = desk.see("과제")
    assert by(v) == {"재료비": (3000, 700)} and v["left"] == 1


def test_a_note_without_a_year_stays_in_the_year_it_was_written(desk):
    desk.write("가계부/11월.md", "## 쓴 것\n| 날짜 | 내용 | 금액 |\n|---|---|---|\n| 3일 | 빵 | 4,000 |\n| 4일 | 자 | 몰라 |\n")
    later = {"today": "2028-02-01"}
    assert by(desk.see(at="2026-11", **later)) == {"": (None, 4000)} and [u["why"] for u in desk.see(at="2026-11", **later)["unread"]] == ["amount"]
    assert desk.see(at="2027-11", **later)["out"] == desk.see(at="2027-11", **later)["unread"] == []


def test_two_currencies_are_not_added(desk):
    desk.write("여행/2026-12.md", "## 쓴 돈\n| 날짜 | 내용 | 금액 |\n|---|---|---|\n| 12/1 | 표 | 300,000원 |\n| 12/2 | 라멘 | ¥1,200 |\n| 12/3 | 김밥 | 4,000원 |\n")
    v = desk.see("여행")
    assert v["out"][0]["spent"] == 304000 and v["others"] == [{"currency": "JPY", "out": 1200, "in": 0, "n": 1}]


def test_what_could_not_be_read_is_shown_and_can_be_told(desk):
    desk.write("가계부/2026-12.md", "# 돈\n\n| 분류 | 금액 |\n|---|---|\n| 식비 | 3,000 |\n\n## 쓴 것\n| 날짜 | 가게 | 결제 A | 결제 B |\n|---|---|---|---|\n| 12/1 | 김밥 | 3,000 | 2,000 |\n| 12/2 | 빵 | 약 만원 | 천 |\n| 12/3 | 물 | 1,000 | 1,000 |\n")
    v = desk.see()
    assert v["unknown"] == [] and v["out"][0]["plan"] is not None  # beside what was spent it is the plan
    d, = v["doubts"]
    pick = next(c for c in d["columns"] if c["name"] == "결제 A")
    desk.do("POST", "say", path=d["path"], line=d["line"], was=d["was"], column=pick["n"], role="amount")
    assert "| 날짜 | 가게 | 금액 (결제 A) | 결제 B |" in desk.text("가계부/2026-12.md")
    v = desk.see()
    assert v["doubts"] == [] and by(v)[""] == (None, 4000) and [(u["why"], u["counted"]) for u in v["unread"]] == [("amount", False)]
    desk.write("가계부/2026-11.md", "# 11월\n\n| 분류 | 금액 |\n|---|---|\n| 식비 | 3,000 |\n")
    u, = desk.see(at="2026-11")["unknown"]
    desk.do("POST", "say", path=u["path"], line=u["line"], was=u["was"], column=None, role="plan")
    assert desk.text("가계부/2026-11.md") == "# 11월\n\n## 계획\n\n| 분류 | 금액 |\n|---|---|\n| 식비 | 3,000 |\n" and by(desk.see(at="2026-11")) == {"식비": (3000, 0)}


def test_what_is_pasted_is_read_before_it_is_written(desk):
    desk.write("가계부/2026-12.md", OWN)
    r = desk.do("POST", "read", text="이용일자\t가맹점명\t이용금액\n2026.12.05\t택시\t12,000\n2026.12.09\t점심 특선\t9,000\n2026.12.10\t몰라\t약간")
    assert [(x["day"], x["category"], x["guessed"], x["there"], x["why"]) for x in r["rows"]] == [("2026-12-05", "교통", True, True, ""), ("2026-12-09", "식비", True, False, ""), ("", "", False, False, "amount")]
    assert [c["name"] for c in r["columns"]] == ["이용일자", "가맹점명", "이용금액"] and desk.text("가계부/2026-12.md") == OWN
    one, = desk.do("POST", "read", text="점심 12,000 교통")["rows"]
    assert (one["day"], one["category"], one["what"], one["amount"]) == (TODAY, "교통", "점심", 12000)


def test_a_book_is_not_a_way_into_the_rest_of_the_vault(desk):
    desk.write("가계부/2026-12.md", OWN)
    for d in ({"path": "Home.md", "line": 0, "was": "# Home"}, {"path": "../x.md", "line": 0, "was": ""}):
        assert desk.do("POST", "off", **d, ok=False).status_code == 404
        assert desk.do("PATCH", "rows", **d, to={"day": TODAY, "amount": 1}, ok=False).status_code == 404
    assert desk.do("POST", "undo", undo=[{"path": "Home.md", "text": "", "sha256": ""}], ok=False).status_code == 404
    assert desk.do("POST", "month", folder="../..", at="2026-12", ok=False).status_code == 400 and desk.do("POST", "month", folder=".obsidian", at="2026-12", ok=False).status_code == 400
    for bad in ({"rows": []}, {"rows": [{"day": "x", "amount": 1}]}, {"rows": [{"day": TODAY, "amount": "많이"}]}, {"rows": [{"day": TODAY, "amount": 1e30}]}, {"rows": "x"}):
        assert desk.do("POST", "rows", **bad, ok=False).status_code == 400


FORMS = [("가계부/2026-12.md", OWN),
         ("가계부/12월.md", "예산\n\n|한도|항목|\n|-:|-|\n|400000원|식비|\n\n지출 내역\n\n금액 | 어디서 | 언제 | 비목\n---|---|---|---\n12000원 | 김밥 | 12월 3일(목) | 식비\n4500원 | 커피 | 12월 14일(월) | 식비"),
         ("가계부/2026-12.md", "| 날짜 | 구분 | 분류 | 내용 | 금액 | 비고 |\r\n|---|---|---|---|---|---|\r\n| 2026-12-01 | 지출 | 식비 | 점심 | 12,000 | a |\r\n| 2026-12-09 | 수입 | 용돈 | 엄마 | 50,000 | |\r\n"),
         ("가계부/December 2026.md", "## Transactions\n| Date | Description | Category | Amount |\n|---|---|---|---|\n| 12/03/2026 | Blue Bottle | 식비 | -5.40 |\n| 12/16/2026 | Bus | Transit | -1.50 |\n| Total | | | -6.90 |\n"),
         ("가계부/가계부.md", "> [!note] 지출\n> | 날짜       | 내용      |   금액 | 분류 |\n> | ---------- | --------- | -----: | ---- |\n> | 2026-12-01 | 책        | 15,000 | 문화 |\n> | 2026-11-20 | 펜        |  1,000 | 문화 |\n\n끝"),
         ("가계부/2026-12.md", "## 쓴 것\n\n| 날짜 | 분류 | 내용 | 금액 |\n|---|---|---|---|\n")]


@pytest.mark.parametrize("path,text", FORMS)
@pytest.mark.parametrize("day,value", [("2026-12-01", 7000), ("2026-12-10", 1234.5), ("2026-12-31", 900)])
def test_whatever_form_a_table_has_a_row_goes_in_and_out_of_it(desk, path, text, day, value):
    """One row is put in, read back as what was written, and taken off: the note is to the letter what it was."""
    desk.write(path, text)
    before = desk.see()
    desk.add((day, "식비", "새것", value))
    after = desk.see()
    new, = [i for g in after["out"] for i in g["items"] if i["what"] == "새것"]
    assert (new["day"], new["category"], new["amount"], new["path"]) == (day, "식비", value, path)
    assert sum(g["spent"] for g in after["out"]) == pytest.approx(sum(g["spent"] for g in before["out"]) + value) and after["sums"] == before["sums"]
    now, was = desk.text(path).split("\n"), text.split("\n")
    assert len(set(now) - set(was)) <= 2 + ("합계" in text or "Total" in text)
    desk.do("POST", "off", **{k: new[k] for k in ("path", "line", "was")})
    left = desk.text(path)
    assert left.replace("\n| | | | |", "") == text.replace("\n| | | | |", "")


@pytest.mark.parametrize("text,want", [
    ("| 날짜 | 내용 | 금액 |\n|---|---|---|\n| 12/3 | 가 | 1 |\n| 12/9 | 다 | 1 |\n| | | |\n| | | |\n| 합계 | | 2 |\n", "가 a b 다 c d e 합계"),
    ("| 날짜 | 내용 | 금액 |\n|---|---|---|\n| 12/9 | 다 | 1 |\n| 12/3 | 가 | 1 |\n", "e d c 다 b a 가"),
    ("| 날짜 | 내용 | 금액 |\n|---|---|---|\n| 12/9 | 다 | 1 |\n| 12/3 | 가 | 1 |\n| 12/5 | 나 | 1 |\n", "다 가 나 a b c d e"),
    ("| 날짜 | 내용 | 금액 |\n|---|---|---|\n", "a b c d e")])
def test_many_at_once_stand_each_in_its_place(desk, text, want):
    desk.write("가계부/2026-12.md", "## 쓴 것\n" + text)
    desk.add(*[(f"2026-12-{d:02}", "", w, 1) for w, d in (("e", 20), ("a", 4), ("c", 9), ("b", 8), ("d", 11))])
    names = [c for line in desk.text("가계부/2026-12.md").split("\n")[3:] for c in line.split("|")[1:3] if c.strip() and "/" not in c and "-12-" not in c]
    assert " ".join(x.strip() for x in names) == want and sum(g["spent"] for g in desk.see()["out"]) == 5 + text.count("| 1 |")


def test_a_note_that_obsidian_writes_meanwhile_is_read_again(desk, monkeypatch):
    desk.write("가계부/2026-12.md", OWN)
    from portal import vault
    once, real = [], vault.Vault.write

    def write(self, rel, text, sha):
        if not once:
            once.append(1)
            desk.write(rel, OWN.replace("택시", "버스"))
        return real(self, rel, text, sha)
    monkeypatch.setattr(vault.Vault, "write", write)
    desk.add(("2026-12-08", "식비", "빵", 5000))
    assert "버스" in desk.text("가계부/2026-12.md") and "빵" in desk.text("가계부/2026-12.md")


def test_the_site_writes_what_it_reads():
    """The words the site puts into a note are the ones it knows them by, in each language."""
    from portal import budget
    for lang in ("ko", "en"):
        for side in ("out", "in"):
            for kind in ("plan", "spent"):
                r, = money.read(budget._new(kind, side, lang), "x/2026-12.md", date(2026, 12, 30))
                assert (r.kind, r.side, r.sure) == (kind, side, True) and tables.read(budget._new(kind, side, lang))
