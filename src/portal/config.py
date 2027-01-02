"""Settings, read from PORTAL_* environment variables (see deploy/portal.env.example)."""
import os
import ssl
from dataclasses import dataclass, field
from pathlib import Path

from .facts import SIGNIN, facts, running_dir


def _env(name: str, default: str) -> str:
    return os.environ.get(f"PORTAL_{name}", default)


def _secret(name: str) -> str:
    """PORTAL_<NAME>_FILE (a root-provisioned file) wins over PORTAL_<NAME>."""
    path = _env(f"{name}_FILE", "")
    if path:
        with open(path) as f:
            return f.read().strip()
    return _env(name, "")


def _env_list(name: str, default: str) -> tuple[str, ...]:
    return tuple(x.strip() for x in _env(name, default).split(",") if x.strip())


def _ldap_cacert(conf: str = "/etc/ldap/ldap.conf") -> str:
    try:
        for line in Path(conf).read_text().splitlines():
            parts = line.split(None, 1)
            if len(parts) == 2 and parts[0].upper() == "TLS_CACERT":
                return parts[1].strip()
    except OSError:
        pass
    return ssl.get_default_verify_paths().cafile or "/etc/ssl/certs/ca-certificates.crt"


_SITES: dict = {}


def _f():  # noqa: ANN202 — the site's facts (portal/facts.py), read when a default is needed
    return facts()


# ── where the storage is: each default said once, and read by everything that offers the storage ─────────
STORAGE = "/data/{uid}"  # a person's storage root unless the site says ({uid}: the account's name)
PROJECTS = "/project"  # the directory the projects' storage roots are in unless the site says


def _site(key: str, default: str, f=None) -> str:  # noqa: ANN001
    """A setting of the site: PORTAL_<KEY>, else the key in [site] of the site file, else the default."""
    return _env(key.upper(), (f or _f()).extra.get(key, default))


def vault_roots_of(f=None) -> str:  # noqa: ANN001
    """Where a vault may be unless the site says (PORTAL_VAULT_ROOTS, the mounts' FROM[=NAME] syntax): a
    person's storage, and the storage of each project they are in. The installer writes it into the vault's
    units (portal/deploy.py), so the service and root's reconciler read the same."""
    from .provision import ACCOUNT  # how a storage template names the account

    f = f or _f()
    own = _site("storage_format", STORAGE, f)
    for word in ACCOUNT:
        own = own.replace(word, "{user}")
    root = _site("projects_root", PROJECTS, f).rstrip("/")
    return ",".join([f"{own}=storage"] + ([f"{root}/{{group}}=project"] if root else []))


def _conf(role: str, name: str) -> str:
    """A file in the running unit's configuration directory (systemd's CONFIGURATION_DIRECTORY),
    else in /etc/<the role's unit>."""
    return running_dir("CONFIGURATION_DIRECTORY", _f().conf_dir(role)) + "/" + name


@dataclass(frozen=True)
class Settings:
    # Site facts derive from the Kerberos realm (portal/facts.py); PORTAL_<NAME> overrides any of them.
    realm: str = field(default_factory=lambda: _env("REALM", _f().realm))
    ldap_uri: str = field(default_factory=lambda: _env("LDAP_URI", _f().ldap_uri))
    # The CAs LDAPS is checked against: ldap.conf's TLS_CACERT (as the OpenLDAP tools), else the
    # system's (a public certificate, such as Let's Encrypt's, needs nothing more).
    ldap_ca_file: str = field(default_factory=lambda: _env("LDAP_CA_FILE", _ldap_cacert()))
    base_dn: str = field(default_factory=lambda: _env("BASE_DN", _f().base_dn))
    users_ou: str = field(default_factory=lambda: _env("USERS_OU", _f().users_ou))
    groups_ou: str = field(default_factory=lambda: _env("GROUPS_OU", _f().groups_ou))
    projects_ou: str = field(default_factory=lambda: _env("PROJECTS_OU", _f().projects_ou))

    # Matches the existing layout: canonical "alice/user@REALM" with alias "alice@REALM".
    principal_format: str = field(default_factory=lambda: _env("PRINCIPAL_FORMAT", "{uid}/user"))
    principal_alias_format: str = field(default_factory=lambda: _env("PRINCIPAL_ALIAS_FORMAT", "{uid}"))
    kadmin_policy: str = field(default_factory=lambda: _env("KADMIN_POLICY", "users"))
    # Write userPassword: {SASL}principal so LDAP simple binds pass through saslauthd to Kerberos.
    sasl_userpassword: bool = field(default_factory=lambda: _env("SASL_USERPASSWORD", "0") == "1")
    # SMB passwords (docs/smb.md): every password the site sets in Kerberos also becomes the account's SMB
    # password (its NT hash in the directory, read by Samba's ldapsam), and a disabled account is disabled
    # there too. PORTAL_SMB_PASSWORDS, else smb_passwords in [site] of the site file (both the portal and
    # the sign-in set passwords, and both read it there); on once the directory has Samba's schema,
    # domain entry and rules.
    smb_passwords: bool = field(default_factory=lambda: _env("SMB_PASSWORDS", _f().extra.get("smb_passwords", "0")) == "1")
    workgroup: str = field(default_factory=lambda: _f().workgroup)

    # Service identity. Must NOT match "*/admin" (default kadm5.acl grants those everything).
    service_principal: str = field(default_factory=lambda: _env("SERVICE_PRINCIPAL", f"portal/service@{_f().realm}"))
    service_keytab: str = field(default_factory=lambda: _env("SERVICE_KEYTAB", _conf("portal", "portal.keytab")))
    # Used to prove the KDC is genuine when verifying a login password.
    http_service: str = field(default_factory=lambda: _env("HTTP_SERVICE", _f().http_service))
    http_keytab: str = field(default_factory=lambda: _env("HTTP_KEYTAB", _conf("portal", "http.keytab")))

    default_group: str = field(default_factory=lambda: _env("DEFAULT_GROUP", "user"))
    admin_group: str = field(default_factory=lambda: _f().admin_group)  # PORTAL_ADMIN_GROUP, [site], or "admin"
    helpdesk_group: str = field(default_factory=lambda: _f().helpdesk_group)
    # Members of these groups can only be changed by portal admins, never by helpdesk.
    protected_groups: tuple[str, ...] = field(default_factory=lambda: _env_list("PROTECTED_GROUPS", "admin"))

    uid_min: int = field(default_factory=lambda: int(_env("UID_MIN", "10001")))
    uid_max: int = field(default_factory=lambda: int(_env("UID_MAX", "59999")))
    home_format: str = field(default_factory=lambda: _env("HOME_FORMAT", "/home/{uid}"))
    # People's storage (portal/provision.py, docs/projects.md): where a person's storage root is ({uid}: the
    # account's name) and, where each owner's storage is a ZFS dataset of its own, the dataset theirs are
    # children of ("": plain directories) with the refquota a new one is given ("": none). Root's reconciler
    # (<name>-provision) makes the root and the entry's home when they are missing; the portal asks for it
    # (provision_requests) when it makes an account or a project. PORTAL_<NAME>, else the key in [site] of the site file
    # (a host's own dataset: site.local.toml) — the path the vault's roots and the sandbox's mounts offer.
    storage_format: str = field(default_factory=lambda: _site("storage_format", STORAGE))
    storage_dataset: str = field(default_factory=lambda: _env("STORAGE_DATASET", _f().extra.get("storage_dataset", "")))
    storage_quota: str = field(default_factory=lambda: _env("STORAGE_QUOTA", _f().extra.get("storage_quota", "")))
    provision_requests: str = field(default_factory=lambda: _env(
        "PROVISION_REQUESTS", running_dir("STATE_DIRECTORY", _f().state_dir("portal")) + "/provision-requests"))
    allowed_shells: tuple[str, ...] = field(
        default_factory=lambda: _env_list("ALLOWED_SHELLS", "/bin/bash,/bin/zsh,/bin/sh,/usr/bin/fish"))

    session_secret: str = field(default_factory=lambda: _env("SESSION_SECRET", ""))
    session_max_age: int = field(default_factory=lambda: int(_env("SESSION_MAX_AGE", "3600")))
    cookie_secure: bool = field(default_factory=lambda: _env("COOKIE_SECURE", "1") == "1")
    audit_log: str = field(default_factory=lambda: _env(
        "AUDIT_LOG", running_dir("LOGS_DIRECTORY", _f().log_dir("portal")) + "/audit.log"))
    # Sub-path the portal is served under behind nginx, e.g. "/account" (no trailing slash; "" = root).
    root_path: str = field(default_factory=lambda: _env("ROOT_PATH", "").rstrip("/"))

    # Account requests ("사용 신청"): anyone may ask for an account; an admin approves or rejects.
    requests_enabled: bool = field(default_factory=lambda: _env("REQUESTS", "1") == "1")
    requests_db: str = field(default_factory=lambda: _env(
        "REQUESTS_DB", running_dir("STATE_DIRECTORY", _f().state_dir("portal")) + "/requests.db"))
    # Unanswered requests (and the personal data in them) are deleted after this many days.
    request_ttl_days: int = field(default_factory=lambda: int(_env("REQUEST_TTL_DAYS", "30")))
    request_max_pending: int = field(default_factory=lambda: int(_env("REQUEST_MAX_PENDING", "100")))
    # Invitation links (portal/invites.py): an admin makes one, its holder signs up with their own
    # username and password. Unused links expire after INVITE_TTL_HOURS.
    invites_enabled: bool = field(default_factory=lambda: _env("INVITES", "1") == "1")
    invites_db: str = field(default_factory=lambda: _env(
        "INVITES_DB", running_dir("STATE_DIRECTORY", _f().state_dir("portal")) + "/invites.db"))
    invite_ttl_hours: int = field(default_factory=lambda: int(_env("INVITE_TTL_HOURS", "168")))
    # Projects (portal/projects.py): groups people make themselves. Who may make one: "user" (anyone)
    # or "admin". Their gids come from their own range, apart from the users' (uid = gid).
    projects_enabled: bool = field(default_factory=lambda: _env("PROJECTS", "1") == "1")
    projects_db: str = field(default_factory=lambda: _env(
        "PROJECTS_DB", running_dir("STATE_DIRECTORY", _f().state_dir("portal")) + "/projects.db"))
    project_create: str = field(default_factory=lambda: _env("PROJECT_CREATE", "user"))
    # who may do what in each project (portal/permissions.py), written by the portal and read by the
    # calendar service (for the 담당); the units set it (/run/<name>-projects/policy.json); unset: no file,
    # and that service gives every member the base alone
    projects_policy: str = field(default_factory=lambda: _env("PROJECTS_POLICY", ""))
    # Mail (portal/mailer.py): a new sign-up request is mailed to those who may decide it and to
    # request_notify (a comma list), through the relay smtp_host names — none: no mail at all. Each is
    # PORTAL_<NAME>, else the key in [site]; the password only in the portal's env file. No address is
    # written here: the sender is the site's own domain unless mail_from says otherwise.
    smtp_host: str = field(default_factory=lambda: _site("smtp_host", ""))
    smtp_port: int = field(default_factory=lambda: int(_site("smtp_port", "587")))
    smtp_starttls: bool = field(default_factory=lambda: str(_site("smtp_starttls", "1")).lower() in ("1", "true", "yes"))
    smtp_user: str = field(default_factory=lambda: _site("smtp_user", ""))
    smtp_password: str = field(default_factory=lambda: _env("SMTP_PASSWORD", ""))
    mail_from: str = field(default_factory=lambda: _site("mail_from", f"noreply@{_f().domain}"))
    request_notify: str = field(default_factory=lambda: _site("request_notify", ""))
    # Where somebody outside writes about what stands here for anyone to read (portal/blog.py); none: the pages name nobody.
    contact: str = field(default_factory=lambda: _site("contact", ""))
    project_gid_min: int = field(default_factory=lambda: int(_env("PROJECT_GID_MIN", "30000")))
    project_gid_max: int = field(default_factory=lambda: int(_env("PROJECT_GID_MAX", "39999")))
    # A project's storage (portal/provision.py, docs/projects.md): the directory the projects' storage roots are
    # in (<projects_root>/<cn>, root's with the project's group; "": none is made, and nothing of a project's
    # storage shows), the ZFS dataset each project's own is a child of ("": plain directories) with the refquota
    # a new one is given ("": none), and the file root writes the projects' SMB sections to ("": none; the
    # host's smb.conf includes it once). The provisioner makes the directory — or the dataset, mounted there —
    # itself when a project needs it, as it does the people's. PORTAL_<NAME>, else the key in [site] of the site file.
    projects_root: str = field(default_factory=lambda: _site("projects_root", PROJECTS))
    projects_dataset: str = field(default_factory=lambda: _env("PROJECTS_DATASET", _f().extra.get("projects_dataset", "")))
    project_quota: str = field(default_factory=lambda: _env("PROJECT_QUOTA", _f().extra.get("project_quota", "")))
    projects_smb_conf: str = field(default_factory=lambda: _env(
        "PROJECTS_SMB_CONF", _f().extra.get("projects_smb_conf", f"/etc/samba/{_f().name}-projects.conf")))
    # Where links handed out (invitations) point: the site as browsers reach it.
    public_url: str = field(default_factory=lambda: _env("PUBLIC_URL", f"https://{_f().domain}").rstrip("/"))
    # The apps' storage (portal/apps.py): each user's JSON values, per app. How much they may keep is the site file's to say.
    apps_db: str = field(default_factory=lambda: _env(
        "APPS_DB", running_dir("STATE_DIRECTORY", _f().state_dir("apps")) + "/store.db"))
    # what people write for anyone to read (portal/blog.py), kept by the same service
    blog_db: str = field(default_factory=lambda: _env(
        "BLOG_DB", running_dir("STATE_DIRECTORY", _f().state_dir("apps")) + "/blog.db"))
    # the apps people hand in (portal/shelf.py), kept by it too
    shelf_db: str = field(default_factory=lambda: _env(
        "SHELF_DB", running_dir("STATE_DIRECTORY", _f().state_dir("apps")) + "/shelf.db"))
    # the browsers people are told in (portal/notices.py), kept by it too, with the site's key for them, which it makes; and the
    # hosts of the push services it sends to (a comma list; none: the site tells nobody anything)
    push_db: str = field(default_factory=lambda: _env(
        "PUSH_DB", running_dir("STATE_DIRECTORY", _f().state_dir("apps")) + "/push.db"))
    push_key_file: str = field(default_factory=lambda: _env(
        "PUSH_KEY_FILE", running_dir("STATE_DIRECTORY", _f().state_dir("apps")) + "/push-vapid.pem"))
    push_hosts: tuple[str, ...] = field(default_factory=lambda: tuple(x.strip().lower() for x in _site("push_hosts", "").split(",") if x.strip()))
    # the calendar service (portal/calendar.py) and the vault service (portal/vault.py): each its own state
    calendar_db: str = field(default_factory=lambda: _env(
        "CALENDAR_DB", running_dir("STATE_DIRECTORY", _f().state_dir("calendar")) + "/calendar.db"))
    vault_db: str = field(default_factory=lambda: _env(
        "VAULT_DB", running_dir("STATE_DIRECTORY", _f().state_dir("vault")) + "/vault.db"))
    vault_data: str = field(default_factory=lambda: _env("VAULT_DATA", running_dir("STATE_DIRECTORY", _f().state_dir("vault"))))
    # where a person may register a vault from (FROM[=NAME][:ro], as RHB_SANDBOX_MOUNTS); the stage root's
    # reconciler (<name>-vault-mounts) puts each registered directory, idmapped, under PORTAL_VAULT_STAGE
    vault_roots: str = field(default_factory=lambda: _env("VAULT_ROOTS", vault_roots_of()))
    vault_stage: str = field(default_factory=lambda: _env("VAULT_STAGE", ""))
    # the photo folders (portal/photos.py): the model that says what is in a picture, as the photos app's build published it,
    # and how many of the host's cores look at pictures (0: only the people's own devices do; docs/photos.md §2)
    photo_model: str = field(default_factory=lambda: _env("PHOTO_MODEL", f"{_f().apps_root}/photos/model"))
    photo_threads: int = field(default_factory=lambda: int(_env("PHOTO_THREADS", str(max(1, (os.cpu_count() or 4) // 4)))))
    # the mail service (portal/mail.py): what came of the mailboxes people connect, the secret their passwords are sealed with
    # (mail.env, made by the installer), how many minutes there are between two looks into one, and the names of the mail servers
    # that may be on this network (a comma list; none: a server is reached outside alone)
    mail_db: str = field(default_factory=lambda: _env("MAIL_DB", running_dir("STATE_DIRECTORY", _f().state_dir("mail")) + "/mail.db"))
    mail_secret: str = field(default_factory=lambda: _secret("MAIL_SECRET"))
    mail_every: int = field(default_factory=lambda: max(1, int(_site("mail_every", "10"))))
    mail_hosts: tuple[str, ...] = field(default_factory=lambda: tuple(x.strip().lower() for x in _site("mail_hosts", "").split(",") if x.strip()))
    # Who applicants contact about their personal data (shown in the consent notice).
    privacy_contact: str = field(default_factory=lambda: _env("PRIVACY_CONTACT", ""))
    # gecos is world-readable through NSS (getent passwd), so names are not copied into it by default.
    write_gecos: bool = field(default_factory=lambda: _env("WRITE_GECOS", "0") == "1")

    # Behind the SSO (portal/sso.py) and nginx auth_request: "sso" takes the user from the signed
    # X-Auth-Token (see portal/tokens.py), verified with the SSO's public key. "local": the portal's
    # own sign-in page, as before.
    auth_mode: str = field(default_factory=lambda: _env("AUTH", "local"))
    login_url: str = field(default_factory=lambda: _env("LOGIN_URL", SIGNIN + "/login"))
    sso_issuer: str = field(default_factory=lambda: _env("SSO_ISSUER", _f().issuer))
    sso_public_key_file: str = field(default_factory=lambda: _env(
        "SSO_PUBLIC_KEY_FILE", _f().conf_dir("sso") + "/sso-public.pem"))
    token_audience: str = field(default_factory=lambda: _env("TOKEN_AUDIENCE", "account"))
    # The site file (deploy/site.toml, installed as /etc/<name>/site.toml): the portal links its apps
    # with a menu label, and the SSO mints tokens for their audiences too. "" = no apps.
    site_file: str = field(default_factory=lambda: _env("SITE", ""))

    # SSO service (portal/sso.py): one sign-in for the site, a cookie for browsers.
    sso_secret: str = field(default_factory=lambda: _secret("SSO_SECRET"))  # signs the SSO cookie
    sso_signing_key_file: str = field(default_factory=lambda: _env("SSO_SIGNING_KEY_FILE", _conf("sso", "sso-signing.pem")))
    # Backends the SSO mints tokens for (nginx names one per location in X-Auth-Audience).
    sso_audiences: tuple[str, ...] = field(default_factory=lambda: _env_list("SSO_AUDIENCES", "account"))
    token_ttl: int = field(default_factory=lambda: int(_env("TOKEN_TTL", "60")))
    sso_cookie: str = field(default_factory=lambda: _env("SSO_COOKIE", f"{_f().name}_sso"))
    sso_max_age: int = field(default_factory=lambda: int(_env("SSO_MAX_AGE", "28800")))  # absolute, from sign-in
    # Trusted devices (portal/devices.py): a browser a person chose to remember, for this many days. A session it
    # opens has no password time: the site file's `fresh` routes ask for the password once more, and a password
    # keeps them open for sso_fresh_age seconds (0: as long as the session).
    sso_devices_db: str = field(default_factory=lambda: _env(
        "SSO_DEVICES_DB", running_dir("STATE_DIRECTORY", _f().state_dir("sso")) + "/devices.db"))
    # A model that acts for a person (portal/acting.py): what each lets it do, the handbook's public key, and the audience
    # of the handbook's own pages, whose browser tokens prove the person is there.
    acting_db: str = field(default_factory=lambda: _env(
        "ACTING_DB", running_dir("STATE_DIRECTORY", _f().state_dir("sso")) + "/acting.db"))
    actor_key_file: str = field(default_factory=lambda: _env("ACTOR_KEY_FILE", _f().conf_dir("handbook") + "/handbook-public.pem"))
    actor_pages: str = field(default_factory=lambda: _env("ACTOR_PAGES", "refhandbook"))
    sso_device_days: int = field(default_factory=lambda: int(_env("SSO_DEVICE_DAYS", "30")))
    sso_fresh_age: int = field(default_factory=lambda: int(_env("SSO_FRESH_AGE", "0")))

    def __post_init__(self):
        if self.auth_mode not in ("local", "sso"):
            raise ValueError("PORTAL_AUTH must be local or sso")
        if self.root_path and not self.root_path.startswith("/"):
            raise ValueError("PORTAL_ROOT_PATH must start with '/', e.g. /account")
        if self.project_create not in ("user", "admin"):
            raise ValueError("PORTAL_PROJECT_CREATE must be user or admin")

    def site(self):  # noqa: ANN201 — portal.site.Site
        """The declared services (empty when PORTAL_SITE is unset). Read once per process."""
        from . import site

        cached = _SITES.get(self.site_file)
        if cached is None:
            cached = _SITES[self.site_file] = site.load(self.site_file) if self.site_file else site.Site()
        return cached

    @property
    def site_title(self) -> str:
        """The site's name as every page shows it (portal/facts.py `title`)."""
        return _f().title

    def audiences(self) -> tuple[str, ...]:
        """What the SSO may mint tokens for: PORTAL_SSO_AUDIENCES and every audience of the site file."""
        return tuple(sorted(set(self.sso_audiences) | set(self.site().audiences)))

    def principal(self, uid: str) -> str:
        return f"{self.principal_format.format(uid=uid)}@{self.realm}"

    def principal_alias(self, uid: str) -> str | None:
        if not self.principal_alias_format:
            return None
        return f"{self.principal_alias_format.format(uid=uid)}@{self.realm}"

    def user_dn(self, uid: str) -> str:
        return f"uid={uid},{self.users_ou}"

    def group_dn(self, cn: str) -> str:
        return f"cn={cn},{self.groups_ou}"

    def project_dn(self, cn: str) -> str:
        return f"cn={cn},{self.projects_ou}"

    @property
    def samba_domain_dn(self) -> str:
        """Samba's domain entry, where ldapsam keeps it (sambaDomainName=<workgroup>,<ldap suffix>)."""
        return f"sambaDomainName={self.workgroup},{self.base_dn}"
