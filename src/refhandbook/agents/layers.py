"""The images a sandbox may stand on and the layers stacked on them.

    <root>/hostetc/                 the host base's lowest /etc (sandbox.prepare_hostetc)
    <root>/images/<name>/image.json {name, description, created, sha256 (of the archive), env}
    <root>/images/<name>/tree/      an image: a whole root tree (agents/images.py)
    <root>/layers/<name>/layer.json {name, base, parents, description, created, network, env}
    <root>/layers/<name>/tree/      the layer: what it changed under its base's overlay points (usr/local, opt
                                    and etc on the host; the whole root on an image), with overlay whiteouts

A layer is made once and used read-only afterwards by every sandbox that stacks it. `build` runs a
script in the same sandbox the agents use, as root inside the namespace, and keeps what it changed as
the new layer. A layer stands on the base it was built on, and on no other.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from string import Template
from typing import Any

from . import images, sandbox
from .sandbox import HOST

# Variables that make a program load or run something besides itself, or trust or route elsewhere.
# A layer, which every script under a policy stacking it runs with, may not set them.
ENV_HOOKS = re.compile(r"^(LD_\w+|GCONV_PATH|BASH_ENV|ENV|SHELLOPTS|PS4|PROMPT_COMMAND|PYTHON(STARTUP|PATH|HOME|INSPECT|"
                       r"USERBASE|EXECUTABLE|WARNINGS)|PERL5(LIB|OPT)|PERLLIB|RUBY(OPT|LIB)|NODE_(OPTIONS|PATH)|"
                       r"SSL_CERT_\w+|REQUESTS_CA_BUNDLE|CURL_CA_BUNDLE|NODE_EXTRA_CA_CERTS|\w*_PROXY|\w*_proxy|"
                       r"GIT_(SSH\w*|EXEC_PATH|CONFIG\w*|ASKPASS)|MALLOC_\w+)$")
OUT = 20_000  # characters of each stream of a build that are kept: its end

NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


class LayerError(ValueError):
    pass


def split_build(name: str) -> tuple[str, int] | None:
    """The unit and the build a layer's name says ("gcc.v3": gcc, 3); None for a layer that is no build of one."""
    plain, _, n = name.rpartition(".v")
    return (plain, int(n)) if plain and n.isdigit() else None


def _name(name: str, what: str = "layer") -> str:
    if not NAME_RE.match(name) or name == HOST:
        raise LayerError(f"{what} name {name!r}: lowercase letters, digits, '.', '_' and '-', and not {HOST!r}")
    return name


@dataclass
class Image:
    name: str
    description: str
    created: str
    sha256: str  # of the archive it was unpacked from
    env: dict[str, str] = field(default_factory=dict)  # what the image asks for (an OCI config's)


@dataclass
class Layer:
    name: str
    base: str  # HOST, or the name of the image it was built on
    parents: list[str]  # layers below this one, top first
    description: str
    created: str
    network: bool
    env: dict[str, str] = field(default_factory=dict)  # what a sandbox stacking it needs ($PATH expands)
    origin: str = ""  # of a layer of the server's that a user built: "<user>/<its name there>" (LayerStore.share)

    def to_json(self) -> dict[str, Any]:
        return self.__dict__.copy()


_DIFFER: dict[tuple[tuple[str, str], ...], str | None] = {}  # LayerStore._differ
SYS = "sys:"  # an image or a layer of the server's shared store: the administrator's, read by every user


class LayerStore:
    """A store of images and layers. `system` is the server's shared store, whose images and layers this
    one names with the prefix "sys:" (and may stack, or build on). `owner`: whose store it is; a layer of
    theirs that was given to everyone (share) and the server's of it are one unit (given)."""

    def __init__(self, root: str | Path, system: LayerStore | None = None, owner: str = ""):
        self.root = Path(root)
        self.system = system
        self.owner = owner

    def _where(self, name: str) -> tuple[LayerStore, str]:
        if name.startswith(SYS):
            if self.system is None:
                raise LayerError(f"this server shares no images or layers (asked for {name!r})")
            return self.system, name[len(SYS):]
        return self, name

    # ── paths ────────────────────────────────────────────────────────────

    @property
    def hostetc(self) -> Path:
        return self.root / "hostetc"

    def base_path(self, base: str) -> str:
        """The Spec.base value for a base: HOST, or the image's tree."""
        if base == HOST:
            return HOST
        self.image(base)
        store, plain = self._where(base)
        return str(store.root / "images" / plain / "tree")

    def tree(self, name: str) -> Path:
        store, plain = self._where(name)
        return store.root / "layers" / _name(plain) / "tree"

    def ensure_hostetc(self, max_age: float = 86400.0) -> Path:
        p = self.hostetc
        if not p.is_dir() or time.time() - p.stat().st_mtime > max_age:
            sandbox.prepare_hostetc(p)
        return p

    # ── catalogue ────────────────────────────────────────────────────────

    def get(self, name: str) -> Layer:
        store, plain = self._where(name)
        meta = store.root / "layers" / _name(plain) / "layer.json"
        if not meta.is_file():
            raise LayerError(f"no layer {name!r}")
        lay = Layer(**json.loads(meta.read_text()))
        if store is not self:  # its base and parents are names in its own store
            lay.parents = [p if p.startswith(SYS) else SYS + p for p in lay.parents]
            lay.base = lay.base if lay.base == HOST else SYS + lay.base
            lay.name = SYS + lay.name
        return lay

    def list(self) -> list[Layer]:
        d = self.root / "layers"
        if not d.is_dir():
            return []
        out = []
        for p in sorted(d.iterdir()):
            if (p / "layer.json").is_file():
                out.append(Layer(**json.loads((p / "layer.json").read_text())))
        return out

    def image(self, name: str) -> Image:
        store, plain = self._where(name)
        meta = store.root / "images" / _name(plain, "image") / "image.json"
        if not meta.is_file():
            raise LayerError(f"no image {name!r}; there {'are ' + ', '.join(n) if (n := self.images()) else 'is none'} "
                             "(the administrator brings one in: `refhandbook images import`)")
        return Image(**json.loads(meta.read_text()))

    def images(self) -> list[str]:
        """The names a policy may stand on, this store's and the server's."""
        d = self.root / "images"
        own = sorted(p.name for p in d.iterdir() if (p / "image.json").is_file()) if d.is_dir() else []
        return own + ([SYS + n for n in self.system.images()] if self.system else [])

    def newest_image(self) -> str | None:
        """The image a new policy stands on when none is named: the one brought in last (an image never changes
        under its name, so the last one in is the current one), the server's first."""
        for store, prefix in ((self.system, SYS), (self, "")):
            if store is not None and (d := store.root / "images").is_dir():
                own = [store.image(p.name) for p in d.iterdir() if (p / "image.json").is_file()]
                if own:
                    return prefix + max(own, key=lambda x: x.created).name
        return None

    def given(self) -> Callable[[str], str]:
        """The one name of a layer: of one of this store that was given to everyone, what the server calls it
        ("sys:…"); of any other, its own. A stack may reach one unit by both names (its own, and as what a unit of
        the server's was built over), and is to hold it once."""
        there = {(x.origin, x.created): SYS + x.name for x in self.system.list() if x.origin} if self.system and self.owner else {}

        def name(n: str) -> str:
            return n if n.startswith(SYS) or not there else there.get((f"{self.owner}/{n}", self.get(n).created), n)
        return name

    def resolve(self, names: list[str]) -> tuple[str, list[str]]:
        """The base and the lower stack (top first) for a selection of layers and all they stand on: a
        layer is above every one of its parents, whichever was named first, and is there once, whichever
        of its names it was reached by (given). All must share one base (HOST when there are none)."""
        done: list[str] = []  # bottom first
        base: str | None = None
        one = self.given()

        def visit(n: str, seen: tuple[str, ...]) -> None:
            nonlocal base
            n = one(n)
            if n in seen:
                raise LayerError(f"layer {n!r} is its own parent")
            if n in done:
                return
            lay = self.get(n)
            if base is None:
                base = lay.base
            elif lay.base != base:
                raise LayerError(f"layer {n!r} is on base {lay.base!r}, the others on {base!r}")
            for p in reversed(lay.parents):
                visit(p, seen + (n,))
            done.append(n)

        for n in reversed(names):
            visit(n, ())
        return base or HOST, done[::-1]

    def clash(self, names: list[str]) -> tuple[str, str, str] | None:
        """Two layers of a stack that hold one path differently though neither was built over the other, and
        the path. With none, the order the layers were named in says nothing about what the sandbox sees."""
        one = self.given()

        def over(n: str) -> set[str]:
            return {p for q in map(one, self.get(n).parents) for p in (q, *over(q))}

        stack = self.resolve(names)[1]
        below = {n: over(n) for n in stack}
        for i, a in enumerate(stack):
            for b in stack[i + 1:]:
                if b not in below[a] and a not in below[b]:
                    path = self._differ(a, b)
                    if path is not None:
                        return a, b, path
        return None

    def _differ(self, a: str, b: str) -> str | None:
        """The first path two layers hold differently. A build never changes, so two are compared once in a process:
        what everyone gets is worked out from every pair of the server's, while a store waits for it."""
        key = tuple((str(self.tree(n)), self.get(n).created) for n in (a, b))
        if key not in _DIFFER:
            _DIFFER[key] = next(images.clashes(key[0][0], key[1][0]), None)
        return _DIFFER[key]

    def _write(self, layer: Layer) -> None:
        d = self.root / "layers" / layer.name
        (d / "layer.json").write_text(json.dumps(layer.to_json(), indent=2) + "\n")

    def remove(self, name: str) -> None:
        users = [lay.name for lay in self.list() if name in lay.parents]
        if users:
            raise LayerError(f"layer {name!r} is a parent of {', '.join(users)}; remove those first")
        if name.startswith(SYS):
            raise LayerError(f"{name!r} is the server's: its administrator removes it")
        d = self.root / "layers" / _name(name)
        if not d.is_dir():
            raise LayerError(f"no layer {name!r}")
        sandbox.rmtree(d)

    # ── making layers ────────────────────────────────────────────────────

    def environment(self, base: str, names: list[str]) -> dict[str, str]:
        """What a sandbox over `base` and the layers `names` (as resolve orders them, top first) sets: the image's
        own, then each layer's from the bottom up; "$PATH" (any $VAR) in a layer's value is what the ones below, or
        the sandbox's default, made of it."""
        env = {"PATH": sandbox.HOST_PATH}
        if base != HOST:
            env |= {k: v for k, v in self.image(base).env.items() if not ENV_HOOKS.match(k)}
        for n in reversed(names):
            for k, v in self.get(n).env.items():
                env[k] = Template(v).safe_substitute(env)
        return env

    def build(self, name: str, script: str, *, base: str = HOST, parents: list[str] | None = None,
              network: bool = False, description: str = "", timeout: float = 3600.0,
              limits: sandbox.Limits | None = None, ports: list[int] | None = None,
              commands: dict[str, str] | None = None, build_env: dict[str, str] | None = None,
              env: dict[str, str] | None = None, extra: dict[str, Any] | None = None) -> tuple[Layer, int, str]:
        """Run `script` (shell text) as root in a sandbox over base + parents and keep what it
        changed under the overlay points as layer `name`. What the parents set is set here too, so
        their commands go by their names. Returns (layer, exit status, output: the end of what it
        said, and of what it complained of); the layer is kept only if the script exits 0."""
        _name(name)
        parents = list(parents or [])
        if (self.root / "layers" / name).exists():
            raise LayerError(f"layer {name!r} exists; remove it first")
        if parents:
            pbase, stack = self.resolve(parents)
            if pbase != base:
                raise LayerError(f"parents are on base {pbase!r}, not {base!r}")
        else:
            stack = []
        (self.root / "layers").mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix=f".build-{name}.", dir=self.root / "layers"))
        try:
            for d in ("root", "upper", "work"):
                (work / d).mkdir()
            (work / "work" / "build.sh").write_text(script)
            spec = sandbox.Spec(
                argv=["/bin/sh", "-e", "/work/build.sh"], root=str(work / "root"), work=str(work / "work"),
                base=self.base_path(base), layers=[str(self.tree(n)) for n in stack], upper=str(work / "upper"),
                hostetc=str(self.ensure_hostetc()) if base == HOST else None, network=network, uid=0, gid=0,
                ports=ports if network else None, commands=list(commands) if commands is not None else None,
                command_paths=commands,
                timeout=timeout, limits=limits or sandbox.Limits(memory_mb=8192, pids=4096, fsize_mb=16384,
                                                                  tmp_mb=4096, cpus=4.0),
                env={**self.environment(base, stack), "HOME": "/root", "DEBIAN_FRONTEND": "noninteractive",
                     **(build_env or {})}, cwd="/work",
                **(extra or {}))
            (work / "spec.json").write_text(spec.to_json())
            r = subprocess.run(sandbox.command(str(work / "spec.json")), capture_output=True, text=True,
                               timeout=timeout + 30)
            out = "".join(s if len(s) <= OUT else f"… ({len(s) - OUT} characters before this)\n{s[-OUT:]}"
                          for s in (r.stdout, r.stderr))
            if r.returncode != 0:
                return Layer(name, base, parents, description, "", network), r.returncode, out
            final = self.root / "layers" / name
            tree = work / "tree"
            tree.mkdir()
            for point in spec.overlay_points():
                src = work / "upper" / sandbox.point_key(point)
                if src.is_dir() and any(src.iterdir()):
                    dst = tree / point
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    os.rename(src, dst)  # onto the empty tree itself, when the point is the root
            images.sweep(str(tree))
            layer = Layer(name, base, parents, description, time.strftime("%Y-%m-%dT%H:%M:%S%z"), network,
                          dict(env or {}))
            final.mkdir()
            os.rename(tree, final / "tree")
            self._write(layer)
            return layer, 0, out
        finally:
            sandbox.rmtree(work)

    # ── a user's unit, given to everyone ─────────────────────────────────

    def share(self, src: LayerStore, name: str, by: str) -> str:
        """Bring the layer `name` of a user's store, with what it stands on, into this one, the server's: its name
        here. Nothing is built again, and on one file system nothing is copied: a build never changes, so its files
        are linked, and it stays when its maker removes theirs. What was brought before is not brought twice. It
        must stand on an image of the server's: nobody else has the maker's own."""
        if name.startswith(SYS):
            return name[len(SYS):]
        lay = src.get(name)
        if not lay.base.startswith(SYS):
            raise LayerError(f"{name}: it stands on {'the host' if lay.base == HOST else f'the image {lay.base!r} of {by}'}, "
                             "not on an image of the server's: build it again on one")
        mine = self.list()
        origin = f"{by}/{name}"
        if held := next((x.name for x in mine if x.origin == origin and x.created == lay.created), None):
            return held
        parents = [self.share(src, p, by) for p in lay.parents]
        if (of := split_build(name)) is None:
            raise LayerError(f"{name}: not a build of a unit (<name>.v<number>)")
        last = max((b[1] for x in self.list() if (b := split_build(x.name)) and b[0] == of[0]), default=0)
        at = f"{of[0]}.v{max(of[1], last + 1)}"
        (self.root / "layers").mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix=f".share-{at}.", dir=self.root / "layers"))
        try:
            images.link_tree(src.tree(name), tmp / "tree")
            shared = Layer(at, lay.base[len(SYS):], parents, lay.description, lay.created, lay.network, dict(lay.env), origin)
            (tmp / "layer.json").write_text(json.dumps(shared.to_json(), indent=2) + "\n")
            tmp.chmod(0o755)
            os.rename(tmp, self.root / "layers" / at)
        finally:
            sandbox.rmtree(tmp)
        return at

    # ── bringing images in ───────────────────────────────────────────────

    def import_image(self, name: str, archive: str | Path, *, description: str = "", sha256: str = "") -> Image:
        """Unpack an archive (a root filesystem, or an OCI or docker image: agents/images.py) as image
        `name`. An image never changes under its name: a newer one comes in under another. `sha256`: what
        the archive must be."""
        _name(name, "image")
        final = self.root / "images" / name
        if final.exists():
            raise LayerError(f"image {name!r} exists; bring the new one in under another name")
        with open(archive, "rb") as f:
            got = hashlib.file_digest(f, "sha256").hexdigest()
        if sha256 and sha256.lower() != got:
            raise LayerError(f"the archive is not the one asked for: its sha256 is {got}")
        final.parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix=f".import-{name}.", dir=final.parent))
        try:
            (tmp / "tree").mkdir()
            env = images.unpack(archive, tmp / "tree")
            image = Image(name, description or name, time.strftime("%Y-%m-%dT%H:%M:%S%z"), got, env)
            (tmp / "image.json").write_text(json.dumps(image.__dict__, indent=2) + "\n")
            os.rename(tmp, final)
            return image
        except images.ImageError as e:
            raise LayerError(str(e)) from e
        finally:
            sandbox.rmtree(tmp)

    def remove_image(self, name: str) -> None:
        self.image(name)
        on = [lay.name for lay in self.list() if lay.base == name]
        if on:
            raise LayerError(f"image {name!r} is what {', '.join(on)} stand on; remove those first")
        sandbox.rmtree(self.root / "images" / name)
