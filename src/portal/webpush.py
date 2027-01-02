"""A message to a browser that has asked for some, as the standards say it: encrypted for that browser alone (RFC 8291, over
RFC 8188), signed by this site (RFC 8292, "VAPID"), and handed to the push service the browser named (RFC 8030).

The push service is the browser's maker's (the hosts the site file names, `push_hosts`): it learns which site sends to which
browser, how much and when, and not what is said. An address on any other host is not sent to: it comes from a page, and this
process would otherwise write wherever a page tells it to.

The site's key is made on the host when it is first needed, beside the store of whoever sends, and never leaves it. Every
browser registers for that one key: with another key they would all have to register again.

No knowledge of who is told what is here (portal/notices.py)."""

from __future__ import annotations

import base64
import os
import struct
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlsplit

import jwt
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

RECORD = 4096      # a push service takes no more than one record of this size (RFC 8291, 4)
SAYS_MAX = RECORD - 86 - 17  # what is left of it for the message: the head (salt, size, key), the tag and the last byte
SIGNED = 12 * 3600  # seconds a signature is good for (a day at most, RFC 8292, 2)
TIMEOUT = 15.0


class PushError(ValueError):
    """What a browser gave that no message can be sent with."""


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64u(text: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (ValueError, TypeError) as e:
        raise PushError("not base64url") from e


def _point(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def _hkdf(salt: bytes, secret: bytes, info: bytes, n: int) -> bytes:
    return HKDF(hashes.SHA256(), n, salt, info).derive(secret)


@dataclass(frozen=True)
class Browser:
    """Where one is reached, and the two keys it made for the messages to it."""
    endpoint: str
    p256dh: str
    auth: str

    def keys(self) -> tuple[ec.EllipticCurvePublicKey, bytes]:
        secret = unb64u(self.auth)
        if len(secret) != 16:
            raise PushError("auth is 16 bytes")
        try:
            return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64u(self.p256dh)), secret
        except ValueError as e:
            raise PushError("p256dh is a point of P-256") from e


def allowed(endpoint: str, hosts: tuple[str, ...]) -> bool:
    """Whether an address is a push service's: https, on its own port, at one of `hosts` or under it."""
    try:
        u = urlsplit(endpoint)
        host, port = (u.hostname or "").lower(), u.port
    except ValueError:
        return False
    return (u.scheme == "https" and port in (None, 443) and not u.username and not u.password and len(endpoint) <= 2000
            and any(host == h or host.endswith("." + h) for h in hosts))


def encrypt(data: bytes, to: Browser, key: ec.EllipticCurvePrivateKey | None = None, salt: bytes = b"") -> bytes:
    """`data` as a body only `to` can read. `key` and `salt` are made for this message alone; given, they are a test's."""
    if len(data) > SAYS_MAX:
        raise PushError(f"{len(data)} bytes; a message is at most {SAYS_MAX}")
    theirs, auth = to.keys()
    key, salt = key or ec.generate_private_key(ec.SECP256R1()), salt or os.urandom(16)
    ours = _point(key.public_key())
    secret = _hkdf(auth, key.exchange(ec.ECDH(), theirs), b"WebPush: info\0" + _point(theirs) + ours, 32)
    cek, nonce = _hkdf(salt, secret, b"Content-Encoding: aes128gcm\0", 16), _hkdf(salt, secret, b"Content-Encoding: nonce\0", 12)
    return salt + struct.pack(">IB", RECORD, len(ours)) + ours + AESGCM(cek).encrypt(nonce, data + b"\x02", None)


class Vapid:
    """The site's key. `path`: where it is kept, made there when it is first asked for. `contact`: the site, as the push
    services may want to know whom to write to."""

    def __init__(self, path: str | Path, contact: str):
        self.path, self.contact = Path(path), contact
        self._lock = threading.Lock()
        self._key: ec.EllipticCurvePrivateKey | None = None
        self._signed: dict[str, tuple[float, str]] = {}  # by the push service: one signature serves for hours

    def key(self) -> ec.EllipticCurvePrivateKey:
        with self._lock:
            if self._key is None:
                self._key = self._read() or self._make()
            return self._key

    def _read(self) -> ec.EllipticCurvePrivateKey | None:
        try:
            key = serialization.load_pem_private_key(self.path.read_bytes(), password=None)
        except FileNotFoundError:
            return None
        if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP256R1):
            raise PushError(f"{self.path} is no P-256 key")
        return key

    def _make(self) -> ec.EllipticCurvePrivateKey:
        key = ec.generate_private_key(ec.SECP256R1())
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        part = self.path.with_name(f".{self.path.name}.{os.getpid()}")
        with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
            f.write(pem)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(part, self.path)  # whole, or not there; and of two that make one the first stands
        except FileExistsError:
            return self._read() or key
        finally:
            part.unlink()
        return key

    @property
    def public(self) -> str:
        """As a page gives it to the browser (applicationServerKey)."""
        return b64u(_point(self.key().public_key()))

    def signature(self, endpoint: str) -> str:
        """The Authorization of a message to `endpoint`."""
        u, now = urlsplit(endpoint), time.time()
        of = f"{u.scheme}://{u.netloc}"
        until, said = self._signed.get(of, (0.0, ""))
        if until - now < SIGNED / 2:
            until = now + SIGNED
            said = jwt.encode({"aud": of, "exp": int(until), "sub": self.contact}, self.key(), algorithm="ES256")
            self._signed[of] = (until, said)
        return f"vapid t={said}, k={self.public}"


@dataclass(frozen=True)
class Answer:
    """What the push service said. `gone`: the browser is registered there no more; `later`: seconds to try again in
    (None: trying again is of no use)."""
    ok: bool
    gone: bool = False
    why: str = ""
    later: float | None = None


Transport = Callable[[str, dict[str, str], bytes], tuple[int, dict[str, str], str]]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kw):  # noqa: ANN002, ANN003, ANN201
        return None  # the address that was looked at is the one that is written to


def post(url: str, headers: dict[str, str], body: bytes) -> tuple[int, dict[str, str], str]:
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(urllib.request.Request(url, body, headers, method="POST"), timeout=TIMEOUT) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, ""
    except urllib.error.HTTPError as e:
        with e:
            return e.code, {k.lower(): v for k, v in (e.headers or {}).items()}, e.read(300).decode(errors="replace")


def send(data: bytes, to: Browser, vapid: Vapid, *, keep: int, topic: str = "", transport: Transport = post) -> Answer:
    """One message. `keep`: the seconds the push service holds it for a browser that is not there now; `topic`: of several it
    holds under one topic only the newest is handed over."""
    headers = {"Authorization": vapid.signature(to.endpoint), "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
               "TTL": str(keep), "Urgency": "high", **({"Topic": topic} if topic else {})}
    try:
        status, said, why = transport(to.endpoint, headers, encrypt(data, to))
    except (urllib.error.URLError, HTTPException, OSError) as e:
        return Answer(False, why=f"{getattr(e, 'reason', None) or e}", later=5.0)
    if 200 <= status < 300:
        return Answer(True)
    if status in (404, 410):
        return Answer(False, gone=True, why=f"{status}")
    after = said.get("retry-after", "")
    return Answer(False, why=" ".join(f"{status} {why}".split())[:200], later=(float(after) if after.isdigit() else 5.0) if status == 429 or status >= 500 else None)
