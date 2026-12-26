# Projects: groups people make themselves (src/portal/projects.py)

A person is a group of one — every account already has its private group (`cn=<uid>`, gid = uid).
A project is a group of more than one, made by its members through the portal. Everything a
project gets afterwards is what a group gets: a storage root, a share, a vault, a calendar; a
person's own are those of their private group. So the site adds one thing, the life of a group
people make, and the rest hangs off it:

| of a group G | a person (G = their private group) | a project |
|---|---|---|
| storage root | their own data directory (`/data/<uid>`; the provisioner, below) | `<projects_root>/<cn>` (its sibling; the provisioner, below) |
| SMB share | `[homes]`, as today | `[<cn>]`, `valid users = @<cn>`, listed to its members alone (the provisioner) |
| on the web | the files app: "내 저장소" (docs/files.md §3) | the files app: "프로젝트 <cn>" (the same stage, the group's modes) |
| vault (markdown) | a directory of their storage, which Obsidian opens | a directory of the project's, every member's (below) |
| calendar | theirs | the project's |

The directory holds what every other system must see — the group, its gid, its members — and the
portal holds what only it decides: who owns a project, how one joins it, whether it is listed, the
join requests and the invitation links. A project is archived (reversible) or deleted for good.

## The group

`cn=<cn>,<projects_ou>` is a `posixGroup` (cn, gidNumber, memberUid, description) under
`ou=Projects,<groups_ou>` (`projects_ou`, in `[site]` or `PORTAL_PROJECTS_OU`). Under the groups'
OU, so NSS (nslcd's `base group`, sssd's search base; scope sub, the default) sees project groups as
any group and the file server, SMB and the sandbox resolve membership with nothing more; one level
below it, so the portal's role groups (`admin`, `helpdesk`, `user`, the private groups: a one-level
search) are never a project and a project is never a role. The gid comes from its own range,
`PORTAL_PROJECT_GID_MIN`–`MAX` (30000–39999: after the admins' 10000s and the users' 20000s, where
uid = gid), so it never takes a number a user would get. A name is unique across users and groups
(the directory refuses one that is taken), lowercase (`[a-z][a-z0-9_-]{1,31}`), not a reserved word
(a role group, an SMB section name such as `homes` or `global`), and cannot change: it names the
group, the share and the path.

The OU itself is made once by the directory's admin: the installer renders
`/etc/<name>/directory/projects.ldif` and the rules the portal needs into `slapd-acl.ldif` (the
portal may add entries under the OU and write their `cn`, `gidNumber`, `memberUid`, `description`,
nothing else, nowhere else).

## The record (PORTAL_PROJECTS_DB)

SQLite under `/var/lib/<name>-portal`, mode 0600, as the account requests and invitations: `projects`
(title, description, `join_policy`, `listed`, created, by, archived), `owners` (one row per project),
`roles` (the permission groups: id, title, keys), `grants` (who holds which group), `bases` (what every
member may do, where the owner changed it), `requests`, `invites` (the token's hash alone, as
`portal/invites.py`). The owner is not in the directory because `posixGroup` has no owner attribute,
and mixing in `groupOfNames` would make these groups unlike every other; membership is the
directory's, policy is the portal's.

Who may do what is also written, at every change and at each start, to one file the calendar service
reads (`PORTAL_PROJECTS_POLICY`; the units set `/run/<name>-projects/policy.json`, the portal's
runtime directory, 0755, the file 0644): it runs as another user and cannot read the portal's state.
Where the file is not there (or a project is not in it yet), it gives every member the default base
(nothing of the catalogue) and no one more.

## Who may do what

A project has **one owner**, a member. What the apps themselves do on a project's items is **every
member's**, as it was before there were permissions — those are the apps' own functions (and their
standards: an event or a to-do is an iCalendar object in a collection whoever may write it writes),
not permissions:

| app | every member |
|---|---|
| 일정 | make, change and delete the project's events (anyone's); make, rename, recolour and delete its calendars |
| 할 일 | make, change and delete the project's to-dos (anyone's); mark them done; clear the done ones |
| 노트 | register, rename and remove the project's vaults; read and write its notes (the files are every member's over SMB) |

A **permission** is one of the features that exist only in the project unit and that no app or
standard has, named by a key (`src/portal/permissions.py`, the catalogue). The project page shows
both in one table: a row a feature under the app it is of, a column for every member and one for each
group, and a box where they meet; what the apps do says "누구나" there, with no box. An app of
several features has a box a column beside its name, for all of them.

| app | key | allows |
|---|---|---|
| 프로젝트 | `members` | add and remove members, answer join requests, make and revoke invitation links |
| | `settings` | title, description, how one joins, listing; archive and restore |
| | `grant` | give members permission groups, take them back |
| 일정 | `event.assign` | set or change an event's 담당 |
| 할 일 | `task.assign` | set or change a to-do's 담당 |

Who holds what:

- **every member**: the base, a list the owner checks from the catalogue — by default none of it.
- **a permission group**: a name and a list the owner checks, given to members by whoever holds
  `grant`. `admin` (관리자) is in every project and holds the whole catalogue until the owner changes
  its list; it cannot be deleted. Others are the owner's to make (e.g. 일정관리자: the 일정 boxes).
  A member's permissions are the base and the lists of the groups they hold; a group deleted is taken
  from its members, and a member who leaves takes no group along.
- **the owner**: everything, and three acts no group can be given — edit the groups and the base, hand
  the project over to another member (the old owner stays a member, with the groups they hold), delete
  it. The owner cannot leave or be removed while owner: hand it over first, or archive.
- **a site admin**: the owner's rights on every project; a member of none unless added.

The files of a project's storage are not behind permissions: every member reads and writes them over
SMB and Obsidian (the folder is the group's, 2770), so editing a note's file is every member's. Of the
site's services only the calendar service asks a permission, and only when an event or a to-do gets a
담당 other than the one it had; a device's write over CalDAV never changes the 담당 and asks nothing.

| | user | member | owner | admin |
|---|---|---|---|---|
| make a project (`PORTAL_PROJECT_CREATE=user`, the default; `admin`: admins only) | ✓ | | | ✓ |
| see the listed ones; see one's own | ✓ | ✓ | ✓ | ✓, every one |
| join: at once (`open`), by a request answered by one who holds `members` (`request`), by a link alone (`invite`) | ✓ | | | |
| leave | | ✓ | (hand over first) | |
| what the base and their groups allow | | ✓ | ✓, all | ✓, all |
| edit the groups and the base; hand over; delete, typing the name again (`DELETE projects/<cn>?confirm=<cn>`) | | | ✓ | ✓ |

A project's record from before had several owners: when the store opens, the one kept is the
project's maker if still an owner, else the first by name, and the others are given 관리자. An archived project keeps its group and its members (their files stay
readable, and `getent group` still shows it) but takes no change and no new member until it is
restored; the provisioner withdraws its share. A deleted project is gone for good — its group (so
every membership), its record, its requests and links — except one thing the portal keeps: that its
gid was used, so no later project gets it and the files left with that gid belong to no one (as a
deleted account's files keep its uid). The name is free again. The same answer, "no such project",
goes to whoever may not see one. Every change is in the audit log (`project_create`,
`project_member_add`, `project_delete`, …).

Pages: `/projects` (mine, the listed others, a new one), `/projects/<cn>`, `/projects/join/<token>`
(an invitation link: the signed-in person joins). API: `/account/api/v1/projects` (`src/portal/projects_api.py`
lists the calls). Tests: `tests/portal/test_projects.py`.

## People's storage: the provisioner (src/portal/provision.py)

The portal makes an account as a directory entry and no directory; a home made at sign-in
(`pam_mkhomedir`) is made only when a PAM session opens, and people come in by the web, SMB and
NFS, which open none. So root makes what an account lacks: `<name>-provision` (`python -m
portal.provision`; `deploy/templates/provision.{service,path,timer}`), a reconciler shaped like
`<name>-mounts` — a oneshot, started by a path unit when the portal makes an account (it writes
`/var/lib/<the portal's unit>/provision-requests`) and by a timer every minute, so an account made
any other way is covered too. It opens no session as anyone: it creates, as root, and hands over.
For every account NSS lists in the portal's uid range (`PORTAL_UID_MIN`–`MAX`):

- **the storage root**, `storage_format`, the person's and their private group's, with the mode
  `login.defs` gives a home (`HOME_MODE`). Where `storage_dataset` names a ZFS dataset it is a child
  of it, named as the account and mounted there (inherited where the parent's mount point already
  puts it there, else its `mountpoint` is set) — a dataset per owner: a quota of its own
  (`storage_quota`, a `refquota` given once, when it is made; later changes are the admin's `zfs
  set`), snapshots of its own, sent and destroyed by itself. Unset: a directory.
- **the home** of the entry (`PORTAL_HOME_FORMAT`), with `/etc/skel` in it, when it is another path.
- **the directory the roots are in** (`/data`), or the dataset `storage_dataset` mounted there, when it
  is missing — the people's category, made as the projects' is ("The category", below).

| key (`[site]`, or `PORTAL_<KEY>`) | |
|---|---|
| `storage_format` | a person's storage root, `{uid}` the account's name: `/data/{uid}` — the path the vault's roots and the sandbox's mounts offer |
| `storage_dataset` | the dataset each owner's is a child of (a host's own fact: `site.local.toml`). Unset: directories |
| `storage_quota` | a new dataset's `refquota`, such as `50G`. Unset: none |

Only what is missing is made: nothing is removed, overwritten or given to another owner (a deleted
account keeps its files), and a path that exists is left as it is, and reported when it is not the
person's. Root creates only in a directory that is root's alone to write in. `--check` prints what
it would do and changes nothing, as any user.

**Directories from before.** With `storage_dataset` set, a storage root that is still a plain
directory of the parent dataset stays one — the reconciler moves no one's files on its own — until
root adopts it: `python -m portal.provision --adopt NAME…` (or `--adopt-all`). The directory is
renamed aside (`<parent>/.before-dataset/NAME`, root's alone), the dataset is made in its place,
everything is copied in as it is (owners, modes, times, hard links, extended attributes; the kernel
clones the blocks where the pool allows) and the two trees are compared. The directory aside is
kept until root removes it (`--check` lists the ones kept). A move that stopped is said by the
reconciler and goes on with the same command, never writing over what the dataset already has. A
mount staged from the old directory (`<name>-mounts`, `<name>-vault-mounts`) would go on writing
there: adopting refuses while one is mounted, or unmounts them first with `--unstage` (their
reconcilers stage them again within a minute, from the dataset). Do it while the person is not
connected: a file left open over SMB or NFS keeps writing to the directory aside. To undo, `zfs
destroy <storage_dataset>/NAME` and move the directory back. Tests: `tests/portal/test_provision.py`
(ZFS stood in for by directories; the copy and the comparison run for real).

## A project's storage, share and notes

The same reconciler makes a project's: `<name>-provision` reads the project groups NSS lists (a gid
in `PORTAL_PROJECT_GID_MIN`–`MAX`) and the portal's record (which are archived), and the portal asks
for it when a project is made, archived, restored or deleted.

| setting (`[site]` key, or `PORTAL_<NAME>`) | |
|---|---|
| `projects_root` | the directory the projects' storage roots are in: `<projects_root>/<cn>`. `/project` unless set; `""`: the site keeps no storage for projects |
| `projects_dataset` | the ZFS dataset each project's own is a child of (`<projects_dataset>/<cn>`, mounted at the path above); unset: plain directories |
| `project_quota` | a new project dataset's `refquota`; unset: none |
| `projects_smb_conf` | the file the shares are written to; `/etc/samba/<name>-projects.conf` unless set; `""`: none |

- **The category.** The roots of one kind of owner are in one place: the directory they are in
  (`/data` for the people's `/data/{uid}`, `projects_root` for the projects') and, where one is named,
  the dataset theirs are children of (`storage_dataset`, `projects_dataset`). The provisioner makes it
  as it makes a root — the same maker, the same guard, the same two forms, for people and projects
  alike — when an owner of the kind needs a root and it is missing: the dataset (with the datasets
  missing above it, under a pool that is there) mounted at that directory, or mounted when it is there
  and is not; without a dataset, the directory, with the directories missing above it. Root's, 0755.
  Nothing is made by hand. What it leaves, with a line: a directory with things in it where the
  dataset would mount (mounting would hide them), and a pool zfs does not list. Where a storage
  template puts the account elsewhere than last (`/x/{uid}/files`), there is no one directory for
  everyone, and none is made.
- **The storage root** is root's with the project's group, mode 2770: members read and write, what
  they make is the group's (the setgid bit), and no one else enters. It is made when missing and left
  when there: a path with another group, or a plain directory where a dataset is asked for, is
  reported and not touched (a directory from before is not turned into a dataset for a project;
  `zfs create` and a copy by hand, as `--adopt` does for a person). Nothing is removed: an archived
  or deleted project keeps its files.
- **The share**: one `[<cn>]` section for every project that has its root and is not archived —
  `valid users = @<cn>`, `force group = <cn>`, `create mask = 0660`, `directory mask = 2770`,
  `access based share enum = yes` (the server's list of shares shows it to its members alone). The
  file is written only when it differs, and then `smbcontrol all reload-config` tells smbd. The
  host's admin includes it once: `include = /etc/samba/<name>-projects.conf` in `[global]` of
  `smb.conf`. Where `/etc/samba` is absent nothing is written. Who may sign in to SMB is not the
  portal's and stays as it is (docs/smb.md).
- **The notes and the sandbox** reach it by the mounts' offers (`agents/mounts.py`): with `{group}`
  in a FROM, each group a person is in has a root there. For the notes it follows from the site's
  storage with no line added: the vault's two units carry `PORTAL_VAULT_ROOTS=/data/{user}=storage,/project/{group}=project`
  (the people's storage and `<projects_root>/{group}`; `config.vault_roots_of`), and a line in
  `/etc/<name>-vault/vault.env` replaces it. For the sandbox the administrator says what users may
  mount: `<projects_root>/{group}=project` in `RHB_SANDBOX_MOUNTS` (`/etc/<name>-handbook/handbook.env`).
  Those files are the host's own, made once and
  never overwritten: the entry is added there. A directory under a group's root may be picked when it
  has that group's gid, and it is staged for each member through a mount of their own with every id
  mapped as itself and two pairs changed places — the member with the service's user, the group with
  the service's group — so the others' files keep their owners and what the service writes is the
  member's, with the group's gid. (A mount that mapped only the member and the group would leave the
  root's and the others' files unmapped, and the kernel refuses to write where an id is unmapped.)
  Such a mount is `nosuid,nodev`.
- **A project's vault** is a directory under the project's root registered as a vault: it is kept
  under the group, so any member registers it once and every member has it on `/vault`, named with
  the project (docs/vault.md). The project's page shows the storage root to its members and those
  who manage it, with whether root has made it.

`python -m portal.provision --check` prints what it would make and whether the shares' file would be
written. Tests: `tests/portal/test_provision.py`, `tests/refhandbook/test_mounts.py`,
`tests/portal/test_vault.py`, `tests/portal/test_projects.py` (ZFS, the mounts and smbd stood in for).

## What comes next (not yet built)

1. **A project's storage, further**: the NFS export; turning a project's directory from before into
   its dataset (as `--adopt` does a person's); the share's address on the SMB page; a deleted
   project's vaults taken off the registry (they stay listed for no one, since no one is in the group).
2. **The vault** `<name>-vault` — built for a person's own storage (docs/vault.md: a web view and
   editor over a markdown directory, the same files Obsidian opens over SMB, with an index for
   search and links, staged idmapped for the service) and for a project's (above). Git history and
   the handbook's `files` reaching a vault through the policy mounts are not there yet.
3. **The calendar** `<name>-calendar` — built (docs/calendar.md: a calendar for a person and one for
   each of their projects, iCalendar events with repeats, an ICS feed for phones, the members'
   free/busy). Agents' schedules shown beside the events are not there yet.
