"""Which processors a run stands on.

A container is given so many processors (`cpus`), and its cgroup sees to it that it takes no more. But that is a share of
time, and nobody inside can read it: a program that asks how many processors there are is told the machine's, starts a
worker for each, and they use the share up in the first part of every tenth of a second and stand still for the rest,
all at once. Measured with 8 of 32: a matrix product six times as slow, a pool of processes 1.6 times, everything else
in the container up to 70 ms late, and four times the memory and the reads of the disk at once. So a run is put on as
many processors as it was given, and what asks (sched_getaffinity, and /sys/devices/system/cpu/online, which the C
library reads: sandbox.build_root) is told that number. The share stays as it was: a run may put itself elsewhere, and
gains nothing by it.

Which ones: those the other runs use least, one to a physical core before two. What a run uses is read from its cgroup,
since many wait or sleep, and two that work should not share while the processors of one that sleeps stand idle. A run
keeps its place to its end.
"""

from __future__ import annotations

import math
import os
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

IDLE = 0.1  # what a run that does nothing counts for: it may begin to
SETTLED = 0.5  # seconds: over less than this, what a run used says little


def usage(leaf: str | Path | None) -> float | None:
    """The processor seconds a cgroup has used, None where that cannot be read."""
    try:
        said = Path(leaf or "", "cpu.stat").read_text() if leaf else ""
        return int(said.split("usage_usec", 1)[1].split(None, 1)[0]) / 1e6
    except (OSError, IndexError, ValueError):
        return None


def memory(leaf: str | Path | None, most: bool = False) -> int | None:
    """The bytes a cgroup holds and cannot give back (a file it has read and is done with counts for nothing), or the
    `most` it ever had, such files and all; None where that cannot be read."""
    try:
        at = Path(leaf or "")
        if most:
            return int((at / "memory.peak").read_text()) if leaf else None
        spare = (at / "memory.stat").read_text().split("\ninactive_file ", 1)[1].split(None, 1)[0] if leaf else 0
        return max(0, int((at / "memory.current").read_text()) - int(spare)) if leaf else None
    except (OSError, IndexError, ValueError):
        return None


def physical(cpu: int) -> str:
    """The physical core a processor is a thread of, by the list of its threads."""
    try:
        return Path(f"/sys/devices/system/cpu/cpu{cpu}/topology/thread_siblings_list").read_text().strip()
    except OSError:
        return str(cpu)


@dataclass
class _Seat:
    cpus: list[int]
    used: Callable[[], float | None]
    at: float
    then: float = 0.0  # what it had used at `at`
    share: float = 1.0  # of its processors, how much it used lately; one that has just begun is taken to use them all

    def look(self, now: float) -> float:
        if now - self.at >= SETTLED and (used := self.used()) is not None:
            self.share = min(max(used - self.then, 0.0) / ((now - self.at) * len(self.cpus)), 1.0)
            self.at, self.then = now, used
        return max(self.share, IDLE)


class Cores:
    """The processors of this machine, and which run stands on which. One for the process: every store's runs are on the
    same machine."""

    def __init__(self, cpus: Iterable[int] | None = None, core: Callable[[int], str] = physical,
                 clock: Callable[[], float] = time.monotonic):
        self.cpus = sorted(os.sched_getaffinity(0) if cpus is None else cpus)
        self.core = {c: core(c) for c in self.cpus}
        self.clock, self.lock = clock, threading.Lock()
        self.seats: dict[str, _Seat] = {}

    def take(self, key: str, share: float, used: Callable[[], float | None] = lambda: None) -> list[int] | None:
        """A place for a run that was given `share` processors, until give(key). None: it has the whole machine."""
        n = max(math.ceil(share), 1)
        if n >= len(self.cpus):
            return None
        with self.lock:
            now = self.clock()
            on_cpu, on_core = dict.fromkeys(self.cpus, 0.0), dict.fromkeys(self.core.values(), 0.0)
            for seat in self.seats.values():
                w = seat.look(now)
                for c in seat.cpus:
                    on_cpu[c] += w
                    on_core[self.core[c]] += w
            free, got = set(self.cpus), []
            for _ in range(n):
                c = min(free, key=lambda c: (round(on_cpu[c], 3), round(on_core[self.core[c]], 3), c))
                free.discard(c)
                got.append(c)
                on_core[self.core[c]] += 1.0
            self.seats[key] = _Seat(sorted(got), used, now)
            return sorted(got)

    def give(self, key: str) -> None:
        with self.lock:
            self.seats.pop(key, None)


def listed(cpus: Iterable[int]) -> str:
    """Processors as the kernel lists them: 0-3,8."""
    out: list[list[int]] = []
    for c in sorted(cpus):
        if out and c == out[-1][1] + 1:
            out[-1][1] = c
        else:
            out.append([c, c])
    return ",".join(str(a) if a == b else f"{a}-{b}" for a, b in out)


_shared: Cores | None = None


def machine() -> Cores:
    global _shared
    if _shared is None:
        _shared = Cores()
    return _shared
