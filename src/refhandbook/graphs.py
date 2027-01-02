"""Which store a call works on, and its graph. One bound store (the CLI, tests), or in remote mode the
signed-in user's (a resolver). No MCP import here, so the server and its CLI run the same code."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from .kernel import runtime
from .kernel.graph import Graph
from .store import Handbook

_hb: Handbook | None = None
_resolver: Callable[[], Handbook] | None = None
_here: ContextVar[Handbook | None] = ContextVar("refhandbook_store", default=None)


@contextmanager
def within(store: Handbook) -> Iterator[None]:
    """This store for the calls made inside, before a bound one or a resolver: the runner, whose crews each work on their
    own user's store, opens an agent's RefHandbook session and runs its handbook tools on its run's store (agents/crew.py)."""
    token = _here.set(store)
    try:
        yield
    finally:
        _here.reset(token)


def bind(hb: Handbook | None) -> None:
    """Use this store (tests, the CLI's --db)."""
    global _hb
    _hb = hb


def use_resolver(fn: Callable[[], Handbook] | None) -> None:
    """Remote mode: pick the store per call (the signed-in user's), instead of one bound store."""
    global _resolver
    _resolver = fn


def hb() -> Handbook:
    global _hb
    if (here := _here.get()) is not None:
        return here
    if _resolver is not None:
        return _resolver()
    if _hb is None:
        _hb = Handbook()
    return _hb


def G() -> Graph:
    """The graph of the store in use: migrated, with its packages and cards current."""
    return runtime.attach(hb()).g


def blocked() -> str:
    """Why a write to the graph of the store in use is refused ("" when it is not): the store could not be
    brought to this code's schema (runtime.attach says which way)."""
    return runtime.attach(hb()).blocked


def problems() -> list[str]:
    """The stages of opening the store in use that failed and were skipped."""
    return runtime.attach(hb()).problems
