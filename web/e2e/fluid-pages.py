"""The sign-in's own pages for fluid.js, rendered as the server renders them (portal/sso.py) for a signed-in person, into
out/sso-<page>.html: the sign-in page (signed out), the page that remembers a browser, the devices and the sign-out."""
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from portal.config import Settings  # noqa: E402
from portal.sso import create_app  # noqa: E402
from tests.portal.test_devices import Browser  # noqa: E402
from tests.portal.test_sso import CountingKerberos, csrf  # noqa: E402

s = Settings(session_secret="x" * 40, sso_secret="y" * 40, cookie_secure=False, audit_log="/dev/null",
             sso_issuer="https://example.org", sso_devices_db=":memory:")
app = create_app(s, CountingKerberos(), Ed25519PrivateKey.generate())
(HERE / "out").mkdir(exist_ok=True)
c = TestClient(app)
pages = {"login": c.get("/auth/login?next=/").text}
r = c.post("/auth/login", data={"uid": "alice", "password": "alice-password-1", "next": "/", "csrf": csrf(c, "/auth/login"),
                                "remember": "1"}, follow_redirects=False)
pages["device"] = c.get(r.headers["location"]).text
token = re.search(r'data-csrf="([^"]+)"', pages["device"]).group(1)
c.post("/auth/device/enroll", json={"csrf": token, "jwk": Browser().jwk(), "next": "/"})
pages["devices"] = c.get("/auth/devices").text
pages["logout"] = c.get("/auth/logout").text
for name, html in pages.items():
    (HERE / "out" / f"sso-{name}.html").write_text(html)
print("rendered", ", ".join(pages))
