"""What a service does so that a model may be at work among the things it keeps, for a person (docs/apps.md, "모델이 앱을 다루는 길").

A kind that an app declares with an `api` ([kind], portal/declared.py) is answered at that address in one way, whatever it is:

    OPTIONS <api>          what one is: {about, list, asks, fields, shows, folders?}, for the model: in English
    GET     <api>?…        a list, under the name `list` says
    GET     <api>/<id>     one, its rev the ETag
    POST    <api>          a new one
    PATCH   <api>/<id>     the fields that change; If-Match: the rev that was read
    DELETE  <api>/<id>     the same

    ?try=1 with one of the last three: all is looked at as if it were done, and nothing is. The answer is what would be:
    {deeds, rev, before, after, words: {before, after}}, `words` what a person reads in place of a value (a calendar's name
    for its id). That is a reading, so the person is shown an act before it is one, and a mistake is found before they are asked.

A field is {about, choices?, required?}, and `once` (only a new one says it) or `later` (only one that is there); `into` names the
field in which what it says is seen, where it is none itself (a change of a note's text by its lines). `folders` is for things that
are files: [{id, name, path}], where they lie on the host. A container of the sandbox that mounts one to write lets a model at them
by its commands, past all of this: that is its person's to let or not too, and the page of choices shows it (/approvals/apps).

The pages use the same addresses, and need not say a rev. Who acts for a person (a token with `act`, portal/acting.py) has to,
sends no field that is not one, and goes as far as the token's deeds: `write` or `remove`, and with it `share` where others
see what is done. Which it takes is the service's to say, for it alone knows whose a thing is; the handbook learns it from ?try.
A kind that is there to be read (`only = "read"` in its declaration: a person's mail) answers the first three, and has no `fields`.
Everything else a service has stays closed to such a token: a route opens by asking its gate here, and by nothing else.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse

from . import tokens
from .i18n import t

DEED = {"GET": "read", "HEAD": "read", "OPTIONS": "read", "PUT": "write", "POST": "write", "PATCH": "write", "DELETE": "remove"}  # what a request does, in the words of portal/acting.py
SHARE = "share"


@dataclass(frozen=True)
class Caller:
    uid: str
    deeds: frozenset[str] | None = None  # what a model that acts for them may do now; None: it is the person's own page


def tries(request: Request) -> bool:
    return request.query_params.get("try", "") == "1"


class Things:
    """One kind of a service's. `refused(status, message)`: the service's own way to say no."""

    def __init__(self, app: str, public_key: Any, issuer: str, audience: str, refused: Callable[[int, str], Exception]):
        self.app, self.key, self.issuer, self.audience, self.refused = app, public_key, issuer, audience, refused

    def gate(self, request: Request) -> Caller:
        """Who asks. A try is a reading, and only a reading's token is taken for one: none that could write is spent on it."""
        token = request.headers.get("x-auth-token", "")
        deed = "read" if tries(request) else DEED.get(request.method, "")
        try:
            uid = tokens.verify(self.key, token, self.issuer, self.audience, deed, self.app)
            return Caller(uid, tokens.deeds(self.key, token, self.issuer, self.audience))
        except tokens.TokenError as e:
            raise self.refused(401, t("먼저 로그인하세요.")) from e

    def known(self, who: Caller, data: dict[str, Any], about: Callable[[str], dict[str, Any]], new: bool) -> None:
        """A page may send what the service passes over; a model is told, or it would believe it done."""
        if who.deeds is None:
            return
        may = {k for k, f in about(who.uid)["fields"].items() if not f.get("later" if new else "once")}
        if more := sorted(set(data) - may):
            raise self.refused(400, t("모르는 칸입니다: {names}. 여기서 쓸 수 있는 것: {known}", names=", ".join(more), known=", ".join(sorted(may))))

    def settle(self, request: Request, who: Caller, *, before: dict[str, Any] | None = None, after: dict[str, Any] | None = None, rev: str = "",
               shared: bool = False, words: Callable[[dict[str, Any]], dict[str, str]] = lambda x: {}) -> JSONResponse | None:
        """What stands between a write that was looked over and the store. None: write. `before`: what is there; `after`: what
        would be, None when it goes; `shared`: others see it."""
        deeds = ["remove" if after is None else "write", *([SHARE] if shared else [])]
        if before is not None:
            said = request.headers.get("if-match", "").strip('"')
            if who.deeds is not None and not said:
                raise self.refused(428, t("읽은 판을 If-Match 로 말하세요."))
            if said and said != rev:
                raise self.refused(412, t("그사이 바뀌었습니다. 다시 읽으세요 (지금의 판: {rev}).", rev=rev))
        if tries(request):
            seen = {"before": before, "after": after}
            return JSONResponse({"deeds": deeds, "rev": rev, **seen, "words": {k: words(x) if x else {} for k, x in seen.items()}})
        if who.deeds is not None and (more := [d for d in deeds if d not in who.deeds]):
            raise self.refused(403, t("이 일에는 허락이 더 필요합니다: {deeds}", deeds=", ".join(more)))
        return None


def tagged(item: dict[str, Any], rev: str, status: int = 200) -> JSONResponse:
    return JSONResponse(item, status, headers={"ETag": f'"{rev}"'})
