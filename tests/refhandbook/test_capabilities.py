"""Capability records end to end: the user's data mounted into the sandbox, layers the model builds
and a policy stacks, rule proposals as rule records, and the registry's own rules (ownership,
versions, approval of what widens a grant)."""

import contextlib
import threading
import time

import pytest

from refhandbook import Handbook, cap_api
from refhandbook.agents import sandbox
from refhandbook.kernel import capabilities
from refhandbook.agents.workspace import WorkspaceError
from refhandbook.kernel.graph import Forbidden, KernelError

USERNS = dict((n, ok) for n, ok, _ in sandbox.check()).get("user namespaces", False)
needs_sandbox = pytest.mark.skipif(not USERNS, reason="user namespaces are not available here")


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setenv("RHB_RUNNER", "inprocess")
    hb = Handbook(tmp_path / "u.db")
    cap_api.configure(lambda: hb, threading.RLock())
    cap_api._spaces.clear()
    yield cap_api.W()
    for runner, _ in cap_api._runners.values():
        runner.close()
    cap_api._runners.clear()


@pytest.fixture
def data(tmp_path, monkeypatch, ws):
    root = tmp_path / "data"
    mine = root / ws.owner / "papers"
    mine.mkdir(parents=True)
    (mine / "a.txt").write_text("from the user's data\n")
    (root / "someone-else").mkdir()
    monkeypatch.setenv("RHB_SANDBOX_MOUNTS", str(root / "{user}"))
    return root


def test_a_mount_is_the_users_grant_under_the_servers_roots(ws, data, monkeypatch):
    src = str(data / "{user}" / "papers")
    out = cap_api.cap("add", kind="policy", name="papers", spec={"mounts": [{"source": src, "target": "/data"}]})
    assert "PROPOSED" in out and "mount" in out  # the model asks; the user decides
    with pytest.raises(KernelError, match="not in a directory you may mount from"):
        ws.set_policy("x", actor="user", mounts=[{"source": str(data / "someone-else"), "target": "/data"}])
    with pytest.raises(KernelError, match="mount target"):
        ws.set_policy("x", actor="user", mounts=[{"source": src, "target": "/usr/local"}])
    monkeypatch.delenv("RHB_SANDBOX_MOUNTS")  # unset: only /home/<user>
    with pytest.raises(KernelError, match="not in a directory you may mount from"):
        ws.set_policy("x", actor="user", mounts=[{"source": src, "target": "/data"}])


@needs_sandbox
def test_a_mounted_directory_is_read_only_unless_granted_rw(ws, data):
    src = str(data / "{user}" / "papers")
    ws.set_policy("papers", actor="user", mounts=[{"source": src, "target": "/data"}])
    cap_api.cap("add", kind="script", name="peek", spec={"policy": "papers"},
                body="cat /data/a.txt; echo x > /data/b.txt && echo wrote || echo refused\n")
    out = cap_api.run("peek", wait=30)
    assert "from the user's data" in out and "refused" in out
    ws.set_policy("papers", actor="user", mounts=[{"source": src, "target": "/data", "rw": True}])
    out = cap_api.run("peek", wait=30)
    assert "wrote" in out and (data / ws.owner / "papers" / "b.txt").read_text() == "x\n"


@pytest.fixture
def offered(tmp_path, monkeypatch, ws):
    """Two directories offered by name, one of them read-only, and nothing around them."""
    home = tmp_path / "home" / ws.owner / "data"
    (home / "2024").mkdir(parents=True)
    (home / "2024" / "a.txt").write_text("named\n")
    corpus = tmp_path / "srv" / "arxiv"
    corpus.mkdir(parents=True)
    (tmp_path / "home" / ws.owner / "secret").mkdir()
    (home / "out").symlink_to(tmp_path / "home" / ws.owner / "secret")
    monkeypatch.setenv("RHB_SANDBOX_MOUNTS", f"{tmp_path}/home/{{user}}/data=data, {corpus}=arxiv:ro")
    return tmp_path


def test_a_mount_names_an_offered_directory_and_a_path_inside_it(ws, offered, monkeypatch):
    from refhandbook.agents.capkinds import mount_resolve, mount_roots

    assert [(r.name, r.ro) for r in mount_roots(ws)] == [("data", False), ("arxiv", True)]
    ws.set_policy("x", actor="user", mounts=[{"source": "data/2024", "target": "/mnt/papers"},
                                             {"source": "arxiv", "target": "/corpus"}])
    assert mount_resolve(ws, "data/2024")[0] == str(offered / "home" / ws.owner / "data" / "2024")
    # the older form, a host path inside an offered directory, still works
    ws.set_policy("y", actor="user", mounts=[{"source": str(offered / "home" / "{user}" / "data"), "target": "/d"}])
    for source, match in (("data/../secret", "no '..'"), ("data/out", "leads outside"), ("home", "write the directory's path"),
                          (str(offered / "home" / ws.owner / "secret"), "not in a directory you may mount from"),
                          ("data/nope", "not a directory")):
        with pytest.raises(KernelError, match=match):
            ws.set_policy("z", actor="user", mounts=[{"source": source, "target": "/d"}])
    with pytest.raises(KernelError, match="read-only"):
        ws.set_policy("z", actor="user", mounts=[{"source": "arxiv", "target": "/d", "rw": True}])
    for bad in ("relative=data", "/x=", "/x=a b", "/x=a:rw", "/x=a,/y=a"):
        monkeypatch.setenv("RHB_SANDBOX_MOUNTS", bad)
        with pytest.raises(KernelError, match="mount settings are invalid") as e:
            mount_roots(ws)
        assert "RHB_" not in str(e.value) and "/" not in str(e.value)  # the setting and paths: the log's


@needs_sandbox
def test_a_named_mount_shows_only_its_sub_path_and_a_read_only_offer_stays_so(ws, offered, monkeypatch):
    ws.set_policy("papers", actor="user", mounts=[{"source": "data/2024", "target": "/mnt/papers", "rw": True}])
    cap_api.cap("add", kind="script", name="peek", spec={"policy": "papers"},
                body="cat /mnt/papers/a.txt; ls -a /mnt /mnt/papers\n")
    out = cap_api.run("peek", wait=30)
    # only data/2024 is there: not data/ itself, its symlink out, or the directory beside it
    assert "named" in out and "a.txt" in out and "secret" not in out and "out" not in out.replace("stdout", "")
    # the administrator now offers it read-only: the rw grant no longer runs
    monkeypatch.setenv("RHB_SANDBOX_MOUNTS", f"{offered}/home/{{user}}/data=data:ro")
    out = cap_api.run("peek", wait=30)
    assert "offered read-only" in out


def _wait_built(ws, name, timeout=120):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with cap_api._lock:
            a = ws.caps.get("layer", name)["attrs"]
        if a.get("built") == a.get("version") or a.get("build_error"):
            return a
        time.sleep(0.3)
    raise AssertionError(f"layer {name} did not build")


@needs_sandbox
def test_a_layer_the_model_builds_brings_binaries_a_policy_stacks(ws):
    build = ("mkdir -p /usr/local/bin\n"
             "printf '#!/bin/sh\\necho hello from the layer \"$@\"\\n' > /usr/local/bin/hello\n"
             "chmod 755 /usr/local/bin/hello\n")
    ws.set_policy("builder", actor="user", commands=["sh", "mkdir", "printf", "chmod"])
    out = cap_api.cap("add", kind="layer", name="greeter", body=build,
                      spec={"policy": "builder", "description": "a hello tool"})
    assert "v1 added" in out  # a build runs under a policy already granted: nothing to ask for
    a = _wait_built(ws, "greeter")
    assert a.get("built") == 1, a.get("build_error")
    out = cap_api.cap("add", kind="policy", name="greet", spec={"layers": ["greeter"], "commands": ["sh", "hello"]})
    assert "PROPOSED" in out and "layers greeter" in out
    ws.caps.approve("policy", "greet", 1, actor="user")
    cap_api.cap("add", kind="script", name="say", spec={"policy": "greet", "requires": ["hello"]}, body="hello world\n")
    out = cap_api.run("say", wait=30)
    assert "hello from the layer world" in out, out
    # a layer's build is held to its policy: what that policy does not show, the build cannot run
    cap_api.cap("add", kind="layer", name="nochmod", body="touch /usr/local/x; chmod 755 /usr/local/x\n")
    assert "chmod" in (_wait_built(ws, "nochmod").get("build_error") or "")
    # a new build does not reach a policy until a new version of the policy pins it, which the user approves
    cap_api.cap("update", kind="layer", name="greeter", body=build.replace("from the layer", "from build two"))
    assert _wait_built(ws, "greeter")["built"] == 2
    assert "hello from the layer world" in cap_api.run("say", wait=30)
    out = cap_api.cap("update", kind="policy", name="greet", spec={"layers": ["greeter@2"]})
    assert "PROPOSED" in out and "greeter@2" in out
    # a policy with every command: no command view, the layer's binaries on the PATH
    ws.set_policy("open", actor="user", commands=["*"], layers=["greeter"])
    assert ws.policy("open")["attrs"]["layers"] == ["greeter@2"]
    cap_api.cap("add", kind="script", name="say2", spec={"policy": "open"}, body="hello again\n")
    assert "hello from build two again" in cap_api.run("say2", wait=30)


def test_a_layer_still_building_cannot_be_stacked(ws, monkeypatch):
    monkeypatch.setattr(ws, "on_queue", lambda: None)  # nothing builds it
    cap_api.cap("add", kind="layer", name="slow", body="true\n")
    with pytest.raises(KernelError, match="is not built: it is still building"):
        ws.set_policy("p", actor="user", layers=["slow"])


def test_rule_proposals_are_rule_records(tmp_path):
    from refhandbook.kernel import capkinds, runtime  # noqa: F401

    hb = Handbook(tmp_path / "r.db")
    reg = capabilities.Registry(runtime.attach(hb).g, {"hb": hb})
    reg.add("rule", "rv_says_drops", actor="model", spec={
        "phase": "check", "severity": "block", "message": "{R}: says 'drops'",
        "body": 'rv_says_drops(R) :- w_row(Self, X, R, claim), content(X, C), match(C, "drops").'})
    assert hb._kernel.g.get_rule("rv_says_drops")["applies_to"] == "entry"  # a rule judges a topic
    rec = reg.get("rule", "rv_says_drops")
    assert rec["author"] == "model" and rec["attrs"]["version"] == 1
    assert hb._kernel.g.get_rule("rv_says_drops")["authority"] == "proposed"
    # the model revises it as a new version, and withdraws it
    _, msg = reg.update("rule", "rv_says_drops", spec={"message": "{R}: the word 'drops'"}, actor="model")
    assert "v2 in force" in msg and "Trial" in msg
    assert reg.remove("rule", "rv_says_drops", actor="model", why="not a gap after all").endswith(
        "(its history is kept; restore brings it back)")
    assert hb._kernel.g.get_rule("rv_says_drops")["state"] == "retired"


def test_the_registry_keeps_owners_versions_and_approvals_apart(tmp_path):
    from refhandbook.kernel import capkinds  # noqa: F401
    from refhandbook.kernel import runtime

    hb = Handbook(tmp_path / "k.db")
    reg = capabilities.Registry(runtime.attach(hb).g, {"hb": hb})
    reg.add("card", "disk-full", spec={"title": "Disk full", "condition": "ENOSPC"}, actor="user")
    with pytest.raises(Forbidden, match="the user's"):
        reg.update("card", "disk-full", spec={"title": "x"}, actor="model")
    reg.add("card", "slow-build", spec={"title": "Slow build", "condition": "build over 10 min"}, actor="model")
    assert hb.exists("slow-build")
    _, msg = reg.update("card", "slow-build", spec={"objective": "find the slow step"}, actor="model")
    assert "v2" in msg and hb.get_entry("slow-build")["objective"] == "find the slow step"
    assert [v["version"] for v in reg.history("card", "slow-build")] == [1, 2]
    reg.remove("card", "slow-build", actor="model")
    assert not hb.exists("slow-build")
    rec = reg.get("card", "slow-build")
    events = reg.sweep(now=rec["attrs"]["retired_at"] + capabilities.RETENTION + 1, force=True)
    assert "card slow-build: purged" in events and reg.find("card", "slow-build") is None
    with pytest.raises(KernelError, match="sys-\\* cards come with the server"):
        reg.add("card", "sys-n9", spec={"title": "x"}, actor="model")


# ── the review's findings, one rule each ─────────────────────────────────

def test_nothing_returns_to_force_by_a_path_that_skips_the_widening_check(ws):
    cap_api.cap("add", kind="policy", name="netp", spec={"network": True})
    ws.caps.approve("policy", "netp", 1, actor="user")
    ws.caps.remove("policy", "netp", actor="user")
    with pytest.raises(KernelError, match="retired: restore it"):
        cap_api.cap("update", kind="policy", name="netp", spec={"description": "again"})
    out = cap_api.cap("restore", kind="policy", name="netp")
    assert "PROPOSED" in out and "the network" in out
    with pytest.raises(WorkspaceError, match="no policy 'netp' in force"):
        ws.policy("netp")
    rec = ws.caps.get("policy", "netp")  # the restored proposal is not retired again by a stale date
    assert rec["attrs"]["retire_at"] > time.time() + 86400


def test_a_users_edit_never_carries_the_models_waiting_version(ws):
    cap_api.cap("add", kind="policy", name="mine", spec={"commands": ["sh"], "timeout": 10})
    assert "PROPOSED" in cap_api.cap("update", kind="policy", name="mine", spec={"network": True})
    ws.set_policy("mine", actor="user", memory_mb=1024)
    p = ws.policy("mine")["attrs"]
    assert p["network"] is False and p["memory_mb"] == 1024
    assert not ws.caps.get("policy", "mine")["attrs"].get("pending")


def test_a_new_policy_is_measured_against_the_users_default(ws):
    ws.set_policy("default", actor="user", commands=["sh"], memory_mb=256)
    out = cap_api.cap("add", kind="policy", name="mine", spec={"commands": ["sh", "cat"], "memory_mb": 2048})
    assert "PROPOSED" in out and "commands cat" in out and "memory_mb" in out
    assert "v1 added" in cap_api.cap("add", kind="policy", name="small", spec={"timeout": 5})  # within the default


def test_any_port_survives_later_edits(ws):
    ws.set_policy("web", actor="user", network=True, ports="any")
    ws.set_policy("web", actor="user", description="web access")
    assert ws.policy("web")["attrs"]["ports"] == "any"


def test_a_rule_the_user_approved_is_not_the_models_to_retire(tmp_path):
    from refhandbook.kernel import capkinds, proposals, runtime  # noqa: F401

    hb = Handbook(tmp_path / "k.db")
    g = runtime.attach(hb).g
    reg = capabilities.Registry(g, {"hb": hb})
    reg.add("rule", "my_check", spec={"phase": "check", "message": "{R}",
                                      "body": 'my_check(R) :- w_row(Self, X, R, claim), content(X, C), match(C, "zzz").'},
            actor="model")
    proposals.approve(g, "my_check", proposals.approval_sha(g, "my_check")[:12], actor="user")
    for op in (lambda: reg.remove("rule", "my_check", actor="model"),
               lambda: reg.deprecate("rule", "my_check", actor="model", why="x")):
        with pytest.raises(Forbidden, match="approved by the user"):
            op()
    assert g.get_rule("my_check")["state"] == "active"


def test_a_rejected_version_is_not_proposed_again(ws):
    cap_api.cap("add", kind="policy", name="wide", spec={"network": True})
    ws.caps.reject("policy", "wide", 1, actor="user")
    with pytest.raises(Forbidden, match="rejected this version"):
        cap_api.cap("restore", kind="policy", name="wide")


def test_the_default_removed_by_the_user_stays_removed(ws):
    from refhandbook.agents.workspace import Workspace

    ws.caps.remove("policy", "default", actor="user")
    rec = ws.caps.get("policy", "default")
    ws.caps.sweep(now=rec["attrs"]["retired_at"] + capabilities.RETENTION + 1, force=True)
    assert ws.caps.find("policy", "default") is None
    w = Workspace(ws.hb)
    assert w.caps.find("policy", "default") is None and "default" not in w.policies()


def test_a_card_record_commits_or_rolls_back_with_its_card(ws, monkeypatch):
    from refhandbook.kernel import capkinds

    def boom(*a, **k):
        raise capabilities.CapError("injected")

    monkeypatch.setattr(capkinds.CardKind, "report", boom)
    with pytest.raises(capabilities.CapError, match="injected"):
        ws.caps.add("card", "half", spec={"title": "Half"}, actor="model")
    assert ws.caps.find("card", "half") is None and not ws.hb.exists("half")


def test_a_layer_link_out_of_its_tree_resolves_to_nothing(tmp_path):
    from refhandbook.agents.capkinds import Stack

    tree = tmp_path / "tree"
    (tree / "usr/local/bin").mkdir(parents=True)
    secret = tmp_path / "secret-tool"
    secret.write_text("#!/bin/sh\n")
    secret.chmod(0o755)
    (tree / "usr/local/bin/python3").symlink_to(secret)  # absolute, to a host file
    (tree / "usr/local/bin/rel").symlink_to("../../../../secret-tool")  # relative, climbing out
    (tree / "opt").mkdir()
    (tree / "usr/local/sbin").symlink_to(tmp_path)  # a directory link out of the tree
    for name in ("python3", "rel", "secret-tool"):
        p = Stack("host", [str(tree)], {}).command(name)
        assert p is None or not p[1].startswith(str(tmp_path)), (name, p)
    real = tree / "usr/local/bin/hello"
    real.write_text("#!/bin/sh\n")
    real.chmod(0o755)
    (tree / "usr/local/bin/hi").symlink_to("hello")
    assert Stack("host", [str(tree)], {}).command("hi") == ("/usr/local/bin/hello", str(real))


def test_layer_builds_of_similar_names_are_kept_apart(ws, tmp_path):
    from refhandbook.agents.capkinds import prune_layers

    store = ws.layer_store()
    for d in ("tools.v1", "tools.v1.v1"):
        (store.root / "layers" / d / "tree").mkdir(parents=True)
        (store.root / "layers" / d / "layer.json").write_text(
            '{"name": "%s", "base": "host", "parents": [], "description": "", "created": "", "network": false}' % d)
    assert prune_layers(ws.caps, "tools") == ["tools.v1"]
    assert (store.root / "layers" / "tools.v1.v1").is_dir()


# ── egress: only the protocols the policy names, through the supervisor ──

@pytest.fixture
def upstream(monkeypatch):
    import socket as so

    from refhandbook.agents import egress

    monkeypatch.setattr(egress, "ALLOW_PRIVATE", True)
    monkeypatch.setattr(egress, "host_ok", lambda h: True)  # a loopback name, for the test only
    monkeypatch.setattr(egress, "ALLOW_PLAIN", True)  # the echo server speaks no TLS
    srv = so.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(8)

    def serve():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            data = c.recv(100)
            c.sendall(b"echo:" + data)
            c.close()

    threading.Thread(target=serve, daemon=True).start()
    yield srv.getsockname()[1]
    srv.close()


CLIENT = """import os, socket, sys
host, port = sys.argv[1], int(sys.argv[2])
assert os.environ["HTTPS_PROXY"] == "http://127.0.0.1:3128"
s = socket.create_connection(("127.0.0.1", 3128))
s.sendall(f"CONNECT {host}:{port} HTTP/1.1\\r\\nHost: {host}\\r\\n\\r\\n".encode())
head = s.recv(4096).decode()
print(head.splitlines()[0])
if " 200 " in head:
    s.sendall(b"ping")
    print(s.recv(100).decode())
else:
    print(head.split("\\r\\n\\r\\n", 1)[1].strip())
try:
    socket.create_connection(("127.0.0.1", port), timeout=2)
    print("direct: connected")
except OSError as e:
    print("direct: refused", e.errno)
"""


@needs_sandbox
def test_egress_reaches_only_what_the_policy_names(ws, upstream):
    ws.caps.add("egress", "local", spec={"hosts": ["localhost"], "ports": [upstream]}, actor="user")
    out = cap_api.cap("add", kind="policy", name="fetch", spec={"egress": ["local"], "commands": ["python3"]})
    assert "PROPOSED" in out and "egress local" in out  # reaching out is the user's grant
    ws.caps.approve("policy", "fetch", 1, actor="user")
    cap_api.cap("add", kind="script", name="client", spec={"policy": "fetch", "interpreter": "python3"}, body=CLIENT)
    out = cap_api.run("client", ["localhost", str(upstream)], wait=30)
    assert "HTTP/1.1 200 Connection Established" in out and "echo:ping" in out, out
    assert "direct: refused" in out  # nothing but the relay's port
    out = cap_api.run("client", ["example.com", "443"], wait=30)
    assert "403 Forbidden" in out and "in none of this policy's egress profiles (local)" in out
    logs = [j["attrs"]["egress"] for j in ws.jobs() if j["attrs"].get("egress")]
    refused = [x for x in logs if x["refused"]]
    assert len(logs) == 2 and refused[0]["requests"][0]["host"] == "example.com"
    done = [x for x in logs if not x["refused"]][0]["requests"][0]
    assert done["host"] == "localhost" and done["status"] == "done" and done["down"] == len("echo:ping")


def test_a_models_egress_profile_waits_and_the_known_ones_are_seeded(ws):
    names = {r["attrs"]["name"] for r in ws.caps.list("egress")}
    assert {"pypi", "npm", "crates", "github"} <= names
    out = cap_api.cap("add", kind="egress", name="mirror", spec={"hosts": ["mirror.example.org"]})
    assert "PROPOSED" in out and "hosts mirror.example.org" in out
    with pytest.raises(Forbidden, match="the kernel's"):
        cap_api.cap("update", kind="egress", name="pypi", spec={"hosts": ["evil.example"]})
    dev = ws.policy("dev")["attrs"]  # grants only what the administrator configured: nothing yet
    assert dev["egress"] == [] and dev["exec_work"] is False and dev["commands"] != ["*"]


def test_two_that_open_a_store_at_once_install_a_record_once(tmp_path, monkeypatch):
    """The server and the runner open a person's store at the same moment: whichever is second finds it done."""
    from refhandbook.agents.workspace import Workspace

    monkeypatch.setenv("RHB_RUNNER", "external")
    mine, theirs = (Workspace(Handbook(tmp_path / "u.db")) for _ in range(2))
    spec, tx = {"hosts": ["a.example"]}, mine.g.tx

    @contextlib.contextmanager
    def after_the_other():  # between the look and the write
        monkeypatch.setattr(mine.g, "tx", tx)
        assert theirs.caps.seed("egress", "late", spec=spec) is True
        with tx():
            yield
    monkeypatch.setattr(mine.g, "tx", after_the_other)
    assert mine.caps.seed("egress", "late", spec=spec) is False
    assert [r["attrs"]["name"] for r in mine.caps.list("egress")].count("late") == 1


def test_the_dev_policy_follows_the_servers_configuration(ws, monkeypatch):
    from refhandbook.agents.workspace import Workspace

    monkeypatch.setenv("RHB_SANDBOX_EGRESS", "pypi npm nonsense")
    monkeypatch.setenv("RHB_SANDBOX_DEV_EXEC", "1")
    dev = Workspace(ws.hb).policy("dev")["attrs"]
    assert dev["egress"] == ["npm", "pypi"] and dev["exec_work"] is True and dev["commands"] == ["*"]
    ws.set_policy("dev", actor="user", egress=["pypi"])  # the user's edit: the kernel no longer moves it
    monkeypatch.delenv("RHB_SANDBOX_EGRESS")
    assert Workspace(ws.hb).policy("dev")["attrs"]["egress"] == ["pypi"]


@needs_sandbox
def test_the_servers_layers_are_built_once_and_every_users_dev_policy_stacks_them(tmp_path, monkeypatch, capsys):
    from refhandbook import cli

    monkeypatch.setenv("RHB_RUNNER", "inprocess")
    rec = tmp_path / "recipes"
    rec.mkdir()
    (rec / "recipes.toml").write_text(
        '[base]\ndescription = "a tool"\nenv = { GREETING = "hello", PATH = "/opt/base/bin:$PATH" }\n'
        '[top]\ndescription = "on base"\nparents = ["base"]\nenv = { GREETING = "$GREETING from top" }\n')
    (rec / "base.sh").write_text("mkdir -p /opt/base/bin\nprintf '#!/bin/sh\\necho \"$GREETING\" \"$@\"\\n' "
                                 "> /opt/base/bin/greet\nchmod 755 /opt/base/bin/greet\n")
    (rec / "top.sh").write_text("mkdir -p /opt/top && echo top > /opt/top/mark\n")
    data = tmp_path / "data"
    (data / "users").mkdir(parents=True)
    hb = Handbook(data / "users" / "moon.db")
    cap_api.configure(lambda: hb, threading.RLock())
    cap_api._spaces.clear()
    ws = cap_api.W()
    assert ws.policy("dev")["attrs"]["layers"] == []  # nothing built yet
    assert cli.main(["layers", "build", "--data-dir", str(data), "--recipes", str(rec)]) == 0
    out = capsys.readouterr().out
    assert "building sys:base@1" in out and "building sys:top@1" in out and "moon: dev stacks sys:top@1" in out
    assert cli.main(["layers", "list", "--data-dir", str(data)]) == 0
    assert "sys:top@1" in capsys.readouterr().out
    cap_api._spaces.clear()
    ws = cap_api.W()
    assert ws.policy("dev")["attrs"]["layers"] == ["sys:top@1"]
    cap_api.cap("add", kind="script", name="hi", spec={"policy": "dev"}, body="greet world; cat /opt/top/mark\n")
    out = cap_api.run("hi", wait=30)
    assert "hello from top world" in out and "top" in out, out
    with pytest.raises(KernelError, match="not built on this server"):
        ws.set_policy("x", actor="user", layers=["sys:top@7"])
    for runner, _ in cap_api._runners.values():
        runner.close()
    cap_api._runners.clear()


def _client_hello(sni: str | None, ech: bool = False) -> bytes:
    ext = b""
    if sni is not None:
        name = sni.encode()
        entry = b"\x00" + len(name).to_bytes(2, "big") + name
        lst = len(entry).to_bytes(2, "big") + entry
        ext += b"\x00\x00" + len(lst).to_bytes(2, "big") + lst
    if ech:
        ext += b"\xfe\x0d\x00\x01\x00"
    body = b"\x03\x03" + bytes(32) + b"\x00" + b"\x00\x02\x13\x01" + b"\x01\x00" + len(ext).to_bytes(2, "big") + ext
    hs = b"\x01" + len(body).to_bytes(3, "big") + body
    return b"\x16\x03\x01" + len(hs).to_bytes(2, "big") + hs


def test_a_tunnel_must_speak_tls_to_the_name_it_asked_for(monkeypatch):
    import asyncio
    import socket as so

    from refhandbook.agents import egress

    assert egress.client_hello_sni(_client_hello("pypi.org")) == ("pypi.org", "")
    assert egress.client_hello_sni(_client_hello("pypi.org", ech=True))[1] == "encrypted ClientHello"
    assert egress.client_hello_sni(_client_hello(None))[1] == "no server name"
    assert egress.client_hello_sni(b"GET / HTTP/1.1\r\n")[1] == "not TLS"
    for a in ("64:ff9b::7f00:1", "::127.0.0.1", "::ffff:10.0.0.1", "2002:7f00:1::1", "169.254.169.254", "127.0.0.1"):
        assert not egress.public(a), a
    assert egress.public("1.1.1.1") and egress.public("2606:4700::1111")

    monkeypatch.setattr(egress, "ALLOW_PRIVATE", True)
    up = so.socket()
    up.bind(("127.0.0.1", 0))
    up.listen(4)
    got = []
    threading.Thread(target=lambda: got.append(up.accept()[0].recv(4096)), daemon=True).start()
    port = up.getsockname()[1]
    sup = egress.Supervisor()
    d = sup.open("t", egress.Rules(allow=[("relay.test", (port,))], names=["t"]), egress.socket_root())
    import socket as _s
    orig = sup.loop.getaddrinfo

    async def fake(host, p, **kw):  # the test's name resolves to the local upstream
        return [(_s.AF_INET, _s.SOCK_STREAM, 6, "", ("127.0.0.1", p))]

    sup.loop.getaddrinfo = fake

    def tunnel(sni):
        c = so.socket(so.AF_UNIX)
        c.connect(str(d / "sock"))
        c.sendall(f"CONNECT relay.test:{port} HTTP/1.1\r\n\r\n".encode())
        assert b" 200 " in c.recv(100)
        c.sendall(_client_hello(sni))
        c.settimeout(5)
        try:
            return c.recv(10)
        except OSError:
            return b""
        finally:
            c.close()

    tunnel("evil.example")
    tunnel("relay.test")
    time.sleep(0.5)
    log = sup.close("t")
    whys = [r.get("why", "") for r in log["requests"]]
    assert any("the TLS server name 'evil.example' is not relay.test" in w for w in whys), log
    assert got and got[0] == _client_hello("relay.test")  # the admitted hello reached the upstream whole
    sup.loop.getaddrinfo = orig
    up.close()


def _upstream(tmp_path, monkeypatch, egress, hold=0.02):
    """A supervisor with one job, whose only host is a server here that answers what it is sent after `hold` seconds
    and counts how many it carried at once."""
    import socket as so
    import socketserver

    seen = {"now": 0, "most": 0}
    lock = threading.Lock()

    class H(socketserver.BaseRequestHandler):
        def handle(self):
            with lock:
                seen["now"] += 1
                seen["most"] = max(seen["most"], seen["now"])
            self.request.recv(4096)
            time.sleep(hold)
            with lock:
                seen["now"] -= 1
            self.request.sendall(b"hello back")

    class S(socketserver.ThreadingTCPServer):
        daemon_threads, request_queue_size = True, 256

    monkeypatch.setattr(egress, "ALLOW_PRIVATE", True)
    srv = S(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    sup = egress.Supervisor()
    d = sup.open("t", egress.Rules(allow=[("relay.test", (port,))], names=["t"]), egress.socket_root())

    async def fake(host, p, **kw):
        return [(so.AF_INET, so.SOCK_STREAM, 6, "", ("127.0.0.1", p))]

    sup.loop.getaddrinfo = fake
    return srv, sup, str(d / "sock"), port, seen


def _ask(sock, port):
    """One connection through the way out: what the server said, or how it was refused."""
    import socket as so

    c = so.socket(so.AF_UNIX)
    c.settimeout(20)
    try:
        c.connect(sock)
        c.sendall(f"CONNECT relay.test:{port} HTTP/1.1\r\n\r\n".encode())
        head = c.recv(200)
        if b" 200 " not in head:
            return head
        c.sendall(_client_hello("relay.test"))
        return c.recv(100)
    except OSError as e:
        return repr(e).encode()
    finally:
        c.close()


def test_connections_past_the_bound_wait_their_turn(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    from refhandbook.agents import egress

    srv, sup, sock, port, seen = _upstream(tmp_path, monkeypatch, egress)
    try:
        with ThreadPoolExecutor(120) as ex:  # nearly four times what is carried at once
            got = list(ex.map(lambda _: _ask(sock, port), range(400)))
    finally:
        log = sup.close("t")
        srv.shutdown()
    assert got == [b"hello back"] * 400
    assert log["count"] == 400 and log["refused"] == 0
    assert 1 < seen["most"] <= egress.PER_JOB  # the bound itself holds


def test_one_that_waits_too_long_is_told_and_its_reason_is_kept(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    from refhandbook.agents import egress

    monkeypatch.setattr(egress, "PER_JOB", 1)
    monkeypatch.setattr(egress, "WAITING", 2)
    monkeypatch.setattr(egress, "WAIT", 0.3)
    srv, sup, sock, port, _ = _upstream(tmp_path, monkeypatch, egress, hold=1.5)
    try:
        with ThreadPoolExecutor(5) as ex:
            got = list(ex.map(lambda _: _ask(sock, port), range(5)))
    finally:
        log = sup.close("t")
        srv.shutdown()
    assert got.count(b"hello back") == 1 and sum(b" 503 " in g for g in got) == 4, got
    whys = " · ".join(r.get("why", "") for r in log["requests"])
    assert "connections wait already" in whys and "no place among the 1 connections" in whys, whys
    assert log["refused"] == 4


def test_a_layer_may_not_set_what_makes_programs_load_something_else(ws):
    for k in ("LD_PRELOAD", "BASH_ENV", "PYTHONSTARTUP", "NODE_OPTIONS", "HTTPS_PROXY", "SSL_CERT_FILE"):
        with pytest.raises(KernelError, match=k):
            cap_api.cap("add", kind="layer", name="x", body="true\n", spec={"env": {k: "/work/x"}})


@needs_sandbox
def test_rebuilding_a_layer_rebuilds_what_stands_on_it_and_keeps_what_is_pinned(tmp_path, capsys):
    from refhandbook import cli
    from refhandbook.agents.layers import LayerStore

    rec = tmp_path / "recipes"
    rec.mkdir()
    (rec / "recipes.toml").write_text('[base]\ndescription = "b"\n[top]\ndescription = "t"\nparents = ["base"]\n')
    (rec / "base.sh").write_text("mkdir -p /opt/b\n")
    (rec / "top.sh").write_text("mkdir -p /opt/t\n")
    data = tmp_path / "data"
    (data / "users").mkdir(parents=True)
    hb = Handbook(data / "users" / "moon.db")
    args = ["layers", "build", "--data-dir", str(data), "--recipes", str(rec), "--keep", "1"]
    assert cli.main(args) == 0
    from refhandbook.agents.workspace import Workspace

    w = Workspace(hb)
    w.set_policy("mine", actor="user", layers=["sys:top@1"])  # the user's own pin
    assert cli.main([*args, "base"]) == 0
    out = capsys.readouterr().out
    assert "building sys:base@2" in out and "building sys:top@2" in out  # the stack stays whole
    names = {x.name for x in LayerStore(data / "layers").list()}
    assert {"base.v2", "top.v2", "top.v1", "base.v1"} <= names  # top@1 is pinned, and base@1 under it
    assert Workspace(Handbook(data / "users" / "moon.db")).policy("dev")["attrs"]["layers"] == ["sys:top@2"]


def test_a_record_is_renamed_as_a_copy_and_a_pointer(ws):
    cap_api.cap("add", kind="policy", name="small", spec={"timeout": 5})
    cap_api.cap("add", kind="script", name="peek", spec={"policy": "small"}, body="cat /etc/hostname\n")
    out = cap_api.cap("rename", kind="policy", name="small", new_name="tiny", why="clearer")
    assert "tiny v1 added" in out and "moved along: script peek" in out
    old = ws.caps.get("policy", "small")
    assert old["state"] == "deprecated" and old["attrs"]["replaced_by"] == "tiny"
    assert ws.caps.version(ws.caps.get("script", "peek"))["spec"]["policy"] == "tiny"
    assert len(ws.caps.history("policy", "small")) == 1  # the old record's history is left as it was
    assert "tiny" in ws.policies()
    with pytest.raises(KernelError, match="same"):
        cap_api.cap("rename", kind="script", name="peek", new_name="peek")
    with pytest.raises(KernelError, match="needs new_name"):
        cap_api.cap("rename", kind="script", name="peek")
    ws.set_policy("users", actor="user", commands=["sh"])
    with pytest.raises(Forbidden):  # the model renames only its own
        cap_api.cap("rename", kind="policy", name="users", new_name="mine")
    # a name that waits for the user's approval: the old one stays in use, nothing moves to the new one
    cap_api.cap("add", kind="policy", name="netp", spec={"network": True})
    ws.caps.approve("policy", "netp", 1, actor="user")
    cap_api.cap("add", kind="script", name="fetch", spec={"policy": "netp"}, body="cat /etc/hostname\n")
    out = cap_api.cap("rename", kind="policy", name="netp", new_name="netq")
    assert "stays as it is" in out and ws.caps.get("policy", "netp")["state"] == "active"
    assert ws.caps.version(ws.caps.get("script", "fetch"))["spec"]["policy"] == "netp"


def test_review_without_a_name_reviews_everything_due_and_needs_no_kind(ws):
    # the list's tail sends the model to cap(action='review'): with no name it reviews every kind, so it needs no kind
    out = cap_api.cap("review")
    assert "needs kind" not in out
    with pytest.raises(KernelError, match="needs kind"):
        cap_api.cap("show", name="peek")
