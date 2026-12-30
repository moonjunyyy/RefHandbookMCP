"""The test bed: the site's host made small, with people in it who are nobody's, and what they had by each release (docs/bed.md).
Run in its container, with the system's Python.

    bed.py layers                      its layers, and which are made
    bed.py run [-- COMMAND …]          the host up, a command run in it, the host down again (none: its units are said)
    bed.py try TREE [-- COMMAND …]     a tree of the site installed over what people have, the installer's own way; then what each
                                       of them is answered is held against what they were answered before
    bed.py round TREE                  that, and back to the release it was put over: the tree's own way back
    bed.py back NAME [-- COMMAND …]    the same the other way: the stores taken back and an earlier release installed (docs/site.md)
    bed.py stores FOLDER               the services' stores as they are, one .sql each, for the suite that runs without all this
    bed.py recipe                      the script that makes the container's own unit, bed-host (host.sh)

`--on NAME`, before the command: up to that layer, in place of all of them. A layer that is not made yet is made on the way and
kept (--store, /work/bed); what a command does on top of them is gone with its run."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import pwd
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import time
import tomllib
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any

import units
from person import Answer, Person, Refused
from realm import CERTS, SOCKET, Realm, write

HERE = Path(__file__).resolve().parent
SAID = tomllib.loads((HERE / "bed.toml").read_text())
FIRST = SAID["first"][0]["uid"]  # the site's administrator, who is there before it
REPOSITORY = Path(os.environ.get("BED_REPOSITORY", HERE.parents[1]))
LAYERS = ["realm", *(x["name"] for x in SAID["layer"])]  # the lowest first
MARK = Path("/var/lib/bed.json")  # the layers it stands on
PLAIN = {f: Path(f"/etc/{f}.image") for f in ("passwd", "group")}
ROLES = ("portal", "sso", "apps", "vault", "calendar", "mail", "handbook")
PEOPLE, PROJECTS = range(10001, 60000), range(30000, 40000)
KINDS = (".socket", ".service")


class Stopped(Exception):
    """The installer said no, and what it said."""


class Bed:
    def __init__(self, store: Path = Path("/work/bed")) -> None:
        self.store = store
        self.realm = Realm(SAID["host"])
        self.name, self.ports = self.realm.name, SAID["host"]["ports"]
        self.domain = f"www.{self.realm.domain}"
        self.process: subprocess.Popen | None = None

    # ── up and down
    @contextmanager
    def up(self, whole: bool = True) -> Iterator[Bed]:
        self.start()
        try:
            if whole:
                self.host()
            yield self
        finally:
            self.process.send_signal(signal.SIGTERM)
            self.process.wait(60)

    def start(self) -> None:
        self.realm.names()
        write("/usr/bin/systemctl", f'#!/bin/sh\nexec python3 {HERE}/units.py "$@"\n', 0o755)
        self.users([], [])
        for unit, line in (("nginx", "/usr/sbin/nginx -g 'daemon off;'"), ("bed-router", "/usr/sbin/nginx -c /etc/nginx/router.conf -g 'daemon off;'"), ("bed-nss", f"/usr/bin/python3 {HERE}/bed.py nss")):
            write(units.UNITS / f"{unit}.service", f"[Service]\nExecStart={line}\n")
        shutil.rmtree(units.RUN, ignore_errors=True)
        self.process = subprocess.Popen([sys.executable, str(HERE / "units.py"), "serve", json.dumps(SAID["absent"])], start_new_session=True)
        self.until(units.ASK.exists, "the units' process")

    def directory(self) -> None:
        self.ask("start", "slapd")
        self.until(lambda: not subprocess.run(["ldapwhoami", "-Q", "-Y", "EXTERNAL", "-H", SOCKET], capture_output=True).returncode, "slapd")

    def kerberos(self) -> None:
        self.ask("start", "krb5-kdc", "krb5-admin-server")

    def host(self) -> None:
        """Everything a host starts by itself: the directory, the KDC, NSS, and the site's own units, if it is installed."""
        self.directory()
        self.kerberos()
        self.ask("start", "bed-nss")
        self.arrived(FIRST)
        if self.installed():
            self.front()
            mine = sorted(p.name for p in units.UNITS.glob(f"{self.name}-*") if p.suffix in KINDS and "@" not in p.name)
            for kind in KINDS:
                self.ask("start", *(u for u in mine if u.endswith(kind)))
            self.answers()

    def ask(self, *argv: str) -> None:
        if units.systemctl(list(argv)):
            raise SystemExit(f"systemctl {' '.join(argv)}: above")

    @staticmethod
    def until(true: Callable[[], object], what: str, seconds: float = 40) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                if true():
                    return
            except (OSError, KeyError, Refused):
                pass
            time.sleep(0.05)
        raise SystemExit(f"{what}: not there after {seconds:.0f} s (/var/log/bed)")

    # ── who there is, as NSS says it: the image's own, the services', and the directory's
    def users(self, people: list[dict], groups: list[dict]) -> None:
        me, mine = os.getuid(), os.getgid()
        said = {"passwd": [f"{self.name}-{r}:x:{me}:{mine}::/nonexistent:/usr/sbin/nologin" for r in ROLES] + [f"{p['uid']}:x:{p['uidNumber']}:{p['gidNumber']}::{p['homeDirectory']}:{p['loginShell']}" for p in people],
                "group": [f"{self.name}-{r}:x:{mine}:" for r in ROLES] + [f"{g['cn']}:x:{g['gidNumber']}:{','.join(g['memberUid'])}" for g in groups]}
        for file, lines in said.items():
            real, plain = Path("/etc") / file, PLAIN[file]
            if not plain.exists():
                shutil.copy(real, plain)
            text = plain.read_text().rstrip("\n") + "\n" + "\n".join(lines) + "\n"
            if real.read_text() != text:
                new = real.with_name(f".{file}.new")
                new.write_text(text)
                new.chmod(0o644)
                new.replace(real)
        for top, names in (("/data", [p["uid"] for p in people]), ("/home", [p["uid"] for p in people]), ("/project", [g["cn"] for g in groups if int(g["gidNumber"]) in PROJECTS])):
            for name in names:
                (Path(top) / name).mkdir(parents=True, exist_ok=True)

    def nss(self) -> None:
        while True:
            try:
                self.users(*self.realm.accounts())
            except SystemExit as e:
                print(e, flush=True)
            time.sleep(0.3)

    # ── the site
    def installed(self) -> bool:
        return (units.UNITS / f"{self.name}-portal.service").exists()

    def front(self) -> None:
        """nginx, and the router before it: what the installer rendered for the router's administrator, on a port one may take here."""
        conf = Path(f"/etc/{self.name}/router/{self.domain}.conf").read_text().replace("listen 443 ssl", f"listen {self.realm.at}:{self.ports['router']} ssl")
        write("/etc/nginx/router.conf", "worker_processes 1;\npid /run/bed-router.pid;\nerror_log /var/log/nginx/router.log;\nevents {}\nhttp {\ninclude mime.types;\naccess_log off;\n" + conf + "}\n")
        Path("/var/log/nginx").mkdir(parents=True, exist_ok=True)
        self.ask("restart", "nginx", "bed-router")

    def answers(self) -> None:
        anyone = self.person("anyone")
        self.until(lambda: anyone.ask("GET", "/auth/healthz").status == 200, "the site")
        first = self.person(FIRST).sign_in()
        for path in ("/account/api/v1/me", "/calendar/api/v1/calendars", "/vault/api/v1/vaults", "/apps/site/api/me", "/agents/api/v1/me"):
            self.until(lambda path=path: first.ask("GET", path, ok=False).status not in (502, 503, 504), path)

    def install(self, tree: Path) -> str:
        """The site's installer, run on a tree as an administrator runs it, and then what it leaves for the directory's one."""
        site = tree / "deploy"
        write(site / "site.local.toml", f"""
            [site]
            aliases = []
            router = "{self.realm.at}"
            listen = {self.ports['nginx']}
            router_address = "{self.realm.at}"
            router_cert = "{CERTS}/www.pem"
            router_key = "{CERTS}/www.key"
            ldap_uri = "{self.realm.uri}"
            smb_host = "samba.{self.realm.domain}"
            contact = "reports@{self.realm.domain}"
            """)
        vault = Path(f"/etc/{self.name}-vault/vault.env")
        if not vault.exists():
            model = Path("/var/lib/bed/photo-model")
            shutil.copytree(HERE.parent / "photo-model", model)
            write(vault, f"# nothing stages people's folders here (bed.toml, absent): the service reads them where they are\nPORTAL_VAULT_STAGE=\nPORTAL_PHOTO_MODEL={model}\n", 0o640)
        for d in ("sites-enabled/default", "sites-available/default"):
            (Path("/etc/nginx") / d).unlink(missing_ok=True)
        if not self.installed():
            self.ask("start", "nginx")
        def run(offline: str) -> str:
            return self.do("/usr/bin/python3", str(HERE / "as_root.py"), "portal.deploy", str(site / "site.toml"), cwd=tree, PYTHONPATH=str(tree / "src"), HOME="/tmp",
                           UV_OFFLINE=offline, UV_CACHE_DIR=os.environ.get("BED_UV_CACHE", "/opt/bed/uv-cache"), UV_LINK_MODE="copy", UV_NO_PROGRESS="1")
        try:
            said = run("1")
        except Stopped as e:
            if "network was disabled" not in str(e):
                raise
            said = run("0")  # packages bed-host did not bring: this tree's lock has others
        if self.realm.merge():
            self.ask("restart", "krb5-admin-server")
        self.front()
        self.answers()
        return said

    def back(self, name: str) -> str:
        """An earlier release over a later one, as docs/site.md says: what it does not know goes out of the stores first."""
        *most, last = name.split(".")
        at = Path(f"/opt/{self.name}-site")
        said = self.do(str(at / ".venv/bin/refhandbook"), "stores", "--site", f"/etc/{self.name}/site.toml", "back", "--before", ".".join((*most, str(int(last) + 1))), "--yes", cwd=at)
        with self.tree(next(x["rev"] for x in SAID["layer"] if x["name"] == name)) as tree:
            return said + self.install(tree)

    @staticmethod
    def do(*argv: str, cwd: Path, **env: str) -> str:
        r = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, env=os.environ | {"PYTHONDONTWRITEBYTECODE": "1"} | env)
        if r.returncode:
            raise Stopped(r.stdout + r.stderr)
        return r.stdout + r.stderr

    def python(self, code: str, *argv: str) -> None:
        """A line of Python with what the site has installed beside it (Pillow, NumPy)."""
        subprocess.run([f"/opt/{self.name}-site/.venv/bin/python", "-c", code, *argv], check=True)

    def stores(self, to: Path) -> None:
        """The stores as people left them. Not whose client may come in (auth), and not a picture's bytes, only that they were there."""
        to.mkdir(parents=True, exist_ok=True)
        for file in sorted(Path("/var/lib").glob(f"{self.name}-*/*.db")):
            if file.name == "auth.db":
                continue
            with closing(sqlite3.connect(f"file:{file}?mode=ro", uri=True)) as db, closing(sqlite3.connect(":memory:")) as out:
                db.backup(out)
                for (table,) in out.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
                    for _, column, kind, *_ in out.execute(f'PRAGMA table_info("{table}")').fetchall():
                        if kind == "BLOB":
                            out.execute(f'UPDATE "{table}" SET {column} = substr({column}, 1, 4) WHERE length({column}) > 64')
                out.commit()
                name = file.stem if file.name != "store.db" else "apps"
                (to / f"{name}.sql").write_text("\n".join(out.iterdump()) + f"\nPRAGMA user_version = {out.execute('PRAGMA user_version').fetchone()[0]};\n")

    # ── who is at it
    def person(self, uid: str) -> Person:
        return Person(uid, self.realm.key_of(uid), self.domain, (self.realm.at, self.ports["router"]), str(CERTS / "ca.pem"))

    def arrived(self, uid: str, given: str = "") -> Person:
        """Somebody the directory has now, once the host knows of them; with a one-time password, changed at once."""
        self.until(lambda: pwd.getpwnam(uid), f"NSS: {uid}")
        return self.person(uid).first(given) if given else self.person(uid)

    def seen(self) -> dict[str, Any]:
        """What each person has, as the site itself answers them: held side by side before an install and after it."""
        out: dict[str, Any] = {}
        for uid in SAID["seen"]["by"]:
            p = self.person(uid).sign_in()
            for path in SAID["seen"]["at"]:
                got = p.get(path, ok=False)
                out[f"{uid} {path}"] = got = {} if isinstance(got, Answer) else got
                for of, one in SAID["seen"]["each"].items():
                    if path == of.partition(" ")[0]:
                        for x in got.get(of.partition(" ")[2], []):
                            more = p.get(one.format(**x), ok=False)
                            out[f"{uid} {one.format(**x)}"] = more.text if isinstance(more, Answer) else more
        return out

    def beside(self, command: list[str]) -> int:
        """A command, with the site up: BED says where it is and what its people sign in with (pages.js)."""
        people = [p["uid"] for p in self.realm.accounts()[0]]
        return subprocess.run(command, env=os.environ | {"BED": json.dumps({"site": self.domain, "port": self.ports["router"], "keys": {u: self.realm.key_of(u) for u in people}})}).returncode

    # ── what it is made of
    def stand(self, on: str) -> None:
        """The layers up to one, laid over each other; one that is not made yet is made here, and kept."""
        for name in LAYERS[:LAYERS.index(on) + 1]:
            at = self.store / f"{name}.tar"
            if at.exists():
                subprocess.run(["tar", "-C", "/", "-xpf", str(at), "--no-same-owner"], check=True)
                for path in json.loads(MARK.read_text())["gone"]:
                    f = Path("/") / path
                    shutil.rmtree(f) if f.is_dir() and not f.is_symlink() else f.unlink(missing_ok=True)
                continue
            was = self.held()
            self.make(name)
            now = self.held()
            made = [*(json.loads(MARK.read_text())["layers"] if MARK.exists() else []), name]
            write(MARK, json.dumps({"layers": made, "gone": sorted(was.keys() - now.keys())}, ensure_ascii=False))
            self.store.mkdir(parents=True, exist_ok=True)
            part = at.with_suffix(f".{os.getpid()}")
            changed = [str(MARK).lstrip("/"), *(p for p in now if now[p] != was.get(p) and Path("/") / p != MARK)]
            subprocess.run(["tar", "-C", "/", "-cf", str(part), "--format=posix", "--no-recursion", "--null", "-T", "-"], input="\0".join(changed).encode(), check=True)
            part.replace(at)
            print(f"layer {name}: made, {len(changed)} files", flush=True)

    def held(self) -> dict[str, tuple]:
        """Every file under what a layer keeps, by what tells that it changed."""
        out = {}
        for top in SAID["host"]["keeps"]:
            for at, folders, files in os.walk(Path("/") / top.format(name=self.name)):
                for name in (*folders, *files):
                    st = os.lstat(f"{at}/{name}")
                    out[f"{at}/{name}".lstrip("/")] = (st.st_mode, *(() if stat.S_ISDIR(st.st_mode) else (st.st_size, st.st_mtime_ns)))
        return out

    def make(self, name: str) -> None:
        if name == LAYERS[0]:
            self.realm.make()
            with self.up(whole=False):
                self.directory()
                self.realm.kdc()
                self.realm.identities()
                self.kerberos()
                for i, p in enumerate(SAID["first"]):
                    self.realm.person(p["uid"], p["name"], p["groups"], PEOPLE[i])
            return
        rev = next(x for x in SAID["layer"] if x["name"] == name).get("rev")
        spec = importlib.util.spec_from_file_location("day", HERE / "days" / f"{name}.py")
        day = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(day)
        with self.up():
            if rev:
                with self.tree(rev) as tree:
                    self.install(tree)
            day.day(self)

    @contextmanager
    def tree(self, of: str | Path) -> Iterator[Path]:
        """The site's source, at a commit or as it lies in a folder, with what stands beside it. A copy: an install writes its
        own site.local.toml there."""
        at = Path("/srv/bed")
        try:
            if isinstance(of, Path):
                shutil.copytree(of, at / "site", symlinks=True, ignore=shutil.ignore_patterns(".git", "node_modules", ".venv", "__pycache__", "site.local.toml"))
            else:
                (at / "site").mkdir(parents=True)
                subprocess.run(f"git -c safe.directory='*' -C '{REPOSITORY}' archive {of} | tar -x -C {at}/site", shell=True, check=True)
            # the equations' app is a repository of its own: here only its declaration, so the site's list is whole
            write(at / "equation-sandbox/app.toml", (HERE / "equations.toml").read_text())
            yield at / "site"
        finally:
            shutil.rmtree(at, ignore_errors=True)


def lost(was: Any, now: Any, at: str = "") -> Iterator[str]:
    """What was said before and is not said now, or is said otherwise; what is new is nobody's loss."""
    if isinstance(was, dict) and isinstance(now, dict):
        for k in was:
            if k not in SAID["seen"]["moves"]:
                yield from lost(was[k], now.get(k), f"{at} › {k}" if at else k)
    elif isinstance(was, list) and isinstance(now, list) and all(isinstance(x, dict) and ("id" in x or "cn" in x) for x in (*was, *now)):
        name = lambda x: x["id"] if "id" in x else x["cn"]  # noqa: E731 — a project is called by its group's
        of = lambda x: (name(x), str(x.get("start")))  # noqa: E731 — one that repeats stands once for each of its times
        by = {of(x): x for x in now}
        for x in was:
            yield from lost(x, by.get(of(x)), f"{at} › {name(x)}")
    elif was != now and was not in (None, "", [], {}):
        yield f"{at}: {json.dumps(was, ensure_ascii=False)[:160]} → {json.dumps(now, ensure_ascii=False)[:160]}"


def main() -> int:
    p = argparse.ArgumentParser(prog="bed.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--on", default=LAYERS[-1], choices=LAYERS, metavar="NAME")
    p.add_argument("--store", type=Path, default=Path("/work/bed"))
    sub = p.add_subparsers(dest="what", required=True)
    for name, what in (("layers", ""), ("run", ""), ("try", "tree"), ("round", "tree"), ("back", "name"), ("stores", "folder"), ("recipe", ""), ("nss", "")):
        one = sub.add_parser(name)
        if what:
            one.add_argument("of", metavar=what.upper())
        if name in ("run", "try", "back"):
            one.add_argument("command", nargs="*")
    a = p.parse_args()
    bed = Bed(a.store)
    match a.what:
        case "nss":
            bed.nss()
        case "layers":
            for name in LAYERS:
                at = a.store / f"{name}.tar"
                print(f"{name:<8} {at.stat().st_size >> 20:>4} MB  {time.strftime('%Y-%m-%d %H:%M', time.localtime(at.stat().st_mtime))}" if at.exists() else f"{name:<8} not made yet")
        case "recipe":
            locked = subprocess.run(["uv", "export", "--frozen", "--no-emit-project", "--no-hashes", "--no-annotate", "--no-header", "--no-dev", "--extra", "kerberos"],
                                    cwd=HERE.parents[1], capture_output=True, text=True, check=True).stdout
            print((HERE / "host.sh").read_text().replace("@PACKAGES@", locked.strip()))
        case "stores":
            bed.stand(a.on)
            bed.stores(Path(a.of))
        case "run":
            bed.stand(a.on)
            with bed.up():
                return bed.beside(a.command or ["systemctl", "status"])
        case "round":  # this tree over the last release, and back to that: a release's own way back, before it is out
            bed.stand(a.on)
            with bed.up():
                was, worst = bed.seen(), 0

                def there() -> str:
                    with bed.tree(Path(a.of).resolve()) as tree:
                        return bed.install(tree)
                try:
                    for how, run in (("there", there), ("and back", lambda: bed.back(a.on))):
                        print(run())
                        other = list(lost(was, bed.seen()))
                        print(f"{how}: what {len(SAID['seen']['by'])} people have, in {len(was)} answers of the site: {len(other)} said otherwise", *other, sep="\n  ", flush=True)
                        worst |= bool(other)
                except Stopped as e:
                    print(e)
                    return 1
                return worst
        case "try" | "back":
            bed.stand(a.on)
            with bed.up():
                was = bed.seen()
                try:
                    if a.what == "back":
                        print(bed.back(a.of))
                    else:
                        with bed.tree(Path(a.of).resolve()) as tree:
                            print(bed.install(tree))
                except Stopped as e:
                    print(e)
                    return 1
                other = list(lost(was, bed.seen()))
                print(f"what {len(SAID['seen']['by'])} people have, in {len(was)} answers of the site: {len(other)} said otherwise", *other, sep="\n  ", flush=True)
                return bed.beside(a.command) if a.command else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
