"""Forms: what a script may be. A script is a body that fills one form's blanks.

A script was the device's way to grant more than a tool call may do (a policy's commands, its mounts, the
network). Without a shape it became a general executor: any computation, any output, a new named record for
each (2026-12-19: over a hundred scripts, most of them one-off calculations). A form fixes the shape a script
fills, so what it takes, what decides it, and what it leaves are declared before it runs:

    form     the user's (kind form; a version the model writes waits for the user, like a widening grant):
               inputs     the input types a script of it may declare: file, dir, text, dir_rw (a folder it may
                          change: the edit form only)
               outputs    the output types it may declare: number, integer, bool, text (values), file
               condition  required (the pass condition is fixed when the script is registered) or none
               policies   the policies a script of it may run under ("*": any the user granted)
               once       a one-shot: it is not registered under a name; run(body=…) runs it, and what stays
                          is its result on the job (and on the plan that awaits it)
    script   form, inputs, outputs, condition (if the form asks for one), interpreter, policy, body, and:
               inputs     {name: type} or {name: {type, at, from}}: `at` where the run sees it (default
                          /work/in/<name>; a folder may stand where the body has always read it, as /Vault;
                          a dir_rw at /work is the run's /work itself), `from` what it is when the run names
                          none (a path of the workspace, or one under a mount of the script's policy)
               stdout     the file output its standard output is kept as
               counts     {integer output: pattern}: the lines of its standard output that match, counted
               args_from  the text input whose words are its command-line arguments
             A script without a form is a version that widens what is granted: it waits for the user's
             approval (REQUIRED; FORMS_UPGRADE moved the old ones into forms).
    run      the script sees only its declared inputs, writes /work/out/values.json (an object of its value
             outputs) and /work/out/<name> (a file output, any extension), and nothing else stays: its /work is
             the job's own and goes with it (unless a dir_rw input stands there), its standard output is kept
             only as a declared output, its standard error only when it failed. The runner reads the outputs,
             checks them against their types, and judges the condition: the verdict is the server's.

The seeded forms are test (a condition over measured values), compute (a one-shot calculation under the default
policy), inspect (a named reading or calculation, no verdict) and edit (a named change of declared folders).
Nothing here knows a subject."""

from __future__ import annotations

import ast
import json
import math
import os
import posixpath
import re
import stat
from typing import Any

from ..kernel.capabilities import DAY, CapError, Kind, Registry, register

REQUIRED = os.environ.get("RHB_FORMS", "on").strip().lower() not in ("off", "0", "false", "no")
INPUT_TYPES = ("file", "dir", "text", "dir_rw")
VALUE_TYPES = ("number", "integer", "bool", "text")
OUTPUT_TYPES = (*VALUE_TYPES, "file")
SLOT = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
VALUES = "values.json"  # what a script's value outputs are read from, under its out folder
WORK, IN, OUT = "/work", "/work/in", "/work/out"
MAX_CONDITION = 400
MAX_PATTERN = 200
MAX_TEXT_IN = 64 * 1024  # a text input
MAX_TEXT_OUT = 10_000  # a text value
MAX_VALUES = 1 << 20  # values.json
MAX_FILE = 8 << 20  # one file output
STDERR_KEPT = 4096  # of a failed run's standard error
SYSTEM = ("/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32", "/etc", "/opt", "/proc", "/dev", "/tmp",
          "/run", "/job", "/root", "/sys", "/var")  # where no input stands

SEEDS: dict[str, dict[str, Any]] = {
    "test": {"description": "a test: declared inputs in, measured values out, passed or failed by a condition over "
                            "them that is fixed when the script is registered",
             "inputs": ["file", "dir", "text"], "outputs": list(OUTPUT_TYPES), "condition": "required",
             "policies": ["*"], "once": False},
    "compute": {"description": "one calculation: declared inputs in, declared values and files out, run once "
                               "(run(body=…)) under the default policy; it leaves its result and no record",
                "inputs": ["file", "dir", "text"], "outputs": list(OUTPUT_TYPES), "condition": "none",
                "policies": ["default"], "once": True},
    "inspect": {"description": "a named reading or calculation: declared inputs, read-only, in; declared outputs "
                               "out; no verdict (a test once a condition is fixed)",
                "inputs": ["file", "dir", "text"], "outputs": list(OUTPUT_TYPES), "condition": "none",
                "policies": ["*"], "once": False},
    "edit": {"description": "a named change: the folders it may change are declared (dir_rw), with what it reads; "
                            "declared outputs out",
             "inputs": list(INPUT_TYPES), "outputs": list(OUTPUT_TYPES), "condition": "none", "policies": ["*"],
             "once": False},
}
FORM_FIELDS = ("description", "inputs", "outputs", "condition", "policies", "once")
FILLED = ("form", "inputs", "outputs", "condition", "stdout", "counts", "args_from")  # what a script of a form declares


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


def _at(name: str, t: str, at: Any) -> str:
    """Where an input stands in the run. A text is a file under /work/in; a file or a folder may stand where the
    body reads it, never over the system, the run's out folder, or the inputs' folder; a dir_rw may be /work."""
    default = f"{IN}/{name}"
    if at in (None, "", default):
        return default
    if t == "text":
        raise FormError(f"input {name}: a text is read from {default}")
    p = posixpath.normpath(str(at))
    if not p.startswith("/") or p != str(at).rstrip("/") or "//" in str(at):
        raise FormError(f"input {name}: at is an absolute path with no . or .. ({at!r})")
    if p == WORK:
        if t != "dir_rw":
            raise FormError(f"input {name}: only a folder it may change stands at {WORK} (it becomes the run's /work)")
        return p
    under = lambda root: p == root or p.startswith(root + "/")  # noqa: E731
    if p == "/" or any(under(r) for r in SYSTEM) or under(OUT) or under(IN):
        raise FormError(f"input {name}: {p} is the system's, or the run's in or out folder")
    return p


def inputs_of(spec: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """A script's declared inputs, each as {type, at, from?}."""
    out = {}
    for k, v in (spec.get("inputs") or {}).items():
        d = dict(v) if isinstance(v, dict) else {"type": v}
        out[k] = d
    return out


def fill(reg: Registry, spec: dict[str, Any], *, named: bool = True) -> dict[str, Any]:
    """A script's spec checked against its form: its inputs, outputs, condition and policy. `named`: it is being
    registered under a name (a once-form is not)."""
    f = form(reg, spec["form"])
    if f["once"] and named:
        raise FormError(f"a {spec['form']} script is run once and not kept under a name: run(name='{spec['form']}', "
                        "body=…, inputs=…, outputs=…)")
    if not f["once"] and not named:
        raise FormError(f"form {spec['form']} is not a one-shot: register a script of it (cap kind script)")
    raw = spec.get("inputs") or {}
    if not isinstance(raw, dict):
        raise FormError("inputs is {name: type} or {name: {type, at, from}}")
    ins: dict[str, dict[str, Any]] = {}
    for k, v in inputs_of(spec).items():
        if not SLOT.match(str(k)):
            raise FormError(f"inputs name {k!r}: a lowercase letter, then letters, digits or _ (up to 32)")
        if set(v) - {"type", "at", "from"}:
            raise FormError(f"input {k}: an input is {{type, at, from}}")
        if v.get("type") not in f["inputs"]:
            raise FormError(f"inputs {k}: {v.get('type')!r} is not a type this form takes ({', '.join(f['inputs'])})")
        d = {"type": v["type"], "at": _at(k, v["type"], v.get("at"))}
        if v.get("from") is not None:
            if not isinstance(v["from"], str) or len(v["from"].encode()) > MAX_TEXT_IN:
                raise FormError(f"input {k}: from is a path or a text of at most {MAX_TEXT_IN} bytes")
            d["from"] = v["from"]
        ins[k] = d
    ats = [d["at"] for d in ins.values()]
    if len(set(ats)) != len(ats):
        raise FormError("two inputs stand at the same place")
    spec["inputs"] = ins
    outs = spec.get("outputs") or {}
    if not isinstance(outs, dict):
        raise FormError("outputs is {name: type}")
    for k, t in outs.items():
        if not SLOT.match(str(k)):
            raise FormError(f"outputs name {k!r}: a lowercase letter, then letters, digits or _ (up to 32)")
        if t not in f["outputs"]:
            raise FormError(f"outputs {k}: {t!r} is not a type this form takes ({', '.join(f['outputs'])})")
    spec["outputs"] = dict(outs)
    if not outs:
        raise FormError("a script of a form declares what it leaves: outputs {name: type}")
    if set(ins) & set(outs):
        raise FormError("an input and an output share a name")
    _adapters(spec, ins, outs)
    cond = str(spec.get("condition") or "").strip()
    if f["condition"] == "required":
        values = {k for k, t in outs.items() if t in VALUE_TYPES}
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


def _adapters(spec: dict[str, Any], ins: dict[str, dict[str, Any]], outs: dict[str, str]) -> None:
    """stdout, counts and args_from: what of a run's standard streams and arguments the script declares."""
    so = spec.get("stdout")
    if so is not None and outs.get(so) != "file":
        raise FormError(f"stdout names a file output, not {so!r}")
    counts = spec.get("counts") or {}
    if not isinstance(counts, dict):
        raise FormError("counts is {integer output: pattern}")
    for k, pat in counts.items():
        if outs.get(k) != "integer":
            raise FormError(f"counts {k}: an integer output is counted, not {outs.get(k)!r}")
        if not isinstance(pat, str) or not pat or len(pat) > MAX_PATTERN:
            raise FormError(f"counts {k}: a pattern of at most {MAX_PATTERN} characters")
        try:
            re.compile(pat)
        except re.error as e:
            raise FormError(f"counts {k}: {e}") from None
    if counts:
        spec["counts"] = dict(counts)
    else:
        spec.pop("counts", None)
    af = spec.get("args_from")
    if af is not None and ins.get(af, {}).get("type") != "text":
        raise FormError(f"args_from names a text input, not {af!r}")
    if any(d["at"] == WORK for d in ins.values()):
        derived = set(counts) | ({so} if so else set())
        if set(outs) - derived:
            raise FormError(f"a script whose /work is a folder of yours leaves only what its standard output gives "
                            f"(stdout, counts), not {', '.join(sorted(set(outs) - derived))}")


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


def collect(work: str | None, outputs: dict[str, str], condition: str | None, *, stdout: bytes = b"",
            stdout_to: str | None = None, counts: dict[str, str] | None = None) -> dict[str, Any]:
    """What a run left: {values, files {name: (file name, bytes)}, verdict (passed, condition) or None, errors [what
    does not fit], dropped [what was not declared]}. The out folder <work>/out is read with no link followed; work
    None: the run's /work was a folder of the user's, and only its standard output is read."""
    out: dict[str, Any] = {"values": {}, "files": {}, "verdict": None, "errors": [], "dropped": []}
    counts = counts or {}
    if stdout_to:
        out["files"][stdout_to] = ("stdout.txt", stdout[-MAX_FILE:])
    if counts:
        lines = stdout.decode(errors="replace").splitlines()
        for k, pat in counts.items():
            rx = re.compile(pat)
            out["values"][k] = sum(1 for line in lines if rx.search(line))
    rest = {k: t for k, t in outputs.items() if k not in counts and k != stdout_to}
    if rest and work is None:
        out["errors"].append(f"no out folder to read {', '.join(rest)} from")
    elif rest:
        _read_out(work, rest, out)
    if condition and not out["errors"]:
        try:
            out["verdict"] = {"passed": evaluate(condition, out["values"]), "condition": condition}
        except FormError as e:
            out["errors"].append(str(e))
    return out


def _read_out(work: str, outputs: dict[str, str], out: dict[str, Any]) -> None:
    try:
        wfd = os.open(work, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            dfd = os.open("out", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=wfd)
        finally:
            os.close(wfd)
    except OSError:
        out["errors"].append(f"it left no out folder ({OUT})")
        return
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
        files = {k for k, t in outputs.items() if t == "file"}
        for k in files:
            hits = [n for n in names if n == k or n.startswith(k + ".")]
            if len(hits) != 1:
                out["errors"].append(f"file output {k}: {'none' if not hits else 'more than one'} of {OUT}/{k}[.ext]")
                continue
            try:
                out["files"][k] = (hits[0], _read_at(dfd, hits[0], MAX_FILE) or b"")
            except FormError as e:
                out["errors"].append(str(e))
        declared = ({VALUES} if values else set()) | {f for k, (f, _) in out["files"].items() if k in files}
        out["dropped"] += sorted(set(names) - declared)
    finally:
        os.close(dfd)


# ── the scripts made before forms: moved into one, once per store ───────

FORMS_UPGRADE = "forms:upgrade"  # k_meta: when the store's formless scripts were moved into forms
DATA_PATH = re.compile(r"(?<![\w.$/-])/(?:Vault|Workspace|work|data|mnt|home|srv)(?=[/\s'\"`;:,)\]}]|$)")
ARGV = re.compile(r"sys\.argv|argparse|\$[1-9@*#]|\$\{[1-9@*#]")
VERDICT = {"passed": r"\bPASS\b", "failed": r"\bFAIL\b"}  # the marks a calculation printed per criterion


def _slot(target: str) -> str:
    s = re.sub(r"[^a-z0-9_]+", "_", target.lower()).strip("_") or "root"
    return s if s[0].isalpha() else f"m_{s}"[:32]


def legacy_filling(spec: dict[str, Any], body: str, mounts: list[dict[str, Any]]) -> dict[str, Any]:
    """The form a script made before forms is moved into, by what its body shows, its body unchanged:

      reads nothing of the user's and takes no arguments: a calculation. Printing PASS and FAIL marks, a test
        (passed and failed counted from its output, condition failed == 0 and passed > 0); otherwise inspect.
        Either way its output is kept as the file output log.
      anything else (a path of the user's in its body, or arguments): edit, with what it could reach before,
        declared — the workspace as its /work and each mount of its policy where it stood (changeable where the
        mount is) — its arguments as the text input args, and its output as log. Its reach is the old one, now
        written down: narrowing it is the owner's next step."""
    new = {k: v for k, v in spec.items() if k not in ("test", *FILLED)}
    out: dict[str, Any] = {"log": "file"}
    if not DATA_PATH.search(body) and not ARGV.search(body):
        if all(re.search(p, body) for p in VERDICT.values()):
            return {**new, "form": "test", "outputs": {**out, "passed": "integer", "failed": "integer"},
                    "stdout": "log", "counts": dict(VERDICT), "condition": "failed == 0 and passed > 0"}
        return {**new, "form": "inspect", "outputs": out, "stdout": "log"}
    ins: dict[str, Any] = {"work": {"type": "dir_rw", "at": WORK, "from": WORK}}
    for m in mounts:
        name = _slot(m["target"])
        while name in ins:
            name = f"{name}_"[:32]
        ins[name] = {"type": "dir_rw" if m.get("rw") else "dir", "at": m["target"], "from": m["target"]}
    filled: dict[str, Any] = {**new, "form": "edit", "inputs": ins, "outputs": out, "stdout": "log"}
    if ARGV.search(body):
        ins["args"] = {"type": "text", "from": ""}
        filled["args_from"] = "args"
    return filled


def upgrade(reg: Registry, policy_mounts: Any, now: float) -> list[str]:
    """Move every formless script the model owns into a form (legacy_filling), once per store: a new version by the
    kernel, the body unchanged. Lines for the log and for the item that tells a later session what moved."""
    g = reg.g
    if g.db.execute("SELECT 1 FROM k_meta WHERE key = ?", (FORMS_UPGRADE,)).fetchone():
        return []
    moved: dict[str, list[str]] = {}
    failed = []
    for rec in reg.list("script", states=("active", "deprecated")):
        if rec["author"] != "model" or not rec["attrs"].get("version"):
            continue
        name = rec["attrs"]["name"]
        ver = reg.version(rec)
        if ver["spec"].get("form"):
            continue
        try:
            new = legacy_filling(ver["spec"], ver["body"] or "", policy_mounts(ver["spec"].get("policy")))
            reg.update("script", name, spec=new, actor="kernel", replace=True,
                       note=f"moved into the {new['form']} form (forms upgrade)")
            moved.setdefault(new["form"], []).append(name)
        except CapError as e:
            failed.append(f"{name}: {e}")
    with g.tx():  # a bare write would leave Python's implicit transaction open, and the store locked
        g.db.execute("INSERT INTO k_meta VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                     (FORMS_UPGRADE, repr(now)))
    lines = [f"{form_}: {len(names)} — {', '.join(sorted(names))}" for form_, names in sorted(moved.items())]
    lines += [f"not moved: {x}" for x in failed]
    g.log("kernel", "forms upgrade: " + "; ".join(lines)[:4000], FORMS_UPGRADE)
    return lines
