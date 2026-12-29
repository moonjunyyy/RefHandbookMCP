"""A run's branches (docs/agents.md "Branches").

A person's folder holds many git repositories, and folders that are none. A run changes few of them, so it takes only
those: an agent names the repositories it will change (its tool `branch`), and each is given to the run as a worktree
on a branch of the run's own (`run/<hex>`, RHB_RUN_BRANCH), made from the repository's HEAD at that moment, in place of
the person's checkout for every agent of the run. Until one is taken, the agents read it as it stands and cannot write
it (state `seen`); no git runs on it, and nothing is left in it. When the run ends done, what the agents changed on the
branch is committed and merged into the branch the repository has checked out; the person's checkout changes only at
that merge, and runs side by side work on branches side by side. A merge that conflicts, or that would overwrite
changes the person has not committed, is undone (`git merge --abort`) and leaves the branch for them; so does a run
that ends cancelled or failed (its work committed on the branch, nothing merged). A branch that gained nothing is
deleted.

A folder outside every repository has no branch to take: its files are written in place, at once.

Which repositories: the mount itself when it holds a `.git` directory; otherwise the directories under it, down
to RHB_RUN_BRANCH_DEPTH levels (2), that hold one — not descending into a repository, a hidden directory or a
symbolic link. They are looked for before the run's first command, by reading directories. One that lies deeper is found
when an agent names it. A mount that is a part of a repository (its `.git` above the mount) is not branched, nor a
repository whose `.git` is a file (a submodule, another worktree). A branch holds what git tracks: untracked and
ignored files (node_modules, .venv, data) are not in the worktree, and the person's checkout stays readable beside it
(`/git/<slug>.tree`) for what is needed of them.

A repository that cannot be given a branch is not the run's to write: its agents go on seeing it read-only (state
`closed`), and are told why, so the person's checkout is changed by a merge and by nothing else. One with no commit yet
(state `empty`) has nothing to branch from and no branch to disturb: once named, it is written in place.

Where things are. The worktree is the runner's (`<run dir>/branches/<n>-<slug>`, removed when the run ends).
It is made at a place of the run's own (`/git/<slug>@<hex>`), since git refuses a second worktree at a path that
one is registered at, and every run's stands at the same path for its agents; then registered at that path.
Inside the sandbox it is bound over the repository's place in the mount, and the repository's git directory at
`/git/<slug>`, which is where the worktree's `.git` points — so git works for the agents as in any worktree.
Every git command on a repository runs in the sandbox, under the run's policy (its commands and layers, without
the network): an agent can write a repository's config, attributes and hooks, and none of that may run outside the
sandbox. The runner only finds the repositories (reading directories, following no link), makes and removes its
own directories, removes the worktree's registration (opening each directory without following links), and reads
what the sandboxed git printed. Each bind carries the (device, inode) its source had when it was looked at, so a
source swapped for a link before the bind is refused (sandbox.Spec.bind_ids).
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import shlex
import shutil
import stat
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path

GIT = "/git"  # inside the sandbox: each repository's git directory, at /git/<slug>
TREE = ".tree"  # …and its own checkout at /git/<slug>.tree: read-only to the agents, written by the merge
BRANCH = os.environ.get("RHB_RUN_BRANCH") or "run/{run}"
DEPTH = int(os.environ.get("RHB_RUN_BRANCH_DEPTH") or 2)
MARK = "@@rhb"  # the line the sandboxed scripts print before what they say of one repository
SAID = 2000  # characters kept of what git said about one repository

# (bind source on the host, path inside), and the (device, inode) each source had when it was looked at
Binds = list[tuple[str, str]]
Ids = dict[str, list[int]]
# runs a script in the sandbox with these read-write binds only: (exit status, stdout)
Launch = Callable[[Binds, Ids, str, dict[str, str]], tuple[int, str]]


class BranchError(Exception):
    pass


@dataclass
class Repo:
    src: str  # the mount's source on the host (its staged path)
    rel: str  # the repository's path under it ('' = the mount itself)
    inside: str  # where the repository is inside the sandbox (the mount's target + rel)
    slug: str  # its git directory inside: /git/<slug>
    worktree: str = ""  # the run's checkout (the runner's directory)
    name: str = ""  # the worktree's registration: <git dir>/worktrees/<name>
    base: str = ""  # the commit the branch started from
    state: str = "seen"  # seen (not taken: read-only) | open | closed | empty | merged | kept | unchanged | failed (not finished: base set) | lost
    why: str = ""
    files: int = 0
    into: str = ""  # the branch the repository had checked out at the run's end: what it was merged into, or would be

    @property
    def root(self) -> str:
        return os.path.join(self.src, self.rel) if self.rel else self.src


@dataclass
class Manifest:
    branch: str = ""
    made: bool = False  # the repositories were looked for (once, before the run's first command)
    why: str = ""  # why there are none, when that is worth saying (the policy offers no git)
    ended: bool = False
    repos: list[Repo] = field(default_factory=list)


def branch_name(run: str) -> str:
    return BRANCH.format(run=run.split(":", 1)[-1])


def offers_git(pol: dict) -> bool:
    """Whether a policy's commands can make a branch."""
    return pol["commands"] == ["*"] or {"sh", "git"} <= set(pol["commands"])


def _under(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def _is_repo(path: str) -> bool:
    try:
        return stat.S_ISDIR(os.lstat(os.path.join(path, ".git")).st_mode)
    except OSError:
        return False


def _slug(root: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", os.path.basename(root.rstrip("/")) or "repo").strip("-.")[:40] or "repo"
    return f"{name}-{hashlib.sha256(root.encode()).hexdigest()[:8]}"


def find(src: str, target: str, depth: int = DEPTH) -> list[Repo]:
    """The repositories a read-write mount (src on the host, target inside) gives a run."""
    if _is_repo(src):
        return [Repo(src, "", target, _slug(src))]
    out: list[Repo] = []
    level = [("", target)]
    for _ in range(max(0, depth)):
        deeper = []
        for rel, inside in level:
            try:
                entries = sorted(os.scandir(os.path.join(src, rel) if rel else src), key=lambda e: e.name)
            except OSError:
                continue
            for e in entries:
                if e.name.startswith(".") or "\n" in e.name or not e.is_dir(follow_symlinks=False):
                    continue
                r, i = (f"{rel}/{e.name}" if rel else e.name), f"{inside.rstrip('/')}/{e.name}"
                if _is_repo(e.path):
                    out.append(Repo(src, r, i, _slug(e.path)))
                else:
                    deeper.append((r, i))
        level = deeper
    return out


def _ids(path: str, follow: bool = False) -> list[int]:
    st = os.stat(path) if follow else os.lstat(path)
    return [st.st_dev, st.st_ino]


def _q(s: str) -> str:
    return shlex.quote(s)


# ── the scripts (sh and git only; every path quoted; what a repository's git says follows its mark) ──────────

PRELUDE = """set -u
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_TERMINAL_PROMPT=0
g() { git -c core.hooksPath=/dev/null -c core.fsmonitor=false -c commit.gpgSign=false "$@"; }
"""


def _place(r: Repo, branch: str) -> str:
    """Where a run makes its worktree of a repository: a path no other run's is registered at."""
    return f"{GIT}/{r.slug}@{re.sub(r'[^A-Za-z0-9._-]+', '-', branch.rsplit('/', 1)[-1])}"


def create_script(repos: list[Repo], branch: str) -> str:
    """Each repository's worktree, on the run's branch from HEAD, made at a place of its own and registered where the
    agents will see it; prints each one's base. One that git refuses leaves no branch behind."""
    lines = [PRELUDE]
    for i, r in enumerate(repos):
        gd, at, ref = _q(f"{GIT}/{r.slug}"), _q(_place(r, branch)), _q(f"refs/heads/{branch}")
        lines.append(f"""if ! g --git-dir={gd} rev-parse --quiet --verify 'HEAD^{{commit}}' >/dev/null 2>&1; then
  printf '%s {i} empty\\n' {MARK}
else
  had=; g --git-dir={gd} show-ref --quiet --verify {ref} && had=1
  if out=$(g --git-dir={gd} worktree add --quiet -b {_q(branch)} {at} HEAD 2>&1) \\
     && reg=$(g -C {at} rev-parse --git-dir 2>&1) && printf '%s\\n' {_q(r.inside + "/.git")} > "$reg/gitdir"; then
    printf '%s {i} open %s\\n' {MARK} "$(g -C {at} rev-parse HEAD)"
  else
    [ -n "$had" ] || g --git-dir={gd} branch -q -D {_q(branch)} >/dev/null 2>&1
    printf '%s {i} closed\\n%s\\n' {MARK} "$out"
  fi
fi""")
    return "\n".join(lines) + "\n"


def finish_script(repos: list[Repo], branch: str, outcome: str) -> str:
    """Commit what each worktree holds on the run's branch; when the run ended done, merge the branch into the
    repository's checked-out branch (undone when it conflicts or would overwrite uncommitted changes). The commit
    message is $MSG. Prints each one's state: unchanged | merged <files> | kept <files> and what git said."""
    lines = [PRELUDE]
    for i, r in enumerate(repos):
        gd, tree, wt, base, b = _q(f"{GIT}/{r.slug}"), _q(f"{GIT}/{r.slug}{TREE}"), _q(r.inside), _q(r.base), _q(branch)
        lines.append(f"""(
  cd {wt} && [ "$(g symbolic-ref --quiet HEAD)" = refs/heads/{b} ] || {{
    printf '%s {i} failed 0\\n%s\\n' {MARK} 'the worktree is not on the run branch'; exit 0;
  }}
  h=$(g --git-dir={gd} symbolic-ref --quiet --short HEAD)
  g add -A && {{ g diff --cached --quiet || g commit -q -m "$MSG"; }} && g checkout -q --detach || {{
    printf '%s {i} failed 0\\n%s\\n' {MARK} 'the worktree could not be finalized'; exit 0;
  }}
  n=$(g --git-dir={gd} diff --name-only {base} {b} | {{ c=0; while IFS= read -r _; do c=$((c+1)); done; echo $c; }})
  if [ "$(g --git-dir={gd} rev-list --count {base}..{b})" = 0 ]; then
    g --git-dir={gd} branch -q -D {b}; printf '%s {i} unchanged 0 %s\\n' {MARK} "$h"
  elif [ {_q(outcome)} != done ]; then
    printf '%s {i} kept %s %s\\n' {MARK} "$n" "$h"; printf 'the run ended %s\\n' {_q(outcome)}
  else
    cd {tree} || {{ printf '%s {i} kept %s %s\\n' {MARK} "$n" "$h"; exit 0; }}
    if out=$(g merge --no-edit -q {b} 2>&1); then
      g branch -q -d {b}; printf '%s {i} merged %s %s\\n' {MARK} "$n" "$h"
    else
      printf '%s {i} kept %s %s\\n' {MARK} "$n" "$h"
      u=$(g diff --name-only --diff-filter=U)
      if [ -n "$u" ]; then printf 'conflicts:\\n%s\\n' "$u"; else printf '%s\\n' "$out"; fi
      [ -f {gd}/MERGE_HEAD ] && g merge --abort
    fi
  fi
)""")
    return "\n".join(lines) + "\n"


def said(out: str) -> dict[int, tuple[list[str], str]]:
    """What a script printed, by repository: (the words of its mark line, what followed it)."""
    got: dict[int, tuple[list[str], str]] = {}
    cur, buf = None, []
    for line in out.splitlines():
        if line.startswith(MARK + " "):
            if cur is not None:
                got[cur] = (got[cur][0], "\n".join(buf).strip()[:SAID])
            words = line.split()[1:]
            cur = int(words[0]) if words and words[0].isdigit() else None
            buf = []
            if cur is not None:
                got[cur] = (words[1:], "")
        elif cur is not None:
            buf.append(line)
    if cur is not None:
        got[cur] = (got[cur][0], "\n".join(buf).strip()[:SAID])
    return got


# ── one run's branches ────────────────────────────────────────────────────────────────────────────────────


class Branches:
    """The branches of one run: its manifest (`<run dir>/branches.json`, the runner's) and its worktrees. Every
    change happens under a file lock, so the job runners of two processes never make the worktrees twice."""

    def __init__(self, rdir: Path, run: str):
        self.rdir, self.run = Path(rdir), run
        self.path = self.rdir / "branches.json"

    @contextmanager
    def _locked(self) -> Iterator[Manifest]:
        self.rdir.mkdir(parents=True, exist_ok=True)
        with open(self.rdir / "branches.lock", "a") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            m = self.load()
            yield m
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({**asdict(m), "repos": [asdict(r) for r in m.repos]}, ensure_ascii=False))
            tmp.replace(self.path)

    def load(self) -> Manifest:
        try:
            d = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return Manifest(branch=branch_name(self.run))
        return Manifest(branch=d.get("branch", ""), made=d.get("made", False), why=d.get("why", ""), ended=d.get("ended", False),
                        repos=[Repo(**r) for r in d.get("repos", [])])

    def listing(self) -> dict:
        """What the run's page shows: the branch, and of each repository the run took, its place inside, its state,
        what was said."""
        return self._listing(self.load())

    @staticmethod
    def _listing(m: Manifest) -> dict:
        return {"branch": m.branch, "why": m.why, "repos": [
            {"repo": r.inside, "state": r.state, "files": r.files, "why": r.why, "into": r.into, "made": bool(r.base)}
            for r in m.repos if r.state != "seen"]}

    def of(self, *states: str) -> list[Repo]:
        return [r for r in self.load().repos if r.state in states]

    @staticmethod
    def _agent_binds(repos: list[Repo]) -> tuple[Binds, Ids]:
        binds: Binds = []
        ids: Ids = {}
        for r in sorted(repos, key=lambda r: r.inside.count("/")):
            binds += [(r.worktree, r.inside), (os.path.join(r.root, ".git"), f"{GIT}/{r.slug}")]
            ids[r.inside] = _ids(r.worktree)
            ids[f"{GIT}/{r.slug}"] = _ids(os.path.join(r.root, ".git"))
        return binds, ids

    def _look(self, m: Manifest, mounts: Binds, git_ok: str) -> None:
        """Find the mounts' repositories, once for the run. No git: they are only seen."""
        if m.made:
            return
        m.made, m.branch = True, branch_name(self.run)
        found = [r for src, target in mounts for r in find(src, target)]
        if found and git_ok:
            m.why = git_ok
        else:
            m.repos = found

    def views(self, mounts: Binds, git_ok: str = "") -> tuple[Binds, Ids, Binds]:
        """The command's read-write mounts with the run's worktrees in place of the repositories it took; what is shown
        read-only over them (the repositories it did not take, or could not); the IDs of both. `git_ok`: why the run can
        take none (its policy offers no git, so it works in place), or ''."""
        with self._locked() as m:
            self._look(m, mounts, git_ok)
            live = [r for r in m.repos if r.state == "open" and os.path.isdir(r.worktree) and _is_repo(r.root)]
            branch_binds, ids = self._agent_binds(live)
            over = [(r.root, r.inside) for r in m.repos if r.state in ("seen", "closed")]
            over += [(r.root, f"{GIT}/{r.slug}{TREE}") for r in live]
            over = [(root, inside) for root, inside in over if os.path.isdir(root)]
            ids.update({inside: _ids(root, follow=True) for root, inside in over})
            # A repository at a mount root is replaced in full. Binding its checkout first at the
            # same target would check it against the worktree's inode. Keep parents of nested repos.
            replaced = {(r.src, r.inside) for r in live if not r.rel}
            return [mount for mount in mounts if mount not in replaced] + branch_binds, ids, over

    def take(self, paths: list[str], mounts: Binds, launch: Launch, git_ok: str = "") -> list[str]:
        """Put the repositories that hold these paths (as the agents see them) on the run's branch. What came of each
        path, in words for the agent that asked."""
        with self._locked() as m:
            self._look(m, mounts, git_ok)
            if m.ended:
                return ["the run has ended: nothing more is changed"]
            if m.why:
                return [m.why]
            asked = [self._holding(m, mounts, p) for p in paths]
            want: list[Repo] = []
            for r in asked:
                if isinstance(r, Repo) and r.state in ("seen", "closed") and r not in want:
                    want.append(r)
            if want:
                self._make(m, want, launch)
            return list(dict.fromkeys(r if isinstance(r, str) else self._told(m, r, r in want) for r in asked))

    @staticmethod
    def _holding(m: Manifest, mounts: Binds, path: str) -> Repo | str:
        """The repository that holds a path, or why there is none to take."""
        p = os.path.normpath(path)
        if r := next((r for r in m.repos if _under(p, r.inside)), None):
            return r
        mount = max((x for x in mounts if _under(p, x[1])), key=lambda x: len(x[1]), default=None)
        if mount is None:
            return f"{path}: in no folder of the user's that this run may write ({', '.join(t for _, t in mounts) or 'none'})"
        src, target = mount
        rel = ""
        for part in [x for x in p[len(target):].split("/") if x]:  # one that lies deeper than was looked
            rel = f"{rel}/{part}" if rel else part
            at = os.path.join(src, rel)
            if os.path.islink(at) or not os.path.isdir(at):
                break
            if _is_repo(at):
                r = Repo(src, rel, f"{target.rstrip('/')}/{rel}", _slug(at))
                m.repos.append(r)
                return r
        if beneath := [r.inside for r in m.repos if _under(r.inside, p)]:
            return f"{p}: holds {len(beneath)} repositories; name the ones you will change: {', '.join(beneath)}"
        return f"{p}: in no repository, so there is no branch to take: it is written in place"

    @staticmethod
    def _told(m: Manifest, r: Repo, now: bool) -> str:
        if r.state == "open":
            return f"{r.inside}: " + (
                f"on this run's branch {m.branch} now (from {r.base[:12]}), and yours to change. It holds what git tracks; "
                f"what is untracked is in the user's own checkout, read-only at {GIT}/{r.slug}{TREE}: copy from there what you need."
                if now else f"on this run's branch {m.branch} already")
        if r.state == "empty":
            return f"{r.inside}: no commit yet, so there is nothing to branch from: it is written in place"
        if r.state == "closed":
            return f"{r.inside}: no branch could be made, so it stays read-only: {r.why}"
        return f"{r.inside}: {r.state}"

    def _make(self, m: Manifest, want: list[Repo], launch: Launch) -> None:
        d = self.rdir / "branches"
        d.mkdir(parents=True, exist_ok=True)
        binds: Binds = []
        ids: Ids = {}
        for r in want:
            r.worktree, r.why = str(d / f"{m.repos.index(r)}-{r.slug}"), ""
            os.makedirs(r.worktree, exist_ok=True)
            binds += [(r.worktree, _place(r, m.branch)), (os.path.join(r.root, ".git"), f"{GIT}/{r.slug}")]
            ids[_place(r, m.branch)] = _ids(r.worktree)
            ids[f"{GIT}/{r.slug}"] = _ids(os.path.join(r.root, ".git"))
        try:
            code, out = launch(binds, ids, create_script(want, m.branch), {})
        except BranchError as e:
            code, out = 1, ""
            for r in want:
                r.why = str(e)
        got = said(out)
        for i, r in enumerate(want):
            words, text = got.get(i, ([], ""))
            if words[:1] == ["open"] and len(words) > 1 and re.fullmatch(r"[0-9a-f]{40,64}", words[1]):
                r.state, r.base = "open", words[1]
                r.name = self._name_of(r.worktree)
                if not r.name:
                    r.state, r.base, r.why = "closed", "", "the worktree's .git is not what git writes"
            elif words[:1] == ["empty"]:
                r.state = "empty"
            else:
                r.state = "closed"
                r.why = r.why or text or (f"git exited {code}" if code else "git said nothing")
            if r.state != "open":
                shutil.rmtree(r.worktree, ignore_errors=True)

    @staticmethod
    def _name_of(worktree: str) -> str:
        try:
            line = Path(worktree, ".git").read_text(errors="replace").strip()
        except OSError:
            return ""
        mm = re.fullmatch(r"gitdir: .*/worktrees/([^/\s]+)", line)
        return mm.group(1) if mm else ""

    def finish(self, outcome: str, message: str, launch: Launch) -> dict:
        """At the run's end: commit each worktree on the branch, merge it when the run ended done, remove the
        worktrees and their registrations after successful finalization. Returns what the run's page shows of each repository."""
        with self._locked() as m:
            if m.ended:
                return self._listing(m)
            m.ended = True
            live = [r for r in m.repos if r.state == "open"]
            for r in live:
                if not os.path.isdir(r.worktree) or not _is_repo(r.root):
                    r.state, r.why = "lost", "the worktree or the repository is no longer there"
            live = [r for r in live if r.state == "open"]
            if live:
                binds, ids = self._agent_binds(live)
                for r in live:  # the checkout the merge goes into
                    binds.append((r.root, f"{GIT}/{r.slug}{TREE}"))
                    ids[f"{GIT}/{r.slug}{TREE}"] = _ids(r.root)
                try:
                    code, out = launch(binds, ids, finish_script(live, m.branch, outcome), {"MSG": message})
                except BranchError as e:
                    code, out = 1, ""
                    for r in live:
                        r.why = str(e)
                got = said(out)
                for i, r in enumerate(live):
                    words, text = got.get(i, ([], ""))
                    if words[:1] and words[0] in ("merged", "kept", "unchanged"):
                        r.state = words[0]
                        r.files = int(words[1]) if len(words) > 1 and words[1].isdigit() else 0
                        r.into = words[2] if len(words) > 2 else ""
                        r.why = text
                    else:
                        r.state = "failed"
                        why = r.why or text or f"git exited {code} without confirming finalization"
                        r.why = f"{why}; worktree preserved at {r.worktree}"
            for r in m.repos:
                if r.state not in ("merged", "kept", "unchanged"):
                    continue
                if r.name:
                    _unregister(r)
                if r.worktree:
                    shutil.rmtree(r.worktree, ignore_errors=True)
            return self._listing(m)


def _unregister(r: Repo) -> None:
    """Remove <git dir>/worktrees/<name>, opening every directory from the mount's source down without following a
    link (an agent could have put one anywhere under the repository)."""
    fds: list[int] = []
    try:
        fd = os.open(r.src, os.O_RDONLY | os.O_DIRECTORY)
        fds.append(fd)
        for part in [p for p in r.rel.split("/") if p] + [".git", "worktrees"]:
            fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            fds.append(fd)
        if "/" not in r.name and r.name not in ("", ".", ".."):
            shutil.rmtree(r.name, dir_fd=fd)
    except OSError:
        pass  # gone already, or not a directory any more: nothing of ours to remove
    finally:
        for fd in reversed(fds):
            os.close(fd)
