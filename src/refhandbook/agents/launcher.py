"""The launcher, kept loaded: one process that has the sandbox's code in memory and forks for each command.

A fresh interpreter for every command costs some 70 ms before the sandbox is even begun; a fork of one that has already
read everything costs about one. What runs is the same code (sandbox.main) on the same spec file, and what the sandbox
is made of is made anew for each command as before: its own process, session, cgroup, namespaces, root, Landlock and
seccomp. Nothing of one command is there for the next: the kept process only reads a path and forks.

Why it is a process of its own and not the runner: the runner has threads (a fork would copy their locks as they stood)
and holds people's keys; this one is started by exec, has one thread, and holds nothing but code.

    runner ── socket pair ──► kept process: (path of the spec, [stdout, stderr, status])
                                   └─ fork ─► this command's launcher, on status: "+" and its pidfd; then, told
                                              to go on, the sandbox; then its exit code

It ends when the runner does (its socket closes). If it cannot be had, a command is started the old way, by a fresh
interpreter (sandbox.command): slower, and no different otherwise.
"""

from __future__ import annotations

import contextlib
import gc
import logging
import os
import select
import signal
import socket
import subprocess
import sys
import threading

from . import sandbox

log = logging.getLogger("refhandbook.runner")
HELLO, GO = b"+", b"!"  # no command runs before GO: one that was given up is not run twice
PATIENCE = 10.0  # seconds a command's launcher may take to say HELLO (the kept process may be loading)
PATH_MAX = 4096


def _take(sock: socket.socket, size: int, fds: int) -> tuple[bytes, list[int]]:
    """A message and the descriptors that came with it, none of which a command's exec keeps. (socket.recv_fds leaves
    its flags unused, so they are closed to exec here; nothing else runs in the kept process meanwhile.)"""
    said, got, _, _ = socket.recv_fds(sock, size, fds)
    for fd in got:
        os.set_inheritable(fd, False)
    return said, got


class Run:
    """A command's launcher, as the runner holds it: what subprocess.Popen says of a process, for one that is not its
    own child. Its end is heard, not asked for."""

    def __init__(self, status: socket.socket, pidfd: int):
        self.status, self.pidfd, self.returncode = status, pidfd, None

    def wait(self, timeout: float | None = None) -> int:
        if self.returncode is None:
            p = select.poll()
            p.register(self.status, select.POLLIN)
            if not p.poll(None if timeout is None else max(timeout, 0.0) * 1000):
                raise subprocess.TimeoutExpired("sandbox", timeout or 0.0)
            said = self.status.recv(16)
            self.returncode = int(said) if said else -signal.SIGKILL  # gone without a word
            self.status.close()
            os.close(self.pidfd)
        return self.returncode

    def send_signal(self, sig: int) -> None:
        if self.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                signal.pidfd_send_signal(self.pidfd, sig)


class Launcher:
    """The runner's end: the kept process, started when first needed and again if it is gone."""

    def __init__(self) -> None:
        self.lock, self.sock, self.proc = threading.Lock(), None, None

    def _have(self) -> socket.socket:
        if self.sock is None:
            here, there = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
            with there:
                try:
                    self.proc = subprocess.Popen(
                        [sys.executable, "-I", "-m", "refhandbook.agents.launcher", str(there.fileno())],
                        pass_fds=[there.fileno()], stdin=subprocess.DEVNULL, start_new_session=True)
                except BaseException:
                    here.close()
                    raise
            self.sock = here
        return self.sock

    def _drop(self, sock: socket.socket | None) -> None:
        with self.lock:
            if sock is not None and self.sock is sock:  # not one another thread has started since
                self.close()

    def close(self) -> None:
        """End it. It keeps nothing, and the commands it started go on."""
        if self.sock is not None:
            self.sock.close()
            self.sock = None
        if self.proc is not None:
            self.proc.kill()
            self.proc.wait()
            self.proc = None

    def warm(self) -> None:
        """Have it ready before the first command. It loads by itself; nothing waits for it."""
        with contextlib.suppress(OSError), self.lock:
            self._have()

    def start(self, spec_path: str, stdout: int, stderr: int) -> Run | subprocess.Popen:
        for _ in range(2):  # one that had died is started again, once
            sock = None
            here, there = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
            try:
                with there:
                    with self.lock:
                        sock = self._have()
                        socket.send_fds(sock, [os.fsencode(spec_path)], [stdout, stderr, there.fileno()])
                here.settimeout(PATIENCE)
                said, fds = _take(here, len(HELLO), 1)
                if said == HELLO and fds:
                    here.send(GO)
                    here.settimeout(None)
                    return Run(here, fds[0])
            except OSError:
                pass
            here.close()
            self._drop(sock)
        log.warning("no kept launcher to be had: this command is started by a fresh interpreter")
        return subprocess.Popen(sandbox.command(spec_path), stdout=stdout, stderr=stderr, stdin=subprocess.DEVNULL,
                                start_new_session=True)


_shared = Launcher()  # one for the process: every store's runner is the same service, as the same user
start, warm = _shared.start, _shared.warm


# ── the kept process ─────────────────────────────────────────────────────


def _command(control: socket.socket, path: str, fds: list[int]) -> None:
    """In the fork: this command's launcher, from here to its end as a fresh interpreter's (sandbox.main)."""
    code = 125
    try:
        control.close()
        signal.signal(signal.SIGCHLD, signal.SIG_DFL)
        os.setsid()
        out, err, status = fds
        null = os.open(os.devnull, os.O_RDONLY)
        for fd, to in ((null, 0), (out, 1), (err, 2)):
            os.dup2(fd, to)
            os.close(fd)
        said = socket.socket(fileno=status)
        me = os.pidfd_open(os.getpid())
        socket.send_fds(said, [HELLO], [me])
        os.close(me)
        if said.recv(len(GO)) != GO:
            os._exit(code)
        code = sandbox.main([path])
        sys.stderr.flush()
        said.send(str(code).encode())
    except BaseException as e:  # noqa: BLE001 — nothing of a command's comes back into the kept process
        with contextlib.suppress(OSError):
            os.write(2, f"sandbox: {e}\n".encode())
    finally:
        os._exit(code)


def serve(control: socket.socket) -> int:
    signal.signal(signal.SIGCHLD, signal.SIG_IGN)  # the kernel buries them: their codes are said on `status`
    gc.collect()
    gc.freeze()  # what is loaded stays shared with every fork
    while True:
        path, fds = _take(control, PATH_MAX, 3)
        if not path:
            return 0  # the runner is gone
        try:
            if len(fds) == 3 and os.fork() == 0:
                _command(control, os.fsdecode(path), fds)
        except OSError:
            pass  # no process to be had: its status closes unsaid, and the runner starts it otherwise
        for fd in fds:
            os.close(fd)


if __name__ == "__main__":
    sys.exit(serve(socket.socket(fileno=int(sys.argv[1]))))
