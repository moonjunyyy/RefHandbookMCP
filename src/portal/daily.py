"""The note of a day, where Obsidian's own "Daily notes" keeps it, so that the page of today and Obsidian write in one file.

A vault says it in `.obsidian/daily-notes.json`: {folder, format, template}, each left out where it is Obsidian's own: the
vault's top, YYYY-MM-DD, none. The format is Moment's. What is a word in it (a month's name, a weekday's) is written in the
language Obsidian is read in, which a vault does not say: the one the person reads the site in comes first, and a note that is
there under another is that day's.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import datetime

SETTING = ".obsidian/daily-notes.json"
FORMAT, NOTE = "YYYY-MM-DD", ".md"
TOKEN = re.compile(r"\[([^\]]*)\]|YYYY|YY|MMMM|MMM|MM|Mo|M|DDDD|DDD|DD|Do|D|dddd|ddd|dd|d|E|GGGG|gggg|WW|ww|W|w|Q|HH|H|hh|h|mm|m|ss|s|A|a")
ASKED = re.compile(r"\{\{\s*(date|time|title)\s*(?::([^}]*))?\}\}")  # what a template of the core plugin has filled in
WORDS = {
    "en": (["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
           ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"], 3, 2, ("AM", "PM")),
    "ko": ([f"{n}월" for n in range(1, 13)], [f"{d}요일" for d in "월화수목금토일"], 3, 1, ("오전", "오후")),  # i18n: data
}


def _nth(n: int, lang: str) -> str:
    if lang != "en":
        return f"{n}일"  # i18n: data
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def written(at: datetime, form: str, lang: str = "en") -> str:
    """A moment by a format of Moment's; a letter that is none of its tokens stands as it is."""
    months, days, short, least, noon = WORDS.get(lang, WORDS["en"])
    year, week, weekday = at.isocalendar()
    says: dict[str, Callable[[], object]] = {
        "YYYY": lambda: f"{at.year:04}", "YY": lambda: f"{at.year % 100:02}", "MMMM": lambda: months[at.month - 1], "MMM": lambda: months[at.month - 1][:short],
        "MM": lambda: f"{at.month:02}", "Mo": lambda: _nth(at.month, "en") if lang == "en" else months[at.month - 1], "M": lambda: at.month,
        "DDDD": lambda: f"{at.timetuple().tm_yday:03}", "DDD": lambda: at.timetuple().tm_yday, "DD": lambda: f"{at.day:02}", "Do": lambda: _nth(at.day, lang), "D": lambda: at.day,
        "dddd": lambda: days[weekday - 1], "ddd": lambda: days[weekday - 1][:3 if lang == "en" else 1], "dd": lambda: days[weekday - 1][:least], "d": lambda: weekday % 7, "E": lambda: weekday,
        "GGGG": lambda: year, "gggg": lambda: year, "WW": lambda: f"{week:02}", "ww": lambda: f"{week:02}", "W": lambda: week, "w": lambda: week, "Q": lambda: (at.month + 2) // 3,
        "HH": lambda: f"{at.hour:02}", "H": lambda: at.hour, "hh": lambda: f"{(at.hour + 11) % 12 + 1:02}", "h": lambda: (at.hour + 11) % 12 + 1,
        "mm": lambda: f"{at.minute:02}", "m": lambda: at.minute, "ss": lambda: f"{at.second:02}", "s": lambda: at.second, "A": lambda: noon[at.hour >= 12], "a": lambda: noon[at.hour >= 12].lower()}
    return TOKEN.sub(lambda m: m[1] if m[1] is not None else str(says[m[0]]()), form)


class Daily:
    """Where a vault keeps the note of a day. `read(path)`: a file of the vault's, or None."""

    def __init__(self, read: Callable[[str], str | None]):
        self._read = read
        try:
            said = json.loads(read(SETTING) or "{}")
        except ValueError:
            said = {}
        said = said if isinstance(said, dict) else {}
        text = lambda k: str(said.get(k) or "").strip().strip("/")  # noqa: E731
        self.said, self.folder, self.format, self._template = bool(said), text("folder"), text("format") or FORMAT, text("template")

    def places(self, at: datetime, lang: str) -> list[str]:
        """The paths the note of that day may have, the likeliest first."""
        out = []
        for one in [lang, *WORDS]:
            path = "/".join(x for x in (self.folder, written(at, self.format, one) + NOTE) if x)
            if path not in out:
                out.append(path)
        return out

    def start(self, at: datetime, title: str, lang: str) -> str:
        """What a new one begins with: the vault's template, filled in as Obsidian fills it."""
        name = self._template
        text = (self._read(name if name.lower().endswith(NOTE) else name + NOTE) if name else None) or ""
        fill = {"date": lambda form: written(at, form or FORMAT, lang), "time": lambda form: written(at, form or "HH:mm", lang), "title": lambda form: title}
        return ASKED.sub(lambda m: fill[m[1]](m[2]), text)
