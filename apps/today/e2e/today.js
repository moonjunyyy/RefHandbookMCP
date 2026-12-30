// The page of today (src/, docs/today.md) in Chromium against the mock site (web/e2e/mock.js): what the apps that are on lend
// a day stands together and says what their own pages say; a day is a column away; a to-do let go on an hour takes it; what is
// left goes on in one press and comes back; the note of the day is made by the first line written; what a model asked is
// answered here; an app that is off, or fails, takes nobody else along; the cell of the main page says the same.
const { run } = require('../../../web/e2e/kit');

const pad = (n) => String(n).padStart(2, '0');
const day = (n, from = new Date()) => { const d = new Date(from); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
const utc = (key, h, m = 0) => new Date(`${key}T${pad(h)}:${pad(m)}`).toISOString().replace(/\.\d{3}Z$/, 'Z');
const card = (id, title, href, widgets = []) => ({ id, title, description: '', about: '', tags: [], code: '', icon: '☀️', href, optional: true, links: [{ label: title, href }], widgets });

run('today', async ({ page, step, sleep, mock, open, texts, shot, ctx, watch, on, provoke }) => {
  const cal = mock.of('calendar'), vault = mock.of('vault'), mcp = mock.of('refhandbook'), today = day(0);
  mock.addCard(card('today', '오늘', '/today', [{ id: 'day', title: '하루', description: '', href: '/apps/today/widgets.js', size: '2x2' }]));
  mock.addCard(card('refhandbook', 'MCP', '/handbook'));
  const apps = ['today', 'calendar', 'todo', 'vault', 'refhandbook'];
  mock.put('site', 'prefs', { apps });
  const pieces = () => page.$$eval('.day-piece', (els) => els.filter((e) => e.childElementCount).map((e) => e.dataset.piece).join());
  const heading = (piece) => page.textContent(`[data-piece="${piece}"] h2`);
  const one = (text) => cal.tasks().find((x) => x.text === text);
  const acts = mcp.approvals();
  Object.assign(acts, { acts: [], grants: [], rules: [], runs: [], asks: [] });

  // ── an empty day
  await open('/today', '[data-piece="todo.tasks"] h2');
  step('빈 날도 말이 있다: 잡힌 시간도 할 것도 없다', (await heading('calendar.hours')) === '오늘은 잡힌 시간이 없습니다' && (await heading('todo.tasks')) === '할 것이 없습니다' && (await heading('calendar.week')) === '이번 주는 비어 있습니다',
    [await heading('calendar.hours'), await heading('todo.tasks'), await heading('calendar.week')].join(' | '));
  step('기다리는 것이 없으면 그 자리는 없다', !(await pieces()).includes('refhandbook'), await pieces());
  await shot('empty');

  // ── a day with what the apps have for it
  await page.clock?.setFixedTime(new Date(`${today}T10:30`));
  cal.addEvent({ summary: '주간 회의', start: utc(today, 10), end: utc(today, 11), location: '3층' });
  cal.addEvent({ summary: '세미나', start: utc(today, 10, 30), end: utc(today, 12) });
  cal.addEvent({ summary: '병원', start: utc(today, 15), end: utc(today, 16) });
  cal.addEvent({ summary: '출장', start: today, end: day(1), allday: true });
  const weekday = (new Date().getDay() + 6) % 7, other = day(weekday === 6 ? -1 : 1);
  cal.addEvent({ summary: '워크숍', start: utc(other, 9), end: utc(other, 18) });
  cal.addTask({ text: '초록 마무리', day: today, est: 60 });
  cal.addTask({ text: '전기요금', due: day(-3) });
  cal.addTask({ text: '서버 점검', group: 'lab', by: 'bob', assignee: 'tester', due: today });
  cal.addTask({ text: '운동', day: today, rrule: 'FREQ=DAILY' });
  cal.addTask({ text: '다음 달 일', day: day(20) });
  acts.asks = [1, 2, 3, 4, 5].map((id) => ({ id, text: `물음 ${id}: 두 갈래 가운데 어느 쪽으로 할까요?`, asked: Date.now() / 1000 - id * 3600 }));
  acts.runs = [{ id: 'run:ask1', title: '주간 정리', goal: '지난주 노트를 정리한다', preset: null, requested: 1, by: 'model' }];
  await open('/today', '.hours');
  step('차례: 기다리는 것이 위에, 주, 잡힌 시간 곁에 할 것, 아래에 노트', (await pieces()) === 'refhandbook.waits,calendar.week,calendar.hours,todo.tasks,vault.note', await pieces());
  step('지금 하는 것이 제목이다', (await heading('calendar.hours')) === '지금 주간 회의', await heading('calendar.hours'));
  step('가장 바쁜 날을 말한다: 겹친 시간은 한 번만 센다', (await heading('calendar.week')).includes('9시간') && (await page.textContent(`.week-load [data-day="${today}"] .load-said`)) === '3시간', `${await heading('calendar.week')} / ${await page.textContent(`.week-load [data-day="${today}"] .load-said`)}`);
  const at = await page.$$eval('.hours .hour-ev', (els) => els.map((e) => { const r = e.getBoundingClientRect(); return { t: e.querySelector('b').textContent, x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width) }; }));
  step('겹치는 둘은 나란히, 겹치지 않는 것은 온 폭', at[0].x < at[1].x && at[0].x + at[0].w <= at[1].x && at[2].w > at[0].w * 1.8, JSON.stringify(at));
  step('할 것: 밀린 것과 오늘 것, 프로젝트에서 맡은 것까지. 나중 것은 없다', (await heading('todo.tasks')) === '할 것 4개' && !(await texts('[data-piece="todo.tasks"] .text')).includes('다음 달 일'), JSON.stringify(await texts('[data-piece="todo.tasks"] .text')));
  step('머리의 수는 조각들이 말한 것이다', JSON.stringify(await texts('.today-says .stat')) === JSON.stringify(['기다리는 것6', '일정4', '할 것4']) || (await texts('.today-says .stat')).map((s) => s.replace(/\s/g, '')).sort().join() === ['6기다리는것', '4일정', '4할것'].sort().join(), JSON.stringify(await texts('.today-says .stat')));
  await shot('full');

  const tall = await page.$eval('.hours', (e) => e.getBoundingClientRect().height);
  cal.addEvent({ summary: '이른 달리기', start: utc(today, 5), end: utc(today, 5, 20) });
  await open('/today', '.hours');
  const long = await page.$eval('.hours', (e) => [e.getBoundingClientRect().height, Number.parseFloat(getComputedStyle(document.documentElement).fontSize), Math.min(...[...e.querySelectorAll('.hour-ev')].map((x) => x.getBoundingClientRect().height))]);
  step('긴 날은 시간의 키를 낮춘다: 한없이 길어지지 않고, 짧은 일정도 한 줄은 읽힌다', tall > 0 && long[0] <= 30.5 * long[1] && long[2] >= 1.05 * long[1], JSON.stringify([tall, long]));
  cal.dropEvent('이른 달리기');
  await open('/today', '.hours');

  // ── how much a day holds
  await page.click('[data-piece="calendar.week"] .day-head button'); await page.waitForSelector('.menu[role=menu]');
  await page.click('.menu[role=menu] .menu-item:has(strong:text-is("8시간"))'); await sleep(200);
  step('하루에 둘 만큼을 정하면 넘는 날이 드러난다', (await page.$$eval('.week-load [data-over]', (els) => els.map((e) => e.dataset.day).join())) === other && mock.get('today', 'calendar.week.limit') === 8);

  // ── what a model asked
  step('물음은 하나가 서고 나머지는 접힌다: 하루가 밀려나지 않는다', (await page.$$('[data-piece="refhandbook.waits"] > .asked')).length === 1 && (await texts('.asked-more summary'))[0] === '물어본 것 4개 더');
  await page.click('.asked-more summary'); await page.fill('[data-ask="2"] textarea', '첫째로 하세요');
  await page.reload({ waitUntil: 'networkidle' }); await page.click('.asked-more summary'); await page.waitForSelector('[data-ask="2"]');
  step('쓰던 답은 다시 열어도 남는다', (await page.inputValue('[data-ask="2"] textarea')) === '첫째로 하세요');
  await page.click('[data-ask="2"] button:has-text("답하기")'); await sleep(250);
  step('답하면 그 물음으로 가고 자리에서 사라진다', JSON.stringify(acts.decided.at(-1)) === JSON.stringify(['asks', { ids: [2], answer: '첫째로 하세요' }]) && !(await page.$('[data-ask="2"]')), JSON.stringify(acts.decided.at(-1)));
  await page.click('[data-ask="1"] button:has-text("치우기")'); await sleep(250);
  step('답 없이 치울 수 있다', JSON.stringify(acts.decided.at(-1)) === JSON.stringify(['asks', { ids: [1], answer: '' }]) && (await heading('refhandbook.waits')) === '답을 기다리는 것 4개', await heading('refhandbook.waits'));
  await page.click('button:has-text("물어본 것 모두 치우기")'); await page.waitForSelector('dialog[open]');
  await page.click('dialog[open] button:has-text("모두 치우기")'); await sleep(300);
  step('남은 것을 한 번에 치운다. 다른 기다리는 것은 남는다', JSON.stringify(acts.decided.at(-1)[1].ids) === '[3,4,5]' && (await heading('refhandbook.waits')) === '답을 기다리는 것 1개' && !!(await page.$('.waits-more a[href="/approvals/runs/run%3Aask1"]')), await heading('refhandbook.waits'));

  acts.asks = [{ id: 8, text: '이름은 무엇으로 할까요?', asked: Date.now() / 1000 }, { id: 9, text: '둘째 물음', asked: Date.now() / 1000 }];
  await open('/approvals', '[data-ask="9"]');
  await page.fill('[data-ask="8"] textarea', '오늘'); await page.click('[data-ask="8"] button:has-text("답하기")'); await sleep(300);
  step('승인 화면에서도 답한다: 물은 것이 모두 펴져 있다', JSON.stringify(acts.decided.at(-1)) === JSON.stringify(['asks', { ids: [8], answer: '오늘' }]) && !(await page.$('[data-ask="8"]')) && !!(await page.$('[data-ask="9"]')) && (await texts('main h2')).includes('모델이 물어본 것 (1)'), JSON.stringify(await texts('main h2')));
  acts.asks = [];
  await open('/today', '.hours');

  // ── a to-do let go on an hour
  const drop = async (text, hour) => page.evaluate(([id, hour]) => {
    const line = document.querySelector('.hours'), row = document.querySelector(`[data-task="${id}"]`), data = new DataTransfer();
    row.dispatchEvent(new DragEvent('dragstart', { bubbles: true, dataTransfer: data }));
    const mark = [...line.querySelectorAll('.hour')].find((x) => x.textContent === hour).getBoundingClientRect(), y = mark.top + 3;
    line.dispatchEvent(new DragEvent('dragover', { bubbles: true, cancelable: true, dataTransfer: data, clientY: y }));
    line.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: data, clientY: y }));
  }, [one(text).id, hour]);
  await drop('초록 마무리', '13:00'); await sleep(500);
  const taken = cal.events().find((e) => e.summary === '초록 마무리');
  step('할 일을 시간에 놓으면 그 시간이 잡힌다', taken?.start === utc(today, 13) && taken?.end === utc(today, 14), JSON.stringify(taken && [taken.start, taken.end]));
  step('잡은 시간은 할 일의 것으로 서고, 주의 막대도 따라온다', (await texts('.hour-ev b')).some((x) => x.startsWith('☐') && x.includes('초록 마무리')) && !!(await page.$(`.week-load [data-day="${today}"] .load-work`)) && (await page.textContent(`.week-load [data-day="${today}"] .load-said`)) === '4시간', await page.textContent(`.week-load [data-day="${today}"] .load-said`));

  // ── finished, written, put off
  await page.check(`[data-task="${one('전기요금').id}"] input`); await sleep(300);
  step('끝내면 수가 줄고 그 자리에 끝난 것으로 남는다', (await heading('todo.tasks')) === '할 것 3개' && one('전기요금').done, await heading('todo.tasks'));
  await page.fill('[data-piece="todo.tasks"] input[name=task]', '우유'); await page.keyboard.press('Enter'); await sleep(300);
  step('여기 적은 것은 오늘 할 것이다. 기한은 지어내지 않는다', one('우유')?.day === today && !one('우유')?.due && (await heading('todo.tasks')) === '할 것 4개', JSON.stringify(one('우유')));
  const later = async (where, but = []) => {
    await page.click('button:has-text("남은 것 넘기기")'); await page.waitForSelector('dialog[open]');
    await page.click(`dialog[open] .segs button:text-is("${where}")`);
    for (const text of but) await page.click(`dialog[open] .many-one:has-text("${text}") .many-name`);
    await shot(`carry-${where}`);
    await page.click('dialog[open] button:text-is("넘기기")'); await sleep(350);
  };
  await later('내일', ['우유']);
  step('남은 것을 한 번에 내일로 넘긴다. 뺀 것은 남고 기한은 그대로다', ['초록 마무리', '서버 점검', '운동'].every((x) => one(x).day === day(1)) && one('우유').day === today && one('서버 점검').due === today, JSON.stringify(cal.tasks().map((x) => [x.text, x.day, x.due])));
  step('기한이 된 것은 넘겨도 여기 남는다고 말한다', (await page.textContent('.toast')).includes('1개는 기한이 되어') && !!(await page.$(`[data-piece="todo.tasks"] [data-task="${one('서버 점검').id}"]`)), await page.textContent('.toast'));
  await page.click('.toast button:text-is("되돌리기")'); await sleep(350);
  step('되돌리면 저마다 있던 날로 돌아온다', one('초록 마무리').day === today && one('서버 점검').day === '' && one('운동').day === today && (await heading('todo.tasks')) === '할 것 4개', JSON.stringify(cal.tasks().map((x) => [x.text, x.day])));
  await later('언젠가');
  step('언젠가로 넘기면 날짜가 없어진다. 반복하는 것은 날짜가 있어야 해서 남는다', one('우유').day === '' && one('운동').day === today, JSON.stringify(cal.tasks().map((x) => [x.text, x.day])));

  // ── the note of the day
  step('노트는 아직 없고 어디에 생길지 말한다', (await page.textContent('[data-piece="vault.note"] .day-head')).includes(`Daily/${today}.md`) && !vault.files().has(`Daily/${today}.md`));
  await page.fill('[data-piece="vault.note"] textarea', '회의에서 **두 가지**를 정함'); await page.keyboard.press('Enter'); await sleep(400);
  step('적으면 그날의 노트가 볼트의 시작글로 생긴다', vault.files().get(`Daily/${today}.md`)?.text === `# ${today}\n\n회의에서 **두 가지**를 정함\n`, JSON.stringify(vault.files().get(`Daily/${today}.md`)?.text));
  await page.fill('[data-piece="vault.note"] textarea', '둘째 줄'); await page.click('[data-piece="vault.note"] button:text-is("적기")'); await sleep(400);
  step('다음 줄은 끝에 붙고, 쓴 줄마다 한 줄로 보인다', !!(await page.$('[data-piece="vault.note"] .note-body br')) && !(await page.$('[data-piece="vault.note"] .note-body h1')) && vault.files().get(`Daily/${today}.md`)?.text.endsWith('정함\n둘째 줄\n') && (await page.textContent('[data-piece="vault.note"] .note-body')).includes('두 가지') && !!(await page.$('[data-piece="vault.note"] .note-body strong')));
  step('이름은 그 노트로 간다', !!(await page.$(`[data-piece="vault.note"] h2 a[href="/vault/v1/Daily/${today}.md"]`)));
  await shot('note');

  // ── another day
  await page.click(`.week-load [data-day="${other}"]`); await page.waitForSelector(`.week-load [data-day="${other}"][aria-current]`); await sleep(200);
  step('막대를 누르면 그날이다', new URL(page.url()).search === `?d=${other}` && (await heading('calendar.hours')) === '일정 1개 · 9시간' && !(await pieces()).includes('refhandbook'), `${page.url()} ${await heading('calendar.hours')} ${await pieces()}`);
  await page.keyboard.press('t'); await page.waitForSelector('.today-date'); await sleep(200);
  step('t 로 오늘에 돌아온다', new URL(page.url()).search === '');
  await page.keyboard.press('ArrowLeft'); await sleep(400);
  step('왼쪽 화살표는 전날이다', new URL(page.url()).search === `?d=${day(-1)}`, page.url());
  await page.fill('[data-piece="todo.tasks"] input[name=task]', 'a b'); await page.keyboard.press('ArrowLeft'); await sleep(200);
  step('글을 쓰는 동안의 화살표는 글의 것이다', new URL(page.url()).search === `?d=${day(-1)}`);

  // ── the cell of the main page says the same
  mock.put('site', 'prefs', { apps, home: [{ app: 'today', widget: 'day', at: { 4: [1, 1] } }] });
  await open('/today', '.hours');
  const said = { says: (await texts('.today-says .stat')).join(), hours: await heading('calendar.hours'), tasks: await heading('todo.tasks'), list: (await texts('[data-piece="todo.tasks"] .text')).join() };
  await open('/', '.widget .day-piece h2');
  const cell = { says: (await texts('.widget-top .stat')).join(), hours: await heading('calendar.hours'), tasks: await heading('todo.tasks'), list: (await texts('[data-piece="todo.tasks"] .text')).join() };
  step('홈의 칸은 쪽과 같은 말을 한다', JSON.stringify(said) === JSON.stringify(cell), `${JSON.stringify(said)} / ${JSON.stringify(cell)}`);
  step('칸에는 큰 것(주, 노트)이 없고, 날짜가 쪽으로 간다', !(await pieces()).match(/week|note/) && !!(await page.$(`.widget-top a[href="/today?d=${today}"]`)), await pieces());
  await shot('home');

  // ── in English: what each app brings late has its words
  const mine = /주간 회의|세미나|병원|출장|3층|워크숍|초록 마무리|전기요금|서버 점검|운동|우유|주간 정리|회의에서|두 가지를|정함|둘째 줄|하루|오늘/g;  // what the person wrote, and the mock's names of the apps
  const korean = (sel) => page.$eval(sel, (m, own) => (m.innerText.replace(new RegExp(own, 'g'), '').match(/[가-힣]+/g) ?? []).join(' '), mine.source);
  mock.put('site', 'prefs', { apps, lang: 'en' });
  await open('/today', '.hours');
  const left = await korean('main');
  mock.put('site', 'prefs', { apps, lang: 'en', home: [{ app: 'today', widget: 'day', at: { 4: [1, 1] } }] });
  await open('/', '.widget .day-piece h2');
  step('영어로 읽으면 쪽에도 칸에도 한국어가 남지 않는다', !left && !(await korean('.widget')), `${left} / ${await korean('.widget')}`);

  // ── an app that is off, and one that fails
  mock.put('site', 'prefs', { apps: ['today', 'calendar'] });
  await open('/today', '.hours');
  step('끈 앱의 것은 없다', (await pieces()) === 'calendar.week,calendar.hours', await pieces());
  mock.put('site', 'prefs', { apps });
  provoke(500);
  await page.route('**/calendar/api/v1/tasks?*', (r) => r.fulfill({ status: 500, contentType: 'application/json', body: '{"error":"안 됨"}' }));
  await open('/today', '.hours');
  step('하나가 안 되면 그 자리에 말하고 나머지는 선다', !!(await page.$('[data-piece="calendar.hours"] .hour-ev')) && !!(await page.$('[data-piece="vault.note"] h2')) && (await page.textContent('[data-piece="todo.tasks"]')).length > 0, (await page.textContent('[data-piece="todo.tasks"]')).slice(0, 120));
  await page.unroute('**/calendar/api/v1/tasks?*'); provoke(0);

  // ── on a phone
  const phone = await ctx.newPage(); watch(phone);
  await phone.setViewportSize({ width: 390, height: 844 });
  const p = on(phone);
  await p.open('/today', '.hours');
  const wide = await phone.evaluate(() => [document.documentElement.scrollWidth, innerWidth]);
  const x = await phone.$$eval('.today-both > div', (els) => els.map((e) => Math.round(e.getBoundingClientRect().left)));
  step('폰에서는 한 줄로 서고 옆으로 넘치지 않는다', wide[0] <= wide[1] && x[0] === x[1], JSON.stringify([wide, x]));
  await p.shot('phone');
});
