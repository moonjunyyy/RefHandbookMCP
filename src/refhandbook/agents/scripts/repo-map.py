"""A repository at a glance: what it is written in, its rules and build files, where it starts, what changes most, what
changes together, how it is tested. Input: repo (a folder). Without a history the parts that need one are left out."""
import collections, json, os, re, subprocess, sys

IN, OUT = os.environ.get("IN", "/work/in"), os.environ.get("OUT", "/work/out")
ROOT = os.path.join(IN, "repo")
SKIP = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".lake", "target", ".next", ".mypy_cache", "vendor"}
LANG = {e: n for n, es in {"Python": "py pyi", "JavaScript": "js mjs cjs jsx", "TypeScript": "ts tsx mts", "C/C++": "c h cc cpp hpp cxx cu cuh",
        "Rust": "rs", "Go": "go", "Java": "java", "Kotlin": "kt", "Lean": "lean", "Shell": "sh bash zsh", "HTML": "html htm", "CSS": "css scss",
        "SQL": "sql", "LaTeX": "tex", "Markdown": "md", "Ruby": "rb", "Swift": "swift", "Julia": "jl", "R": "r", "Lua": "lua", "Vue": "vue", "Svelte": "svelte"}.items() for e in es.split()}
RULES = re.compile(r"(^|/)(CLAUDE|AGENTS?|CONTRIBUTING|README|ARCHITECTURE|SECURITY)(\.(md|rst|txt|adoc))?$|(^|/)\.cursorrules$")
BUILD = re.compile(r"(^|/)(pyproject\.toml|setup\.(py|cfg)|requirements[\w.-]*\.txt|package\.json|Cargo\.toml|go\.mod|CMakeLists\.txt|Makefile|meson\.build"
                   r"|lakefile\.\w+|lean-toolchain|pom\.xml|build\.gradle(\.kts)?|Dockerfile|docker-compose\.ya?ml|install\.sh)$|(^|/)\.github/workflows/", re.I)
TESTS = re.compile(r"(^|/)(tests?|spec|e2e|__tests__)/|(^|/)test_[^/]*$|[._](test|spec)\.\w+$", re.I)
START = [("Python main", "py", re.compile(r"^if __name__ == ['\"]__main__['\"]", re.M)), ("C main", "c cc cpp cxx", re.compile(r"^\s*int\s+main\s*\(", re.M)),
         ("Rust main", "rs", re.compile(r"^\s*(pub\s+)?(async\s+)?fn\s+main\s*\(", re.M)), ("Go main", "go", re.compile(r"^func\s+main\s*\(", re.M))]


def git(*a):
    try:
        r = subprocess.run(["git", "-c", "safe.directory=*", "-C", ROOT, *a], capture_output=True, text=True, errors="replace")
    except FileNotFoundError:  # a container without git: the files are told, the history is not
        return ""
    return r.stdout if r.returncode == 0 else ""


def files():
    listed = git("ls-files", "-z")
    if listed:
        return [f for f in listed.split("\0") if f and os.path.isfile(os.path.join(ROOT, f))]
    out = []
    for d, dirs, names in os.walk(ROOT):
        dirs[:] = [x for x in dirs if x not in SKIP]
        out += [os.path.relpath(os.path.join(d, n), ROOT) for n in names if not n.startswith("._")]
    return out


def main():
    all_, lines, langs, starts = files(), {}, collections.defaultdict(lambda: [0, 0]), []
    for f in all_:
        ext = f.rsplit(".", 1)[-1].lower() if "." in f else ""
        if ext not in LANG or os.path.getsize(os.path.join(ROOT, f)) > 4 << 20:
            continue
        text = open(os.path.join(ROOT, f), encoding="utf-8", errors="replace").read()
        lines[f] = text.count("\n") + 1
        langs[LANG[ext]][0] += 1
        langs[LANG[ext]][1] += lines[f]
        starts += [f"{f} ({what})" for what, exts, rx in START if ext in exts.split() and not TESTS.search(f) and rx.search(text)]
    for f in all_:
        base = os.path.basename(f)
        try:
            if base == "pyproject.toml":
                import tomllib
                d = tomllib.load(open(os.path.join(ROOT, f), "rb")).get("project", {})
                starts += [f"{f}: command {k} = {v}" for k, v in d.get("scripts", {}).items()]
            elif base == "package.json":
                d = json.load(open(os.path.join(ROOT, f), encoding="utf-8"))
                starts += [f"{f}: npm run {k} = {str(v)[:80]}" for k, v in (d.get("scripts") or {}).items()]
        except (ValueError, OSError):
            starts.append(f"{f}: could not be read")
    log = git("log", "--no-merges", "-n", "2000", "--format=%x01%H%x02%as%x02%an", "--name-only")
    churn, pairs, dates, people = collections.Counter(), collections.Counter(), [], collections.Counter()
    live = set(all_)
    for c in log.split("\x01")[1:]:
        head, *names = c.strip().split("\n")
        _h, day, who = (head.split("\x02") + ["", ""])[:3]
        dates.append(day)
        people[who] += 1
        names = sorted({n for n in names if n in live})
        churn.update(names)
        if len(names) <= 20:  # a commit over everything says nothing of what belongs together
            pairs.update((a, b) for i, a in enumerate(names) for b in names[i + 1:])
    tied = sorted(((n / min(churn[a], churn[b]), n, a, b) for (a, b), n in pairs.items() if n >= 4), reverse=True)
    tests = [f for f in all_ if TESTS.search(f)]
    hot = sorted((f for f in churn if f in lines and lines[f] > 1 and not f.endswith(".md")), key=lambda f: -churn[f] * lines[f])
    tops = collections.Counter(f.split("/")[0] + "/" if "/" in f else "(top level)" for f in all_)
    say = [f"{len(all_)} files, {sum(lines.values())} lines of source and text" + (f", {len(dates)} commits read, {dates[-1]} to {dates[0]}, {len(people)} author name(s)" if dates else ", no history to be read (no commits, or no git in this container)")]
    def part(title, rows, n=20):
        say.append(f"\n## {title}" + ("" if rows else ": none found"))
        say.extend(f"- {r}" for r in rows[:n])
        if len(rows) > n:
            say.append(f"- and {len(rows) - n} more")
    part("Languages (files, lines)", [f"{k}: {a}, {b}" for k, (a, b) in sorted(langs.items(), key=lambda x: -x[1][1])])
    part("Folders at the top (files)", [f"{k} {n}" for k, n in tops.most_common()])
    part("Rules and introductions: read these first", sorted((f for f in all_ if RULES.search(f)), key=lambda f: (f.count("/"), f)))
    part("Build and deploy", sorted((f for f in all_ if BUILD.search(f)), key=lambda f: (f.count("/"), f)))
    part("Where it starts", starts, 40)
    part("Changed most, weighed by length (commits, lines)", [f"{f}: {churn[f]}, {lines[f]}" for f in hot])
    part("Change together (share of the rarer one's commits, commits)", [f"{a} + {b}: {s:.0%}, {n}" for s, n, a, b in tied if s >= 0.5])
    part("Tests", [f"{len(tests)} files" + (f", as {tests[0]}" if tests else "")])
    part("Longest files (lines)", [f"{f}: {n}" for f, n in sorted(lines.items(), key=lambda x: -x[1])], 10)
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, "report.md"), "w", encoding="utf-8").write("\n".join(say) + "\n")
    json.dump({"files": len(all_), "lines": sum(lines.values()), "commits": len(dates), "tests": len(tests)}, open(os.path.join(OUT, "values.json"), "w"))


if __name__ == "__main__":
    if not os.path.isdir(ROOT):
        sys.exit(f"repo is not a folder: {ROOT}")
    main()
