"""Who may do what in a project (docs/projects.md "Who may do what").

What the apps themselves do on a project's items is every member's, as it was before there were
permissions: make, change and delete events and to-dos (anyone's), make and remove the project's
calendars, register its vaults (COMMON says it in words; the files are every member's over SMB).
A permission is one of the features that exist only in the project unit and no app or standard has
— a project's own management, giving an item a 담당 — named by a key (the catalogue below; the
project page is one table: a row a feature, under its app, and a column for every member and for
each group). A project has one owner, who holds every key and three acts no group can be given: edit the
permission groups and the base, hand the project over, delete it. Every member holds the base, a
list the owner checks (by default nothing). A permission group is a name and a list the owner checks,
given to members; 'admin' (관리자) is in every project and holds the whole catalogue until the owner
changes it. A member's rights are the base and the lists of their groups.

The portal keeps the record (portal/projects.py) and writes it to one file (PORTAL_PROJECTS_POLICY)
that the calendar service reads (for the 담당), as it runs as another user and cannot read the
portal's state. Membership stays the directory's (NSS): the file says who may do what, not who is in.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections.abc import Iterable
from typing import Any

from .i18n import N_, t

log = logging.getLogger(__name__)

# (app, its name, ((key, what it allows), ...)) — the order the page shows them in
APPS: tuple[tuple[str, str, tuple[tuple[str, str], ...]], ...] = (
    ("project", N_("프로젝트"), (
        ("members", N_("구성원 넣고 빼기 · 가입 신청 답하기 · 초대 링크")),
        ("settings", N_("제목 · 설명 · 가입 방식 · 목록 · 보관")),
        ("grant", N_("구성원에게 권한 그룹 주고 거두기")))),
    ("calendar", N_("일정"), (
        ("event.assign", N_("일정의 담당 정하기")),)),
    ("tasks", N_("할 일"), (
        ("task.assign", N_("할 일의 담당 정하기")),)),
)
KEYS: tuple[str, ...] = tuple(k for _, _, items in APPS for k, _ in items)
OWNER_ACTS: tuple[str, ...] = ("roles", "hand_over", "delete")  # the owner's alone (and a site admin's, in the portal)
DEFAULT_BASE: tuple[str, ...] = ()
# (app, its name, what every member does in it, a line each) — the apps' own functions, not permissions: the page's
# table says "누구나" beside them
COMMON: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("calendar", N_("일정"), (N_("일정 만들기 · 고치기 · 지우기"), N_("프로젝트 캘린더 만들기 · 고치기 · 지우기"))),
    ("tasks", N_("할 일"), (N_("할 일 만들기 · 고치기 · 지우기 · 끝내기"), N_("끝난 할 일 치우기"))),
    ("vault", N_("노트"), (N_("프로젝트 볼트 등록 · 이름 바꾸기 · 빼기"), N_("노트 읽고 쓰기"))),
)
ADMIN = "admin"
ADMIN_TITLE = N_("관리자")


def clean(keys: Iterable[str]) -> list[str]:
    """Known keys only, in the catalogue's order, each once."""
    want = set(keys)
    return [k for k in KEYS if k in want]


def catalogue() -> list[dict[str, Any]]:
    """The catalogue in the request's language, for the project page."""
    return [{"app": app, "name": t(name), "keys": [{"key": k, "name": t(what)} for k, what in items]}
            for app, name, items in APPS]


def common() -> list[dict[str, Any]]:
    """What every member does, by app, in the request's language."""
    return [{"app": app, "name": t(name), "what": [t(w) for w in what]} for app, name, what in COMMON]


def rights(entry: dict | None, uid: str, member: bool) -> set[str]:
    """What `uid` may do in the project `entry` describes (the published form: owner, base, groups,
    grants). Nothing for one who is not a member; the base alone where the project is not described
    (no file yet, a project made a moment ago)."""
    if not member:
        return set()
    if entry is None:
        return set(DEFAULT_BASE)
    if uid and uid == entry.get("owner"):
        return set(KEYS) | set(OWNER_ACTS)
    out = set(clean(entry.get("base", DEFAULT_BASE)))
    groups = entry.get("groups") or {}
    for g in (entry.get("grants") or {}).get(uid, []):
        out |= set(clean((groups.get(g) or {}).get("keys", [])))
    return out


class Policy:
    """The published file, read again whenever it changes (its mtime and size)."""

    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()
        self._seen: tuple[int, int] | None = None
        self._projects: dict[str, Any] = {}

    def entry(self, cn: str) -> dict | None:
        if not self.path:
            return None
        try:
            st = os.stat(self.path)
        except OSError:
            return None
        key = (st.st_mtime_ns, st.st_size)
        with self._lock:
            if key != self._seen:
                try:
                    with open(self.path, encoding="utf-8") as f:
                        data = json.load(f)
                except (OSError, ValueError):
                    return None
                self._seen = key
                self._projects = data.get("projects", {}) if isinstance(data, dict) else {}
            e = self._projects.get(cn)
        return e if isinstance(e, dict) else None

    def rights(self, cn: str, uid: str, member: bool) -> set[str]:
        return rights(self.entry(cn), uid, member)


def publish(path: str, projects: dict[str, Any]) -> bool:
    """Write the file whole (a new file renamed over the old), readable by the other services."""
    if not path:
        return False
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"written": time.time(), "projects": projects}, f, ensure_ascii=False, sort_keys=True)
        os.chmod(tmp, 0o644)  # the portal's umask is 0077; the calendar service reads it
        os.replace(tmp, path)
        return True
    except OSError as e:
        log.warning("the projects' permissions were not written to %s: %s", path, e)
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return False
