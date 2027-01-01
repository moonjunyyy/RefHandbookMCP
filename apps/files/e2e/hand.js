// A list of files under the hand there is for every list (docs/frame.md §1.7 R34; web/shared/1/picks.ts), and a box that takes a
// press beside it (web/frame/reach.ts): with a mouse, and with a finger.
const { run } = require('../../../web/e2e/kit');
const mock = require('../../../web/e2e/mock');

const PLACE = '/files/aaaa000011112222?path=Papers/Samples';

run('files hand', async ({ ctx, page, step, sleep, open, BASE }) => {
  const picked = (p = page) => p.$$eval('table.files tbody tr[data-name]', (els) => els.map((e, i) => (e.classList.contains('picked') ? i + 1 : 0)).filter(Boolean).join());
  const cell = async (k, sel, p = page) => { const r = await p.locator(`table.files tbody tr[data-name] ${sel}`).nth(k - 1).boundingBox(); return r; };
  await open(PLACE, 'table.files tbody tr[data-name]');
  let r = await cell(2, 'td.pick');
  await page.mouse.click(r.x + 3, r.y + 4); await sleep(40);
  step('네모의 칸 어디를 눌러도 골라진다', await picked() === '2', await picked());
  r = await cell(5, 'td.pick');
  await page.mouse.click(r.x + r.width - 2, r.y + r.height - 3, { modifiers: [] }); await sleep(40);
  step('하나 더 골라진다', await picked() === '2,5', await picked());
  const a = await cell(5, 'td.pick'), b = await cell(3, 'td.pick');
  await page.mouse.move(a.x + 8, a.y + 9); await page.mouse.down(); await page.mouse.move(b.x + 8, b.y + 9, { steps: 5 }); await page.mouse.up(); await sleep(60);
  step('고른 네모에서 끌면 지나간 데까지 빠진다', await picked() === '2', await picked());
  await page.keyboard.press('Escape'); await sleep(40);
  const kind = await cell(1, 'td.kind'), low = await cell(4, 'td.kind');
  await page.mouse.move(kind.x + 4, kind.y + 6); await page.mouse.down(); await page.mouse.move(low.x + 30, low.y + 9, { steps: 6 }); await page.mouse.up(); await sleep(60);
  step('이름 아닌 데서 끌면 테두리가 닿은 줄이 골라진다', await picked() === '1,2,3,4', await picked());
  const row = async (k, sel, ...modifiers) => { await page.locator(`table.files tbody tr[data-name] ${sel}`).nth(k - 1).click({ modifiers }); await sleep(40); return picked(); };
  const went = [await row(2, 'td.kind', 'Control'), await row(4, 'td.kind', 'Shift'), await row(2, 'td.kind'), await row(5, 'td.kind', 'Shift'), await row(3, 'td.kind', 'Shift')];
  step('줄에서: 하나를 뺀 뒤의 Shift 는 거기까지 빼고, 고른 뒤의 Shift 는 거기까지만 고른다', went.join(' | ') === '1,3,4 | 1 | 2 | 2,3,4,5 | 2,3', went.join(' | '));
  const box = [await row(2, 'td.kind'), await row(5, 'td.pick input', 'Shift'), await row(3, 'td.pick input'), await row(5, 'td.pick input', 'Shift'), await row(3, 'td.pick input', 'Shift')];
  step('네모에서도: 줄에서 고른 것부터 Shift 로 고르고, 하나를 뺀 뒤에는 뺀다', box.join(' | ') === '2 | 2,3,4,5 | 2,4,5 | 2 | 2,3,4,5', box.join(' | '));
  await page.keyboard.press('Escape'); await sleep(40);

  // ── a finger ──
  const phone = await ctx.browser().newContext({ viewport: { width: 390, height: 780 }, hasTouch: true, isMobile: true, locale: 'ko-KR' });
  await mock.install(phone);
  const small = await phone.newPage(), wrong = []; small.on('pageerror', (e) => wrong.push(String(e)));
  await small.goto(BASE + PLACE); await small.waitForSelector('table.files tbody tr[data-name]'); await sleep(200);
  const cdp = await phone.newCDPSession(small), touch = (type, p) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x: p[0], y: p[1] }] });
  const at = async (k) => { const x = await cell(k, '.file-name', small); return [x.x + Math.min(60, x.width / 2), x.y + x.height / 2]; };
  await small.locator('table.files tbody tr[data-name]').nth(5).scrollIntoViewIfNeeded(); await sleep(100);
  const from = await at(2), to = await at(4);
  await touch('touchStart', from); await sleep(470); for (let i = 1; i <= 6; i++) { await touch('touchMove', [from[0], from[1] + (to[1] - from[1]) * i / 6]); await sleep(16); } await touch('touchEnd'); await sleep(120);
  step('폰: 줄을 길게 누르고 끌면 거기까지 골라진다', await picked(small) === '2,3,4' && !(await small.$('.menu')) && !(await small.$('.drag-ghost')), await picked(small));
  await small.touchscreen.tap(...await at(5)); await sleep(150);
  step('폰: 고르는 중에는 이름을 눌러도 열리지 않고 골라진다', await picked(small) === '2,3,4,5' && small.url().endsWith('Papers/Samples'), await picked(small));
  await small.touchscreen.tap(...await at(3)); await sleep(150);
  step('폰: 고른 것은 빠진다', await picked(small) === '2,4,5', await picked(small));
  await small.click('button:has-text("고르기 해제")'); await sleep(80);
  await small.touchscreen.tap(...await at(3)); await small.waitForFunction(() => !location.search.endsWith('Samples'));
  step('폰: 고르지 않을 때 누르면 열린다', true, small.url());

  // ── a box by itself ──
  step('폰에서 오류가 없다', !wrong.length, wrong.join());
  await phone.close();
  await open('/sandbox/new-container', 'main .unit-row input');
  const units = () => page.$$eval('.unit-row input', (e) => e.map((x) => (x.checked ? 1 : 0)).join(''));
  const rows = await page.$$eval('.unit-row', (e) => e.map((x) => { const q = x.getBoundingClientRect(); return [q.x + q.width / 2, q.y + q.height / 2]; })), was = await units();
  await page.mouse.move(...rows[0]); await page.mouse.down(); await page.mouse.move(rows[0][0] + 7, rows[0][1] + 2); await page.mouse.move(...rows.at(-1), { steps: 5 }); await page.mouse.up(); await sleep(50);
  step('양식의 네모들도 줄 위로 끌어서', rows.length > 1 && await units() === (was[0] === '1' ? '0' : '1').repeat(rows.length), `${was} → ${await units()}`);
  const set = [await units()], tick = async (k, ...modifiers) => { await page.locator('.unit-row input').nth(k).click({ modifiers }); await sleep(40); set.push(await units()); };
  await tick(0); await tick(rows.length - 1, 'Shift'); await tick(0, 'Shift');
  const flip = (x) => (x === '1' ? '0' : '1'), one = set[0][0], many_ = (x) => x.repeat(rows.length);
  step('양식의 네모에서도 Shift 로 여럿을 고르고 뺀다', set.join(' | ') === [many_(one), flip(one) + one.repeat(rows.length - 1), many_(flip(one)), many_(one)].join(' | '), set.join(' | '));
  for (const [k, ...modifiers] of [[0], [1, 'Shift']]) { await page.locator('.unit-row').nth(k).click({ position: { x: 120, y: 12 }, modifiers }); await sleep(40); }
  const words = await page.evaluate(() => String(getSelection())), two = (await units()).slice(0, 2);
  step('줄을 Shift 로 눌러도 글자가 선택되지 않는다', words === '' && two === flip(one).repeat(2), `${JSON.stringify(words)} ${two}`);
  mock.of('calendar').addTask({ text: '서버 점검', due: mock.today() });
  await open('/todo', '.todo-row > input');
  const lone = await page.locator('.todo-row > input').first().boundingBox();
  await page.evaluate(() => { document.addEventListener('click', (e) => { if (e.target.matches?.('input[type=checkbox]')) { window.hit = e.target.closest('li')?.dataset.task ?? 'yes'; e.preventDefault(); e.stopImmediatePropagation(); } }, true); });
  await page.mouse.click(lone.x + lone.width / 2, lone.y - 5); await sleep(40);
  step('홀로 선 네모는 조금 비껴 눌러도 눌린다', !!(await page.evaluate(() => window.hit)));
});
