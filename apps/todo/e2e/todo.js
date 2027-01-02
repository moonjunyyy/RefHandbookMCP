// The to-dos (src/todo.ts, docs/todo.md) and what is linked to them, in Chromium against the mock site (run.sh
// sets the roots): written, looked at by day and by how they stand, opened beside the list, given steps, dragged to another
// view and onto the calendar, where the time taken shows on both sides; a note linked from one shows on the other; a place
// of the main page saved under the calendar's address shows the to-do app's widget.
// First line of the output: "todo: N steps, failed: M".
const { chromium } = require('playwright');
const mock = require('../../../web/e2e/mock');
const calendarMock = mock.of('calendar');

const BASE = mock.ORIGIN;
const lines = [], failed = [], errors = [];
const step = (name, ok, detail) => { lines.push(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' — ' + detail : ''}`); if (!ok) failed.push(name); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const pad = (n) => String(n).padStart(2, '0');
const day = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
const one = (text) => calendarMock.tasks().find((x) => x.text === text);
const texts = (page, sel) => page.$$eval(sel, (els) => els.map((e) => e.textContent.trim()));
const groups = (page) => page.$$eval('.todo-group', (els) => els.map((g) => [g.querySelector('.items-group').firstElementChild.firstChild.textContent.trim(), [...g.querySelectorAll('.todo-row .text')].map((t) => t.textContent)]));

(async () => {
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  const ctx = await browser.newContext({ viewport: { width: 1300, height: 900 }, locale: 'ko-KR' });
  await mock.install(ctx);
  mock.reset();
  mock.put('site', 'prefs', { apps: ['calendar', 'todo', 'vault', 'projects'] });
  const page = await ctx.newPage();
  page.on('pageerror', (e) => errors.push(String(e)));
  const open = async (url, sel) => { await page.goto(`${BASE}${url}`, { waitUntil: 'networkidle' }); await page.waitForSelector(sel); await sleep(150); };
  const write = async (text) => { const n = calendarMock.tasks().length; await page.fill('.todo-main input[name=task]', text); await page.keyboard.press('Enter'); for (let i = 0; i < 40 && calendarMock.tasks().length === n; i++) await sleep(50); await sleep(150); };
  const view = async (v) => { await page.click(`.todo-nav [data-view="${v}"]`); await sleep(120); };

  // ── writing, and where each stands
  await open('/todo', '.todo-main input[name=task]');
  step('빈 오늘은 할 것이 없다고 말한다', (await texts(page, '.todo-body')).join().includes('오늘 할 것이 없습니다'));
  await write('초록 마무리');
  step('오늘에 적으면 오늘 할 것이 되고, 기한은 지어내지 않는다', one('초록 마무리').day === day(0) && one('초록 마무리').due === '' && JSON.stringify(await groups(page)) === '[["오늘 할 것",["초록 마무리"]]]', JSON.stringify(await groups(page)));
  await view('some');
  await write('숙소 알아보기');
  step('언젠가에 적으면 날짜가 없다', one('숙소 알아보기').day === '' && (await groups(page))[0][0] === '날짜 없음');
  calendarMock.addTask({ text: '전기요금', due: day(-3) });
  calendarMock.addTask({ text: '책 반납', due: day(4) });
  calendarMock.addTask({ text: '남의 일', group: 'lab', by: 'bob', assignee: 'bob', due: day(1) });
  calendarMock.addTask({ text: '서버 점검', group: 'lab', by: 'bob', assignee: 'tester', due: day(2) });
  await open('/todo', '.todo-row');
  step('기한이 지난 것이 먼저 서고 며칠 늦었는지 말한다', (await groups(page))[0].join() === '기한이 지남,전기요금' && (await texts(page, '.todo-group.late .tag')).join() === '3일 지남', JSON.stringify(await groups(page)));
  step('보기마다 수가 서고, 남이 맡은 프로젝트의 것은 내 것에 들지 않는다', (await page.$$eval('.todo-nav button', (els) => els.map((b) => [b.dataset.view, b.querySelector('.badge')?.textContent ?? '']).join('|'))) === 'today,2|ahead,2|some,1|given,1|all,5|done,|@lab,2',
    await page.$$eval('.todo-nav button', (els) => els.map((b) => [b.dataset.view, b.querySelector('.badge')?.textContent ?? '']).join('|')));
  await view('@lab');
  step('프로젝트의 보기는 그 목록 전부이고, 거기 적은 것은 그 프로젝트의 것이다', (await texts(page, '.todo-row .text')).join() === '남의 일,서버 점검', JSON.stringify(await texts(page, '.todo-row .text')));
  await write('장비 목록');
  step('프로젝트에 적으면 그 목록에 선다', one('장비 목록').group === 'lab');

  // ── opened beside the list
  await view('all');
  await page.click('.todo-row:has-text("초록 마무리") .todo-text');
  await page.waitForSelector('.todo-side textarea[name=text]');
  step('누르면 옆에 열리고 주소에 남는다', new URL(page.url()).searchParams.get('t') === one('초록 마무리').id && (await page.inputValue('.todo-side textarea[name=text]')) === '초록 마무리', page.url());
  await page.fill('.todo-side input[name=due]', day(1)); await sleep(300);
  await page.fill('.todo-side input[name=at]', '18:00'); await sleep(300);
  await page.selectOption('.todo-side select[name=est]', '90'); await sleep(300);
  await page.fill('.todo-side textarea[name=note]', '분량 두 쪽'); await page.click('.todo-side h3'); await sleep(300);
  const x = one('초록 마무리');
  step('적은 칸은 적은 대로 남는다: 기한과 시각, 예상 시간, 메모', x.due === day(1) && new Date(x.due_at).getHours() === 18 && x.est === 90 && x.note === '분량 두 쪽', JSON.stringify([x.due, x.due_at, x.est, x.note]));
  const rings = () => one('초록 마무리').alarms, alarm = '.todo-side select[name=alarms]';
  step('시각을 적은 것은 그 시각에 울리고, 다른 때나 없음을 고른다', rings().join() === '0' && (await page.$eval(alarm, (s) => s.selectedOptions[0].text)) === '정각', JSON.stringify(rings()));
  await page.selectOption(alarm, { label: '30분 전' }); await sleep(300);
  step('고른 것이 남는다', rings().join() === '30' && (await page.$eval(alarm, (s) => s.selectedOptions[0].text)) === '30분 전', JSON.stringify(rings()));
  await page.selectOption(alarm, { label: '알림 없음' }); await sleep(300);
  await page.fill('.todo-side input[name=at]', '19:00'); await sleep(300);
  step('끈 것은 시각을 옮겨도 꺼져 있다', rings().length === 0, JSON.stringify(rings()));
  await page.fill('.todo-side input[name=at]', '18:00'); await sleep(300);
  for (const s of ['그림 다시', '참고문헌']) { await page.fill('.todo-side input[name=step]', s); await page.keyboard.press('Enter'); await page.waitForSelector(`.todo-side .todo-row:has-text("${s}")`); }
  step('하위 항목은 그 아래에 서고, 적던 칸에 그대로 있다', one('그림 다시').parent === x.id && (await page.evaluate(() => document.activeElement.getAttribute('name'))) === 'step');
  await page.click('.todo-side .todo-row:has-text("그림 다시") input[type=checkbox]'); await sleep(300);
  step('하위 항목을 끝내면 줄에 1/2 로 선다', (await texts(page, `.todo-main .todo-row[data-task="${x.id}"] .todo-tags`)).join().startsWith('1/2'), (await texts(page, `.todo-main .todo-row[data-task="${x.id}"] .todo-tags`)).join());

  // ── a note linked from here shows on the note
  await page.click('.todo-links button:text-is("노트 잇기…")');
  await page.waitForSelector('dialog[open] .found input[type=radio]');
  await page.fill('dialog[open] input[type=search]', 'operators');
  await page.waitForSelector('dialog[open] .found label:has-text("새 노트")');  // what was typed was looked for
  await page.click('dialog[open] .found label:has-text("Operators")');
  await page.click('dialog[open] button[type=submit]');
  await page.waitForSelector('.todo-links ul.linked li');
  step('노트를 이으면 할 일에 그 노트가 선다', calendarMock.ties().some((l) => l.includes(`task:${x.id}`) && l.includes('note:v1/Ideas/Operators.md')) && (await texts(page, '.todo-links ul.linked a')).join() === 'Operators', JSON.stringify(calendarMock.ties()));

  // ── the board, and dragging
  await page.keyboard.press('Escape'); await sleep(150);
  step('Esc 가 닫는다', !(await page.$('.todo.open')));
  await page.click('.todo-look button:text-is("판")'); await sleep(200);
  await page.dragAndDrop('.todo-col[data-col=todo] .todo-row:has-text("책 반납")', '.todo-col[data-col=doing]'); await sleep(400);
  step('판에서 하는 중으로 끌면 그렇게 선다', one('책 반납').state === 'doing' && (await texts(page, '.todo-col[data-col=doing] .todo-row .text')).join() === '책 반납', JSON.stringify(one('책 반납')));
  await page.dragAndDrop('.todo-col[data-col=doing] .todo-row:has-text("책 반납")', '.todo-col[data-col=done]'); await sleep(400);
  step('끝남으로 끌면 끝난다', one('책 반납').done === true && one('책 반납').state === '');
  await page.click('.todo-look button:text-is("목록")'); await sleep(200);
  await page.dragAndDrop('.todo-row:has-text("숙소 알아보기")', '.todo-nav [data-view=today]'); await sleep(400);
  step('다른 보기에 놓으면 그 날로 간다', one('숙소 알아보기').day === day(0), JSON.stringify(one('숙소 알아보기')));

  // ── a repeating one stands again at its next day
  calendarMock.addTask({ text: '물 주기', day: day(0), rrule: 'FREQ=DAILY' });
  await open('/todo', '.todo-row');
  if (new Date().getDate() < 28) {  // the mock's next day is within the month
    await page.click('.todo-row:has-text("물 주기") input[type=checkbox]'); await sleep(400);
    step('반복하는 것을 끝내면 끝난 사본이 남고 다음 날에 다시 선다', calendarMock.tasks().filter((y) => y.text === '물 주기').map((y) => [y.done, y.day].join()).sort().join('|') === `false,${day(1)}|true,${day(0)}`
      && (await texts(page, '.flash, .toast, [role=status]')).join().includes('다음은 내일입니다'), JSON.stringify(calendarMock.tasks().filter((y) => y.text === '물 주기').map((y) => [y.done, y.day])));
  }

  // ── on the calendar: dragged onto an hour, time is taken; both sides say so
  await open('/calendar?v=week', '.wk-body');
  await page.click('.cal-tray-toggle');
  await page.waitForSelector('.cal-tray-rows li');
  step('캘린더 옆에 할 일이 서고, 다시 열어도 그대로다', (await texts(page, '.cal-tray-rows .text')).includes('초록 마무리') && (await page.evaluate(() => localStorage.getItem('cal.tray'))) === '1');
  const target = await page.$eval(`.wk-col[data-day="${day(0)}"]`, (c) => ({ w: c.offsetWidth, h: c.offsetHeight }));
  await page.dragAndDrop('.cal-tray-rows li:has-text("초록 마무리") .text', `.wk-col[data-day="${day(0)}"]`, { targetPosition: { x: target.w / 2, y: (target.h * 14) / 24 + 2 } });
  await page.waitForSelector('.wk-ev');
  const e = calendarMock.events()[0], s = new Date(e.start);
  step('시간에 놓으면 그 시간에 예상한 만큼의 일정이 선다', calendarMock.events().length === 1 && s.getHours() === 14 && s.getMinutes() === 0 && (new Date(e.end) - s) / 60000 === 90 && e.summary === '초록 마무리', JSON.stringify([e.start, e.end]));
  step('일정에 할 일의 상태가 선다', (await texts(page, '.wk-ev .cal-title')).join() === '☐ 초록 마무리', JSON.stringify(await texts(page, '.wk-ev .cal-title')));
  // a time that is over by now (the test run after 15:30) is no longer one that waits
  step('시간을 잡은 것은 따로 묶인다', (await texts(page, '.cal-tray .items-group')).join().startsWith('시간을 잡은 것') === new Date(e.end) > new Date());
  await page.click('.wk-ev');
  await page.waitForSelector('.peek ul.linked li');
  step('일정의 카드에 그 할 일이 선다', (await page.$eval('.peek ul.linked a', (a) => a.getAttribute('href'))) === `/todo?t=${x.id}` && (await texts(page, '.peek ul.linked a')).join() === '초록 마무리');
  await page.keyboard.press('Escape'); await sleep(150);
  await page.dragAndDrop('.cal-tray-rows li:has-text("전기요금") .text', `.wk-allcol[data-day="${day(0)}"]`); await sleep(500);
  step('날에 놓으면 그 날 할 것이 되고 기한은 그대로다', one('전기요금').day === day(0) && one('전기요금').due === day(-3) && (await texts(page, `.wk-allcol[data-day="${day(0)}"] .cal-todo .cal-title`)).includes('전기요금'), JSON.stringify(one('전기요금')));
  await open(`/todo?t=${x.id}`, '.todo-side .linked li');
  step('할 일의 옆에 그 시간이 서고 예상과 나란하다', (await page.$$('.todo-side li[data-linked^="event:"]')).length === 1 && (await texts(page, '.todo-side h3')).some((h) => h.includes('1시간 30분 / 예상 1시간 30분')), JSON.stringify(await texts(page, '.todo-side h3')));
  await page.click('.todo-side-head input[name=done]'); await sleep(400);
  await open('/calendar?v=week', '.wk-ev');
  step('할 일을 끝내면 일정에도 끝난 것으로 선다', (await texts(page, '.wk-ev.over .cal-title')).join() === '☑ 초록 마무리', JSON.stringify(await texts(page, '.wk-ev .cal-title')));

  // ── from the note's side
  await open('/vault/v1/Ideas/Operators.md', '.note-body');
  await page.waitForFunction(() => /이어진 것 ?1/.test(document.querySelector('.note-head')?.textContent ?? ''));
  step('노트의 머리에 이어진 수가 선다', (await texts(page, '.note-head')).join().includes("이어진 것1"));
  await page.evaluate(() => [...document.querySelectorAll('.note-head *')].reverse().find((b) => /^이어진 것 ?1$/.test(b.textContent.trim())).closest('summary, button').click());
  await page.waitForSelector('ul.linked li a');
  await page.click('.linked li button.more'); await page.waitForSelector('.menu[role=menu]');
  await page.click('.menu[role=menu] .menu-item:has-text("연결 끊기")'); await sleep(400);
  step('한쪽에서 끊으면 다른 쪽에서도 끊긴다', !calendarMock.ties().some((l) => l.includes('note:v1/Ideas/Operators.md')), JSON.stringify(calendarMock.ties()));

  // ── the widgets, and a place saved under the old address
  mock.put('site', 'prefs', { apps: ['calendar', 'vault'], homeCustomized: true, home: [{ app: 'calendar', widget: 'tasks' }, { app: 'calendar', widget: 'today' }] });
  await open('/', '.widget[data-widget=tasks] input[name=task]');
  step('캘린더의 할 일로 골라 둔 자리는 할 일 앱의 위젯이 되고, 앱이 켜진다', (await page.$eval('.widget[data-widget=tasks]', (w) => w.dataset.app)) === 'todo' && (await texts(page, 'header nav')).join().includes('할 일'), await page.$eval('.widget[data-widget=tasks]', (w) => w.dataset.app));
  calendarMock.addTask({ text: '아주 늦은 것', due: day(-9) });
  mock.put('site', 'prefs', { apps: ['calendar', 'todo'], homeCustomized: true, home: [{ app: 'todo', widget: 'late' }] });
  await open('/', '.widget[data-widget=late] .bars');
  step('밀린 것: 오래된 것부터 늦은 날수만큼', (await texts(page, '.widget[data-widget=late] .bar-label')).join() === '아주 늦은 것,전기요금', JSON.stringify(await texts(page, '.widget[data-widget=late]')));

  // ── a phone: nothing runs over the edge, and the chosen one comes up from below
  await page.setViewportSize({ width: 360, height: 760 });
  await open(`/todo?v=all&t=${one('전기요금').id}`, '.todo-side textarea');
  const side = await page.$eval('.todo-side', (b) => { const r = b.getBoundingClientRect(); return { left: r.left, right: r.right, bottom: Math.round(r.bottom), w: document.documentElement.clientWidth, h: innerHeight, over: document.documentElement.scrollWidth - document.documentElement.clientWidth }; });
  step('폰: 옆이 아래에서 올라오고 가로로 넘치지 않는다', side.left === 0 && Math.abs(side.right - side.w) <= 1 && side.bottom === side.h && side.over <= 0, JSON.stringify(side));

  step('쪽 오류 없음', errors.length === 0, errors.join(' / '));
  await browser.close();
  console.log(`todo: ${lines.length} steps, failed: ${failed.length}`);
  console.log(lines.join('\n'));
  process.exit(failed.length ? 1 : 0);
})().catch((e) => { console.log(`todo: exception: ${e && e.stack || e}\n${lines.join('\n')}`); process.exit(2); });
