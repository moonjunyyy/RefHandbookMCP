"""What of a mailbox is received: the rules a person gives, by the words a message has in it (docs/mail.md).

A rule is a name and conditions ({any, of: [{field, op, value}]}, the site's own: portal/blockflow.py). A message comes in when
one of the rules holds; with no rule none does. A person's rules are held to the head of a message first. Most are settled by it,
and only for those that are not is its text asked for, looked through, and forgotten when no rule holds.
"""

from __future__ import annotations

import re
import secrets
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from . import blockflow
from .blockflow import Field, FlowError, Kit, Known, Op, Reading, compare
from .i18n import N_, t
from .variables import folded

RULES = 30  # of a person's
PHRASES, PHRASE = 50, 100  # in one condition, and letters in one
LOOKS_IN = ("any", "body")  # the fields that are not settled by a message's head


def plainly(text: str) -> str:
    """Letters as they are compared: large and small alike, and a line's end no more than a space."""
    return re.sub(r"\s+", " ", folded(text))


@dataclass
class Letters:
    """Some messages, as the rules see them. `body` None: only their heads were read."""
    subject: list[str]
    sender: list[str]
    to: list[str]
    files: list[str]
    body: list[str] | None = None

    def __post_init__(self) -> None:
        self._kept: dict[Any, Any] = {}

    def __len__(self) -> int:
        return len(self.subject)

    def keep(self, key: Any, make: Callable[[], Any]) -> Any:
        if key not in self._kept:
            self._kept[key] = make()
        return self._kept[key]

    def texts(self, name: str) -> list[str]:
        if name == "body":
            return self.body or [""] * len(self)
        if name != "any":
            return getattr(self, {"subject": "subject", "from": "sender", "to": "to", "files": "files"}[name])
        return self.keep("any", lambda: ["\n".join(x) for x in zip(self.subject, self.sender, self.to, self.files, self.texts("body"))])

    def plain(self, name: str) -> list[str]:
        return self.keep(("plain", name), lambda: [plainly(x) for x in self.texts(name)])


def phrases(value: str) -> list[str]:
    """What was written down as phrases, a line each."""
    return list(dict.fromkeys(x for line in value.split("\n") if (x := re.sub(r"\s+", " ", line).strip())))


def _phrases(r: Reading, v: Any) -> str:
    said = phrases("\n".join(map(str, v)) if isinstance(v, list) else str(v or ""))
    if not said:
        raise FlowError(t("{field}: 문구를 적으세요.", field=r.label))
    if len(said) > PHRASES or any(len(x) > PHRASE for x in said):
        raise FlowError(t("문구는 한 조건에 {n}개, 하나에 {m}자까지입니다.", n=PHRASES, m=PHRASE))
    return "\n".join(said)


def _words(name: str) -> dict[str, Op]:
    """How the letters of a field are held to phrases, and to a regular expression."""
    def held(how: Callable[[Iterable[bool]], bool], want: bool = True) -> Callable[[Letters, str], list[bool]]:
        def test(m: Letters, v: str) -> list[bool]:
            asked = [plainly(x) for x in phrases(v)]
            return [how(x in text for x in asked) is want for text in m.plain(name)]
        return test
    return {"some": Op(N_("{} 가운데 하나라도 있음"), "words", held(any)), "every": Op(N_("{} 이(가) 모두 있음"), "words", held(all)),
            "none": Op(N_("{} 이(가) 하나도 없음"), "words", held(any, False)), **compare("re")}


# What an answer is worth when only the head was looked at: a phrase that was found is found, one that was not may stand in the text.
SURE = {"some": True, "every": True, "re": True, "none": False}
KIT = Kit(fields={
    "any": Field(N_("어디든"), _words("any"), texts=lambda m: m.texts("any")),
    "subject": Field(N_("제목"), _words("subject"), texts=lambda m: m.subject),
    "from": Field(N_("보낸 사람"), _words("from"), texts=lambda m: m.sender),
    "to": Field(N_("받는 사람"), _words("to"), texts=lambda m: m.to),
    "body": Field(N_("본문"), _words("body"), texts=lambda m: m.texts("body")),
    "files": Field(N_("첨부 파일 이름"), _words("files"), texts=lambda m: m.files),
}, own={}, blocks={}, types={"words": _phrases})


def read(sent: Any) -> list[dict[str, Any]]:
    """The rules as kept, from what a page sent; FlowError says what is wrong, and with which."""
    if not isinstance(sent, list) or len(sent) > RULES:
        raise FlowError(t("받을 것은 {n}개까지 정할 수 있습니다.", n=RULES))
    out, seen = [], set()
    for x in sent:
        if not isinstance(x, dict):
            raise FlowError(t("모르는 조건입니다."))
        rid = str(x.get("id") or "")
        if not re.fullmatch(r"[a-z0-9]{4,16}", rid) or rid in seen:
            rid = secrets.token_hex(3)
        seen.add(rid)
        try:
            where = blockflow.conditions(KIT, x.get("if"))
            if any(c["field"] not in KIT.fields for c in where["of"]):  # there are no variables: a rule is not a flow
                raise FlowError(t("모르는 조건입니다."))
            if not where["of"]:
                raise FlowError(t("문구를 하나는 적으세요."))
        except FlowError as e:
            raise FlowError(str(e), rid) from e
        out.append({"id": rid, "name": re.sub(r"\s+", " ", str(x.get("name") or "")).strip()[:40], "if": where})
    return out


def called(rule: dict[str, Any]) -> str:
    """What a rule is called: its name, or for one that was given none a few of its own words."""
    where = rule["if"]
    said = [x for c in where["of"] if c["op"] != "none" for x in phrases(c["value"])] or [x for c in where["of"] for x in phrases(c["value"])]
    return rule["name"] or (", ".join(said[:2]) + ("…" if len(said) > 2 else ""))[:40]


def held(rules: Sequence[dict[str, Any]], m: Letters) -> list[dict[str, bool | None]]:
    """Of each message: which rules hold (True), which do not, and which cannot be told by its head alone (None)."""
    known = Known(KIT, m, range(len(m)))
    out: list[dict[str, bool | None]] = [{} for _ in range(len(m))]
    for rule in rules:
        where = rule["if"]
        by = []
        for c in where["of"]:
            ok = blockflow.holds(KIT, {"any": False, "of": [c]}, known)[0]
            blind = m.body is None and c["field"] in LOOKS_IN
            by.append([x if not blind or x is SURE[c["op"]] else None for x in map(bool, ok)])
        for i, said in enumerate(zip(*by)):
            settles = bool(where["any"])  # one that holds settles an `any`, one that does not settles an `all`
            out[i][rule["id"]] = settles if settles in said else None if None in said else not settles
    return out


def tables() -> dict[str, Any]:
    said = blockflow.tables(KIT)
    return said | {"value": said["value"] | {"ops": []}}
