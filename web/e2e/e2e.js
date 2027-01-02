// The site itself in Chromium, before the mock site (docs/frame.md §7 C7): what the shell draws and what the frame does on every
// page. A new account and one that turned everything off; the store; the header; the main page — its widgets in place, moved,
// sized, set, the widgets of the calendar, the notes, the projects and the to-dos on it, the empty forms and the larger sizes;
// the theme and the look, kept with the account; an app's own page in the same frame; a new browser, an old account, one that is
// signed out; a phone's header and lists; a connection that drops. What an app does on its own pages is tried in its folder
// (apps/<id>/e2e). Page errors and console errors must be 0.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const mock = require('./mock');
const calendarMock = mock.of('calendar'), projectsMock = mock.of('projects'), notesMock = mock.of('vault'), handbookMock = mock.of('refhandbook'), boardMock = mock.of('board');
const BASE = mock.ORIGIN;
const OUT = path.join(__dirname, 'out');
fs.mkdirSync(OUT, { recursive: true });

const report = { steps: [], pageErrors: [], consoleErrors: [], failed: [] };
let allowed = 0;  // a status the scenario provokes on purpose (the stale save's 412): not an error then
const step = (name, ok, detail) => { report.steps.push({ name, ok, detail }); console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' — ' + detail : ''}`); if (!ok) report.failed.push(name); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const shot = (page, name) => page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: true });
const texts = (page, sel) => page.$$eval(sel, (els) => els.map((e) => e.textContent.trim()));
const theme = (page) => page.evaluate(() => document.documentElement.getAttribute('data-theme'));
const bg = (page) => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
const cells = (page) => page.$$eval('.widgets .widget', (els) => els.map((e) => `${e.dataset.app}/${e.dataset.widget}`));
const navApps = (page) => page.$$eval('header nav .app-bar > a:not([hidden]), header nav .app-bar > details.nav-menu:not([hidden]) > summary > a', (as) => as.map((a) => a.textContent.trim()));
const cards = (page) => page.$$eval('.catalog .store-card', (r) => r.map((e) => e.dataset.app));
const tiles = (page) => page.$$eval('.catalog .my-app', (r) => r.map((e) => e.dataset.app));
const menuItems = (page) => texts(page, '.menu[role=menu] .menu-item strong');
const menuOf = async (page, sel) => { await page.click(sel, { button: 'right' }); await page.waitForSelector('.menu[role=menu]'); };
const weeksOk = (page) => page.$$eval('.cal-weeks .cal-week', (rows) => rows.length > 6 && rows.every((r) => r.querySelectorAll('.cal-day').length === 7));  // the month: a column of weeks of seven days
const pickItem = async (page, label) => { await page.click(`.menu[role=menu] .menu-item:has(strong:text-is("${label}"))`); await sleep(300); };

async function open(page, url, waitFor) {
  await page.goto(url, { waitUntil: 'networkidle' });
  if (waitFor) await page.waitForSelector(waitFor);
  await sleep(150);
}

function watch(page) {
  page.on('pageerror', (e) => report.pageErrors.push(String(e)));
  page.on('console', (m) => { if (m.type() === 'error' && !(allowed && m.text().includes(String(allowed)))) report.consoleErrors.push(m.text()); });
  page.on('response', (r) => { if (r.status() >= 400 && r.status() !== allowed) report.consoleErrors.push(`${r.status()} ${r.url()}`); });
}

async function run() {
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  const ctx = await browser.newContext({ viewport: { width: 1100, height: 820 }, locale: 'ko-KR' });
  await mock.install(ctx);
  mock.reset();
  const page = await ctx.newPage();
  watch(page);

  // (a0) a new account (no settings kept): the calendar, the projects and the notes are on — three launchers, three apps in the header (C22)
  await open(page, `${BASE}/`, '.widgets');
  step('새 계정은 사이트 파일이 default 로 표시한 앱(프로젝트·캘린더·할 일·노트, 그 순)이 켜진 채 시작한다 (C34)', JSON.stringify(await cells(page)) === '["projects/launcher","calendar/launcher","todo/launcher","vault/launcher"]' && (await navApps(page)).length === 4, JSON.stringify(await cells(page)));
  step('켜진 것은 아직 저장되지 않았다(설정 없음 = 기본)', mock.get('site', 'prefs') === undefined);
  mock.put('site', 'prefs', { apps: [] });
  // (a) an account that turned everything off: the main page is one action, which goes to the store; the header holds only the person's menu
  await open(page, `${BASE}/`, 'main a.primary');
  step('다 끈 계정은 빈 채로 남는다(apps: [] 는 선택)', !(await page.$('.widgets')));
  step("빈 홈은 가게가 아니라 '앱 추가' 하나다", !(await page.$('.catalog')) && !(await page.$('.store-card')) && !(await page.$('.widgets'))
    && (await texts(page, 'main a.primary')).join() === '앱 추가' && (await page.$eval('main a.primary', (a) => a.getAttribute('href'))) === '/apps', (await texts(page, 'main')).join('|').slice(0, 80));
  step('홈에 인사·설명·버튼형 링크가 없다', !(await page.$('.hero')) && !(await page.$('main a.button')) && !(await page.$('main p.lead')) && !(await page.$('main p.muted')));
  step('헤더에 켠 앱이 없고 이름 메뉴만 있다', (await navApps(page)).length === 0 && !!(await page.$('header details.me')));
  await shot(page, 'a-empty');
  await page.click('main a.primary');
  await page.waitForSelector('.catalog .store-card');
  step("'앱 추가'는 가게(/apps)로 간다: 검색 + 칩 + 추가할 앱의 카드", page.url().endsWith('/apps') && !!(await page.$('.catalog input[type=search]')) && (await page.$$('.catalog .segs button')).length >= 3 && (await cards(page)).length === 8 && !(await page.$('.my-apps')), `${page.url()} cards ${(await cards(page)).length}`);
  step('계정은 가게의 카드가 아니라 이름 메뉴 안이다', !(await page.$('.catalog [data-app=account]')) && (await texts(page, 'header details.me div a')).includes('계정'));

  // (b) the store (round 7): the apps added come first as tiles that open them; the rest are cards with one action, 추가 — no switch
  step('카드는 아이콘·이름 링크·한 줄·태그와 행동 하나(추가)를 말하고, 가게에 스위치가 없다', (await texts(page, '.catalog [data-app=calendar] .desc'))[0] === '내 일정과 프로젝트 일정을 한 달력에'
    && (await texts(page, '.catalog [data-app=calendar] .tags .tag')).join() === '일정' && (await page.$eval('.catalog [data-app=calendar] h3 a', (a) => a.getAttribute('href'))) === '/app/calendar'
    && (await texts(page, '.catalog [data-app=calendar] .app-tools button')).join() === '추가' && !(await page.$('.catalog label.switch')));
  await page.click('.catalog .store-card[data-app=eq-sandbox] .app-tools button');
  await sleep(300);
  step('추가하면 저장되고, 그 앱은 위의 내 앱 타일로 옮겨 간다', JSON.stringify(mock.get('site', 'prefs') && mock.get('site', 'prefs').apps) === '["eq-sandbox"]'
    && JSON.stringify(await tiles(page)) === '["eq-sandbox"]' && !(await cards(page)).includes('eq-sandbox'), `${JSON.stringify(mock.get('site', 'prefs'))} ${JSON.stringify(await tiles(page))}`);
  await open(page, `${BASE}/`, '.widgets');
  step('추가한 앱의 위젯이 홈에 보인다(기본 = 실행기)', JSON.stringify(await cells(page)) === '["eq-sandbox/launcher"]', JSON.stringify(await cells(page)));
  step('헤더에 추가한 앱이 나타난다', JSON.stringify(await navApps(page)) === '["🧮수학 샌드박스"]', JSON.stringify(await navApps(page)));
  await open(page, `${BASE}/apps`, '.catalog');
  await page.click('.catalog .store-card[data-app=wordgen] .app-tools button');
  await sleep(200);
  await page.click('.catalog .store-card[data-app=agents] .app-tools button');
  await sleep(200);
  step('내 앱 타일은 추가한 순서, 남은 카드는 사이트 파일의 순서다', JSON.stringify(await tiles(page)) === '["eq-sandbox","wordgen","agents"]' && JSON.stringify(await cards(page)) === '["projects","calendar","todo","vault","smb"]',
    `${JSON.stringify(await tiles(page))} ${JSON.stringify(await cards(page))}`);
  step('타일은 아이콘과 이름이고, 누르면 그 앱이다', (await page.$eval('.my-app[data-app=wordgen] > a', (a) => a.getAttribute('href'))) === '/apps/wordgen/'
    && (await texts(page, '.my-app[data-app=wordgen] .my-app-name')).join() === '글타래' && !!(await page.$('.my-app[data-app=wordgen] .app-icon')));
  await menuOf(page, '.my-app[data-app=agents]');
  step('타일의 메뉴(우클릭·⋯): 앱 정보·빼기', JSON.stringify(await menuItems(page)) === '["앱 정보","빼기"]', JSON.stringify(await menuItems(page)));
  await pickItem(page, '빼기');
  step('빼면 저장되고 카드로 돌아간다', JSON.stringify(mock.get('site', 'prefs').apps) === '["eq-sandbox","wordgen"]' && JSON.stringify(await tiles(page)) === '["eq-sandbox","wordgen"]'
    && JSON.stringify(await cards(page)) === '["projects","calendar","todo","vault","smb","agents"]', `${JSON.stringify(await tiles(page))} ${JSON.stringify(await cards(page))}`);
  await page.click('.catalog .store-card[data-app=agents] .app-tools button');
  await sleep(200);
  step("칩은 '전체'와 태그다('내 앱'은 칩이 아니라 위의 타일)", !(await texts(page, '.catalog .segs button')).includes('내 앱') && (await texts(page, '.catalog .segs button'))[0] === '전체');
  await page.click('.catalog .segs button:text-is("일정")');
  await sleep(100);
  step('태그 칩은 그 갈래만(타일도 카드도)', JSON.stringify(await cards(page)) === '["calendar","todo"]' && (await tiles(page)).length === 0 && page.url().endsWith('?tag=%EC%9D%BC%EC%A0%95'), page.url());
  await page.click('.catalog .segs button:text-is("전체")');
  await page.fill('.catalog input[type=search]', '글');
  await sleep(100);
  step('검색이 타일과 카드를 함께 거르고 주소에 남는다', JSON.stringify(await tiles(page)) === '["wordgen"]' && JSON.stringify(await cards(page)) === '["vault"]' && page.url().includes('q=%EA%B8%80'),
    `${JSON.stringify(await tiles(page))} ${JSON.stringify(await cards(page))} ${page.url()}`);
  await page.fill('.catalog input[type=search]', '');
  await sleep(100);
  await shot(page, 'b-store');
  await open(page, `${BASE}/app/calendar`, '.page-head .app-icon');
  step('앱 페이지: 이름·한 줄·행동 하나(추가)·소개·위젯(cols×rows)·링크', (await texts(page, '.page-head h1'))[0].endsWith('캘린더') && !(await page.$('main label.switch'))
    && (await texts(page, '.page-head .head-tools button')).join() === '추가' && (await texts(page, 'main .about'))[0].startsWith('내 캘린더와')
    && (await texts(page, 'main ul.plain li')).join('|').includes('오늘 2×1') && !(await page.$('main a.primary')), (await texts(page, 'main ul.plain li')).join('|'));
  await page.click('.page-head .head-tools button');
  await sleep(300);
  step("앱 페이지에서 추가하면 '열기'가 첫 행동이고 '빼기'가 옆에 선다", (await texts(page, 'main a.primary')).join() === '열기' && (await texts(page, '.page-head .head-tools button')).join() === '빼기'
    && mock.get('site', 'prefs').apps.includes('calendar'));
  await shot(page, 'b-app');

  // (b2) the header (round 7): an app with one page is a link; one with more opens its pages under the pointer, as the person's menu does
  await open(page, `${BASE}/`, '.widgets');
  step('한 쪽뿐인 앱은 헤더의 링크, 여러 쪽인 앱(에이전트)은 펼침 메뉴다', (await page.$$('header nav .app-bar > a')).length === 3 && (await page.$$('header nav .app-bar > details.nav-menu')).length === 1,
    JSON.stringify(await navApps(page)));
  await page.hover('header details.nav-menu > summary');
  await sleep(150);
  step('짚으면 그 앱의 쪽들이 아래로 펼쳐진다', (await texts(page, 'header details.nav-menu[open] > div a')).join() === '에이전트 실행,승인,샌드박스,프리셋,파일', (await texts(page, 'header details.nav-menu > div a')).join());
  await page.hover('header details.nav-menu[open] > div a:text-is("파일")');
  await sleep(250);
  step('펼친 목록으로 내려가도 닫히지 않는다', !!(await page.$('header details.nav-menu[open]')));
  await page.mouse.move(5, 700);
  await sleep(350);
  step('포인터가 떠나면 닫힌다', !(await page.$('header details[open]')));
  await page.hover('header details.me > summary');
  await sleep(150);
  step('이름 메뉴도 짚으면 펼쳐진다(계정·사용자 관리·앱·설정·로그아웃)', JSON.stringify(await texts(page, 'header details.me[open] > div a')) === '["계정","사용자 관리","앱","설정","로그아웃"]', JSON.stringify(await texts(page, 'header details.me > div a')));
  await page.keyboard.press('Escape');
  await sleep(100);
  step('Esc 가 닫는다', !(await page.$('header details[open]')));
  await page.mouse.move(5, 700);
  await sleep(200);

  // (c) the widget module: eq-sandbox's recent boards, from its own store
  mock.put('eq-sandbox', 'boards', [{ id: 'b1', title: '작업판 1', updated: Date.now() - 1000 }, { id: 'b2', title: '작업판 2', updated: Date.now() }]);
  await open(page, `${BASE}/`, '.widgets');
  step("편집 모드가 없다: 격자 위에 도구 줄이 없고, 격자 안에는 위젯뿐이며, 그 아래 가운데에 '위젯 고르기'가 있다 (C29, U70)", !(await page.$('main .section-head')) && !(await page.$('main button:text-is("편집…")'))
    && (await page.$eval('.widgets', (g) => [...g.children].every((c) => c.matches('.widget')))) && (await texts(page, '.home-foot button:not([hidden])')).join() === '+위젯 고르기…' && (await page.$eval('main', (m) => [...m.children].find((c) => !c.matches('.sr-only')).matches('.widgets'))));
  await page.keyboard.press('w');
  await page.waitForSelector('dialog[open] .pick-list');
  const rows = await page.$$eval('dialog .pick-row', (els) => els.map((e) => ({ app: e.dataset.app, w: e.dataset.widget, title: e.querySelector('.pick-title').textContent, desc: e.querySelector('.pick-desc').textContent, size: e.querySelector('.tag.size').textContent, h: e.getBoundingClientRect().height, on: e.querySelector('input').checked })));
  step('w 가 시트를 열고, 앱별 행마다 스위치·이름·설명·크기(cols×rows)다 (C24·C34)', rows.length === 8 && rows.every((r) => r.title && r.desc && r.size) && rows.filter((r) => r.w === 'launcher').length === 4
    && rows.find((r) => r.w === 'boards').desc.startsWith('최근에 연') && rows.find((r) => r.w === 'today').size === '2×1' && rows.filter((r) => r.on).length === 4, JSON.stringify(rows.map((r) => [r.app, r.w, r.size, r.on])));
  const rootPx = await page.evaluate(() => Number.parseFloat(getComputedStyle(document.documentElement).fontSize));
  step('행은 2.75rem(뿌리 16px 에서 44px)을 넘지 않는다', rows.every((r) => r.h <= 2.75 * rootPx), JSON.stringify([rootPx, ...rows.map((r) => Math.round(r.h))]));
  await page.hover('dialog .pick-row[data-app="eq-sandbox"][data-widget="boards"]');
  await page.waitForSelector('dialog .pick-preview .widget[data-widget=boards] .widget-list li');
  step('행을 짚으면 옆에 그 위젯이 실제로 뜬다 (C30)', (await texts(page, 'dialog .pick-preview .widget-list li a')).join() === '작업판 2,작업판 1' && (await texts(page, 'dialog .pick-preview-title')).join().includes('1×1'));
  await page.hover('dialog .pick-row[data-app="wordgen"][data-widget="launcher"]');
  await sleep(400);
  step('다른 행을 짚으면 그것만 남는다', !!(await page.$('dialog .pick-preview .widget[data-app=wordgen] .launcher')) && !(await page.$('dialog .pick-preview .widget[data-widget=boards]')));
  await page.click('dialog .pick-row[data-app="eq-sandbox"][data-widget="boards"] input');
  await sleep(300);
  step('스위치를 켜면 바로 저장되고 칸이 생긴다', (await cells(page)).includes('eq-sandbox/boards') && mock.get('site', 'prefs').home.some((p) => p.widget === 'boards') && (await page.$$('dialog[open]')).length === 1);
  await page.keyboard.press('Escape');
  await sleep(200);
  step('Esc 가 시트를 닫는다 (C33)', !(await page.$('dialog[open]')));
  await page.waitForSelector('.widget[data-widget=boards] .widget-list');
  const items = await texts(page, '.widget[data-widget=boards] .widget-list li a');
  step('위젯 모듈이 돌아 앱의 저장소를 보인다', JSON.stringify(items) === '["작업판 2","작업판 1"]', JSON.stringify(items));
  step('위젯 머리는 앱 이름 링크와 위젯 이름이다', (await texts(page, '.widget[data-widget=boards] .widget-head'))[0].includes('수학 샌드박스') && (await texts(page, '.widget[data-widget=boards] .widget-head'))[0].includes('최근 작업판'));
  step('배치가 저장되었다', JSON.stringify(mock.get('site', 'prefs').home) === '[{"app":"eq-sandbox","widget":"launcher"},{"app":"wordgen","widget":"launcher"},{"app":"agents","widget":"launcher"},{"app":"calendar","widget":"launcher"},{"app":"eq-sandbox","widget":"boards"}]', JSON.stringify(mock.get('site', 'prefs').home));
  await shot(page, 'c-widgets');

  // (c2) nothing was put by hand yet: the cells arrange themselves with no gap left, and there is nothing to fill (U70)
  const whole = () => page.$eval('.widgets', (g) => { const n = getComputedStyle(g).gridTemplateColumns.split(' ').length, b = [...g.children].map((c) => [c.style.gridColumn, c.style.gridRow].map((x) => x.split(' / span ').map(Number)));
    return { n, rows: Math.max(...b.map(([, [r, h]]) => r + h - 1)), taken: b.reduce((sum, [[, w], [, h]]) => sum + w * h, 0) }; });
  const gridOf = await whole();
  step('손대지 않은 홈은 빈틈없이 선다 — 위젯은 빈자리를 메우는 크기로 (U70)', gridOf.taken === gridOf.n * gridOf.rows && (await page.$eval('.home-foot button:text-is("빈자리 채우기")', (b) => b.hidden)), JSON.stringify(gridOf));

  // (d) in place: keyboard move, remove, a drag by the head, a resize by the grip and by the menu; the launchers in a row,
  // the widget after them, as someone put them
  const inRow = mock.get('site', 'prefs');
  mock.put('site', 'prefs', { ...inRow, home: inRow.home.map((p, i) => ({ ...p, at: { [gridOf.n]: [i + 1, 1] } })) });
  await open(page, `${BASE}/`, '.widgets .widget[data-widget=boards] .widget-list');
  await page.focus('.widgets .widget:nth-child(5)');
  await page.keyboard.press('Alt+ArrowLeft');
  await sleep(300);
  step('Alt+← 로 칸이 앞으로 간다', (await cells(page))[3] === 'eq-sandbox/boards', JSON.stringify(await cells(page)));
  await page.focus('.widgets .widget:nth-child(2)');
  await page.keyboard.press('Delete');
  await sleep(300);
  step('Delete 로 칸이 빠진다', JSON.stringify(await cells(page)) === '["eq-sandbox/launcher","agents/launcher","eq-sandbox/boards","calendar/launcher"]', JSON.stringify(await cells(page)));
  await page.click('.flash button:text-is("되돌리기")');
  await sleep(300);
  step('뺀 것은 알림의 되돌리기로 돌아온다', (await cells(page)).includes('wordgen/launcher'), JSON.stringify(await cells(page)));
  await page.focus('.widgets .widget:nth-child(2)');
  await page.keyboard.press('Delete');
  await sleep(300);
  // a cell is taken by any part of it that is not a control, and carried under the pointer: from the cell's own corner
  // to the first cell's. The others stand as they will while it is carried, and Esc puts all of it back
  const cellAt = async (n) => (await page.$(`.widgets .widget:nth-child(${n})`)).boundingBox();
  const from = await cellAt(3), to = await cellAt(1);
  const carryTo = async () => {
    await page.mouse.move(from.x + from.width / 2, from.y + 14);
    await page.mouse.down();
    await page.mouse.move(from.x + from.width / 2 + to.x - from.x, from.y + 14 + to.y - from.y, { steps: 10 });
    await sleep(260);
  };
  const stands = () => page.$$eval('.widgets > .widget', (cs) => cs.map((c) => `${c.dataset.app}/${c.dataset.widget} ${c.style.gridColumn} ${c.style.gridRow}`).join('; '));
  const wasAt = await stands();
  await page.waitForSelector('.flash.toast', { state: 'detached' });  // it stands over the row's top
  await carryTo();
  const carried1 = await page.evaluate(() => { const c = document.querySelector('.widget.carried').getBoundingClientRect(), o = document.querySelector('.widget-drop');
    return { drop: `${o.style.gridColumn} ${o.style.gridRow}`, x: Math.round(c.x), picked: getSelection().toString(), others: [...document.querySelectorAll('.widgets > .widget:not(.carried)')].map((e) => `${e.dataset.app} ${e.style.gridRow}`).join() }; });
  await page.keyboard.press('Escape');
  await page.mouse.up();
  await sleep(300);
  step('나르는 동안 놓일 자리가 보이고 다른 칸이 먼저 비킨다; 글은 골라지지 않고 Esc 가 되돌린다', carried1.drop === '1 / span 2 1 / span 2' && Math.abs(carried1.x - to.x) <= 2 && carried1.picked === '' && carried1.others.includes('eq-sandbox 3 / span')
    && (await stands()) === wasAt && !(await page.$('.widget.carried, .widget-drop')), JSON.stringify([carried1, wasAt, await stands()]));
  await carryTo();
  await page.mouse.up();
  await sleep(400);
  // by place (U36): the cell stands where it was dropped — the grid's first unit — and the launcher it covers went below it;
  // the launcher beside it stays where it was, so the list reads boards, agents, then the row below
  const placeOf = (app, widget) => { const p = mock.get('site', 'prefs').home.find((x) => x.app === app && x.widget === widget); return p && p.at && Object.values(p.at)[0]; };
  const dragged = JSON.stringify(await cells(page)) === '["eq-sandbox/boards","agents/launcher","eq-sandbox/launcher","calendar/launcher"]'
    && JSON.stringify(placeOf('eq-sandbox', 'boards')) === '[1,1]' && JSON.stringify(placeOf('eq-sandbox', 'launcher')) === '[1,3]' && JSON.stringify(placeOf('agents', 'launcher')) === '[3,1]';
  step('칸을 끌어 자리를 옮긴다: 놓은 곳에 서고, 덮인 칸만 아래로 비킨다 (C29, U36)', dragged, JSON.stringify([await cells(page), mock.get('site', 'prefs').home]));
  const eqL = '.widgets .widget[data-app=eq-sandbox][data-widget=launcher]';
  const homeOf = (app, widget) => mock.get('site', 'prefs').home.find((x) => x.app === app && x.widget === widget);
  // the cell's menu (C23·C29): by keyboard (Shift+F10) and by its ⋯; the sizes as declared, then move and remove
  await page.focus(eqL);
  await page.keyboard.press('Shift+F10');
  await page.waitForSelector('.menu[role=menu]');
  step('칸의 메뉴가 키보드로 열리고 설정·한 걸음 크게와 작게·네 방향·빼기다', JSON.stringify(await menuItems(page)) === '["설정…","넓게","좁게","길게","짧게","아이콘으로","왼쪽으로","오른쪽으로","위로","아래로","빈자리 채우기","빼기"]' && (await page.evaluate(() => document.activeElement.classList.contains('menu-item'))), JSON.stringify(await menuItems(page)));
  await page.keyboard.press('Escape');
  await sleep(100);
  step('Esc 로 닫히고 초점이 칸으로 돌아온다', !(await page.$('.menu[role=menu]')) && (await page.evaluate(() => document.activeElement.classList.contains('widget'))));
  await page.hover(eqL);
  await page.click(`${eqL} .widget-tools button.more`);
  await page.waitForSelector('.menu[role=menu]');
  await pickItem(page, '길게');  // an icon grows into a cell first
  await page.waitForSelector(`${eqL}[data-size="1x1"]`);
  await page.focus(eqL);
  await page.keyboard.press('Shift+F10');
  await page.waitForSelector('.menu[role=menu]');
  await pickItem(page, '길게');
  await page.waitForSelector(`${eqL}[data-size="1x2"]`);
  step('메뉴의 길게로 칸이 선 자리에서 커지고 배치에 남는다', homeOf('eq-sandbox', 'launcher').size === '1x2' && (await page.$eval(eqL, (e) => e.style.gridRow)) === `3 / span ${mock.sizes().find((s) => s.id === '1x2').rows}`
    && JSON.stringify(placeOf('eq-sandbox', 'launcher')) === '[1,3]', JSON.stringify(mock.get('site', 'prefs').home));
  // the grip: dragged one column to the right, the cell snaps to 2×2 (the nearest declared size with its 2 rows)
  await page.hover(eqL);
  const g = await (await page.$(`${eqL} .widget-grip`)).boundingBox();
  const c2 = await (await page.$(eqL)).boundingBox();
  await page.mouse.move(g.x + g.width / 2, g.y + g.height / 2);
  await page.mouse.down();
  await page.mouse.move(g.x + c2.width + 20, g.y, { steps: 6 });
  await page.mouse.up();
  await sleep(400);
  // grown over the launcher that stood beside it in that row, which gives way to just below it (two rows of two units)
  step('모서리를 끌면 가장 가까운 선언 크기로 스냅되어 저장되고, 덮인 칸은 그 아래로 간다 (C29, U36)', homeOf('eq-sandbox', 'launcher').size === '2x2' && (await page.$eval(eqL, (e) => e.style.gridColumn)) === `1 / span ${mock.sizes().find((s) => s.id === '2x2').cols}`
    && JSON.stringify(placeOf('calendar', 'launcher')) === '[4,7]', JSON.stringify(mock.get('site', 'prefs').home));
  const agL = '.widgets .widget[data-app=agents][data-widget=launcher]';
  await page.hover(agL);
  await page.click(`${agL} .widget-tools button.more`);
  await page.waitForSelector('.menu[role=menu]');
  await pickItem(page, '빼기');
  step('⋯ 메뉴의 빼기로 칸이 빠진다', JSON.stringify(await cells(page)) === '["eq-sandbox/boards","eq-sandbox/launcher","calendar/launcher"]', JSON.stringify(await cells(page)));
  await shot(page, 'd-edited');

  // (g) the widgets of the calendar, the notes and the projects on the main page
  calendarMock.addTask({ text: '리뷰 보내기', due: mock.today(), done: true });
  const hour = (add, h) => { const d = new Date(); d.setDate(d.getDate() + add); d.setHours(h, 0, 0, 0); return d.toISOString().replace(/\.\d{3}Z$/, 'Z'); };
  const otherDay = new Date().getDate() > 15 ? -7 : 7;  // a day of this month that is not today
  calendarMock.addEvent({ summary: '세미나', start: hour(0, 10), end: hour(0, 11) });
  calendarMock.addEvent({ summary: '랩 미팅', start: hour(otherDay, 10), end: hour(otherDay, 11) });
  mock.put('site', 'prefs', { ...mock.get('site', 'prefs'), apps: ['calendar', 'vault', 'projects'],
                              home: [{ app: 'calendar', widget: 'today' }, { app: 'vault', widget: 'recent' }, { app: 'projects', widget: 'mine' }, { app: 'vault', widget: 'home' }, { app: 'calendar', widget: 'tasks' },
                                     { app: 'calendar', widget: 'upcoming' }, { app: 'calendar', widget: 'month' }, { app: 'vault', widget: 'tags' }] });
  await open(page, `${BASE}/`, '.widget[data-widget=recent] .items-list');
  await page.waitForSelector('.widget[data-widget=tasks] input[name=task]');
  await page.fill('.widget[data-widget=tasks] input[name=task]', '초록 고치기');
  await page.keyboard.press('Enter');
  await page.waitForSelector('.widget[data-widget=tasks] ul.tasks li:not(.done)');
  step('할 일 위젯: 홈에서 바로 적고 목록에 선다 (C26)', calendarMock.tasks().length === 2 && (await texts(page, '.widget[data-widget=tasks] ul.tasks li:not(.done) .text')).join() === '초록 고치기'
    && (await texts(page, '.widget[data-widget=tasks] .tasks-foot')).join().includes('1개 남음'), JSON.stringify(await texts(page, '.widget[data-widget=tasks]')));
  await menuOf(page, '.widget[data-widget=tasks] ul.tasks li:not(.done)');
  step('할 일의 메뉴: 할 날·기한·열기·시간 잡기·고치기·끝남·지우기', JSON.stringify(await menuItems(page)) === '["오늘","내일","정하지 않음","오늘까지","내일까지","날짜 고르기…","기한 없애기","열기","시간 잡기…","편집…","끝남","지우기…"]', JSON.stringify(await menuItems(page)));
  await pickItem(page, '내일까지');
  step('기한을 주면 그 표가 선다', calendarMock.tasks().find((x) => x.text === '초록 고치기').due > mock.today() && (await texts(page, '.widget[data-widget=tasks] ul.tasks li:not(.done) .tag')).join() === '내일');
  await page.click('.widget[data-widget=tasks] .tasks-foot button:text-is("끝난 것 치우기…")');
  await sleep(300);
  step('끝난 것 치우기는 끝난 줄만 지운다', calendarMock.tasks().length === 1 && (await page.$$('.widget[data-widget=tasks] ul.tasks li')).length === 1);
  await page.waitForSelector('.widget[data-widget=today] .today-cols');
  await page.waitForSelector('.widget[data-widget=home] .note-body');
  step('캘린더 위젯이 오늘의 일정을 보인다', (await texts(page, '.widget[data-widget=today] .items-list a.item-text')).includes('세미나') && !(await texts(page, '.widget[data-widget=today] .items-list a.item-text')).includes('랩 미팅'), JSON.stringify(await texts(page, '.widget[data-widget=today]')));
  step('오늘 위젯의 머리: 날짜와 일정·마감의 수 (PIM: 한눈에)', (await texts(page, '.widget[data-widget=today] .widget-top .stat')).length >= 2
    && !!(await page.$('.widget[data-widget=today] .widget-top a.widget-date')), JSON.stringify(await texts(page, '.widget[data-widget=today] .widget-top')));
  step('노트 위젯이 최근 노트와 Home 을 보인다', (await texts(page, '.widget[data-widget=recent] .items-list a.item-text')).length === 4 && (await texts(page, '.widget[data-widget=home] .note-body h1'))[0] === 'Home');
  step('최근 노트: 7일의 수와 14일의 흐름, 줄마다 언제', (await page.$$('.widget[data-widget=recent] .activity .act')).length === 14
    && (await texts(page, '.widget[data-widget=recent] .item-aside')).length === 4, JSON.stringify(await texts(page, '.widget[data-widget=recent] .item-aside')));
  step('프로젝트 위젯이 내 프로젝트를 보인다', (await texts(page, '.widget[data-widget=mine] .items-list a.item-text')).join() === '실험실'
    && (await page.$$('.widget[data-widget=mine] .faces .face')).length === 2);
  await page.waitForSelector('.widget[data-widget=upcoming] .day-strip');
  step('다가오는 일: 7일의 띠(오늘 표시)와 날마다 묶인 일정', (await page.$$('.widget[data-widget=upcoming] .day-strip .day')).length === 7
    && (await page.$$('.widget[data-widget=upcoming] .day-strip .day[data-today]')).length === 1
    && (await texts(page, '.widget[data-widget=upcoming] .items-group')).length >= 1, JSON.stringify(await texts(page, '.widget[data-widget=upcoming] .items-group')));
  await page.waitForSelector('.widget[data-widget=month] .month-grid');
  const busy = await page.$('.widget[data-widget=month] button.month-day:not([data-level="0"]):not([data-today])');
  step('이번 달: 일정이 있는 날은 칠해지고 오늘은 테두리', !!busy && (await page.$$('.widget[data-widget=month] button.month-day[data-today]')).length === 1);
  if (busy) { await busy.click(); await sleep(150); }
  step('이번 달: 날을 누르면 그 날의 일정이 아래에 선다', (await page.$$('.widget[data-widget=month] button.month-day[aria-pressed=true]')).length === 1
    && (await texts(page, '.widget[data-widget=month] .month-agenda a.item-text')).length >= 1, JSON.stringify(await texts(page, '.widget[data-widget=month] .month-agenda')));
  await page.waitForSelector('.widget[data-widget=tags] .bars');
  step('태그: 노트 수만큼의 막대, 누르면 그 태그로 찾기', (await texts(page, '.widget[data-widget=tags] .bar-label')).includes('#draft')
    && /^\/vault\/\w+\?q=/.test(await page.$eval('.widget[data-widget=tags] .bars a', (a) => a.getAttribute('href'))),
    JSON.stringify([await texts(page, '.widget[data-widget=tags] .bar-label'), await page.$eval('.widget[data-widget=tags] .bars a', (a) => a.getAttribute('href'))]));
  step('할 일: 마감별 묶음과 끝낸 정도', (await texts(page, '.widget[data-widget=tasks] .items-group')).length >= 1 && !!(await page.$('.widget[data-widget=tasks] .meter')));
  await shot(page, 'g-home');

  // (w9) a place's own settings (C56–C58): what a widget declares, kept with the place; the same widget twice
  const w9Prefs = mock.get('site', 'prefs');
  const [w9c1, w9c2] = calendarMock.calendars();
  const w9d = new Date();  // today, all day: the first rows of the list
  const w9k = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const w9a = w9k(w9d); w9d.setDate(w9d.getDate() + 1); const w9b = w9k(w9d);
  const w9cell = '.widgets .widget[data-app=calendar][data-widget=upcoming]';
  const w9cells = () => page.$$eval(w9cell, (els) => els.map((e) => ({ days: e.querySelectorAll('.day-strip .day').length, text: e.textContent, head: e.querySelector('.widget-head').textContent })));
  const w9home = () => mock.get('site', 'prefs').home.filter((p) => p.widget === 'upcoming');
  const w9menu = async (n, label) => { await page.hover(`${w9cell} >> nth=${n}`); await page.click(`${w9cell} >> nth=${n} >> .widget-tools button.more`); await page.waitForSelector('.menu[role=menu]'); await pickItem(page, label); };
  mock.put('site', 'prefs', { ...w9Prefs, apps: ['calendar', 'vault'], home: [{ app: 'calendar', widget: 'upcoming', size: '2x2' }], homeCustomized: true });
  await open(page, `${BASE}/`, `${w9cell} .day-strip`);
  await page.evaluate(async (list) => { const { api } = await import('/auth/static/site.js'); for (const e of list) await api('/calendar/api/v1').post('/events', e); },
    [{ cal: w9c1.id, summary: '설정 하나', allday: true, start: w9a, end: w9b, location: '', description: '', rrule: '' },
     { cal: w9c2.id, summary: '설정 둘', allday: true, start: w9a, end: w9b, location: '', description: '', rrule: '' }]);
  await open(page, `${BASE}/`, `${w9cell} .day-strip`);
  await page.waitForFunction((sel) => document.querySelector(sel)?.textContent.includes('설정 둘'), w9cell);
  let w9 = await w9cells();
  step('설정을 둔 적 없는 칸은 전과 같다: 7일, 모든 캘린더, 머리는 위젯의 이름 (C58)', w9.length === 1 && w9[0].days === 7 && w9[0].text.includes('설정 하나') && w9[0].text.includes('설정 둘')
    && w9[0].head.endsWith('다가오는 일'), JSON.stringify(w9));
  await w9menu(0, '설정…');
  await page.waitForSelector('dialog[open] select[name=days]');
  const w9form = await page.$eval('dialog[open]', (d) => ({ title: d.querySelector('input[name=title]').placeholder, size: !!d.querySelector('select[name=size]'),
    days: [...d.querySelectorAll('select[name=days] option')].map((o) => o.value), day: d.querySelector('select[name=days]').value,
    cals: [...d.querySelectorAll('select[name=calendar] option')].map((o) => o.textContent) }));
  step('⋯ 의 설정: 제목·크기와 위젯이 선언한 설정마다 고를 것 — 내 캘린더는 열 때 읽는다 (C56)', w9form.title === '다가오는 일' && w9form.size && w9form.days.join() === '3,7,14' && w9form.day === '7'
    && w9form.cals.join() === ['모든 캘린더', ...calendarMock.calendars().map((c) => c.name)].join(), JSON.stringify(w9form));
  await page.selectOption('dialog[open] select[name=days]', '3');
  await page.selectOption('dialog[open] select[name=calendar]', w9c2.id);
  await page.click('dialog[open] button:text-is("저장")');
  await page.waitForFunction((sel) => document.querySelectorAll(sel).length === 3, `${w9cell} .day-strip .day`);
  await page.waitForFunction(([sel, name]) => document.querySelector(sel)?.textContent.includes(name), [`${w9cell} .widget-head`, w9c2.name]);
  w9 = await w9cells();
  step('저장하면 그 칸에 남고 그대로 다시 그린다: 3일, 그 캘린더의 일정만, 머리에 고른 설정의 말 (C56)', w9[0].days === 3 && w9[0].text.includes('설정 둘') && !w9[0].text.includes('설정 하나')
    && w9[0].head.includes('3일') && w9[0].head.includes(w9c2.name) && JSON.stringify(w9home()[0].params) === JSON.stringify({ days: '3', calendar: w9c2.id }), JSON.stringify([w9, w9home()]));
  await page.keyboard.press('w');
  await page.waitForSelector('dialog[open] .pick-row[data-app=calendar][data-widget=upcoming]');
  await page.click('dialog[open] .pick-row[data-app=calendar][data-widget=upcoming] button:text-is("하나 더")');
  await page.waitForSelector('dialog[open] .pick-row[data-app=calendar][data-widget=upcoming] .tag:text-is("×2")');
  const w9plain = !(await page.$('dialog[open] .pick-row[data-app=todo][data-widget=tasks] button:text-is("하나 더")'));
  await page.keyboard.press('Escape');
  await page.waitForFunction((sel) => document.querySelectorAll(sel).length === 2 && [...document.querySelectorAll(sel)].every((e) => e.querySelector('.day-strip')), w9cell);
  await w9menu(1, '설정…');
  await page.waitForSelector('dialog[open] input[name=title]');
  await page.fill('dialog[open] input[name=title]', '이번 주 전체');
  await page.click('dialog[open] button:text-is("저장")');
  await page.waitForFunction(([sel, name]) => [...document.querySelectorAll(sel)].some((e) => e.textContent.includes(name)), [`${w9cell} .widget-head`, '이번 주 전체']);
  await page.waitForFunction((sel) => [...document.querySelectorAll(sel)].every((e) => e.querySelector('.day-strip')), w9cell); // the head stands before the days are read
  w9 = await w9cells();
  step('하나 더: 같은 위젯이 두 칸에 서고 칸마다 제 설정이다; 설정이 없는 위젯에는 하나 더가 없다 (C57)', w9.length === 2 && w9[0].days === 3 && !w9[0].text.includes('설정 하나')
    && w9[1].days === 7 && w9[1].text.includes('설정 하나') && w9[1].head.endsWith('이번 주 전체') && w9home()[1].title === '이번 주 전체' && !w9home()[1].params && w9plain, JSON.stringify([w9, w9home()]));
  await w9menu(0, '빼기');
  await page.waitForFunction((sel) => document.querySelectorAll(sel).length === 1, w9cell);
  w9 = await w9cells();
  const w9left = w9.length === 1 && w9[0].days === 7 && w9[0].head.endsWith('이번 주 전체');
  await page.keyboard.press('w');
  await page.waitForSelector('dialog[open] .pick-row[data-app=calendar][data-widget=upcoming]');
  await page.click('dialog[open] .pick-row[data-app=calendar][data-widget=upcoming] input');
  await sleep(300);
  await page.keyboard.press('Escape');
  await sleep(200);
  step('한 칸을 빼면 다른 칸은 남고, 스위치를 끄면 그 위젯의 칸이 모두 빠진다 (C57)', w9left && (await page.$$(w9cell)).length === 0 && w9home().length === 0, JSON.stringify([w9, w9home()]));
  mock.put('site', 'prefs', { ...w9Prefs, apps: ['calendar', 'vault'], home: [{ app: 'calendar', widget: 'upcoming', size: '2x2', params: { days: '99', calendar: 'gone' } }], homeCustomized: true });
  await open(page, `${BASE}/`, `${w9cell} .day-strip`);
  await page.waitForFunction((sel) => document.querySelector(sel)?.textContent.includes('설정 둘'), w9cell);
  w9 = await w9cells();
  step('선언에 없는 값은 기본값으로, 없어진 캘린더는 전부로 그린다 (C58)', w9[0].days === 7 && w9[0].text.includes('설정 하나') && w9[0].text.includes('설정 둘') && w9[0].head.endsWith('다가오는 일'), JSON.stringify(w9));
  await page.evaluate(async (ids) => { const { api } = await import('/auth/static/site.js'); for (const id of ids) await api('/calendar/api/v1').del(`/events/${id}`); },
    calendarMock.events().filter((e) => e.summary.startsWith('설정 ')).map((e) => e.id));
  mock.put('site', 'prefs', w9Prefs);

  // (w10) the forms say what they show; a form as a setting; an empty list's way in; larger sizes (C61–C64)
  mock.put('site', 'prefs', { ...w9Prefs, apps: ['calendar', 'vault'], homeCustomized: true,
                              home: [{ app: 'calendar', widget: 'upcoming', size: '4x2' }, { app: 'vault', widget: 'recent' }, { app: 'calendar', widget: 'month' }] });
  await open(page, `${BASE}/`, `${w9cell} .day-strip`);
  await page.waitForSelector('.widget[data-widget=recent] .activity');
  await page.waitForSelector('.widget[data-widget=month] .month-grid');
  const w10 = await page.evaluate(async () => {
    const said = (s) => document.querySelector(`${s} .form-said`)?.textContent ?? '';
    const scale = (s) => [...document.querySelectorAll(`${s} .form-scale i`)].map((i) => getComputedStyle(i).backgroundColor);
    const site = await import('/auth/static/site.js');
    const part = site.activity([{ date: new Date(Date.now() - 864e5), n: 2 }, { date: new Date(), n: 5 }], '말');  // the part itself: the mock's notes are older than the run
    return { busiest: part.querySelector('.form-said').textContent, levels: [...part.querySelectorAll('.act')].map((a) => a.dataset.level).join(),
             act: said('.widget[data-widget=recent] .form'), ends: [...document.querySelectorAll('.widget[data-widget=recent] .form-ends span')].map((e) => e.textContent),
             strip: said('.widget[data-widget=upcoming]'), days: scale('.widget[data-widget=upcoming]'), month: said('.widget[data-widget=month]'), shades: scale('.widget[data-widget=month]'),
             legend: typeof site.legend === 'function', sizes: site.frame.sizes.length };
  });
  step('형식이 무엇을 보이는지 제 밑에 적는다: 흐름의 처음·오늘과 말(가장 많은 날의 수), 띠와 달의 농도 범례 (C61)', w10.act.includes('고친 노트') && w10.ends.length === 2 && w10.ends[1] === '오늘'
    && w10.busiest === '말 · 가장 많은 날 5' && w10.levels === '2,3'
    && w10.strip.includes('적음') && w10.strip.includes('많음') && w10.days.length === 3 && new Set(w10.days).size === 3
    && w10.month.includes('많은 날') && w10.shades.length === 3 && new Set(w10.shades).size === 3 && w10.legend, JSON.stringify(w10));
  const w10span = () => page.$eval(w9cell, (e) => [e.style.gridColumn, getComputedStyle(e.parentElement).gridTemplateColumns.split(' ').length, document.documentElement.scrollWidth <= document.documentElement.clientWidth]);
  const w10wide = await w10span();
  const w10view = page.viewportSize();
  await page.setViewportSize({ width: 700, height: w10view.height });
  await sleep(400);
  const w10narrow = await w10span();
  await page.setViewportSize(w10view);
  await sleep(400);
  const w10back = await w10span();
  step('큰 크기: 칸은 격자의 열 수를 넘지 않는다 — 좁아지면 있는 열을 다 쓰고 옆으로 넘치지 않으며, 넓어지면 제 크기다 (C64)', w10.sizes === 17 && w10wide[0] === `1 / span ${Math.min(8, w10wide[1])}` && w10wide[2]
    && w10narrow[1] < 8 && w10narrow[0] === `1 / span ${w10narrow[1]}` && w10narrow[2] && w10back[0] === w10wide[0], JSON.stringify([w10wide, w10narrow, w10back]));
  await w9menu(0, '설정…');
  await page.waitForSelector('dialog[open] select[name=form]');
  const w10forms = await page.$$eval('dialog[open] select[name=form] option', (os) => os.map((o) => o.textContent));
  await page.selectOption('dialog[open] select[name=form]', 'list');
  await page.click('dialog[open] button:text-is("저장")');
  await page.waitForFunction((sel) => document.querySelector(sel) && !document.querySelector(`${sel} .day-strip`) && document.querySelector(`${sel} .widget-head`).textContent.includes('목록만'), w9cell);
  step('모양을 설정으로 고른다: 목록만 고르면 띠와 그 범례가 빠지고 머리에 그 말이 선다 (C63)', w10forms.join() === '띠와 목록,목록만,띠만' && w9home()[0].params.form === 'list'
    && !(await page.$(`${w9cell} .form-scale`)), JSON.stringify([w10forms, w9home()]));
  const w10cal = await page.evaluate(async () => { const { api } = await import('/auth/static/site.js'); return api('/calendar/api/v1').post('/calendars', { name: '빈 캘린더' }); });
  mock.put('site', 'prefs', { ...w9Prefs, apps: ['calendar', 'vault'], homeCustomized: true, home: [{ app: 'calendar', widget: 'upcoming', params: { calendar: w10cal.id } }] });
  await open(page, `${BASE}/`, `${w9cell} .items-none`);
  const w10none = await page.$eval(`${w9cell} .items-none`, (e) => [e.textContent, e.querySelector('a')?.getAttribute('href'), e.querySelector('a')?.textContent]);
  step('빈 목록은 첫 항목으로 가는 길을 함께 적는다 (C62)', w10none[0].includes('일정이 없습니다') && w10none[1] === '/calendar' && w10none[2] === '일정 만들기', JSON.stringify(w10none));
  await page.evaluate(async (id) => { const { api } = await import('/auth/static/site.js'); await api('/calendar/api/v1').del(`/calendars/${id}`); }, w10cal.id);
  mock.put('site', 'prefs', w9Prefs);

  // (w11) the grid's unit and the icon tile (U23-3)
  const w11sel = '.widgets .widget[data-widget=recent]';
  mock.put('site', 'prefs', { ...w9Prefs, apps: ['calendar', 'vault'], homeCustomized: true,
                              home: [{ app: 'calendar', widget: 'launcher', at: { 8: [1, 1] } }, { app: 'vault', widget: 'recent', size: mock.sizes()[0].id, at: { 8: [2, 1] } }, { app: 'calendar', widget: 'today', size: mock.sizes()[1].id, at: { 8: [3, 1] } }] });
  await open(page, `${BASE}/`, '.widgets .widget.unit');
  await page.waitForSelector('.widgets .widget[data-widget=today] .widget-head');
  const w11 = await page.evaluate(async () => {
    const site = await import('/auth/static/site.js');
    const box = (e) => { const r = e.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; };
    const cells = [...document.querySelectorAll('.widgets > .widget')];
    return { grid: site.frame.grid, boxes: cells.map(box), unit: cells.map((c) => c.classList.contains('unit')),
             tiles: cells.filter((c) => c.classList.contains('unit')).map((c) => [c.querySelector('.launcher.tile a')?.getAttribute('href'), c.querySelector('.tile-name')?.textContent, !!c.querySelector('.widget-head'), !!c.querySelector('.app-icon')]),
             least: parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--cell')), columns: getComputedStyle(document.querySelector('.widgets')).gridTemplateColumns.split(' ').length, fits: document.documentElement.scrollWidth <= document.documentElement.clientWidth };
  });
  const w11share = (w11.boxes[0][0] * w11.boxes[0][1]) / (w11.boxes[2][0] * w11.boxes[2][1]);  // against a 1×1 cell, as tall as its size says whatever is in it
  step('격자의 단위는 칸의 반이고, 한 단위짜리는 앱의 표식과 그 아래 이름뿐이다 — 1×1 칸의 약 1/4 (U23-3)', w11.grid === 2 && w11.columns === 8 && w11.unit.join() === 'true,true,false'
    && JSON.stringify(w11.tiles) === JSON.stringify([['/calendar', '캘린더', false, true], ['/vault', '최근 노트', false, true]]) && w11share > .2 && w11share < .32 && w11.fits, JSON.stringify({ ...w11, share: w11share }));
  await page.hover(w11sel);
  await page.click(`${w11sel} .widget-tools button.more`);
  await page.waitForSelector('.menu[role=menu]');
  await pickItem(page, '넓게');
  await page.waitForSelector(`${w11sel} .widget-head`);
  step('아이콘은 칸의 메뉴에서 1×1 위젯이 된다', mock.get('site', 'prefs').home[1].size === mock.sizes()[1].id && !(await page.$(`${w11sel}.unit`)) && !!(await page.$(`${w11sel} .items, ${w11sel} .items-none`)), JSON.stringify(mock.get('site', 'prefs').home));
  await page.setViewportSize({ width: 390, height: w10view.height });
  await sleep(400);
  const w11phone = await page.$$eval('.widgets > .widget', (cs) => cs.map((c) => [c.style.gridColumn, Math.round(c.getBoundingClientRect().width)]));
  const w11row = await page.$eval('.widgets', (g) => [g.clientWidth, getComputedStyle(g).gridTemplateColumns.split(' ').length, document.documentElement.scrollWidth <= document.documentElement.clientWidth]);
  await page.setViewportSize(w10view);
  await sleep(400);
  step('좁은 창에서는 단위 둘이 한 줄이다 — 아이콘은 반 줄, 칸은 한 줄 전체, 옆으로 넘치지 않는다', w11row[1] === 2 && w11phone[0][0] === '1 / span 1' && w11phone[1][0] === '1 / span 2' && w11phone[2][0] === '1 / span 2'
    && Math.abs(w11phone[2][1] - w11row[0]) <= 1 && w11phone[0][1] < w11row[0] / 2 && w11row[2], JSON.stringify([w11phone, w11row]));
  // (w12) U36: a 4×2, a 1×1 and icons. The icons were put in the first row beside the 1×1; an icon put a unit down
  // stands in the second row, is there after a reload, and nothing is packed back up; a narrower window has places of its own
  const w12icon = '.widgets .widget[data-app=vault][data-widget=recent]';
  mock.put('site', 'prefs', { ...w9Prefs, apps: ['calendar', 'vault'], homeCustomized: true,
                              home: [{ app: 'calendar', widget: 'today', size: '1x1', at: { 8: [1, 1] } }, { app: 'calendar', widget: 'launcher', at: { 8: [3, 1] } }, { app: 'vault', widget: 'recent', size: mock.sizes()[0].id, at: { 8: [4, 1] } },
                                     { app: 'calendar', widget: 'upcoming', size: '4x2', at: { 8: [1, 3] } }] });
  await open(page, `${BASE}/`, w12icon);
  const w12at = () => page.$$eval('.widgets > .widget', (cs) => Object.fromEntries(cs.map((c) => [c.dataset.widget, [c.style.gridColumn, c.style.gridRow].join(' | ')])));
  const w12flow = await w12at();
  await page.focus(w12icon);
  await page.keyboard.press('Alt+ArrowDown');
  await sleep(300);
  const w12put = await w12at();
  await open(page, `${BASE}/`, w12icon);
  const w12kept = await w12at();
  step('1×1 옆 두 줄을 쓴다: 아이콘을 둘째 줄에 두면 거기 서고, 다시 열어도 그대로다 — 첫 줄로 눌리지 않는다 (U36)',
    w12flow.today === '1 / span 2 | 1 / span 2' && w12flow.launcher === '3 / span 1 | 1 / span 1' && w12flow.recent === '4 / span 1 | 1 / span 1' && w12flow.upcoming === '1 / span 8 | 3 / span 4'
    && w12put.recent === '4 / span 1 | 2 / span 1' && w12put.launcher === w12flow.launcher && w12put.today === w12flow.today && w12put.upcoming === w12flow.upcoming
    && JSON.stringify(w12kept) === JSON.stringify(w12put) && JSON.stringify(mock.get('site', 'prefs').home.map((p) => p.at)) === '[{"8":[1,1]},{"8":[3,1]},{"8":[4,2]},{"8":[1,3]}]',
    JSON.stringify([w12flow, w12put, w12kept, mock.get('site', 'prefs').home]));
  await page.setViewportSize({ width: 390, height: w10view.height });
  await sleep(400);
  const w12phone = await w12at();
  await page.setViewportSize(w10view);
  await sleep(400);
  step('다른 폭의 창은 제 자리를 따로 가진다: 좁은 창에서는 순서대로 흐르고, 넓은 창으로 돌아오면 둔 자리 그대로다 (U36)',
    w12phone.recent === '2 / span 1 | 3 / span 1' && w12phone.upcoming === '1 / span 2 | 4 / span 4' && JSON.stringify(await w12at()) === JSON.stringify(w12put), JSON.stringify([w12phone, await w12at()]));
  // and asked for, the gaps are filled: the four fill the grid, one a size larger, which is said and can be taken back;
  // put by hand after that, a cell drawn larger keeps the size it has there, and only there
  await page.click('.home-foot button:text-is("빈자리 채우기")');
  await page.waitForFunction(() => document.querySelector('.home-foot button').hidden);
  await sleep(300);
  const w12full = await whole(), w12grown = await page.$eval('.widgets .widget[data-widget=today]', (c) => c.dataset.size);
  await page.focus('.widgets .widget[data-widget=upcoming]');
  await page.keyboard.press('Alt+ArrowDown');
  await sleep(300);
  const w12own = mock.get('site', 'prefs').home.find((p) => p.widget === 'today'), w12after = await page.$eval('.widgets .widget[data-widget=today]', (c) => c.dataset.size);
  step('빈자리 채우기가 틈을 없앤다: 위젯을 한 크기 크게 그려서라도, 그 폭에서만 (U70)', w12full.taken >= w12full.n * w12full.rows - 2 && w12grown === '3x1' && w12after === '3x1' && w12own.size === '1x1' && JSON.stringify(w12own.at) === '{"8":[1,1,6,2]}', JSON.stringify([w12full, w12grown, w12own]));
  mock.put('site', 'prefs', w9Prefs);

  // (h) the theme: chosen in the settings, applied at once, kept as the cookie and in the account, survives a reload
  await open(page, `${BASE}/settings`, '.value');
  await page.waitForSelector('.settings-controls .review-setting select[name=review-key]');  // what an app lends comes after the page's own
  const heads = await texts(page, '.settings-controls > section > h2');
  step('설정은 모양·홈 배치·일반으로 나뉘고 테마는 미리보기와 함께 있으며, 그 아래에 앱이 빌려준 것(MCP: 리뷰 패널의 전문가 자리)이 선다 (frame §1.9)',
    heads.slice(0, 3).join() === '모양,홈 배치,일반' && heads.length === 4 && heads[3].startsWith('리뷰 패널의 전문가 자리')
    && !!(await page.$('section:has(.look-preview) select[name=theme]')), JSON.stringify(heads));
  // the expert's seat: a model on a key, as the mock says; choosing a chat keeps it at once and takes the key's rows away
  step('전문가 자리는 고른 키와 모델과 비용 한도로 그려진다', (await page.$eval('select[name=review-key]', (x) => x.value)) === 'gemini/main'
    && (await page.$eval('select[name=review-model]', (x) => x.value)) === 'gemini-flash' && (await page.$eval('#review-cost', (x) => x.value)) === '0.5');
  await page.click('.review-setting [data-row=review-expert] button:text-is("챗 자리 (기본)")');
  await page.waitForFunction(() => !document.querySelector('select[name=review-key]'));
  step('챗 자리를 고르면 곧 저장되고 키의 줄이 없어진다', !(await page.$('#review-cost')));
  const before = await bg(page);
  await page.selectOption('select[name=theme]', 'dark');
  await sleep(300);
  step('테마를 고르면 바로 바뀐다', (await theme(page)) === 'dark' && (await bg(page)) !== before, `${before} → ${await bg(page)}`);
  step('테마가 계정에 저장된다', mock.get('site', 'prefs').theme === 'dark');
  step("값이 기본이 아니면 '기본값'이 그 옆에 선다", (await texts(page, '.value button')).includes('기본값으로'));
  await page.reload({ waitUntil: 'networkidle' });
  await page.waitForSelector('.value');
  step('새로고침 뒤에도 어둡다(쿠키 → 첫 칠)', (await theme(page)) === 'dark' && (await page.evaluate(() => document.cookie.includes('theme=dark'))));
  await shot(page, 'h-dark');

  // (h2) the look (round 7, docs/frame.md §1.3): the colour, the corners, the type, the text size, the main page's columns, an image
  // under the page — the site file's choices as /me carries them, each kept with the account and put on at once as tokens on <html>
  const LOOK = JSON.parse(process.env.SITE_JSON).look;
  const prop = (name) => page.evaluate((n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim(), name);
  const chipsOf = (kind) => texts(page, `[data-look=${kind}] button`);
  const pickLook = async (kind, label) => { await page.click(`[data-look=${kind}] button:text-is("${label}")`); await sleep(300); await page.waitForSelector(`[data-look=${kind}]`); };
  const fontsOf = (kind) => page.$$(`[data-look=${kind}] button.font-choice`);
  step('모양 묶음: 사이트 파일이 선언한 색·색 묶음·모서리·글꼴(본문·제목·코드)·글자 크기·홈 칸 수와 배경 이미지 칸', (await chipsOf('palette')).length === LOOK.palette.length && (await chipsOf('colorset')).length === LOOK.colorset.length && (await chipsOf('corner')).length === LOOK.corner.length
    && (await fontsOf('type')).length === LOOK.type.length && (await fontsOf('heading')).length === LOOK.heading.length && (await fontsOf('mono')).length === LOOK.mono.length
    && (await chipsOf('size')).length === LOOK.size.length && (await chipsOf('columns')).length === LOOK.columns.length
    && !!(await page.$('input[name=image]')) && (await page.$$('[data-look=palette] .swatch')).length === LOOK.palette.length,
    JSON.stringify([await chipsOf('palette'), await chipsOf('size'), await chipsOf('columns')]));
  const ownAccent = await prop('--accent');
  const ownRadius = await prop('--radius');
  // the root size is the person's (16px as theme.css has it) and what the window's reach adds to it (docs/frame.md §1.6)
  const letterPx = async () => parseFloat(await page.evaluate(() => getComputedStyle(document.documentElement).fontSize));
  const ownRoot = await letterPx();
  const pal = LOOK.palette.find((c) => Object.keys(c.dark).length);
  await pickLook('palette', pal.label);
  step('색을 고르면 바로 그 팔레트의 토큰이 된다(어두운 테마 = dark 값)', (await prop('--accent')) === pal.dark.accent && (await prop('--accent-soft')) === pal.dark['accent-soft'], `${await prop('--accent')} vs ${pal.dark.accent}`);
  step('고른 모양은 계정에 남는다', mock.get('site', 'prefs').look.palette === pal.id, JSON.stringify(mock.get('site', 'prefs').look));
  await page.selectOption('select[name=theme]', 'light');
  await sleep(300);
  step('테마를 바꾸면 팔레트도 그 테마의 값이다', (await prop('--accent')) === pal.light.accent, await prop('--accent'));
  await page.selectOption('select[name=theme]', 'dark');
  await sleep(300);
  const corner = LOOK.corner.find((c) => c.tokens.radius);
  await pickLook('corner', corner.label);
  step('모서리: --radius 와 버튼·칸의 둥글기가 그 값이다', (await prop('--radius')) === corner.tokens.radius
    && (await page.$eval('main section .inline-field button', (b) => getComputedStyle(b).borderTopLeftRadius)) === corner.tokens['radius-s']
    && (await page.$eval('main section.card', (s) => getComputedStyle(s).borderTopLeftRadius)) === corner.tokens.radius,
    `${await prop('--radius')} ${await page.$eval('main section .inline-field button', (b) => getComputedStyle(b).borderTopLeftRadius)}`);
  const sheet = (id) => `${LOOK.fonts}${id}.css`;
  const linked = () => page.$$eval('link[data-look-font]', (ls) => ls.map((l) => l.getAttribute('href')).sort());
  const defaults = ['type', 'heading', 'mono'].flatMap((k) => LOOK[k][0].fonts).map(sheet).sort();
  step('기본 글꼴은 theme.css 가 앞에 둔 열린 글꼴(본문·제목·코드)을 불러온다', defaults.length === 3 && JSON.stringify(await linked()) === JSON.stringify(defaults), JSON.stringify(await linked()));
  const pickFont = async (kind, c) => {
    await page.click(`[data-look=${kind}] button.font-choice:has(.font-name:text-is("${c.label}"))`);
    await page.waitForFunction(() => !document.querySelector('.settings-controls').inert);
    await page.waitForSelector(`[data-look=${kind}] button.font-choice[aria-pressed=true]`);
  };
  const loaded = (family) => page.evaluate(async (f) => { await document.fonts.ready; return [...document.fonts].some((x) => x.family.replace(/"/g, '') === f && x.status === 'loaded'); }, family);
  const type = LOOK.type.find((c, i) => i > 0 && c.fonts.length === 1);  // not the first: theme.css's own, which loads its open font without tokens
  const typeFamily = type.tokens.sans.split(',')[0].replace(/"/g, '');
  await pickFont('type', type);
  step('본문 글꼴: 본문이 그 글꼴이고, 그 글꼴의 스타일시트만 붙고, 실제로 내려받아 쓴다', (await page.evaluate(() => getComputedStyle(document.body).fontFamily)).startsWith(type.tokens.sans.split(',')[0])
    && JSON.stringify(await linked()) === JSON.stringify([sheet(type.fonts[0]), ...defaults.filter((x) => !LOOK.type[0].fonts.map(sheet).includes(x))].sort())
    && (await loaded(typeFamily)) && mock.get('site', 'prefs').look.type === type.id,
    `${await page.evaluate(() => getComputedStyle(document.body).fontFamily)} ${JSON.stringify(await page.$$eval('link[data-look-font]', (ls) => ls.map((l) => l.getAttribute('href'))))}`);
  const heading = LOOK.heading.find((c) => c.group === 'display');
  await pickFont('heading', heading);
  step('제목 글꼴: 제목이 그 글꼴이고 본문은 그대로다', (await page.$eval('h1', (e) => getComputedStyle(e).fontFamily)).startsWith(heading.tokens.serif.split(',')[0])
    && (await page.evaluate(() => getComputedStyle(document.body).fontFamily)).startsWith(type.tokens.sans.split(',')[0])
    && (await linked()).includes(sheet(heading.fonts[0])) && !(await linked()).includes(sheet(LOOK.heading[0].fonts[0])) || false, await page.$eval('h1', (e) => getComputedStyle(e).fontFamily));
  const mono = LOOK.mono.find((c, i) => i > 0 && c.fonts.length === 1);
  await pickFont('mono', mono);
  step('코드 글꼴: --mono 가 그 글꼴이다', (await prop('--mono')).startsWith(mono.tokens.mono.split(',')[0]) && (await linked()).length === 3 && (await linked()).includes(sheet(mono.fonts[0])), await prop('--mono'));
  step('글꼴 고르기: 줄마다 그 글꼴로 쓰인 견본, 보이는 줄의 글꼴만 불러온다', (await page.$$eval('[data-look=type] .font-sample', (els) => new Set(els.map((e) => e.style.fontFamily)).size)) === new Set(LOOK.type.map((c) => c.tokens.sans ?? '')).size
    && (await page.$$('link[data-font-preview]')).length > 0 && (await page.$$('link[data-font-preview]')).length < LOOK.type.length + LOOK.heading.length + LOOK.mono.length);
  await page.$eval('[data-look=type]', (e) => e.scrollIntoView());
  await shot(page, 'h-fonts');
  const size = LOOK.size.find((c) => c.tokens['root-size']);
  await pickLook('size', size.label);
  step('글자 크기: 뿌리 글자 크기가 바뀌고 글이 따라 커지거나 작아진다', Math.abs(await letterPx() - ownRoot - 16 * (parseFloat(size.tokens['root-size']) / 100 - 1)) < .02,
    `${ownRoot} → ${await letterPx()}`);
  const n = LOOK.columns.find((x) => x >= 3);
  await pickLook('columns', `${n}칸`);
  step('홈 칸 수가 계정에 남는다', mock.get('site', 'prefs').look.columns === n);
  await page.fill('input[name=image]', 'javascript:alert(1)');
  await page.press('input[name=image]', 'Enter');
  await sleep(300);
  step('배경 이미지: 주소가 아닌 것은 받지 않는다', !mock.get('site', 'prefs').look.image && (await texts(page, '.toast.error')).length === 1);
  await page.fill('input[name=image]', '/e2e/look.png');
  await page.press('input[name=image]', 'Enter');
  await sleep(300);
  step('배경 이미지: 이 사이트의 주소(또는 https)는 페이지 밑에 깔린다', mock.get('site', 'prefs').look.image === '/e2e/look.png'
    && (await page.evaluate(() => getComputedStyle(document.body, '::before').backgroundImage)).includes('/e2e/look.png'), await page.evaluate(() => getComputedStyle(document.body, '::before').backgroundImage));
  await shot(page, 'h-look');
  await open(page, `${BASE}/`, '.widgets');
  step('홈은 고른 칸 수로 나뉜다 (격자는 그 칸마다 단위 둘)', (await page.$eval('.widgets-ruler', (g) => getComputedStyle(g).gridTemplateColumns.split(' ').length)) === n
    && (await page.$eval('.widgets', (g) => getComputedStyle(g).gridTemplateColumns.split(' ').length)) === n * mock.grid(), await page.$eval('.widgets', (g) => getComputedStyle(g).gridTemplateColumns));
  await shot(page, 'h-look-home');
  // before the first paint: a page with theme.js alone (no site.js, no pages) already wears the kept look
  await page.route(`${BASE}/prepaint`, (r) => r.fulfill({ status: 200, contentType: 'text/html; charset=utf-8',
    body: '<!doctype html><html><head><link rel="stylesheet" href="/auth/static/theme.css"><script src="/auth/static/theme.js"></script></head><body></body></html>' }));
  await page.goto(`${BASE}/prepaint`, { waitUntil: 'load' });
  step('theme.js 혼자서(site.js 없이, 첫 칠 전) 고른 모양을 이미 입힌다', (await prop('--accent')) === pal.dark.accent && (await prop('--radius')) === corner.tokens.radius
    && (await page.$$('link[data-look-font]')).length === 3, `${await prop('--accent')} ${await prop('--radius')}`);
  await open(page, BASE + '/settings', '#accent-hex');
  await page.fill('#accent-hex', '#abc');
  step('HEX 입력은 저장 전에 피커와 미리보기에 반영된다', (await page.inputValue('#accent-picker')) === '#aabbcc'
    && (await page.$eval('.look-sample-accent', el => getComputedStyle(el).backgroundColor)) === 'rgb(170, 187, 204)'
    && !mock.get('site', 'prefs').look.accent);
  await page.press('#accent-hex', 'Enter');
  await page.waitForFunction(() => JSON.parse(localStorage.getItem('prefs')).look.accent === '#aabbcc');
  await page.locator('#accent-picker').evaluate(el => {
    el.value = '#1e65c2'; el.dispatchEvent(new Event('input')); el.dispatchEvent(new Event('change'));
  });
  await page.waitForFunction(() => JSON.parse(localStorage.getItem('prefs')).look.accent === '#1e65c2');
  const setRange = async (id, value) => {
    await page.locator('#' + id).evaluate((el, v) => { el.value = v; el.dispatchEvent(new Event('input')); }, value);
    const output = await page.locator('output[for=' + id + ']').textContent();
    await page.locator('#' + id).evaluate(el => el.dispatchEvent(new Event('change')));
    await page.waitForFunction(([k,v]) => JSON.parse(localStorage.getItem('prefs')).look[k] === v, [id, value]);
    return output;
  };
  const radiusOutput = await setRange('radius', 0);
  await setRange('imageBlur', 12);
  await setRange('imageDim', 63);
  step('피커와 슬라이더가 계정에 저장되고 배경 필터는 배경층에만 적용된다', radiusOutput === '0%'
    && (await prop('--radius')) === '0px' && mock.get('site', 'prefs').look.accent === '#1e65c2'
    && (await page.evaluate(() => getComputedStyle(document.body, '::before').filter)) === 'blur(12px) brightness(0.37)'
    && (await page.evaluate(() => getComputedStyle(document.querySelector('main')).filter)) === 'none');
  const contrast = () => page.$eval('.look-sample-accent', el => {
    const style = getComputedStyle(el);
    const lum = css => css.match(/[0-9.]+/g).map(Number).slice(0, 3).reduce((sum, c, i) => {
      c /= 255;
      return sum + [0.2126, 0.7152, 0.0722][i] * (c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4);
    }, 0);
    const [bright, dim] = [lum(style.color), lum(style.backgroundColor)].sort((a, b) => b - a);
    return (bright + .05) / (dim + .05);
  });
  const darkContrast = await contrast();
  await page.selectOption('select[name=theme]', 'light');
  await page.waitForFunction(() => document.documentElement.dataset.theme === 'light');
  step('사용자 지정 채움색과 글자의 대비는 밝은·어두운 테마에서 4.5:1 이상이다',
    darkContrast >= 4.5 && (await contrast()) >= 4.5 && (await prop('--accent-fill')) === '#1e65c2');
  await page.selectOption('select[name=theme]', 'dark');
  await page.waitForFunction(() => document.documentElement.dataset.theme === 'dark');
  await page.goto(BASE + '/prepaint', { waitUntil: 'load' });
  step('직접 설정도 새로고침 첫 칠부터 적용된다', (await prop('--accent-fill')) === '#1e65c2'
    && (await prop('--radius')) === '0px' && (await prop('--page-blur')) === '12px' && (await prop('--page-dim')) === '63%');
  await page.unroute(`${BASE}/prepaint`);
  await open(page, `${BASE}/settings`, '[data-look=palette]');
  await page.click('.value:has([data-look=palette]) button.link');
  await sleep(300);
  step("'기본값'은 theme.css 의 제 색으로 돌린다", (await prop('--accent')) === ownAccent && !('palette' in mock.get('site', 'prefs').look), `${await prop('--accent')} vs ${ownAccent}`);
  // Exercise the reset through the real control, preserving the independent home layout.
  await page.click('button:text-is("모양을 기본값으로")');
  await page.waitForFunction(() => document.querySelector('select[name=theme]').value === 'auto');
  step('모양 초기화는 테마와 모양을 되돌리고 홈 칸 수는 유지한다', (await prop('--radius')) === ownRadius
    && Math.abs(await letterPx() - ownRoot) < .02 && JSON.stringify(await linked()) === JSON.stringify(defaults)
    && mock.get('site', 'prefs').theme === 'auto' && JSON.stringify(mock.get('site', 'prefs').look) === JSON.stringify({ columns: n }));
  await page.click('[data-look=columns] button:text-is("자동")');
  await page.waitForFunction(() => !JSON.parse(localStorage.getItem('look')).both['home-grid']);
  await page.selectOption('select[name=theme]', 'dark');
  await page.waitForFunction(() => document.documentElement.dataset.theme === 'dark');
  const check = await ctx.newPage();
  await check.setViewportSize({ width: 360, height: 800 });
  await open(check, BASE + '/settings', '.look-preview');
  step('모바일에서도 모양 설정이 화면 너비에 맞는다', await check.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth));
  await check.route(BASE + '/apps/site/api/store/prefs', route => route.request().method() === 'PUT'
    ? route.fulfill({ status: 503 }) : route.fallback());
  await check.selectOption('select[name=theme]', 'light');
  await check.waitForSelector('.toast.error');
  step('저장 실패 시 테마·선택·브라우저 캐시가 마지막 저장값을 유지한다', (await theme(check)) === 'dark'
    && (await check.inputValue('select[name=theme]')) === 'dark' && mock.get('site', 'prefs').theme === 'dark'
    && (await check.evaluate(() => JSON.parse(localStorage.getItem('prefs')).theme)) === 'dark');
  await check.unroute(BASE + '/apps/site/api/store/prefs');
  await check.route(BASE + '/invalid-image', route => route.fulfill({ status: 200, body: 'not an image' }));
  await check.fill('input[name=image]', '/invalid-image');
  await check.press('input[name=image]', 'Enter');
  await check.waitForFunction(() => document.querySelector('.toast.error')?.textContent.includes('배경 이미지를 불러올 수 없습니다'));
  step('이미지가 아닌 응답을 거부하고 주소 입력은 보존한다', !mock.get('site', 'prefs').look.image
    && (await check.inputValue('input[name=image]')) === '/invalid-image');
  const savedHome = mock.get('site', 'prefs');
  mock.put('site', 'prefs', { ...savedHome, home: [{ app: savedHome.apps[0], widget: 'launcher' }] });
  await open(check, BASE + '/', '.widgets .widget');
  await check.focus('.widgets .widget');
  await check.keyboard.press('Delete');
  await check.waitForFunction(() => !document.querySelector('.widgets .widget'));
  await open(check, BASE + '/', '.home-foot .add-widget');
  step('마지막 위젯을 빼면 다시 열어도 홈이 비어 있다', (await cells(check)).length === 0
    && mock.get('site', 'prefs').homeCustomized === true);
  mock.put('site', 'prefs', savedHome);
  await check.close();

  // (i) an app's own page: the same frame (header with the apps that are on, the theme) from site.js
  await open(page, `${BASE}/apps/eq-sandbox/`, 'body > header details.me');
  step('앱 페이지도 같은 테마다', (await theme(page)) === 'dark');
  step('앱 페이지의 헤더도 같은 프레임이다(켠 앱 넷·이름 메뉴)', (await navApps(page)).length === 4 && !!(await page.$('header details.me')), JSON.stringify(await navApps(page)));

  // (j) a new browser: the account's theme and apps arrive with load(), without the cookie
  const ctx2 = await browser.newContext({ viewport: { width: 1100, height: 820 }, locale: 'ko-KR' });
  await mock.install(ctx2);
  const page2 = await ctx2.newPage();
  watch(page2);
  await open(page2, `${BASE}/`, '.widgets');
  step('새 브라우저도 계정의 테마와 배치를 받는다', (await theme(page2)) === 'dark' && (await cells(page2)).length === 8, `${await theme(page2)} ${JSON.stringify(await cells(page2))}`);
  await ctx2.close();

  // (k) an older account: hidden/order become the apps that are on
  mock.reset();
  mock.put('site', 'prefs', { lang: 'auto', start: '/', order: ['agents', 'eq-sandbox'], hidden: ['wordgen', 'projects', 'calendar', 'vault', 'smb'], seen: ['eq-sandbox', 'wordgen', 'agents'] });
  const ctx3 = await browser.newContext({ viewport: { width: 1100, height: 820 }, locale: 'ko-KR' });
  await mock.install(ctx3);
  const page3 = await ctx3.newPage();
  watch(page3);
  await open(page3, `${BASE}/`, '.widgets');
  step('옛 계정은 보이던 앱이 켜진 채 깨어난다', JSON.stringify(await cells(page3)) === '["agents/launcher","eq-sandbox/launcher","todo/launcher"]', JSON.stringify(await cells(page3)));
  await ctx3.close();

  // (l) signed out: the main page sends the visitor straight to the sign-in page (next=/), drawing nothing of its own
  mock.signOut();
  const ctx4 = await browser.newContext({ viewport: { width: 1100, height: 820 }, locale: 'ko-KR' });
  await mock.install(ctx4);
  await ctx4.route((u) => u.pathname === '/auth/login', (r) => r.fulfill({ status: 200, contentType: 'text/html', body: '<!doctype html><title>login</title><h1>로그인</h1>' }));
  const page4 = await ctx4.newPage();
  watch(page4);
  await page4.goto(`${BASE}/`);
  const landed = await page4.waitForURL((u) => u.pathname === '/auth/login', { timeout: 5000 }).then(() => new URL(page4.url()), () => null);
  step('로그아웃 상태로 홈을 열면 바로 로그인 화면으로 간다(next=/)', !!landed && landed.searchParams.get('next') === '/' && (await page4.$$('.widgets .widget')).length === 0, page4.url());
  await ctx4.close();

  // (n) a phone: the apps' bar is one line, the rest under '⋯' with the bar's editor; the notes page shows the note first
  mock.reset();
  for (let i = 1; i <= 6; i++) {
    mock.addCard({ id: `x${i}`, title: `도구 ${i}`, description: '', about: '', tags: [], code: '', icon: '🔧', href: `/app/x${i}`, optional: true, default: true, links: [], widgets: [] });
  }
  const ctx6 = await browser.newContext({ viewport: { width: 390, height: 844 }, locale: 'ko-KR', hasTouch: true });
  await mock.install(ctx6);
  const mp = await ctx6.newPage();
  watch(mp);
  mock.put('site', 'prefs', { apps: ['projects', 'calendar', 'vault', 'agents', 'x1', 'x2', 'x3', 'x4', 'x5', 'x6'], home: [] });
  await open(mp, `${BASE}/apps`, 'header .app-bar');
  await sleep(300);
  const barOf = () => mp.$eval('header .app-bar', (b) => {
    const kids = [...b.children].filter((k) => !k.hidden && k.getBoundingClientRect().width > 0);
    const tops = kids.map((k) => Math.round(k.getBoundingClientRect().top));
    const head = document.querySelector('body > header').getBoundingClientRect();
    return { n: kids.length, oneLine: Math.max(...tops) - Math.min(...tops) < 8, fits: b.scrollWidth <= b.clientWidth + 1,
             hidden: [...b.children].filter((k) => k.hidden).length, inside: head.right <= document.documentElement.clientWidth + 1 };
  });
  const bar = await barOf();
  step('폰 너비에서 앱 바는 한 줄이고 화면 안에 들며, 들어가지 못한 앱은 ⋯ 아래로 간다', bar.oneLine && bar.fits && bar.inside && bar.hidden > 0, JSON.stringify(bar));
  await mp.tap('header details.me > summary');  // a finger opens a header menu, and it stays open
  await sleep(200);
  const meOpen = !!(await mp.$('header details.me[open]'));
  await mp.tap('header details.nav-more > summary');
  await mp.waitForSelector('header details.nav-more[open] > div');
  step('손가락으로 누른 머리글 메뉴는 열린 채 남는다', meOpen && !(await mp.$('header details.me[open]')));
  const moreItems = await texts(mp, 'header details.nav-more[open] > div a, header details.nav-more[open] > div button');
  step('⋯ 는 바에 없는 앱과 앱 바 편집 · 앱 가게를 보인다', moreItems.includes('🔧도구 6') || moreItems.includes('도구 6') ? moreItems.includes('앱 바 편집…') && moreItems.includes('앱 가게') : false, JSON.stringify(moreItems));
  // an app under '⋯' keeps its pages: beneath its name, the ones its name does not open (site-frame U55: no page reached only by the bar's list)
  const hiddenAgents = await mp.$eval('header .app-bar', (b) => [...b.children].some((k) => k.hidden && k.textContent.includes('에이전트')));
  step('⋯ 로 접힌 앱도 제 쪽들을 그 이름 아래에 보인다', hiddenAgents && (await texts(mp, 'header details.nav-more[open] > div a.sub')).join() === '승인,샌드박스,프리셋,파일',
    JSON.stringify([hiddenAgents, await texts(mp, 'header details.nav-more[open] > div a.sub')]));
  await mp.tap('header details.nav-more[open] button:text-is("앱 바 편집…")');
  await mp.waitForSelector('dialog[open] .bar-edit');
  await mp.press('dialog[open] .bar-edit li[data-app=x1] .grip', 'End');  // by keyboard here; carried by hand: sort.js
  await mp.press('dialog[open] .bar-edit li[data-app=vault] .grip', 'ArrowUp');
  await mp.click('dialog[open] button[type=submit]');
  await mp.waitForFunction(() => !document.querySelector('dialog[open]'));
  await sleep(300);
  const saved = mock.get('site', 'prefs');
  step('앱 바 편집은 바에 둘 앱과 순서를 그 사람의 설정에 남기고 바를 다시 그린다',
    Array.isArray(saved.bar) && !saved.bar.includes('x1') && saved.bar.length === 9 && saved.apps.indexOf('vault') < saved.apps.indexOf('calendar')
      && (await navApps(mp))[0].endsWith('프로젝트') && (await navApps(mp))[1].endsWith('노트'), JSON.stringify([saved, await navApps(mp)]));
  await mp.setViewportSize({ width: 1280, height: 844 });
  await sleep(400);
  const wide = await barOf();
  step('넓은 창에서는 바에 둔 앱이 모두 한 줄에 선다', wide.oneLine && wide.hidden === 0 && wide.n === 10, JSON.stringify(wide));
  await mp.setViewportSize({ width: 390, height: 844 });
  await open(mp, `${BASE}/vault/v1/Ideas/Operators.md`, '.note-body');
  const sideShut = await mp.$eval('.vault-side', (s) => getComputedStyle(s).display === 'none');
  const noteTop = await mp.$eval('.note', (n) => n.getBoundingClientRect().top);
  await mp.click('.beside-toggle');
  const sideOpen = await mp.$eval('.vault-side', (s) => getComputedStyle(s).display !== 'none' && s.getBoundingClientRect().top < document.querySelector('.note').getBoundingClientRect().top);
  step('폰의 노트 화면은 글이 먼저이고, 목록을 누르면 볼트와 파일 나무가 글 위에 열린다', sideShut && noteTop < 400 && sideOpen, JSON.stringify({ sideShut, noteTop, sideOpen }));
  await shot(mp, 'n-phone-notes');
  await ctx6.close();

  // (o) a connection that drops: a reading is asked again by itself; one that stays down says so with a way to try again
  const ctx7 = await browser.newContext({ viewport: { width: 1180, height: 844 }, locale: 'ko-KR' });
  await mock.install(ctx7);
  const np = await ctx7.newPage();
  let drops = 0;
  const drop = (n) => { drops = n; };
  await np.route('**/board/api/v1/**', (r) => { if (drops > 0) { drops -= 1; return r.abort('connectionreset'); } return r.fallback(); });
  drop(1);
  await np.goto(`${BASE}/board`);
  await np.waitForSelector('.notice');
  step('끊긴 읽기는 저절로 다시 묻는다', drops === 0 && !!(await np.$('.notice')));
  drop(99);
  await np.goto(`${BASE}/board`);
  await np.waitForSelector('main button:text-is("다시 시도")', { timeout: 15000 });
  const said7 = (await texts(np, 'main'))[0];
  drop(0);
  await np.click('main button:text-is("다시 시도")');
  await np.waitForSelector('.notice');
  step('닿지 않으면 그렇게 말하고, 다시 시도가 그 쪽을 다시 연다', said7.includes('서버에 닿지 않습니다'), said7);
  await ctx7.close();

  step('페이지 오류 0', report.pageErrors.length === 0, report.pageErrors.join(' | '));
  step('콘솔 오류 0', report.consoleErrors.length === 0, report.consoleErrors.join(' | '));
  fs.writeFileSync(path.join(OUT, 'report.json'), JSON.stringify(report, null, 1));
  console.log(`\n${report.steps.filter((s) => s.ok).length}/${report.steps.length} ok`);
  await browser.close();
}

run().catch((e) => { console.error('exception:', e); report.failed.push(`exception: ${e}`); fs.writeFileSync(path.join(OUT, 'report.json'), JSON.stringify(report, null, 1)); process.exit(1); });
