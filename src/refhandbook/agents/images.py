"""An image: the whole root tree a container stands on, and how a stack of trees reads as one.

`unpack` makes the tree from an archive, whichever of these it is:

    rootfs   a tar of a root filesystem (debootstrap, a distribution's base tarball, `docker export`)
    oci      an OCI image layout (`skopeo copy … oci-archive:`, `podman save --format oci-archive`,
             `docker save`): its layers applied in order, their whiteouts taken as deletions
    docker   a `docker save` archive without the layout (manifest.json)

The tree belongs to whoever unpacks it, whatever the archive says: a sandbox maps one id, so every file
of an image is its user's. Device nodes are left out (a sandbox gets its /dev from the launcher) and
set-id bits are cleared. A name, a link's target or a whiteout that would lead out of the tree is
resolved with the tree as the root, as the sandbox will see it.
"""

from __future__ import annotations

import contextlib
import errno
import filecmp
import hashlib
import json
import os
import platform
import shutil
import stat
import tarfile
from collections.abc import Iterator
from pathlib import Path
from typing import IO, Any

WHITEOUT = ".wh."  # OCI: <dir>/.wh.<name> removes <name> of the layers below
OPAQUE = ".wh..wh..opq"  # OCI: <dir>/.wh..wh..opq removes all the layers below hold in <dir>
ARCH = {"x86_64": "amd64", "aarch64": "arm64"}  # the kernel's name of a machine → OCI's
LINKS_MAX = 40  # links followed in one path, as the kernel's limit


class ImageError(ValueError):
    pass


# ── a stack of trees, read as the overlay shows it ───────────────────────


def _whited(p: str) -> bool:
    st = os.lstat(p)
    return stat.S_ISCHR(st.st_mode) and st.st_rdev == 0


def _opaque(p: str) -> bool:
    try:
        return os.getxattr(p, "user.overlay.opaque") == b"y"
    except OSError:
        return False


def resolve(trees: list[str], rel: str) -> tuple[str, str | None]:
    """`rel` where `trees` (top first) stacked are the root: (the path with every link on it followed,
    never out of the root; the host path of what stands there, None when nothing does)."""
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    done: list[str] = []
    shown = [list(trees)]  # for each directory on the way down, the trees that show it
    links = 0
    while parts:
        part = parts.pop(0)
        if part == "..":
            if done:
                done.pop()
                shown.pop()
            continue
        here: list[str] = []
        for t in shown[-1]:
            p = os.path.join(t, *done, part)
            if not os.path.lexists(p):
                continue
            if _whited(p):
                break
            directory = os.path.isdir(p) and not os.path.islink(p)
            if directory or not here:
                here.append(t)
            if not directory or _opaque(p):
                break  # nothing below shows through
        if here and os.path.islink(top := os.path.join(here[0], *done, part)):
            links += 1
            if links > LINKS_MAX:
                raise OSError(errno.ELOOP, os.strerror(errno.ELOOP), rel)
            to = os.readlink(top)
            parts = [p for p in to.split("/") if p not in ("", ".")] + parts
            if to.startswith("/"):
                done, shown = [], shown[:1]
            continue
        done.append(part)
        shown.append(here)
    path = "/".join(done)
    return path, os.path.join(shown[-1][0], path) if shown[-1] else None


# ── what one tree of a stack is, against the others ─────────────────────


def _kind(p: str) -> str:
    """What stands at a path of an overlay's tree: '' (nothing), 'gone' (a whiteout), 'dir', 'link' or 'file'."""
    if not os.path.lexists(p):
        return ""
    if _whited(p):
        return "gone"
    if os.path.islink(p):
        return "link"
    return "dir" if os.path.isdir(p) else "file"


# What a system writes of itself while it works, and makes again (FHS: /run, /tmp, /var/cache, /var/log, /var/tmp; apt's
# lists): two builds always differ in it, and nothing asks a unit for it.
TRACES = ("run", "tmp", "var/cache", "var/lib/apt/lists", "var/log", "var/tmp")
LEFT_OUT = ("run", "tmp", "var/cache/apt", "var/cache/ldconfig", "var/lib/apt/lists", "var/log", "var/tmp")


def sweep(tree: str) -> None:
    """Take the traces of its making out of a tree just built (LEFT_OUT; a font cache and its like stay): the files,
    not the directories, which a program may look for. Never through a link: the script that made the tree may have
    put one there, and it leads out of the tree."""
    for rel in LEFT_OUT:
        ways = [os.path.join(tree, *rel.split("/")[:i + 1]) for i in range(rel.count("/") + 1)]
        if any(map(os.path.islink, ways)):
            continue
        for at, _, files in os.walk(ways[-1]):
            for name in files:
                with contextlib.suppress(OSError):  # it stays then: a trace is never compared
                    os.unlink(os.path.join(at, name))


def _same(a: str, b: str, kind: str) -> bool:
    if os.path.samestat(os.lstat(a), os.lstat(b)):
        return True  # one file, linked (LayerStore.share)
    if kind == "link":
        return os.readlink(a) == os.readlink(b)
    if kind == "file":
        return (os.stat(a).st_mode ^ os.stat(b).st_mode) & 0o111 == 0 and filecmp.cmp(a, b, shallow=False)
    return True  # both gone


def clashes(a: str, b: str, rel: str = "") -> Iterator[str]:
    """The paths two trees hold differently. Where there is none, it makes no difference which of the two is
    stacked over the other. Only directories both hold are read, and what a build leaves of itself (TRACES) is
    no part of what a tree holds."""
    try:
        both = sorted(set(os.listdir(os.path.join(a, rel))) & set(os.listdir(os.path.join(b, rel))))
    except NotADirectoryError:
        return
    for name in both:
        at = os.path.join(rel, name)
        if at in TRACES:
            continue
        pa, pb = os.path.join(a, at), os.path.join(b, at)
        ka, kb = _kind(pa), _kind(pb)
        if ka == kb == "dir":
            if _opaque(pa) or _opaque(pb):  # one hides what the other put there
                yield at
            else:
                yield from clashes(a, b, at)
        elif ka != kb or not _same(pa, pb, ka):
            yield at


def link_tree(src: Path, dst: Path) -> None:
    """The tree `src` again at `dst`: its directories made anew, its files the same files (links), or copies where a
    link cannot be made (another file system). What an overlay reads in it stays: the marks on a directory that hide
    what is below, a removed path's device, the times and modes."""
    dst.mkdir()
    st = os.lstat(src)
    with os.scandir(src) as rows:
        for e in rows:
            to = dst / e.name
            if e.is_dir(follow_symlinks=False):
                link_tree(Path(e.path), to)
                continue
            try:
                os.link(e.path, to, follow_symlinks=False)
            except OSError:
                kind = e.stat(follow_symlinks=False)
                if stat.S_ISCHR(kind.st_mode):
                    os.mknod(to, kind.st_mode, kind.st_rdev)
                else:
                    shutil.copy2(e.path, to, follow_symlinks=False)
    if os.geteuid() == 0:  # run by root: it is its runner's, as the tree it comes from
        os.chown(dst, st.st_uid, st.st_gid)
    shutil.copystat(src, dst)  # after what is in it, whose making changes its times


def holds(tree: str, below: list[str], rel: str = "") -> Iterator[tuple[str, str]]:
    """What a tree is over the ones below it (top first), as the shallowest paths that say it: (path, how),
    how being 'new', 'changed' (it takes the place of what is below) or 'gone' (it removes it)."""
    for name in sorted(os.listdir(os.path.join(tree, rel))):
        at = os.path.join(rel, name)
        mine = _kind(os.path.join(tree, at))
        under = next((k for t in below if (k := _kind(os.path.join(t, at)))), "")
        if mine == "gone":
            yield at, "gone"
        elif under in ("", "gone"):
            yield at, "new"
        elif mine == under == "dir":
            yield from holds(tree, below, at)
        else:
            yield at, "changed"


# ── an archive into a tree ───────────────────────────────────────────────


def _place(tree: str, name: str) -> str:
    """Where an archive's name lands in the tree: its directory resolved inside, its last part as it is."""
    parent, last = os.path.split(os.path.normpath("/" + name).lstrip("/"))
    if not last:
        return "."
    return os.path.join(resolve([tree], parent)[0], last)


def _remove(p: str) -> None:
    if os.path.isdir(p) and not os.path.islink(p):
        shutil.rmtree(p)
    elif os.path.lexists(p):
        os.unlink(p)


def _apply(tf: tarfile.TarFile, tree: str) -> None:
    """One layer onto the tree: first what it removes of the layers below, then what it holds."""
    members = tf.getmembers()
    for m in members:
        parent, last = os.path.split(m.name.rstrip("/"))
        if not last.startswith(WHITEOUT):
            continue
        where = os.path.join(tree, resolve([tree], parent)[0])
        if last == OPAQUE:
            for entry in list(os.scandir(where)) if os.path.isdir(where) else []:
                _remove(entry.path)
        else:
            _remove(os.path.join(where, last[len(WHITEOUT):]))

    def held() -> Iterator[tarfile.TarInfo]:
        for m in members:
            if os.path.basename(m.name.rstrip("/")).startswith(WHITEOUT) or m.isdev():
                continue
            p = os.path.join(tree, _place(tree, m.name))
            if os.path.lexists(p) and not (m.isdir() and os.path.isdir(p) and not os.path.islink(p)):
                _remove(p)  # another kind of thing takes its place; it is never written through a link
            yield m

    def ours(m: tarfile.TarInfo, path: str) -> tarfile.TarInfo:
        change: dict[str, Any] = {"name": _place(tree, m.name), "uid": None, "gid": None, "uname": None, "gname": None}
        if m.islnk():
            change["linkname"] = _place(tree, m.linkname)
        return tarfile.tar_filter(m.replace(**change, deep=False), path)

    tf.extractall(tree, members=held(), filter=ours)


def _json(outer: tarfile.TarFile, name: str) -> Any:
    try:
        f = outer.extractfile(name)
    except KeyError:
        f = None
    if f is None:
        raise ImageError(f"the archive lacks {name}")
    return json.loads(f.read())


def _blob(outer: tarfile.TarFile, digest: str) -> IO[bytes]:
    """A blob of the layout, checked against the digest that names it."""
    algo, _, want = digest.partition(":")
    if algo not in ("sha256", "sha512") or not want.isalnum():
        raise ImageError(f"a digest this reader does not know: {digest[:80]!r}")
    try:
        f = outer.extractfile(f"blobs/{algo}/{want}")
    except KeyError:
        f = None
    if f is None:
        raise ImageError(f"the archive lacks the blob {digest}")
    if (got := hashlib.file_digest(f, algo).hexdigest()) != want:
        raise ImageError(f"the blob {digest} holds something else ({algo}:{got})")
    f.seek(0)
    return f


def _manifest(outer: tarfile.TarFile, index: dict[str, Any], arch: str) -> dict[str, Any]:
    """The one manifest of the index for this machine (an index may hold another)."""
    found = {}
    for d in index.get("manifests") or []:
        p = d.get("platform")
        if p is None or (p.get("os"), p.get("architecture")) == ("linux", arch):
            found[d["digest"]] = d
    if len(found) != 1:
        names = ", ".join((d.get("annotations") or {}).get("org.opencontainers.image.ref.name") or k for k, d in found.items())
        raise ImageError(f"the archive holds {len(found) or 'no'} image{'s' if found else ''} for linux/{arch}"
                         + (f" ({names}): save one of them alone" if found else ""))
    doc = json.loads(_blob(outer, next(iter(found))).read())
    return _manifest(outer, doc, arch) if "manifests" in doc else doc


def _layers(outer: tarfile.TarFile, names: set[str], arch: str) -> tuple[list[IO[bytes]], dict[str, Any]] | None:
    """The layers of an image archive, lowest first, and its config; None when it is not one."""
    if "index.json" in names and "oci-layout" in names:
        doc = _manifest(outer, _json(outer, "index.json"), arch)
        return [_blob(outer, x["digest"]) for x in doc["layers"]], json.loads(_blob(outer, doc["config"]["digest"]).read())
    if "manifest.json" in names:
        docs = _json(outer, "manifest.json")
        if len(docs) != 1:
            raise ImageError(f"the archive holds {len(docs)} images: save one of them alone")
        files = [outer.extractfile(x) for x in docs[0]["Layers"]]
        return [f for f in files if f is not None], _json(outer, docs[0]["Config"])
    return None


def unpack(archive: str | Path, tree: str | Path) -> dict[str, str]:
    """The archive's root filesystem into `tree` (an empty directory). Returns the environment the image
    asks for (an OCI config's; none for a bare root filesystem)."""
    tree = str(tree)
    env: dict[str, str] = {}
    try:
        with tarfile.open(archive) as outer:
            names = {os.path.normpath(n) for n in outer.getnames()}
            image = _layers(outer, names, ARCH.get(platform.machine(), platform.machine()))
            if image is None:
                _apply(outer, tree)
            else:
                layers, config = image
                for f in layers:
                    with tarfile.open(fileobj=f) as tf:
                        _apply(tf, tree)
                env = dict(x.split("=", 1) for x in (config.get("config") or {}).get("Env") or [] if "=" in x)
    except (tarfile.TarError, KeyError, TypeError, json.JSONDecodeError) as e:
        raise ImageError(f"not an archive this reader understands: {type(e).__name__}: {e}") from e
    if resolve([tree], "bin/sh")[1] is None:
        raise ImageError("no root filesystem in it: it has no /bin/sh")
    return env
