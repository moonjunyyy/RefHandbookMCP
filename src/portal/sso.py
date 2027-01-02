"""The site-wide sign-in, consulted by nginx `auth_request`.

One Kerberos sign-in page (/auth/login) sets a site cookie; / is the site's main page (who is
signed in, and the site file's services); /auth/check answers nginx for every protected location:

- a browser with the cookie -> 200
- a 200 carries X-Remote-User (for logs) and, when nginx names the backend in X-Auth-Audience,
  X-Auth-Token: a one-minute EdDSA token for that backend (portal/tokens.py). Backends trust only
  the token, never a bare user header.
- nothing valid -> 401; nginx redirects to /auth/login?next=...
- a location the site file marks `fresh` (nginx says X-Auth-Fresh: 1) also needs a password in this session: a
  session a remembered device opened (portal/devices.py) has none, so it is a 401 there, and the sign-in page
  asks the signed-in person for their password once more.

This process holds only the HTTP service keytab (to prove the KDC is genuine), never the portal's
kadmin keytab: it is the most exposed piece, so it gets the least. Run it as its own user. When the site
keeps SMB passwords (docs/smb.md), a password changed here becomes the person's SMB password written as
that person (a ticket from the new password), so it has no LDAP identity of its own either.
"""
import time
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool
from starlette.middleware.sessions import SessionMiddleware

from . import acting, audit, declared, i18n, tokens, validators
from .api import ApiError, body, check_write, to_reader
from . import membership
from . import site as site_mod
from .accounts import SMB_WARNINGS
from .config import Settings
from .devices import DeviceError, LazyStore, label_of
from .directory import Directory, DirectoryError
from .facts import SIGNIN, facts
from .kerberos import Kerberos, KerberosError, LoginResult
from .security import SecurityHeadersMiddleware, Static, Throttle, csrf_ok, csrf_token, user_key
from .i18n import t
from .validators import ValidationError

HERE = Path(__file__).parent
ENROLL_WINDOW = 600  # seconds after a password sign-in in which a browser may be remembered


def safe_next(value: str | None) -> str:
    """A same-site path to return to after sign-in; anything else becomes "/" (no open redirect)."""
    if not value or not value.startswith("/") or value.startswith("//") or "\\" in value:
        return "/"
    if any(ord(c) < 0x21 for c in value) or urlsplit(value).netloc:
        return "/"
    return value


def nss_groups(uid: str) -> set[str]:
    """The user's groups as the system sees them (NSS: the directory's posixGroups), for what the main
    page shows; nothing on failure (the apps check access themselves). portal/membership.py has it."""
    return membership.groups_of(uid)


def next_from_query(query: str) -> str:
    """nginx sends `?next=$request_uri` unencoded, so next= is the last parameter and everything
    after it is the value (a request URI may itself carry ?a=1&b=2). `switch=1&next=...` works too."""
    if query.startswith("next="):
        return safe_next(unquote(query[5:]))
    i = query.find("&next=")
    return safe_next(unquote(query[i + 6:])) if i >= 0 else "/"


def create_app(settings: Settings | None = None, kerberos=None, signing_key=None, directory=None, devices=None, choices=None) -> FastAPI:
    s = settings or Settings()
    audiences = s.audiences()  # apps.toml is read at start: a bad file stops the SSO, not a request
    if len(s.sso_secret) < 32:
        raise RuntimeError("PORTAL_SSO_SECRET must be set to at least 32 random characters.")
    kerberos = kerberos or Kerberos(s)
    # only to write a person's own SMB password, bound as them (docs/smb.md)
    directory = directory or (Directory(s) if s.smb_passwords else None)
    signing_key = signing_key or tokens.load_private_key(s.sso_signing_key_file)
    throttle = Throttle()
    audit.setup(s.audit_log)
    devices = devices or LazyStore(s.sso_devices_db, s.sso_secret, s.sso_device_days)
    device_cookie = f"{s.sso_cookie}_device"  # on the sign-in's path only: no backend ever sees it
    fresh_age = s.sso_fresh_age or s.sso_max_age
    choices = choices or acting.Choices(s.acting_db, s.site().acting)

    def actor_key() -> object | None:
        """The handbook's public key, read when it is first asked for: the installer may make it while this runs."""
        if not kept.get("actor") and Path(s.actor_key_file).is_file():
            kept["actor"] = tokens.load_public_key(s.actor_key_file)
        return kept.get("actor")

    def audience_of(app_id: str) -> str:
        return s.site().audience_of(app_id) or acting.ANYTHING_ELSE

    kept: dict[str, object] = {}
    exchange = acting.Exchange(choices, issuer=s.sso_issuer, address=f"{s.sso_issuer}{SIGNIN}/exchange", signing_key=signing_key,
                               actor_key=actor_key, pages=s.actor_pages, audience_of=audience_of, ttl=s.token_ttl)

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(SecurityHeadersMiddleware)
    # Lax, not Strict: Claude's OAuth flow arrives at /authorize from claude.ai by a top-level GET,
    # and the sign-in should carry over. Lax still keeps the cookie off cross-site POSTs.
    app.add_middleware(SessionMiddleware, secret_key=s.sso_secret, session_cookie=s.sso_cookie,
                       max_age=s.sso_max_age, same_site="lax", https_only=s.cookie_secure, path="/")
    app.mount(f"{SIGNIN}/static", Static(directory=HERE / "static"), name="static")
    templates = Jinja2Templates(directory=HERE / "templates")
    templates.env.globals.update(t=i18n.t, lang=i18n.current)
    app.add_middleware(i18n.Language)  # the request's language, for every message and page under it

    def ip(request: Request) -> str:
        return request.client.host if request.client else "-"

    def flash(request: Request, kind: str, msg: str) -> None:
        request.session.setdefault("flash", []).append([kind, msg])

    def render(request: Request, name: str, status: int = 200, **ctx):
        ctx.update(csrf=csrf_token(request.session), flashes=request.session.pop("flash", []), settings=s,
                   signin=SIGNIN)
        resp = templates.TemplateResponse(request, name, ctx)
        resp.status_code = status
        return resp

    def redirect(url: str) -> RedirectResponse:
        return RedirectResponse(url, status_code=303)

    def session_user(request: Request) -> str | None:
        uid, at = request.session.get("uid"), request.session.get("login_at", 0)
        if uid and time.time() - at <= s.sso_max_age:
            return uid
        return None

    def fresh(request: Request) -> bool:
        """A password was given in this session, recently enough: not a session a remembered device opened."""
        at = request.session.get("auth_at")
        return bool(at) and time.time() - at <= fresh_age

    def device_of(request: Request) -> str:
        return request.cookies.get(device_cookie, "")

    def keep_device(resp: Response, value: str) -> Response:
        resp.set_cookie(device_cookie, value, max_age=s.sso_device_days * 86400, path=SIGNIN, secure=s.cookie_secure,
                        httponly=True, samesite="strict")
        return resp

    def drop_device(resp: Response) -> Response:
        resp.delete_cookie(device_cookie, path=SIGNIN, secure=s.cookie_secure, httponly=True, samesite="strict")
        return resp

    async def json_form(request: Request) -> dict | Response:
        """A device page's JSON body, with the session's CSRF token in it; else the refusal to send back."""
        try:
            data = await request.json()
        except ValueError:
            data = None
        if not isinstance(data, dict) or not csrf_ok(request.session, data.get("csrf")):
            return JSONResponse({"error": "Invalid or missing CSRF token. Reload the page and try again."}, 403)
        return data

    def verify(raw_uid: str, password: str, addr: str) -> tuple[str | None, LoginResult]:
        """Throttled Kerberos check. Returns (uid, result)."""
        keys = (f"ip:{addr}", user_key(raw_uid))
        if throttle.blocked(*keys):
            return None, LoginResult.BAD
        try:
            uid = validators.uid(raw_uid)
        except ValidationError:
            uid = None
        result = LoginResult.BAD
        if uid and password and "\x00" not in password:
            result = kerberos.verify_password(s.principal(uid), password)
        if result is LoginResult.OK:
            throttle.reset(user_key(uid))
        elif result is not LoginResult.EXPIRED:  # an expired password is a right one
            throttle.fail(*keys)
        return (uid if result is LoginResult.OK else None), result

    # ---- nginx auth_request ------------------------------------------------------------------

    @app.get(f"{SIGNIN}/check")
    async def check(request: Request):
        uid = session_user(request)
        if uid is None:
            return Response(status_code=401)
        if request.headers.get("x-auth-fresh") == "1" and not fresh(request):
            return Response(status_code=401)  # the sign-in page asks this person for their password once more
        headers = {"X-Remote-User": uid}
        aud = request.headers.get("x-auth-audience", "")
        if aud:
            if aud not in audiences:
                return Response(status_code=500)  # a typo in nginx; fail closed and visibly
            sure = {"fresh": True} if request.headers.get("x-auth-fresh") == "1" else {}  # what a location that asked for it may prove
            headers["X-Auth-Token"] = tokens.issue(signing_key, s.sso_issuer, aud, uid, s.token_ttl, **sure)
        return Response(status_code=200, headers=headers)

    # ---- the main page -----------------------------------------------------------------------

    @app.get("/")
    async def home(request: Request):
        uid = session_user(request)
        groups = await run_in_threadpool(nss_groups, uid) if uid else set()
        return render(request, "sso_home.html", current=uid, apps=s.site().cards(groups),
                      portal=facts().portal_root)

    @app.get(f"{SIGNIN}/site.webmanifest")
    async def manifest():
        """What the site is called, and its marks, for a phone that keeps it on its home screen: an iPhone tells of nothing but in
        an app there (docs/notices.md). `id` says which app it is, and stays as it is: another would be another app."""
        at = f"{SIGNIN}/static/icon-"
        icon = lambda name, size, purpose="any": {"src": f"{at}{name}.png", "sizes": f"{size}x{size}", "type": "image/png", "purpose": purpose}  # noqa: E731
        return JSONResponse({"id": "/", "name": s.site_title, "short_name": s.site_title, "start_url": "/?start", "scope": "/", "display": "standalone",
                             "icons": [icon("192", 192), icon("512", 512), icon("mask-512", 512, "maskable")]},
                            media_type="application/manifest+json", headers={"Cache-Control": "no-cache"})

    # ---- sign-in -----------------------------------------------------------------------------

    @app.get(f"{SIGNIN}/login")
    async def login_page(request: Request):
        nxt = next_from_query(request.url.query)
        uid = session_user(request)
        switch = request.query_params.get("switch") == "1"
        if uid and not switch:
            if fresh(request):
                return redirect(nxt)
            # signed in by a remembered device, sent here by a `fresh` location: the password once more
            return render(request, "sso_login.html", next=nxt, current=uid, uid=uid, reauth=True)
        # a browser that remembers this site signs in with its device first (static/device.js)
        return render(request, "sso_login.html", next=nxt, current=uid, restore=not switch,
                      remember=request.query_params.get("remember") == "1")

    @app.post(f"{SIGNIN}/login")
    async def login(request: Request):
        data = await request.form()
        if not csrf_ok(request.session, data.get("csrf")):
            return render(request, "sso_login.html", 403, next="/", current=None,
                          error="Invalid or missing CSRF token. Reload the page and try again.")
        nxt = safe_next(str(data.get("next", "/")))
        raw_uid, password = str(data.get("uid", "")).strip().lower()[:64], str(data.get("password", ""))[:1024]
        try:
            uid, result = await run_in_threadpool(verify, raw_uid, password, ip(request))
        except KerberosError as e:  # the host's side (keytab, KDC), not the user's password
            audit.record(raw_uid, "sso_login", None, False, ip(request), f"error: {e}")
            return render(request, "sso_login.html", 503, next=nxt, current=None, uid=raw_uid,
                          error=t("지금은 로그인할 수 없습니다. 잠시 뒤 다시 시도하고, 계속되면 관리자에게 알려 주세요."))
        audit.record(uid or raw_uid, "sso_login", None, uid is not None, ip(request), result.value)
        if result is LoginResult.EXPIRED:
            request.session["expired_uid"] = raw_uid
            request.session["expired_next"] = nxt
            flash(request, "info", t("비밀번호를 먼저 바꿔야 합니다 (임시 비밀번호이거나 만료됨)."))
            # the name rides along in the address too: the page fills it in even when the session
            # cookie did not come back (an old cookie of the same name, a blocked one)
            return redirect(f"{SIGNIN}/expired?uid={quote(raw_uid)}")
        if uid is None:
            msg = (t("사용자명 또는 비밀번호가 맞지 않습니다.") if result is LoginResult.BAD
                   else t("비활성화되었거나 잠긴 계정입니다."))
            return render(request, "sso_login.html", 401, next=nxt, current=None, error=msg, uid=raw_uid)
        request.session.clear()  # new session on sign-in
        now = time.time()
        request.session.update(uid=uid, login_at=now, auth_at=now)
        # signed in to no page in particular: the main page, which opens the person's start page if they chose one
        to = nxt if nxt != "/" else "/?start"
        if data.get("remember") == "1":  # this browser is to be remembered: it makes its key on the next page
            return redirect(f"{SIGNIN}/device?next={quote(to)}")
        return redirect(to)

    @app.get(f"{SIGNIN}/logout")
    async def logout_page(request: Request):
        return render(request, "sso_logout.html", current=session_user(request), device=bool(device_of(request)))

    @app.post(f"{SIGNIN}/logout")
    async def logout(request: Request):
        data = await request.form()
        if not csrf_ok(request.session, data.get("csrf")):
            return redirect("/")
        uid = request.session.get("uid")
        audit.record(uid, "sso_logout", None, True, ip(request))
        request.session.clear()
        resp = redirect("/")
        if device_of(request):  # signing out on a remembered browser forgets it: it would sign straight in again
            if uid:
                await run_in_threadpool(devices.end, uid, devices.id_of(device_of(request)))
            drop_device(resp)
        return resp

    # ---- remembered devices (portal/devices.py; static/device.js) -------------------------------

    @app.get(f"{SIGNIN}/device")
    async def device_page(request: Request):
        """Right after a password sign-in that asked to remember this browser: the page makes the key."""
        uid, nxt = session_user(request), safe_next(request.query_params.get("next"))
        if uid is None:
            return redirect(f"{SIGNIN}/login?next={quote(nxt)}")
        recent = time.time() - (request.session.get("auth_at") or 0) <= ENROLL_WINDOW
        return render(request, "sso_device.html", current=uid, next=nxt, ready=recent)

    @app.post(f"{SIGNIN}/device/enroll")
    async def device_enroll(request: Request):
        data = await json_form(request)
        if isinstance(data, Response):
            return data
        uid = session_user(request)
        if uid is None or time.time() - (request.session.get("auth_at") or 0) > ENROLL_WINDOW:
            return JSONResponse({"error": t("비밀번호로 로그인한 직후에만 이 기기를 기억할 수 있습니다.")}, 401)
        try:
            value = await run_in_threadpool(devices.enroll, uid, data.get("jwk"), label_of(request.headers.get("user-agent", "")))
        except DeviceError as e:
            return JSONResponse({"error": str(e)}, 400)
        audit.record(uid, "device_enroll", None, True, ip(request), devices.id_of(value))
        return keep_device(JSONResponse({"next": safe_next(str(data.get("next") or "/"))}), value)

    @app.post(f"{SIGNIN}/device/challenge")
    async def device_challenge(request: Request):
        data = await json_form(request)
        if isinstance(data, Response):
            return data
        key = f"device:{ip(request)}"
        if throttle.blocked(key):
            return JSONResponse({"error": t("실패가 너무 많습니다. 15분 뒤 다시 시도하세요.")}, 429)
        try:
            return JSONResponse({"nonce": await run_in_threadpool(devices.challenge, device_of(request))})
        except DeviceError as e:
            throttle.fail(key)
            return drop_device(JSONResponse({"error": str(e)}, 401))

    @app.post(f"{SIGNIN}/device/restore")
    async def device_restore(request: Request):
        data = await json_form(request)
        if isinstance(data, Response):
            return data
        key = f"device:{ip(request)}"
        if throttle.blocked(key):
            return JSONResponse({"error": t("실패가 너무 많습니다. 15분 뒤 다시 시도하세요.")}, 429)
        try:
            uid, value = await run_in_threadpool(devices.restore, device_of(request), str(data.get("nonce", "")),
                                                 str(data.get("sig", "")))
        except DeviceError as e:
            throttle.fail(key)
            audit.record(None, "device_restore", None, False, ip(request), f"{devices.id_of(device_of(request))}: {e}")
            return drop_device(JSONResponse({"error": str(e)}, 401))
        audit.record(uid, "device_restore", None, True, ip(request), devices.id_of(value))
        request.session.clear()
        request.session.update(uid=uid, login_at=time.time())  # no auth_at: no password was given in this session
        nxt = safe_next(str(data.get("next") or "/"))
        return keep_device(JSONResponse({"next": nxt if nxt != "/" else "/?start"}), value)

    @app.get(f"{SIGNIN}/devices")
    async def devices_page(request: Request):
        uid = session_user(request)
        if uid is None:
            return redirect(f"{SIGNIN}/login?next={SIGNIN}/devices")
        rows = [dict(d, **{k: i18n.moment(d[k]) for k in ("created", "used", "until")})
                for d in await run_in_threadpool(devices.of, uid)]
        return render(request, "sso_devices.html", current=uid, rows=rows, mine=devices.id_of(device_of(request)))

    @app.post(f"{SIGNIN}/devices")
    async def devices_end(request: Request):
        data = await request.form()
        uid = session_user(request)
        if uid is None or not csrf_ok(request.session, data.get("csrf")):
            return redirect(f"{SIGNIN}/devices")
        which = str(data.get("id", ""))
        n = await run_in_threadpool(devices.end, uid, None if which == "all" else which)
        audit.record(uid, "device_end", None, True, ip(request), which)
        flash(request, "ok", t("기기 {n}개의 자동 로그인을 껐습니다.", n=n))
        resp = redirect(f"{SIGNIN}/devices")
        mine = devices.id_of(device_of(request))
        return drop_device(resp) if mine and which in ("all", mine) else resp

    # ---- one-time and expired passwords (kpasswd; no admin rights) ----------------------------

    def smb_password(uid: str, password: str, addr: str) -> str | None:
        """The password Kerberos has just taken, as the person's SMB password too (docs/smb.md), written as
        them. A failure is recorded and comes back as a warning; the Kerberos change stands."""
        if directory is None:
            return None
        try:
            directory.set_own_smb_password(uid, password)
        except DirectoryError as e:
            audit.record(uid, "smb_password", uid, False, addr, str(e))
            return t(SMB_WARNINGS["smb_password"], reason=e)
        audit.record(uid, "smb_password", uid, True, addr)
        return None

    @app.get(f"{SIGNIN}/expired")
    async def expired_page(request: Request):
        uid = request.session.get("expired_uid") or request.query_params.get("uid", "")[:64]
        return render(request, "sso_expired.html", uid=uid)

    @app.post(f"{SIGNIN}/expired")
    async def expired_change(request: Request):
        data = await request.form()
        if not csrf_ok(request.session, data.get("csrf")):
            flash(request, "error", "Invalid or missing CSRF token. Reload the page and try again.")
            return redirect(f"{SIGNIN}/expired")
        raw_uid = str(data.get("uid", "")).strip().lower()[:64]
        keys = (f"ip:{ip(request)}", user_key(raw_uid))
        if throttle.blocked(*keys):
            flash(request, "error", t("실패가 너무 많습니다. 15분 뒤 다시 시도하세요."))
            return redirect(f"{SIGNIN}/expired")
        try:
            uid = validators.uid(raw_uid)
            new = validators.new_password(str(data.get("new", "")), str(data.get("confirm", "")))
            await run_in_threadpool(kerberos.change_own_password, s.principal(uid), str(data.get("old", "")), new)
        except (ValidationError, KerberosError) as e:
            throttle.fail(*keys)
            audit.record(raw_uid, "change_expired_password", raw_uid, False, ip(request), str(e))
            flash(request, "error", str(e))
            return redirect(f"{SIGNIN}/expired")
        audit.record(uid, "change_expired_password", uid, True, ip(request))
        await run_in_threadpool(devices.end, uid)  # a new password ends every remembered device of the person
        warning = await run_in_threadpool(smb_password, uid, new, ip(request))
        nxt = request.session.pop("expired_next", "/")
        request.session.pop("expired_uid", None)
        flash(request, "ok", t("비밀번호를 바꿨습니다. 새 비밀번호로 로그인하세요."))
        if warning:
            flash(request, "error", warning)
        return redirect(f"{SIGNIN}/login?next=" + nxt)

    @app.post(f"{SIGNIN}/api/v1/devices/end")
    async def api_devices_end(request: Request):
        """For the account page, after a password change there (the portal's /me/password): every remembered
        device of the person ends, as a password changed here ends them. JSON only: a form of another site cannot
        send it (its content type would need a preflight, which no other origin passes)."""
        uid = session_user(request)
        if uid is None:
            return JSONResponse({"error": "sign in first"}, 401)
        if not request.headers.get("content-type", "").startswith("application/json"):
            return JSONResponse({"error": "JSON only"}, 415)
        n = await run_in_threadpool(devices.end, uid)
        audit.record(uid, "device_end", None, True, ip(request), "all, after a password change")
        resp = JSONResponse({"ended": n})
        return drop_device(resp) if device_of(request) else resp

    @app.get(f"{SIGNIN}/api/v1/me")
    async def api_me(request: Request):
        """For the pages' frame (any page of the site): who is signed in, the site's name, and the
        main page's cards and the menu as this person may see them. Never refused: signed out is
        an answer ({"uid": null})."""
        uid = session_user(request)
        groups = await run_in_threadpool(nss_groups, uid) if uid else set()
        site = s.site()

        lang = i18n.current()  # the words of the site file in the person's language, where it has them

        theme = request.cookies.get("theme", "")  # the person's setting, which the pages write (docs/frame.md §2)
        theme = theme if theme in site_mod.THEMES else "auto"

        return JSONResponse({"uid": uid, "title": s.site_title, "signin": SIGNIN, "portal": facts().portal_root,
                             "lang": lang, "theme": theme, "frame": site_mod.FRAME, "version": site_mod.version() if uid else "",
                             "sizes": [{"id": k, "cols": c, "rows": r} for k, (c, r) in site_mod.SIZES.items()], "grid": site_mod.GRID,
                             "look": site.look_in(lang),
                             # signed out: nothing of the site's apps (their names, abouts, addresses) — the sign-in only
                             "cards": [site_mod.card(a, lang) for a in site.cards(groups)] if uid else [],
                             # …and what anyone may open: the public host and what stands there (docs/blog.md)
                             "open": [] if uid else site.for_anyone(lang),
                             # what the site's shell mounts: each app's module and its paths (docs/frame.md §1.8)
                             "pages": site.pages_for(groups) if uid else [],
                             # what the apps are to each other: where a thing of each kind opens, the parts they lend (§1.9)
                             "kinds": site.kinds_for(groups) if uid else {}, "parts": site.parts_for(groups) if uid else {},
                             "menu": [{"label": ln.label, "href": ln.href} for ln in site.menu(groups, lang)] if uid else []},
                            headers={"Cache-Control": "no-store", "Vary": "Cookie, Accept-Language"})

    @app.get(f"{SIGNIN}/api/v1/reader")
    async def api_reader(request: Request):
        """For a page of the public host (docs/blog.md), which has no cookie of the site's: whether whoever reads it is
        signed in here, and as whom. Answered to that host's pages alone; a page beside a post has no origin, and is not
        one of them. Like `me`, never refused: nobody is an answer."""
        return JSONResponse({"uid": session_user(request)}, headers=to_reader(request, s.site().address))

    # ---- a model that acts for a person (portal/acting.py) --------------------------------------

    def refused(status: int, code: str, message: str) -> JSONResponse:
        return JSONResponse({"error": {"code": code, "message": message}}, status, headers={"Cache-Control": "no-store"})

    @app.get(f"{SIGNIN}/api/v1/acting")
    async def acting_said(request: Request):
        """What a person lets a model do: the words there are for each deed, the site's own, and theirs app by app."""
        uid = session_user(request)
        if uid is None:
            return refused(401, "unauthorized", "sign in first")
        return JSONResponse({"deeds": acting.DEEDS, "usual": choices.usual, "apps": await run_in_threadpool(choices.of, uid)},
                            headers={"Cache-Control": "no-store"})

    @app.put(f"{SIGNIN}/api/v1/acting/{{app_id}}")
    async def acting_choose(request: Request, app_id: str):
        """{deed: say, …} for one app. Under a password of this session: a remembered device's is asked for it first."""
        uid = session_user(request)
        if uid is None or not fresh(request):
            return refused(401, "unauthorized", "sign in first")
        try:
            check_write(request, s.sso_issuer)
            said = await body(request)
            if not declared.NAME.match(app_id):
                raise ValueError("no such app")
            await run_in_threadpool(choices.choose, uid, app_id, said)
        except ApiError as e:
            return refused(e.status, e.code, e.message)
        except ValueError as e:
            return refused(400, "invalid", str(e))
        audit.record(uid, "acting", app_id, True, ip(request), " ".join(f"{d}={v}" for d, v in sorted(said.items())))
        return JSONResponse({"apps": await run_in_threadpool(choices.of, uid)}, headers={"Cache-Control": "no-store"})

    @app.post(f"{SIGNIN}/exchange")
    async def exchange_token(request: Request):
        """RFC 8693, for the handbook alone: its key signs who it acts for. No cookie is looked at."""
        form = {k: str(v) for k, v in (await request.form()).items()}
        try:
            uid, out = await run_in_threadpool(exchange.give, form)
        except acting.Refused as e:
            return JSONResponse({"error": e.code, "error_description": e.why}, 401 if e.code == "invalid_client" else 503 if e.code == "temporarily_unavailable" else 400,
                                headers={"Cache-Control": "no-store"})
        if out["scope"] != "read":
            audit.record(uid, "acted", form["resource"], True, ip(request), f"{out['scope']}, by {acting.ACTOR}")
        return JSONResponse(out, headers={"Cache-Control": "no-store"})

    @app.get(f"{SIGNIN}/healthz")
    async def healthz():
        return Response("ok", media_type="text/plain")

    return app
