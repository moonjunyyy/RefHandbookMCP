"""0.36.0: a to-do said to have been begun on another day, and one whose plan was made anew; and notes with tables of money, as people
write them who know of no app that reads them: a household's, a month in a form of its own and the next in another, and a project's."""

HOUSE = """# 11월 살림

아껴 쓰자.

|한도|항목|
|-:|-|
|400000|식비|
|90000|교통|
|490000|합계|

지출 내역

|금액|어디서|언제|비목|
|-:|-|-|-|
|12000|김밥|11월 3일(화)|식비|
|45000|교통카드|11월 9일(월)|교통|
|231000|장보기|11월 20일(금)|식비|
"""
CARD = """# 12월 카드

| 이용일자 | 승인번호 | 가맹점명 | 이용금액 | 상태 |
|---|---|---|---|---|
| 2026.12.02 | 30012345 | 김밥 | 9,500 | 승인 |
| 2026.12.05 | 30012399 | 책방 | 32,000 | 승인취소 |
| 2026.12.11 | 30012412 | 장보기 | 87,300 | 승인 |
"""
TEAM = """# 2026 예산

| 비목 | 예산 | 집행 | 잔액 |
|---|---:|---:|---:|
| 재료비 | 3,000,000 | 1,850,000 | 1,150,000 |
| 여비 | 800,000 | 910,000 | -110,000 |
| 계 | 3,800,000 | 2,760,000 | 1,040,000 |
"""


def day(bed):
    mina, jun = bed.person("mina").sign_in(), bed.person("jun").sign_in()
    at = "/calendar/api/v1/tasks"
    one = next(x for x in mina.get(f"{at}?list=every")["tasks"] if x["text"] == "학회 초록")
    mina.patch(f"{at}/{one['id']}", {"today": "2026-12-30", "began": "2026-12-27T00:00:00Z"})
    vaults = "/vault/api/v1/vaults"
    mine, team = mina.get(vaults)["vaults"][0]["id"], jun.get(vaults)["vaults"][0]["id"]
    mina.put(f"{vaults}/{mine}/file?path=살림/2026-11.md", {"text": HOUSE})
    mina.put(f"{vaults}/{mine}/file?path=살림/2026-12.md", {"text": CARD})
    jun.put(f"{vaults}/{team}/file?path=예산/2026 예산.md", {"text": TEAM})
