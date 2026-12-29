// Many folders of one library (docs/photos.md §1): what they are to it is said of any number of them at once; and their covers stand
// in their squares whatever a folder is called and however long a picture is.
const { run } = require('../../../web/e2e/kit');
const { ask, start } = require('./site');

run('folders', async ({ ctx, page, step, sleep, open, texts, shot, BASE, watch }) => {
  const { odd } = await start(), at = `/photos/${odd}`;
  const lib = async () => JSON.parse((await ask({ method: 'GET', path: `/photos/api/v1/libraries/${odd}`, headers: {}, body: '' })).body);
  const said = async () => { const l = await lib(); return { inbox: l.inbox, leave: l.leave, books: l.books }; };
  const box = (path) => `.many-one[data-id="${path}"] input`;
  const press = async (name) => { await page.click(`.many-head button:has-text("${name}")`); await page.waitForFunction(() => document.querySelector('.many-head .actions').inert); };

  // ── the covers ──
  /** Every cover that is wider than its column or stands on another, and how far the page goes beyond the window. */
  const wrong = (p) => p.evaluate(() => {
    const all = [...document.querySelectorAll('.cover')].map((e) => ({ path: e.dataset.folder, li: e.getBoundingClientRect(), face: e.querySelector('.cover-face').getBoundingClientRect(), name: e.querySelector('.cover-name').getBoundingClientRect() }));
    const out = all.filter((c, i) => c.face.width > c.li.width + 1 || c.name.right > c.li.right + 1 || c.face.height > c.li.width * 4 / 3 + 1 || all.some((o, j) => j > i && o.face.left < c.face.right - 1 && c.face.left < o.face.right - 1 && o.face.top < c.face.bottom - 1 && c.face.top < o.face.bottom - 1));
    return { n: all.length, out: out.map((c) => `${c.path} ${Math.round(c.face.width)}×${Math.round(c.face.height)}, its name ${Math.round(c.name.width)}`), over: document.documentElement.scrollWidth - innerWidth };
  });
  await open(at, '.cover img[src]');
  let w = await wrong(page);
  step('표지는 이름이 아무리 길어도, 그림이 아무리 길어도 제 칸 안에 선다', w.n > 20 && !w.out.length && w.over <= 0, JSON.stringify(w));
  step('긴 이름은 세 줄까지, 전부는 올려 두면', await page.$$eval('.cover-name', (els) => els.every((e) => e.offsetHeight <= 3 * 1.36 * parseFloat(getComputedStyle(e).fontSize) + 1)) && await page.$$eval('.cover-open', (els) => els.every((e) => e.title)));
  await shot('covers');
  const long = await page.evaluate(async (id) => {
    const l = await (await fetch(`/photos/api/v1/libraries/${id}`)).json(), one = l.folders.filter((f) => /긴 그림/.test(f.path)).map((f) => f.cover);
    const pack = async (i) => { const b = await (await fetch(`/photos/api/v1/libraries/${id}/thumbs?ids=${i}`)).arrayBuffer(), n = new DataView(b).getUint32(0, true); const m = await createImageBitmap(new Blob([b.slice(4 + n)])); return `${m.width}x${m.height}`; };
    return Promise.all(one.map(pack));
  }, odd);
  step('아주 긴 그림의 작은 그림은 여덟 배에서 자른다', long.length === 2 && long.includes('256x2048') && long.includes('2048x256'), long.join());

  // ── pictures that are still being made ──
  let first = true;
  const held = [];
  await page.route('**/thumbs?ids=*', async (route) => {
    const ids = new URL(route.request().url()).searchParams.get('ids').split(',').map(Number);
    if (!first) return route.fallback();
    held.push(...ids);
    const top = Buffer.from(JSON.stringify({ items: [], later: ids })), n = Buffer.alloc(4);
    n.writeUInt32LE(top.length);
    return route.fulfill({ status: 200, contentType: 'application/octet-stream', headers: { 'Cache-Control': 'no-store' }, body: Buffer.concat([n, top]) });
  });
  await open(at, '.cover');
  const blank = (await page.$$('.cover img[src]')).length;
  await page.evaluate(() => { document.querySelector('.cover').dataset.same = '1'; });
  first = false;
  await page.waitForSelector('.cover img[src]', { timeout: 8000 });
  await sleep(300);
  step('아직 만들지 않은 작은 그림은 자리를 두고, 되는 대로 그 자리에 든다', !blank && held.length > 5 && (await page.$$('.cover img[src]')).length >= 10 && !!(await page.$('.cover[data-same]')), `${blank} ${held.length} ${(await page.$$('.cover img[src]')).length}`);
  await page.unroute('**/thumbs?ids=*');

  // ── one of them whole: the small picture until it has come ──
  await open(`${at}?folder=${encodeURIComponent('여행/제주')}`, '.shot img[src]');
  let go;
  const wait = new Promise((r) => { go = r; });
  await page.route('**/raw?*', async (route) => { await wait; await route.fallback(); });
  await page.click('.shot-open');
  await page.waitForSelector('dialog.whole img[src^="blob:"]');
  const drawn = await page.$eval('dialog.whole .whole-stage img', (e) => `${e.clientWidth}x${e.clientHeight}`);
  go();
  await page.waitForFunction(() => { const i = document.querySelector('dialog.whole .whole-stage img'); return !i.src.startsWith('blob:') && i.complete && i.naturalWidth; });
  step('크게 볼 때 큰 그림이 오기 전에는 작은 그림이 같은 크기로 서 있다', drawn === "160x120" && await page.$eval('dialog.whole .whole-stage img', (e) => `${e.clientWidth}x${e.clientHeight}`) === drawn && /160 × 120$/.test((await texts('.whole-head .small'))[0]), `${drawn} ${await texts('.whole-head .small')}`);
  await page.keyboard.press('Escape');
  await page.unroute('**/raw?*');

  // ── many at once ──
  await open(at, '.cover');
  await page.click('.shots-bar button.more');
  await page.click('[role=menu] >> text=여러 폴더 정하기');
  await page.waitForSelector('#folders .many-one');
  const before = await said();
  await page.fill('.many-head input[type=search]', '행사');
  const found = (await texts('.many-name')).length;
  const list = () => page.$eval('.many-list', (e) => Math.round(e.getBoundingClientRect().top + scrollY)), stood = await list();
  await page.check('.many-head > input[type=checkbox]');
  step('고르기 시작해도 목록이 움직이지 않는다', await list() === stood);
  step('찾은 것을 한 번에 모두 고른다', found === 30 && /30개 고름/.test((await texts('.many-count'))[0]), `${found} ${await texts('.many-count')}`);
  await press('정리에서 제외');
  let now = await said();
  step('한 번에 제외한다: 서른 곳이 요청 하나로', now.leave.length === 30 && now.leave.every((f) => f.startsWith('행사_')), JSON.stringify(now));
  await page.waitForSelector('.toast .link');
  await page.click('.toast .link');
  for (let i = 0; i < 40 && (await said()).leave.length; i++) await sleep(50);
  step('한 번에 되돌린다', JSON.stringify(await said()) === JSON.stringify(before), JSON.stringify(await said()));

  await page.fill('.many-head input[type=search]', '');
  await page.click(box('행사_2019_03'));
  await page.click(box('행사_2019_07'), { modifiers: ['Shift'] });
  step('Shift 를 누르면 사이의 것도', await page.$$eval('.many-one input:checked', (els) => els.map((e) => e.closest('li').dataset.id).join()) === [3, 4, 5, 6, 7].map((i) => `행사_2019_0${i}`).join());
  await press('새 사진 폴더로');
  step('새 사진이 들어오는 곳도 여럿', (await said()).inbox.length === 6 && (await texts('.many-one[data-id="행사_2019_05"] .tag')).join() === '새 사진', JSON.stringify(await said()));

  // a folder goes with the one it is in
  if (!(await page.$(box('여행/제주')))) await page.click('.many-one[data-id="여행"] .many-turn');
  await page.click(box('여행/제주'));
  await press('정리에서 제외');
  await page.click(box('여행'));
  await page.click(box('여행/부산'));
  await press('책 폴더로');
  now = await said();
  step('위의 폴더를 정하면 안의 것은 그것을 따른다: 목록에는 맨 위 하나만', now.books.join() === '여행' && !now.leave.length, JSON.stringify(now));
  step('따르는 폴더는 고르지 않고, 무엇을 따르는지 보인다', await page.isDisabled(box('여행/제주')) && /책/.test((await texts('.many-one[data-id="여행/제주"] .folder-said'))[0]));
  await page.click('.many-one[data-id="여행"] .many-turn');
  step('가지는 접힌다', !(await page.$(box('여행/제주'))) && await page.$eval('.many-one[data-id="여행"] .many-turn', (e) => e === document.activeElement && e.getAttribute('aria-expanded') === 'false'));
  await page.click(box('여행'));
  await press('보통 사진으로');
  step('다시 보통 사진으로', !(await said()).books.length);
  await page.click(box('행사_2019_01'));
  await shot('many');
  await page.click('#folders label.switch:has-text("모두 책으로")');
  await page.waitForFunction(() => document.querySelector('#folders .many-pick').hidden);
  step('모두 책이면 고를 것이 없다', (await said()).books.join() === '' && (await said()).books.length === 1);
  await page.click('#folders label.switch:has-text("모두 책으로")');
  await page.waitForSelector('#folders .many-pick:not([hidden])');

  // ── a phone ──
  const phone = await ctx.browser().newContext({ viewport: { width: 360, height: 740 }, hasTouch: true, isMobile: true, locale: 'en-US' });
  await require('../../../web/e2e/mock').install(phone);
  const small = await phone.newPage();
  watch(small);
  await phone.addCookies([{ name: 'lang', value: 'en', url: BASE }]);
  await small.goto(`${BASE}${at}`, { waitUntil: 'networkidle' });
  await small.waitForSelector('.cover img[src]');
  w = await wrong(small);
  step('폰에서도 표지는 제 칸 안에', w.n > 20 && !w.out.length && w.over <= 0, JSON.stringify(w));
  await small.goto(`${BASE}${at}/policy#folders`, { waitUntil: 'networkidle' });
  await small.waitForSelector('.many-one');
  await small.tap('.many-one label');
  const over = await small.evaluate(() => ({ over: document.documentElement.scrollWidth - innerWidth, out: [...document.querySelectorAll('.many-one')].filter((e) => e.scrollWidth > e.clientWidth + 1).map((e) => e.dataset.id), low: [...document.querySelectorAll('.many-head button')].filter((b) => b.offsetHeight < 40).length }));
  const left = await small.$$eval('#folders *', (els) => [...new Set(els.flatMap((e) => [...e.childNodes].filter((x) => x.nodeType === 3 && /[가-힣]/.test(x.data) && !e.closest('.many-name')).map((x) => x.data.trim())))]);
  step('폰에서 고르기: 옆으로 넘치지 않고, 영어로 읽힌다', over.over <= 0 && !over.out.length && !over.low && !left.length, `${JSON.stringify(over)} ${left.join(' | ')}`);
  await small.screenshot({ path: require('path').join(__dirname, '../../../web/e2e/out/folders-phone.png') });
  await phone.close();
}, { apps: ['photos', 'files'] });
