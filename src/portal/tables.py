"""The tables of a markdown text, read and written in place: a row is put in, changed or taken off, and every other character of
the text stays as its person wrote it. What a table is, is GFM's, as Obsidian draws it: a line of headings, under it a line of
dashes with as many cells, and the lines after it that have a bar in them. `\\|` is a bar inside a cell. What stands in a code block,
in the front matter or in an Obsidian comment is no table. What the cells mean is not known here (portal/money.py)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

LEAD = re.compile(r"[ \t]*(?:>[ \t]?)*[ \t]*")  # a quote's or a callout's marks before a line
DASHES = re.compile(r":?-+:?")
HEADING = re.compile(r"(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$")
FENCE = re.compile(r"(`{3,}|~{3,})")
CAPTION = 60  # letters of the line before a table that may be its caption


@dataclass
class Row:
    line: int
    cells: list[str]  # what stands in each, without the blanks around it
    spans: list[tuple[int, int]]  # where each stands in its line, the blanks with it


@dataclass
class Table:
    head: Row
    align: list[str]  # "left", "right", "center" or ""
    rows: list[Row] = field(default_factory=list)
    over: list[str] = field(default_factory=list)  # what stands over it: the headings, the widest first, then its caption
    broken: bool = False  # the dashes are not as many as the headings: Obsidian draws no table

    @property
    def width(self) -> int:
        return len(self.head.cells)

    @property
    def end(self) -> int:
        """The line after its last."""
        return (self.rows[-1].line if self.rows else self.head.line + 1) + 1


def lines_of(text: str) -> list[str]:
    return text.split("\n")


def _bars(line: str, start: int) -> list[int]:
    out, i = [], start
    while i < len(line):
        if line[i] == "\\":
            i += 2
            continue
        if line[i] == "|":
            out.append(i)
        i += 1
    return out


def row_of(line: str, n: int) -> Row | None:
    """The cells of a line, None where it has no bar."""
    line = line.rstrip("\r")
    start = LEAD.match(line).end()  # type: ignore[union-attr]
    bars = _bars(line, start)
    if not bars:
        return None
    end = len(line.rstrip())
    edges = [start - 1, *bars, end]
    if bars[0] == start:
        edges = edges[1:]
    if len(edges) > 2 and bars[-1] == end - 1:
        edges = edges[:-1]
    spans = [(a + 1, b) for a, b in zip(edges, edges[1:], strict=False)]
    return Row(n, [line[a:b].strip() for a, b in spans], spans)


def _dashes(line: str) -> list[str] | None:
    row = row_of(line, 0)
    if row is None or not all(DASHES.fullmatch(c) for c in row.cells):
        return None
    return [{(True, True): "center", (True, False): "left", (False, True): "right"}.get((c[0] == ":", c[-1] == ":" and len(c) > 1), "") for c in row.cells]


def read(text: str) -> list[Table]:
    lines = lines_of(text)
    out: list[Table] = []
    heads: list[tuple[int, str]] = []
    said, fence, hidden, i = "", "", False, 0  # said: the last line that is not empty since the heading or the table before
    if lines[0].rstrip() == "---":
        i = next((n + 1 for n in range(1, len(lines)) if lines[n].rstrip() in ("---", "...")), 0)
    while i < len(lines):
        bare = lines[i][LEAD.match(lines[i]).end():].rstrip()  # type: ignore[union-attr]
        if fence:
            if bare.startswith(fence) and not bare.strip(fence[0]):
                fence = ""
        elif m := FENCE.match(bare):
            fence = m[1]
        elif bare.count("%%") % 2:
            hidden = not hidden
        elif hidden:
            pass
        elif m := HEADING.match(bare):
            level = len(m[1])
            heads, said = [*(h for h in heads if h[0] < level), (level, m[2])], ""
        elif "|" in bare and i + 1 < len(lines) and (align := _dashes(lines[i + 1])) and (head := row_of(lines[i], i)):
            table = Table(head, align, over=[h[1] for h in heads] + ([said] if said and len(said) <= CAPTION else []), broken=len(align) != len(head.cells))
            i += 2
            while i < len(lines) and (row := row_of(lines[i], i)):
                table.rows.append(row)
                i += 1
            out.append(table)
            said = ""
            continue
        elif bare:
            said = bare
        i += 1
    return out


# ── writing

_BAR = re.compile(r"(?<!\\)((?:\\\\)*)\|")


def cell(text: str) -> str:
    """What a value is written as in a cell: on one line, its bars its own."""
    return _BAR.sub(r"\1\\|", re.sub(r"\s*\r?\n\s*", "<br>", text.strip()))


def wide(s: str) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 0 if unicodedata.combining(c) else 1 for c in s)


def _even(lines: list[str], table: Table):  # noqa: ANN202
    """How the cells of this table are measured, where they are all as wide as the headings over them; None: they are not lined up."""
    rows = [table.head, *table.rows[-20:]]
    for measure in (wide, len):
        widths = [measure(lines[table.head.line][a:b]) for a, b in table.head.spans]
        if all(len(r.spans) == len(widths) and all(measure(lines[r.line][a:b]) == w for (a, b), w in zip(r.spans, widths, strict=True)) for r in rows) and max(widths) > 2:
            dash = row_of(lines[table.head.line + 1], 0)
            if dash and [b - a for a, b in dash.spans] == widths:
                return measure, widths
    return None


def _set(value: str, room: int, measure, align: str) -> str:  # noqa: ANN001
    left = room - measure(value)
    if left < 2:
        return f" {value} "
    return f"{' ' * (left - 1)}{value} " if align == "right" else f" {value}{' ' * (left - 1)}"


def line_of(lines: list[str], table: Table, cells: list[str]) -> str:
    """A row of this table as a line, written as its others are."""
    model = table.rows[-1].line if table.rows else table.head.line
    like = lines[model]
    lead, bare = like[: LEAD.match(like).end()], like.rstrip()  # type: ignore[union-attr]
    open_, shut = like[len(lead):len(lead) + 1] == "|", bare.endswith("|") and not bare.endswith("\\|")
    even = _even(lines, table)
    said = [cell(c) for c in cells]
    if even:
        parts = [_set(c, w, even[0], a) for c, w, a in zip(said, even[1], table.align, strict=False)]
    elif (cells_ := row_of(like, model)) and any(cells_.cells) and all(b - a == len(c) for (a, b), c in zip(cells_.spans, cells_.cells, strict=True)):
        parts = said  # |a|b|, with no blanks in it
    else:
        parts = [f" {c} " if c else "  " for c in said]
    body = "|".join(parts)
    return lead + ("|" if open_ or not parts[0].strip() else "") + body + ("|" if shut or not parts[-1].strip() else "").rstrip() + ("\r" if like.endswith("\r") else "")


def put(text: str, table: Table, new: dict[int, list[list[str]]]) -> str:
    """With new rows in it, by the line of the text they are to stand before."""
    lines = lines_of(text)
    said = {at: [line_of(lines, table, r) for r in rows] for at, rows in new.items()}
    end = len(lines)
    for at in sorted(said, reverse=True):
        rows = said[at]
        if at >= end:  # the text ends with the table, with no line's end after it
            lines[-1] = lines[-1].rstrip("\r") + ("\r" if lines[0].endswith("\r") else "")
            rows[-1] = rows[-1].rstrip("\r")
        lines[at:at] = rows
    return "\n".join(lines)


def change(text: str, table: Table, row: Row, cells: dict[int, str]) -> str:
    """With some cells of a row (or of the headings) saying something else; the others stay to the letter."""
    lines = lines_of(text)
    line = lines[row.line]
    if any(i >= len(row.cells) for i in cells):  # a short row: written anew
        whole = [cells.get(i, row.cells[i] if i < len(row.cells) else "") for i in range(table.width)]
        lines[row.line] = line_of(lines, table, whole)
        return "\n".join(lines)
    for i in sorted(cells, reverse=True):
        a, b = row.spans[i]
        old, new = line[a:b], cell(cells[i])
        room = wide(old)
        lined = room > wide(row.cells[i]) + 2 or room >= wide(new) + 2 and wide(row.cells[i]) != wide(new)
        line = line[:a] + (_set(new, room, wide, "right" if old.startswith("  ") and not old.endswith("  ") else "left") if lined and _even(lines, table) else f" {new} " if new else "  ") + line[b:]
    lines[row.line] = line
    return "\n".join(lines)


def drop(text: str, line: int) -> str:
    lines = lines_of(text)
    del lines[line]
    return "\n".join(lines)
