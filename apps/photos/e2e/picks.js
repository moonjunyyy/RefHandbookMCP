// What is picked in the sorting, and what is done with it from a menu; the page of the sorting after the disk has what was decided; and the
// panel of files being sent when a name was long and taken (docs/frame.md §1.7 R34, docs/photos.md §6). The service is the real one, on made-up photos.
const { run } = require('../../../web/e2e/kit');
const { ask, start } = require('./site');

run('picks', async ({ page, step, sleep, open, texts, pick, shot, provoke }) => {
  const { library, place } = await start({ PHOTO_ROUND: '1' }), at = `/photos/${library}`;
  const api = async (method, rest, d) => JSON.parse((await ask({ method, path: `/photos/api/v1/libraries/${library}${rest}`, headers: { 'content-type': 'application/json' }, body: Buffer.from(d ? JSON.stringify(d) : '').toString('base64') })).body || '{}');
  const until = async (is) => { for (let i = 0; i < 100; i++) { if (await is()) return true; await sleep(100); } return false; };
  const put = async () => (await api('GET', '')).put, chosen = () => page.$eval('.sort-piles [aria-pressed=true], .sort-piles [aria-selected=true], .sort-piles [aria-checked=true]', (e) => e.textContent.trim());
  const menu = async () => (await page.$$eval('.menu', (e) => e.map((x) => x.innerText.replace(/\s*\n\s*/g, ' | ')))).join();
  const jeju = '.sort-group[data-kind="folder"][data-folder="20240501_제주"]', mark = async (k, of = jeju) => { await page.hover(`${of} .shot:nth-child(${k} of .shot)`); await page.click(`${of} .shot:nth-child(${k} of .shot) .shot-pick`); };
  const right = (k, of = jeju) => page.click(`${of} .shot:nth-child(${k} of .shot) .shot-open`, { button: 'right' });

  // ── all stand picked, and the person has not picked yet ──
  await open(`${at}/sort`, `${jeju} .shot img[src]`);
  const all = (await page.$$(`${jeju} .shot`)).length;
  await right(2);
  step('고르기 전의 메뉴는 이 사진만의 것이고, 묶음 모두의 것이 따로 있다', new RegExp(`이 사진만.*고른 ${all}장 모두`).test(await menu()), await menu());
  await page.keyboard.press('Escape');

  // ── two were taken out: a menu on one of those that stay is for all of them, and one on those that went for these ──
  await mark(1); await mark(2);
  await right(4);
  step('고른 것에서 연 메뉴는 고른 것 모두의 것이다', new RegExp(`^크게 보기 \\| ${all - 2}장 고름 \\|`).test(await menu()) && !/이 사진만/.test(await menu()), await menu());
  await shot('many');
  await page.keyboard.press('Escape');
  await right(1);
  step('뺀 것에서 연 메뉴는 뺀 것 모두의 것이다', /^크게 보기 \| 뺀 2장 \|/.test(await menu()), await menu());
  await pick('다른 폴더…');
  await page.waitForSelector('dialog .folder-picker input');
  await page.fill('dialog .folder-picker input', '제주 두 장');
  await page.click('dialog button[type=submit]');
  step('둘 다 간다', await until(async () => (await put()) === 2) && (await page.$$(`${jeju} .shot`)).length === all - 2, `${await put()}`);
  await page.waitForFunction(([s, n]) => document.querySelectorAll(`${s} .shot`).length === n, [jeju, all - 2]);

  // ── a pick drawn over, and the menu on it ──
  const mid = async (k) => { const r = await page.locator(`${jeju} .shot:nth-child(${k} of .shot) .shot-open`).boundingBox(); return [r.x + r.width / 2, r.y + r.height * .6]; };
  const a = await mid(1), b = await mid(2);
  await page.mouse.move(...a); await page.mouse.down(); await page.mouse.move(a[0] + 9, a[1] + 4, { steps: 2 }); await page.mouse.move(...b, { steps: 6 }); await page.mouse.up(); await sleep(80);
  await right(2);
  step('끌어서 고른 둘에서 연 메뉴도 둘의 것이다', /^크게 보기 \| 뺀 2장 \|/.test(await menu()), await menu());
  await page.click('.menu .menu-item:nth-of-type(2)');
  step('메뉴의 첫 폴더로 둘이 간다', await until(async () => (await put()) === 4), `${await put()}`);

  // ── what was decided is picked the same way ──
  await page.click('.put-bar button:has-text("보기")');
  const two = '.sort-group[data-kind="put"][data-folder="제주 두 장"]';
  await page.waitForSelector(`${two} .shot img[src]`);
  await right(1, two);
  step('정한 것: 고르기 전에는 한 장의 메뉴다', /정하기 전으로/.test(await menu()) && !/장 고름/.test(await menu()), await menu());
  await page.keyboard.press('Escape');
  await mark(1, two); await mark(2, two);
  await right(1, two);
  step('정한 것에서도 여럿을 고르고, 메뉴는 그 모두의 것이다', /^크게 보기 \| 2장 고름 \|.*정하기 전으로/.test(await menu()), await menu());
  await pick('다른 폴더…');
  await page.waitForSelector('dialog .folder-picker input');
  await page.fill('dialog .folder-picker input', '제주 다른 곳');
  await page.click('dialog button[type=submit]');
  await page.waitForSelector('.sort-group[data-kind="put"][data-folder="제주 다른 곳"] .shot:nth-child(2 of .shot)');
  step('간 곳이 그 자리에서 바뀌어 보인다', !(await page.$(two)) && (await put()) === 4);

  // ── brought to the disk: the page, the tab and the address are one pile ──
  await page.click('.put-bar button:has-text("디스크에 반영")');
  await page.waitForSelector('.toast:has-text("옮겼습니다")');
  await until(async () => /^새 사진/.test(await chosen().catch(() => '')));
  await sleep(600);
  const shown = await page.$$eval('.sort-group', (e) => [...new Set(e.map((x) => x.dataset.kind))]);
  step('디스크에 반영하면 표시도 내용도 주소도 새 사진이다', /^새 사진/.test(await chosen()) && shown.length > 0 && !shown.includes('put') && /정리할 사진 \d+장/.test((await texts('.sort-head'))[0] ?? '') && new URL(page.url()).searchParams.get('of') !== 'put', `${await chosen()} · ${shown.join()} · ${page.url()}`);
  await page.reload();
  await page.waitForSelector('.sort-group');
  step('다시 열어도 그렇다', /^새 사진/.test(await chosen()));

  // ── the last that was decided is undecided ──
  await page.hover('.sort-group .shot');
  await page.click('.sort-group .shot button.more');
  await page.click('.menu .menu-item:nth-of-type(2)');
  await until(async () => (await put()) === 1);
  await page.click('.put-bar button:has-text("보기")');
  await page.waitForSelector('.sort-group[data-kind="put"]');
  await page.click('.sort-group[data-kind="put"] .head-tools button:has-text("정하기 전으로")');
  await page.waitForFunction(() => /정리할 사진/.test(document.querySelector('.sort-head')?.textContent ?? ''));
  step('마지막 것을 정하기 전으로 돌려도 새 사진으로 온다', /^새 사진/.test(await chosen()) && !(await page.$('.sort-group[data-kind="put"]')));

  // ── a long name that is taken, sent once more ──
  const name = '20240501_제주_아주아주긴이름의사진파일이띄어쓰기없이이어지는경우_v01-05_w.w.webp', files = `/vault/api/v1/storage/${place}/files`;
  await open(`${at}?folder=${encodeURIComponent('음식')}`, '.shot img[src]');
  const drop = () => page.evaluate((as) => {
    const dt = new DataTransfer(), el = document.querySelector('.shots'), r = el.getBoundingClientRect();
    for (const n of [as, `2_${as}`]) dt.items.add(new File([new Uint8Array(9000)], n, { type: 'image/webp' }));
    for (const type of ['dragover', 'drop']) el.dispatchEvent(new DragEvent(type, { bubbles: true, cancelable: true, dataTransfer: dt, clientX: r.x + 20, clientY: r.y + 20 }));
  }, name);
  await drop();
  await page.waitForSelector('.uploads li:nth-child(2) progress[value="1"]');
  await page.waitForFunction(() => !document.querySelector('.uploads'), null, { timeout: 15000 });
  provoke(409);  // the names are taken
  await drop();
  await page.waitForSelector('dialog label.check input');
  await page.check('dialog label.check input');
  await page.click('dialog button:has-text("옆에 다른 이름으로 올리기")');
  await page.waitForFunction(() => document.querySelectorAll('.uploads li .small').length > 1 && [...document.querySelectorAll('.uploads li span.small')].every((e) => /올렸습니다/.test(e.textContent)));
  const rows = await page.$$eval('.uploads li', (e) => e.map((x) => { const n = x.querySelector('.name'), b = x.querySelector('progress'), s = x.querySelector('span.small'), box = (y) => y.getBoundingClientRect(); return { li: Math.round(box(x).width), name: Math.round(box(n).width), bar: Math.round(box(b).width), lines: Math.round(box(n).height / parseFloat(getComputedStyle(n).lineHeight)), under: box(s).top >= box(b).bottom - 1, over: x.scrollWidth > x.clientWidth + 1, said: s.textContent }; }));
  await shot('sent');
  step('올리는 중의 긴 이름은 한 글자씩 꺾이지 않고, 새 이름은 그 아래 선다', rows.length === 2 && rows.every((r) => r.name > r.li * .8 && r.bar > r.li * .8 && r.lines <= 4 && r.under && !r.over && / \(2\)\.webp/.test(r.said)), JSON.stringify(rows));
});
