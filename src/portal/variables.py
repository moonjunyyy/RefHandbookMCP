"""Texts with places in them that are filled in for each thing: `만화/{title}/{3:2}권`, and how two such texts compare
(docs/blocks.md).

A place is a variable's name in braces, with the form it is to take after a colon: `{title}`, `{3:n}`. What is no name in
braces stands for itself, and so does one in double braces (`{{title}}`). In a regular expression braces already count
(`\\d{4}`), so there a number is written `{$1}`, and a backslash makes a brace stand for itself, as it does for all else.

What the variables are, and whose, is not known here: whoever fills a text in says what each name holds. A place whose
variable holds nothing makes the whole text nothing (None): half a name is not a name.
"""

from __future__ import annotations

import ast
import fnmatch
import operator
import re
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from .i18n import N_

NAME = r"[^\W\d]\w*"
_TEXT = re.compile(rf"\{{\{{|\}}\}}|\{{({NAME}|\d+)(?::(\w+))?\}}")
_REGEX = re.compile(rf"\\N\{{[^}}]*\}}|\\.|\{{(\$\d+|{NAME})(?::(\w+))?\}}", re.S)
LONG = 400  # letters a filled text may come to


@dataclass(frozen=True)
class Place:
    name: str
    form: str = ""


@lru_cache(maxsize=1024)
def pieces(text: str, regex: bool = False) -> tuple[str | Place, ...]:
    """A text as what stands for itself and the places between."""
    out: list[str | Place] = []
    end = 0

    def word(said: str) -> None:
        if said:
            if out and isinstance(out[-1], str):
                out[-1] += said
            else:
                out.append(said)
    for m in (_REGEX if regex else _TEXT).finditer(text):
        word(text[end:m.start()])
        end = m.end()
        if m[1]:
            out.append(Place(m[1].lstrip("$"), m[2] or ""))
        else:
            word(m[0] if regex else m[0][0])
    word(text[end:])
    return tuple(out)


def uses(text: str, regex: bool = False) -> list[Place]:
    return [p for p in pieces(text, regex) if isinstance(p, Place)]


def filled(text: str, of: Callable[[str], str], regex: bool = False, put: Callable[[str, str], str] | None = None) -> str | None:
    """The text with every place filled by what `of` says its variable holds ("": nothing). `put`: how a value goes into
    this text (the variable, its value); in a regular expression it stands for itself."""
    out = []
    for p in pieces(text, regex):
        if isinstance(p, str):
            out.append(p)
            continue
        v = shaped(of(p.name), p.form)
        if regex:
            v = v and f"(?:{re.escape(v)})"
        elif put:
            v = v and put(p.name, v)
        if not v:
            return None
        out.append(v)
    return "".join(out)[:LONG]


def plainly(text: str, regex: bool = False) -> str:
    """A text in which nothing is a place, written so that nothing is taken for one: as it is, where nothing would be."""
    if regex:
        return _REGEX.sub(lambda m: m[0] if not m[1] else "\\{" + m[0][1:-1] + "\\}", text)
    return text if literal(text) == text else text.replace("{", "{{").replace("}", "}}")


def literal(text: str, regex: bool = False) -> str | None:
    """And back: what such a text says without places; None where it has one."""
    if uses(text, regex):
        return None
    if regex:  # `\{title\}` was written by `plainly`, or by the person, and is the same to read
        return text
    return "".join(p for p in pieces(text) if isinstance(p, str))


# ── what a value can be put in as ─────────────────────────────────────────

INITIALS = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"  # i18n: data


def composed(text: str) -> str:
    """A text with its letters put together, as a person types them: some systems write a syllable down in its parts."""
    return unicodedata.normalize("NFC", text)


def _digits(n: int) -> Callable[[str], str]:
    return lambda v: str(int(v)).zfill(n) if re.fullmatch(r"\d{1,15}", v) else v


def _sound(v: str) -> str:
    c = composed(v)[:1]
    return INITIALS[(ord(c) - 0xAC00) // 588] if "가" <= c <= "힣" else "0-9" if c.isdigit() else c.upper()  # i18n: data


FORMS: dict[str, tuple[str, Callable[[str], str]]] = {
    "": (N_("그대로"), lambda v: v),
    "n": (N_("수로 (002 → 2)"), _digits(1)),
    "2": (N_("두 자리로 (2 → 02)"), _digits(2)),
    "3": (N_("세 자리로 (2 → 002)"), _digits(3)),
    "a": (N_("첫 글자"), lambda v: composed(v)[:1].upper()),
    "c": (N_("첫소리 (ㄱ, A)"), _sound),
    "low": (N_("작은 글자로"), str.lower),
    "up": (N_("큰 글자로"), str.upper),
}


def shaped(value: str, form: str) -> str:
    return FORMS[form][1](value) if value and form else value


# ── how two texts compare ─────────────────────────────────────────────────


def number(text: str) -> float | None:
    m = re.fullmatch(r"\s*([+-]?\d{1,15}(?:\.\d{1,9})?)\s*", text)
    return float(m[1]) if m else None


_MUTE = "\u00ad\u034f\u061c\u180e\u200b\u200e\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff"  # signs that draw nothing: which way a line runs, where it may break, a file's mark
_UNSEEN, _ODD = re.compile(f"[{_MUTE}]"), re.compile(rf"[{_MUTE}]|[^\S ]")
_BLANK = re.compile(r"\s")


def seen(text: str) -> str:
    """A text as it looks on a page: without the signs that draw nothing, and any blank a space. Programs put both into the names
    of files (macOS a narrow blank before PM, a browser a sign before Hangul), and nobody can tell by looking."""
    out = composed(text)
    return _BLANK.sub(" ", _UNSEEN.sub("", out)) if _ODD.search(out) else out


def folded(text: str, case: bool = False) -> str:
    """Large letters and small ones are the same (`case`: they are not), whichever way they were written down, and what looks
    alike is alike: several blanks are one."""
    out = seen(text) if case else seen(text).casefold()
    return re.sub(" {2,}", " ", out) if "  " in out else out


def natural(text: str) -> tuple[Any, ...]:
    """What names are put in order by, as a person counts: 2 before 10, whichever way the letters were written down."""
    parts = re.split(r"(\d+)", folded(text))
    return tuple(int(x) if i % 2 else x for i, x in enumerate(parts))


def same(a: str, b: str, case: bool = False) -> bool:
    x, y = number(a), number(b)
    return x == y if x is not None and y is not None else folded(a, case).strip() == folded(b, case).strip()


def _order(test: Callable[[Any, Any], bool]) -> Callable[[str, str], bool]:
    """Numbers as numbers, anything else as a person puts names in order (so 2024-5-1 is before 2024-05-12)."""
    def go(a: str, b: str) -> bool:
        x, y = number(a), number(b)
        return test(x, y) if x is not None and y is not None else test(natural(seen(a).strip()), natural(seen(b).strip()))
    return go


def _glob(text: str, pattern: str, case: bool = False) -> bool:
    """With the ending of a file's name, or without."""
    p, a = _globbed(folded(pattern, case)), folded(text, case).strip()
    return bool(p.fullmatch(a) or p.fullmatch(a.rpartition(".")[0]))


@lru_cache(maxsize=512)
def _globbed(pattern: str) -> re.Pattern[str]:
    return re.compile(fnmatch.translate(pattern))


def globbed(value: str) -> str:
    """A value that stands for itself in a pattern of `*`."""
    return re.sub(r"([*?[])", r"[\1]", value)


@dataclass(frozen=True)
class Check:
    """How a text is held to another. `label`: as it reads, {} is where the other stands. `takes`: what the other is — text ·
    regex · none; a regular expression has no `test`: it is held to texts in a process of its own (portal/names.py). `cased`: it
    may be told that large and small letters are not the same, and its test takes that as a third word."""
    label: str
    test: Callable[..., bool] | None = None
    takes: str = "text"
    put: Callable[[str, str], str] | None = None
    cased: bool = False


CHECKS: dict[str, Check] = {
    "same": Check(N_("{} 와(과) 같음"), same, cased=True),
    "not": Check(N_("{} 와(과) 다름"), lambda a, b, case=False: not same(a, b, case), cased=True),
    "has": Check(N_("{} 이(가) 들어 있음"), lambda a, b, case=False: folded(b, case) in folded(a, case), cased=True),
    "hasnt": Check(N_("{} 이(가) 들어 있지 않음"), lambda a, b, case=False: folded(b, case) not in folded(a, case), cased=True),
    "starts": Check(N_("{} (으)로 시작"), lambda a, b, case=False: folded(a, case).lstrip().startswith(folded(b, case)), cased=True),
    "ends": Check(N_("{} (으)로 끝남"), lambda a, b, case=False: folded(a, case).rstrip().endswith(folded(b, case).rstrip()), cased=True),
    "like": Check(N_("{} 꼴 (* 은 아무 글자)"), _glob, put=lambda name, v: globbed(v), cased=True),
    "re": Check(N_("정규식 {} 에 맞음"), takes="regex", cased=True),
    "more": Check(N_("{} 보다 큼"), _order(operator.gt)),
    "least": Check(N_("{} 이상"), _order(operator.ge)),
    "most": Check(N_("{} 이하"), _order(operator.le)),
    "less": Check(N_("{} 보다 작음"), _order(operator.lt)),
    "some": Check(N_("값이 있음"), takes="none"),
    "none": Check(N_("값이 없음"), takes="none"),
}


def checked(name: str, texts: Iterable[str], other: str, case: bool = False) -> list[bool]:
    """One text held to many: what does not change is worked out once. `case`: large and small letters are not the same."""
    if name in ("has", "hasnt", "starts", "ends"):
        b = folded(other, case)
        last = b.rstrip()  # a blank before the first letter, or after the last, is not seen
        test = {"has": lambda a: b in a, "hasnt": lambda a: b not in a, "starts": lambda a: a.lstrip().startswith(b), "ends": lambda a: a.rstrip().endswith(last)}[name]
        return [test(folded(a, case)) for a in texts]
    test_ = CHECKS[name].test
    assert test_ is not None
    return [test_(a, other, case) if case else test_(a, other) for a in texts]


# ── a sum ─────────────────────────────────────────────────────────────────

_SIGNS: dict[type, Callable[[Any, Any], Any]] = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod}


def _read(sum_: str) -> ast.expr:
    if not re.fullmatch(r"[\d\s.+\-*/%()]*", sum_) or "**" in sum_ or len(sum_) > LONG:
        raise ValueError(sum_)
    try:
        out = ast.parse(re.sub(r"(?<![\d.])0+(?=\d)", "", sum_).strip(), mode="eval").body
    except (SyntaxError, RecursionError, MemoryError) as e:
        raise ValueError(sum_) from e
    for x in ast.walk(out):
        if isinstance(x, ast.expr) and not isinstance(x, ast.BinOp | ast.UnaryOp | ast.Constant):
            raise ValueError(sum_)
    return out


def summed(text: str, of: Callable[[str], str]) -> str | None:
    """What a sum of numbers comes to ({3} // 10 * 10 + 1); None when a place holds no number, or it cannot be done."""
    said = filled(text, lambda name: v if number(v := of(name)) is not None else "", put=lambda name, v: f"({v.strip()})")
    return None if said is None else _sum(said)


@lru_cache(maxsize=4096)
def _sum(said: str) -> str | None:
    def go(x: ast.expr) -> float:
        if isinstance(x, ast.BinOp):
            return _SIGNS[type(x.op)](go(x.left), go(x.right))
        if isinstance(x, ast.UnaryOp):
            return -go(x.operand) if isinstance(x.op, ast.USub) else go(x.operand)
        assert isinstance(x, ast.Constant)
        return x.value  # type: ignore[return-value]
    try:
        out = go(_read(said))
        return str(int(out)) if out == int(out) else f"{out:.6f}".rstrip("0").rstrip(".")
    except (ValueError, ArithmeticError):
        return None


def sums(text: str) -> bool:
    """Whether it can be read as a sum, whatever its places hold."""
    try:
        _read(filled(text, lambda name: "1", put=lambda name, v: "(1)") or "")
    except ValueError:
        return False
    return True
