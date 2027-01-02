"""The two tools with which a model is at work in the site's apps, whatever the apps are: app_read and app_write (acts.py).

What a person lets it do is theirs to say, app by app; these tools only find out. An act they want to be asked about is kept and
stands among their approvals, and the answer says so at once: nothing here waits for a person."""

from __future__ import annotations

import threading
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from typing import Annotated, Any

from pydantic import Field

from . import cap_api
from .acts import DONE, FAILED, REFUSED, SHOWN, WAITS, ActError, Acts, Ask, Hand

NOT_HERE = "this server stands beside no site: its apps are reached where the site is installed"

_hand: Hand | None = None
_acts: Acts | None = None
_who: Callable[[], str] | None = None
_waiting: Callable[[], AbstractContextManager[None]] = nullcontext
_busy: set[str] = set()  # the acts being done now: a second click does not do one twice
_deciding = threading.Lock()


def configure(hand: Hand | None, acts: Acts | None, who: Callable[[], str] | None,
              waiting: Callable[[], AbstractContextManager[None]] | None = None) -> None:
    """`who`: whose call it is; `waiting`: lets go of the server's lock while a service is talked to."""
    global _hand, _acts, _who, _waiting
    _hand, _acts, _who, _waiting = hand, acts, who, waiting or cap_api._waiting


def _files() -> Any:
    from .agents.fs import FileSystem

    return FileSystem(cap_api.W())


def _here() -> tuple[Hand, Acts, str]:
    if _hand is None or _acts is None or _who is None:
        raise ActError(NOT_HERE)
    return _hand, _acts, _who()


def _part(text: str, what: str, part: int) -> str:
    """One part of a long answer, under its first line, which says what it is of, and where the next is."""
    of = max(1, -(-len(text) // SHOWN))
    if not 1 <= part <= of:
        raise ActError(f"{what}: part {part} of {of}")
    head = text.partition("\n")[0] + "\n" if part > 1 else ""
    return head + text[(part - 1) * SHOWN:part * SHOWN] + (f"\n… part {part} of {of}" + (f": app_read({what!r}, part={part + 1}) goes on" if part < of else "") if of > 1 else "")


def app_read(
    what: Annotated[str, Field(description="app: every app of the site, and what this person handed in · app:<id>: one · <kind>, as event, task or note: what one is, its fields, how a list is asked for · <kind>?<asked>: a list (task?list=every, event?from=2026-11-02&to=2026-11-09, note?q=operator) · <kind>:<id>: one, with its rev · store:<app>: the names of what an app keeps for the person · store:<app>/<key>: a value, with its rev · act:<id>: what came of an act that waited")] = "app",
    part: Annotated[int, Field(description="Of a long answer, which part: the answer says how many there are.")] = 1,
) -> str:
    """Read in the apps of the user's site: their events, to-dos and notes and their projects', which apps there are, what
    one keeps for them, what became of an act that waited for them. How far a model may go in each app is the user's choice,
    on the site's approvals page."""
    hand, acts, uid = _here()
    if what.strip().startswith("act:"):
        a = acts.get(uid, what.strip())
        if a is None:
            raise ActError(f"no act {what.strip()!r} of this person's")
        return f"{a['id']} [{a['state']}] {a['act']['deed']} {a['act']['what']}" + (f": {a['said']}" if a["said"] else "")
    kind, rest = hand.kind_of(what)
    with _waiting():
        try:
            return _part(kind.read(hand, uid, rest), what, part)
        except Ask:  # reading is let or not: a site whose word for it is another is told so
            raise ActError("this site asks its person before anything is read here, and there is no page for that") from None


def app_write(
    what: Annotated[str, Field(description="<kind>, as event, task or note: a new one · <kind>:<id>: change it, or remove it · app (with folder): hand in an app · app:<id> with remove: take back one the person handed in · store:<app>/<key>: a value an app keeps for them")],
    value: Annotated[Any, Field(description="<kind>: {field: value}, of a new one all it says, of one that is there what changes; several new ones: a list. app_read('<kind>') says the fields. store: the whole new value, as JSON.")] = None,
    folder: Annotated[str, Field(description="app: the folder of the sandbox the app was built in, where its app.toml is (/work/lablog).")] = "",
    rev: Annotated[str, Field(description="The rev app_read showed, which this replaces; empty for a new one.")] = "",
    remove: Annotated[bool, Field(description="Remove it instead.")] = False,
    why: Annotated[str, Field(description="In a line, for the user who may be asked: what this is for.")] = "",
) -> str:
    """Write in the apps of the user's site: put an event on their calendar, a to-do on their list, a note in their vault, change or
    remove one, hand in an app you built (it stands for everyone once an administrator takes it), change what an app keeps. The user chose app by app whether a model may, may once they
    are asked, or may not. Where they are asked, this returns at once with act:<id>: the act stands on their approvals
    page. Never ask them to approve in chat, never wait: give the address and go on."""
    hand, acts, uid = _here()
    kind, rest = hand.kind_of(what)
    why = " ".join(why.split())[:300]
    look: dict[str, Any] = {}

    def files() -> Any:  # the container is found under the server's lock, its files are read without it
        return look.setdefault("fs", _files())

    if folder:
        files()
    with _waiting():
        try:
            act = kind.plan(hand, uid, rest, value=value, folder=folder, rev=rev, remove=remove, files=files) | ({"note": why} if why else {})
            return kind.do(hand, uid, act, "", files)
        except Ask:
            pass
    aid = acts.put(uid, act, why)
    return (f"WAITS {aid}: {act['deed']} {act['what']}. The user wants to be asked first: it stands at {hand.place.origin}/approvals. "
            f"Tell them so in the reply and go on; app_read('{aid}') says what came of it.")


def decide(uid: str, aid: str, yes: bool, there: str, files: Callable[[], Any]) -> dict[str, Any]:
    """The person's answer, from their approvals page: `there`, the token their browser came with."""
    if _hand is None or _acts is None:
        raise ActError(NOT_HERE)
    a = _acts.get(uid, aid)
    if a is None or a["state"] != WAITS:
        raise ActError("it is decided already, or was taken back")
    if not yes:
        _acts.settle(uid, aid, REFUSED, "the user said no")
        return {"state": REFUSED}
    with _deciding:
        if aid in _busy:
            raise ActError("it is being done already")
        _busy.add(aid)
    try:
        said = _hand.kind_of(a["act"]["what"])[0].do(_hand, uid, a["act"], there, files)
    except Ask:
        raise ActError("the sign-in did not take this as the person's own word: sign in again with your password") from None
    except ActError as e:
        _acts.settle(uid, aid, FAILED, str(e))
        raise
    finally:
        _busy.discard(aid)
    _acts.settle(uid, aid, DONE, said)
    return {"state": DONE, "said": said}


def waiting(uid: str) -> list[dict[str, Any]]:
    return _acts.waiting(uid) if _acts is not None else []


def people() -> list[str]:
    """Whom an act waits for."""
    return _acts.people() if _acts is not None else []


def shown(act: dict[str, Any], lang: str) -> dict[str, Any]:
    """An act on a thing of an app's, in the words the app gives its fields; {} for any other, or of an app that is gone."""
    kind = _hand.kinds.get(act["kind"]) if _hand is not None and "changes" in act else None
    return kind.shown(act, lang) if kind is not None else {}


READ_TOOLS = [app_read]
WRITE_TOOLS = [app_write]
