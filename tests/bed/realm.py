"""The directory and the KDC of the bed, as their administrator sets them up once by hand on a host: OpenLDAP and MIT Kerberos
with its principals in it (kldap), the certificates, and the first people. What the site's installer renders for that
administrator (/etc/<name>/directory) is merged here as its notes say (`merge`)."""

from __future__ import annotations

import gzip
import os
import re
import secrets
import shutil
import subprocess
from pathlib import Path
from textwrap import dedent

CERTS, KRB, LDAP = Path("/etc/ssl/bed"), Path("/etc/krb5kdc"), Path("/etc/ldap")
SOCKET = "ldapi://%2Frun%2Fslapd%2Fldapi"
UNITS = Path("/etc/systemd/system")
SEED = CERTS / "seed"  # made with the realm: every password of the bed comes from it, and none is written in the repository


def run(*argv: str, given: str = "", **env: str) -> str:
    r = subprocess.run(argv, input=given, capture_output=True, text=True, env=os.environ | env)
    if r.returncode:
        raise SystemExit(f"{' '.join(argv)[:300]}\n{r.stdout[-2000:]}{r.stderr[-2000:]}")
    return r.stdout


def write(path: Path | str, text: str, mode: int = 0o644) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(text).lstrip("\n"))
    path.chmod(mode)


class Realm:
    def __init__(self, host: dict):
        self.host, self.realm, self.ports, self.at = host, host["realm"], host["ports"], host["address"]
        self.domain = self.realm.lower()
        self.name = self.domain.partition(".")[0]
        self.base = ",".join(f"dc={x}" for x in self.domain.split("."))
        self.ldap = f"ldap.{self.domain}"
        self.hosts = [self.ldap, f"www.{self.domain}", f"blog.{self.domain}", f"kdc.{self.domain}"]
        self.uri = f"ldaps://{self.ldap}:{self.ports['ldaps']}"
        self.portal_dn = f"uid=portal,ou=Services,{self.base}"
        self.kdc_dn, self.kadmin_dn = f"uid=kdc,ou=Services,{self.base}", f"uid=kadmin,ou=Services,{self.base}"

    @staticmethod
    def seed() -> str:
        if not SEED.exists():
            write(SEED, secrets.token_hex(16), 0o600)
        return SEED.read_text()

    def key_of(self, uid: str) -> str:
        """What a person of the bed signs in with."""
        return f"{uid.capitalize()}-{self.seed()[:12]}"

    # ── what every start needs: names, for a container's own are gone with it
    def names(self) -> None:
        line = f"{self.at}\t{' '.join(self.hosts)}\n"
        hosts = Path("/etc/hosts")
        if line not in hosts.read_text():
            hosts.write_text(hosts.read_text() + line)
        for d in ("/run/slapd", "/run/krb5kdc", "/var/log/bed"):
            Path(d).mkdir(parents=True, exist_ok=True)

    def make(self) -> None:
        self.names()
        self.certificates()
        self.kerberos_files()
        self.directory()

    def certificates(self) -> None:
        CERTS.mkdir(parents=True, exist_ok=True)
        ec = ("-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes")
        run("openssl", "req", "-x509", *ec, "-days", "3650", "-subj", "/CN=The test bed's own CA", "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign", "-keyout", str(CERTS / "ca.key"), "-out", str(CERTS / "ca.pem"))
        for name, hosts in (("ldap", [self.ldap]), ("www", self.hosts[1:3])):
            run("openssl", "req", "-new", *ec, "-subj", f"/CN={hosts[0]}", "-keyout", str(CERTS / f"{name}.key"), "-out", str(CERTS / f"{name}.csr"))
            write(CERTS / f"{name}.ext", f"subjectAltName={','.join(f'DNS:{h}' for h in hosts)}\nbasicConstraints=CA:FALSE\nextendedKeyUsage=serverAuth\n")
            run("openssl", "x509", "-req", "-in", str(CERTS / f"{name}.csr"), "-CA", str(CERTS / "ca.pem"), "-CAkey", str(CERTS / "ca.key"), "-CAcreateserial", "-days", "3650",
                "-extfile", str(CERTS / f"{name}.ext"), "-out", str(CERTS / f"{name}.pem"))
        write(LDAP / "ldap.conf", f"BASE {self.base}\nURI {self.uri}\nTLS_CACERT {CERTS}/ca.pem\nSASL_NOCANON on\n")

    def kerberos_files(self) -> None:
        p = self.ports
        write("/etc/krb5.conf", f"""
            [libdefaults]
                default_realm = {self.realm}
                dns_lookup_realm = false
                dns_lookup_kdc = false
                rdns = false
                dns_canonicalize_hostname = false
                udp_preference_limit = 1
            [realms]
                {self.realm} = {{
                    kdc = {self.at}:{p['kdc']}
                    admin_server = {self.at}:{p['kadmin']}
                    kpasswd_server = {self.at}:{p['kpasswd']}
                }}
            [domain_realm]
                .{self.domain} = {self.realm}
                {self.domain} = {self.realm}
            """)
        write(KRB / "kdc.conf", f"""
            [kdcdefaults]
                kdc_listen = {self.at}:{p['kdc']}
                kdc_tcp_listen = {self.at}:{p['kdc']}
            [realms]
                {self.realm} = {{
                    kadmind_listen = {self.at}:{p['kadmin']}
                    kpasswd_listen = {self.at}:{p['kpasswd']}
                    database_module = directory
                    acl_file = {KRB}/kadm5.acl
                    key_stash_file = {KRB}/stash
                    default_principal_flags = +preauth
                    max_life = 10h
                }}
            [dbmodules]
                directory = {{
                    db_library = kldap
                    ldap_kerberos_container_dn = cn=krb5,{self.base}
                    ldap_kdc_dn = {self.kdc_dn}
                    ldap_kadmind_dn = {self.kadmin_dn}
                    ldap_service_password_file = {KRB}/service.keyfile
                    ldap_servers = "{SOCKET}"
                    ldap_conns_per_server = 5
                }}
            """)
        write(KRB / "kadm5.acl", self.acl())
        unit = "[Service]\nExecStart={0}\nRestart=on-failure\n"
        write(UNITS / "slapd.service", f"[Service]\nEnvironment=KRB5_KTNAME={LDAP}/ldap.keytab SASL_NOCANON=on\n"
                                       f"ExecStart=/usr/sbin/slapd -d none -h '{SOCKET} ldaps://{self.ldap}:{p['ldaps']}' -F {LDAP}/slapd.d\n")
        write(UNITS / "krb5-kdc.service", unit.format("/usr/sbin/krb5kdc -n"))
        write(UNITS / "krb5-admin-server.service", unit.format("/usr/sbin/kadmind -nofork"))

    def acl(self) -> str:
        return f"*/admin@{self.realm}  *\n"

    def keys(self) -> str:
        """The directory's own rule for the KDC's container, which the site's rules know nothing of."""
        return f'to dn.subtree="cn=krb5,{self.base}" by dn.exact="{self.kadmin_dn}" write by dn.exact="{self.kdc_dn}" write by * none'

    def directory(self) -> None:
        me = ["gidNumber=0+uidNumber=0", "gidNumber=1000+uidNumber=1000"]  # a layer is made as root, a run is not
        manage = "\n".join(f"  by dn.exact=\"{x},cn=peercred,cn=external,cn=auth\" manage" for x in me)
        shutil.rmtree(LDAP / "slapd.d", ignore_errors=True)
        (LDAP / "slapd.d").mkdir(parents=True)
        Path("/var/lib/ldap").mkdir(parents=True, exist_ok=True)
        extra = LDAP / "schema/bed"
        extra.mkdir(exist_ok=True)
        (extra / "kerberos.ldif").write_bytes(gzip.decompress(Path("/usr/share/doc/krb5-kdc-ldap/kerberos.openldap.ldif.gz").read_bytes()))
        schemas = [*(LDAP / "schema" / f"{n}.ldif" for n in ("core", "cosine", "nis", "inetorgperson")), extra / "kerberos.ldif", Path("/usr/share/doc/samba/examples/LDAP/samba.ldif")]
        user = f"uid=([^/,]+)/user,(cn={self.domain},)?cn=gssapi,cn=auth"
        config = f"""
            dn: cn=config
            objectClass: olcGlobal
            cn: config
            olcArgsFile: /run/slapd/slapd.args
            olcPidFile: /run/slapd/slapd.pid
            olcTLSCACertificateFile: {CERTS}/ca.pem
            olcTLSCertificateFile: {CERTS}/ldap.pem
            olcTLSCertificateKeyFile: {CERTS}/ldap.key
            olcSaslHost: {self.ldap}
            olcSaslRealm: {self.realm}
            olcAuthzRegexp: {{0}}"{user}" "uid=$1,ou=Users,{self.base}"
            olcAuthzRegexp: {{1}}"uid=portal/service,(cn={self.domain},)?cn=gssapi,cn=auth" "{self.portal_dn}"
            olcLogLevel: none

            dn: cn=module{{0}},cn=config
            objectClass: olcModuleList
            cn: module{{0}}
            olcModulePath: /usr/lib/ldap
            olcModuleLoad: back_mdb
            olcModuleLoad: unique

            dn: cn=schema,cn=config
            objectClass: olcSchemaConfig
            cn: schema

            """
        tail = f"""
            dn: olcDatabase={{-1}}frontend,cn=config
            objectClass: olcDatabaseConfig
            objectClass: olcFrontendConfig
            olcDatabase: {{-1}}frontend
            olcSizeLimit: unlimited

            dn: olcDatabase={{0}}config,cn=config
            objectClass: olcDatabaseConfig
            olcDatabase: {{0}}config
            olcAccess: to *
            @@manage@@

            dn: olcDatabase={{1}}mdb,cn=config
            objectClass: olcDatabaseConfig
            objectClass: olcMdbConfig
            olcDatabase: {{1}}mdb
            olcDbDirectory: /var/lib/ldap
            olcDbMaxSize: 268435456
            olcSuffix: {self.base}
            olcRootDN: cn=admin,{self.base}
            olcRootPW: {self.seed()}
            olcAccess: {{0}}{self.keys()}
            olcAccess: {{1}}to attrs=userPassword by anonymous auth by * none
            olcAccess: {{2}}to * by dn.exact="{self.kadmin_dn}" write by dn.exact="{self.kdc_dn}" write by users read by * none
            olcDbIndex: objectClass eq
            olcDbIndex: uid,cn,memberUid,uidNumber,gidNumber eq
            olcDbIndex: krbPrincipalName eq,pres,sub
            olcDbIndex: sambaSID,sambaPrimaryGroupSID,sambaDomainName eq

            dn: olcOverlay=unique,olcDatabase={{1}}mdb,cn=config
            objectClass: olcOverlayConfig
            objectClass: olcUniqueConfig
            olcOverlay: unique
            olcUniqueURI: ldap:///ou=Users,{self.base}?uidNumber?one
            """
        parts = [dedent(config), *(p.read_text().rstrip() + "\n\n" for p in schemas), dedent(tail).replace("@@manage@@", manage)]
        run("slapadd", "-n0", "-F", str(LDAP / "slapd.d"), given="\n".join(parts))
        first = f"""
            dn: {self.base}
            objectClass: dcObject
            objectClass: organization
            o: {self.realm}

            """ + "".join(f"""
            dn: ou={ou},{self.base}
            objectClass: organizationalUnit
            ou: {ou}

            """ for ou in ("Users", "Groups", "Services", "Admins")) + "".join(f"""
            dn: uid={who},ou=Services,{self.base}
            objectClass: account
            objectClass: simpleSecurityObject
            uid: {who}
            userPassword: {self.seed()}

            """ for who in ("kdc", "kadmin", "portal", "samba")) + "".join(f"""
            dn: cn={cn},ou=Groups,{self.base}
            objectClass: posixGroup
            cn: {cn}
            gidNumber: {gid}

            """ for cn, gid in (("user", 20000), ("admin", 10000), ("helpdesk", 10002)))
        run("slapadd", "-n1", "-F", str(LDAP / "slapd.d"), given=dedent(first))

    # ── with the directory up: the KDC's database, the identities, the first people
    @property
    def admin(self) -> tuple[str, ...]:
        """Bound as the directory's own administrator."""
        return "-D", f"cn=admin,{self.base}", "-w", self.seed(), "-H", SOCKET

    def kdc(self) -> None:
        run("kdb5_ldap_util", *self.admin, "create", "-subtrees", f"ou=Users,{self.base}", "-r", self.realm, "-s", "-P", self.seed())
        for dn in (self.kdc_dn, self.kadmin_dn):
            run("kdb5_ldap_util", *self.admin, "stashsrvpw", "-f", str(KRB / "service.keyfile"), dn, given=f"{self.seed()}\n" * 2)

    def kadmin(self, *asks: str) -> None:
        for q in asks:
            r = subprocess.run(["kadmin.local", "-r", self.realm, "-q", q], capture_output=True, text=True)
            if r.returncode or re.search(r"^\S+: .+ while ", r.stdout + r.stderr, re.M):  # it ends well whatever became of what it was asked
                raise SystemExit(f"kadmin.local: {q.partition(' ')[0]}\n{r.stdout}{r.stderr}")

    def identities(self) -> None:
        """As the site's own setup says (docs/site.md, "The directory's side"): the policy of people's passwords, and a key each for
        the directory, the sign-in and the portal."""
        www, conf = f"HTTP/www.{self.domain}", Path("/etc")
        self.kadmin("addpol -minlength 12 -minclasses 3 -history 5 -maxfailure 5 -failurecountinterval 15m -lockoutduration 15m users", f"addprinc -pw {self.seed()} root/admin",
                    *(f"addprinc -randkey {p}" for p in (www, f"ldap/{self.ldap}", "portal/service")))
        for file, who in ((LDAP / "ldap.keytab", f"ldap/{self.ldap}"), (conf / f"{self.name}-portal/portal.keytab", "portal/service"), (conf / f"{self.name}-sso/http.keytab", www)):
            file.parent.mkdir(parents=True, exist_ok=True)
            self.kadmin(f"ktadd -k {file} {who}")

    def person(self, uid: str, name: str, groups: list[str], number: int) -> None:
        entry = f"""
            dn: cn={uid},ou=Groups,{self.base}
            objectClass: posixGroup
            cn: {uid}
            gidNumber: {number}
            memberUid: {uid}

            dn: uid={uid},ou=Users,{self.base}
            objectClass: inetOrgPerson
            objectClass: posixAccount
            objectClass: shadowAccount
            uid: {uid}
            cn: {name}
            sn: {name}
            displayName: {name}
            uidNumber: {number}
            gidNumber: {number}
            homeDirectory: /home/{uid}
            loginShell: /bin/bash

            """
        self.ldap_in("ldapadd", dedent(entry))
        self.ldap_in("ldapmodify", "".join(f"dn: cn={g},ou=Groups,{self.base}\nchangetype: modify\nadd: memberUid\nmemberUid: {uid}\n\n" for g in groups))
        self.kadmin(f'addprinc -policy users -x "dn=uid={uid},ou=Users,{self.base}" -pw {self.key_of(uid)} {uid}/user', f"add_alias {uid}@{self.realm} {uid}/user")

    def ldap_in(self, tool: str, ldif: str) -> None:
        run(tool, "-x", *self.admin, given=ldif)

    def ldap_out(self, base: str, scope: str, *asked: str) -> list[dict]:
        out: list[dict] = []
        for line in run("ldapsearch", "-LLL", "-x", "-o", "ldif-wrap=no", *self.admin, "-b", base, "-s", scope, *asked).splitlines():
            if line.startswith("dn:"):
                out.append({"memberUid": []})
            elif ": " in line:
                k, _, v = line.partition(": ")
                if k == "memberUid":
                    out[-1][k].append(v)
                else:
                    out[-1][k] = v
        return out

    # ── what the installer rendered for the directory's administrator
    def merge(self) -> bool:
        """kadm5.acl and slapd-acl.ldif put in force, the projects' and Samba's entries made once. True: the KDC's rules changed."""
        d = Path("/etc") / self.name / "directory"
        acl = (d / "kadm5.acl").read_text() + self.acl()
        changed = acl != (KRB / "kadm5.acl").read_text()
        (KRB / "kadm5.acl").write_text(acl)
        rules = (d / "slapd-acl.ldif").read_text().replace("<the DN ldapwhoami prints for portal/service>", self.portal_dn)
        head, *said = re.split(r"^olcAccess: \{\d+\}", "\n".join(x for x in rules.splitlines() if not x.startswith("#")), flags=re.M)
        said.insert(-1, self.keys() + "\n")  # merged with the rule that was there, before the one that catches all
        rules = head + "".join(f"olcAccess: {{{i}}}{x}" for i, x in enumerate(said)) + "\n"
        if "<" in rules:
            raise SystemExit("slapd-acl.ldif has places nobody filled:\n" + rules)
        run("ldapmodify", "-Q", "-Y", "EXTERNAL", "-H", SOCKET, given=rules)
        there = {x["dn"] for x in [{"dn": f"ou={x['ou']}"} for x in self.ldap_out(f"ou=Groups,{self.base}", "one", "(objectClass=organizationalUnit)", "ou")]}
        if "ou=Projects" not in there:
            self.ldap_in("ldapadd", (d / "projects.ldif").read_text())
        if not self.ldap_out(self.base, "one", "(objectClass=sambaDomain)", "sambaDomainName"):
            self.ldap_in("ldapadd", (d / "samba.ldif").read_text().replace("<the SID `net getlocalsid` prints on the Samba host>", "S-1-5-21-1001-2002-3003"))
        return changed

    def accounts(self) -> tuple[list[dict], list[dict]]:
        """The people and the groups of the directory, for NSS (nslcd's part on a host)."""
        return (self.ldap_out(f"ou=Users,{self.base}", "one", "(objectClass=posixAccount)", "uid", "uidNumber", "gidNumber", "homeDirectory", "loginShell"),
                self.ldap_out(f"ou=Groups,{self.base}", "sub", "(objectClass=posixGroup)", "cn", "gidNumber", "memberUid"))
