// The policy drawn as a flow (docs/photos.md §3): what a new library has, blocks put on the arrows, joined, taken out and taken
// back, a regular expression with what it catches, that put into the texts below and compared (docs/blockflow.md), how the flow does while it is changed, a photo followed down it, and kept.
const { run } = require('../../../web/e2e/kit');
const { clear, judged, seen } = require('../../../web/e2e/drawn');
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
  await page.selectOption('.blocks-panel .condition select[aria-label="어떻게"]', 're');
  await page.selectOption('.blocks-panel .condition select[aria-label="어떻게"]', 'starts');
  await page.fill('.blocks-panel .condition .words input', '2024');
  await page.waitForSelector('.found-near');
  step('시작하는 것은 없고 다른 데 들어 있으면, 그렇다고 보기 하나와 함께 말한다', /^이 글자가 있지만 그 자리\(맨 앞이나 맨 끝\)가 아닌 사진 [\d,]+장: \S*2024/.test((await texts(page, '.found-near'))[0]), (await texts(page, '.found'))[0].slice(0, 160));
  await page.selectOption('.blocks-panel .condition select[aria-label="어떻게"]', 're');
  await page.fill('.blocks-panel input.regex', '^Screenshot_(?P<해>\\d{4})(\\d\\d)');
  await page.waitForSelector('.found-some .caught');
  step('정규식: 쓰는 대로 맞는 사진과 괄호가 잡은 것을 보인다', /^11장 이 맞습니다 \(여기 오는 75장 가운데\)/.test((await texts(page, '.found'))[0]) && /해 20242 \d\d$/.test((await texts(page, '.found-some .caught'))[0]), (await texts(page, '.found-some .caught'))[0]);
  await page.fill('.blocks-panel input.regex', '^Screenshot_(');
  await page.waitForSelector('.found .bad');
  step('못 읽는 정규식은 까닭을 말하고, 그 블록에 표시한다', !!(await page.$('.chart-block.is-ask.incomplete')) && /정규식을 읽을 수 없습니다/.test((await texts(page, '.found'))[0]), (await texts(page, '.found'))[0]);
  await page.fill('.blocks-panel input.regex', '^Screenshot_(?P<해>\\d{4})');
  await page.waitForSelector('.found-some');

  // ── its yes leads to a folder named by what was caught ──
  const askId = await page.$eval('.chart-block.is-ask', (e) => e.dataset.step);
  await add(`${askId}.yes`, '이 폴더로');
  await sleep(150);  // the drawing takes its new height
  step('맞으면 쪽의 + : 폴더가 그 오른쪽에, 같은 줄에 선다', (await mid('.chart-block.is-folder')).l > (await mid('.chart-block.is-ask')).l + 100 && Math.abs((await mid('.chart-block.is-folder')).y - (await mid('.chart-block.is-ask')).y) < 3);
  await page.click('.policy-bar button:has-text("저장")');
  await page.waitForSelector('.toast');
  step('덜 채운 블록이 있으면 저장하지 않고 그 블록을 가리킨다', /폴더를 고르세요/.test((await texts(page, '.toast')).join()) && !!(await page.$('.chart-block.is-folder.selected.incomplete')) && (await kept()).blocks.length === 1);
  const into = '.blocks-panel .fill input', chip = (name) => `.words-bar .chip[data-variable="${name}"]`;
  await page.click(into);
  await page.keyboard.type('화면/');
  step('칸에 들어가면 넣을 수 있는 변수가 뜬다: 앞에서 잡은 것이 먼저, 사진의 것이 다음', /^해.*연도.*월/.test((await page.$$eval('.words-known .chip', (e) => e.map((x) => x.dataset.variable === '해' ? '해' : x.textContent))).join(' ')) && await page.$eval(into, (e) => e === document.activeElement), (await texts(page, '.words-known .chip')).join(' '));
  await page.click(chip('해'));
  step('폴더 이름에 정규식이 잡은 것을 넣는다', (await page.inputValue(into)) === '화면/{해}' && /화면\/〈해〉/.test((await texts(page, '.chart-block.is-folder'))[0]) && (await texts(page, '.words-behind mark')).join() === '{해}', (await texts(page, '.chart-block.is-folder'))[0]);
  await page.waitForSelector('.found-some .caught');
  step('정해지는 폴더를 사진 몇 장으로 보인다', /^11장 의 폴더가 정해집니다 \(여기 오는 11장 가운데\)/.test((await texts(page, '.found'))[0]) && (await texts(page, '.found-some .caught'))[0] === '→ 화면/2024', (await texts(page, '.found-some .caught'))[0]);
  await counted();
  await sleep(900);
  step('세는 동안에도 쓰던 칸에 그대로 있다', await page.$eval(into, (e) => e === document.activeElement && !document.querySelector('.words-bar').hidden));

  // ── joined by hand: from the folder's dot on to what weighs ──
  const folderId = await page.$eval('.chart-block.is-folder', (e) => e.dataset.step), weighId = await page.$eval('.chart-block.is-weigh', (e) => e.dataset.step);
  const dot = await mid(`${block(folderId)} [data-port=then]`), goal = await mid(block(weighId));
  await page.mouse.move(dot.x, dot.y); await page.mouse.down(); await page.mouse.move(goal.x - 40, goal.y - 60, { steps: 4 }); await page.mouse.move(goal.x, goal.y, { steps: 4 }); await page.mouse.up();
  step('점을 끌어 다른 블록에 잇는다', !!(await page.$(`.chart-edge[data-edge="${folderId}.then"] .flow-label`)));
  const back = await mid(`${block(weighId)} [data-port=unsure]`), up = await mid(block(askId));
  await page.mouse.move(back.x, back.y); await page.mouse.down(); await page.mouse.move(up.x, up.y, { steps: 6 }); await page.mouse.up();
  step('되돌아가는 화살표는 잇지 않는다', !(await page.$(`.chart-edge[data-edge="${weighId}.unsure"] .flow-edge-hit`)) && /한 방향으로만/.test((await texts(page, '.toast')).join()));
  await counted();
  await sleep(700);
  await counted();
  const arrows = await texts(page, '.chart-edge .flow-label');
  step('화살표마다 몇 할이 지나갔는지', arrows.some((x) => /^맞으면 15%$/.test(x)) && arrows.some((x) => /^아니면 85%$/.test(x)) && arrows.some((x) => /^다음 후보 15%$/.test(x)), arrows.join(' | '));
  step('사진이 든 폴더의 하위 폴더로 나누는 것은 틀린 것으로 세지 않는다', Math.abs((await said())[0] - first[0]) < 3 && (await kept()).blocks.length === 1, `${first} → ${await texts(page, '.trial-said')}`);

  // ── one photo followed ──
  await page.keyboard.press('Escape');
  const shot = (await api('GET', '/suggest')).groups.flatMap((g) => g.photos).find((p) => p.name.startsWith('Screenshot'));
  const inStrip = `.strip .shot:has(.shot-open[title^="${shot.name}"])`;
  await page.hover(inStrip);
  await page.click(`${inStrip} .shot-pick`);
  step('사진 한 장이 간 길이 켜진다', (await page.$$eval('.chart-block.lit', (e) => e.map((x) => x.dataset.step).sort().join())) === [askId, folderId, weighId].sort().join() && !!(await page.$(`.chart-edge.taken[data-edge="${askId}.yes"]`)) && !(await page.$(`.chart-edge.taken[data-edge="${askId}.no"]`)) && /→ 화면\/2024 새 폴더/.test((await texts(page, '.strip-said'))[0].replace(/\s+/g, ' ')), (await texts(page, '.strip-said'))[0]);

  // ── what weighs: a rule more, and where the weak ones go ──
  await press(weighId);
  await page.click('.blocks-panel button:has-text("규칙 추가")');
  await page.click('.menu .menu-item:has-text("이름의 날짜")');
  await page.click('.rule[data-rule="2"] .segs button:has-text("꼭 맞아야")');
  step('견주는 규칙은 블록 안에 줄로 선다', /모습보통찍은 때보통이름의 날짜: 적힌 날짜 안꼭 맞아야/.test((await texts(page, block(weighId)))[0]), (await texts(page, block(weighId)))[0]);
  await page.selectOption('.blocks-panel .exits label:has-text("약하면") select', '+folder');
  await page.waitForFunction(() => document.querySelectorAll('.chart-block.is-folder').length === 2);
  await page.click(into);
  await page.click(chip('yyyy'));
  await press(weighId);
  await page.selectOption('.blocks-panel select[aria-label="약하다는 것은"]', '0.5');
  step('약하면 갈 곳을 고르면 블록이 그 아래에 서고, 화살표가 얼마 아래인지 말한다', (await texts(page, `.chart-edge[data-edge="${weighId}.unsure"] .flow-label`))[0].startsWith('약하면 (<50%)'), (await texts(page, `.chart-edge[data-edge="${weighId}.unsure"] .flow-label`))[0]);

  await counted();
  await sleep(700);
  await counted();
  step('저장하지 않은 채로, 저장한 것보다 얼마나 달라졌는지', (await texts(page, '.trial-said')).some((x) => /[−+]\d/.test(x)) && (await kept()).blocks.length === 1, (await texts(page, '.trial-said')).join(' | '));

  // ── taken out, taken back, kept ──
  await press(folderId);
  await page.click('.blocks-panel button:has-text("블록 빼기")');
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
  step('정리가 이대로 제안한다', (await page.$$eval('.sort-group', (all) => all.map((x) => x.dataset.folder))).includes('화면/2024'), (await page.$$eval('.sort-group', (all) => all.map((x) => x.dataset.folder))).join(' · '));
  await page.click('.sort-group[data-folder="화면/2024"] .shot button.more');
  step('까닭: 그 폴더로 보낸 조건', /정규식 \^Screenshot/.test((await texts(page, '.menu'))[0]) || /새 폴더/.test((await texts(page, '.menu'))[0]), (await texts(page, '.menu'))[0].slice(0, 120));
  await page.click('.menu .menu-item:has-text("어떻게 여기로 왔나")');
  await page.waitForSelector('.chart-block.lit');
  step('정리에서 바로, 그 사진이 간 길로', /photo=\d+/.test(page.url()) && (await page.$$('.strip .shot.picked')).length === 1);

  // ── variables: made, given a form, asked about ──
  await press(folderId);
  const wider = async () => (await texts(page, '.found'))[0], what = '.blocks-panel .condition select[aria-label="무엇을"]', how = '.blocks-panel .condition select[aria-label="어떻게"]';
  await add(`${askId}.yes`, '변수 만들기');
  const makeId = await page.$eval('.chart-block.is-make', (e) => e.dataset.step), fill = (name) => `.blocks-panel .fill[data-param="${name}"] input`;
  step('변수 만들기: 아직 덜 채웠다고 블록에 적힌다', /변수의 이름을 적으세요/.test((await texts(page, block(makeId)))[0]) && !!(await page.$(`${block(makeId)}.incomplete`)));
  await page.fill(fill('name'), '묶음'); await page.press(fill('name'), 'Tab');
  await page.selectOption('.blocks-panel select[aria-label="만드는 법"]', 'sum');
  await page.click(fill('sum'));
  await page.keyboard.type('(');
  await page.click(chip('해'));
  await page.keyboard.type(' - 2020) * 10');
  await page.waitForSelector('.found-some .caught');
  step('셈한 값이 사진마다 어떤지 보인다', /^11장 에 값이 생깁니다/.test(await wider()) && (await texts(page, '.found-some .caught'))[0] === '묶음 40' && /묶음 = \(〈해〉 - 2020\) \* 10/.test((await texts(page, block(makeId)))[0]), `${(await texts(page, '.found-some .caught'))[0]} | ${(await texts(page, block(makeId)))[0]}`);
  await press(folderId);
  await page.click(into);
  await page.keyboard.press('End');
  await page.keyboard.type('/');
  step('위에서 만든 변수도 넣을 것에 있고, 값이 옆에 보인다', /^묶음40$/.test((await texts(page, chip('묶음')))[0] ?? '') || (await sleep(700), await page.click(into), /^묶음40$/.test((await texts(page, chip('묶음')))[0])), (await texts(page, '.words-known .chip')).slice(0, 4).join(' '));
  await page.click(chip('묶음'));
  await page.click('.words-forms .chip:has-text("세 자리로")');
  step('넣은 자리에서 꼴을 고른다', (await page.inputValue(into)) === '화면/{해}/{묶음:3}' && /화면\/〈해〉\/〈묶음〉/.test((await texts(page, block(folderId)))[0]), await page.inputValue(into));
  await page.waitForFunction(() => document.querySelector('.found-some .caught')?.textContent === '→ 화면/2024/040');
  await page.keyboard.press('ArrowDown');
  const first_ = await page.evaluate(() => document.activeElement.dataset.variable);
  await page.keyboard.press('ArrowRight');
  const second_ = await page.evaluate(() => document.activeElement.dataset.variable);
  await page.keyboard.press('ArrowLeft'); await page.keyboard.press('ArrowLeft');
  step('자판으로: 아래 화살표로 들어가고 화살표로 옮긴다', first_ === '묶음' && !!second_ && second_ !== first_, `${first_} ${second_}`);
  await page.click(into);
  await page.keyboard.press('Escape');
  step('Esc 는 변수 막대만 닫고 블록은 그대로 둔다', await page.$eval('.words-bar', (e) => e.hidden) && !!(await page.$(`${block(folderId)}.selected`)));
  await press(makeId);
  await page.fill(fill('name'), '번째'); await page.press(fill('name'), 'Tab');
  await press(folderId);
  step('변수의 이름을 바꾸면 쓰던 자리도 따라 바뀐다', (await page.inputValue(into)) === '화면/{해}/{번째:3}', await page.inputValue(into));
  await add(`${makeId}.then`, '조건으로 나누기');
  await page.selectOption(what, '=번째');
  step('조건은 변수를 물을 수 있다: 같음부터 크기, 있고 없음까지', (await page.$$eval(`${how} option`, (e) => e.map((x) => x.value))).join() === 'same,not,has,hasnt,starts,ends,re,more,least,most,less,some,none');
  await page.selectOption(how, 'more');
  await page.click('.blocks-panel .condition .words input');
  await page.click('.condition .words-bar .chip[data-variable="해"]');
  await page.waitForFunction(() => /^0장 이 맞습니다 \(여기 오는 11장 가운데\)/.test(document.querySelector('.found')?.textContent ?? ''));
  step('변수끼리 견준다: 40 은 2024 보다 크지 않다', /번째: 〈해〉 보다 큼/.test((await texts(page, '.chart-block.selected'))[0]), await wider());
  await page.selectOption(how, 'less');
  await page.waitForFunction(() => /^11장 이 맞습니다/.test(document.querySelector('.found')?.textContent ?? ''));
  await page.click('.blocks-panel button:has-text("조건 추가")');
  await page.selectOption(`${what} >> nth=1`, 'name');
  await page.click('.blocks-panel .condition:nth-of-type(3) .words input');
  await page.click('.condition:nth-of-type(3) .words-bar .chip[data-variable="해"]');
  await page.waitForFunction(() => /^11장 이 맞습니다/.test(document.querySelector('.found')?.textContent ?? ''));
  step('들어 있음에도 변수가 든다', /파일 이름: 〈해〉 이\(가\)/.test((await texts(page, '.chart-block.selected'))[0]), (await texts(page, '.chart-block.selected'))[0]);
  await page.fill('.blocks-panel .condition:nth-of-type(3) .words input', '{없는것}');
  await page.waitForSelector('.found .bad');
  step('없는 변수는 칸에서 붉고, 까닭을 말한다', !!(await page.$('.condition:nth-of-type(3) .words-behind mark.none')) && /\{없는것\} \(이\)라는 변수는 없습니다/.test(await wider()), await wider());
  await page.fill('.blocks-panel .condition:nth-of-type(3) .words input', 'Screenshot');
  await page.waitForSelector('.found-some');
  await press(weighId);
  await page.click('.blocks-panel button:has-text("규칙 추가")');
  await page.click('.menu .menu-item:has-text("이름이 맞는 폴더")');
  step('이름이 맞는 폴더: 사진의 이름으로 시작한다', (await page.inputValue('.rule[data-kind=named] .words input')) === '{name}' && /이름: 〈파일 이름〉/.test((await texts(page, block(weighId)))[0]), (await texts(page, block(weighId)))[0]);
  await page.click('.policy-bar button:has-text("저장")');
  await page.waitForFunction(() => !document.querySelector('.policy-bar button')?.textContent.startsWith('저장'));
  const more = await kept(), m = more.blocks.find((b) => b.id === makeId), c = more.blocks.find((b) => b.id === m.then);
  step('저장한 것에 다 있다', m.name === '번째' && m.sum === '({해} - 2020) * 10' && c.if.of[0].what === '번째' && c.if.of[0].value === '{해}' && c.yes === '' && c.no === folderId, JSON.stringify(c));
  await press(c.id);
  await page.keyboard.press('Delete');
  await page.click('.policy-bar button:has-text("저장")');
  await page.waitForFunction(() => !document.querySelector('.policy-bar button')?.textContent.startsWith('저장'));

  // ── laid out by hand ──
  const look = async (p) => judged(await seen(p, { blocks: await p.$$eval('.chart-block', (all) => all.map((e) => ({ id: e.dataset.step }))) }));
  await sleep(900); await counted();
  const from = await mid(`${block(weighId)} .chart-shape`), over = await mid(`${block(folderId)} .chart-shape`), counts = [];
  page.on('request', (q) => { if (/\/try$/.test(q.url())) counts.push(q.url()); });
  await page.mouse.move(from.x, from.y); await page.mouse.down(); await page.mouse.move(from.x + 30, from.y + 10, { steps: 3 }); await page.mouse.move(over.x, over.y, { steps: 6 }); await page.mouse.up();
  await sleep(700);
  step('블록을 끌어 자리를 바꾼다: 다시 세지 않고, 저장할 것이 된다', Math.abs((await mid(`${block(weighId)} .chart-shape`)).y - (await mid(`${block(folderId)} .chart-shape`)).y) > 20 && !counts.length && !!(await page.$('.policy-bar button:has-text("자동 정렬")')) && clear(await look(page)), `${counts.length} ${JSON.stringify(await look(page))}`);
  await page.click('.policy-bar button:has-text("저장")');
  await page.waitForFunction(() => !document.querySelector('.policy-bar button')?.textContent.startsWith('저장'));
  const stood = (await kept()).blocks.map((b) => `${b.id} ${b.at}`).join(' · ');
  await page.reload({ waitUntil: 'networkidle' });
  await page.waitForSelector('.trial-line b');
  step('놓은 자리는 저장되고, 다시 열어도 그대로다', !/undefined/.test(stood) && !!(await page.$('.policy-bar button:has-text("자동 정렬")')), stood);
  await page.click('.policy-bar button:has-text("자동 정렬")');
  await page.click('.policy-bar button:has-text("저장")');
  await page.waitForFunction(() => !document.querySelector('.policy-bar button')?.textContent.startsWith('저장'));
  step('자동 정렬로 되돌려 저장하면 자리는 남지 않는다', (await kept()).blocks.every((b) => !('at' in b)) && clear(await look(page)));

  // ── made from the folders ──
  await page.click('main button:has-text("내 폴더에 맞춰 짜기")');
  await page.waitForSelector('.policy-bar button:has-text("저장")');
  await sleep(700);
  await counted();
  const fitted = await said();
  step('내 폴더에 맞춰 짜면 처음보다 잘 맞는다: 그날 첫 사진까지. 저장은 따로', fitted[0] > 85 && fitted[0] + fitted[1] > first[0] + first[1] + 20 && (await kept()).start === askId, `${first} → ${fitted} ${JSON.stringify((await texts(page, '.chart-block')))}`);
  step('짜 준 순서도도 화살표가 겹치지 않는다', clear(await look(page)), JSON.stringify(await look(page)));
  await page.screenshot({ path: 'out/chart-fitted.png' });
  await page.click('.policy-bar button:has-text("되돌리기")');
  await page.waitForFunction(() => !document.querySelector('.policy-bar button')?.textContent.startsWith('저장'));

  // ── by the keys ──
  await page.focus(block(weighId));
  await page.keyboard.press('Enter');
  step('키로도 고른다', !!(await page.$(`${block(weighId)}.selected`)) && /견주어 고르기/.test((await texts(page, '.blocks-panel h3'))[0]));
  await page.focus(`.chart-add[data-act="${weighId}.unsure"]`);
  await page.keyboard.press('Enter');
  step('+ 도 키로 연다', (await page.$$('.menu .menu-item')).length === 4);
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
  await small.screenshot({ path: 'out/chart-phone.png' });
  await small.$eval(block(askId), (e) => e.scrollIntoView({ block: 'center' }));
  await small.tap(block(askId));
  await small.waitForSelector('.found-some');
  const left = await small.$$eval('#main *', (els) => [...new Set(els.flatMap((e) => [...e.childNodes].filter((x) => x.nodeType === 3 && /[가-힣]/.test(x.data)).map((x) => x.data.trim())))]);
  step('폰에서도 다 보이고 눌러 고치며, 영어로 읽힌다', inside && left.every((x) => /우리 사진|제주|벚꽃|지리산|야경|음식|화면|해|가-힣/.test(x)), left.slice(0, 6).join(' | '));
  const cdp = await phone.newCDPSession(small), finger = async (sel, by) => {  // drawn up or down by a finger, a little aside
    const r = await small.$eval(`${sel} .chart-shape`, (e) => { const b = e.getBoundingClientRect(); return { x: b.x + b.width / 2, y: b.y + b.height / 2 }; });
    for (let i = 0; i <= 6; i++) await cdp.send('Input.dispatchTouchEvent', { type: i ? 'touchMove' : 'touchStart', touchPoints: [{ x: r.x + i * 3, y: r.y + i * by }] });
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
    await sleep(100);
  };
  await small.$eval('.flow-canvas', (e) => e.scrollIntoView({ block: 'center' }));
  const lies = () => small.$eval('.flow-canvas > g', (e) => e.getAttribute('transform')), lay = await lies(), hand = '.policy-bar button:has-text("Arrange")';
  await finger(block(weighId), 12);
  const panned = (await lies()) !== lay && !(await small.$(hand));
  await small.$eval('.flow-canvas', (e) => e.scrollIntoView({ block: 'center' }));
  await small.tap(block(weighId));
  await small.waitForSelector(`${block(weighId)}.selected`);
  await small.$eval('.flow-canvas', (e) => e.scrollIntoView({ block: 'center' }));
  await finger(block(weighId), -20);
  const put = await small.waitForSelector(hand, { timeout: 5000 }).then(() => true, () => false);  // the bar says so once the page has come to it
  step('손가락으로는 고르지 않은 블록 위에서도 화면이 움직이고, 고른 블록은 옮겨진다', panned && put && clear(await look(small)), `${panned} ${put} ${JSON.stringify(await look(small))}`);
  await phone.close();
});
