"""To-dos with their own days, repeats and what lies under them, the links between a to-do, an event and a note
(portal/todo.py), and the to-dos over CalDAV as VTODOs (portal/vtodo.py)."""
import base64
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from fastapi.testclient import TestClient

from portal import todo, vtodo
from portal.caldav import DavError
from portal.calendar import Store, create_app
from portal.config import Settings

from .conftest import SITE
from .test_calendar import ISS, as_user, client, key, limited, post  # noqa: F401 — fixtures

V1 = "/calendar/api/v1"
TODAY = date.today()
D = lambda n: (TODAY + timedelta(days=n)).isoformat()  # noqa: E731


def add(client, h, **v):
    r = post(client, h, "tasks", {"text": "할 일", **v})
    assert r.status_code == 201, r.text
    return r.json()


def change(client, h, x, **v):
    r = post(client, h, f"tasks/{x['id']}", {"today": D(0), **v}, "patch")
    assert r.status_code == 200, r.text
    return r.json()


def listed(client, h, view="mine"):
    return client.get(f"{V1}/tasks", params={"list": view}, headers=h).json()["tasks"]


# ── the fields ───────────────────────────────────────────────────────────


def test_a_to_do_says_the_day_it_is_meant_for_and_the_day_it_is_due_apart(client, key):
    h = as_user(key)
    x = add(client, h, text="초록", day=D(1), due=D(3), due_at=f"{D(3)}T09:00:00Z", est=90, star=True, note="두 문단", state="doing")
    assert (x["day"], x["due"], x["due_at"], x["est"], x["star"], x["note"], x["state"]) == (
        D(1), D(3), f"{D(3)}T09:00:00Z", 90, True, "두 문단", "doing")
    y = change(client, h, x, due=D(5))
    assert y["due_at"] == f"{D(5)}T09:00:00Z" and y["day"] == D(1)  # the hour stays the hour
    y = change(client, h, x, due="")
    assert (y["due"], y["due_at"], y["day"]) == ("", "", D(1)) and y["seq"] == 2
    for bad in ({"due": "내일"}, {"due": "2026-02-30"}, {"day": "x"}, {"due_at": "2026-01-01T00:00:00Z"}, {"est": -1}, {"est": True},
                {"state": "later"}, {"rrule": "FREQ=HOURLY"}, {"star": 1}, {"parent": x["id"]}):
        assert post(client, h, f"tasks/{x['id']}", bad, "patch").status_code == 400, bad
    assert post(client, h, "tasks", {"text": "언젠가", "rrule": "FREQ=DAILY"}).status_code == 400  # a repeat counts from a day
    assert client.get(f"{V1}/tasks/{x['id']}", headers=as_user(key, "bob")).status_code == 404


def test_one_lies_under_another_one_level_deep_on_the_same_list(client, key):
    h = as_user(key)
    top = add(client, h, text="발표")
    a, b = add(client, h, text="그림", parent=top["id"]), add(client, h, text="글", parent=top["id"])
    assert post(client, h, "tasks", {"text": "더 아래", "parent": a["id"]}).status_code == 400
    assert post(client, h, f"tasks/{top['id']}", {"parent": add(client, h)["id"]}, "patch").status_code == 400  # it has some under it
    assert post(client, h, "tasks", {"text": "남의 것", "group": "lab", "parent": top["id"]}).status_code == 404
    change(client, h, a, done=True)
    assert change(client, h, top, done=True)["done_at"] > 0
    assert {x["text"] for x in listed(client, h) if x["done"]} == {"발표", "그림", "글"}  # done with what is under it
    change(client, h, b, done=False)
    assert client.post(f"{V1}/tasks/clear-done", headers=h).json() == {"removed": 1}  # 발표 has something open under it
    client.delete(f"{V1}/tasks/{top['id']}", headers=h)
    assert [x["text"] for x in listed(client, h)] == ["할 일"]


@pytest.mark.parametrize("rule, was, on, then, left", [
    ("FREQ=DAILY", 0, 0, 1, "FREQ=DAILY"), ("FREQ=DAILY", -5, 0, 1, "FREQ=DAILY"),   # left for five days: once, tomorrow
    ("FREQ=WEEKLY", 2, 0, 9, "FREQ=WEEKLY"), ("FREQ=WEEKLY", -2, 0, 5, "FREQ=WEEKLY"),  # done early, done late: the same weekday
    ("FREQ=DAILY;COUNT=3", 0, 0, 1, "FREQ=DAILY;COUNT=2"), ("FREQ=DAILY;COUNT=1", 0, 0, None, None)])
def test_a_repeating_one_stands_again_at_its_next_day(client, key, rule, was, on, then, left):
    h = as_user(key)
    x = add(client, h, text="물 주기", due=D(was), day=D(was - 1), due_at=f"{D(was)}T01:00:00Z", rrule=rule)
    under = add(client, h, text="큰 화분", parent=x["id"])
    change(client, h, under, done=True)
    y = change(client, h, x, done=True)
    if then is None:
        assert y["done"] and y["due"] == D(was)
        return
    assert (y["done"], y["due"], y["day"], y["due_at"], y["rrule"]) == (False, D(then), D(then - 1), f"{D(then)}T01:00:00Z", left)
    by = {(z["text"], z["done"]): z for z in listed(client, h)}
    assert by["물 주기", True]["due"] == D(was) and by["물 주기", True]["rrule"] == ""  # what was done stays, as it was done
    assert ("큰 화분", False) in by and ("큰 화분", True) not in by  # to do again, the next time


# ── time taken for one, and links ─────────────────────────────────────────


def block(client, h, x, **v):
    return post(client, h, f"tasks/{x['id']}/block", v)


def links(client, h, one):
    r = client.get(f"{V1}/links", params={"of": one}, headers=h)
    return [x["address"] for x in r.json()["links"]] if r.status_code == 200 else r.status_code


def test_time_taken_for_a_to_do_is_an_event_and_each_shows_the_other(client, key):
    h = as_user(key)
    x = add(client, h, text="초록 쓰기", est=90)
    r = block(client, h, x, start=f"{D(1)}T05:00:00Z", day=D(1))
    assert r.status_code == 201, r.text
    e, y = r.json()["event"], r.json()["task"]
    assert (e["summary"], e["start"], e["end"]) == ("초록 쓰기", f"{D(1)}T05:00:00Z", f"{D(1)}T06:30:00Z")
    assert y["day"] == D(1) and [b["id"] for b in y["blocks"]] == [e["id"]]
    seen = client.get(f"{V1}/events", params={"from": D(0), "to": D(3)}, headers=h).json()["events"]
    assert seen[0]["tasks"] == [{"id": x["id"], "text": "초록 쓰기", "done": False}]
    assert links(client, h, f"task:{x['id']}") == [f"event:{e['id']}"] and links(client, h, f"event:{e['id']}") == [f"task:{x['id']}"]
    assert block(client, h, x, start=f"{D(1)}T05:00:00Z", end=f"{D(1)}T04:00:00Z").status_code == 400
    assert block(client, h, x, start=f"{D(1)}T05:00:00Z", cal="g-none").status_code == 404
    client.delete(f"{V1}/events/{e['id']}", headers=h)
    assert links(client, h, f"task:{x['id']}") == []  # the time is given back: the link goes with it


def test_links_go_with_what_they_join_by_whichever_way_it_goes(client, key):
    h = as_user(key)
    cal = post(client, h, "calendars", {"name": "실험"}).json()["id"]
    x = add(client, h)
    block(client, h, x, start=f"{D(1)}T05:00:00Z", cal=cal)
    post(client, h, "links", {"a": f"task:{x['id']}", "b": "note:v1/Ideas/초록.md"})
    assert len(links(client, h, f"task:{x['id']}")) == 2
    client.delete(f"{V1}/calendars/{cal}", headers=h)  # its events go by the database's own cascade
    assert links(client, h, f"task:{x['id']}") == ["note:v1/Ideas/초록.md"]
    client.delete(f"{V1}/tasks/{x['id']}", headers=h)
    assert links(client, h, "note:v1/Ideas/초록.md") == []


def test_the_time_of_a_repeating_one_stays_with_the_time_it_was_for(client, key):
    h = as_user(key)
    x = add(client, h, text="정리", due=D(0), rrule="FREQ=WEEKLY")
    past = (datetime.now(timezone.utc) - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    e0 = block(client, h, x, start=past).json()["event"]["id"]
    e1 = block(client, h, x, start=f"{D(7)}T05:00:00Z").json()["event"]["id"]
    change(client, h, x, done=True)
    by = {z["done"]: [b["id"] for b in z["blocks"]] for z in listed(client, h)}
    assert by == {True: [e0], False: [e1]}


def test_a_link_shows_to_whoever_may_see_both_ends(client, key):
    alice, bob, carol = as_user(key), as_user(key, "bob"), as_user(key, "carol")
    x = add(client, alice, text="공동", group="lab")
    one = f"task:{x['id']}"
    e = block(client, alice, x, start=f"{D(1)}T05:00:00Z").json()["event"]["id"]  # on alice's own calendar
    assert post(client, alice, "links", {"a": one, "b": "note:v1/내 메모.md"}).status_code == 201
    assert post(client, alice, "links", {"a": "note:v2/회의록.md", "b": one, "group": "lab"}).status_code == 201
    assert links(client, alice, one) == [f"event:{e}", "note:v1/내 메모.md", "note:v2/회의록.md"]
    assert links(client, bob, one) == ["note:v2/회의록.md"]  # the project's note; not alice's own, nor her time
    assert next(z for z in listed(client, bob, "@lab"))["blocks"] == []
    assert links(client, carol, one) == 404
    assert links(client, bob, "note:v2/회의록.md") == [one] and links(client, bob, "note:v1/내 메모.md") == []
    assert client.delete(f"{V1}/links", params={"a": one, "b": "note:v1/내 메모.md"}, headers=bob).status_code == 404
    assert post(client, bob, "links", {"a": one, "b": f"event:{e}"}).status_code == 404
    assert post(client, carol, "links", {"a": "note:v1/a.md", "b": one}).status_code == 404
    assert client.delete(f"{V1}/links", params={"a": one, "b": "note:v1/내 메모.md"}, headers=alice).status_code == 204
    for a, b in (("note:v1/a.md", "note:v1/b.md"), (one, one), (one, "file:///etc"), (one, "note:v1/\n.md")):
        assert post(client, alice, "links", {"a": a, "b": b}).status_code == 400, (a, b)


def test_a_note_that_moved_keeps_its_links(client, key):
    h, bob = as_user(key), as_user(key, "bob")
    x, y = add(client, h), add(client, bob)
    for u, z in ((h, x), (bob, y)):
        assert post(client, u, "links", {"a": f"task:{z['id']}", "b": "note:v1/초안/a.md"}).status_code == 201
    assert post(client, h, "links/moved", {"from": "note:v1/초안/a.md", "to": "note:v1/초안/b.md"}).json() == {"moved": 1}
    assert links(client, h, f"task:{x['id']}") == ["note:v1/초안/b.md"] and links(client, bob, f"task:{y['id']}") == ["note:v1/초안/a.md"]
    assert post(client, h, "links/moved", {"from": "note:v1/초안/", "to": "note:v1/논문/"}).json() == {"moved": 1}
    assert links(client, h, f"task:{x['id']}") == ["note:v1/논문/b.md"]
    assert post(client, h, "links/moved", {"from": "note:v1/a/", "to": "note:v1/b.md"}).status_code == 400


# ── over CalDAV ───────────────────────────────────────────────────────────


@pytest.fixture
def phone(client, key):
    """alice's phone: requests with a device password."""
    d = post(client, as_user(key), "devices", {"name": "폰"}).json()
    auth = {"Authorization": "Basic " + base64.b64encode(f"alice:{d['password']}".encode()).decode()}

    def ask(method, path, body="", **h):
        return client.request(method, f"/calendar/dav/alice/{path}", content=body.encode(), headers={**auth, **h})
    return ask


def ical(*lines, uid="ABC-1"):
    return "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", "BEGIN:VTIMEZONE", "TZID:Asia/Seoul", "BEGIN:STANDARD", "DTSTART:19700101T000000",
                        "TZOFFSETFROM:+0900", "TZOFFSETTO:+0900", "END:STANDARD", "END:VTIMEZONE", "BEGIN:VTODO", f"UID:{uid}",
                        "DTSTAMP:20261227T000000Z", *lines, "END:VTODO", "END:VCALENDAR", ""])


REMINDER = ical("SUMMARY:우유 사기", "DUE;TZID=Asia/Seoul:20261230T080000", "DTSTART;TZID=Asia/Seoul:20261230T080000", "PRIORITY:1",
                "X-APPLE-SORT-ORDER:7", "BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:알림", "TRIGGER;VALUE=DATE-TIME:20261229T230000Z", "END:VALARM",
                "STATUS:NEEDS-ACTION")


def test_the_lists_are_collections_of_to_dos_beside_the_calendars(client, key, phone):
    r = phone("PROPFIND", "", '<propfind xmlns="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><prop><displayname/><c:supported-calendar-component-set/></prop></propfind>', Depth="1")
    kinds = dict(re.findall(r"<D:href>/calendar/dav/alice/([^<]+)/</D:href>.*?<C:comp name=\"(\w+)\"/>", r.text))
    assert {k: v for k, v in kinds.items() if v == "VTODO"} == {"tasks": "VTODO", "tasks.lab": "VTODO"}
    assert sorted(kinds.values()) == ["VEVENT", "VEVENT", "VTODO", "VTODO"]
    # one asks a calendar for to-dos, or a list for events: there are none
    ask = lambda comp: ('<c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop><d:getetag/></d:prop><c:filter>'  # noqa: E731
                        f'<c:comp-filter name="VCALENDAR"><c:comp-filter name="{comp}"/></c:comp-filter></c:filter></c:calendar-query>')
    add(client, as_user(key))
    assert phone("REPORT", "tasks/", ask("VTODO")).text.count("<D:response>") == 1
    assert phone("REPORT", "tasks/", ask("VEVENT")).text.count("<D:response>") == 0


def test_a_reminder_made_on_a_phone_stands_on_the_site_and_goes_back_as_it_was(client, key, phone):
    h = as_user(key)
    r = phone("PUT", "tasks/ABC-1.ics", REMINDER, **{"If-None-Match": "*"})
    assert r.status_code == 201 and r.headers["etag"] == '"0"', r.text
    x = listed(client, h)[0]
    assert (x["text"], x["due"], x["due_at"], x["day"], x["star"], x["id"]) == ("우유 사기", "2026-12-30", "2026-12-29T23:00:00Z", "", True, "ABC-1")
    back = phone("GET", "tasks/ABC-1.ics").text
    for line in ("UID:ABC-1", "DUE:20261229T230000Z", "PRIORITY:1", "X-APPLE-SORT-ORDER:7", "TRIGGER;VALUE=DATE-TIME:20261229T230000Z", "STATUS:NEEDS-ACTION"):
        assert f"{line}\r\n" in back, line
    # changed on the site: the phone's alarm goes with the hour
    change(client, h, x, due="2027-01-02", star=False, note="두 팩\n저지방")
    back = phone("GET", "tasks/ABC-1.ics").text
    assert "DUE:20270101T230000Z" in back and "TRIGGER;VALUE=DATE-TIME:20270101T230000Z" in back and "PRIORITY" not in back
    assert "DESCRIPTION:두 팩\\n저지방" in back
    change(client, h, x, due_at="")
    back = phone("GET", "tasks/ABC-1.ics").text
    assert "DUE;VALUE=DATE:20270102" in back and "VALARM" not in back and "X-APPLE-SORT-ORDER:7" in back
    # checked off on the phone, with the ETag it has
    etag = phone("GET", "tasks/ABC-1.ics").headers["etag"]
    done = back.replace("STATUS:NEEDS-ACTION", "STATUS:COMPLETED\r\nCOMPLETED:20261227T010000Z\r\nPERCENT-COMPLETE:100")
    assert phone("PUT", "tasks/ABC-1.ics", done, **{"If-Match": '"0"'}).status_code == 412
    assert phone("PUT", "tasks/ABC-1.ics", done, **{"If-Match": etag}).status_code == 204
    assert listed(client, h)[0]["done"] is True
    assert "STATUS:COMPLETED" in phone("GET", "tasks/ABC-1.ics").text


def test_a_change_on_the_site_reaches_the_phone_by_the_token_and_a_deletion_too(client, key, phone):
    h = as_user(key)
    sync = lambda token="": phone("REPORT", "tasks/", f'<sync-collection xmlns="DAV:"><sync-token>{token}</sync-token><prop><getetag/></prop></sync-collection>').text  # noqa: E731
    token = lambda text: re.search(r"<D:sync-token>([^<]+)<", text)[1]  # noqa: E731
    a, b = add(client, h, text="a"), add(client, h, text="b")
    first = sync()
    assert first.count("200 OK") == 2
    assert sync(token(first)).count("<D:response>") == 0
    change(client, h, a, text="a2")
    client.delete(f"{V1}/tasks/{b['id']}", headers=h)
    after = sync(token(first))
    assert f"{a['id']}.ics" in after and re.search(rf"{b['id']}\.ics</D:href><D:status>HTTP/1.1 404", after)


def test_a_repeat_checked_off_on_the_phone_is_read_again_by_it(client, key, phone):
    h = as_user(key)
    d = TODAY.strftime("%Y%m%d")
    r = phone("PUT", "tasks/R.ics", ical("SUMMARY:약", f"DUE;VALUE=DATE:{d}", f"DTSTART;VALUE=DATE:{d}", "RRULE:FREQ=DAILY", "STATUS:COMPLETED", uid="R"))
    assert r.status_code == 201 and "etag" not in r.headers  # not what it sent: the next one stands there
    by = {x["done"]: x for x in listed(client, h)}
    assert by[False]["id"] == "R" and by[False]["due"] == D(1) and by[True]["due"] == D(0)
    assert phone("PUT", "tasks/S.ics", ical("SUMMARY:매시간", f"DUE;VALUE=DATE:{d}", "RRULE:FREQ=HOURLY", uid="S")).status_code == 403


def test_what_lies_under_one_may_come_before_it(client, key, phone):
    h = as_user(key)
    phone("PUT", "tasks/child.ics", ical("SUMMARY:그림", "RELATED-TO:P", uid="C"))
    assert listed(client, h)[0]["parent"] == ""
    assert "RELATED-TO;RELTYPE=PARENT:P" in phone("GET", "tasks/child.ics").text
    phone("PUT", "tasks/parent.ics", ical("SUMMARY:발표", uid="P"))
    assert {x["text"]: x["parent"] for x in listed(client, h)} == {"그림": "parent", "발표": ""}
    text = phone("GET", "tasks/child.ics").text
    assert text.count("RELATED-TO;RELTYPE=PARENT:P") == 1


def test_a_projects_list_is_every_members_on_their_phones(client, key, phone):
    bob = as_user(key, "bob")
    assert phone("PUT", "tasks.lab/x1.ics", ical("SUMMARY:시약 주문", uid="x1")).status_code == 201
    x = listed(client, bob, "@lab")[0]
    assert x["text"] == "시약 주문" and x["group"] == "lab" and x["by"] == "alice"
    assert phone("PUT", "tasks/x1.ics", ical("SUMMARY:겹침", uid="x1")).status_code == 404  # one name, one place
    assert phone("GET", "tasks.other/x1.ics").status_code == 404
    assert phone("PUT", "tasks/e.ics", "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:e\r\nDTSTART:20261228T000000Z\r\nEND:VEVENT\r\nEND:VCALENDAR").status_code == 403
    assert phone("DELETE", "tasks.lab/x1.ics").status_code == 204 and listed(client, bob, "@lab") == []


def test_the_day_it_is_meant_for_goes_and_comes_back():
    x = todo.Task(id="a", uid="alice", text="글", done=False, due="2027-01-05", rank=1, created=0, updated=0, day="2027-01-03", state="doing")
    text = vtodo.write(x, "s", lambda i: i)
    assert "DTSTART;VALUE=DATE:20270103" in text and "STATUS:IN-PROCESS" in text
    got = vtodo.read(text)
    assert (got["due"], got["day"], got["state"], got["extra"]) == ("2027-01-05", "2027-01-03", "doing", "")
    x.day = "2027-01-09"  # later than it is due: the standard has no DTSTART after DUE
    text = vtodo.write(x, "s", lambda i: i)
    assert "DTSTART" not in text and vtodo.read(text)["day"] == "2027-01-09"
    with pytest.raises(DavError):
        vtodo.read("BEGIN:VCALENDAR\nEND:VCALENDAR")
    long = todo.Task(id="b", uid="alice", text="가" * 60, done=True, due="", rank=1, created=0, updated=0, done_at=1.7e9)
    assert all(len(ln.encode()) <= 75 for ln in vtodo.write(long, "s", lambda i: i).split("\r\n"))


# ── a store from before ───────────────────────────────────────────────────


def test_a_list_kept_before_this_opens_as_it_was(tmp_path, key):  # noqa: F811
    path = str(tmp_path / "calendar.db")
    db = sqlite3.connect(path)
    db.executescript("""CREATE TABLE tasks (id TEXT PRIMARY KEY, uid TEXT NOT NULL, text TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0,
        due TEXT NOT NULL DEFAULT '', rank REAL NOT NULL, created REAL NOT NULL, updated REAL NOT NULL, grp TEXT NOT NULL DEFAULT '',
        assignee TEXT NOT NULL DEFAULT '', updated_by TEXT NOT NULL DEFAULT '');
        INSERT INTO tasks VALUES ('t1', 'alice', '예전 것', 0, '2026-12-30', 3.0, 1.0, 2.0, '', '', 'alice');""")
    db.commit()
    db.close()
    s = Store(path)
    x = s.tasks_of("alice")[0]
    assert (x.id, x.text, x.due, x.rank, x.day, x.star, x.seq, x.ver) == ("t1", "예전 것", "2026-12-30", 3.0, "", False, 0, 0)
    # a phone that asks from the beginning is told of it
    app = create_app(Settings(session_secret="x" * 40, audit_log=str(tmp_path / "a.log"), sso_issuer=ISS, site_file=str(SITE)), s, key.public_key(),
                     projects_of=lambda uid: set(), members_of=lambda g: [], rights_of=lambda uid, g: set())
    _, password = s.add_device("alice", "폰")
    r = TestClient(app).request("REPORT", "/calendar/dav/alice/tasks/", auth=("alice", password),
                                content='<sync-collection xmlns="DAV:"><sync-token/><prop><getetag/></prop></sync-collection>')
    assert "/calendar/dav/alice/tasks/t1.ics" in r.text


# ── what came of a plan ───────────────────────────────────────────────────


@pytest.fixture
def clock(monkeypatch):
    """The time as the to-dos' store reads it, moved on by hand."""
    class Clock:
        now = datetime.now(timezone.utc).timestamp() - 9 * 86400

        def __call__(self):
            return self.now

        def on(self, days=0.0, minutes=0.0):
            self.now += days * 86400 + minutes * 60
            return todo.instant(self.now)
    c = Clock()
    monkeypatch.setattr(todo, "time", SimpleNamespace(time=c))
    return c


def days_of(x, field):
    return [m["was"] for m in x["moved"] if m["field"] == field]


def test_the_days_a_to_do_had_before_are_kept_but_not_those_still_being_written(client, key, clock):
    h = as_user(key)
    x = add(client, h, day=D(-9), due=D(-5))
    clock.on(minutes=20)
    x = change(client, h, x, due=D(-6))  # put right while it was being written
    assert x["moved"] == []
    clock.on(1)
    x = change(client, h, x, day=D(-7))
    clock.on(1)
    x = change(client, h, x, day=D(-6), due=D(-3))
    assert days_of(x, "day") == [D(-9), D(-7)] and days_of(x, "due") == [D(-6)] and {m["by"] for m in x["moved"]} == {"alice"}
    x = change(client, h, x, day=D(0))
    assert days_of(x, "day") == [D(-9), D(-7)]  # still within the hour
    clock.on(1)
    assert days_of(change(client, h, x, day=D(4)), "day") == [D(-9), D(-7), D(0)]
    clock.on(minutes=1)
    x = change(client, h, x, day=D(0))  # and back, as an undo does: it was not moved
    assert days_of(x, "day") == [D(-9), D(-7)]
    assert days_of(change(client, h, x, day=D(1)), "day") == [D(-9), D(-7), D(0)]  # it stood long before that
    x = change(client, h, x, note="날은 그대로", due=D(-3))
    x = change(client, h, x, due="")  # taken away: that too is a plan that was changed
    assert days_of(x, "due") == [D(-6), D(-3)]
    clock.on(1)
    x = change(client, h, x, due=D(2))  # none stood: nothing was moved
    assert days_of(x, "due") == [D(-6), D(-3)] and listed(client, h)[0]["moved"] == x["moved"]
    for n in range(todo.MAX_MOVED + 5):
        clock.on(0.1)
        x = change(client, h, x, day=D(n))
    kept = days_of(x, "day")
    assert len(kept) == todo.MAX_MOVED and kept[0] == D(-9) and kept[-1] == D(todo.MAX_MOVED + 3)
    s = Store(":memory:")
    y = s.add_task("alice", "지울 것", D(0))  # what is kept of one goes with it
    clock.on(1)
    s.update_task(y.id, "alice", due=D(1))
    assert list(s.moved_of([y.id])) == [y.id] and s.delete_task(y.id) and s.moved_of([y.id]) == {}


def test_when_it_was_begun_is_when_it_was_put_to_doing_unless_the_person_says_another(client, key, clock):
    h = as_user(key)
    x = add(client, h)
    assert x["began"] == ""
    began = clock.on(1)
    assert change(client, h, x, state="doing")["began"] == began
    clock.on(minutes=10)
    assert change(client, h, x, state="")["began"] == ""  # pressed by mistake
    began = clock.on(1)
    change(client, h, x, state="doing")
    clock.on(1)
    change(client, h, x, state="")  # put down for a while: it was begun all the same
    clock.on(1)
    assert change(client, h, x, state="doing")["began"] == began
    said = todo.instant(clock.now - 6 * 86400)
    assert change(client, h, x, began=said)["began"] == said
    for bad in (todo.instant(clock.now + 7200), "어제", 3):
        assert post(client, h, f"tasks/{x['id']}", {"began": bad}, "patch").status_code == 400, bad
    x = change(client, h, x, done=True)
    clock.on(1)
    assert x["began"] == said and x["done_at"] and post(client, h, f"tasks/{x['id']}", {"began": todo.instant(clock.now)}, "patch").status_code == 400
    y = add(client, h, state="doing")
    assert y["began"] == todo.instant(clock.now)
    assert change(client, h, y, state="", done=True)["began"] == y["began"]  # done at once: it was begun


def test_what_came_of_a_repeating_one_stays_with_the_time_it_was_for(client, key, clock):
    h = as_user(key)
    x = add(client, h, due=D(-6), rrule="FREQ=DAILY")
    clock.on(1)
    change(client, h, x, due=D(-4), state="doing")
    clock.on(1)
    x = change(client, h, x, done=True)
    copy = next(y for y in listed(client, h) if y["done"])
    assert days_of(copy, "due") == [D(-6)] and copy["began"] and (x["began"], x["moved"], x["due"]) == ("", [], D(1))
    clock.on(1)
    assert days_of(change(client, h, x, due=D(3)), "due") == [D(1)]


def test_one_finished_on_a_phone_was_begun_when_it_was(client, key, phone, clock):
    h = as_user(key)
    x = add(client, h, state="doing")
    was = phone("GET", f"tasks/{x['id']}.ics").text
    clock.on(minutes=5)
    assert "STATUS:IN-PROCESS" in was and phone("PUT", f"tasks/{x['id']}.ics", was.replace("IN-PROCESS", "COMPLETED")).status_code < 300
    y = listed(client, h)[0]
    assert y["done"] and y["began"] == x["began"]


# ── several at once (docs/frame.md R19) ──────────────────────────────────


def test_several_are_changed_in_one_request_or_none_is(client, key):
    h, bob = as_user(key), as_user(key, "bob")
    a, b, c = (add(client, h, text=x, day=D(0)) for x in "abc")
    his = add(client, bob, text="his", day=D(0))
    r = post(client, h, "tasks/several", {"changes": [{"id": a["id"], "day": D(1)}, {"id": b["id"], "day": ""}], "remove": [c["id"]]})
    assert r.status_code == 200 and r.json()["removed"] == 1 and [(x["text"], x["day"]) for x in r.json()["tasks"]] == [("a", D(1)), ("b", "")]
    assert {x["text"]: x["day"] for x in listed(client, h)} == {"a": D(1), "b": ""}
    for bad, status in (({"changes": [{"id": a["id"], "day": D(2)}, {"id": his["id"], "day": D(2)}]}, 404), ({"changes": [{"id": a["id"], "day": D(2)}], "remove": [his["id"]]}, 404),
                        ({"changes": [{"id": a["id"], "day": D(2)}, {"id": b["id"], "day": "x"}]}, 400), ({}, 400), ({"changes": "a"}, 400), ({"remove": ["x"] * (todo.SEVERAL + 1)}, 400)):
        assert post(client, h, "tasks/several", bad).status_code == status, bad
    assert {x["text"]: x["day"] for x in listed(client, h)} == {"a": D(1), "b": ""} and len(listed(client, bob)) == 1
    daily = add(client, h, text="daily", day=D(0), rrule="FREQ=DAILY")
    [x] = post(client, h, "tasks/several", {"changes": [{"id": daily["id"], "done": True, "today": D(0)}]}).json()["tasks"]
    assert (x["done"], x["day"]) == (False, D(1))  # finished as one alone is: it stands again at its next day


def test_several_ask_for_the_right_that_one_alone_asks_for(limited, key):
    client, _ = limited
    bob = as_user(key, "bob")
    x, y = (add(client, bob, text=s, group="lab", day=D(0)) for s in "xy")
    r = post(client, bob, "tasks/several", {"changes": [{"id": y["id"], "day": D(1)}, {"id": x["id"], "assignee": "bob"}]})
    assert r.status_code == post(client, bob, f"tasks/{x['id']}", {"assignee": "bob"}, "patch").status_code == 403
    assert {(t["day"], t["assignee"]) for t in listed(client, bob, "@lab")} == {(D(0), "")}  # and none is changed
    r = post(client, as_user(key), "tasks/several", {"changes": [{"id": x["id"], "assignee": "bob"}]})
    assert r.status_code == 200 and r.json()["tasks"][0]["assignee"] == "bob"
