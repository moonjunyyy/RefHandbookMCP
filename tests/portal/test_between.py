"""What the apps are to each other (docs/frame.md §1.9): each is written without the others. What one has that others name
is declared in its app.toml ([kind], `provides`) and asked for through the frame, so an app can move to a folder of its own,
or not be in a site, and no other's code changes. The rules here are read off the sources; what they do in a browser is
web/e2e/between.js."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

from portal import site
from portal.site import SiteError

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"
IMPORT = re.compile(r"""(?:\bfrom|\bimport)\s*\(?\s*["'](\.[^"']+)["']""")
# What the apps built here share and will import from the site (the plan's shared modules): nothing in them is any one app's.
SHARED = {f"src/lib/{x}.ts" for x in ("app", "clipboard", "explorer", "filekind", "folder", "i18n", "markdown", "upload")}


def _declared() -> dict[str, dict]:
    apps = tomllib.loads((ROOT / "deploy" / "site.toml").read_text())["apps"]
    return {a: tomllib.loads(p.read_text()) for a in apps if (p := ROOT / "apps" / a / "app.toml").is_file()}


def _source(module: str) -> Path | None:
    """The source of a module this build publishes (/apps/site/apps/x.js, …/widgets/x.js, …/parts/x.js)."""
    m = re.fullmatch(r"/apps/site/((apps|widgets|parts)/[a-z0-9-]+)\.js", module)
    return WEB / ("src" if m[2] == "apps" else "") / f"{m[1]}.ts" if m else None


def _reached(roots: list[Path]) -> set[str]:
    seen, stack = set(), list(roots)
    while stack:
        p = stack.pop()
        if (name := p.relative_to(WEB).as_posix()) in seen:
            continue
        seen.add(name)
        for to in IMPORT.findall(p.read_text()):
            f = (p.parent / to).resolve()
            stack.append(next(x for x in (f.with_name(f.name + ".ts"), f / "index.ts") if x.is_file()))
    return {x for x in seen if not x.startswith("src/i18n/")}  # the words are one catalogue still, each app's file in it its own


def _owned() -> dict[str, set[str]]:
    """The files each app of this build draws with, and the shell's own."""
    out = {a: _reached([s for k in ("module", "widgets", "provides") if (s := _source(d.get(k, "")))]) for a, d in _declared().items()}
    return {a: files for a, files in out.items() if files} | {"site": _reached([WEB / "src" / "main.ts"])}


def test_no_app_is_written_with_anothers_code():
    owned = _owned()
    assert len(owned) >= 10, sorted(owned)
    users: dict[str, set[str]] = {}
    for app, files in owned.items():
        for f in files:
            users.setdefault(f, set()).add(app)
    both = {f: sorted(apps) for f, apps in sorted(users.items()) if len(apps) > 1 and f not in SHARED}
    assert not both, f"used by more than one app, and no shared module: {both}"
    assert not {f for f in SHARED if len(users.get(f, ())) < 2}, "a shared module only one app uses is that app's"


def test_no_app_writes_anothers_address():
    """A path of another app's page, as a text of the code. (The JSON APIs are the services', whoever draws them.)"""
    pages = {a: [p.replace("@@portal_root@@", "/account").rstrip("/") for p in d.get("pages", [])] for a, d in _declared().items()}
    texts = re.compile(r"""(["'`])(/(?:[a-z][\w-]*)(?:/[\w$][^"'`\s]*)?/?(?:[?#][^"'`\s]*)?)""")
    bad = []
    for app, files in _owned().items():
        for f in sorted(files):
            for n, line in enumerate((WEB / f).read_text().splitlines(), 1):
                code = re.sub(r"(^|\s)//.*$|\.(get|post|put|patch|del)\(['`][^'`]*", "", line)  # not a remark, nor a call under a service's API
                for _, path in texts.findall(code):
                    if "/api/" in path or path.startswith(("/apps/", "/auth/")):
                        continue
                    at = re.split(r"[?#$]", path)[0].rstrip("/")
                    whose = {a for a, ps in pages.items() if any(at == p or at.startswith(p + "/") for p in ps if p)}
                    if whose and app not in whose:
                        bad.append(f"{f}:{n}: {path} is {', '.join(sorted(whose))}'s")
    assert not bad, "ask for it by its kind (href, ref):\n" + "\n".join(sorted(set(bad)))


def test_every_kind_asked_for_is_some_apps():
    """A kind no app declares is a name with no link everywhere: a misspelling, not an app that is absent."""
    kinds = {k for d in _declared().values() for k in d.get("kind", {})} | {"app"}
    lent = {a for a, d in _declared().items() if "provides" in d}
    asked = re.compile(r"""(?<![\w.])(?:ctx\.)?(?:ref|href|door)\(\s*'([a-z0-9-]+)'""")
    unknown = []
    for p in [*(WEB / "src").rglob("*.ts"), *(WEB / "widgets").glob("*.ts"), *(WEB / "parts").glob("*.ts")]:
        s = p.read_text()
        unknown += [f"{p.name}: {k}" for k in asked.findall(s) if k not in kinds]
        unknown += [f"{p.name}: parts of {a}" for a in re.findall(r"\bparts\('([a-z0-9-]+)'\)", s) if a not in lent]
    assert not unknown, unknown


# ── the declarations ─────────────────────────────────────────────────────

SHELL = '[[app]]\nid = "shell"\ntitle = "s"\nstatic = true\npages = ["/"]\n'
APP = '[[app]]\nid = "{id}"\ntitle = "a"\nupstream = "http://127.0.0.1:1/"\nmodule = "/apps/shell/{id}.js"\npages = ["/{id}", "/{id}/"]\n'


def _site(tmp_path: Path, text: str) -> site.Site:
    p = tmp_path / "site.toml"
    p.write_text(SHELL + text)
    return site.load(p)


def test_the_apps_things_open_where_they_say_for_whom_they_say(tmp_path):
    s = _site(tmp_path, APP.format(id="one") + 'provides = "/apps/shell/parts/one.js"\n[app.kind]\nthing = "/one/{id}"\n'
              'secret = { href = "/one/s/{id}", groups = ["admin"] }\n' + APP.format(id="two") + 'groups = ["lab"]\n[app.kind]\nother = "/two?t={id}"\n')
    assert s.kinds_for() == {"thing": "/one/{id}"} and s.parts_for() == {"one": "/apps/shell/parts/one.js"}
    assert s.kinds_for({"admin", "lab"}) == {"thing": "/one/{id}", "secret": "/one/s/{id}", "other": "/two?t={id}"}


@pytest.mark.parametrize("kind,message", [
    ('thing = "/elsewhere/{id}"', "draws no such page"),
    ('thing = "one/{id}"', "a path of the site"),
    ('thing = "/one/{name}"', "a path of the site"),
    ('thing = "/one/{id}/{id}"', "a path of the site"),
    ('app = "/one/{id}"', "not app"),
    ('Thing = "/one/{id}"', "lowercase"),
    ('thing = { href = "/one/{id}", page = "x" }', "unknown"),
])
def test_a_kind_that_opens_nowhere_is_refused(tmp_path, kind, message):
    with pytest.raises(SiteError, match=message):
        _site(tmp_path, APP.format(id="one") + f"[app.kind]\n{kind}\n")


def test_an_app_from_elsewhere_names_its_kinds_by_itself(tmp_path):
    """The short names are the site's own apps' (the API design's rule): a guest's `project` is not the projects'."""
    (tmp_path / "lab").mkdir()
    (tmp_path / "lab" / "app.toml").write_text('id = "lab"\nupstream = "http://127.0.0.1:1/"\nmodule = "/apps/shell/lab.js"\npages = ["/lab/"]\n'
                                               '[kind]\nproject = "/lab/{id}"\n[ko]\ntitle = "l"\n')
    head = f'apps = ["lab"]\n[source]\nlab = {{ path = "{tmp_path / "lab"}" }}\n'
    p = tmp_path / "site.toml"
    p.write_text(head + SHELL + APP.format(id="one") + '[app.kind]\nproject = "/one/{id}"\n')
    assert site.load(p).kinds_for() == {"lab.project": "/lab/{id}", "project": "/one/{id}"}


def test_two_apps_do_not_have_one_kind(tmp_path):
    with pytest.raises(SiteError, match="one's already"):
        _site(tmp_path, "".join(APP.format(id=a) + f'[app.kind]\nthing = "/{a}/{{id}}"\n' for a in ("one", "two")))

