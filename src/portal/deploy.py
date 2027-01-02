"""Install or update the whole site from one file: `sudo deploy/install.sh [site.toml]`.

Everything the site needs is derived from the site file and the realm (portal/facts.py) and
rendered from deploy/templates: nothing on the host is named by hand. Run it again after any change
(to the code, the site file or the templates); every step is idempotent.

    users      one system user per role that runs as itself (facts.ROLES, RUNS_AS): <name>-portal,
               -sso, -apps, -handbook (the runner runs as the handbook's)
    code       the repository copied to <code> (default /opt/<name>-site); its virtualenv in .venv,
               made by `uv sync --frozen` from uv.lock with the system's Python
    apps       those that come from a repository ([source] git) fetched at their rev into <code>-apps/<id>
    site file  /etc/<name>/site.toml (the one the services read: PORTAL_SITE), with look.toml and each app's
               apps/<id>.toml beside it, and site.local.toml when the site file has one (the host's own keys,
               kept out of the repository)
    units      <name>-<role>.service for every role, from deploy/templates/<role>.service
    nginx      sites-available/<domain>.conf (enabled), snippets/<name>-{proxy,apps,apps-map}.conf;
               with a `router` in [site], plain HTTP for it, and /etc/<name>/router/<domain>.conf:
               the router's side, for its admin to merge
    directory  /etc/<name>/directory/{kadm5.acl,slapd-acl.ldif}: the KDC's and slapd's side, rendered with
               this site's realm, DNs and current admins, for the directory's admin to merge; and
               {samba.ldif,smb-passdb.conf}: Samba's side of the SMB passwords (docs/smb.md)
    once       /etc/<unit>/<role>.env (secrets and local overrides; never overwritten), the SSO's token
               key pair, the handbook's two (who a model acts for, the agents' keys)
    then       nginx -t, daemon-reload, enable, restart, the sandbox check; and what only an admin can
               do (the Kerberos keytabs), with the exact commands

A host on an older layout is moved to the derived names (LEGACY): the old units are stopped and
removed, and their /etc, /var/lib and /var/log carried over; units of services the site no longer
has are removed (RETIRED); what is left behind is listed for removal.

Standard library only: it runs before the virtualenv exists.
"""

from __future__ import annotations

import argparse
import grp
import hashlib
import os
import pwd
import re
import secrets
import shutil
import subprocess
import sys
import textwrap
import time
from collections.abc import Callable
from pathlib import Path

from . import declared
from . import site as site_mod
from .config import vault_roots_of
from .facts import INSTANCES, ROLES, RUNS_AS, SIGNIN, Facts, facts, local_file

REPO = Path(__file__).resolve().parents[2]  # src/portal/deploy.py
TEMPLATES = REPO / "deploy" / "templates"
USERS = tuple(r for r in ROLES if r not in RUNS_AS)  # roles that run as their own system user
# What earlier versions installed, by role: the one list of old unit names, for the move to derived ones.
LEGACY = {"portal": "ldap-portal", "handbook": "refhandbook", "runner": "refhandbook-runner"}
# Left behind by earlier versions ({name} = the site's name): listed for removal, never removed here.
LEFTOVERS = ("opt/ldap-portal", "etc/{name}-site", "opt/{name}-portal", "opt/refhandbook", "opt/refhandbook-venv",
             "opt/refhandbook-python", "etc/pam.d/refhandbook")
LEFTOVER_USERS = ("refhandbook",)
# Files an earlier version kept in a role's /etc that nothing reads any more (after the move above).
UNREAD = {"handbook": ("env", "ldap-bindpw")}
# Per-role env files (deploy/templates/<role>.env): made once, never overwritten; a secret where the
# role needs one (the services refuse one shorter than 32).
ENV_FILES = {"portal": "PORTAL_SESSION_SECRET", "sso": "PORTAL_SSO_SECRET", "handbook": None, "vault": None, "mail": "PORTAL_MAIL_SECRET"}
# Units of services the site no longer runs ({unit} = a derived name): stopped and removed.
RETIRED = ("dav-homes.service", "dav-homes.timer", "{name}-dav-homes.service", "{name}-dav-homes.timer")
SKIP = {".git", ".venv", "__pycache__", ".pytest_cache", "ldap_portal.egg-info", "node_modules", "dist", ".model"}  # (apps publish their builds with --app)

Run = Callable[[list[str]], int]


# units besides the roles': root's, with no user or port of their own (<name>-<unit>)
# the root reconcilers: people's storage roots and homes (portal/provision.py), and what stages users'
# directories for a service — the handbook's sandbox mounts and the vault's registered directories
# (refhandbook/agents/mounts.py)
HELPERS = ("provision.service", "provision.timer", "provision.path",
           "mounts.service", "mounts.timer", "mounts.path", "vault-mounts.service", "vault-mounts.timer", "vault-mounts.path")
LISTENING = [r for r, port in ROLES.items() if port]  # the roles that serve HTTP (the runner does not)

# Samba's side (docs/smb.md). smb.conf's `algorithmic rid base` when this host cannot say (its documented
# default: docs-xml/smbdotconf/security/algorithmicridbase.xml), and where Samba reaches the directory
# unless [site] samba_ldap_uri says otherwise: the local socket, as the KDC does.
SAMBA_RID_BASE = "1000"
SAMBA_LDAP_URI = "ldapi:///"

# [site] keys the router's side takes (site.local.toml: they are this host's); unset, a placeholder
ROUTER_KEYS = {"router_address": "<this host's address as the router reaches it>",
               "router_cert": "<the certificate's fullchain.pem on the router>",
               "router_key": "<its privkey.pem on the router>"}


def _run(cmd: list[str]) -> int:
    print("+", " ".join(cmd))
    return subprocess.run(cmd).returncode


# ── rendering: pure, into any root ──────────────────────────────────────


def live_pages(f: Facts, site, root: Path = Path("/")) -> set[str]:  # noqa: ANN001 — site: portal.site.Site
    """The apps whose pages can be drawn: the shell's build is published under `root`, and the app's module with it (in
    the shell's build, or in the app's own); until then those paths stay with the services that served them (an update
    never leaves a path unanswered)."""
    published = root / f.apps_root.lstrip("/")
    if not site.shell or not (published / site.shell.id / "index.html").exists():
        return set()
    return {a.id for a in site.apps if a.pages and (not a.module or not a.module.startswith("/apps/")
                                                    or (published / a.module.removeprefix("/apps/")).exists())}


def rendered(f: Facts, site_file: Path, root: Path = Path("/")) -> dict[str, tuple[str, int]]:
    """Every generated file: absolute path → (content, mode). `root`: where to look for published
    pages apps (live_pages)."""
    site = site_mod.load(site_file, f)
    live = live_pages(f, site, root)
    home = "/" in site_mod.page_paths(site, live)
    extra = {"generated": f"Generated from {f.site_file} by portal/deploy.py: edit that and rerun the installer.",
             "aliases_sp": "".join(f" {a}" for a in f.aliases), "port": str(f.listen), "signin": SIGNIN,
             "sso_public_key": f"{f.conf_dir('sso')}/sso-public.pem",
             "body_limit": f"client_max_body_size {body};" if (body := site_mod.body_limit(site)) else "",
             "handbook_audience": _audience(site, f, "handbook")} | _front(f)
    admin_group = f.admin_group
    admins = _admins(admin_group)
    extra |= {"admin_group": admin_group,
              "admin_lines": "\n".join(f"portal/service@{f.realm}  ADMCILSP  {p}@{f.realm}"
                                       for u in admins for p in (f"{u}/user", u))
              or f"# (no members of {admin_group} were found when this was rendered)",
              "kdc_dn": _kdc_conf("ldap_kdc_dn") or "<ldap_kdc_dn of kdc.conf>",
              "kadmin_dn": _kdc_conf("ldap_kadmind_dn") or "<ldap_kadmind_dn of kdc.conf>",
              "portal_dn": "<the DN ldapwhoami prints for portal/service>",
              "projects_rdn": f.projects_ou.split(",", 1)[0].partition("=")[2],  # the OU's own name (Projects)
              # the main page: the pages app's once it is published, else the sign-in's own
              "home": "" if home else ("    location = / {   # the main page: the SSO's, so it knows who is signed in\n"
                                       f"        include snippets/{f.name}-proxy.conf;\n"
                                       '        proxy_set_header X-Auth-Token "";\n'
                                       f"        proxy_pass {f.upstream('sso')};\n    }}\n")}
    extra |= {k: f.extra.get(k, default) for k, default in ROUTER_KEYS.items()}
    hosts = f" {site.public.host}" if site.public else ""
    extra |= {"hosts_sp": hosts, "public_locations": textwrap.indent(site_mod.render_public(site, f.name, f), "    ")}
    extra |= _samba(f)
    extra["vault_roots"] = vault_roots_of(f)  # where a vault may be: the vault's service and root's reconciler read one value

    def t(name: str) -> str:
        return f.substitute((TEMPLATES / name).read_text(), extra)

    out = {
        **{f"/etc/systemd/system/{f.service(role)}": (t(f"{role}.service"), 0o644) for role in ROLES},
        # a role with a port listens through systemd's socket, held while the service restarts
        **{f"/etc/systemd/system/{f.unit(role)}.socket": (f.substitute((TEMPLATES / "listen.socket").read_text(), {
            **extra, "socket_unit": f.unit(role), "socket_role": role, "socket_port": str(f.ports[role])}), 0o644)
           for role in LISTENING if f.ports.get(role)},
        **{f"/etc/systemd/system/{f.name}-{h}": (t(h), 0o644) for h in HELPERS},
        f"/etc/nginx/sites-available/{f.domain}.conf": (t("site.conf") + (_public(f, site.public.host, extra) if site.public else ""), 0o644),
        f"/etc/nginx/snippets/{f.name}-proxy.conf": (t("proxy.conf"), 0o644),
        f"/etc/nginx/snippets/{f.name}-apps-map.conf": (site_mod.render_map(site, f.name), 0o644),
        f"/etc/nginx/snippets/{f.name}-apps.conf": (site_mod.render_locations(site, f.name, live), 0o644),
        **{str(Path(f.site_file).parent / name): (p.read_text(), 0o644)
           for name, p in declared.files(site_file, local_file(site_file), f.fetched).items()},
        # the directory's side, applied by its admin on the KDC and the LDAP server (printed at the end)
        f"/etc/{f.name}/directory/kadm5.acl": (t("kadm5.acl"), 0o644),
        f"/etc/{f.name}/directory/slapd-acl.ldif": (t("slapd-acl.ldif"), 0o644),
        f"/etc/{f.name}/directory/projects.ldif": (t("projects.ldif"), 0o644),
        f"/etc/{f.name}/directory/samba.ldif": (t("samba.ldif"), 0o644),
        f"/etc/{f.name}/directory/smb-passdb.conf": (t("smb-passdb.conf"), 0o644),
    }
    if f.router:
        out[f"/etc/{f.name}/router/{f.domain}.conf"] = (t("router.conf"), 0o644)
    return out


def _public(f: Facts, host: str, extra: dict[str, str]) -> str:
    """The server of what anyone reads: a host of its own beside the site's, reached the same way."""
    plain = "" if f.router else f"server {{\n    listen 80;\n    server_name {host};\n    return 301 https://{host}$request_uri;\n}}\n"  # the router sends http on
    return "\n" + f.substitute((TEMPLATES / "public.conf").read_text(), {**extra, "public_server": host}) + plain


def _audience(site, f: Facts, role: str) -> str:  # noqa: ANN001 — site: portal.site.Site
    """The audience the sign-in mints for `role`'s backend: that of the site file's apps whose routes
    reach it. They must agree (the backend checks one); with none, the role's name."""
    found = {a.audience for a in site.apps if a.audience
             and f.upstream(role) in {a.upstream, *(r.upstream for r in a.routes)}}
    if len(found) > 1:
        raise site_mod.SiteError(f"the apps that reach {role} ({f.upstream(role)}) disagree on its audience: "
                                 f"{sorted(found)}")
    return found.pop() if found else role  # no app reaches it: nginx routes nothing there


def _front(f: Facts) -> dict[str, str]:
    """What differs between nginx holding the certificate and a router in front that does: the
    http-level lines before the site's server block (`front`) and its listen lines (`listen`)."""
    if not f.router:
        return {"front": f"server {{\n    listen 80;\n    server_name {f.domain}{''.join(f' {a}' for a in f.aliases)};\n"
                         f"    return 301 https://{f.domain}$request_uri;\n}}\n",
                "listen": f"    listen 443 ssl;\n    http2 on;\n"
                          f"    ssl_certificate     /etc/letsencrypt/live/{f.domain}/fullchain.pem;\n"
                          f"    ssl_certificate_key /etc/letsencrypt/live/{f.domain}/privkey.pem;\n"
                          f"    ssl_protocols TLSv1.2 TLSv1.3;"}
    var = f"${f.name.replace('-', '_')}_via_router"
    front = [f"# TLS ends at the router ({', '.join(f.router)}): it alone may connect, and the client is",
             "# the address it puts in X-Forwarded-For (the limits and the audit log key on it).",
             f"geo $realip_remote_addr {var} {{", "    default 0;", "    127.0.0.1 1;", "    ::1 1;",
             *[f"    {net} 1;" for net in f.router], "}"]
    if f.aliases:
        front += ["server {", f"    listen {f.listen};", f"    server_name {' '.join(f.aliases)};",
                  f"    return 301 https://{f.domain}$request_uri;", "}"]
    listen = [f"    listen {f.listen};", *[f"    set_real_ip_from {net};" for net in f.router],
              "    real_ip_header X-Forwarded-For;", f"    if ({var} = 0) {{ return 403; }}"]
    return {"front": "\n".join(front) + "\n", "listen": "\n".join(listen)}


def _samba(f: Facts) -> dict[str, str]:
    """The placeholders of Samba's side (docs/smb.md): its DN (as the other service DNs of slapd-acl.ldif,
    unless [site] samba_dn), its domain entry, and what only the Samba host knows (its SID, its RID base),
    read here when this is that host."""
    dn = f.extra.get("samba_dn", f"uid=samba,ou=Services,{f.base_dn}")
    return {"samba_dn": dn, "samba_uid": dn.split(",", 1)[0].partition("=")[2],
            "samba_domain_dn": f"sambaDomainName={f.workgroup},{f.base_dn}",
            "samba_ldap_uri": f.extra.get("samba_ldap_uri", SAMBA_LDAP_URI),
            "samba_sid": _net_sid() or "<the SID `net getlocalsid` prints on the Samba host>",
            "samba_rid_base": _samba_param("algorithmic rid base") or SAMBA_RID_BASE,
            # smb.conf's ldap user and group suffixes are relative to the ldap suffix
            "users_rdn": _relative(f.users_ou, f.base_dn), "groups_rdn": _relative(f.groups_ou, f.base_dn)}


def _relative(dn: str, base: str) -> str:
    return dn[:-len(base) - 1] if dn.lower().endswith("," + base.lower()) else dn


def _out(cmd: list[str]) -> str:
    if not shutil.which(cmd[0]):
        return ""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout if r.returncode == 0 else ""


def _net_sid() -> str:
    """The Samba host's own SID ('SID for domain M00NNY is: S-1-5-21-…'), when this is that host."""
    words = _out(["net", "getlocalsid"]).split()
    return words[-1] if words and words[-1].startswith("S-1-") else ""


def _samba_param(name: str) -> str:
    return _out(["testparm", "-s", "--parameter-name", name]).strip()


def _admins(group: str) -> list[str]:
    try:
        return sorted(grp.getgrnam(group).gr_mem)
    except KeyError:
        return []


def _kdc_conf(key: str, path: str = "/etc/krb5kdc/kdc.conf") -> str:
    try:
        for line in Path(path).read_text().splitlines():
            k, _, v = line.partition("=")
            if k.strip() == key:
                return v.strip().strip('"')  # krb5 reads a value in quotes and one without them alike
    except OSError:
        pass
    return ""


def write_rendered(files: dict[str, tuple[str, int]], root: Path) -> None:
    for path, (content, mode) in files.items():
        p = root / path.lstrip("/")
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".new")
        tmp.write_text(content)
        tmp.chmod(mode)
        tmp.replace(p)


# ── installing ───────────────────────────────────────────────────────────


def _ids(user: str) -> tuple[int, int]:
    try:
        return pwd.getpwnam(user).pw_uid, grp.getgrnam(user).gr_gid
    except KeyError:
        return -1, -1


def _chown(p: Path, user: str, real: bool) -> None:
    uid, gid = _ids(user)
    if real and uid >= 0:
        os.chown(p, 0, gid)


def _version(tree: Path) -> str:
    """The version a code tree says it is (its pyproject.toml's), '' where there is none."""
    f = tree / "pyproject.toml"
    m = re.search(r'^version = "([^"]+)"', f.read_text(), re.M) if f.is_file() else None
    return m.group(1) if m else ""


def _digest(tree: Path) -> str:
    """What a tree's own code is, to tell one deploy from the next: its Python, its pages' builds and its site's files."""
    h = hashlib.sha256()
    for top in ("src", "web/dist", *sorted(d.relative_to(tree) for d in tree.glob("apps/*/dist")), "deploy"):
        for f in sorted(p for p in (tree / top).rglob("*") if p.is_file() and "__pycache__" not in p.parts):
            h.update(str(f.relative_to(tree)).encode() + b"\0" + f.read_bytes())
    return h.hexdigest()


def _said_version(was: str, now: str, changed: bool) -> list[str]:
    """The version this deploy brings, and what is left to do about it (docs/site.md, "A version")."""
    if was and was != now:
        return [f"version {was} → {now}: its notice waits on /board for an administrator to read and post, with those of the "
                "versions between that were never told"]
    if was and changed:
        return [f"version {now} as before, and the code changed: a change people meet raises it (pyproject.toml, uv.lock, "
                f"src/refhandbook/releases/<version>.md)"]
    return [f"version {now}"]


def _hand_over(f: Facts, role: str, root: Path, sh: Run, notes: list[str]) -> None:
    """The next instance of a role whose work outlasts an update beside the one there is: it starts, says that it is at work
    (Type=notify), and only then the one before is told to take nothing more. That one ends what it has begun, a run of an
    hour too, and goes by itself; the one started here is what a boot starts. Nobody waits for either."""
    units, unit = root / "etc/systemd/system", f.unit(role)
    before = sorted(x.name for x in (units / "multi-user.target.wants").glob(f"{unit}@*.service"))
    now = f"{unit}@{time.strftime('%Y%m%d-%H%M%S')}.service"
    if sh(["systemctl", "start", now]) != 0:
        sh(["systemctl", "stop", "--no-block", now])
        notes.append(f"{now} did not start (journalctl -u {now}): " + (f"{', '.join(before)} goes on" if before else "nothing runs what is asked for"))
        return
    sh(["systemctl", "enable", now])
    for x in before:
        sh(["systemctl", "disable", x])
        sh(["systemctl", "kill", "--kill-whom=main", "--signal=SIGUSR1", x])
    alone = units / f"{unit}.service"  # as it was before it had instances: told to end, its process alone takes nothing more
    if alone.exists():  # and waits for what it runs. (`stop` tells the runs too: each update ended them all)
        sh(["systemctl", "disable", alone.name])
        sh(["systemctl", "kill", "--kill-whom=main", "--signal=SIGTERM", alone.name])
        alone.unlink()


def _sync_code(src: Path, dst: Path) -> None:
    """Copy the code tree to where the services run it. Every file is made readable by all (0644, 0755
    if it was executable) and every directory 0755, whatever the working tree had: an editor that saves
    a file 0600 would otherwise leave it readable by root alone, and the services (their own users) fail
    to import it."""
    if src.resolve() == dst.resolve():
        return
    dst.mkdir(parents=True, exist_ok=True)
    dst.chmod(0o755)
    keep = set()
    for dirpath, dirnames, filenames in os.walk(src):
        dirnames[:] = [d for d in dirnames if d not in SKIP]
        rel = Path(dirpath).relative_to(src)
        (dst / rel).mkdir(parents=True, exist_ok=True)
        (dst / rel).chmod(0o755)
        keep.add(rel)
        for name in filenames:
            to, new = dst / rel / name, dst / rel / f".{name}.new"
            shutil.copy2(Path(dirpath) / name, new)
            new.chmod(0o755 if new.stat().st_mode & 0o111 else 0o644)
            os.replace(new, to)  # what runs reads its files while they change (the site's frame, a template): the one or the other
            keep.add(rel / name)
    for dirpath, dirnames, filenames in os.walk(dst, topdown=False):  # files the repository no longer has
        rel = Path(dirpath).relative_to(dst)
        if rel.parts and rel.parts[0] in SKIP:
            continue
        for name in filenames:
            if rel / name not in keep and not any(part in SKIP for part in (rel / name).parts):
                (dst / rel / name).unlink()


def _migrate(f: Facts, root: Path, sh: Run, notes: list[str]) -> None:
    """Move a host from the old fixed names to the derived ones, and retire what the site dropped."""
    units = root / "etc/systemd/system"
    for name in RETIRED:
        u = units / name.format(name=f.name)
        if u.exists():
            sh(["systemctl", "disable", "--now", u.name])
            u.unlink()
            notes.append(f"unit {u.name} removed (the site no longer serves WebDAV; its files stay where they are)")
    for role, old in LEGACY.items():
        new = f.unit(role)
        if old == new:
            continue
        found = [u for u in (units / f"{old}.service", units / f"{old}.timer") if u.exists()]
        if not found:
            continue
        for u in found:
            sh(["systemctl", "disable", "--now", u.name])
            u.unlink()
        for base in ("etc", "var/lib", "var/log"):
            a, b = root / base / old, root / base / new
            if a.is_dir() and not b.exists():
                shutil.move(str(a), str(b))
                notes.append(f"moved /{base}/{old} to /{base}/{new}")
        for env in (root / "etc" / new).glob("*.env"):  # paths the old env file spelled out move with it
            text = env.read_text()
            moved = text
            for base in ("etc", "var/lib", "var/log"):
                moved = moved.replace(f"/{base}/{old}/", f"/{base}/{new}/")
            if moved != text:
                env.write_text(moved)
                notes.append(f"{env.relative_to(root)}: paths under {old} now under {new}")
        notes.append(f"unit {old} replaced by {new}")
        for name in UNREAD.get(role, ()):
            if (root / "etc" / new / name).exists():
                notes.append(f"/etc/{new}/{name} is not read any more: carry any override you need into "
                             f"/etc/{new}/{role}.env (its settings now come from the site's facts), then remove it")
    for leftover in LEFTOVERS:
        path = leftover.format(name=f.name)
        if (root / path).exists() and path != f.code.lstrip("/"):
            notes.append(f"/{path} is no longer used: remove it when the new units run")
    for user in LEFTOVER_USERS:
        if _ids(user)[0] >= 0 and user not in {f.user(r) for r in ROLES}:
            notes.append(f"the system user {user} is no longer used: userdel {user} when the new units run")


def _fill_secret(env: Path, key: str) -> bool:
    """Give `key` a fresh value if the file has it empty or too short (the service would not start);
    a good one, or one read from a file (<key>_FILE), is left alone."""
    lines = env.read_text().splitlines()
    if any(ln.startswith(f"{key}_FILE=") and ln.split("=", 1)[1].strip() for ln in lines):
        return False
    found = [i for i, ln in enumerate(lines) if ln.startswith(f"{key}=")]
    if found and len(lines[found[-1]].split("=", 1)[1].strip()) >= 32:
        return False
    line = f"{key}={secrets.token_urlsafe(48)}"
    if found:
        lines[found[-1]] = line
    else:
        lines.append(line)
    env.write_text("\n".join(lines) + "\n")
    return True


def _key_pair(module: str, directory: Path, private: str, public: str, sh: Run, python: Path, notes: list[str],
              owner: tuple[int, int] | None, *named: str) -> None:
    """A key pair made once by `python -m <module> ... <directory>` (portal.tokens, the agent keys); the
    private half 0400 (owned by `owner`, else root's), the public half 0644."""
    if not (directory / private).exists():
        verb = "genkey" if module == "portal.tokens" else "gen"
        if sh([str(python), "-m", module, verb, str(directory), *named]) == 0:
            notes.append(f"made the key pair {private}, {public} in /{directory.relative_to(directory.anchor)}")
        else:
            notes.append(f"could not make {private} in {directory}: rerun the installer")
    if (directory / private).exists():
        if owner is not None:
            os.chown(directory / private, *owner)
        (directory / private).chmod(0o400)
    if (directory / public).exists():
        (directory / public).chmod(0o644)


def _secrets(f: Facts, site, root: Path, sh: Run, real: bool, notes: list[str]) -> None:  # noqa: ANN001 — site: portal.site.Site
    """The files made once: each role's env file (with its secret), the SSO's token keys, the agent keys."""
    for role, secret_key in ENV_FILES.items():
        d = root / "etc" / f.unit(role)
        d.mkdir(parents=True, exist_ok=True)
        d.chmod(0o755)  # as systemd keeps a ConfigurationDirectory: the secrets carry their own modes
        env = d / f"{role}.env"
        if not env.exists():
            env.write_text(f.substitute((TEMPLATES / f"{role}.env").read_text(), {"secret": secrets.token_urlsafe(48)}))
            notes.append(f"made {env.relative_to(root)}" + (" with a fresh secret" if secret_key else ""))
        elif secret_key and _fill_secret(env, secret_key):  # a hand-made file with the secret left empty
            notes.append(f"{env.relative_to(root)}: {secret_key} was empty or short, now a fresh secret")
        env.chmod(0o640)  # every time: a file made by hand may have been left world-readable
        _chown(env, f.user(role), real)
    python = root / f.code.lstrip("/") / ".venv/bin/python"
    sso_ids = _ids(f.user("sso"))
    _key_pair("portal.tokens", root / "etc" / f.unit("sso"), "sso-signing.pem", "sso-public.pem", sh, python, notes,
              sso_ids if real and sso_ids[0] >= 0 else None)  # the SSO signs; every backend reads the public half
    # who a model acts for: the handbook signs it, the sign-in checks it (portal/acting.py)
    book_ids = _ids(f.user("handbook"))
    _key_pair("portal.tokens", root / "etc" / f.unit("handbook"), "handbook-signing.pem", "handbook-public.pem", sh, python, notes,
              book_ids if real and book_ids[0] >= 0 else None, "handbook")
    # who tells people of something ([notice] of an app's file): the service that answers the app signs what it says (portal/voice.py)
    for role in sorted({site_mod.speaker(site, f, a.id) for a in site.apps if a.notices} - {"", "handbook"}):
        ids = _ids(f.user(role))
        _key_pair("portal.tokens", root / "etc" / f.unit(role), f"{role}-signing.pem", f"{role}-public.pem", sh, python, notes, ids if real and ids[0] >= 0 else None, role)
    # the runner's credential (LoadCredential reads it as root); the server holds the public half
    _key_pair("refhandbook.agents.keys", root / "etc" / f.unit("handbook"), "agent-keys", "agent-keys.pub", sh,
              python, notes, None)


def _admin_principal(f: Facts) -> str:
    out = subprocess.run(["klist"], capture_output=True, text=True) if shutil.which("klist") else None
    for line in (out.stdout.splitlines() if out and out.returncode == 0 else []):
        if line.startswith("Default principal:"):
            return line.split(":", 1)[1].strip()
    return f"<your-admin>/admin@{f.realm}"


def _keytabs(f: Facts, root: Path) -> list[str]:
    """What only an admin can do: the keytabs, with the exact commands. The HTTP key goes to the SSO
    alone (the installed portal runs behind it and never checks a password): each ktadd makes a new
    key, so extracting it a second time elsewhere would break the first copy."""
    todo, admin = [], _admin_principal(f)
    host = f.domain
    need = [(f.unit("portal"), "portal.keytab", f"portal/service@{f.realm}", "the portal's kadmin identity"),
            (f.unit("sso"), "http.keytab", f"HTTP/{host}@{f.realm}", "proves the KDC on the site sign-in")]
    for unit, name, princ, why in need:
        p = root / "etc" / unit / name
        if not p.exists():
            todo.append(f"# {why}\nkadmin -p {admin} -q 'ktadd -k /etc/{unit}/{name} {princ}' "
                        f"&& chown root:{unit} /etc/{unit}/{name} && chmod 0440 /etc/{unit}/{name}")
    return todo


def _fetch_packages(src: Path, venv: Path, sh: Run) -> None:
    """What this version needs that the virtualenv has not is brought while the version before runs: a large one takes a
    while. Nothing is taken out, and the site's own code is not in it. If it fails, _sync_venv does it all, and says so."""
    if uv := shutil.which("uv"):
        sh(["env", f"UV_PROJECT_ENVIRONMENT={venv}", "UV_PYTHON_DOWNLOADS=never", uv, "sync", "--frozen", "--no-dev", "--extra", "kerberos",
            "--inexact", "--no-install-project", "--project", str(src), "--python", sys.executable])


def _sync_venv(code: Path, venv: Path, sh: Run) -> int:
    """The virtualenv from uv.lock (`uv sync --frozen`), with the Python this installer runs on (the
    system's: the service users can reach it). python-gssapi builds against the Kerberos headers; they
    are installed and the sync retried once if it fails where apt-get exists."""
    uv = shutil.which("uv")
    if uv is None:
        print("uv is required (https://docs.astral.sh/uv/): install it, then rerun", file=sys.stderr)
        return 1
    sync = ["env", f"UV_PROJECT_ENVIRONMENT={venv}", "UV_PYTHON_DOWNLOADS=never", uv, "sync", "--frozen", "--no-dev",
            "--extra", "kerberos", "--project", str(code), "--python", sys.executable]
    if sh(sync) == 0:
        return 0
    if shutil.which("apt-get"):
        sh(["apt-get", "install", "-y", "-q", "libkrb5-dev", "gcc"])
        if sh(sync) == 0:
            return 0
    print("uv could not build the virtualenv (see above; the Kerberos headers, libkrb5-dev or krb5-devel, and a "
          "C compiler are needed): the units were not touched", file=sys.stderr)
    return 1


def _fetch(app: str, source: declared.Source, at: Path, sh: Run) -> int:
    """An app that comes from a repository: its files at `rev`, under `at`. What was built from another rev goes, so a
    build that is published is one of the rev the site file names; its packages (node_modules) stay for the next build."""
    taken, want = at / ".git" / "taken", f"{source.git} {source.rev}\n"
    if taken.is_file() and taken.read_text() == want:
        return 0
    at.mkdir(parents=True, exist_ok=True)
    git = ["git", "-C", str(at)]
    for step in (["init", "-q"], ["fetch", "-q", "--depth", "1", source.git, source.rev],
                 ["checkout", "-q", "--force", "--detach", "FETCH_HEAD"], ["clean", "-qxfd", "-e", "node_modules"]):
        if sh([*git, *step]) != 0:
            print(f"{app}: {source.git} at {source.rev} could not be fetched (above): nothing was touched", file=sys.stderr)
            return 1
    taken.write_text(want)
    return 0


def _gather(f: Facts, site_file: Path, sh: Run) -> int:
    """Every app of the list is where its source says, before anything is touched: an app that is not would leave the
    site without a word, and with it the page people have."""
    for app, source in declared.sources(site_file, local_file(site_file)).items():
        if source.git and _fetch(app, source, Path(f.fetched) / app, sh) != 0:
            return 1
    absent = site_mod.load(site_file, f).absent
    for app, where in absent.items():
        print(f"{app}: no {declared.APP_FILE} at {where} (from {REPO}): put the app there, say where it is in [source] of "
              f"{local_file(site_file)}, or take it off `apps`; nothing was touched", file=sys.stderr)
    return int(bool(absent))


def install(site_file: Path, root: Path = Path("/"), sh: Run = _run, src: Path = REPO) -> int:
    real = root == Path("/")
    if real and os.geteuid() != 0:
        print("run as root: sudo deploy/install.sh", file=sys.stderr)
        return 1
    f = facts(str(site_file))
    notes: list[str] = []
    print(f"site {f.name}: realm {f.realm}, domain {f.domain}, code {f.code}")
    if _gather(f, site_file, sh) != 0:
        return 1
    if apart := [f"{x}: not built, and the rest is" for x in _half_built(f, site_file, src, root)] or _apart(f, site_file, src):
        print("the site and its apps were not built together:", *apart, sep="\n  ", file=sys.stderr)
        print(f"build them (cd {src} && npm ci && npm run build), see that it ends without an error, and run this again; nothing was touched", file=sys.stderr)
        return 1
    _migrate(f, root, sh, notes)
    for role in USERS:
        if _ids(f.user(role))[0] < 0:
            sh(["useradd", "--system", "--no-create-home", "--home-dir", "/nonexistent", "--shell", "/usr/sbin/nologin",
                f.user(role)])
    code = root / f.code.lstrip("/")
    venv = code / ".venv"
    # What takes time, or may say no, comes before anything is changed: from here to the restarts the site is of two versions
    ahead = (venv / "bin/refhandbook").is_file()
    if ahead:
        _fetch_packages(src, venv, sh)
        if sh(["env", f"PYTHONPATH={src / 'src'}", "PYTHONDONTWRITEBYTECODE=1", str(venv / "bin/python"), "-m", "refhandbook.cli", "stores", "--site", str(site_file), "check"]) != 0:
            print("a store cannot be brought to this version's form (NO, above): nothing was touched, and the version before "
                  "goes on. Mend what it says and run this again.", file=sys.stderr)
            return 1
    was, before = _version(code), _digest(code)
    _sync_code(src, code)
    notes += _said_version(was, _version(code), before != _digest(code))
    if _sync_venv(code, venv, sh) != 0:
        return 1
    if not ahead and sh([str(venv / "bin/refhandbook"), "stores", "--site", str(site_file), "check"]) != 0:
        print("a store cannot be brought to this version's form (NO, above): the units were not touched and the stores "
              f"are as they were. {f.code} holds this version: mend what it says and run this again.", file=sys.stderr)
        return 1
    (root / f.apps_root.lstrip("/")).mkdir(parents=True, exist_ok=True)
    # an app whose build is in the code tree is published first, so the nginx files below already send its paths to it
    # (and, without a build, leave them where they were); the shell before the others, which ask it for what they share
    for a in sorted((a for a in site_mod.load(site_file, f).apps if a.build), key=lambda a: bool(a.module)):
        if not (src / a.build).is_dir():
            built = Path(os.path.normpath(src / a.build))
            notes.append(f"{a.id}: no build at {a.build} (cd {src if built.is_relative_to(src) else built.parent} && npm ci && npm run build); "
                         "its paths stay as they are until it is published")
        elif install_app(f, site_file, a.id, src / a.build, root) != 0:
            notes.append(f"{a.id}: not published (above); what it had stays")
    if site_mod.load(site_file, f).public and "contact" not in f.extra:
        notes.append(f"the blog names nobody to write to about a post, so its page on reports is not there: set contact in [site] of {local_file(f.site_file)} (docs/blocking.md)")
    files = rendered(f, site_file, root)
    write_rendered(files, root)
    beside = root / Path(f.site_file).parent.relative_to("/")
    for p in [local_file(beside / "site.toml"), declared.look_file(beside / "site.toml"), *(beside / "apps").glob("*.toml")]:
        if f"/{p.relative_to(root)}" not in files:  # dropped from the source: the installed copy goes too
            p.unlink(missing_ok=True)
    enabled = root / "etc/nginx/sites-enabled" / f"{f.domain}.conf"
    enabled.parent.mkdir(parents=True, exist_ok=True)
    if not enabled.is_symlink():
        enabled.unlink(missing_ok=True)
        enabled.symlink_to(f"../sites-available/{f.domain}.conf")
    _secrets(f, site_mod.load(site_file, f), root, sh, real, notes)
    if shutil.which("nginx") and sh(["nginx", "-t"]) != 0:
        print("nginx -t failed: nothing restarted", file=sys.stderr)
        return 1
    units = [f.service(role) for role in ROLES if role not in INSTANCES]
    sh(["systemctl", "daemon-reload"])
    # the storage roots, then the mounts into them: the handbook's and the vault's units see the staged
    # directories from their start
    for helper in ("provision", "mounts", "vault-mounts"):
        sh(["systemctl", "enable", "--now", f"{f.name}-{helper}.timer"])
        sh(["systemctl", "enable", "--now", f"{f.name}-{helper}.path"])
        sh(["systemctl", "enable", f"{f.name}-{helper}.service"])
        sh(["systemctl", "restart", f"{f.name}-{helper}.service"])
    # Each listening service takes its port from a socket unit that stays open across restarts, so an
    # update refuses no connection: they wait in the socket's queue for the new process. Moving onto
    # the sockets the first time stops the service once (it holds the port the socket needs).
    for role in LISTENING:
        sock = f"{f.unit(role)}.socket"
        if sh(["systemctl", "is-active", "--quiet", sock]) != 0:
            sh(["systemctl", "stop", f"{f.unit(role)}.service"])
            sh(["systemctl", "enable", "--now", sock])
    sh(["systemctl", "enable", *units])
    for u in units:  # one at a time: the rest of the site keeps serving meanwhile
        sh(["systemctl", "restart", u])
    for role in INSTANCES:
        _hand_over(f, role, root, sh, notes)
    sh(["systemctl", "reload", "nginx"])
    if sh([str(venv / "bin/refhandbook"), "sandbox-check"]) != 0:
        notes.append(f"the handbook's sandbox is not fully available here (above): {f.unit('runner')} needs user "
                     "namespaces and seccomp")
    for n in notes:
        print("·", n)
    print(f"\nThe directory's side, for its admin to merge (on the KDC, and the LDAP server):\n"
          f"  /etc/{f.name}/directory/kadm5.acl       into /etc/krb5kdc/kadm5.acl, then restart krb5-admin-server\n"
          f"  /etc/{f.name}/directory/slapd-acl.ldif  merge with the current olcAccess (instructions inside)\n"
          f"  /etc/{f.name}/directory/projects.ldif   ldapadd once: the projects' OU (docs/projects.md)\n"
          f"  /etc/{f.name}/directory/samba.ldif      Samba's side of SMB passwords, step by step (docs/smb.md)\n"
          f"  /etc/{f.name}/directory/smb-passdb.conf into [global] of smb.conf on the Samba host")
    if f.router:
        print(f"\nThe router's side, for its admin to merge (TLS ends there; this host serves plain HTTP on "
              f":{f.listen} to {', '.join(f.router)} only):\n  /etc/{f.name}/router/{f.domain}.conf")
        unset = [k for k in ROUTER_KEYS if k not in f.extra]
        if unset:
            print(f"  still placeholders in it: set {', '.join(unset)} in [site] of {local_file(f.site_file)}")
    print(f"\nThe units everyone's containers may stand on: a user's own given to all, or the bundled recipes built "
          f"(Python, Node, Rust; uses the network):\n"
          f"  sudo -u {f.user('handbook')} {venv}/bin/refhandbook layers share --from USER --data-dir /var/lib/{f.unit('handbook')}\n"
          f"  sudo -u {f.user('handbook')} {venv}/bin/refhandbook layers build --data-dir /var/lib/{f.unit('handbook')}")
    print(f"An image for the sandboxes to be containers of (docs/agents.md \"Images\" makes the archive):\n"
          f"  … | sudo -u {f.user('handbook')} {venv}/bin/refhandbook images import NAME - --data-dir /var/lib/{f.unit('handbook')}")
    todo = _keytabs(f, root)
    if todo:
        print("\nOnly an admin can do these (then: systemctl restart "
              f"{f.unit('portal')} {f.unit('sso')}):\n\n" + "\n\n".join(todo))
    return 0


# What a built module asks another for at its address (never bundled: web/modules.mjs), and what a module gives.
_ASKS = re.compile(r"""\b(?:import|export)\s*(?:\{([^{}]*)\}\s*from\s*|\*\s*(?:as\s+[\w$]+\s+)?from\s*|\(\s*)?["'`](/(?:auth/static|apps)/[^"'`]+\.js)["'`]""")
_GIVES = re.compile(r"export\s*(?:\{([^{}]*)\}|(?:async\s+)?(?:function\*?|class|const|let|var)\s+([\w$]+))")


def _digest_of(build: Path) -> dict[str, str]:
    return {p.relative_to(build).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in build.rglob("*") if p.is_file()}


def _lacks(app_id: str, dist: Path, f: Facts, root: Path) -> list[str]:
    """What the modules of a build ask the site for and it does not have: the frame, a shared module, another app's, or a
    name in one. Such a build would open on a page that says its files did not come (web/frame/bring.ts)."""
    return _missing(dist, {"/auth/static/": root / f.code.lstrip("/") / "src/portal/static", f"/apps/{app_id}/": dist, "/apps/": root / f.apps_root.lstrip("/")})


def _missing(dist: Path, places: dict[str, Path]) -> list[str]:
    """What is asked for at the addresses of `places` and is not in their folders; what is asked for elsewhere is not looked at."""
    given: dict[str, set[str]] = {}
    out = set()
    for p in dist.rglob("*.js"):
        for names, at in _ASKS.findall(p.read_text(errors="replace")):
            if (top := next((x for x in places if at.startswith(x)), None)) is None:
                continue
            if at not in given:
                module = places[top] / at.removeprefix(top)
                given[at] = {n for many, one in _GIVES.findall(module.read_text(errors="replace"))
                             for n in ([one] if one else [x.split(" as ")[-1].strip() for x in many.split(",")])} if module.is_file() else set()
            if not given[at]:
                out.add(at)
            else:
                out |= {f"{name} of {at}" for x in names.split(",") if (name := x.split(" as ")[0].strip()) and name not in given[at]}
    return sorted(out)


def _whole(app, dist: Path) -> str:  # noqa: ANN001 — app: portal.site.App
    """What a build must have to be this app's, and lacks ('' when it is whole): the modules the site's files name, or — the
    shell, which has none — the page."""
    own = f"/apps/{app.id}/"
    named = [m.removeprefix(own) for m in (app.module, app.provides, *(w.href for w in app.widgets)) if m.startswith(own)]
    return next((x for x in (named if app.module else ["index.html"]) if not (dist / x).is_file()), "")


def _hosted(f: Facts, site_file: Path, app_id: str):  # noqa: ANN202
    app = next((a for a in site_mod.load(site_file, f).apps if a.id == app_id), None)
    if app is None or app.static is not True:
        print(f"{app_id}: no app with a build of its own in {site_file}", file=sys.stderr)
        return None
    return app


def _publications(target: Path) -> list[Path]:
    """The builds of an app that are kept, in the order they were published; <id> is a symlink onto the one that is served."""
    return sorted(x for x in target.parent.glob(f".{target.name}.*") if x.is_dir() and x.name[len(target.name) + 2:].isdigit())


def _serve(target: Path, build: Path) -> None:
    """Swap the symlink in one rename: nginx serves the one build or the other, never a half-copied or missing one."""
    link = target.with_name(f".{target.name}.link")
    link.unlink(missing_ok=True)
    link.symlink_to(build.name)
    os.replace(link, target)


def _half_built(f: Facts, site_file: Path, src: Path, root: Path) -> list[str]:
    """What of this tree is not built while the rest is. An app nobody ever published would be left with no page: nginx would send
    its addresses nowhere. (One published before keeps what it has.) And the shell, without which none of them is right."""
    built = _builds(f, site_file, src)
    shell = [a.id for a in site_mod.load(site_file, f).apps if a.build and not a.module]
    if not any(built[x].is_dir() for x in shell):  # its build failed, and theirs went on
        return shell if any(d.is_dir() for d in built.values()) else []
    return [x for x, d in built.items() if x not in shell and not d.is_dir() and not (root / f.apps_root.lstrip("/") / x).exists()]


def _builds(f: Facts, site_file: Path, src: Path) -> dict[str, Path]:
    """Where this tree's own builds are, the shell's among them: {id: folder}. Those of other repositories are not its to judge."""
    at = {a.id: Path(os.path.normpath(src / a.build)) for a in site_mod.load(site_file, f).apps if a.build}
    return {x: d for x, d in at.items() if d.is_relative_to(src)}


def _apart(f: Facts, site_file: Path, src: Path) -> list[str]:
    """The builds of this tree that were not made together: what one asks another for and it does not give. An app that finds
    no answer is not published (install_app), and the site would be of two versions, its server the new one."""
    built = {x: d for x, d in _builds(f, site_file, src).items() if d.is_dir()}
    places = {"/auth/static/": src / "src/portal/static", **{f"/apps/{x}/": d for x, d in built.items()}}
    return [f"{x} asks for {', '.join(lacks)}" for x, d in built.items() if (lacks := _missing(d, places))]


def install_app(f: Facts, site_file: Path, app_id: str, dist: Path, root: Path = Path("/")) -> int:
    """Publish an app's built files (its `dist`) at /apps/<id>/: copied into a directory of their own under <apps_root>, which
    <id> then points to. What was served until then is kept (put_back); a build that is served already is left as it is, so
    that the one kept is the one before a change and not a copy of the same."""
    if (app := _hosted(f, site_file, app_id)) is None:
        return 1
    if lacks := _whole(app, dist):
        print(f"{dist}: no {lacks}, which the site's files name (build the app first: npm ci && npm run build)", file=sys.stderr)
        return 1
    if lacks := _lacks(app_id, dist, f, root):
        print(f"{app_id}: not published. The build asks the site for what it does not have: {', '.join(lacks)}. It was built with a newer "
              "site than the one installed: install the site first (sudo deploy/install.sh)", file=sys.stderr)
        return 1
    target = root / f.apps_root.lstrip("/") / app_id
    served = target.resolve() if target.is_symlink() and target.exists() else None
    if served and _digest_of(served) == _digest_of(dist):
        print(f"/apps/{app_id}/ serves this build already")
        return 0
    new = target.with_name(f".{app_id}.{time.time_ns()}")  # never the name of the build being served
    shutil.rmtree(new, ignore_errors=True)
    shutil.copytree(dist, new)
    for p in [new, *new.rglob("*")]:
        p.chmod(0o755 if p.is_dir() else 0o644)  # nginx's to read, whatever the build left
    if target.exists() and not target.is_symlink():  # the layout before symlinks: kept aside, then dropped
        target.rename(target.with_name(f".{app_id}.before"))
    _serve(target, new)
    for x in [*_publications(target), target.with_name(f".{app_id}.before")]:  # this build and the one before stay
        if x not in (new, served):
            shutil.rmtree(x, ignore_errors=True)
    print(f"published {dist} at /apps/{app_id}/ ({target})" + (f"; `--back {app_id}` puts back what was there" if served else ""))
    return 0


def put_back(f: Facts, site_file: Path, app_id: str, root: Path = Path("/")) -> int:
    """Serve the publication before the one that is served; asked again, that one. The next install publishes what is built."""
    if (app := _hosted(f, site_file, app_id)) is None:
        return 1
    target = root / f.apps_root.lstrip("/") / app_id
    served = target.resolve() if target.is_symlink() and target.exists() else None
    before = next((x for x in reversed(_publications(target)) if x != served), None)
    if served is None or before is None:
        print(f"{app_id}: no publication before this one is kept; nothing was changed", file=sys.stderr)
        return 1
    if lacks := _whole(app, before):
        print(f"{app_id}: the publication before has no {lacks}, which the site's files name now: it is of an older declaration. Install "
              "the version of the site it came with; nothing was changed", file=sys.stderr)
        return 1
    _serve(target, before)
    at = time.strftime("%Y-%m-%d %H:%M", time.localtime(int(before.name.rsplit(".", 1)[1]) / 1e9))
    print(f"/apps/{app_id}/ serves the build published {at} again; the same command brings back the one it had")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="deploy/install.sh", description=__doc__.split("\n")[0])
    p.add_argument("site", nargs="?", default=str(REPO / "deploy" / "site.toml"))
    p.add_argument("--render-into", metavar="DIR", help="only render every file under DIR (nothing installed)")
    p.add_argument("--check", action="store_true", help="print the derived facts and the services, and exit")
    p.add_argument("--app", nargs=2, metavar=("ID", "DIST"),
                   help="publish an app's built files at /apps/ID/ (an app with a build of its own)")
    p.add_argument("--back", metavar="ID", help="serve the publication of an app before the one that is served")
    a = p.parse_args(argv)
    site_file = Path(a.site)
    f = facts(str(site_file))
    if a.check:
        for k in ("realm", "name", "domain", "base_dn", "users_ou", "groups_ou", "ldap_uri", "issuer", "http_service",
                  "code"):
            print(f"{k:13} {getattr(f, k)}")
        print(f"{'tls':13} " + (f"at the router ({', '.join(f.router)}), plain HTTP on :{f.listen}" if f.router
                                 else f"nginx (/etc/letsencrypt/live/{f.domain})"))
        for role in ROLES:
            print(f"{'unit':13} {f.unit(role)}")
        site = site_mod.load(site_file, f)
        for app in site.apps:
            print(f"{'app':13} {app.id} ({app.audience or '-'}, {len(app.routes)} routes)")
        for app, where in site.absent.items():
            print(f"{'app':13} {app}: not there (no {declared.APP_FILE} at {where})")
        return 0
    if a.app:
        if os.geteuid() != 0:
            print("run as root: sudo deploy/install.sh --app ID DIST", file=sys.stderr)
            return 1
        return install_app(f, site_file, a.app[0], Path(a.app[1]))
    if a.back:
        if os.geteuid() != 0:
            print("run as root: sudo deploy/install.sh --back ID", file=sys.stderr)
            return 1
        return put_back(f, site_file, a.back)
    if a.render_into:
        write_rendered(rendered(f, site_file), Path(a.render_into))
        print(f"rendered into {a.render_into}")
        return 0
    return install(site_file)


if __name__ == "__main__":
    sys.exit(main())
