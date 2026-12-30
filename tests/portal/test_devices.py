"""Remembered devices (portal/devices.py) and the sign-in's use of them (portal/sso.py): a browser signs in again
with its token and its key together, a copy of either alone signs in no one, and a session a device opened gives
the password once more where the site file says `fresh`."""
import re
import time
from base64 import urlsafe_b64encode

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from fastapi.testclient import TestClient

from portal import devices as devices_mod
from portal import site
from portal.config import Settings
from portal.devices import DeviceError, DeviceStore, LazyStore, label_of
from portal.sso import create_app
from .test_sso import ISS, CountingKerberos, check, csrf


def b64u(data: bytes) -> str:
    return urlsafe_b64encode(data).rstrip(b"=").decode()


class Browser:
    """A browser's key pair as WebCrypto makes it: the public half as a JWK, a signature as r || s."""

    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())

    def jwk(self) -> dict:
        n = self.key.public_key().public_numbers()
        return {"kty": "EC", "crv": "P-256", "x": b64u(n.x.to_bytes(32, "big")), "y": b64u(n.y.to_bytes(32, "big"))}

    def sign(self, nonce: str) -> str:
        r, s = decode_dss_signature(self.key.sign(nonce.encode(), ec.ECDSA(hashes.SHA256())))
        return b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))


@pytest.fixture
def store():
    return DeviceStore(":memory:", "s" * 40)


# ── the store ─────────────────────────────────────────────────────────────

def test_a_device_signs_in_with_its_token_and_its_key_and_each_return_gives_a_new_token(store):
    b = Browser()
    cookie = store.enroll("alice", b.jwk(), "Chrome · Linux")
    nonce = store.challenge(cookie)
    uid, again = store.restore(cookie, nonce, b.sign(nonce))
    assert uid == "alice" and again != cookie and store.id_of(again) == store.id_of(cookie)
    nonce = store.challenge(again)
    uid, third = store.restore(again, nonce, b.sign(nonce))
    assert uid == "alice"
    with pytest.raises(DeviceError, match="no such challenge"):  # a challenge is answered once
        store.restore(third, nonce, b.sign(nonce))


def test_a_copied_cookie_without_the_key_or_a_key_without_the_cookie_signs_in_no_one(store):
    b, thief = Browser(), Browser()
    cookie = store.enroll("alice", b.jwk(), "x")
    nonce = store.challenge(cookie)
    with pytest.raises(DeviceError, match="not this device"):
        store.restore(cookie, nonce, thief.sign(nonce))
    with pytest.raises(DeviceError, match="unknown device"):
        store.challenge(store.id_of(cookie) + ".a-token-it-never-had")
    with pytest.raises(DeviceError, match="unknown device"):
        store.challenge("")
    with pytest.raises(DeviceError, match="EC P-256"):
        store.enroll("alice", {"kty": "RSA", "n": "x", "e": "AQAB"}, "x")


def test_a_token_that_was_replaced_and_comes_back_ends_the_device(store):
    b = Browser()
    old = store.enroll("alice", b.jwk(), "x")
    nonce = store.challenge(old)
    _, new = store.restore(old, nonce, b.sign(nonce))
    with pytest.raises(DeviceError, match="came back"):
        store.challenge(old)
    with pytest.raises(DeviceError, match="no longer"):  # the browser's own, newer token is ended with it
        store.challenge(new)


def test_a_device_ends_when_removed_and_at_its_time(store, monkeypatch):
    one = store.enroll("alice", Browser().jwk(), "one")
    store.enroll("alice", Browser().jwk(), "two")
    store.enroll("bob", Browser().jwk(), "bob's")
    assert [d["label"] for d in store.of("alice")] == ["two", "one"] or len(store.of("alice")) == 2
    assert store.end("alice", store.id_of(one)) == 1
    with pytest.raises(DeviceError, match="no longer"):
        store.challenge(one)
    assert store.end("alice") == 1 and store.of("alice") == [] and len(store.of("bob")) == 1
    later = store.enroll("alice", Browser().jwk(), "later")
    now = time.time()
    monkeypatch.setattr(devices_mod.time, "time", lambda: now + 31 * 86400)
    with pytest.raises(DeviceError, match="no longer"):
        store.challenge(later)


def test_a_store_with_no_file_has_no_devices_and_makes_none_until_one_is_remembered(tmp_path):
    lazy = LazyStore(str(tmp_path / "devices.db"), "s" * 40)
    assert lazy.of("alice") == [] and lazy.end("alice") == 0 and not (tmp_path / "devices.db").exists()
    with pytest.raises(DeviceError):
        lazy.challenge("d1.x")
    lazy.enroll("alice", Browser().jwk(), "x")
    assert (tmp_path / "devices.db").exists() and len(lazy.of("alice")) == 1


def test_a_device_is_named_by_its_browser_and_system():
    assert label_of("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36") == "Chrome · Windows"
    assert label_of("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile Safari/604.1") == "Safari · iPhone"
    assert label_of("") == "-"


# ── the sign-in ───────────────────────────────────────────────────────────

@pytest.fixture
def sso(tmp_path):
    s = Settings(session_secret="x" * 40, sso_secret="y" * 40, cookie_secure=False, audit_log=str(tmp_path / "audit.log"),
                 sso_issuer=ISS, sso_devices_db=":memory:")
    k = CountingKerberos()
    return s, k, create_app(s, k, Ed25519PrivateKey.generate())


def given(r, s) -> str:
    """The device cookie a response sets."""
    return re.search(rf"{s.sso_cookie}_device=([^;]+)", r.headers["set-cookie"]).group(1)


def token_of(page: str) -> str:
    return re.search(r'data-csrf="([^"]+)"', page).group(1)


def remember(app, b: Browser, uid="alice", pw="alice-password-1"):
    """A password sign-in that asks to remember the browser, and the page after it making the key."""
    c = TestClient(app)
    r = c.post("/auth/login", data={"uid": uid, "password": pw, "next": "/vault", "csrf": csrf(c, "/auth/login"),
                                    "remember": "1"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/auth/device?next=/vault"
    page = c.get(r.headers["location"]).text
    assert 'data-device="enroll"' in page and "/auth/static/device.js" in page
    r = c.post("/auth/device/enroll", json={"csrf": token_of(page), "jwk": b.jwk(), "next": "/vault"})
    cookie = r.headers["set-cookie"].lower()
    assert r.status_code == 200 and r.json() == {"next": "/vault"}
    assert "path=/auth" in cookie and "httponly" in cookie and "samesite=strict" in cookie and "max-age=2592000" in cookie
    return c


def come_back(app, s, value: str, b: Browser, nxt="/vault"):
    """Another visit of the same browser: the sign-in page, the challenge signed with its key."""
    c = TestClient(app)
    c.cookies.set(f"{s.sso_cookie}_device", value, path="/auth")
    page = c.get(f"/auth/login?next={nxt}").text
    assert 'data-device="restore"' in page
    t = token_of(page)
    got = c.post("/auth/device/challenge", json={"csrf": t})
    if got.status_code != 200:
        return c, got
    nonce = got.json()["nonce"]
    return c, c.post("/auth/device/restore", json={"csrf": t, "nonce": nonce, "sig": b.sign(nonce), "next": nxt})


def test_a_remembered_browser_signs_in_again_by_itself_and_only_with_its_key(sso):
    s, _, app = sso
    b = Browser()
    c = remember(app, b)
    value = c.cookies.get(f"{s.sso_cookie}_device")
    again, r = come_back(app, s, value, b)
    assert r.status_code == 200 and r.json() == {"next": "/vault"} and check(again, "/vault").status_code == 200
    _, r = come_back(app, s, given(r, s), Browser())  # its newest cookie, another key
    assert r.status_code == 401 and check(TestClient(app), "/vault").status_code == 401


def test_a_session_a_device_opened_gives_the_password_once_more_where_it_must(sso):
    s, _, app = sso
    b = Browser()
    c = remember(app, b)
    assert check(c, "/approvals", **{"X-Auth-Fresh": "1"}).status_code == 200  # a password session: as before
    d, _ = come_back(app, s, c.cookies.get(f"{s.sso_cookie}_device"), b)
    assert check(d, "/vault").status_code == 200
    assert check(d, "/approvals", **{"X-Auth-Fresh": "1"}).status_code == 401
    page = d.get("/auth/login?next=/approvals")  # where nginx sends that 401
    assert page.status_code == 200 and "readonly" in page.text and 'name="remember"' not in page.text
    r = d.post("/auth/login", data={"uid": "alice", "password": "alice-password-1", "next": "/approvals",
                                    "csrf": csrf(d, "/auth/login?next=/approvals")}, follow_redirects=False)
    assert r.headers["location"] == "/approvals"
    assert check(d, "/approvals", **{"X-Auth-Fresh": "1"}).status_code == 200


def test_a_browser_is_remembered_only_right_after_a_password(sso, monkeypatch):
    s, _, app = sso
    b = Browser()
    c = remember(app, b)
    d, _ = come_back(app, s, c.cookies.get(f"{s.sso_cookie}_device"), b)  # a device's session: no password in it
    page = d.get("/auth/device?next=/").text
    assert 'data-device="enroll"' not in page and "switch=1" in page
    r = d.post("/auth/device/enroll", json={"csrf": csrf(d, "/auth/devices"), "jwk": Browser().jwk()})
    assert r.status_code == 401
    assert c.post("/auth/device/enroll", json={"jwk": Browser().jwk()}).status_code == 403  # no CSRF token


def test_signing_out_forgets_the_browser_and_the_devices_page_ends_one_or_all(sso):
    s, _, app = sso
    b, other = Browser(), Browser()
    c = remember(app, b)
    value = c.cookies.get(f"{s.sso_cookie}_device")
    remember(app, other)
    page = c.get("/auth/devices").text
    assert page.count('name="id" value="d') == 2 and "tag ok" in page  # this browser's is marked
    r = c.post("/auth/logout", data={"csrf": csrf(c, "/auth/logout")}, follow_redirects=False)
    assert f"{s.sso_cookie}_device=" in r.headers["set-cookie"] and "max-age=0" in r.headers["set-cookie"].lower()
    _, r = come_back(app, s, value, b)
    assert r.status_code == 401
    e = remember(app, Browser())
    e.post("/auth/devices", data={"csrf": csrf(e, "/auth/devices"), "id": "all"})
    assert "tag ok" not in e.get("/auth/devices").text and 'name="id" value="d' not in e.get("/auth/devices").text


def test_a_new_password_at_the_sign_in_ends_every_device(sso):
    s, k, app = sso
    b = Browser()
    c = remember(app, b)
    value = c.cookies.get(f"{s.sso_cookie}_device")
    k.expired.add("alice")
    x = TestClient(app)
    x.post("/auth/expired", data={"uid": "alice", "old": "alice-password-1", "new": "fresh-password-22",
                                  "confirm": "fresh-password-22", "csrf": csrf(x, "/auth/expired")})
    _, r = come_back(app, s, value, b)
    assert r.status_code == 401


def test_the_site_file_says_which_locations_need_the_password_in_the_session():
    s = site.Site((site.App(id="hb", title="H", audience="refhandbook", upstream="http://x", routes=(
        site.Route(path="/approvals", fresh=True), site.Route(path="/handbook/api/", signin=False))),))
    text = site.render_map(s, "ex")
    assert "map $request_uri $auth_fresh {" in text and "~^/approvals(/|\\?|$)" in text.split("$auth_fresh")[1]
    assert "/handbook/api" not in text.split("$auth_fresh")[1]
    with pytest.raises(site.SiteError, match="fresh asks the site sign-in"):
        site._route("hb", {"path": "/x", "auth": "public", "fresh": True})


def test_a_password_changed_on_the_account_page_ends_the_devices_too(sso):
    s, _, app = sso
    b = Browser()
    c = remember(app, b)
    value = c.cookies.get(f"{s.sso_cookie}_device")
    assert c.post("/auth/api/v1/devices/end", content="", headers={"content-type": "application/x-www-form-urlencoded"}).status_code == 415
    assert TestClient(app).post("/auth/api/v1/devices/end", json={}).status_code == 401
    r = c.post("/auth/api/v1/devices/end", json={})  # what the account page sends after /me/password
    assert r.json() == {"ended": 1} and "max-age=0" in r.headers["set-cookie"].lower()
    _, r = come_back(app, s, value, b)
    assert r.status_code == 401
