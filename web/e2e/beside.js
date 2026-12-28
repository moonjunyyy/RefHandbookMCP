// The list beside what is read (docs/frame.md R16): in the notes and the conversations it stays by the reader however far
// down the text they are, on a wide window and on a phone. In Chromium against the mock site (run.sh sets the roots).
// First line of the output: "beside: N steps, failed: M". Screenshots: out/beside-*.png.
const { chromium } = require('playwright');
const fs = require('fs');
const mock = require('./mock');

const BASE = mock.ORIGIN;
const lines = [], failed = [], errors = [];
const step = (name, ok, detail) => { lines.push(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' — ' + detail : ''}`); if (!ok) failed.push(name); };

(async () => {
  fs.mkdirSync('out', { recursive: true });
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, locale: 'ko-KR' });
  await mock.install(ctx);
  mock.reset();
  mock.put('site', 'prefs', { apps: ['vault'] });
  const long = (n) => `# ${n}\n\n` + Array.from({ length: 160 }, (_, i) => `${n}의 ${i + 1}번째 문단. 글이 길어지면 목록은 저만치 위에 남는다. 그래서 목록이 따라와야 한다.`).join('\n\n');
  const put = (p, text) => mock.files().set(p, { text, mtime: 1765000000 });
  put('Home.md', long('Home'));
  for (let i = 1; i <= 70; i++) put(`Note ${String(i).padStart(2, '0')}.md`, long(`Note ${i}`));
  const page = await ctx.newPage();
  page.on('pageerror', (e) => errors.push(String(e)));
  const box = (sel) => page.$eval(sel, (e) => { const r = e.getBoundingClientRect(); return { top: Math.round(r.top), bottom: Math.round(r.bottom), left: Math.round(r.left), right: Math.round(r.right), h: Math.round(r.height) }; });
  const down = async (y) => { await page.evaluate((v) => window.scrollTo(0, v), y); await page.waitForTimeout(120); };
  const at = () => page.evaluate(() => Math.round(window.scrollY));

  // a wide window: the list stands under the header, scrolls alone, and its search never leaves
  await page.goto(`${BASE}/vault/v1/Home.md`, { waitUntil: 'networkidle' });
  await down(3000);
  const head = await box('body > header'), side = await box('.vault-side'), search = await box('.vault-side input[type=search]');
  step('넓은 창: 글을 내려도 목록과 찾기가 머리글 아래에 그대로 있다', side.top >= head.bottom && side.top < head.bottom + 40 && side.bottom <= 800 && search.top > side.top && search.bottom < 300, JSON.stringify({ head, side, search }));
  const y0 = await at();
  await page.mouse.move(side.left + 60, side.bottom - 60);
  await page.mouse.wheel(0, 700);
  await page.waitForTimeout(200);
  step('… 목록만 굴러가고 글은 그 자리다', (await at()) === y0 && (await page.$eval('.beside-list', (e) => e.scrollTop)) > 300);
  await page.screenshot({ path: 'out/beside-wide.png' });
  await page.click('.vault-side li[data-path="Note 60.md"] > a').catch(() => {});
  await page.waitForFunction(() => document.querySelector('.note-head h1')?.textContent === 'Note 60');
  await page.waitForTimeout(200);
  const row = await box('.vault-side li.current > a'), list = await box('.beside-list');
  step('다른 노트를 고르면 그 노트의 처음부터 보이고, 목록은 고른 줄을 보인 채다', (await at()) === 0 && row.top >= list.top && row.bottom <= list.bottom, JSON.stringify([await at(), row, list]));
  await page.goto(`${BASE}/vault/v1/Note 66.md`, { waitUntil: 'networkidle' });
  await page.waitForTimeout(200);
  const row2 = await box('.vault-side li.current > a'), list2 = await box('.beside-list');
  step('주소로 연 노트도 목록에서 그 줄까지 내려가 있다', row2.top >= list2.top && row2.bottom <= list2.bottom, JSON.stringify([row2, list2]));

  // a phone: one button over the text; the list opens over it and closes where the reader was
  for (const [w, h, name] of [[390, 844, 'phone'], [700, 900, 'narrow']]) {
    await page.setViewportSize({ width: w, height: h });
    await page.goto(`${BASE}/vault/v1/Home.md`, { waitUntil: 'networkidle' });
    await down(4000);
    const bar = await page.$eval('body > header', (e) => Math.max(0, Math.round(e.getBoundingClientRect().bottom))), pill = await box('.beside-toggle'), y = await at();
    step(`${name}: 글을 내려도 목록 단추가 위에 떠 있다`, pill.top >= bar && pill.top < bar + 24 && pill.right < w * 0.7, JSON.stringify({ bar, pill }));
    const ground = await page.$eval('.beside-toggle', (e) => getComputedStyle(e).backgroundColor);
    step(`${name}: 단추 밑의 글이 비치지 않는다`, /^rgb\(/.test(ground), ground);
    const under = await page.evaluate((p) => document.elementFromPoint(p.right + 20, p.top + 10)?.closest('.note') !== null, pill);
    step(`${name}: 단추 옆의 글은 그대로 누를 수 있다`, under);
    await page.click('.beside-toggle');
    const open = await box('.vault-side');
    step(`${name}: 누르면 목록이 글 위에 겹쳐 펴지고 창 안에 든다`, open.top >= pill.bottom && open.bottom <= h && open.left >= 0 && open.right <= w && (await at()) === y, JSON.stringify({ open, y, now: await at() }));
    await page.screenshot({ path: `out/beside-${name}.png` });
    await page.keyboard.press('Escape');
    step(`${name}: Esc 로 닫으면 읽던 자리 그대로다`, !(await page.isVisible('.vault-side')) && (await at()) === y && (await page.evaluate(() => document.activeElement?.classList.contains('beside-toggle'))));
    await page.click('.beside-toggle');
    await page.mouse.click(w / 2, h - 20);
    step(`${name}: 바깥을 눌러도 닫힌다`, !(await page.isVisible('.vault-side')));
    await page.screenshot({ path: `out/beside-${name}-shut.png` });
    await page.click('.beside-toggle');
    await page.click('.vault-side li[data-path="Note 03.md"] > a');
    await page.waitForFunction(() => document.querySelector('.note-head h1')?.textContent === 'Note 03');
    await page.waitForTimeout(150);
    step(`${name}: 고르면 닫히고 그 노트의 처음이 보인다`, !(await page.isVisible('.vault-side')) && (await at()) === 0);
    await down(2000);
    await page.keyboard.press('/');
    step(`${name}: / 는 목록을 펴고 찾기로 간다`, await page.evaluate(() => document.activeElement?.matches('.vault-side input[type=search]')) && await page.isVisible('.vault-side'));
  }
  step('페이지 오류 없음', !errors.length, errors.join(' | ').slice(0, 300));
  await browser.close();
  console.log(`beside: ${lines.length} steps, failed: ${failed.length}`);
  console.log(lines.join('\n'));
  process.exit(failed.length ? 1 : 0);
})().catch((e) => { console.log(`beside: exception: ${e.message}`); console.log(lines.join('\n')); process.exit(1); });
