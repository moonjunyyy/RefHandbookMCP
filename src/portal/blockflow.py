"""Flows of blocks a person puts together: what may be asked, what is found out on the way, and where that leads
(docs/blockflow.md).

A flow is blocks with arrows between them, down which each thing goes one way. What the things are is not known here: a place
of the site that lets people say what is to be done with its things (the photo folders are the first, portal/photorules.py)
says so in a `Kit`, which is tables:

    fields   what can be asked of a thing, and how (`Field`, `Op`); a field with `texts` is compared as all texts are
             (variables.CHECKS), so it needs no code of its own
    own      the variables each thing has from the start (`Own`): the year it is of, the folder it is in
    blocks   what a block can be (`Block`): what is filled in for it (`Param`), what it does (`run`), where its arrows start.
             ASK and MAKE are here, and are everybody's
    types    what a value can be beyond the ones here (TYPES), and how it is read

**Variables** go down with the thing. What a regular expression catches ({1}, {title}) and what MAKE makes ({volume}) is known
to every block below, in any text to be filled in: what a name is to have, a regular expression, a folder, a sum. A condition
can ask about a variable itself (the field VALUE): the same as another, larger, not there.

    read       a flow as kept, from what a page sent, every block whole; FlowError names the block that is not
    walk       things down a flow: what each block made of them, and the way each went
    tried      one block on all that come to it, while it is being written
    tables     all of this in the reader's language, for the page to draw its editor from (web/shared/1/blocks.ts)

`things` is whatever the kit's functions take: it has a length, and `keep(key, make)`, which keeps what was worked out.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol

from . import names, variables
from .i18n import N_, t
from .variables import CHECKS, FORMS

LETTERS = 200  # of a value that is filled in
VALUE = "value"  # the field that asks about a variable
NONE: dict[str, Any] = {"any": False, "of": []}


class FlowError(ValueError):
    """A flow or a condition that cannot be read, in the person's words; `block`: the one it is about."""

    def __init__(self, message: str, block: str = ""):
        super().__init__(message)
        self.block = block


class Things(Protocol):
    def __len__(self) -> int: ...
    def keep(self, key: Any, make: Callable[[], Any]) -> Any: ...


# ── what a kit is made of ─────────────────────────────────────────────────


@dataclass(frozen=True)
class Op:
    """One way to ask. By what it has: `check`, the field's text held to the value (variables.CHECKS); `each`, a value filled in
    for every thing of its own; `test`, one value, without variables, for all the things at once."""
    label: str  # the condition as it reads: {} is where its value stands
    value: str  # the type of its value (TYPES, or the kit's); none: it takes none
    test: Callable[[Any, str], Iterable[Any]] | None = None
    choices: dict[str, str] | None = None  # of a choice: value -> words; None: what the things have (Field.values)
    check: str = ""
    each: Callable[[Any, list[str]], list[bool]] | None = None
    put: Callable[[str, str], str] | None = None  # how a variable goes into the value (variables.filled)


def compare(*which: str) -> dict[str, Op]:
    return {k: Op(CHECKS[k].label, CHECKS[k].takes, check=k, put=CHECKS[k].put) for k in which}


@dataclass(frozen=True)
class Field:
    label: str
    ops: dict[str, Op]
    values: Callable[[Any], Iterable[str]] | None = None
    texts: Callable[[Any], Sequence[str]] | None = None  # of every thing, what is compared


@dataclass(frozen=True)
class Own:
    label: str
    value: Callable[[Any, Sequence[int]], list[str]]  # for these of the things; "": it has none


@dataclass(frozen=True)
class Param:
    """What is filled in for a block. `only`: while another param is one of these, or an arrow leads anywhere (())."""
    label: str
    type: str
    about: str = ""
    choices: dict[str, str] | None = None
    only: dict[str, tuple[str, ...]] = field(default_factory=dict)
    empty: str = ""  # what is said when it is not filled in; "": it may stay so
    plain: Any = ""  # what a new block has
    more: str = ""  # a param with a regular expression: what that catches can be put into this one


Said = dict[str, str]


@dataclass(frozen=True)
class Block:
    label: str
    about: str
    exits: dict[str, str]  # exit -> words, the one that goes on down last; each leads to a block, or ("") to the end
    params: dict[str, Param]
    run: Callable[[dict[str, Any], "Trip", list[int]], Iterable[tuple[str, list[int]]]]  # which of these leave by which exit ("": here)
    shows: Callable[[dict[str, Any], "Trip", list[int]], list[Said | None]] | None = None  # what it says of each while it is being written; None: not that one
    gives: Callable[["Kit", dict[str, Any]], Iterable[str]] = lambda kit, b: ()  # the variables known below it
    quick: str = ""  # the exit all take when only the way to another block is asked, unless another of its exits leads there
    skip: Callable[[dict[str, Any], "Trip", list[int], str], None] | None = None  # and what it is taken to have come to, for those that leave by this exit
    side: str = ""  # the exit drawn to the right
    shape: str = "box"  # box · six (it asks) · round (it settles something)


@dataclass(frozen=True)
class Reading:
    """Where a value stands: the names a place in it may have, and what it is called."""
    kit: "Kit"
    known: frozenset[str]
    label: str = ""
    choices: dict[str, str] | None = None


@dataclass(frozen=True)
class Kit:
    fields: dict[str, Field]
    own: dict[str, Own]
    blocks: dict[str, Block]
    types: dict[str, Callable[[Reading, Any], Any]] = field(default_factory=dict)
    most_blocks: int = 60
    most: int = 20  # conditions in one place
    cased: bool = False  # a condition may say that large and small letters are not the same (`case`)

    def type(self, name: str) -> Callable[[Reading, Any], Any]:
        return self.types.get(name) or TYPES[name]


# ── reading what was filled in ────────────────────────────────────────────


def pattern(v: str) -> re.Pattern[str]:
    """A regular expression as it is read here, to see that it can be and what it catches; it is held to texts in a process
    of its own (portal/names.py)."""
    try:
        return names.compiled(variables.filled(v, lambda name: "x", regex=True) or "")
    except (re.error, OverflowError, RecursionError) as e:
        raise FlowError(t("정규식을 읽을 수 없습니다: {why}", why=e)) from e


def groups(value: str) -> list[str]:
    """The names of what a regular expression's brackets catch: 1, 2 … and those that were given one."""
    p = pattern(value)
    return [*(str(i) for i in range(1, p.groups + 1)), *p.groupindex]


def placed(r: Reading, v: str, regex: bool = False) -> str:
    """A text whose places are variables there are, in a form there is."""
    for p in variables.uses(v, regex):
        if p.name not in r.known:
            raise FlowError(t("{name} (이)라는 변수는 없습니다.", name=f"{{{p.name}}}"))
        if p.form not in FORMS:
            raise FlowError(t("{form} (이)라는 꼴은 없습니다.", form=p.form))
    return v


def _text(r: Reading, v: Any) -> str:
    return placed(r, str(v or "")[:LETTERS])


def _regex(r: Reading, v: Any) -> str:
    out = placed(r, str(v or "")[:LETTERS], regex=True)
    pattern(out)
    return out


def _number(r: Reading, v: Any) -> str:
    out = str(v if v is not None else "").strip()
    if not re.fullmatch(r"\d{1,6}", out):
        raise FlowError(t("{field}: 수를 적으세요.", field=r.label))
    return out


def _date(r: Reading, v: Any) -> str:
    out = str(v or "").strip()
    try:
        date.fromisoformat(out)
    except ValueError as e:
        raise FlowError(t("날짜를 읽을 수 없습니다: {value}", value=v)) from e
    return out


def _choice(r: Reading, v: Any) -> str:
    out = str(v if v is not None else "").strip()[:LETTERS]
    if r.choices is not None and out not in r.choices:
        raise FlowError(t("{field}: 고를 수 없는 값입니다.", field=r.label))
    return out


def _named(r: Reading, v: Any) -> str:
    out = str(v or "").strip()[:40]
    if out and not re.fullmatch(variables.NAME, out):
        raise FlowError(t("변수의 이름은 글자로 시작하고, 글자와 숫자와 _ 만 씁니다."))
    return out


def _sum(r: Reading, v: Any) -> str:
    out = placed(r, str(v or "")[:LETTERS].strip())
    if out and not variables.sums(out):
        raise FlowError(t("셈을 읽을 수 없습니다. 수와 변수, + - * / // % 와 괄호를 씁니다."))
    return out


def conditions(kit: Kit, d: Any, known: Iterable[str] = ()) -> dict[str, Any]:
    """Conditions as kept, from what a page sent: only what the tables know. `known`: the variables there are beside each
    thing's own; what a regular expression among these catches is one too."""
    sent = [c for c in (d.get("of") if isinstance(d, dict) else None) or []]
    r = Reading(kit, frozenset({*kit.own, *known, *_caught(kit, {"of": sent})}))
    of = []
    for c in sent:
        f = _field(kit, c)
        op = f.ops.get(str(c.get("op"))) if f else None
        if not f or not op:
            raise FlowError(t("모르는 조건입니다."))
        one = {"field": c["field"], "op": c["op"]}
        name = t(f.label)
        if c["field"] == VALUE:
            one["what"] = name = str(c.get("what") or "")
            if name not in r.known:
                raise FlowError(t("{name} (이)라는 변수는 없습니다.", name=f"{{{name}}}"))
        v = c.get("value")
        if op.value == "text":
            v = str(v or "").lstrip()  # a space at its end is meant
        v = "" if op.value == "none" else kit.type(op.value)(Reading(kit, r.known, name, op.choices), v)
        if v == "" and op.value in ("text", "regex", "choice"):
            raise FlowError(t("{field}: 값을 적으세요.", field=name))
        of.append(one | {"value": v} | ({"case": True} if kit.cased and c.get("case") is True and _cased(op) else {}))
    if len(of) > kit.most:
        raise FlowError(t("조건은 {n}개까지입니다.", n=kit.most))
    return {"any": bool(d.get("any")) if isinstance(d, dict) else False, "of": of}


def _cased(op: Op) -> bool:
    return bool(op.check) and CHECKS[op.check].cased


TYPES: dict[str, Callable[[Reading, Any], Any]] = {
    "text": _text, "regex": _regex, "number": _number, "date": _date, "choice": _choice, "name": _named, "sum": _sum,
    "where": lambda r, v: conditions(r.kit, v or {}, r.known)}


ABOUT_VALUE = Field(N_("변수"), compare("same", "not", "has", "hasnt", "starts", "ends", "re", "more", "least", "most", "less", "some", "none"))


def _field(kit: Kit, c: Any) -> Field | None:
    if not isinstance(c, dict):
        return None
    return ABOUT_VALUE if c.get("field") == VALUE else kit.fields.get(str(c.get("field")))


def regex(kit: Kit, c: Any) -> bool:
    """Whether a condition's value is a regular expression."""
    f = _field(kit, c)
    op = f.ops.get(str(c.get("op"))) if f else None
    return op is not None and op.value == "regex"


def _caught(kit: Kit, where: Any) -> list[str]:
    """What the regular expressions of some conditions catch; one that cannot be read catches nothing yet."""
    out: list[str] = []
    for c in (where.get("of") if isinstance(where, dict) else None) or []:
        if regex(kit, c):
            out += _groups(c.get("value"))
    return out


def _groups(v: Any) -> list[str]:
    try:
        return groups(str(v or "")[:LETTERS])
    except FlowError:
        return []


# ── what is known of a thing on its way ───────────────────────────────────


class Known:
    """The variables of some things: what was caught or made on the way of each (`got`), else what each has of its own."""

    def __init__(self, kit: Kit, things: Any, rows: Sequence[int], got: list[Said] | None = None):
        self.kit, self.things, self.rows = kit, things, rows
        self.got: list[Said] = [{} for _ in rows] if got is None else got
        self._own: dict[str, list[str]] = {}

    def get(self, i: int, name: str) -> str:
        if name in self.got[i]:
            return self.got[i][name]
        if name not in self.kit.own:
            return ""
        if name not in self._own:
            self._own[name] = self.kit.own[name].value(self.things, self.rows)
        return self._own[name][i]

    def all(self, i: int) -> Said:
        return {k: v for k in [*self.kit.own, *self.got[i]] if (v := self.get(i, k))}

    def filled(self, i: int, text: str, regex: bool = False, put: Callable[[str, str], str] | None = None) -> str | None:
        return variables.filled(text, lambda name: self.get(i, name), regex, put)

    def part(self, some: Sequence[int]) -> Known:
        """Of these alone; what is caught for them here is not known there."""
        return Known(self.kit, self.things, [int(self.rows[i]) for i in some], [dict(self.got[i]) for i in some])


# ── asking ────────────────────────────────────────────────────────────────


def found(pairs: list[tuple[str, str]], every: bool = False, case: bool = False) -> list[list[names.Match]]:
    try:
        return names.matches(pairs, every, case)
    except TimeoutError as e:
        raise FlowError(t("이 정규식은 너무 오래 걸립니다: {value}", value=e)) from e


def _compared(check: str, texts: Sequence[str], values: Sequence[str | None], case: bool = False) -> tuple[list[bool], list[Said]]:
    """Each text held to its own value; None: it has none, and nothing holds to that."""
    n = range(len(texts))
    if check == "re":
        at = [i for i in n if values[i] and texts[i]]
        out: list[bool] = [False] * len(texts)
        got: list[Said] = [{}] * len(texts)
        for i, m in zip(at, found([(variables.seen(values[i] or ""), variables.seen(texts[i]).strip()) for i in at], case=case)):
            if m:
                out[i], got[i] = True, m[0][2]
        return out, got
    by: dict[str, list[int]] = {}
    for i in n:
        if (v := values[i]) is not None and texts[i]:
            by.setdefault(v, []).append(i)
    ok = [False] * len(texts)
    for v, some in by.items():
        for i, x in zip(some, variables.checked(check, [texts[i] for i in some], v, case)):
            ok[i] = x
    return ok, [{}] * len(texts)


def _one(kit: Kit, c: dict[str, str], known: Known, some: list[int]) -> tuple[list[bool], list[Said]]:
    """One condition, of some of the things."""
    things, about = known.things, c["field"] == VALUE
    f = ABOUT_VALUE if about else kit.fields[c["field"]]
    op = f.ops[c["op"]]
    is_regex, case = op.value == "regex", bool(c.get("case"))
    rows = [int(known.rows[i]) for i in some]
    if op.check in ("some", "none"):
        return [bool(known.get(i, c["what"])) == (op.check == "some") for i in some], [{}] * len(some)
    if op.each:
        values = [known.filled(i, c["value"], put=op.put) for i in some]
        held = iter(op.each(things, [v for v in values if v is not None]))
        return [v is not None and bool(next(held)) for v in values], [{}] * len(some)
    if op.check and (about or variables.uses(c["value"], is_regex)):
        texts = [known.get(i, c["what"]) for i in some] if about else [f.texts(things)[r] for r in rows]  # type: ignore[misc]
        return _compared(op.check, texts, [known.filled(i, c["value"], is_regex, op.put) for i in some], case)

    def whole() -> tuple[list[bool], list[Said]]:
        """Of all the things at once: it is asked again and again while a flow is written."""
        if not len(things):
            return [], []
        if op.check:
            return _compared(op.check, f.texts(things), [variables.filled(c["value"], str, is_regex)] * len(things), case)  # type: ignore[misc]
        return [bool(x) for x in op.test(things, c["value"])], [{}] * len(things)  # type: ignore[misc]
    ok, got = things.keep(("holds", c["field"], c["op"], c["value"], case), whole)
    return [ok[r] for r in rows], [got[r] for r in rows]


def holds(kit: Kit, where: dict[str, Any] | None, known: Known) -> tuple[list[bool], list[Said]]:
    """Which of the things hold to the conditions ({any: false, of: [{field, op, value}]}; to none asked, all do), and what the
    regular expressions in them caught. They are asked in their order, so one may go by what an earlier one caught."""
    of = (where or NONE)["of"]
    n = len(known.rows)
    if not of:
        return [True] * n, [{}] * n
    either = bool((where or NONE).get("any"))
    ok, got = [not either] * n, [{} for _ in range(n)]
    seen = known.part(range(n)) if any(c["field"] == VALUE or variables.uses(c["value"], regex(kit, c)) for c in of) else known
    for c in of:
        some = list(range(n)) if either else [i for i in range(n) if ok[i]]
        for i, x, caught in zip(some, *_one(kit, c, seen, some)):
            ok[i] = x or (either and ok[i])
            if x and caught:
                got[i] |= caught
                if seen is not known:
                    seen.got[i] |= caught
    return ok, [g if x else {} for x, g in zip(ok, got)]


# ── the blocks that are everybody's ───────────────────────────────────────


def _asks(b: dict[str, Any], trip: Trip, some: list[int]) -> list[Said | None]:
    ok, got = holds(trip.kit, b["if"], trip.known.part(some))
    return [g if x else None for x, g in zip(ok, got)]


def _ask(b: dict[str, Any], trip: Trip, some: list[int]) -> list[tuple[str, list[int]]]:
    said = _asks(b, trip, some)
    for j, x in zip(some, said):
        if x:
            trip.known.got[j] |= x
    return [("yes", [j for j, x in zip(some, said) if x is not None]), ("no", [j for j, x in zip(some, said) if x is None])]


ASK = Block(N_("조건으로 나누기"), N_("하나하나 조건을 묻고, 맞으면 한쪽으로, 아니면 다른 쪽으로 보냅니다. 정규식의 괄호가 잡은 것은 그 아래 블록들에서 변수로 쓸 수 있습니다."),
            {"yes": N_("맞으면"), "no": N_("아니면")}, {"if": Param(N_("조건"), "where", empty=N_("조건을 하나는 적으세요."), plain=NONE)},
            _ask, _asks, lambda kit, b: _caught(kit, b.get("if")), side="yes", shape="six")


def _makes(b: dict[str, Any], trip: Trip, some: list[int]) -> list[Said | None]:
    known, how = trip.known, b["how"]
    if how == "sum":
        out = [variables.summed(b["sum"], lambda name, j=j: known.get(j, name)) for j in some]  # type: ignore[misc]
        return [{b["name"]: v} if v else None for v in out]
    texts = [known.filled(j, b["text"]) for j in some]
    if how == "text":
        return [{b["name"]: v} if v else None for v in texts]
    asked = [(k, known.filled(j, b["find"], regex=True), variables.composed(texts[k] or "")) for k, j in enumerate(some)]
    asked = [x for x in asked if x[1] and x[2]]
    said: list[Said | None] = [None] * len(some)
    catches = _groups(b["find"])
    for (k, _, text), m in zip(asked, found([(p or "", text) for _, p, text in asked], every=how == "replace")):
        if how == "match":
            if m:
                a, z, got = m[0]
                said[k] = {n: v for n, v in got.items() if not n.isdigit()} | {b["name"]: next((got[n] for n in catches if n in got), text[a:z])}
            continue
        parts, end = [], 0
        for a, z, got in m:
            new = _put(b["with"], got, catches, known, some[k])
            if new is None:
                break
            parts += [text[end:a], new]
            end = z
        else:
            if v := "".join([*parts, text[end:]]).strip():
                said[k] = {n: x for n, x in (m[0][2] if m else {}).items() if not n.isdigit()} | {b["name"]: v[:variables.LONG]}
    return said


def _put(text: str, got: Said, catches: list[str], known: Known, j: int) -> str | None:
    """What stands in place of one match: what the match caught, though it be nothing, and the variables."""
    out = ""
    for p in variables.pieces(text):
        if isinstance(p, str):
            out += p
        elif p.name in catches:
            out += variables.shaped(got.get(p.name, ""), p.form)
        elif v := variables.shaped(known.get(j, p.name), p.form):
            out += v
        else:
            return None
    return out


def _make(b: dict[str, Any], trip: Trip, some: list[int]) -> list[tuple[str, list[int]]]:
    for j, x in zip(some, _makes(b, trip, some)):
        trip.known.got[j] |= {b["name"]: ""} | (x or {})  # what cannot be made is nothing, not what had that name before
    return [("then", some)]


HOW = {"text": N_("글을 이어 붙이기"), "match": N_("글에서 찾아내기"), "replace": N_("글에서 바꾸기"), "sum": N_("셈하기")}
MAKE = Block(N_("변수 만들기"), N_("앞에서 나온 변수로 새 변수를 만듭니다. 아래 블록들의 어느 칸에나 넣을 수 있고, 조건으로 견줄 수 있습니다."),
             {"then": N_("다음")}, {
                 "name": Param(N_("변수의 이름"), "name", empty=N_("변수의 이름을 적으세요.")),
                 "how": Param(N_("만드는 법"), "choice", choices=HOW, plain="text"),
                 "text": Param(N_("글"), "text", only={"how": ("text", "match", "replace")}, empty=N_("글을 적으세요.")),
                 "find": Param(N_("찾을 것 (정규식)"), "regex", N_("괄호가 있으면 첫 괄호가 잡은 것을, 없으면 맞은 데 전부를 씁니다."), only={"how": ("match", "replace")}, empty=N_("찾을 정규식을 적으세요.")),
                 "with": Param(N_("바꿀 말"), "text", N_("비워 두면 찾은 것을 지웁니다."), only={"how": ("replace",)}, more="find"),
                 "sum": Param(N_("셈"), "sum", N_("수와 변수, + - * / // % 와 괄호를 씁니다. // 는 나눈 몫, % 는 나머지입니다."), only={"how": ("sum",)}, empty=N_("셈을 적으세요."))},
             _make, _makes, lambda kit, b: [str(b.get("name") or ""), *(n for n in (_groups(b.get("find")) if b.get("how") in ("match", "replace") else ()) if not n.isdigit())])


# ── a flow ────────────────────────────────────────────────────────────────


def applies(b: dict[str, Any], p: Param) -> bool:
    return all(str(b.get(k) or "") in may if may else bool(b.get(k)) for k, may in p.only.items())


def read(kit: Kit, d: Any, only: set[str] | None = None) -> dict[str, Any]:
    """A flow as kept, from what a page sent: every block whole. `only`: these alone, and no arrow to the others."""
    blocks = d.get("blocks") if isinstance(d, dict) else None
    if not isinstance(blocks, list) or not all(isinstance(b, dict) and b.get("kind") in kit.blocks and re.fullmatch(r"[a-z0-9]{1,12}", str(b.get("id"))) for b in blocks):
        raise FlowError(t("순서도를 읽을 수 없습니다."))
    if len(blocks) > kit.most_blocks:
        raise FlowError(t("블록은 {n}개까지입니다.", n=kit.most_blocks))
    if any("at" in b and not (isinstance(b["at"], list) and len(b["at"]) == 2 and all(type(n) is int and 0 <= n < 200 for n in b["at"])) for b in blocks):
        raise FlowError(t("순서도를 읽을 수 없습니다."))
    ids = {b["id"] for b in blocks}
    if len(ids) != len(blocks) or any(b.get(e) and b[e] not in ids for b in blocks for e in kit.blocks[b["kind"]].exits) or (d.get("start") and d["start"] not in ids):
        raise FlowError(t("순서도를 읽을 수 없습니다."))
    known = frozenset({*kit.own, *(x for b in blocks for x in kit.blocks[b["kind"]].gives(kit, b) if x)})
    out = []
    for b in blocks:
        if only is not None and b["id"] not in only:
            continue
        kind = kit.blocks[b["kind"]]
        one: dict[str, Any] = {"id": b["id"], "kind": b["kind"]}
        for name, p in kind.params.items():
            if not applies(b | one, p):
                one[name] = p.plain
                continue
            more = _groups(b.get(p.more)) if p.more else ()
            try:
                one[name] = kit.type(p.type)(Reading(kit, known | set(more), t(p.label), p.choices), b.get(name) if b.get(name) is not None else p.plain)
            except FlowError as e:
                raise FlowError(str(e), b["id"]) from e
            if p.empty and (not one[name] or (p.type == "where" and not one[name]["of"])):
                raise FlowError(t(p.empty), b["id"])
        out.append(one | {e: str(b.get(e) or "") if only is None or b.get(e) in only else "" for e in kind.exits} | ({"at": b["at"]} if "at" in b else {}))
    start = str(d.get("start") or "")
    made = {"start": start if only is None or start in only else "", "blocks": out}
    ordered(kit, made)
    return made


def unlaid(p: dict[str, Any]) -> dict[str, Any]:
    """A flow without where its blocks stand (`at`: column and row, where the person laid them out): what it says."""
    return p | {"blocks": [{k: v for k, v in b.items() if k != "at"} for b in p.get("blocks", ())]}


def ordered(kit: Kit, p: dict[str, Any]) -> list[dict[str, Any]]:
    """The blocks a thing can come to, each after all that lead to it. An arrow that leads back is refused: it goes one way."""
    by = {b["id"]: b for b in p["blocks"]}
    out: list[dict[str, Any]] = []
    done: dict[str, bool] = {}  # block -> whether all that follows it was seen to; False: we are below it

    def down(i: str) -> None:
        if not i or done.get(i):
            return
        if i in done:
            raise FlowError(t("화살표가 왔던 블록으로 돌아갑니다. 한 방향으로만 지나갑니다."), i)
        done[i] = False
        for e in kit.blocks[by[i]["kind"]].exits:
            down(by[i][e])
        done[i] = True
        out.append(by[i])
    for b in [p["start"], *by]:  # what nothing leads to must be no ring either: it may be joined later
        down(b)
    out.reverse()
    reach = {p["start"]}
    for b in out:
        if b["id"] in reach:
            reach |= {b[e] for e in kit.blocks[b["kind"]].exits}
    return [b for b in out if b["id"] in reach]


@dataclass
class Trip:
    """Some things on their way down a flow: what is known of each, and its way ([block, exit], the last with "" where it stayed).
    `mine`: whatever the kit's own blocks keep."""
    kit: Kit
    things: Any
    rows: Sequence[int]
    known: Known
    ways: list[list[list[str]]]
    mine: Any = None


def walk(kit: Kit, p: dict[str, Any], things: Any, rows: Sequence[int], mine: Any = None, until: str = "") -> tuple[Trip, list[int]]:
    """Sends things down the flow. `until`: no further than this block, by the quick way: also those that came to it."""
    trip = Trip(kit, things, rows, Known(kit, things, rows), [[] for _ in rows], mine)
    at: dict[str, list[int]] = {p["start"]: list(range(len(rows)))}
    there = {until} if until else set()  # the blocks that lead to it
    while more := {b["id"] for b in p["blocks"] if any(b[e] in there for e in kit.blocks[b["kind"]].exits)} - there:
        there |= more
    for b in ordered(kit, p):
        some = sorted(at.get(b["id"], ()))
        if b["id"] == until:
            return trip, some
        if not some:
            continue
        kind = kit.blocks[b["kind"]]
        way = next((e for e in kind.exits if b[e] in there), kind.quick) if until and kind.quick else ""
        if way and kind.skip:
            kind.skip(b, trip, some, way)
        for exit_, those in [(way, some)] if way else kind.run(b, trip, some):
            for j in those:
                trip.ways[j].append([b["id"], exit_])
            if exit_:
                at.setdefault(b[exit_], []).extend(those)
    return trip, []


def tried(kit: Kit, d: Any, id_: str, things: Any) -> tuple[Trip, list[int], list[Said | None]]:
    """One block of a flow that is being written, on all that come to it: the ways to it alone are read, so it does not matter
    what else is not filled in yet. What it says of each (Block.shows), None for the ones it does not hold for."""
    blocks = [b for b in (d.get("blocks") if isinstance(d, dict) else None) or [] if isinstance(b, dict) and b.get("kind") in kit.blocks]
    if id_ not in {b.get("id") for b in blocks}:
        raise FlowError(t("순서도를 읽을 수 없습니다."))
    to = {id_}
    while more := {str(b.get("id")) for b in blocks if any(b.get(e) in to for e in kit.blocks[b["kind"]].exits)} - to:
        to |= more
    p = read(kit, d, to)
    if id_ not in {b["id"] for b in ordered(kit, p)}:  # nothing leads to it from the start yet: from where its own ways begin
        led = {b[e] for b in p["blocks"] for e in kit.blocks[b["kind"]].exits}
        p["start"] = next((b["id"] for b in p["blocks"] if b["id"] not in led), id_)
    trip, some = walk(kit, p, things, range(len(things)), until=id_)
    b = next(b for b in p["blocks"] if b["id"] == id_)
    shows = kit.blocks[b["kind"]].shows
    return trip, some, shows(b, trip, some) if shows else [{}] * len(some)


EDGES = {"starts": "has", "ends": "has"}


def nearly(kit: Kit, d: Any, id_: str, things: Any, said: list[Said | None], case: bool = False) -> tuple[int, str]:
    """Of those a block that asks does not hold for (`tried`), the ones it would hold for if what a text is to start or end with
    might stand anywhere in it — `case`: if large and small letters were the same: how many, and the first of those texts. It
    tells why a condition that looks right catches nothing."""
    where = next(b for b in d["blocks"] if b.get("id") == id_).get("if")
    edge = next((c for c in (where or NONE)["of"] if isinstance(c, dict) and (c.get("case") is True if case else c.get("op") in EDGES)), None)
    if not edge:
        return 0, ""
    loose = where | {"of": [{k: v for k, v in c.items() if k != "case"} if case else c | {"op": EDGES.get(c["op"], c["op"])} for c in where["of"]]}
    trip, come, now = tried(kit, d | {"blocks": [b | {"if": loose} if b.get("id") == id_ else b for b in d["blocks"]]}, id_, things)
    near = [(i, x) for i, was, x in zip(come, said, now) if was is None and x is not None]
    if not near:
        return 0, ""
    i, caught = near[0]
    return len(near), (caught.get(edge["what"]) or trip.known.get(i, edge["what"])) if edge["field"] == VALUE else kit.fields[edge["field"]].texts(things)[i]  # type: ignore[misc]


# ── for the page ──────────────────────────────────────────────────────────


def _pairs(words: dict[str, str]) -> list[list[str]]:
    return [[k, t(w)] for k, w in words.items()]


def tables(kit: Kit, things: Any = None) -> dict[str, Any]:
    """The kit in the reader's language; with things, what they have for a choice that is theirs, the most frequent first."""
    def values(f: Field) -> list[list[str]]:
        n = Counter(v for v in (f.values(things) if things is not None and f.values else ()) if v)
        return [[v, v] for v, _ in sorted(n.items(), key=lambda x: (-x[1], x[0]))[:60]]

    def ops(f: Field) -> list[dict[str, Any]]:
        return [{"id": k, "label": t(o.label), "value": o.value, "choices": _pairs(o.choices) if o.choices else values(f) if o.value == "choice" else []} | ({"cased": True} if kit.cased and _cased(o) else {}) for k, o in f.ops.items()]
    return {
        "fields": [{"id": k, "label": t(f.label), "ops": ops(f)} for k, f in kit.fields.items()],
        "value": {"id": VALUE, "label": t(ABOUT_VALUE.label), "ops": ops(ABOUT_VALUE)},
        "own": [[k, t(o.label)] for k, o in kit.own.items()],
        "forms": [[k, t(words)] for k, (words, _) in FORMS.items()],
        "blocks": [{"id": k, "label": t(b.label), "about": t(b.about), "exits": _pairs(b.exits), "side": b.side, "shape": b.shape, "tried": b.shows is not None,
                    "params": [{"id": n, "label": t(p.label), "type": p.type, "about": p.about and t(p.about), "choices": _pairs(p.choices or {}), "only": {x: list(may) for x, may in p.only.items()},
                                "empty": p.empty and t(p.empty), "plain": p.plain, "more": p.more} for n, p in b.params.items()]} for k, b in kit.blocks.items()],
    }
