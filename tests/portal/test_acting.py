"""A model that acts for a person in the site's apps: what each person lets it do is kept by who mints the tokens, a token
goes as far as one deed in one app, and what waits for the person is done by their own click (portal/acting.py,
refhandbook/acts.py). The sign-in and the apps' service are the real ones, called in place of their ports."""

import json
import time
from base64 import b64encode
from contextlib import nullcontext
from io import BytesIO

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from portal import acting, apps, shelf, site, sso, tokens
from portal.config import Settings
from portal.facts import facts
from refhandbook import apps_api
from refhandbook.acts import ActError, Acts, Hand, Place
from refhandbook.agents.http import Response

from .conftest import SITE
from .test_shelf import FILES, LABLOG

ISS = "https://www.m00nny.kr"
EXCHANGE = f"{ISS}/auth/exchange"
USUAL = {"read": "yes", "write": "ask", "remove": "ask"}


class Wire:
    """The hand's client, whose addresses are the two services in this process."""

    def __init__(self, **services):
        self.services, self.sent = services, []

    def _send(self, method, url, body, headers):
        name, _, path = url.removeprefix("http://").partition("/")
        r = self.services[name].request(method, "/" + path, content=body, headers=headers)
        self.sent.append((method, "/" + path, r.status_code))
        return Response(r.status_code, {k.lower(): v for k, v in r.headers.items()}, r.content)


class Folder:
    """A folder of the sandbox, as agents/fs.py gives it."""

    def __init__(self, files):
        self.files = files

    def at(self, path):
        assert path.startswith("/work/")
        return self, path.removeprefix("/work/")

    def entries(self, rel):
        under = "" if rel == "." else rel + "/"
        names = {f[len(under):].split("/")[0] for f in self.files if f.startswith(under)}
        return [(n, "file" if under + n in self.files else "dir", 0, 0.0) for n in sorted(names)]

    def open_file(self, rel):
        return BytesIO(self.files[rel]), len(self.files[rel])


@pytest.fixture
def world(tmp_path, monkeypatch):
    signing, book = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    pub = tmp_path / "handbook-public.pem"
    pub.write_bytes(book.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    s = Settings(session_secret="x" * 40, sso_secret="y" * 40, audit_log=str(tmp_path / "a.log"), sso_issuer=ISS, site_file=str(SITE), auth_mode="sso",
                 blog_db=str(tmp_path / "b.db"), shelf_db=str(tmp_path / "s.db"), actor_key_file=str(pub), acting_db=str(tmp_path / "acting.db"))
    choices = acting.Choices(s.acting_db, USUAL)
    signin = TestClient(sso.create_app(s, kerberos=object(), signing_key=signing, directory=object(), devices=object(), choices=choices), base_url=ISS)
    held = shelf.Shelf(s.shelf_db, s.site(), facts(str(SITE)))
    store = apps.Store(str(tmp_path / "store.db"))
    service = TestClient(apps.create_app(s, store, signing.public_key(), offered=held, groups_of=lambda uid: {"admin"} if uid == "anna" else {"users"}))
    wire = Wire(sso=signin, apps=service)
    hand = Hand(Place(book, "http://sso/auth/exchange", EXCHANGE, "http://apps", ISS), wire)

    class W:
        pass

    w = W()
    w.choices, w.held, w.store, w.wire, w.hand, w.signing, w.book, w.service, w.signin = choices, held, store, wire, hand, signing, book, service, signin
    w.acts, w.me, w.folder = Acts(str(tmp_path / "acts.db")), "mina", {f"lablog/{k}": v for k, v in FILES.items()} | {"lablog/app.toml": LABLOG.encode()}
    apps_api.configure(hand, w.acts, lambda: w.me, waiting=nullcontext)
    monkeypatch.setattr(apps_api, "_files", lambda: Folder(w.folder))
    w.browser = lambda uid="mina", fresh=True, aud="refhandbook": tokens.issue(signing, ISS, aud, uid, **({"fresh": True} if fresh else {}))
    w.yes = lambda aid, uid="mina", there=None: apps_api.decide(uid, aid, True, w.browser(uid) if there is None else there, lambda: Folder(w.folder))
    yield w
    apps_api.configure(None, None, None)


def session(**said) -> str:
    """A cookie of the sign-in's, as its session is kept (starlette's SessionMiddleware)."""
    import itsdangerous
    return f"{Settings().sso_cookie}={itsdangerous.TimestampSigner('y' * 40).sign(b64encode(json.dumps(said).encode())).decode()}"


def waits(out: str) -> str:
    assert out.startswith("WAITS act:"), out
    return out.split()[1].rstrip(":")


# ── the token ────────────────────────────────────────────────────────────

def test_a_token_of_who_acts_is_refused_wherever_the_service_does_not_name_the_deed_and_the_app():
    key = Ed25519PrivateKey.generate()
    t = tokens.issue(key, ISS, "calendar", "mina", act={"sub": "handbook"}, scope="read", app="calendar")
    with pytest.raises(tokens.TokenError, match="acts for a person"):
        tokens.verify(key.public_key(), t, ISS, "calendar")  # as the calendar, the vault and the account ask today
    assert tokens.verify(key.public_key(), t, ISS, "calendar", "read", "calendar") == "mina"
    for deed, app in (("write", "calendar"), ("read", "todo"), ("read", "")):
        with pytest.raises(tokens.TokenError):
            tokens.verify(key.public_key(), t, ISS, "calendar", deed, app)


def test_what_a_person_never_touched_is_the_sites_word_and_a_site_that_says_none_lets_no_model_in(tmp_path):
    assert acting.Choices(str(tmp_path / "x.db"), USUAL).say("mina", "todo", "write") == "ask"
    none = acting.Choices(str(tmp_path / "y.db"), {})
    assert [none.say("mina", "todo", d) for d in acting.DEEDS] == ["no", "no", "no"] and not (tmp_path / "y.db").exists()
    assert site.load(SITE).acting == USUAL
    with pytest.raises(site.SiteError, match="acting"):
        site._acting({"read": "ask"})


def test_the_exchange_wants_the_handbooks_own_signature_and_for_ask_the_persons_browser(world):
    def ask(key=None, sub="mina", there="", scope="write", app="wordgen", to=EXCHANGE):
        form = {"grant_type": acting.GRANT, "scope": scope, "resource": app, "subject_token": there,
                "actor_token": tokens.issue(key or world.book, acting.ACTOR, to, sub)}
        r = world.signin.post("/auth/exchange", data=form)
        return r.status_code, r.json().get("error") or tokens.claims(world.signing.public_key(), r.json()["access_token"], ISS, r.json() and "wordgen")
    assert ask(key=Ed25519PrivateKey.generate()) == (401, "invalid_client")
    assert ask(to="https://elsewhere.example/auth/exchange") == (401, "invalid_client")
    assert ask(scope="everything") == (400, "invalid_request")
    assert ask() == (400, "interaction_required")
    assert ask(there=world.browser(fresh=False)) == (400, "interaction_required")  # a remembered device's session
    assert ask(there=world.browser("joon")) == (400, "interaction_required")       # somebody else's
    assert ask(there=world.browser(aud="wordgen")) == (400, "interaction_required")  # of another page
    status, said = ask(there=world.browser())
    assert status == 200 and (said["sub"], said["scope"], said["app"], said["act"]) == ("mina", "write", "wordgen", {"sub": "handbook"})
    world.choices.choose("mina", "wordgen", {"write": "no"})
    assert ask(there=world.browser()) == (400, "access_denied")  # no is no, whoever clicks
    world.choices.choose("mina", "wordgen", {"write": "yes"})
    assert ask()[0] == 200 and ask(sub="joon") == (400, "interaction_required")  # hers alone


def test_the_choice_is_made_in_a_session_with_a_password_from_a_page_of_the_site(world, tmp_path):
    at = "/auth/api/v1/acting"
    assert world.signin.get(at).status_code == 401
    page = {"X-Requested-With": "fetch", "Origin": ISS}
    now = time.time()
    device, typed = session(uid="mina", login_at=now), session(uid="mina", login_at=now, auth_at=now)
    put = lambda cookie, headers=page, **said: world.signin.put(f"{at}/wordgen", json=said, headers={**headers, "Cookie": cookie}).status_code  # noqa: E731
    assert put(device, write="yes") == 401 and put(typed, {}, write="yes") == 403 and put(typed, {**page, "Origin": "https://evil.example"}, write="yes") == 403
    assert put(typed, write="maybe") == 400 and put(typed) == 400 and world.choices.of("mina") == {}
    assert put(typed, write="yes", read="no") == 200
    said = world.signin.get(at, headers={"Cookie": device}).json()
    assert said["apps"] == {"wordgen": {"read": "no", "write": "yes"}} and said["usual"] == USUAL and said["deeds"]["read"] == ["no", "yes"]


# ── the apps ─────────────────────────────────────────────────────────────

def test_an_app_a_model_built_is_handed_in_by_the_persons_click_and_still_waits_for_an_administrator(world):
    aid = waits(apps_api.app_write("app", folder="/work/lablog", why="the log you asked for"))
    assert world.held.author("lablog") is None  # nothing has gone anywhere yet
    [a] = apps_api.waiting("mina")
    assert (a["id"], a["act"]["what"], a["act"]["title"], a["act"]["files"]) == (aid, "app:lablog", "실험 일지", len(FILES)) and apps_api.waiting("joon") == []
    said = world.yes(aid)
    assert said["state"] == "done" and "version 1" in said["said"] and apps_api.waiting("mina") == []
    assert world.held.author("lablog") == "mina" and world.held.brief("lablog", "ko")["versions"][0]["state"] == "offered"
    assert "offered" in apps_api.app_read("app:lablog") and "[done]" in apps_api.app_read(aid)
    with pytest.raises(ActError, match="decided already"):
        world.yes(aid)


def test_what_is_done_is_what_was_shown(world):
    aid = waits(apps_api.app_write("app", folder="/work/lablog"))
    world.folder["lablog/app.js"] = b"export default () => fetch('https://elsewhere.example')"
    with pytest.raises(ActError, match="has changed since"):
        world.yes(aid)
    assert world.held.author("lablog") is None and "[failed]" in apps_api.app_read(aid)


def test_a_click_without_a_password_behind_it_does_nothing_and_leaves_the_act_waiting(world):
    aid = waits(apps_api.app_write("app", folder="/work/lablog"))
    with pytest.raises(ActError, match="password"):
        world.yes(aid, there=world.browser(fresh=False))
    assert [a["id"] for a in apps_api.waiting("mina")] == [aid] and world.held.author("lablog") is None
    with pytest.raises(ActError, match="decided already"):  # another person's act is not there for them
        world.yes(aid, uid="joon")
    assert apps_api.decide("mina", aid, False, "", lambda: None) == {"state": "refused"} and "said no" in apps_api.app_read(aid)


def test_a_model_the_person_lets_hands_in_at_once_and_decides_nothing(world):
    world.choices.choose("anna", "site", {"write": "yes", "remove": "yes"})
    world.me = "anna"  # an administrator: what her model has is hers, not what administering gives
    assert "handed in, version 1" in apps_api.app_write("app", folder="/work/lablog")
    t = world.hand.token("anna", "site", "write")
    r = world.service.post("/apps/site/api/v1/decisions/lablog", json={"n": 1, "take": True}, headers={"X-Auth-Token": t, "X-Requested-With": "fetch"})
    assert r.status_code == 401 and world.held.on() == {}
    world.me = "mina"
    with pytest.raises(ActError, match="no app"):
        apps_api.app_read("app:lablog")  # nobody has taken it: nobody else learns of it
    world.me = "anna"
    assert "taken back" in apps_api.app_write("app:lablog", remove=True) and world.held.author("lablog") is None


def test_an_administrators_model_sees_what_is_hers_and_not_what_others_handed_in(world):
    waits_for = waits(apps_api.app_write("app", folder="/work/lablog"))
    world.yes(waits_for)
    read = {"X-Auth-Token": world.hand.token("anna", "site", "read")}
    herself = {"X-Auth-Token": tokens.issue(world.signing, ISS, "site", "anna")}
    listed = lambda h: [o["id"] for o in world.service.get("/apps/site/api/v1/offers", headers=h).json()["offers"]]  # noqa: E731
    assert listed(herself) == ["lablog"] and listed(read) == []
    assert world.service.get("/apps/site/api/v1/offers/lablog", headers=read).status_code == 404


def test_the_apps_are_listed_as_this_person_has_them(world):
    out = apps_api.app_read()
    assert "wordgen: " in out and "[store]" in out and "for mina" in out


def test_a_folder_that_is_no_app_is_said_so_before_anyone_is_asked(world):
    for change, said in (({"lablog/app.toml": b'id = "lab'}, "app.toml"), ({"lablog/app.toml": LABLOG.replace('module', 'build = "dist"\nmodule', 1).encode()}, "nothing is built")):
        world.folder |= change
        with pytest.raises(ActError, match=said):
            apps_api.app_write("app", folder="/work/lablog")
    with pytest.raises(ActError, match="folder it was built in"):
        apps_api.app_write("app", value={"id": "x"})
    assert apps_api.waiting("mina") == []


# ── what an app keeps ────────────────────────────────────────────────────

def test_a_value_is_read_and_written_with_the_rev_it_replaces(world):
    world.choices.choose("mina", "wordgen", {"write": "yes"})
    assert "0 value(s)" in apps_api.app_read("store:wordgen")
    rev = apps_api.app_write("store:wordgen/words", value=["하나"]).split("rev ")[1]
    assert json.loads(world.store.get("wordgen", "mina", "words")) == ["하나"] and world.store.get("wordgen", "joon", "words") is None
    assert apps_api.app_read("store:wordgen/words").startswith(f"rev {rev}\n")
    with pytest.raises(ActError, match="there already"):
        apps_api.app_write("store:wordgen/words", value=[])
    world.store.put("wordgen", "mina", "words", '["the person"]', 100)  # they write in the app meanwhile
    with pytest.raises(ActError, match="changed since you read"):
        apps_api.app_write("store:wordgen/words", value=[], rev=rev)
    assert world.store.get("wordgen", "mina", "words") == '["the person"]'


def test_a_write_that_waited_does_not_go_over_what_the_person_wrote_meanwhile(world):
    aid = waits(apps_api.app_write("store:wordgen/words", value=["하나"]))
    world.store.put("wordgen", "mina", "words", '["the person"]', 100)
    with pytest.raises(ActError, match="has changed since"):
        world.yes(aid)
    assert world.store.get("wordgen", "mina", "words") == '["the person"]'
    rev = apps_api.app_read("store:wordgen/words").split()[1]
    aid = waits(apps_api.app_write("store:wordgen/words", remove=True, rev=rev))
    assert world.yes(aid)["state"] == "done" and world.store.get("wordgen", "mina", "words") is None


def test_no_is_no_and_the_model_is_told_whose_it_is_to_change(world):
    world.choices.choose("mina", "wordgen", {"read": "no", "write": "no"})
    for call in (lambda: apps_api.app_read("store:wordgen"), lambda: apps_api.app_write("store:wordgen/a", value=1)):
        with pytest.raises(ActError, match="does not let a model read in wordgen.*approvals/apps"):
            call()
    assert apps_api.waiting("mina") == [] and "wordgen" in apps_api.app_read("app")


def test_the_service_asks_a_model_which_one_it_replaces_and_a_page_need_not_say(world):
    world.choices.choose("mina", "wordgen", {"write": "yes"})
    t = world.hand.token("mina", "wordgen", "write")
    put = lambda token, **h: world.service.put("/apps/wordgen/api/store/a", content="1", headers={"X-Auth-Token": token, "Content-Type": "application/json", **h})  # noqa: E731
    page = tokens.issue(world.signing, ISS, "wordgen", "mina")
    assert put(t).status_code == 428 and put(page).status_code == 204
    assert put(t, **{"If-None-Match": "*"}).status_code == 412
    assert world.service.get("/apps/wordgen/api/store/a", headers={"X-Auth-Token": t}).status_code == 401  # a write's token does not read
    assert world.service.get("/apps/eq-sandbox/api/store", headers={"X-Auth-Token": world.hand.token("mina", "wordgen", "read")}).status_code == 401


def test_the_same_asked_again_waits_once_and_there_is_an_end_to_what_waits(world):
    first = waits(apps_api.app_write("store:wordgen/words", value=1))
    second = waits(apps_api.app_write("store:wordgen/words", value=2))
    assert [a["id"] for a in apps_api.waiting("mina")] == [second] != [first]
    for i in range(49):
        apps_api.app_write(f"store:wordgen/k{i}", value=i)
    with pytest.raises(ActError, match="wait for this person already"):
        apps_api.app_write("store:wordgen/more", value=0)


def test_the_hand_calls_the_services_of_its_host_past_any_proxy(monkeypatch):
    """A token went out to the environment's proxy (seen 2026-12-29, the services run for real in a sandbox that has one)."""
    import http.server
    import threading

    seen = []

    class Answer(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"access_token": "t"}')

        def log_message(self, *_):
            pass
    there = http.server.HTTPServer(("127.0.0.1", 0), Answer)
    threading.Thread(target=there.serve_forever, daemon=True).start()
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    monkeypatch.setenv("no_proxy", "")
    at = f"http://127.0.0.1:{there.server_port}"
    try:
        assert Hand(Place(Ed25519PrivateKey.generate(), at + "/auth/exchange", EXCHANGE, at, ISS)).token("mina", "wordgen", "read") == "t"
    finally:
        there.shutdown()
    assert seen == ["/auth/exchange"]


def test_beside_no_site_the_tools_say_so():
    apps_api.configure(None, None, None)
    with pytest.raises(ActError, match="stands beside no site"):
        apps_api.app_read()
