// The photos sorted again where they are, the files that are one and the same, several photo folders made at once, and the way
// from one to the others (docs/photos.md §3, §5). The service is the real one, on made-up photos.
const { run } = require('../../../web/e2e/kit');
const { ask, start } = require('./site');

run('again', async ({ page, step, sleep, open, texts, menuItems, menuOf, pick, shot }) => {
  const { library, place } = await start({ PHOTO_AGAIN: '1' }), at = `/photos/${library}`;
  const api = async (method, rest, d) => JSON.parse((await ask({ method, path: `/photos/api/v1/libraries${rest}`, headers: { 'content-type': 'application/json' }, body: Buffer.from(d ? JSON.stringify(d) : '').toString('base64') })).body || '{}');
  const rested = async (id = library) => { for (let i = 0; i < 200 && (await api('GET', `/${id}/now`)).working; i++) await sleep(100); };
  const tab = (name) => `.sort-piles button:has-text("${name}")`;

  // ── the way out ──
  await open(at, '.cover img[src]');
  step('목록으로 가는 길과 다른 사진 폴더로 가는 메뉴가 머리에 있다', /사진 폴더 목록 · 다른 사진 폴더로/.test((await texts('.page-head + .meta, .meta')).join(' ')), (await texts('.meta')).join(' | '));
  await page.click('.meta button:has-text("다른 사진 폴더로")');
  await page.waitForSelector('[role=menu]');
  step('다른 사진 폴더들', /우리 사진.*책장.*모음/.test((await menuItems()).join()), (await menuItems()).join());
  await pick('책장');
  await page.waitForFunction(() => /책장/.test(document.querySelector('h1').textContent));
  await page.click('.meta a:has-text("사진 폴더 목록")');
  await page.waitForSelector('.library');
  step('목록으로', new URL(page.url()).pathname === '/photos');

  // ── several at once ──
  await page.click('button:has-text("사진 폴더 정하기")');
  await page.waitForSelector('dialog .many-one');
  step('폴더마다 고르는 칸이 있고, 지금 폴더에 무엇이 들었는지 말한다', /폴더 \d+ · 사진 0 · zip 0/.test((await texts('dialog .folder-picker p.muted')).join()) && (await page.$$('dialog .many-one input[type=checkbox]')).length > 2, (await texts('dialog .folder-picker p.muted')).join(' | '));
  const into = async (name) => { await page.click(`dialog .many-one:has-text("${name}") button:has-text("열기")`); await page.waitForFunction((n) => document.querySelector('dialog .crumbs').textContent.includes(n), name); };
  await into('묶음');
  await page.click('dialog .many-head input[type=checkbox]');
  await page.click('dialog .crumbs button:has-text("내 저장소")');
  await page.waitForSelector('dialog .many-one:has-text("모음")');
  await into('책장');
  await page.click('dialog .many-one label:has-text("만화")');
  step('다른 층에서 고른 것이 함께 남는다', /고른 폴더 3곳/.test((await texts('dialog .picked-folders'))[0]) && !(await page.isVisible('dialog input[maxlength="60"]')), (await texts('dialog .picked-folders'))[0]);
  await shot('picker');
  await page.click('dialog button:has-text("사진 폴더로 만들기")');
  await page.waitForFunction(() => document.querySelectorAll('.library').length === 6);
  const libs = (await api('GET', '')).libraries, zips = libs.find((x) => x.path === '묶음/스캔');
  await rested(zips.id);
  const one = await api('GET', `/${zips.id}`);
  step('한 번에 셋이 생기고, zip 만 든 폴더도 책으로 읽힌다', one.photos === 6 && one.folders.every((f) => f.book) && one.wrong === 1, JSON.stringify([one.photos, one.wrong, one.folders.map((f) => f.path)]));

  // ── what does not fit where it is ──
  await rested();
  await open(`${at}/sort`, '.sort-group .shot');
  step('정리에 더미가 셋: 새 사진, 자리가 맞지 않는 사진, 똑같은 사진', /새 사진\d+/.test((await texts(tab('새 사진')))[0]) && /자리가 맞지 않는 사진2/.test((await texts(tab('자리가')))[0]) && /똑같은 사진1/.test((await texts(tab('똑같은')))[0]), (await texts('.sort-piles button')).join(' '));
  await page.click(tab('자리가'));
  await page.waitForSelector('.sort-group[data-from]');
  step('어느 폴더에서 어느 폴더로인지 묶여 선다', /20240712_지리산 → 20240501_제주/.test((await texts('.sort-group h2'))[0]) && (await page.$$('.sort-group .shot')).length === 2 && new URL(page.url()).searchParams.get('of') === 'astray', (await texts('.sort-group h2')).join(' | '));
  await shot('astray');
  await page.hover('.sort-group .shot:first-child');
  await page.click('.sort-group .shot:first-child .shot-pick');
  await page.click('.sort-group button:has-text("1장 이 폴더로")');
  await page.waitForFunction(() => document.querySelectorAll('.sort-group .shot').length === 1);
  await page.click('.sort-group button:has-text("모두 고르기")');
  await page.click('.sort-group .head-tools button:has-text("지금 폴더가 맞음")');
  await page.waitForFunction(() => !document.querySelector('.sort-group[data-from="20240712_지리산"]'));
  const then = await api('GET', `/${library}`);
  step('하나는 옮기기로 정하고 하나는 지금 폴더가 맞다고 한다: 다시 묻지 않는다', then.piles.astray === 0 && then.put === 1, JSON.stringify([then.piles, then.put]));
  await page.click('.toast button:has-text("되돌리기")');
  await rested();
  step('되돌리면 다시 묻는다', (await api('GET', `/${library}`)).piles.astray === 1);

  // ── a folder sorted into folders of its own ──
  const { policy } = await api('GET', `/${library}/policy`);
  await api('PATCH', `/${library}`, { policy: { start: 'f', blocks: [{ id: 'f', kind: 'folder', to: '{folder}/{yyyy}-{mm}', then: '' }] } });
  await rested();
  await open(at, '.cover img[src]');
  await menuOf('.cover[data-folder="20240501_제주"]');
  await pick('이 폴더 정리하기…');
  await page.waitForSelector('.sort-group');
  const groups = await page.$$eval('.sort-group', (all) => all.map((x) => x.dataset.folder)), n = (await page.$$('.sort-group .shot')).length;
  step('폴더의 메뉴에서: 그 안의 하위 폴더로 나눈다', groups.join() === '20240501_제주/2024-05' && /다시 정리합니다/.test((await texts('.sort-head'))[0]), `${groups.join()} (${n})`);
  await page.click('.sort-group .head-tools button:has-text("장 이 폴더로")');
  await page.waitForSelector('.empty:has-text("모두 지금 자리가 맞습니다")');
  step('정한 것만으로는 폴더가 생기지 않는다', !(await api('GET', `/${library}`)).folders.some((f) => f.path === '20240501_제주/2024-05'));
  await page.click('.put-bar button:has-text("디스크에 반영")');
  await page.waitForSelector('.sort-group .shot');
  step('먼저 정해 둔 한 장이 이 폴더로 들어왔고, 이어서 그것을 묻는다', (await page.$$('.sort-group .shot')).length === 1 && await page.$eval('.put-bar', (e) => e.hidden) && (await api('GET', `/${library}`)).folders.some((f) => f.path === '20240501_제주/2024-05'));
  await page.click('.sort-group .head-tools button:has-text("장 이 폴더로")');
  await page.waitForSelector('.put-bar:not([hidden]) button:has-text("디스크에 반영")');
  await page.click('.put-bar button:has-text("디스크에 반영")');
  await page.waitForFunction(() => document.querySelector('.put-bar').hidden);
  await sleep(1200);
  step('디스크에 반영한 뒤 한 번 더 해도 그대로다', !(await page.$('.sort-group')) && /모두 지금 자리가 맞습니다/.test((await texts('.empty')).join()), (await texts('.sort-group h2')).join());
  await api('PATCH', `/${library}`, { policy });

  // ── in the policy: among which folders, and into the one picked ──
  await open(`${at}/policy`, '.chart-block');
  await page.click('.chart-block.is-weigh');
  await page.click('.blocks-panel [data-param="among"] button:has-text("폴더 안으로…")');
  await page.waitForSelector('[role=menu]');
  await pick('지금 있는 폴더 안에서');
  step('견줄 폴더의 범위를 정하면 블록이 그것을 말한다', /〈지금 있는 폴더〉 안에서/.test((await texts('.chart-block.is-weigh'))[0]), (await texts('.chart-block.is-weigh'))[0]);
  await page.selectOption('.blocks-panel .exits label:has-text("고른 다음") select', '+folder');
  await page.waitForSelector('.chart-block.is-folder.selected');
  await page.click('.blocks-panel button:has-text("폴더 안으로…")');
  await page.waitForSelector('[role=menu]');
  await pick('고른 폴더 안의 달마다');
  step('고른 다음에 그 폴더 안을 달로 나눈다', /〈고른 폴더〉\/〈연도〉-〈월〉/.test((await texts('.chart-block.is-folder'))[0]), (await texts('.chart-block.is-folder'))[0]);
  await sleep(900);
  await shot('policy');
  await page.click('.policy-bar button:has-text("저장")');
  await page.waitForFunction(() => !document.querySelector('.policy-bar button')?.textContent.startsWith('저장'));
  await api('PATCH', `/${library}`, { policy });

  // ── files that are one and the same ──
  await rested();
  await open(`${at}/sort?of=same`, '.same-set');
  step('똑같은 사진: 무엇이 남고 무엇이 지워지는지', (await texts('.same-said')).sort().join() === '남김,지움,지움', (await texts('.same-set'))[0]);
  await shot('same');
  await page.click('.same-one:nth-child(2) .shot-open');
  await page.waitForSelector('dialog.whole');
  step('사진을 누르면 여기서도 크게 본다', (await texts('.same-said')).join() !== '지움,남김,지움');
  await page.keyboard.press('Escape');
  await page.click('.same-one:nth-child(2) .shot-pick');
  step('다른 것에 표시하면 그것을 남긴다', (await texts('.same-said')).join() === '지움,남김,지움');
  const kept = (await texts('.same-one:nth-child(2) .same-where'))[0];
  await page.click('.same button:has-text("나머지 2개 지우기")');
  await page.click('dialog button:has-text("지우기")');
  await page.waitForSelector('.empty:has-text("똑같은 사진이 없습니다.")');
  const left = (await api('POST', `/${library}/find`, { n: 200 })).photos.filter((p) => /^IMG_copy|^same/.test(p.name));
  step('한 번에 지우고 하나만 남는다', (await api('GET', `/${library}`)).piles.same === 0, `${kept} · ${left.map((p) => p.name).join()}`);
  await page.click('.toast button:has-text("되돌리기")');
  await page.waitForFunction(() => !document.querySelector('.toast'), null, { timeout: 15000 }).catch(() => undefined);
  await rested();
  await api('POST', `/${library}/look-again`);
  await rested();
  step('되돌리면 모두 돌아온다', (await api('GET', `/${library}`)).piles.same === 1);
});
