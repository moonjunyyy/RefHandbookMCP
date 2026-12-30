#!/bin/sh
# docs/frame.md §7 C7: the mock site as a Playwright route (no socket) around the built pages (web/dist),
# the real frame files (src/portal/static) and eq-sandbox's widget, in Chromium (headless shell); then the
# legibility measure in both colour schemes, the layout measure (layout.js), every width (fluid.js) and the rules of
# arrangement (rhythm.js). Needs node, playwright and its chromium; the roots below are
# taken from this tree and may be overridden (NODE_BIN, PLAYWRIGHT_BROWSERS_PATH, EQ_ROOT).
cd "$(dirname "$0")"
[ -z "$NODE_BIN" ] || export PATH=$NODE_BIN:$PATH
export PLAYWRIGHT_BROWSERS_PATH=${PLAYWRIGHT_BROWSERS_PATH:-/opt/browser/browsers}
export PLAYWRIGHT_HOST_PLATFORM_OVERRIDE=${PLAYWRIGHT_HOST_PLATFORM_OVERRIDE:-ubuntu24.04-x64}
export NODE_PATH=${NODE_PATH:-/opt/browser/node_modules}   # where playwright is installed
export STATIC_ROOT=${STATIC_ROOT:-$(cd ../../src/portal/static && pwd)}
export DIST_ROOT=${DIST_ROOT:-$(cd ../dist && pwd)}
export WORDGEN_ROOT=${WORDGEN_ROOT:-$(cd ../../apps/WordGenerator/dist && pwd)}   # the other apps' builds are where their app.toml says
export EQ_ROOT=${EQ_ROOT:-$(cd ../../../equation-sandbox/dist 2>/dev/null && pwd)}   # the equations' build (their own repository)
# what the site's files declare, as /me carries it (portal/declared.py reads them — the mock takes the same declaration)
export SITE_JSON=${SITE_JSON:-$(PYTHONPATH=../../src python3 site-json.py)}
# the types first, as `npm run build` has them: build.mjs alone builds what tsc refuses (0.38.0 went out with a word given twice)
(cd ../.. && npm run -s check -w web) || { echo "web: its types do not hold; npm run build would stop here"; exit 1; }
rm -rf out
node e2e.js > e2e.log 2>&1
grep -v '^ok' e2e.log
ok=$(grep -c '"ok": true' out/report.json); bad=$(( $(grep -c '"ok": false' out/report.json) + $(grep -c '"exception: ' out/report.json) ))
for s in light dark; do
  line=$(SCHEME=$s node contrast.js | head -1)
  echo "contrast ($s): $line"
  case "$line" in *"below 4.5:1: 0;"*) ok=$((ok + 1));; *) bad=$((bad + 1));; esac
done
node layout.js > layout.log 2>&1
line=$(head -1 layout.log)
echo "layout: $line"
grep '^BAD' layout.log | head -20
case "$line" in *"violations: 0"*) ok=$((ok + 1));; *) bad=$((bad + 1));; esac
# the home's widgets: load failure, retry, cleanup, refresh (home.mjs)
if node home.mjs > home.log 2>&1; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
head -1 home.log
grep '^FAIL' home.log
if node appearance.js; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
if node procedure.js; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
# what the apps are to each other: leaving, addresses, parts, a site without one of them (between.js)
if node between.js > between.log 2>&1; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
head -1 between.log
grep '^FAIL' between.log
# a list put in order by carrying its rows, on the apps' bar (sort.js, docs/frame.md §1.7 R20)
if node sort.js > sort.log 2>&1; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
head -1 sort.log
grep '^FAIL' sort.log
# apps that stand without an install: handed in, tried, taken (offers.js)
if node offers.js > offers.log 2>&1; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
head -1 offers.log
grep '^FAIL' offers.log
# how many columns the main page has and how high a row is (home-room.js, docs/frame.md §4)
if node home-room.js > home-room.log 2>&1; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
head -1 home-room.log
grep '^FAIL' home-room.log
# flows of blocks, on things that are no app's (blocks.js, docs/blockflow.md)
if node blocks.js > blocks.log 2>&1; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
head -1 blocks.log
grep '^FAIL' blocks.log
# each part of the front built by itself, and what it all weighs (alone.mjs)
if node alone.mjs > alone.log 2>&1; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
head -1 alone.log
grep '^FAIL' alone.log
# the apps, each by what its folder brings to try it by (apps/<id>/e2e; site.js is what it says to the mock)
for t in ../../apps/*/e2e/*.js ../../apps/*/e2e/*.mjs; do
  case "$t" in */site.js|*'*'*) continue;; esac
  if node "$t" > app.log 2>&1; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
  head -1 app.log
  grep '^FAIL' app.log
done
# the rules of the main page's arrangement, as they are (arrange.mjs: node reads web/src/lib/arrange.ts)
if node arrange.mjs; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
if node home-pick.mjs; then ok=$((ok + 1)); else bad=$((bad + 1)); fi  # empty home, first-visit guide, widget picker + settings dialog
if node home-keys.mjs; then ok=$((ok + 1)); else bad=$((bad + 1)); fi  # the main page by keyboard, screen reader, touch, reduced motion (web/src/pages/home.ts)
# the pages at tall and narrow windows (responsive.js)
if node responsive.js > responsive.log 2>&1; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
head -1 responsive.log
grep '^BAD' responsive.log | head -20
# every page at every width from 320px to 1920px (fluid.js, docs/frame.md §1.6), all the pages at one window against each
# other (edges.js, §1.7 R17), and the rules of arrangement on every
# page (rhythm.js, §1.7); the sign-in's pages are the server's, rendered first (fluid-pages.py)
python3 fluid-pages.py > /dev/null
for s in fluid rhythm edges alike links; do
  node $s.js > $s.log 2>&1
  line=$(head -1 $s.log)
  echo "$line"
  grep '^BAD' $s.log | head -20
  case "$line" in *"violations: 0"*) ok=$((ok + 1));; *) bad=$((bad + 1));; esac
done
echo "steps: $ok ok, $bad failed"
test "$bad" -eq 0
