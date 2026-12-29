"""The note of a day, where Obsidian's own daily notes keep it (portal/daily.py), and as the service says it."""
import json
from datetime import datetime

import pytest

from portal.daily import Daily, written

from .test_vault import JSON, as_user, client, home, key  # noqa: F401 — fixtures

AT = datetime(2026, 12, 29, 21, 5, 7)
V1 = "/vault/api/v1"


@pytest.mark.parametrize(("form", "en", "ko"), [
    ("YYYY-MM-DD", "2026-12-29", "2026-12-29"), ("YYYY/MM/DD", "2026/12/29", "2026/12/29"), ("YY.M.D ddd", "26.12.29 Tue", "26.12.29 화"),
    ("dddd, MMMM Do YYYY", "Tuesday, December 29th 2026", "화요일, 12월 29일 2026"), ("[Week] ww, gggg", "Week 53, 2026", "Week 53, 2026"), ("DDDD [of] YYYY", "363 of 2026", "363 of 2026"),
    ("HH:mm:ss h:mm A", "21:05:07 9:05 PM", "21:05:07 9:05 오후"), ("[]YYYY", "2026", "2026"), ("노트 D", "노트 29", "노트 29")])
def test_a_format_of_moments_is_read(form, en, ko):
    assert (written(AT, form, "en"), written(AT, form, "ko")) == (en, ko)


def test_what_a_vault_says_of_its_daily_notes_is_followed_and_what_it_does_not_say_is_obsidians():
    of = lambda said, **files: Daily(lambda p: json.dumps(said) if p.endswith("daily-notes.json") and said is not None else files.get(p))  # noqa: E731
    plain = of(None)
    assert not plain.said and plain.places(AT, "ko") == ["2026-12-29.md"] and plain.start(AT, "2026-12-29", "ko") == ""
    d = of({"folder": "/Journal/", "format": "YYYY/MM MMMM/D dddd", "template": "T"}, **{"T.md": "# {{title}}\n{{date}} {{ time }} {{date:dddd}} {{other}}\n"})
    assert d.said and d.places(AT, "ko") == ["Journal/2026/12 12월/29 화요일.md", "Journal/2026/12 December/29 Tuesday.md"]
    assert d.places(AT, "en")[0].endswith("29 Tuesday.md")
    assert d.start(AT, "29 화요일", "ko") == "# 29 화요일\n2026-12-29 21:05 화요일 {{other}}\n"
    assert Daily(lambda p: "{ not json").places(AT, "en") == ["2026-12-29.md"] and Daily(lambda p: "[1]").places(AT, "en") == ["2026-12-29.md"]


def test_the_service_says_where_a_days_note_is_and_what_a_new_one_begins_with(client, key, home):  # noqa: F811
    h, v = as_user(key), home / "data/alice/Obsidian/Research"
    ask = lambda at="2026-12-29T21:05", **q: client.get(f"{V1}/day", params={"at": at, **q}, headers=h).json()  # noqa: E731
    assert ask() == {"vault": None, "vaults": []}
    vid = client.post(f"{V1}/vaults", headers={**h, **JSON}, json={"path": str(v)}).json()["id"]
    (home / "data/alice/Other").mkdir()
    other = client.post(f"{V1}/vaults", headers={**h, **JSON}, json={"path": str(home / "data/alice/Other")}).json()["id"]
    d = ask()
    assert (d["vault"], d["path"], d["there"], d["text"]) == (vid, "2026-12-29.md", False, "") and [x["id"] for x in d["vaults"]] == [vid, other]
    (home / "data/alice/Other/.obsidian").mkdir()
    (home / "data/alice/Other/.obsidian/daily-notes.json").write_text(json.dumps({"folder": "Days", "template": "../../bob/x"}))
    d = ask()  # the vault whose Obsidian keeps daily notes, before one that says nothing of them; a template out of the vault is none
    assert (d["vault"], d["path"], d["text"]) == (other, "Days/2026-12-29.md", "")
    assert ask(vault=vid)["path"] == "2026-12-29.md" and ask(vault="gone")["vault"] == other
    (v / "2026-12-29.md").write_text("a day\n")
    d = ask(vault=vid)
    assert d["there"] and d["text"] == "a day\n" and len(d["sha256"]) == 64
    assert client.get(f"{V1}/day", params={"at": "today"}, headers=h).status_code == 400 and client.get(f"{V1}/day").status_code == 401
    about = client.options(f"{V1}/notes", headers=h).json()["about"]
    assert "The note of a day in Other: Days/YYYY-MM-DD.md" in about


def test_a_setting_that_leads_out_of_the_vault_is_refused(client, key, home):  # noqa: F811
    h, v = as_user(key), home / "data/alice/Obsidian/Research"
    client.post(f"{V1}/vaults", headers={**h, **JSON}, json={"path": str(v)})
    (v / ".obsidian/daily-notes.json").write_text(json.dumps({"folder": "../../../bob"}))
    assert client.get(f"{V1}/day", params={"at": "2026-12-29"}, headers=h).status_code == 400
