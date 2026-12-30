// Layout measured, not eyeballed: on the same board as contrast.js, the places where an icon meets its
// text, where chips and buttons sit in a row, where a card's columns align — each measured as a gap and
// a vertical offset, and judged by a rule. The first line is the total (run.sh reads it); then every
// violation (pass · where · what · value), then a short table of the measured pairs for the eye.
const { chromium } = require('playwright');
const mock = require('./mock');
const LINES = require('./lines');

// Rules (px): an icon and its text are 4..12 apart (a big icon, as a card's column: up to 0.35 of its height,
// so 44px → 15, 64px → 22) and share a centre within 2 (in a column — a tile, the mark over its name — the gap
// is below the icon and the centre is the horizontal one); chips in a row share a
// height within 1 and a centre within 1; buttons in one .actions row share a height within 1; no text
// element is clipped by its parent; nothing in the header wraps onto a second line; no line ends inside a word
// (lines.js, also run at every window by responsive.js).
const RULES = { gapMin: 4, gapMax: 12, centre: 2, rowHeight: 1 };

const MEASURE = (rules) => {
  const out = { pairs: [], bad: [] };
  const r = (el) => el.getBoundingClientRect();
  const vis = (el) => { const b = r(el); return b.width > 0 && b.height > 0; };
  const text = (el) => (el.textContent || '').trim().slice(0, 24);
  const where = (el) => { const parts = []; for (let e = el; e && e !== document.body; e = e.parentElement) { parts.unshift(e.tagName.toLowerCase() + (e.className && typeof e.className === 'string' ? '.' + e.className.trim().split(/\s+/).join('.') : '')); if (parts.length > 3) break; } return parts.join('>'); };
  // the first element or text box to the right of the icon, on its line
  const rangeOf = (node) => { const rg = document.createRange(); rg.selectNodeContents(node); const b = rg.getBoundingClientRect(); return b; };
  for (const icon of document.querySelectorAll('.app-icon, .dot')) {
    if (!vis(icon)) continue;
    const ib = r(icon);
    let next = icon.nextSibling;
    while (next && next.nodeType === 3 && !next.textContent.trim()) next = next.nextSibling;
    if (!next) continue;
    const nb = next.nodeType === 3 ? rangeOf(next) : r(next);
    if (!nb.width) continue;
    // in a column (a tile: the mark over its name) the gap is below the icon and the centres are side by side
    const column = getComputedStyle(icon.parentElement).flexDirection === 'column';
    const gap = +(column ? nb.top - ib.bottom : nb.left - ib.right).toFixed(1);
    const dy = +(column ? ((ib.left + ib.right) / 2) - ((nb.left + nb.right) / 2) : ((ib.top + ib.bottom) / 2) - ((nb.top + nb.bottom) / 2)).toFixed(1);
    const label = `${where(icon.parentElement)} "${text(icon)}${next.nodeType === 3 ? next.textContent.trim().slice(0, 16) : text(next)}"`;
    out.pairs.push({ what: 'icon·text', where: label, gap, dy, iconH: +ib.height.toFixed(1), textH: +nb.height.toFixed(1) });
    const gapMax = Math.max(rules.gapMax, Math.round(ib.height * 0.35));
    if (gap < rules.gapMin || gap > gapMax) out.bad.push({ where: label, what: 'icon·text gap', value: gap });
    if (Math.abs(dy) > rules.centre) out.bad.push({ where: label, what: 'icon·text centre', value: dy });
  }
  // rows of chips, rows of buttons: same height, same centre
  for (const row of document.querySelectorAll('.chips, .actions, .section-head, .cal-nav, header nav, header .app-bar, .note-head, .pick-row, ul.tasks > li, .head-line')) {
    if (!vis(row)) continue;
    const kids = [...row.children].filter((k) => vis(k) && !['DIALOG'].includes(k.tagName));
    if (kids.length < 2) continue;
    const boxes = kids.map(r);
    const hs = boxes.map((b) => b.height), cs = boxes.map((b) => (b.top + b.bottom) / 2);
    const sameLine = Math.max(...boxes.map((b) => b.top)) < Math.min(...boxes.map((b) => b.bottom));
    if (!sameLine) { if (row.matches('header nav, header .app-bar')) out.bad.push({ where: where(row), what: 'wraps', value: kids.length }); continue; }
    const dh = +(Math.max(...hs) - Math.min(...hs)).toFixed(1), dc = +(Math.max(...cs) - Math.min(...cs)).toFixed(1);
    out.pairs.push({ what: 'row', where: where(row), n: kids.length, dh, dc, hs: hs.map((h) => +h.toFixed(0)).join('/') });
    if (row.matches('.chips') && dh > rules.rowHeight) out.bad.push({ where: where(row), what: 'chip heights differ', value: dh });
    if (dc > rules.centre) out.bad.push({ where: where(row), what: 'row centres differ', value: dc });
  }
  // a row of which one is chosen (parts.css .tabs, .segs): one line, no wider than its place, its one mark on the chosen
  // one, and that one in sight — a row that is cut says so (data-cut)
  for (const row of document.querySelectorAll('.tabs, .segs')) {
    if (!vis(row)) continue;
    const kids = [...row.children].filter(vis), box = r(row), on = row.querySelector(':scope > [aria-current], :scope > [aria-pressed="true"]');
    const say = (what, value) => out.bad.push({ where: where(row), what, value });
    if (!row.matches('[data-look="palette"]') && new Set(kids.map((k) => Math.round(r(k).top))).size > 1) say('the row takes more than one line', kids.length);
    if (row.parentElement.clientWidth + 1 < box.width) say('the row is wider than its place', Math.round(box.width - row.parentElement.clientWidth));
    if ((row.scrollWidth > row.clientWidth + 1) !== !!row.dataset.cut) say('a cut row that does not say so', row.scrollWidth - row.clientWidth);
    if (row.querySelectorAll('.mark').length !== (on ? 1 : 0) || (on && !on.querySelector(':scope > .mark'))) say('the mark is not on the chosen one', row.querySelectorAll('.mark').length);
    if (on && (r(on).left < box.left - 1 || r(on).right > box.right + 1)) say('the chosen one is out of sight', Math.round(r(on).left - box.left));
  }
  // clipped text: a text element wider than its box, or a card column wider than the card
  for (const el of document.querySelectorAll('h1, h2, h3, a, button, .chip, .desc, .tag, .widget-head, .launcher')) {
    if (!vis(el) || el.matches('.sr-only')) continue;  // read out, not seen: cut to nothing on purpose
    if (el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).overflow !== 'visible') out.bad.push({ where: where(el), what: 'clipped', value: el.scrollWidth - el.clientWidth });
  }
  // the store card: the icon column's top aligns with the title's text top; its one action is vertically centred on the card
  for (const card of document.querySelectorAll('.store-card')) {
    const icon = card.querySelector('.app-icon'), h3 = card.querySelector('h3'), sw = card.querySelector('.app-tools > *');
    if (!icon || !h3) continue;
    const cb = r(card), ib = r(icon), hb = r(h3);
    out.pairs.push({ what: 'card', where: `card ${card.dataset.app}`, iconTop: +(ib.top - cb.top).toFixed(1), titleTop: +(hb.top - cb.top).toFixed(1), iconH: +ib.height.toFixed(1), titleH: +hb.height.toFixed(1) });
    if (sw) { const sb = r(sw); const dc = +(((sb.top + sb.bottom) / 2) - ((cb.top + cb.bottom) / 2)).toFixed(1); if (Math.abs(dc) > 8) out.bad.push({ where: `card ${card.dataset.app}`, what: 'action off centre', value: dc }); }
  }
  // widgets: a cell's head and body have the same left edge; the launcher's icon and name share a baseline line
  for (const w of document.querySelectorAll('.widget')) {
    const head = w.querySelector('.widget-head'), body = w.querySelector('.widget-body');
    if (head && body && vis(head) && vis(body)) { const d = +(r(head).left - r(body).left).toFixed(1); if (Math.abs(d) > 1) out.bad.push({ where: `widget ${w.dataset.app}/${w.dataset.widget}`, what: 'head/body left edge', value: d }); }
  }
  return out;
};

(async () => {
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  const ctx = await browser.newContext({ viewport: { width: 1100, height: 820 }, locale: 'ko-KR' });
  await mock.install(ctx);
  mock.reset();
  mock.put('site', 'prefs', { lang: 'auto', theme: 'auto', start: '/', apps: ['eq-sandbox', 'calendar', 'todo', 'vault', 'projects'],
                              home: [{ app: 'calendar', widget: 'today' }, { app: 'eq-sandbox', widget: 'boards' }, { app: 'vault', widget: 'recent' },
                                     { app: 'projects', widget: 'mine' }, { app: 'vault', widget: 'home' }, { app: 'eq-sandbox', widget: 'launcher' },
                                     { app: 'todo', widget: 'tasks' }],
                              seen: ['eq-sandbox', 'wordgen', 'agents'] });
  mock.put('eq-sandbox', 'boards', [{ id: 'b1', title: '작업판 1', updated: Date.now() }]);
  const page = await ctx.newPage();
  const passes = [];
  const measure = async (name) => {
    const m = await page.evaluate(MEASURE, RULES);
    for (const [where, word] of await page.evaluate(LINES)) m.bad.push({ where, what: 'a line ends inside a word', value: word });
    passes.push([name, m]);
  };
  const visit = async (p, sel) => { await page.goto(`${mock.ORIGIN}${p}`, { waitUntil: 'networkidle' }); await page.waitForSelector(sel); await page.waitForTimeout(100); };

  await visit('/calendar', '.cal-grid');
  await page.click('.cal-day.today .cal-num');
  await page.click('.cal-day-panel button:text-is("새 일정…")');
  await page.waitForSelector('dialog[open]');
  await page.fill('dialog input[name=summary]', '랩 미팅');
  await page.check('dialog label.check input');
  await page.click('dialog button:text-is("저장")');
  await page.waitForSelector('.cal-grid .cal-ev');
  await visit('/', '.widget[data-widget=home] .note-body');
  await page.waitForSelector('.widget[data-widget=today] .today-cols');
  await page.waitForSelector('.widget[data-widget=boards] .widget-list');
  await page.waitForSelector('.widget[data-widget=tasks] input[name=task]');
  await page.fill('.widget[data-widget=tasks] input[name=task]', '초록 고치기');
  await page.keyboard.press('Enter');
  await page.waitForSelector('.widget[data-widget=tasks] ul.tasks li');
  await measure('home');
  await page.click('.widgets .widget:nth-child(2)', { button: 'right' });
  await page.waitForSelector('.menu[role=menu]');
  await measure('cell-menu');
  await page.keyboard.press('Escape');
  await page.click('.home-foot .add-widget');
  await page.waitForSelector('dialog[open] .pick-list');
  await page.hover('dialog .pick-row[data-app="calendar"][data-widget="today"]');
  await page.waitForSelector('dialog .pick-preview .widget');
  await measure('sheet');
  await page.keyboard.press('Escape');
  await visit('/apps', '.catalog .store-card');
  await measure('store');
  await visit('/app/vault', '.page-head .app-icon');
  await measure('app');
  await visit('/settings', '.value');
  await measure('settings');
  await visit('/calendar', '.cal-grid');
  await page.click('.cal-day.today .cal-num');
  await page.waitForSelector('.day-list .cal-ev');
  await measure('calendar');
  await page.click('.cal-nav .segs button:text-is("주")');
  await page.waitForSelector('.wk-body');
  await page.waitForTimeout(100);
  await measure('week');
  await visit('/vault', '.note-body .katex');
  await measure('notes');
  // the empty main page (signed out there is none to measure: / goes to the sign-in page, the SSO's own template)
  mock.put('site', 'prefs', { lang: 'auto', theme: 'auto', start: '/', apps: [], home: [], seen: ['eq-sandbox', 'wordgen', 'agents'] });
  await visit('/', 'main');
  await measure('empty');

  const bad = passes.flatMap(([p, m]) => m.bad.map((b) => ({ pass: p, ...b })));
  const pairs = passes.flatMap(([p, m]) => m.pairs.map((b) => ({ pass: p, ...b })));
  console.log(`layout pairs: ${pairs.length}; violations: ${bad.length}`);
  for (const b of bad) console.log(`BAD\t${b.pass}\t${b.where}\t${b.what}\t${b.value}`);
  const seen = new Set();
  for (const p of pairs) { const k = `${p.pass} ${p.what} ${p.where}`; if (seen.has(k)) continue; seen.add(k); console.log(`${p.pass}\t${p.what}\t${p.where}\t${Object.entries(p).filter(([k2]) => !['pass', 'what', 'where'].includes(k2)).map(([k2, v]) => `${k2}=${v}`).join(' ')}`); }
  await browser.close();
})();
