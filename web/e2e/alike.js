// One thing looks and is called one way, whichever app draws it (docs/frame.md §1.7 R22–R34). edges.js holds the pages to one
// place and rhythm.js the parts of a page to one scale; both passed while a page's own pages were tabs in one app and a tray in
// the next, a list's count stood in brackets here and as a small number there, and one deed had two names (site-frame U41,
// 2026-12-30). This one opens every page and holds what is on it to one form of each:
//   L1  the head of a page: its name, its pages (.tabs), the ways of looking at it (.segs), what it says of itself (.meta) — in
//       that order, in the head; one size and one place of the name; the name is what the tab that is open is called;
//   L2  a page one gets to from a list says the way back to it, first in what it says of itself (.back-to);
//   L3  how many there are is a small number after the name (.badge), not a part of it;
//   L4  what makes a new one stands at the end of its list's head (.head-tools), a button;
//   L5  a card's first and last things stand at its padding: no margin of theirs on top of it;
//   L6  what unfolds has the one mark before it; what leaves the site has the one mark after it;
//   L7  a time is written one way (12. 3. 03:10), whatever wrote it;
//   L8  what cannot be taken back is asked about first: on a page it is a quiet red, the filled red is the asking dialog's;
//   L9  a row's tools stand at the row's end, and those of a head at its end on every line they take;
//   L10 a word beside another (.small, .meta, .tag, .badge, .empty) is of one size, and a heading of one size by its level;
//   L11 a sentence ends as one; a value there is none of is one dash;
//   L12 a box to tick stands at the middle of its words' first line, or of all of them;
//   L13 what stands beside another thing lies beside it: a row of a table is as wide as the table, no part of a line lies over
//       the next, and no word stands one letter under another (R33: a class of one part took a row of a table for its own);
//   L14 a box to tick takes a press beside it (R34; web/frame/reach.ts): over it, under it and before it, 11px from its middle for a
//       mouse and 19px for a finger, there is no other control.
// The words themselves are held by tests/portal/test_words.py. First line of the output: "alike: N pages × 2, violations: M".
const { chromium } = require('playwright');
const { PAGES, BASE, context } = require('./pages');

// what the list of pages opens in one of its states only
const MORE = [['/agents/runs/run:b1', 'ul.branches'], ['/agents/presets/daily', '.flow-editor'], ['/agents/presets/new', '.flow-editor'],
              ['/sandbox/units/lean-438', 'main h1'], ['/calendar?v=list', 'main']];

const LOOK = () => {
  const main = document.querySelector('main'), bad = [], css = (e) => getComputedStyle(e), box = (e) => e.getBoundingClientRect(), px = (v) => Number.parseFloat(v) || 0;
  const seen = (e) => e.getClientRects().length > 0 && css(e).visibility !== 'hidden' && !e.closest('.menu, .peek, .toast, dialog, .sr-only');
  const words = (e) => (e.textContent || '').trim().replace(/\s+/g, ' ');
  const said = (e) => `${e.tagName.toLowerCase()}${typeof e.className === 'string' && e.className.trim() ? '.' + e.className.trim().split(/\s+/).slice(0, 2).join('.') : ''} "${words(e).slice(0, 26)}"`;
  const all = (sel) => [...main.querySelectorAll(sel)].filter(seen);
  const paper = '.note-body, .post, .blog-post, .doc-ground, .cells-wrap, .mail-body, .look-preview, .chat-turn, .flow-canvas, .kg-stage, .wg-card, iframe';
  const beside = '.beside-side, .mail-list';  // a list that stands beside what was opened from it is itself the way back
  const say = (rule, what) => bad.push([rule, what]);

  // L1 L2 the head
  const head = main.querySelector('.page-head'), alone = main.querySelector('.narrow, .empty-home') || !main.querySelector('h1:not(.sr-only)');
  let name = null;
  if (!alone) {
    const h1 = all('h1').filter((x) => !x.closest(paper))[0];
    for (const x of h1?.querySelectorAll('a, button:not(.help > *)') ?? []) if (seen(x) && css(x).fontSize !== css(h1).fontSize && !x.closest('.help')) say('L1', `the name is drawn as ${css(x).fontSize} in a heading of ${css(h1).fontSize}: ${said(x)}`);
    if (h1) name = { size: css(h1).fontSize, top: Math.round(box(h1).top + scrollY), left: Math.round(box(h1).left), words: words(h1) };
    if (!head) say('L1', `no page head: ${said(h1 ?? main)}`);
    else {
      const order = ['head-line', 'tabs', 'segs', 'meta'], at = [...head.children].filter(seen).map((x) => order.findIndex((c) => x.classList.contains(c)));
      if (at.some((x, i) => x < 0 || (i && x < at[i - 1]))) say('L1', `the head is not name, pages, views, words: ${[...head.children].filter(seen).map((x) => x.className || x.tagName).join(', ')}`);
      for (let n = head.nextElementSibling; n && !seen(n); n = n.nextElementSibling); // eslint-disable-line no-empty
      const next = [...main.children].filter(seen)[[...main.children].filter(seen).indexOf(head) + 1];
      if (next && next.matches('.meta, .tabs, .segs')) say('L1', `${said(next)} stands under the head, not in it`);
      const rows = [...head.querySelectorAll(':scope > :is(.tabs, .segs)')].filter(seen), norm = (x) => x.replace(/\/$/, '');
      for (const row of rows) if (!row.querySelector('[aria-current]')) say('L1', `none of the pages is marked: ${said(row)}`);
      const tabs = rows.find((r) => r.matches('.tabs')), segs = rows.find((r) => r.matches('.segs')), last = rows.at(-1)?.querySelector('[aria-current]');
      const label = (a) => { const c = a.cloneNode(true); for (const x of c.querySelectorAll('.badge, .mark')) x.remove(); return words(c); };
      const own = last && norm(new URL(last.href).pathname) === norm(location.pathname), h = head.querySelector('h1').cloneNode(true);
      for (const x of h.querySelectorAll('.help, .tag')) x.remove();
      if (segs && !tabs && [...segs.children].some((a) => a.href && new URL(a.href).pathname !== location.pathname) && last && label(last) === words(h)) say('L1', `pages drawn as views: ${said(segs)}`);
      if (own && last && label(last) !== words(h) && !('own' in head.dataset)) say('L1', `the page is called "${words(h)}", its tab "${label(last)}"`);
      if (last && !own && !all('.back-to').length && !all(beside).length) say('L2', `no way back to "${label(last)}" from "${words(h)}"`);
      const up = head.querySelector('.back-to');
      if (up && !up.matches('.meta > .back-to:first-child')) say('L2', `the way back does not stand first: ${said(up)}`);
    }
  }

  // L3 counts, L4 what makes a new one
  for (const e of all('h2, h3, .tabs > a, .segs > *')) if (!e.closest(paper) && /\(\d[\d,]*\)|\s\d[\d,]*(개|건|장|명|통)?$/.test([...e.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join(' ').trim())) say('L3', said(e));
  for (const e of all('a, button')) {
    if (e.closest(`${paper}, .beside-side, .todo, nav, .segs, .flow-panel, .folder-head, form`) || !/^(새 |\+ )/.test(words(e)) || /로$/.test(words(e)) || words(e).length > 14 || e.closest('h1, h2, h3, td, li, .item-head')) continue;
    if (!e.closest('.head-tools') || !e.matches('button.secondary, a.button.secondary, button:not([class])')) say('L4', said(e));
  }

  // L5 a card's edges
  for (const c of all('.card.section, .card:not(.section, .widget, .room, .wg-card), section.card')) {
    if (c.closest(paper) || c.matches('.widget, .unit, .look-sample')) continue;
    const kids = [...c.children].filter((x) => seen(x) && css(x).position !== 'absolute');
    if (!kids.length) continue;
    const lead = (x) => (css(x).display === 'inline' ? Math.max(0, (px(css(x).lineHeight) - box(x).height) / 2) : 0);  // words stand in their line
    const b = box(c), s = css(c), top = Math.min(...kids.map((x) => box(x).top - lead(x))) - b.top - px(s.borderTopWidth) - px(s.paddingTop), low = b.bottom - px(s.borderBottomWidth) - px(s.paddingBottom) - Math.max(...kids.map((x) => box(x).bottom + lead(x)));
    if (top > 1.5) say('L5', `${said(c)}: ${Math.round(top)}px over its first line`);
    if (low > 1.5 && !/grid|flex/.test(css(c.parentElement).display)) say('L5', `${said(c)}: ${Math.round(low)}px under its last`);
  }

  // what is chosen from stands off what it sifts
  for (const s of all('.segs')) {
    const next = s.closest(paper) || s.nextElementSibling?.matches('p, label') ? null : s.nextElementSibling, off = next && seen(next) ? box(next).top - box(s).bottom : 99;
    if (off > -1 && off < 8) say('L5', `${said(next)} touches the choices over it: ${Math.round(off)}px`);
  }
  for (const e of all('.items-group .badge, .fold-title .badge')) { const t = e.previousSibling, g = document.createRange(); if (!t) continue; g.selectNode(t); if (box(e).left - g.getBoundingClientRect().right < 2) say('L3', `a number runs into its name: ${said(e.parentElement)}`); }

  for (const e of all('.item')) if (!e.closest(paper) && !e.previousElementSibling?.matches('.item') && px(css(e).borderTopWidth)) say('L5', `a line over the first of a list: ${said(e)}`);

  // L6 marks
  for (const s of all('details > summary')) if (!s.closest(`${paper}, .help`) && css(s).listStyleType !== 'none' ) say('L6', `another mark before ${said(s)}`);
  for (const a of all('a[target=_blank]')) if (!a.closest(paper) && words(a) && !/↗/.test(getComputedStyle(a, '::after').content)) say('L6', `no mark after ${said(a)}`);
  for (const a of all('a, button')) if (/↗/.test(words(a))) say('L6', `the mark is written in the words: ${said(a)}`);

  // L7 L11 the words
  const text = document.createTreeWalker(main, NodeFilter.SHOW_TEXT);
  for (let n = text.nextNode(); n; n = text.nextNode()) {
    const e = n.parentElement, w = n.textContent.trim();
    if (!w || !e || !seen(e) || e.closest(`${paper}, .mail-rows, pre, textarea, option, svg, .katex, script, style`)) continue;
    if (/(오전|오후) ?\d|\d{4}-\d\d-\d\d \d\d:|\d\d:\d\d (AM|PM)/.test(w) || (/^\d{4}-\d\d-\d\d/.test(w) && !e.closest('code, h2, a')) || /\b0\d\. ?\d\d?\./.test(w)) say('L7', `${said(e)}: ${w.slice(0, 40)}`);
    if (/^[—–]$/.test(w)) say('L11', `another dash: ${said(e.parentElement)}`);
  }
  for (const e of all('.empty')) if (!/[.…?]$/.test(words(e))) say('L11', `no end: ${said(e)}`);

  // L8 the filled red
  for (const b of all('button.danger, a.button.danger')) say('L8', said(b));

  // L9 a row's tools
  for (const td of all('.table-wrap tbody td')) {
    if (td.closest(paper) || innerWidth <= 560) continue;
    const tools = [...td.children].filter(seen);
    if (tools.length && tools.every((x) => x.matches('button, form.inline')) && td === td.parentElement.lastElementChild && !td.matches('.actions')) say('L9', said(td));
  }

  for (const x of all('.item-head > button.more:last-child')) if (!x.closest(paper) && box(x.parentElement).right - box(x).right > 12) say('L9', `not at the end of its row: ${said(x.parentElement)}`);

  for (const x of all('.head-tools, .folder-tools')) {
    if (x.closest(paper)) continue;
    const lines = new Map(), end = box(x.parentElement).right - Number.parseFloat(css(x.parentElement).paddingRight);
    for (const c of [...x.children].filter(seen)) { const b = box(c), at = [...lines.keys()].find((y) => Math.abs(y - (b.top + b.bottom) / 2) < 12) ?? (b.top + b.bottom) / 2; lines.set(at, Math.max(lines.get(at) ?? 0, b.right)); }
    for (const right of lines.values()) if (end - right > 12) { say('L9', `a line of tools ends ${Math.round(end - right)}px before its head does: ${said(x)}`); break; }
  }

  // L12 a box to tick beside its words
  for (const x of all('input:is([type=checkbox], [type=radio])')) {
    const of = x.closest('label') ?? x.parentElement, w = document.createTreeWalker(of, NodeFilter.SHOW_TEXT);
    if (x.closest(paper) || x.matches('.switch > *')) continue;
    const says = []; for (let n = w.nextNode(); n; n = w.nextNode()) if (n.textContent.trim() && x.compareDocumentPosition(n) & 4 && !n.parentElement.closest('button, svg, .tag, .small') && seen(n.parentElement)) says.push(n);
    if (!says.length) continue;
    const r = document.createRange(); r.selectNodeContents(says[0]); const first = r.getClientRects()[0], whole = r.getBoundingClientRect(), b = box(x), mid = (b.top + b.bottom) / 2;
    if (first && Math.abs(first.left - b.right) < 60 && Math.min(...[first, whole, box(of)].map((y) => Math.abs(mid - (y.top + y.bottom) / 2))) > 1.6) say('L12', `${said(of)}: ${Math.round((mid - (first.top + first.bottom) / 2) * 10) / 10}px off`);
  }

  // L13 rows, and what is in them
  for (const tr of all('table tr')) if (!tr.closest(paper) && Math.abs(box(tr).width - box(tr.closest('table')).width) > 2) say('L13', `a row of ${Math.round(box(tr).width)}px in a table of ${Math.round(box(tr.closest('table')).width)}px: ${said(tr)}`);
  for (const line of all('*')) {
    if (!/flex/.test(css(line).display) || line.closest(`${paper}, svg, .widget`)) continue;
    const kids = [...line.children].filter((x) => seen(x) && /static|relative/.test(css(x).position)).map((x) => [x, box(x)]);
    for (let i = 1; i < kids.length; i++) {
      const [x, a] = kids[i - 1], [y, b] = kids[i];
      if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1.5 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1.5) say('L13', `${said(y)} lies over ${said(x)}`);
    }
  }
  const letters = document.createTreeWalker(main, NodeFilter.SHOW_TEXT);
  for (let n = letters.nextNode(); n; n = letters.nextNode()) {
    const e = n.parentElement, w = n.textContent.replace(/\s+/g, '');
    if (w.length < 3 || !e || !seen(e) || e.closest(`${paper}, svg, .katex`)) continue;
    const r = document.createRange(), low = box(e).bottom - 1; r.selectNodeContents(n);  // of a title cut at its first line, that line
    if (new Set([...r.getClientRects()].filter((x) => x.width > .5 && x.top < low).map((x) => Math.round(x.top))).size >= w.length) say('L13', `letters one under another: ${said(e)}`);
  }

  // L14 a press beside a box
  const off = matchMedia('(pointer: coarse)').matches ? 19 : 11, control = 'a, button, input, select, textarea, label, summary';
  for (const x of all('input:is([type=checkbox], [type=radio]):not(:disabled)')) {
    if (x.closest(`${paper}, .many-one`)) continue;  // of a line to pick, any place on it is the box's
    x.scrollIntoView({ block: 'center' });
    const r = box(x), cx = (r.left + r.right) / 2, cy = (r.top + r.bottom) / 2, top = document.elementFromPoint(cx, cy);
    if (top !== x && !top?.contains(x)) continue;  // a sheet lies over it
    for (const [side, dx, dy] of [['over', 0, -off], ['under', 0, off], ['before', -off, 0]]) {
      const at = document.elementFromPoint(cx + dx, cy + dy), c = at?.closest(control);
      if (at && c && c !== x && !(c.matches('label') && c.contains(x))) { say('L14', `${side} the box of ${said(x.closest('label, tr, li') ?? x.parentElement)}: ${said(c)}`); break; }
    }
  }
  scrollTo(0, 0);

  // L10 one size each
  const sizes = {};
  for (const [k, sel] of [['small', '.small:not(.tag), .meta, .fold-aside, .fold-hint, .help > p'], ['empty', '.empty'], ['tag', '.tag'], ['badge', '.badge'], ['h2', 'h2'], ['h3', 'h3'], ['field', 'input:not([type=checkbox], [type=radio], [type=range], [type=color]), select']])
    for (const e of all(sel)) if (!e.closest(`${paper}, .widget, .pick-group, .store, .wordgen, code, h1, .note-title, .font-group-title`) && !(k !== 'field' && e.matches('input, select, button, textarea'))) (sizes[k] ??= {})[css(e).fontSize] ??= said(e);
  return { bad, name, sizes };
};

(async () => {
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  const pages = [...PAGES, ...(process.env.ONLY ? [] : MORE)], got = [], breaches = [];
  for (const finger of [false, true]) {
    const ctx = await context(browser, finger, finger ? 390 : 1280), jobs = [...pages];
    await Promise.all([0, 1, 2].map(async () => {
      const page = await ctx.newPage();
      page.setDefaultTimeout(15000);
      for (let job = jobs.shift(); job; job = jobs.shift()) {
        const [path, sel] = job;
        try { await page.goto(BASE + path); await page.waitForSelector(sel); await page.waitForTimeout(250); } catch { breaches.push(['L0', path, finger, 'the page did not open']); continue; }
        got.push({ path, finger, ...(await page.evaluate(LOOK)) });
      }
    }));
    await ctx.close();
  }
  const most = (xs) => { const n = new Map(); for (const x of xs) n.set(x, (n.get(x) ?? 0) + 1); return [...n].sort((a, b) => b[1] - a[1])[0]?.[0]; };
  for (const finger of [false, true]) {
    const here = got.filter((x) => x.finger === finger), names = here.map((x) => x.name).filter(Boolean);
    const one = { size: most(names.map((x) => x.size)), top: most(names.map((x) => x.top)), left: most(names.map((x) => x.left)) };
    const size = Object.fromEntries(['small', 'empty', 'tag', 'badge', 'h2', 'h3', 'field'].map((k) => [k, most(here.flatMap((x) => Object.keys(x.sizes[k] ?? {})))]));
    for (const x of here) {
      for (const [rule, what] of x.bad) breaches.push([rule, x.path, finger, what]);
      if (x.name) for (const k of ['size', 'top', 'left']) if (typeof x.name[k] === 'number' ? Math.abs(x.name[k] - one[k]) > 1.5 : x.name[k] !== one[k]) breaches.push(['L1', x.path, finger, `the name's ${k} is ${x.name[k]}, elsewhere ${one[k]}: "${x.name.words}"`]);
      for (const [k, by] of Object.entries(x.sizes)) for (const [s, what] of Object.entries(by)) if (Math.abs(Number.parseFloat(s) - Number.parseFloat(size[k])) > .15) breaches.push(['L10', x.path, finger, `${k} of ${s}, elsewhere ${size[k]}: ${what}`]);
    }
  }
  const once = new Map();
  for (const [rule, path, finger, what] of breaches) { const k = `${rule} · ${path} · ${what}`; once.set(k, [...(once.get(k) ?? []), finger ? 'phone' : 'desk']); }
  const by = new Map(); for (const k of once.keys()) { const r = k.split(' · ')[0]; by.set(r, (by.get(r) ?? 0) + 1); }
  console.log(`alike: ${pages.length} pages × 2, violations: ${once.size}${once.size ? ` (${[...by].sort((a, b) => Number(a[0].slice(1)) - Number(b[0].slice(1))).map(([r, n]) => `${r} ${n}`).join(', ')})` : ''}`);
  for (const [k, at] of [...once].sort((a, b) => Number(a[0].slice(1).split(' ')[0]) - Number(b[0].slice(1).split(' ')[0]))) console.log(`BAD  ${k} · ${at.join(', ')}`);
  await browser.close();
})();
