"""CSRF tokens, login throttling and security headers."""
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.staticfiles import StaticFiles

SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",  # pages can show one-time passwords
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
}


class Static(StaticFiles):
    """The frame's own files. They hold nothing of anyone's: a browser keeps them and asks whether they changed (their
    ETag), where a page (no-store, above) is fetched whole every time."""

    def file_response(self, *args, **kw):  # noqa: ANN002, ANN003, ANN201
        response = super().file_response(*args, **kw)
        response.headers["Cache-Control"] = "no-cache"
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        response = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        return response


def csrf_token(session: dict) -> str:
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def csrf_ok(session: dict, submitted: str | None) -> bool:
    expected = session.get("csrf")
    return bool(expected and submitted and hmac.compare_digest(expected, submitted))


def user_key(uid: str) -> str:
    """The throttle key of an account's failed sign-ins and expired-password changes on a sign-in page."""
    return f"uid:{uid}"


def password_key(uid: str) -> str:
    """The throttle key of an account's failed password changes on its account page."""
    return f"pw:{uid}"


class Throttle:
    """At most `limit` failures per key in `window` seconds. In-memory: run a single worker."""

    def __init__(self, limit: int = 5, window: int = 900):
        self.limit, self.window = limit, window
        self._fails: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()
        self._writes = 0

    def _prune(self, key: str) -> deque:
        q = self._fails[key]
        cutoff = time.monotonic() - self.window
        while q and q[0] < cutoff:
            q.popleft()
        return q

    def blocked(self, *keys: str) -> bool:
        with self._lock:
            blocked = any(len(self._prune(k)) >= self.limit for k in keys)
            for key in keys:
                if not self._fails[key]:
                    self._fails.pop(key, None)
            return blocked

    def fail(self, *keys: str) -> None:
        with self._lock:
            self._writes += 1
            if self._writes % 256 == 0:
                for key in list(self._fails):
                    if not self._prune(key):
                        self._fails.pop(key, None)
            for k in keys:
                self._prune(k).append(time.monotonic())

    def reset(self, *keys: str) -> None:
        with self._lock:
            for k in keys:
                self._fails.pop(k, None)
