"""What a browser gets through the nginx this repository renders: a real nginx, in front of a service that says what
reached it (skipped where nginx is not installed)."""
import grp
import gzip
import http.client
import json
import os
import pwd
import re
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from portal import deploy
from portal import site as site_mod
from portal.facts import facts

from .test_deploy import free_port, with_router

pytestmark = pytest.mark.skipif(shutil.which("nginx") is None, reason="nginx is not installed")


class Service(BaseHTTPRequestHandler):
    """Every backend of the site at once. A path with a slash too many is sent to the one without, as the services do."""
    protocol_version = "HTTP/1.1"

    def do_GET(self):  # noqa: N802
        path = self.path.split("?")[0]
        if path == "/auth/check":
            return self.answer(200, b"", {"X-Auth-Token": f"for {self.headers['X-Auth-Audience']}"})
        if path.endswith("/") and "/api/" in path:
            return self.answer(307, b"", {"Location": path.rstrip("/")})
        if path.startswith("/calendar/dav/"):
            return self.answer(200, b"BEGIN:VCALENDAR\r\n" * 200, {"Content-Type": "text/calendar", "ETag": '"7"'})
        said = {"path": self.path, "token": self.headers["X-Auth-Token"], "fill": "가" * 2000}
        return self.answer(200, json.dumps(said).encode(), {"Content-Type": "application/json", "Cache-Control": "no-store"})

    def answer(self, code, body, headers):
        self.send_response(code)
        for k, v in {**headers, "Content-Length": str(len(body))}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def web(tmp_path_factory):
    """get(path, **headers) → (status, headers, body), through the rendered nginx as the router reaches it."""
    tmp = tmp_path_factory.mktemp("nginx")
    facts.cache_clear()
    site_file = with_router(tmp)
    f = facts(str(site_file))
    for path, text in {"site/index.html": "<html>the shell", "site/assets/app-AZnjnY-6.js": "1", "site/assets/plain.js": "1",
                       "site/fonts/a/a-87.woff2": "1", "refhandbook/app.js": "1", "site/shared/1/post.js": "2",
                       "eq-sandbox/index.html": "<html>the board", "eq-sandbox/app.js": "1"}.items():
        file = tmp / f.apps_root.lstrip("/") / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
    service = ThreadingHTTPServer(("127.0.0.1", 0), Service)
    threading.Thread(target=service.serve_forever, daemon=True).start()
    port = free_port()
    deploy.write_rendered({k: v for k, v in deploy.rendered(f, site_file, tmp).items() if k.startswith("/etc/nginx/")}, tmp)
    conf = tmp / "etc/nginx"
    for file in conf.rglob("*.conf"):
        text = file.read_text().replace(f.apps_root, str(tmp / f.apps_root.lstrip("/")))
        text = re.sub(r"http://127\.0\.0\.1:\d+", f"http://127.0.0.1:{service.server_port}", text)
        file.write_text(re.sub(r"listen \d+;", f"listen 127.0.0.1:{port};", text))
    temp = "".join(f"{x}_temp_path {tmp}/{x}; " for x in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi"))
    me = f"user {pwd.getpwuid(os.getuid()).pw_name} {grp.getgrgid(os.getgid()).gr_name};\n" if os.getuid() == 0 else ""  # its workers read the files here
    (conf / "nginx.conf").write_text(f"{me}pid {tmp}/nginx.pid;\nerror_log {tmp}/e.log;\ndaemon off;\nevents {{}}\nhttp {{ access_log off; {temp}"
                                     f"types {{ text/html html; text/javascript js; font/woff2 woff2; }}\ninclude sites-available/{f.domain}.conf; }}\n")
    nginx = subprocess.Popen(["nginx", "-p", str(conf), "-c", str(conf / "nginx.conf")], stderr=subprocess.PIPE)

    def get(path, **headers):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            c.request("GET", path, headers={"Host": f.domain, **{k.replace("_", "-"): v for k, v in headers.items()}})
            r = c.getresponse()
            return r.status, r.headers, r.read()
        finally:
            c.close()
    for _ in range(100):
        try:
            get("/")
            break
        except OSError:
            assert nginx.poll() is None, nginx.stderr.read().decode()
            time.sleep(0.05)
    get.site = site_mod.load(site_file, f)
    yield get
    nginx.terminate()
    nginx.wait()
    service.shutdown()
    facts.cache_clear()


def test_a_path_that_begins_another_route_reaches_its_service_and_is_not_sent_back_and_forth(web):
    """The sandbox's files page never opened and a run's page waited for it (2026-12-27): /agents/api/v1/places was sent
    to /places/ by nginx, for the route of a place's files, and back by the service, twenty times over."""
    status, _, body = web("/agents/api/v1/places")
    assert status == 200 and json.loads(body)["path"] == "/agents/api/v1/places"
    assert json.loads(body)["token"] == json.loads(web("/agents/api/v1/runs")[2])["token"] != ""  # with who asks, as beside it
    assert json.loads(web("/agents/api/v1/places/0a1b/files?path=x")[2])["path"] == "/agents/api/v1/places/0a1b/files?path=x"
    routes = [r for a in web.site.apps for r in a.routes if r.match == "prefix" and site_mod._proxied(a, r)]
    inner = [r.path for r in routes if r.path.endswith("/") and any(q is not r and r.path.startswith(q.path) for q in routes)]
    assert "/agents/api/v1/places/" in inner
    assert {p: web(p[:-1])[0] for p in inner} == dict.fromkeys(inner, 200)


def test_what_a_build_names_by_its_content_is_kept_and_the_rest_is_asked_for_again(web):
    kept = {p: web(p)[1]["Cache-Control"] for p in ("/apps/site/assets/app-AZnjnY-6.js", "/apps/site/fonts/a/a-87.woff2?v=1.3.9",
                                                    "/apps/site/fonts/a/a-87.woff2", "/apps/site/assets/plain.js", "/apps/site/", "/agents/")}
    assert list(kept.values()) == ["max-age=31536000, immutable"] * 2 + ["no-cache"] * 4
    status, headers, body = web("/apps/site/assets/gone-AAAAAAAA.js")  # answered with the page: not kept under that name
    assert status == 200 and body.startswith(b"<html>") and headers["Cache-Control"] == "no-cache"


def test_a_services_answer_goes_packed_and_a_calendars_does_not(web):
    _, headers, body = web("/agents/api/v1/runs", Accept_Encoding="gzip")
    assert headers["Content-Encoding"] == "gzip" and json.loads(gzip.decompress(body))["path"] == "/agents/api/v1/runs"
    assert headers["Cache-Control"] == "no-store" and len(body) < 600
    assert web("/agents/api/v1/runs")[1]["Content-Encoding"] is None
    _, headers, _ = web("/calendar/dav/alice/", Accept_Encoding="gzip")  # a phone sends the ETag back as If-Match: it stays strong
    assert headers["ETag"] == '"7"' and headers["Content-Encoding"] is None


def test_the_public_host_is_the_blog_and_what_is_open_and_nothing_else_of_the_site(web):
    """blog.<domain> (docs/blog.md): no address of it asks the sign-in, none carries who someone is, and the site's APIs, its
    pages and its apps' stores are not there — nor does the site's own host answer in its place."""
    there = lambda path, **h: web(path, **{"Host": "blog.m00nny.kr", "Cookie": "m00nny_sso=someone", "X_Auth_Token": "forged", **h})  # noqa: E731
    for path in ("/", "/conjugate-planes", "/conjugate-planes/conjugate.html", "/auth/static/site.js", "/auth/api/v1/me", "/feed.xml"):
        status, _, body = there(path)
        assert status == 200 and json.loads(body)["path"] == f"/blog/public{path}" and not json.loads(body)["token"], path
    # another service's paths are only words of the blog's here
    for path in ("/blog/api/v1/posts", "/agents/api/v1/runs", "/account/api/v1/me", "/auth/login", "/mcp", "/_auth", "/../blog/api/v1/posts", "/%2e%2e/api/v1/posts", "/x/..%2f..%2fapi/v1/posts"):
        status, _, body = there(path)
        assert status in (200, 400, 404) and (status != 200 or (json.loads(body)["path"].startswith("/blog/public/") and not json.loads(body)["token"])), (path, status, body[:80])
    assert there("/apps/site/shared/1/post.js")[2] == b"2" and there("/apps/site/fonts/a/a-87.woff2")[1]["Access-Control-Allow-Origin"] == "*"
    assert b"the shell" not in there("/apps/site/")[2]
    if any(a.open for a in web.site.apps):
        status, headers, body = there("/apps/eq-sandbox/?from=/x/y.board.json")
        assert status == 200 and body == b"<html>the board" and "frame-ancestors 'self'" in headers["Content-Security-Policy"]
        assert "connect-src 'self' https://www.m00nny.kr;" in headers["Content-Security-Policy"]  # who reads is asked of the site
        assert there("/apps/eq-sandbox/api/me")[0] == 404 and there("/apps/eq-sandbox")[1]["Location"] == "/apps/eq-sandbox/"
    assert json.loads(web("/blog/api/v1/posts")[2])["token"] == "for blog"  # on the site, with who asks
