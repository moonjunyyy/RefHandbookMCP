"""A tree as it stands: its modules in the pieces they run by, its files and its folders, each by what is in it."""

from __future__ import annotations

import ast
import copy
import hashlib
import json
import os
import re
import tomllib
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


def short(data: bytes | str) -> str:
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()[:16]


# ── a module, in the pieces it runs by

DEF = (ast.FunctionDef, ast.AsyncFunctionDef)


class _Stub(ast.NodeTransformer):
    """A function without the bodies of the functions in it: each of those is a piece of its own."""

    def visit_FunctionDef(self, node: Any) -> Any:
        return type(node)(name=node.name, args=node.args, body=[], decorator_list=node.decorator_list, returns=None, type_params=[])

    visit_AsyncFunctionDef = visit_FunctionDef


def _said(node: ast.AST | list[Any]) -> str:
    return "".join(map(_said, node)) if isinstance(node, list) else ast.dump(node)


def _names(nodes: list[Any]) -> set[str]:
    """What is named there: also as a word by itself, as setattr(module, "RATE", 3) names it."""
    out: set[str] = set()
    for top in nodes:
        for n in ast.walk(top):
            if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Store):
                out.add(n.id)
            elif isinstance(n, ast.Attribute):
                out.add(n.attr)
            elif isinstance(n, ast.alias):
                out.add(n.name.rpartition(".")[2])
            elif isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.isidentifier():
                out.add(n.value)
    return out


@dataclass
class Pieces:
    """What runs when a function is entered, by its name as Python says it, and what runs when the module is imported, by what it
    is called. `acts`: of the latter, those that do something to others by being there (a decorator, a call). `names`: what each of
    both names."""
    functions: dict[str, str] = field(default_factory=dict)
    imported: dict[str, str] = field(default_factory=dict)
    acts: list[str] = field(default_factory=list)
    names: dict[tuple[str, str], set[str]] = field(default_factory=dict)


def pieces(text: str, passed: frozenset[str] = frozenset()) -> Pieces:
    out = Pieces()

    def put(kind: str, name: str, nodes: list[Any], said: str = "") -> None:
        where = getattr(out, kind)
        where[name] = short(where.get(name, "") + (said or _said(nodes)))
        out.names.setdefault((kind, name), set()).update(_names(nodes))

    def function(node: Any, qual: str) -> None:
        inner = [_Stub().visit(copy.deepcopy(x)) if any(isinstance(y, DEF) for y in ast.walk(x)) else x for x in node.body]
        put("functions", qual, [node.args, *node.decorator_list, *inner])
        for x in node.body:
            below(x, f"{qual}.<locals>.")

    def below(node: ast.AST, prefix: str) -> None:
        if isinstance(node, DEF):
            function(node, prefix + node.name)
        elif isinstance(node, ast.ClassDef):
            for x in node.body:
                below(x, f"{prefix}{node.name}.")
        else:
            for x in ast.iter_child_nodes(node):
                below(x, prefix)

    def assigned(node: ast.Assign | ast.AnnAssign, prefix: str) -> None:
        name = prefix + ",".join(ast.unparse(t) for t in (node.targets if isinstance(node, ast.Assign) else [node.target]))
        v = node.value
        if isinstance(v, ast.Dict) and v.keys and all(isinstance(x, ast.Constant) for x in (*v.keys, *v.values)):  # a table of words: a word more is new
            for k, x in zip(v.keys, v.values, strict=True):
                put("imported", f"{name}[{k.value!r}]", [x])  # type: ignore[union-attr]
        else:
            put("imported", name, [x for x in (v, getattr(node, "annotation", None)) if x is not None], _said(node))
        below(node, prefix)

    def top(body: list[ast.stmt], prefix: str) -> None:
        for node in body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                for a in node.names:
                    put("imported", f"{prefix}import {'.' * getattr(node, 'level', 0)}{getattr(node, 'module', None) or ''}:{a.name}:{a.asname or ''}", [a])
            elif isinstance(node, DEF):
                name = f"{prefix}{node.name}"
                # what is read of a function without calling it: where it is handed on (a tool, a route), its arguments and its words
                read = [node.args, *node.decorator_list, *node.body[:1]] if node.decorator_list or node.name in passed else []
                put("imported", f"def {name}", read)
                if node.decorator_list:
                    out.acts.append(f"def {name}")
                function(node, name)
            elif isinstance(node, ast.ClassDef):
                name = f"{prefix}{node.name}"
                put("imported", f"class {name}", [*node.bases, *node.keywords, *node.decorator_list])
                if node.decorator_list:
                    out.acts.append(f"class {name}")
                top(node.body, f"{name}.")
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                assigned(node, prefix)
            elif not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)):
                name = f"{prefix}at {short(_said(node))}"
                put("imported", name, [node])
                out.acts.append(name)
                below(node, prefix)
            elif node is body[0]:
                put("imported", f"{prefix}words", [node])

    top(ast.parse(text).body, "")
    return out


def called(piece: str, acts: list[str]) -> list[str]:
    """The names by which others know what a module makes when it is imported; none: whoever imports the module has it, named or not (a
    class and its fields, a decorated function, a call)."""
    if piece in acts or piece == "words":
        return []
    kind, _, name = piece.rpartition(" ") if piece.startswith(("def ", "import ")) else ("", "", piece.split("[")[0])
    if kind == "import":
        module, name, by = name.split(":")
        return [by or name.rpartition(".")[2]]
    return [] if piece.startswith("class ") or "." in name else name.split(",")


def entered(qual: str) -> str:
    """The function a piece of code is of: what is made inside of it without a name (a lambda, a generator) is its own."""
    out: list[str] = []
    for x in qual.split("."):
        if x.startswith("<") and x != "<locals>" or x == "__annotate__":
            break
        out.append(x)
    while out and out[-1] == "<locals>":
        out.pop()
    return ".".join(out)


# ── a tree as it stands

class Tree:
    def __init__(self, root: Path = ROOT) -> None:
        self.root = root

    def path(self, name: str) -> Path:
        return self.root / name  # an absolute name stays what it is

    @cache  # noqa: B019 — one tree a run
    def file(self, name: str) -> str:
        try:
            return short(self.path(name).read_bytes())
        except OSError:
            return ""

    def changed(self, name: str) -> float:
        try:
            return self.path(name).stat().st_mtime
        except OSError:
            return 0

    @cache  # noqa: B019
    def folder(self, name: str) -> str:
        try:
            return short("\n".join(sorted(x for x in os.listdir(self.path(name)) if x != "__pycache__" and not x.endswith((".log", ".pyc")))))
        except OSError:
            return ""

    @cache  # noqa: B019
    def passed(self) -> frozenset[str]:
        """The names of functions that are handed on somewhere, not called."""
        out: set[str] = set()
        for p in self.path("src").rglob("*.py"):
            tree = ast.parse(p.read_text())
            called = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
            out |= {n.attr if isinstance(n, ast.Attribute) else n.id for n in ast.walk(tree)
                    if isinstance(n, (ast.Attribute, ast.Name)) and isinstance(n.ctx, ast.Load) and id(n) not in called}
        return frozenset(out)

    @cache  # noqa: B019
    def module(self, name: str) -> Pieces | None:
        try:
            return pieces(self.path(name).read_text(), self.passed())
        except (OSError, SyntaxError):
            return None

    @cache  # noqa: B019
    def words(self, name: str) -> frozenset[str]:
        try:
            return frozenset(re.findall(r"\w+", self.path(name).read_text()))
        except OSError:
            return frozenset()

    def mentions(self, name: str, what: frozenset[str]) -> bool:
        return not what.isdisjoint(self.words(name))

    @cache  # noqa: B019
    def packages(self, lock: str) -> str:
        """What is installed from a lock file, whatever version this tree calls itself."""
        if lock.endswith(".json"):
            return short(json.dumps(sorted((k, v.get("version")) for k, v in json.loads(self.path(lock).read_text())["packages"].items() if "node_modules/" in k and not v.get("link"))))
        return short(json.dumps(sorted((p["name"], p.get("version")) for p in tomllib.loads(self.path(lock).read_text())["package"] if not {"editable", "virtual"} & set(p["source"]))))


@dataclass(frozen=True)
class Suite:
    name: str
    command: tuple[str, ...]
    lock: str
    env: tuple[tuple[str, str], ...] = ()
    cwd: Path = ROOT
    rests: tuple[str, ...] = ()  # the files it tries, where it does not read them itself
