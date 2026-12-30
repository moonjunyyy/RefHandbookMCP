#!/bin/sh
# docs/frame.md §7 C7: the screens' suites (web/e2e, apps/*/e2e) over what is built (web/dist, apps/*/dist), in Chromium's headless
# shell, before the mock site: those that what changed since they last passed reaches (docs/tests.md); every one with --all.
# Needs node, playwright and its chromium; where they are, and the builds of the apps that are not of this tree, may be said
# (NODE_BIN, PLAYWRIGHT_BROWSERS_PATH, NODE_PATH, EQ_ROOT, WORDGEN_ROOT: tests/touched/web.py).
cd "$(dirname "$0")/../.." || exit 1
[ -z "$NODE_BIN" ] || export PATH="$NODE_BIN:$PATH"
# the types first, as `npm run build` has them: build.mjs alone builds what tsc refuses (0.38.0 went out with a word given twice)
npm run -s check -w web || { echo "web: its types do not hold; npm run build would stop here"; exit 1; }
exec python3 tests/touched --web "$@"
