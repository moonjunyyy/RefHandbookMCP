// One hand for the pictures, wherever they stand (docs/frame.md §1.7 R34; web/shared/1/picks.ts): pressed one opens, drawn over they
// are picked, and what is picked is carried; while some are picked a press picks. The grid, the sorting, the files that are the same,
// the lists of folders to pick from — with a mouse, and with a finger.
const { run } = require('../../../web/e2e/kit');
const mock = require('../../../web/e2e/mock');
const { start } = require('./site');

run('hand', async ({ ctx, page, step, sleep, open, shot, BASE }) => {
  const { library, books } = await start(), at = `/photos/${library}`;
  const picked = (p = page, of = '') => p.$$eval(`${of} .shot`, (els) => els.map((e, i) => (e.classList.contains('picked') ? i + 1 : 0)).filter(Boolean).join());
  const mid = async (sel, p = page, k = 0) => { const r = await p.locator(sel).nth(k).boundingBox(); return [r.x + r.width / 2, r.y + r.height * .6]; };
  const draw = async (a, b, { let_go = true, by = 8 } = {}) => { await page.mouse.move(...a); await page.mouse.down(); await page.mouse.move(a[0] + 9, a[1] + 4, { steps: 2 }); await page.mouse.move(...b, { steps: by }); if (let_go) await page.mouse.up(); await sleep(60); };
  const large = () => page.$$eval('dialog.whole', (e) => e.length);

  // ── the grid, with a mouse ──
  await open(`${at}?all=1`, '.shot img[src]');
  const shots = await page.$$('.shot');
  await draw(await mid('.shot:nth-child(2 of .shot) .shot-open'), await mid('.shot:nth-child(5 of .shot) .shot-open'));
  step('고르지 않은 사진 위에서 끌면 지나간 데까지 골라진다', await picked() === '2,3,4,5' && !(await large()), await picked());
  await draw(await mid('.shot:nth-child(7 of .shot) .shot-open'), await mid('.shot:nth-child(9 of .shot) .shot-open'), { let_go: false });
  const far = await picked();
  await page.mouse.move(...await mid('.shot:nth-child(8 of .shot) .shot-open'), { steps: 3 });
  const near = await picked();
  await page.keyboard.press('Escape'); await page.mouse.up(); await sleep(80);
  step('끄는 동안 되돌아오면 그만큼 풀리고, Esc 는 끌기 전으로', far === '2,3,4,5,7,8,9' && near === '2,3,4,5,7,8' && await picked() === '2,3,4,5', [far, near, await picked()].join(' | '));
  await page.click('.shot:nth-child(8 of .shot) .shot-open');
  step('고르는 중에는 사진을 누르면 골라진다: 네모를 맞히지 않아도', await picked() === '2,3,4,5,8' && !(await large()), await picked());
  await page.click('.shot:nth-child(3 of .shot) .shot-open');
  step('고른 것을 누르면 빠진다', await picked() === '2,4,5,8', await picked());
  await page.click('.shot:nth-child(3 of .shot) .shot-open');
  await page.click('.shot:nth-child(11 of .shot) .shot-open', { modifiers: ['Shift'] });
  step('Shift 는 앞의 것부터 거기까지', await picked() === '2,3,4,5,6,7,8,9,10,11', await picked());
  await page.click('.shot:nth-child(4 of .shot) .shot-open'); await page.click('.shot:nth-child(9 of .shot) .shot-open', { modifiers: ['Shift'] });
  const gone = await picked();
  await page.click('.shot:nth-child(4 of .shot) .shot-open', { modifiers: ['Shift'] });
  step('하나를 뺀 뒤의 Shift 는 거기까지 모두 빼고, 한 번 더 누르면 되돌린다', gone === '2,3,10,11' && await picked() === '2,3,4,5,6,7,8,9,10,11' && !(await large()), `${gone} → ${await picked()}`);
  await page.click('.shot:nth-child(7 of .shot) .shot-open', { modifiers: ['Shift'] });
  const whole = await picked();
  await page.click('.shot:nth-child(4 of .shot) .shot-open', { modifiers: ['Shift'] });
  step('모두 골라진 사이에서는 Shift 가 그만큼 뺀다', whole === '2,3,8,9,10,11' && await picked() === '2,3,4,5,6,7,8,9,10,11', `${whole} → ${await picked()}`);
  await page.hover('.shot:nth-child(4 of .shot)');
  await page.click('.shot:nth-child(4 of .shot) .shot-large');
  await page.waitForSelector('dialog.whole');
  await page.keyboard.press('Escape'); await sleep(80);
  step('고르는 중에도 돋보기로 크게 본다; 고른 것은 그대로', await picked() === '2,3,4,5,6,7,8,9,10,11' && !(await large()), await picked());
  await page.keyboard.press('Escape'); await sleep(60);
  step('Esc 가 모두 푼다', await picked() === '');
  await page.click('.shot:nth-child(4 of .shot) .shot-open', { modifiers: ['Control'] });
  step('Ctrl 은 하나를 고르는 것으로 시작한다', await picked() === '4' && !(await large()), await picked());
  await page.keyboard.press('Control+a'); await sleep(60);
  step('Ctrl+A 는 모두', (await picked()).split(',').length === (await page.$$('.shot')).length && shots.length > 12);
  await page.keyboard.press('Escape');
  await page.click('.shot:nth-child(4 of .shot) .shot-open'); await page.waitForSelector('dialog.whole');
  step('고르지 않을 때 누르면 크게 본다', await large() === 1);
  await page.keyboard.press('Escape'); await sleep(60);
  await page.click('.shot:nth-child(4 of .shot) .shot-open', { button: 'right' });
  const said = await page.$$eval('.menu [role=menuitem]', (e) => e.map((x) => x.textContent.trim()));
  step('오른쪽 누르기의 첫 줄도 크게 보기', /^크게 보기/.test(said[0]), said.join());
  await page.keyboard.press('Escape');
  await open(`${at}?folder=${encodeURIComponent('음식')}`, '.shot img[src]');
  {
    const here = await page.$$eval('.shot', (e) => e.length), a = await mid('.shot:nth-child(4 of .shot) .shot-open'), b = await mid('.beside-list li[data-path="화면"]');
    await page.mouse.move(...a); await page.mouse.down(); await page.mouse.move(...b, { steps: 8 });
    const over = (await picked()).split(',').length;
    await sleep(330); await page.mouse.move(b[0] + 1, b[1]);
    const one = await picked(), ghost = !!(await page.$('.drag-ghost'));
    await page.keyboard.press('Escape'); await page.mouse.up(); await sleep(80);
    step('끌다가 폴더 위에 머물면 처음 그 한 장을 나른다; Esc 는 그만둔다', over > 1 && one === '4' && ghost && await page.$$eval('.shot', (e) => e.length) === here && !(await page.$('.drag-ghost')), `${over} → ${one}`);
    await page.keyboard.press('Escape');
  }
  await open(`${at}?all=1`, '.shot img[src]');
  // the window goes along
  await page.setViewportSize({ width: 900, height: 420 });
  await page.evaluate(() => window.scrollTo(0, 0)); await sleep(100);
  await page.locator('.shot:nth-child(1 of .shot)').scrollIntoViewIfNeeded();
  const from = await page.evaluate(() => { const e = [...document.querySelectorAll('.shot')].find((x) => x.getBoundingClientRect().top > 90), r = e.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }), was = await page.evaluate(() => scrollY);
  await draw(from, [from[0] + 200, 414], { let_go: false }); await sleep(900);
  const now = await page.evaluate(() => scrollY), n = (await picked()).split(',').length;
  await page.mouse.up(); await sleep(80);
  step('창 끝에서는 창이 따라 움직이며 이어서 고른다', now > was + 60 && n > 8, `${was} → ${now}, ${n}`);
  await page.keyboard.press('Escape');
  await page.setViewportSize({ width: 1280, height: 860 });

  // ── the sorting: all go until some are let go ──
  await open(`${at}/sort`, '.sort-group .shot img[src]');
  const group = '.sort-group:has(.shot:nth-child(4 of .shot)):not(.sort-group:has(.shot:nth-child(4 of .shot)) ~ *)';
  const all = await picked(page, group), count = all.split(',').length;
  await page.click(`${group} .shot:nth-child(2 of .shot) .shot-open`); await page.waitForSelector('dialog.whole');
  step('정리에서도 누르면 크게 본다: 아무것도 빠지지 않는다', await picked(page, group) === all); await page.keyboard.press('Escape'); await sleep(60);
  await draw(await mid(`${group} .shot:nth-child(2 of .shot) .shot-open`), await mid(`${group} .shot:nth-child(3 of .shot) .shot-open`));
  step('정리: 고른 것 위에서 끌면 빠지고, 옮길 장수가 따라 준다', await picked(page, group) === all.split(',').filter((x) => !['2', '3'].includes(x)).join() && new RegExp(`${count - 2}장 이 폴더로`).test(await page.textContent(`${group} .section-head`)), await picked(page, group));
  await draw(await mid(`${group} .shot:nth-child(3 of .shot) .shot-open`), await mid(`${group} .shot:nth-child(2 of .shot) .shot-open`));
  step('빠진 것 위에서 끌면 다시 든다', await picked(page, group) === all);
  await page.hover(`${group} .shot:nth-child(3 of .shot)`); await page.click(`${group} .shot:nth-child(3 of .shot) .shot-pick`);
  await page.click(`${group} .shot:nth-child(1 of .shot) .shot-open`, { modifiers: ['Shift'] }); await sleep(60);
  const outs = await picked(page, group), said_ = await page.textContent(`${group} .section-head`);
  await page.click(`${group} .shot:nth-child(3 of .shot) .shot-open`, { modifiers: ['Shift'] }); await sleep(60);
  step('정리: 하나를 빼고 Shift 로 여럿을 한 번에 뺀다; 옮길 장수도 따라 준다', outs === all.split(',').filter((x) => x > 3).join() && new RegExp(`${count - 3}장 이 폴더로`).test(said_) && await picked(page, group) === all, `${outs} | ${said_} → ${await picked(page, group)}`);
  await page.hover(`${group} .shot:nth-child(3 of .shot)`); await page.click(`${group} .shot:nth-child(3 of .shot) .shot-pick`);
  const less = all.split(',').filter((x) => x !== '3').join();
  await page.click(`${group} .shot:nth-child(2 of .shot) .shot-open`); await sleep(60);
  step('하나를 빼기 시작하면 누르는 것이 고르기다', await picked(page, group) === less.split(',').filter((x) => x !== '2').join() && !(await large()), await picked(page, group));
  await page.hover(`${group} .shot:nth-child(2 of .shot)`); await page.click(`${group} .shot:nth-child(2 of .shot) .shot-large`); await page.waitForSelector('dialog.whole');
  step('그때는 돋보기가 크게 보기', await large() === 1); await page.keyboard.press('Escape'); await sleep(60);
  await page.dblclick(`${group} .shot:nth-child(2 of .shot) .shot-open`); await sleep(120);
  step('두 번 누르면 크게 보고, 고른 것은 그대로', await large() === 1 && await picked(page, group) === less.split(',').filter((x) => x !== '2').join(), await picked(page, group));
  await page.keyboard.press('Escape');

  // ── a list to pick from ──
  await open(`${at}/policy`, '.folders-whole, .many-list');
  if (!(await page.$('.many-list'))) await page.click('#folders summary, summary:has-text("폴더")').catch(() => undefined);
  await page.waitForSelector('.many-one[data-id]');
  const ticked = () => page.$$eval('.many-one[data-id]', (e) => e.map((x, i) => (x.querySelector('input').checked ? i + 1 : 0)).filter(Boolean).join());
  await page.locator('.many-one[data-id]').nth(1).scrollIntoViewIfNeeded();
  const line = async (k) => { const r = await page.locator('.many-one[data-id]').nth(k).boundingBox(); return [r.x + r.width * .7, r.y + r.height / 2]; };
  await draw(await line(1), await line(3));
  step('고르는 목록도 끌어서: 줄의 어디에서든', await ticked() === '2,3,4', await ticked());
  await page.mouse.click(...await line(2)); await sleep(40);
  step('줄의 어디를 눌러도 그 줄이 바뀐다', await ticked() === '2,4', await ticked());
  await page.keyboard.down('Shift'); await page.mouse.click(...await line(1)); await page.keyboard.up('Shift'); await sleep(40);
  const off = await ticked();
  await page.locator('.many-one[data-id] input').nth(4).click({ modifiers: ['Shift'] }); await sleep(40);
  const off2 = await ticked();
  await page.locator('.many-one[data-id] input').nth(1).click({ modifiers: ['Shift'] }); await sleep(40);
  step('고르는 목록에서도 Shift 로 빼고, 다 빠져 있으면 고른다', off === '4' && off2 === '' && await ticked() === '2,3,4,5', [off, off2, await ticked()].join(' | '));

  // ── a finger ──
  const phone = await ctx.browser().newContext({ viewport: { width: 390, height: 780 }, hasTouch: true, isMobile: true, locale: 'ko-KR' });
  await mock.install(phone);
  const small = await phone.newPage(), wrong = []; small.on('pageerror', (e) => wrong.push(String(e)));
  await small.goto(`${BASE}${at}?all=1`); await small.waitForSelector('.shot img[src]'); await sleep(300);
  const cdp = await phone.newCDPSession(small), touch = (type, p) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x: p[0], y: p[1] }] });
  const slide = async (a, b, { rest = 0, by = 8 } = {}) => { await touch('touchStart', a); if (rest) await sleep(rest); for (let i = 1; i <= by; i++) { await touch('touchMove', [a[0] + (b[0] - a[0]) * i / by, a[1] + (b[1] - a[1]) * i / by]); await sleep(16); } await touch('touchEnd'); await sleep(120); };
  const spot = (k) => mid(`.shot:nth-child(${k} of .shot) .shot-open`, small);
  await small.locator('.shot:nth-child(1 of .shot)').scrollIntoViewIfNeeded();
  const y0 = await small.evaluate(() => scrollY);
  await slide(await spot(5), [(await spot(5))[0], (await spot(5))[1] - 200]);
  step('폰: 그냥 밀면 여느 때처럼 화면이 움직이고 아무것도 골라지지 않는다', await small.evaluate(() => scrollY) > y0 + 60 && await picked(small) === '', await picked(small));
  await small.evaluate(() => window.scrollTo(0, 0)); await sleep(300);
  await small.locator('.shot:nth-child(8 of .shot)').scrollIntoViewIfNeeded(); await sleep(150);
  await slide(await spot(4), await spot(8), { rest: 480 });
  step('폰: 길게 누르면 골라지고, 떼지 않고 끌면 거기까지', await picked(small) === '4,5,6,7,8' && !(await small.$('.menu')), await picked(small));
  const a = await spot(1), b = await spot(3);
  await slide(a, [b[0], b[1]], { by: 5 });
  step('폰: 고르는 중에는 옆으로 밀기만 해도 골라진다', await picked(small) === '1,2,3,4,5,6,7,8', await picked(small));
  await small.tap('.shot:nth-child(2 of .shot) .shot-open'); await sleep(80);
  step('폰: 고르는 중에 누르면 빠진다', await picked(small) === '1,3,4,5,6,7,8' && !(await small.$('dialog.whole')), await picked(small));
  await small.tap('.shot:nth-child(2 of .shot) .shot-large'); await small.waitForSelector('dialog.whole');
  step('폰: 돋보기는 늘 보인다', true);
  await small.keyboard.press('Escape');
  await small.screenshot({ path: require('path').join(__dirname, '../../../web/e2e/out/hand-phone.png') });
  step('폰에서 오류가 없다', !wrong.length, wrong.join());
  await phone.close();
  await shot('hand');

  // ── the next book by a page of its own ──
  await open(`/photos/${books}?folder=${encodeURIComponent('연재/1화')}&read=1`, 'dialog.reader .leaf img');
  await page.keyboard.press('End'); await sleep(200); await page.keyboard.press('ArrowRight'); await sleep(700);
  const mean = (src) => page.evaluate(async (u) => { const i = new Image(); i.src = u; await i.decode(); const c = new OffscreenCanvas(1, 1).getContext('2d'); c.drawImage(i, 0, 0, 1, 1); return [...c.getImageData(0, 0, 1, 1).data].slice(0, 3); }, src);
  const face = await mean(await page.$eval('.reader-next img', (e) => e.src));
  step('권마다 첫 쪽이 같은 책은 다음 권을 제 첫 그림으로 보인다', face[0] > face[2] + 40 && /다음2화5쪽/.test(await page.textContent('.reader-next')), `${face} ${await page.textContent('.reader-next')}`);
});
