"""Exact forms a number could have. Inputs: value (its digits, 15 or more), basis (constants over which a rational relation is looked for, by spaces,
as mpmath writes them: pi**2 log(2) zeta(3)). A form counts only for the digits it explains beyond those its own coefficients hold."""
import ast, json, os, re, sys
from fractions import Fraction

import mpmath as mp

IN, OUT = os.environ.get("IN", "/work/in"), os.environ.get("OUT", "/work/out")
NAMES = {n: getattr(mp, n) for n in "pi e euler catalan apery khinchin glaisher phi log exp sqrt zeta gamma sin cos tan atan asin polylog cbrt root".split()}


def constant(text):
    """A constant from its text: numbers, the names above, + − * / ** and calls of them. Nothing else is evaluated."""
    def go(n):
        if isinstance(n, ast.Expression):
            return go(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return mp.mpf(str(n.value))
        if isinstance(n, ast.Name) and n.id in NAMES:
            return +NAMES[n.id]
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in NAMES and not n.keywords:
            return NAMES[n.func.id](*[int(a) if isinstance(a, ast.Constant) and isinstance(a.value, int) else go(a) for a in n.args]) if n.func.id == "root" else NAMES[n.func.id](*map(go, n.args))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -go(n.operand)
        ops = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b, ast.Pow: lambda a, b: a**b}
        if isinstance(n, ast.BinOp) and type(n.op) in ops:
            return ops[type(n.op)](go(n.left), go(n.right))
        sys.exit(f"not a constant this reads: {text!r}")
    return go(ast.parse(text, mode="eval"))


def main():
    read = lambda f: open(os.path.join(IN, f), encoding="utf-8").read().strip() if os.path.exists(os.path.join(IN, f)) else ""  # noqa: E731
    raw = read("value").replace(" ", "").replace("_", "")
    if not re.fullmatch(r"[+-]?\d*\.?\d+([eE][+-]?\d+)?", raw):
        sys.exit("value is one number in digits")
    digits = len(re.sub(r"[eE].*", "", raw).replace(".", "").lstrip("+-0"))
    mp.mp.dps = digits + 15
    x, basis = mp.mpf(raw), read("basis").split() or ["pi", "pi**2", "log(2)", "sqrt(2)", "sqrt(5)", "zeta(3)", "e", "euler", "catalan"]
    tol = mp.mpf(10) ** (mp.floor(mp.log10(abs(x))) - digits + 2 if x else -digits + 2)
    found = []
    def note(form, value, coeffs, tried):
        held = sum(float(mp.log10(abs(c) + 1)) for c in coeffs)  # digits the integers carry
        off = abs(value - x)
        got = float(min(digits, mp.log10(abs(x) / off))) if off and x else float(digits)
        if off <= tol:
            found.append((got - held - float(mp.log10(tried)), got, held, form, mp.nstr(value, min(digits + 5, 40))))
    def relation(names, terms, form, tried):
        rel = mp.pslq([x, *terms], tol=tol, maxcoeff=10**6, maxsteps=20000)
        if rel and rel[0]:
            value = -sum(c * t for c, t in zip(rel[1:], terms)) / rel[0]
            note(form(rel, names), value, [c for c in rel if c], tried)
    def show(rel, names):
        sign = -1 if rel[0] > 0 else 1
        terms = [(sign * c, n) for c, n in zip(rel[1:], names) if c]
        text = " + ".join(str(c) if n == "1" else n if c == 1 else f"-{n}" if c == -1 else f"{c}·{n}" for c, n in terms).replace("+ -", "− ")
        return text if abs(rel[0]) == 1 else (text if len(terms) == 1 else f"({text})") + f"/{abs(rel[0])}"
    named = [(b, constant(b)) for b in basis]
    relation(["1"], [mp.mpf(1)], show, 1)
    for b, c in named:
        relation([b], [c], show, len(named))
        relation(["1", b], [mp.mpf(1), c], show, len(named))
    if len(named) > 1:
        relation(["1", *[b for b, _c in named]], [mp.mpf(1), *[c for _b, c in named]], show, 1)
    for n in range(2, 7):
        poly = mp.findpoly(x, n, maxcoeff=10**4, tol=tol)
        if poly:
            near = min(mp.polyroots(poly, maxsteps=500, extraprec=200), key=lambda z: abs(z - x))
            note("root of " + " ".join(f"{int(c):+d}x^{n - i}" for i, c in enumerate(poly) if c).replace("x^0", "").replace("x^1", "x"), mp.re(near), [c for c in poly if c], 1)
            break
    if x > 0:
        for b, c in named:
            if c > 0 and c != 1:
                rel = mp.pslq([mp.log(x), mp.log(c), mp.log(2), mp.log(3), mp.log(5)], tol=tol / x, maxcoeff=200, maxsteps=20000)
                if rel and rel[0]:
                    powers = [(n, Fraction(-r, rel[0])) for n, r in zip((b, "2", "3", "5"), rel[1:]) if r]
                    value = mp.exp(-sum(r * mp.log(t) for r, t in zip(rel[1:], (c, 2, 3, 5))) / rel[0])
                    note(" · ".join(f"({n})^({q})" for n, q in powers), value, [r for r in rel if r], len(named))
    best = {}
    for f in sorted(found, reverse=True):
        best.setdefault(f[3], f)
    rows = sorted(best.values(), reverse=True)[:12]
    say = [f"{digits} digits given; relations over {', '.join(basis)}, coefficients up to 10^6; roots of polynomials up to degree 6",
           "\n| form | digits it explains | digits it uses | surplus |", "|---|---|---|---|"]
    say += [f"| {form} | {got:.1f} | {held:.1f} | {gain:.1f} |" for gain, got, held, form, _v in rows] or ["| none | | | |"]
    strong = [r for r in rows if r[0] >= 8]
    say.append(f"\n{len(strong)} with a surplus of 8 digits or more. A smaller surplus is what chance gives. Any form here is a conjecture: check it at twice the digits.")
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, "report.md"), "w", encoding="utf-8").write("\n".join(say) + "\n")
    json.dump({"digits": digits, "forms": len(rows), "strong": len(strong), "best": rows[0][3] if rows else "", "surplus": rows[0][0] if rows else 0.0}, open(os.path.join(OUT, "values.json"), "w"))


main()
