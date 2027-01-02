# The site: account portal, sign-in, hosted apps (src/portal)

Self-service and admin web portal for a Kerberos realm: OpenLDAP (`ldaps://ldap.<realm>`)
with MIT Kerberos 1.22 storing principals in LDAP (kldap); the site-wide sign-in in front of every
service; and the installer that renders and installs the whole site, the handbook included
(docs/handbook.md).

- **Every user**: sign in with their Kerberos password, edit display name, email and login shell,
  change their password, and set a new one when it has expired.
- **Helpdesk** (`cn=helpdesk` group): search users, reset passwords (one-time password that must be
  changed at next sign-in), unlock after failed logins. Never on admins or protected groups.
- **Admin** (`cn=admin` group): all of the above, plus create users, disable/enable, manage groups,
  approve or reject account requests, and make invitation links.
- **The site's other services**: the menu links every app of the site file
  (`deploy/site.toml`) that has a menu label and that the user's groups may see, such as
  refhandbook's approval page `/agents` (rule proposals, sandbox policies, jobs).
- **Anyone** (no account yet): ask for one at `/request` ("사용 신청"): a username, what it is for,
  and optionally a name and email, with a consent notice for the personal data. The request waits
  for an admin; nothing is created until then.
- **Anyone with an invitation link**: open it, choose a username and a password, and the account
  exists at once (`/join/<token>`).

Creating a user follows the existing layout: `uid=<u>,ou=Users` (inetOrgPerson, posixAccount,
shadowAccount), a private group `cn=<u>,ou=Groups` with gid = uid number, membership in `cn=user`,
then `kadmin addprinc -x dn=<entry> <u>/user` plus the alias `<u>@<REALM>`. If Kerberos fails, the
LDAP entries are rolled back. Name and email are optional; without a name, `cn`/`sn` (required by
inetOrgPerson) hold the username. The name is not copied into `gecos`, which every host shows to
every user through NSS (`PORTAL_WRITE_GECOS=1` brings that back for ASCII names).

## Security model

Each permission is enforced in three places, so a bug or a compromise in the web app is contained:

| Layer | Enforces | File |
|---|---|---|
| Portal (app) | who sees which page/button; helpdesk vs admin; no self-lockout | `portal/rbac.py` |
| kadmind | which principals the portal's service identity may add/reset/modify | `deploy/kadm5.acl` |
| slapd | which entries/attributes the portal may write; key material hidden | `deploy/slapd-acl.ldif` |

Other protections:
- Passwords live only in Kerberos. The portal never stores, logs, or writes password hashes, and
  never passes a password on a command line (kadmin/kpasswd are driven through a pty).
- Login verification gets a ticket for `HTTP/<domain>` and decrypts it with the portal's
  keytab, which blocks KDC-spoofing attacks against password checks.
- Admins never pick passwords: resets and new accounts get a random one-time password with
  `+needchange`.
- The portal service principal is `portal/service`, deliberately not `*/admin`, since the default
  `kadm5.acl` gives `*/admin` every privilege.
- LDAPS with certificate validation; HTTPS-only `SameSite=Strict` session cookies; CSRF tokens on
  every form; strict input validation before anything reaches a DN or a kadmin query; login
  throttling (plus Kerberos lockout policy); CSP and other security headers; `Cache-Control: no-store`
  on every page and answer (the frame's own files apart, which hold nothing of anyone's: "What a browser keeps", below).
- Roles and the disabled flag are re-read from LDAP on every request: disabling a user or removing
  them from `admin` takes effect immediately, not when their session expires.
- Every login and change goes to a JSON-lines audit log (who, what, target, IP).

### Permission matrix

| Action | user | helpdesk | admin |
|---|---|---|---|
| Edit own profile (name, mail, shell), change own password | ✓ | ✓ | ✓ |
| List/search users | | ✓ | ✓ |
| Reset password / unlock (non-admin targets) | | ✓ | ✓ |
| Reset password / unlock an admin | | | ✓ |
| Create user, disable/enable, add/remove groups | | | ✓ |
| Approve/reject account requests | | | ✓ |
| Reset, disable, or change groups of your own account | ✗ | ✗ | ✗ |

To change who can do what: add or remove people from `cn=admin` / `cn=helpdesk` in LDAP (or from the
portal's Groups card). To change what a role can do, edit `PERMISSIONS` in `portal/rbac.py`, and
loosen the matching `kadm5.acl`/olcAccess lines if needed.

## Setup

One command installs or updates everything, and is rerun after any change (code, `deploy/site.toml`,
templates). Nothing on the host is named by hand: every name and path derives from the Kerberos
realm (krb5.conf's `default_realm`) and `deploy/site.toml` (`portal/facts.py`).

```sh
sudo deploy/install.sh --check     # what it derives, before touching anything
sudo deploy/install.sh             # install or update
```

| derived | from the realm `EXAMPLE.ORG` | override in `[site]` |
|---|---|---|
| site name | `example` | `name` |
| domain | `www.example.org` | `domain` |
| LDAP | `ldaps://ldap.example.org`, `dc=example,dc=org`, `ou=Users,…`, `ou=Groups,…` | `ldap_uri`, `base_dn`, `users_ou`, `groups_ou` |
| services | `example-portal` (:8080), `-sso` (:8090), `-apps` (:8100), `-handbook` (:8765), `-runner` (`facts.ROLES`) | `ports` |
| TLS | nginx, with `/etc/letsencrypt/live/<domain>` | `router` (and `listen`), below |
| each service's | system user, `/etc/<unit>`, `/var/lib/<unit>`, `/var/log/<unit>` | |
| code | `/opt/example-site` (both packages, with its `.venv`) | `code` |
| portal path | `/account` | `portal_root` |

What the installer does: creates a system user per role (the runner runs as the handbook's); copies
the code and builds its virtualenv with `uv sync --frozen` from `uv.lock`; installs `deploy/site.toml`,
`look.toml` and every app's `app.toml` under `/etc/<name>/` (`site.toml`, `look.toml`, `apps/<id>.toml`); renders a unit per role, the nginx site and snippets, and the directory's
side (below) from `deploy/templates/`; makes once what must be made once (each role's env file in
`/etc/<unit>/`, secrets and local overrides only; the SSO's token key pair; one for each service that
signs what it says, docs/notices.md; the handbook's agent key pair); then `nginx -t`, enables and restarts the units, and checks the handbook's sandbox. Before any of
them is touched it tries the new version on a copy of every store ("The stores", below). A host on
an older layout is moved to the derived names (`ldap-portal`, and the handbook's own `refhandbook`
and `refhandbook-runner` with `/var/lib/refhandbook`): the old units are removed and their `/etc`,
`/var/lib`, `/var/log` carried over, and what is left behind (old code copies, the old handbook user)
is listed for removal.

### TLS at a router

With a TLS-terminating proxy in front (a router holding a DNS-challenged certificate, say), name it
in `[site]`: `router = "192.168.0.1"` (an address or CIDR, or a list: the router's address as
this host sees it, so its inside interface). Keep it out of the repository by putting it in
`deploy/site.local.toml` (git-ignored; its `[site]` and `[source]` keys win over `site.toml`'s, and it is installed
beside it). nginx then serves plain HTTP
on `listen` (80) and:
- answers only the router (and localhost); anyone else reaching the port directly gets 403;
- takes the client from the router's `X-Forwarded-For` (`set_real_ip_from`), so the sign-in rate
  limits and the audit log see clients, not the router;
- still redirects the aliases to `https://<domain>`, and still sends HSTS.

The apps need nothing else: cookies stay `Secure` (the browser sees https) and the backends are
told `X-Forwarded-Proto: https`. The installer renders the router's side into
`/etc/<name>/router/<domain>.conf`: `Host` and `X-Forwarded-For` passed on, the site's body
limit, and no buffering with long timeouts for `/mcp`'s streamed answers.

It ends with what only an admin can do, as exact commands for this site: the keytabs it could not
find, and where the rendered directory files are.

### The directory's side (once, on the KDC and the LDAP server)

The installer renders both files into `/etc/<name>/directory/` with this realm's names, DNs and the
current members of the admin group; re-render (rerun the installer) after adding an admin.

- `kadm5.acl`: merge into `/etc/krb5kdc/kadm5.acl` above any broader rule, then restart
  `krb5-admin-server`. It denies the portal every principal it must never touch, including each
  admin's everyday principals.
- `slapd-acl.ldif`: merge with the current `olcAccess` (instructions inside). Rule `{0}` keeps
  Kerberos key material away from users: before it, an ordinary GSSAPI bind could read
  `krbPrincipalKey` on its own entry, and a `(krbPrincipalKey=*)` search matched `krbtgt/<REALM>`.
  Check from an ordinary account afterwards that `ldapsearch -Y GSSAPI … krbPrincipalKey` on the
  krbtgt entry prints nothing.
- The portal's policy and principals: `kadmin -q 'addpol -minlength 12 -minclasses 3 -history 5
  -maxfailure 5 -failurecountinterval 15m -lockoutduration 15m users'`, and `addprinc -randkey
  portal/service` and `addprinc -randkey HTTP/<domain>` (the installer prints the `ktadd` lines).
- `slapo-unique` on `uidNumber` and `gidNumber` (the portal's ID allocation lock is per-process);
  optionally the `accesslog` overlay; a `helpdesk` group.
- `PORTAL_SASL_USERPASSWORD=1` (in the portal's env file) gives new users `userPassword:
  {SASL}<uid>/user@<REALM>`, so LDAP simple binds go through saslauthd to Kerberos; only with
  saslauthd running `-a kerberos5`.

Run the portal on a host only admins can log in to: anyone with root there holds its kadmin keytab.

### Tests

```sh
uv run python tests/touched portal   # those that what changed reaches (docs/tests.md); uv run pytest tests/portal: all
```

The tests run the real app (routes, permissions, CSRF, throttling, rollback, first-login password
change) against in-memory fakes of LDAP and Kerberos.

### Account requests ("사용 신청")

`/request` is public. A request is stored in `PORTAL_REQUESTS_DB` (SQLite, mode 0600 under
`/var/lib/<site>-portal`), not in LDAP, so the portal needs no new directory rights for it. Admins see
the queue under **Requests** and approve (the normal create-user path; the one-time password is
shown once, to be passed on over a separate channel) or reject. Either way the request row is deleted
at once; unanswered ones go after `PORTAL_REQUEST_TTL_DAYS` (30). The audit log records the username
and the decision, not the name or email.

Abuse limits: 5 submissions per address per hour, at most `PORTAL_REQUEST_MAX_PENDING` (100) waiting,
and the page answers the same whether or not a username is taken, so it cannot be used to list
accounts. Set `PORTAL_REQUESTS=0` to turn it off.

#### Mail on a new request (src/portal/mailer.py)

A new request (not a refused one, not a name already waiting) is mailed to those who may decide it:
every account in a group whose role holds `review_requests` (`rbac.PERMISSIONS`: today `admin`, so the
admin group) at the mail the directory has for it, and every address in `request_notify` — each once.
When the helpdesk is to register or create users, giving its role `review_requests` (and `create_user`)
makes its members recipients too, at their registered mail; a desk's shared address goes in
`request_notify`. The message holds the site's name, the username, the name, the purpose, the time and
the address of the review page — not the requester's mail. Members are read through NSS (`gr_mem`): a
member whose primary group is the admin group is not listed there.

The host names the relay; with none, nothing is sent and nothing else changes. Settings (`[site]` key,
or `PORTAL_<NAME>`): `smtp_host`, `smtp_port` (587), `smtp_starttls` (1), `smtp_user`, `mail_from`
(`noreply@<domain>` unless set), `request_notify` (a comma list); the password only as
`PORTAL_SMTP_PASSWORD` in `portal.env`. A failure is logged and audited (`account_request_mail`);
the request stays. No address is in the code or the site file the repository carries.

### Invitations (가입 링크)

An admin makes a one-time link under **Invite** (with a note of whom it is for) and sends it. Whoever
opens it chooses a username and a password and has an account at once: the normal create-user path,
but with the password they chose and no forced change, so there is no one-time password to pass
on. The link works once (it is claimed before the account is made, and put back if making it fails)
and expires after `PORTAL_INVITE_TTL_HOURS` (168); admins can revoke open ones. Only the token's
hash is stored (`PORTAL_INVITES_DB`, mode 0600 under `/var/lib/<site>-portal`), so the database alone
cannot be used to sign up. The page tells the link's holder whether a username is taken (it has to);
without a valid link it says nothing. Failed sign-ups are limited to 10 per address per hour, on top
of nginx's `login` rate. The link points at `PORTAL_PUBLIC_URL` (`https://<domain>`). Set
`PORTAL_INVITES=0` to turn it off.

### Personal data (개인정보)

Name and email are personal data. What the portal does about it:
- Collects only username and purpose as required; name and email are optional and say what they are for.
- Shows a consent notice (items, purpose, retention, the right to refuse) and requires agreement
  before a request is accepted. Set `PORTAL_PRIVACY_CONTACT` to name who answers questions about it.
  (Where a reader of the public posts writes to is `contact` in `[site]`, which also puts up the page on reports: docs/blocking.md.)
- Deletes request data as soon as it is decided, or after the TTL. A copy of the store made for an update
  ("The stores") may hold it at most 30 days more.
- Keeps names out of `gecos`, and rule `{4}` in `deploy/slapd-acl.ldif` makes `cn`, `sn`,
  `givenName`, `displayName`, `mail`, `gecos` (and the other contact attributes) readable only by
  the user and the portal. Before that rule, every signed-in account could read every user's name
  and email with `ldapsearch`, and `getent passwd` showed the gecos name on every host.

Existing entries still carry `gecos` copied from the name. Once the ACL is in place, remove it
(check the LDIF before applying it):

```sh
kinit <you>/admin
ldapsearch -Q -LLL -o ldif-wrap=no -Y GSSAPI -H ldaps://ldap.<realm> -b ou=Users,<base_dn> '(gecos=*)' dn \
  | awk '/^dn:/{print; print "changetype: modify"; print "delete: gecos"; print ""}' > strip-gecos.ldif
ldapmodify -Q -Y GSSAPI -H ldaps://ldap.<realm> -f strip-gecos.ldif
```

Check from an ordinary account afterwards: `ldapsearch -Y GSSAPI ... -b ou=Users,<base_dn> mail cn`
should list only your own values, and `getent passwd <someone-else>` should have an empty fifth field.

### Serving under a sub-path

The portal is served at `portal_root` (`/account` unless `[site]` says otherwise); the installer passes
it to the unit (`PORTAL_ROOT_PATH`) and to the site file's routes (`@@portal_root@@`). Links,
redirects and the session cookie's `Path` all carry the prefix, and the app accepts requests whether
or not nginx strips it.

## One sign-in for the site

The site runs behind one nginx server with one Kerberos sign-in:

| Path | What | Who checks |
|---|---|---|
| `/` | main page, `portal/sso.py`: sign-in or a greeting, and a card per app of the site file | public |
| `/auth/` | site sign-in, `portal/sso.py` on :8090 | public (rate-limited) |
| `/account/` | this portal on :8080 with `PORTAL_AUTH=sso`; `/account/request` and `/account/join/` stay public | `auth_request` + token |
| `/agents` | refhandbook's approval page | `auth_request` + token |
| `/mcp`, `/authorize`, `/token`, `/register`, `/revoke`, `/login`, `/.well-known/oauth-*` | the handbook (docs/handbook.md) | its own OAuth; `/login` via `auth_request` + token |

**Services are declared, not hand-wired.** `deploy/site.toml` lists the apps and where each comes from, and an
app's own `app.toml` (docs/apps.md) says the rest once: its
routes, the audience its tokens are minted for, its card on the main page and its menu entry
(`portal/site.py`). The installer renders from it the nginx snippets (the audience map and the
locations, included by the site's nginx config, which keeps only TLS, the main page and the
sign-in); the SSO shows its cards on the main page and mints tokens for the audiences the files
declare, and the portal's menu shows its apps. The renderer refuses duplicate routes, unknown fields and limits, and
routes with nowhere to go; a `site` route goes through the sign-in and carries a token only for its
own app, and a `public` route clears any token header. Adding a service: an `app.toml`, its
name in `apps` of `deploy/site.toml`, then `sudo deploy/install.sh`.

**One kind of app.** An app's pages are drawn by its `module`, an ES module the site's shell mounts at the paths the
app's `app.toml` names in `pages` (docs/frame.md §1.8). Every app is built in a folder of its own (`apps/<id>`, or its own
repository: `module = "app.js"`, published at `/apps/<id>/app.js`); what `web/` holds is the shell, the frame and what the apps
share (docs/apps.md "앱의 폴더"). nginx answers every page path with the shell; `/auth/api/v1/me` tells it whose page each path is.

**Apps the site hosts.** A browser app (a built `dist/`, such as 글타래) needs no server of its
own: one with a `build` has its files served at `/apps/<id>/` behind the sign-in, and with
`storage = true` each user gets a JSON store next to it, `/apps/<id>/api/store/<key>`
(`portal/apps.py`, the `<site>-apps` unit), so what they save follows their account. Tokens for it
are minted for the app's id alone, and the store checks the app in the path against them: one app's
token does not open another's data. The installer publishes the build `build` names in the app's folder
(`apps/inference/dist`), or one build alone: `sudo deploy/install.sh --app <id> <dist>` — refused without the modules
its `app.toml` names, and when it asks the site for what the site does not have (a name of the frame, a shared module): it was
built with a newer one. Until a build with its module is published, the app's address stays what it was.

How it fits together:
- nginx asks the SSO (`/auth/check`) before every protected request. A browser is known by the
  site cookie (`<site>_sso`, `Path=/`, `SameSite=Lax`, 8 h from sign-in); without one, nginx sends
  it to `/auth/login?next=...`. One-time and expired passwords are changed at `/auth/expired`.
- Backends never trust a user header. For `/account/`, `/agents` and `/login`, nginx names the backend
  (`map $request_uri $auth_audience`) and the SSO answers with `X-Auth-Token`: an EdDSA JWT for
  that backend only, valid one minute (`portal/tokens.py`). Backends hold the public key alone, so a
  local user who reaches :8080 or :8765 directly cannot forge one, and a token for one backend is
  refused by the other.
- refhandbook keeps its OAuth (Claude needs the metadata, registration, PKCE and `/token`); only
  its sign-in step is replaced: signed in to the site, `/login` just asks "allow Claude as <uid>?".
- The SSO runs as its own user with only the `HTTP/<domain>` keytab and the signing key; the
  portal's kadmin keytab never meets the most exposed process.
- **Remembered devices** (`portal/devices.py`, `static/device.js`). "이 기기 기억하기" on the sign-in page
  makes, right after the password, a key pair in that browser (WebCrypto ECDSA P-256, the private key not
  extractable, kept in IndexedDB) and a token for it (`<site>_sso_device`, `Path=/auth`, `HttpOnly`,
  `SameSite=Strict`, 30 days: `PORTAL_SSO_DEVICE_DAYS`). The store (`PORTAL_SSO_DEVICES_DB`, the SSO's
  StateDirectory) keeps the public key and HMAC(token | key thumbprint), not the token. Back on the sign-in
  page the browser signs a one-time challenge and shows its token: neither alone signs in. Every return
  gives a new token, and a replaced token shown again ends the device. A device ends at its time, on
  `/auth/devices` (one or all), when its person signs out on it, and with a new password (at `/auth/expired`,
  or on the account page, which asks `/auth/api/v1/devices/end`).
- **`fresh` routes.** A session a device opened has no password time. A route of the site file with
  `fresh = true` (the account administration's API, Claude's consent `/login`, the approvals' and the sandbox's APIs) is named in
  `map $request_uri $auth_fresh`, nginx says `X-Auth-Fresh: 1`, and `/auth/check` answers 401 to such a
  session; the sign-in page then asks that person for their password once more, and the password keeps
  those routes open for the rest of the session (`PORTAL_SSO_FRESH_AGE`, 0 = as long as the session).
  A password sign-in is fresh from the start: nothing changes for a browser that is not remembered.

It is all installed by `sudo deploy/install.sh` (Setup, above).

Check: `/account/` while signed out redirects to `/auth/login`.

## APIs and pages, and updates without downtime

Every service answers JSON at `/<service>/api/v1/…` (one convention: `portal/api.py`), and the pages
are an app of their own, `web/` (TypeScript, built with vite; no framework), published apart from
the services. A change to the pages needs no service restart, and a service change none to the
pages, as long as the API keeps its version.

| path | who answers |
|---|---|
| `/`, `/apps`, `/app/<id>`, `/settings` | the shell (`web/app.toml`: a build, `pages`, no module): nginx answers each with its `index.html` |
| `/account/…`, `/agents/…`, `/approvals/…`, `/sandbox/…`, `/projects/…`, `/calendar`, `/vault/…`, `/files/…`, `/board`, `/handbook`, `/apps/<id>/` | the shell too, which mounts the module of the app that names the path |
| `/apps/<id>/app.js` (and `widgets.js`, `parts.js`) | an app's modules — its pages, its widgets on the main page, what it lends the others — with its words and its style beside them (`apps/<id>/src/`, built by `web/app.mjs`) |
| `/apps/site/shared/<n>/<name>.js` | what the apps share: the file view, the folder page, markdown (`web/shared/<n>/`; docs/frame.md §1.10) |
| `/apps/<id>/…` of an app nobody installed, `/apps/site/api/v1/{shelf,apps,offers,decisions}` | the apps people hand in, once an administrator took them (`portal/shelf.py`, the `<site>-apps` unit; docs/apps.md "설치 없이 내는 앱"); what is no file of theirs is answered with the shell; `decisions` is a `fresh` route |
| `/apps/site/api/v1/push…` | the browsers a person is told in when the site is not open, and of what (`portal/notices.py`, docs/notices.md) |
| `/apps/site/api/store/prefs` | each person's settings, in the pages app's own store (`portal/apps.py`) |
| `/auth/api/v1/me`, `/account/api/v1/…`, `/agents/api/v1/…` | the sign-in, the portal (`portal/account_api.py`), the handbook (`refhandbook/agents/api.py`) |
| `/auth/api/v1/acting`, `/auth/exchange` | how far a person lets a model go in each app, and the token it goes with (`portal/acting.py`, docs/apps.md "모델이 앱을 다루는 길"); the exchange answers the handbook's own key and no cookie |
| `/approvals/api/v1/…` | what waits for the user and what they settled: acts in the apps, grants, rules, asked runs, records (`refhandbook/agents/approvals.py`); a `fresh` route |
| `/sandbox/api/v1/…` | the sandbox: containers, how much is used, images, units, jobs (`refhandbook/agents/containers.py`); a `fresh` route |
| `/calendar/api/v1/…`, `/calendar/feed/<token>.ics` | the calendar (`portal/calendar.py`, docs/calendar.md); the feed is public, the token is its key |
| `/mail/api/v1/…` | the mail that was received (`portal/mail.py`, docs/mail.md) |
| `/vault/api/v1/…` | the notes (`portal/vault.py`, docs/vault.md) |
| `/budget/api/v1/…` | the books, read from the notes, of the same service (`portal/budget.py`, docs/budget.md) |
| `/photos/api/v1/…` | the photo folders, of the same service (`portal/photos.py`, docs/photos.md) |
| `/board/api/v1/…` | the public board: notices, shared presets and layers (`refhandbook/board_api.py`, docs/board.md) |
| `/handbook/api/v1/…` | the knowledge graph of the person signed in, read-only: the topics and what joins them, one topic opened into its rows, one node (`refhandbook/graph_api.py`); `/handbook` draws it |
| `/auth/login`, `/auth/expired`, `/login` (Claude's consent) | server pages: who someone is, and whether Claude may act for them, are decided there |
| `/account/request`, `/account/join/…` | the portal's public pages (no account yet) |

The approvals were server pages with no script until 2026-12-25. The script was never what guarded them: a script of this
origin could read the form's token from the page and send it back, so the token held off other sites only, as the header
`X-Requested-With` with the origin check does now. What holds is unchanged — the sign-in's token for this backend, the
password asked again on a remembered device (`fresh`), and `user` written by this API alone, which no tool of the model
reaches. A page of an app's own (`/apps/<id>/`) is of this origin too: an app is installed by the administrator, as trusted
as the pages.

The portal's operations live once, in `portal/accounts.py` (permission, validation, audit); its pages
and its API both call them.

Building and publishing the pages:

```sh
npm ci && npm run build                  # web/dist, and the apps built here (apps/*/dist): one npm workspace
sudo deploy/install.sh                   # publishes web/dist with everything else, or alone:
sudo deploy/install.sh --app site web/dist
sudo deploy/install.sh --back inference  # an app as it was before its last change
```

Until the pages app is published, its paths stay with the services that answered them before (the
installer renders nginx from what is published). The site and the apps of this repository are built together: with the one
built and another not, or built at different times so that one asks another for what it does not give, the installer stops
before it changes anything and says which. A build that fails removes the one before it: npm goes on with the other apps
after an error, and an old `web/dist` beside new apps is what was installed once (0.38.0).

Updates do not refuse anyone:

- Each service that listens (portal, sso, apps, vault, calendar, mail, handbook) takes its port from a socket unit,
  `<name>-<role>.socket`, which systemd keeps open while the service restarts; connections that
  arrive meanwhile wait in its queue and are answered by the new process. The installer restarts the
  services one at a time. (Moving onto the sockets the first time stops each service once: it holds
  the port the socket needs.)
- A published app is a directory per build, and `/apps/<id>` a symlink swapped onto the new one in a
  single rename: nginx serves the old build or the new one, never a half-copied one. A build that is
  served already is not published again, so the one kept beside it is the one from before a change, however often the
  site was installed since; `--back <id>` serves it, and again brings back the other. The service an app calls, and the
  site's frame, are not put back with it.
- nginx is reloaded, not restarted.
- **What runs, runs on.** The runner's unit has instances, `<name>-runner@<when>`. The installer starts the next one, which
  says when it is at work (`Type=notify`); from then on it takes what is asked for. Only then is the one before told
  (SIGUSR1) to take nothing more: a command it has begun it ends, one of an hour too; an agent goes over between two of its
  steps; then it leaves by itself. While it does there are two (`systemctl list-units '<name>-runner@*'`), which is
  safe at one store: a job is claimed, and an agent leased, by compare-and-swap. The one that was started last is the one a
  boot starts. If it does not come up, the one before goes on and the installer says so. (A `systemctl stop` ends what runs.)
- **An answer under way** has 10 s when its service is replaced (`--timeout-graceful-shutdown`); a call that waits for a job
  gets the job's promise at once, so that nobody waits at the door for it.
- **An open window** holds the code it was opened with. As it goes from one page to the next the shell asks for its own
  document and the app's module by their ETags, and when either is another now, the address is loaded as a document
  (`web/src/main.ts`, `web/frame/bring.ts` `anew`). A page with something unsaved asks before it is left, as always.
- **The time of two versions is kept short.** The packages are fetched and the stores tried on this version while the one
  before runs: what takes long, or says no, comes before the first file is changed. A file of the code is replaced whole.

### What a browser keeps, and what goes packed

| what | `Cache-Control` | why |
|---|---|---|
| a file a build names by its content (`/apps/…/assets/name-<hash>.js`), a font with its version (`….woff2?v=`) | `max-age=31536000, immutable` | another content has another address: it is not asked for again (`portal/site.py` `KEPT`) |
| the other files of an app, its `index.html` first; the frame (`/auth/static/`, `security.Static`) | `no-cache` | kept, and asked for each time by its ETag: a new build or a new frame is met at once |
| pages of the services, every API | `no-store` | they hold what is someone's |

Scripts, styles and JSON go gzipped (`deploy/templates/site.conf`); CalDAV's XML and calendars do not (a packed answer's
ETag is weak, and a phone's `If-Match` needs the strong one).

**A route inside another service's route.** nginx answers `/x` by itself with a redirect to `/x/` whenever a proxied `/x/`
is declared. Where `/x` is a path of the service around it, that service sends the browser back to `/x`, and round it goes
until the browser gives up (some twenty times; the sandbox's files page never opened so, and a run's page took three
seconds). The renderer therefore gives such a path to the service around it, exactly (`portal/site.py` `_bare`);
`tests/portal/test_nginx.py` asks a real nginx for each of them.

## A version

The site has one version, `pyproject.toml`'s (`0.13.0`): the handbook's server says it to its clients, `/me`
carries it, the settings show it. A deploy says which it brings (`version 0.11.0 → 0.12.0`), and when the
code changed under the same version, it says that too.

What people meet changed → the version goes up, in the same change:

1. `version` in `pyproject.toml`, and the project's own entry in `uv.lock`: the second number for something new,
   the third for a repair, the first when something people relied on goes away.
2. `src/refhandbook/releases/<version>.md`: what changed, written for the people who use the site — a title (at
   most 80 characters, with the version in it), then at most 4000 of Markdown, in the order they will meet it, saying
   what to do where a thing they did works differently. No names of files, branches or modules, and nothing about
   the law: what a change answers to there is said in the docs.
3. `tests/stores/<the version before>/`: its stores as its own code makes them (`tests/stores/make.py`), for this and
   every later version to be tried on ("The stores", below).
4. A layer of the test bed for the version before: its commit and what people did with it (docs/bed.md, "Layers"). Then
   `tests/bed/bed.py try .` installs this one over them, on a host made small, before it is installed on the real one.

After the deploy the board offers it to an administrator as a draft notice, together with those of the versions a
held-back deploy went past (docs/board.md); posting it is theirs.
`tests/refhandbook/test_reports.py` and `tests/portal/test_bed.py` hold these together.

## The stores: copied, then moved

What the services keep is in SQLite files, each in its service's state directory (`stores.STORES` in
`src/portal/stores.py`; `refhandbook stores list` says where each is, its form and its copies). When a version
keeps something new, the file goes from one form to the next by code, never by hand:

1. **The deploy asks first.** `refhandbook stores check` (the installer runs it) takes a copy of each store, moves it
   and takes it back, and compares; the stores are only read. One that would not move stops the deploy before a unit
   is touched.
2. **The service moves its own store when it opens it**: it holds every other writer off, copies the file to
   `copies/` beside it, opens the copy and counts its rows, then runs the steps in one transaction and looks at what
   they left (the rows of each table, the references). Whatever fails, the file is as it was, and the service says why.
3. **The way back is a command.** An earlier version does not know the later form, so before installing one:

   ```sh
   cd /opt/<name>-site
   sudo .venv/bin/refhandbook stores --site /etc/<name>/site.toml back --before 0.15.0         # what it would do, and what only the copy would keep
   sudo .venv/bin/refhandbook stores --site /etc/<name>/site.toml back --before 0.15.0 --yes   # stops those services, copies, takes back
   ```

   then the earlier version's `deploy/install.sh`. A service that no release before that one has (the mail, before 0.34.0) loses its
   units here, for the earlier installer would not know them; what it keeps stays, for when it comes again. `restore <store> <copy> --yes` puts a whole copy back instead
   (what was written after it is in the copy it makes first).

The newest five copies of a store stay, none longer than 30 days; older ones go when the store is next opened. `stores
copy` makes one whenever it is wanted. A person's handbook has its own (docs/kernel.md), and a vault's index is made
again from its notes.

**To change what a store holds**, add a `Step` at the end of its `FORM`, with the release that brings it: `Objects`
(tables, indexes, triggers) and `Columns` go up and back by themselves; `Rows` moves what the rows hold by a function,
and has no way back but the copy. `tests/portal/test_stores.py` holds the rule: it takes the stores of every release
that is out up to this version and back (`tests/stores/<release>/`, made by `make.py` with that release's code when the
version is next raised), and fails on a table changed anywhere else, a file opened past `stores.connect`, and a step
rewritten after it went out.

## The frame: what every page and app shares

The sign-in serves one frame to every page of the site and every app it hosts (docs/frame.md):

| `/auth/static/…` | what |
|---|---|
| `theme.css` | the tokens only (colours, families, shadows, radii), for the light theme, the dark one, and the OS's choice when the person made none |
| `parts.css` | the parts (header, cards, forms, buttons, tags, the main page's grid, the catalog, the menu, the flow designer…), in tokens only: no colour is named here |
| `style.css` | the two above, under the name every page links |
| `theme.js` | three lines that put the person's theme on `<html data-theme>` before the first paint, from the site cookie |
| `site.js` | the frame code (ES module): `load()`, the person's settings, the parts, the widget host; `site.d.ts` beside it for TypeScript |

A page takes it with two lines in its head (`theme.js`, then `style.css`) and one import
(`import { load, header, … } from '/auth/static/site.js'`). An app overrides a token by declaring it
again in its own stylesheet; nothing in the site file says anything about themes. The tokens, the
classes and the exports are the contract: `site.js` exports `version` and the frame answers `frame`
in `/auth/api/v1/me`; a change that breaks them ships beside this one as `/auth/static/v2/`.
`web/frame/` is the source; the build (`npm run build -- frame`, in `web/`) emits `site.js` and its types into
`src/portal/static/`, which are committed, so a fresh install serves them without a build.

## Each person's site: apps, widgets, theme, language, start page

Every app of the site file is off until a person turns it on — except that a new account
(no settings kept yet) starts with the apps the site file marks `default = true` (the projects, the
calendar, the notes; `/me` says which, the code names none); a kept choice, an empty one too, stays as
it is. The catalog (`/apps`)
is a store: a card for each app they may see (`groups`) — its `icon`, its `title` (a link to the
app's page), its one line (`description`), its `tags` — with a switch; a search and a tray of kinds
(전체 · 내 앱 · each tag) narrow the cards, and the order is the site file's. The app's page
(`/app/<id>`) says more: `about` (what it does, one to three sentences), the widgets it offers the
main page, its links, its address (`code`), and the same switch — on, and 열기 is its first action.
An app that is on is in the person's header, on their main page and among their start pages.
`optional = false` names an app that cannot be turned off (the account): it lives in the person's
own menu, under their name, with the catalog, the settings and the way out. The words have a shape
(`tests/portal/test_site.py`): a title of at most 24 characters with no parenthesis, a line of at
most 48 with no trailing period, an about of at most 240, tags from the site's vocabulary
(`portal/site.py` `TAGS`: 연구 · 글쓰기 · AI · 도구 · 일정 · 자료), and every optional app tagged.
An app's words stand by language in its file (`[ko]`, `[en]`: docs/apps.md); the frame (`/auth/api/v1/me`) gives them in the person's language, the tags
included, with each card's `href` (where it opens).

The main page is a grid of **widgets**: the pieces the apps that are on offer. An app declares them:

```toml
widgets = "widget.js"     # what draws them. An app with a build: a path under its files; any other: an absolute path

[widget]
boards = { size = "1x1" }

[ko.widget]
boards = { title = "최근 작업판", description = "최근에 연 작업판으로 바로" }   # one line (80 characters): what the person choosing it reads
```

A widget that moves to another app says where it was: `was = "<app>/<widget>"` (the to-dos', once
`calendar/tasks`). A place a person saved under that address is the new one's, and the app it is of now
is turned on with it (`web/frame/frame.ts` `fromStored`).

The sizes a cell may have are one declaration (`portal/site.py` `SIZES`, carried in `/me` as `sizes`);
the person picks widgets on the main page (위젯 고르기): a sheet of the apps that are on, a row per
widget — a switch, the title, the description, the size — kept as it is switched, with the pointed-at
widget drawn beside the list by its own module; on the grid a widget is moved by any part of it and
resized by its corner (snapping to a declared size), with no edit mode. A width nobody arranged by hand
arranges itself with no gap left, a widget drawn a declared size larger where that closes one
(`docs/frame.md` §4). Every object on the pages has its
menu where it is (right-click, its ⋯, Shift+F10): an event, a day, a calendar, a vault, a note, a row of
the tree, a to-do, a widget cell; each page declares its keys and `?` lists them (`docs/frame.md` §5
R10–R16).

The module is an ES module the frame imports from the app's own path; its default export draws into
the cell: `export default (host, ctx) => …`, with `ctx = { frame, prefs, t, lang, theme, go, api,
card, widget }`. It is a file of the app's own build (`widgets = "widgets.js"`, from `apps/<id>/src/widgets.ts`),
one module per app that reads `ctx.widget.id` for which of its widgets to draw. It calls its own app's API (`/apps/<id>/api/…`) with the site cookie, as the app's
pages do, and styles itself with the tokens and the parts. Every app also has a *launcher* widget
(its mark, name and links), the one shown when it declares no module and the one a failing module
falls back to. The main page's `편집` lets the person drag cells into order (Alt+←/→ from the
keyboard), take them off, and add any widget of an app that is on; with no app on, the main page is one
action, 앱 추가, which goes to the store: the main page shows widgets or the app menu (the launchers of the apps
that are on) and is never the store itself. An icon carries no margin of its own; the row it sits in sets the
gap to its text, and `web/e2e/layout.js` measures those gaps, centres and rows on every page.

What a person chooses is kept with their account, not their browser: the pages app has `storage`,
so `/apps/site/api/store/prefs` holds it (`web/frame/frame.ts`): the language, the theme
(`auto | light | dark`), the page to open after signing in, the apps that are on (in their order), the
main page's widgets, and which apps have been seen. The settings page (`/settings`) changes the first
three; the catalog and the main page change the rest. The language and the theme are also site cookies
(`lang`, `theme`), which the server pages and `theme.js` read. An account from before this layout
(`order`, `hidden`) wakes up with the apps it showed turned on. Signing in to no page in particular
lands on `/?start`, which opens the start page; a link to a page signs in to that page.

The pages themselves are held to the frame's rules (docs/frame.md §5): a page head has no
explanation, an explanation is a `help()` mark, a move is a link, a state is a switch, an action's
result shows in place. `tests/portal/test_frame.py` checks the colours, the theme, the widgets and
those rules (a ratchet on the pages not yet redrawn).

### Languages

Korean and English. Korean is the source everywhere: a text is written in Korean and is its own key;
each other language has a catalog, falling back to the Korean.

| where | how | catalog |
|---|---|---|
| the pages (`web/`, `apps/`) | `t('…', {values})`, `n_()` in tables, each app's own (`words`, `web/frame/i18n.ts`) | each app's `src/i18n/en.ts`, the shell's `web/src/i18n/en/site.ts`, the shared modules' `web/shared/<n>/i18n/en.ts`, the frame's `web/frame/i18n/en.ts` |
| server pages, messages | `t("…", **values)`, `N_()` in tables (`portal/i18n.py`); templates `{{ t('…') }}` | `portal/locale/en.py` |

The language of a request: the person's setting (the site-wide `lang` cookie, which the pages write
from their settings; `auto` follows the browser), else the browser's Accept-Language, else Korean.
`portal.i18n.Language` (ASGI middleware, on the sign-in, the portal and the handbook) decides it
once per request for everything under it. `tests/portal/test_i18n.py` fails on Korean left outside
t() and on a text with no English; adding a language is a catalog per side and its code in `LANGS`.

## What anyone reads

Each person's blog is read on a host of its own (`blog.<realm in lowercase>/@name`, or `[site] public_host`), without a
sign-in, and written on the site at `/blog`. Neither the site's cookie nor any of its APIs is on that host; an app that
declares `open = true` stands there too. Its pages may ask the site one thing, who is reading: `to_reader` in
`src/portal/api.py` is the only CORS the site answers. How it is turned on, what a router in front needs, and how a page to work with is put in a
post: [docs/blog.md](blog.md).

## Not included (on purpose)

- **Deleting users.** Disable instead. Deleting frees the uidNumber, which could later be reused
  and inherit the old user's files. Delete by hand: `kadmin delprinc`, then `ldapdelete`.
- **Open self-registration.** Anyone on the network could create accounts. Sign-up takes an admin's
  invitation link, or a request an admin approves.
- **Sending email.** The portal never mails one-time passwords; the admin passes them on.
- **File sharing.** WebDAV was here once; files are shared over SMB instead, outside this site. What
  the site does add is the groups people make themselves and what hangs off them (docs/projects.md).
- **2FA for admin actions.** Recommended: put the portal behind an SSO with MFA, or require
  Kerberos OTP/PKINIT for members of `admin`.
