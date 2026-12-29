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

from . import front

ROOT, WEB = front.ROOT, front.WEB
IMPORT = re.compile(r"""(?:\bfrom|\bimport)\s*\(?\s*["']([^"']+)["']""")


def _declared() -> dict[str, dict]:
    apps = tomllib.loads((ROOT / "deploy" / "site.toml").read_text())["apps"]
    return {a: tomllib.loads(p.read_text()) for a in apps if (p := ROOT / "apps" / a / "app.toml").is_file()}


def _source(app: str, module: str) -> Path | None:
    """The source of a module an app's build publishes (web/app.mjs: app.js, widgets.js, parts.js)."""
    return front.folders()[app] / "src" / module.replace(".js", ".ts") if app in front.folders() and module else None


def _reached(roots: list[Path], by: re.Pattern[str] = IMPORT) -> set[str]:
    seen, stack = set(), list(roots)
    while stack:
        p = stack.pop()
        if (name := p.relative_to(ROOT).as_posix()) in seen:
            continue
        seen.add(name)
        for to in by.findall(p.read_text()):
            if not to.startswith("."):
                continue  # another part's, at its address; or a package's
            f = (p.parent / to).resolve()
            stack.append(next(x for x in (f.with_name(f.name + ".ts"), f / "index.ts") if x.is_file()))
    return seen


def _owned() -> dict[str, set[str]]:
    """The files each app of this build draws with, and the shell's own."""
    out = {a: _reached([s for k in ("module", "widgets", "provides") if (s := _source(a, d.get(k, "")))]) for a, d in _declared().items()}
    return {a: files for a, files in out.items() if files} | {"site": _reached([WEB / "src" / "main.ts"])}


def test_the_words_of_a_module_come_with_it():
    """The frame fetches a module's words as it brings the module (web/frame/bring.ts): of a page that is fetched later still, the
    words are known by then only if the module itself names them."""
    at_once = re.compile(r"""^(?:import|export)\b(?:[^;"'(]*\bfrom)?\s*["']([^"']+)["']""", re.M)
    entries = {(a, m): s for a in _declared() for m in ("app.js", "widgets.js", "parts.js") if (s := _source(a, m)) and s.is_file() and (s.parent / "i18n").is_dir()}
    assert len(entries) >= 12, sorted(entries)
    without = [f"{a}: {m}" for (a, m), s in entries.items()
               if any(f.endswith("/i18n/index.ts") for f in _reached([s])) and not any(f.endswith("/i18n/index.ts") for f in _reached([s], at_once))]
    assert not without, f"a page of theirs would be drawn in Korean, whatever the person reads: import './i18n' there: {without}"


def test_no_app_is_written_with_anothers_code():
    owned = _owned()
    assert len(owned) >= 10, sorted(owned)
    users: dict[str, set[str]] = {}
    for app, files in owned.items():
        for f in files:
            users.setdefault(f, set()).add(app)
    both = {f: sorted(apps) for f, apps in sorted(users.items()) if len(apps) > 1}
    assert not both, f"used by more than one app: ask the other for it (parts), or share it (web/shared): {both}"
    apps = [f.relative_to(ROOT).as_posix() for f in front.apps_sources()]
    assert not {f for f in apps if f not in users and "/i18n/en" not in f}, "no app's: nothing publishes it"


def test_an_app_of_its_own_folder_is_all_in_it():
    """apps/<id>: what it is written in, says, is dressed in and is tried by. What is not its own it asks for at an address;
    a path out of the folder would bind it to where it stands, and the site to it."""
    assert front.folders()
    for app, folder in front.folders().items():
        for f in [*(folder / "src").rglob("*"), *(folder / "e2e").rglob("*.js")]:
            if not f.is_file() or not front.ours(f):
                continue
            text = f.read_text()
            out = [to for to in [*IMPORT.findall(text), *re.findall(r"""new URL\(\s*["']([^"']+)["']""", text)]
                   if to.startswith(".") and not (f.parent / to).resolve().is_relative_to(folder)]
            assert not out, f"{f.relative_to(ROOT)}: {out} is out of the app's folder"
        d = _declared()[app]
        assert d["module"] == "app.js" and d["build"] == "dist", app
        elsewhere = [p.relative_to(ROOT).as_posix() for p in front.sources() + front.sheets() if folder not in p.parents
                     and re.search(rf"\bapps/{app}/", p.read_text())]
        assert not elsewhere, f"{app}'s folder is named by {elsewhere}"


def test_the_sites_sheets_dress_no_app_alone():
    """docs/frame.md §1.8: what one app alone is dressed in is a sheet of its folder, worn by its modules (`styles`) wherever they
    are drawn. The site's (parts.css and those beside it) hold what several draw with, and the shell's own."""
    says = re.compile(r"""'[^'\n]*'|"[^"\n]*"|`[^`]*`""")
    word = re.compile(r"(?<![\w-])[a-z][\w-]*")
    words = {owner: {w for f in files for lit in says.findall((ROOT / f).read_text()) for w in word.findall(lit)} for owner, files in _owned().items()}
    words["frame"] = {w for p in [*(WEB / "frame").rglob("*.ts"), *(WEB / "shared").rglob("*.ts"), *(ROOT / "apps/WordGenerator/src").rglob("*.ts*")]
                      for lit in says.findall(p.read_text()) for w in word.findall(lit)}
    words["server"] = {w for p in [*(ROOT / "src").rglob("*.html"), *(ROOT / "src").rglob("*.py")] for c in re.findall(r"""class=\\?["']([^"']*)""", p.read_text())
                       for w in word.findall(c)}
    elsewhere = {"flow-editor", "flow-canvas", "flow-panel"}  # the equations' too: an app whose repository is not read here
    alone: dict[str, set[str]] = {}
    for p in front.STATIC.glob("*.css"):
        for c in set(re.findall(r"\.([a-z][\w-]*)", re.sub(r"/\*.*?\*/|\{[^{}]*\}|url\([^)]*\)", " ", p.read_text(), flags=re.S))):
            users = {owner for owner, w in words.items() if c in w}
            if len(users) == 1 and not users & {"site", "frame", "server"} and c not in elsewhere:
                alone.setdefault(*users, set()).add(c)
    assert not alone, f"classes of one app in the site's sheets: {alone}"


def test_what_the_apps_share_is_asked_for_at_its_address():
    """web/shared/<n>/<name>.ts is published at /apps/site/shared/<n>/<name>.js (docs/frame.md §1.10): a module the apps
    import from there, as they do the frame, so that it is one instance and they do not change when it does."""
    at = {f"/apps/site/{p.relative_to(WEB).with_suffix('.js')}": p for p in (WEB / "shared").glob("*/*.ts") if front.ours(p)}
    used: dict[str, set[str]] = {}
    public = ["src/portal/static/blog.js"]  # the public host's pages stand on them too, and are no app's (docs/blog.md)
    for app, files in [*_owned().items(), ("the public host", public)]:
        for to in {x for f in files for x in IMPORT.findall((ROOT / f).read_text()) if x.startswith("/apps/")}:
            assert to in at, f"{app}: no such shared module: {to}"
            for f in _reached([at[to]]):  # with what it stands on
                used.setdefault(f, set()).add(app)
    # flows of blocks are made for every place of the site that lets a person say what is to be done with its things
    # (docs/blockflow.md); the photo folders are the first. web/e2e/blocks.js holds them to knowing nothing of photos
    to_come = {f"web/shared/1/{x}.ts" for x in ("blocks", "chart", "conditions", "words")}
    alone = {f: sorted(used.get(f, ())) for p in at.values() if len(used.get(f := p.relative_to(ROOT).as_posix(), ())) < (1 if f in to_come else 2)}
    assert not alone, f"a shared module only one app uses is that app's: {alone}"
    for p in at.values():
        assert all(f.startswith(f"web/shared/{p.parent.name}/") for f in _reached([p])), f"{p.name}: a shared module has nothing of an app's, nor of another number's"


def test_no_app_writes_anothers_address():
    """A path of another app's page, as a text of the code. (The JSON APIs are the services', whoever draws them.)"""
    pages = {a: [p.replace("@@portal_root@@", "/account").rstrip("/") for p in d.get("pages", [])] for a, d in _declared().items()}
    texts = re.compile(r"""(["'`])(/(?:[a-z][\w-]*)(?:/[\w$][^"'`\s]*)?/?(?:[?#][^"'`\s]*)?)""")
    bad = []
    for app, files in _owned().items():
        for f in sorted(files):
            for n, line in enumerate((ROOT / f).read_text().splitlines(), 1):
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
    for p in front.apps_sources():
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

