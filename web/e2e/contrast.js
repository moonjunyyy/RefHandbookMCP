// Legibility measured, not eyeballed: WCAG contrast of every visible text element against the
// background actually behind it (first non-transparent ancestor), on a board of the pages app — the
// main page (widgets of the calendar, the notes, the projects and eq-sandbox), the name menu open,
// editing, the widget dialog, the store, an app's page, the settings, the calendar with a day open, its week,
// and the event dialog, the notes read and edited, the board and a share's copy. The first line is the total (run.sh reads it);
// then the worst offenders.
// touched: SCHEME light dark
const { chromium } = require('playwright');
const mock = require('./mock');
const boardMock = mock.of('board');

const MEASURE = (scope) => {
  const parse = (c) => { const x = /color\(srgb ([\d.e-]+) ([\d.e-]+) ([\d.e-]+)(?: \/ ([\d.]+))?\)/.exec(c); if (x) return [x[1] * 255, x[2] * 255, x[3] * 255, x[4] === undefined ? 1 : +x[4]];  // color-mix()
    const m = /rgba?\(([\d.]+), ([\d.]+), ([\d.]+)(?:, ([\d.]+))?\)/.exec(c); return m ? [+m[1], +m[2], +m[3], m[4] === undefined ? 1 : +m[4]] : null; };
  const lum = ([r, g, b]) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const blend = (top, under) => top[3] >= 1 ? top : [0, 1, 2].map((i) => Math.round(top[i] * top[3] + under[i] * (1 - top[3]))).concat([1]);
  // an SVG text's backdrop is the shape its group paints before it (a flow block's rect), not a CSS background
  const shapeUnder = (el) => {
    if (!(el instanceof SVGElement)) return null;
    for (let s = el.previousElementSibling; s; s = s.previousElementSibling) {
      const c = s.tagName === 'rect' ? parse(getComputedStyle(s).fill) : null;
      if (c && c[3] > 0) return c;
    }
    return null;
  };
  const bgOf = (el) => {
    let acc = shapeUnder(el);
    if (acc && acc[3] >= 1) return acc;
    for (let e = el.tagName === 'text' ? el.closest('svg') : el; e; e = e.parentElement) {  // an SVG's own parts have no CSS background
      const c = parse(getComputedStyle(e).backgroundColor);
      if (c && c[3] > 0) { acc = acc ? blend(acc, c) : c; if (acc[3] >= 1) return acc; }
    }
    return acc ? blend(acc, [255, 255, 255, 1]) : [255, 255, 255, 1];
  };
  const root = document.querySelector(scope);
  const out = [];
  for (const el of root.querySelectorAll('*')) {
    if (el.tagName === 'INPUT' && ['checkbox', 'radio', 'range'].includes(el.type)) continue;  // no text of its own
    if (!['BUTTON', 'SPAN', 'P', 'SUMMARY', 'H1', 'H2', 'H3', 'LABEL', 'A', 'LI', 'TD', 'TH', 'KBD', 'SMALL', 'B', 'STRONG', 'EM', 'text', 'INPUT', 'OUTPUT', 'OPTION', 'SELECT', 'TEXTAREA', 'CODE', 'DIV', 'TIME', 'DT', 'DD'].includes(el.tagName)) continue;  // a DIV counts when it has text of its own (the grid heads)
    const text = (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' ? el.value || el.placeholder : el.tagName === 'SELECT' ? el.value : el.textContent || '').trim();
    if (!text) continue;
    const own = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
    if (!own && !['INPUT', 'SELECT', 'TEXTAREA'].includes(el.tagName)) continue;
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || +cs.opacity === 0) continue;
    const fg0 = parse(el.tagName === 'text' ? cs.fill : cs.color); if (!fg0) continue;
    const bg = bgOf(el);
    const fg = blend(fg0, bg);
    const l1 = lum(fg), l2 = lum(bg);
    const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
    const key = `${el.tagName}.${el.className && el.className.baseVal !== undefined ? el.className.baseVal : el.className}`;
    const where = r.bottom > innerHeight - 10 || r.top < 0 ? 'off' : 'on';
    out.push({ key, text: text.slice(0, 18), ratio: +ratio.toFixed(2), fg: fg.slice(0, 3).join(','), bg: bg.slice(0, 3).join(','), size: cs.fontSize, where, op: cs.opacity, disabled: !!el.disabled || !!el.closest('[aria-disabled="true"]') });
  }
  return out;
};

(async () => {
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  const ctx = await browser.newContext({ viewport: { width: 1100, height: 820 }, locale: 'ko-KR', colorScheme: process.env.SCHEME || 'light' });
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
  const measure = async (name, scope = 'body') => passes.push([name, await page.evaluate(MEASURE, scope)]);
  const menuAt = async (sel) => { await page.click(sel, { button: 'right' }); await page.waitForSelector('.menu[role=menu]'); };
  const visit = async (p, sel) => { await page.goto(`${mock.ORIGIN}${p}`, { waitUntil: 'networkidle' }); await page.waitForSelector(sel); await page.waitForTimeout(100); };

  // the main page, with every kind of widget; the name menu; editing; the widget dialog
  await visit('/calendar', '.cal-grid');  // an event for today, so the calendar's widget has a row
  await page.click('.cal-day.today');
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
  await page.hover('.widget[data-widget=tasks] ul.tasks li');
  await measure('home');
  // a place's settings: the dialog a widget's declared parameters make
  await page.hover('.widget[data-widget=today]');
  await page.click('.widget[data-widget=today] .widget-tools button.more');
  await page.waitForSelector('.menu[role=menu]');
  await page.click('.menu[role=menu] .menu-item:has(strong:text-is("설정…"))');
  await page.waitForSelector('dialog[open] select[name=calendar]');
  await measure('widget-settings', 'dialog');
  await page.keyboard.press('Escape');
  // the bar's editor, some of the apps under its line, one of those pointed at
  await page.hover('header details.nav-more > summary');
  await page.click('header details.nav-more button:text-is("앱 바 편집…")');
  await page.press('dialog[open] .bar-edit-line .grip', 'Home');
  await page.press('dialog[open] .bar-edit-line .grip', 'ArrowDown');
  await page.hover('dialog[open] .bar-edit > li:last-child');
  await page.waitForTimeout(300);
  await measure('bar-edit', 'dialog');
  await page.press('dialog[open] .bar-edit-line .grip', 'End');
  await page.keyboard.press('Escape');
  await page.waitForTimeout(100);
  await menuAt('.widget[data-widget=tasks] ul.tasks li');
  await measure('task-menu', '.menu[role=menu]');
  await page.keyboard.press('Escape');
  await page.click('header details.me summary');
  await page.waitForTimeout(100);
  await measure('menu', 'header details.me');
  await page.click('header details.me summary');
  await page.hover('.widgets .widget:nth-child(2)');
  await page.waitForTimeout(100);
  await measure('hovered', 'main');
  await menuAt('.widgets .widget:nth-child(2)');
  await measure('cell-menu', '.menu[role=menu]');
  await page.keyboard.press('Escape');
  await page.click('.home-foot .add-widget');
  await page.waitForSelector('dialog[open] .pick-list');
  await page.hover('dialog .pick-row[data-app="eq-sandbox"][data-widget="boards"]');
  await page.waitForSelector('dialog .pick-preview .widget-list');
  await measure('dialog', 'dialog');
  await page.keyboard.press('Escape');
  await page.keyboard.press('?');
  await page.waitForSelector('dialog[open] ul.keys');
  await measure('keys', 'dialog');
  await page.keyboard.press('Escape');

  // the store and an app's page (one new app, so the "new" tag shows)
  await visit('/apps', '.catalog .store-card');
  await measure('store');
  await visit('/app/vault', '.page-head .app-icon');
  await measure('app');
  await visit('/settings', '.value');
  await measure('settings');

  // the calendar: the grid with a day open, and the event dialog
  await visit('/calendar', '.cal-grid');
  await page.click('.cal-day.today .cal-num');  // the number: the cell's middle may be the event itself
  await page.waitForSelector('.day-list .cal-ev');
  await page.hover('.day-list .day-row');
  await measure('calendar');
  await menuAt('.day-list .cal-ev');
  await measure('event-menu', '.menu[role=menu]');
  await page.keyboard.press('Escape');
  await menuAt('.cal-sources .chip:has-text("내 캘린더")');
  await measure('cal-menu', '.menu[role=menu]');
  await page.keyboard.press('Escape');
  await page.click('.cal-sources-row button.more');
  await page.waitForSelector('.menu[role=menu]');
  await page.click('.menu[role=menu] .menu-item:has(strong:text-is("기기 연결…"))');
  await page.waitForSelector('dialog[open] form.devices-add');
  await page.fill('dialog input[name=device]', '폰');
  await page.keyboard.press('Enter');
  await page.waitForSelector('dialog .device-made input');
  await measure('devices', 'dialog');
  await page.keyboard.press('Escape');
  await page.click('.cal-nav .segs button:text-is("주")');
  await page.waitForSelector('.wk-body');
  await page.waitForTimeout(100);
  await measure('week');
  await page.click('.wk-col:not(:has(.wk-ev)) >> nth=0', { position: { x: 20, y: 44 * 9 + 6 } });
  await page.waitForSelector('.peek input[name=summary]');
  await measure('quick', '.peek');
  await page.keyboard.press('Escape');
  await page.keyboard.press('d');
  await page.waitForFunction(() => document.querySelectorAll('.wk-col').length === 1);
  await measure('day');
  await page.keyboard.press('a');
  await page.waitForSelector('.cal-list .cal-list-day');
  await measure('list');
  await page.keyboard.press('y');
  await page.waitForSelector('.cal-year .month');
  await measure('year');
  await page.click('.cal-nav .segs button:text-is("월")');
  await page.waitForSelector('.day-list .cal-ev');
  await page.click('.day-list .cal-ev');
  await page.waitForSelector('.peek');
  await measure('peek', '.peek');
  await page.click('.peek button:text-is("편집…")');
  await page.waitForSelector('dialog[open]');
  await measure('event', 'dialog');
  await page.keyboard.press('Escape');

  // a day: what is over, what goes over the day's line, what waits
  const now = new Date(), midnight = new Date(now); midnight.setHours(0, 0, 0, 0);
  const at = (ms) => new Date(ms).toISOString().replace(/\.\d{3}Z$/, 'Z');
  mock.of('calendar').addEvent({ summary: '지난 회의', start: at(midnight), end: at((+midnight + +now) / 2), location: '3층' });
  mock.of('calendar').addEvent({ summary: '긴 회의', start: at(+now - 60000), end: at(+midnight + 86400000) });
  mock.addCard({ id: 'refhandbook', title: 'MCP', description: '', about: '', tags: [], code: '', icon: '📘', href: '/handbook', optional: true, links: [], widgets: [] });
  mock.of('refhandbook').approvals().asks = [{ id: 1, text: '어느 쪽으로 할까요?', asked: 1765000000 }, { id: 2, text: '이름은 무엇으로 할까요?', asked: 1765000000 }];
  mock.put('site', 'prefs', { ...mock.get('site', 'prefs'), apps: ['today', 'calendar', 'todo', 'vault', 'projects', 'refhandbook'] });
  mock.put('today', 'calendar.week.limit', 1);
  await visit('/today', '.hour-ev');
  await page.setViewportSize({ width: 1100, height: 2600 });
  await measure('today');
  await page.setViewportSize({ width: 1100, height: 820 });

  // the to-dos as bars, one row under the pointer with its particulars
  mock.of('calendar').addTask({ text: '늦게 끝낸 것', due: '2026-01-02', done: true, done_at: +now / 1000, updated: +now / 1000 });
  mock.of('calendar').addTask({ text: '오늘까지인 것', due: mock.today() });
  await visit('/todo?v=all&as=plan', '.span-row');
  await page.hover('.span-row:has(.bad) .span-track');
  await measure('plan', 'main');
  await page.hover('.span-row:not(:has(.bad)) .span-track');
  await measure('plan-row', 'main');

  // the notes: read, with a search's hits; edited
  await visit('/vault', '.note-body .katex');
  await measure('notes');
  await page.fill('.vault-side input[type=search]', 'bracket');
  await page.waitForSelector('.tree.hits');
  await measure('hits', '.vault-side');
  await page.click('.note-head label.switch input');
  await page.waitForSelector('textarea.editor');
  await measure('editor', 'main');
  await page.click('.page-head .head-tools button.more');
  await page.waitForSelector('.menu[role=menu]');
  await measure('vault-menu', '.menu[role=menu]');
  await page.keyboard.press('Escape');
  // a vault that is not ready: the status card; the add dialog
  await page.click('.page-head .head-tools button.more');
  await page.waitForSelector('.menu[role=menu]');
  await page.click('.menu[role=menu] .menu-item:has(strong:text-is("볼트 추가…"))');
  await page.waitForSelector('dialog[open] input[name=sub]');
  await measure('vault-add', 'dialog');
  await page.fill('dialog input[name=sub]', 'Obsidian/Nowhere');
  await page.click('dialog button:text-is("추가")');
  await page.waitForSelector('dialog[open] h2:text-is("폴더 만들기")');  // a folder that is not there: asked about first
  await measure('vault-missing', 'dialog[open]');
  await page.click('dialog[open] button:text-is("취소")');
  await page.click('.page-head .head-tools button.more');
  await page.waitForSelector('.menu[role=menu]');
  await page.click('.menu[role=menu] .menu-item:has(strong:text-is("볼트 추가…"))');
  await page.waitForSelector('dialog[open] input[name=sub]');
  await page.fill('dialog input[name=sub]', 'Obsidian/Gone');  // registered before its storage was reached: root says it is not there
  await page.click('dialog button:text-is("추가")');
  await page.waitForTimeout(300);
  await visit('/vault/v2', '.vault-status');
  await measure('vault-status', 'main');
  // the files app: the list of places, and a place on the folder page
  await visit('/files', 'main ul.places');
  await measure('files-places', 'main');
  await visit('/files/aaaa000011112222', 'main table.files tbody tr');
  await measure('files-place', 'main');
  // a file's page: the bar over a document, a table's cells, a note, a picture on its page and in the whole window
  for (const [name, seen] of [['report.docx', '.doc-page'], ['budget.xlsx', 'table.cells'], ['trip.md', '.file-view .note-body'], ['sunset.png', '.picture-size:not(:empty)']]) {
    await visit(`/files/aaaa000011112222?path=Papers/Samples/${name}`, seen);
    await measure(`file-${name}`, 'main');
  }
  await page.click('.picture-stage img');
  await page.waitForSelector('dialog.whole[open] b:not(:empty)');
  await measure('picture-whole', 'dialog.whole');
  await page.keyboard.press('Escape');
  // a run's page with its branches (agents/branches.py): the merged, kept and unchanged tags
  await visit('/agents/runs/run:b1', 'ul.branches');
  await measure('run-branches', 'main');

  // the mail: a message open beside the list, what is received and what a try of it says, the mailboxes
  await visit('/mail/m/00000000000000aa', '.mail-paper');
  await page.setViewportSize({ width: 1300, height: 820 });
  await page.click('.mail-rows li:nth-child(4 of [data-id]) a');
  await page.waitForSelector('.mail-files');
  await measure('mail', 'main');
  await visit('/mail/rules', '.mail-rule-card');
  await page.click('.mail-do button.secondary');
  await page.waitForSelector('.mail-cols');
  await page.setViewportSize({ width: 1100, height: 1600 });
  await measure('mail-rules', 'main');
  await visit('/mail/boxes', '.mail-box');
  await measure('mail-boxes', 'main');
  await page.setViewportSize({ width: 1100, height: 820 });

  // the books: the bars with a category picked and its particulars up, what is pasted and read, what the notes say that was not understood
  const books = mock.of('budget');
  await visit('/budget', '.budget-items li');
  await page.click('.budget-name:text-is("책")');
  await page.waitForFunction(() => document.querySelectorAll('.budget-items li').length === 2);
  await page.waitForTimeout(600);  // the rows come into sight, and what scrolls puts the particulars away
  await page.hover('.span-row[data-span="out:책"] .span-track', { position: { x: 40, y: 6 } });
  await page.hover('.span-row[data-span="out:책"] .span-track', { position: { x: 60, y: 9 } });
  await page.waitForSelector('.span-card:not([hidden])');
  await measure('budget', 'main');
  await page.mouse.move(2, 2);
  await page.fill('.budget-field textarea', '날짜\t내용\t금액\n12/1\t점심\t9,000\n12/2\t저녁\t약간');
  await page.waitForSelector('.budget-put');
  await measure('budget-paste', 'main');
  await books.write('가계부/2025-03.md', '# 3월\n\n| 분류 | 금액 |\n|---|---|\n| 식비 | 300,000 |\n');
  await visit('/budget?at=2025-03', '.budget-asks li');
  await measure('budget-asks', 'main');

  // the public board: its lines, a hidden share as an administrator sees it, then a notice and the share open
  boardMock.boardAdmin(true);
  Object.assign(boardMock.board().shares[0], { hidden: true, hidden_why: '확인 중' });
  await visit('/board', '.notice');
  await measure('board', 'main');
  await page.click('.notice summary');
  await page.click('[data-share=s1] summary');
  await page.waitForSelector('[data-share=s1] .flow-canvas');
  await measure('board-open', 'main');
  boardMock.boardAdmin(false);

  // disabled controls are allowed to be dim (WCAG exempts them); everything else must reach 4.5:1
  const all = passes.flatMap(([pass, rows]) => rows.filter((r) => r.where === 'on' && !r.disabled).map((r) => ({ ...r, pass })));
  const bad = all.filter((r) => r.ratio < 4.5);
  console.log(`visible text elements: ${all.length} (${passes.map(([p, rows]) => `${p} ${rows.filter((r) => r.where === 'on' && !r.disabled).length}`).join(', ')}); below 4.5:1: ${bad.length}; min: ${Math.min(...all.map((r) => r.ratio))}`);
  const byKey = new Map();
  for (const r of all) { const k = `${r.pass} ${r.key}`; if (!byKey.has(k) || byKey.get(k).ratio > r.ratio) byKey.set(k, r); }
  for (const r of [...byKey.values()].sort((a, b) => a.ratio - b.ratio).slice(0, 12)) console.log(`${r.ratio}\t${r.pass}\t${r.key}\t"${r.text}"\tfg ${r.fg} bg ${r.bg} ${r.size}`);
  await browser.close();
})();
