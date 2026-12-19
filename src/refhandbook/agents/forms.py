"""Forms: what a script may be. A script is a body that fills one form's blanks.

A script was the device's way to grant more than a tool call may do (a policy's commands, its mounts, the
network). Without a shape it became a general executor: any computation, any output, a new named record for
each (2026-12-19: over a hundred scripts, most of them one-off calculations). A form fixes the shape a script
fills, so what it takes, what decides it, and what it leaves are declared before it runs:

    form     the user's (kind form; a version the model writes waits for the user, like a widening grant):
               inputs     the input types a script of it may declare: file, dir, text
               outputs    the output types it may declare: number, integer, bool, text (values), file
               condition  required (the pass condition is fixed when the script is registered) or none
               policies   the policies a script of it may run under ("*": any the user granted)
               once       a one-shot: it is not registered under a name; run(body=…) runs it, and what stays
                          is its result on the job (and on the plan that awaits it)
    script   form, inputs {name: type}, outputs {name: type}, condition (if the form asks for one), interpreter,
             policy, body. A script without a form is a version that widens what is granted: it waits for the
             user's approval (REQUIRED; the old scripts in force stay in force).
    run      the script sees only its declared inputs, under /work/in/<name> (a file or a folder read-only, a
             text as a file), writes /work/out/values.json (an object of its value outputs) and /work/out/<name>
             (a file output, any extension), and nothing else stays: its /work is the job's own and goes with
             it, its standard output is dropped, its standard error is kept only when it failed. The runner
             reads the outputs, checks them against their types, and judges the condition: the verdict is the
             server's, not the script's.

The seeded forms are `test` (a condition over measured values: passed or failed) and `compute` (a one-shot
calculation under the default policy). Nothing here knows a subject."""

from __future__ import annotations

import ast
import json
import math
import os
import re
import stat
from typing import Any

from ..kernel.capabilities import DAY, CapError, Kind, Registry, register

REQUIRED = os.environ.get("RHB_FORMS", "on").strip().lower() not in ("off", "0", "false", "no")
INPUT_TYPES = ("file", "dir", "text")
VALUE_TYPES = ("number", "integer", "bool", "text")
OUTPUT_TYPES = (*VALUE_TYPES, "file")
SLOT = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
VALUES = "values.json"  # what a script's value outputs are read from, under its out folder
IN, OUT = "/work/in", "/work/out"
MAX_CONDITION = 400
MAX_TEXT_IN = 64 * 1024  # a text input
MAX_TEXT_OUT = 10_000  # a text value
MAX_VALUES = 1 << 20  # values.json
MAX_FILE = 8 << 20  # one file output
STDERR_KEPT = 4096  # of a failed run's standard error

SEEDS: dict[str, dict[str, Any]] = {
    "test": {"description": "a test: declared inputs in, measured values out, passed or failed by a condition over "
                            "them that is fixed when the script is registered",
             "inputs": list(INPUT_TYPES), "outputs": list(OUTPUT_TYPES), "condition": "required", "policies": ["*"],
             "once": False},
    "compute": {"description": "one calculation: declared inputs in, declared values and files out, run once "
                               "(run(body=…)) under the default policy; it leaves its result and no record",
                "inputs": list(INPUT_TYPES), "outputs": list(OUTPUT_TYPES), "condition": "none",
                "policies": ["default"], "once": True},
}
FORM_FIELDS = ("description", "inputs", "outputs", "condition", "policies", "once")


class FormError(CapError):
    """A form, a script's filling of one, or a run's outputs that do not fit."""


# ── the pass condition: a small expression language, read, never executed ──

_CMP = {ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b, ast.Lt: lambda a, b: a < b,
        ast.LtE: lambda a, b: a <= b, ast.Gt: lambda a, b: a > b, ast.GtE: lambda a, b: a >= b}
_BIN = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b,
        ast.Div: lambda a, b: a / b, ast.Mod: lambda a, b: a % b}  # no power: a condition is cheap to judge
_CALLS = {"abs": abs, "min": min, "max": max}
_TRUTH = {"true": True, "false": False, "True": True, "False": False}


def parse_condition(text: str) -> ast.Expression:
    """The condition as a tree of comparisons, arithmetic, and/or/not, numbers, strings, true/false, the value
    outputs by name, and abs/min/max. Anything else is refused."""
    t = (text or "").strip()
    if not t or len(t) > MAX_CONDITION:
        raise FormError(f"a condition is one expression of at most {MAX_CONDITION} characters")
    try:
        tree = ast.parse(t, mode="eval")
    except SyntaxError as e:
        raise FormError(f"condition {t!r}: {e.msg}") from None
    for node in ast.walk(tree):
        ok = isinstance(node, (ast.Expression, ast.BoolOp, ast.And, ast.Or, ast.UnaryOp, ast.Not, ast.USub, ast.UAdd,
                               ast.BinOp, ast.Compare, ast.Name, ast.Load, ast.Constant, ast.Call, *_CMP, *_BIN))
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float, str, bool)):
            ok = False
        if isinstance(node, ast.Call) and not (isinstance(node.func, ast.Name) and node.func.id in _CALLS
                                               and not node.keywords):
            ok = False
        if not ok:
            raise FormError(f"condition {t!r}: {type(node).__name__} is not part of a condition (comparisons, "
                            "arithmetic, and/or/not, abs/min/max over the value outputs)")
    return tree


def names_in(tree: ast.Expression) -> set[str]:
    calls = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and id(n) not in calls and n.id not in _TRUTH}


def evaluate(text: str, values: dict[str, Any]) -> bool:
    def ev(n: ast.AST) -> Any:
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant):
            return n.value
        if isinstance(n, ast.Name):
            if n.id in _TRUTH:
                return _TRUTH[n.id]
            if n.id not in values:
                raise FormError(f"the condition names {n.id!r}, which the run did not give")
            return values[n.id]
        if isinstance(n, ast.BoolOp):
            vals = (ev(v) for v in n.values)
            return all(vals) if isinstance(n.op, ast.And) else any(vals)
        if isinstance(n, ast.UnaryOp):
            v = ev(n.operand)
            return (not v) if isinstance(n.op, ast.Not) else (-v if isinstance(n.op, ast.USub) else +v)
        if isinstance(n, ast.BinOp):
            a, b = ev(n.left), ev(n.right)
            if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (a, b)):
                raise FormError("arithmetic in a condition is on numbers")
            return _BIN[type(n.op)](a, b)
        if isinstance(n, ast.Compare):
            left = ev(n.left)
            for op, right in zip(n.ops, n.comparators):
                r = ev(right)
                if not _CMP[type(op)](left, r):
                    return False
                left = r
            return True
        if isinstance(n, ast.Call):
            return _CALLS[n.func.id](*(ev(a) for a in n.args))  # type: ignore[union-attr]
        raise FormError(f"{type(n).__name__} in a condition")

    try:
        return bool(ev(parse_condition(text)))
    except FormError:
        raise
    except Exception as e:  # noqa: BLE001 — a type mismatch or a division by zero in the values given
        raise FormError(f"the condition could not be judged on these values: {type(e).__name__}: {e}") from None


# ── the form kind ────────────────────────────────────────────────────────

def _types(spec: dict[str, Any], field: str, allowed: tuple[str, ...]) -> list[str]:
    got = spec.get(field)
    if not isinstance(got, list) or not got or any(t not in allowed for t in got):
        raise FormError(f"a form's {field} is a list drawn from {', '.join(allowed)}")
    return list(dict.fromkeys(got))


class FormKind(Kind):
    name = "form"
    description = ("what a script may be: its input types, output types, whether a pass condition is fixed at "
                   "registration, the policies it may run under, and whether it is run once; only the user sets one")
    ttl = 365 * DAY

    def validate(self, reg: Registry, name: str, spec: dict[str, Any], body: str | None) -> dict[str, Any]:
        bad = set(spec) - set(FORM_FIELDS)
        if bad:
            raise FormError(f"unknown form fields {sorted(bad)}; known: {', '.join(FORM_FIELDS)}")
        spec["inputs"] = _types(spec, "inputs", INPUT_TYPES)
        spec["outputs"] = _types(spec, "outputs", OUTPUT_TYPES)
        spec.setdefault("condition", "none")
        if spec["condition"] not in ("required", "none"):
            raise FormError("a form's condition is required or none")
        pols = spec.get("policies") or ["*"]
        if not isinstance(pols, list) or not all(isinstance(p, str) and p for p in pols):
            raise FormError("a form's policies is a list of policy names, or ['*']")
        spec["policies"] = pols
        spec["once"] = bool(spec.get("once", False))
        if spec["condition"] == "required" and not set(spec["outputs"]) & set(VALUE_TYPES):
            raise FormError("a form whose condition is required gives a value output to judge it on")
        spec["description"] = str(spec.get("description", ""))
        return spec

    def widens(self, reg: Registry, old: dict[str, Any] | None, new: dict[str, Any]) -> list[str]:
        return ["a form says what scripts may be: only the user sets one"]


register(FormKind())


# ── a script's filling of a form ─────────────────────────────────────────

def form(reg: Registry, name: str) -> dict[str, Any]:
    """The form in force by this name: its spec."""
    try:
        _, ver, _ = reg.in_force("form", name)
    except CapError as e:
        have = ", ".join(r["attrs"]["name"] for r in reg.list("form") if r["state"] != "proposed") or "none"
        raise FormError(f"no form {name!r} in force ({e}); forms: {have}") from None
    return ver["spec"]


def _slots(spec: dict[str, Any], field: str, allowed: list[str]) -> dict[str, str]:
    got = spec.get(field) or {}
    if not isinstance(got, dict):
        raise FormError(f"{field} is {{name: type}}")
    for k, t in got.items():
        if not SLOT.match(str(k)):
            raise FormError(f"{field} name {k!r}: a lowercase letter, then letters, digits or _ (up to 32)")
        if t not in allowed:
            raise FormError(f"{field} {k}: {t!r} is not a type this form takes ({', '.join(allowed)})")
    return dict(got)


def fill(reg: Registry, spec: dict[str, Any], *, named: bool = True) -> dict[str, Any]:
    """A script's spec checked against its form: its inputs, outputs, condition and policy. `named`: it is being
    registered under a name (a once-form is not)."""
    f = form(reg, spec["form"])
    if f["once"] and named:
        raise FormError(f"a {spec['form']} script is run once and not kept under a name: run(name='{spec['form']}', "
                        "body=…, inputs=…, outputs=…)")
    if not f["once"] and not named:
        raise FormError(f"form {spec['form']} is not a one-shot: register a script of it (cap kind script)")
    spec["inputs"] = _slots(spec, "inputs", f["inputs"])
    spec["outputs"] = _slots(spec, "outputs", f["outputs"])
    if not spec["outputs"]:
        raise FormError("a script of a form declares what it leaves: outputs {name: type}")
    if set(spec["inputs"]) & set(spec["outputs"]):
        raise FormError("an input and an output share a name")
    cond = str(spec.get("condition") or "").strip()
    if f["condition"] == "required":
        values = {k for k, t in spec["outputs"].items() if t in VALUE_TYPES}
        used = names_in(parse_condition(cond)) if cond else set()
        if not cond or not used:
            raise FormError("this form's pass condition is fixed now, over the value outputs (e.g. 'failed == 0'): "
                            "a condition that reads none of them judges nothing")
        if used - values:
            raise FormError(f"the condition reads {', '.join(sorted(used - values))}, not a value output "
                            f"({', '.join(sorted(values)) or 'none declared'})")
        spec["condition"] = cond
    elif cond:
        raise FormError(f"form {spec['form']} has no pass condition")
    else:
        spec.pop("condition", None)
    pol = spec.get("policy")
    if "*" not in f["policies"] and pol not in f["policies"]:
        raise FormError(f"a {spec['form']} script runs under {', '.join(f['policies'])}, not {pol!r}")
    if spec.get("test"):
        raise FormError("a script of a form has no self-test: its form says what decides it")
    return spec


# ── a run's outputs ──────────────────────────────────────────────────────

def _typed(t: str, v: Any) -> bool:
    if t == "bool":
        return isinstance(v, bool)
    if t == "integer":
        return isinstance(v, int) and not isinstance(v, bool)
    if t == "number":
        return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    return isinstance(v, str) and len(v) <= MAX_TEXT_OUT


def _read_at(dfd: int, name: str, cap: int) -> bytes | None:
    """A regular file in the folder, not following a link; None when there is none."""
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=dfd)
    except FileNotFoundError:
        return None
    except OSError as e:
        raise FormError(f"{name}: not a regular file ({e.strerror})") from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise FormError(f"{name}: not a regular file")
        if st.st_size > cap:
            raise FormError(f"{name}: {st.st_size} bytes, over {cap}")
        with os.fdopen(os.dup(fd), "rb") as fh:
            return fh.read(cap + 1)
    finally:
        os.close(fd)


def collect(work: str, outputs: dict[str, str], condition: str | None) -> dict[str, Any]:
    """What a run left, read from <work>/out with no link followed: {values, files {name: (file name, bytes)},
    verdict (passed, condition) or None, errors [what does not fit], dropped [what was not declared]}."""
    out: dict[str, Any] = {"values": {}, "files": {}, "verdict": None, "errors": [], "dropped": []}
    try:
        wfd = os.open(work, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            dfd = os.open("out", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=wfd)
        finally:
            os.close(wfd)
    except OSError:
        out["errors"].append("it left no out folder (/work/out)")
        return out
    try:
        names = os.listdir(dfd)
        values = {k: t for k, t in outputs.items() if t in VALUE_TYPES}
        if values:
            raw, got, bad = None, None, ""
            try:
                raw = _read_at(dfd, VALUES, MAX_VALUES)
                got = json.loads(raw) if raw is not None else None
            except (FormError, ValueError) as e:
                bad = f"{VALUES}: {e}"
            if bad:
                out["errors"].append(bad)
            elif raw is None:
                out["errors"].append(f"it wrote no {OUT}/{VALUES} (its value outputs {', '.join(values)})")
            elif not isinstance(got, dict):
                out["errors"].append(f"{VALUES} is not an object of its value outputs")
            else:
                for k, t in values.items():
                    if k not in got:
                        out["errors"].append(f"{VALUES} has no {k} ({t})")
                    elif not _typed(t, got[k]):
                        out["errors"].append(f"{k} is {json.dumps(got[k])[:60]}, not a {t}")
                    else:
                        out["values"][k] = got[k]
                out["dropped"] += sorted(set(got) - set(values))
        for k, t in outputs.items():
            if t != "file":
                continue
            hits = [n for n in names if n == k or (n.startswith(k + ".") and "/" not in n)]
            if len(hits) != 1:
                out["errors"].append(f"file output {k}: {'none' if not hits else 'more than one'} of {OUT}/{k}[.ext]")
                continue
            try:
                data = _read_at(dfd, hits[0], MAX_FILE)
                out["files"][k] = (hits[0], data or b"")
            except FormError as e:
                out["errors"].append(str(e))
        declared = {VALUES} if values else set()
        declared |= {f for f, _ in out["files"].values()}
        out["dropped"] += sorted(set(names) - declared)
    finally:
        os.close(dfd)
    if condition and not out["errors"]:
        try:
            out["verdict"] = {"passed": evaluate(condition, out["values"]), "condition": condition}
        except FormError as e:
            out["errors"].append(str(e))
    return out
