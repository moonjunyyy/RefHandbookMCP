"""The blog as its service answers it (portal/blog.py), for the screen tests (blog.js): no socket — a request is a line of
JSON on stdin, its answer a line on stdout. The site's own answers, its store in memory, the posts that come with it.

`host` "public" is the public host, as nginx passes it on; "site" is the site, for someone who may write."""
import base64
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("PORTAL_REALM", "M00NNY.KR")

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from portal import blog, tokens  # noqa: E402
from portal.apps import Store, create_app  # noqa: E402
from portal.config import Settings  # noqa: E402

key, home = Ed25519PrivateKey.generate(), "https://www.m00nny.kr"
s = Settings(session_secret="x" * 40, audit_log="/dev/null", sso_issuer=home, site_file=str(ROOT / "deploy" / "site.toml"))
app = create_app(s, Store(":memory:"), key.public_key(), posts=blog.Blog(":memory:"), groups_of=lambda uid: set() if uid == "bob" else {s.admin_group})  # bob is no administrator
client = TestClient(app, base_url="https://blog.m00nny.kr", follow_redirects=False)

for line in sys.stdin:
    q = json.loads(line)
    path = q["path"] if q["host"] == "site" else "/blog/public" + q["path"]
    headers = {k: v for k, v in q.get("headers", {}).items() if k.lower() in ("range", "if-none-match", "accept-language", "content-type", "x-requested-with", "cookie", "origin")}
    if q["host"] == "site":
        headers["X-Auth-Token"] = tokens.issue(key, home, "blog", q.get("uid", "alice"))
    r = client.request(q["method"], path, headers=headers, content=base64.b64decode(q.get("body", "")))
    print(json.dumps({"n": q["n"], "status": r.status_code, "headers": dict(r.headers), "body": base64.b64encode(r.content).decode()}), flush=True)
