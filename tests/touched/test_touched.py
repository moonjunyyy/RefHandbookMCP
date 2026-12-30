"""Which tests a change reaches (docs/tests.md): on a tree made up for it, whose suites are run as the site's are."""
import importlib.util
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import tree  # noqa: E402

spec = importlib.util.spec_from_file_location("touched", HERE / "__main__.py")
touched = importlib.util.module_from_spec(spec)
sys.modules["touched"] = touched
spec.loader.exec_module(touched)

MADE = {
    "src/shop/__init__.py": "",
    "src/shop/price.py": '''from functools import cache
from pathlib import Path

RATE = 2
SPARE = 7
WORDS = {"a": "b"}


@cache
def words():
    return (Path(__file__).parent / "words.txt").read_text()


def double(x):
    """Twice."""
    return x * RATE


def half(x):
    def cut(y):
        return y / 2
    return cut(x)


class Till:
    limit = 3

    def add(self, x):
        return x + 1

    def take(self, x):
        return x - 1
''',
    "src/shop/rest.py": "from shop.price import SPARE as LEFT\nfrom shop import price\n\nHALF = LEFT / 2\n\n\ndef rest():\n    return HALF, price.WORDS\n",
    "src/shop/words.txt": "won\n",
    "src/shop/tools.py": "TOOLS = {}\n\n\ndef tool(f):\n    TOOLS[f.__name__] = f.__doc__\n    return f\n\n\n@tool\ndef ring():\n    \"\"\"Rings.\"\"\"\n    return 1\n",
    "src/shop/run.py": "from shop.price import half\n\nprint(half(4))\n",
    "tests/a/test_double.py": "from shop.price import double, words\n\n\ndef test_first():\n    assert words() == 'won\\n'\n\n\ndef test_it():\n    assert words() and double(2) == 4\n",
    "tests/a/test_till.py": "from shop.price import Till\n\n\ndef test_it():\n    assert Till().add(1) == 2\n",
    "tests/a/test_tools.py": "import shop.tools\n\n\ndef test_it():\n    assert set(shop.tools.TOOLS) >= {'ring'}\n",
    "tests/a/test_child.py": "import subprocess, sys\n\n\ndef test_it():\n    assert subprocess.run([sys.executable, '-m', 'shop.run'], capture_output=True, text=True, check=True).stdout == '2.0\\n'\n",
    "tests/a/test_rest.py": "from shop.rest import rest\n\n\ndef test_it():\n    assert rest()[0] == 3.5\n",
    "tests/a/test_docs.py": "from pathlib import Path\n\nDOCS = Path(__file__).parents[2] / 'docs'\n\n\ndef test_it():\n    assert all(p.read_text() for p in DOCS.glob('*.md'))\n",
    "docs/one.md": "one\n",
    "uv.lock": '[[package]]\nname = "x"\nversion = "1"\nsource = { registry = "r" }\n\n[[package]]\nname = "shop"\nversion = "1"\nsource = { editable = "." }\n',
    "pyproject.toml": "[tool.pytest.ini_options]\ntestpaths = ['tests']\n",
}
EVERY = {"test_child", "test_docs", "test_double", "test_rest", "test_till", "test_tools"}


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    at = tmp_path_factory.mktemp("tree")
    for name, text in MADE.items():
        (at / name).parent.mkdir(parents=True, exist_ok=True)
        (at / name).write_text(text)
    return at


@pytest.fixture(scope="module")
def shop(made):
    """The tree and what its suites touched, run once."""
    patch = pytest.MonkeyPatch()
    patch.setattr(touched, "ROOT", made)
    patch.setattr(touched, "STORE", made / ".touched")
    for x in ("TOUCHED_OUT", "TOUCHED_ROOT", "PYTEST_ADDOPTS"):  # this suite may be written down itself
        patch.delenv(x, raising=False)
    runs = [touched.run(s, tree.Tree(made), {}) for s in touched.python_suites()]
    assert {Path(r.suite.name).stem for r in runs if r.ok} == EVERY, [r.said for r in runs if not r.ok]
    touched.keep(runs, tree.Tree(made))
    yield made
    patch.undo()


def due(at, files):
    """The suites that are due once these files are so; the tree is put back."""
    was = {n: (at / n).read_text() if (at / n).exists() else None for n in files}
    try:
        for n, text in files.items():
            (at / n).write_text(text)
        t, kept = tree.Tree(at), touched.Kept()
        return {Path(s.name).stem for s in touched.python_suites() if touched.verdict(s, kept, t, {})[0] == "due"}
    finally:
        for n, text in was.items():
            (at / n).unlink() if text is None else (at / n).write_text(text)


def price(a, b):
    assert MADE["src/shop/price.py"].count(a) == 1
    return {"src/shop/price.py": MADE["src/shop/price.py"].replace(a, b)}


@pytest.mark.parametrize("files,said", [
    ({}, set()),
    (price("return x * RATE", "return RATE * x"), {"test_double"}),
    (price("return x * RATE", "return x * RATE  # as it was"), set()),  # a comment
    (price("return x + 1", "return 1 + x"), {"test_till"}),
    (price("return x - 1", "return -1 + x"), set()),  # nobody takes
    (price("return y / 2", "return .5 * y"), {"test_child"}),  # in a process that a test starts, in a function within one
    (price("RATE = 2", "RATE = 1 + 1"), {"test_double"}),  # those who enter a function that names it
    (price("RATE = 2", "RATE = 2\nMORE = 3"), set()),
    (price("SPARE = 7", "SPARE = 8"), {"test_rest"}),  # by another name, by what is made of it when its module is imported
    (price('WORDS = {"a": "b"}', 'WORDS = {"a": "b", "c": "d"}'), set()),  # a word more in a table of them
    (price('WORDS = {"a": "b"}', 'WORDS = {"a": "x"}'), {"test_rest"}),
    (price("SPARE = 7\n", "SPARE = 7\nMORE = 8\n\n\ndef third(x):\n    return x / 3\n"), set()),  # what is new is nobody's yet
    (price("    limit = 3\n", "    limit = 4\n"), {"test_child", "test_double", "test_rest", "test_till"}),  # everyone who imports the module: a class has it, named or not
    ({"src/shop/words.txt": "yen\n"}, {"test_double"}),  # read by the first test of the file, and kept
    ({"src/shop/tools.py": MADE["src/shop/tools.py"] + "\n\n@tool\ndef knock():\n    return 2\n"}, {"test_tools"}),  # it puts itself on a list
    ({"docs/two.md": "two\n"}, {"test_docs"}),  # one more in a folder that was listed
    ({"docs/one.md": "One\n"}, {"test_docs"}),
    ({"tests/a/test_new.py": "def test_it():\n    pass\n"}, {"test_new"}),
    ({"uv.lock": MADE["uv.lock"].replace('name = "shop"\nversion = "1"', 'name = "shop"\nversion = "2"')}, set()),  # its own version
    ({"uv.lock": MADE["uv.lock"].replace('version = "1"\nsource = { r', 'version = "2"\nsource = { r')}, EVERY),
], ids=["nothing", "a function", "a comment", "a method", "a method nobody enters", "a function in a child's", "a constant", "a constant more", "a constant by another name", "a word more", "a word", "something new", "a field", "a file read once",
        "a decorated one more", "a file more", "a file", "a suite more", "the version", "a package"])
def test_a_change_reaches_those_who_touch_it(shop, files, said):
    assert due(shop, files) == said


def test_what_was_changed_while_it_ran_is_not_kept(shop, monkeypatch):
    """Else it would be said to have passed on what it did not see."""
    s = next(s for s in touched.python_suites() if "test_till" in s.name)
    began = touched.time.time
    assert touched.run(s, tree.Tree(shop), {}).whole
    monkeypatch.setattr(touched.time, "time", lambda: began() - 3600)
    r = touched.run(s, tree.Tree(shop), {})
    assert r.ok and not r.whole
    had = set((shop / ".touched").iterdir())
    touched.keep([r], tree.Tree(shop))
    assert set((shop / ".touched").iterdir()) == had


def test_what_is_handed_on_is_read_without_entering_it():
    text = "def ring(x):\n    'Rings.'\n    return x\n"
    alone, passed = tree.pieces(text), tree.pieces(text, frozenset({"ring"}))
    said = text.replace("Rings.", "Knocks.")
    assert tree.pieces(said).imported == alone.imported and tree.pieces(said, frozenset({"ring"})).imported != passed.imported
    assert tree.pieces(said).functions != alone.functions


@pytest.mark.parametrize("qual,name", [("f", "f"), ("f.<locals>.<lambda>", "f"), ("f.<locals>.g.<locals>.<genexpr>", "f.<locals>.g"), ("C.m", "C.m"), ("<module>", ""),
                                       ("<lambda>", ""), ("C.__annotate__", "C"), ("f.<locals>.C.m", "f.<locals>.C.m"), ("<generic parameters of f>", "")])
def test_a_piece_of_code_is_of_a_function(qual, name):
    assert tree.entered(qual) == name


def test_every_function_of_the_site_that_is_entered_has_a_piece():
    """The names a run writes down are those a module is taken apart into: else a change in one would be seen by nobody."""
    def names(code, prefix=""):
        for c in code.co_consts:
            if hasattr(c, "co_qualname"):
                yield tree.entered(c.co_qualname)
                yield from names(c)

    for p in sorted((HERE.parents[1] / "src").rglob("*.py")):
        got = tree.pieces(p.read_text())
        classes = {n for n in names(compile(p.read_text(), str(p), "exec")) if n and n not in got.functions}
        known = {k.split(" ", 1)[1] for k in got.imported if k.startswith("class ")}
        assert all(c in known or "<locals>" in c or any(c == k or k.endswith(f".{c}") for k in known) for c in classes), (p, classes - known)


def test_a_failure_of_the_base_is_not_the_branch_s(made, monkeypatch):
    monkeypatch.setattr(touched, "of_the_base", lambda commit: commit == "base")
    s, t = touched.Suite("tests/a/test_x.py", (), "uv.lock"), tree.Tree(made)
    had = {"ok": False, "failed": ["tests/a/test_x.py::test_y"], "line": "", "by": touched.runtime("uv.lock"), "functions": {}, "files": {"docs/one.md": t.file("docs/one.md")}, "folders": {}, "packages": {}, "given": {}}
    kept = [{"commit": "base", "clean": True, "sources": {}, "suites": {s.name: had}}]
    assert touched.verdict(s, kept, t, {})[0] == "stands"
    assert touched.verdict(s, [kept[0] | {"commit": "mine"}], t, {}) == ("due", "it failed on this same code")
    assert touched.verdict(s, [kept[0] | {"clean": False}], t, {})[0] == "due"
    had["files"] = {"docs/one.md": "other"}
    assert touched.verdict(s, kept, t, {}) == ("due", "docs/one.md")
