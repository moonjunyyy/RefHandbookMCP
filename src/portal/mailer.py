"""Mail the site sends (docs/site.md "Mail"): a new sign-up request ("사용 신청", portal/requests.py), to those
who decide it.

Who is told: every account in a group whose role may decide requests — the roles rbac.PERMISSIONS gives
`review_requests` (today `admin`; give it to `helpdesk` and the helpdesk's members are told too, at the
mail the directory has for them) — and the addresses the site names in `request_notify` ([site] or
PORTAL_REQUEST_NOTIFY, a comma list: an address kept outside the directory, a desk's shared address).
Each address once. What it holds: the site's title, the account name asked for, the name, the purpose,
the time and the review page's address — not the requester's mail, which stays in the record the
reviewer opens.

How: SMTP (the standard library) to the relay the host names — `smtp_host` (empty: no mail at all, the
default), `smtp_port`, `smtp_starttls`, `smtp_user`, PORTAL_SMTP_PASSWORD (the portal's env file),
`mail_from`. It is sent off the request's path; a failure is logged and audited, and the request stays.
No address is written into the code: the site's own come from the directory and the host's settings.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
import threading
import time
from collections.abc import Callable, Iterable
from email.message import EmailMessage
from typing import Any

from . import audit, rbac
from .i18n import t

log = logging.getLogger(__name__)

Transport = Callable[[EmailMessage], None]


def _groups_of_role(s: Any, role: str) -> list[str]:
    """The site's group for one of rbac's roles (roles_for, read the other way)."""
    return {"admin": [s.admin_group], "helpdesk": [s.helpdesk_group]}.get(role, [])


def recipients(s: Any, directory: Any, members_of: Callable[[str], Iterable[str]], action: str = "review_requests") -> list[str]:
    """The addresses of those who may do `action` (their mail in the directory), and the site's own list."""
    out: list[str] = []
    seen: set[str] = set()

    def add(addr: str) -> None:
        addr = addr.strip()
        if addr and "@" in addr and addr.lower() not in seen:
            seen.add(addr.lower())
            out.append(addr)

    for role in sorted(rbac.PERMISSIONS.get(action, set())):
        for group in _groups_of_role(s, role):
            for uid in sorted(members_of(group)):
                try:
                    user = directory.get_user(uid)
                except Exception as e:  # noqa: BLE001 — a directory that fails names no one; the list still goes
                    log.warning("the mail of %s could not be read: %s", uid, e)
                    continue
                if user is not None and not getattr(user, "disabled", False):
                    add(getattr(user, "mail", "") or "")
    for addr in (s.request_notify or "").split(","):
        add(addr)
    return out


def smtp_transport(s: Any) -> Transport | None:
    """Sending through the host's relay; None when the site names none (then nothing is sent)."""
    if not s.smtp_host:
        return None

    def send(msg: EmailMessage) -> None:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as smtp:
            if s.smtp_starttls:
                smtp.starttls(context=ssl.create_default_context())
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(msg)

    return send


class RequestNotifier:
    """Tells those who decide sign-up requests that one came. `transport` sends one message (smtp_transport
    unless given — the tests give one); `background` sends off the caller's path."""

    def __init__(self, s: Any, directory: Any, members_of: Callable[[str], Iterable[str]], review_url: str,
                 transport: Transport | None = None, background: bool = True):
        self.s = s
        self.directory = directory
        self.members_of = members_of
        self.review_url = review_url
        self.transport = transport if transport is not None else smtp_transport(s)
        self.background = background

    def message(self, to: str, uid: str, name: str, purpose: str, when: float) -> EmailMessage:
        msg = EmailMessage()
        msg["From"] = self.s.mail_from
        msg["To"] = to
        msg["Subject"] = t("[{site}] 새 사용 신청: {uid}", site=self.s.site_title, uid=uid)
        msg.set_content("\n".join([
            t("새 사용 신청이 왔습니다."), "",
            t("사용자명: {uid}", uid=uid),
            t("이름: {name}", name=name or "-"),
            t("목적: {purpose}", purpose=purpose),
            t("신청 시각: {when}", when=time.strftime("%Y-%m-%d %H:%M", time.localtime(when))), "",
            t("검토: {url}", url=self.review_url), "",
            t("이 메일은 신청을 검토할 수 있는 분께 사이트가 보냈습니다."),
        ]))
        return msg

    def _send(self, uid: str, name: str, purpose: str, when: float) -> int:
        if self.transport is None:
            return 0
        to = recipients(self.s, self.directory, self.members_of)
        if not to:
            log.warning("a sign-up request came (%s) and no one is named to be told of it", uid)
            return 0
        sent = 0
        for addr in to:
            try:
                self.transport(self.message(addr, uid, name, purpose, when))
                sent += 1
            except (OSError, smtplib.SMTPException) as e:
                log.warning("the mail on %s's request was not sent: %s", uid, e)
        audit.record(None, "account_request_mail", uid, sent == len(to), "", f"sent={sent}/{len(to)}")
        return sent

    def __call__(self, uid: str, name: str, purpose: str, when: float | None = None) -> None:
        when = time.time() if when is None else when
        if self.transport is None:
            return
        if self.background:
            threading.Thread(target=self._send, args=(uid, name, purpose, when), daemon=True).start()
        else:
            self._send(uid, name, purpose, when)
