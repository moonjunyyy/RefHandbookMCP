// The main page's widgets (web/frame/widgets.ts, docs/frame.md §4), in Chromium against the mock site: a widget whose
// data fails to load says so and offers "다시 시도", which draws it again; the observers a cell holds are let go when
// the cell is removed (redrawn pages do not pile them up); coming back to a page left for over a minute draws the
// widgets again, coming back at once does not.
// First line of the output: "home widgets: N steps, failed: M".
import { createRequire } from 'module';
const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
const mock = require('./mock');

const BASE = mock.ORIGIN;
const lines = [], failed = [], errors = [];
const step = (name, ok, detail) => { lines.push(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' — ' + detail : ''}`); if (!ok) failed.push(name); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
// the cells are drawn (no "loading" left in them) — after a beat for a request to have begun
const settle = async (page) => { await sleep(150); await page.waitForFunction(() => !document.querySelector('.widgets .widget [role=status]'), null, { timeout: 5000 }).catch(() => {}); };
const TAGS = '**/vault/api/v1/vaults/*/tags*';

// the page's clock and visibility are the test's: window.__vis is 'visible' or 'hidden', window.__skew milliseconds added to Date.now;
// the observers are counted as built less disconnected
const INIT = () => {
  window.__vis = 'visible'; window.__skew = 0;
  Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => window.__vis });
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => window.__vis === 'hidden' });
  const now = Date.now.bind(Date);
  Date.now = () => now() + window.__skew;
  window.__live = { ResizeObserver: 0, MutationObserver: 0 };
  for (const name of ['ResizeObserver', 'MutationObserver']) {
    const Orig = window[name];
    window[name] = class extends Orig {
      constructor(cb) { super(cb); this.__on = true; window.__live[name]++; }
      disconnect() { if (this.__on) { this.__on = false; window.__live[name]--; } super.disconnect(); }
    };
  }
};

const run = async () => {
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  const ctx = await browser.newContext({ viewport: { width: 1100, height: 820 }, locale: 'ko-KR' });
  await mock.install(ctx);
  mock.put('site', 'prefs', { apps: ['vault', 'calendar'], home: [{ app: 'vault', widget: 'tags' }] });
  await ctx.addInitScript(INIT);
  const page = await ctx.newPage();
  page.on('pageerror', (e) => errors.push(String(e)));
  let tagCalls = 0, fail = true;
  await page.route(TAGS, (route) => {
    if (route.request().method() !== 'GET') return route.fallback();
    tagCalls++;
    if (fail) return route.fulfill({ status: 500, contentType: 'application/json', body: '{"detail":"boom"}' });
    return route.fallback();
  });
  await page.goto(BASE + '/', { waitUntil: 'networkidle' });
  await page.waitForSelector('.widgets .widget');

  // 1. the load fails: the cell says so, with the way to try again
  await page.waitForSelector('.widget-failed', { timeout: 5000 }).catch(() => {});
  const failedBox = await page.$('.widget .widget-failed');
  step('a failed load is said in the cell', !!failedBox);
  const text = failedBox ? await failedBox.innerText() : '';
  step('it says it could not load', text.includes('불러오지 못했습니다.'), text.replace(/\n/g, ' / '));
  const retry = page.locator('.widget-failed button', { hasText: '다시 시도' });
  step('and offers 다시 시도', await retry.count() === 1 && await retry.isVisible());
  step('no script error on failure', errors.length === 0, errors.join(' | '));

  // 2. trying again, the service back: the cell is drawn
  fail = false;
  const before = tagCalls;
  await retry.click();
  await settle(page);
  step('trying again asks again', tagCalls > before, `${before} → ${tagCalls}`);
  step('the failure note is gone', await page.$('.widget-failed') === null);
  step('the widget is drawn', await page.$('.widgets .widget :is(.bars, .bar, li, a, canvas, svg)') !== null);
  step('nothing is left loading', await page.locator('.widgets .widget [role=status]').count() === 0);

  // 3. a refresh that fails keeps what is shown (the data of a moment ago is better than none)
  fail = true;
  const failing = tagCalls;
  await page.evaluate(() => { window.__vis = 'hidden'; document.dispatchEvent(new Event('visibilitychange')); window.__skew += 120_000; window.__vis = 'visible'; document.dispatchEvent(new Event('visibilitychange')); });
  await settle(page);
  step('a refresh asks again', tagCalls === failing + 1, `${failing} → ${tagCalls}`);
  step('a refresh that fails leaves the drawn cell as it was', await page.$('.widget-failed') === null && await page.$('.widgets .widget .bars, .widgets .widget [role=img], .widgets .widget a') !== null);
  fail = false;

  // 4. refresh on coming back
  await sleep(300);
  let n = tagCalls;
  await page.evaluate(() => { window.__vis = 'hidden'; document.dispatchEvent(new Event('visibilitychange')); window.__vis = 'visible'; document.dispatchEvent(new Event('visibilitychange')); });
  await sleep(600);
  step('coming back at once draws nothing again', tagCalls === n, `${n} → ${tagCalls}`);
  n = tagCalls;
  await page.evaluate(() => { window.__vis = 'hidden'; document.dispatchEvent(new Event('visibilitychange')); window.__skew += 90_000; window.__vis = 'visible'; document.dispatchEvent(new Event('visibilitychange')); });
  await sleep(800);
  step('coming back after a minute draws it again', tagCalls === n + 1, `${n} → ${tagCalls}`);
  n = tagCalls;
  await page.evaluate(() => { window.__vis = 'hidden'; document.dispatchEvent(new Event('visibilitychange')); window.__skew += 90_000; document.dispatchEvent(new Event('visibilitychange')); });
  await sleep(600);
  step('staying hidden draws nothing', tagCalls === n, `${n} → ${tagCalls}`);
  await page.evaluate(() => { window.__vis = 'visible'; document.dispatchEvent(new Event('visibilitychange')); });
  await sleep(600);
  step('an unfailing refresh keeps the cell drawn', await page.$('.widget-failed') === null && await page.locator('.widgets .widget').count() >= 1);

  // 5. the observers: redrawing the page again and again does not make them pile up
  await page.setViewportSize({ width: 1100, height: 820 }); await sleep(300);
  const homes = [
    [{ app: 'vault', widget: 'tags' }],
    [{ app: 'vault', widget: 'tags' }, { app: 'vault', widget: 'recent' }],
    [{ app: 'vault', widget: 'recent' }],
    [],
  ];
  for (let i = 0; i < 24; i++) {
    mock.put('site', 'prefs', { apps: ['vault', 'calendar'], home: homes[i % homes.length] });
    await page.setViewportSize({ width: i % 2 ? 1100 : 420 + (i % 5) * 30, height: 820 });
    await page.reload({ waitUntil: 'networkidle' }).catch(() => {});
  }
  const after = await page.evaluate(() => ({ ...window.__live }));
  step('observers after reloads stay few', after.ResizeObserver < 20 && after.MutationObserver < 20, JSON.stringify(after));

  // the same page redrawn in place (no reload): widths that change the columns, widgets taken away and put back
  mock.put('site', 'prefs', { apps: ['vault', 'calendar'], home: [{ app: 'vault', widget: 'tags' }] });
  await page.setViewportSize({ width: 1100, height: 820 });
  await page.reload({ waitUntil: 'networkidle' });
  await page.waitForSelector('.widgets .widget');
  await sleep(500);
  const one = await page.evaluate(() => ({ ...window.__live }));
  const cells = await page.locator('.widgets .widget').count();
  for (let i = 0; i < 20; i++) {
    await page.setViewportSize({ width: i % 2 ? 1100 : 360, height: 820 });
    await sleep(120);
  }
  await page.setViewportSize({ width: 1100, height: 820 });
  await sleep(500);
  const two = await page.evaluate(() => ({ ...window.__live }));
  step('the cell is kept as the page is resized', await page.locator('.widgets .widget').count() === cells, `${cells} cells`);
  step('resizing the page does not pile the observers up', two.ResizeObserver <= one.ResizeObserver + 1 && two.MutationObserver <= one.MutationObserver + 1, `${JSON.stringify(one)} → ${JSON.stringify(two)}`);
  step('no script error', errors.length === 0, errors.join(' | '));
  await browser.close();
};

await run().catch((e) => { step('exception', false, String(e && e.stack || e)); });
console.log(`home widgets: ${lines.length} steps, failed: ${failed.length}`);
for (const l of lines) console.log(l);
process.exit(failed.length ? 1 : 0);
