"""The handbook's HTML pages (the consent page at /login, the approvals, a message of the sign-in flow): the
site's frame, as every page of the site takes it (docs/frame.md §1): theme.js and style.css from the
sign-in, the site's header drawn by the frame (shell.js), and the site's security headers. No page of the
handbook writes a document of its own: it gives page() a title and a body."""
from __future__ import annotations

import os
from html import escape

from starlette.responses import HTMLResponse

from portal.i18n import current, theme


def static(login_url: str, name: str) -> str:
    """A file of the site's frame, which the sign-in serves beside its pages (portal.sso: /auth/login,
    /auth/static/…): the same origin, so these pages bring no styles and no scripts of their own."""
    return login_url.rsplit("/", 1)[0] + "/static/" + name


def stylesheet(login_url: str) -> str:
    return static(login_url, "style.css")


def page(title: str, body: str, *, login_url: str, status: int = 200, form_action: str = "'self'",
         referrer: str = "same-origin") -> HTMLResponse:
    """A page with `body` in the site's frame. `form_action` widens CSP form-action (the consent page's
    POST ends in a redirect to the client, which form-action also governs).

    Referrer-Policy same-origin, never no-referrer: under no-referrer a browser sends `Origin: null` on
    the page's own form POSTs (Fetch, "append a request Origin header"), and every POST here is
    refused unless its Origin is the site's. same-origin still sends nothing to other sites."""
    brand = os.environ.get("RHB_SITE_TITLE", "")  # the site's name as every page of it shows it: the realm
    # The frame, as web/index.html takes it: theme.js before the stylesheet (the theme and the person's look,
    # before the first paint), the header's skeleton (what shows without scripts), and shell.js, which
    # applies the person's settings and draws the site's header in it. The chosen theme is also put on
    # <html> here, from the site cookie, so the first byte is already in it.
    chosen = f" data-theme={theme()}" if theme() else ""
    at = lambda name: escape(static(login_url, name))  # noqa: E731
    doc = (f"<!doctype html><html lang={current()}{chosen}><head><meta charset=utf-8>"
           "<meta name=viewport content='width=device-width,initial-scale=1'>"
           f"<title>{escape(title)}{' · ' + escape(brand) if brand else ''}</title>"
           f"<script src='{at('theme.js')}'></script><link rel=stylesheet href='{at('style.css')}'></head>"
           f"<body><header><a class=brand href='/' id=brand>{escape(brand) or escape(title)}</a><nav id=nav></nav></header>"
           f"<main id=main>{body}</main><script type=module src='{at('shell.js')}'></script></body></html>")
    return HTMLResponse(doc, status_code=status, headers={
        "Cache-Control": "no-store", "X-Frame-Options": "DENY", "Referrer-Policy": referrer,
        # the site's own policy (portal/security.py): this site's files and nothing else
        "Content-Security-Policy": f"default-src 'self'; form-action {form_action}; "
                                   "frame-ancestors 'none'; base-uri 'none'"})
