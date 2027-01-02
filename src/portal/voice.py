"""How a service of the site tells of what stands for a person (portal/notices.py): under the key of its own role, which the
installer makes (`/etc/<name>-<role>/<role>-signing.pem`), one person and one kind at a time, always the whole of it."""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from http.client import HTTPException
from pathlib import Path
from typing import Any

from . import i18n, tokens
from .facts import facts

log = logging.getLogger(__name__)

SPEAKS = "/notices"  # where the apps' service listens; after the site's address, whom the signature is for
STANDS_MAX = 1000    # things of one kind
AGAIN = 60.0         # seconds the site is left alone that did not answer; ten times as long when it did, and said no


def in_words(say: Callable[[], str]) -> dict[str, str]:
    """A sentence of ours in every language of the site: which one is read is the browser's that shows it."""
    out = {}
    for lang in i18n.LANGS:
        mark = i18n._current.set(lang)
        try:
            out[lang] = say()
        finally:
            i18n._current.reset(mark)
    return out


class Voice:
    """`apps`: the apps' service on this host; `issuer`: the site. No proxy is asked the way: it is this host's own affair."""

    def __init__(self, role: str, key: Any, apps: str, issuer: str):
        self.role, self.key, self.apps, self.address = role, key, apps.rstrip("/"), f"{issuer}{SPEAKS}"
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _put(self, url: str, body: bytes, headers: dict[str, str]) -> tuple[int, str]:
        try:
            with self.opener.open(urllib.request.Request(url, body, headers, method="PUT"), timeout=10) as r:
                return r.status, ""
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read(300).decode(errors="replace")

    def say(self, uid: str, app: str, kind: str, standing: list[dict[str, Any]]) -> float:
        """How many seconds to leave it before saying it again; 0: it was taken."""
        headers = {"authorization": f"Bearer {tokens.issue(self.key, self.role, self.address, uid)}", "x-requested-with": "fetch", "content-type": "application/json"}
        try:
            status, why = self._put(f"{self.apps}{SPEAKS}/{app}/{kind}", json.dumps({"standing": standing[:STANDS_MAX]}, ensure_ascii=False).encode(), headers)
        except (urllib.error.URLError, HTTPException, OSError) as e:
            log.warning("%s.%s of %s was not told: %s", app, kind, uid, getattr(e, "reason", None) or e)
            return AGAIN
        if status == 200:
            return 0.0
        log.warning("%s.%s of %s was not taken: %s %s", app, kind, uid, status, why)
        return AGAIN if status >= 500 else 10 * AGAIN


Things = list[tuple[str, Callable[[], dict[str, Any]]]]  # what stands of a kind for a person, the newest first: an id, and what else is said of it


class Speaker:
    """Looks every `every` seconds at what stands now, for everybody, and says it of whom it is another than before.
    `stands(now)`: {(uid, app, kind): what stands}; `people`: everybody, who are said to once after a start, for what stood when it
    stopped may be over."""

    def __init__(self, voice: Voice, kinds: Iterable[tuple[str, str]], *, stands: Callable[[float], dict[tuple[str, str, str], Things]],
                 people: Callable[[], Iterable[str]], every: float):
        self.voice, self.kinds, self.stands, self.people, self.every = voice, tuple(kinds), stands, people, every
        self.owed: set[tuple[str, str, str]] | None = None
        self.said: dict[tuple[str, str, str], list[str]] = {}
        self.shut = 0.0  # until when the site is left alone: it did not answer
        self.later: dict[tuple[str, str, str], float] = {}  # and until when one is not said of again: the site said no to that
        self.over = threading.Event()

    def tick(self, now: float) -> None:
        if now < self.shut:
            return
        if self.owed is None:
            self.owed = {(uid, *kind) for uid in self.people() for kind in self.kinds}
        stands = self.stands(now)
        for who in sorted(set(stands) | set(self.said) | self.owed):
            things = stands.get(who, [])
            ids = [i for i, _ in things]
            if self.later.get(who, 0.0) > now:
                continue
            if self.said.get(who) != ids:
                wait = self.voice.say(*who, [{"id": i} | more() for i, more in things])
                if 0 < wait <= AGAIN:
                    self.shut = now + wait
                    return
                if wait:
                    self.later[who] = now + wait
                    continue
                self.said[who] = ids
            self.owed.discard(who)

    def run(self) -> None:
        while not self.over.wait(self.every):
            try:
                self.tick(time.time())
            except Exception:  # noqa: BLE001 — the next look may do better
                log.exception("what stands could not be looked at")

    def start(self) -> Speaker:
        threading.Thread(target=self.run, name="speaker", daemon=True).start()
        return self


@contextmanager
def heard(role: str, s: Any, voice: Voice | None, kinds: Iterable[tuple[str, str]], **how: Any) -> Iterator[None]:
    """A Speaker beside a service while it serves, when its role has a voice. `s`: the service's settings."""
    said = voice or speaking(role, s.site_file, s.sso_issuer)
    speaker = Speaker(said, kinds, **how).start() if said else None
    try:
        yield
    finally:
        if speaker:
            speaker.over.set()


def speaking(role: str, site_file: str, issuer: str) -> Voice | None:
    """The voice of a role on this host, or None where it has no key yet: the service is as it is without, and nobody is told."""
    f = facts(site_file) if site_file else facts()
    key = Path(f.conf_dir(role)) / f"{role}-signing.pem"
    if not key.is_file():
        log.warning("%s has no key to speak with (%s): nobody is told of anything of it until the installer makes one", role, key)
        return None
    return Voice(role, tokens.load_private_key(str(key)), f.upstream("apps"), issuer)
