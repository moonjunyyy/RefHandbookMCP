"""What an administrator blocks: something a person shows to others is held back from them, for a reason that is said, for a
time that ends (docs/blocking.md).

A block is on what anyone reads (a published post), never a way into what is closed: a project is its members' own and has none. The one whose it
is keeps it, reads why and until when, and may answer. It ends by itself: nothing has to run for that, for a block that is
over is none (`standing`). What it is on keeps it in a column of its own, as this module writes it."""

from __future__ import annotations

import json
import time
from typing import Any

from .i18n import N_, t

DAY = 86400.0
DAYS = 30  # the longest a block for somebody's rights stands (정보통신망법 제44조의2 ④), and how long any does unless said otherwise
TEXT_MAX = 500
KINDS = {  # for what: the words, and whether it may stand until an administrator ends it. What falls under each is said to all (blog_report.html)
    "rights": (N_("다른 사람의 권리를 침해한다는 신고"), False),
    "unlawful": (N_("누구도 올려서는 안 되는 것"), True),
    "spam": (N_("광고나 도배"), False),
}


class BlockError(ValueError):
    """What the administrator can mend, in their words."""


def choices() -> dict[str, Any]:
    """What a block is made of, for the page that asks."""
    return {"kinds": [{"id": k, "title": t(title), "open": open_} for k, (title, open_) in KINDS.items()], "days": DAYS, "text": TEXT_MAX}


def _text(said: Any, need: str) -> str:
    out = " ".join(str(said or "").split())
    if not out:
        raise BlockError(need)
    if len(out) > TEXT_MAX:
        raise BlockError(t("{n}자까지 적을 수 있습니다.", n=TEXT_MAX))
    return out


def made(said: dict[str, Any], by: str, now: float | None = None) -> str:
    """A block as it is kept, from what an administrator sent: {kind, why, days}; `days` 0: until one ends it."""
    now, kind, days = time.time() if now is None else now, str(said.get("kind") or ""), said.get("days", DAYS)
    if kind not in KINDS:
        raise BlockError(t("무엇 때문에 막는지 고르세요."))
    why = _text(said.get("why"), t("까닭을 적으세요. 글쓴이가 읽습니다."))
    if isinstance(days, bool) or not isinstance(days, int) or not (1 <= days <= DAYS or days == 0 and KINDS[kind][1]):
        raise BlockError(t("기간은 1일에서 {n}일까지입니다.", n=DAYS))
    return json.dumps({"kind": kind, "why": why, "by": by, "at": now, "until": now + days * DAY if days else 0}, ensure_ascii=False)


def standing(kept: str, now: float | None = None) -> dict[str, Any] | None:
    """The block that a thing is under now; None: none, or one that is over."""
    b = json.loads(kept) if kept else None
    return b if b and (not b["until"] or b["until"] > (time.time() if now is None else now)) else None


def answered(block: dict[str, Any], said: Any) -> str:
    """The block with the word of the one whose thing it is; the last one stands."""
    return json.dumps(block | {"answer": _text(said, t("하고 싶은 말을 적으세요.")), "answered": time.time()}, ensure_ascii=False)


def shown(block: dict[str, Any] | None, admin: bool = False) -> dict[str, Any] | None:
    """A block for whom it concerns; who made it, for the administrators alone."""
    return block and {k: block.get(k) for k in ("kind", "why", "at", "until", "answer", "answered", *(("by",) if admin else ()))} | {"title": t(KINDS[block["kind"]][0])}
