"""The handbook's own pages (the approvals, the consent page) run no script, so they put the person's theme
on <html> themselves, from the site cookie theme.js reads on the site's pages."""

import pytest
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from portal.i18n import Language
from refhandbook.page import page


@pytest.fixture
def client():
    app = Starlette(routes=[Route("/approvals", lambda request: page("Approvals", "<p>body</p>", login_url="/auth/login"))])
    return TestClient(Language(app))


@pytest.mark.parametrize("cookie, html", [
    ("dark", "<html lang=en data-theme=dark>"),
    ("light", "<html lang=en data-theme=light>"),
    (None, "<html lang=en>"),  # nothing chosen: theme.css follows the OS
    ('dark"><script>alert(1)</script>', "<html lang=en>"),  # only the two names reach the markup
])
def test_the_page_carries_the_theme_the_person_chose(client, cookie, html):
    headers = {"accept-language": "en"} | ({"cookie": f"lang=en; theme={cookie}"} if cookie else {})
    r = client.get("/approvals", headers=headers)
    assert html in r.text and "<script" not in r.text
    assert "script-src" not in r.headers["content-security-policy"]  # and still runs no script


def test_the_theme_of_one_request_does_not_stay_for_the_next(client):
    assert "data-theme=dark" in client.get("/approvals", headers={"cookie": "theme=dark"}).text
    assert "data-theme" not in client.get("/approvals").text
