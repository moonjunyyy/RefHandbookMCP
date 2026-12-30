"""What a note's tables say of money (portal/money.py, portal/tables.py): nobody tells the site which table is which, so what it takes
them for is measured over the ways people and banks write them."""
import random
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


def test_the_column_of_the_amount_may_be_said():
    text = "날짜\t가게\t결제 A\t결제 B\n12/1\t김밥\t3,000\t2,000"
    rows, by = money.pasted(text, TODAY)
    assert by.doubt and [int(x.value) for x in rows] == [2000]
    rows, by = money.pasted(text, TODAY, take=2)
    assert by.doubt is None and [int(x.value) for x in rows] == [3000] and by.table.head.cells[2] == "금액 (결제 A)"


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


# Statements in the columns that banks and cards give theirs (their headings as people know them; the rows are made up): what has to come out is
# the day of the purchase, whom it was paid to, what it came to, and which way it went.
STATEMENTS = [
("KB", "거래일시\t적요\t보낸분/받는분\t송금메모\t출금액(원)\t입금액(원)\t잔액(원)\t거래점\t구분\n2026.12.03 09:11:02\t체크카드\t스타벅스강남\t\t5,400\t0\t994,600\t국민\t\n2026.12.25 10:00:00\t급여\t주식회사가나\t12월 급여\t0\t3,000,000\t3,994,600\t국민\t", [("12-03","스타벅스",5400,"out"),("12-25","주식회사가나",3000000,"in")]),
("Shinhan bank","거래일자\t거래시간\t적요\t출금(원)\t입금(원)\t내용\t잔액(원)\t거래점\n2026-12-03\t09:11:02\t신한체크\t5,400\t0\t스타벅스\t994,600\t강남\n2026-12-25\t10:00:00\t급여\t0\t3,000,000\t가나\t3,994,600\t본점",[("12-03","스타벅스",5400,"out"),("12-25","가나",3000000,"in")]),
("Woori","거래일시\t적요\t기재내용\t찾으신금액\t맡기신금액\t거래후 잔액\t취급점\n2026.12.03 09:11\t체크우리\t스타벅스\t5,400\t0\t994,600\t강남\n2026.12.25 10:00\t급여\t가나\t0\t3,000,000\t3,994,600\t본점",[("12-03","스타벅스",5400,"out"),("12-25","가나",3000000,"in")]),
("Kakao","거래일시\t구분\t거래금액\t거래 후 잔액\t거래구분\t내용\t메모\n2026.12.03 09:11:02\t출금\t-5,400\t994,600\t체크카드결제\t스타벅스\t\n2026.12.04 09:11:02\t출금\t-1,500\t993,100\t체크카드결제\t버스\t\n2026.12.25 10:00:00\t입금\t3,000,000\t3,993,100\t일반입금\t가나\t12월",[("12-03","스타벅스",5400,"out"),("12-04","버스",1500,"out"),("12-25","가나",3000000,"in")]),
("Toss","거래 일시\t적요\t거래 유형\t거래 기관\t계좌번호\t거래 금액\t거래 후 잔액\t메모\n2026.12.03 09:11:02\t스타벅스\t체크카드결제\t\t\t-5,400\t994,600\t\n2026.12.04 09:11:02\t버스\t체크카드결제\t\t\t-1,500\t993,100\t\n2026.12.25 10:00:00\t가나\t입금\t국민은행\t123-45-678\t3,000,000\t3,993,100\t",[("12-03","스타벅스",5400,"out"),("12-04","버스",1500,"out"),("12-25","가나",3000000,"in")]),
("Hyundai card","이용일\t이용카드\t이용가맹점\t이용금액\t할부개월\t적립/할인율(%)\t예상적립/할인\t결제원금\t결제 후 잔액\t수수료(이자)\n2026년 12월 03일\t본인 M\t스타벅스\t5,400\t\t0.5\t27\t5,400\t0\t0\n2026년 12월 11일\t본인 M\t쿠팡\t120,000\t3\t0.5\t600\t40,000\t80,000\t0",[("12-03","스타벅스",5400,"out"),("12-11","쿠팡",120000,"out")]),
("Samsung card","카드번호\t본인가족구분\t승인일자\t승인시각\t가맹점명\t승인금액(원)\t일시불할부구분\t할부개월\t승인번호\t취소여부\t적립포인트\t결제일\n1234\t본인\t2026.12.03\t09:11\t스타벅스\t5,400\t일시불\t0\t30012345\t-\t27\t2027.01.13\n1234\t본인\t2026.12.05\t10:11\t책방\t32,000\t일시불\t0\t30012346\t취소\t0\t2027.01.13",[("12-03","스타벅스",5400,"out")]),
("Shinhan card","거래일자\t이용카드\t가맹점명\t금액\t이용구분\t할부개월수\t매입상태\n2026.12.03 09:11\t신용123\t스타벅스\t5,400\t일시불\t\t전표매입\n2026.12.05 10:11\t신용123\t책방\t32,000\t할부\t3\t전표매입",[("12-03","스타벅스",5400,"out"),("12-05","책방",32000,"out")]),
("Chase","Transaction Date,Post Date,Description,Category,Type,Amount,Memo\n12/03/2026,12/04/2026,STARBUCKS,Food & Drink,Sale,-5.40,\n12/05/2026,12/06/2026,METRO,Travel,Sale,-2.75,\n12/15/2026,12/15/2026,Payment Thank You,,Payment,100.00,",[("12-03","STARBUCKS",5.4,"out"),("12-05","METRO",2.75,"out"),("12-15","Payment",100,"in")]),
("BofA","Date,Description,Amount,Running Bal.\n12/03/2026,STARBUCKS,\"-5.40\",\"994.60\"\n12/05/2026,METRO,\"-2.75\",\"991.85\"",[("12-03","STARBUCKS",5.4,"out"),("12-05","METRO",2.75,"out")]),
("Amex","Date,Description,Card Member,Account #,Amount\n12/03/2026,STARBUCKS,J DOE,-41001,5.40\n12/05/2026,METRO,J DOE,-41001,2.75",[("12-03","STARBUCKS",5.4,"out"),("12-05","METRO",2.75,"out")]),
("Wells Fargo, no headings","\"12/03/2026\",\"-5.40\",\"*\",\"\",\"STARBUCKS\"\n\"12/05/2026\",\"-2.75\",\"*\",\"\",\"METRO\"",[("12-03","STARBUCKS",5.4,"out"),("12-05","METRO",2.75,"out")]),
("Revolut","Type,Product,Started Date,Completed Date,Description,Amount,Fee,Currency,State,Balance\nCARD_PAYMENT,Current,2026-12-03 09:11:02,2026-12-04 01:00:00,Starbucks,-5.40,0.00,EUR,COMPLETED,94.60\nCARD_PAYMENT,Current,2026-12-05 09:11:02,2026-12-06 01:00:00,Metro,-2.75,0.00,EUR,COMPLETED,91.85",[("12-03","Starbucks",5.4,"out"),("12-05","Metro",2.75,"out")]),
("Monzo","Date,Time,Type,Name,Emoji,Category,Amount,Currency,Notes and #tags,Address,Receipt,Description,Money Out,Money In\n03/12/2026,09:11:02,Card payment,Starbucks,x,Eating out,-5.40,GBP,,1 High St,,STARBUCKS,-5.40,\n25/12/2026,09:11:02,Faster payment,Gana Ltd,,Income,3000.00,GBP,,,,GANA,,3000.00\n26/12/2026,09:11:02,Card payment,Metro,x,Transport,-2.75,GBP,,1 High St,,METRO,-2.75,",[("12-03","tarbucks",5.4,"out"),("12-25","ana",3000,"in"),("12-26","etro",2.75,"out")]),
("a sheet by hand","날짜\t무엇\t얼마\t누가\n12/3\t김밥\t4500\t나\n12/4\t우유\t2800\t너",[("12-03","김밥",4500,"out"),("12-04","우유",2800,"out")]),
("a sheet by hand 2","순번\t일시\t사용내역\t단가\t수량\t합계\t비고\n1\t12월 3일\t볼펜\t1,000\t10\t10,000\t\n2\t12월 4일\t공책\t2,000\t5\t10,000\t",[("12-03","볼펜",10000,"out"),("12-04","공책",10000,"out")]),
("a lab's","집행일\t비목\t세부내역\t거래처\t공급가액\t부가세\t집행금액\t증빙\n2026-12-03\t재료비\t렌즈\t옵틱스\t100,000\t10,000\t110,000\t세금계산서\n2026-12-09\t여비\t대전 출장\t코레일\t47,000\t0\t47,000\t카드",[("12-03","렌즈",110000,"out"),("12-09","대전 출장",47000,"out")]),
]


@pytest.mark.parametrize("name,text,want", STATEMENTS, ids=[x[0] for x in STATEMENTS])
def test_the_columns_of_banks_are_known(name, text, want):
    rows, by = money.pasted(text, TODAY)
    got = [(f"{x.day:%m-%d}" if x.day else "", x.what, float(x.value), x.side) for x in rows if not x.why]
    assert [(d, v, s) for d, _, v, s in got] == [(d, v, s) for d, _, v, s in want] and all(w[1].lower() in g[1].lower() for g, w in zip(got, want, strict=True)) and by.doubt is None, (got, by.columns)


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
    """A heading named outright is one column's in a table of one kind."""
    both = {}
    for kind, roles in money.ROLES.items():
        for lang in ("ko", "en"):
            seen = {}
            for role in roles:
                for w in money.words()["column"][role][lang]:
                    seen.setdefault(money.bare(w), set()).add(role)
            both |= {(kind, w): r for w, r in seen.items() if len(r) > 1}
    assert not both


def test_in_any_order_under_any_of_the_usual_names_a_table_is_read_the_same():
    """The words of given/money-tables.toml, the forms of a day and of an amount, and the order of the columns, drawn at random (from a seed)."""
    draw, column = random.Random(11), money.words()["column"]
    days = [lambda d: f"2026-12-{d:02}", lambda d: f"12/{d}", lambda d: f"12월 {d}일", lambda d: f"2026.12.{d:02}.", lambda d: f"{d}일", lambda d: f"26.12.{d:02}", lambda d: f"Dec {d}", lambda d: f"2026-12-{d:02} 09:11"]
    amounts = [lambda v: f"{v:,}", lambda v: f"{v:,}원", lambda v: f"₩{v:,}", str, lambda v: f"-{v:,}"]
    rows = [(3, "식비", "스타벅스", 5400), (4, "교통", "버스", 1500), (9, "식비", "김밥천국", 8000), (14, "집", "월세", 550000), (21, "식비", "장보기 마트", 63200)]
    beside = [("잔액", ["1,000,000", "998,500", "990,500", "440,500", "377,300"]), ("승인번호", ["30012345", "30012346", "30012347", "30012348", "30012349"]), ("카드", ["신한", "신한", "국민", "국민", "신한"]), ("비고", ["", "", "메모", "", ""])]
    for _ in range(800):
        day, amount, lang, sorted_ = draw.choice(days), draw.choice(amounts), draw.choice(("ko", "en")), draw.random() < .8
        cells = {"date": [day(r[0]) for r in rows], "what": [r[2] for r in rows], "amount": [amount(r[3]) for r in rows]} | ({"category": [r[1] for r in rows]} if sorted_ else {})
        head = {r: draw.choice(column[r][lang] + (column[r]["maybe"] if r in ("date", "amount") else [])) for r in cells}
        if draw.random() < .5:
            head["other"], cells["other"] = draw.choice(beside)
        elif draw.random() < .3:
            head = dict.fromkeys(head, "")
        order = draw.sample([*cells], len(cells))
        text = "\n".join([draw.choice(("## 쓴 것\n", "", "## 12월\n", "지출 내역\n")), f"| {' | '.join(head[r] for r in order)} |", "|" + "---|" * len(order), *(f"| {' | '.join(cells[r][i] for r in order)} |" for i in range(len(rows)))])
        assert said(text) == [("spent", [(f"12-{d:02}", c if sorted_ else "", w, v, "out") for d, c, w, v in rows])], text


def test_an_amount_that_is_another_thing_is_not_asked_about():
    r, = money.read("## 쓴 것\n| 날짜 | 가맹점 | 할인금액 | 이용금액 | 누적금액 |\n|---|---|---|---|---|\n| 12/1 | 김밥 | 100 | 3,000 | 9,000 |\n", "가계부/2026-12.md", TODAY)
    assert r.columns["amount"] == 3 and r.doubt is None
    r, = money.read("## 쓴 것\n| 날짜 | 결제수단 | 금액 |\n|---|---|---|\n| 12/1 | 신한카드 | 3,000 |\n", "가계부/2026-12.md", TODAY)
    assert set(r.columns) == {"date", "amount"}  # a heading that says what it is, is not taken for the words
    r, = money.read("## 계획\n| 분류 | 쓴 돈 |\n|---|---|\n| 식비 | 3,000 |\n", "가계부/2026-12.md", TODAY)
    assert not [i for i in r.items if i.kind == "plan"]  # nor what was spent for what is planned


@pytest.mark.parametrize("text", [
    "## 사용\n| 날짜 | 시약 | 양 |\n|---|---|---|\n| 12/1 | 에탄올 | 50 |\n", "## 거래처\n| 이름 | 전화 |\n|---|---|\n| 가 | 021234567 |\n", "## 목표\n| 항목 | 목표 | 실제 |\n|---|---|---|\n| 걸음 | 10000 | 8000 |\n",
    "## 연구 계획\n| 단계 | 기간 |\n|---|---|\n| 설계 | 3 |\n", "| 과목 | 점수 |\n|---|---|\n| 수학 | 90 |\n", "| 날짜 | 거리 | 시간 |\n|---|---|---|\n| 12/1 | 5.2 | 31:20 |\n", "| 전압 | 전류 |\n|---|---|\n| 1.0 | 0.02 |\n",
    "## A.2 곱\n| $m$ | 2 | 3 | 4 |\n|---|---|---|---|\n| $e_m$ | $-1$ | $0$ | $-2$ |\n", "| Sector | Order in $U$ | Result |\n|---|---|---|\n| Scalar | 0 | flat |\n| Vector | 1 | bent |\n",
    "## duplicates, run 2\n| group | same bytes | kept in place | held out |\n|---|---|---|---|\n| a | 37 | 1 | 4 |\n", "# Ledger of the claims\n## K: action plan\n| id | content | status | turn |\n|---|---|---|---|\n| K1 | read it | open | 26 |\n| K2 | write it | open | 27 |\n",
    "## 내역\n| 날짜 | 할 일 | 시간 |\n|---|---|---|\n| 12/1 | 청소 | 2 |\n", "## Plan\n| Step | Days |\n|---|---|\n| Build | 3 |\n", "## Transactions\n| Date | Isolation | Retries |\n|---|---|---|\n| 2026-12-01 | serial | 3 |\n"])
def test_a_plan_or_a_use_of_something_else_makes_no_book(text):
    """Notes of a laboratory have plans, targets, uses and records too."""
    assert money.marks(text, "실험/2026-12.md", TODAY) == set()


def test_a_dollar_that_is_escaped_is_a_dollar_and_two_of_them_are_mathematics():
    """An editor that draws mathematics has its dollars escaped."""
    assert said("## Spent\n| Date | What | Amount |\n|---|---|---|\n| 12/1 | Lunch | \\$12.50 |\n", "Budget/2026-12.md") == [("spent", [("12-01", "", "Lunch", 12.5, "out")])]
    assert money.amount("$-1$") is None and money.amount("$5 USD") == money.Amount(money.Decimal(5), "USD")


def test_in_and_out_are_columns_by_themselves_and_no_words_of_a_line():
    t = "## What we spent in December\n| Date | What | In | Out |\n|---|---|---|---|\n| 12/1 | Lunch |  | 12 |\n| 12/2 | Pay | 900 |  |\n"
    assert [(x[2], x[4]) for x in said(t, "Budget/2026-12.md")[0][1]] == [("Lunch", "out"), ("Pay", "in")]
    t = "## What we spent in December\n| Date | What | Amount |\n|---|---|---|\n| 12/1 | Lunch | 12 |\n"
    assert [(x[2], x[4]) for x in said(t, "Budget/2026-12.md")[0][1]] == [("Lunch", "out")]


def test_a_plan_by_items():
    assert said("## 예산\n| 품목 | 단가 | 수량 | 금액 |\n|---|---|---|---|\n| 렌즈 | 100,000 | 2 | 200,000 |\n| 거울 | 50,000 | 4 | 200,000 |\n", "과제/2026-12.md") == [("plan", [("", "렌즈", "", 200000, "out"), ("", "거울", "", 200000, "out")])]


def test_numbers_that_are_not_said_to_be_money_are_not():
    text = "| 날짜 | 체중 |\n|---|---|\n| 12/1 | 70.2 |\n"
    assert money.read(text, "일지/2026-12.md", TODAY)[0].kind == "none" and money.marks(text, "일지/2026-12.md", TODAY) == set()


def test_garbage_is_read_without_harm():
    for text in ("|" * 5000, "| - " * 2000 + "\n" + "|-" * 2000, "1," * 5000, " " * 30000 + "|", "> " * 5000 + "|a|\n" + "> " * 5000 + "|-|", "(" * 5000, "만" * 3000, "|a|b|\n|-|-|\n|" + "1,234 " * 2000 + "|x|", "\\" * 5001 + "|"):
        money.marks(text, "2026-12.md", TODAY)
        money.read(text, "2026/13월.md", TODAY)
        money.pasted(text, TODAY, ["식비"])
