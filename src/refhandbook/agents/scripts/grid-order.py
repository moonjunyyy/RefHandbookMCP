"""What refinement says of a computed value. Input: runs (text: a step size and the value it gave, a line a run; three or more). Out: the
order observed, the value at step 0 (Richardson), the grid convergence index of the finest, and whether the order holds. The order takes three
runs; with those three alone the usual ratio of indices is f1/f2 identically and tests nothing, so the range is judged from a fourth run."""
import json, math, os, sys

IN, OUT = os.environ.get("IN", "/work/in"), os.environ.get("OUT", "/work/out")
SAFETY = 1.25  # the factor for three grids or more (NASA Glenn, Examining Spatial (Grid) Convergence)


def order(h, f):
    """p from three runs, finest first, for any ratios: r21^p · (s · e32/e21 … ) solved by iteration (Celik et al. 2008)"""
    e21, e32 = f[1] - f[0], f[2] - f[1]
    if e21 == 0 or e32 == 0:
        return None
    r21, r32, s = h[1] / h[0], h[2] / h[1], math.copysign(1, e32 / e21)
    p = abs(math.log(abs(e32 / e21))) / math.log(r21) or 1.0
    for _ in range(200):
        try:
            q = math.log((r21**p - s) / (r32**p - s)) if abs(r21 - r32) > 1e-12 else 0.0
            new = abs(math.log(abs(e32 / e21)) + q) / math.log(r21)
        except (ValueError, ZeroDivisionError, OverflowError):
            return None
        if abs(new - p) < 1e-12:
            break
        p = new
    return p if abs(r21 - r32) > 1e-12 else math.log(abs(e32 / e21)) / math.log(r21)


def main():
    runs = sorted(tuple(float(x) for x in ln.replace(",", " ").split()[:2]) for ln in open(os.path.join(IN, "runs"), encoding="utf-8") if ln.strip() and not ln.lstrip().startswith("#"))
    if len(runs) < 3 or len({h for h, _f in runs}) < len(runs) or runs[0][0] <= 0:
        sys.exit("three runs or more, each a step size above 0 used once, then its value")
    say, values = ["| step | value | order from it and the two coarser |", "|---|---|---|"], {}
    ps = [order(*zip(*runs[i:i + 3])) for i in range(len(runs) - 2)]
    for i, (h, f) in enumerate(runs):
        say.append(f"| {h:g} | {f:.12g} | {f'{ps[i]:.4f}' if i < len(ps) and ps[i] is not None else ''} |")
    p, (h1, f1), (h2, f2), (h3, f3) = ps[0], *runs[:3]
    swing = (f2 - f1) * (f3 - f2) < 0
    if p is None or p <= 0:
        say.append("\nThe differences do not shrink with the step: no order, and nothing can be said of step 0.")
        values = {"order": p or 0.0, "at_zero": f1, "band_percent": -1.0, "ratio": 0.0, "asymptotic": False}
    else:
        r21, r32 = h2 / h1, h3 / h2
        zero = f1 + (f1 - f2) / (r21**p - 1)
        g12 = SAFETY * abs((f1 - f2) / (f1 or 1)) / (r21**p - 1) * 100
        g23 = SAFETY * abs((f2 - f3) / (f2 or 1)) / (r32**p - 1) * 100
        ratio = g23 / (r21**p * g12) if g12 else 0.0
        held = len(ps) > 1 and ps[1] is not None and abs(ps[1] - p) < 0.25 * p
        fine = held and not swing
        say += [f"\norder observed {p:.6f}", f"value at step 0 {zero:.12g}", f"band of the finest run ± {g12:.6g} % ({'of its value' if f1 else 'absolute: the value is 0'})",
                f"index of the coarser pair over that of the finer, scaled: {ratio:.6f}",
                "The order holds between the finer and the coarser runs: in the asymptotic range." if fine else "NOT shown to be in the asymptotic range: "
                + ("the value swings about its limit" if swing else "three runs give an order and nothing to test it by; add a fourth" if len(ps) < 2 else "the order still changes with the step; refine further")]
        values = {"order": p, "at_zero": zero, "band_percent": g12, "ratio": ratio, "asymptotic": fine}
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, "report.md"), "w", encoding="utf-8").write("\n".join(say) + "\n")
    json.dump(values, open(os.path.join(OUT, "values.json"), "w"))


main()
