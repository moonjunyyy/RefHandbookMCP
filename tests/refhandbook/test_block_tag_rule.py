"""A rule of the store (cap kind=rule, a proposal of the model): where a ledger's entry declares that
its rows' tags are the blocks of its frame card (the entry carries `structure:block-tags`), a model-origin
object, claim or assumption written in the session that rests on no tagged row is warned at the check.
The rule is kept in the store, not in the package: this test holds its text as the store holds it."""

from refhandbook import entry_api

from .test_entry_graph import _id, g  # noqa: F401 (g is a fixture)
from .test_research import Turn, rs  # noqa: F401 (rs is a fixture)

BLOCK_DEP = {"id": "rs_block_dep", "phase": "derive", "severity": "info", "applies_to": "*", "message": "",
             "body": "rs_block_dep(X) :- rs_dep(X, _, D), edge(D, tagged, _)."}
_CLAUSE = ('rs_w_no_block(R) :- rs_row(Self, X, R, "{sec}"), edge(En, ref, Self), node(En, entry, _), '
           'edge(En, tagged, "tag:structure:block-tags"), rs_model(X), attr(Self, turn, T), attr(X, turn_created, T), '
           "not rs_block_dep(X).")
NO_BLOCK = {"id": "rs_w_no_block", "phase": "check", "severity": "warn", "applies_to": "ledger",
            "message": "{R}: a model row written this session rests on no row that carries a block tag — name the block "
                       "of the entry's frame card it belongs to in its dep (the FRAME line of research_begin; "
                       "refs(<entry>, order='bookmarked'))",
            "body": "\n".join(_CLAUSE.format(sec=s) for s in "EHA")}


def _warned(rs) -> list[str]:  # noqa: F811
    return [w.split(":")[0] for w in rs.check("geo")[1] if "block tag" in w]


def test_a_model_row_of_the_session_on_no_tagged_row_is_warned_where_the_entry_declares_block_tags(rs, g):  # noqa: F811
    g.define_rules([BLOCK_DEP, NO_BLOCK], actor="model")
    t = Turn(rs)
    t.begin(1)
    t.add("U", "a question", "user", "active")
    t.add("R", "the reading a block rests on", "user", "confirmed", evidence="stated")
    t.add("R", "a reading of the day", "user", "confirmed", evidence="stated")
    t.add("H", "a claim", "model", "proposed", evidence="closure: checked against R2", dep="R2")
    t.add("E", "an object", "model", "proposed", evidence="closure: checked against R2")  # no dep at all
    t.add("H", "the user's claim", "user", "open", dep="R2")
    eid = _id(entry_api.entry_node("the topic"))
    entry_api.ref(eid, "geo")
    entry_api.tag(rs._row("geo", "R1")["nid"], "premise-normal-tube")
    assert _warned(rs) == []  # the entry declares no block tags: nothing is asked of its rows
    entry_api.tag(eid, "structure:block-tags")
    assert _warned(rs) == ["E1", "H1"]  # the model's rows of this session; the user's H2 is not asked
    t.set("H1", "dep", "R1 R2")
    assert _warned(rs) == ["E1"]  # one tagged row among what it rests on is enough
    t.set("E1", "dep", "H1")
    assert _warned(rs) == ["E1"]  # it is the row's own dep that is read, not what that rests on
    entry_api.tag(rs._row("geo", "H1")["nid"], "premise-normal-tube")
    assert _warned(rs) == []
    entry_api.tag(rs._row("geo", "H1")["nid"], "premise-normal-tube", remove=True)
    t.carry("U1", "still open")
    assert t.end().startswith("RECEIPT geo")  # a warning: the session closes
    t.begin(2)
    assert _warned(rs) == []  # rows of an earlier session are not asked again
