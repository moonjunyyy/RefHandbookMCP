"""A large topic's check stays inside its budget, and a rule that does not is named while the topic is still read."""

import json
import time

import pytest

from refhandbook import work_api
from refhandbook.kernel import KernelError, rules

from .conftest import fresh_graph


def _big(g, rows: int, results: int, verdicts: int) -> str:
    """A topic of `rows` true claims, `results` outside results and `verdicts` true verdicts under 'main'.
    H0 rests on T0, which 'main' does not hold; H1 rests on T1, which it holds."""
    db = g.db

    def node(i: str, type_: str, state: str = "", attrs: dict | None = None) -> None:
        db.execute("INSERT INTO k_nodes (id, type, state, attrs, origin, author) VALUES (?, ?, ?, ?, 'model', 'model')",
                   (i, type_, state, json.dumps(attrs or {})))

    def edge(src: str, type_: str, dst: str) -> None:
        db.execute("INSERT INTO k_edges (src, type, dst) VALUES (?, ?, ?)", (src, type_, dst))

    with g.tx():
        node("E", "entry", attrs={"name": "big"})
        node("C", "config", attrs={"name": "main"})
        edge("E", "ref", "C")
        for i in range(rows):
            node(f"h{i}", "claim", "true", {"rid": f"H{i}", "evidence": "computed: x"})
            edge("E", "ref", f"h{i}")
        for i in range(results):
            node(f"t{i}", "result", "on", {"rid": f"T{i}", "evidence": "sourced: file:x"})
            edge("E", "ref", f"t{i}")
        for i in range(verdicts):
            node(f"v{i}", "verdict", "true", {"claim": f"H{i}", "config": "main", "rid": f"H{i}@main"})
            edge(f"v{i}", "of", f"h{i}")
            edge(f"v{i}", "under", "C")
            edge("E", "ref", f"v{i}")
        edge("h0", "basis", "t0")
        edge("h1", "basis", "t1")
        edge("C", "member", "t1")
    return "E"


def test_a_topic_of_many_statements_results_and_verdicts_is_checked_in_time():
    """w_c_external joins the topic's refs twice: with no index or row counts on the derived tables the
    planner looped over results x refs x refs (26 s on a topic of 1100 statements; here it would take seconds)."""
    g = fresh_graph()
    E = _big(g, rows=700, results=60, verdicts=80)
    t0 = time.monotonic()
    found = rules.evaluate(g, "check", E, "entry")
    took = time.monotonic() - t0
    external = [f.values for f in found if f.rule == "w_c_external"]
    assert external == [("H0", "main", "T0")]
    assert took < 2.0, f"the check of a 700-statement topic took {took:.1f} s"


def test_a_rule_over_its_budget_is_named_and_the_topic_is_still_read(monkeypatch):
    g = fresh_graph()
    E = _big(g, rows=300, results=5, verdicts=5)
    g.define_rule("slow", "check", "slow(X) :- node(X, _, _), node(Y, _, _), node(Z, _, _), X != Y, Y != Z.",
                  applies_to="entry", actor="kernel", message="{X} is slow")
    monkeypatch.setattr(rules, "FIRM_BUDGET", 0.05)
    with pytest.raises(KernelError, match="stopped in rule slow"):
        rules.evaluate(g, "check", E, "entry")
    view = "\n".join(work_api.topic_view(g, E))
    assert "CHECK: not done" in view and "rule slow" in view and "NODES: 305 statements" in view
