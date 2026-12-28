"""The cards that come with the server (cards.py, the folder cards): short, one situation each, found from the
situation, and the only source of the sys- cards."""

import re
from pathlib import Path

import pytest

from refhandbook import Handbook, cards, graphs, render
from refhandbook.kernel import migrate, runtime
from refhandbook.store import HandbookError, decomposition, stems, verbosity

from .conftest import fresh_graph


@pytest.fixture
def hb():
    hb = Handbook(":memory:")
    runtime.attach(hb)
    return hb


def test_every_card_is_short_holds_one_topic_and_says_when_it_applies():
    _digest, entries = cards.load()
    assert len(entries) >= 40
    for e in entries:
        assert e["id"].startswith("sys-") and e["condition"] and e["triggers"], e["id"]
        assert decomposition({**e, "items": [{"kind": "step", "phase": "action", "ends": False, "goto": None, **i}
                                             for i in e["items"]]}) == [], e["id"]
    sizes = {p.name: len(p.read_text()) for p in Path(cards.__file__).parent.joinpath("cards").glob("*.md")}
    assert max(sizes.values()) <= cards.MAX_CARD, sizes  # one is read at a time: what bounds them together is what start shows (test_work)


@pytest.mark.parametrize("text, why", [
    ("# T\nWHEN: w\nKEYS: k\n\n" + "".join(f"{n}. step\n" for n in range(1, 9)), "8 steps"),
    ("# T\nWHEN: w\nKEYS: k\n\n1. " + "x" * 281, "a line of 281 characters"),
    ("# T\nWHEN: w\nKEYS: k\n\n1. " + ("word " * 50 + "\n   ") * 7, "characters \\(at most 1600\\)"),
    ("# T\nKEYS: k\n\n1. step", "WHEN and KEYS are required"),
    ("# T\nWHEN: w\nKEYS: k\n", "a procedure has steps"),
    ("T\nWHEN: w\nKEYS: k\n\n1. step", "the first line is '# <title>'"),
    ("# T\nWHEN: w\nKEYS: k\n\nfree text in a procedure", "a procedure's lines begin with"),
])
def test_a_file_that_outgrows_a_card_is_not_loaded(text, why):
    with pytest.raises(cards.CardError, match=why):
        cards.parse("t", text)


def test_a_card_is_a_situation_what_to_do_at_once_its_steps_and_its_keywords(hb):
    card = render.card(hb.get_entry("sys-correction"), [])
    assert "CONDITION  the user corrected something" in card and "CUES       assumption changed | correction | " in card
    assert "MEMORY ITEMS — do these first" in card and "Change exactly what was corrected, nothing more." in card
    assert "\n  1. Change exactly what was corrected" in card and "\n  2. Name the part the user rejected" in card and "#signal" in card.splitlines()[1]
    assert [f for f in hb.audit() if f["entry"].startswith("sys-") and f["level"] == "error"] == []


def test_the_signal_cards_are_found_from_the_situation_in_english_and_in_korean(hb):
    for said, card in (("that is wrong, I said the other one", "sys-correction"), ("REFUSED no open session", "sys-refusal"),
                       ("explain what went wrong", "sys-process-question"), ("same mistake again", "sys-repeated-correction"),
                       ("정정했다", "sys-correction"), ("또 틀렸다", "sys-repeated-correction"), ("왜 그랬나", "sys-process-question"),
                       ("찾지 못했다", "sys-absence"), ("explore the claim with and without it", "sys-explore"),
                       ("split a card", "sys-split"), ("sandbox", "sys-sandbox"),
                       ("문자 그대로 옮겨 적었다", "sys-intent"), ("write the user's intent, not their words", "sys-intent"),
                       ("이전에도 말했는데 또 추가했다", "sys-restatement"), ("the same ask, restated", "sys-restatement")):
        assert card in [r["id"] for r in hb.lookup(said, limit=3)], said
    assert stems("정정했다") == ["정정했다", "정정"]


SITUATIONS = [ln.split("\t") for ln in (Path(__file__).parent / "data" / "situations.tsv").read_text(encoding="utf-8").splitlines()
              if ln and not ln.startswith("#")]


def test_what_a_person_says_brings_its_card_among_the_first_three(hb):
    """The abilities are found by what people say. 4 of these 111 were before the abilities by kind of work (2026-12-27)."""
    missed = [(said, card) for said, card, _set in SITUATIONS if card not in [r["id"] for r in hb.lookup(said, limit=3)]]
    assert len(missed) <= 1, missed
    held = {e["id"] for e in cards.load()[1]}
    assert {card for _s, card, _k in SITUATIONS} <= held


def test_a_card_that_runs_a_script_names_one_that_is_given_with_the_inputs_it_takes():
    from refhandbook.agents import workspace

    given = {n: set(spec["inputs"]) for n, (spec, _body) in workspace.given_scripts().items()}
    called: dict[str, set[str]] = {}
    for e in cards.load()[1]:
        for i in e["items"]:
            for name, ins in re.findall(r"run\(name='([\w-]+)', inputs=\{(.*?)\}\)", i["text"]):
                names = set(re.findall(r"'(\w+)':", ins))
                assert name in given and names and names <= given[name], (e["id"], name, names)
                called.setdefault(name, set()).update(names)
    assert set(called) == set(given)  # and none is given that no card runs


def test_the_cards_are_loaded_once_and_again_when_a_file_changes(hb, monkeypatch):
    store = runtime.attach(hb)
    assert cards.ensure(hb, store) == "cards up to date"
    digest, entries = cards.load()
    changed = [dict(e, objective="changed") if e["id"] == "sys-stall" else e for e in entries if e["id"] != "sys-no-card"]
    monkeypatch.setattr(cards, "load", lambda: ("another-digest", changed))
    assert cards.ensure(hb, store) == f"loaded {len(changed)} cards"
    assert hb.get_entry("sys-stall")["objective"] == "changed" and not hb.exists("sys-no-card")  # its file is gone


def test_a_users_keyword_on_a_card_of_the_server_survives_a_reload(hb, monkeypatch):
    store = runtime.attach(hb)
    e = hb.get_entry("sys-correction")
    hb.save_entry(id="sys-correction", triggers=e["triggers"] + ["정색하고 고쳤다"])
    digest, entries = cards.load()
    monkeypatch.setattr(cards, "load", lambda: ("another-digest", entries))
    cards.ensure(hb, store)
    assert "정색하고 고쳤다" in hb.get_entry("sys-correction")["triggers"]


def test_the_tool_saves_only_keywords_on_a_card_of_the_server(monkeypatch):
    import asyncio

    from mcp.server.mcpserver.exceptions import ToolError

    from refhandbook import server, work_api

    hb = Handbook(":memory:")
    monkeypatch.setattr(server, "_handbook", hb)
    graphs.bind(hb)
    work_api.start()
    call = lambda **kw: asyncio.run(server.make().call_tool("save_entry", kw)).content[0].text  # noqa: E731
    with pytest.raises(ToolError, match=r"\[sys-stall\] comes with the server"):
        call(id="sys-stall", base=1, objective="mine now")
    assert "더 물어보려 한다" in call(id="sys-stall", base=1, triggers=hb.get_entry("sys-stall")["triggers"] + ["더 물어보려 한다"])


def test_a_card_that_runs_long_is_refused_by_the_tool_as_one_that_holds_more_than_one_topic_is():
    hb = Handbook(":memory:")
    with pytest.raises(HandbookError, match="is not concise: line 1 over 280 characters"):
        hb.save_entry(title="Long", condition="c", items=[{"text": "x" * 281}], atomic=True)
    with pytest.raises(HandbookError, match=r"is not concise: 3\d\d\d characters of text \(at most 3200\)"):
        hb.save_entry(title="Long", condition="c", kind="reference", body="word " * 660, atomic=True)
    assert not hb.exists("long")
    assert verbosity(hb.save_entry(title="Short", condition="c", items=[{"text": "df -h"}], atomic=True)) == []


def test_the_cards_image_in_the_graph_round_trips_with_a_dangling_goto(hb):
    hb.save_entry(title="Leads nowhere", condition="c", items=[{"text": "go on", "goto": "not-written-yet"}])
    hb.relate("leads-nowhere", "see_also", "sys-split")
    g = fresh_graph()
    data = hb.export()
    assert migrate.handbook_to_graph(g, data) == len(data["entries"])
    assert g.get_node("card:not-written-yet")["type"] == "missing"
    back = migrate.handbook_from_graph(g)
    assert back["entries"] == sorted(data["entries"], key=lambda e: e["id"])
    assert sorted(map(tuple, (r.items() for r in back["relations"]))) == sorted(map(tuple, (r.items() for r in data["relations"])))


def test_card_relation_names_live_in_their_own_namespace(hb):
    hb.define_relation_type("next", "previous", "a relation named like a structural edge")
    a, b = hb.save_entry(title="One", condition="c")["id"], hb.save_entry(title="Two", condition="c")["id"]
    hb.relate(a, "next", b)
    g = runtime.attach(hb).g
    assert [e["dst"] for e in g.edges(src=f"card:{a}", type_="rel_next")] == [f"card:{b}"]
    assert not g.edges(src=f"card:{a}", type_="next")


def test_a_card_whose_matter_comes_from_elsewhere_says_so():
    e = cards.parse("t", "# T\nWHEN: w\nKEYS: k\nSOURCE: the maker's guide (its licence)\n\n1. step")
    assert e["items"][-1] == {"text": "Source: the maker's guide (its licence)", "kind": "note"}


def test_an_ability_of_the_server_sends_to_cards_that_are_there_and_reads_in_english():
    entries = {e["id"]: e for e in cards.load()[1]}
    for e in entries.values():
        assert all(i["goto"] in entries for i in e["items"] if i.get("goto")), e["id"]
        said = " ".join([e["title"], e["condition"], e["objective"], e["body"], *(i["text"] for i in e["items"])])
        assert "skill" not in e["tags"] or not re.search("[가-힣]", said), e["id"]  # the keywords alone are the user's words
    design = [i["goto"] for i in entries["sys-design"]["items"] if i.get("goto")]
    assert design[0] == "sys-design-subject" and design[-1] == "sys-design-look" and len(design) == 7
