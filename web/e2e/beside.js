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
  const deep = '100. Research/110. Gauge Observer Theory/113. Two Chains';
  for (let i = 1; i <= 40; i++) put(`${deep}/Chain Eq D${i} Round-trip Holonomy.md`, long(`사슬 방정식 D${i}`));
  put(`${deep}/untitled.md`, '제목 없이 시작하는 글.\n\n# 뒤에 오는 제목\n');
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

  // the way to the open note, by depth, in the side; over the text its title alone
  const toDeep = (name) => page.goto(`${BASE}/vault/v1/${encodeURI(`${deep}/${name}.md`)}`, { waitUntil: 'networkidle' });
  const way = () => page.$$eval('.way li > :is(a, button)', (xs) => xs.map((x) => ({ text: x.textContent.trim(), left: Math.round(x.querySelector('span').getBoundingClientRect().left), top: Math.round(x.getBoundingClientRect().top), here: x.hasAttribute('aria-current') })));
  await toDeep('Chain Eq D28 Round-trip Holonomy');
  const h1 = await page.$$eval('.note h1', (xs) => xs.map((x) => x.textContent));
  step('글 위에는 노트의 제목만, 한 번 선다', h1.length === 1 && h1[0] === '사슬 방정식 D28' && await page.title().then((x) => x.startsWith('Chain Eq D28')), JSON.stringify(h1));
  await down(3000);
  const steps = await way();
  step('경로는 왼쪽 상자에 한 단에 한 줄씩, 깊을수록 들어가 서고, 글을 내려도 보인다', steps.map((x) => x.text).join('|') === `Home|${deep.split('/').join('|')}|Chain Eq D28 Round-trip Holonomy`
    && steps.every((x, i) => !i || (x.left > steps[i - 1].left && x.top > steps[i - 1].top)) && steps[0].top > head.bottom && steps.at(-1).top < 420 && steps.map((x) => x.here).join() === 'false,false,false,false,true', JSON.stringify(steps));
  await page.screenshot({ path: 'out/beside-way.png' });
  await page.click('.way button:has(span:text-is("110. Gauge Observer Theory"))');
  await page.waitForTimeout(150);
  const dir = await box(`.vault-side details[data-dir="100. Research/110. Gauge Observer Theory"] > summary`), list3 = await box('.beside-list');
  step('경로의 폴더를 누르면 목록이 그 폴더로 가고, 글과 열린 노트의 표시는 그대로다', Math.abs(dir.top - list3.top) < 6 && (await at()) === 3000 && (await page.$eval('.vault-side li.current', (e) => e.dataset.path)).endsWith('D28 Round-trip Holonomy.md'), JSON.stringify([dir, list3, await at()]));
  await page.fill('.vault-side input[type=search]', 'Note 7');
  await page.waitForSelector('.vault-side ul.hits');
  step('글을 내린 채로 바로 찾는다', (await at()) === 3000);
  await page.click('.way button[aria-current]');
  await page.waitForTimeout(150);
  const row3 = await box('.vault-side li.current > a');
  step('찾던 중에 경로를 누르면 찾기를 비우고 목록의 그 줄로 간다', (await page.inputValue('.vault-side input[type=search]')) === '' && Math.abs(row3.top - list3.top) < 8, JSON.stringify([row3, list3]));

  // the two ends of the text, by the buttons and by the keys
  const ends = () => page.$$eval('.beside-end', (xs) => xs.map((x) => x.getAttribute('aria-disabled')).join());
  const full = () => page.evaluate(() => document.documentElement.scrollHeight - innerHeight);
  await page.click('.beside-end[aria-label="맨 아래"]'); await page.waitForTimeout(120);
  step('맨 아래로 간다', Math.abs((await at()) - (await full())) < 2 && (await ends()) === 'false,true', JSON.stringify([await at(), await full(), await ends()]));
  await page.click('.beside-end[aria-label="맨 위"]'); await page.waitForTimeout(120);
  step('맨 위로 간다', (await at()) === 0 && (await ends()) === 'true,false');
  await page.click(`.vault-side li[data-path="${deep}/Chain Eq D29 Round-trip Holonomy.md"] > a`);
  await page.waitForFunction(() => document.querySelector('.note-head h1')?.textContent === '사슬 방정식 D29');
  await page.waitForTimeout(150);
  const kept = await page.$eval('.beside-list', (e) => e.scrollTop);
  await page.keyboard.press('End'); await page.waitForTimeout(300);
  const low = await at();
  await page.keyboard.press('Home'); await page.waitForTimeout(300);
  step('목록에서 고른 뒤의 Home · End 키는 목록이 아니라 글을 움직인다', Math.abs(low - (await full())) < 2 && (await at()) === 0 && (await page.$eval('.beside-list', (e) => e.scrollTop)) === kept, JSON.stringify([low, await full(), await at(), kept]));
  await down(3000);
  await page.click('.way a:has-text("Home")');
  await page.waitForFunction(() => document.querySelector('.note-head h1')?.textContent === 'Home');
  await page.waitForTimeout(150);
  step('글을 내린 채로 Home 으로 가고, 그 처음부터 보인다', (await at()) === 0 && (await way()).map((x) => x.text).join() === 'Home' && new URL(page.url()).pathname === '/vault/v1/Home.md');
  await toDeep('untitled');
  step('제목으로 시작하지 않는 노트는 파일 이름으로 부르고, 뒤의 제목은 글에 남는다', (await page.$eval('.note-head h1', (e) => e.textContent)) === 'untitled' && (await page.$eval('.note-body h1', (e) => e.textContent)) === '뒤에 오는 제목');
  step('굴릴 것이 없는 글에는 두 끝이 없다', !(await page.isVisible('.beside-ends')));

  // a phone: a bar of buttons over the text; the list opens over it and closes where the reader was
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
    await page.waitForFunction(() => document.querySelector('.note-head h1')?.textContent === 'Note 3');
    await page.waitForTimeout(150);
    step(`${name}: 고르면 닫히고 그 노트의 처음이 보인다`, !(await page.isVisible('.vault-side')) && (await at()) === 0);
    await page.click('.beside-end[aria-label="맨 아래"]'); await page.waitForTimeout(120);
    const low2 = await at(), end2 = await full();
    await page.click('.beside-end[aria-label="맨 위"]'); await page.waitForTimeout(120);
    step(`${name}: 떠 있는 두 단추로 글의 양 끝을 오간다`, Math.abs(low2 - end2) < 2 && (await at()) === 0, JSON.stringify([low2, end2, await at()]));
    await toDeep('Chain Eq D28 Round-trip Holonomy');
    await down(2000);
    const says = await page.$eval('.beside-toggle', (e) => e.textContent.replace(/\s+/g, ' ').trim()), tg = await box('.beside-toggle'), en = await box('.beside-ends');
    step(`${name}: 단추가 노트가 있는 폴더를 말하고, 두 단추와 겹치지 않는다`, says === '☰ 목록 · 113. Two Chains' && tg.right <= en.left && en.right <= w, JSON.stringify([says, tg, en]));
    await page.click('.beside-toggle');
    step(`${name}: 편 목록에 경로가 있다`, (await way()).length === 5 && await page.isVisible('.way'));
    await page.screenshot({ path: `out/beside-${name}-way.png` });
    await page.keyboard.press('Escape');
    await page.keyboard.press('/');
    step(`${name}: / 는 목록을 펴고 찾기로 간다`, await page.evaluate(() => document.activeElement?.matches('.vault-side input[type=search]')) && await page.isVisible('.vault-side'));
  }
  // a conversation: what is sent is seen, and its answer; a reader gone back up stays there
  mock.put('site', 'prefs', {});
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto(`${BASE}/chat`, { waitUntil: 'networkidle' });
  const say = async (words, n) => {
    await page.fill('.chat-compose textarea', words);
    await page.press('.chat-compose textarea', 'Enter');
    return () => page.waitForFunction((k) => document.querySelectorAll('.chat-turn').length === k && !document.querySelector('.chat-turn[aria-busy]'), n);
  };
  for (let i = 1; i <= 5; i++) await (await say(`질문 ${i}\n`.repeat(10), 2 * i))();
  await page.waitForTimeout(300);
  await down(0);
  await (await say('마지막 질문', 12))();
  await page.waitForTimeout(300);
  const said = await box('.chat-turn:last-child'), pen = await box('.chat-compose');
  step('긴 대화에서 보내면 그 끝으로 가고, 답이 쓰는 칸 위에 다 보인다', Math.abs((await at()) - (await full())) < 2 && said.top > head.bottom && said.bottom <= pen.top + 1, JSON.stringify([await at(), await full(), said, pen]));
  step('쓰는 칸 뒤로 글이 비치지 않는다', await page.$eval('.chat-compose', (e) => { const c = getComputedStyle(e); return c.backdropFilter !== 'none' && !/, 0\)|transparent/.test(c.backgroundColor); }), await page.$eval('.chat-compose', (e) => getComputedStyle(e).backgroundColor));
  Object.assign(mock.chat(), { mode: 'slow', slowMs: 900 });
  const settled = await say('천천히', 14);
  await page.waitForSelector('.chat-turn[aria-busy]');
  await down(500);
  await settled();
  await page.waitForTimeout(300);
  step('답을 기다리며 위로 올려 읽으면 그 자리에 둔다', (await at()) === 500, String(await at()));
  await page.screenshot({ path: 'out/beside-chat.png' });
  step('대화의 상자에도 두 끝이 있다', await page.isVisible('.beside-end[aria-label="맨 아래"]'));
  step('페이지 오류 없음', !errors.length, errors.join(' | ').slice(0, 300));
  await browser.close();
  console.log(`beside: ${lines.length} steps, failed: ${failed.length}`);
  console.log(lines.join('\n'));
  process.exit(failed.length ? 1 : 0);
})().catch((e) => { console.log(`beside: exception: ${e.message}`); console.log(lines.join('\n')); process.exit(1); });
