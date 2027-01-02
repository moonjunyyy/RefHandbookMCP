"""What people are told of in their browsers (portal/notices.py, docs/notices.md): only what was not there before, only where
they said, and read by that browser alone (portal/webpush.py). The push service is a function here; the browser is the other half
of RFC 8291, written anew."""

import json
import struct
import time

import jwt
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi.testclient import TestClient

from portal import apps, declared, notices, shelf, site, tokens, webpush
from portal.config import Settings
from portal.facts import facts
from portal.webpush import b64u, unb64u

from .conftest import SITE

ISS = "https://www.m00nny.kr"
API = notices.API
WAITS = "/notices/refhandbook/waits"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1"


def point(key):
    return key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


class Phone:
    """A browser that registered: its address at a push service, and what comes to it, read."""

    def __init__(self, name, host="web.push.apple.com"):
        self.key, self.auth, self.endpoint = ec.generate_private_key(ec.SECP256R1()), b"0123456789abcdef", f"https://{host}/{name}"
        self.got, self.heads, self.says = [], [], [(201, {}, "")]

    @property
    def gives(self):
        return {"endpoint": self.endpoint, "keys": {"p256dh": b64u(point(self.key)), "auth": b64u(self.auth)}}

    def read(self, body):
        hkdf = lambda salt, secret, info, n: HKDF(hashes.SHA256(), n, salt, info).derive(secret)  # noqa: E731
        salt, (size, n) = body[:16], struct.unpack(">IB", body[16:21])
        theirs, sealed = body[21:21 + n], body[21 + n:]
        assert size == 4096 and len(body) <= 4096
        shared = self.key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))
        secret = hkdf(self.auth, shared, b"WebPush: info\0" + point(self.key) + theirs, 32)
        plain = AESGCM(hkdf(salt, secret, b"Content-Encoding: aes128gcm\0", 16)).decrypt(hkdf(salt, secret, b"Content-Encoding: nonce\0", 12), sealed, None)
        assert plain[-1:] == b"\x02"
        return json.loads(plain[:-1])


@pytest.fixture
def world(tmp_path):
    class World:
        signin, book, cal = (Ed25519PrivateKey.generate() for _ in range(3))
        phones, groups = {}, {"mina": {"users"}}

        def post(self, url, headers, body):
            p = self.phones[url]
            p.heads.append(headers)
            status = p.says.pop(0) if len(p.says) > 1 else p.says[0]
            if status[0] < 300:
                p.got.append(p.read(body)["notification"])
            return status

        def phone(self, uid="mina", name="a", **kw):
            p = Phone(name, **kw)
            self.phones[p.endpoint] = p
            r = self.ask("POST", "/devices", p.gives, uid)
            assert r.status_code == 201, r.text
            p.id = r.json()["id"]
            return p

        def ask(self, method, path="", data=None, uid="mina", lang="ko", **headers):
            return self.client.request(method, API + path, json=data, headers={
                "x-auth-token": tokens.issue(self.signin, ISS, "site", uid), "x-requested-with": "fetch", "origin": ISS, "user-agent": IPHONE, "accept-language": lang, **headers})

        def say(self, *things, uid="mina", key=None, role="handbook", aud=f"{ISS}/notices", at=WAITS, status=200):
            r = self.client.put(at, json={"standing": [x if isinstance(x, dict) else {"id": x, "text": f"물음 {x}"} for x in things]},
                                headers={"authorization": f"Bearer {tokens.issue(key or self.book, role, aud, uid)}", "x-requested-with": "fetch"})
            assert r.status_code == status, r.text
            return r.json()

    w = World()
    s = Settings(session_secret="x" * 40, audit_log=str(tmp_path / "a.log"), sso_issuer=ISS, site_file=str(SITE), push_hosts=("push.apple.com", "fcm.googleapis.com"))
    w.vapid = webpush.Vapid(tmp_path / "push-vapid.pem", ISS)
    groups_of = lambda uid: w.groups.get(uid, set())  # noqa: E731
    w.notices = notices.Notices(":memory:", s.site(), origin=ISS, title="M00NNY.KR", vapid=w.vapid, hosts=s.push_hosts, groups_of=groups_of, transport=w.post, background=False)
    w.client = TestClient(apps.create_app(s, apps.Store(":memory:"), w.signin.public_key(), groups_of=groups_of, told=w.notices,
                                          offered=shelf.Shelf(":memory:", s.site(), facts(str(SITE))), key_of={"handbook": w.book.public_key(), "calendar": w.cal.public_key()}.get))
    return w


# ── the message ──


def test_a_message_is_encrypted_as_the_standard_does_it():
    """RFC 8291, Appendix A: its keys, its salt, its body."""
    key = ec.derive_private_key(int.from_bytes(unb64u("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw")), ec.SECP256R1())
    to = webpush.Browser("https://push.example.net/x", "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4", "BTBZMqHH6r4Tts7J_aSIgg")
    assert b64u(webpush.encrypt(b"When I grow up, I want to be a watermelon", to, key, unb64u("DGv6ra1nlYgDCS1FRnbzlw"))) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")
    assert len(webpush.encrypt(b"x" * webpush.SAYS_MAX, to)) == webpush.RECORD
    with pytest.raises(webpush.PushError):
        webpush.encrypt(b"x" * (webpush.SAYS_MAX + 1), to)


def test_it_goes_to_the_push_services_of_the_site_file_and_nowhere_else():
    hosts = ("push.apple.com", "fcm.googleapis.com")
    yes = ["https://web.push.apple.com/Q1", "https://fcm.googleapis.com/fcm/send/abc", "https://fcm.googleapis.com:443/x"]
    no = ["http://fcm.googleapis.com/x", "https://fcm.googleapis.com:8443/x", "https://evil.example/x", "https://push.apple.com.evil.example/x", "https://notpush.apple.com.",
          "https://a@fcm.googleapis.com/x", "https://127.0.0.1/x", "file:///etc/passwd", "", "https://fcm.googleapis.com:x/", "https://xpush.apple.com/x"]
    assert [webpush.allowed(u, hosts) for u in yes] == [True] * 3
    assert [u for u in no if webpush.allowed(u, hosts)] == []


def test_the_sites_key_is_made_once_on_the_host_and_signs_for_hours(tmp_path):
    at = tmp_path / "k.pem"
    v = webpush.Vapid(at, ISS)
    assert not at.exists()
    said = v.signature("https://web.push.apple.com/Q1")
    assert at.stat().st_mode & 0o777 == 0o600 and [p.name for p in tmp_path.iterdir()] == ["k.pem"]
    assert v.signature("https://web.push.apple.com/Q2") == said != v.signature("https://fcm.googleapis.com/x")
    t, k = (x.split("=", 1)[1] for x in said.removeprefix("vapid ").split(", "))
    assert k == webpush.Vapid(at, ISS).public == v.public and len(unb64u(k)) == 65
    c = jwt.decode(t, v.key().public_key(), algorithms=["ES256"], audience="https://web.push.apple.com", options={"require": ["exp", "sub"]})
    assert c["sub"] == ISS


# ── who is told of what ──


def test_only_what_is_new_is_told_and_what_is_settled_is_known_to_be(world):
    p = world.phone()
    assert world.say("ask:1") == {"new": 1, "told": 1}
    assert world.say("ask:1") == {"new": 0, "told": 0}  # said again, it does not ring again
    n = p.got[0]
    assert (n["title"], n["body"], n["navigate"], n["tag"], n["renotify"], n["lang"]) == ("답을 기다리는 것", "물음 ask:1", f"{ISS}/approvals", "refhandbook.waits", True, "ko")
    assert world.ask("GET", "/standing").json() == {"refhandbook.waits": ["ask:1"]}
    assert world.say("ask:3", "ask:2", "ask:1") == {"new": 2, "told": 1}  # two at once are one notification
    assert p.got[1]["body"] == "물음 ask:3 그리고 1건 더" and p.got[1]["data"]["ids"] == ["ask:3", "ask:2"]
    assert world.say("ask:2") == {"new": 0, "told": 0} and world.ask("GET", "/standing").json() == {"refhandbook.waits": ["ask:2"]}
    assert world.say() == {"new": 0, "told": 0} and world.ask("GET", "/standing").json() == {}
    assert len(p.got) == 2 and p.heads[0]["TTL"] == str(notices.KEEP) and len(p.heads[0]["Topic"]) == 32 and p.heads[0]["Content-Encoding"] == "aes128gcm"


def test_one_thing_opens_its_own_page_and_several_the_kinds(world):
    p = world.phone()
    run = {"id": "run:1", "text": {"ko": "실행", "en": "A run"}, "href": "/approvals/runs/run:1"}
    world.say(run)
    world.say(run, "ask:1", "ask:2")
    assert [n["navigate"] for n in p.got] == [f"{ISS}/approvals/runs/run:1", f"{ISS}/approvals"]
    world.say({**run, "id": "x", "href": "//evil.example/"}, status=400)


def test_of_a_kind_whose_things_have_one_each_none_takes_the_place_of_another(world):
    p, now = world.phone(), time.time()
    ring = lambda *ids, **more: world.say(*({"id": f"event:{i}:1", "of": f"event:{i}", "text": f"회의 {i}", **more} for i in ids), key=world.cal, role="calendar", at="/notices/calendar/alarms")  # noqa: E731
    assert ring("a", "b", until=now + 600) == {"new": 2, "told": 1}
    assert [(n["body"], n["navigate"], n["tag"], n["data"]) for n in p.got] == [
        (f"회의 {i}", f"{ISS}/calendar?e={i}", f"calendar.alarms.event:{i}:1", {"of": "calendar.alarms", "ids": [f"event:{i}:1"]}) for i in "ab"]
    assert all(590 <= int(h["TTL"]) <= 600 for h in p.heads) and len({h["Topic"] for h in p.heads}) == 2  # over by then: a phone that comes back later is not told
    p.got.clear()
    ring(*"abcdefgh")
    assert [n["body"] for n in p.got] == ["회의 c", "회의 d", "회의 e", "회의 f", "회의 g 그리고 1건 더"] and p.got[-1]["navigate"] == f"{ISS}/calendar"
    ring("z", of="nothing:z")
    assert p.got[-1]["navigate"] == f"{ISS}/calendar" and p.heads[-1]["TTL"] == str(notices.KEEP)


def test_a_thing_may_be_called_anything(world):
    """A phone names the events it makes, a person the containers they ask for."""
    p, long = world.phone(), "event:" + "0123456789ABCDEF" * 9
    assert world.say(long, "승인 하나")["new"] == 2 and world.say(long, "승인 하나")["new"] == 0
    (n,), stands = p.got, world.ask("GET", "/standing").json()["refhandbook.waits"]
    assert set(n["data"]["ids"]) == set(stands) and len(stands) == 2 and all(notices.ID.fullmatch(i) for i in stands)
    for wrong in ({"text": "x"}, {"id": "", "text": "x"}, {"id": "x" * 1001, "text": "x"}, {"id": "a", "href": "https://elsewhere.example/"}):
        world.say(wrong, status=400)


def test_what_stood_before_a_browser_registered_does_not_ring_in_it(world):
    world.say("ask:1", "ask:2")
    p = world.phone()
    world.say("ask:3", "ask:1", "ask:2")
    assert [n["body"] for n in p.got] == ["물음 ask:3"]


def test_a_kind_is_turned_off_for_the_person_and_on_again(world):
    p = world.phone()
    assert world.ask("PUT", "/kinds/refhandbook/waits", {"on": False}).json() == {"on": False}
    assert world.say("ask:1") == {"new": 1, "told": 0}
    assert [(k["app"], k["on"]) for k in world.ask("GET").json()["kinds"] if not k["on"]] == [("refhandbook", False)]
    world.ask("PUT", "/kinds/refhandbook/waits", {"on": True})
    world.say("ask:1", "ask:2")
    assert [n["body"] for n in p.got] == ["물음 ask:2"]  # what came meanwhile is not told after
    assert world.ask("PUT", "/kinds/refhandbook/no", {"on": True}).status_code == 404 and world.ask("PUT", "/kinds/refhandbook/waits", {"on": "no"}).status_code == 400


def test_a_browser_may_be_told_that_there_is_something_and_not_what(world):
    a, b = world.phone(), world.phone(name="b")
    assert world.ask("PATCH", f"/devices/{a.id}", {"bare": True}).json() == {"bare": True}
    world.say({"id": "ask:1", "text": "비밀"})
    assert a.got[0]["body"] == "1건이 있습니다. 눌러서 보세요." and b.got[0]["body"] == "비밀"
    assert "비밀" not in json.dumps(a.got, ensure_ascii=False)


def test_each_browser_reads_its_own_language(world):
    p = world.phone()
    assert world.ask("PUT", f"/devices/{p.id}", p.gives, lang="en").status_code == 200
    world.say({"id": "r", "text": {"ko": "실행 요청", "en": "Asks for a run"}})
    assert (p.got[0]["title"], p.got[0]["body"], p.got[0]["lang"]) == ("Waiting on you", "Asks for a run", "en")


def test_people_are_told_of_an_app_they_may_open(world, monkeypatch):
    p = world.phone()
    a, n = world.notices.kind("refhandbook", "waits")
    from dataclasses import replace

    monkeypatch.setattr(world.notices, "site", replace(world.notices.site, apps=(replace(a, groups=("lab",)),)))
    assert world.say("ask:1") == {"new": 1, "told": 0} and world.ask("GET").json()["kinds"] == []
    world.groups["mina"] = {"lab"}
    world.say("ask:2", "ask:1")
    assert [n["body"] for n in p.got] == ["물음 ask:2"]


# ── the browsers ──


def test_a_browser_is_the_persons_who_registered_it_last(world):
    p = world.phone()
    assert world.ask("GET").json()["devices"][0]["label"] == "Safari · iPhone"
    assert world.ask("POST", "/devices", p.gives).json()["id"] == p.id  # pressed again: the same one
    world.groups["joon"] = {"users"}
    other = world.ask("POST", "/devices", p.gives, "joon").json()["id"]
    assert other != p.id and world.ask("GET").json()["devices"] == [] and [d["id"] for d in world.ask("GET", uid="joon").json()["devices"]] == [other]
    for method, path, data in (("PUT", "", p.gives), ("PATCH", "", {"bare": True}), ("DELETE", "", None), ("POST", "/try", {})):
        assert world.ask(method, f"/devices/{other}{path}", data).status_code == 404  # and not mina's to touch
    world.say("ask:1")
    assert p.got == []


def test_one_that_was_taken_off_elsewhere_does_not_come_back_by_itself(world):
    p = world.phone()
    assert world.ask("DELETE", f"/devices/{p.id}").status_code == 200
    assert world.ask("PUT", f"/devices/{p.id}", p.gives).status_code == 404
    world.say("ask:1")
    assert p.got == []


def test_a_browser_whose_address_changed_is_the_same_device(world):
    p, q = world.phone(), Phone("new")
    world.phones[q.endpoint] = q
    world.ask("PATCH", f"/devices/{p.id}", {"bare": True})
    assert world.ask("PUT", f"/devices/{p.id}", q.gives).status_code == 200
    world.say("ask:1")
    assert p.got == [] and len(q.got) == 1 and [d["bare"] for d in world.ask("GET").json()["devices"]] == [True]


def test_one_that_is_gone_is_forgotten_and_one_that_fails_says_why(world, monkeypatch):
    monkeypatch.setattr(world.notices._over, "wait", lambda s: False)
    gone, slow, bad = world.phone(name="gone"), world.phone(name="slow"), world.phone(name="bad")
    gone.says, slow.says, bad.says = [(410, {}, "")], [(429, {"retry-after": "3"}, ""), (503, {}, ""), (201, {}, "")], [(403, {}, '{"reason":"BadJwtToken"}')]
    world.say("ask:1")
    left = {d["id"]: d for d in world.ask("GET").json()["devices"]}
    assert set(left) == {slow.id, bad.id} and len(slow.got) == 1 and len(bad.heads) == 1  # no use in trying that one again
    assert left[slow.id]["failed"] == "" and left[slow.id]["told"] and left[bad.id]["failed"] == '403 {"reason":"BadJwtToken"}' and left[bad.id]["told"] is None


def test_one_is_tried_and_says_what_came_of_it(world):
    p = world.phone()
    assert world.ask("POST", f"/devices/{p.id}/try", {}).json() == {"ok": True}
    assert (p.got[0]["title"], p.got[0]["navigate"]) == ("M00NNY.KR", f"{ISS}/settings#notices") and "tag" not in p.got[0] and "Topic" not in p.heads[0]
    p.says = [(500, {}, "no")]
    r = world.ask("POST", f"/devices/{p.id}/try", {})
    assert r.status_code == 502 and "500 no" in r.json()["error"]["message"] and len(p.heads) == 2
    p.says = [(404, {}, "")]
    assert world.ask("POST", f"/devices/{p.id}/try", {}).status_code == 404 and world.ask("GET").json()["devices"] == []


def test_what_is_not_a_browsers_is_refused(world):
    good = Phone("a").gives
    for wrong in ({**good, "endpoint": "https://127.0.0.1:8090/x"}, {**good, "keys": {**good["keys"], "auth": "AAAA"}}, {**good, "keys": {**good["keys"], "p256dh": b64u(b"\x04" + b"\0" * 64)}},
                  {"endpoint": good["endpoint"]}, {**good, "keys": {**good["keys"], "p256dh": "*"}}):
        assert world.ask("POST", "/devices", wrong).status_code == 400
    assert world.ask("GET").json()["devices"] == []


def test_a_person_has_so_many_and_the_one_not_seen_for_longest_goes(world):
    first = world.phone(name="0")
    for i in range(1, notices.DEVICES_MAX + 1):
        world.phone(name=str(i))
    left = [d["id"] for d in world.ask("GET").json()["devices"]]
    assert len(left) == notices.DEVICES_MAX and first.id not in left


# ── who may speak, and who may ask ──


def test_only_the_service_that_answers_an_app_speaks_of_it(world):
    world.say("x", key=Ed25519PrivateKey.generate(), status=401)
    world.say("x", role="calendar", status=401)
    world.say("x", aud=f"{ISS}/auth/exchange", status=401)  # a signature for the exchange is not one for this
    world.say("x", at="/notices/calendar/waits", status=401)  # the calendar's, which has no key here
    world.say("x", at="/notices/refhandbook/other", status=404)
    world.say("x", at="/notices/nobody/waits", status=401)
    assert world.client.put(WAITS, json={"standing": []}, headers={"x-requested-with": "fetch", "x-auth-token": tokens.issue(world.signin, ISS, "site", "mina")}).status_code == 401
    assert world.ask("GET", "/standing").json() == {}
    f = facts(str(SITE))
    assert [notices.speaker(world.notices.site, f, a) for a in ("refhandbook", "calendar", "todo", "mail", "site", "nobody")] == ["handbook", "calendar", "calendar", "mail", "", ""]


def test_nobody_but_the_person_and_no_model_of_theirs(world):
    assert world.client.get(API).status_code == 401
    acting = tokens.issue(world.signin, ISS, "site", "mina", act={"sub": "handbook"}, scope="read write", app="site")
    assert world.ask("GET", **{"x-auth-token": acting}).status_code == 401
    assert world.ask("POST", "/devices", Phone("a").gives, **{"x-requested-with": ""}).status_code == 403
    assert world.ask("POST", "/devices", Phone("a").gives, origin="https://evil.example").status_code == 403


def test_a_site_that_names_no_push_service_offers_none(world):
    world.notices.hosts = ()
    assert world.ask("GET").json() == {"here": False, "kinds": [], "devices": []} and not world.vapid.path.exists()
    assert world.ask("POST", "/devices", Phone("a").gives).status_code == 400


# ── the declaration ──


def test_a_notice_is_declared_with_its_words_and_the_page_it_opens():
    app = lambda notice, words: site.one(declared.app_of({"id": "x", "service": "calendar", "notice": notice, "ko": {"title": "엑스", "notice": words}}), facts(str(SITE)))  # noqa: E731
    n = app({"due": "/x?d=1"}, {"due": {"title": "때", "description": "정한 시각"}}).notices[0]
    assert (n.name, n.href, n.title, n.text("title", "en")) == ("due", "/x?d=1", "때", "때")
    assert not n.each and app({"due": {"href": "/x", "each": True}}, {"due": {"title": "때"}}).notices[0].each
    for notice, words in (({"due": "/x"}, {}), ({"due": {"href": "/x", "every": True}}, {"due": "때"}), ({"due": {"each": True}}, {"due": "때"}), ({"due": {"href": "/x", "each": 1}}, {"due": "때"}), ({}, {"due": "때"}), ({"due": "x"}, {"due": "때"}), ({"due": "//x"}, {"due": "때"}), ({"Due": "/x"}, {"Due": "때"}), ({"due": "/{id}"}, {"due": "때"})):
        with pytest.raises(site.SiteError):
            app(notice, words)
    with pytest.raises(shelf.ShelfError, match="notice"):  # one handed in has no service to speak for it
        shelf.Shelf(":memory:", site.Site(), facts(str(SITE))).draft("mina", 'id = "lab"\nmodule = "app.js"\n[notice]\nx = "/"\n[ko]\ntitle = "랩"\n[ko.notice]\nx = "엑스"\n', "")
