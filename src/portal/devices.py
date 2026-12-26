"""Trusted devices of the site sign-in (portal/sso.py): a browser a person chose to remember signs them in again
without their password, and only that browser.

A device is a key pair the browser made (WebCrypto ECDSA P-256, the private key not extractable: script cannot
read it out) and a token the sign-in gave it (a cookie on the sign-in's path only). The store keeps the public
key and, for the token, HMAC(key, token | thumbprint of the public key) — not the token. To come back the
browser shows the token and signs a one-time challenge with its key: a copied cookie without the key, or the
key without the cookie, signs in no one. Every return gives a new token; the one before it, shown again, is
taken for a copy and ends the device. A device ends at its time (30 days by default), when its person removes
it, signs out on it, or changes their password at the sign-in.

A session a device opened has no password time: the routes the site file marks `fresh` (the approvals, Claude's
consent, the account administration) ask for the password once more (portal/sso.py, /auth/check)."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import threading
import time
from base64 import urlsafe_b64decode, urlsafe_b64encode
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (id TEXT PRIMARY KEY, uid TEXT NOT NULL, label TEXT NOT NULL, jwk TEXT NOT NULL,
                                    thumb TEXT NOT NULL, mac TEXT NOT NULL, prev TEXT NOT NULL DEFAULT '',
                                    created REAL NOT NULL, used REAL NOT NULL, until REAL NOT NULL, ended REAL);
CREATE INDEX IF NOT EXISTS devices_uid ON devices (uid);
CREATE TABLE IF NOT EXISTS challenges (nonce TEXT PRIMARY KEY, device TEXT NOT NULL, expires REAL NOT NULL);
"""
CHALLENGE_TTL = 60  # seconds a challenge may be answered in
B64U = re.compile(r"^[A-Za-z0-9_-]{43}$")  # one P-256 coordinate, base64url without padding


class DeviceError(Exception):
    """A device that cannot sign in: unknown, ended, past its time, or a request that does not prove it."""


def _b64u(data: bytes) -> str:
    return urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64u(text: str) -> bytes:
    return urlsafe_b64decode(text + "=" * (-len(text) % 4))


def thumbprint(jwk: dict) -> str:
    """RFC 7638: the SHA-256 of the key's required members, in that order, as base64url."""
    canon = json.dumps({"crv": jwk["crv"], "kty": jwk["kty"], "x": jwk["x"], "y": jwk["y"]}, separators=(",", ":"))
    return _b64u(hashlib.sha256(canon.encode()).digest())


def public_key(jwk: dict) -> ec.EllipticCurvePublicKey:
    """The P-256 public key a JWK names; DeviceError for anything else (another curve, a point off it)."""
    if not isinstance(jwk, dict) or jwk.get("kty") != "EC" or jwk.get("crv") != "P-256" \
            or not all(isinstance(jwk.get(k), str) and B64U.match(jwk[k]) for k in ("x", "y")):
        raise DeviceError("a device key is an EC P-256 public key (JWK)")
    try:
        return ec.EllipticCurvePublicNumbers(int.from_bytes(_unb64u(jwk["x"]), "big"),
                                             int.from_bytes(_unb64u(jwk["y"]), "big"), ec.SECP256R1()).public_key()
    except ValueError as e:
        raise DeviceError("the key is not a point of P-256") from e


def label_of(user_agent: str) -> str:
    """A device's name from its browser's User-Agent: the browser and the system, or '—'."""
    ua = user_agent or ""
    browser = next((n for p, n in (("Edg/", "Edge"), ("OPR/", "Opera"), ("SamsungBrowser", "Samsung Internet"),
                                   ("Firefox/", "Firefox"), ("Chrome/", "Chrome"), ("Safari/", "Safari")) if p in ua), "")
    system = next((n for p, n in (("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"), ("Windows", "Windows"),
                                  ("Mac OS X", "macOS"), ("CrOS", "ChromeOS"), ("Linux", "Linux")) if p in ua), "")
    return " · ".join(x for x in (browser, system) if x) or "—"


class DeviceStore:
    def __init__(self, path: str, secret: str, days: int = 30):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.executescript(SCHEMA)
        self.key = hmac.new(secret.encode(), b"site sign-in: device binding", hashlib.sha256).digest()
        self.ttl = days * 86400
        self.lock = threading.RLock()  # end() runs inside _live()

    def _mac(self, token: str, thumb: str) -> str:
        return hmac.new(self.key, f"{token}|{thumb}".encode(), hashlib.sha256).hexdigest()

    def enroll(self, uid: str, jwk: dict, label: str) -> str:
        """A new device of `uid` for the public key `jwk`: the cookie value it is to keep (id.token)."""
        public_key(jwk)
        thumb, token, did, now = thumbprint(jwk), secrets.token_urlsafe(32), "d" + secrets.token_hex(8), time.time()
        with self.lock:
            self.db.execute("INSERT INTO devices (id, uid, label, jwk, thumb, mac, created, used, until) VALUES (?,?,?,?,?,?,?,?,?)",
                            (did, uid, label[:80], json.dumps(jwk), thumb, self._mac(token, thumb), now, now, now + self.ttl))
        return f"{did}.{token}"

    def _live(self, cookie: str) -> tuple[dict, str]:
        """The device a cookie names, alive and proved by its token. A token it had before ends it."""
        did, _, token = (cookie or "").partition(".")
        row = self.db.execute("SELECT id, uid, jwk, thumb, mac, prev, until, ended FROM devices WHERE id = ?", (did,)).fetchone()
        if row is None or not token:
            raise DeviceError("unknown device")
        d = dict(zip(("id", "uid", "jwk", "thumb", "mac", "prev", "until", "ended"), row))
        if d["ended"] or d["until"] < time.time():
            raise DeviceError("this device no longer signs in")
        mac = self._mac(token, d["thumb"])
        if hmac.compare_digest(mac, d["prev"]):  # the token before the last: a copy came back
            self.end(d["uid"], did)
            raise DeviceError("a token this device had before came back: the device is ended")
        if not hmac.compare_digest(mac, d["mac"]):
            raise DeviceError("unknown device")
        return d, token

    def challenge(self, cookie: str) -> str:
        """A one-time nonce for the device the cookie names, to be signed with its key."""
        with self.lock:
            d, _ = self._live(cookie)
            nonce = secrets.token_urlsafe(24)
            self.db.execute("DELETE FROM challenges WHERE expires < ?", (time.time(),))
            self.db.execute("INSERT INTO challenges VALUES (?,?,?)", (nonce, d["id"], time.time() + CHALLENGE_TTL))
            return nonce

    def restore(self, cookie: str, nonce: str, signature: str) -> tuple[str, str]:
        """The device proved (its token, and the nonce signed with its key): (uid, the new cookie value)."""
        with self.lock:
            d, _ = self._live(cookie)
            row = self.db.execute("DELETE FROM challenges WHERE nonce = ? AND device = ? RETURNING expires",
                                  (nonce, d["id"])).fetchone()
            if row is None or row[0] < time.time():
                raise DeviceError("no such challenge, or it ran out")
            raw = _unb64u(signature or "")
            if len(raw) != 64:
                raise DeviceError("a signature is r and s, 32 bytes each")
            der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
            try:
                public_key(json.loads(d["jwk"])).verify(der, nonce.encode(), ec.ECDSA(hashes.SHA256()))
            except InvalidSignature as e:
                raise DeviceError("the signature is not this device's") from e
            token = secrets.token_urlsafe(32)
            self.db.execute("UPDATE devices SET prev = mac, mac = ?, used = ? WHERE id = ?",
                            (self._mac(token, d["thumb"]), time.time(), d["id"]))
            return d["uid"], f"{d['id']}.{token}"

    def of(self, uid: str) -> list[dict]:
        """A person's devices still signing in, the last used first."""
        rows = self.db.execute("SELECT id, label, created, used, until FROM devices WHERE uid = ? AND ended IS NULL"
                               " AND until >= ? ORDER BY used DESC", (uid, time.time())).fetchall()
        return [dict(zip(("id", "label", "created", "used", "until"), r)) for r in rows]

    def id_of(self, cookie: str) -> str:
        return (cookie or "").partition(".")[0]

    def end(self, uid: str, did: str | None = None) -> int:
        """End one device of `uid` (or all of them): how many were ended."""
        with self.lock:
            q = "UPDATE devices SET ended = ? WHERE uid = ? AND ended IS NULL" + (" AND id = ?" if did else "")
            return self.db.execute(q, (time.time(), uid, *([did] if did else []))).rowcount


class LazyStore:
    """The store as the sign-in holds it: opened when a browser is first remembered. With no file there are no
    devices, so reading, ending or proving one opens nothing (a site that never remembers one makes no file)."""

    def __init__(self, path: str, secret: str, days: int = 30):
        self.path, self.secret, self.days = path, secret, days
        self._store: DeviceStore | None = None

    def _get(self, create: bool = False) -> DeviceStore | None:
        if self._store is None and (create or self.path == ":memory:" or Path(self.path).exists()):
            self._store = DeviceStore(self.path, self.secret, self.days)
        return self._store

    def enroll(self, uid: str, jwk: dict, label: str) -> str:
        return self._get(create=True).enroll(uid, jwk, label)

    def challenge(self, cookie: str) -> str:
        if (s := self._get()) is None:
            raise DeviceError("unknown device")
        return s.challenge(cookie)

    def restore(self, cookie: str, nonce: str, signature: str) -> tuple[str, str]:
        if (s := self._get()) is None:
            raise DeviceError("unknown device")
        return s.restore(cookie, nonce, signature)

    def of(self, uid: str) -> list[dict]:
        return s.of(uid) if (s := self._get()) else []

    def end(self, uid: str, did: str | None = None) -> int:
        return s.end(uid, did) if (s := self._get()) else 0

    @staticmethod
    def id_of(cookie: str) -> str:
        return (cookie or "").partition(".")[0]
