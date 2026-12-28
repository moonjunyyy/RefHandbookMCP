#!/bin/sh
# docs/frame.md §7 C7: the mock site as a Playwright route (no socket) around the built pages (web/dist),
# the real frame files (src/portal/static) and eq-sandbox's widget, in Chromium (headless shell); then the
# legibility measure in both colour schemes, the layout measure (layout.js), every width (fluid.js) and the rules of
# arrangement (rhythm.js). Needs node, playwright and its chromium; the roots below are
# taken from this tree and may be overridden (NODE_BIN, PLAYWRIGHT_BROWSERS_PATH, EQ_ROOT).
cd "$(dirname "$0")"
export PATH=${NODE_BIN:-/work/node/bin}:$PATH
export PLAYWRIGHT_BROWSERS_PATH=${PLAYWRIGHT_BROWSERS_PATH:-/work/pw-browsers}
export PLAYWRIGHT_HOST_PLATFORM_OVERRIDE=${PLAYWRIGHT_HOST_PLATFORM_OVERRIDE:-ubuntu24.04-x64}
export NODE_PATH=${NODE_PATH:-/work/e2e/node_modules}   # where playwright is installed
export STATIC_ROOT=${STATIC_ROOT:-$(cd ../../src/portal/static && pwd)}
export DIST_ROOT=${DIST_ROOT:-$(cd ../dist && pwd)}
export WORDGEN_ROOT=${WORDGEN_ROOT:-$(cd ../../apps/WordGenerator/dist && pwd)}   # the other apps' builds are where their app.toml says
export EQ_ROOT=${EQ_ROOT:-$(cd ../../../equation-sandbox/dist 2>/dev/null && pwd || echo /work/frame-e2e/eq)}   # the equations' build (their own repository)
# what the site's files declare, as /me carries it (portal/declared.py reads them — the mock takes the same declaration)
export SITE_JSON=${SITE_JSON:-$(PYTHONPATH=../../src python3 site-json.py)}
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
# the knowledge graph's page (graph-view.js)
if node graph-view.js > graph.log 2>&1; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
head -1 graph.log
grep '^FAIL' graph.log
# the home's widgets: load failure, retry, cleanup, refresh (home.mjs)
if node home.mjs > home.log 2>&1; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
head -1 home.log
grep '^FAIL' home.log
if node graph-map.mjs; then ok=$((ok + 1)); else bad=$((bad + 1)); fi  # how it is worked out (web/src/lib/kg-map.ts)
# the same graph read as a tree (tree-view.js)
if node tree-view.js > tree.log 2>&1; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
head -1 tree.log
grep '^FAIL' tree.log
if node appearance.js; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
if node procedure.js; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
# the list beside a long note (beside.js)
if node beside.js > beside.log 2>&1; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
head -1 beside.log
grep '^FAIL' beside.log
# a flow's end, whom a team block hands parts to, and a run's agents under the blocks that called them (flow.js)
if node flow.js > flow.log 2>&1; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
head -1 flow.log
grep '^FAIL' flow.log
# how hard an agent thinks, set on a block, its helpers and a route (effort.js)
if node effort.js > effort.log 2>&1; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
head -1 effort.log
grep '^FAIL' effort.log
# the calendar's head, scale and room (calendar-scale.js)
if node calendar-scale.js > scale.log 2>&1; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
head -1 scale.log
grep '^FAIL' scale.log
# the to-dos, and what is linked to them (todo.js)
if node todo.js > todo.log 2>&1; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
head -1 todo.log
grep '^FAIL' todo.log
# what the apps are to each other: leaving, addresses, parts, a site without one of them (between.js)
if node between.js > between.log 2>&1; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
head -1 between.log
grep '^FAIL' between.log
# each part of the front built by itself, and what it all weighs (alone.mjs)
if node alone.mjs > alone.log 2>&1; then ok=$((ok + 1)); else bad=$((bad + 1)); fi
head -1 alone.log
grep '^FAIL' alone.log
# the apps of a folder of their own, each by what it brings to be tried by (apps/<id>/e2e; site.js is what it says to the mock)
for t in ../../apps/*/e2e/*.js; do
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
# every page at every width from 320px to 1920px (fluid.js, docs/frame.md §1.6), and the rules of arrangement on every
# page (rhythm.js, §1.7); the sign-in's pages are the server's, rendered first (fluid-pages.py)
python3 fluid-pages.py > /dev/null
for s in fluid rhythm links; do
  node $s.js > $s.log 2>&1
  line=$(head -1 $s.log)
  echo "$line"
  grep '^BAD' $s.log | head -20
  case "$line" in *"violations: 0"*) ok=$((ok + 1));; *) bad=$((bad + 1));; esac
done
echo "steps: $ok ok, $bad failed"
test "$bad" -eq 0
