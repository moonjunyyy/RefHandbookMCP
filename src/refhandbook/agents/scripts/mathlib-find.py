"""Declarations of the container's Mathlib by the words in their name or statement. Input: words (all must be there; a word with a capital or a
symbol is matched as it is)."""
import glob, json, os, re, sys

IN, OUT = os.environ.get("IN", "/work/in"), os.environ.get("OUT", "/work/out")
DECL = re.compile(r"^(?:@\[[^\]]*\]\s*)*(?:(?:protected|private|noncomputable|nonrec|scoped|public|meta)\s+)*(theorem|lemma|def|abbrev|structure|class|inductive|instance)\s+([^\s:({\[⦃]+)", re.M)
SPACE = re.compile(r"^(namespace|section|end)\b[ \t]*([^\s]*)", re.M)
SHOWN = 60


def roots():
    at = sorted(glob.glob("/opt/*/project/.lake/packages/mathlib") + glob.glob("/opt/*/.lake/packages/mathlib"))
    return [p for p in at if os.path.isdir(os.path.join(p, "Mathlib"))]


def main():
    words = open(os.path.join(IN, "words"), encoding="utf-8").read().split()
    where = roots()
    if not words:
        sys.exit("words: at least one")
    if not where:
        sys.exit("this container has no Mathlib: the unit lean-mathlib is to be added to it")
    fold = [w if w != w.lower() or not w.isascii() else w.lower() for w in words]
    hit = lambda w, s: (w in s) if w != w.lower() or not w.isascii() else (w in s.lower())  # noqa: E731
    rows, total = [], 0
    for root in where[:1]:
        for path in glob.iglob(os.path.join(root, "Mathlib", "**", "*.lean"), recursive=True):
            text = open(path, encoding="utf-8", errors="replace").read()
            if not all(hit(w, text) for w in fold):
                continue
            marks = [(m.start(), m.group(1), m.group(2)) for m in SPACE.finditer(text)]
            spaces, k = [], 0
            for m in DECL.finditer(text):
                while k < len(marks) and marks[k][0] < m.start():
                    _at, what, name = marks[k]
                    if what == "end":
                        if spaces:
                            spaces.pop()
                    else:
                        spaces.append(name if what == "namespace" else "")
                    k += 1
                end = text.find("\n\n", m.start())
                said = text[m.start():end if end > 0 else len(text)]
                stated = re.split(r":=|\bwhere\b|\n\s*\|", said, maxsplit=1)[0]
                name = m.group(2).removeprefix("_root_.") if m.group(2).startswith("_root_.") else ".".join([s for s in spaces if s] + [m.group(2)])
                parts = {p for seg in re.split(r"[._]", name) for p in (seg, seg.lower())}
                in_name = sum(2 if w in parts else hit(w, name) for w in fold)  # a word of the name before a piece of one
                if all(hit(w, name + " " + stated) for w in fold):
                    total += 1
                    rows.append((-in_name, len(name), name, re.sub(r"\s+", " ", stated)[:240], f"{os.path.relpath(path, root)}:{text.count(chr(10), 0, m.start()) + 1}"))
    rows.sort()
    tool = os.path.join(where[0], "lean-toolchain")
    say = [f"{total} declarations hold {' and '.join(words)} ({where[0]}, {open(tool).read().strip() if os.path.exists(tool) else 'version not said'})", ""]
    say += [f"- **{n}** ({at})\n  `{s}`" for _i, _l, n, s, at in rows[:SHOWN]] + ([f"- and {total - SHOWN} more: add a word"] if total > SHOWN else [])
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, "report.md"), "w", encoding="utf-8").write("\n".join(say) + "\n")
    json.dump({"found": total, "first": rows[0][2] if rows else ""}, open(os.path.join(OUT, "values.json"), "w"))


main()
