// Where one was, and where a photo goes (docs/frame.md §1.7 R35–R37, R39): the list of folders and the page stay where they were as one goes
// and comes back; a folder that was found is the folder it is in the tree; the one window a folder is picked in has them all, and what
// speaks for some first; and what is done with a photo, or a folder, is the same wherever it stands.
const { run } = require('../../../web/e2e/kit');
const { start, ask } = require('./site');

run('places', async ({ page, step, sleep, open, shot, texts, menuOf, menuItems, pick }) => {
  const { library, place } = await start({ PHOTO_MANY: '1', PHOTO_AGAIN: '1' }), at = `/photos/${library}`;
  const said = async (path, method = 'GET', d) => { const r = await ask({ method, path, headers: { 'content-type': 'application/json' }, body: Buffer.from(d ? JSON.stringify(d) : '').toString('base64') }); return JSON.parse(r.body.toString() || 'null'); };
  const folders = async () => Object.fromEntries((await said(`/photos/api/v1/libraries/${library}`)).folders.map((f) => [f.path, f.n]));
  const until = async (ok, ms = 12000) => { for (const end = Date.now() + ms; Date.now() < end;) { if (await ok()) return true; await sleep(100); } return false; };
  const list = () => page.$eval('.beside-list', (e) => Math.round(e.scrollTop)), y = () => page.evaluate(() => Math.round(scrollY)), seen = (sel) => page.$eval(sel, (e) => { const r = e.getBoundingClientRect(), b = e.closest('.beside-list').getBoundingClientRect(); return r.top >= b.top - 1 && r.bottom <= b.bottom + 1; });
  const wheel = async (sel, by) => { await page.hover(sel); await page.mouse.wheel(0, by); await sleep(250); };
  const drag = async (from, to) => {
    const mid = (s) => page.$eval(s, (e) => { const r = e.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }), a = await mid(from), b = await mid(to);
    await page.mouse.move(...a); await page.mouse.down(); await page.mouse.move(a[0] + 12, a[1] + 8, { steps: 3 }); await page.mouse.move(...b, { steps: 6 }); await sleep(340); await page.mouse.move(b[0] + 1, b[1]);
    const lit = await page.$eval(to, (e) => !!e.closest('.drop') || !!e.querySelector('.drop'));
    await page.mouse.up();
    return lit;
  };
  const row = (path, el = '') => `.beside-list [data-path="${path}"]${el}`;

  // ── the list and the page are where one left them ──
  await open(`${at}?folder=${encodeURIComponent('漢字')}`, '.cover img[src]');
  const names = await page.$$eval('.beside-list li[data-path^="漢字/"]', (e) => e.map((x) => x.dataset.path));
  await wheel('.beside-list', 3000);
  const far = await list(), one = await page.$$eval('.beside-list li[data-path^="漢字/"]', (e) => { const b = e[0].closest('.beside-list').getBoundingClientRect(); return e.filter((x) => { const r = x.getBoundingClientRect(); return r.top > b.top + 40 && r.bottom < b.bottom - 40; })[3].dataset.path; });
  await page.evaluate(() => scrollTo(0, 900)); await sleep(150);
  const deep = await y(), low = await list();
  await page.click(row(one, ' > a'));
  await page.waitForFunction((n) => document.querySelector('.crumbs [aria-current]')?.textContent === n, one.split('/')[1]);
  await sleep(200);
  step('목록에서 폴더를 열어도 목록은 그 자리다', far > 2000 && Math.abs(await list() - low) < 2, `${far} ${low} → ${await list()}`);
  await page.goBack(); await page.waitForSelector('.cover img[src]'); await sleep(500);
  step('뒤로 가면 목록도 화면도 떠난 그 자리다', Math.abs(await list() - low) < 2 && Math.abs(await y() - deep) < 2, `목록 ${low} → ${await list()}, 화면 ${deep} → ${await y()}`);
  await page.goForward(); await page.waitForFunction(() => document.querySelectorAll('.shot').length === 1); await sleep(300);
  step('앞으로 가도 그렇다', Math.abs(await list() - low) < 2, `${await list()}`);
  await page.evaluate(() => document.querySelector('header a[href="/"]').click()); await page.waitForFunction(() => location.pathname === '/'); await sleep(300);
  await page.goBack(); await page.waitForSelector('.beside-list .tree'); await sleep(400);
  step('다른 앱에 다녀와도 그렇다', Math.abs(await list() - low) < 2, `${await list()}`);
  await page.reload(); await page.waitForSelector('.shot'); await sleep(400);
  step('새로 고쳐도 그렇다', Math.abs(await list() - low) < 2, `${await list()}`);
  // published anew meanwhile: the way back loads the document, and what stood there is still known
  await page.click('.photos-body > .crumbs a:has-text("漢字")'); await page.waitForSelector('.cover img[src]'); await sleep(300);
  await page.evaluate(() => scrollTo(0, 1500)); await wheel('.beside-list', -700);
  const again = [await y(), await list()];
  await page.click('.beside-list .tree-top a'); await sleep(400);
  await page.evaluate(() => { window.old = true; const f = window.fetch; window.fetch = (a, ...o) => (a === '/' ? Promise.resolve(new Response('<!-- another -->')) : f(a, ...o)); });
  await page.goBack(); await page.waitForFunction(() => !window.old && document.querySelector('.cover img[src]')); await sleep(600);
  step('사이트가 새로 올라온 뒤에도 돌아온 자리는 남아 있다', Math.abs(await y() - again[0]) < 2 && Math.abs(await list() - again[1]) < 2, `${again} → ${await y()},${await list()}`);
  await page.click('.photos-body > .crumbs a:has-text("漢字")'); await page.waitForSelector('.cover');
  const last = names.at(-1);
  await page.click(`.cover[data-folder="${last}"] .cover-open`); await page.waitForFunction(() => document.querySelectorAll('.shot').length === 1); await sleep(200);
  step('표지로 연 폴더가 목록에서 안 보이는 데 있으면 그 줄을 보인다', await seen(row(last, ' > a')));

  // ── what was found is the folder itself ──
  await open(`${at}?folder=${encodeURIComponent('음식')}`, '.shot img[src]');
  const was = await folders();
  await page.fill('.beside-side input', '화면'); await page.waitForSelector('ul.explorer > li[data-path="화면"]');
  const lit = await drag('.shot:nth-child(1) .shot-open', '.beside-list li[data-path="화면"]');
  step('찾은 폴더에 사진을 끌어 놓는다', lit && await until(async () => (await folders())['화면'] === was['화면'] + 1), JSON.stringify([lit, (await folders())['화면'], was['화면']]));
  await page.click('.toast .link:has-text("되돌리기")'); await until(async () => (await folders())['화면'] === was['화면']);
  await menuOf('.beside-list li[data-path="화면"] a');
  const found = (await menuItems()).join();
  await page.keyboard.press('Escape');
  await page.fill('.beside-side input', ''); await menuOf(row('화면', ' a'));
  step('찾은 폴더의 메뉴는 나무의 그 줄의 것과 같다', found === (await menuItems()).join() && found.includes('이름 바꾸기·옮기기…'), found);
  await page.keyboard.press('Escape');
  await page.fill('.beside-side input', '가을'); await sleep(150);
  step('다르게 적힌 같은 글자도 찾는다 (자모로 풀린 이름)', (await page.$$('.beside-list li')).length === 1, (await texts('.beside-list li')).join());
  await page.fill('.beside-side input', '漢字'); await sleep(150);
  const some = (await page.$$('.beside-list li[data-path]')).length;
  await wheel('.beside-list', 60000); await wheel('.beside-list', 60000);
  step('찾은 것이 많아도 끝까지 나온다', some >= 200 && some < 262 && (await page.$$('.beside-list li[data-path]')).length === 262, `${some} → ${(await page.$$('.beside-list li[data-path]')).length}`);
  const stood = await list();
  await page.click('.beside-list li[data-path]:last-child > a'); await page.waitForFunction(() => document.querySelectorAll('.shot').length === 1); await page.goBack(); await page.waitForSelector('.beside-list li[data-path]'); await sleep(500);
  step('찾던 말과 자리도 돌아오면 그대로다', await page.inputValue('.beside-side input') === '漢字', `${await page.inputValue('.beside-side input')} ${stood} → ${await list()}`);
  await page.fill('.beside-side input', '');

  // ── the one window a folder is picked in ──
  await open(`${at}?folder=${encodeURIComponent('음식')}`, '.shot img[src]');
  const into = async (sel) => { await menuOf(sel); await pick('옮기기…'); await page.waitForSelector('dialog .into'); await page.waitForFunction(() => !/찾는 중/.test(document.querySelector('.into-list').textContent)); };
  await into('.shot:nth-child(1) .shot-open');
  const heads = await texts('.into-title'), first = await texts('.into-list .many-one');
  step('이미 정리된 사진도 옮길 때 제안이 먼저 나온다: 지금 폴더가 맞으면 그렇다고, 그리고 그다음은 어디인지', heads[0] === '제안하는 폴더' && heads[1] === '지금 폴더가 아니라면' && heads.at(-1) === '모든 폴더' && /^음식지금 폴더 · \d+%/.test(first[0]), `${heads.join()} | ${first.slice(0, 4).join(' | ')}`);
  await shot('into');
  await page.click('.into [data-path="漢字"] .many-turn');
  const rows = () => page.$$eval('.into-list [data-path^="漢字/"] input[name=to]', (e) => e.length), drawn = await rows();
  for (let i = 0; i < 3; i++) await wheel('.into-list', 60000);
  const all = await rows();
  step('옮기는 창의 폴더는 끝까지 나온다: 이름을 치지 않아도', all === 261 && drawn < all, `${drawn} → ${all}`);
  const to = await page.$$eval('.into-list [data-path^="漢字/"]', (e) => e.at(-1).dataset.path);
  await page.click(`.into-list [data-path="${to}"] label`);
  step('고른 폴더를 아래에 말한다', (await texts('.into-said b'))[0] === to, (await texts('.into-said'))[0]);
  await page.click('dialog button[type=submit]');
  step('거기로 옮겨진다', await until(async () => (await folders())[to] === 2));
  await page.click('.toast .link:has-text("되돌리기")'); await until(async () => (await folders())[to] === 1);
  // a photo that is out of place: the folder it is like stands first
  const off = (await said(`/photos/api/v1/libraries/${library}/suggest?of=astray`)).groups[0], from = off.from, name = off.photos[0].name;
  await open(`${at}?${new URLSearchParams({ folder: from, at: name })}`, '.shot.came');
  await into('.shot.came .shot-open');
  const best = await page.$$eval('.into-list .many-one:not(.fixed)', (e) => e[0].dataset.path);
  await page.dblclick('.into-list .many-one:not(.fixed) label');
  step('자리가 틀린 사진은 맞는 폴더가 맨 앞이고, 두 번 누르면 그리로 간다', best === off.folder && await until(async () => (await said(`/photos/api/v1/libraries/${library}/find`, 'POST', { folder: best, order: 'name', n: 500 })).photos.some((p) => p.name === name)), `${from} → ${best} (${off.folder})`);
  await open(`${at}?folder=${encodeURIComponent('음식')}`, '.shot img[src]'); await into('.shot:nth-child(1) .shot-open');
  step('최근에 넣은 폴더도 앞에 나온다', (await texts('.into-title')).includes('최근에 넣은 폴더'), (await texts('.into-title')).join());
  await page.fill('.into input[type=search]', '漢字/'); await page.click('.into-list .many-one:nth-child(3) label');
  await page.click('.into-said button:has-text("이 안에 새 폴더…")');
  step('고른 폴더 안에 새 폴더를 쓴다', /^漢字\/.+\/$/.test(await page.inputValue('.into input[type=search]')), await page.inputValue('.into input[type=search]'));
  await page.keyboard.press('Escape');

  // ── the same thing, the same hand ──
  const ours = ['크게 보기', '내려받기', '옮기기…', '폴더에서 보기', '비슷한 사진', '파일에서 보기', '지우기…'], order = (items) => items.filter((x) => ours.includes(x));
  const menus = {};
  const look = async (where, url, sel) => { await open(url, sel); await menuOf(`${sel} .shot-open`); menus[where] = order(await menuItems()); await page.keyboard.press('Escape'); };
  await look('폴더', `${at}?folder=${encodeURIComponent('음식')}`, '.shot'); await look('모두', `${at}?all=1`, '.shot'); await look('정리', `${at}/sort`, '.sort-group .shot'); await look('똑같은', `${at}/sort?of=same`, '.same-one .shot');
  const same = Object.entries(menus).map(([k, v]) => [k, v, ours.filter((x) => v.includes(x))]);
  step('사진의 메뉴는 어느 화면에서든 같은 것이 같은 차례로', same.every(([, v, o]) => v.join() === o.join()) && ['모두', '똑같은'].every((k) => menus[k].length === ours.length), JSON.stringify(menus));
  await open(at, '.cover img[src]');
  await page.hover('.cover[data-folder="음식"]'); await page.click('.cover[data-folder="음식"] .shot-pick'); await page.click('.cover[data-folder="화면"] .cover-open'); await page.click('.shot:nth-child(1) .shot-open');
  step('폴더의 표지도 사진과 함께 골라진다', (await texts('.shots-bar .picked'))[0] === '폴더 2곳, 사진 1장 고름' && page.url().endsWith(at), (await texts('.shots-bar .picked'))[0]);
  await shot('covers');
  const had = await folders(), into_ = names[5];
  await page.click('.shots-bar button:has-text("옮기기…")'); await page.waitForSelector('dialog .into'); await page.fill('.into input[type=search]', into_); await page.click('dialog button[type=submit]');
  step('함께 옮겨지고', await until(async () => { const f = await folders(); return f[`${into_}/음식`] === had['음식'] && f[`${into_}/화면`] === had['화면'] && f[into_] === 2; }), JSON.stringify(Object.keys(await folders()).filter((x) => x.startsWith(into_))));
  await page.click('.toast .link:has-text("되돌리기")');
  step('함께 되돌려진다', await until(async () => { const f = await folders(); return f['음식'] === had['음식'] && f['화면'] === had['화면'] && f[into_] === 1; }));
  await open(at, '.cover img[src]');
  await drag('.cover[data-folder="음식"] .cover-open', row('20240406_벚꽃', ' a'));
  step('표지 하나는 끌면 바로 나무의 폴더로 옮겨진다', await until(async () => (await folders())['20240406_벚꽃/음식'] === had['음식']));
  await page.click('.toast .link:has-text("되돌리기")');
  step('폴더 하나를 옮긴 것도 되돌린다', await until(async () => (await folders())['음식'] === had['음식']));
});
