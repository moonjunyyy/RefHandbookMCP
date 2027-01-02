// Folders of comics and of scanned books (docs/photos.md §5): walked down as the tree they are, each by its cover, and read page
// after page — two beside each other or one, from the right, downwards — with the place kept, on to the next volume.
const { run } = require('../../../web/e2e/kit');
const { ask, start } = require('./site');

const texts = (p, sel) => p.$$eval(sel, (els) => els.map((e) => e.textContent.trim()));
const F = (...x) => `?folder=${encodeURIComponent(x.join('/'))}`;

run('books', async ({ ctx, page, step, sleep, open, shot, BASE, watch }) => {
  const { books } = await start(), at = `/photos/${books}`;
  const lib = async () => JSON.parse((await ask({ method: 'GET', path: `/photos/api/v1/libraries/${books}`, headers: {}, body: '' })).body);
  const count = () => page.textContent('.reader-count');
  /** The pages that lie open, as they stand from left to right. */
  const lying = (p = page) => p.$$eval('.reader-spread .leaf', (els) => els.map((e) => ({ n: Number(e.dataset.page) + 1, x: e.getBoundingClientRect().left, w: e.offsetWidth, h: e.offsetHeight })).sort((a, b) => a.x - b.x));
  const nos = async (p) => (await lying(p)).map((x) => x.n).join(' ');
  const drawn = (p = page) => p.waitForFunction(() => { const i = [...document.querySelectorAll('.reader-spread img')]; return i.length && i.every((x) => x.complete && x.naturalWidth); });

  // ── down the tree ──
  await open(at, '.cover img[src]');
  step('맨 위: 폴더만 있는 폴더도 제 안의 첫 표지로 선다', (await texts(page, '.cover-name')).join() === '만화,묶음,스캔,연재' && /폴더 2 · 39쪽/.test((await texts(page, '.cover'))[0]) && !(await page.$('.shot')));
  await page.click('.cover a:has-text("만화")');
  await page.click('.cover a:has-text("모험")');
  step('한 단계씩 들어간다: 권은 사람이 세는 차례로', (await texts(page, '.cover-name')).join() === '1권,2권,3권,10권' && (await texts(page, '.crumbs a')).join('/') === '책장/만화/모험', (await texts(page, '.cover-name')).join());
  step('옆의 나무도 함께 펴진다', (await texts(page, '.tree li.current > details > summary a')).join() === '모험' && (await page.isVisible('.tree li[data-path="만화/모험/10권"]')));
  await page.click('.cover a:has-text("10권")');
  await page.waitForFunction(() => document.querySelectorAll('.shot').length === 6);
  await page.click('.crumbs a:has-text("모험")');
  step('위로 나오면 나온 폴더에 서 있다', (await page.evaluate(() => document.activeElement.closest('.cover')?.dataset.folder)) === '만화/모험/10권');
  await page.keyboard.press('Alt+ArrowUp');
  step('Alt+↑: 한 단계 위로', (await texts(page, '.cover-name')).join() === '고양이,모험');
  await page.goBack();
  await page.waitForFunction(() => document.querySelectorAll('.cover').length === 4);
  await page.click('.cover a:has-text("1권")');
  await page.waitForFunction(() => document.querySelectorAll('.shot').length === 12);
  step('쪽은 이름 순서로, 번호와 함께: 9 다음이 10', (await texts(page, '.shot-no')).join() === '1,2,3,4,5,6,7,8,9,10,11,12' && (await page.$eval('.shot:nth-child(10 of .shot) .shot-open', (e) => e.title)).startsWith('10.jpg'));

  // ── reading ──
  await page.click('.shot:nth-child(4 of .shot) .shot-open');
  await page.waitForSelector('dialog.reader');
  await drawn();
  const two = await lying();
  step('누른 쪽부터 읽는다: 넓은 창에서는 두 쪽이 맞닿아, 창 높이에', two.map((x) => x.n).join() === '4,5' && Math.abs(two[0].x + two[0].w - two[1].x) < 1 && two[0].h === 860, JSON.stringify(two));
  await page.keyboard.press('ArrowRight');
  await page.keyboard.press(' ');
  step('→ 와 사이띄개로 넘긴다', await nos() === '8 9' && (await count()) === '8–9 / 12', await count());
  await page.keyboard.press('Home');
  step('표지는 따로', await nos() === '1');
  await page.click('dialog.reader [aria-label="보는 방법"]');
  await page.click('.reader-how button:has-text("오른쪽부터")');
  await page.keyboard.press('Escape');
  step('Esc 는 보는 방법만 닫는다', await page.isVisible('dialog.reader') && !(await page.isVisible('.reader-how')));
  await page.keyboard.press('ArrowLeft');
  step('오른쪽부터: ← 로 넘기고, 앞 쪽이 오른쪽에 선다', await nos() === '3 2', await nos());
  await page.mouse.click(200, 430);
  step('왼쪽을 눌러도 넘어간다', await nos() === '5 4', await nos());
  await page.mouse.click(1080, 430);
  step('오른쪽은 돌아간다', await nos() === '3 2', await nos());
  await page.keyboard.press('End');
  await sleep(200);
  await page.keyboard.press('ArrowLeft');
  step('다 읽으면 다음 권이 표지로 선다', /모험 \/ 1권 을\(를\) 다 읽었습니다/.test((await texts(page, '.reader-end'))[0]) && /다음2권/.test((await texts(page, '.reader-next'))[0]));
  await page.click('.reader-next');
  await page.waitForFunction(() => / \/ 9$/.test(document.querySelector('.reader-count').textContent));
  step('다음 권도 오른쪽부터: 한 시리즈는 한 가지로', await nos() === '1' && await page.$eval('dialog.reader', (e) => e.classList.contains('rtl')) && new URL(page.url()).searchParams.get('folder') === '만화/모험/2권');
  await page.keyboard.press('ArrowLeft');
  await sleep(1500);
  const kept = (await lib()).reading;
  step('어디까지 읽었는지 남는다', kept[0].folder === '만화/모험/2권' && kept[0].page === '2.jpg' && kept.find((r) => r.folder.endsWith('1권')).at === 11, JSON.stringify(kept.map((r) => [r.folder, r.at])));
  await page.keyboard.press('Escape');
  await page.waitForSelector('.shot.came');
  step('닫으면 읽던 권의 읽던 쪽에', new URL(page.url()).searchParams.get('folder') === '만화/모험/2권' && !new URL(page.url()).searchParams.has('read') && (await texts(page, '.shot.came .shot-no')).join() === '2');
  await open(`${at}${F('만화', '모험')}`, '.cover img[src]');
  step('시리즈에는 다 읽은 권과 읽는 권이 보이고, 이어 읽기가 선다', (await texts(page, '.cover:nth-child(1) .cover-read')).join() === '다 읽음' && !!(await page.$('.cover:nth-child(2) .read-bar')) && (await texts(page, '.shots-bar .actions button'))[0] === '이어 읽기 · 2권 · 2/9', (await texts(page, '.shots-bar .actions button')).join('|'));
  await page.click('.shots-bar button:has-text("이어 읽기")');
  await page.waitForSelector('dialog.reader');
  await drawn();
  step('이어 읽는다', await nos() === '3 2', await nos());
  await page.goBack();
  await page.waitForFunction(() => !document.querySelector('dialog.reader'));
  step('뒤로 가기는 책을 덮는다', new URL(page.url()).searchParams.get('folder') === '만화/모험/2권' || new URL(page.url()).searchParams.get('folder') === '만화/모험');

  // ── one under another, and as wide as the window ──
  await open(`${at}${F('만화', '고양이')}&read=1`, 'dialog.reader .leaf img');
  await drawn();
  await page.click('dialog.reader [aria-label="보는 방법"]');
  await page.click('.reader-how button:has-text("아래로")');
  await page.waitForSelector('.reader-down .leaf img');
  await page.keyboard.press('Escape');
  await page.$eval('.reader-down', (e) => { e.scrollTop = e.querySelectorAll('.leaf')[2].offsetTop + 10; });
  await sleep(200);
  step('아래로: 이어진 쪽을 내려 가며, 몇 쪽인지 따라온다', (await count()) === '3 / 5' && !(await page.isVisible('.whole-stage')), await count());
  await page.click('dialog.reader [aria-label="보는 방법"]');
  await page.click('.reader-how button:has-text("한 쪽")');
  await page.click('.reader-how button:has-text("폭에 맞춤")');
  await page.keyboard.press('Escape');
  await drawn();
  const wide = (await lying())[0], top = async () => page.$eval('.leaf', (e) => Math.round(e.getBoundingClientRect().top));
  const from = await top();
  await page.mouse.wheel(0, 400);
  const by = await top();
  step('폭에 맞추면 바퀴로 쪽 안을 내려가고, 끝에서 넘어간다', wide.w === 1280 && from === 0 && by === -400 && await nos() === '3', `${wide.w} ${from} ${by}`);

  // ── two pages in one picture ──
  await open(`${at}${F('스캔', '오래된 책', '01 머리말')}&read=1`, 'dialog.reader .leaf img');
  await drawn();
  step('처음 여는 다른 책도, 읽던 책이 모두 그렇다면 그렇게 연다', await page.$eval('dialog.reader', (e) => e.classList.contains('rtl')));
  await page.click('dialog.reader [aria-label="보는 방법"]');
  await page.click('.reader-how button:has-text("왼쪽부터")');
  await page.click('.reader-how button:has-text("자동")');
  await page.click('.reader-how button:has-text("쪽 전체")');
  await page.keyboard.press('Escape');
  await page.keyboard.press('ArrowRight');
  await drawn();
  const spread = await lying();
  step('두 쪽을 담은 그림은 혼자 선다', spread.length === 1 && spread[0].n === 2 && spread[0].w > spread[0].h);
  await page.click('dialog.reader [aria-label="보는 방법"]');
  await page.click('.reader-how .segs button:has-text("한 쪽")');
  await page.click('.reader-how label:has-text("나눠 보기")');
  await page.keyboard.press('Escape');
  await drawn();
  const half = (await lying())[0], shift = () => page.$eval('.leaf img', (e) => Math.round(e.getBoundingClientRect().left - e.parentElement.getBoundingClientRect().left));
  const first = await shift();
  await page.keyboard.press('ArrowRight');
  step('나눠 보면 반쪽씩: 왼쪽 다음에 오른쪽', half.w < half.h && first === 0 && await shift() < -half.w * .9 && await nos() === '2', `${half.w}×${half.h} ${first} ${await shift()}`);
  await page.keyboard.press('Escape');

  // ── volumes kept as they were packed ──
  const bound = `${at}${F('묶음', '탐험')}`;
  await open(bound, '.cover img[src]');
  step('zip·cbz 하나가 책 한 권으로, 다른 권들과 한 차례로 선다', (await texts(page, '.cover-name')).join() === '1권,2권,10권' && (await texts(page, '.cover-open > .small')).join() === 'zip · 11쪽,cbz · 5쪽,zip · 폴더 2 · 8쪽', (await texts(page, '.cover')).join('|'));
  await shot('zip-tree');
  await page.click('.shots-bar button.more');
  await page.click('[role=menu] >> text=읽지 못한 파일');
  await page.waitForSelector('dialog .faults li');
  step('받다 만 zip 은 읽지 못한 파일에, 까닭과 함께', /받다 만 책\.zip.*zip 을 열 수 없습니다/.test((await texts(page, '.faults li')).join()), (await texts(page, '.faults li')).join('|'));
  await page.keyboard.press('Escape');
  await page.click('.cover a:has-text("1권")');
  await page.waitForFunction(() => document.querySelectorAll('.shot').length === 11 && document.querySelector('.shot img[src]'));
  await page.click('.shots-bar button.more');
  step('zip 안의 쪽도 이름 차례로, 길에는 확장자 없이; 책인지는 묻지 않는다', (await page.$eval('.shot:nth-child(10 of .shot) .shot-open', (e) => e.title)).startsWith('10.jpg') && (await texts(page, '.crumbs a')).join('/') === '책장/묶음/탐험/1권' && !(await page.$('[role=menu] >> text=만화·스캔한 책 폴더')));
  await page.keyboard.press('Escape');
  await page.click('.shot:nth-child(4 of .shot) .shot-open');
  await page.waitForSelector('dialog.reader');
  await drawn();
  const from4 = await nos();
  await page.keyboard.press(' ');
  await drawn();
  step('zip 의 쪽을 풀지 않고 넘겨 읽는다', / 4|4 |^4$/.test(from4) && await nos() !== from4 && (await page.$$eval('.reader-spread img', (els) => els.every((e) => e.naturalWidth === 720 && /\/page\?path=/.test(e.src)))), `${from4} → ${await nos()}`);
  await shot('zip-read');
  await page.keyboard.press('End');
  await page.keyboard.press(' ');
  await page.waitForFunction(() => /2권/.test(document.querySelector('.reader-next')?.textContent ?? ''));
  await page.click('.reader-next');
  await page.waitForFunction(() => / \/ 5$/.test(document.querySelector('.reader-count').textContent));
  await page.keyboard.press('End');
  await page.keyboard.press(' ');
  step('다음 권으로: 1권.zip → 2권.cbz → 10권.zip 의 1화', /다음10권 \/ 1화/.test((await texts(page, '.reader-next')).join()), (await texts(page, '.reader-next')).join());
  await sleep(1500);
  step('zip 도 읽은 자리가 남는다', (await lib()).reading.slice(0, 2).map((r) => `${r.folder} ${r.at + 1}/${r.of}`).join() === '묶음/탐험/2권.cbz 5/5,묶음/탐험/1권.zip 11/11', JSON.stringify((await lib()).reading.slice(0, 2)));
  await page.keyboard.press('Escape');
  await page.waitForFunction(() => !new URLSearchParams(location.search).has('read'));  // the way back is taken before another is
  await open(`${at}${F('묶음', '탐험', '1권.zip')}&read=1`, 'dialog.reader .leaf img');
  step('머리의 할 일은 사진을 크게 볼 때와 같고, 보는 방법만 책의 것이다', (await page.$$eval('dialog.reader .whole-head .whole-act', (e) => e.map((x) => x.getAttribute('aria-label')))).join() === '보기 다듬기,보는 방법,파일에서 보기,내려받기,전체 화면 (F),닫기', (await page.$$eval('dialog.reader .whole-head .whole-act', (e) => e.map((x) => x.getAttribute('aria-label')))).join());
  await page.click('dialog.reader .whole-act[aria-label="파일에서 보기"]');
  await page.waitForFunction(() => !location.pathname.startsWith('/photos'));
  step('파일에서 보기는 그 zip 으로', new URL(page.url()).searchParams.get('path') === '책장/묶음/탐험/1권.zip', decodeURIComponent(page.url()));

  // ── a folder of photos made one of books ──
  const { library } = await start(), photos = `/photos/${library}`;
  await open(`${photos}${F('화면')}`, '.shot img[src]');
  await page.click('.shots-bar button.more');
  await page.click('[role=menu] >> text=만화·스캔한 책 폴더');
  await page.waitForSelector('.shots.pages .shot-no');
  const one = JSON.parse((await ask({ method: 'GET', path: `/photos/api/v1/libraries/${library}`, headers: {}, body: '' })).body);
  step('사진 폴더 안의 한 폴더만 책으로: 제안할 폴더에서도 빠진다', one.books.join() === '화면' && one.folders.find((f) => f.path === '화면').target === false && one.folders.find((f) => f.path === '음식').target === true);

  // ── a phone ──
  const phone = await ctx.browser().newContext({ viewport: { width: 360, height: 740 }, hasTouch: true, isMobile: true, locale: 'en-US' });
  await require('../../../web/e2e/mock').install(phone);
  const small = await phone.newPage();
  watch(small);
  await phone.addCookies([{ name: 'lang', value: 'en', url: BASE }]);
  for (const to of [at, bound, `${at}${F('만화', '모험')}`, `${at}${F('만화', '모험', '3권')}`]) {
    await small.goto(`${BASE}${to}`, { waitUntil: 'networkidle' });
    await small.waitForSelector(':is(.cover, .shot) img[src]');
    const over = await small.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    const left = await small.$$eval('#main *', (els) => [...new Set(els.flatMap((e) => [...e.childNodes].filter((x) => x.nodeType === 3 && /[가-힣]/.test(x.data)).map((x) => x.data.trim())))]);
    step(`${decodeURIComponent(to).split('/').pop()}: 폰에서 옆으로 넘치지 않고, 영어로 읽힌다`, over <= 0 && left.every((x) => /책장|만화|묶음|스캔|연재|탐험|모험|머리말|고양이|\d[권화]/.test(x)), `${over}px ${left.slice(0, 6).join(' | ')}`);
  }
  await small.tap('.shots-bar button:has-text("Read as a book")');
  await small.waitForSelector('dialog.reader');
  await drawn(small);
  const page1 = (await lying(small))[0];
  await small.touchscreen.tap(40, 370);
  step('폰에서는 한 쪽씩, 왼쪽을 두드리면 다음 쪽 (오른쪽부터 읽는 책)', page1.w === 360 && await nos(small) === '2' && await small.$eval('dialog.reader', (e) => e.classList.contains('bare')), `${page1.w} ${await nos(small)}`);
  await small.touchscreen.tap(180, 370);
  await sleep(450);
  step('가운데를 두드리면 메뉴가 돌아온다', !(await small.$eval('dialog.reader', (e) => e.classList.contains('bare'))));
  const cdp = await phone.newCDPSession(small), touch = (type, x, y) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x, y }] });
  await touch('touchStart', 100, 400);
  for (const x of [140, 190, 240]) await touch('touchMove', x, 402);
  await touch('touchEnd');
  await sleep(100);
  step('쓸어 넘긴다: 오른쪽부터 읽는 책은 왼쪽 것이 딸려 온다', await nos(small) === '3', await nos(small));
  await phone.close();
});
