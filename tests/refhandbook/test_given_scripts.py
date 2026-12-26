"""The scripts everyone is given (agents/scripts), each on a case whose answer is known. They run here as the runner lays them out: inputs under
IN, values and files under OUT. What needs numpy or mpmath runs where they are."""

import json
import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

from refhandbook.agents import forms, workspace

HERE = Path(workspace.__file__).parent / "scripts"


@pytest.fixture
def go(tmp_path):
    def run(name, ok=True, **inputs):
        at = tmp_path / f"{name}-{len(list(tmp_path.iterdir()))}"
        (at / "in").mkdir(parents=True)
        for k, v in inputs.items():
            if isinstance(v, Path):
                (at / "in" / k).symlink_to(v)
            else:
                (at / "in" / k).write_text(v, encoding="utf-8")
        p = subprocess.run([sys.executable, HERE / f"{name}.py"], capture_output=True, text=True, timeout=120,
                           env={**os.environ, "IN": str(at / "in"), "OUT": str(at / "out")})
        assert (p.returncode == 0) is ok, p.stderr
        if not ok:
            return p.stderr
        values = json.loads((at / "out" / "values.json").read_text())
        said = workspace.given_scripts()[name][0]["outputs"]
        assert set(values) == {k for k, t in said.items() if t != "file"}  # it leaves what it declared, of the type it declared
        for k, v in values.items():
            assert isinstance(v, {"integer": int, "bool": bool, "text": str, "number": (int, float)}[said[k]]) and (said[k] == "bool") == isinstance(v, bool), k
        assert {k for k, t in said.items() if t == "file"} == {f.stem for f in (at / "out").iterdir()} - {"values"}
        return values, (at / "out" / "report.md").read_text(encoding="utf-8"), at / "out"

    return run


def test_each_given_script_fills_its_form():
    for name, (spec, body) in workspace.given_scripts().items():
        assert spec["form"] in forms.SEEDS and spec["description"] and body.strip(), name
        assert set(spec["inputs"]) and all((t if isinstance(t, str) else t["type"]) in forms.INPUT_TYPES for t in spec["inputs"].values()), name
        assert all(t in forms.OUTPUT_TYPES for t in spec["outputs"].values()) and spec["outputs"]["report"] == "file", name


def test_the_order_of_a_refinement_is_the_published_one_and_a_fourth_run_tests_it(go):
    nasa = "1 0.97050\n2 0.96854\n4 0.96178\n"  # NASA Glenn, Examining Spatial (Grid) Convergence: 1.786170, 0.97130, 0.103083 %
    v, said, _ = go("grid-order", runs=nasa)
    assert (round(v["order"], 6), round(v["at_zero"], 5), round(v["band_percent"], 6)) == (1.786170, 0.97130, 0.103083)
    assert not v["asymptotic"] and "add a fourth" in said  # with three alone the ratio is f1/f2, whatever the runs were
    assert v["ratio"] == pytest.approx(0.97050 / 0.96854)
    v, _, _ = go("grid-order", runs="".join(f"{h} {2 + 0.3 * h**2 + 0.01 * h**3!r}\n" for h in (0.1, 0.2, 0.4, 0.8)))
    assert v["asymptotic"] and v["at_zero"] == pytest.approx(2, abs=1e-4)
    v, _, _ = go("grid-order", runs="".join(f"{h} {1 + 0.3 * h**1.5!r}\n" for h in (1, 1.5, 2.6)))  # ratios that differ
    assert v["order"] == pytest.approx(1.5) and v["at_zero"] == pytest.approx(1)
    v, said, _ = go("grid-order", runs="1 1\n2 1.1\n4 1.15\n")
    assert "do not shrink" in said and not v["asymptotic"]
    assert "three runs" in go("grid-order", ok=False, runs="1 1\n2 2\n")


def test_the_groups_without_units_are_the_known_ones(go):
    v, said, _ = go("unit-groups", quantities="dp: M L^-1 T^-2\nL: L\nD: L\nrho: M L^-3\nmu: M L^-1 T^-1\nV: L T^-1\n")
    assert (v["groups"], v["rank"], v["alone"]) == (3, 3, 0)  # pipe flow
    v, said, _ = go("unit-groups", quantities="T: T\nm: M\nL: L\ng: L T^-2\n")
    assert v["first"] == "T^2 · L^-1 · g" and "In no group: m" in said  # the pendulum: its mass does not matter
    v, _, _ = go("unit-groups", quantities="a: L^1/2\nb: L\n")
    assert v["first"] in ("a^2 · b^-1", "a^-2 · b")
    assert "not a dimension" in go("unit-groups", ok=False, quantities="a: L^x\nb: L\n")


def test_a_table_is_told_with_what_is_odd_in_it(go, tmp_path):
    rows = [f"{i},{20 + i % 7},{'Seoul' if i % 2 else 'seoul '},1,{(20 + i % 7) * 2}" for i in range(40)]
    rows[5], rows[6], rows[7] = "5,,Seoul,1,", "6,999,seoul ,1,1998", "7,NA,Seoul,1,"
    (tmp_path / "t.csv").write_text("id,temp,city,flag,twice\n" + "\n".join([*rows, rows[0], "41,20"]) + "\n", encoding="utf-8")
    v, said, out = go("table-look", table=tmp_path / "t.csv")
    assert (v["rows"], v["columns"], v["repeated"], v["ragged"], v["constant"], v["twins"]) == (42, 5, 1, 1, 1, 1)
    assert "missing also written NA" in said and "as line 8: 999" in said and "Seoul / seoul" in said and "temp and twice" in said
    assert (out / "sheet.csv").read_text(encoding="utf-8").splitlines()[0] == "id,temp,city,flag,twice"
    (tmp_path / "k.csv").write_bytes("이름,점수\n가,1\n나,2\n".encode("cp949"))
    assert "cp949" in go("table-look", table=tmp_path / "k.csv")[1]


def test_a_log_is_told_by_its_shapes(go, tmp_path):
    lines = [f"2026-12-01T{i // 3600:02d}:{i // 60 % 60:02d}:{i % 60:02d} INFO 10.0.0.{i % 200} GET \"/p/{i}\" 200 0.{i:05d}s" for i in range(20000)]
    lines[12345] = "2026-12-01T03:25:45 ERROR db pool exhausted after 31 waits"
    for i in range(15000, 20000, 500):
        lines[i] = lines[i][:19] + f" WARN retry {i} for a3f{i:05x}9c"
    (tmp_path / "l.log").write_text("\n".join(lines) + "\n")
    v, said, _ = go("log-shapes", log=tmp_path / "l.log")
    assert (v["lines"], v["shapes"], v["wrong"], v["begin_late"]) == (20000, 3, 1, 1)
    assert "line 12346" in said and "db pool exhausted" in said and "10× line 15001 to 19501" in said


def test_files_of_the_same_content_are_found_under_any_name_and_nothing_is_changed(go, tmp_path):
    d = tmp_path / "pics"
    (d / "b").mkdir(parents=True)
    big = bytes(range(256)) * 800
    (d / "one.jpg").write_bytes(big)
    (d / "b" / "사진 (1).jpg").write_bytes(big)
    (d / "b" / "other.jpg").write_bytes(big[:-1] + b"x")  # the same size and the same beginning
    os.link(d / "one.jpg", d / "hard.jpg")
    (d / "e").write_bytes(b"")
    before = sorted(p.stat().st_mtime_ns for p in d.rglob("*"))
    v, said, out = go("file-twins", folder=d)
    assert (v["files"], v["groups"], v["copies"], v["bytes"]) == (5, 1, 2, len(big))  # a second name of one file takes nothing
    assert "사진 (1).jpg" in (out / "twins.tsv").read_text(encoding="utf-8") and "other.jpg" not in said
    assert before == sorted(p.stat().st_mtime_ns for p in d.rglob("*"))


def test_two_versions_of_a_text_are_compared_by_what_can_be_counted(go, tmp_path):
    (tmp_path / "a").write_text("# A\nIt took 1,200 s and $x^2$ on 3 machines, see https://a.org/x. Use `ls -l`.\n", encoding="utf-8")
    (tmp_path / "b").write_text("# 가\n세 대에서 1200초, $x^3$. `ls -l`, https://a.org/x 참조.\n", encoding="utf-8")
    v, said, _ = go("same-facts", before=tmp_path / "a", after=tmp_path / "b")
    assert (v["missing"], v["added"], v["same"]) == (1, 1, False)
    assert "went missing: $x^2$" in said and "3 (written as a word on the other side?)" in said
    assert go("same-facts", before=tmp_path / "a", after=tmp_path / "a")[0]["same"]


def test_a_repository_is_told_by_its_files_and_its_history(go, tmp_path):
    r = tmp_path / "r"
    (r / "src").mkdir(parents=True)
    git = lambda *a: subprocess.run(["git", "-C", r, "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True)  # noqa: E731
    git("init", "-q")
    (r / "CLAUDE.md").write_text("rules\n")
    (r / "agents.ts").write_text("export {}\n")
    (r / "pyproject.toml").write_text('[project]\nname = "r"\n[project.scripts]\nr = "r.cli:main"\n')
    for n in range(5):
        (r / "src" / "a.py").write_text("x = 1\n" * (n + 2) + 'if __name__ == "__main__":\n    pass\n')
        (r / "src" / "b.py").write_text(f"y = {n}\n")
        git("add", "-A")
        git("commit", "-qm", f"c{n}")
    v, said, _ = go("repo-map", repo=r)
    assert (v["files"], v["commits"]) == (5, 5)
    rules = said.split("## Rules")[1].split("##")[0]
    assert "CLAUDE.md" in rules and "agents.ts" not in rules
    assert "command r = r.cli:main" in said and "src/a.py (Python main)" in said and "src/a.py + src/b.py: 100%, 5" in said


def test_a_paper_that_could_not_be_asked_for_is_not_said_to_be_absent(go, monkeypatch):
    for k in ("http_proxy", "https_proxy", "HTTPS_PROXY", "HTTP_PROXY"):
        monkeypatch.setenv(k, "http://127.0.0.1:9")  # nothing listens there
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    v, said, _ = go("paper-find", ids="10.1371/journal.pcbi.1005619 2602.12670")
    assert v["unresolved"] == 0 and v["unasked"] == 2 and "NOT FOUND" not in said and "that is not 'not found'" in said


def test_a_difference_is_weighed_as_scipy_weighs_it(go, tmp_path):
    np = pytest.importorskip("numpy")
    r = np.random.default_rng(1)
    base = r.normal(0, 1, 12)
    (tmp_path / "t.csv").write_text("m,v,s\n" + "".join(f"A,{b + r.normal(0, .2)},{i}\nB,{b + .5 + r.normal(0, .2)},{i}\n" for i, b in enumerate(base)))
    v, _, _ = go("compare-groups", table=tmp_path / "t.csv", columns="m v s")
    assert v["p"] == pytest.approx(0.0009765625) and v["low"] > 0  # exact: scipy.stats.permutation_test, samples
    v, _, _ = go("compare-groups", table=tmp_path / "t.csv", columns="m v")
    assert v["p"] == pytest.approx(0.093, abs=0.01) and v["low"] < 0  # the pairing thrown away, the same difference is chance
    assert "columns names" in go("compare-groups", ok=False, table=tmp_path / "t.csv", columns="m w")


def test_a_number_is_recognized_only_for_more_digits_than_the_form_holds(go):
    mp = pytest.importorskip("mpmath")
    with mp.workdps(40):
        z, mix, alg = mp.nstr(mp.zeta(2), 30), mp.nstr((3 * mp.zeta(3) - 2 * mp.log(2)) / 7, 38), mp.nstr(mp.cbrt(2) + 1, 30)
    assert go("identify-number", value=z)[0]["best"] == "pi**2/6"
    assert go("identify-number", value=mix, basis="zeta(3) log(2) pi**2")[0]["best"] == "(3·zeta(3) − 2·log(2))/7"
    assert go("identify-number", value=alg)[0]["best"].startswith("root of ")
    assert go("identify-number", value="0.7239182736455463728190912837465")[0]["strong"] == 0  # digits typed at random
    assert "not a constant" in go("identify-number", ok=False, value=z, basis="__import__('os')")
    assert math.isclose(float(z), math.pi**2 / 6)


def test_the_scripts_are_in_a_new_store_as_the_kernels_records(tmp_path, monkeypatch):
    """A container that has python3 has them all but the one that needs a browser's node: none waits for more than its interpreter."""
    import threading

    from refhandbook import Handbook, cap_api

    monkeypatch.setenv("RHB_RUNNER", "external")
    hb = Handbook(tmp_path / "u.db")
    cap_api.configure(lambda: hb, threading.RLock())
    cap_api._spaces.clear()
    ws = cap_api.W()
    ws.follow()
    there = {n for n in workspace.given_scripts() if ws.caps.find("script", n)}
    assert there >= set(workspace.given_scripts()) - {"screen-check"}
    assert "[kernel]" in cap_api.cap(action="show", kind="script", name="grid-order")
