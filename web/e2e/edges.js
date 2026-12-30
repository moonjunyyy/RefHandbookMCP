// The page is one: at a window, whichever app is open, the frame and the page stand in one place (docs/frame.md §1.7 R17).
// The other sweeps look at one page through many windows (fluid.js) or at the parts of one page (rhythm.js), and both passed
// while the pages of one site were of two widths, and the header moved a quarter of a thousand pixels from the list of the apps
// to the next (site-frame U41, 2026-12-28). This one looks at all the pages through one window:
//   E1  the header's content and the page's column begin and end at the same place on every page;
//   E2  a box on the page (a card, a table) begins where the column begins and ends where it ends; so do columns beside each
//       other taken together, and each row of cards;
//   E3  a column beside another (the notes' tree, the conversations, the to-dos' lists, a panel) is of one width everywhere;
//   E4  a form's field is no wider than --form, and a line of text no longer.
// A card that is a page by itself (.narrow: the sign-in) keeps its own width; its header is held to E1. First line of the output:
// "edges: N pages × 6 windows, violations: M".
const { chromium } = require('playwright');
const { PAGES, BASE, context } = require('./pages');

const WINDOWS = [390, 1024, 1280, 1440, 1920, 2560];
// what the list of pages opens in one of its states only: each way of looking at the calendar, a run, a flow, a post
const MORE = [['/calendar?v=year', '.cal-year'], ['/calendar?v=day', '.wk-body'], ['/calendar?v=list', 'main'], ['/agents/runs/run:b1', 'ul.branches'], ['/agents/runs/run:f1', 'main h1'],
              ['/agents/presets/daily', '.flow-editor'], ['/handbook/tree?id=n:e1', '.kg-rows[data-rows]'], ['/apps/eq-sandbox/', 'main']];

const EDGES = () => {
  const box = (e) => e.getBoundingClientRect(), css = (e) => getComputedStyle(e), px = (v) => Number.parseFloat(v) || 0;
  const len = (v) => { const p = document.createElement('div'); p.style.cssText = `position:absolute;visibility:hidden;width:var(${v})`; document.body.append(p); const w = box(p).width; p.remove(); return w; };
  const inside = (e) => { const b = box(e), c = css(e); return [Math.round(b.left + px(c.paddingLeft)), Math.round(b.right - px(c.paddingRight))]; };
  const main = document.querySelector('main'), head = document.querySelector('body > header'), bad = [];
  const alone = !!main.querySelector(':scope .narrow');
  const [L, R] = inside(main), wide = R - L;
  const seen = (e) => e.getClientRects().length > 0 && css(e).visibility !== 'hidden' && !e.closest('.menu, .peek, .toast, dialog, .beside:not(.side-open) .beside-side[hidden]');
  const said = (e) => `${e.tagName.toLowerCase()}${typeof e.className === 'string' && e.className.trim() ? '.' + e.className.trim().split(/\s+/).slice(0, 2).join('.') : ''} "${(e.textContent || e.placeholder || '').trim().replace(/\s+/g, ' ').slice(0, 18)}"`;
  const SIDES = '.beside-rail, .todo-nav, .todo-side, .kg-side, .cal-tray, .flow-panel, .mail.open > .mail-list';
  const sides = [...main.querySelectorAll(SIDES)].filter((e) => seen(e) && css(e).position !== 'fixed' && box(e).width < .5 * wide);
  if (!alone && innerWidth > 560) {
    // a page of columns: the columns together are the page's column; a box in one of them is held to that one
    const LAYOUTS = '.beside, .todo, .kg, .flow-editor, .cal-place, .today-both, .mail, .grid';
    const area = (e) => { const lay = e.parentElement.closest(LAYOUTS); if (!lay || !main.contains(lay)) return [L, R]; let c = e; while (c.parentElement !== lay) c = c.parentElement; return lay.matches('.grid') || c === e ? null : [box(c).left, box(c).right]; };
    for (const lay of main.querySelectorAll(LAYOUTS)) {
      const cols = [...lay.children].filter((c) => seen(c) && css(c).position !== 'fixed');
      if (!cols.length || lay.parentElement.closest(`${LAYOUTS}, .card`)) continue;
      const rows = new Map(); for (const c of cols) { const y = [...rows.keys()].find((k) => Math.abs(k - box(c).top) < 4) ?? box(c).top; rows.set(y, [...(rows.get(y) ?? []), c]); }
      for (const row of lay.matches('.grid') ? rows.values() : [cols]) {
        const left = Math.min(...row.map((x) => box(x).left)), right = Math.max(...row.map((x) => box(x).right));
        if (Math.abs(left - L) > 1.5) bad.push(['E2', `${said(row[0])} begins ${Math.round(left - L)}px off the column`]);
        if (Math.abs(right - R) > 1.5) bad.push(['E2', `${said(row.at(-1))} ends ${Math.round(R - right)}px before the column does`]);
      }
    }
    const drawn = (e) => { const c = css(e); return (c.backgroundColor !== 'rgba(0, 0, 0, 0)' && c.backgroundColor !== css(main).backgroundColor) || (px(c.borderTopWidth) > 0 && px(c.borderLeftWidth) > 0 && px(c.borderRightWidth) > 0); };
    const boxes = [];
    const walk = (e) => { for (const c of e.children) { if (!seen(c) || c.matches('input, select, textarea, button, a, li, .segs, .tabs, .actions, .empty, .widgets, .store, .my-apps')) continue; if (drawn(c) && box(c).width > .22 * wide && css(c).position !== 'fixed') boxes.push(c); else walk(c); } };
    walk(main);
    for (const b of boxes) {
      const at = area(b);
      if (!at) continue;
      if (Math.abs(box(b).left - at[0]) > 1.5) bad.push(['E2', `${said(b)} begins ${Math.round(box(b).left - at[0])}px off its column`]);
      if (Math.abs(box(b).right - at[1]) > 1.5) bad.push(['E2', `${said(b)} ends ${Math.round(at[1] - box(b).right)}px before its column does`]);
    }
  }
  const form = len('--form');
  for (const e of main.querySelectorAll('form:not(.row, .inline, .search) :is(input:not([type=checkbox], [type=radio]), select, textarea), .value :is(input, select), .cols :is(input, select), .fields :is(input, select)')) {
    if (seen(e) && !e.closest('form.row, form.inline, form.search') && !(e.form && [...e.form.elements].filter((x) => x.matches('input, select, textarea')).length < 2) && box(e).width > form + 1)  // a form of one field is a line of its column
       bad.push(['E4', `${said(e)} is ${Math.round(box(e).width)}px wide`]);
  }
  const text = document.createTreeWalker(main, NodeFilter.SHOW_TEXT), long = new Set();
  for (let n = text.nextNode(); n; n = text.nextNode()) {
    const e = n.parentElement;
    if (!n.textContent.trim() || !e || !seen(e) || e.closest('pre, code, table, textarea, h1, h2, svg, .katex, button, select, .kg-rows, .sr-only') || px(css(e).fontSize) > 1.3 * px(css(document.body).fontSize)) continue;
    const r = document.createRange(); r.selectNodeContents(n);
    if ([...r.getClientRects()].some((x) => x.width > form + 1)) long.add(e);
  }
  for (const e of long) bad.push(['E4', `a line of ${said(e)} is longer than --form`]);
  return { head: head && inside(head).join('–'), column: alone ? null : `${L}–${R}`, sides: sides.map((e) => [Math.round(box(e).width), said(e)]), bad };
};

(async () => {
  const browser = await chromium.launch({ args: ['--no-sandbox'], ignoreDefaultArgs: ['--hide-scrollbars'] });  // with the bars a person has: a short page and a long one stand at one place
  const pages = [...PAGES, ...MORE], got = [], breaches = [];
  for (const finger of [true, false]) {
    const ctx = await context(browser, finger, finger ? 390 : 1280), jobs = [...pages];
    await Promise.all([0, 1, 2].map(async () => {
      const page = await ctx.newPage();
      page.setDefaultTimeout(15000);
      for (let job = jobs.shift(); job; job = jobs.shift()) {
        const [path, sel] = job;
        try { await page.goto(BASE + path); await page.waitForSelector(sel); await page.waitForTimeout(250); } catch { breaches.push(['E0', path, 0, 'the page did not open']); continue; }
        for (const w of WINDOWS.filter((x) => (x < 560) === finger)) {
          if (!finger) { await page.setViewportSize({ width: w, height: 1080 }); await page.waitForTimeout(100); }
          got.push({ path, w, ...(await page.evaluate(EDGES)) });
        }
      }
    }));
    await ctx.close();
  }
  const most = (xs) => { const n = new Map(); for (const x of xs) n.set(x, (n.get(x) ?? 0) + 1); return [...n].sort((a, b) => b[1] - a[1])[0]?.[0]; };
  for (const w of WINDOWS) {
    const here = got.filter((x) => x.w === w), head = most(here.map((x) => x.head).filter(Boolean)), side = most(here.flatMap((x) => x.sides.map((s) => s[0])));
    for (const x of here) {
      if (x.head && x.head !== head) breaches.push(['E1', x.path, w, `the header stands at ${x.head}, elsewhere at ${head}`]);
      if (x.column && x.column !== head) breaches.push(['E1', x.path, w, `the page stands at ${x.column}, the header elsewhere at ${head}`]);
      if (w > 1100) for (const [n, what] of x.sides) if (Math.abs(n - side) > 1) breaches.push(['E3', x.path, w, `${what} is ${n}px wide, elsewhere ${side}`]);
      for (const [rule, what] of x.bad) breaches.push([rule, x.path, w, what]);
    }
  }
  const once = new Map();
  for (const [rule, path, w, what] of breaches) { const k = `${rule} · ${path} · ${what.replace(/\d+px/g, 'px')}`; once.set(k, [...(once.get(k) ?? []), `${w}: ${what}`]); }
  console.log(`edges: ${pages.length} pages × ${WINDOWS.length} windows, violations: ${once.size}`);
  for (const [k, at] of once) console.log(`BAD  ${k.split(' · ').slice(0, 2).join(' · ')} · ${at[0].replace(/^\d+: /, '')} · at ${at.map((x) => x.split(':')[0]).join(', ')}`);
  await browser.close();
})();
