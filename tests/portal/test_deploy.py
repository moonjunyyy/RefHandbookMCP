"""One site file and the realm: everything on the host is derived and rendered (portal/deploy.py)."""
import re
import shutil
import socket
import subprocess
from pathlib import Path

import pytest

from .conftest import SITE
from portal import deploy, facts as facts_mod, site
from portal.facts import facts, krb5_default_realm

REPO = Path(__file__).resolve().parents[2]


HALF_BUILT, APART = deploy._half_built, deploy._apart


@pytest.fixture
def fresh(monkeypatch):
    facts.cache_clear()
    monkeypatch.setattr(deploy, "_apart", lambda *_: [])
    monkeypatch.setattr(deploy, "_half_built", lambda *_: [])  # what happens to be built in this tree is no part of the tests
    yield monkeypatch
    facts.cache_clear()


def test_the_realm_comes_from_krb5_conf(tmp_path):
    k = tmp_path / "krb5.conf"
    k.write_text("[libdefaults]\n  default_realm = EXAMPLE.ORG  # ours\n[realms]\n  default_realm = NOT.THIS\n")
    assert krb5_default_realm(str(k)) == "EXAMPLE.ORG"
    assert krb5_default_realm(str(tmp_path / "none")) == ""


def test_every_fact_derives_from_the_realm(fresh, tmp_path):
    fresh.setenv("PORTAL_REALM", "LAB.EXAMPLE.ORG")
    s = tmp_path / "site.toml"
    s.write_text("")
    f = facts(str(s))
    assert (f.name, f.domain, f.base_dn, f.users_ou, f.ldap_uri, f.issuer, f.http_service, f.code) == (
        "lab", "www.lab.example.org", "dc=lab,dc=example,dc=org", "ou=Users,dc=lab,dc=example,dc=org",
        "ldaps://ldap.lab.example.org", "https://www.lab.example.org", "HTTP@www.lab.example.org", "/opt/lab-site")
    assert (f.unit("portal"), f.conf_dir("sso"), f.state_dir("portal")) == ("lab-portal", "/etc/lab-sso",
                                                                             "/var/lib/lab-portal")
    s.write_text('[site]\ndomain = "lab.example.org"\nbase_dn = "o=lab"\n')
    facts.cache_clear()
    f = facts(str(s))
    assert (f.domain, f.base_dn, f.users_ou) == ("lab.example.org", "o=lab", "ou=Users,o=lab")


def test_nothing_rendered_names_a_site_by_hand(fresh, tmp_path):
    """Another realm, the same templates: not one m00nny anywhere."""
    fresh.setenv("PORTAL_REALM", "EXAMPLE.ORG")
    s = tmp_path / "site.toml"
    s.write_text(re.sub(r'(?m)^(aliases\s*=) .*', r"\1 []", SITE.read_text()))
    files = deploy.rendered(facts(str(s)), s)
    assert set(files) >= {"/etc/systemd/system/example-portal.service", "/etc/systemd/system/example-sso.service",
                          "/etc/nginx/sites-available/www.example.org.conf",
                          "/etc/nginx/snippets/example-apps.conf",
                          "/etc/example/site.toml"}
    for path, (content, _) in files.items():
        if path == "/etc/example/site.toml":
            continue  # the input itself, copied: this site's own values are written there
        assert "m00nny" not in content.lower(), path
        assert "@@" not in content or path.startswith("/etc/example/apps/"), path  # an app's file is another copy: filled when it is read
    unit = files["/etc/systemd/system/example-portal.service"][0]
    assert "User=example-portal" in unit and "ConfigurationDirectory=example-portal" in unit
    assert "EnvironmentFile=-/etc/example-portal/portal.env" in unit and "Environment=PORTAL_SITE=/etc/example/site.toml" in unit


class Recorder:
    def __init__(self, sockets_active=True):
        self.calls = []
        self.sockets_active = sockets_active

    def __call__(self, cmd):
        self.calls.append(cmd)
        if cmd[:3] == ["systemctl", "is-active", "--quiet"] and not self.sockets_active:
            return 3
        return 0


def test_every_listening_service_takes_its_port_from_a_socket_that_outlives_restarts(fresh):
    f = facts(str(SITE))
    files = deploy.rendered(f, SITE)
    for role in ("portal", "sso", "apps", "handbook"):
        sock = files[f"/etc/systemd/system/m00nny-{role}.socket"][0]
        unit = files[f"/etc/systemd/system/m00nny-{role}.service"][0]
        assert f"ListenStream=127.0.0.1:{f.ports[role]}" in sock and f"Service=m00nny-{role}.service" in sock
        assert f"Requires=m00nny-{role}.socket" in unit and "--port" not in unit
        assert "--fd 3" in unit or role == "handbook"  # the handbook takes fd 3 itself (LISTEN_FDS)
    assert "/etc/systemd/system/m00nny-runner.socket" not in files  # it serves nothing


def test_moving_onto_the_sockets_stops_each_service_once(fresh, tmp_path):
    root = tmp_path / "root"
    which = shutil.which
    fresh.setattr(deploy.shutil, "which", lambda cmd: "/usr/bin/uv" if cmd == "uv" else which(cmd))
    sh = Recorder(sockets_active=False)
    assert deploy.install(SITE, root=root, sh=sh) == 0
    for role in ("portal", "sso", "apps", "handbook"):
        stop = sh.calls.index(["systemctl", "stop", f"m00nny-{role}.service"])
        start = sh.calls.index(["systemctl", "enable", "--now", f"m00nny-{role}.socket"])
        assert stop < start < sh.calls.index(["systemctl", "restart", f"m00nny-{role}.service"])


def test_a_store_that_cannot_be_moved_stops_the_deploy_before_any_unit(fresh, tmp_path, capsys):
    which = shutil.which
    fresh.setattr(deploy.shutil, "which", lambda cmd: "/usr/bin/uv" if cmd == "uv" else which(cmd))
    fresh.setattr(deploy, "_sync_code", lambda src, dst: None)
    calls = []
    assert deploy.install(SITE, root=tmp_path, sh=lambda c: calls.append(c) or int("stores" in c)) == 1
    check = calls[-1]
    assert check == [str(tmp_path / "opt/m00nny-site/.venv/bin/refhandbook"), "stores", "--site", str(SITE), "check"]
    assert not any(c[0] == "systemctl" for c in calls) and not (tmp_path / "etc/systemd/system/m00nny-portal.service").exists()
    said = capsys.readouterr().err
    assert "the units were not touched and the stores are as they were" in said


def test_what_may_say_no_is_asked_before_anything_is_changed(fresh, tmp_path, capsys):
    """A host that runs already: the packages come and the stores are tried while the version before goes on, whole."""
    which = shutil.which
    fresh.setattr(deploy.shutil, "which", lambda cmd: "/usr/bin/uv" if cmd == "uv" else which(cmd))
    venv = tmp_path / "opt/m00nny-site/.venv/bin"
    venv.mkdir(parents=True)
    (venv / "refhandbook").write_text("")
    was, calls = sorted(tmp_path.rglob("*")), []
    assert deploy.install(SITE, root=tmp_path, sh=lambda c: calls.append(c) or int("stores" in c)) == 1
    fetch, check = calls[-2:]
    assert "--no-install-project" in fetch and "--inexact" in fetch and fetch[fetch.index("--project") + 1] == str(deploy.REPO)
    assert check[:2] == ["env", f"PYTHONPATH={deploy.REPO / 'src'}"] and check[-4:] == ["stores", "--site", str(SITE), "check"]  # this version's code
    assert sorted(tmp_path.rglob("*")) == was and not any(c[0] == "systemctl" for c in calls)
    assert "nothing was touched" in capsys.readouterr().err


def test_the_next_runner_starts_beside_the_one_there_is_which_ends_what_it_has_begun(tmp_path):
    f, units = facts(str(SITE)), tmp_path / "etc/systemd/system"
    wants = units / "multi-user.target.wants"
    wants.mkdir(parents=True)
    (wants / "m00nny-runner@20261201-090000.service").symlink_to("../m00nny-runner@.service")

    def go(fails=False):
        calls, notes = [], []
        deploy._hand_over(f, "runner", tmp_path, lambda c: calls.append(c[1:]) or int(fails and c[1] == "start"), notes)
        return calls, notes
    calls, notes = go()
    now = calls[0][1]
    assert re.fullmatch(r"m00nny-runner@\d{8}-\d{6}\.service", now) and now != "m00nny-runner@20261201-090000.service" and not notes
    assert calls == [["start", now], ["enable", now], ["disable", "m00nny-runner@20261201-090000.service"],
                     ["kill", "--kill-whom=main", "--signal=SIGUSR1", "m00nny-runner@20261201-090000.service"]]
    # one that does not come up takes nothing away
    calls, notes = go(fails=True)
    assert [c[0] for c in calls] == ["start", "stop"] and "m00nny-runner@20261201-090000.service goes on" in notes[0]
    # the runner of the versions before had no instances, and knows no such signal
    (wants / "m00nny-runner@20261201-090000.service").unlink()
    (units / "m00nny-runner.service").write_text("[Service]\n")
    calls, _ = go()
    assert [c[0] for c in calls] == ["start", "enable", "disable", "kill"] and calls[-1] == ["kill", "--kill-whom=main", "--signal=SIGTERM", "m00nny-runner.service"]
    assert not (units / "m00nny-runner.service").exists()


def test_install_makes_secrets_once_and_moves_an_old_layout(fresh, tmp_path, capsys):
    root = tmp_path / "root"
    old_unit = root / "etc/systemd/system/ldap-portal.service"
    old_unit.parent.mkdir(parents=True)
    old_unit.write_text("[Service]\n")
    (root / "etc/ldap-portal").mkdir(parents=True)
    (root / "etc/ldap-portal/portal.keytab").write_bytes(b"kt")
    (root / "etc/ldap-portal/portal.env").write_text("PORTAL_SESSION_SECRET=keep-me-" + "x" * 40 +
                                                     "\nPORTAL_SERVICE_KEYTAB=/etc/ldap-portal/portal.keytab\n")
    (root / "var/lib/ldap-portal").mkdir(parents=True)
    (root / "var/lib/ldap-portal/requests.db").write_bytes(b"db")
    hand_made = root / "etc/m00nny-sso/sso.env"  # an old hand-made file: secret left empty, world-readable
    hand_made.parent.mkdir(parents=True)
    hand_made.write_text("PORTAL_REALM=M00NNY.KR\nPORTAL_SSO_SECRET=\n")
    hand_made.chmod(0o644)
    retired = root / "etc/systemd/system/m00nny-dav-homes.timer"  # the site no longer serves WebDAV
    retired.write_text("[Timer]\n")
    # the handbook as its own installer left it: units, data, a hand-written env file, its code copy
    (root / "etc/systemd/system/refhandbook.service").write_text("[Service]\n")
    (root / "etc/systemd/system/refhandbook-runner.service").write_text("[Service]\n")
    (root / "var/lib/refhandbook/users").mkdir(parents=True)
    (root / "var/lib/refhandbook/users/moon.db").write_bytes(b"ledgers")
    (root / "etc/refhandbook").mkdir(parents=True)
    (root / "etc/refhandbook/env").write_text("RHB_AUTH=sso\nRHB_REQUIRE_GROUP=research\n")
    (root / "opt/refhandbook-venv").mkdir(parents=True)
    which = shutil.which
    fresh.setattr(deploy.shutil, "which", lambda cmd: "/usr/bin/uv" if cmd == "uv" else which(cmd))
    sh = Recorder()
    assert deploy.install(SITE, root=root, sh=sh) == 0
    assert not old_unit.exists() and ["systemctl", "disable", "--now", "ldap-portal.service"] in sh.calls
    assert (root / "etc/m00nny-portal/portal.keytab").read_bytes() == b"kt"
    assert (root / "var/lib/m00nny-portal/requests.db").read_bytes() == b"db"
    env = root / "etc/m00nny-portal/portal.env"
    assert "PORTAL_SERVICE_KEYTAB=/etc/m00nny-portal/portal.keytab" in env.read_text()  # moved with its file
    secret = re.search(r"PORTAL_SESSION_SECRET=(\S+)", env.read_text()).group(1)
    assert secret.startswith("keep-me-")  # the old secret, not a new one: sessions survive the move
    sso_env = root / "etc/m00nny-sso/sso.env"
    sso_secret = re.search(r"PORTAL_SSO_SECRET=(\S+)", sso_env.read_text()).group(1)
    assert len(sso_secret) > 40 and "PORTAL_REALM=M00NNY.KR" in sso_env.read_text()  # filled in, the rest kept
    assert (sso_env.stat().st_mode & 0o777) == 0o640
    assert (root / "etc/nginx/sites-enabled/www.m00nny.kr.conf").is_symlink()
    assert (root / "opt/m00nny-site/src/portal/deploy.py").exists() and not (root / "opt/m00nny-portal/.git").exists()
    assert not retired.exists() and ["systemctl", "disable", "--now", "m00nny-dav-homes.timer"] in sh.calls
    helpers = {f"m00nny-{h}" for h in deploy.HELPERS}  # root's reconcilers: restarted first, not among the services
    restarts = [c[2] for c in sh.calls if c[:2] == ["systemctl", "restart"] and c[2].endswith(".service")
                and c[2] not in helpers]
    assert restarts == [f"m00nny-{r}.service" for r in ("portal", "sso", "apps", "vault", "calendar", "mail", "handbook")]  # one by one
    assert not any(c[:2] == ["systemctl", "stop"] for c in sh.calls)  # the sockets are up: nothing stops
    assert [c[1] for c in sh.calls if c[0] == "systemctl" and c[-1].startswith("m00nny-runner@")] == ["start", "enable"]  # an instance of its own
    # one virtualenv for both packages, from the lock
    assert any(c[:1] == ["env"] and "sync" in c and "--frozen" in c and "--project" in c for c in sh.calls)
    # the handbook moved to the derived names, with its users' data
    for old in ("refhandbook.service", "refhandbook-runner.service"):
        assert ["systemctl", "disable", "--now", old] in sh.calls and not (root / "etc/systemd/system" / old).exists()
    assert (root / "var/lib/m00nny-handbook/users/moon.db").read_bytes() == b"ledgers"
    assert (root / "etc/m00nny-handbook/handbook.env").exists()  # the overrides file, made once
    assert any(c[-3:-1] == ["refhandbook.agents.keys", "gen"] and c[-1].endswith("etc/m00nny-handbook") for c in sh.calls)
    # a key for the SSO, and for each service that tells people of something (the [notice] of an app it answers)
    assert [c[c.index("genkey") + 1:] for c in sh.calls if "genkey" in c] == [[str(root / "etc/m00nny-sso")], *([str(root / f"etc/m00nny-{r}"), r] for r in ("handbook", "calendar", "mail"))]
    out = capsys.readouterr().out
    assert "/etc/m00nny-handbook/env is not read any more" in out  # RHB_REQUIRE_GROUP would be lost silently
    assert "/opt/refhandbook-venv is no longer used" in out
    assert "ktadd -k /etc/m00nny-sso/http.keytab HTTP/www.m00nny.kr@M00NNY.KR" in out  # only what is missing
    assert "/etc/m00nny-portal/portal.keytab" not in out.split("Only an admin")[1]
    assert "/etc/m00nny-portal/http.keytab" not in out  # one copy of the HTTP key: the SSO's
    assert deploy.install(SITE, root=root, sh=Recorder()) == 0  # again: the secret stays
    assert re.search(r"PORTAL_SESSION_SECRET=(\S+)", env.read_text()).group(1) == secret
    assert re.search(r"PORTAL_SSO_SECRET=(\S+)", sso_env.read_text()).group(1) == sso_secret


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def with_router(tmp_path, router='"192.0.2.1"'):
    s = tmp_path / "site.toml"
    s.write_text(SITE.read_text().replace("[site]\n", f"[site]\nrouter = {router}\n", 1))
    return s


def test_behind_a_router_nginx_serves_plain_http_to_it_alone(fresh, tmp_path):
    s = with_router(tmp_path, '["192.0.2.1", "2001:db8::/64"]')
    files = deploy.rendered(facts(str(s)), s)
    site = files["/etc/nginx/sites-available/www.m00nny.kr.conf"][0]
    assert "ssl" not in site and "letsencrypt" not in site and "listen 443" not in site
    assert "set_real_ip_from 192.0.2.1;" in site and "set_real_ip_from 2001:db8::/64;" in site
    assert "real_ip_header X-Forwarded-For;" in site
    assert "geo $realip_remote_addr $m00nny_via_router {" in site and "if ($m00nny_via_router = 0) { return 403; }" in site
    assert "server_name m00nny.kr;\n    return 301 https://www.m00nny.kr$request_uri;" in site  # aliases still redirect
    assert "absolute_redirect off;" in site  # its redirects keep the client's https and port, not :80
    router = files["/etc/m00nny/router/www.m00nny.kr.conf"][0]
    assert "proxy_pass http://<this host's address as the router reaches it>:80;" in router  # unset: a placeholder
    assert "proxy_set_header X-Forwarded-For $remote_addr;" in router
    assert "proxy_buffering off;" in router and "server_name www.m00nny.kr m00nny.kr blog.m00nny.kr;" in router
    assert not any("/router/" in p for p in deploy.rendered(facts(str(SITE)), SITE))  # TLS here: no router side
    assert "/etc/m00nny/site.local.toml" not in files
    s.write_text(SITE.read_text().replace("[site]\n", '[site]\nrouter = "gateway"\n', 1))
    facts.cache_clear()
    with pytest.raises(facts_mod.FactError, match="router"):
        facts(str(s))


def test_the_routers_side_is_filled_in_from_the_hosts_keys(fresh, tmp_path):
    s = tmp_path / "site.toml"
    s.write_text(SITE.read_text())
    (tmp_path / "site.local.toml").write_text(
        '[site]\nrouter = "172.16.0.1"\nlisten = 8081\nrouter_address = "172.16.0.20"\n'
        'router_cert = "/etc/acme/www.m00nny.kr/fullchain.cer"\nrouter_key = "/etc/acme/www.m00nny.kr/www.m00nny.kr.key"\n')
    files = deploy.rendered(facts(str(s)), s)
    router = files["/etc/m00nny/router/www.m00nny.kr.conf"][0]
    assert "proxy_pass http://172.16.0.20:8081;" in router and "<" not in router.split("server {", 1)[1]
    assert "ssl_certificate     /etc/acme/www.m00nny.kr/fullchain.cer;" in router
    assert "ssl_certificate_key /etc/acme/www.m00nny.kr/www.m00nny.kr.key;" in router
    assert "listen 8081;" in files["/etc/nginx/sites-available/www.m00nny.kr.conf"][0]


def test_a_trailing_slash_redirect_keeps_the_query(fresh):
    apps = deploy.rendered(facts(str(SITE)), SITE)["/etc/nginx/snippets/m00nny-apps.conf"][0]
    assert "location = /account {\n    return 301 /account/$is_args$args;\n}" in apps
    assert "return 301 /account/;" not in apps


def test_the_hosts_own_keys_stay_beside_the_site_file(fresh, tmp_path):
    s = tmp_path / "site.toml"
    s.write_text(SITE.read_text())
    (tmp_path / "site.local.toml").write_text('[site]\nrouter = "172.16.0.1"\n')
    f = facts(str(s))
    assert f.router == ("172.16.0.1",) and f.portal_root == "/account"  # merged, the local key wins
    files = deploy.rendered(f, s)
    assert "set_real_ip_from 172.16.0.1;" in files["/etc/nginx/sites-available/www.m00nny.kr.conf"][0]
    assert files["/etc/m00nny/site.local.toml"][0] == '[site]\nrouter = "172.16.0.1"\n'
    assert "172.16.0.1" not in files["/etc/m00nny/site.toml"][0]


@pytest.mark.skipif(shutil.which("nginx") is None, reason="nginx is not installed")
@pytest.mark.parametrize("mode", ["tls", "router"])
def test_the_rendered_site_passes_nginx_t(fresh, tmp_path, mode):
    site_file = SITE if mode == "tls" else with_router(tmp_path)
    files = deploy.rendered(facts(str(site_file)), site_file)
    conf_dir = tmp_path / "etc/nginx"
    deploy.write_rendered({k: v for k, v in files.items() if k.startswith("/etc/nginx/")}, tmp_path)
    site_conf = conf_dir / "sites-available/www.m00nny.kr.conf"
    text = site_conf.read_text()
    if mode == "tls":
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", tmp_path / "k.pem",
                        "-out", tmp_path / "c.pem", "-subj", "/CN=t", "-days", "1"], check=True, capture_output=True)
        text = text.replace("/etc/letsencrypt/live/www.m00nny.kr/fullchain.pem", str(tmp_path / "c.pem"))
        text = text.replace("/etc/letsencrypt/live/www.m00nny.kr/privkey.pem", str(tmp_path / "k.pem"))
    version = subprocess.run(["nginx", "-v"], capture_output=True, text=True).stderr
    if tuple(int(x) for x in re.search(r"(\d+)\.(\d+)", version).groups()) < (1, 25):
        text = text.replace("    http2 on;\n", "")  # `http2 on` is nginx 1.25.1+
    text = re.sub(r"listen (\d+)", lambda m: f"listen 127.0.0.1:{free_port()}", text)  # -t binds them
    site_conf.write_text(text)
    (conf_dir / "nginx.conf").write_text(f"pid {tmp_path}/nginx.pid;\nerror_log {tmp_path}/e.log;\nevents {{}}\n"
                                         "http { access_log off; include sites-available/www.m00nny.kr.conf; }\n")
    r = subprocess.run(["nginx", "-t", "-p", str(conf_dir), "-c", str(conf_dir / "nginx.conf")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_the_installer_runs_from_the_shell(tmp_path):
    out = subprocess.run([str(REPO / "deploy/install.sh"), "--check"], capture_output=True, text=True,
                         env={"PATH": "/usr/bin:/bin", "PORTAL_REALM": "M00NNY.KR"})
    assert out.returncode == 0, out.stderr
    assert "m00nny-portal" in out.stdout and "dc=m00nny,dc=kr" in out.stdout


def test_the_directory_side_names_this_sites_admins(fresh, tmp_path, monkeypatch):
    fresh.setenv("PORTAL_REALM", "EXAMPLE.ORG")
    s = tmp_path / "site.toml"
    s.write_text("")
    monkeypatch.setattr(deploy, "_admins", lambda group: ["ann", "bo"])
    files = deploy.rendered(facts(str(s)), s)
    acl = files["/etc/example/directory/kadm5.acl"][0]
    assert "portal/service@EXAMPLE.ORG  ADMCILSP  ann/user@EXAMPLE.ORG" in acl and "  bo@EXAMPLE.ORG" in acl
    ldif = files["/etc/example/directory/slapd-acl.ldif"][0]
    assert 'dn.one="ou=Users,dc=example,dc=org"' in ldif and "@@" not in ldif + acl


def test_a_dn_of_kdc_conf_is_read_in_quotes_or_without(tmp_path):
    """krb5's own documents write it in quotes; in the directory's rules it stands in quotes of theirs."""
    conf = tmp_path / "kdc.conf"
    conf.write_text('[dbmodules]\n    ldap_kdc_dn = "cn=kdc,dc=example,dc=org"\n    ldap_kadmind_dn = cn=kadmin,dc=example,dc=org\n')
    assert [deploy._kdc_conf(k, str(conf)) for k in ("ldap_kdc_dn", "ldap_kadmind_dn", "x")] == ["cn=kdc,dc=example,dc=org", "cn=kadmin,dc=example,dc=org", ""]


def test_the_installer_takes_paths_from_where_it_is_run(tmp_path):
    """`install.sh --app wordgen dist` means ./dist, not the repository's dist."""
    (tmp_path / "dist").mkdir()
    out = subprocess.run([str(REPO / "deploy/install.sh"), "--app", "wordgen", "dist"], cwd=tmp_path,
                         capture_output=True, text=True, env={"PATH": "/usr/bin:/bin", "PORTAL_REALM": "M00NNY.KR"})
    assert out.returncode != 0
    assert "run as root" in out.stderr  # it got as far as the root check, from tmp_path, with the code found


def test_the_handbook_takes_its_settings_from_the_sites_facts(fresh, tmp_path):
    """Nothing in its unit is written by hand: the site's URL and issuer, the sign-in's key and path,
    its port, the audience of the apps that reach it, and the group of its administrators (the board's)."""
    f = facts(str(SITE))
    unit = deploy.rendered(f, SITE)[f"/etc/systemd/system/{f.unit('handbook')}.service"][0]
    env = dict(line.split("=", 2)[1:] for line in unit.splitlines() if line.startswith("Environment="))
    assert env == {"RHB_PUBLIC_URL": f"https://{f.domain}", "RHB_PORT": str(f.ports["handbook"]),
                   "RHB_SSO_PUBLIC_KEY_FILE": f"{f.conf_dir('sso')}/sso-public.pem", "RHB_SSO_ISSUER": f.issuer,
                   "RHB_SSO_AUDIENCE": "refhandbook", "RHB_LOGIN_URL": "/auth/login",
                   "RHB_SANDBOX_MOUNT_STAGE": f"/run/{f.name}-mounts", "RHB_SITE_TITLE": f.realm,
                   "RHB_ADMIN_GROUP": f.admin_group,
                   # the hand a model has in the site's apps (refhandbook/acts.py): its key, and whom it asks
                   "RHB_ACT_KEY_FILE": f"{f.conf_dir('handbook')}/handbook-signing.pem", "RHB_EXCHANGE_URL": f"{f.upstream('sso')}/auth/exchange",
                   "RHB_APPS_URL": f.upstream("apps"), "RHB_SITE": f.site_file}
    files = deploy.rendered(f, SITE)
    runner = files[f"/etc/systemd/system/{f.unit('runner')}@.service"][0]
    assert f"User={f.user('handbook')}" in runner and f"StateDirectory={f.unit('handbook')}" in runner
    assert f"ReadWritePaths=-/run/{f.name}-mounts" in runner  # written through, though /run is read-only
    # the root helper stages the offered directories where the handbook's units read them
    mounts = files[f"/etc/systemd/system/{f.name}-mounts.service"][0]
    assert (f"refhandbook mounts --data-dir /var/lib/{f.unit('handbook')} --service-user {f.user('handbook')} "
            f"--stage /run/{f.name}-mounts") in mounts
    assert "User=" not in mounts and "Protect" not in mounts  # root, in the host's mount namespace
    assert f"Before={f.unit('handbook')}.service\n" in mounts and f"{f.unit('handbook')}.service {f.name}-mounts.service\n" in runner  # staged first
    assert "OnUnitActiveSec=1min" in files[f"/etc/systemd/system/{f.name}-mounts.timer"][0]
    path = files[f"/etc/systemd/system/{f.name}-mounts.path"][0]  # a saved policy's mounts, staged at once
    assert f"PathChanged=/var/lib/{f.unit('handbook')}/mount-requests" in path and f"Unit={f.name}-mounts.service" in path
    s = tmp_path / "site.toml"
    s.write_text('[[app]]\nid = "a"\ntitle = "A"\naudience = "one"\nupstream = "@@upstream:handbook@@"\n'
                 '[[app]]\nid = "b"\ntitle = "B"\naudience = "two"\nupstream = "@@upstream:handbook@@"\n')
    with pytest.raises(site.SiteError, match="disagree"):
        deploy.rendered(f, s)


def test_the_pages_take_over_their_paths_once_published_and_not_before(fresh, tmp_path):
    f = facts(str(SITE))
    before = deploy.rendered(f, SITE, root=tmp_path)
    site_conf = before[f"/etc/nginx/sites-available/{f.domain}.conf"][0]
    assert "location = / {   # the main page: the SSO's" in site_conf  # nothing published: the sign-in's page
    assert "rewrite ^ /apps/site/index.html" not in before[f"/etc/nginx/snippets/{f.name}-apps.conf"][0]
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<p>pages</p>")
    s = site.load(SITE, f)
    assert deploy.install_app(f, SITE, "site", dist, tmp_path) == 0
    ours = [a for a in s.apps if a.module]
    for a in ours[1:]:  # one app is not published: its paths stay where they were
        for x in {a.module, a.provides, *(w.href for w in a.widgets)} - {""}:
            (tmp_path / a.id).mkdir(exist_ok=True)
            (tmp_path / a.id / x.removeprefix(f"/apps/{a.id}/")).write_text("")
        assert deploy.install_app(f, SITE, a.id, tmp_path / a.id, tmp_path) == 0
    after = deploy.rendered(f, SITE, root=tmp_path)
    assert "location = / {" not in after[f"/etc/nginx/sites-available/{f.domain}.conf"][0]
    apps = after[f"/etc/nginx/snippets/{f.name}-apps.conf"][0]
    n = sum(len(a.pages) for a in [s.shell, *ours[1:]])
    assert "location = / {" in apps and apps.count("rewrite ^ /apps/site/index.html last;") == n  # the shell's pages and the apps'
    assert ours[0].id == "account" and "proxy_pass http://127.0.0.1:8080;" in apps.split("location /account/ {")[1].split("}")[0]


def test_a_site_built_without_one_of_its_apps_is_not_installed(fresh, tmp_path, capsys):
    """The site and the apps of this tree are built together: with the site's build there and an app's not, nginx would take the
    app's address from whoever answered it and send it nowhere (`npm run build` in web/ alone, as it once was enough)."""
    fresh.setattr(deploy, "_half_built", HALF_BUILT)
    f, src, root = facts(str(SITE)), tmp_path / "src", tmp_path / "root"
    apps = [a for a in site.load(SITE, f).apps if a.build and a.module and not a.build.startswith(("../", "/"))]
    assert "todo" in [a.id for a in apps]
    assert deploy._half_built(f, SITE, src, root) == []  # nothing is built: a server without its pages
    (src / "web/dist").mkdir(parents=True)
    assert deploy._half_built(f, SITE, src, root) == [a.id for a in apps]
    sh = Recorder()
    assert deploy.install(SITE, root=root, sh=sh, src=src) == 1 and not sh.calls and not root.exists()
    assert "todo" in capsys.readouterr().err
    for a in apps[1:]:
        (src / a.build).mkdir(parents=True)
    (root / f.apps_root.lstrip("/") / apps[0].id).mkdir(parents=True)  # published before: it keeps what it has
    assert deploy._half_built(f, SITE, src, root) == []
    (src / "web/dist").rmdir()  # its build failed and npm went on with the others' (0.38.0, 2026-12-30)
    assert deploy._half_built(f, SITE, src, root) == ["site"]


def test_builds_that_were_not_made_together_are_not_installed(fresh, tmp_path, capsys):
    """The site's build failed, the one before still stood there, and the apps' were new: four of them asked it for what it had not,
    and the server was of the new version while they stayed as they were."""
    fresh.setattr(deploy, "_apart", APART)
    f, src, root = facts(str(SITE)), tmp_path / "src", tmp_path / "root"
    for path, says in {"src/portal/static/site.js": "export { h };", "web/dist/shared/1/time.js": "export { ago };", "apps/board/dist/parts.js": "export const one = 1;",
                       "apps/todo/dist/app.js": "import { h } from '/auth/static/site.js'; import { ago } from '/apps/site/shared/1/time.js'; import('/apps/board/parts.js');",
                       "apps/files/dist/app.js": "import { x } from '/apps/eq-sandbox/app.js';"}.items():  # another repository's: not judged here
        (src / path).parent.mkdir(parents=True, exist_ok=True)
        (src / path).write_text(says)
    assert deploy._apart(f, SITE, src) == []
    (src / "apps/todo/dist/app.js").write_text("import { ago, lastWord } from '/apps/site/shared/1/time.js'; import { spans } from '/apps/site/shared/1/spans.js';")
    assert deploy._apart(f, SITE, src) == ["todo asks for /apps/site/shared/1/spans.js, lastWord of /apps/site/shared/1/time.js"]
    sh = Recorder()
    assert deploy.install(SITE, root=root, sh=sh, src=src) == 1 and not sh.calls and not root.exists()
    assert "spans.js" in (said := capsys.readouterr().err) and "npm run build" in said


def test_the_calendar_and_the_vault_have_their_units():
    f = facts(str(SITE))
    files = deploy.rendered(f, SITE)
    cal = files["/etc/systemd/system/m00nny-calendar.service"][0]
    assert "uvicorn portal.calendar:create_app" in cal and "User=m00nny-calendar" in cal
    assert f"ListenStream=127.0.0.1:{f.ports['calendar']}" in files["/etc/systemd/system/m00nny-calendar.socket"][0]
    vault = files["/etc/systemd/system/m00nny-vault.service"][0]
    assert "uvicorn portal.vault:create_app" in vault and "PORTAL_VAULT_STAGE=/run/m00nny-vault-mounts" in vault
    assert "ReadWritePaths=-/run/m00nny-vault-mounts" in vault and "EnvironmentFile=-/etc/m00nny-vault/vault.env" in vault
    mounts = files["/etc/systemd/system/m00nny-vault-mounts.service"][0]
    # where a vault may be: one value in both units, from the site's storage, before the host's own file (which overrides)
    import dataclasses

    from portal.config import vault_roots_of

    said = f"Environment=PORTAL_VAULT_ROOTS={vault_roots_of(f)}\n"
    assert "{group}=project" in said and "=storage" in said
    bare = dataclasses.replace(f, extra={k: v for k, v in f.extra.items() if k not in ("storage_format", "projects_root")})
    assert vault_roots_of(bare) == "/data/{user}=storage,/project/{group}=project"  # the places as recorded, where the site says none
    assert vault_roots_of(dataclasses.replace(f, extra=bare.extra | {"storage_format": "/srv/{uid}", "projects_root": "/srv/shared/"})) == \
        "/srv/{user}=storage,/srv/shared/{group}=project"
    for unit in (vault, mounts):
        assert said in unit and unit.index(said) < unit.index("EnvironmentFile=-/etc/m00nny-vault/vault.env")
    assert ("refhandbook mounts --picks vault --roots-env PORTAL_VAULT_ROOTS --data-dir /var/lib/m00nny-vault "
            "--service-user m00nny-vault --stage /run/m00nny-vault-mounts") in mounts
    assert "PathChanged=/var/lib/m00nny-vault/mount-requests" in files["/etc/systemd/system/m00nny-vault-mounts.path"][0]
    assert "OnUnitActiveSec=1min" in files["/etc/systemd/system/m00nny-vault-mounts.timer"][0]


def test_a_deploy_says_the_version_it_brings_and_when_it_was_not_raised(tmp_path):
    from portal import deploy

    old, new = tmp_path / "old", tmp_path / "new"
    for tree, v, code in ((old, "0.11.0", "a = 1"), (new, "0.12.0", "a = 2")):
        (tree / "src").mkdir(parents=True)
        (tree / "src" / "m.py").write_text(code)
        (tree / "pyproject.toml").write_text(f'[project]\nname = "x"\nversion = "{v}"\n')
    assert deploy._version(old) == "0.11.0" and deploy._version(tmp_path) == "" and deploy._digest(old) != deploy._digest(new)
    assert "0.11.0 → 0.12.0" in deploy._said_version("0.11.0", "0.12.0", True)[0]
    assert "raises it" in deploy._said_version("0.12.0", "0.12.0", True)[0]
    assert deploy._said_version("0.12.0", "0.12.0", False) == ["version 0.12.0"] == deploy._said_version("", "0.12.0", True)


def test_the_code_is_copied_readable_whatever_the_working_tree_had(tmp_path):
    """An editor that saves a file 0600 (or 0700) must not leave the services unable to import it."""
    from portal.deploy import _sync_code

    src, dst = tmp_path / "src", tmp_path / "opt" / "code"
    (src / "pkg").mkdir(parents=True)
    (src / "pkg" / "mod.py").write_text("x = 1\n")
    (src / "pkg" / "mod.py").chmod(0o600)
    (src / "pkg" / "tool.sh").write_text("#!/bin/sh\n")
    (src / "pkg" / "tool.sh").chmod(0o700)
    (src / "pkg").chmod(0o700)
    _sync_code(src, dst)
    mode = lambda p: oct(p.stat().st_mode & 0o777)  # noqa: E731
    assert mode(dst / "pkg" / "mod.py") == "0o644" and mode(dst / "pkg" / "tool.sh") == "0o755"
    assert mode(dst / "pkg") == "0o755"
    # a copy already there with the bad mode is mended on the next install
    (dst / "pkg" / "mod.py").chmod(0o600)
    _sync_code(src, dst)
    assert mode(dst / "pkg" / "mod.py") == "0o644"
