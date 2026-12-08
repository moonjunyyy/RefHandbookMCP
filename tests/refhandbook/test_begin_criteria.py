"""research_begin prints the ledger's mandatory criteria whole, after the frame line and ahead of the
obligations, in every view: a criterion is written once, the recent view drops its row three sessions
later, and a session that starts from the obligations alone (brief) is still told what the work is held to."""

from .test_research import Turn, rs  # noqa: F401 (rs is a fixture)


def _criteria(out: str) -> list[str]:
    lines = out.splitlines()
    heads = [i for i, ln in enumerate(lines) if ln.startswith("CRITERIA")]
    if not heads:
        return []
    (i,) = heads
    block = []
    for ln in lines[i + 1:]:
        if not ln.startswith("  C"):
            break
        block.append(ln.strip())
    return block


def test_begin_prints_the_mandatory_criteria_whole_ahead_of_the_obligations_in_every_view(rs):  # noqa: F811
    t = Turn(rs)
    assert _criteria(t.begin(1)) == []  # a ledger without a criterion: no lines
    t.add("U", "a question", "user", "active")
    t.add("C", "compare the two sides whole, never piece by piece", "user", "mandatory", evidence="stated")
    t.add("C", "prefer the shorter form", "user", "free", evidence="stated")
    t.add("C", "state every approximation on its own line", "user", "mandatory", evidence="stated")
    for view in ("recent", "brief", "full"):
        out = t.begin(1, view=view)
        assert _criteria(out) == ["C1: compare the two sides whole, never piece by piece",
                                  "C3: state every approximation on its own line"]  # the free one is not printed
        assert "read them before deriving" in out
        assert out.index("\nCRITERIA") < out.index("OBLIGATIONS")
    brief = t.begin(1, view="brief")
    assert "rows not shown" in brief and "never piece by piece" in brief  # brief shows no row, and still the criteria


def test_the_session_loop_card_says_what_the_criteria_lines_are(rs):  # noqa: F811
    card = "\n".join(i["text"] for i in rs.hb.get_entry("rs-n1")["items"])
    assert "`CRITERIA` lines after it print the ledger's mandatory criteria whole" in card
