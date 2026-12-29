// The policy drawn as a flow (docs/photos.md §3): what a new library has, blocks put on the arrows, joined, taken out and taken
// back, a regular expression with what it catches, how the flow does while it is changed, a photo followed down it, and kept.
const { run } = require('../../../web/e2e/kit');
const { ask, start } = require('./site');

const texts = (p, sel) => p.$$eval(sel, (els) => els.map((e) => e.textContent.trim()));

run('chart', async ({ ctx, page, step, sleep, open, BASE, watch }) => {
  const { library } = await start(), at = `/photos/${library}/policy`;
  const api = async (method, rest, d) => JSON.parse((await ask({ method, path: `/photos/api/v1/libraries/${library}${rest}`, headers: { 'content-type': 'application/json' }, body: Buffer.from(d ? JSON.stringify(d) : '').toString('base64') })).body);
  const kept = async () => (await api('GET', '/policy')).policy;
  const counted = () => page.waitForFunction(() => !document.querySelector('.trial.counting') && document.querySelector('.trial-said b'));
  const said = async () => (await texts(page, '.trial-said b')).map((x) => parseInt(x, 10));
  const block = (id) => `.chart-block[data-step="${id}"]`;
  const press = (id) => page.click(block(id), { position: { x: 60, y: 14 } });
  /** Where the middle of a block, or of something in it, is in the window. */
  const mid = (sel) => page.$eval(sel, (e) => { const r = e.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2, l: r.left, t: r.top, b: r.bottom }; });
  const add = async (from, kind) => { await page.click(`.chart-add[data-act="${from}"]`); await page.click(`.menu .menu-item:has-text("${kind}")`); };

  // ── what a library begins with ──
  await open(at, '.trial-line b');
  await counted();
  const first = await said();
  step('새 폴더의 정책: 견주는 블록 하나, 얼마나 맞는지가 옆에', (await texts(page, '.chart-block')).length === 1 && /견주어 고르기모습보통찍은 때보통100% 를 정하고/.test((await texts(page, '.chart-block'))[0]) && first[0] > 60, `${first} ${(await texts(page, '.chart-block'))[0]}`);
  const room = await page.$eval('.flow-canvas', (e) => e.getBoundingClientRect().height);
  step('그림은 제 크기만큼만 자리를 쓴다', room < 330, `${room}px`);

  // ── a condition put before it, by a regular expression ──
  await add('.', '조건으로 나누기');
  step('맨 앞의 + : 조건이 들어서고, 있던 블록은 그 아래로', (await kept()).blocks.length === 1 && (await texts(page, '.chart-block')).length === 2 && (await mid('.chart-block.is-ask')).b < (await mid('.chart-block.is-weigh')).t && await page.isVisible('.policy-bar button:has-text("저장")'));
  await page.selectOption('.policy-panel .condition select[aria-label="어떻게"]', 're');
  await page.fill('.policy-panel input.regex', '^Screenshot_(?P<해>\\d{4})(\\d\\d)');
  await page.waitForSelector('.found-some .caught');
  step('정규식: 쓰는 대로 맞는 사진과 괄호가 잡은 것을 보인다', /^11장 이 맞습니다 \(모두 75장\)/.test((await texts(page, '.found'))[0]) && /\{1\} 2024\{2\} \d\d\{해\} 2024/.test((await texts(page, '.found-some .caught'))[0]), (await texts(page, '.found-some .caught'))[0]);
  await page.fill('.policy-panel input.regex', '^Screenshot_(');
  await page.waitForSelector('.found .bad');
  step('못 읽는 정규식은 까닭을 말하고, 그 블록에 표시한다', !!(await page.$('.chart-block.is-ask.incomplete')) && /정규식을 읽을 수 없습니다/.test((await texts(page, '.found'))[0]), (await texts(page, '.found'))[0]);
  await page.fill('.policy-panel input.regex', '^Screenshot_(?P<해>\\d{4})');
  await page.waitForSelector('.found-some');

  // ── its yes leads to a folder named by what was caught ──
  const askId = await page.$eval('.chart-block.is-ask', (e) => e.dataset.step);
  await add(`${askId}.yes`, '이 폴더로');
  step('맞으면 쪽의 + : 폴더가 그 오른쪽에, 같은 줄에 선다', (await mid('.chart-block.is-folder')).l > (await mid('.chart-block.is-ask')).l + 100 && Math.abs((await mid('.chart-block.is-folder')).y - (await mid('.chart-block.is-ask')).y) < 3);
  await page.click('.policy-bar button:has-text("저장")');
  await page.waitForSelector('.toast');
  step('덜 채운 블록이 있으면 저장하지 않고 그 블록을 가리킨다', /폴더를 고르세요/.test((await texts(page, '.toast')).join()) && !!(await page.$('.chart-block.is-folder.selected.incomplete')) && (await kept()).blocks.length === 1);
  await page.click('.policy-panel button:has-text("폴더 고르기")');
  await page.fill('dialog .folder-picker input', '화면/');
  await page.click('dialog .folder-picker .chip:has-text("{해}")');
  await page.click('dialog button[type=submit]');
  await page.waitForSelector('dialog', { state: 'detached' });
  step('폴더 이름에 정규식이 잡은 것을 넣는다', /화면\/〈해〉/.test((await texts(page, '.chart-block.is-folder'))[0]), (await texts(page, '.chart-block.is-folder'))[0]);

  // ── joined by hand: from the folder's dot on to what weighs ──
  const folderId = await page.$eval('.chart-block.is-folder', (e) => e.dataset.step), weighId = await page.$eval('.chart-block.is-weigh', (e) => e.dataset.step);
  const dot = await mid(`${block(folderId)} [data-port=then]`), goal = await mid(block(weighId));
  await page.mouse.move(dot.x, dot.y); await page.mouse.down(); await page.mouse.move(goal.x - 40, goal.y - 60, { steps: 4 }); await page.mouse.move(goal.x, goal.y, { steps: 4 }); await page.mouse.up();
  step('점을 끌어 다른 블록에 잇는다', !!(await page.$(`.chart-edge[data-edge="${folderId}.then"] .flow-label`)));
  const back = await mid(`${block(weighId)} [data-port=unsure]`), up = await mid(block(askId));
  await page.mouse.move(back.x, back.y); await page.mouse.down(); await page.mouse.move(up.x, up.y, { steps: 6 }); await page.mouse.up();
  step('되돌아가는 화살표는 잇지 않는다', !(await page.$(`.chart-edge[data-edge="${weighId}.unsure"]`)) && /한 방향으로만/.test((await texts(page, '.toast')).join()));
  await counted();
  await sleep(700);
  await counted();
  const arrows = await texts(page, '.chart-edge .flow-label');
  step('화살표마다 몇 할이 지나갔는지', arrows.some((x) => /^맞으면 15%$/.test(x)) && arrows.some((x) => /^아니면 85%$/.test(x)) && arrows.some((x) => /^다음 후보 15%$/.test(x)), arrows.join(' | '));
  step('저장하지 않은 채로, 저장한 것보다 얼마나 달라졌는지', /[−+]\d/.test((await texts(page, '.trial-said'))[0]) && (await kept()).blocks.length === 1, (await texts(page, '.trial-said'))[0]);

  // ── one photo followed ──
  await page.keyboard.press('Escape');
  const shot = (await api('GET', '/suggest')).groups.flatMap((g) => g.photos).find((p) => p.name.startsWith('Screenshot'));
  await page.click(`.strip-one[title="${shot.name}"]`);
  step('사진 한 장이 간 길이 켜진다', (await page.$$eval('.chart-block.lit', (e) => e.map((x) => x.dataset.step).sort().join())) === [askId, folderId, weighId].sort().join() && !!(await page.$(`.chart-edge.taken[data-edge="${askId}.yes"]`)) && !(await page.$(`.chart-edge.taken[data-edge="${askId}.no"]`)) && /→ 화면\/2024 새 폴더/.test((await texts(page, '.strip-said'))[0].replace(/\s+/g, ' ')), (await texts(page, '.strip-said'))[0]);

  // ── what weighs: a rule more, and where the weak ones go ──
  await press(weighId);
  await page.click('.policy-panel button:has-text("규칙 더하기")');
  await page.click('.menu .menu-item:has-text("이름의 날짜")');
  await page.click('.rule[data-rule="2"] .segs button:has-text("꼭 맞아야")');
  step('견주는 규칙은 블록 안에 줄로 선다', /모습보통찍은 때보통이름의 날짜: 적힌 날짜 안꼭 맞아야/.test((await texts(page, block(weighId)))[0]), (await texts(page, block(weighId)))[0]);
  await page.selectOption('.policy-panel .exits select', '+folder');
  await page.waitForFunction(() => document.querySelectorAll('.chart-block.is-folder').length === 2);
  await page.click('.policy-panel button:has-text("폴더 고르기")');
  await page.click('dialog .folder-picker .chip:has-text("연도")');
  await page.click('dialog button[type=submit]');
  await page.waitForSelector('dialog', { state: 'detached' });
  await press(weighId);
  await page.selectOption('.policy-panel select[name=level]', '0.5');
  step('약하면 갈 곳을 고르면 블록이 그 아래에 서고, 화살표가 얼마 아래인지 말한다', (await texts(page, `.chart-edge[data-edge="${weighId}.unsure"] .flow-label`))[0].startsWith('약하면 (<50%)'), (await texts(page, `.chart-edge[data-edge="${weighId}.unsure"] .flow-label`))[0]);

  // ── taken out, taken back, kept ──
  await press(folderId);
  await page.click('.policy-panel button:has-text("블록 빼기")');
  step('블록을 빼면 앞뒤가 이어진다', !(await page.$(block(folderId))) && !!(await page.$(`.chart-edge[data-edge="${askId}.yes"] .flow-edge-hit`)));
  await page.click('.policy-bar button:has-text("되돌리기")');
  step('되돌리면 있던 대로', !!(await page.$(block(folderId))) && /화면\/〈해〉/.test((await texts(page, block(folderId)))[0]));
  let left_ = '';
  page.once('dialog', (d) => { left_ = d.message(); void d.dismiss(); });
  await page.click('.tabs a:has-text("정리")');
  await sleep(200);
  step('저장하지 않고 떠나려 하면 묻고, 머문다', left_ !== '' && /\/policy$/.test(new URL(page.url()).pathname) && !!(await page.$(block(folderId))), left_);
  await page.click('.policy-bar button:has-text("저장")');
  await page.waitForFunction(() => !document.querySelector('.policy-bar button')?.textContent.startsWith('저장'));
  const now = await kept(), a = now.blocks.find((b) => b.id === askId), f = now.blocks.find((b) => b.id === folderId), w = now.blocks.find((b) => b.id === weighId);
  step('저장한 것이 그림과 같다', now.start === askId && a.if.of[0].op === 're' && a.yes === folderId && a.no === weighId && f.to === '화면/{해}' && f.then === weighId && w.rules.length === 3 && w.level === '0.5' && now.blocks.find((b) => b.id === w.unsure).to === '{yyyy}', JSON.stringify(now).slice(0, 300));
  await open(`/photos/${library}/sort`, '.sort-group .shot');
  step('정리가 이대로 제안한다', (await texts(page, '.sort-group h2')).includes('화면/2024'), (await texts(page, '.sort-group h2')).join(' · '));
  await page.click('.sort-group[data-folder="화면/2024"] .shot button.more');
  step('까닭: 그 폴더로 보낸 조건', /정규식 \^Screenshot/.test((await texts(page, '.menu'))[0]) || /새 폴더/.test((await texts(page, '.menu'))[0]), (await texts(page, '.menu'))[0].slice(0, 120));
  await page.click('.menu .menu-item:has-text("어떻게 여기로 왔나")');
  await page.waitForSelector('.chart-block.lit');
  step('정리에서 바로, 그 사진이 간 길로', /photo=\d+/.test(page.url()) && (await page.$$('.strip-one[aria-pressed=true]')).length === 1);

  // ── made from the folders ──
  await page.click('.policy-bar button:has-text("내 폴더에 맞춰 짜기")');
  await page.waitForSelector('.policy-bar button:has-text("저장")');
  await sleep(700);
  await counted();
  const fitted = await said();
  step('내 폴더에 맞춰 짜면 처음보다 잘 맞는다: 그날 첫 사진까지. 저장은 따로', fitted[0] > 85 && fitted[0] + fitted[1] > first[0] + first[1] + 20 && (await kept()).start === askId, `${first} → ${fitted}`);
  await page.click('.policy-bar button:has-text("되돌리기")');
  await page.waitForFunction(() => !document.querySelector('.policy-bar button')?.textContent.startsWith('저장'));

  // ── by the keys ──
  await page.focus(block(weighId));
  await page.keyboard.press('Enter');
  step('키로도 고른다', !!(await page.$(`${block(weighId)}.selected`)) && /견주어 고르기/.test((await texts(page, '.policy-panel h3'))[0]));
  await page.focus(`.chart-add[data-act="${weighId}.unsure"]`);
  await page.keyboard.press('Enter');
  step('+ 도 키로 연다', (await page.$$('.menu .menu-item')).length === 3);
  await page.keyboard.press('Escape');

  // ── a phone, in English ──
  const phone = await ctx.browser().newContext({ viewport: { width: 360, height: 740 }, hasTouch: true, isMobile: true, locale: 'en-US' });
  await require('../../../web/e2e/mock').install(phone);
  const small = await phone.newPage();
  watch(small);
  await phone.addCookies([{ name: 'lang', value: 'en', url: BASE }]);
  await small.goto(`${BASE}${at}`, { waitUntil: 'networkidle' });
  await small.waitForSelector('.trial-line b');
  const inside = await small.evaluate(() => { const c = document.querySelector('.flow-canvas').getBoundingClientRect(); return [...document.querySelectorAll('.chart-block')].every((b) => { const r = b.getBoundingClientRect(); return r.left >= c.left && r.right <= c.right && r.top >= c.top && r.bottom <= c.bottom; }) && document.documentElement.scrollWidth <= innerWidth; });
  await small.$eval(block(askId), (e) => e.scrollIntoView({ block: 'center' }));
  await small.tap(block(askId));
  await small.waitForSelector('.found-some');
  const left = await small.$$eval('#main *', (els) => [...new Set(els.flatMap((e) => [...e.childNodes].filter((x) => x.nodeType === 3 && /[가-힣]/.test(x.data)).map((x) => x.data.trim())))]);
  step('폰에서도 다 보이고 눌러 고치며, 영어로 읽힌다', inside && left.every((x) => /우리 사진|제주|벚꽃|지리산|야경|음식|화면|해|가-힣/.test(x)), left.slice(0, 6).join(' | '));
  await phone.close();
});
