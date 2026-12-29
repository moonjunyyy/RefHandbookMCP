"""One node, one piece of information (handbook-entry-graph C6, U66): what statements() counts, and add(parts=…)."""

import pytest

from refhandbook import graphs, work_api
from refhandbook.store import HandbookError

from .conftest import Work  # noqa: F401

S = work_api.statements


def test_a_bare_acknowledgement_is_not_a_piece():
    assert len(S("네 맞습니다. 그 식이 사용자가 뜻한 식이다. 그대로 간다.")) == 1
    assert len(S("ㅇㅇ. 결국 같은 얘기다. 그렇게 하는 게 의도에 가깝다 ㄱㄱ")) == 1


def test_three_sentences_with_content_are_three_pieces():
    assert len(S("one. two. three.")) == 3
    assert len(S("A 는 B 이다. C 는 D 이다. E 는 F 이다.")) == 3


def test_statements_joined_by_dashes_are_pieces():
    assert len(S("A 는 B 이다 — C 는 D 이다 — E 는 F 이다")) == 3


def test_an_aside_between_dashes_is_not_a_piece():
    assert len(S("원자열을 로그측도 — 1 이상은 자연수, 0 과 1 사이는 역수 — 위에 둔다")) == 1
    assert len(S("A 는 B 이다 — 그 둘의 차가 대상이다")) == 1  # a statement and its qualifier are one


def test_an_inline_enumeration_is_a_list():
    assert S("두 단절을 잇는다: (1) 극에서 hw 를 증명, (2) b=0 에서 h 를 증명")[1:] == ["극에서 hw 를 증명", "b=0 에서 h 를 증명"]
    assert len(S("① 첫째 ② 둘째 ③ 셋째")) == 3


def test_a_reference_to_a_part_of_a_node_is_not_an_enumeration():
    assert len(S("E14 (1) 의 읽기가 맞고, H75 (2) 의 식도 맞다")) == 1
    assert len(S("H74 (2)(3) 이 사용자의 요점 대신 다른 것을 읽었다")) == 1


def test_parts_are_written_as_their_own_nodes_linked_to_the_first(w):
    w.topic()
    out = work_api.add(w.s, "claim", "A 는 B 이다", "geo", parts=["C 는 D 이다", "E 는 F 이다"])
    assert "· on H1" in out
    g = graphs.G()
    assert g.db.execute("SELECT count(*) FROM k_nodes WHERE content IN ('A 는 B 이다', 'C 는 D 이다', 'E 는 F 이다')").fetchone()[0] == 3
    assert g.db.execute("SELECT count(*) FROM k_edges WHERE type = 'on'").fetchone()[0] == 2


def test_a_part_that_holds_several_pieces_refuses_the_whole_call(w):
    w.topic()
    with pytest.raises(HandbookError, match="one node holds one statement"):
        work_api.add(w.s, "claim", "A 는 B 이다", "geo", parts=["one. two. three."])
    g = graphs.G()
    assert g.db.execute("SELECT count(*) FROM k_nodes WHERE content = 'A 는 B 이다'").fetchone()[0] == 0


@pytest.fixture
def w(hb):
    graphs.G()
    return Work(hb)
