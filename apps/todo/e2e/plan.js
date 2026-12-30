// What was planned against what came of it (src/lib/plan.ts, src/lib/spans.ts, docs/todo.md) in Chromium against the mock site:
// a bar as long as its days, what went past the due day apart, the first plan and not the one it was put off to, nothing drawn that
// is not known; the particulars under the pointer, with the focus and at a tap; when one was begun, said beside it.
const { run } = require('../../../web/e2e/kit');

const pad = (n) => String(n).padStart(2, '0');
const date = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return d; };
const day = (n) => { const d = date(n); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
const noon = (n) => { const d = date(n); d.setHours(n ? 12 : 0, 1, 0, 0); return d; };
const utc = (n) => noon(n).toISOString().replace(/\.\d{3}Z$/, 'Z');
const secs = (n) => noon(n).getTime() / 1000;
const said = (n) => date(n).toLocaleDateString('ko-KR', { month: 'short', day: 'numeric' });

run('plan', async ({ browser, page, step, sleep, mock, open, texts, shot, on, watch }) => {
  const cal = mock.of('calendar');
  mock.put('site', 'prefs', { apps: ['calendar', 'todo'] });
  const add = (text, x) => cal.addTask({ text, created: secs(-15), ...x });
  const done = (n) => ({ done: true, done_at: secs(n), updated: secs(n) });
  const id = (text) => cal.tasks().find((x) => x.text === text).id;
  const row = (text) => `.span-row[data-span="${id(text)}"]`;
  const bars = (text) => page.$$eval(`${row(text)} .span-track > .span`, (els) => els.map((e) => { const r = e.getBoundingClientRect(); return { as: e.dataset.as, l: r.left, r: r.right, w: r.width, y: r.top, dot: e.classList.contains('moment') }; }));
  const word = (text) => page.textContent(`${row(text)} .span-said`);
  const card = () => page.$eval('.todo-body', (b) => [...b.querySelectorAll('.span-card')].filter((c) => !c.hidden).map((c) => c.innerText.replace(/\s+/g, ' ')).join());
  const close = (a, b) => Math.abs(a - b) < 1.5;

  await open('/todo?v=all&as=plan', '.todo-body');
  step('아무것도 없으면 무엇이 서는 자리인지 말한다', (await page.textContent('.todo-body')).includes('막대로 섭니다'));

  add('초록 보내기', { day: day(-10), due: day(-6), began: utc(-9), ...done(-7) });
  add('그림 다시 그리기', { day: day(-12), due: day(-8), began: utc(-11), ...done(-5) });
  add('전기요금', { due: day(-2), ...done(-2) });
  add('발표 자료', { day: day(-5), due: day(3), began: utc(-4), state: 'doing', moved: [{ field: 'day', was: day(-9), at: secs(-7), by: 'tester' }, { field: 'due', was: day(-6), at: secs(-7), by: 'tester' }, { field: 'due', was: day(-1), at: secs(-2), by: 'tester' }] });
  add('실험 기록 정리', { day: day(-9), due: day(-2), began: utc(-7), state: 'doing', star: true });
  add('보험 서류', { due: day(-3) });
  add('여행 예약', { day: day(2), due: day(9) });
  add('논문 읽기', { due: day(1), est: 240 });
  add('언젠가 할 것', {});
  add('예전부터 하던 것', { day: day(-8), due: day(-4), state: 'doing', began: '' });
  const e = cal.addEvent({ summary: '논문 읽기', start: utc(-6), end: new Date(noon(-6).getTime() + 90 * 60000).toISOString().replace(/\.\d{3}Z$/, 'Z') });
  cal.tie(`event:${e.id}`, `task:${id('논문 읽기')}`);
  await open('/todo?v=all&as=plan', '.span-row');
  await shot('all');

  // ── the bars
  const [p, r, o] = await bars('그림 다시 그리기');
  step('막대는 날수만큼 길다: 계획 닷새, 기한까지 나흘, 넘긴 사흘', p.as === 'plan' && r.as === 'real' && o.as === 'over' && Math.abs(r.w / p.w - .8) < .04 && Math.abs(o.w / p.w - .6) < .04, JSON.stringify([p, r, o]));
  step('넘긴 것은 기한에서 시작하고, 실제는 계획 아래에 있다', close(o.l, p.r) && close(r.r, p.r) && r.y > p.y && r.y === o.y);
  step('말은 처음 계획과의 차이다', (await word('그림 다시 그리기')) === '3일 늦게' && (await word('초록 보내기')) === '1일 일찍' && (await word('전기요금')) === '계획대로' && (await word('보험 서류')) === '3일 지남' && (await word('여행 예약')) === '9일 남음',
    JSON.stringify(await texts('.span-said')));
  const m = await bars('발표 자료');
  step('미룬 것은 처음 계획에 이어 따로 선다: 미뤘다고 지킨 것이 되지 않는다', m.map((b) => b.as).join() === 'plan,moved,real' && close(m[0].r, m[1].l) && Math.abs(m[1].w / m[0].w - 9 / 4) < .08, JSON.stringify(m));
  const dot = await bars('전기요금');
  step('시작한 때를 모르면 끝낸 날의 점만 있다', dot.length === 2 && dot[1].dot, JSON.stringify(dot));
  step('시작하지 않고 기한을 넘긴 것은 속이 빈 막대다', (await bars('보험 서류')).map((b) => b.as).join() === 'plan,late');
  const slot = await bars('논문 읽기');
  step('캘린더에 잡아 쓴 시간이 있으면 그날 시작한 것이다', slot.map((b) => b.as).join() === 'plan,real', JSON.stringify(slot));
  await page.hover(`${row('예전부터 하던 것')} .span-track`); await sleep(60);
  step('하는 중인데 시작한 날이 없으면 시작하지 않았다고 하지 않는다', (await bars('예전부터 하던 것')).map((b) => b.as + (b.dot ? '.' : '')).join() === 'plan,over,real.' && (await card()).includes('실제 하는 중 · 시작한 날은 적히지 않음'), await card());
  await page.hover('.todo-nav'); await sleep(200);
  step('날짜가 없는 것은 그리지 않고 몇 개인지 말한다', !(await page.$(row('언젠가 할 것'))) && (await page.textContent('.todo-body .items-group')).includes('6 · 날짜 없는 1개 빼고'), await page.textContent('.todo-body .items-group'));
  step('제목은 답이다: 끝낸 것이 얼마나 늦었는지', (await page.textContent('.todo-said')) === '끝낸 3개 가운데 1개가 계획보다 늦었고, 보통 3일입니다. 지금 3개가 기한을 넘겼습니다.', await page.textContent('.todo-said'));
  step('색마다 이름이 있다', (await texts('.span-keys li')).join() === '계획,옮긴 만큼,실제,기한을 넘김,시작하지 않고 넘김', (await texts('.span-keys li')).join());
  const words = await page.$$eval('.spans', (els) => els.map((s) => { const at = [...s.querySelectorAll('.span-words > span')].map((e) => e.getBoundingClientRect()).sort((a, b) => a.left - b.left); return at.every((r, i) => !i || r.left >= at[i - 1].right); }));
  step('날짜의 이름표는 서로 겹치지 않는다', words.length === 2 && words.every(Boolean), JSON.stringify(words));

  cal.tasks().find((x) => x.text === '실험 기록 정리').day = day(1);
  await page.click('.todo-look button:text-is("목록")'); await open('/todo?v=all&as=plan', '.span-row');
  step('할 날이 기한보다 뒤로 밀린 것은 적은 날부터이고, 시작이 이르다고 하지 않는다', !/시작 \d+일/.test(await page.getAttribute(`${row('실험 기록 정리')} .span-track`, 'aria-label')) && (await page.getAttribute(`${row('실험 기록 정리')} .span-track`, 'aria-label')).includes('적은 날부터'), await page.getAttribute(`${row('실험 기록 정리')} .span-track`, 'aria-label'));

  // ── the particulars
  await page.hover(`${row('그림 다시 그리기')} .span-track`); await sleep(60);
  let c = await card();
  step('올리면 자세한 것이 뜬다: 계획과 실제의 날, 차이', c.includes('그림 다시 그리기') && c.includes(`${said(-12)} – ${said(-8)} · 5일`) && c.includes(`${said(-11)} – ${said(-5)} · 7일`) && c.includes('시작 1일 늦게 · 끝 3일 늦게'), c);
  await shot('card');
  await page.hover(`${row('발표 자료')} .span-track`); await sleep(60);
  c = await card();
  step('다른 줄로 가면 그 줄의 것이 되고, 두 날을 함께 옮긴 것은 한 번이며 지금의 기한이 있다', !c.includes('그림') && c.includes(`2번 · 지금은 ${said(3)}까지`), c);
  const at = await page.$eval('.span-card:not([hidden])', (b) => { const q = b.getBoundingClientRect(); return [q.left >= 0, q.right <= innerWidth, q.bottom <= innerHeight, q.top >= 0].every(Boolean); });
  step('화면 밖으로 나가지 않는다', at);
  await page.keyboard.press('Escape');
  step('Esc 로 사라진다', (await card()) === '');
  await page.hover(`${row('논문 읽기')} .span-track`); await sleep(60);
  step('잡은 시간이 예상과 나란하다', (await card()).includes('1시간 30분 / 예상 4시간'), await card());
  await page.hover('.todo-nav'); await sleep(250);
  step('벗어나면 사라진다', (await card()) === '');
  await page.focus('.todo-look button'); await page.keyboard.press('Tab');
  for (let i = 0; i < 6 && !(await card()); i++) await page.keyboard.press('Tab');
  step('글쇠로 가도 뜬다', (await card()) !== '', await card());
  step('읽어 주는 말에도 그대로 있다', (await page.getAttribute(`${row('보험 서류')} .span-track`, 'aria-label')).includes('실제 아직 시작하지 않음, 기한 3일 넘김'), await page.getAttribute(`${row('보험 서류')} .span-track`, 'aria-label'));

  // ── opened, and what is said there
  await page.click(`${row('보험 서류')} .span-track`); await page.waitForSelector('.todo-side textarea');
  step('막대를 누르면 옆에 열린다. 시작하지 않은 것에는 시작한 날이 없다', new URL(page.url()).searchParams.get('t') === id('보험 서류') && !(await page.$('.todo-side [name=began]')));
  await page.selectOption('.todo-side select[name=state]', 'doing'); await page.waitForSelector('.todo-side [name=began]');
  step('하는 중으로 바꾸면 오늘 시작한 것이 된다', (await page.inputValue('.todo-side [name=began]')) === day(0) && (await bars('보험 서류')).some((b) => b.as === 'over'));
  await page.fill('.todo-side [name=began]', day(-5)); await sleep(400);
  step('시작한 날을 고치면 막대가 따라온다', (await bars('보험 서류')).map((b) => b.as).join() === 'plan,real,over' && cal.tasks().find((x) => x.text === '보험 서류').began.slice(0, 10) === new Date(`${day(-5)}T09:00`).toISOString().slice(0, 10), JSON.stringify(await bars('보험 서류')));
  await page.fill('.todo-side [name=due]', day(4)); await sleep(400);
  step('기한을 옮기면 처음 기한이 옆에 남는다', (await texts('.todo-moved')).join().includes('1번 옮김') && (await bars('보험 서류')).map((b) => b.as).join() === 'plan,moved,real', (await texts('.todo-moved')).join());
  await shot('side');
  await page.keyboard.press('Escape');

  // ── the views, and the look that is kept
  await page.click('.todo-nav [data-view=done]'); await sleep(150);
  step('끝난 것에서는 끝난 것만, 판 없이', (await texts('.span-row .text')).join() === '전기요금,그림 다시 그리기,초록 보내기' && (await texts('.todo-look .segs button')).join() === '목록,계획과 실제', JSON.stringify([await texts('.span-row .text'), await texts('.todo-look .segs button')]));
  const line = await page.$$eval('.todo-look > *', (els) => els.map((e) => { const r = e.getBoundingClientRect(); return Math.round(r.top + r.height / 2); }));
  step('치우기와 모양은 한 줄에 선다', line.length === 2 && Math.abs(line[0] - line[1]) < 2, JSON.stringify(line));
  add('한참 뒤의 것', { day: day(100), due: day(120) });
  await page.click('.todo-nav [data-view=all]');
  await open('/todo?v=all&as=plan', '.span-row');
  step('보이는 날들 밖의 것은 그쪽을 가리킨다', (await page.getAttribute(`${row('한참 뒤의 것')} .span-track`, 'data-more')) === 'hi' && (await bars('한참 뒤의 것')).length === 0 && !(await page.getAttribute(`${row('그림 다시 그리기')} .span-track`, 'data-more')));
  await page.click('.todo-look button:text-is("목록")'); await page.click('.todo-look button:text-is("계획과 실제")');
  await open('/todo?v=all', '.span-row');
  step('고른 모양은 이 브라우저에 남는다', true);
  await page.keyboard.press('b'); await sleep(150);
  step('b 로 모양이 바뀐다', !!(await page.$('.todo-row')) && !(await page.$('.span-row')) && !page.url().includes('as='));

  // ── in the dark, and in English
  const dark = await browser.newContext({ viewport: { width: 1100, height: 800 }, locale: 'en-US', colorScheme: 'dark' });
  await mock.install(dark);
  const night = await dark.newPage(); watch(night);
  await on(night).open('/todo?v=all&as=plan', '.span-row');
  await night.hover(`${row('그림 다시 그리기')} .span-track`); await sleep(80);
  await night.screenshot({ path: require('path').join(__dirname, '../../../web/e2e/out/plan-dark.png') });
  const en = (await night.textContent('.todo-main')) ?? '';
  step('영어로 읽는 사람에게는 영어로', en.includes('3 days late') && en.includes('Planned') && !/계획|실제|늦게|오늘/.test(en), en.slice(0, 300));

  // ── where the system says every colour
  const plain = await browser.newContext({ viewport: { width: 1100, height: 800 }, locale: 'ko-KR', forcedColors: 'active' });
  await mock.install(plain);
  const forced = await plain.newPage(); watch(forced);
  await on(forced).open('/todo?v=all&as=plan', '.span-row');
  const seen = await forced.$$eval('.span-track > .span', (els) => { const page = getComputedStyle(document.body).backgroundColor; return els.map((e) => { const s = getComputedStyle(e); return parseFloat(s.borderTopWidth) > 0 || s.backgroundImage !== 'none' || s.backgroundColor !== page; }); });
  step('고대비에서도 막대가 보인다', seen.length > 10 && seen.every(Boolean), JSON.stringify(seen));

  // ── a phone
  const ctx = await browser.newContext({ viewport: { width: 360, height: 740 }, locale: 'ko-KR', hasTouch: true, isMobile: true });
  await mock.install(ctx);
  const phone = await ctx.newPage(); watch(phone);
  const small = on(phone);
  await small.open('/todo?v=all&as=plan', '.span-row');
  await small.shot('phone');
  const wide = await phone.$eval('.span-track', (t) => [t.getBoundingClientRect().width, document.documentElement.scrollWidth - document.documentElement.clientWidth]);
  step('폰: 막대가 온 폭을 쓰고 가로로 넘치지 않는다', wide[0] > 270 && wide[1] <= 0, JSON.stringify(wide));
  await phone.tap(`${row('그림 다시 그리기')} .span-track`); await sleep(100);
  step('폰: 두드리면 뜨고, 다시 두드리면 사라진다', (await phone.$$eval('.span-card', (els) => els.filter((x) => !x.hidden).map((x) => x.innerText).join())).includes('3일 늦게') && !(await phone.$('.todo-side textarea')));
  await phone.screenshot({ path: require('path').join(__dirname, '../../../web/e2e/out/plan-phone-card.png') });  // as it is seen: a picture of the whole page scrolls
  await phone.tap(`${row('그림 다시 그리기')} .span-track`); await sleep(100);
  step('폰: 사라졌다', (await phone.$$eval('.span-card', (els) => els.every((x) => x.hidden))));
}, { width: 1300, height: 900 });
