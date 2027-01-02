"""The site's files as people write them (portal/declared.py, docs/apps.md): the list of apps, where each comes from, one
app.toml, and what the installer does with them."""
import subprocess
import tomllib
from pathlib import Path

import pytest

from portal import declared, deploy, site
from portal.facts import facts, local_file

from .conftest import REPO, SITE

APP = """
id = "lab"
service = "calendar"
module = "/apps/site/apps/lab.js"
pages = ["/lab", "/lab/"]
widgets = "/apps/site/widgets/lab.js"
[widget]
now = { ask = ["bench"] }
[ask]
bench = { choices = ["a", "b"], default = "a" }
[route]
"/lab/api/" = { as = "api", body = "5m" }
"/laboratory" = { to = "/lab" }
[ko]
title = "실험"
[ko.widget]
now = { title = "지금", description = "지금 도는 것" }
[ko.ask]
bench = { label = "자리", choices = { a = "가", b = "나" } }
[en]
title = "Lab"
[en.widget]
now = { title = "Now" }
"""


def _site(tmp_path: Path, text: str = 'apps = ["lab"]\n[source]\nlab = { path = "%s" }\n', app: str = APP, local: str = "") -> Path:
    (tmp_path / "lab").mkdir()
    (tmp_path / "lab/app.toml").write_text(app)
    (tmp_path / "etc").mkdir()
    f = tmp_path / "etc/site.toml"
    f.write_text(text.replace("%s", str(tmp_path / "lab")))
    if local:
        local_file(f).write_text(local.replace("%s", str(tmp_path / "lab")))
    return f


def test_what_follows_from_something_else_is_not_said_again():
    a = declared.app_of(tomllib.loads(APP))
    assert a["upstream"] == "@@upstream:calendar@@" and a["audience"] == "lab"
    assert a["link"] == [{"label": "실험", "href": "/lab", "tr": {"en": "Lab"}}]  # its own page, by its own name
    assert a["route"] == [{"path": "/lab/api/", "limit": "api", "burst": 40, "body": "5m", "signin": False},
                          {"path": "/laboratory", "match": "exact", "auth": "public", "nginx": "return 301 /lab$is_args$args;"}]
    assert a["widget"] == [{"id": "now", "module": "/apps/site/widgets/lab.js", "title": "지금", "description": "지금 도는 것",
                            "tr": {"en": {"title": "Now"}},
                            "param": [{"id": "bench", "label": "자리", "default": "a",
                                       "choices": [{"value": "a", "label": "가"}, {"value": "b", "label": "나"}]}]}]


def test_an_app_comes_from_its_folder_a_path_or_a_repository(tmp_path):
    f = _site(tmp_path)
    data, absent = declared.read(f)
    assert [a["id"] for a in data["app"]] == ["lab"] and not absent
    f.write_text('apps = ["lab"]\n')  # no [source]: apps/lab of the code tree, and nothing is there
    assert declared.read(f)[1] == {"lab": "apps/lab"} and declared.read(f)[0]["app"] == []
    f.write_text('apps = ["lab"]\n[source]\nlab = { git = "https://x.example/lab.git", rev = "v1" }\n')
    assert declared.read(f, None, str(tmp_path))[1] == {}  # fetched: <where the installer keeps them>/lab
    # this host's own word for where an app is wins (site.local.toml)
    local_file(f).write_text('[source]\nlab = { path = "/nowhere" }\n')
    assert declared.read(f, local_file(f), str(tmp_path))[1] == {"lab": "/nowhere"}


@pytest.mark.parametrize("text, why", [
    ('apps = ["lab", "lab"]\n', "twice"),
    ('apps = ["../lab"]\n', "the list of the apps"),
    ('apps = []\n[source]\nlab = { path = "x" }\n', "unknown apps"),
    ('apps = ["lab"]\n[source]\nlab = { git = "https://x.example/lab.git" }\n', "with the rev"),
    ('apps = ["lab"]\n[source]\nlab = { path = "a", git = "b", rev = "c" }\n', "with the rev"),
    ('apps = ["lab"]\n[source]\nlab = { git = "--upload-pack=x", rev = "c" }\n', "begins with -"),
    ('app = 3\nlook = {}\n', "unknown tables"),
    ('apps = [\n', "site.toml"),  # not TOML: the file is named
])
def test_a_list_that_cannot_be_right_is_refused(tmp_path, text, why):
    f = _site(tmp_path, text)
    with pytest.raises(site.SiteError, match=why):
        site.load(f, facts(str(SITE)))


def test_an_app_is_called_the_same_in_its_file_and_in_the_list(tmp_path):
    f = _site(tmp_path, app=APP.replace('id = "lab"', 'id = "bench"'))
    with pytest.raises(site.SiteError, match="calls it 'lab'"):
        site.load(f, facts(str(SITE)))


def test_every_app_of_the_tree_is_on_the_list_and_says_who_it_is():
    """No app.toml is left lying where nothing reads it, and each begins with a line for its reader."""
    here = {p.parent for p in [*(REPO / "apps").glob("*/app.toml"), REPO / "web/app.toml"]}
    listed = {REPO / s.folder(app, "") for app, s in declared.sources(REPO / "deploy/site.toml").items()}
    assert here == {p for p in listed if REPO in p.resolve().parents}
    for p in here:
        assert (p / "app.toml").read_text().startswith("# "), p


def test_the_installed_files_stand_beside_the_site_file_and_read_the_same(tmp_path):
    """/etc/<name> holds every file the site is declared in, so a service knows its apps without the code tree; a
    file the source no longer has goes."""
    f = facts(str(SITE))
    files = {k: v for k, v in deploy.rendered(f, SITE).items() if k.startswith("/etc/m00nny/") and k.endswith(".toml")}
    assert {"/etc/m00nny/site.toml", "/etc/m00nny/look.toml", "/etc/m00nny/apps/calendar.toml", "/etc/m00nny/apps/eq-sandbox.toml"} <= set(files)
    deploy.write_rendered(files, tmp_path)
    there = tmp_path / "etc/m00nny/site.toml"
    assert site.load(there, f) == site.load(SITE, f) and site.load(there, f).look == site.load(SITE, f).look
    assert {k.removeprefix("/etc/m00nny/") for k in files} == set(declared.files(there))


STORE = '[[app]]\nid = "x"\ntitle = "X"\nstatic = true\n'


def test_how_much_a_person_may_keep_is_declared_and_reaches_every_hand(tmp_path):
    """[storage] of the site file, the host's own word over it, an app's over both; nginx's limit for the app's address,
    the server's and the router's in front of it are the same declaration, not numbers of their own."""
    f = tmp_path / "site.toml"
    f.write_text('[storage]\nitems = 10\nsize = "1m"\n' + STORE + 'storage = true\n' + STORE.replace('"x"', '"y"') + 'storage = { size = "9m" }\n')
    x, y = site.load(f, facts(str(SITE))).apps
    assert (x.storage.items, x.storage.octets) == (10, 1 << 20) and (y.storage.items, y.storage.octets) == (10, 9 << 20)
    assert [r.body for a in (x, y) for r in a.routes if r.path.endswith("/api/")] == ["1m", "9m"]
    local_file(f).write_text('[storage]\nitems = 99\n[site]\nrouter = "192.0.2.1"\n')
    facts.cache_clear()
    x, y = site.load(f, facts(str(f))).apps
    assert x.storage == site.Storage(99, "1m") and y.storage == site.Storage(99, "9m")
    files = deploy.rendered(facts(str(f)), f)
    for name in ("nginx/sites-available/www.m00nny.kr.conf", "m00nny/router/www.m00nny.kr.conf"):
        assert files[f"/etc/{name}"][0].count("client_max_body_size 9m;") == 1, name


def test_no_number_stands_in_for_one_that_is_not_declared(tmp_path):
    f = tmp_path / "site.toml"
    for text, why in [(STORE + "storage = true\n", "no items and no size"),
                      ('[storage]\nitems = 10\n' + STORE + "storage = true\n", "no size"),
                      ('[storage]\nitems = 10\nsize = "1m"\nkeys = 3\n', "unknown fields"),
                      (STORE + 'storage = { items = 0, size = "1m" }\n', "one or more"),
                      (STORE + 'storage = { items = 1, size = "0" }\n', "of one item"),
                      (STORE + 'storage = { items = 1, size = "1 MB" }\n', "of one item")]:
        f.write_text(text)
        with pytest.raises(site.SiteError, match=why):
            site.load(f, facts(str(SITE)))
    f.write_text("[site]\n")
    assert site.body_limit(site.load(f, facts(str(SITE)))) == ""  # no route says one: nginx's own


def test_what_an_apps_module_reads_by_name_is_declared_and_reaches_its_page(tmp_path):
    """[values]: the numbers and words an app's module would otherwise write in its code, on the page the shell mounts
    (its context's `values`, docs/apps.md); a name or a value that cannot be one is refused before anything is installed.
    The chat's are its app.toml's."""
    f = tmp_path / "site.toml"
    shell = STORE.replace('"x"', '"home"') + 'pages = ["/"]\n'  # the shell that mounts the pages
    f.write_text(shell + STORE + 'module = "app.js"\npages = ["/x"]\nvalues = { every = 0.5, files = 8, think = true, word = "a" }\n')
    x = site.load(f, facts(str(SITE))).pages_for()[0]
    assert x["values"] == {"every": 0.5, "files": 8, "think": True, "word": "a"}
    f.write_text(shell + STORE + 'module = "app.js"\npages = ["/x"]\n')
    assert "values" not in site.load(f, facts(str(SITE))).pages_for()[0]
    for bad in ("{ Every = 1 }", "{ every = [1] }", "{ every = { s = 1 } }", "3"):
        f.write_text(STORE + f"values = {bad}\n")
        with pytest.raises(site.SiteError, match="value"):
            site.load(f, facts(str(SITE)))
    chat = tomllib.loads((REPO / "apps" / "inference" / "app.toml").read_text())["values"]
    assert {"title_chars", "title_max", "files", "steps", "live", "look", "thinking"} <= set(chat)


class Shell:
    def __init__(self):
        self.calls = []

    def __call__(self, cmd):
        self.calls.append(cmd)
        return subprocess.run(cmd, capture_output=True).returncode


def _repo(at: Path) -> tuple[str, str]:
    """A repository with two versions of the app; its address, and the first's commit."""
    git = lambda *a: subprocess.run(["git", "-C", str(at), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True, text=True).stdout.strip()  # noqa: E731
    at.mkdir()
    git("init", "-q")
    (at / "app.toml").write_text(APP)
    git("add", "."), git("commit", "-qm", "one"), git("tag", "v1")
    first = git("rev-parse", "HEAD")
    (at / "app.toml").write_text(APP.replace('"실험"', '"실험실"'))
    git("commit", "-qam", "two"), git("tag", "v2")
    return str(at), first


def test_a_repositorys_app_is_fetched_at_its_rev_and_its_old_build_goes(tmp_path):
    address, first = _repo(tmp_path / "origin")
    at, sh = tmp_path / "apps/lab", Shell()
    assert deploy._fetch("lab", declared.Source(git=address, rev="v1"), at, sh) == 0
    assert '"실험"' in (at / "app.toml").read_text()
    (at / "dist").mkdir()
    (at / "node_modules").mkdir()
    n = len(sh.calls)
    assert deploy._fetch("lab", declared.Source(git=address, rev="v1"), at, sh) == 0 and len(sh.calls) == n  # as it is
    assert (at / "dist").is_dir()
    assert deploy._fetch("lab", declared.Source(git=address, rev="v2"), at, sh) == 0
    assert '"실험실"' in (at / "app.toml").read_text()
    assert not (at / "dist").exists() and (at / "node_modules").is_dir()  # a build of v1 is not v2's
    assert deploy._fetch("lab", declared.Source(git=address, rev=first), at, sh) == 0
    assert '"실험"' in (at / "app.toml").read_text()
    assert deploy._fetch("lab", declared.Source(git=address, rev="v9"), at, sh) == 1


def test_an_app_that_is_not_there_stops_the_installer_before_anything_is_touched(tmp_path, capsys):
    calls = []
    f = tmp_path / "site.toml"
    f.write_text(SITE.read_text())  # alone: the equations' repository is not beside the code here
    f.write_text(f.read_text().replace('"../equation-sandbox"', '"../no-such-folder"'))
    assert deploy.install(f, root=tmp_path / "root", sh=lambda c: calls.append(c) or 0) == 1
    assert calls == [] and not (tmp_path / "root").exists()
    err = capsys.readouterr().err
    assert "eq-sandbox: no app.toml at ../no-such-folder" in err and "site.local.toml" in err
