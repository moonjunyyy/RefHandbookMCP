# m00nny site

One site behind one Kerberos sign-in: the account portal, the reference handbook (an MCP server
Claude connects to), and small hosted apps. Everything about a host derives from its Kerberos realm
and one site file; one installer renders and installs it all.

```
pyproject.toml, uv.lock   one project, two packages
src/portal/               the site: facts (what derives from the realm), the site file, the
                          installer, the sign-in (SSO), the account portal, the apps' storage
src/refhandbook/          the handbook: MCP server (OAuth, consent after the site sign-in),
                          cards, the knowledge graph and its work commands, kernel, agents and their sandbox runner
package.json              one npm workspace: web/ and the apps built here (one install, one lock file)
web/                      the site's shell (TypeScript, vite): the main page, the store, the settings; the frame and what the apps share
apps/                     the apps: each folder's app.toml says what one is, with its pages, widgets, words, style and tests beside it
deploy/site.toml          the site file: which apps, and where each comes from (docs/apps.md)
deploy/look.toml          the palettes, fonts and corners a person may choose
deploy/templates/         every file the installer renders (units, nginx, env, directory ACLs)
deploy/install.sh         the installer
tests/portal, tests/refhandbook
tests/touched/            which tests a change reaches (docs/tests.md)
tests/bed/                the site whole on a host made small, with people who are nobody's (docs/bed.md)
docs/                     site.md (the site and portal), apps.md (declaring an app), blog.md (what anyone reads), blocking.md (what an administrator holds back), handbook.md, kernel.md, agents.md, notices.md (what reaches people when the site is not open), bed.md, tests.md
```

```sh
sudo deploy/install.sh --check     # what it derives, before touching anything
sudo deploy/install.sh             # install or update everything
uv run python tests/touched        # the tests that what changed reaches (docs/tests.md); uv run pytest: all of them
npm ci && npm run build            # the pages and the apps built here (published by the installer)
```
