"""Shared helpers: a graph with the packages installed, a store with a session, and the schema-2 store that
the graph-only migration is tested on (data/store_v2.sql.gz, built by data/make_v2_store.py with 0.10)."""

from __future__ import annotations

import gzip
import re
import sqlite3
from pathlib import Path

import pytest

from refhandbook import Handbook, entry_api, graphs, work_api
from refhandbook.kernel import Graph, migrate

_TEMPLATE: list[sqlite3.Connection] = []
V2 = Path(__file__).parent / "data" / "store_v2.sql.gz"


def fresh_graph() -> Graph:
    """A graph with the packages installed (copied from a template: installing takes a while)."""
    if not _TEMPLATE:
        db = sqlite3.connect(":memory:", check_same_thread=False)
        migrate.install(Graph(db))
        _TEMPLATE.append(db)
    db = sqlite3.connect(":memory:", check_same_thread=False)
    _TEMPLATE[0].backup(db)
    return Graph(db)


def v2_store(path: Path) -> Path:
    """A copy of the schema-2 store at `path` (a file: the migration backs it up beside itself)."""
    db = sqlite3.connect(path)
    db.executescript(gzip.open(V2, "rt", encoding="utf-8").read())
    db.commit()
    db.close()
    return path


def token(out: str) -> str:
    return re.match(r"SESSION (\S+)", out).group(1)


def node_id(out: str) -> str:
    """The id in a result that begins '<short name> <id> …' or 'entry <id>: …'."""
    return out.split()[1].rstrip(":")


def said(out: str) -> str:
    """A result without its last line, what the session holds (workqueue.have_line)."""
    head, _, last = out.rpartition("\n")
    return head if last.startswith("HAVE (") else out


class Work:
    """One conversation on a store: its session, and the commands with the session filled in."""

    def __init__(self, hb: Handbook):
        self.hb = hb
        graphs.bind(hb)
        self.s = token(work_api.start())
        self.g = graphs.G()

    def topic(self, title: str = "Log chart", name: str = "geo", **kw) -> str:
        return node_id(entry_api.entry_node(title, name=name, **kw))

    def add(self, type: str, text: str, topic: str = "geo", **kw) -> str:
        return node_id(work_api.add(self.s, type, text, topic, **kw))

    def set(self, node: str, field: str, value: str) -> str:
        return said(work_api.set_field(self.s, node, field, value))

    def link(self, src: str, type: str, dst: str) -> str:
        return said(work_api.link(self.s, src, type, dst))

    def end(self, **kw) -> str:
        return work_api.end(self.s, **kw)


@pytest.fixture(autouse=True)
def _gates_off(monkeypatch):
    """The gates (gates.py) are tested in test_gates.py; the tests of everything else run without them."""
    from refhandbook import gates, review

    monkeypatch.setattr(gates, "ENABLED", False)
    monkeypatch.setattr(review, "ENABLED", False)  # the review (review.py) is tested in test_review.py


@pytest.fixture
def hb():
    hb = Handbook(":memory:")
    graphs.bind(hb)
    yield hb
    graphs.bind(None)
    assert not hb.db.in_transaction, "a transaction was left open: what is written after it is seen by no one else"


@pytest.fixture
def w(hb):
    """A store with an open session and the topic `geo`."""
    w = Work(hb)
    w.E = w.topic()
    return w


@pytest.fixture(autouse=True)
def _forms_free(monkeypatch):
    """A script without a form waits for the user (agents/forms.py, tested in test_forms.py); the tests of everything
    else add such scripts freely."""
    from refhandbook.agents import forms

    monkeypatch.setattr(forms, "REQUIRED", False)
