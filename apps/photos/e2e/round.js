// The sorting as a round that goes on (docs/photos.md §3): all that wait are asked about, those that can be done something about first;
// what is decided speaks for the others at once, and the disk is brought to it by one press. And the menus: of a photo folder in
// the list of them, of a photo wherever it stands, the window of a photo and that of a book; the photos whose pictures are the same bit for bit.
const { run } = require('../../../web/e2e/kit');
const { ask, start } = require('./site');

run('round', async ({ page, step, sleep, open, texts, menuItems, pick, shot }) => {
  const { library, books } = await start({ PHOTO_ROUND: '1' }), at = `/photos/${library}`;
  const api = async (method, rest, d) => JSON.parse((await ask({ method, path: `/photos/api/v1/libraries/${library}${rest}`, headers: { 'content-type': 'application/json' }, body: Buffer.from(d ? JSON.stringify(d) : '').toString('base64') })).body || '{}');
  const rested = async () => { for (let i = 0; i < 300 && (await api('GET', '/now')).working; i++) await sleep(100); };
  const until = async (is) => { for (let i = 0; i < 100; i++) { if (await is()) return true; await sleep(100); } return false; };
  const kinds = () => page.$$eval('.sort-group', (e) => e.map((x) => `${x.dataset.kind}:${x.dataset.folder}:${x.querySelectorAll('.shot').length}`));
  const folders = async () => (await api('GET', '')).folders;
  const month = { kind: 'dated', same: 'month', how: 'must' };
  await api('PATCH', '', { policy: { rules: [{ kind: 'near', by: 'look', how: 'much' }, { kind: 'near', by: 'time', how: 'some' }, month] } });
  await rested();

  // ── all that wait, in the order in which something can be done ──
  await open(`${at}/sort`, '.sort-group .shot img[src]');
  const first = await kinds(), order = first.map((x) => x.split(':')[0]), rank = { folder: 0, kin: 1, weak: 2, none: 3 };
  step('갈 폴더가 있는 것, 서로 닮은 것, 어렴풋한 것, 모르는 것의 차례로 모두 나온다', order.every((k, i) => !i || rank[order[i - 1]] <= rank[k]) && order.includes('kin') && (await api('GET', '')).waiting === 21, first.join(' · '));
  step('몇 장이 어느 쪽인지', /정리할 사진 21장.*확실.*새 묶음 5/.test((await texts('.sort-head'))[0]), (await texts('.sort-head'))[0]);
  await shot('round', true);

  // ── photos of a kind, for which there is no folder ──
  const kin = '.sort-group[data-kind="kin"]';
  step('맞는 폴더가 없는 까닭과 그나마 가까운 폴더', /정책으로는 맞는 폴더가 없어/.test((await texts(`${kin} .sort-by`))[0]) && (await page.$$(`${kin} .sort-by .chip`)).length > 0, (await texts(`${kin} .sort-by`))[0]);
  await page.hover(`${kin} .shot:last-child`);
  for (let i = 0; i < 2; i++) await page.click(`${kin} .shot:nth-last-child(${i + 1}) .shot-pick`);
  await page.click(`${kin} button:has-text("3장 새 폴더로…")`);
  await page.waitForSelector('dialog .folder-picker input');
  step('새 폴더의 이름은 있던 폴더들처럼 시작한다', /^20241224/.test(await page.inputValue('dialog .folder-picker input')), await page.inputValue('dialog .folder-picker input'));
  await page.fill('dialog .folder-picker input', '20241224_성탄');
  await page.click('dialog button[type=submit]');
  await page.waitForSelector('.put-bar:not([hidden])');
  step('정한 것은 발치에 모이고, 파일은 그대로다', /정한 사진 3장/.test((await texts('.put-bar'))[0]) && !(await folders()).some((f) => f.path === '20241224_성탄'), (await texts('.put-bar'))[0]);
  await page.waitForSelector('.sort-group[data-folder="20241224_성탄"] .shot img[src]');
  step('정한 셋이 남은 둘의 근거가 된다: 아직 없는 폴더로 제안한다', (await kinds()).some((x) => /^folder:20241224_성탄:2$/.test(x)), (await kinds()).join(' · '));

  // ── one after another, in the window ──
  await page.click('.sort-group[data-folder="20241224_성탄"] .shot .shot-open');
  await page.waitForSelector('dialog.whole img');
  const acts = await page.$$eval('dialog.whole .whole-head .whole-act', (e) => e.map((x) => x.getAttribute('aria-label')));
  step('크게 보면서 답한다: 글쇠와 함께', acts.join() === '보기 다듬기,20241224_성탄 로 (Y),다른 폴더… (M),내려받기,전체 화면 (F),닫기', acts.join());
  await page.keyboard.press('y');
  await until(async () => (await api('GET', '')).put === 4);
  step('답하면 다음 사진으로', !!(await page.$('dialog.whole')) && (await api('GET', '')).put === 4);
  await page.keyboard.press('y');
  await page.waitForFunction(() => !document.querySelector('dialog.whole'));
  await until(async () => (await api('GET', '')).put === 5);
  step('마지막에 답하면 닫힌다', (await api('GET', '')).put === 5);

  // ── the menu of a photo ──
  await page.click('.sort-group[data-kind="folder"] .shot .shot-open', { button: 'right' });
  const menu = (await menuItems()).map((x) => x.replace(/\s+/g, ' '));
  step('사진의 메뉴: 크게 보기가 처음, 지우기가 끝', /^크게 보기/.test(menu[0]) && /^지우기/.test(menu.at(-1)) && ['폴더에서 보기', '비슷한 사진', '파일에서 보기', '내려받기'].every((w) => menu.some((m) => m.startsWith(w))), menu.join(' | '));
  await page.keyboard.press('Escape');

  // ── what was decided, looked over, and brought to the disk ──
  await page.click('.put-bar button:has-text("보기")');
  await page.waitForSelector('.sort-group[data-kind="put"]');
  step('정한 것: 어디에서 어디로', /맨 위 → 20241224_성탄/.test((await texts('.sort-group h2'))[0]) && /정한 것5/.test((await texts('.sort-piles')).join()), (await texts('.sort-group h2')).join(' | '));
  await shot('put', true);
  await page.click('.sort-group[data-kind="put"] .shot:first-child button.more');
  await pick('정하기 전으로');
  await until(async () => (await api('GET', '')).put === 4);
  step('한 장만 정하기 전으로', /정한 사진 4장/.test((await texts('.put-bar'))[0]) && (await page.$$('.sort-group[data-kind="put"] .shot')).length === 4, (await texts('.put-bar'))[0]);
  await page.click('.put-bar button:has-text("디스크에 반영")');
  await page.waitForSelector('.toast:has-text("옮겼습니다")');
  await page.waitForFunction(() => document.querySelector('.put-bar').hidden);
  step('디스크에 반영하면 폴더가 생기고 파일이 간다', (await folders()).find((f) => f.path === '20241224_성탄')?.n === 4 && (await api('GET', '')).put === 0, (await texts('.toast'))[0]);
  await page.click('.toast button:has-text("되돌리기")');
  await until(async () => (await api('GET', '')).put === 4);
  step('되돌리면 파일도 정한 것도 돌아온다', !(await folders()).some((f) => f.path === '20241224_성탄') && (await api('GET', '')).put === 4);

  // ── one picture in two files that say otherwise of themselves ──
  await rested();
  await open(`${at}/sort?of=same`, '.same-one .shot img[src]');
  const says = await texts('.same-says');
  step('비트가 같은 그림은 적힌 정보가 달라도 한 묶음: 저마다 무엇이 적혀 있는지, 많이 적힌 쪽이 남는다', /그림은 같고 적힌 정보가 다름/.test((await texts('.same-set'))[0]) && says.length === 2 && /Pixel 9 · 위치 있음/.test(says[0]) && /찍은 때 없음/.test(says[1]) && (await texts('.same-said')).join() === '남김,지움', says.join(' | '));
  await shot('picture');

  // ── the list of photo folders ──
  await open('/photos', '.library-face img[src]');
  step('목록이 정한 것을 말한다', /정한 것 4장/.test((await texts('.library'))[0]), (await texts('.library'))[0]);
  await page.click('.library .library-face', { button: 'right' });
  const ways = (await menuItems()).map((x) => x.replace(/\s+/g, ' '));
  step('목록에서 오른쪽을 누르면 그 사진 폴더로 할 수 있는 일', /열기 정리.*정한 것을 디스크에 반영.*정책 이름 바꾸기… 책 폴더로 바꾸기.*폴더를 다시 살펴보기 파일에서 보기.*사진 폴더에서 빼기…/.test(ways.join(' ')), ways.join(' | '));
  await shot('list');
  await pick('정한 것을 디스크에 반영');
  await page.waitForSelector('.toast:has-text("옮겼습니다")');
  step('목록에서도 디스크에 반영한다', (await folders()).find((f) => f.path === '20241224_성탄')?.n === 4 && !/정한 것/.test((await texts('.library'))[0]));
  await page.click('.library:nth-child(1) button.more');
  await pick('이름 바꾸기…');
  await page.fill('dialog input', '우리 집 사진');
  await page.click('dialog button[type=submit]');
  await page.waitForFunction(() => /우리 집 사진/.test(document.querySelector('.library').textContent));
  step('이름 바꾸기', (await api('GET', '')).name === '우리 집 사진');
  await page.click('.library:nth-child(1) button.more');
  await pick('책 폴더로 바꾸기');
  await page.waitForSelector('.library:nth-child(1).book');
  await page.click('.toast button:has-text("되돌리기")');
  await page.waitForSelector('.library:nth-child(1):not(.book)');
  step('책 폴더로 바꾸고, 되돌린다', JSON.stringify([(await api('GET', '')).books, (await api('GET', '')).inbox]) === '[[],[""]]');

  // ── a photo and a page of a book are seen in one window ──
  await open(`/photos/${books}?folder=${encodeURIComponent('만화/모험/1권')}`, '.shot img[src]');
  await page.keyboard.press('Escape');
  await page.hover('.shot:nth-child(3 of .shot)');
  await page.click('.shot:nth-child(3 of .shot) .shot-pick');
  step('책의 쪽도 사진처럼 고른다', /1장 고름/.test((await texts('.shots-bar'))[0]), (await texts('.shots-bar'))[0]);
  await page.keyboard.press('Escape');
  await page.click('.shot:nth-child(3 of .shot) .shot-open');
  await page.waitForSelector('dialog.reader .leaf img');
  const book = await page.$$eval('dialog.reader .whole-head .whole-act', (e) => e.map((x) => x.getAttribute('aria-label')));
  step('책의 머리에는 보는 방법만 더 있다', book.join() === '보기 다듬기,보는 방법,파일에서 보기,내려받기,전체 화면 (F),닫기', book.join());
  await page.keyboard.press('f');
  await until(() => page.evaluate(() => !!document.fullscreenElement));
  step('F 는 전체 화면: 닫지 않는다', await page.evaluate(() => !!document.fullscreenElement && !!document.querySelector('dialog.reader')));
  await page.evaluate(() => document.exitFullscreen());
  await open(`/photos/${books}/sort`, '.sort-piles');
  step('책 폴더에도 정리가 있다: 똑같은 것만', (await texts('.sort-piles button')).join().startsWith('똑같은 사진') && (await texts('.sort-piles button')).length === 1, (await texts('.sort-piles button')).join());
});
