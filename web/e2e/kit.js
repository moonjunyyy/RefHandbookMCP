// What a screen test stands on: a page in Chromium before the mock site (mock.js), the steps it is counted by, and what went
// wrong on it that no step asked about. An app of a folder of its own is tried with it: apps/<id>/e2e/*.js (docs/apps.md
// "앱의 폴더"), each run by itself or by run.sh.
//
//   run('chat', async ({ page, step, … }) => { step('what holds', await …, 'what was seen'); })
//
// The first line of the output is "<name>: N steps, failed: M"; pictures go to out/ here.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const mock = require('./mock');

const OUT = path.join(__dirname, 'out');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function run(name, scenario, { width = 1280, height = 860, apps, prefs = {}, args = [] } = {}) {
  const lines = [], wrong = [];
  let failed = 0, provoked = 0;  // provoked: a status the scenario asks for on purpose, no error while it does
  const step = (what, ok, detail) => { lines.push(`${ok ? 'ok  ' : 'FAIL'} ${what}${detail ? ' — ' + detail : ''}`); if (!ok) failed += 1; };
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch({ args: ['--no-sandbox', ...args] });
  try {
    const ctx = await browser.newContext({ viewport: { width, height }, locale: 'ko-KR' });
    await mock.install(ctx);
    mock.reset();
    mock.put('site', 'prefs', { ...prefs, ...(apps ? { apps } : {}) });  // an account that has seen the pages' guides
    const watch = (page) => {
      page.on('pageerror', (e) => wrong.push(String(e)));
      page.on('console', (m) => { if (m.type() === 'error' && !(provoked && m.text().includes(String(provoked)))) wrong.push(m.text()); });
      page.on('response', (r) => { if (r.status() >= 400 && r.status() !== provoked) wrong.push(`${r.status()} ${r.url()}`); });
    };
    const on = (page) => ({  // what a scenario does on a page: on the first one by name, on another through on(…)
      open: async (url, sel) => { await page.goto(`${mock.ORIGIN}${url}`, { waitUntil: 'networkidle' }); if (sel) await page.waitForSelector(sel); await sleep(150); },
      texts: (sel) => page.$$eval(sel, (els) => els.map((e) => e.textContent.trim())),
      box: (sel) => page.$eval(sel, (e) => { const r = e.getBoundingClientRect(); return { top: Math.round(r.top), bottom: Math.round(r.bottom), left: Math.round(r.left), right: Math.round(r.right), h: Math.round(r.height) }; }),
      menuItems: () => page.$$eval('.menu[role=menu] .menu-item strong', (els) => els.map((e) => e.textContent.trim())),
      menuOf: async (sel) => { await page.click(sel, { button: 'right' }); await page.waitForSelector('.menu[role=menu]'); },
      pick: async (label) => { await page.click(`.menu[role=menu] .menu-item:has(strong:text-is("${label}"))`); await sleep(300); },
      shot: (as) => page.screenshot({ path: path.join(OUT, `${name}-${as}.png`), fullPage: true }),
    });
    const page = await ctx.newPage();
    watch(page);
    await scenario({ browser, ctx, page, step, sleep, mock, watch, on, ...on(page), BASE: mock.ORIGIN, provoke: (status) => { provoked = status; } });
    step('페이지 오류도 콘솔 오류도 없다', wrong.length === 0, wrong.join(' | ').slice(0, 400));
  } catch (e) { step('예외', false, `${String(e.stack || e).slice(0, 700)}${wrong.length ? ` · on the page: ${wrong.join(' | ').slice(0, 700)}` : ''}`); }
  await browser.close();
  console.log(`${name}: ${lines.length} steps, failed: ${failed}`);
  console.log(lines.join('\n'));
  process.exit(failed ? 1 : 0);
}

module.exports = { run };
