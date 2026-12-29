"""A sandbox that is a container: its whole root an image's, under one overlay, on a network of its own. The
image here is made of this host's own files (a shell, a few commands and their libraries), so nothing is
fetched."""

import hashlib
import io
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import threading
import time
from pathlib import Path

import pytest

from refhandbook import Handbook, cap_api, cli
from refhandbook.agents import egress, images, sandbox
from refhandbook.agents.capkinds import CapError
from refhandbook.agents.layers import LayerError, LayerStore
from refhandbook.kernel.graph import KernelError

USERNS = dict((n, ok) for n, ok, _ in sandbox.check()).get("user namespaces", False)
needs_sandbox = pytest.mark.skipif(not USERNS, reason="user namespaces are not available here")
TOOLS = "sh bash cat ls mkdir rm mv touch id chmod sleep true".split()
MARK = "of the image\n"


# ── archives ─────────────────────────────────────────────────────────────


def _tar(path: Path, entries, mode="w") -> Path:
    """entries: (name, content bytes | None for a directory | ('link' | 'hard', target) | 'dev')."""
    with tarfile.open(path, mode) as tf:
        for name, what in entries:
            m = tarfile.TarInfo(name)
            m.uid = m.gid = 33
            if what is None:
                m.type, m.mode = tarfile.DIRTYPE, 0o755
                tf.addfile(m)
            elif what == "dev":
                m.type = tarfile.CHRTYPE
                tf.addfile(m)
            elif isinstance(what, tuple):
                m.type, m.linkname = (tarfile.SYMTYPE if what[0] == "link" else tarfile.LNKTYPE), what[1]
                tf.addfile(m)
            else:
                m.size, m.mode = len(what), 0o4755
                tf.addfile(m, io.BytesIO(what))
    return path


SHELL = [("./", None), ("bin", None), ("bin/sh", b"sh")]


def _oci(path: Path, layers: list[Path], *, arch=None, env=(), spoil=False) -> Path:
    blobs, arch = {}, arch or images.ARCH.get(platform.machine(), platform.machine())

    def blob(data: bytes) -> dict:
        d = hashlib.sha256(data).hexdigest()
        blobs[d] = data
        return {"digest": f"sha256:{d}", "size": len(data)}

    config = blob(json.dumps({"config": {"Env": list(env)}}).encode())
    manifest = blob(json.dumps({"config": config, "layers": [blob(p.read_bytes()) for p in layers]}).encode())
    other = blob(b"{}")
    index = {"manifests": [{**manifest, "platform": {"os": "linux", "architecture": arch}},
                           {**other, "platform": {"os": "linux", "architecture": "s390x"}}]}
    if spoil:
        blobs = {k: v + b" " if k == manifest["digest"][7:] else v for k, v in blobs.items()}
    return _tar(path, [("oci-layout", b"{}"), ("index.json", json.dumps(index).encode()),
                       *((f"blobs/sha256/{k}", v) for k, v in blobs.items())])


def _unpack(archive, tmp_path):
    tree = tmp_path / f"tree-{time.monotonic_ns()}"
    tree.mkdir()
    return tree, images.unpack(archive, tree)


def test_a_root_filesystem_becomes_its_users_and_nothing_of_it_leads_out(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret").write_text("host")
    a = _tar(tmp_path / "a.tar", [*SHELL, ("dev/null", "dev"), ("etc", None), ("etc/f", b"f"),
                                  ("run", None), ("var", None), ("var/run", ("link", "/run")), ("var/run/x", b"x"),
                                  ("out", ("link", str(outside))), ("out/planted", b"planted"),
                                  ("etc/same", ("hard", "/etc/f")), ("../../climbed", b"c")], "w:gz")
    tree, env = _unpack(a, tmp_path)
    assert env == {} and not (tree / "dev/null").exists()
    assert (tree / "etc/f").stat().st_uid == os.getuid() and (tree / "etc/f").stat().st_mode & 0o7022 == 0
    assert (tree / "run/x").read_bytes() == b"x"  # an absolute link is the image's own root, as inside
    assert os.path.samefile(tree / "etc/same", tree / "etc/f") and (tree / "climbed").exists()
    assert [p.name for p in outside.iterdir()] == ["secret"]
    assert (tree / str(outside).lstrip("/") / "planted").read_bytes() == b"planted"


def test_an_oci_images_layers_are_applied_in_order_with_their_deletions(tmp_path):
    low = _tar(tmp_path / "1.tar", [*SHELL, ("d", None), ("d/old", b"1"), ("d/kept", b"1"), ("gone", b"1"),
                                    ("e", None), ("e/low", b"1"), ("was-dir", None), ("was-dir/x", b"1")], "w:gz")
    top = _tar(tmp_path / "2.tar", [("d/.wh.old", b""), (".wh.gone", b""), ("e/new", b"2"), ("e/.wh..wh..opq", b""),
                                    ("d/kept", b"2"), ("was-dir", ("link", "d"))])
    tree, env = _unpack(_oci(tmp_path / "i.tar", [low, top], env=["PATH=/bin", "LANG=C"]), tmp_path)
    assert env == {"PATH": "/bin", "LANG": "C"}
    assert sorted(p.name for p in (tree / "d").iterdir()) == ["kept"] and (tree / "d/kept").read_bytes() == b"2"
    assert not (tree / "gone").exists() and [p.name for p in (tree / "e").iterdir()] == ["new"]
    assert os.readlink(tree / "was-dir") == "d"
    with pytest.raises(images.ImageError, match="holds something else"):
        _unpack(_oci(tmp_path / "s.tar", [low], spoil=True), tmp_path)
    with pytest.raises(images.ImageError, match="no image for linux/"):
        _unpack(_oci(tmp_path / "o.tar", [low], arch="riscv64"), tmp_path)


def test_a_docker_archive_is_read_and_what_is_no_image_is_refused(tmp_path):
    low = _tar(tmp_path / "1.tar", SHELL)
    d = _tar(tmp_path / "d.tar", [("x/layer.tar", low.read_bytes()), ("c.json", b'{"config": {"Env": ["A=1"]}}'),
                                  ("manifest.json", b'[{"Config": "c.json", "Layers": ["x/layer.tar"]}]')])
    tree, env = _unpack(d, tmp_path)
    assert env == {"A": "1"} and (tree / "bin/sh").exists()
    with pytest.raises(images.ImageError, match="no /bin/sh"):
        _unpack(_tar(tmp_path / "n.tar", [("etc", None)]), tmp_path)
    (tmp_path / "t").write_text("not a tar")
    with pytest.raises(images.ImageError, match="not an archive"):
        _unpack(tmp_path / "t", tmp_path)


def test_a_stack_of_trees_reads_as_one_root(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    (a / "usr/bin").mkdir(parents=True)
    (b / "usr/bin").mkdir(parents=True)
    (b / "usr/bin/real").write_text("b")
    (a / "usr/bin/alias").symlink_to("/bin/real")  # through a link only the lower tree has
    (b / "bin").symlink_to("usr/bin")
    (b / "loop").symlink_to("loop")
    trees = [str(a), str(b)]
    assert images.resolve(trees, "bin/alias") == ("usr/bin/real", str(b / "usr/bin/real"))
    assert images.resolve(trees, "../../bin/none") == ("usr/bin/none", None)
    with pytest.raises(OSError):
        images.resolve(trees, "loop")


def test_two_trees_clash_only_where_they_hold_one_path_differently(tmp_path):
    a, b, base = tmp_path / "a", tmp_path / "b", tmp_path / "base"
    for t, own in ((a, "one"), (b, "two")):
        (t / "opt" / own).mkdir(parents=True)
        (t / "opt" / own / "f").write_text(own)
        (t / "etc").mkdir()
        (t / "etc/same").write_text("same")
        (t / "etc/link").symlink_to("same")
    (base / "etc").mkdir(parents=True)
    (base / "etc/same").write_text("the image's")
    assert list(images.clashes(str(a), str(b))) == []
    # what a tree is over the one below it, by the shallowest path that says it
    assert list(images.holds(str(a), [str(base)])) == [("etc/link", "new"), ("etc/same", "changed"), ("opt", "new")]
    (b / "etc/same").write_text("other")
    (b / "opt/one").write_text("a file where the other has a directory")
    assert list(images.clashes(str(a), str(b))) == ["etc/same", "opt/one"]


def test_what_a_build_leaves_of_itself_is_no_part_of_a_unit(tmp_path):
    a, b, out = tmp_path / "a", tmp_path / "b", tmp_path / "out"
    kept = ("var/cache/fontconfig/x", "var/lib/dpkg/status", "var/log/apt")
    for t in (a, b):
        for f in ("var/log/apt/eipp.log.xz", "var/log/dpkg.log", "var/cache/apt/pkgcache.bin", "var/lib/apt/lists/x", "tmp/x", *kept[:1]):
            (t / f).parent.mkdir(parents=True, exist_ok=True)
            (t / f).write_text(f"{t.name} {f}")
        (t / "var/lib/dpkg").mkdir()
        (t / "var/lib/dpkg/status").write_text("the same")
    assert list(images.clashes(str(a), str(b))) == []
    (b / "var/lib/dpkg/status").write_text("another")  # the packages a system has are no trace
    assert list(images.clashes(str(a), str(b))) == ["var/lib/dpkg/status"]
    images.sweep(str(a))
    assert sorted(str(p.relative_to(a)) for p in a.rglob("*") if p.is_file()) == sorted(kept[:2]) and (a / kept[2]).is_dir()
    # a script may have put a link in its place, which leads out of the tree
    (out / "log").mkdir(parents=True)
    (out / "log/keep").write_text("the host's")
    shutil.rmtree(b / "var/log")
    (b / "var/log").symlink_to(out / "log")
    shutil.rmtree(b / "tmp")
    (b / "tmp").symlink_to(out)
    images.sweep(str(b))
    assert (out / "log/keep").exists()


# ── an image that runs ───────────────────────────────────────────────────


@pytest.fixture(scope="module")
def rootfs(tmp_path_factory):
    """A root filesystem's tar: the shell and commands of TOOLS with the libraries they load."""
    at = tmp_path_factory.mktemp("rootfs")
    tree = at / "tree"
    for d in ("usr/bin", "etc", "usr/share/this", "tmp", "proc", "dev"):
        (tree / d).mkdir(parents=True)
    (tree / "bin").symlink_to("usr/bin")
    (tree / "usr/share/this/mark").write_text(MARK)
    (tree / "etc/gone").write_text("a layer removes this")
    (tree / "etc/passwd").write_text("root:x:0:0:root:/root:/bin/sh\nubuntu:x:1000:1000::/home/ubuntu:/bin/sh\n")

    def bring(src: str, dst: str) -> None:
        p = tree / dst.lstrip("/")
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            shutil.copy2(os.path.realpath(src), p)

    for name in TOOLS:
        src = shutil.which(name, path=sandbox.HOST_PATH)
        assert src, name
        bring(src, f"usr/bin/{name}")
        said = subprocess.run(["ldd", os.path.realpath(src)], capture_output=True, text=True, env={}).stdout
        for lib in re.findall(r"(/\S+) \(0x", said):
            bring(lib, lib)
    out = at / "rootfs.tar"
    with tarfile.open(out, "w") as tf:
        tf.add(tree, ".")
    return out


@pytest.fixture
def box(tmp_path, rootfs):
    store = LayerStore(tmp_path / "shared")
    store.import_image("small", rootfs, description="a shell")

    def run(script, *, timeout=30, **spec):
        n = time.monotonic_ns()
        for d in ("root", "work"):
            (tmp_path / f"{d}-{n}").mkdir()
        s = sandbox.Spec(argv=["/bin/sh", "-c", script], root=str(tmp_path / f"root-{n}"), work=str(tmp_path / f"work-{n}"),
                         base=store.base_path("small"), timeout=timeout, **spec)
        (tmp_path / "spec.json").write_text(s.to_json())
        p = subprocess.run(sandbox.command(str(tmp_path / "spec.json")), capture_output=True, text=True, timeout=timeout + 30)
        return p.returncode, p.stdout, p.stderr

    run.store, run.tree = store, Path(store.base_path("small"))
    return run


@needs_sandbox
def test_a_containers_root_is_the_images_and_only_the_images(box, tmp_path):
    code, out, err = box("""
        cat /usr/share/this/mark; id -u; id -un; cat /etc/hostname
        ls / ; echo --
        for d in /usr /etc / /usr/share/this; do touch $d/x 2>/dev/null && echo wrote $d; done
        echo ok > /work/f && echo work; echo ok > /tmp/f && echo tmp
        cp=/work/t; cat /bin/true > $cp; chmod +x $cp; $cp 2>/dev/null; echo built=$?
    """)
    assert code == 0, err
    head, rest = out.split("--\n")
    assert head.startswith(MARK + "1000\nagent\nsandbox\n")
    assert set(head.splitlines()[4:]) == {"bin", "dev", "etc", "proc", "root", "run", "tmp", "usr", "work"} | (
        {"lib64"} if (box.tree / "lib64").exists() else set()) | ({"lib"} if (box.tree / "lib").exists() else set())
    assert "wrote" not in rest and "work\ntmp\n" in rest and "built=126" in rest  # nothing written runs, either


@needs_sandbox
def test_with_an_upper_the_whole_root_is_the_runs_and_the_image_stays_as_it_was(box, tmp_path):
    before = sorted(str(p) for p in box.tree.rglob("*"))
    up = tmp_path / "upper"
    code, out, err = box("""
        echo mine > /usr/share/this/mark; cat /usr/share/this/mark; rm /etc/gone; mkdir -p /srv/a && echo made
        cat /bin/true > /usr/bin/t && chmod +x /usr/bin/t && t && echo ran
        touch /proc/sys/kernel/hostname 2>/dev/null; echo x > /proc/sys/kernel/hostname 2>/dev/null || echo proc-ro
        cat /proc/keys; ls /dev/pts; test -c /dev/ptmx && echo pty
    """, upper=str(up), work_exec=True)
    assert code == 0, err
    assert out.split() == ["mine", "made", "ran", "proc-ro", "ptmx", "pty"]
    assert (box.tree / "usr/share/this/mark").read_text() == MARK and (box.tree / "etc/gone").exists()
    assert sorted(str(p) for p in box.tree.rglob("*")) == before
    kept = {str(p.relative_to(up / "root")) for p in (up / "root").rglob("*")}
    # what the run changed, and none of the places the launcher mounts on
    assert kept == {"usr", "usr/share", "usr/share/this", "usr/share/this/mark", "usr/bin", "usr/bin/t", "etc", "etc/gone",
                    "srv", "srv/a"}
    code, out, _ = box("cat /usr/share/this/mark; test -e /etc/gone || echo gone; t && echo ran", upper=str(up), work_exec=True)
    assert out.split() == ["mine", "gone", "ran"]  # kept from call to call where the upper is


@needs_sandbox
def test_a_containers_network_is_its_own(box):
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(4)
    port = listener.getsockname()[1]
    try:
        code, out, err = box(f"exec bash -c '(exec 3<>/dev/tcp/127.0.0.1/{port}) 2>/dev/null && echo reached || echo alone'")
        assert (code, out) == (0, "alone\n"), err
        code, _, err = box("true", network=True)
        assert code == 125 and "a network of its own" in err
    finally:
        listener.close()


@needs_sandbox
def test_more_layers_than_one_mount_takes_are_refused_with_the_reason(box, tmp_path):
    trees = []
    for i in range(60):
        t = tmp_path / f"{'layer' * 12}-{i}"
        (t / "etc").mkdir(parents=True)
        trees.append(str(t))
    code, _, err = box("true", layers=trees)
    assert code == 125 and "more than one mount takes" in err


# ── through the policies ─────────────────────────────────────────────────


@pytest.fixture
def opened(tmp_path, monkeypatch):
    """Opens the store of a user of the server (its images are in shared/, when it has any)."""
    monkeypatch.setenv("RHB_RUNNER", "inprocess")
    monkeypatch.setenv("RHB_SANDBOX_SYSTEM_LAYERS", str(tmp_path / "shared"))
    hb = Handbook(tmp_path / "u.db")
    cap_api.configure(lambda: hb, threading.RLock())
    cap_api._spaces.clear()
    yield cap_api.W
    for runner, _ in cap_api._runners.values():
        runner.close()
    cap_api._runners.clear()


@pytest.fixture
def ws(tmp_path, rootfs, opened):
    LayerStore(tmp_path / "shared").import_image("small", rootfs, description="a shell")
    return opened()


def _built(ws, name):
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        with cap_api._lock:  # the runner's thread is on the same connection
            a = ws.caps.get("layer", name)["attrs"]
        if a.get("building") is None:
            return a
        time.sleep(0.1)
    raise AssertionError(f"layer {name} did not build")


def test_a_policys_image_is_the_users_grant_and_takes_the_place_of_its_commands(ws):
    assert "PROPOSED" in cap_api.cap("add", kind="policy", name="box", spec={"image": "sys:small", "egress": ["pypi"]})
    ws.caps.approve("policy", "box", 1, actor="user")
    a = ws.policy("box")["attrs"]
    assert a["image"] == "sys:small" and a["commands"] == ["*"]  # what the runner reads
    # what is kept says nothing of the host: which of its commands, its network, its ports
    assert not {"commands", "network", "ports"} & set(ws.caps.version(ws.caps.get("policy", "box"))["spec"])
    with pytest.raises(KernelError, match="a network of its own"):
        ws.set_policy("box", actor="user", network=True)
    with pytest.raises(KernelError, match="no image 'sys:none'; there are sys:small"):
        ws.set_policy("box", actor="user", image="sys:none")
    with pytest.raises(KernelError, match="not a command of policy 'box': python3"):  # the image holds none
        cap_api.cap("add", kind="script", name="py", spec={"policy": "box", "interpreter": "python3"}, body="1\n")
    assert ws.policy("default")["attrs"]["image"] == ws.policy("dev")["attrs"]["image"] == "sys:small"  # a new store's
    assert "image: sys:small" in cap_api.policy_text(ws, "box")


def test_once_the_server_has_an_image_nothing_new_stands_on_the_host(tmp_path, rootfs, opened):
    ws = opened()
    ws.set_policy("old", actor="user", commands=["sh", "cat"], network=True, ports=[443])
    ws.set_policy("default", actor="user", timeout=60)  # the user's own from here on: it stays where it stands
    assert ws.policy("default")["attrs"]["image"] == "host"
    LayerStore(tmp_path / "shared").import_image("small", rootfs)
    # what stood before stands, and is changed where it stands
    ws.set_policy("old", actor="user", commands=["sh"], timeout=60)
    assert (a := ws.policy("old")["attrs"])["image"] == "host" and a["commands"] == ["sh"] and a["ports"] == [443]
    assert ws.caps.review_now("policy", "old", actor="user")== "policy old: renewed"
    out = cap_api.cap("add", kind="policy", name="mine")  # against a default on the host it is the user's to grant
    assert "PROPOSED" in out and "a container on image sys:small" in out
    with pytest.raises(KernelError, match="a new policy is a container on it .image sys:small"):
        ws.set_policy("new", actor="user", image="host", commands=["sh"])
    with pytest.raises(KernelError, match="a layer is built under a policy on it .sys:small"):
        cap_api.cap("add", kind="layer", name="hosts", spec={"policy": "old"}, body="mkdir -p /opt/x\n")
    ws.set_policy("new", actor="user")  # no image named: the server's
    assert ws.policy("new")["attrs"]["image"] == "sys:small"
    # moved, it does not come back
    ws.set_policy("old", actor="user", image="sys:small", network=False)
    assert "ports" not in ws.caps.version(ws.caps.get("policy", "old"))["spec"]
    with pytest.raises(KernelError, match="a new policy is a container"):
        ws.set_policy("old", actor="user", image="host")


@needs_sandbox
def test_units_are_chosen_in_no_order_and_two_that_disagree_are_not_chosen_together(ws):
    ws.set_policy("box", actor="user", image="sys:small", exec_work=True)
    for name, script, parents in (("one", "mkdir -p /opt/one /etc/u; echo one > /opt/one/f; echo same > /etc/u/s", []),
                                  ("two", "mkdir -p /opt/two /etc/u; echo two > /opt/two/f; echo same > /etc/u/s", []),
                                  ("odd", "mkdir -p /opt/one; echo odd > /opt/one/f", []),
                                  ("over", "echo over > /opt/one/f", ["one"])):
        cap_api.cap("add", kind="layer", name=name, spec={"policy": "box", "parents": parents}, body=script + "\n")
        assert (a := _built(ws, name)).get("built") == 1, a.get("build_error")
    ws.set_policy("both", actor="user", image="sys:small", layers=["two", "one"])
    assert ws.policy("both")["attrs"]["layers"] == ["one@1", "two@1"]  # one way of writing it
    with pytest.raises(CapError, match="layers odd@1 and one@1 both hold /opt/one/f, and differently"):
        ws.set_policy("both", actor="user", layers=["one", "odd"])
    # one built over the other: they go together, and what was built over is above, whichever is named first
    for order in (["one", "over"], ["over", "one"]):
        ws.set_policy("both", actor="user", layers=order)
        cap_api.cap("add" if order[0] == "one" else "update", kind="script", name="see", spec={"policy": "both"}, body="cat /opt/one/f\n")
        assert "\nover" in (out := cap_api.run("see", wait=30)), out
    assert ws.layer_store().resolve(["one.v1", "two.v1", "over.v1"])[1] == ["two.v1", "over.v1", "one.v1"]


@needs_sandbox
def test_a_script_runs_in_the_container_and_its_root_goes_with_it(ws):
    ws.set_policy("box", actor="user", image="sys:small", exec_work=True)
    cap_api.cap("add", kind="script", name="look", spec={"policy": "box"},
                body="cat /usr/share/this/mark; test -e /usr/bin/left && echo left; echo x > /usr/bin/left && echo wrote\n")
    for _ in range(2):  # each run starts from the image
        out = cap_api.run("look", wait=30)
        assert MARK.strip() in out and "wrote" in out and "left" not in out.replace("/left", ""), out
    deadline = time.monotonic() + 10  # the answer does not wait for its folder to be cleared
    while (left := list((ws.base / "jobs").iterdir())) and time.monotonic() < deadline:
        time.sleep(0.02)
    assert left == []
    ws.set_policy("box", actor="user", exec_work=False)
    out = cap_api.run("look", wait=30)
    assert "wrote" not in out and "Read-only file system" in out


@needs_sandbox
def test_the_users_folders_are_mounted_in_the_container_where_the_policy_says(ws, tmp_path, monkeypatch):
    mine = tmp_path / "data" / ws.owner / "workspace"
    (mine / "deep").mkdir(parents=True)
    (mine / "f").write_text("the user's\n")
    monkeypatch.setenv("RHB_SANDBOX_MOUNTS", str(tmp_path / "data" / "{user}"))
    src = str(tmp_path / "data" / "{user}" / "workspace")
    ws.set_policy("box", actor="user", image="sys:small", exec_work=True, mounts=[
        {"source": src, "target": "/Workspace", "rw": True}, {"source": src, "target": "/data/me/workspace", "rw": False}])
    cap_api.cap("add", kind="script", name="there", spec={"policy": "box"}, body="cat /Workspace/f; echo new > /Workspace/deep/g\n"
                "cat /data/me/workspace/deep/g; touch /data/me/workspace/h 2>/dev/null || echo read-only\n")
    out = cap_api.run("there", wait=30)
    assert "the user's\nnew\nread-only" in out, out
    assert (mine / "deep/g").read_text() == "new\n" and not (mine / "h").exists()


@needs_sandbox
def test_a_layer_on_an_image_keeps_whatever_it_changed_and_stands_on_that_image_only(ws, rootfs):
    ws.set_policy("box", actor="user", image="sys:small", exec_work=True)
    cap_api.cap("add", kind="layer", name="low", spec={"policy": "box", "env": {"PATH": "/srv/low:$PATH"}},
                body="rm /etc/gone; mkdir -p /srv/low; echo '#!/bin/sh\necho of low' > /srv/low/hi; chmod 755 /srv/low/hi\n")
    assert (a := _built(ws, "low")).get("built") == 1, a.get("build_error")
    lay = ws.layer_store().get("low.v1")
    tree = ws.layer_store().tree("low.v1")
    assert lay.base == "sys:small" and sorted(p.name for p in tree.iterdir()) == ["etc", "srv"]
    cap_api.cap("add", kind="layer", name="high", spec={"policy": "box", "parents": ["low"]}, body="hi > /srv/said\n")  # by its name
    assert (a := _built(ws, "high")).get("built") == 1, a.get("build_error")
    ws.set_policy("both", actor="user", image="sys:small", layers=["high"])
    cap_api.cap("add", kind="script", name="see", spec={"policy": "both", "requires": ["hi"]},
                body="cat /srv/said; hi; test -e /etc/gone || echo gone\n")
    out = cap_api.run("see", wait=30)
    assert out.count("of low") == 2 and "gone" in out, out
    # another image: neither the layer nor what it was built on moves along
    LayerStore(ws.layer_store().system.root).import_image("other", rootfs)
    with pytest.raises(CapError, match="built on image sys:small, not on image sys:other"):
        ws.set_policy("box", actor="user", image="sys:other", layers=["low"])
    ws.set_policy("box", actor="user", image="sys:other")
    assert ws.caps.version(ws.caps.get("layer", "low"))["spec"]["image"] == "sys:small"


@needs_sandbox
def test_a_build_keeps_the_end_of_what_it_said_however_much_it_complained(tmp_path, rootfs):
    store = LayerStore(tmp_path / "shared")
    store.import_image("small", rootfs)
    _, code, out = store.build("loud", "i=0; while [ $i -lt 3000 ]; do echo complaint-$i >&2; i=$((i+1)); done; echo smoke ok; mkdir -p /srv/x\n",
                               base="small")
    assert code == 0 and "smoke ok" in out and "complaint-2999" in out and "complaint-0\n" not in out
    assert "characters before this" in out


@needs_sandbox
def test_a_layer_from_before_the_image_stands_on_the_host_only(tmp_path, rootfs, opened):
    ws = opened()
    cap_api.cap("add", kind="layer", name="hosts", body="mkdir -p /opt/x\n")
    assert _built(ws, "hosts").get("built") == 1
    LayerStore(tmp_path / "shared").import_image("small", rootfs)
    with pytest.raises(CapError, match="built on the host's userland, not on image sys:small"):
        ws.set_policy("both", actor="user", layers=["hosts"])


@needs_sandbox
def test_a_container_reaches_out_through_the_relay(ws, monkeypatch):
    monkeypatch.setattr(egress, "ALLOW_PRIVATE", True)
    ws.set_policy("box", actor="user", image="sys:small", egress=["web"])
    cap_api.cap("add", kind="script", name="ask", spec={"policy": "box", "interpreter": "bash"}, body=r"""
echo "$HTTPS_PROXY"
exec 3<>/dev/tcp/127.0.0.1/3128; printf 'CONNECT localhost:443 HTTP/1.1\r\n\r\n' >&3; read -r line <&3; echo "$line"
exec 3<>/dev/tcp/127.0.0.1/3128; printf 'CONNECT localhost:80 HTTP/1.1\r\n\r\n' >&3; read -r line <&3; echo "$line"
""")
    out = cap_api.run("ask", wait=30)
    assert "http://127.0.0.1:3128" in out and "200 Connection Established" in out and "403 Forbidden" in out, out


def test_the_web_profile_is_every_name_at_a_public_address():
    rules = egress.Rules(allow=[("*", (443,))])
    assert egress.host_ok("*") and rules.admits("example.org", 443) and not rules.admits("example.org", 80)
    assert not egress.host_ok("*.") and not egress.public("10.0.0.1")


# ── the administrator's terminal ─────────────────────────────────────────


def test_images_are_brought_in_listed_and_removed_from_the_terminal(tmp_path, rootfs, monkeypatch, capsys):
    data = tmp_path / "data"
    (data / "users").mkdir(parents=True)
    Handbook(data / "users" / "moon.db")
    at = ["--data-dir", str(data)]
    sha = hashlib.sha256(rootfs.read_bytes()).hexdigest()
    assert cli.main(["images", "import", "small", str(rootfs), *at, "--sha256", "0" * 64]) == 1
    assert "not the one asked for" in capsys.readouterr().err
    with open(rootfs, "rb") as f:
        monkeypatch.setattr(sys, "stdin", type("In", (), {"buffer": f}))
        assert cli.main(["images", "import", "small", "-", *at, "--sha256", sha, "--description", "a shell"]) == 0
    assert cli.main(["images", "import", "small", str(rootfs), *at]) == 1  # never changed under its name
    capsys.readouterr()
    assert cli.main(["images", "list", *at]) == 0
    assert "sys:small" in (said := capsys.readouterr().out) and "a shell" in said and sha[:12] in said
    store = LayerStore(data / "layers")
    assert [p.name for p in store.root.iterdir()] == ["images"] and [p.name for p in (store.root / "images").iterdir()] == ["small"]
    from refhandbook.agents.workspace import Workspace

    ws = Workspace(Handbook(data / "users" / "moon.db"))
    ws.set_policy("box", actor="user", image="sys:small")
    assert cli.main(["images", "remove", "small", *at]) == 1 and "moon uses image 'small': box" in capsys.readouterr().err
    for name in ws.policies():
        ws.caps.remove("policy", name, actor="user")
    assert cli.main(["images", "remove", "small", *at]) == 0 and store.images() == []
    with pytest.raises(LayerError, match="there is none"):
        store.image("small")


@needs_sandbox
def test_the_servers_layers_are_built_on_an_image_and_dev_follows_them(tmp_path, rootfs, monkeypatch, capsys):
    monkeypatch.setenv("RHB_RUNNER", "inprocess")
    data, recipes = tmp_path / "data", tmp_path / "recipes"
    (data / "users").mkdir(parents=True)
    recipes.mkdir()
    Handbook(data / "users" / "moon.db")
    (recipes / "recipes.toml").write_text('[tool]\ndescription = "a tool"\n')
    (recipes / "tool.sh").write_text("mkdir -p /usr/local/bin; echo '#!/bin/sh' > /usr/local/bin/tool; chmod 755 /usr/local/bin/tool\n")
    at = ["--data-dir", str(data)]
    assert cli.main(["images", "import", "small", str(rootfs), *at]) == 0
    assert cli.main(["layers", "build", *at, "--recipes", str(recipes), "--image", "host"]) == 2
    assert cli.main(["layers", "build", *at, "--recipes", str(recipes)]) == 0, capsys.readouterr().err  # on the image
    from refhandbook.agents.workspace import Workspace

    dev = Workspace(Handbook(data / "users" / "moon.db")).policy("dev")["attrs"]
    assert (dev["image"], dev["layers"], dev["commands"]) == ("sys:small", ["sys:tool@1"], ["*"])
    assert cli.main(["layers", "list", *at, "--recipes", str(recipes)]) == 0 and "(image small)" in capsys.readouterr().out
    assert cli.main(["images", "remove", "small", *at]) == 1  # the user's dev stands on it


def test_the_terminal_gives_everyone_a_users_units_and_takes_one_back(tmp_path, rootfs, monkeypatch, capsys):
    from refhandbook.agents.workspace import Workspace

    data = tmp_path / "data"
    (data / "users").mkdir(parents=True)
    at = ["--data-dir", str(data)]
    assert cli.main(["images", "import", "small", str(rootfs), *at]) == 0
    open_ = lambda uid: Workspace(Handbook(data / "users" / f"{uid}.db"))  # noqa: E731
    moon = open_("moon")
    open_("ann")
    for name in ("one", "two"):
        d = moon.layer_store().root / "layers" / f"{name}.v3"
        (d / "tree/opt" / name).mkdir(parents=True)
        (d / "tree/opt" / name / "f").write_text(name)
        (d / "layer.json").write_text(json.dumps({"name": f"{name}.v3", "base": "sys:small", "parents": [], "description": name,
                                                  "created": "2026-12-05T00:00:00+0900", "network": False}))
        rec, _ = moon.caps.add("layer", name, spec={"policy": "dev"}, body="true\n", actor="user")
        moon.g.update_node(rec["id"], actor="kernel", attrs={"built": 3, "building": None})
    moon.set_policy("dev", actor="user", layers=["one", "two"])
    assert cli.main(["layers", "share", *at]) == 1 and "no such store (there: ann, moon)" in capsys.readouterr().err
    assert cli.main(["layers", "share", "--from", "moon", *at]) == 0  # none named: what their development container stacks
    out = capsys.readouterr().out
    assert "one@3 → sys:one@3" in out and "ann: dev stacks sys:one@3 sys:two@3" in out and "moon: dev stacks one@3 two@3" in out
    # one that does not go keeps none of the others back, and what did not go is said last
    assert cli.main(["layers", "share", "nope", "two", "--from", "moon", *at]) == 1
    said = capsys.readouterr()
    assert "two → sys:two@3" in said.out and said.err.startswith("not given: nope: ")
    # a recipe does not take the place of what a user gave, and says what gives a user's
    book = tmp_path / "recipes"
    book.mkdir()
    (book / "recipes.toml").write_text('[one]\ndescription = "another one"\n')
    build = ["layers", "build", *at, "--recipes", str(book)]
    assert cli.main(build) == 0 and "one: the server has moon/one.v3 by this name, which stays" in capsys.readouterr().out
    assert cli.main([*build, "one"]) == 2 and "layers remove one" in capsys.readouterr().err
    assert cli.main([*build, "--from", "moon"]) == 2 and "layers share --from moon" in capsys.readouterr().err
    # one a user chose by name is not taken from under them; one only the server gives goes, and everyone lets go of it
    ann = open_("ann")
    ann.set_policy("box", actor="user", layers=["sys:one"])
    assert cli.main(["layers", "remove", "one", *at]) == 1 and "still used, so it stays: one.v3" in capsys.readouterr().err
    assert open_("ann").policy("dev")["attrs"]["layers"] == ["sys:one@3", "sys:two@3"]
    assert cli.main(["layers", "remove", "sys:two@3", *at]) == 0 and "sys:two@3 removed" in capsys.readouterr().out
    assert open_("ann").policy("dev")["attrs"]["layers"] == ["sys:one@3"]
    assert (moon.layer_store().root / "layers/two.v3/tree/opt/two/f").read_text() == "two"  # its maker's stays
    assert cli.main(["layers", "remove", "two", *at]) == 1 and "the server has no unit two" in capsys.readouterr().err
