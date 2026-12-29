"""The mail as its service answers it (portal/mail.py), for the screen tests: no socket of the service's — a request is a line of JSON
on stdin, its answer a line on stdout. The mailbox is the tests' own (tests/portal/mailhost.py), and the messages in it are made up.
A line {do: …} is what happens in the mailbox: `add` a message, another `password`, one that is `read`, what was `asked` of it."""
import base64
import json
import math
import os
import socket
import struct
import sys
import tempfile
import time
import zlib
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests" / "portal")]
os.environ.setdefault("PORTAL_REALM", "M00NNY.KR")

import mailhost  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from portal import imap, mail, tokens  # noqa: E402
from portal.config import Settings  # noqa: E402

UID, home, now = "tester", "https://www.m00nny.kr", datetime.now(timezone.utc).replace(microsecond=0)


def picture(w: int = 64, h: int = 32) -> bytes:
    """A small PNG: dusk over a hill."""
    rows = b"".join(b"\0" + b"".join(bytes((40, 60, 50)) if y > h * .7 - 5 * math.sin(x / 12) else bytes((250 - y * 4, 190 - y * 2, 120 + y * 2)) for x in range(w)) for y in range(h))
    chunk = lambda name, data: struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))  # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


host = mailhost.Host("me@gmail.com", "abcd efgh ijkl mnop".replace(" ", ""), names=("imap.gmail.com",))
host.folders = {"INBOX": mailhost.Folder(), "[Gmail]/All Mail": mailhost.Folder("\\HasNoChildren \\All", 3), "[Gmail]/Spam": mailhost.Folder("\\HasNoChildren \\Junk", 4), "&xfCtbA-": mailhost.Folder("\\HasNoChildren", 5)}
imap.reached = lambda *_: [(socket.AF_INET, ("127.0.0.1", host.port))]  # every name leads to the tests' own server


def add(subject: str, text: str, ago: float, sender: str = "세미나 운영 <seminar@example.org>", read: bool = False, star: bool = False, **more) -> int:
    at = now - timedelta(hours=ago)
    n = host.add(mailhost.letter(subject, text, sender, "me@gmail.com", when=format_datetime(at), key=f"m{abs(hash(subject)) % 10 ** 9}", **more), "[Gmail]/All Mail", at.date().isoformat(), tuple(x for x, y in (("\\Seen", read), ("\\Flagged", star)) if y))
    return n


PAGE = """<html><head><style>.t{color:#14532d;font-weight:bold} td{padding:6px 10px;border:1px solid #ddd}</style><meta http-equiv="refresh" content="0;url=https://elsewhere.example/">
<script>parent.document.title = 'taken'</script></head><body onload="parent.document.title='taken'"><p class="t">겨울 콜로퀴엄에 초대합니다</p><img src="cid:banner" width="128" height="64" alt="배너">
<table><tr><td>때</td><td>1월 5일 (화) 오후 3시</td></tr><tr><td>곳</td><td>자연과학동 301호</td></tr></table>
<p>신청은 <a href="https://forms.example.org/winter">여기</a>에서 합니다. <a href="javascript:parent.document.title='taken'">다른 길</a></p>
<form action="https://elsewhere.example/steal"><input name="q" value="적어 두기"></form><img src="https://pictures.example.org/photo.png" alt="사진"><img src="https://track.example.org/o.gif" width="1" height="1"></body></html>"""


def scene() -> None:
    add("[광고] 이번 주만 반값", "겨울 옷을 싸게 팝니다.", 400, "옷가게 <shop@shop.example>")
    add("세미나 자료를 올렸습니다", "지난 세미나의 자료입니다.\nhttps://files.example.org/seminar-12 에서 받을 수 있습니다.", 300, read=True, files=(("발표 자료.pdf", "application/pdf", b"%PDF-1.7\n" + b"0" * 180_000), ("목록.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", b"PK" + b"1" * 9000)))
    add("Weekly digest", "Ten things you may have missed", 220, "News <news@news.example>")
    add("과제 마감 안내", "과제 3의 마감은 1월 8일입니다.", 150, "조교 <ta@univ.example>", star=True)
    add("택배가 도착했습니다", "문 앞에 두었습니다.", 90, "배송 <parcel@parcel.example>")
    add("Re: 회의실", "회의실을 옮겼습니다. 이번 주 세미나는 3층입니다.", 60, "박지훈 <jihun@example.org>")
    add("전기요금 청구서", "12월 요금 41,230원", 40, "전력 <bill@power.example>")
    add("겨울 콜로퀴엄에 초대합니다", "겨울 콜로퀴엄에 초대합니다. 1월 5일 (화) 오후 3시, 자연과학동 301호", 5, "콜로퀴엄 <colloquium@univ.example>", page=PAGE, files=())
    raw = host.folders["[Gmail]/All Mail"].mails
    last = raw[max(raw)]
    last.raw = with_picture(last.raw)


def with_picture(raw: bytes) -> bytes:
    """The page with the picture it names, as programs send one: multipart/related."""
    import email
    import email.policy
    m = email.message_from_bytes(raw, policy=email.policy.SMTP)
    page = m.get_payload()[1]
    page.add_related(picture(), "image", "png", cid="<banner>", filename="banner.png", disposition="inline")
    return m.as_bytes()


key, top = Ed25519PrivateKey.generate(), Path(tempfile.mkdtemp(prefix="mail-e2e-"))
settings = Settings(audit_log="/dev/null", sso_issuer=home, site_file=str(ROOT / "deploy" / "site.toml"), mail_secret="s" * 40, mail_every=0.03)
app = mail.create_app(settings, mail.Store(str(top / "mail.db")), key.public_key(), tls=host.trust, exists=lambda uid: True)
scene()
with TestClient(app, base_url=home) as client:
    def ask(method: str, path: str, headers: dict | None = None, body: bytes = b""):
        return client.request(method, path, headers={**(headers or {}), "X-Auth-Token": tokens.issue(key, home, "mail", UID)}, content=body)

    def said(method: str, path: str, d: dict | None = None):
        r = ask(method, f"/mail/api/v1{path}", {"content-type": "application/json"}, json.dumps(d).encode() if d is not None else b"")
        assert r.status_code < 300, r.text
        return r.json()

    first = {}
    if not os.environ.get("MAIL_NEW"):  # for the measures: a mailbox that is connected, and what came of it
        said("POST", "/boxes", {"address": "me@gmail.com", "password": host.password, "since": "2020-01-01"})
        said("PUT", "/rules", {"rules": [{"id": "semi", "name": "세미나", "if": {"any": True, "of": [{"field": "any", "op": "some", "value": "세미나\n콜로퀴엄"}]}}, {"id": "dead", "name": "", "if": {"any": False, "of": [{"field": "subject", "op": "some", "value": "마감"}, {"field": "from", "op": "none", "value": "shop"}]}}]})
        until = time.time() + 20
        while time.time() < until and any(b["reading"] for b in said("GET", "/boxes")["boxes"]):
            time.sleep(0.05)
        first = {"page": said("GET", "/messages")["messages"][0]["id"]}
    print(json.dumps({"n": 0, **first}), flush=True)
    for line in sys.stdin:
        q = json.loads(line)
        if q.get("do"):
            box, out = host.folders["[Gmail]/All Mail"], {}
            if q["do"] == "add":
                add(q["subject"], q.get("text", ""), 0, q.get("from", "누군가 <x@example.org>"))
            elif q["do"] == "password":
                host.password = q["password"]
            elif q["do"] == "gone":
                box.mails.pop(max(box.mails))
            out = {"wrong": host.wrong, "flags": sorted({f for m in box.mails.values() for f in m.flags}), "in": len(box.mails)}
            print(json.dumps({"n": q["n"], "status": 200, "headers": {}, "body": base64.b64encode(json.dumps(out).encode()).decode()}), flush=True)
            continue
        headers = {k: v for k, v in q.get("headers", {}).items() if k.lower() in ("range", "accept-language", "content-type", "x-requested-with", "cookie")}
        r = ask(q["method"], q["path"], headers, base64.b64decode(q.get("body", "")))
        print(json.dumps({"n": q["n"], "status": r.status_code, "headers": dict(r.headers), "body": base64.b64encode(r.content).decode()}), flush=True)
