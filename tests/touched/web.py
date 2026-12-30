"""The screens' suites: the scripts of web/e2e and apps/*/e2e that no other asks for, over what is built (docs/tests.md).

What a script says of itself, in its first lines:
    // touched: by page               it takes the pages one at a time (ONLY, pages.js): each page is a suite, and what is left is one
    // touched: SCHEME light dark     it is a suite for each value of the variable
    // touched: rests on GLOB …       what it tries is not what it reads: due when one of these is not as it was"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

from tree import Suite, Tree, short

ASKS = re.compile(r"""require\(['"](\.[^'"]+)['"]\)|from ['"](\.[^'"]+)['"]""")


# what a page of the sign-in draws anew each time: its tokens, what a form hands back, the time
DRAWN = re.compile(r"""(?<= value=")[^"]*(?=")|[\w-]{24,}|(?:\d{4}\. )?\d{1,2}\. \d{1,2}\. \d\d:\d\d""")


def scripts(root: Path) -> list[Path]:
    """Those that are run by themselves: nothing asks for them, and they are no app's word to the mock site (site.js)."""
    every = [p for at in (root / "web/e2e", *sorted((root / "apps").glob("*/e2e"))) for p in sorted(at.glob("*.*js")) if p.name != "site.js"]
    asked = set()
    for p in every + sorted((root / "apps").glob("*/e2e/site.js")):
        for m in ASKS.finditer(p.read_text()):
            at = (p.parent / (m[1] or m[2])).resolve()
            asked |= {at, at.with_suffix(".js")}
    return [p for p in every if p.resolve() not in asked]


def environment(root: Path) -> dict[str, str]:
    """Where the browser is, and what the mock site serves (web/e2e/run.sh may have said otherwise)."""
    e2e, beside = root / "web/e2e", root.parent / "equation-sandbox/dist"
    env = {"PLAYWRIGHT_BROWSERS_PATH": "/opt/browser/browsers", "PLAYWRIGHT_HOST_PLATFORM_OVERRIDE": "ubuntu24.04-x64", "NODE_PATH": "/opt/browser/node_modules",
           "STATIC_ROOT": str(root / "src/portal/static"), "DIST_ROOT": str(root / "web/dist"), "WORDGEN_ROOT": str(root / "apps/WordGenerator/dist"), "EQ_ROOT": str(beside)}
    env = {k: os.environ.get(k) or v for k, v in env.items()}
    if not beside.parent.exists():  # declared by the site's file, and what the suites open first
        sys.exit(f"{beside.parent} is not there: ln -s <the equations' repository> {beside.parent}")
    env["TOUCHED_ALSO"] = os.pathsep.join(x for x in (env["WORDGEN_ROOT"], env["EQ_ROOT"]) if not x.startswith(f"{root}/"))
    (e2e / "out").mkdir(exist_ok=True)
    python = os.environ | {"PYTHONPATH": os.pathsep.join([str(root / "src"), *filter(None, [os.environ.get("PYTHONPATH")])])}
    env["SITE_JSON"] = os.environ.get("SITE_JSON") or subprocess.run([sys.executable, "site-json.py"], cwd=e2e, env=python, check=True, capture_output=True, text=True).stdout.strip()
    subprocess.run([sys.executable, "fluid-pages.py"], cwd=e2e, env=python, check=True, stdout=subprocess.DEVNULL)  # the sign-in's pages, as the server draws them
    return env


def stale(root: Path) -> list[str]:
    """What is built of sources that are not there any more: an app, the site's own pages."""
    def newest(paths: Iterator[Path]) -> float:
        return max((p.stat().st_mtime for p in paths if p.is_file()), default=0)

    said = []
    for at in [root / "web", *(p.parent for p in sorted((root / "apps").glob("*/package.json")))]:
        built, own = newest((at / "dist").rglob("*")), [at / x for x in ("src", "shared", "frame", "index.html") if (at / x).exists()]
        if built and built < newest(q for p in own for q in (p.rglob("*") if p.is_dir() else [p])):
            said.append(str(at.relative_to(root)))
        elif not built and own:
            said.append(f"{at.relative_to(root)} (not built)")
    return said


def suites(root: Path, tree: Tree) -> tuple[list[Suite], dict[str, str]]:
    if old := stale(root):
        sys.exit(f"built before its sources changed: {', '.join(old)}; npm run build -w {old[0].split()[0]}")
    env = environment(root)
    pages = json.loads(subprocess.run(["node", "-e", "console.log(JSON.stringify(require('./pages').PAGES.map(([p]) => p)))"], cwd=root / "web/e2e", env=os.environ | env, check=True, capture_output=True, text=True).stdout)
    out, given = [], {"what the site's files declare": short(env["SITE_JSON"].replace(str(root), "")),  # whichever folder the tree is in, and whoever signed in
                      **{str(p.relative_to(root)): short(DRAWN.sub("", p.read_text())) for p in sorted((root / "web/e2e/out").glob("sso-*.html"))}}
    for p in scripts(root):
        name, said = str(p.relative_to(root)), re.findall(r"^// touched: (.*)$", "\n".join(p.read_text().splitlines()[:40]), re.M)
        every: list[tuple[str, dict[str, str]]] = [(name, {})]
        rests: list[str] = []
        for x in said:
            if x == "by page":
                every = [(f"{name} {q}", {"ONLY": f"^{re.escape(q)}$"}) for q in pages] + [(f"{name} (what is of no page)", {"ONLY": "^$"})]
            elif x.startswith("rests on "):
                rests = [str(f.relative_to(root)) for g in x.split()[2:] for f in sorted(root.glob(g)) if "node_modules" not in f.parts]
            else:
                var, *values = x.split()
                every = [(f"{name} {v}", {var: v}) for v in values]
        out += [Suite(n, ("node", os.path.relpath(p, root / "web/e2e")), "package-lock.json", tuple((env | more).items()), root / "web/e2e", tuple(rests)) for n, more in every]
    return out, given
