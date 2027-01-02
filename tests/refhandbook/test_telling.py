"""What waits for a person's word is told to the site (refhandbook/telling.py), whoever wrote it: the stores are looked at, and
what waits is said whole. That only what is new of it rings is the other side's (tests/portal/test_notices.py)."""

from __future__ import annotations

import json
import os
import threading
import time
from contextlib import nullcontext

import pytest

from portal import acting, tokens
from refhandbook import apps_api, server, telling, workqueue
from refhandbook.agents import http
from refhandbook.agents.team import Team
from refhandbook.agents.workspace import Workspace
from refhandbook.remote import UserStores

ACT = {"kind": "store", "app": "lablog", "deed": "write", "what": "store:lablog/days", "value": [1], "rev": "", "before": None}


@pytest.fixture
def world(tmp_path, monkeypatch):
    from refhandbook import graphs
    from refhandbook.acts import Acts

    class World:
        stores, acts, said, answers = UserStores(tmp_path), Acts(str(tmp_path / "acts.db")), [], []

        def send(self, uid, things):
            self.said.append((uid, things))
            return self.answers.pop(0) if self.answers else 0.0

        def ws(self, uid="mina"):
            return Workspace(self.stores(uid))

        def ask(self, text, uid="mina"):
            g = self.ws(uid).g
            with g.tx():
                return workqueue.put(g, lane="wait", kind="task", text=text)[0]

        def go(self, at, *more):
            """Looks at these moments; whom was told of what at them."""
            n = len(self.said)
            for now in (at, *more):
                self.teller.look(now)
                self.teller.tell(now)
            return [(uid, [x["id"] for x in things]) for uid, things in self.said[n:]]

    w = World()
    monkeypatch.setattr(server, "_user_store", w.stores)
    graphs.use_resolver(lambda: w.stores("mina"))
    monkeypatch.setattr(apps_api, "_acts", w.acts)
    monkeypatch.setattr(apps_api, "_hand", None)
    w.teller = telling.Teller(tmp_path, w.stores, nullcontext(), w.send)
    w.ws()
    assert w.go(0, 10) == [("mina", [])]  # a store that changed a moment before the start is read once
    return w


def test_what_was_asked_is_told_once_it_has_been_still(world):
    a = world.ask("어느 쪽으로 할까요")
    assert world.go(20, 22) == []
    b = world.ask("둘째 물음")
    assert world.go(23.9) == []  # it changed again: it is waited for a little more
    assert world.go(25, 28) == [("mina", [f"ask:{b}", f"ask:{a}"])] and world.said[-1][1][1]["text"] == "어느 쪽으로 할까요"
    assert world.go(40, 50) == []  # nothing changed
    g = world.ws().g
    with g.tx():
        workqueue.answer(g, [a], "왼쪽")
    assert world.go(60, 65) == [("mina", [f"ask:{b}"])]  # what was answered is not said any more


def test_a_store_that_goes_on_changing_is_not_waited_for_for_ever(world):
    first = world.ask("물음 0")
    told = []
    for i in range(12):
        world.ask(f"물음 {i + 1}")
        told += world.go(100 + 2 * i)
    assert len(told) == 1 and f"ask:{first}" in told[0][1]


def test_everything_that_waits_is_told_in_both_languages(world):
    ws = world.ws()
    ws.caps.add("policy", "wider", spec={"network": True, "commands": ["sh"]}, actor="model")
    run = Team(ws.g).request_run("가지를 만들고 시험한다", title="가지 만들기")
    aid = world.acts.put("mina", ACT)
    ((_, ids),) = world.go(20, 30)
    things = {x["id"]: x for x in world.said[-1][1]}
    assert set(ids) == set(things) == {aid, "grant:policy:wider:1", run}
    assert things[aid]["text"] == {"ko": "앱에 남긴 값 편집: lablog/days", "en": "Kept value to change: lablog/days"}
    r = next(x for i, x in things.items() if i.startswith("run:"))
    assert r["href"] == f"/approvals/runs/{r['id']}" and "가지 만들기" in r["text"]["ko"]
    json.dumps(list(things.values()))


def test_an_act_reaches_its_person_though_their_store_did_not_change(world):
    world.stores("joon")
    world.go(20, 30)
    aid = world.acts.put("joon", ACT)
    assert world.go(40, 45) == [("joon", [aid])]
    world.acts.settle("joon", aid, "done")
    assert world.go(60, 65) == [("joon", [])]


def test_looking_does_not_write_and_what_was_not_taken_is_told_again(world):
    a = world.ask("물음")
    world.answers = [60.0]
    assert world.go(20, 25) == [("mina", [f"ask:{a}"])]
    assert world.go(30, 84) == [] and world.go(86) == [("mina", [f"ask:{a}"])]
    mark = telling._mark(world.teller.users / "mina.db")
    telling.standing("mina", world.ws())
    assert telling._mark(world.teller.users / "mina.db") == mark


def test_a_store_that_has_been_still_for_long_is_not_opened_at_the_start(world, tmp_path):
    old = time.time() - 2 * telling.RECENT
    for p in (tmp_path / "users").glob("mina.db*"):
        if p.is_file():
            os.utime(p, (old, old))
    world.teller = telling.Teller(tmp_path, lambda uid: pytest.fail("opened"), nullcontext(), world.send)
    assert world.go(0, 10) == []


def test_ones_trouble_keeps_nobody_from_being_told(world):
    a, b = world.ask("물음"), world.ask("물음", "joon")
    real = world.teller.stores
    world.teller.stores = lambda uid: (_ for _ in ()).throw(OSError("busy")) if uid == "mina" else real(uid)
    assert world.go(20, 25) == [("joon", [f"ask:{b}"])]
    world.teller.stores = real
    assert world.go(86) == [("mina", [f"ask:{a}"])]


def test_the_way_to_the_site_is_signed_for_the_person_and_waits_when_it_is_not_taken(monkeypatch):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    key, sent, answer = Ed25519PrivateKey.generate(), [], [200]

    def _send(self, method, url, body, headers):
        sent.append((method, url, json.loads(body), headers))
        if answer[0] is None:
            raise http.HttpError("refused")
        return http.Response(answer[0], {}, b"{}")

    monkeypatch.setattr(http.Client, "_send", _send)
    send = telling.to_site(key, "http://127.0.0.1:8100", "https://www.m00nny.kr")
    assert send("mina", [{"id": "ask:1", "text": "물음"}]) == 0.0
    method, url, body, headers = sent[0]
    assert (method, url, body) == ("PUT", "http://127.0.0.1:8100/notices/refhandbook/waits", {"standing": [{"id": "ask:1", "text": "물음"}]})
    assert tokens.claims(key.public_key(), headers["authorization"].removeprefix("Bearer "), acting.ACTOR, "https://www.m00nny.kr/notices")["sub"] == "mina"
    for answer[0], wait in ((None, telling.AGAIN), (503, telling.AGAIN), (404, 10 * telling.AGAIN)):
        assert send("mina", []) == wait


def test_it_runs_beside_the_server(world):
    world.teller.start()
    a, until = world.ask("물음"), time.monotonic() + 15
    while not any(x["id"] == f"ask:{a}" for _, things in world.said for x in things) and time.monotonic() < until:
        threading.Event().wait(0.2)
    world.teller.over.set()
    assert any(x["id"] == f"ask:{a}" for _, things in world.said for x in things)
