"""The mail on a new sign-up request (portal/mailer.py): to those who may decide it and to the site's own list,
nothing without a relay, a failure that leaves the request — with no real address anywhere."""

from types import SimpleNamespace

from portal import mailer, rbac

from .test_app import csrf, env  # noqa: F401 — fixture


class People:
    def __init__(self, users):
        self.users = users

    def get_user(self, uid):
        return self.users.get(uid)


def settings(**over):
    base = dict(admin_group="admin", helpdesk_group="helpdesk", request_notify="", smtp_host="relay.invalid", smtp_port=25,
                smtp_starttls=False, smtp_user="", smtp_password="", mail_from="site@example.invalid", site_title="모의 사이트")
    return SimpleNamespace(**{**base, **over})


USERS = {"root": SimpleNamespace(mail="root@example.invalid", disabled=False),
         "off": SimpleNamespace(mail="off@example.invalid", disabled=True),
         "nomail": SimpleNamespace(mail="", disabled=False),
         "desk": SimpleNamespace(mail="desk-person@example.invalid", disabled=False)}
GROUPS = {"admin": ["root", "off", "nomail"], "helpdesk": ["desk"]}


def test_those_who_decide_and_the_sites_list_are_told(monkeypatch):
    s = settings(request_notify="owner@example.invalid, ROOT@example.invalid,not-an-address")
    to = mailer.recipients(s, People(USERS), lambda g: GROUPS.get(g, []))
    assert to == ["root@example.invalid", "owner@example.invalid"]  # each once; the disabled and the mail-less are not
    # the helpdesk is told by the one act that lets it decide requests
    monkeypatch.setitem(rbac.PERMISSIONS, "review_requests", {"admin", "helpdesk"})
    assert mailer.recipients(s, People(USERS), lambda g: GROUPS.get(g, []))[:2] == ["root@example.invalid", "desk-person@example.invalid"]


def test_the_message_and_its_failures():
    sent = []
    n = mailer.RequestNotifier(settings(), People(USERS), lambda g: GROUPS.get(g, []), "https://site.invalid/account/admin/requests",
                               transport=sent.append, background=False)
    n("newbie", "새 사람", "논문 작업", 0)
    assert [m["To"] for m in sent] == ["root@example.invalid"]
    m = sent[0]
    body = m.get_content()
    assert m["From"] == "site@example.invalid" and "newbie" in m["Subject"] and "모의 사이트" in m["Subject"]
    assert "새 사람" in body and "논문 작업" in body and "https://site.invalid/account/admin/requests" in body
    # a relay that refuses: logged, nothing raised
    def refuse(msg):
        raise OSError("refused")
    mailer.RequestNotifier(settings(), People(USERS), lambda g: GROUPS.get(g, []), "x", transport=refuse, background=False)("b", "", "p", 0)
    # no relay named: nothing is sent, and nothing is tried
    assert mailer.smtp_transport(settings(smtp_host="")) is None
    quiet = mailer.RequestNotifier(settings(smtp_host=""), People(USERS), lambda g: GROUPS.get(g, []), "x", background=False)
    assert quiet.transport is None
    quiet("c", "", "p", 0)


def test_the_request_page_tells_once_for_a_new_request(env):
    s, d, k, ka, app, tmp = env
    told = []
    app.state.notify_request = lambda uid, name, purpose: told.append(uid)
    from fastapi.testclient import TestClient

    c = TestClient(app)
    c.get("/request")
    form = {"uid": "newbie", "name": "새 사람", "mail": "newbie@example.invalid", "purpose": "논문 작업을 함께 합니다.", "consent": "1", "csrf": csrf(c)}
    assert c.post("/request", data=form).status_code == 200
    assert c.post("/request", data={**form, "csrf": csrf(c)}).status_code == 200  # the same name again: no second mail
    assert c.post("/request", data={**form, "uid": "x2", "consent": "", "csrf": csrf(c)}).status_code == 200  # refused
    assert told == ["newbie"]
