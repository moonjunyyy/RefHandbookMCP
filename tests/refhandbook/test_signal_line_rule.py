"""A rule of the store (cap kind=rule, a proposal of the model): a directive registered in the session
whose evidence carries no `signal:` line is warned at the check. The session loop card asks for that
line (N1 step 2: the message is tested against the abnormal signals and the result is written as
`signal: X3` or `signal: none`); a conversation that read the card before the line was asked for is
told of it only by the device.
The rule is kept in the store, not in the package: this test holds its text as the store holds it."""

from .test_entry_graph import g  # noqa: F401 (g is a fixture)
from .test_research import Turn, rs  # noqa: F401 (rs is a fixture)

U_SIGNAL = {"id": "rs_u_signal", "phase": "derive", "severity": "info", "applies_to": "*", "message": "",
            "body": 'rs_u_signal(X) :- attr(X, evidence, E), match(E, "signal: (X[1-9]|none)").'}
NO_SIGNAL = {"id": "rs_w_no_signal", "phase": "check", "severity": "warn", "applies_to": "ledger",
             "message": "{R}: a directive registered this session has no `signal:` line in its evidence — test the "
                        "message against the abnormal signals (N1 step 2) and write `signal: X<n>` or `signal: none`",
             "body": 'rs_w_no_signal(R) :- rs_row(Self, X, R, "U"), attr(Self, turn, T), attr(X, turn_created, T), '
                     "not rs_u_signal(X)."}


def _warned(rs) -> list[str]:  # noqa: F811
    return [w.split(":")[0] for w in rs.check("geo")[1] if "`signal:` line" in w]


def test_a_directive_of_the_session_without_a_signal_line_is_warned(rs, g):  # noqa: F811
    t = Turn(rs)
    t.begin(1)
    t.add("U", "a question", "user", "active", evidence="the message as sent (whole)")
    assert _warned(rs) == []  # no such rule in the store: nothing is asked
    g.define_rules([U_SIGNAL, NO_SIGNAL], actor="model")
    t.add("U", "a correction", "user", "active", evidence="the message as sent. signal: X6")
    t.add("U", "an acknowledgement", "user", "done", evidence="signal: none")
    t.add("U", "a directive with an empty evidence", "user", "active")
    t.add("R", "a reading", "user", "confirmed", evidence="stated")  # not a directive: not asked
    assert _warned(rs) == ["U1", "U4"]
    t.set("U1", "evidence", "the message as sent (whole). signal: none")
    assert _warned(rs) == ["U4"]
    t.set("U4", "evidence", "signal: as before")  # names neither a card nor 'none': not a result of the test
    assert _warned(rs) == ["U4"]
    t.set("U4", "evidence", "done-when: the table is whole. signal: X3")
    assert _warned(rs) == []
    t.set("U4", "evidence", "done-when: the table is whole")
    for u in ("U1", "U2", "U4"):
        t.carry(u, "still open")
    assert _warned(rs) == ["U4"]
    assert t.end().startswith("RECEIPT geo")  # a warning: the session closes
    t.begin(2)
    assert _warned(rs) == []  # a directive of an earlier session is not asked again
    t.add("U", "the next message", "user", "active")
    assert _warned(rs) == ["U5"]
