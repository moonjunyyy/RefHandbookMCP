"""Flows of blocks (portal/blockflow.py) and the variables in their texts (portal/variables.py), on things that are no photos:
letters that are put into boxes. What a place of the site says of its things is the table below, and that is all it says."""
import json
from dataclasses import replace

import pytest

from portal import blockflow, names, variables
from portal.blockflow import ASK, MAKE, Block, Field, FlowError, Kit, Known, Op, Own, Param, compare


class Letters(list):
    """(subject, from, pages) of each."""

    def __init__(self, *rows):
        super().__init__(rows)
        self.kept = {}
        self.made = 0

    def keep(self, key, make):
        if key not in self.kept:
            self.made += 1
            self.kept[key] = make()
        return self.kept[key]


def _box(b, trip, some):
    for j in some:
        trip.mine[j] = trip.known.filled(j, b["box"])
    return [("then", some)]


KIT = Kit({"subject": Field("제목", compare("has", "hasnt", "starts", "ends", "like", "re"), texts=lambda s: [x[0] for x in s]),
           "pages": Field("쪽수", {"least": Op("{} 이상", "number", lambda s, v: [x[2] >= int(v) for x in s])}),
           "from": Field("보낸 이", {"is": Op("{} 에게서", "choice", lambda s, v: [x[1] == v for x in s])}, values=lambda s: [x[1] for x in s])},
          {"from": Own("보낸 이", lambda s, rows: [s[r][1] for r in rows]), "pages": Own("쪽수", lambda s, rows: [str(s[r][2]) for r in rows])},
          {"ask": ASK, "make": MAKE, "box": Block("함에 넣기", "", {"then": "다음"}, {"box": Param("함", "text", empty="함을 적으세요.")}, _box, lambda b, trip, some: [{"": v} if (v := trip.known.filled(j, b["box"])) else None for j in some], quick="then")})
MAIL = Letters(("[Vol.02] 봄호 원고", "하나", 12), ("[Vol.10] 여름호 원고", "둘", 3), ("Re: 봄호 원고", "하나", 1), ("영수증 No 0042", "가게", 1), ("하나 드림", "하나", 2))


def ask(id_, *of, yes="", no="", either=False):
    keys = ("field", "op", "value", "what")
    return {"id": id_, "kind": "ask", "if": {"any": either, "of": [dict(zip(keys, c)) for c in of]}, "yes": yes, "no": no}


def make(id_, name, how, then="", **what):
    return {"id": id_, "kind": "make", "name": name, "how": how, "then": then} | {k.rstrip("_"): v for k, v in what.items()}


def box(id_, to, then=""):
    return {"id": id_, "kind": "box", "box": to, "then": then}


def sent(*blocks, start="", things=MAIL):
    p = blockflow.read(KIT, {"start": start or blocks[0]["id"], "blocks": list(blocks)})
    assert blockflow.read(KIT, json.loads(json.dumps(p))) == p  # as it is kept, it is read
    trip, _ = blockflow.walk(KIT, p, things, range(len(things)), [None] * len(things))
    return trip


VOL = ("subject", "re", r"^\[Vol\.(\d+)\] (?P<title>\S+)")


def test_a_text_has_places_that_are_filled_and_braces_that_are_letters():
    of = {"title": "긴 항해", "3": "002", "none": ""}.get
    fill = lambda text, **k: variables.filled(text, lambda n: of(n) or "", **k)  # noqa: E731
    assert fill("만화/{title}/{3}권") == "만화/긴 항해/002권" and fill("{3:n}, {3:2}, {title:a}, {title:c}") == "2, 02, 긴, ㄱ"
    assert fill("{none}") is None and fill("a{other}") is None  # half a name is none
    assert fill("{ a } {{title}} {} }{") == "{ a } {title} {} }{"
    # in a regular expression numbers in braces count, and what is put in stands for itself
    assert fill(r"^{title}_{$3}\d{4}\{title\}", regex=True) == r"^(?:긴\ 항해)_(?:002)\d{4}\{title\}"
    assert variables.filled("{a}", lambda n: "x.*", regex=True) == r"(?:x\.\*)"
    for text, regex in (("a{b}c", False), ("{{x}}", False), ("}{", False), (r"\d{4}{b}{", True)):  # letters like any other, and back
        out = variables.plainly(text, regex)
        assert not variables.uses(out, regex) and (regex or variables.literal(out) == text)
    assert variables.literal("{title}") is None and variables.shaped("9권", "2") == "9권"


def test_how_two_texts_compare():
    ok = lambda check, a, b: variables.checked(check, [a], b)[0]  # noqa: E731
    assert ok("same", "002", "2") and ok("same", "Tom ", "tom") and ok("same", "\u1112\u1161\u11ab", "한") and not ok("same", "2권", "2")
    assert ok("more", "10", "9") and ok("more", "10권", "9권") and ok("less", "2024-5-1", "2024-05-12") and ok("least", "3", "3.0") and not ok("more", "가", "나")
    assert ok("like", "IMG_1.jpg", "img_*") and ok("like", "a[1].jpg", variables.globbed("a[1]")) and not ok("like", "a1.jpg", variables.globbed("a[1]"))
    assert ok("hasnt", "abc", "d") and ok("ends", "scan.JPG", ".jpg")


@pytest.mark.parametrize("unseen", [" ", "\u00a0", "\u200b", "\u200e", "\ufeff", "\u202a", " \u200e "])
def test_what_nobody_can_see_in_a_name_changes_no_answer(unseen):
    name = f"{unseen}영수증 1{unseen}"
    for check, value in (("starts", "영수증"), ("ends", "1"), ("same", "영수증 1"), ("like", "영수증*"), ("has", "영수증 1"), ("starts", "영수증 1")):
        assert variables.checked(check, [name], value) == [True], check
    assert blockflow._compared("re", [name], [r"^영수증 (\d)$"]) == ([True], [{"1": "1"}])
    assert variables.checked("has", ["Shot 3.21\u202fPM.png", "영수증  1.jpg"], "3.21 PM") == [True, False] and variables.checked("has", ["영수증  1.jpg"], "영수증 1") == [True]
    assert variables.checked("starts", ["[스캔] 영수증"], "영수증") == [False]


def test_what_is_there_but_elsewhere_is_told():
    f = lambda *of, **k: {"start": "a", "blocks": [ask("a", *of, **k), box("b", "")]}  # noqa: E731

    def near(flow, id_="a"):
        return blockflow.nearly(KIT, flow, id_, MAIL, blockflow.tried(KIT, flow, id_, MAIL)[2])
    assert near(f(("subject", "starts", "봄호"))) == (2, "[Vol.02] 봄호 원고") and near(f(("subject", "ends", "원고"))) == (0, "")
    assert near(f(("subject", "starts", "Re:"))) == near(f(("subject", "has", "봄호"))) == near(f(("subject", "starts", "없는 말"))) == (0, "")
    assert near(f(("subject", "re", r"^\[(?P<머리>[^\]]+)"), ("value", "starts", "02", "머리"))) == (1, "Vol.02")


def test_a_sum_is_a_sum_and_nothing_else():
    go = lambda text, **k: variables.summed(text, lambda n: k.get(n, ""))  # noqa: E731
    assert go("({v} - 1) // 10 * 10 + 1", v="0027") == "21" and go("{v} / 4", v="10") == "2.5" and go("-{v} % 7", v="3") == "4" and go("{v}", v="1.50") == "1.5"
    assert go("{v} / 0", v="1") is None and go("{v} + 1", v="둘") is None and go("{w}") is None
    assert variables.sums("{v} * 2") and not any(variables.sums(x) for x in ("{v} **2", "abs(1)", "{v} +", "", "1 if 1 else 2", "__import__", "2, 3", "(" * 300))


def test_what_is_caught_above_goes_into_every_text_below_and_is_compared():
    trip = sent(ask("q", VOL, yes="n", no="r"), make("n", "decade", "sum", "v", sum="({1} - 1) // 10 * 10 + 1"), ask("v", ("value", "more", "5", "1"), yes="late", no="early"),
                box("late", "{title}/{decade:2}부터"), box("early", "{title}/{1:n}권"),
                ask("r", ("subject", "has", "{from}"), yes="own", no="rest"), box("own", "{from} 본인"), box("rest", "나머지"))
    assert trip.mine == ["봄호/2권", "여름호/01부터", "나머지", "나머지", "하나 본인"]
    assert trip.ways[1] == [["q", "yes"], ["n", "then"], ["v", "yes"], ["late", "then"]] and trip.known.all(1) == {"from": "둘", "pages": "3", "1": "10", "2": "여름호", "title": "여름호", "decade": "1"}
    # in the same block, one condition after another; and in every kind of text there is
    one = lambda *of, **k: [i for i, x in enumerate(blockflow.holds(KIT, blockflow.conditions(KIT, {"of": [dict(zip(("field", "op", "value", "what"), c)) for c in of], **k}), Known(KIT, MAIL, range(5)))[0]) if x]  # noqa: E731
    assert one(VOL, ("value", "same", "02", "1")) == [0] and one(VOL, ("subject", "ends", "{title} 원고")) == [0, 1]
    assert one(VOL, ("subject", "re", r"{title} 원고$")) == [0, 1] and one(VOL, ("subject", "re", r"{$1}{2}")) == [] and one(VOL, ("subject", "like", "*{title}*")) == [0, 1]
    assert one(("subject", "starts", "{from}")) == [4] and one(("value", "same", "{pages}", "pages")) == [0, 1, 2, 3, 4] and one(("value", "more", "2", "pages")) == [0, 1]
    # what is not known holds to nothing, but that it is not there
    assert one(VOL, ("value", "not", "봄호", "title"), any=True) == [0, 1] and one(("value", "none", "", "from")) == [] and one(VOL, ("value", "some", "", "title")) == [0, 1]
    maybe = ("subject", "re", r"No (\d+)|원고")
    assert one(maybe, ("value", "none", "", "1")) == [0, 1, 2] and one(maybe, ("value", "not", "x", "1")) == [3]


def test_a_variable_is_made_in_each_of_the_ways():
    made = lambda how, **k: [x and x.get("v") for x in blockflow.tried(KIT, {"start": "m", "blocks": [make("m", "v", how, **k)]}, "m", MAIL)[2]]  # noqa: E731
    assert made("text", text="{from}: {pages}") == ["하나: 12", "둘: 3", "하나: 1", "가게: 1", "하나: 2"]
    assert made("match", text="{pages}", find=r"\d") == ["1", "3", "1", "1", "2"] and made("match", text="{pages}", find=r"\d(\d)") == ["2", None, None, None, None]
    assert made("match", text="{from} {pages}", find=r"^{from} (\d+)") == ["12", "3", "1", "1", "2"]
    assert made("replace", text="{from}_{pages}", find=r"(.)_(\d)?", with_="{1}-{2:2}") == ["하나-012", "둘-03", "하나-01", "가게-01", "하나-02"]
    assert made("replace", text="{from}", find="하", with_="") == ["나", "둘", "나", "가게", "나"] and made("replace", text="{from}", find="하나", with_="") == [None, "둘", None, "가게", None]
    # what a name of the pattern catches is known too, and what cannot be made is nothing, not what had that name before
    trip = sent(make("a", "v", "text", "b", text="x"), make("b", "v", "match", "c", text="{pages}", find=r"(?P<ten>\d)(\d)"), box("c", "{v}{ten}"))
    assert trip.mine == ["11", None, None, None, None]


def test_a_block_is_tried_while_the_rest_is_still_being_written():
    flow = {"start": "q", "blocks": [ask("q", VOL, yes="m", no="x"), make("m", "v", "sum", "b", sum="{1} * 2"), box("b", "{v}"), box("x", ""), {"id": "far", "kind": "ask", "if": {}}]}
    trip, come, said = blockflow.tried(KIT, flow, "b", MAIL)
    assert (come, said) == ([0, 1], [{"": "4"}, {"": "20"}]) and trip.known.all(1)["v"] == "20"
    assert blockflow.tried(KIT, flow, "q", MAIL)[1:] == ([0, 1, 2, 3, 4], [{"1": "02", "2": "봄호", "title": "봄호"}, {"1": "10", "2": "여름호", "title": "여름호"}, None, None, None])
    with pytest.raises(FlowError) as e:
        blockflow.tried(KIT, flow, "x", MAIL)
    assert e.value.block == "x"
    flow["blocks"][0]["no"] = ""  # nothing leads to it now: it is asked from where its own ways begin
    flow["start"] = ""
    assert blockflow.tried(KIT, flow, "b", MAIL)[1] == [0, 1]


def test_what_cannot_be_is_refused_in_words_and_says_which_block():
    for wrong, block in (([ask("a", ("subject", "has", "{who}"))], "a"), ([ask("a", ("subject", "re", "{title}("))], "a"), ([ask("a", ("value", "same", "1", "who"))], "a"), ([box("a", "{from:zz}")], "a"),
                         ([make("a", "1x", "text", text="x")], "a"), ([make("a", "", "text", text="x")], "a"), ([make("a", "v", "sum", sum="{from} ** 2")], "a"), ([make("a", "v", "guess", text="x")], "a"),
                         ([make("a", "v", "match", text="{from}")], "a"), ([ask("a", ("subject", "is", "x"))], "a"), ([ask("a", ("pages", "least", "x"))], "a"), ([box("a", "x", "b")], "")):
        with pytest.raises(FlowError) as e:
            blockflow.read(KIT, {"start": "a", "blocks": wrong})
        assert e.value.block == block and str(e.value), wrong
    # what a param of another choice held is not kept
    assert blockflow.read(KIT, {"start": "m", "blocks": [make("m", "v", "text", text="x", find="(", sum="?")]})["blocks"][0] == make("m", "v", "text", text="x", find="", with_="", sum="")


def test_where_the_blocks_were_put_is_kept_and_says_nothing():
    f = {"start": "a", "blocks": [ask("a", ("subject", "has", "봄"), yes="b"), box("b", "봄")]}
    laid = f | {"blocks": [b | {"at": at} for b, at in zip(f["blocks"], ([0, 1], [3, 0]))]}
    kept = blockflow.read(KIT, laid)
    assert [b["at"] for b in kept["blocks"]] == [[0, 1], [3, 0]] and blockflow.read(KIT, kept) == kept
    assert blockflow.unlaid(kept) == blockflow.read(KIT, f) and "at" not in json.dumps(blockflow.read(KIT, f))
    for bad in ([0], [0, -1], [0, 200], [0, 1.5], [True, 0], "0,1", None):
        with pytest.raises(FlowError):
            blockflow.read(KIT, f | {"blocks": [f["blocks"][0] | {"at": bad}, f["blocks"][1]]})


def test_what_does_not_change_is_worked_out_once_and_a_pattern_has_its_time(monkeypatch):
    things = Letters(*MAIL)
    where = blockflow.conditions(KIT, {"of": [dict(zip(("field", "op", "value"), VOL)), {"field": "subject", "op": "has", "value": "호"}]})
    first = blockflow.holds(KIT, where, Known(KIT, things, [1, 2]))
    made = things.made
    assert blockflow.holds(KIT, where, Known(KIT, things, [1, 2])) == first and things.made == made and first[0] == [True, False]
    asked = []
    run = names.subprocess.run
    monkeypatch.setattr(names.subprocess, "run", lambda *a, **k: asked.append(json.loads(k["input"])) or run(*a, **k))
    sent(ask("q", ("subject", "re", "^{from}")), things=Letters(*MAIL, *MAIL))
    assert [(len(x["patterns"]), len(x["texts"])) for x in asked] == [(3, 5)]  # the same is not asked twice, and all in one go
    monkeypatch.setattr(names, "SECONDS", 0.5)
    with pytest.raises(FlowError, match="오래"):
        sent(ask("q", ("subject", "re", "(a+)+$")), things=Letters(("a" * 250 + "!", "", 1)))


def test_the_tables_say_all_a_page_needs():
    d = blockflow.tables(KIT, MAIL)
    assert json.loads(json.dumps(d)) == d and [f["id"] for f in d["fields"]] == ["subject", "pages", "from"] and d["own"] == [["from", "보낸 이"], ["pages", "쪽수"]]
    assert d["fields"][2]["ops"][0]["choices"] == [["하나", "하나"], ["가게", "가게"], ["둘", "둘"]]
    m = next(b for b in d["blocks"] if b["id"] == "make")
    assert [p["type"] for p in m["params"]] == ["name", "choice", "text", "regex", "text", "sum"] and m["params"][4]["only"] == {"how": ["replace"]} and m["params"][4]["more"] == "find"


def test_a_condition_may_tell_large_and_small_letters_apart():
    kit = replace(KIT, cased=True)
    things = Letters(("IMG_1.JPG", "", 1), ("img_1.jpg", "", 2), ("Img_2.jpg", "", 3))
    known = Known(kit, things, range(3))
    ok = lambda op, value, case=True: blockflow.holds(kit, blockflow.conditions(kit, {"of": [{"field": "subject", "op": op, "value": value, "case": case}]}), known)[0]  # noqa: E731
    for op, value, apart in (("has", "IMG", [True, False, False]), ("hasnt", "IMG", [False, True, True]), ("starts", "img", [False, True, False]), ("ends", ".JPG", [True, False, False]),
                             ("like", "I*.jpg", [False, False, True]), ("re", "^[A-Z]+_", [True, False, False])):
        assert ok(op, value) == apart and ok(op, value, False) == [op != "hasnt"] * 3, op
    # it is kept as it was said, offered where it can be, and nowhere where the place has none of it
    kept = lambda k, op: blockflow.conditions(k, {"of": [{"field": "subject", "op": op, "value": "a", "case": True}]})["of"][0]  # noqa: E731
    assert kept(kit, "has")["case"] is True and "case" not in kept(KIT, "has")
    offered = lambda k: {o["id"] for f in blockflow.tables(k)["fields"] for o in f["ops"] if o.get("cased")}  # noqa: E731
    assert offered(kit) == {"has", "hasnt", "starts", "ends", "like", "re"} and not offered(KIT)
    # and how many it loses by that is said
    flow = {"start": "q", "blocks": [{"id": "q", "kind": "ask", "if": {"of": [{"field": "subject", "op": "starts", "value": "img", "case": True}]}}]}
    said = blockflow.tried(kit, flow, "q", things)[2]
    assert blockflow.nearly(kit, flow, "q", things, said, case=True) == (2, "IMG_1.JPG")
