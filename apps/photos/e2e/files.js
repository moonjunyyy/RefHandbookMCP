// The photo folders and the files' pages are two views of the same files (docs/photos.md §6): from each there is a way to the same
// thing in the other and back, what is done in one is there in the other, and what one does with a file is done in either.
const { run } = require('../../../web/e2e/kit');
const { ask, start } = require('./site');

run('files', async ({ ctx, page, step, sleep, open, texts, shot, menuOf, menuItems, pick, mock, BASE, watch }) => {
  const { library, books, place } = await start(), at = `/photos/${library}`, files = `/files/${place}`;
  const said = async (path, method = 'GET', d) => { const r = await ask({ method, path, headers: { 'content-type': 'application/json' }, body: d ? Buffer.from(JSON.stringify(d)).toString('base64') : '' }); return r.body.length ? JSON.parse(r.body) : null; };
  const folders = async (id = library) => Object.fromEntries((await said(`/photos/api/v1/libraries/${id}`)).folders.map((f) => [f.path, f.n]));
  const held = async (path) => (await said(`/vault/api/v1/storage/${place}/files?path=${encodeURIComponent(path)}`)).entries.map((e) => e.name);
  const here = () => { const u = new URL(page.url()); return decodeURIComponent(u.pathname + u.search).replace(/\+/g, ' '); };
  const until = async (what, ms = 6000) => { for (let i = 0; i < ms / 50; i++) { if (await what()) return true; await sleep(50); } return false; };
  // the files' first page has the photos' storage among its places
  const listed = async (c) => c.route('**/vault/api/v1/storage', async (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(await said('/vault/api/v1/storage')) }));
  await listed(ctx);

  // ── from the files to the photos ──
  await open(files, 'table.files tbody tr[data-name]');
  step('파일의 목록에서 사진 폴더인 폴더가 어느 것인지 보인다', (await texts('tr[data-name="사진"] .file-note')).join() === '사진 폴더' && !(await page.$('tr[data-name="사진"] .file-note:empty')), (await texts('.file-note')).join());
  await menuOf('tr[data-name="사진"]');
  step('폴더의 메뉴에 사진으로 가는 길이 있다', (await menuItems()).includes('사진으로 보기'), (await menuItems()).join());
  await page.keyboard.press('Escape');
  await open(`${files}?path=${encodeURIComponent('사진/20240501_제주')}`, '.folder-tools button:has-text("사진으로 보기")');
  step('그림의 자리에는 사진 앱의 작은 그림이 선다', await until(async () => { const all = await page.$$('tr[data-name$=".jpg"]'); return all.length === 14 && (await page.$$('tr[data-name$=".jpg"] .file-face img[src^="blob:"]')).length === all.length; }), `${(await page.$$('.file-face img[src]')).length}`);
  await shot('folder');
  await page.click('.folder-tools button:has-text("사진으로 보기")');
  await page.waitForSelector('.shot img[src]');
  step('폴더에서 사진 앱의 그 폴더로', here() === `${at}?folder=20240501_제주`, here());
  await page.goBack();
  await page.waitForSelector('table.files');
  step('뒤로 가면 있던 폴더', here() === `${files}?path=사진/20240501_제주`, here());

  const last = (await held('사진/20240501_제주')).sort().at(-1);
  await open(`${files}?path=${encodeURIComponent(`사진/20240501_제주/${last}`)}`, '.folder-tools button:has-text("사진으로 보기")');
  await page.click('.folder-tools button:has-text("사진으로 보기")');
  await page.waitForSelector('.shot.came');
  const came = await page.$eval('.shot.came', (e) => ({ name: e.querySelector('.shot-open').title, top: e.getBoundingClientRect().top, bottom: e.getBoundingClientRect().bottom, high: innerHeight }));
  step('그림에서는 그 사진이 있는 자리로: 표시되어 화면에 보인다', came.name.startsWith(last) && came.top >= 0 && came.bottom <= came.high, JSON.stringify(came));

  const zip = Object.keys(await folders(books)).find((f) => /\.(zip|cbz)$/.test(f));
  await open(`${files}?path=${encodeURIComponent(`책장/${zip}`)}`, '.folder-tools button:has-text("책으로 보기")');
  await page.click('.folder-tools button:has-text("책으로 보기")');
  await page.waitForSelector('dialog.reader, .reader');
  step('묶은 책은 바로 펼친다', here().startsWith(`/photos/${books}?folder=${zip}`), here());

  // ── and back ──
  await open(`${at}?folder=${encodeURIComponent('20240501_제주')}`, '.shot img[src]');
  await page.click('.shot:nth-child(3 of .shot) .shot-open');
  await page.waitForSelector('dialog.whole');
  const third = (await texts('.whole-head b'))[0];
  await page.click('.whole-act[aria-label="파일에서 보기"]');
  await page.waitForSelector('.picture-size');
  step('사진에서 파일의 그 그림으로', here() === `${files}?path=사진/20240501_제주/${third}`, here());
  await page.goBack();
  await page.waitForSelector('.shot.came');
  step('뒤로 가면 그 사진 자리', (await page.$eval('.shot.came .shot-open', (e) => e.title)).startsWith(third));
  await page.click('.shots-bar button.more');
  await pick('파일에서 보기');
  await page.waitForSelector('table.files');
  step('열린 폴더를 파일에서', here() === `${files}?path=사진/20240501_제주`, here());

  // ── what is done to photos is done to the files ──
  await open(at, '.cover img[src]');
  await menuOf('.cover[data-folder="음식"]');
  step('폴더의 메뉴는 파일 앱의 것과 같다', (await menuItems()).join('|') === '열기|여기에 올리기…|여기에 폴더 올리기…|내려받기|옮기기…|이름 바꾸기·옮기기…|책으로 보기|이 폴더 정리하기…|파일에서 보기|지우기…', (await menuItems()).join('|'));
  await page.screenshot({ path: require('path').join(__dirname, '../../../web/e2e/out/files-cover-menu.png') });
  await pick('이름 바꾸기·옮기기…');
  await page.fill('dialog[open] input', '먹은 것');
  await page.click('dialog[open] button:has-text("옮기기")');
  await page.waitForSelector('.cover[data-folder="먹은 것"] img[src]');
  step('폴더 이름을 바꾸면 파일에서도 그 이름이고, 작은 그림은 그대로다', (await held('사진')).includes('먹은 것') && !(await held('사진')).includes('음식') && (await folders())['먹은 것'] === 10);

  await page.click('.cover[data-folder="먹은 것"] .cover-open');
  await page.waitForSelector('.shot img[src]');
  const n = (await page.$$('.shot')).length;
  await page.hover('.shot:nth-child(2 of .shot)');
  await page.click('.shot:nth-child(2 of .shot) .shot-pick');
  await page.click('.shot:nth-child(4 of .shot) .shot-pick', { modifiers: ['Shift'] });
  await shot('picked');
  const [download] = await Promise.all([page.waitForRequest((r) => /\/files\/download\?pack=/.test(r.url())), page.click('.shots-bar button:has-text("내려받기")')]);
  step('고른 사진을 한 묶음으로 내려받는다', !!download);
  await page.waitForTimeout(200);
  await page.click('.shots-bar button:has-text("지우기")');
  await page.click('dialog[open] button.danger');
  await page.waitForFunction((k) => document.querySelectorAll('.shot').length === k, n - 3);
  step('지우면 파일에서도 없고, 저장소의 휴지통에 있다', (await held('사진/먹은 것')).length === n - 3 && (await held('.trash/사진/먹은 것')).length === 3, `${(await held('사진/먹은 것')).length}`);
  await page.click('.toast .link:has-text("되돌리기")');
  step('되돌리면 제자리에', await until(async () => (await page.$$('.shot')).length === n) && (await held('사진/먹은 것')).length === n, `${(await page.$$('.shot')).length}`);

  // dragged onto a folder of the tree, and onto a cover
  const drag = async (from, to) => {
    const a = await page.$eval(from, (e) => { e.scrollIntoView({ block: 'nearest' }); const r = e.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }), b = await page.$eval(to, (e) => { const r = e.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; });
    await page.mouse.move(...a); await page.mouse.down(); await page.mouse.move(a[0] + 12, a[1] + 8, { steps: 3 }); await page.mouse.move(...b, { steps: 6 }); await sleep(320); await page.mouse.move(b[0] + 1, b[1], { steps: 1 });  // over a folder a moment: carried there
    const lit = await page.$eval(to, (e) => !!e.closest('.drop') || !!e.querySelector('.drop'));
    if (to.includes('화면')) await shot('drag');
    await page.mouse.up();
    return lit;
  };
  const before = await folders(), tree = '.beside-list li[data-path="화면"]';
  const lit = await drag('.shot:nth-child(1 of .shot) .shot-open', tree);
  step('사진을 끌어 옆의 폴더에 놓는다', await until(async () => (await folders())['화면'] === before['화면'] + 1) && lit && !(await page.$('dialog.whole')), JSON.stringify(await folders()));
  await page.click('.toast .link:has-text("되돌리기")');
  step('옮긴 것도 되돌린다', await until(async () => (await folders())['화면'] === before['화면']));

  // the last of a folder: nothing of it is left on the page
  await said(`/vault/api/v1/storage/${place}/files/mkdir`, 'POST', { path: '사진/한 장' });
  await said(`/vault/api/v1/storage/${place}/files/move`, 'POST', { from: `사진/20241019_야경/${(await held('사진/20241019_야경'))[0]}`, to: '사진/한 장/밤.jpg' });
  await open(`${at}?folder=${encodeURIComponent('한 장')}`, '.shot img[src]');
  await drag('.shot .shot-open', '.beside-list .tree-top');
  step('폴더의 마지막 사진을 맨 위로 끌면 그 폴더는 빈다', await until(async () => !(await page.$('.shot'))) && (await held('사진')).includes('밤.jpg'));
  await page.keyboard.press('Escape');

  // ── what the files do shows among the photos ──
  await said(`/vault/api/v1/storage/${place}/files/move`, 'POST', { from: '사진/먹은 것', to: '사진/맛집' });
  await open(at, '.cover img[src]');
  step('파일에서 바꾼 이름이 사진에 바로 있다', !!(await page.$('.cover[data-folder="맛집"] img[src]')) && !(await page.$('.cover[data-folder="먹은 것"]')));

  // sent from the computer: onto a cover, and onto the photos
  const image = [...(await ask({ file: last })).body];
  const drop = (sel, name) => page.evaluate(([s, bytes, as]) => {
    const dt = new DataTransfer(), el = document.querySelector(s), r = el.getBoundingClientRect();
    dt.items.add(new File([new Uint8Array(bytes)], as, { type: 'image/jpeg' }));
    for (const type of ['dragover', 'drop']) el.dispatchEvent(new DragEvent(type, { bubbles: true, cancelable: true, dataTransfer: dt, clientX: r.x + 20, clientY: r.y + 20 }));
  }, [sel, image, name]);
  await drop('.cover[data-folder="맛집"] .cover-open', '새 사진.jpg');
  step('컴퓨터의 사진을 폴더에 떨어뜨리면 그리로 올라간다', await until(async () => (await held('사진/맛집')).includes('새 사진.jpg')) && await until(async () => (await folders())['맛집'] === 11), JSON.stringify(await folders()));
  await page.click('.cover[data-folder="맛집"] .cover-open');
  await page.waitForFunction(() => document.querySelectorAll('.shot').length === 11);
  await drop('.shots', '하나 더.jpg');
  await page.waitForSelector('.menu[role=menu]');
  step('사진 한 장을 사진들 위에 떨어뜨리면 올릴지 찾을지 묻는다', (await menuItems()).join() === '이 폴더에 올리기,이 사진과 비슷한 사진', (await menuItems()).join());
  await pick('이 폴더에 올리기');
  step('올린 사진이 그 자리에 바로 나온다', await until(async () => (await page.$$('.shot')).length === 12) && await until(async () => (await page.$$('.shot img[src]')).length === 12), `${(await page.$$('.shot')).length}`);

  // ── large and small letters: the letters alone changed, and the two side by side, in the files and among the photos ──
  const eat = '사진/맛집', low = '하나 더.jpg', high = '하나 더.JPG';
  await open(`${files}?path=${encodeURIComponent(eat)}`, `tr[data-name="${low}"]`);
  await menuOf(`tr[data-name="${low}"]`);
  await pick('이름 바꾸기·옮기기…');
  await page.fill('dialog[open] input', `${eat}/${high}`);
  await page.click('dialog[open] button:has-text("옮기기")');
  await page.waitForSelector(`tr[data-name="${high}"]`);
  step('대소문자만 바꾼 이름으로 바뀐다', (await held(eat)).includes(high) && !(await held(eat)).includes(low) && !(await page.$(`tr[data-name="${low}"]`)));
  await open(`${at}?folder=${encodeURIComponent('맛집')}`, '.shot img[src]');
  await drop('.shots', low);
  await page.waitForSelector('.menu[role=menu]');
  await pick('이 폴더에 올리기');
  const both = await until(async () => { const t = await page.$$eval('.shot-open', (e) => e.map((x) => x.title)); return t.some((x) => x.startsWith(low)) && t.some((x) => x.startsWith(high)); });
  await open(`${files}?path=${encodeURIComponent(eat)}`, `tr[data-name="${low}"]`);
  step('대소문자만 다른 두 파일이 사진에도 파일에도 나란히 있다', both && !!(await page.$(`tr[data-name="${high}"]`)) && (await held(eat)).filter((x) => x.toLowerCase() === low).length === 2, (await held(eat)).join());
  await said(`/vault/api/v1/storage/${place}/files?path=${encodeURIComponent(`${eat}/${high}`)}`, 'DELETE');

  // ── a folder made a photo folder from the files ──
  mock.put('site', 'prefs', { apps: ['photos', 'files'] });
  await open(files, 'table.files');
  await said(`/vault/api/v1/storage/${place}/files/mkdir`, 'POST', { path: '여행 사진' });
  await open(files, 'tr[data-name="여행 사진"]');
  await sleep(200);
  await menuOf('tr[data-name="여행 사진"]');
  await pick('사진 폴더로 만들기…');
  await page.waitForSelector('dialog[open] input[type=text]');
  step('파일에서 폴더를 사진 폴더로 만든다: 이름은 폴더의 것', await page.inputValue('dialog[open] input[type=text]') === '여행 사진');
  await shot('make');
  await page.click('dialog[open] button:has-text("만들기")');
  await page.waitForSelector('.photos-page');
  const made = /\/photos\/(\w+)/.exec(here())[1];
  step('만들면 사진 앱의 그 폴더로', (await said(`/photos/api/v1/libraries/${made}`)).path === '여행 사진', here());

  // its folder goes away where no page sees it: the page says so, and is given it again
  await said(`/vault/api/v1/storage/${place}/files?path=${encodeURIComponent('여행 사진')}`, 'DELETE');
  await open(`/photos/${made}`, '.photos-lost');
  await shot('lost');
  await page.click('.photos-lost button');
  await page.click('dialog[open] .folder-pick button:has-text("책장")');
  await page.waitForSelector('dialog[open] .crumbs b:has-text("책장")');
  await page.waitForFunction(() => ![...document.querySelectorAll('dialog[open] .folder-pick button')].some((b) => b.textContent.includes('책장')));  // the level above stands until this one is here
  await page.click('dialog[open] .folder-pick button >> nth=0');
  await page.waitForFunction(() => document.querySelectorAll('dialog[open] .crumbs b')[0]?.textContent !== '책장');
  await page.click('dialog[open] button:has-text("이 폴더로")');
  step('있던 자리에 없는 사진 폴더는 그렇다고 하고, 다시 정한다', await until(async () => (await said(`/photos/api/v1/libraries/${made}`)).there === true) && await until(async () => !(await page.$('.photos-lost'))));

  // ── a finger, a narrow window, English ──
  const phone = await ctx.browser().newContext({ viewport: { width: 360, height: 740 }, hasTouch: true, isMobile: true, locale: 'en-US' });
  await mock.install(phone);
  await listed(phone);
  const small = await phone.newPage();
  watch(small);
  await phone.addCookies([{ name: 'lang', value: 'en', url: BASE }]);
  mock.put('site', 'prefs', { apps: ['photos', 'files'], lang: 'en' });
  const measure = (sel) => small.evaluate((s) => ({ over: document.documentElement.scrollWidth - innerWidth, left: [...document.querySelectorAll(`${s} button, ${s} .menu-item, .menu-item strong, .file-note`)].map((e) => `${e.textContent} ${e.ariaLabel ?? ''}`).filter((x) => /[가-힣]/.test(x) && !/맛집|jpg/.test(x)) }), sel);
  await small.goto(`${BASE}${at}?folder=${encodeURIComponent('맛집')}`, { waitUntil: 'networkidle' });
  await small.waitForSelector('.shot img[src]');
  await small.tap('.shot:nth-child(1 of .shot) .shot-pick');
  let w = await measure('.shots-bar');
  await small.screenshot({ path: require('path').join(__dirname, '../../../web/e2e/out/files-phone-picked.png') });
  step('폰: 고른 사진의 단추들이 넘치지 않고 영어로 읽힌다', w.over <= 0 && !w.left.length, JSON.stringify(w));
  await small.tap('.shot:nth-child(1 of .shot) .shot-pick');
  const long = () => small.evaluate(async () => {
    const el = document.querySelector('.shot:nth-child(2 of .shot) .shot-open'), r = el.getBoundingClientRect(), ev = (type) => new PointerEvent(type, { bubbles: true, cancelable: true, pointerId: 7, isPrimary: true, pointerType: 'touch', button: 0, clientX: r.x + 30, clientY: r.y + 30 });
    el.dispatchEvent(ev('pointerdown'));
    await new Promise((done) => setTimeout(done, 550));
    document.dispatchEvent(ev('pointerup'));
  });
  await long();
  const once = !(await small.$('.menu[role=menu]')) && (await small.$$('.shot.picked')).length === 1;
  await long();
  const held_ = await small.$$eval('.menu[role=menu] .menu-item strong', (els) => els.map((e) => e.textContent));
  step('폰: 사진을 길게 누르면 골라지고, 고른 것을 길게 누르면 그 메뉴', once && held_.join('|') === 'Full window|Download|Move…|Up one level|Rename or move…|Photos like it|See in the files|Delete…', held_.join('|'));
  await small.keyboard.press('Escape');
  await small.goto(`${BASE}${files}?path=${encodeURIComponent('사진/맛집')}`, { waitUntil: 'networkidle' });
  await small.waitForSelector('.folder-tools button:has-text("See in Photos")');
  w = await measure('.folder-tools');
  await small.screenshot({ path: require('path').join(__dirname, '../../../web/e2e/out/files-phone-folder.png') });
  step('폰: 파일의 폴더에서도', w.over <= 0 && !w.left.length, JSON.stringify(w));
  await phone.close();
}, { apps: ['photos', 'files'] });
