"""Tells the site what waits for a person's word, so that it reaches them when they are not here (portal/notices.py).

What waits is one thing, said in one place (agents/approvals.py `waiting`): what a model asked, what it wants to do in an app or to
run, what would widen what it may do, the rules it proposes. Much writes it — a tool, a page, an agent in the runner's process —
so nothing that writes is asked to tell. The stores are looked at instead: one whose file has changed is read once it has been
still for a moment, and what waits there is said whole. Who is told of it, and whether any of it is new, is the other side's.

A model that asks four things in one turn is so one notification, and what was asked and answered in a moment is none."""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any

from portal import acting, i18n, tokens
from portal.i18n import t
from portal.notices import SPEAKS, STANDS_MAX

from . import apps_api
from .agents import approvals, http
from .agents.workspace import Workspace
from .store import Handbook

log = logging.getLogger("refhandbook.telling")

APP, KIND = "refhandbook", "waits"  # the [notice] of apps/refhandbook/app.toml
LOOK = 2.0       # seconds between two looks at the files
STILL = 4.0      # a store that has not changed for this long is read,
MOST = 20.0      # and one that goes on changing is not waited for longer than this
AGAIN = 60.0     # seconds after the site did not take it
RECENT = 3600.0  # a store that changed this long before the start is read at once: what it asked last may not have been told


def _in_words(say: Callable[[], str]) -> dict[str, str]:
    """A sentence of ours in every language of the site: which one is read is the browser's that shows it."""
    out = {}
    for lang in i18n.LANGS:
        mark = i18n._current.set(lang)
        try:
            out[lang] = say()
        finally:
            i18n._current.reset(mark)
    return out


def _act(a: dict[str, Any]) -> str:
    act = a["act"]
    of = apps_api.shown(act, i18n.current())
    what = ", ".join(c["title"] for c in of["changes"] if c["title"]) if of else str(act.get("title") or act["what"].partition(":")[2])
    thing = of["thing"] if of else t("앱") if act["kind"] == "app" else t("앱에 남긴 값")
    deed = act["deed"].split()[0]
    return (t("{thing} 지우기: {what}", thing=thing, what=what) if deed == "remove" else
            t("{thing} 추가: {what}", thing=thing, what=what) if (of or {}).get("new") or act["kind"] == "app" else
            t("{thing} 편집: {what}", thing=thing, what=what))


def standing(uid: str, ws: Workspace) -> list[dict[str, Any]]:
    """What waits for the person's word, the newest first, as the site is told it."""
    w = approvals.waiting(uid, ws)
    label = approvals._kind
    out = [(x["asked"], {"id": f"ask:{x['id']}", "text": x["text"]}) for x in w["asks"]]
    out += [(a["asked"], {"id": a["id"], "text": _in_words(lambda a=a: _act(a))}) for a in apps_api.waiting(uid)]
    out += [(r["requested"], {"id": r["id"], "href": f"/approvals/runs/{r['id']}",
                              "text": _in_words(lambda r=r: t("에이전트 실행 요청: {what}", what=r["title"] or r["goal"]))}) for r in w["runs"]]
    out += [(g["asked"], {"id": f"grant:{g['kind']}:{g['name']}:{g['version']}", "text": _in_words(lambda g=g: t("승인 요청: {what}", what=f"{label(g['kind'])} {g['name']}"))})
            for g in w["grants"]]
    out += [(0.0, {"id": f"rule:{r['id']}", "text": _in_words(lambda r=r: t("제안된 규칙: {what}", what=r["message"] or r["id"]))}) for r in w["rules"]]
    return [x for _, x in sorted(out, key=lambda p: -(p[0] if isinstance(p[0], (int, float)) else 0.0))][:STANDS_MAX]


def _mark(path: Path) -> tuple[int, ...]:
    """What changes when a store is written: of its file and of what is written ahead of it."""
    out: tuple[int, ...] = ()
    for p in (path, path.with_name(path.name + "-wal")):
        try:
            st = p.stat()
            out += (st.st_mtime_ns, st.st_size)
        except OSError:
            out += (0, 0)
    return out


class Teller:
    """`send`: gives one person's whole list to the site; what it returns is how long to leave it before trying again, 0 when
    it was taken."""

    def __init__(self, data_dir: Path, stores: Callable[[str], Handbook], lock: AbstractContextManager[Any], send: Callable[[str, list[dict[str, Any]]], float]):
        self.users, self.acts = data_dir / "users", data_dir / "acts.db"
        self.stores, self.lock, self.send = stores, lock, send
        self.seen: dict[Path, tuple[int, ...]] = {}
        self.due: dict[str, tuple[float, float]] = {}  # uid: since when it has changed, and when it is read
        self.said: dict[str, list[str]] = {}
        self.shut = 0.0  # until when the site is left alone: it did not take what it was told
        self.over = threading.Event()

    def look(self, now: float) -> None:
        for p in self.users.glob("*.db"):
            had, mark = self.seen.get(p), _mark(p)
            if had == mark:
                continue
            self.seen[p] = mark
            if had is not None or time.time() - max(mark[0], mark[2]) / 1e9 < RECENT:
                self._changed(p.stem, now)
        if (had := self.seen.get(self.acts)) != (mark := _mark(self.acts)):  # one file, everybody's
            self.seen[self.acts] = mark
            for uid in (set(apps_api.people()) | {u for u, ids in self.said.items() if any(i.startswith("act:") for i in ids)}) if had is not None else ():
                self._changed(uid, now)

    def _changed(self, uid: str, now: float) -> None:
        since = self.due.get(uid, (now, 0.0))[0]
        self.due[uid] = (since, min(now + STILL, since + MOST))

    def tell(self, now: float) -> None:
        for uid, (_, when) in list(self.due.items()):
            if when > now or self.shut > now:
                continue
            del self.due[uid]
            try:
                with self.lock:
                    things = standing(uid, Workspace(self.stores(uid)))
                ids = [x["id"] for x in things]
                if self.said.get(uid) == ids:
                    continue
                if wait := self.send(uid, things):
                    self.shut = now + wait
                    self.due[uid] = (now, now)
                else:
                    self.said[uid] = ids
            except Exception:  # noqa: BLE001 — one person's store never keeps the others from being told
                log.exception("what waits for %s was not told", uid)
                self.due[uid] = (now, now + AGAIN)

    def run(self) -> None:
        while not self.over.wait(LOOK):
            try:
                now = time.monotonic()
                self.look(now)
                self.tell(now)
            except Exception:  # noqa: BLE001 — a folder that cannot be read now is looked at again
                log.exception("the stores could not be looked at")

    def start(self) -> Teller:
        threading.Thread(target=self.run, name="rhb-telling", daemon=True).start()
        return self


def to_site(key: Any, apps_url: str, issuer: str) -> Callable[[str, list[dict[str, Any]]], float]:
    """The way to portal/notices.py: under this service's own key, which names the person."""
    client = http.Client(timeout=10, workers=1, direct=True)

    def send(uid: str, things: list[dict[str, Any]]) -> float:
        headers = {"authorization": f"Bearer {tokens.issue(key, acting.ACTOR, f'{issuer}{SPEAKS}', uid)}", "x-requested-with": "fetch", "content-type": "application/json"}
        try:
            r = client._send("PUT", f"{apps_url}{SPEAKS}/{APP}/{KIND}", json.dumps({"standing": things}, ensure_ascii=False).encode(), headers)
        except http.HttpError as e:
            log.warning("what waits for %s was not told: %s", uid, e)
            return AGAIN
        if r.status_code == 200:
            return 0.0
        log.warning("what waits for %s was not taken: %s %s", uid, r.status_code, r.text[:200])
        return AGAIN if r.status_code >= 500 else 10 * AGAIN
    return send
