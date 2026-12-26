"""Two or more groups compared by what the data allow without a shape assumed: the difference of means with its bootstrap interval,
its size in spreads, and p by permutation. Inputs: table (csv or tsv with a header), columns ("group value", or "group value pair" when the
same unit was measured in both). More than two groups: each pair, with Holm's correction."""
import csv, itertools, json, os, sys

import numpy as np

IN, OUT = os.environ.get("IN", "/work/in"), os.environ.get("OUT", "/work/out")
DRAWS = 20000  # permutations and resamples: p is resolved to 1/DRAWS
rng = np.random.default_rng(0)


def two(x, y, paired):
    """(difference y − x, low, high, size in spreads, p)"""
    d = float(np.mean(y) - np.mean(x))
    if paired:
        z = y - x
        boot = rng.choice(z, (DRAWS, len(z))).mean(1)
        exact = len(z) <= 14
        signs = np.array(list(itertools.product((1, -1), repeat=len(z)))) if exact else rng.choice((1, -1), (DRAWS, len(z)))
        null, spread = (signs * z).mean(1), np.std(z, ddof=1)
    else:
        exact = False
        boot = rng.choice(y, (DRAWS, len(y))).mean(1) - rng.choice(x, (DRAWS, len(x))).mean(1)
        pool = np.concatenate([x, y])
        idx = np.argsort(rng.random((DRAWS, len(pool))), axis=1)
        null = pool[idx[:, len(x):]].mean(1) - pool[idx[:, :len(x)]].mean(1)
        spread = np.sqrt(((len(x) - 1) * np.var(x, ddof=1) + (len(y) - 1) * np.var(y, ddof=1)) / (len(pool) - 2))
    more = np.sum(np.abs(null) >= abs(d) - 1e-12 * max(1.0, abs(d)))
    p = more / len(null) if exact else (more + 1) / (len(null) + 1)
    low, high = np.quantile(boot, (0.025, 0.975))
    return d, float(low), float(high), float(d / spread) if spread > 0 else float("nan"), float(p)


def main():
    text = open(os.path.join(IN, "table"), encoding="utf-8-sig").read()
    rows = list(csv.DictReader(text.splitlines(), delimiter="\t" if "\t" in text.splitlines()[0] else ","))
    want = open(os.path.join(IN, "columns"), encoding="utf-8").read().split()
    if len(want) not in (2, 3) or any(w not in rows[0] for w in want):
        sys.exit(f"columns names two or three of {list(rows[0])}: group value [pair]")
    g, v, pair = want[0], want[1], want[2] if len(want) == 3 else None
    kept, dropped = [], 0
    for r in rows:
        try:
            kept.append((r[g].strip(), float(r[v]), r[pair].strip() if pair else None))
        except (ValueError, TypeError, AttributeError):
            dropped += 1
    groups = list(dict.fromkeys(k[0] for k in kept))
    if len(groups) < 2:
        sys.exit(f"one group only: {groups}")
    say, out = [f"{len(kept)} rows used, {dropped} without a number left out"], []
    for name in groups:
        x = np.array([k[1] for k in kept if k[0] == name])
        say.append(f"- {name}: n = {len(x)}, mean {x.mean():.6g}, median {np.median(x):.6g}, spread (sd) {x.std(ddof=1) if len(x) > 1 else float('nan'):.6g}")
        if pair is None and len(x) < 3:
            sys.exit(f"{name} has {len(x)} values: too few to compare")
    for a, b in itertools.combinations(groups, 2):
        if pair:
            A, B = ({k[2]: k[1] for k in kept if k[0] == s} for s in (a, b))
            both = sorted(A.keys() & B.keys())
            if len(both) < 3 or len(A) + len(B) != sum(k[0] in (a, b) for k in kept):
                sys.exit(f"{a} and {b}: {len(both)} pairs, or a unit measured twice in one group: average it first")
            out.append((a, b, len(both), *two(np.array([A[i] for i in both]), np.array([B[i] for i in both]), True)))
        else:
            x, y = (np.array([k[1] for k in kept if k[0] == s]) for s in (a, b))
            out.append((a, b, len(x) + len(y), *two(x, y, False)))
    order, holm, run = sorted(range(len(out)), key=lambda i: out[i][7]), {}, 0.0
    for r, i in enumerate(order):
        run = max(run, min(1.0, (len(out) - r) * out[i][7]))
        holm[i] = run
    say += ["\n| difference | value | 95 % interval | in spreads | p | p, Holm |", "|---|---|---|---|---|---|"]
    say += [f"| {b} − {a} | {d:.6g} | {lo:.6g} … {hi:.6g} | {s:.3g} | {p:.4g} | {holm[i]:.4g} |" for i, (a, b, _n, d, lo, hi, s, p) in enumerate(out)]
    say.append(f"\n{'Paired: signs of the differences flipped' if pair else 'Labels shuffled'}, {DRAWS} draws; interval by resampling units. Few units (under about 10 a group) make the interval too narrow.")
    first = out[order[0]]
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, "report.md"), "w", encoding="utf-8").write("\n".join(say) + "\n")
    json.dump({"difference": first[3], "low": first[4], "high": first[5], "p": holm[order[0]], "groups": len(groups), "used": len(kept)}, open(os.path.join(OUT, "values.json"), "w"))


main()
