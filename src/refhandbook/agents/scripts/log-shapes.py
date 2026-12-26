"""A log by the shapes of its lines. Input: log (a text file, or gzip). Numbers, ids, addresses, paths' ends and times are masked; lines that become the
same are one shape: how many, first and last seen, where in the file. The rare ones and those that begin or end within the file come first."""
import collections, gzip, json, os, re, sys

IN, OUT = os.environ.get("IN", "/work/in"), os.environ.get("OUT", "/work/out")
STAMP = re.compile(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d(?:[.,]\d+)?)?(?:Z|[+-]\d\d:?\d\d)?|\b(?:[A-Z][a-z]{2} +\d{1,2} )?\d\d:\d\d:\d\d(?:[.,]\d+)?|\d{1,2}/[A-Z][a-z]{2}/\d{4}:\d\d:\d\d:\d\d(?: [+-]\d{4})?")
MASKS = [(STAMP, "<time>"), (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I), "<id>"), (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b"), "<ip>"),
         (re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b"), "<mail>"), (re.compile(r"\b0x[0-9a-f]+\b|\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,}\b", re.I), "<hex>"),
         (re.compile(r'"[^"]{0,400}"'), '"…"'), (re.compile(r"(?<![A-Za-z])[+-]?\d+(?:[.,]\d+)*"), "<n>")]
BAD = re.compile(r"\b(error|fail(ed|ure)?|fatal|panic|exception|traceback|denied|refused|timed? ?out|critical|segfault|killed|abort\w*|corrupt\w*|unable|cannot)\b|\b5\d\d\b(?= |$)", re.I)


def main():
    path = os.path.join(IN, "log")
    raw = open(path, "rb").read(2)
    lines = (gzip.open if raw == b"\x1f\x8b" else open)(path, "rt", encoding="utf-8", errors="replace")
    shapes, n, times = {}, 0, []
    for n, ln in enumerate(lines, 1):
        ln = ln.rstrip("\n")
        if not ln.strip():
            continue
        t = STAMP.search(ln)
        t = t.group() if t else ""
        times = [times[0] if times else t, t] if t else times
        s = ln
        for rx, to in MASKS:
            s = rx.sub(to, s)
        s = re.sub(r"\s+", " ", s)[:300]
        e = shapes.setdefault(s, [0, n, n, t, t, ln[:300], bool(BAD.search(ln))])
        e[0] += 1
        e[2], e[4] = n, t or e[4]
    if not n:
        sys.exit("the file has no lines")
    rows = [(s, *e) for s, e in shapes.items()]
    rare = [r for r in rows if r[1] <= max(3, n // 100000)]
    begins = [r for r in rows if r[1] > 3 and r[2] > 0.1 * n]
    ends = [r for r in rows if r[1] > 3 and r[3] < 0.9 * n]
    say = [f"{n} lines, {len(rows)} shapes" + (f", {times[0]} to {times[1]}" if times else ", no times seen")]
    def part(title, rs, k=25):
        say.append(f"\n## {title}: {len(rs)}")
        for s, c, a, b, ta, tb, example, bad in rs[:k]:
            say.append(f"- {'(!) ' if bad else ''}{c}× line {a}" + (f" to {b}" if b != a else "") + (f", {ta}" + (f" to {tb}" if tb != ta else "") if ta else "") + f"\n  `{(example if c == 1 else s).replace('`', chr(39))}`")
        if len(rs) > k:
            say.append(f"- and {len(rs) - k} more")
    part("Say that something went wrong", sorted((r for r in rows if r[7]), key=lambda r: r[2]))
    part("Rare", sorted((r for r in rare if not r[7]), key=lambda r: r[2]))
    part("Begin late", sorted(begins, key=lambda r: r[2]))
    part("Stop early", sorted(ends, key=lambda r: r[3]))
    part("Most often", sorted(rows, key=lambda r: -r[1]), 15)
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, "report.md"), "w", encoding="utf-8").write("\n".join(say) + "\n")
    json.dump({"lines": n, "shapes": len(rows), "wrong": sum(r[1] for r in rows if r[7]), "rare": len(rare), "begin_late": len(begins), "stop_early": len(ends)}, open(os.path.join(OUT, "values.json"), "w"))


main()
