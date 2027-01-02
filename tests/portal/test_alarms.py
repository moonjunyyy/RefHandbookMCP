"""An event and a to-do tell their people of themselves at the time set for it (portal/alarms.py, docs/calendar.md "Alarms"): what a
number says and what a phone wrote are one thing, and what stands is what has come due and is not over. Who is told of it, and
that it rings once, is portal/notices.py's (test_notices.py)."""

import os
import time
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from portal import alarms, tokens, voice
from portal import permissions as pm
from portal.calendar import Store, create_app, ringing
from portal.caltime import CalendarError, fmt
from portal.config import Settings

from .conftest import SITE
from .test_calendar import ISS, JSON, MEMBERS, PROJECTS, as_user, basic

A = "/calendar/api/v1"


@pytest.fixture(autouse=True)
def seoul():
    """A day is the host's: nine in the morning is midnight, UTC."""
    was = os.environ.get("TZ")
    os.environ["TZ"] = "Asia/Seoul"
    time.tzset()
    yield
    os.environ.pop("TZ") if was is None else os.environ.update(TZ=was)
    time.tzset()


def at(text):
    return datetime.fromisoformat(text).astimezone(timezone.utc)


@pytest.fixture
def world(tmp_path):
    class World:
        key, store, said, answers = Ed25519PrivateKey.generate(), Store(":memory:"), [], []

        def say(self, uid, app, kind, standing):
            self.said.append((uid, f"{app}.{kind}", standing))
            return self.answers.pop(0) if self.answers else 0.0

        def ask(self, method, path, data=None, uid="alice", status=None):
            r = self.client.request(method, A + path, headers={**as_user(self.key, uid), **JSON}, json=data)
            assert r.status_code == (status or {"POST": 201, "DELETE": 204}.get(method, 200)), r.text
            return r.json() if r.content else None

        def look(self, when, clock=None):
            """What was said when it was looked at then: to whom, of what, in what words."""
            n = len(self.said)
            (clock or self.clock).tick(at(when).timestamp())
            return [(uid, kind, [x["text"]["ko"] for x in xs]) for uid, kind, xs in self.said[n:]]

        def put_down(self, when):
            """As if all there is had been written then."""
            self.store.db.execute("UPDATE events SET updated=?", (at(when).timestamp(),))
            self.store.db.execute("UPDATE tasks SET updated=?", (at(when).timestamp(),))

        def new_clock(self):
            clock = alarms.Clock(lay=lambda lo, hi: ringing(self.store, lo, hi), mark=self.store.mark, members=lambda g: MEMBERS.get(g, []))
            return voice.Speaker(self, [(a, alarms.KIND) for a in ("calendar", "todo")], stands=clock.stands, people=lambda: [], every=alarms.LOOK)

    w = World()
    s = Settings(session_secret="x" * 40, audit_log=str(tmp_path / "a.log"), sso_issuer=ISS, site_file=str(SITE))
    w.client = TestClient(create_app(s, w.store, w.key.public_key(), projects_of=lambda uid: PROJECTS.get(uid, set()), members_of=lambda g: MEMBERS.get(g, []),
                                     rights_of=lambda uid, g: set(pm.KEYS), voice=w))
    w.clock = w.new_clock()
    return w


# ── a number, and what a phone writes ──


def test_a_number_is_an_alarm_of_icalendar_and_back():
    w = alarms.span("2026-11-05T00:00:00Z", "2026-11-05T01:00:00Z", False)
    kept = alarms.put("", [1440, 90, 10, 0])
    assert [ln for ln in kept.splitlines() if ln.startswith("TRIGGER")] == ["TRIGGER:-P1D", "TRIGGER:-PT1H30M", "TRIGGER:-PT10M", "TRIGGER:PT0M"]
    assert alarms.minutes(kept, w) == ([1440, 90, 10, 0], 0)
    day = alarms.span("2026-11-05", "2026-11-06", True)
    kept = alarms.put("", [900, -540])
    assert "TRIGGER:-PT15H\n" in kept and "TRIGGER:PT9H\n" in kept and alarms.minutes(kept, day) == ([900, -540], 0)
    assert [a.rings(day) for a in alarms.read(kept)] == [at("2026-11-04T09:00+09:00"), at("2026-11-05T09:00+09:00")]
    for bad in ([-1], [alarms.EARLIEST + 1], [1.5], [True], list(range(6)), "10"):
        with pytest.raises(CalendarError):
            alarms.checked(bad, False)


def test_what_a_phone_wrote_is_read_as_it_meant_it():
    w = alarms.span("2026-11-05T00:00:00Z", "2026-11-05T01:00:00Z", False)
    block = lambda *lines: "".join(f"{x}\n" for x in ("BEGIN:VALARM", *lines, "END:VALARM"))  # noqa: E731
    assert alarms.minutes(block("TRIGGER;VALUE=DATE-TIME:20261104T234500Z"), w) == ([15], 0)
    assert alarms.minutes(block("TRIGGER;VALUE=DATE-TIME:20261104T234500Z"), w, repeats=True) == ([], 1)  # of the first alone
    assert alarms.minutes(block("TRIGGER;RELATED=END:-PT1H"), w) == ([0], 0)
    assert alarms.minutes(block("TRIGGER:PT5M"), w) == ([], 1)                # after it began: no number of ours, and it rings
    assert alarms.minutes(block("ACTION:NONE", "TRIGGER;VALUE=DATE-TIME:19760401T005545Z"), w) == ([], 0)
    assert alarms.minutes(block("TRIGGER:soon"), w) == ([], 0)
    seen = block("TRIGGER:-PT10M", "ACKNOWLEDGED:20261104T235100Z")
    look = (at("2026-11-04T00:00+00:00"), at("2026-11-06T00:00+00:00"))
    assert list(alarms.coming(seen, 0, [w], *look)) == [] and len(list(alarms.coming(block("TRIGGER:-PT10M"), 0, [w], *look))) == 1


def test_in_words():
    assert alarms.words([10080, 120, 90, 0], False) == "7일 전, 2시간 전, 90분 전, 정각"
    assert alarms.words([900, 360, 1, 0, -540], True) == "1일 전 09:00, 1일 전 18:00, 1일 전 23:59, 그날 00:00, 그날 09:00"


# ── on the pages, and over CalDAV ──


def test_an_events_alarms_are_written_read_and_kept(world):
    e = world.ask("POST", "/events", {"summary": "회의", "start": "2026-11-05T00:00:00Z", "alarms": [10, 10, 60]})
    assert (e["alarms"], e["alarms_else"]) == ([60, 10], 0)
    assert world.ask("PATCH", f"/events/{e['id']}", {"summary": "주간 회의"})["alarms"] == [60, 10]  # not said, not touched
    assert world.ask("GET", "/events?from=2026-11-01&to=2026-11-30")["events"][0]["alarms"] == [60, 10]
    assert world.ask("PATCH", f"/events/{e['id']}", {"alarms": []})["alarms"] == []
    world.ask("PATCH", f"/events/{e['id']}", {"alarms": [-5]}, status=400)


def test_an_hour_given_or_taken_leaves_the_alarm_at_the_hour_it_rang(world):
    x = world.ask("POST", "/tasks", {"text": "보고서", "due": "2026-11-05", "alarms": [-540]})
    x = world.ask("PATCH", f"/tasks/{x['id']}", {"due_at": "2026-11-05T06:00:00Z"})   # due at 15:00: nine is six hours before
    assert x["alarms"] == [360]
    x = world.ask("PATCH", f"/tasks/{x['id']}", {"due": "2026-11-06"})                # another day, the same hour, the same before
    assert (x["due_at"], x["alarms"]) == ("2026-11-06T06:00:00Z", [360])
    assert world.ask("PATCH", f"/tasks/{x['id']}", {"due_at": ""})["alarms"] == [-540]
    assert world.ask("PATCH", f"/tasks/{x['id']}", {"due": ""})["alarms"] == []       # no day, nothing to ring for
    world.ask("PATCH", f"/tasks/{x['id']}", {"alarms": [0]}, status=400)
    e = world.ask("POST", "/events", {"summary": "워크숍", "start": "2026-11-05T05:00:00Z", "alarms": [60]})
    assert world.ask("PATCH", f"/events/{e['id']}", {"allday": True, "start": "2026-11-07", "end": "2026-11-08"})["alarms"] == [-13 * 60]


def dav(world, method, path, body="", uid="alice"):
    if not hasattr(world, "basic"):
        d = world.ask("POST", "/devices", {"name": "폰"})
        world.basic = basic("alice", d["password"])
    return world.client.request(method, f"/calendar/dav/{path}", headers={**world.basic, "Content-Type": "text/calendar"}, content=body)


def test_a_phone_rings_by_the_sites_alarms_and_the_site_by_a_phones(world):
    e = world.ask("POST", "/events", {"summary": "회의", "start": "2026-11-05T00:00:00Z", "alarms": [10]})
    at_ = f"alice/{e['cal']}/{e['id']}.ics"
    got = dav(world, "GET", at_).text
    assert "BEGIN:VALARM\r\nACTION:DISPLAY\r\nDESCRIPTION:Reminder\r\nTRIGGER:-PT10M\r\nEND:VALARM\r\nEND:VEVENT" in got
    assert dav(world, "PUT", at_, got.replace("TRIGGER:-PT10M", "TRIGGER:-PT30M\r\nX-MINE:1")).status_code in (201, 204)
    assert world.ask("GET", f"/events/{e['id']}")["alarms"] == [30] and "X-MINE:1" in dav(world, "GET", at_).text
    assert dav(world, "PUT", at_, got.split("BEGIN:VALARM")[0] + "END:VEVENT\r\nEND:VCALENDAR\r\n").status_code in (201, 204)
    assert world.ask("GET", f"/events/{e['id']}")["alarms"] == []  # taken off there, off here
    # whoever has a feed's address reads the events, and none of when their person wants to be told
    world.ask("PATCH", f"/events/{e['id']}", {"alarms": [10]})
    feed = world.ask("POST", "/feeds", {"name": "x", "cals": []})
    assert "회의" in (text := world.client.get(f"/calendar/feed/{feed['token']}.ics").text) and "VALARM" not in text


def test_a_to_dos_alarm_counts_from_what_the_phone_is_told(world):
    x = world.ask("POST", "/tasks", {"text": "보고서", "day": "2026-11-03", "due": "2026-11-05", "alarms": [-540]})
    got = dav(world, "GET", f"alice/tasks/{x['id']}.ics").text
    assert "DTSTART;VALUE=DATE:20261103" in got and "TRIGGER;RELATED=END:PT9H" in got   # of the day it is due, not of the one it is meant for
    world.ask("PATCH", f"/tasks/{x['id']}", {"due": ""})
    got = dav(world, "GET", f"alice/tasks/{x['id']}.ics").text
    assert "DUE" not in got and "RELATED" not in got


# ── what stands ──


def test_it_stands_from_its_time_until_the_thing_is_over(world):
    world.ask("POST", "/events", {"summary": "회의", "start": "2026-11-05T05:00:00Z", "alarms": [10]})
    world.put_down("2026-11-01T00:00+09:00")
    assert world.look("2026-11-05T13:49:55+09:00") == []
    assert world.look("2026-11-05T13:50+09:00") == [("alice", "calendar.alarms", ["14:00 회의"])]
    said = world.said[-1][2][0]
    assert said["of"].startswith("event:") and said["until"] == at("2026-11-05T15:00+09:00").timestamp() and said["text"]["en"] == "14:00 회의"
    assert world.look("2026-11-05T14:59+09:00") == []                                    # the same, and it is not said again
    assert world.look("2026-11-05T15:00+09:00") == [("alice", "calendar.alarms", [])]    # over
    assert world.look("2026-11-05T15:01+09:00") == []


def test_what_is_done_deleted_or_moved_does_not_ring(world):
    one, two, three = (world.ask("POST", "/tasks", {"text": x, "due": "2026-11-05", "due_at": "2026-11-05T05:00:00Z", "alarms": [0]}) for x in ("하나", "둘", "셋"))
    gone = world.ask("POST", "/events", {"summary": "취소된 것", "start": "2026-11-05T05:00:00Z", "alarms": [0]})
    world.ask("PATCH", f"/tasks/{one['id']}", {"done": True})
    world.ask("PATCH", f"/tasks/{two['id']}", {"due": "2026-11-06"})
    world.ask("DELETE", f"/events/{gone['id']}")
    world.put_down("2026-11-01T00:00+09:00")
    assert world.look("2026-11-05T14:00+09:00") == [("alice", "todo.alarms", ["14:00 셋"])]
    world.ask("PATCH", f"/tasks/{three['id']}", {"done": True})                          # done after it rang: it stands no more
    assert world.look("2026-11-05T14:02+09:00") == [("alice", "todo.alarms", [])]
    assert world.look("2026-11-06T14:00+09:00") == [("alice", "todo.alarms", ["14:00 둘"])]
    assert world.look("2026-11-07T14:00+09:00") == [("alice", "todo.alarms", [])]        # a day, and it is left alone


def test_a_repeating_one_rings_each_time_but_the_ones_left_out(world):
    world.ask("POST", "/events", {"summary": "주간", "start": "2026-11-05T05:00:00Z", "rrule": "FREQ=WEEKLY", "exdates": ["2026-11-12T05:00:00Z"], "alarms": [1440, 10]})
    world.put_down("2026-11-01T00:00+09:00")
    assert world.look("2026-11-04T14:00+09:00") == [("alice", "calendar.alarms", ["내일 14:00 주간"])]
    assert world.look("2026-11-05T13:50+09:00") == [("alice", "calendar.alarms", ["14:00 주간"])]  # in the place of the one a day before
    assert world.look("2026-11-05T15:00+09:00") == [("alice", "calendar.alarms", [])]
    assert world.look("2026-11-12T13:50+09:00") == []
    assert world.look("2026-11-19T13:50+09:00") == [("alice", "calendar.alarms", ["14:00 주간"])]


def test_a_repeating_to_do_checked_off_rings_at_its_next_day(world):
    x = world.ask("POST", "/tasks", {"text": "물 주기", "due": "2026-11-05", "rrule": "FREQ=DAILY", "alarms": [-540]})
    world.ask("PATCH", f"/tasks/{x['id']}", {"done": True, "today": "2026-11-05"})
    world.put_down("2026-11-05T08:00+09:00")
    assert world.look("2026-11-05T09:00+09:00") == []
    assert world.look("2026-11-06T09:00+09:00") == [("alice", "todo.alarms", ["오늘 물 주기"])]


def test_an_alarm_that_had_passed_when_it_was_written_is_none(world):
    world.ask("POST", "/events", {"summary": "곧", "start": "2026-11-05T05:00:00Z", "alarms": [10, 2]})
    world.put_down("2026-11-05T13:55+09:00")
    assert world.look("2026-11-05T13:55:05+09:00") == []
    assert world.look("2026-11-05T13:58+09:00") == [("alice", "calendar.alarms", ["14:00 곧"])]


def test_a_projects_event_rings_for_its_members_and_its_to_do_for_who_has_it(world):
    lab = next(c for c in world.ask("GET", "/calendars")["calendars"] if c["kind"] == "group")
    world.ask("POST", "/events", {"cal": lab["id"], "summary": "세미나", "start": "2026-11-05T05:00:00Z", "alarms": [0]})
    world.ask("POST", "/tasks", {"text": "발표 준비", "group": "lab", "assignee": "bob", "due": "2026-11-05", "due_at": "2026-11-05T05:00:00Z", "alarms": [0]})
    world.ask("POST", "/tasks", {"text": "방 예약", "group": "lab", "due": "2026-11-05", "due_at": "2026-11-05T05:00:00Z", "alarms": [0]})
    world.put_down("2026-11-01T00:00+09:00")
    assert world.look("2026-11-05T14:00+09:00") == [
        ("alice", "calendar.alarms", ["14:00 세미나"]), ("alice", "todo.alarms", ["14:00 방 예약"]),
        ("bob", "calendar.alarms", ["14:00 세미나"]), ("bob", "todo.alarms", ["14:00 발표 준비", "14:00 방 예약"])]


def test_one_that_is_not_taken_is_said_again_and_after_a_start_everybody_is_said_to(world):
    world.ask("POST", "/events", {"summary": "회의", "start": "2026-11-05T05:00:00Z", "alarms": [0]})
    world.put_down("2026-11-01T00:00+09:00")
    world.answers.append(60.0)
    assert len(world.look("2026-11-05T14:00+09:00")) == 1 and world.look("2026-11-05T14:00:59+09:00") == []
    assert world.look("2026-11-05T14:01+09:00") == [("alice", "calendar.alarms", ["14:00 회의"])]
    # it stopped while that stood, and starts when it is over: the site is told that it stands no more
    again = world.new_clock()
    again.people = lambda: ["alice"]
    world.answers += [0.0, 60.0]
    assert world.look("2026-11-06T00:00+09:00", again) == [("alice", "calendar.alarms", []), ("alice", "todo.alarms", [])]
    assert world.look("2026-11-06T00:01+09:00", again) == [("alice", "todo.alarms", [])] and world.look("2026-11-06T00:02+09:00", again) == []


def test_what_the_site_says_no_to_of_one_keeps_nobody_else_from_being_told(world):
    lab = next(c for c in world.ask("GET", "/calendars")["calendars"] if c["kind"] == "group")
    world.ask("POST", "/events", {"cal": lab["id"], "summary": "세미나", "start": "2026-11-05T05:00:00Z", "alarms": [0]})
    world.put_down("2026-11-01T00:00+09:00")
    world.answers.append(10 * voice.AGAIN)
    both = [(uid, "calendar.alarms", ["14:00 세미나"]) for uid in ("alice", "bob")]
    assert world.look("2026-11-05T14:00+09:00") == both                     # alice's is refused, bob's taken
    assert world.look("2026-11-05T14:09+09:00") == [] and world.look("2026-11-05T14:10+09:00") == both[:1]


def test_it_runs_beside_the_service(world, monkeypatch):
    monkeypatch.setattr(alarms, "LOOK", 0.05)
    soon = datetime.now(timezone.utc) + timedelta(seconds=2)
    with world.client:
        world.ask("POST", "/events", {"summary": "곧", "start": fmt(soon, False), "alarms": [0]})
        until = time.monotonic() + 15
        while not any(xs for _, _, xs in world.said) and time.monotonic() < until:
            time.sleep(0.05)
    assert any("곧" in x["text"]["ko"] for _, _, xs in world.said for x in xs)


# ── the way to the site ──


def test_what_a_service_says_is_signed_for_the_person_and_waits_when_it_is_not_taken():
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    key, got, answer = Ed25519PrivateKey.generate(), [], [200]

    class Site(BaseHTTPRequestHandler):
        def do_PUT(self):  # noqa: N802
            got.append((self.path, dict(self.headers), json.loads(self.rfile.read(int(self.headers["content-length"])))))
            self.send_response(answer[0])
            self.send_header("content-length", "0")
            self.end_headers()

        def log_message(self, *a):
            pass

    there = HTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=there.serve_forever, daemon=True).start()
    v = voice.Voice("calendar", key, f"http://127.0.0.1:{there.server_port}", ISS)
    assert v.say("mina", "todo", "alarms", [{"id": "a", "text": "물음"}]) == 0.0
    path, heads, body = got[0]
    assert (path, body) == ("/notices/todo/alarms", {"standing": [{"id": "a", "text": "물음"}]})
    sent = {k.lower(): x for k, x in heads.items()}
    assert tokens.claims(key.public_key(), sent["authorization"].removeprefix("Bearer "), "calendar", f"{ISS}/notices")["sub"] == "mina"
    for answer[0], wait in ((503, voice.AGAIN), (404, 10 * voice.AGAIN)):
        assert v.say("mina", "todo", "alarms", []) == wait
    there.shutdown()
    there.server_close()
    assert v.say("mina", "todo", "alarms", []) == voice.AGAIN


def test_a_service_with_no_key_yet_goes_on_without(tmp_path):
    assert voice.speaking("calendar", str(SITE), ISS) is None
