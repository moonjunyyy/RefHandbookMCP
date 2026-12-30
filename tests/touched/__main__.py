"""The tests a change reaches, and no others (docs/tests.md).

    python3 tests/touched              the suites of Python whose files or functions are not as they were when they last passed
    python3 tests/touched --web        those of the screens (web/e2e, apps/*/e2e), of what is built
    python3 tests/touched --list       which, and why; nothing is run
    python3 tests/touched --all        every one: what the night does
    python3 tests/touched NAME …       of those whose path has the name in it

A suite is a file of tests, run in a process of its own. While it runs, what it touches is written down (record/): each function it
enters, each file it reads, each folder it lists. It is due when none of the runs that are kept, of this tree or of any other,
passed on all of that as it stands here. What fails and touches nothing that this branch changed is said, and is not the branch's."""

from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import tomllib
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

from tree import ROOT, Suite, Tree, called, entered, short

HERE = Path(__file__).resolve().parent
SAID = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["touched"]
STORE = Path(os.environ.get("TOUCHED_STORE") or ROOT / ".touched")
KEPT, DAYS = 200, 21  # runs kept, and for how long: a test may rest on what no record sees, so none is believed for good
FORM = 1  # of what is kept; another is not read


# ── what a run touched, and whether it stands

@dataclass
class Touched:
    functions: dict[str, list[str]] = field(default_factory=dict)  # a module, and what was entered of it
    files: dict[str, str] = field(default_factory=dict)
    folders: dict[str, str] = field(default_factory=dict)
    packages: dict[str, str] = field(default_factory=dict)
    given: dict[str, str] = field(default_factory=dict)  # what it is handed that is no file of the tree, or is made for it (a path: of those who read it)


def gathered(folder: Path, tree: Tree, s: Suite, given: dict[str, str]) -> Touched:
    functions: dict[str, set[str]] = {}
    seen: dict[str, set[str]] = {"r": set(), "d": set(), "w": set()}
    for f in folder.iterdir():
        for line in f.read_text(errors="replace").splitlines():
            kind, _, name = line.partition("\t")
            if kind == "f":
                path, _, qual = name.partition("\t")
                functions.setdefault(path, set()).add(entered(qual))
            elif kind in seen and name:
                seen[kind].add(name)
    seen["r"] |= set(s.rests)
    ours = lambda x: not re.search(SAID["passing"], x)  # noqa: E731
    return Touched({k: sorted(v) for k, v in sorted(functions.items()) if ours(k)}, {x: tree.file(x) for x in sorted(seen["r"] - seen["w"]) if ours(x)},
                   {x: tree.folder(x) for x in sorted(seen["d"]) if ours(x + "/")}, {s.lock: tree.packages(s.lock)}, {k: v for k, v in given.items() if "/" not in k or k in seen["r"]})


def differs(t: dict[str, Any], sources: dict[str, Any], tree: Tree, given: dict[str, str]) -> Iterator[str]:
    """What is not as it was, of all that a run touched."""
    for lock, had in t["packages"].items():
        if tree.packages(lock) != had:
            yield lock
    yield from (k for k, had in t["given"].items() if given.get(k) != had)
    yield from (x for x, had in t["files"].items() if tree.file(x) != had)
    yield from (f"{x}/" for x, had in t["folders"].items() if tree.folder(x) != had)
    known: dict[str, str] = {}  # a name that is not what it was, and where
    for path, names in t["functions"].items():
        had = sources[path]
        if tree.file(path) == had["file"]:
            continue
        now = tree.module(path)
        if now is None or "functions" not in had:
            yield path
            continue
        what = [n for n in names if n and now.functions.get(n) != had["functions"].get(n)]
        for n in [*(n for n, s in had["imported"].items() if now.imported.get(n) != s), *(n for n in now.acts if n not in had["imported"])]:
            if by := called(n, now.acts):
                known |= dict.fromkeys(by, path)
            else:
                what.append(n)
        if what:
            yield f"{path}: {', '.join(dict.fromkeys(what))}"
    yield from (f"{path}: {n}" for n, path in named(known, t["functions"], tree))


def named(known: dict[str, str], functions: dict[str, list[str]], tree: Tree) -> list[tuple[str, str]]:
    """Of the names that are not what they were, those that a run came by: in a function it entered, or in what its modules do when
    they are imported; and what is made of one is not what it was either."""
    out: dict[str, str] = {}
    left = dict(known)
    while left:
        more: dict[str, str] = {}
        for path, own in functions.items():
            m = tree.module(path) if tree.mentions(path, frozenset(left)) else None
            if m is None:
                continue
            for q in own:
                out |= {n: left[n] for n in m.names.get(("functions", q), set()) & left.keys()}
            for (kind, piece), names in m.names.items():
                if kind == "imported" and (hit := names & left.keys()):
                    if by := called(piece, m.acts):
                        more |= {b: left[next(iter(hit))] for b in by if b not in known}
                    else:
                        out |= {n: left[n] for n in hit}
        known, left = {**known, **more}, more
    return list(out.items())


# ── the suites, run

def python_suites() -> list[Suite]:
    return [Suite(n := str(p.relative_to(ROOT)), (sys.executable, "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider", "--tb=short", "-rfE", n), "uv.lock", cwd=ROOT)
            for p in sorted((ROOT / "tests").glob("*/test_*.py"))]


@dataclass
class Run:
    suite: Suite
    ok: bool
    seconds: float
    said: str
    failed: list[str]
    touched: Touched
    whole: bool = True  # nothing of what it touched was changed while it ran: else it is not known what it passed on

    def line(self) -> str:
        last = [x for x in self.said.splitlines() if re.search(r"\d+ (passed|failed|skipped|error|steps)|violations:|below", x)]
        return (last[0] if self.suite.lock.endswith(".json") else last[-1]).strip("= ") if last else f"exit {'0' if self.ok else 'not 0'}"


def run(s: Suite, tree: Tree, given: dict[str, str]) -> Run:
    with tempfile.TemporaryDirectory(prefix="touched-") as at:
        env = os.environ | dict(s.env) | {"TOUCHED_OUT": at, "TOUCHED_ROOT": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1",
                                          "PYTHONPATH": os.pathsep.join([str(HERE / "record"), str(ROOT / "src"), *filter(None, [os.environ.get("PYTHONPATH")])]),
                                          "NODE_OPTIONS": f"{os.environ.get('NODE_OPTIONS', '')} --require {HERE / 'record/touched.cjs'}".strip()}
        began, t = time.time(), time.monotonic()
        p = subprocess.run(s.command, cwd=s.cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        took = time.monotonic() - t
        failed = [m[1] for m in re.finditer(r"^(?:FAILED|ERROR|FAIL|BAD)\s+(.+?)(?: - .*)?$", p.stdout, re.M)]
        no = s.lock.endswith(".json") and re.search(r"(?:violations|failed|below 4\.5:1): [1-9]|exception", p.stdout[:2000])
        touched = gathered(Path(at), tree, s, given)
        return Run(s, p.returncode in (0, 5) and not no, took, p.stdout, failed, touched, all(tree.changed(x) < began for x in (*touched.functions, *touched.files)))


# ── what is kept

def git(*args: str) -> str:
    p = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, env=os.environ | {"GIT_OPTIONAL_LOCKS": "0"})
    return p.stdout.strip() if p.returncode == 0 else ""


def runtime(lock: str) -> str:
    return "node" if lock.endswith(".json") else f"{sys.version_info.major}.{sys.version_info.minor}{getattr(sys, 'abiflags', '')}"


def keep(runs: list[Run], tree: Tree) -> None:
    if not (runs := [r for r in runs if r.whole]):
        return
    paths = {p for r in runs for p in r.touched.functions}
    sources = {p: {"file": tree.file(p)} | ({"functions": m.functions, "imported": m.imported} if (m := tree.module(p)) else {}) for p in paths}
    said = {"form": FORM, "at": time.time(), "commit": git("rev-parse", "HEAD"), "clean": not git("status", "--porcelain", "--untracked-files=no"), "sources": sources,
            "suites": {r.suite.name: {"ok": r.ok, "failed": r.failed, "seconds": round(r.seconds, 1), "line": r.line(), "by": runtime(r.suite.lock), **vars(r.touched)} for r in runs}}
    STORE.mkdir(parents=True, exist_ok=True)
    data = gzip.compress(json.dumps(said, ensure_ascii=False).encode(), 6)
    part = STORE / f".{os.getpid()}.part"
    part.write_bytes(data)
    part.rename(STORE / f"{int(said['at'])}-{short(data)}.json.gz")


class Kept:
    """The runs that are kept, the newest first, each read when it is come to: most suites are settled by the first few."""

    def __init__(self) -> None:
        self.paths = sorted(STORE.glob("*.json.gz"), reverse=True)
        self.read: list[dict[str, Any]] = []
        over = {p for i, p in enumerate(self.paths) if i >= KEPT or time.time() - int(p.name.split("-")[0]) > DAYS * 86400}
        for p in over:
            p.unlink(missing_ok=True)
        self.paths = [p for p in self.paths if p not in over]

    def __iter__(self) -> Iterator[dict[str, Any]]:
        at = 0
        while at < len(self.read) or self.paths:
            if at == len(self.read):
                try:
                    said = json.loads(gzip.decompress(self.paths.pop(0).read_bytes()))
                except (OSError, EOFError, ValueError):
                    continue
                if said.get("form") != FORM:
                    continue
                self.read.append(said)
            yield self.read[at]
            at += 1


@cache
def of_the_base(commit: str) -> bool:
    """Whether a commit is of the branch this one was cut from, and not of this one."""
    base = next((b for b in (f"origin/{SAID['base']}", SAID["base"]) if git("rev-parse", "--verify", "-q", b)), "")
    return bool(base and commit) and git("merge-base", commit, base) == commit


def verdict(s: Suite, runs: Iterable[dict[str, Any]], tree: Tree, given: dict[str, str]) -> tuple[str, str]:
    """("passed" · "stands" (it fails, and did on the base) · "due", why)."""
    why = "it has not been run"
    for said in runs:
        had = said["suites"].get(s.name)
        if not had or had["by"] != runtime(s.lock):
            continue
        new = list(differs(had, said["sources"], tree, given))
        if not new and had["ok"]:
            return "passed", had["line"]
        if not new and said["clean"] and of_the_base(said["commit"]):
            return "stands", f"on {SAID['base']} {said['commit'][:7]}: {', '.join(x.rpartition('::')[2] for x in had['failed']) or had['line'][-160:]}"
        if why == "it has not been run":
            why = "; ".join(new) if new else "it failed on this same code"
    return "due", why


def main(argv: Iterable[str] | None = None) -> int:
    a = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    a.add_argument("names", nargs="*")
    a.add_argument("--web", action="store_true", help="the screens' suites")
    a.add_argument("--all", action="store_true", help="every one, due or not")
    a.add_argument("--list", action="store_true", help="which and why, and nothing is run")
    a.add_argument("--jobs", type=int, default=min(4, os.process_cpu_count() or 1))
    x = a.parse_args(argv if argv is None else list(argv))
    tree, given = Tree(), {}
    if x.web:
        import web
        suites, given = web.suites(ROOT, tree)
    else:
        suites = python_suites()
    suites = [s for s in suites if not x.names or any(n in s.name for n in x.names)]
    runs = [] if x.all else Kept()
    said = {s: verdict(s, runs, tree, given) for s in suites}
    due = [s for s in suites if said[s][0] == "due"]
    print(f"{len(suites)} suites: {len(due)} due, {sum(v == 'passed' for v, _ in said.values())} passed on this same code")
    for s in suites:
        if said[s][0] == "stands":
            print(f"  not this branch's  {s.name} fails {said[s][1]}")
    for s in due if not x.all else ():
        print(f"  due  {s.name}  {said[s][1][:300]}")
    if x.list or not due:
        return 0
    t = time.monotonic()
    done: list[Run] = []
    try:
        with ThreadPoolExecutor(max(1, x.jobs)) as pool:
            for r in pool.map(lambda s: run(s, tree, given), due):
                done.append(r)
                print(f"  {'ok  ' if r.ok else 'FAIL'} {r.suite.name}  {r.line()}  ({r.seconds:.0f} s)", flush=True)
                if not r.ok:
                    print("\n".join(f"       {y}" for y in r.said.splitlines()[-60:]), flush=True)
    finally:
        if done:
            keep(done, tree)
    bad = [r for r in done if not r.ok]
    print(f"{len(done)} run in {time.monotonic() - t:.0f} s: {len(bad)} failed{': ' + ', '.join(r.suite.name for r in bad) if bad else ''}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
