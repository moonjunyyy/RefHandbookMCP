"""The groups without units that quantities can form (Buckingham's π theorem), in exact arithmetic. Input: quantities (text: a line each,
`name: M L^-1 T^-2`; a quantity without a unit: `name: 1`). Dimensions may have any names."""
import json, math, os, re, sys
from fractions import Fraction as F

IN, OUT = os.environ.get("IN", "/work/in"), os.environ.get("OUT", "/work/out")


def reduce(rows):
    """Reduced row echelon form, and its pivot columns."""
    rows, piv, r = [r[:] for r in rows], [], 0
    for c in range(len(rows[0]) if rows else 0):
        k = next((i for i in range(r, len(rows)) if rows[i][c]), None)
        if k is None:
            continue
        rows[r], rows[k] = rows[k], rows[r]
        rows[r] = [x / rows[r][c] for x in rows[r]]
        for i in range(len(rows)):
            if i != r and rows[i][c]:
                rows[i] = [x - rows[i][c] * y for x, y in zip(rows[i], rows[r])]
        piv.append(c)
        r += 1
    return rows, piv


def main():
    names, units = [], []
    for ln in open(os.path.join(IN, "quantities"), encoding="utf-8"):
        ln = ln.split("#")[0].strip()
        if not ln:
            continue
        m = re.match(r"^([^:]+):\s*(.+)$", ln)
        if not m:
            sys.exit(f"a line is `name: M L^-1 T^-2`: {ln!r}")
        u = {}
        for part in re.split(r"[\s*·]+", m.group(2).strip()):
            q = re.fullmatch(r"([^\W\d]\w*)(?:\^\(?([+-]?\d+(?:/\d+)?)\)?)?", part)
            if part == "1":
                continue
            if not q:
                sys.exit(f"not a dimension with a power: {part!r} in {ln!r}")
            u[q.group(1)] = u.get(q.group(1), F(0)) + F(q.group(2) or 1)
        names.append(m.group(1).strip())
        units.append(u)
    if len(names) < 2 or len(set(names)) < len(names):
        sys.exit("two quantities or more, each named once")
    dims = sorted({d for u in units for d in u})
    red, piv = reduce([[u.get(d, F(0)) for u in units] for d in dims]) if dims else ([], [])
    groups = []
    for free in (c for c in range(len(names)) if c not in piv):
        v = [F(0)] * len(names)
        v[free] = F(1)
        for r, c in enumerate(piv):
            v[c] = -red[r][free]
        k = math.lcm(*[x.denominator for x in v])
        groups.append([int(x * k) for x in v])
    for g in groups:  # the check the result rests on: every dimension cancels
        assert all(sum(e * u.get(d, 0) for e, u in zip(g, units)) == 0 for d in dims)
    lone = [n for i, n in enumerate(names) if not any(g[i] for g in groups)]
    write = lambda g: " · ".join(n if e == 1 else f"{n}^{e}" for n, e in zip(names, g) if e)  # noqa: E731
    say = [f"{len(names)} quantities, {len(dims)} dimensions ({', '.join(dims)}), of rank {len(piv)}: {len(groups)} independent group(s)", ""]
    say += [f"- π{i} = {write(g)}" for i, g in enumerate(groups, 1)] or ["No group: these quantities alone cannot hold a law; one is missing."]
    if lone:
        say.append(f"\nIn no group: {', '.join(lone)}. It does not matter to the problem, or a quantity that carries its dimension is missing.")
    say.append("\nAny product of powers of these is as good: choose the ones with a meaning.")
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, "report.md"), "w", encoding="utf-8").write("\n".join(say) + "\n")
    json.dump({"groups": len(groups), "rank": len(piv), "alone": len(lone), "first": write(groups[0]) if groups else ""}, open(os.path.join(OUT, "values.json"), "w"))


main()
