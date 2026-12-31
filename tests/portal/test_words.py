"""One deed has one word on every page, and a letter beside another one size (docs/frame.md §1.7 R27–R30).

The site grew app by app, and each named what it does as it liked: a thing was taken away by 삭제 in one app, 지우기 in the next
and 제거 in the third; a word was 고치기, 편집 or 수정. The table below is the one place that says which word a deed has; what is
seen of the pages (their heads, their marks, their sizes as drawn) is held by web/e2e/alike.js."""

from __future__ import annotations

import re
import tomllib

import pytest

from . import front, test_i18n
from .front import ROOT, ours

# what is not said · what is said instead · where it is another thing after all
WORDS = [
    (r"삭제", "지우기", r"디렉터리에 보관|^신청서는"),
    (r"제거", "지우기, 빼기 or 은퇴시키기", None),
    (r"수정(?!한 것)", "편집", None),
    (r"^고치기|고치기$", "편집", None),
    (r"더하기", "추가", None),
    (r"더보기", "더 보기", None),
    (r"초기화|처음으로$|되돌려 놓기", "기본값으로", None),
    (r"블럭", "블록", None),
    (r"변경$|변경…$", "바꾸기", r"저장하지 않은 변경$"),
    (r"구성원 넣기", "구성원 추가", None),
    (r"업로드|다운로드", "올리기, 내려받기", None),
    (r"클릭", "누르기", r"오른쪽 클릭"),
    (r"^← |^\+ |↗", "the mark is the part's (.back-to, .button, a[target=_blank]), not a letter of the words", r"오른쪽부터$"),
    (r"\(\{n\}\)$", "how many there are is the badge after the name (Heading n, count())", None),
]


def _said() -> dict[str, str]:
    """Every text a person reads, with where one is said."""
    out: dict[str, str] = {}
    for en, texts in test_i18n._said().items():
        for t, files in texts.items():
            out.setdefault(t, f"{en.relative_to(ROOT)} ({', '.join(sorted(files))})")
    for p in test_i18n.SERVER:
        for t in test_i18n._py_texts(p)[0]:
            out.setdefault(t, str(p.relative_to(ROOT)))
    for p in test_i18n.TEMPLATES:
        for m in test_i18n.JINJA_T.finditer(p.read_text()):
            out.setdefault(m[2], str(p.relative_to(ROOT)))
    for p in sorted((ROOT / "apps").glob("*/app.toml")):
        if ours(p):
            for x in _strings(tomllib.loads(p.read_text())):
                out.setdefault(x, str(p.relative_to(ROOT)))
    return out


def _strings(x: object) -> list[str]:
    if isinstance(x, str):
        return [x] if test_i18n.HANGUL.search(x) else []
    return [s for v in (x.values() if isinstance(x, dict) else x if isinstance(x, list) else []) for s in _strings(v)]


@pytest.mark.parametrize("word", WORDS, ids=lambda w: w[1].split(",")[0])
def test_a_deed_has_one_word(word):
    not_said, instead, but = word
    found = [f"{at}: {t[:80]}" for t, at in _said().items() if re.search(not_said, t) and not (but and re.search(but, t))]
    assert not found, f"{instead} is said for it:\n" + "\n".join(found)


def test_a_name_of_a_sheet_and_its_ok_have_no_ellipsis():
    """… says that a sheet comes first; on the sheet itself there is nothing more to come."""
    bad = []
    for p in test_i18n._web_sources():
        for m in re.finditer(r"\b(?:dialog\(|ok: )t\('((?:[^'\\]|\\.)*…)'", p.read_text()):
            bad.append(f"{p.relative_to(ROOT)}: {m[1]}")
    assert not bad, "\n".join(bad)


# a letter set for a place of its own: in a picture of the week or the month, on a photo, in a sheet's cell, in a text one reads
OWN = {"theme.css", "widgets.css", "blog.css", "post.css"}
OWN_AT = re.compile(r"table\.cells|\.note-body|\.wk-hour|\.hour |\.shot-|\.cover-read|\.same-said|\.span-axis|\.kg-n|\.wordgen")


def test_small_letters_are_of_one_size():
    """Between .75 and .97 rem there are three sizes, each with a name: --body-size, --small-size, --tag-size (theme.css)."""
    bad = []
    for p in [*sorted((ROOT / "src/portal/static").glob("*.css")), *sorted((ROOT / "apps").glob("*/src/*.css"))]:
        if p.name in OWN or not ours(p):
            continue
        for i, line in enumerate(p.read_text().splitlines(), 1):
            for m in re.finditer(r"([^{};]*)\{[^{}]*font(?:-size)?:[^;{}]*?(?<![\d.])0?(\.\d+)rem", line):
                if .75 <= float(m[2]) <= .97 and not OWN_AT.search(m[1]):
                    bad.append(f"{p.relative_to(ROOT)}:{i}: {m[1].strip()[:60]} {m[2]}rem")
    assert not bad, "\n".join(bad)
