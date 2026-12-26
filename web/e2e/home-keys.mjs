// The main page by keyboard, screen reader, touch and reduced motion (docs/frame.md §home; web/src/pages/home.ts):
// a focused cell moves with Alt+arrows and is said aloud, Delete takes it off (Backspace does not), every change is
// offered back (the toast, Ctrl+Z), the grid's menu returns to the standard layout, a narrower grid says so, a touch
// screen shows the cell's tools and sizes them to a finger, and no animation runs when motion is reduced.
// Run by run.sh; exits 1 on the first case that does not hold.
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
const mock = require('./mock');

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let bad = 0;
const step = (name, ok, detail = '') => { console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${ok ? '' : ` — ${detail}`}`); if (!ok) bad++; };
const APPS = ['projects', 'calendar', 'vault'];

const open = async (browser, opts = {}) => {
  const ctx = await browser.newContext({ viewport: { width: 1100, height: 820 }, locale: 'ko-KR', ...opts });
  await mock.install(ctx);
  mock.reset();
  mock.put('site', 'prefs', { apps: APPS });
  const page = await ctx.newPage();
  await page.goto(mock.ORIGIN + '/', { waitUntil: 'networkidle' });
  await page.waitForSelector('.widgets article.widget[data-app]');
  return { ctx, page };
};
const cell = (page, i = 0) => page.locator('.widgets article.widget[data-app][tabindex="0"]').nth(i);
const said = (page) => page.locator('.sr-only[role=status]');
const prefsHome = () => mock.get('site', 'prefs').home;
const toast = (page) => page.locator('.toast');
const hasUndo = async (page) => (await toast(page).count()) > 0 && /되돌리기/.test(await toast(page).first().innerText());
const placeOf = (page) => cell(page).evaluate((el) => `${el.style.gridColumnStart}/${el.style.gridRowStart}/${el.style.gridColumnEnd}/${el.style.gridRowEnd}/${Math.round(el.getBoundingClientRect().left)}/${Math.round(el.getBoundingClientRect().top)}`);

const browser = await chromium.launch({ args: ['--no-sandbox'] });
try {
  // --- keyboard + screen reader ---
  {
    const { ctx, page } = await open(browser);
    step('main 에 제목(h1)이 있다(스크린리더용)', (await page.locator('main h1').count()) === 1 && (await page.locator('main h1.sr-only').count()) === 1);
    const first = cell(page);
    step('칸은 키보드로 닿고 안내문에 이어진다', (await first.getAttribute('aria-describedby')) === 'home-hint' && (await page.locator('#home-hint').count()) === 1
      && /Alt/.test(await page.locator('#home-hint').innerText()));
    await first.focus();
    const before = await placeOf(page);
    await page.keyboard.press('Alt+ArrowRight');
    await sleep(400);
    const after = await placeOf(page);
    step('Alt+→ 로 칸이 옮겨진다', before !== after, `${before} → ${after}`);
    const msg = await said(page).innerText();
    step('옮긴 자리를 소리 내어 알려 준다(열·행)', /열/.test(msg) && /행/.test(msg), msg);
    step('옮기면 되돌리기가 함께 뜬다', await hasUndo(page));
    await page.keyboard.press('Control+z');
    await sleep(400);
    step('Ctrl+Z 가 옮김을 되돌린다', (await placeOf(page)) === before, await placeOf(page));
    await ctx.close();
  }
  // --- Delete / Backspace / undo ---
  {
    const { ctx, page } = await open(browser);
    const count = () => page.locator('.widgets article.widget[data-app]').count();
    const n0 = await count();
    await cell(page).focus();
    await page.keyboard.press('Backspace');
    await sleep(400);
    step('Backspace 는 칸을 빼지 않는다', (await count()) === n0);
    await page.keyboard.press('Delete');
    await sleep(500);
    step('Delete 는 칸을 뺀다', (await count()) === n0 - 1, `${n0} → ${await count()}`);
    step('뺀 것은 소리로 알리고 되돌리기를 준다', (await said(page).innerText()).trim().length > 0 && await hasUndo(page));
    await toast(page).first().getByRole('button', { name: '되돌리기' }).click();
    await sleep(500);
    step('되돌리기를 누르면 칸이 돌아온다', (await count()) === n0, String(await count()));
    await page.keyboard.press('Delete');
    await sleep(400);
    step('다시 뺀 뒤 Ctrl+Z 로도 돌아온다', await (async () => { await page.keyboard.press('Control+z'); await sleep(500); return (await count()) === n0; })());
    await ctx.close();
  }
  // --- the grid's menu: reset the layout; per-width notice ---
  {
    const { ctx, page } = await open(browser);
    await cell(page).focus();
    await page.keyboard.press('Alt+ArrowRight');
    await sleep(500);
    await page.keyboard.press('Alt+ArrowDown');
    await sleep(500);
    const customized = JSON.stringify(prefsHome());
    step('옮기면 배치가 저장된다', Array.isArray(prefsHome()) && prefsHome().length > 0, customized);
    step('배치를 손댄 뒤에는 폭별 안내가 보인다', await page.locator('.widths-note').isVisible() && (await page.locator('.widths-note').innerText()).trim().length > 0);
    const moved = await placeOf(page);
    await page.locator('body').click({ position: { x: 5, y: 5 } });
    await page.keyboard.press('m');
    await page.waitForSelector('.menu[role=menu]');
    const reset = page.locator('.menu[role=menu] .menu-item:has(strong:text-is("기본 배치로 되돌리기"))');
    step("메뉴(m)에 '기본 배치로 되돌리기'가 있고 켜져 있다", (await reset.count()) === 1 && (await reset.isEnabled()));
    await reset.click();
    await sleep(600);
    step('초기화하면 저장된 배치가 비고 표준 배치로 돌아간다', !prefsHome() || prefsHome().length === 0, JSON.stringify(prefsHome()));
    step('초기화하면 폭별 안내가 사라진다', !(await page.locator('.widths-note').isVisible()));
    step('초기화도 되돌리기를 준다', await hasUndo(page));
    await toast(page).first().getByRole('button', { name: '되돌리기' }).click();
    await sleep(600);
    step('되돌리기 하면 손댄 배치가 돌아온다', JSON.stringify(prefsHome()) === customized && (await placeOf(page)) === moved, `${JSON.stringify(prefsHome())} ${await placeOf(page)}`);
    await page.locator('body').click({ position: { x: 5, y: 5 } });
    await page.keyboard.press('m');
    await page.waitForSelector('.menu[role=menu]');
    step('메뉴를 키보드로 닫을 수 있다', await (async () => { await page.keyboard.press('Escape'); await sleep(200); return (await page.locator('.menu[role=menu]').count()) === 0; })());
    // a fresh account: nothing is customized, so nothing to reset
    mock.reset();
    mock.put('site', 'prefs', { apps: APPS });
    await page.reload({ waitUntil: 'networkidle' });
    await page.waitForSelector('.widgets article.widget[data-app]');
    step('손대지 않은 홈에는 폭별 안내가 없다', !(await page.locator('.widths-note').isVisible()));
    await page.locator('body').click({ position: { x: 5, y: 5 } });
    await page.keyboard.press('m');
    await page.waitForSelector('.menu[role=menu]');
    step('손대지 않았으면 초기화 항목은 꺼져 있다', await page.locator('.menu[role=menu] .menu-item:has(strong:text-is("기본 배치로 되돌리기"))').isDisabled());
    await ctx.close();
  }
  // --- touch: tools are always shown and sized to a finger ---
  {
    const { ctx, page } = await open(browser, { viewport: { width: 820, height: 1000 }, hasTouch: true, isMobile: true });
    const coarse = await page.evaluate(() => matchMedia('(pointer: coarse)').matches);
    const tools = page.locator('.widgets article.widget[data-app] .widget-tools').first();
    if (!coarse || (await tools.count()) === 0) step('터치 화면(pointer: coarse)에서 칸의 도구가 있다', false, `coarse=${coarse} tools=${await tools.count()}`);
    else {
      const o = await tools.evaluate((el) => +getComputedStyle(el).opacity);
      step('터치 화면에서는 칸의 도구가 늘 보인다', o === 1, String(o));
      const sizes = await tools.locator('button').evaluateAll((bs) => bs.map((b) => { const r = b.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; }));
      step('터치 화면에서 도구 단추는 44px 이상이다', sizes.length > 0 && sizes.every(([w, h]) => w >= 44 && h >= 44), JSON.stringify(sizes));
    }
    await ctx.close();
  }
  // --- reduced motion: nothing animates ---
  {
    const { ctx, page } = await open(browser, { reducedMotion: 'reduce' });
    await cell(page).focus();
    await page.keyboard.press('Alt+ArrowRight');
    await page.waitForTimeout(30);
    const running = await page.evaluate(() => document.getAnimations().filter((a) => a.playState === 'running' && (a.effect?.getComputedTiming?.().duration ?? 0) > 1 && !(a.effect?.target?.closest?.('.sr-only'))).map((a) => a.animationName || a.transitionProperty || '?'));
    step('움직임 줄이기: 옮긴 뒤 돌고 있는 애니메이션이 없다', running.length === 0, JSON.stringify(running));
    await ctx.close();
  }
} catch (e) {
  console.log(`FAIL exception — ${e.stack || e}`);
  bad++;
} finally {
  await browser.close();
}
if (bad) { console.log(`home-keys: ${bad} failed`); process.exit(1); }
console.log('home-keys: all ok');
