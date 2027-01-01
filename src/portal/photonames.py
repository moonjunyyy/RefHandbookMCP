"""What a photo is called in a folder where another has its name (docs/photos.md §8): a text with the photo's variables in it
(portal/variables.py), which the person chooses for each of their photo folders, from RULES or written by themselves.

`{n}` is the first number that is free, from 2; a text without it gets one at its end when that name is taken too. A text one
of whose variables the photo does not have (no camera is known) is no name, and then the photo is called by FIRST. The ending
stays as it was, and it is always the photo that comes that gets the new name.

Two names that differ in large and small letters alone, or in how a syllable is written down, are one name here. The disks of
the site tell them apart; Windows and macOS, which reach the same folders over SMB, do not, and show one file in place of two."""

from __future__ import annotations

import re
from collections.abc import Callable, Container
from typing import Any

import numpy as np

from . import blockflow, variables
from .i18n import N_
from .photorules import KIT, OWN, Known, Shelf

N = "n"
FIRST = "{name} ({n})"
STAY = ""  # no new name: the photo is left where it is
RULES: dict[str, str] = {
    FIRST: N_("번호 붙이기"),
    "{name}_{n:2}": N_("밑줄과 두 자리 번호"),
    "{yyyy}-{mm}-{dd} {name}": N_("찍은 날을 앞에"),
    "{folder} {name}": N_("있던 폴더를 앞에"),
    "{name} {camera}": N_("카메라를 뒤에"),
    STAY: N_("옮기지 않고 그대로 두기"),
}
OWNED = tuple(k for k in OWN if k != "picked")  # no block has picked a folder here
LONGEST = 255  # bytes of a name
MOST = 100_000


def plain(name: str) -> str:
    """By what two names are one."""
    return variables.composed(name).casefold()


def rule(v: Any) -> str:
    """A rule as it is kept, from what a page sent; PolicyError: it names a variable there is not."""
    return blockflow.placed(blockflow.Reading(KIT, frozenset((*OWNED, N))), " ".join(str(v or "").split())[:blockflow.LETTERS])


def _clean(name: str, value: str) -> str:
    return value.rstrip("/").rpartition("/")[2] if name == "folder" else value


def other(rule_: str, name: str, of: Callable[[str], str], taken: Container[str], begin: int = 2) -> tuple[str, int]:
    """A name for the photo `name` that none of `taken` (`plain`) has, and the number in it. `of`: what its variables hold."""
    stem, dot, end = name.rpartition(".") if "." in name.lstrip(".") else (name, "", "")

    def made(text: str, k: int) -> str | None:
        over = 0
        while True:
            short = stem.encode()[:len(stem.encode()) - over].decode(errors="ignore") if over else stem
            said = variables.filled(text, lambda v: str(k) if v == N else short if v == "name" else of(v), put=_clean)
            out = said and re.sub(r"[/\\\0-\x1f]", " ", said).strip().lstrip(".").strip()
            if not out:
                return None
            out = f"{out}{dot}{end}"
            more = len(out.encode()) - LONGEST
            if more <= 0:
                return out
            if over >= len(stem.encode()):
                return None
            over += more
    use = rule_ if rule_ and made(rule_, 2) else FIRST
    if not any(p.name == N for p in variables.uses(use)):
        if (out := made(use, 0)) and plain(out) not in taken:
            return out, begin
        use += " ({n})"
    for k in range(begin, MOST):
        if (out := made(use, k)) and plain(out) not in taken:
            return out, k
    raise ValueError(name)


def holding(shelf: Shelf, row: int | None) -> Callable[[str], str]:
    """What a photo's own variables hold; None: nothing is known of it."""
    if row is None:
        return lambda name: ""
    known = Known(KIT, shelf, [row])
    return lambda name: known.get(0, name) if name in OWNED else ""


def example(rule_: str, shelf: Shelf) -> tuple[str, str] | None:
    """One of the photos there are, and what it would be called: the newest that knows its camera, if one does."""
    if not len(shelf):
        return None

    def newest() -> int:
        knows = np.array([bool(c) for c in shelf.camera])
        return int(np.argmax(np.where(knows | ~knows.any(), np.nan_to_num(shelf.taken, nan=-1.0), -np.inf)))
    i = shelf.keep("an example", newest)
    name = shelf.names[i]
    return name, name if rule_ == STAY else other(rule_, name, holding(shelf, i), {plain(name)})[0]

