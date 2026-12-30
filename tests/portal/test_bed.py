"""What of the test bed can be held without its container (docs/bed.md): every release is a layer of it, and what it says of an
install is said of what people lost and of nothing else."""
import importlib.util
import sys
import tomllib
from pathlib import Path

import pytest

from portal import stores
from refhandbook.board import RELEASES

BED = Path(__file__).resolve().parents[1] / "bed"
SAID = tomllib.loads((BED / "bed.toml").read_text())
FROM, NEVER_STOOD = "0.22.0", {"0.25.0"}  # the first release it knows; one whose own check refused it on the host


@pytest.fixture(scope="module")
def bed():
    sys.path.insert(0, str(BED))
    try:
        spec = importlib.util.spec_from_file_location("bed", BED / "bed.py")
        made = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(made)
        yield made
    finally:
        sys.path.remove(str(BED))
        for name in ("units", "realm", "person"):
            sys.modules.pop(name, None)


def test_every_release_that_is_out_is_a_layer_of_the_bed():
    """A version is raised with a layer for the one before it: its commit, and what people did with it."""
    now = tomllib.loads((BED.parents[1] / "pyproject.toml").read_text())["project"]["version"]
    out = {f.stem for f in RELEASES.glob("*.md") if stores.release(FROM) <= stores.release(f.stem) < stores.release(now)}
    layers = [x["name"] for x in SAID["layer"]]
    assert out - NEVER_STOOD <= set(layers)
    assert all((BED / "days" / f"{name}.py").is_file() for name in layers)
    assert layers[1:] == sorted(layers[1:], key=stores.release)


def test_what_is_said_otherwise_is_what_somebody_lost(bed):
    was = {"mina /calendar": {"events": [{"id": "a", "start": "1", "note": "x"}, {"id": "a", "start": "2", "note": "x"}, {"id": "b", "start": "1", "note": ""}], "version": "1"}, "raw": "글"}
    assert list(bed.lost(was, was)) == []
    now = {"mina /calendar": {"events": [{"id": "a", "start": "2", "note": "y"}, {"id": "b", "start": "1", "new": 3}], "version": "2", "more": 1}, "raw": "글"}
    said = list(bed.lost(was, now))
    assert len(said) == 2 and 'events › a: {"id": "a"' in said[0] and said[0].endswith("→ null") and said[1].endswith('events › a › note: "x" → "y"')
    was, now = ({"projects": [{"cn": "atlas", "title": title, "catalogue": [{"name": words}]}]} for title, words in (("지도", "넣기"), ("땅", "추가")))
    assert list(bed.lost(was, now)) == ['projects › atlas › title: "지도" → "땅"']  # a project by its group's name; what the site calls its functions is nobody's


def test_a_unit_is_read_as_systemd_reads_it(bed):
    said = bed.units.parsed("[Service]\n# a word\nExecStart=\nExecStart=/bin/a \\\n  --b\nEnvironment=A=1\nEnvironment=B=2\n")
    assert said == {"ExecStart": ["/bin/a    --b"], "Environment": ["A=1", "B=2"]}
