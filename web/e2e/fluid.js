// The site across every width, not at a few windows (docs/frame.md §1.5–1.6): each page is opened once and the window
// is swept from 320px to 1920px in steps of 20px — with a mouse, and again with a finger up to 1100px — and at every
// step what a person sees go wrong is counted, the classes the user named on 2026-12-14:
//   · the page is wider than the window;
//   · the header is not one row, the site's name breaks, or two of the header's parts lie over each other;
//   · a word of the interface (the header, a page's head, a button, a label, a tab, a tag, a table's head) is broken
//     across two lines;
//   · with a finger, a control is shorter than 40px (a button, a field, a choice, a switch, the header's menus);
//   · between two neighbouring widths a size jumps (the root letter size, a page's heading, the page's side margin,
//     a button's height, the header's height): more than 8% in 20px is a step, not a change;
//   · the sign-in's form: the remember switch shares the button's row, or the button is not the form's width;
//   · a switch does not take Enter (on the sign-in page and on the tree's page).
// And the window's height (docs/frame.md §1.6: every size follows one measure, the width but never more than 1.6 times the
// height): at 390px with a finger and at 768, 1280 and 1920px with a mouse the height goes from 480px to 1320px in steps
// of 40px, and the scale's sizes (the root letter size, the unit of space, a control's height, a page's heading) must move
// continuously (no step past 8%), never shrink as the window grows taller, and be the same for two windows of the same
// measure — and a window cut short must be smaller than the same window at its full height.
// The sign-in's pages are the server's, rendered by fluid-pages.py into out/ (run.sh). First line of the output:
// "fluid: N pages × widths, violations: M"; then each violation once with the widths it holds at.
// touched: by page
const { chromium } = require('playwright');
const fs = require('fs');

const { PAGES, BASE, context } = require('./pages');
const APART = !process.env.ONLY || !PAGES.length;  // what is of no page in particular: once, not with each (tests/touched)
const MOUSE = Array.from({ length: 81 }, (_, i) => 320 + 20 * i);   // 320 … 1920
const FINGER = Array.from({ length: 40 }, (_, i) => 320 + 20 * i);  // 320 … 1100
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const MEASURE = (finger) => {
  const W = document.documentElement.clientWidth, bad = [];
  const box = (el) => el.getBoundingClientRect();
  const seen = (el) => { const b = box(el); if (!b.width || !b.height) return false; const cs = getComputedStyle(el); return cs.visibility !== 'hidden' && cs.display !== 'none'; };
  const where = (el) => el.tagName.toLowerCase() + (typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\s+/).join('.') : '');
  const lines = (node, a, b) => { const r = document.createRange(); r.setStart(node, a); r.setEnd(node, b); return new Set([...r.getClientRects()].filter((x) => x.width > .5).map((x) => Math.round(x.top))).size; };
  if (document.documentElement.scrollWidth > W + 1) bad.push(['the page is wider than the window', '']);
  // the header
  const head = document.querySelector('body > header');
  if (head && seen(head)) {
    const brand = head.querySelector('.brand');
    const parts = [brand, ...head.querySelectorAll('nav .app-bar > *, nav details.me > summary, nav > a')].filter((e) => e && seen(e));
    const mids = parts.map((e) => { const b = box(e); return (b.top + b.bottom) / 2; });
    if (mids.length > 1 && Math.max(...mids) - Math.min(...mids) > 6) bad.push(['the header is more than one row', '']);
    const text = brand && [...brand.childNodes].find((n) => n.nodeType === 3 && n.textContent.trim());
    if (text && lines(text, 0, text.textContent.length) > 1) bad.push(["the site's name breaks", '']);
    for (let i = 0; i < parts.length; i++) for (let j = i + 1; j < parts.length; j++) {
      const a = box(parts[i]), b = box(parts[j]);
      if (a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1) { bad.push(["two of the header's parts overlap", `${where(parts[i])} / ${where(parts[j])}`]); i = parts.length; break; }
    }
  }
  // a word of the interface broken across lines
  const ui = 'body > header *, .page-head *, button, a.button, label, th, .chip, .tag, summary, h1, h2, h3, nav a';
  for (const el of document.querySelectorAll(ui)) {
    if (!seen(el) || el.closest('pre, code, textarea, .katex, .note-body, .kg-text')) continue;
    for (const n of el.childNodes) {
      if (n.nodeType !== 3) continue;
      const s = n.textContent;
      for (const m of s.matchAll(/\S{2,}/g)) {
        if (lines(n, m.index, m.index + m[0].length) > 1) { bad.push(['a word is broken across lines', `${where(el)} "${m[0].slice(0, 24)}"`]); break; }
      }
    }
  }
  // controls a finger can hit
  if (finger) {
    const controls = 'button:not(.link):not(.more), a.button, input:not([type=checkbox]):not([type=radio]):not([type=hidden]):not([type=range]), select, label.switch, body > header nav summary, body > header nav > a, body > header nav .app-bar > a, .page-head :is(.tabs, .segs) a';
    for (const el of document.querySelectorAll(controls)) {
      if (!seen(el) || el.closest('details:not([open]) > :not(summary), .peek, dialog:not([open])')) continue;
      const h = box(el).height;
      if (h < 39.5) { bad.push(['a control is shorter than 40px for a finger', `${where(el)} ${Math.round(h)}px`]); break; }
    }
  }
  // the sign-in's form
  const form = document.querySelector('section.card form[action$="/login"]');
  if (form) {
    const sw = form.querySelector('label.switch'), btn = form.querySelector('button'), fb = box(form);
    if (sw && btn && box(btn).top < box(sw).bottom - 1) bad.push(["the remember switch shares the button's row", '']);
    if (btn && box(btn).width < fb.width - 2) bad.push(["the sign-in button is not the form's width", `${Math.round(box(btn).width)} of ${Math.round(fb.width)}`]);
  }
  // the sizes that should change smoothly
  const px = (el, p) => el ? Number.parseFloat(getComputedStyle(el)[p]) : NaN;
  const main = document.querySelector('main'), h1 = document.querySelector('main h1'), btn = [...document.querySelectorAll('main button:not(.link):not(.more), main a.button')]
    .find((b) => seen(b) && !b.closest('li, table, .kg-rows, .widgets') && ![...b.children].some((c) => /^(block|flex|grid)$/.test(getComputedStyle(c).display)));
  const sizes = { root: px(document.documentElement, 'fontSize'), h1: px(h1, 'fontSize'), side: main ? box(main).left + px(main, 'paddingLeft') : NaN,
                  button: btn ? box(btn).height : NaN, header: head && seen(head) ? box(head).height : NaN };
  return { bad, sizes };
};

(async () => {
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  const found = new Map();  // what · page → { detail, widths }
  const note = (what, page, detail, w, kind) => {
    const k = `${kind} · ${what} · ${page}`;
    if (!found.has(k)) found.set(k, { detail, widths: [], kind });
    found.get(k).widths.push(w);
  };
  let count = 0;
  for (const [kind, widths] of [['mouse', MOUSE], ['finger', FINGER]]) {
    const ctx = await context(browser, kind === 'finger', widths[0]);
    const page = await ctx.newPage();
    for (const [path, ready] of PAGES) {
      try {
        await page.setViewportSize({ width: widths[0], height: 900 });
        await page.goto(`${BASE}${path}`, { waitUntil: 'networkidle' });
        await page.waitForSelector(ready, { timeout: 8000 });
      } catch (e) { note('the page did not open', path, String(e).split('\n')[0], 0, kind); continue; }
      let last = null;
      for (const w of widths) {
        await page.setViewportSize({ width: w, height: 900 });
        await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
        const { bad, sizes } = await page.evaluate(MEASURE, kind === 'finger');
        count++;
        for (const [what, detail] of bad) note(what, path, detail, w, kind);
        if (last) for (const k of Object.keys(sizes)) {
          const a = last[k], b = sizes[k];
          // the side margin of a centred column grows by half of the window's step: more than that is a step of its own
          const jump = k === 'side' ? Math.abs(b - a) > 10.5 : a > 0 && Math.abs(b - a) / a > .08;
          if (Number.isFinite(a) && Number.isFinite(b) && jump) note(`a size jumps between neighbouring widths (${k})`, path, `${a.toFixed(1)} → ${b.toFixed(1)}px`, w, kind);
        }
        last = sizes;
      }
    }
    // a switch takes Enter: the sign-in's and a page of the site's own
    for (const [path, ready] of APART ? [['/auth/login', 'section.card form'], ['/vault/v1/Ideas/Operators.md', '.note-body']] : []) {
      await page.setViewportSize({ width: 1100, height: 900 });
      await page.goto(`${BASE}${path}`, { waitUntil: 'networkidle' });
      await page.waitForSelector(ready);
      const sw = await page.$('label.switch input');
      if (!sw) { note('no switch to try Enter on', path, '', 0, kind); continue; }
      const before = await sw.isChecked(), url = page.url();
      await page.evaluate(() => { window.__sent = false; document.addEventListener('submit', (e) => { window.__sent = true; e.preventDefault(); }, true); });
      await sw.focus();
      await page.keyboard.press('Enter');
      await sleep(300);
      if (await page.evaluate(() => window.__sent)) note('Enter on a switch sends the form', path, '', 0, kind);
      else if (page.url() === url && (await page.$eval('label.switch input', (e) => e.checked)) === before) note('Enter does not turn a switch', path, '', 0, kind);
    }
    await ctx.close();
  }
  // the window's height
  const HEIGHTS = Array.from({ length: 22 }, (_, i) => 480 + 40 * i);  // 480 … 1320
  const SCALE = () => {
    const probe = (v) => { const d = document.createElement('div'); d.style.cssText = `position:absolute;visibility:hidden;width:${v}`; document.body.append(d); const w = d.getBoundingClientRect().width; d.remove(); return w; };
    const h1 = document.querySelector('main h1');
    return { root: Number.parseFloat(getComputedStyle(document.documentElement).fontSize), unit: probe('var(--u)'), control: probe('var(--control-h)'),
             h1: h1 ? Number.parseFloat(getComputedStyle(h1).fontSize) : NaN };
  };
  const tall = [];
  for (const [kind, width] of [['finger', 390], ['mouse', 768], ['mouse', 1280], ['mouse', 1920]]) {
    const ctx = await context(browser, kind === 'finger', width);
    const page = await ctx.newPage();
    for (const [path, ready] of PAGES.filter(([p]) => ['/', '/account/', '/calendar', '/auth/login'].includes(p))) {
      await page.setViewportSize({ width, height: HEIGHTS[0] });
      await page.goto(`${BASE}${path}`, { waitUntil: 'networkidle' });
      await page.waitForSelector(ready, { timeout: 8000 });
      let last = null;
      for (const h of HEIGHTS) {
        await page.setViewportSize({ width, height: h });
        await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
        const s = await page.evaluate(SCALE);
        count++;
        if (last) for (const k of Object.keys(s)) {
          const a = last[k], b = s[k];
          if (!Number.isFinite(a) || !Number.isFinite(b)) continue;
          if (b < a - .5) note(`a size shrinks as the window grows taller (${k})`, path, `${a.toFixed(1)} → ${b.toFixed(1)}px`, `${width}×${h}`, kind);
          if (a > 0 && Math.abs(b - a) / a > .08) note(`a size jumps between neighbouring heights (${k})`, path, `${a.toFixed(1)} → ${b.toFixed(1)}px`, `${width}×${h}`, kind);
        }
        last = s;
      }
    }
    await ctx.close();
  }
  // two windows of one measure (min(width, 1.6 × height)) have one scale; a window cut short is a smaller one
  if (APART) {
    const ctx = await context(browser, false, 1440);
    const page = await ctx.newPage();
    await page.goto(`${BASE}/account/`, { waitUntil: 'networkidle' });
    await page.waitForSelector('main form');
    const at = async (w, h) => { await page.setViewportSize({ width: w, height: h }); await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))); return page.evaluate(SCALE); };
    for (const [[w1, h1], [w2, h2]] of [[[1440, 900], [1920, 900]], [[1280, 800], [1600, 800]], [[390, 844], [390, 1200]]]) {
      const a = await at(w1, h1), b = await at(w2, h2);
      for (const k of ['root', 'unit', 'control']) if (Math.abs(a[k] - b[k]) > .5) note(`two windows of one measure differ (${k})`, '/account/', `${w1}×${h1} ${a[k].toFixed(1)} · ${w2}×${h2} ${b[k].toFixed(1)}px`, `${w1}×${h1}`, 'mouse');
    }
    const full = await at(1280, 900), short = await at(1280, 560);
    if (!(short.unit < full.unit - .5)) note('a window cut short is not smaller (unit)', '/account/', `1280×560 ${short.unit.toFixed(1)} · 1280×900 ${full.unit.toFixed(1)}px`, '1280×560', 'mouse');
    tall.push(full, short);
    await ctx.close();
  }
  await browser.close();
  const span = (ws) => { const out = []; for (const w of ws) { const l = out[out.length - 1]; if (l && w - l[1] <= 20) l[1] = w; else out.push([w, w]); } return out.map(([a, b]) => a === b ? `${a}` : `${a}–${b}`).join(', '); };
  console.log(`fluid: ${PAGES.length} pages × widths (${count} measures), violations: ${found.size}`);
  for (const [k, v] of found) console.log(`BAD  ${k}${v.detail ? ' · ' + v.detail : ''} · at ${span(v.widths)}`);
  fs.writeFileSync('out/fluid.json', JSON.stringify([...found].map(([k, v]) => ({ k, ...v })), null, 1));
  process.exit(found.size ? 1 : 0);
})().catch((e) => { console.log(`fluid: exception: ${e && e.stack || e}`); process.exit(2); });
