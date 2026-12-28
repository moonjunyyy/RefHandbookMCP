"""A bell: one process waits, another says "look now".

What happened is in the store, and whoever waits reads it there; a ring only ends the wait. So one that is lost (no bell
was hung yet, the store's change was not committed yet) costs the wait up to its next look and nothing else, and
everyone who waits keeps looking now and then. Two waits are ended so: the runner's for something in its queue
(`runner`), and a call's for the end of its job (one bell for each wait, named after the job).

A bell is a datagram socket in `<store>.sandbox/bells/`, which no sandbox sees; both units run as the store's user.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import secrets
import select
import socket
import time
from collections.abc import Iterable, Iterator
from pathlib import Path

RUNNER = "runner"  # the bell of the store's runner
LONG = 100  # bytes: a socket's address holds 107, and a store may lie deep


@contextlib.contextmanager
def _address(path: Path) -> Iterator[str]:
    """What names the socket at `path`: the path, or a short one through its folder."""
    if len(os.fsencode(path)) < LONG:
        yield str(path)
        return
    fd = os.open(path.parent, os.O_PATH | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        yield f"/proc/self/fd/{fd}/{path.name}"
    finally:
        os.close(fd)


class Bell:
    """Hung at a path until closed. Where none can be hung, a wait is a sleep: the looks go on as they would."""

    def __init__(self, path: Path):
        self.path, self.sock, self.at = path, None, None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        except OSError:
            return
        try:
            sock.setblocking(False)
            path.unlink(missing_ok=True)  # one that died left it
            with _address(path) as at:
                sock.bind(at)
            self.at = path.lstat().st_ino
            self.sock = sock
        except OSError:
            sock.close()

    def __enter__(self) -> Bell:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        if self.sock is not None:
            self.sock.close()
            self.sock = None
            with contextlib.suppress(OSError):
                if self.path.lstat().st_ino == self.at:  # not one hung in its place since
                    self.path.unlink()

    def _quiet(self) -> None:
        """Take the rings that have come: one look answers them all."""
        with contextlib.suppress(OSError):
            while self.sock is not None:
                self.sock.recv(16)

    def wait(self, timeout: float) -> None:
        """Until it rings, `timeout` seconds at most."""
        wait_any([self], timeout)

    async def heard(self, timeout: float) -> None:
        """The same, in an event loop."""
        if self.sock is None:
            await asyncio.sleep(timeout)
            return
        with contextlib.suppress(TimeoutError, OSError):
            await asyncio.wait_for(asyncio.get_running_loop().sock_recv(self.sock, 16), timeout)
        self._quiet()


def wait_any(bells: Iterable[Bell], timeout: float) -> None:
    """Until one of them rings, `timeout` seconds at most."""
    hung = {s.fileno(): b for b in bells if (s := b.sock) is not None}
    hung.pop(-1, None)  # one that is being taken down
    if not hung:
        time.sleep(max(timeout, 0.0))
        return
    p = select.poll()
    for fd in hung:
        p.register(fd, select.POLLIN)
    for fd, _ in p.poll(max(timeout, 0.0) * 1000):
        hung[fd]._quiet()


def ring(path: Path) -> bool:
    """Ring the bell at `path`. False: none hangs there, or whoever hung it is gone (it is taken down)."""
    with contextlib.suppress(OSError), socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
        s.setblocking(False)  # a bell that is full of rings has been heard
        try:
            with _address(path) as at:
                s.sendto(b"!", at)
        except BlockingIOError:
            return True
        except ConnectionRefusedError:
            path.unlink(missing_ok=True)
            return False
        return True
    return False


def name_for(jid: str) -> str:
    return f"{jid.removeprefix('job:')}.{secrets.token_hex(3)}"


def ring_for(folder: Path, jid: str) -> None:
    """Ring every bell hung for a job."""
    with contextlib.suppress(OSError):
        for path in list(folder.glob(f"{jid.removeprefix('job:')}.*")):
            ring(path)
