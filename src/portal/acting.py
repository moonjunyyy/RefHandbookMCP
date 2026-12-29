"""A model that acts for a person in the site's apps: how far each person lets it, and the token that goes that far
(docs/apps.md, "모델이 앱을 다루는 길").

The apps' services answer a one-minute token of the sign-in's, and until now only a browser that is signed in was given
one, so what the person's model could do over MCP ended at the handbook. Here the handbook is given one too, in the
person's name, and never more than that person says:

    deed      what it is for: read, write, remove; and share, beside write or remove, where others see what is done (a
              project's calendar, somebody's name on a to-do). A token is for one deed in one app
    say       what the person chose for it, app by app: no · ask · yes; what they never touched is the site's own word
              ([acting] of the site file; a site that says nothing there lets no model in)

              no     no token
              ask    a token only beside proof that the person is there: the browser token their click on the approvals
                     came with, which the sign-in minted a moment ago under a password of this session (`fresh`)
              yes    a token on the handbook's word

The choice is kept and read here, by who mints, so neither a tool's description nor the handbook's own code decides it:
a handbook that asked for more would get nothing. It is made in a browser, under a password; no tool of a model's leads
there. The exchange is RFC 8693's, its words too: the actor's token (the handbook's own signature, naming the person), the
subject's (the browser's), `scope` for the deed and `resource` for the app; the token given says who acts (`act`).

A service answers such a token only where its code says so (portal/tokens.py `verify` refuses one everywhere else).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import stores, tokens
from .declared import ASK, DEEDS, NO, YES

ACTOR = "handbook"  # the role whose key signs the actor's tokens (portal/facts.py ROLES)
GRANT = "urn:ietf:params:oauth:grant-type:token-exchange"
JWT = "urn:ietf:params:oauth:token-type:jwt"
ANYTHING_ELSE = "site"  # whom the token of an app is for that no install knows: the apps' service (portal/shelf.py)

FORM = stores.Form("acting", (stores.Step("0.19.0", "what each person lets a model do in each app", (stores.Objects("""
CREATE TABLE IF NOT EXISTS choices (uid TEXT NOT NULL, app TEXT NOT NULL, deed TEXT NOT NULL, say TEXT NOT NULL, at REAL NOT NULL,
                                    PRIMARY KEY (uid, app, deed));
"""),)),))


class Refused(Exception):
    """No token, in RFC 6749's and OpenID's words: access_denied, interaction_required (ask the person), invalid_request."""

    def __init__(self, code: str, why: str):
        super().__init__(why)
        self.code, self.why = code, why


class Choices:
    """Opened when somebody first chooses: with no file nobody has, and a site where nobody does makes none."""

    def __init__(self, path: str, usual: dict[str, str]):
        self.path, self.usual = path, {d: usual.get(d, NO) for d in DEEDS}
        self._lock = threading.Lock()
        self._db: Any = None

    def _open(self, create: bool = False) -> Any:
        if self._db is None and (create or self.path == ":memory:" or Path(self.path).exists()):
            self._db = stores.connect(self.path, FORM)
        return self._db

    def of(self, uid: str) -> dict[str, dict[str, str]]:
        """What this person chose: only what is not the site's own word."""
        out: dict[str, dict[str, str]] = {}
        with self._lock:
            for app, deed, say in db.execute("SELECT app, deed, say FROM choices WHERE uid = ? ORDER BY app, deed", (uid,)) if (db := self._open()) else ():
                out.setdefault(app, {})[deed] = say
        return out

    def say(self, uid: str, app: str, deed: str) -> str:
        with self._lock:
            r = db.execute("SELECT say FROM choices WHERE uid = ? AND app = ? AND deed = ?", (uid, app, deed)).fetchone() if (db := self._open()) else None
        return r[0] if r else self.usual[deed]

    def choose(self, uid: str, app: str, says: dict[str, Any]) -> None:
        if not says or any(d not in DEEDS or s not in DEEDS[d] for d, s in says.items()):
            raise ValueError("a choice is " + ", ".join(f"{d}: {' | '.join(s)}" for d, s in DEEDS.items()))
        with self._lock, self._open(create=True) as db:
            for deed, say in says.items():
                db.execute("INSERT OR REPLACE INTO choices VALUES (?, ?, ?, ?, ?)", (uid, app, deed, say, round(time.time(), 3)))


class Exchange:
    """The sign-in's side. `actor_key`: reads the handbook's public key (None while the installer has not made it)."""

    def __init__(self, choices: Choices, *, issuer: str, address: str, signing_key: Any, actor_key: Callable[[], Any], pages: str,
                 audience_of: Callable[[str], str], ttl: int):
        self.choices, self.issuer, self.address, self.key, self.actor_key = choices, issuer, address, signing_key, actor_key
        self.pages, self.audience_of, self.ttl = pages, audience_of, ttl  # pages: the audience of the actor's own pages

    def give(self, form: dict[str, str]) -> tuple[str, dict[str, Any]]:
        """(whose, the answer), or Refused."""
        deeds, app = form.get("scope", "").split(), form.get("resource", "")
        if form.get("grant_type") != GRANT or not deeds or set(deeds) - set(DEEDS) or not app:
            raise Refused("invalid_request", f"grant_type {GRANT}, scope of {', '.join(DEEDS)}, resource an app")
        if (actor := self.actor_key()) is None:
            raise Refused("temporarily_unavailable", "this site has made no key for who acts: run its installer")
        try:
            uid = str(tokens.claims(actor, form.get("actor_token", ""), ACTOR, self.address)["sub"])
        except tokens.TokenError as e:
            raise Refused("invalid_client", f"actor_token: {e}") from e
        says = {d: self.choices.say(uid, app, d) for d in deeds}
        say = next((s for s in (NO, ASK) if s in says.values()), YES)  # of several, the strictest
        if say == NO or (say == ASK and not self._there(uid, form.get("subject_token", ""))):
            raise Refused(*(("interaction_required", "the person asked to be asked first") if say == ASK
                            else ("access_denied", " ".join(d for d, s in says.items() if s == NO))))  # which of them
        token = tokens.issue(self.key, self.issuer, self.audience_of(app), uid, self.ttl, act={"sub": ACTOR}, scope=" ".join(deeds), app=app)
        return uid, {"access_token": token, "issued_token_type": JWT, "token_type": "N_A", "expires_in": self.ttl, "scope": " ".join(deeds)}

    def _there(self, uid: str, token: str) -> bool:
        """The person's own browser stands behind this, with a password given in its session."""
        try:
            c = tokens.claims(self.key.public_key(), token, self.issuer, self.pages) if token else {}
        except tokens.TokenError:
            return False
        return c.get("sub") == uid and c.get("fresh") is True and "act" not in c
