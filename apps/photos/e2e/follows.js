// What is suggested follows the folders, and says why; a photo whose name is taken is moved under another, by a rule the person
// chooses; a condition that tells large and small letters apart (docs/photos.md §3, §8). The service is the real one, on made-up photos.
const { run } = require('../../../web/e2e/kit');
const { ask, start } = require('./site');

run('follows', async ({ ctx, page, step, sleep, open, texts, menuItems, menuOf, pick, shot }) => {
  const { library, place } = await start({ PHOTO_AGAIN: '1' }), at = `/photos/${library}`;
  const api = async (method, rest, d) => JSON.parse((await ask({ method, path: `/photos/api/v1/libraries/${library}${rest}`, headers: { 'content-type': 'application/json' }, body: Buffer.from(d ? JSON.stringify(d) : '').toString('base64') })).body || '{}');
  const rested = async () => { for (let i = 0; i < 300 && (await api('GET', '/now')).working; i++) await sleep(100); };
  const all = async () => (await api('POST', '/find', { n: 200 })).photos;
  const heads = async () => (await texts('.sort-group h2')).join(' | ');
  await rested();

  // ── why ──
  await open(`${at}/sort?of=astray`, '.sort-group[data-from] .shot img[src]');
  const by = (await texts('.sort-by'))[0];
  step('묶음마다 무엇으로 보아 얼마나 맞는지 말한다', /기준: 모습.* · 이 폴더 \d+%, 지금 폴더 \d+%/.test(by), by);
  step('언제 매긴 제안인지', /제안을 매긴 때: /.test((await texts('.sort-state'))[0]), (await texts('.sort-state'))[0]);
  await page.click('.sort-by button:has-text("근거 보기")');
  await page.waitForSelector('dialog .why .shot img[src]');
  const lines = await texts('dialog .why-rule'), alike = await page.$$eval('dialog .why .shots', (u) => u.map((x) => x.children.length));
  step('근거: 규칙마다 두 폴더가 받은 값과 가까운 사진의 수', /점수/.test(lines[0]) && /모습.*가까운 \d+장 가운데 \d+장/.test(lines[1]) && lines.every((x) => /20240501_제주.*지금 폴더: 20240712_지리산/.test(x)), lines.join(' | '));
  step('두 폴더에서 가장 닮은 사진이 닮은 정도와 함께', alike.length === 2 && alike.every((n) => n > 0) && (await texts('dialog .why .shot-sure')).every((x) => /^\d+%$/.test(x)), JSON.stringify(alike));
  await shot('why');
  await page.click('dialog button:has-text("닫기")');

  // ── the folders change, and what is suggested with them ──
  const jeju = (await all()).filter((p) => p.folder === '20240501_제주').map((p) => p.id);
  for (const id of jeju) await api('POST', '/move', { moves: [{ id, to: '새 제주' }] });  // one after another, as a person does
  await rested();
  await page.evaluate(() => { let on = true; Object.defineProperty(document, 'hidden', { configurable: true, get: () => on }); document.dispatchEvent(new Event('visibilitychange')); window.comeBack = () => { on = false; document.dispatchEvent(new Event('visibilitychange')); }; });
  await sleep(3100);
  await page.evaluate(() => window.comeBack());
  await page.waitForFunction(() => /→ 새 제주/.test(document.querySelector('.sort-group h2')?.textContent ?? ''), null, { timeout: 15000 });
  step('목적지의 사진이 모두 다른 폴더로 가면 제안도 그리로 간다: 화면으로 돌아오기만 해도', /20240712_지리산 → 새 제주/.test(await heads()) && !/20240501_제주/.test(await heads()), await heads());
  const had = (await api('GET', '/now')).held.round;
  await page.click('.sort-state button:has-text("모두 다시 매기기")');
  for (let i = 0; i < 100 && (await api('GET', '/now')).held.round === had; i++) await sleep(100);
  await page.waitForFunction(() => /제안을 매긴 때/.test(document.querySelector('.sort-state').textContent));
  step('모두 다시 매기기', (await api('GET', '/now')).held.round > had && /새 제주/.test(await heads()));

  // ── a name that is taken ──
  const some = (await page.$$eval('.sort-group .shot', (e) => e.map((x) => Number(x.dataset.photo)))), one = (await all()).find((p) => p.id === some[0]);
  const two = (await all()).find((p) => p.id === some[1]), large = two.name.replace('.jpg', '.JPG');
  await ask({ put: { from: `20240712_지리산/${one.name}`, to: `새 제주/${one.name}` } });
  await ask({ put: { from: `20240712_지리산/${two.name}`, to: `새 제주/${large}` } });
  await page.click('.sort-group .head-tools button:has-text("장 이 폴더로")');
  await page.click('.put-bar button:has-text("디스크에 반영")');
  await page.waitForSelector('.toast:has-text("옮겼습니다")');
  const toast = (await texts('.toast'))[0], now = (await all()).filter((p) => some.includes(p.id));
  step('이름이 겹친 사진은 새 이름으로 옮겨지고, 그렇게 말한다', now.every((p) => p.folder === '새 제주') && now.find((p) => p.id === one.id).name === one.name.replace('.jpg', ' (2).jpg') && /이름이 겹쳐 새 이름을 붙였습니다: .* \(2\)\.jpg/.test(toast), toast);
  step('대소문자만 다른 이름은 다른 이름이다: 제 이름대로 나란히 놓인다', large !== two.name && now.find((p) => p.id === two.id).name === two.name, `${two.name} · ${large}`);
  await page.click('.toast button:has-text("되돌리기")');
  for (let i = 0; i < 50 && (await all()).find((p) => p.id === one.id).folder !== '20240712_지리산'; i++) await sleep(100);
  step('되돌리면 제 이름으로 돌아온다', (await all()).find((p) => p.id === one.id).name === one.name);

  // ── the rule for it ──
  await open(`${at}/policy`, '.names-one');
  const rules = await texts('.names-one');
  step('규칙마다 실제 사진의 이름이 어떻게 되는지 보인다', rules.length === 7 && /번호 붙이기.* → .* \(2\)\.\w+/.test(rules[0]) && /옮기지 않고/.test(rules[5]), rules.join(' | '));
  await page.click('.names-one:has-text("있던 폴더를 앞에")');
  await page.waitForSelector('.toast');
  step('누르면 바로 바뀐다', (await api('GET', '')).taken === '{folder} {name}');
  await page.click('.names-one:has-text("직접 쓰기")');
  await page.fill('.names-own input', '{yyyy}{mm}{dd} {none}');
  await page.waitForFunction(() => document.querySelector('.names-own [role=status]')?.classList.contains('bad'));
  await page.fill('.names-own input', '{name} 사본{n}');
  await page.waitForSelector('.names-own button:has-text("저장"):visible');
  const own = (await texts('.names-own [role=status]'))[0];
  await shot('names');
  await page.click('.names-own button:has-text("저장")');
  for (let i = 0; i < 30 && (await api('GET', '')).taken !== '{name} 사본{n}'; i++) await sleep(100);
  step('직접 쓰면 쓰는 동안 본보기가 따라오고, 저장하면 그 규칙이다', (await api('GET', '')).taken === '{name} 사본{n}' && / → .* 사본2\.\w+/.test(own), own);
  await open(`${at}/policy`, '.names-own input');
  step('다시 열어도 그 글이 있다', (await page.inputValue('.names-own input')) === '{name} 사본{n}');
  await api('PATCH', '', { taken: '{name} ({n})' });

  // ── large and small letters ──
  await open(at, '.cover img[src]');
  await page.click('.shots-bar button:has-text("조건…")');
  await page.click('dialog .conditions > button:has-text("조건 추가")');
  await page.fill('dialog .condition input', 'img_');
  const off = await page.getAttribute('dialog .condition .apart', 'aria-pressed');
  await page.click('dialog .condition .apart');
  await shot('apart');
  const on = await page.getAttribute('dialog .condition .apart', 'aria-pressed');
  await page.click('dialog .actions button[type=submit]');
  await page.waitForSelector('.shots-bar .chip');
  const chip = (await texts('.shots-bar .chip'))[0], small = await api('POST', '/find', { where: { of: [{ field: 'name', op: 'has', value: 'pxl_', case: true }] } }), either = await api('POST', '/find', { where: { of: [{ field: 'name', op: 'has', value: 'pxl_' }] } });
  step('조건의 Aa: 켜면 대소문자를 나눈다', off === 'false' && on === 'true' && /대소문자 구분/.test(chip) && small.total === 0 && either.total > 0, `${chip} · ${small.total} / ${either.total}`);
});
