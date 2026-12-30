"""What a note's tables say of money (portal/money.py, portal/tables.py): nobody tells the site which table is which, so what it takes
them for is measured over the ways people and banks write them."""
from datetime import date
from decimal import Decimal

import pytest

from portal import money, tables

TODAY = date(2026, 12, 30)
OWN = """# 2026년 12월 가계부

## 계획

| 분류 | 금액 |
| --- | ---: |
| 식비 | 400,000 |
| 교통 | 80,000 |
| 합계 | 480,000 |

## 쓴 것

| 날짜 | 분류 | 내용 | 금액 |
| --- | --- | --- | ---: |
| 12/3 | 식비 | 점심 \\| 커피 | 12,000 |
|  | 식비 | 저녁 | 9,500 |
| 12/5 | 교통 | 택시 | 1.2만원 |
| 12/6 | 식비 | 환불 | -9,500 |
| | | | |
"""


def said(text, path="가계부/2026-12.md"):
    """Each table as (kind, its rows as day · category · what · amount · side)."""
    return [(r.kind, [(f"{i.day:%m-%d}" if i.day else "", i.category, i.what, float(i.value), i.side) for i in r.items]) for r in money.read(text, path, TODAY)]


@pytest.mark.parametrize("text,value,currency", [
    ("12,000", 12000, ""), ("₩12,000", 12000, "KRW"), ("12,000원", 12000, "KRW"), ("-12,000", -12000, ""), ("(12,000)", -12000, ""), ("△1,200", -1200, ""),
    ("3만 5천원", 35000, "KRW"), ("만원", 10000, "KRW"), ("1억 2,000만", 120000000, ""), ("12만5000", 125000, ""), ("$12.50", 12.5, "USD"), ("USD 35", 35, "USD"),
    ("12.000", 12000, ""), ("1.234,56", 1234.56, ""), ("12,50", 12.5, ""), ("4.5k", 4500, ""), ("12,000-", -12000, ""), ("１２，０００원", 12000, "KRW")])
def test_an_amount_is_read_as_it_is_written(text, value, currency):
    assert money.amount(text) == money.Amount(Decimal(str(value)), currency)


@pytest.mark.parametrize("text", ["", "-", "원", "약 만원", "12,0000", "1,2,3", "$5원", "12/3", "9" * 40])
def test_what_is_no_amount_is_none(text):
    assert money.amount(text) is None


@pytest.mark.parametrize("text,ymd", [
    ("2026-12-03", (2026, 12, 3)), ("2026.12.03.", (2026, 12, 3)), ("2026년 12월 3일", (2026, 12, 3)), ("26.12.03", (2026, 12, 3)), ("12/3", (None, 12, 3)),
    ("12월 3일(목)", (None, 12, 3)), ("3일", (None, None, 3)), ("20261203", (2026, 12, 3)), ("2026-12-03 14:22", (2026, 12, 3)), ("Dec 3", (None, 12, 3)),
    ("3 Dec 2026", (2026, 12, 3)), ("12/03/2026", (2026, 12, 3)), ("Thu, Dec 3", (None, 12, 3)), ("13/12", (None, 12, 13)), ("2026-13-45", None), ("점심", None)])
def test_a_day_is_read_as_it_is_written(text, ymd):
    d = money.day_of(text, lone=True, year=2026)
    assert (d and (d.y, d.m, d.d)) == ymd


@pytest.mark.parametrize("name,month", [("2026-12", "2026-12"), ("2026년 12월 가계부", "2026-12"), ("202612", "2026-12"), ("December 2026", "2026-12"), ("2026 Dec", "2026-12"),
                                        ("26년 3월", "2026-03"), ("2026.1", "2026-01"), ("가계부", None), ("may be", None)])
def test_a_name_says_its_month(name, month):
    got = money.when_in(name)
    assert (got and got[0].month) == month


def test_the_two_tables_of_a_month():
    plan, spent = said(OWN)
    assert plan == ("plan", [("", "식비", "", 400000, "out"), ("", "교통", "", 80000, "out")])  # and the row that adds them up is none of them
    assert spent == ("spent", [("12-03", "식비", "점심 | 커피", 12000, "out"), ("12-03", "식비", "저녁", 9500, "out"), ("12-05", "교통", "택시", 12000, "out"), ("12-06", "식비", "환불", -9500, "out")])


@pytest.mark.parametrize("name,text,want", [
    ("columns in another order, called otherwise, captions for headings", """예산

|한도|항목|
|-:|-|
|400000원|식비|

지출 내역

금액 | 어디서 | 언제 | 비목
---|---|---|---
12000원 | 김밥 | 12월 3일(목) | 식비
4500원 | 커피 | 12월 4일(금) | 식비
""", [("plan", [("", "식비", "", 400000, "out")]), ("spent", [("12-03", "식비", "김밥", 12000, "out"), ("12-04", "식비", "커피", 4500, "out")])]),
    ("no headings at all", "|  |  |  |  |\n|--|--|--|--|\n| 2026-12-01 | 스타벅스 | 식비 | ₩5,400 |\n| 2026-12-02 | 버스 | 교통 | ₩1,500 |\n| 2026-12-03 | 김밥천국 | 식비 | ₩8,000 |\n",
     [("spent", [("12-01", "식비", "스타벅스", 5400, "out"), ("12-02", "교통", "버스", 1500, "out"), ("12-03", "식비", "김밥천국", 8000, "out")])]),
    ("a card's statement, one of it cancelled", "| 이용일자 | 승인번호 | 이용카드 | 가맹점명 | 이용금액 | 할부개월 | 상태 |\n|---|---|---|---|---|---|---|\n| 2026.12.01 | 30012345 | 1234 | 스타벅스 | 5,400 | 0 | 승인 |\n| 2026.12.02 | 30012346 | 1234 | 쿠팡 | 32,000 | 3 | 승인취소 |\n",
     [("spent", [("12-01", "", "스타벅스", 5400, "out")])]),
    ("a bank's, a column each way", "| 거래일시 | 적요 | 내용 | 출금(원) | 입금(원) | 잔액(원) |\n|---|---|---|---|---|---|\n| 2026-12-01 09:11:02 | 체크 | 스타벅스 | 5,400 | 0 | 1,000,000 |\n| 2026-12-25 10:00:00 | 급여 | 회사 | 0 | 3,000,000 | 4,000,000 |\n",
     [("spent", [("12-01", "", "스타벅스", 5400, "out"), ("12-25", "", "회사", 3000000, "in")])]),
    ("what goes out written below nothing", "## Transactions\n| Date | Description | Category | Amount |\n|---|---|---|---|\n| 12/03/2026 | Blue Bottle | Food | -$5.40 |\n| 12/15/2026 | Payroll | Income | $3,000.00 |\n| 12/16/2026 | Bus | Transit | -$1.50 |\n| 12/17/2026 | Bus | Transit | -$1.50 |\n",
     [("spent", [("12-03", "Food", "Blue Bottle", 5.4, "out"), ("12-15", "Income", "Payroll", 3000, "in"), ("12-16", "Transit", "Bus", 1.5, "out"), ("12-17", "Transit", "Bus", 1.5, "out")])]),
    ("the day before the month", "## Spent\n| Date | What | Amount |\n|---|---|---|\n| 3/12 | Tea | €2,50 |\n| 13/12 | Bread | €3,20 |\n", [("spent", [("12-03", "", "Tea", 2.5, "out"), ("12-13", "", "Bread", 3.2, "out")])]),
    ("both ways, each planned and each done", "### 수입 계획\n| 항목 | 금액 |\n|---|---|\n| 월급 | 300만원 |\n### 지출 계획\n| 항목 | 금액 |\n|---|---|\n| 식비 | 40만원 |\n### 수입\n| 날짜 | 항목 | 금액 |\n|---|---|---|\n| 25일 | 월급 | 3,000,000 |\n### 지출\n| 날짜 | 구분 | 항목 | 금액 |\n|---|---|---|---|\n| 3일 | 식비 | 점심 | 12,000 |\n",
     [("plan", [("", "월급", "", 3000000, "in")]), ("plan", [("", "식비", "", 400000, "out")]), ("spent", [("12-25", "월급", "", 3000000, "in")]), ("spent", [("12-03", "식비", "점심", 12000, "out")])]),
    ("a column that says which way", "| 날짜 | 구분 | 분류 | 내용 | 금액 |\n|---|---|---|---|---|\n| 2026-12-01 | 지출 | 식비 | 점심 | 12,000 |\n| 2026-12-01 | 수입 | 용돈 | 엄마 | 50,000 |\n", [("spent", [("12-01", "식비", "점심", 12000, "out"), ("12-01", "용돈", "엄마", 50000, "in")])]),
    ("in a callout, the category a tag", "> [!note] 지출\n> | 날짜 | 내용 | 금액 |\n> |---|---|---|\n> | 12/1 | [[책]] #문화 | **15,000** |\n", [("spent", [("12-01", "문화", "책", 15000, "out")])]),
    ("a plan that says nothing of itself, beside what was spent", "| 분류 | 금액 |\n|---|---|\n| 식비 | 3,000 |\n\n| 날짜 | 분류 | 금액 |\n|---|---|---|\n| 12/1 | 식비 | 1,000 |\n", [("plan", [("", "식비", "", 3000, "out")]), ("spent", [("12-01", "식비", "", 1000, "out")])]),
    ("not of money", "| 날짜 | 체중 |\n|---|---|\n| 12/1 | 70.2 |\n\n| 이름 | 나이 |\n|---|---|\n| 가 | 12 |\n", [("", []), ("none", [])]),  # in a folder of money the first is asked about
    ("numbers under a heading of money", "## 쓴 것\n| 날짜 | 가게 | KRW2 |\n|---|---|---|\n| 12/1 | 김밥 | 3,000 |\n", [("spent", [("12-01", "", "김밥", 3000, "out")])]),
    ("in a block of code, in a comment", "```\n| 날짜 | 금액 |\n|---|---|\n| 12/1 | 1 |\n```\n%%\n| 날짜 | 금액 |\n|---|---|\n| 12/1 | 1 |\n%%\n", []),
])
def test_a_table_is_known_by_itself(name, text, want):
    assert said(text) == want


def test_a_plan_with_what_was_spent_beside_it():
    text = "# 2026 과제 예산\n\n| 비목 | 예산 | 집행 | 잔액 | 집행률 |\n|---|---:|---:|---:|---:|\n| 인건비 | 12,000,000 | 8,000,000 | 4,000,000 | 66% |\n| 재료비 | 3,000,000 | 3,200,000 | -200,000 | 107% |\n| 계 | 15,000,000 | 11,200,000 | 3,800,000 | |\n"
    r, = money.read(text, "과제/예산.md", TODAY)
    assert [(i.kind, i.category, int(i.value), i.month, i.summed) for i in r.items] == [("plan", "인건비", 12000000, "2026", False), ("spent", "인건비", 8000000, "2026", True), ("plan", "재료비", 3000000, "2026", False), ("spent", "재료비", 3200000, "2026", True)]


def test_what_cannot_be_told_is_said():
    r, = money.read("| 분류 | 금액 |\n|---|---|\n| 식비 | 3,000 |\n", "메모/2026-12.md", TODAY)
    assert r.kind == "" and not r.items  # a plan, or what was spent?
    r, = money.read("## 쓴 것\n| 날짜 | 가게 | 결제 A | 결제 B |\n|---|---|---|---|\n| 12/1 | 김밥 | 3,000 | 2,000 |\n", "가계부/2026-12.md", TODAY)
    assert r.doubt and r.doubt[0] == "amount" and sorted(r.doubt[1]) == [2, 3]
    r, = money.read("## 쓴 것\n| 날짜 | 내용 | 금액 |\n|---|---|---|\n| 12/1 | 책 | 약 만원 |\n| 12/2 | 펜 | |\n| 언젠가 | 자 | 1,000 |\n| ~~12/3~~ | ~~컵~~ | ~~2,000~~ |\n", "가계부/2026-12.md", TODAY)
    assert [(u.line, u.why, u.counted) for u in r.unread] == [(3, "amount", False), (4, "empty", False), (5, "day", True), (6, "cancelled", False)] and [i.what for i in r.items] == ["자"]
    r, = money.read("## 쓴 것\n| 날짜 | 내용 | 금액 |\n|---|---|\n| 12/1 | 책 | 15,000 |\n", "가계부/2026-12.md", TODAY)
    assert r.table.broken and r.kind == ""  # Obsidian draws no table of it


@pytest.mark.parametrize("text,want", [
    ("점심 12,000", ("12-30", "", "점심", 12000, "out")), ("12/3 스타벅스 5400 식비", ("12-03", "식비", "스타벅스", 5400, "out")), ("어제 택시 만원", ("12-29", "", "택시", 10000, "out")),
    ("점심 12,000 간식", ("12-30", "간식", "점심", 12000, "out")), ("12/3 5400 스타벅스", ("12-03", "", "스타벅스", 5400, "out")), ("+50000 용돈", ("12-30", "", "용돈", 50000, "in")), ("김밥 2줄 7,000원", ("12-30", "", "김밥 2줄", 7000, "out")), ("7-Eleven 3200", ("12-30", "", "7-Eleven", 3200, "out")),
    ("2026-12-03 책 15000 #문화", ("12-03", "문화", "책", 15000, "out")), ("월급 수입 300만원", ("12-30", "", "월급", 3000000, "in")), ("$12.50 lunch", ("12-30", "", "lunch", 12.5, "out")),
    ("iPhone 16 케이스 20,000", ("12-30", "", "iPhone 16 케이스", 20000, "out")), ("3만5천원 저녁 식비", ("12-30", "식비", "저녁", 35000, "out"))])
def test_one_line_is_one_thing_spent(text, want):
    x = money.line(text, TODAY, ["식비", "교통"])
    assert (f"{x.day:%m-%d}", x.category, x.what, float(x.value), x.side) == want


def test_a_line_without_an_amount_says_so():
    assert money.line("아메리카노", TODAY).why == "amount"


@pytest.mark.parametrize("text", [
    "이용일자\t가맹점명\t이용금액\n2026.12.01\t스타벅스\t5,400\n2026.12.02\t쿠팡\t32,000", "2026-12-01\t스타벅스\t5400\n2026-12-02\t쿠팡\t32000",
    '조회기간: 2026.12\n\n거래일시,적요,출금액,입금액,잔액\n2026-12-01 09:00,스타벅스,"5,400",0,"1,000"\n2026-12-02 09:00,쿠팡,"32,000",0,"1,054"',
    "12/1 스타벅스 5,400\r\n12/2 쿠팡 32,000\r\n", "| 날짜 | 내용 | 금액 |\n|---|---|---|\n| 12/1 | 스타벅스 | 5,400 |\n| 12/2 | 쿠팡 | 32,000 |",
    "거래일   내용   금액\n12/1   스타벅스   5,400\n12/2   쿠팡   32,000"])
def test_a_statement_is_read_as_it_is_pasted(text):
    rows, _ = money.pasted(text, TODAY)
    assert [(f"{x.day:%m-%d}", x.what, int(x.value), x.side) for x in rows] == [("12-01", "스타벅스", 5400, "out"), ("12-02", "쿠팡", 32000, "out")]


# ── written back

@pytest.mark.parametrize("rows,want", [
    (["12/3", "12/14"], "1/5"), (["12/03"], "01/05"), (["2026-12-03"], "2026-01-05"), (["2026. 12. 3."], "2026. 1. 5."), (["12월 3일(목)"], "1월 5일(월)"), (["3일"], "5일"), (["Dec 3"], "Jan 5"),
    (["2026-12-03 14:22"], "2026-01-05"), (["[[2026-12-03]]"], "[[2026-01-05]]"), ([], "2026-01-05"), (["26.12.03"], "26.01.05"), (["13/12", "3/12"], "5/1")])
def test_a_day_is_written_as_its_column_writes_them(rows, want):
    assert money.dated(rows, date(2026, 1, 5)) == want


@pytest.mark.parametrize("rows,want", [(["12,000"], "4,500"), (["12000"], "4500"), (["12,000원"], "4,500원"), (["₩ 900"], "₩4,500"), (["$12.50"], "$4,500.00"), (["**1,000**"], "**4,500**"), ([], "4,500"), (["3만원"], "4,500원")])
def test_an_amount_is_written_as_its_column_writes_them(rows, want):
    assert money.priced(rows, Decimal(4500)) == want


def test_a_cell_may_hold_a_bar_and_a_row_keeps_the_form_of_its_table():
    text = "| a | b |\n|---|---|\n| 1 | 2 |"
    t, = tables.read(text)
    new = tables.put(text, t, {3: [["x | y", "3"]]})
    assert new == text + "\n| x \\| y | 3 |" and tables.read(new)[0].rows[1].cells == ["x \\| y", "3"]
    even = "| 분류 | 금액    |\n| ---- | ------: |\n| 식비 | 400,000 |\n"
    t, = tables.read(even)
    assert tables.put(even, t, {3: [["교통", "80,000"]]}).split("\n")[3] == "| 교통 |  80,000 |"  # lined up as it was
    bare = "a | b\n--|--\n1 | 2\n"
    t, = tables.read(bare)
    assert tables.put(bare, t, {3: [["3", "4"]]}).split("\n")[3].strip() == "3 | 4"


def test_the_words_given_do_not_say_two_things_at_once():
    """A heading named outright is one column's in a table of one kind, but for the few that the other columns tell apart."""
    both = {}
    for kind, roles in money.ROLES.items():
        for lang in ("ko", "en"):
            seen = {}
            for role in roles:
                for w in money.words()["column"][role][lang]:
                    seen.setdefault(money.bare(w), set()).add(role)
            both |= {(kind, w): r for w, r in seen.items() if len(r) > 1}
    assert {w for _, w in both} == {"type"}


def test_numbers_that_are_not_said_to_be_money_are_not():
    text = "| 날짜 | 체중 |\n|---|---|\n| 12/1 | 70.2 |\n"
    assert money.read(text, "일지/2026-12.md", TODAY)[0].kind == "none" and money.marks(text, "일지/2026-12.md", TODAY) == set()


def test_garbage_is_read_without_harm():
    for text in ("|" * 5000, "| - " * 2000 + "\n" + "|-" * 2000, "1," * 5000, " " * 30000 + "|", "> " * 5000 + "|a|\n" + "> " * 5000 + "|-|", "(" * 5000, "만" * 3000, "|a|b|\n|-|-|\n|" + "1,234 " * 2000 + "|x|", "\\" * 5001 + "|"):
        money.marks(text, "2026-12.md", TODAY)
        money.read(text, "2026/13월.md", TODAY)
        money.pasted(text, TODAY, ["식비"])
