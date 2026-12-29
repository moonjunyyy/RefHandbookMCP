"""A person at the site, as their browser is: through the router and nginx, signed in with their password; and a model that
works for them, as its client is connected (OAuth, then MCP)."""

from __future__ import annotations

import base64
import hashlib
import http.client
import json
import re
import secrets
import socket
import ssl
import time
import zlib
from html import unescape
from http.cookies import SimpleCookie
from typing import Any
from urllib.parse import parse_qs, quote, urlencode, urlsplit


class Refused(Exception):
    def __init__(self, asked: str, status: int, said: str):
        super().__init__(f"{asked}: {status} {re.sub(r'<style.*?</style>|<[^>]+>', ' ', said, flags=re.S)[:900]}")
        self.status, self.said = status, said


class Answer:
    def __init__(self, status: int, headers: http.client.HTTPMessage, body: bytes):
        self.status, self.headers, self.body = status, headers, body

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", "replace")

    def json(self) -> Any:
        """What it says; the answer itself where it is no JSON."""
        return json.loads(self.body) if self.body and "json" in self.headers.get("Content-Type", "") else self


class Person:
    """`where`: (the router's address, its port); `domain`: the site's; `ca`: the certificate it is checked against."""

    def __init__(self, uid: str, key: str, domain: str, where: tuple[str, int], ca: str):
        self.uid, self.key, self.domain, self.where = uid, key, domain, where
        self.tls = ssl.create_default_context(cafile=ca)
        self.cookies: dict[str, str] = {}
        self.here = f"127.0.1.{1 + zlib.crc32(uid.encode()) % 250}"  # each at an address of their own: the site counts by it (its limits, its log)

    def ask(self, method: str, path: str, body: Any = None, *, form: dict | None = None, raw: bytes | None = None, kind: str = "", host: str = "", ok: bool = True, tries: int = 20, **headers: str) -> Answer:
        host = host or self.domain
        data = raw
        if form is not None:
            data, kind = urlencode(form).encode(), "application/x-www-form-urlencoded"
        elif body is not None:
            data, kind = json.dumps(body).encode(), "application/json"
        c = http.client.HTTPSConnection(host, self.where[1], context=self.tls, timeout=120)
        c._create_connection = lambda at, *a, **k: socket.create_connection(self.where, 120, (self.here, 0))  # type: ignore[attr-defined] — the host's name is the site's, its address the bed's
        said = {"Host": host, "Accept": "application/json, text/html", "X-Requested-With": "fetch", "Origin": f"https://{host}", "Cookie": "; ".join(f"{k}={v}" for k, v in self.cookies.items()),
                **({"Content-Type": kind} if kind else {}), **{k.replace("_", "-"): v for k, v in headers.items()}}
        try:
            c.request(method, quote(path, safe="/?&=%:@+,;~!*'()[]#$"), body=data, headers=said)
            r = c.getresponse()
            a = Answer(r.status, r.headers, r.read())
        finally:
            c.close()
        for line in a.headers.get_all("Set-Cookie") or []:
            for k, m in SimpleCookie(line).items():
                if m["max-age"] == "0" or not m.value:
                    self.cookies.pop(k, None)
                else:
                    self.cookies[k] = m.value
        if a.status == 503 and "nginx" in a.text and tries:  # asked faster than a person asks: the site's own limit
            time.sleep(1)
            return self.ask(method, path, body, form=form, raw=raw, kind=kind, host=host, ok=ok, tries=tries - 1, **headers)
        if ok and a.status >= 400:
            raise Refused(f"{self.uid} {method} {path}", a.status, a.text)
        return a

    def get(self, path: str, **more: Any) -> Any:
        return self.ask("GET", path, **more).json()

    def post(self, path: str, body: Any = None, **more: Any) -> Any:
        return self.ask("POST", path, {} if body is None and not {"form", "raw"} & more.keys() else body, **more).json()

    def put(self, path: str, body: Any = None, **more: Any) -> Any:
        return self.ask("PUT", path, {} if body is None and "raw" not in more else body, **more).json()

    def patch(self, path: str, body: Any = None, **more: Any) -> Any:
        return self.ask("PATCH", path, body, **more).json()

    def delete(self, path: str, body: Any = None, **more: Any) -> Any:
        return self.ask("DELETE", path, body, **more).json()

    def submit(self, page: str, to: str, form: dict[str, str]) -> Answer:
        """A form of a page the server draws, with what the page put in it."""
        m = re.search(r'name="csrf" value="([^"]+)"', self.ask("GET", page).text)
        return self.ask("POST", to, form={**form, "csrf": unescape(m.group(1)) if m else ""})

    def sign_in(self) -> Person:
        self.cookies.clear()
        a = self.submit("/auth/login", "/auth/login", {"uid": self.uid, "password": self.key, "next": "/"})
        if a.status != 303 or "/expired" in a.headers.get("Location", ""):
            raise Refused(f"{self.uid} signs in", a.status, a.text)
        return self

    def first(self, given: str) -> Person:
        """The first sign-in of an account somebody made: what it was given is changed to the person's own."""
        a = self.submit("/auth/expired", "/auth/expired", {"uid": self.uid, "old": given, "new": self.key, "confirm": self.key})
        if not a.headers.get("Location", "").startswith("/auth/login"):
            raise Refused(f"{self.uid} changes what they were given", a.status, self.ask("GET", "/auth/expired").text)
        return self.sign_in()

    def join(self, link: str, name: str, mail: str = "") -> None:
        """An account made with an invitation's link."""
        page = urlsplit(link).path
        self.submit(page, page, {"uid": self.uid, "password": self.key, "confirm": self.key, "name": name, "mail": mail, "consent": "1"})


BACK = "https://claude.ai/api/mcp/auth_callback"


class Model:
    """What works for a person over MCP: a client of its own, let in by them on the site's page."""

    def __init__(self, person: Person, name: str = "Claude"):
        self.person, self.n, self.session = person, 0, ""
        self.anyone = Person("anyone", "", person.domain, person.where, "")
        self.anyone.tls = person.tls
        at = f"https://{person.domain}"
        client = self.anyone.post("/register", {"redirect_uris": [BACK], "client_name": name, "token_endpoint_auth_method": "none", "grant_types": ["authorization_code", "refresh_token"]})["client_id"]
        word = secrets.token_urlsafe(48)
        asked = {"response_type": "code", "client_id": client, "redirect_uri": BACK, "state": "s", "scope": "refhandbook", "resource": f"{at}/mcp", "code_challenge_method": "S256",
                 "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(word.encode()).digest()).rstrip(b"=").decode()}
        page = self.anyone.ask("GET", f"/authorize?{urlencode(asked)}").headers["Location"].removeprefix(at)
        said = person.ask("GET", page).text
        form = {m[1]: unescape(m[2]) for m in re.finditer(r'<input[^>]*name="([^"]+)"[^>]*value="([^"]*)"', said)}
        yes = re.search(r'<button[^>]*name="([^"]+)"[^>]*value="([^"]+)"', said)
        back = person.ask("POST", page, form={**form, **({yes[1]: yes[2]} if yes else {})})
        code = parse_qs(urlsplit(back.headers.get("Location", "")).query).get("code")
        if not code:
            raise Refused(f"{person.uid} lets {name} in ({page}, {form}, {yes and yes[0]})", back.status, back.headers.get("Location", "") + back.text)
        self.key = self.anyone.post("/token", form={"grant_type": "authorization_code", "code": code[0], "redirect_uri": BACK, "client_id": client, "code_verifier": word, "resource": f"{at}/mcp"})["access_token"]
        self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": name, "version": "1"}})
        self.rpc("notifications/initialized", note=True)

    def rpc(self, method: str, params: dict | None = None, note: bool = False) -> Any:
        self.n += 1
        body = {"jsonrpc": "2.0", "method": method, **({"params": params} if params is not None else {}), **({} if note else {"id": self.n})}
        a = self.anyone.ask("POST", "/mcp", body, Authorization=f"Bearer {self.key}", Accept="application/json, text/event-stream", **({"Mcp_Session_Id": self.session} if self.session else {}))
        self.session = a.headers.get("mcp-session-id", self.session)
        if note:
            return None
        lines = [x[5:] for x in a.text.splitlines() if x.startswith("data:")] or [a.text]
        return json.loads(lines[-1])

    def use(self, tool: str, **asked: Any) -> str:
        said = self.rpc("tools/call", {"name": tool, "arguments": asked})
        out = "\n".join(c.get("text", "") for c in said.get("result", {}).get("content", []))
        if "error" in said or said["result"].get("isError"):
            raise Refused(f"{self.person.uid}'s model: {tool}", 400, out or str(said))
        return out
