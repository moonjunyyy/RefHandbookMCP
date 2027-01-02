// The photo folders on a page (docs/photos.md): what is there, found by a photo, put away by the policy, taken back; the policy
// changed, counted and made from the folders; and this device's part of the looking. The service is the real one, on made-up photos.
const { run } = require('../../../web/e2e/kit');
const fs = require('fs'), path = require('path');
const { ask, start } = require('./site');

const texts = (p, sel) => p.$$eval(sel, (els) => els.map((e) => e.textContent.trim()));

run('photos', async ({ ctx, page, step, sleep, open, BASE, watch }) => {
  const { library } = await start(), at = `/photos/${library}`;
  const api = async (method, rest, d) => JSON.parse((await ask({ method, path: `/photos/api/v1/libraries/${library}${rest}`, headers: { 'content-type': 'application/json' }, body: Buffer.from(d ? JSON.stringify(d) : '').toString('base64') })).body);

  // ── the folders there are, and one's photos ──
  await open('/photos', '.library-face img[src]');
  step('사진 폴더 하나가 새 사진 넷과 장수로 선다', (await page.$$('.library:first-child .library-face img[src]')).length === 4 && /사진 75장/.test((await texts(page, '.library'))[0]) && /책 86쪽/.test((await texts(page, '.library'))[1]) && /정리할 것 14장/.test((await texts(page, '.library'))[0]));
  await page.click('.library .item-head a');
  await page.waitForSelector('.cover img[src]');
  step('들어가면 폴더가 제 첫 사진을 얼굴로 선다: 맨 위의 사진은 그 아래에', (await page.$$('.cover')).length === 6 && (await texts(page, '.cover')).some((x) => /20240501_제주14장/.test(x)) && (await page.$$('.shot')).length === 14);
  await page.click('.shots-bar .segs button:has-text("모두")');
  await page.waitForFunction(() => document.querySelectorAll('.shot').length === 75);
  step('모두: 폴더 없이 새것부터 한 번에', !(await page.isVisible('.covers')) && new URL(page.url()).searchParams.has('all'));
  await page.click('.shots-bar .segs button:has-text("폴더")');
  await page.click('.cover a:has-text("지리산")');
  await page.waitForFunction(() => document.querySelectorAll('.shot').length === 11);
  step('폴더로 들어가면 그 사진만, 주소와 길이 그것을 말한다', new URL(page.url()).searchParams.get('folder') === '20240712_지리산' && /우리 사진\/20240712_지리산/.test((await texts(page, '.crumbs'))[0]) && (await texts(page, '.tree li.current'))[0].startsWith('20240712_지리산'));
  await page.fill('.beside-side input[type=search]', '음');
  step('폴더는 이름으로 추린다', /^음식10/.test((await texts(page, '.beside-list li')).join()) && (await page.$$('.beside-list li')).length === 1);
  await page.fill('.beside-side input[type=search]', '');

  // ── a photo large, and the ones like it ──
  await page.click('.shot .shot-open');
  await page.waitForSelector('dialog.whole img');
  await page.waitForFunction(() => { const i = document.querySelector('dialog.whole img'); return i.complete && i.naturalWidth > 900; });
  step('누르면 창 가득, 원본으로', /2024/.test((await texts(page, '.whole-head p'))[0]));
  await page.click('dialog.whole [aria-label="비슷한 사진"]');
  await page.waitForSelector('.shots-face');
  await page.waitForFunction(() => document.querySelectorAll('.shot').length > 40);
  const kinds = async (n) => { const ids = (await page.$$eval('.shot', (e) => e.map((x) => Number(x.dataset.photo)))).slice(0, n); const all = (await api('POST', '/find', { n: 200 })).photos; return ids.map((i) => all.find((p) => p.id === i).folder); };
  step('닮은 순서로: 앞의 여덟이 모두 산이다', (await kinds(8)).every((f) => f === '20240712_지리산' || f === ''), (await kinds(8)).join(' '));
  await page.goBack();
  await page.waitForFunction(() => document.querySelectorAll('.shot').length === 11);
  step('뒤로 가면 보던 폴더', true);

  // ── by a photo of one's own: the site looks at it, then this device ──
  const own = Buffer.from((await ask({ file: 'PXL_1013.jpg' })).body);
  const asked = [];
  page.on('request', (r) => { if (r.url().endsWith('/find') && r.method() === 'POST') asked.push(JSON.parse(r.postData())); });
  const bring = async () => { const had = asked.length; const [c] = await Promise.all([page.waitForEvent('filechooser'), page.click('.shots-bar button:has-text("사진으로 찾기…")')]); await c.setFiles({ name: 'mine.jpg', mimeType: 'image/jpeg', buffer: own }); for (let i = 0; i < 100 && asked.length === had; i++) await sleep(100); await page.waitForFunction(() => /이 사진과 닮은 순서/.test(document.querySelector('.shots-bar').textContent) && document.querySelectorAll('.shot').length > 40); await sleep(300); };
  await bring();
  step('내 사진으로 찾으면 그 사진이 맨 앞, 사이트에는 작은 그림만 간다', (await kinds(6)).every((f) => f === '20240501_제주' || f === '') && asked.at(-1).picture?.length < 60000 && !asked.at(-1).look, (await kinds(6)).join(' '));
  await page.click('.shots-bar button.more');
  await page.click('[role=menu] >> text=이 기기에서 살펴보기');
  await bring();
  step('이 기기가 거들면 숫자만 간다', asked.at(-1).look?.length === 512 && !asked.at(-1).picture && (await kinds(6)).every((f) => f === '20240501_제주' || f === ''), JSON.stringify(Object.keys(asked.at(-1))));

  // ── conditions ──
  await open(at, '.cover img[src]');
  await page.click('.shots-bar button:has-text("조건…")');
  await page.click('dialog .conditions > button:has-text("조건 추가")');
  await page.selectOption('dialog .condition select[aria-label="무엇을"]', 'camera');
  await page.click('dialog button[type=submit]');
  await page.waitForFunction(() => document.querySelectorAll('.shot').length === 64);
  step('조건으로: 카메라로 찍은 것만, 조건은 줄에 남는다', /카메라: Google Pixel 9/.test((await texts(page, '.shots-bar .chip'))[0]), (await texts(page, '.shots-bar .chip')).join());
  await page.click('.shots-bar .chip');
  await page.waitForSelector('.cover img[src]');
  step('조건을 빼면 보던 폴더로 돌아온다', (await page.$$('.cover')).length === 6);

  // ── what waits, put away and taken back ──
  await open(`${at}/sort`, '.sort-group .shot img[src]');
  const groups = await page.$$eval('.sort-group', (all) => all.map((x) => x.dataset.folder));
  step('기다리는 사진이 갈 폴더끼리 모인다', groups.includes('20240501_제주') && groups.includes('20240712_지리산') && groups.includes('20240406_벚꽃'), groups.join(' · '));
  const jeju = '.sort-group[data-folder="20240501_제주"]';
  await page.click(`${jeju} .shot:nth-child(2 of .shot) button.more`);
  step('사진마다 다른 후보와 까닭', (await page.$$('.menu .menu-item')).length >= 3 && /모습|찍은 때/.test((await texts(page, '.menu'))[0]), (await texts(page, '.menu'))[0].slice(0, 80));
  await page.keyboard.press('Escape');
  await page.hover(`${jeju} .shot`);
  await page.click(`${jeju} .shot .shot-pick`);
  step('표시를 누른 사진은 빠진다', /4장 이 폴더로/.test((await texts(page, `${jeju} .section-head`))[0]) && (await page.$$(`${jeju} .shot:not(.picked)`)).length === 1);
  await page.click(`${jeju} button:has-text("4장 이 폴더로")`);
  await page.waitForSelector('.toast');
  step('정한 것만 가고, 뺀 것은 남는다; 파일은 아직 그대로다', (await api('GET', '')).put === 4 && (await api('GET', '')).folders.find((f) => f.path === '20240501_제주').n === 14 && (await api('GET', '')).waiting === 10 && (await page.$$(`${jeju} .shot`)).length === 1);
  await page.click('.toast button:has-text("되돌리기")');
  await page.waitForFunction((s) => document.querySelectorAll(`${s} .shot`).length === 5, jeju);
  step('되돌리면 제자리', (await api('GET', '')).waiting === 14);
  // to a folder of a new name
  const food = await page.$('.sort-group[data-folder="음식"]') ? '.sort-group[data-folder="음식"]' : '.sort-group:last-of-type';
  const n = (await page.$$(`${food} .shot`)).length;
  await page.click(`${food} button:has-text("다른 폴더로…")`);
  await page.fill('dialog .into input', '모음/새로');
  step('없는 이름이면 새 폴더라고 말한다', /새 폴더/.test((await texts(page, 'dialog .into'))[0]));
  await page.click('dialog button[type=submit]');
  await page.waitForSelector('.put-bar button');
  await page.click('.put-bar button:has-text("디스크에 반영")');
  await page.waitForFunction(() => document.querySelector('.put-bar').hidden);
  step('디스크에 반영하면 새 폴더로 옮긴다', (await api('GET', '')).folders.some((f) => f.path === '모음/새로' && f.n === n));

  // ── the policy: a word of it here, the whole in chart.js ──
  await api('PATCH', '', { policy: { rules: [{ kind: 'put', to: '화면/{yyyy}', if: { of: [{ field: 'name', op: 'has', value: 'Screenshot' }] } }, { kind: 'near', by: 'look' }, { kind: 'near', by: 'time' }] } });
  await open(`${at}/sort`, '.sort-group .shot');
  step('정해 둔 폴더가 정리에서 앞선다', (await page.$$eval('.sort-group', (all) => all.map((x) => x.dataset.folder))).includes('화면/2024'), (await page.$$eval('.sort-group', (all) => all.map((x) => x.dataset.folder))).join(' · '));

  // ── a phone, and the other language ──
  const phone = await ctx.browser().newContext({ viewport: { width: 360, height: 740 }, hasTouch: true, isMobile: true, locale: 'en-US' });
  await require('../../../web/e2e/mock').install(phone);
  const small = await phone.newPage();
  watch(small);
  await phone.addCookies([{ name: 'lang', value: 'en', url: BASE }]);
  for (const [to, sel] of [[at, '.shot img[src]'], [`${at}/sort`, '.sort-group .shot'], [`${at}/policy`, '.trial-line']]) {
    await small.goto(`${BASE}${to}`, { waitUntil: 'networkidle' });
    await small.waitForSelector(sel);
    const wide = await small.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    const left = await small.$$eval('#main *', (els) => [...new Set(els.flatMap((e) => [...e.childNodes].filter((x) => x.nodeType === 3 && /[가-힣]/.test(x.data)).map((x) => x.data.trim())))]);
    step(`${to.split('/').pop()}: 폰에서 옆으로 넘치지 않고, 영어로 읽힌다`, wide <= 0 && left.every((x) => /우리 사진|제주|벚꽃|지리산|야경|음식|화면|모음|새로|〈/.test(x)), `${wide}px ${left.slice(0, 12).join(' | ')}`);
  }
  // picked on a phone: what can be done with it stands at the foot, wherever one has scrolled, and no photo moves away from under the finger
  await small.goto(`${BASE}${at}?all=1`, { waitUntil: 'networkidle' });
  await small.waitForSelector('.shot img[src]');
  const stands = () => small.$eval('.shot', (e) => Math.round(e.getBoundingClientRect().top));
  const was = await stands();
  await small.locator('.shot-pick').nth(2).tap();
  const foot = await small.$eval('.shots-bar', (e) => Math.round(innerHeight - e.getBoundingClientRect().bottom));
  step('폰에서 고르면 할 일이 발치에 서고, 사진은 제자리', foot === 0 && await stands() === was, `${foot}px ${was} → ${await stands()}`);
  await phone.close();
});
