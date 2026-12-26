"""What of the checkable went missing or came in between two versions of a text (an edit, a translation, a summary). Inputs: before, after (text files).
Compared as counts: numbers, addresses, code, formulas, headings' and list items' number. Words are not compared: that is reading."""
import collections, json, os, re

IN, OUT = os.environ.get("IN", "/work/in"), os.environ.get("OUT", "/work/out")
SPELLED = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
COUNTED = {w: n for n, ws in enumerate(("한 하나", "두 둘", "세 셋", "네 넷", "다섯", "여섯", "일곱", "여덟", "아홉", "열"), 1) for w in ws.split()}  # i18n: data
MONTH = {m: i + 1 for i, m in enumerate("january february march april may june july august september october november december".split())}


def facts(text):
    out, rest = {}, text
    def take(name, rx, clean=lambda s: s, flags=0):
        nonlocal rest
        out[name] = collections.Counter(clean(m.group()) for m in re.finditer(rx, rest, flags))
        rest = re.sub(rx, " ", rest, flags=flags)
    squeeze = lambda s: re.sub(r"\s+", "", s)  # noqa: E731
    take("code", r"```.*?```|`[^`\n]+`", lambda s: re.sub(r"^```\w*\n?|```$|`", "", s).strip(), re.S)
    take("formulas", r"\$\$.*?\$\$|\$[^$\n]+\$|\\\[.*?\\\]|\\\(.*?\\\)", squeeze, re.S)
    take("addresses", r"https?://[^\s)>\]\"']+|\b[\w.+-]+@[\w-]+\.[\w.]+", lambda s: s.rstrip(".,;"))
    out["headings"] = collections.Counter({"headings": len(re.findall(r"^#{1,6} ", rest, re.M))})
    out["list items"] = collections.Counter({"items": len(re.findall(r"^\s*(?:[-*•]|\d+[.)]) ", rest, re.M))})
    rest = re.sub(r"^\s*\d+[.)] ", " ", rest, flags=re.M)
    nums = collections.Counter()
    for m in re.finditer(r"(?<![\w.])[+-−]?\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?", rest):
        s = m.group().replace(",", "").lstrip("+-−")
        nums[f"{float(s):.12g}"] += 1
    out["numbers"] = nums
    return out, rest


def main():
    (a, ra), (b, rb) = (facts(open(os.path.join(IN, f), encoding="utf-8").read()) for f in ("before", "after"))
    low = lambda s: collections.Counter(re.findall(r"[a-z]+|[가-힣]+", s.lower()))  # noqa: E731  i18n: data
    spelled = {str(k): tuple(sum(low(r)[w] for w, n in (*SPELLED.items(), *COUNTED.items()) if n == k) for r in (ra, rb)) for k in range(1, 13)}
    months = {str(i): (low(ra)[m], low(rb)[m]) for m, i in MONTH.items()}
    say, gone_n, new_n = [], 0, 0
    for kind in ("numbers", "formulas", "code", "addresses", "headings", "list items"):
        gone, new = a[kind] - b[kind], b[kind] - a[kind]
        soft = lambda k: kind == "numbers" and any(x[k][0] != x[k][1] for x in (spelled, months) if k in x)  # noqa: E731
        gone_n += sum(v for k, v in gone.items() if not soft(k))
        new_n += sum(v for k, v in new.items() if not soft(k))
        say.append(f"\n## {kind}: {sum(a[kind].values())} before, {sum(b[kind].values())} after")
        for title, c in (("went missing", gone), ("came in", new)):
            if c:
                say.append(f"- {title}: " + ", ".join(f"{k[:80]}" + (f" ×{v}" if v > 1 else "") + (" (written as a word on the other side?)" if soft(k) else "") for k, v in c.most_common(40)))
    say.insert(0, f"{gone_n} went missing, {new_n} came in (as counts)")
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, "report.md"), "w", encoding="utf-8").write("\n".join(say) + "\n")
    json.dump({"missing": gone_n, "added": new_n, "same": gone_n == new_n == 0}, open(os.path.join(OUT, "values.json"), "w"))


main()
