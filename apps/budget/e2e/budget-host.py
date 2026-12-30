"""The books as their service answers them (portal/budget.py, in portal/vault.py), for the screen tests: no socket — a request is a line
of JSON on stdin, its answer a line on stdout. The vault is a folder made up for it. A line {do: …} is what a person does to the notes
in Obsidian: `write` one, or say what is in it (`read`)."""
import base64
import json
import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "src")]
os.environ.setdefault("PORTAL_REALM", "M00NNY.KR")

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from portal import tokens, vault  # noqa: E402
from portal.config import Settings  # noqa: E402

UID, HOME, today = "tester", "https://www.m00nny.kr", date.today()
vault.REFRESH_EVERY = 0


def month(n: int) -> date:
    """The first of the month so many after this one."""
    m = today.year * 12 + today.month - 1 + n
    return date(m // 12, m % 12 + 1, 1)


def note(first: date, rows: list[tuple[int, str, str, int]]) -> str:
    said = "\n".join(f"| {first.month}/{d} | {c} | {w} | {a:,} |" for d, c, w, a in rows)
    return f"""# {first.year}년 {first.month}월 가계부

## 계획

| 분류 | 금액 |
| --- | ---: |
| 식비 | 400,000 |
| 교통 | 80,000 |
| 집 | 550,000 |
| 책 | 50,000 |

## 쓴 것

| 날짜 | 분류 | 내용 | 금액 |
| --- | --- | --- | ---: |
{said}

## 수입

| 날짜 | 분류 | 내용 | 금액 |
| --- | --- | --- | ---: |
| {first.month}/1 | 월급 | 연구실 | 1,500,000 |
"""


NOW = [(1, "집", "월세", 550000), (1, "식비", "장보기", 63200), (1, "교통", "교통카드 충전", 50000), (1, "책", "조합론 책", 38000), (1, "책", "펜과 공책", 21500), (1, "식비", "점심", 9000), (1, "선물", "생일 선물", 32000)]

top = Path(tempfile.mkdtemp(prefix="budget-e2e-"))
root = top / "data" / UID / "Notes"
(root / ".obsidian").mkdir(parents=True)
(root / "Home.md").write_text("# Home\n")
if not os.environ.get("BUDGET_NEW"):
    (root / "가계부").mkdir()
    (root / "가계부" / f"{month(0):%Y-%m}.md").write_text(note(month(0), NOW))
    (root / "가계부" / f"{month(-1):%Y-%m}.md").write_text(note(month(-1), [(2, "식비", "장보기", 210000), (3, "집", "월세", 550000), (9, "교통", "교통카드 충전", 50000), (14, "식비", "저녁", 231000)]))
    (root / "가계부" / f"{month(-2):%Y-%m}.md").write_text(note(month(-2), [(2, "식비", "장보기", 180000), (3, "집", "월세", 550000), (20, "책", "대수 책", 45000)]))
key = Ed25519PrivateKey.generate()
settings = Settings(audit_log="/dev/null", sso_issuer=HOME, site_file=str(ROOT / "deploy" / "site.toml"))
app = vault.create_app(settings, vault.Registry(":memory:"), key.public_key(), roots=f"{top}/data/{{user}}=storage", data_dir=str(top / "state"))
with TestClient(app, base_url=HOME) as client:
    def ask(method: str, path: str, headers: dict | None = None, body: bytes = b""):
        return client.request(method, path, headers={**(headers or {}), "X-Auth-Token": tokens.issue(key, HOME, "vault", UID)}, content=body)

    if os.environ.get("BUDGET_NEW") != "none":
        made = ask("POST", "/vault/api/v1/vaults", {"content-type": "application/json"}, json.dumps({"path": str(root), "name": "Notes"}).encode())
        assert made.status_code == 201, made.text
    print(json.dumps({"n": 0, "month": f"{month(0):%Y-%m}", "last": f"{month(-1):%Y-%m}", "next": f"{month(1):%Y-%m}", "yesterday": (today - timedelta(days=1)).isoformat()}), flush=True)
    for line in sys.stdin:
        q = json.loads(line)
        if q.get("do"):
            at = root / q["path"]
            if q["do"] == "write":
                at.parent.mkdir(parents=True, exist_ok=True)
                at.write_text(q["text"])
            r = {"text": at.read_text() if at.exists() else None}
            print(json.dumps({"n": q["n"], "status": 200, "headers": {}, "body": base64.b64encode(json.dumps(r).encode()).decode()}), flush=True)
            continue
        headers = {k: v for k, v in q.get("headers", {}).items() if k.lower() in ("accept-language", "content-type", "x-requested-with", "cookie")}
        r = ask(q["method"], q["path"], headers, base64.b64decode(q.get("body", "")))
        print(json.dumps({"n": q["n"], "status": r.status_code, "headers": dict(r.headers), "body": base64.b64encode(r.content).decode()}), flush=True)
