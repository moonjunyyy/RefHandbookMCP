"""The handbook's own pages (the approvals, the consent page, a message of the sign-in flow) take the site's
frame as every page does: theme.js and the stylesheet from the sign-in, the header's skeleton for the frame to
fill, shell.js, and the site's own security policy. The chosen theme is on <html> from the first byte."""

import pytest
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from portal.i18n import Language
from portal.security import SECURITY_HEADERS
from refhandbook.page import page


@pytest.fixture
def client():
    app = Starlette(routes=[Route("/approvals", lambda request: page("Approvals", "<p>body</p>", login_url="/auth/login"))])
    return TestClient(Language(app))


@pytest.mark.parametrize("cookie, html", [
    ("dark", "<html lang=en data-theme=dark>"),
    ("light", "<html lang=en data-theme=light>"),
    (None, "<html lang=en>"),  # nothing chosen: theme.js and theme.css follow the OS
    ('dark"><script>alert(1)</script>', "<html lang=en>"),  # only the two names reach the markup
])
def test_the_page_carries_the_theme_the_person_chose(client, cookie, html):
    headers = {"accept-language": "en"} | ({"cookie": f"lang=en; theme={cookie}"} if cookie else {})
    r = client.get("/approvals", headers=headers)
    assert html in r.text and "alert(1)" not in r.text


def test_the_theme_of_one_request_does_not_stay_for_the_next(client):
    assert "data-theme=dark" in client.get("/approvals", headers={"cookie": "theme=dark"}).text
    assert "data-theme" not in client.get("/approvals").text


def test_the_page_is_in_the_sites_frame_not_in_one_of_its_own(client):
    r = client.get("/approvals")
    head, _, body = r.text.partition("</head>")
    assert head.index("/auth/static/theme.js") < head.index("/auth/static/style.css")  # the look before the first paint
    assert "<header><a class=brand href='/' id=brand>" in body and "<nav id=nav></nav></header>" in body  # the frame's own skeleton
    assert "<main id=main><p>body</p></main>" in body
    assert "<script type=module src='/auth/static/shell.js'></script>" in body  # the settings applied, the site's header drawn
    assert "<style" not in r.text and " style=" not in r.text and "<script>" not in r.text  # nothing of its own
    site, own = SECURITY_HEADERS["Content-Security-Policy"], r.headers["content-security-policy"]
    assert own == site  # the site's policy, word for word (form-action is 'self' unless the consent page widens it)
