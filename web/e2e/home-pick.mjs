// WP2/WP4: the empty home (what it is, what to do), the first-visit guide on '/', and the sheet of widgets
// (search, "more apps", a duplicate switched off, the settings dialog when the list changes underneath it or its
// choices cannot be read). The mock site in Chromium, as e2e.js; run by run.sh (exits 1 on the first failure).
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
const mock = require('./mock');

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const texts = (page, sel) => page.$$eval(sel, (els) => els.map((e) => e.textContent.trim()));
const cells = (page) => page.$$eval('.widgets .widget', (els) => els.map((e) => `${e.dataset.app}/${e.dataset.widget}`));
const results = [];
const step = (name, ok, extra = '') => { results.push([name, ok]); if (!ok) throw new Error(`${name} ${extra}`); };

const browser = await chromium.launch({ args: ['--no-sandbox'] });
try {
  const ctx = await browser.newContext({ locale: 'ko-KR', viewport: { width: 1280, height: 900 } });
  await mock.install(ctx);
  mock.reset();
  await ctx.route('https://fonts.googleapis.com/**', (route) => route.fulfill({ body: '', contentType: 'text/css' }));
  const page = await ctx.newPage();
  page.setDefaultTimeout(7000);
  const errors = [];
  page.on('pageerror', (e) => errors.push(String(e)));

  // ---- the empty home
  mock.put('site', 'prefs', { apps: [] });
  await page.goto(mock.ORIGIN + '/');
  await page.waitForSelector('.empty-home');
  step('빈 홈: 무엇인지 알려 주는 제목과 설명이 하나씩 있다', (await texts(page, '.empty-home h2')).length === 1 && (await page.$$('main p.empty-note')).length === 1
    && (await texts(page, 'main p.empty-note'))[0].includes('위젯'));
  step('빈 홈: 가게도 위젯 격자도 인사말도 없다', !(await page.$('.catalog')) && !(await page.$('.store-card')) && !(await page.$('.widgets')) && !(await page.$('.hero')));
  const starters = await texts(page, '.starters .starter strong');
  step('빈 홈: 켤 수 있는 앱이 바로 보인다 (켜기 버튼)', starters.length > 0 && starters.length <= 4 && (await page.$$('.starters .starter button')).length === starters.length, starters.join());
  step("빈 홈: 가게로 가는 주된 링크 '앱 추가' 하나", (await texts(page, 'main a.primary')).join() === '앱 추가' && (await page.$eval('main a.primary', (a) => a.getAttribute('href'))) === '/apps');
  // a starter turns the app on and the home fills in place
  await page.click('.starters .starter button >> nth=0');
  await page.waitForSelector('.widgets .widget');
  const kept = mock.get('site', 'prefs').apps;
  step('시작 앱의 켜기: 앱이 켜지고 그 위젯이 홈에 올라온다', kept.length >= 1 && (await cells(page)).length >= 1 && !(await page.$('.empty-home')), JSON.stringify(kept));
  // the link goes to the store
  mock.put('site', 'prefs', { apps: [] });
  await page.goto(mock.ORIGIN + '/');
  await page.click('main a.primary');
  await page.waitForURL('**/apps');
  step("'앱 추가' 는 스토어(/apps)로 간다", new URL(page.url()).pathname === '/apps');

  // ---- an app on, no widget on the home: a hint to the sheet
  mock.put('site', 'prefs', { apps: ['calendar'], home: [], homeCustomized: true });
  await page.goto(mock.ORIGIN + '/');
  await page.waitForSelector('.home-foot');  // the grid itself is empty: nothing of the person's is in it
  await page.waitForSelector('.add-hint:not([hidden])');
  step('앱은 켰는데 위젯이 없으면 위젯 고르기를 알려 준다', (await cells(page)).length === 0 && (await texts(page, '.add-hint'))[0].includes('위젯 고르기'));

  // ---- the first-visit guide on the home
  mock.put('site', 'prefs', { apps: ['calendar'], guides: [] });
  await page.goto(mock.ORIGIN + '/');
  const sheet = page.locator('.site-guide[open]');
  await sheet.waitFor();
  const stepCount = Number(/1 \/ (\d+)/.exec(await sheet.innerText())?.[1]);
  step('홈 첫 방문 안내는 세 단계이고 위젯 고르기를 알려 준다', stepCount === 3, String(stepCount));
  await sheet.getByRole('button', { name: '다음', exact: true }).click();
  await sheet.getByRole('button', { name: '다음', exact: true }).click();
  step('마지막 단계가 위젯 고르기이다', /3 \/ 3/.test(await sheet.innerText()) && (await sheet.innerText()).includes('위젯 고르기'));
  await sheet.getByRole('button', { name: '시작하기', exact: true }).click();
  await page.waitForFunction(() => !document.querySelector('.site-guide'));
  step('안내를 마치면 다시 뜨지 않게 기록된다', (mock.get('site', 'prefs').guides ?? []).some((g) => g.startsWith('home')));
  await page.reload();
  await page.waitForSelector('.widgets');
  await sleep(300);
  step('다시 열어도 안내가 뜨지 않는다', !(await page.$('.site-guide')));

  // ---- the sheet of widgets
  mock.put('site', 'prefs', { apps: ['calendar', 'vault', 'projects'], home: [{ app: 'calendar', widget: 'upcoming' }] });
  await page.goto(mock.ORIGIN + '/');
  await page.waitForSelector('.widgets .widget');
  const open = async () => { await page.click('.home-foot button.add-widget'); await page.waitForSelector('dialog[open] .pick-row'); };
  const visible = () => page.$$eval('dialog[open] .pick-row', (rows) => rows.filter((r) => !r.hidden && r.offsetParent !== null).map((r) => `${r.dataset.app}/${r.dataset.widget}`));
  await open();
  const total = (await visible()).length;
  step('고르기: 입력칸이 있고 모든 행이 보인다', !!(await page.$('dialog[open] input.pick-search')) && total >= 4, String(total));
  await page.fill('dialog[open] input.pick-search', '태그');
  await sleep(150);
  const some = await visible();
  step('검색하면 맞는 행만 남는다', some.length >= 1 && some.length < total && some.includes('vault/tags'), JSON.stringify(some));
  await page.fill('dialog[open] input.pick-search', 'zzzz없는것');
  await sleep(150);
  step('맞는 것이 없으면 그렇다고 말한다', (await visible()).length === 0 && (await page.$$eval('dialog[open] .pick-list .empty-note', (e) => e.some((x) => !x.hidden))));
  await page.press('dialog[open] input.pick-search', 'Enter');
  step('검색창의 Enter 는 시트를 닫지 않는다', !!(await page.$('dialog[open]')));
  await page.fill('dialog[open] input.pick-search', '');
  await sleep(150);
  step('지우면 다시 모두 보인다', (await visible()).length === total);

  // a duplicate switched off removes one place only
  await page.click('dialog[open] .pick-row[data-app="calendar"][data-widget="upcoming"] button:text-is("하나 더")');
  await sleep(300);
  step('하나 더: 같은 위젯이 두 칸', mock.get('site', 'prefs').home.filter((p) => p.widget === 'upcoming').length === 2);
  await page.click('dialog[open] .pick-row[data-app="calendar"][data-widget="upcoming"] input');
  await sleep(300);
  const left = mock.get('site', 'prefs').home.filter((p) => p.widget === 'upcoming').length;
  step('스위치를 끄면 마지막 한 칸만 없어지고 나머지는 남는다', left === 1 && (await page.$eval('dialog[open] .pick-row[data-app="calendar"][data-widget="upcoming"] input', (i) => i.checked)), String(left));

  // "more apps" closes the sheet and goes to the store
  await page.click('dialog[open] .pick-foot button');
  await page.waitForURL('**/apps');
  await sleep(200);
  step("'앱 더 찾기' 는 시트를 닫고 스토어로 간다", new URL(page.url()).pathname === '/apps' && !(await page.$('dialog[open]')));

  // ---- the settings dialog
  const cell = '.widgets .widget[data-app=calendar][data-widget=upcoming]';
  const menu = async (n, label) => {
    await page.hover(`${cell} >> nth=${n}`);
    await page.click(`${cell} >> nth=${n} >> .widget-tools button.more`);
    await page.click(`.menu[role=menu] .menu-item:has(strong:text-is("${label}"))`);
  };
  mock.put('site', 'prefs', { apps: ['calendar'], home: [{ app: 'calendar', widget: 'upcoming' }, { app: 'calendar', widget: 'today' }] });
  await page.goto(mock.ORIGIN + '/');
  await page.waitForSelector(cell);
  // saving the settings changes that widget only (the mid-dialog removal guard is not driven here)
  await menu(0, '설정…');
  await page.waitForSelector('dialog[open] select[name=days]');
  step("설정에 '기본값으로' 가 있다", !!(await page.$('dialog[open] button:text-is("기본값으로")')));
  await page.selectOption('dialog[open] select[name=days]', '3');
  await page.click('dialog[open] button:text-is("저장")');
  await sleep(500);
  const after = mock.get('site', 'prefs').home;
  step('설정을 저장해도 다른 위젯은 그대로다', after.length === 2 && after[0].widget === 'upcoming' && after[0].params && after[1].widget === 'today' && !after[1].params, JSON.stringify(after));

  // the choices cannot be read (the site's api() answers [] for it): the dialog still opens
  mock.put('site', 'prefs', { apps: ['calendar'], home: [{ app: 'calendar', widget: 'upcoming' }] });
  await page.goto(mock.ORIGIN + '/');
  await page.waitForSelector(cell);
  await page.route('**/calendar/api/v1/calendars', (route) => route.fulfill({ status: 500, body: 'no', contentType: 'text/plain' }));
  await menu(0, '설정…');
  await page.waitForSelector('dialog[open] select[name=days]');
  step('목록을 읽지 못해도 설정 창은 열리고 다른 칸은 그대로다', (await page.$$('dialog[open] select[name=calendar] option')).length === 1 && !!(await page.$('dialog[open] select[name=days]')));
  await page.keyboard.press('Escape');
  await page.unroute('**/calendar/api/v1/calendars');

  step('페이지 오류가 없다', errors.length === 0, errors.join('|'));
  console.log(`home-pick: ${results.length} ok`);
} catch (e) {
  console.error('home-pick FAILED:', results.map((r) => r[0]).slice(-1)[0], '\n', e);
  process.exitCode = 1;
} finally {
  await browser.close();
}
