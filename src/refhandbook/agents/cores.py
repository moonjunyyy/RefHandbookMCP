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

All the runs together stand on a part of the machine, not on all of it. Each run is held to its own number, several go at
once, and their sum is more than a machine has (measured 2026-12-29 with 8 a run and 8 at once on 32: three runs kept 26
processors busy and the rest of the machine waited). So the seats are drawn from so many processors only (`room`: the
administrator's RHB_SANDBOX_CPUS, else SHARE of the machine's), whole physical cores from the far end, and the cgroup above
all the runs is held to as many (sandbox.Cgroups.prepare): nothing of a run sits on the others, and one that puts itself
there gains nothing. A run given more than that part has all of the part, not the machine.
"""

from __future__ import annotations

import logging
import math
import os
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

IDLE = 0.1  # what a run that does nothing counts for: it may begin to
SETTLED = 0.5  # seconds: over less than this, what a run used says little
SHARE = 0.5  # of the machine's processors, what all the runs together stand on unless the administrator says a number


def room(there: int) -> int:
    """How many of the machine's `there` processors all the runs together stand on: the administrator's number
    (RHB_SANDBOX_CPUS; `all` for every one of them), else SHARE of them; at least one, at most all. What cannot be read
    is said in the log and left at SHARE: a slip there takes no one's container away."""
    n = given = max(int(there * SHARE), 1)
    said = os.environ.get("RHB_SANDBOX_CPUS", "").strip().lower()
    if said == "all":
        n = there
    elif said:
        try:
            n = int(said)
            if n < 1:
                raise ValueError(said)
        except ValueError:
            log.warning("RHB_SANDBOX_CPUS: %r is not a number of processors above 0, nor 'all'", said)
            n = given
    return min(n, there)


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
    """The processors of this machine the runs stand on, and which run stands on which. One for the process: every
    store's runs are on the same machine. `room`: how many of the machine's they have together (None: all)."""

    def __init__(self, cpus: Iterable[int] | None = None, core: Callable[[int], str] = physical,
                 clock: Callable[[], float] = time.monotonic, room: int | None = None):
        every = sorted(os.sched_getaffinity(0) if cpus is None else cpus)
        of = {c: core(c) for c in every}
        first: dict[str, int] = {}
        for c in every:
            first.setdefault(of[c], c)
        self.whole = room is None or room >= len(every)  # the runs have the machine: one given all of it is put nowhere
        # theirs is the far end, the threads of a physical core together: what is left to the machine is whole cores too
        self.cpus = every if self.whole else sorted(sorted(every, key=lambda c: (first[of[c]], c))[-max(room or 1, 1):])
        self.core = {c: of[c] for c in self.cpus}
        self.clock, self.lock = clock, threading.Lock()
        self.seats: dict[str, _Seat] = {}

    @property
    def held(self) -> int | None:
        """How many processors' worth the cgroup above all the runs is held to; None: no limit of its own."""
        return None if self.whole else len(self.cpus)

    def take(self, key: str, share: float, used: Callable[[], float | None] = lambda: None) -> list[int] | None:
        """A place for a run that was given `share` processors, until give(key). None: it has the whole machine. One
        given more than the runs have together stands on all of theirs."""
        n = max(math.ceil(share), 1)
        if n >= len(self.cpus):
            return None if self.whole else list(self.cpus)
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
        _shared = Cores(room=room(len(os.sched_getaffinity(0))))
    return _shared
