"""What the site asks of systemd, in a container that has none: the units its installer writes are read and run as they say.

One process holds them (`python3 units.py serve`): the sockets a service is handed, the services, their logs. `systemctl` is
a line that asks it. It knows what the site's units use and refuses the rest; what cannot be had here (another user, a private
/tmp, a filtered system call) is passed by without a word, for a bed is no place to try a service's confinement."""

from __future__ import annotations

import json
import os
import re
import shlex
import signal
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

UNITS, RUN, LOG = Path("/etc/systemd/system"), Path("/run/bed"), Path("/var/log/bed")
ASK = RUN / "units.sock"
AGAIN = 5  # times a service that ends badly is started again
DIRECTORIES = {"State": "/var/lib", "Configuration": "/etc", "Logs": "/var/log", "Runtime": "/run", "Cache": "/var/cache"}


def parsed(text: str) -> dict[str, list[str]]:
    """A unit's lines by their names; one that is empty takes back what was said before it, as systemd has it."""
    out: dict[str, list[str]] = {}
    for line in re.sub(r"\\\n", " ", text).splitlines():
        line = line.strip()
        if not line or line[0] in "#;[":
            continue
        name, _, value = line.partition("=")
        if value.strip():
            out.setdefault(name.strip(), []).append(value.strip())
        else:
            out[name.strip()] = []
    return out


@dataclass
class Unit:
    name: str
    said: dict[str, list[str]] = field(default_factory=dict)
    held: list[socket.socket] = field(default_factory=list)  # a socket's, handed to its service
    process: subprocess.Popen | None = None
    wanted: bool = False
    failed: str = ""

    def one(self, name: str, plain: str = "") -> str:
        return (self.said.get(name) or [plain])[-1]


def environment(u: Unit) -> dict[str, str]:
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin:" + os.environ.get("PATH", ""), "LANG": "C.UTF-8", "HOME": "/var/empty",
           **{k: v for k, v in os.environ.items() if k in ("KRB5_CONFIG",)}}
    for line in u.said.get("Environment", []):
        env |= dict(x.split("=", 1) for x in shlex.split(line))
    for name in u.said.get("EnvironmentFile", []):
        path = Path(name.removeprefix("-"))
        if path.exists():
            for line in path.read_text().splitlines():
                if re.match(r"\s*[A-Za-z_]\w*=", line):
                    k, _, v = line.strip().partition("=")
                    env[k] = v.strip().strip('"')
        elif not name.startswith("-"):
            raise OSError(f"{path} is not there")
    for kind, top in DIRECTORIES.items():
        dirs = [Path(top) / x for x in u.one(f"{kind}Directory").split()]
        for d in dirs:
            d.mkdir(parents=True, exist_ok=True)
            d.chmod(int(u.one(f"{kind}DirectoryMode", "0755"), 8))
        if dirs:
            env[f"{kind.upper()}_DIRECTORY"] = ":".join(map(str, dirs))
    return env


class Units:
    def __init__(self, absent: dict[str, str]):
        self.absent, self.all, self.lock, self.ending = absent, {}, threading.RLock(), False

    def unit(self, name: str) -> Unit:
        name = name if name.rpartition(".")[2] in ("service", "socket", "timer", "path", "target") else f"{name}.service"
        with self.lock:
            u = self.all.setdefault(name, Unit(name))
        stem, at, instance = name.rpartition(".")[0].partition("@")
        file = UNITS / (f"{stem}@.{name.rpartition('.')[2]}" if at else name)
        u.said = parsed(file.read_text().replace("%i", instance)) if file.exists() else u.said
        if not u.said:
            raise LookupError(f"Unit {name} not found")
        return u

    def why_not(self, name: str) -> str:
        """Why a unit is not run here; '' when it is."""
        plain = name.partition("@")[0].partition(".")[0]
        return next((why for role, why in self.absent.items() if plain.partition("-")[2] == role), "")

    def socket_of(self, u: Unit) -> Unit | None:
        file = u.name.removesuffix(".service") + ".socket"
        return self.unit(file) if (UNITS / file).exists() else None

    def start(self, name: str) -> str:
        if self.why_not(name) or name.endswith((".timer", ".path", ".target")):
            return ""
        u = self.unit(name)
        with self.lock:
            if name.endswith(".socket"):
                if not u.held:
                    for at in u.said["ListenStream"]:
                        host, _, port = at.rpartition(":")
                        s = socket.socket()
                        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                        s.bind((host or "127.0.0.1", int(port)))
                        s.listen(512)
                        u.held.append(s)
                return ""
            if u.process and u.process.poll() is None:
                return ""
            u.wanted, u.failed = True, ""
            self.spawn(u)
        if u.one("Type") == "oneshot":
            return "" if u.process.wait() == 0 else self.last(u)
        time.sleep(0.15)
        return "" if u.process.poll() is None else self.last(u)

    def spawn(self, u: Unit) -> None:
        at = self.socket_of(u)
        fds = [s.fileno() for s in at.held] if at and at.held else []
        argv, env = shlex.split(u.one("ExecStart")), environment(u)
        LOG.mkdir(parents=True, exist_ok=True)

        def before() -> None:  # the sockets stand from 3 on, as systemd hands them
            os.setsid()
            os.umask(int(u.one("UMask", "0022"), 8))
            high = [os.dup2(fd, 200 + i) for i, fd in enumerate(fds)]
            for i, fd in enumerate(high):
                os.dup2(fd, 3 + i, inheritable=True)
                os.close(fd)
        if fds:
            env["LISTEN_FDS"] = str(len(fds))
            argv = ["/bin/sh", "-c", 'LISTEN_PID=$$ exec "$@"', "sh", *argv]
        with (LOG / f"{u.name}.log").open("ab") as log:
            u.process = subprocess.Popen(argv, env=env, cwd=u.one("WorkingDirectory", "/"), stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                         preexec_fn=before, close_fds=not fds)
        if u.one("Type") != "oneshot":
            threading.Thread(target=self.watch, args=(u, u.process), daemon=True).start()

    def watch(self, u: Unit, p: subprocess.Popen, times: int = 0) -> None:
        began = time.monotonic()
        code = p.wait()
        with self.lock:
            if self.ending or not u.wanted or u.process is not p:
                return
            u.failed = f"ended with {code}"
            if u.one("Restart") not in ("on-failure", "always") or (code == 0 and u.one("Restart") == "on-failure"):
                return
        times = 0 if time.monotonic() - began > 30 else times + 1
        if times < AGAIN:
            time.sleep(0.5)
            with self.lock:
                if u.wanted and not self.ending:
                    self.spawn(u)

    def last(self, u: Unit, n: int = 12) -> str:
        file = LOG / f"{u.name}.log"
        said = "\n".join(file.read_text(errors="replace").splitlines()[-n:]) if file.exists() else ""
        return f"{u.name} ended with {u.process.returncode if u.process else '?'}:\n{said}"

    def stop(self, name: str, how: int = signal.SIGTERM) -> str:
        u = self.all.get(name if "." in name else f"{name}.service")
        if u is None:
            return ""
        u.wanted = False
        for s in u.held:
            s.close()
        u.held.clear()
        if u.process and u.process.poll() is None:
            os.killpg(u.process.pid, how)
            try:
                u.process.wait(20)
            except subprocess.TimeoutExpired:
                os.killpg(u.process.pid, signal.SIGKILL)
                u.process.wait()
        return ""

    def ask(self, argv: list[str]) -> tuple[int, str]:
        flags, words = [a for a in argv if a.startswith("-")], [a for a in argv if not a.startswith("-")]
        verb, names = (words or [""])[0], words[1:]
        said: list[str] = []
        for name in names or [""]:
            full = name if not name or name.rpartition(".")[2] in ("service", "socket", "timer", "path", "target") else f"{name}.service"
            try:
                match verb:
                    case "daemon-reload" | "enable" | "disable" | "reset-failed":
                        if "--now" in flags:
                            said.append(self.start(full) if verb == "enable" else self.stop(full))
                    case "start":
                        said.append(self.start(full))
                    case "stop":
                        said.append(self.stop(full))
                    case "restart":
                        self.stop(full)
                        said.append(self.start(full))
                    case "reload":
                        u = self.all.get(full)
                        if u and u.process and u.process.poll() is None:
                            u.process.send_signal(signal.SIGHUP)
                        else:
                            said.append(f"{full} is not running")
                    case "kill":
                        u = self.all.get(full)
                        how = next((f.partition("=")[2] for f in flags if f.startswith("--signal=")), "SIGTERM")
                        if u and u.process and u.process.poll() is None:
                            u.process.send_signal(getattr(signal, how))
                    case "is-active":
                        u = self.all.get(full)
                        if not (u and (u.held or (u.process and u.process.poll() is None))):
                            return 3, "inactive"
                    case "status":
                        said.append("\n".join(f"{n}: {'on' if u.held or (u.process and u.process.poll() is None) else u.failed or 'off'}" for n, u in sorted(self.all.items())))
                        return 0, said[-1]
                    case _:
                        return 1, f"the bed's systemctl knows no {verb!r}"
            except (LookupError, OSError, KeyError) as e:
                said.append(str(e))
        wrong = "\n".join(filter(None, said))
        return int(bool(wrong)), wrong

    def end(self) -> None:
        self.ending = True
        for name in [n for n in reversed(self.all)]:  # what was started last goes first: the directory after what asks it
            self.stop(name)


def serve(absent: dict[str, str]) -> None:
    units = Units(absent)
    RUN.mkdir(parents=True, exist_ok=True)
    ASK.unlink(missing_ok=True)
    door = socket.socket(socket.AF_UNIX)
    door.bind(str(ASK))
    door.listen(16)

    def answer(c: socket.socket) -> None:
        with c, c.makefile("rwb") as f:
            code, said = units.ask(json.loads(f.readline()))
            f.write(json.dumps([code, said]).encode() + b"\n")

    def over(*_: object) -> None:
        units.end()
        ASK.unlink(missing_ok=True)
        os._exit(0)
    signal.signal(signal.SIGTERM, over)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    while True:
        try:
            c, _ = door.accept()
        except OSError:
            continue
        threading.Thread(target=answer, args=(c,), daemon=True).start()


def systemctl(argv: list[str]) -> int:
    with socket.socket(socket.AF_UNIX) as s:
        s.connect(str(ASK))
        with s.makefile("rwb") as f:
            f.write(json.dumps(argv).encode() + b"\n")
            f.flush()
            code, said = json.loads(f.readline())
    if said and not ("--quiet" in argv or "-q" in argv):
        print(said, file=sys.stderr if code else sys.stdout)
    return code


if __name__ == "__main__":
    if sys.argv[1:2] == ["serve"]:
        serve(json.loads(sys.argv[2]) if len(sys.argv) > 2 else {})
    else:
        sys.exit(systemctl(sys.argv[1:]))
