"""A table looked over before it is used. Input: table (csv, tsv, json lines or xlsx: its first sheet). Out: a report, the counts,
and the table as csv. Nothing is repaired: what is odd is named with where it stands."""
import csv, io, json, math, os, re, statistics as st, sys, zipfile
from xml.etree import ElementTree as ET

IN, OUT = os.environ.get("IN", "/work/in"), os.environ.get("OUT", "/work/out")
NONE = {"", "na", "n/a", "nan", "null", "none", "-", "--", "?", "."}
DATE = re.compile(r"^\d{4}[-/.]\d{1,2}[-/.]\d{1,2}([ T]\d{1,2}:\d{2}(:\d{2})?.*)?$")
NUM = re.compile(r"^[+-]?(\d{1,3}(,\d{3})+|\d+)?(\.\d+)?([eE][+-]?\d+)?$")
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def xlsx(raw):
    z = zipfile.ZipFile(io.BytesIO(raw))
    text = lambda e: "".join(t.text or "" for t in e.iter(f"{{{NS['m']}}}t"))  # noqa: E731
    shared = [text(s) for s in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS)] if "xl/sharedStrings.xml" in z.namelist() else []
    sheet = sorted((n for n in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)), key=lambda n: int(re.findall(r"\d+", n)[-1]))[0]
    rows = []
    for r in ET.fromstring(z.read(sheet)).iter(f"{{{NS['m']}}}row"):
        row = {}
        for c in r.findall("m:c", NS):
            col = 0
            for ch in re.match(r"[A-Z]+", c.get("r", "A")).group():
                col = col * 26 + ord(ch) - 64
            v = c.find("m:v", NS)
            row[col - 1] = shared[int(v.text)] if c.get("t") == "s" else text(c) if c.get("t") == "inlineStr" else (v.text or "") if v is not None else ""
        rows.append([row.get(i, "") for i in range(max(row, default=-1) + 1)])
    return rows


def read(path):
    raw = open(path, "rb").read()
    if raw[:2] == b"PK":
        return xlsx(raw), "xlsx, first sheet"
    for enc in ("utf-8-sig", "cp949", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text.lstrip()[:1] == "{":
        recs = [json.loads(x) for x in text.splitlines() if x.strip()]
        keys = list(dict.fromkeys(k for r in recs for k in r))
        return [keys] + [["" if r.get(k) is None else str(r[k]) for k in keys] for r in recs], f"json lines, {enc}"
    head = text[:20000].splitlines()[:20]
    sep = max(",\t;|", key=lambda s: (min((x.count(s) for x in head if x.strip()), default=0), sum(x.count(s) for x in head)))
    return list(csv.reader(io.StringIO(text), delimiter=sep)), f"separated by {sep!r}, {enc}"


def number(s):
    s = s.strip()
    if not s or not NUM.match(s) or not re.search(r"\d", s):
        return None
    v = float(s.replace(",", ""))
    return v if math.isfinite(v) else None


def main():
    rows, how = read(os.path.join(IN, "table"))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if len(rows) < 2:
        sys.exit("no rows under a header line")
    head = [h.strip() or f"(column {i + 1})" for i, h in enumerate(rows[0])]
    width, body = len(head), rows[1:]
    ragged = [i + 2 for i, r in enumerate(body) if len(r) != width]
    body = [(r + [""] * width)[:width] for r in body]
    seen, repeated = {}, []
    for i, r in enumerate(body):
        k = tuple(r)
        if k in seen:
            repeated.append((i + 2, seen[k]))
        else:
            seen[k] = i + 2
    say = [f"{len(body)} rows, {width} columns ({how})"]
    say.append(f"lines with another number of cells: {len(ragged)}" + (f" (line {', '.join(map(str, ragged[:5]))}…)" if ragged else ""))
    say.append(f"rows that repeat an earlier one: {len(repeated)}" + (f" (line {repeated[0][0]} = line {repeated[0][1]})" if repeated else ""))
    if len(set(head)) < width:
        say.append("column names that repeat: " + ", ".join(sorted({h for h in head if head.count(h) > 1})))
    say.append("\n| column | is | missing | distinct | from … to | middle (half within) | to look at |\n|---|---|---|---|---|---|---|")
    missing = far_all = constant = 0
    cols = {}
    for j, h in enumerate(head):
        cells = [r[j].strip() for r in body]
        full = [(i, c) for i, c in enumerate(cells) if c.lower() not in NONE]
        gone = len(cells) - len(full)
        missing += gone
        distinct = len({c for _i, c in full})
        nums = [(i, v) for i, c in full if (v := number(c)) is not None]
        look, span, mid = [], "", ""
        if gone and gone < len(cells):
            words = sorted({c for c in cells if c and c.lower() in NONE})
            look += [f"missing also written {', '.join(words)}"] if words else []
        if not full:
            kind = "empty"
        elif len(nums) == len(full) or len(nums) >= 0.9 * len(full) > 0:
            kind = "number"
            vals = sorted(v for _i, v in nums)
            span = f"{vals[0]:g} … {vals[-1]:g}"
            q1, q2, q3 = st.quantiles(vals, n=4) if len(vals) > 1 else (vals[0],) * 3
            mid = f"{q2:g} ({q1:g} … {q3:g})"
            fence = 3 * (q3 - q1)
            far = [(i, v) for i, v in nums if fence and (v < q1 - fence or v > q3 + fence)]
            far_all += len(far)
            if far:
                look.append(f"{len(far)} far out, as line {far[0][0] + 2}: {far[0][1]:g}")
            odd = [(i, c) for i, c in full if number(c) is None]
            if odd:
                look.append(f"{len(odd)} not numbers, as line {odd[0][0] + 2}: {odd[0][1][:20]!r}")
            top = max(set(vals), key=vals.count)
            if len(vals) > 20 and distinct > 10 and vals.count(top) > 0.2 * len(vals):
                look.append(f"{top:g} is {vals.count(top)} times there: a filler?")
            cols[h] = dict(nums)
        elif sum(bool(DATE.match(c)) for _i, c in full) >= 0.9 * len(full):
            kind, s = "date", sorted(c for _i, c in full)
            span = f"{s[0]} … {s[-1]}"
        else:
            kind = "text"
            low = {}
            for _i, c in full:
                low.setdefault(re.sub(r"\s+", " ", c).casefold(), set()).add(c)
            same = [v for v in low.values() if len(v) > 1]
            if same:
                look.append("the same but for case or spaces: " + " / ".join(sorted(same[0])[:3]))
            if distinct <= 8:
                span = ", ".join(sorted({c[:20] for _i, c in full}))
        if full and distinct == 1:
            constant += 1
            look.append("one value only")
        if full and distinct == len(cells) and kind != "date":
            look.append("each value once: could name the row")
        say.append(f"| {h} | {kind} | {gone} ({gone / len(cells):.0%}) | {distinct} | {span} | {mid} | {'; '.join(look)} |".replace("\n", " "))
    twins = []
    names = list(cols)
    for a in range(len(names)):
        for b in range(a + 1, len(names)):
            both = cols[names[a]].keys() & cols[names[b]].keys()
            x, y = [cols[names[a]][i] for i in both], [cols[names[b]][i] for i in both]
            if len(both) >= 10 and len(set(x)) > 2 and len(set(y)) > 2 and abs(r := st.correlation(x, y)) > 0.98:
                twins.append(f"{names[a]} and {names[b]} (correlation {r:.4f})")
    say.append("\nColumns that say nearly the same: " + ("; ".join(twins) or "none"))
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, "report.md"), "w", encoding="utf-8").write("\n".join(say) + "\n")
    with open(os.path.join(OUT, "sheet.csv"), "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows([head, *body])
    json.dump({"rows": len(body), "columns": width, "missing": missing, "repeated": len(repeated), "ragged": len(ragged), "far": far_all,
               "constant": constant, "twins": len(twins)}, open(os.path.join(OUT, "values.json"), "w"))


main()
