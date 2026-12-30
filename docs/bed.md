# The test bed

The site, whole, with people in it who are nobody's. The suites under `tests/` try a service at a time, over rows made up for
the test. What they do not have is a host: a directory, a KDC, nginx, the installer run as it is run, and a year of what
people left in every store. A release that is right by the suites and wrong over such rows has happened (0.25.0: its own check
of the stores refused it, on the host, on the day). Here it is refused before it leaves.

    python3 tests/bed/bed.py try .                 # this tree, installed over what people have by the last release
    python3 tests/bed/bed.py --on 0.24.0 try .     # over what they had by that one
    python3 tests/bed/bed.py round .               # this tree, and back to the last release: its own way back
    python3 tests/bed/bed.py --on 0.26.0 back 0.24.0   # the way back between releases that are out: the stores taken back, the earlier one installed
    python3 tests/bed/bed.py run -- COMMAND …      # the site up, a command beside it
    python3 tests/bed/bed.py try . -- node tests/bed/pages.js mina /tmp / /calendar /photos      # its pages, as somebody has them

It runs in the container `bed` (below), in a quarter of a minute, and leaves nothing: the tree is copied before it is installed,
and what an install does to the host is gone with the run. A page is there where the tree has its app built (`npm run build`).

## What stands in it

| | on a host | in the bed |
|---|---|---|
| the directory, the KDC, kadmin | slapd, krb5-kdc, krb5-admin-server | the same, over LDAPS with a certificate authority of its own (`realm.py`) |
| the site | `deploy/install.sh`, as root | the same installer (`portal.deploy`), with its id passed over (`as_root.py`): the sandbox has one id |
| systemd | the units the installer writes | `units.py` reads the same unit files: sockets handed over, environment, state directories, restarts |
| nginx, the router | 443, two machines | the same rendered files, above port 1024 |
| who there is (NSS) | sssd | `/etc/passwd` and `/etc/group`, written anew from the directory |
| people | people | `person.py`: a browser's requests, through the router, signed in with a password; `Model`, a client connected over OAuth and MCP |

The realm is `SAMPLE.TEST`, the site `www.sample.test`; every other name derives from them as on any site. Passwords are drawn when
the realm is made and stand in no file of the repository.

What a sandbox cannot give is left out, and said in `bed.toml` (`[absent]`): the root helpers that hand folders to other ids, the
mounts with ids mapped, and the runner with its nested namespaces. So the bed says nothing about those, nor about a key at a
model provider (`agent-keys.db`, the runs), a remembered device (`devices.db`), or mail (none is sent, and there is no mailbox to connect: ports below 1024 cannot be had here). The equations' app is a repository of
its own and stands here as its declaration alone.

## Layers

What is in it is made in layers, each over the one before, as it was made on a host: a release is installed, then people do
what they did with it.

| layer | what it adds |
|---|---|
| `realm` | the directory, the KDC, the first administrator |
| `people` | 0.22.0 installed; six more people come the ways one can, three projects, one who has left |
| `0.22.0` … | that release installed over it; what people did then, in `days/<release>.py` |

A layer is a tar of what changed, under `--store` (`/work/bed`), and is made when it is first asked for (all of them: a minute and
a half). It is not made again: the rows it holds were written by that release's code, and that is what it is for. To make one anew,
remove its file and those of the layers over it.

**A release adds a layer.** When it is out: a `[[layer]]` in `bed.toml` with its commit, and `days/<release>.py` with what people
can do now and could not before. Something of each thing it keeps is enough; an odd one (half done, taken back, changed after it
was published) is worth more than ten plain ones.

`bed.toml`'s `[seen]` lists what each person is answered. `try` and `back` ask it before and after and print what is said
otherwise. Nothing should be, but for what the release is about; whoever reads it judges that.

## The rows, without the bed

`bed.py --on 0.24.0 stores tests/stores/0.24.0/people` writes the stores of a layer as `.sql`. `tests/portal/test_stores.py` moves
every such store up and back beside the made-up ones, so the ordinary run of the suite has them too. The sign-in's own store
(`auth.db`) is left out, and a picture is cut to its first bytes.

## The container

`bed` is a policy of the sandbox's: the image `sys:container-base`, the units `python-ft`, `tool-vcs-net`, `browser` and `bed-host`, the
repository read-only, and `pypi` for a tree whose lock has packages `bed-host` did not bring. `bed-host` is the services as Ubuntu
packs them and the site's Python packages in uv's cache, 300 MB; `bed.py recipe` prints the script it is built with. It is built again
when a service or `uv.lock` has moved far enough that installs here are slow.
