// The calendar (docs/calendar.md) in Chromium, before the mock site: the month and a day of it, an event written, shown, moved,
// repeated and removed, the calendars and their menus, the subscription and the devices; the to-dos of a day; the week by the
// hour, the scales, the quick card and an event's own.
const { run } = require('../../../web/e2e/kit');

run('calendar', async ({ page, step, open, texts, menuOf, menuItems, pick, shot, sleep, mock, on, provoke }) => {
  const calendarMock = mock.of('calendar');
  const weeksOk = () => page.$$eval('.cal-weeks .cal-week', (rows) => rows.length > 6 && rows.every((r) => r.querySelectorAll('.cal-day').length === 7));  // the month: a column of weeks of seven days
  // (e) the calendar: the grid, a day, an event written, shown, hidden with its calendar, removed; the subscription
  await open('/calendar', '.cal-grid');
  // the page's keys (C33): t = today, m/w = the view, ? = the list
  await page.keyboard.press('w');
  await page.waitForSelector('.wk-body');
  step('w 가 주 보기로 간다 (C33)', (await page.$$('.wk-col')).length === 7);
  await page.keyboard.press('m');
  await page.waitForSelector('.cal-grid .cal-day');
  await page.keyboard.press('?');
  await page.waitForSelector('dialog[open] ul.keys');
  step('? 가 이 페이지의 키 목록을 보인다(선언 12 + 목록 1)', (await page.$$('dialog ul.keys li')).length === 13 && (await texts('dialog ul.keys li span')).includes('오늘'), JSON.stringify(await texts('dialog ul.keys li')));
  await page.keyboard.press('Escape');
  await sleep(150);
  step('캘린더의 첫 요소는 달력이고 머리 한 줄이다', (await weeksOk()) && (await page.$$('.cal-sources .chip')).length === 2 && !(await page.$('main p.muted')));
  await page.click('.cal-day.today');
  await page.waitForSelector('.cal-day-panel h2');
  const todayKey = await page.$eval('.cal-day.today', (e) => e.dataset.day);
  step('날을 누르면 그 날이 아래 열린다', (await page.$$('.cal-day.selected')).length === 1 && page.url().includes(`?d=${todayKey}`));
  await page.click('.cal-day-panel button:text-is("새 일정…")');
  await page.waitForSelector('dialog[open]');
  // the event's dialog stands as wide as a dialog is, nothing in it runs past its edge, and only the times of the kind chosen
  // show (docs/frame.md R32): it had folded to 306px, its times past the edge and the all-day dates shown beside them
  const ed = await page.$eval('dialog[open]', (d) => {
    const r = d.getBoundingClientRect(), cs = getComputedStyle(d), rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
    const edge = r.right - parseFloat(cs.paddingRight) - parseFloat(cs.borderRightWidth) + 1;
    const shown = [...d.querySelectorAll('input, select, textarea')].filter((e) => e.getClientRects().length);
    return { width: Math.round(r.width), full: Math.round(Math.min(32.5 * rem, 0.92 * innerWidth)), over: shown.filter((e) => e.getBoundingClientRect().right > edge).map((e) => e.name || e.type), times: shown.filter((e) => /^(datetime-local|date)$/.test(e.type)).map((e) => e.type) };
  });
  step('일정 창은 창의 너비만큼 서고, 창 밖으로 나가는 칸이 없으며, 고른 종류의 시각만 보인다 (R32)', ed.width >= ed.full - 1 && !ed.over.length && JSON.stringify(ed.times) === '["datetime-local","datetime-local"]', JSON.stringify(ed));
  await shot('event');
  await page.fill('dialog input[name=summary]', '치과');
  await page.fill('dialog input[type=datetime-local] >> nth=0', `${todayKey}T10:00`);
  await page.fill('dialog input[type=datetime-local] >> nth=1', `${todayKey}T11:00`);
  await page.click('dialog button:text-is("저장")');
  await page.waitForSelector('.cal-grid .cal-ev');
  step('일정을 쓰면 격자와 그 날에 보이고 저장된다', (await texts('.cal-day.selected .cal-ev .cal-title')).includes('치과') && (await texts('.day-list .cal-ev')).some((x) => x.includes('치과'))
    && calendarMock.events().length === 1 && calendarMock.events()[0].cal === 'u-1' && /Z$/.test(calendarMock.events()[0].start), JSON.stringify(calendarMock.events()));
  await page.keyboard.press('n');
  await page.waitForSelector('dialog[open]');
  await page.fill('dialog input[name=summary]', '랩 미팅');
  const whoAtFirst = await page.$eval('dialog select[name=assignee]', (e) => e.closest('label').hidden);  // my own calendar: no one to choose
  await page.selectOption('dialog select[name=cal]', 'g-1');
  await page.waitForSelector('dialog select[name=assignee] option[value=bob]', { state: 'attached' });
  const whoOffered = await texts('dialog select[name=assignee] option');
  await page.selectOption('dialog select[name=assignee]', 'bob');
  await page.check('dialog label.check input');
  await page.fill('dialog input[type=date] >> nth=0', todayKey);
  await page.fill('dialog input[type=date] >> nth=1', todayKey);
  await page.focus('dialog select[name=cal]');
  await page.keyboard.press('Enter');  // the focus is on a select: Enter still confirms (C33)
  await sleep(300);
  step('n 이 새 일정이고, select 에 초점을 둔 채 Enter 로 저장된다; 종일 일정은 날짜로 저장된다 (C33)', calendarMock.events().length === 2 && calendarMock.events()[1].allday && /^\d{4}-\d{2}-\d{2}$/.test(calendarMock.events()[1].start) && (await page.$$('.cal-day.selected .cal-ev')).length === 2, JSON.stringify(calendarMock.events()[1]));
  step('프로젝트의 캘린더에서는 담당을 구성원 가운데서 고르고 일정에 실린다; 내 캘린더에는 고를 사람이 없다', whoAtFirst === true && JSON.stringify(whoOffered) === '["없음","bob","tester"]'
    && calendarMock.events()[1].assignee === 'bob', JSON.stringify([whoAtFirst, whoOffered, calendarMock.events()[1].assignee]));
  await page.click('.cal-sources .chip:has-text("lab")');
  await sleep(200);
  step('캘린더 칩을 끄면 그 일정이 숨는다(이 브라우저에 기억)', (await page.$$('.cal-day.selected .cal-ev')).length === 1 && (await page.evaluate(() => localStorage.getItem('cal.hidden'))) === '["g-1"]');
  await page.click('.cal-sources .chip:has-text("lab")');
  await page.click('.day-list .cal-ev:has-text("치과")');
  await page.waitForSelector('.peek');
  const pkFirst = await page.$eval('.peek', (e) => e.textContent);
  const pkNoDialog = !(await page.$('dialog[open]'));
  await page.click('.peek button:text-is("편집…")');
  await page.waitForSelector('dialog[open]');
  step('일정을 누르면 그 카드가 뜨고(대화상자가 아니다), 편집이 같은 대화상자를 그 값으로 연다 (C51)', pkNoDialog && pkFirst.includes('치과') && !(await page.$('.peek'))
    && (await page.inputValue('dialog input[name=summary]')) === '치과', pkFirst);
  await page.click('dialog p.actions button:text-is("지우기…")');
  await page.waitForSelector('dialog[open] h2:text-is("일정 지우기")');
  await page.click('dialog[open] button[type=submit].danger');
  await sleep(300);
  step('지우기는 두 걸음이고 그 뒤 사라진다', calendarMock.events().length === 1 && !(await texts('.cal-grid .cal-ev')).some((x) => x.includes('치과')));
  await page.click('.cal-sources-row button.more');
  await page.waitForSelector('.menu[role=menu]');
  step('캘린더 줄의 ⋯ 는 새 캘린더·모두 보이기·폰에 구독·기기 연결이다', JSON.stringify(await menuItems()) === '["새 캘린더…","모두 보이기","폰에 구독…","기기 연결…"]', JSON.stringify(await menuItems()));
  await pick('기기 연결…');
  await page.waitForSelector('dialog[open] form.devices-add');
  step('기기 연결: 서버 주소와 사용자명이 적혀 있다 (C32)', (await page.inputValue('dialog input[readonly] >> nth=0')).endsWith('/calendar/dav/') && (await page.inputValue('dialog input[readonly] >> nth=1')) === 'tester');
  await page.fill('dialog input[name=device]', '폰');
  await page.keyboard.press('Enter');
  await page.waitForSelector('dialog .device-made input');
  step('기기 이름 + Enter 로 비밀번호가 한 번 보인다', (await page.inputValue('dialog .device-made input')).startsWith('pw-') && calendarMock.devices().length === 1 && (await texts('dialog ul.devices li .text')).join() === '폰');
  await page.click('dialog ul.devices li button:text-is("거두기")');
  await sleep(300);
  step('거두기로 기기가 빠진다', calendarMock.devices().length === 0 && (await texts('dialog ul.devices li')).join().includes('없습니다'));
  await page.keyboard.press('Escape');
  await sleep(150);
  await page.click('.cal-sources-row button.more');
  await page.waitForSelector('.menu[role=menu]');
  await pick('폰에 구독…');
  await page.waitForSelector('dialog[open]');
  step('구독 주소는 대화상자 하나로 만들어 보인다', (await page.inputValue('dialog input[readonly]')).includes('/calendar/feed/'));
  await page.keyboard.press('Escape');
  await sleep(200);
  // (e1) the event's menu (C25): duplicate, move to another calendar, delete in two steps
  await menuOf('.day-list .cal-ev:has-text("랩 미팅")');
  step('일정의 우클릭 메뉴: 열기·복제·옮기기·복사·지우기', JSON.stringify(await menuItems()) === '["열기","복제","다른 캘린더로 옮기기…","다른 캘린더에 복사…","지우기…"]', JSON.stringify(await menuItems()));
  await pick('복제');
  step('복제하면 같은 날에 하나 더 생긴다', calendarMock.events().length === 2 && (await page.$$('.day-list .cal-ev')).length === 2, JSON.stringify(calendarMock.events().map((e) => e.summary)));
  await page.hover('.day-list .day-row:nth-child(2)');
  await page.click('.day-list .day-row:nth-child(2) button.more');
  await page.waitForSelector('.menu[role=menu]');
  await pick('지우기…');
  await page.waitForSelector('dialog[open] h2:text-is("일정 지우기")');
  await page.click('dialog[open] button[type=submit].danger');
  await sleep(300);
  step('행의 ⋯ 에서 지우기는 두 걸음이다', calendarMock.events().length === 1 && (await page.$$('.day-list .cal-ev')).length === 1);
  await menuOf('.day-list .cal-ev');
  await pick('다른 캘린더로 옮기기…');
  await page.waitForSelector('dialog[open] select[name=cal]');
  await page.selectOption('dialog select[name=cal]', 'u-1');
  await page.click('dialog button:text-is("옮기기")');
  await sleep(300);
  step('다른 캘린더로 옮기면 그 캘린더의 것이 된다', calendarMock.events()[0].cal === 'u-1' && (await texts('.day-list .cal-ev .muted')).join().includes('내 캘린더'), JSON.stringify(calendarMock.events()[0]));
  // the day's menu, on the grid and in the panel's head
  await menuOf('.cal-day.today .cal-num');
  step('날의 우클릭 메뉴: 새 일정·종일 일정·이 주 보기', JSON.stringify(await menuItems()) === '["새 일정…","종일 일정…","이 주 보기"]', JSON.stringify(await menuItems()));
  await page.keyboard.press('Escape');
  await page.click('.cal-day-panel .section-head button.more');
  await page.waitForSelector('.menu[role=menu]');
  await pick('종일 일정…');
  await page.waitForSelector('dialog[open]');
  step("'종일 일정'은 종일이 켜진 새 일정이다", (await page.isChecked('dialog label.check input')) && (await page.inputValue('dialog input[type=date] >> nth=0')) === todayKey);
  await page.keyboard.press('Escape');
  await sleep(200);
  // (e2) the calendar chip's menu (C25): rename, hide, its own address; a new calendar; deleted with its name typed
  await menuOf('.cal-sources .chip:has-text("lab")');
  step('프로젝트 캘린더 칩의 메뉴: 숨기기·이것만·이름·색·구독 주소·프로젝트·지우기', JSON.stringify(await menuItems()) === '["숨기기","이것만 보기","이름·색 바꾸기…","구독 주소…","프로젝트 보기","지우기…"]'
    && (await texts('.menu[role=menu] .menu-item .detail')).some((d) => d.includes('프로젝트 lab')), JSON.stringify(await menuItems()));
  await pick('이름·색 바꾸기…');
  await page.waitForSelector('dialog[open] input[name=name]');
  await page.fill('dialog input[name=name]', 'Lab 2');
  await page.click('dialog button:text-is("저장")');
  await sleep(300);
  step('이름을 바꾸면 칩과 저장이 바뀐다', (await texts('.cal-sources .chip')).includes('Lab 2') && calendarMock.calendars()[1].name === 'Lab 2');
  await page.click('.cal-sources-row button.more');
  await page.waitForSelector('.menu[role=menu]');
  await pick('새 캘린더…');
  await page.waitForSelector('dialog[open] input[name=name]');
  await page.fill('dialog input[name=name]', '개인');
  step('새 캘린더는 내 것이거나 프로젝트의 것이다', (await texts('dialog select[name=group] option')).join() === '내 것,프로젝트 lab');
  await page.click('dialog button:text-is("저장")');
  await sleep(300);
  step('새 캘린더가 칩으로 선다', (await page.$$('.cal-sources .chip')).length === 3 && calendarMock.calendars().length === 3);
  await menuOf('.cal-sources .chip:has-text("개인")');
  await pick('지우기…');
  await page.waitForSelector('dialog[open] h2:text-is("캘린더 지우기")');
  step('캘린더 지우기는 이름을 받아 적어야 한다', (await page.$eval('dialog[open] button[type=submit]', (b) => b.disabled)));
  await page.fill('dialog[open] input[type=text]', '개인');
  await page.click('dialog[open] button[type=submit]');
  await sleep(300);
  step('이름을 적으면 지워진다; 기본 캘린더의 지우기는 비활성', (await page.$$('.cal-sources .chip')).length === 2 && calendarMock.calendars().length === 2);
  await menuOf('.cal-sources .chip:has-text("내 캘린더")');
  step('기본 캘린더의 지우기는 비활성이고 이유를 말한다', (await page.$eval('.menu[role=menu] .menu-item.danger', (b) => b.disabled)) && (await texts('.menu[role=menu] .menu-item.danger .detail')).join().includes('남습니다'));
  await pick('구독 주소…');
  await page.waitForSelector('dialog[open] input[readonly]');
  step('캘린더 하나만의 구독 주소가 따로 난다', (await page.inputValue('dialog input[readonly]')).includes('/calendar/feed/') && (await texts('dialog h2'))[0].includes('내 캘린더'));
  await page.keyboard.press('Escape');
  await sleep(200);
  // (e3) the to-do list in the day panel (C26): written with Enter, due that day, checked off in place
  await page.waitForSelector('.cal-day-panel .day-tasks input[name=task]');
  await page.fill('.cal-day-panel .day-tasks input[name=task]', '리뷰 보내기');
  await page.keyboard.press('Enter');
  await page.waitForSelector('.cal-day-panel ul.tasks li');
  step('날 패널에 적은 할 일은 그 날까지다', calendarMock.tasks().length === 1 && calendarMock.tasks()[0].due === todayKey && (await texts('.cal-day-panel ul.tasks li .text')).join() === '리뷰 보내기' && (await texts('.cal-day-panel ul.tasks li .tag')).join() === '오늘', JSON.stringify(calendarMock.tasks()));
  await page.click('.cal-day-panel ul.tasks li input[type=checkbox]');
  await sleep(300);
  step('체크하면 끝난 것으로 저장되고 줄이 그어진다', calendarMock.tasks()[0].done === true && !!(await page.$('.cal-day-panel ul.tasks li.done')));
  // a project's to-do: shown with its project and its 담당, and given to a member from its menu
  const viaApi = (method, path, data) => page.evaluate(async ([m, p, d]) => { await fetch(`/calendar/api/v1/${p}`, { method: m, headers: { 'Content-Type': 'application/json' }, body: d ? JSON.stringify(d) : undefined }); }, [method, path, data]);
  await viaApi('POST', 'tasks', { text: '서버 점검', group: 'lab', assignee: 'tester', due: todayKey });  // the day shows one's own and what one is assigned
  await page.keyboard.press('t');
  await page.waitForSelector('.cal-day-panel ul.tasks li:has-text("서버 점검")');
  await menuOf('.cal-day-panel ul.tasks li:has-text("서버 점검") .text');  // the row's own menu (⋯ shows on hover only in the narrow panel)
  const assignMenu = await menuItems(), sharedTags = (await texts('.cal-day-panel ul.tasks li:has-text("서버 점검") .tag')).join();
  await pick('bob');
  await page.waitForFunction(() => ![...document.querySelectorAll('.cal-day-panel ul.tasks li')].some((li) => li.textContent.includes('서버 점검')));
  const shared = calendarMock.tasks().find((x) => x.text === '서버 점검');
  step('프로젝트의 할 일은 그 프로젝트와 담당이 줄에 보이고, 메뉴에서 구성원에게 맡기면 내 날에서 빠진다', assignMenu.includes('담당 없음') && assignMenu.includes('bob') && assignMenu.includes('tester') && shared.assignee === 'bob'
    && sharedTags === '오늘,@tester,lab', JSON.stringify([assignMenu, sharedTags, shared]));
  await viaApi('DELETE', `tasks/${shared.id}`);
  // a project's permissions: holding nothing of the catalogue, another member's to-do on the project's list is
  // changed, checked off and taken out like any (the app's own), and only not given a 담당
  calendarMock.rights([]);
  calendarMock.addTask({ text: '남의 일', group: 'lab', by: 'bob', assignee: 'tester', due: todayKey });
  await page.keyboard.press('t');
  await page.waitForSelector('.cal-day-panel ul.tasks li:has-text("남의 일")');
  await menuOf('.cal-day-panel ul.tasks li:has-text("남의 일") .tag');
  const othersMenu = await menuItems();
  await page.keyboard.press('Escape');
  const othersBox = await page.$eval('.cal-day-panel ul.tasks li:has-text("남의 일") input[type=checkbox]', (b) => b.disabled);
  step('담당 권한이 없는 구성원도 남이 만든 프로젝트 할 일을 고치고 체크하고 지운다 — 메뉴에 맡기기만 없다',
    !othersMenu.includes('담당 없음') && othersMenu.includes('지우기…') && othersMenu.includes('편집…') && othersBox === false, JSON.stringify(othersMenu));
  calendarMock.rights(null);
  await viaApi('DELETE', `tasks/${calendarMock.tasks().find((x) => x.text === '남의 일').id}`);
  await page.keyboard.press('t');
  await sleep(300);
  await shot('e-calendar');

  // (e2) the month: an event dragged onto another day moves there; the week: seven columns, the all-day row, the
  // hours; a slot pressed is a new event at that time; a timed event dragged to another hour moves; the view is kept
  const drag = async (fromSel, toSel, dy = 0) => {
    await page.$eval(fromSel, (e) => e.scrollIntoView({ block: 'center' }));  // the day panel below may have scrolled the grid away
    const from = await (await page.$(fromSel)).boundingBox();
    const to = await (await page.$(toSel)).boundingBox();
    await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2);
    await page.mouse.down();
    await page.mouse.move(to.x + to.width / 2, to.y + 10 + dy, { steps: 8 });
    await page.mouse.move(to.x + to.width / 2, to.y + 12 + dy, { steps: 4 });
    await page.mouse.up();
    await sleep(400);
  };
  const nextKey = await page.$eval('.cal-day.today', (e) => (e.nextElementSibling || e.previousElementSibling).dataset.day);
  await drag('.cal-day.selected .cal-ev', `.cal-day[data-day="${nextKey}"]`);
  step('달력에서 일정을 다른 날로 끌면 그 날로 옮겨 저장된다', calendarMock.events()[0].start === nextKey && (await texts(`.cal-day[data-day="${nextKey}"] .cal-ev`)).some((x) => x.includes('랩 미팅'))
    && !(await page.$('.cal-day.selected .cal-ev')), JSON.stringify(calendarMock.events()[0]));
  await page.click('.cal-nav .segs button:text-is("주")');
  await page.waitForSelector('.wk-body');
  step('주 보기: 일곱 날의 머리·종일 줄·시간 격자, 달력은 비고 주소가 기억한다', (await page.$$('.wk-head .wk-day')).length === 7 && (await page.$$('.wk-allcol')).length === 7 && (await page.$$('.wk-col')).length === 7
    && (await page.$$('.wk-hours .wk-hour')).length === 24 && (await page.$$('.cal-grid .cal-day')).length === 0 && page.url().includes('v=week')
    && (await page.$eval('.wk-body', (e) => e.scrollHeight <= e.clientHeight + 1)), page.url());  // the whole day shows: nothing to scroll
  const H = await page.$eval('.wk-body .wk-hour', (e) => e.getBoundingClientRect().height);  // an hour's height: the room over the 24 hours shown
  const allWk = await page.$(`.wk-allcol[data-day="${nextKey}"] .cal-ev`);
  const wkHasIt = !!allWk && (await allWk.textContent()).includes('랩 미팅');
  // the day it was moved to may be in the next week (moved on a Sunday: the weeks start on Monday) — then this week shows none
  const shownWeek = await page.$$eval('.wk-allcol', (els) => els.map((e) => e.dataset.day));
  step('종일 일정은 종일 줄의 그 날에 있다', wkHasIt || !shownWeek.includes(nextKey) && !(await page.$('.wk-allcol .cal-ev')) && (await page.$$('.wk-col')).length === 7, `${wkHasIt} ${nextKey} ${shownWeek.join()}`);
  // a slot pressed: 10:00 of today (the column is 24 hours tall, all of it in view)
  await page.click(`.wk-col[data-day="${todayKey}"]`, { position: { x: 10, y: 10 * H + H / 9 } });
  await page.waitForSelector('.peek input[name=summary]');
  const qGhostTop = await page.$eval(`.wk-col[data-day="${todayKey}"] .wk-ghost`, (e) => Math.round(parseFloat(e.style.top)));
  const qCount = calendarMock.events().length;
  await page.keyboard.press('Enter');  // no title: nothing is written
  await sleep(150);
  step('빈 칸을 누르면 그 자리에 작은 카드다: 제목에 초점, 그 시각의 자리 표시, 대화상자는 아니다; 제목 없이는 쓰지 않는다 (C49)', qGhostTop === Math.round(10 * H) && !(await page.$('dialog[open]'))
    && (await page.evaluate(() => document.activeElement?.getAttribute('name'))) === 'summary' && calendarMock.events().length === qCount && !!(await page.$('.peek')), `${qGhostTop}`);
  await page.keyboard.type('세미나');
  await page.keyboard.press('Enter');
  await page.waitForSelector(`.wk-col[data-day="${todayKey}"] .wk-ev`);
  const ev1 = calendarMock.events()[1];
  step('주 보기의 일정은 그 시각 높이의 블록이다', (await page.$eval(`.wk-col[data-day="${todayKey}"] .wk-ev`, (e) => Math.round(parseFloat(e.style.top)))) === Math.round(10 * H)
    && (await page.$eval(`.wk-col[data-day="${todayKey}"] .wk-ev`, (e) => Math.round(parseFloat(e.style.height)))) === Math.round(Math.max(H - 2, 18))
    && new Date(ev1.start).getTime() === new Date(`${todayKey}T10:00`).getTime(), JSON.stringify(ev1));
  // dragged to 14:00 of the same day
  const col = await (await page.$(`.wk-col[data-day="${todayKey}"]`)).boundingBox();
  const blk = await (await page.$(`.wk-col[data-day="${todayKey}"] .wk-ev`)).boundingBox();
  await page.mouse.move(blk.x + blk.width / 2, blk.y + blk.height / 2);
  await page.mouse.down();
  await page.mouse.move(col.x + col.width / 2, col.y + 14 * H + H / 6, { steps: 8 });
  await page.mouse.move(col.x + col.width / 2, col.y + 14 * H + H / 5, { steps: 4 });
  await page.mouse.up();
  await sleep(400);
  const ev2 = calendarMock.events()[1];
  step('주 보기에서 다른 시각으로 끌면 그 시각으로 옮겨 길이를 지킨다', new Date(ev2.start).getTime() === new Date(`${todayKey}T14:00`).getTime() && new Date(ev2.end) - new Date(ev2.start) === 3600e3
    && (await page.$eval(`.wk-col[data-day="${todayKey}"] .wk-ev`, (e) => Math.round(parseFloat(e.style.top)))) === Math.round(14 * H),
    `${ev2.start} – ${ev2.end}; top ${await page.$eval(`.wk-col[data-day="${todayKey}"] .wk-ev`, (e) => e.style.top)}, hour ${H} → ${await page.$eval('.wk-body .wk-hour', (e) => e.getBoundingClientRect().height)}`);
  // a repeating event is not dragged: its series is changed in the dialog
  await page.click(`.wk-col[data-day="${todayKey}"]`, { position: { x: 10, y: 16 * H + H / 9 } });
  await page.waitForSelector('.peek input[name=summary]');
  await page.fill('.peek input[name=summary]', '주간 회의');
  await page.click('.peek button:text-is("자세히…")');
  await page.waitForSelector('dialog[open]');
  step('자세히는 적은 제목과 그 칸의 시각을 대화상자로 가져간다 (C50)', (await page.inputValue('dialog input[name=summary]')) === '주간 회의'
    && (await page.inputValue('dialog input[type=datetime-local] >> nth=0')) === `${todayKey}T16:00` && (await page.inputValue('dialog input[type=datetime-local] >> nth=1')) === `${todayKey}T17:00`
    && !(await page.$('.peek')) && !(await page.$('.wk-ghost')));
  await page.selectOption('dialog select[name=rrule]', 'FREQ=WEEKLY');
  await page.selectOption('dialog select[name=alarms]', { label: '10분 전' });
  await page.click('dialog button:text-is("저장")');
  await page.waitForSelector('.wk-ev.repeats');
  step('반복 일정은 끌 수 없고 표시가 있다', (await page.$eval('.wk-ev.repeats', (e) => e.getAttribute('draggable'))) === null && (await page.$eval('.wk-ev:not(.repeats)', (e) => e.getAttribute('draggable'))) === 'true'
    && calendarMock.events()[2].rrule === 'FREQ=WEEKLY' && calendarMock.events()[2].alarms.join() === '10');
  await open(`/calendar?v=week&d=${todayKey}`, '.wk-body');
  step('주소로 돌아와도 주 보기다', (await texts('.cal-nav .segs button[aria-pressed="true"]')).join() === '주' && (await page.$$('.wk-col')).length === 7
    && (await page.$eval('.cal-nav > a', (a) => a.getAttribute('href'))) === `/calendar?v=week&d=${todayKey}`);
  await shot('e-calendar-week');
  // one mark, which goes from the old choice to the new one (docs/frame.md §1.7, U63): in a row that stays, in one the page
  // draws again, and not at all for who asked for less motion
  const slides = (sel) => page.$eval(sel, (row) => ({ marks: row.querySelectorAll('.mark').length, on: row.querySelector('.mark')?.parentElement.textContent,
    moves: row.querySelector('.mark')?.getAnimations().length, from: row.querySelector('.mark')?.getAnimations()[0]?.effect.getKeyframes()[0].transform }));
  const clicked = (sel) => page.$eval(sel, (el) => { el.click(); return new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(ok))); });
  await clicked('.cal-nav .segs button:nth-child(4)');
  const slid = await slides('.cal-nav .segs');
  step('보기를 바꾸면 표시 하나가 옛 자리에서 새 자리로 미끄러진다 (U63)', slid.marks === 1 && slid.on === '일' && slid.moves === 1 && /translate\(-/.test(slid.from), JSON.stringify(slid));
  await page.waitForTimeout(400);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await clicked('.cal-nav .segs button:nth-child(3)');
  const still = await slides('.cal-nav .segs');
  step('움직임을 줄인 기기에서는 바로 선다', still.marks === 1 && still.on === '주' && still.moves === 0, JSON.stringify(still));
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.click('.cal-nav .segs button:text-is("월")');
  await page.waitForSelector('.cal-grid .cal-day');
  step('월로 돌아오면 달력이고 주소에서 v가 빠진다', (await weeksOk()) && !page.url().includes('v='));

  // (e2) the time axis (C41–C46): the month scrolls on, the views are levels, the title goes up, a day goes down, g goes to a date
  const evBefore = calendarMock.events().length;
  const calTitle = () => page.$eval('.cal-head h1', (e) => e.textContent.trim());
  const monthName = (add) => { const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() + add); return d.toLocaleDateString('ko-KR', { year: 'numeric', month: 'long' }); };
  const scrollTo = async (dir, until) => {
    for (let i = 0; i < 400 && (await calTitle()) !== until; i++) {
      await page.$eval('.cal-weeks', (el, by) => { el.scrollTop += by * el.clientHeight / 2; }, dir);
      await sleep(30);
    }
    return calTitle();
  };
  await page.keyboard.press('t');
  await page.waitForSelector('.cal-day.today.selected');
  // the page is drawn anew and then set to its month: the week under the names is looked for until it is there
  const firstWeek = await page.waitForFunction(() => {
    const el = document.querySelector('.cal-weeks'), y = el.scrollTop + el.querySelector('.cal-wds').offsetHeight;
    const top = [...el.querySelectorAll('.cal-week')].find((r) => r.offsetTop + r.offsetHeight / 2 > y);
    return !!top && [...top.querySelectorAll('.cal-day:not(.other)')].some((c) => c.dataset.day.endsWith('-01'));
  }, null, { timeout: 5000 }).then(() => true, () => false);
  step('달은 주의 열이고 이 달의 첫 주가 요일 아래에 있다 (C42)', (await calTitle()) === monthName(0) && firstWeek, await calTitle());
  step('버튼 없이 굴려서 열두 달 넘게 앞으로 간다: 제목과 주소와 흐림이 따라온다 (C42)', (await scrollTo(1, monthName(14))) === monthName(14) && /[?&]m=\d{4}-\d{2}/.test(page.url())
    && (await page.$$eval('.cal-day:not(.other)', (cells) => new Set(cells.map((c) => c.dataset.day.slice(0, 7))).size)) === 1, `${await calTitle()} ${page.url()}`);
  const farDay = await page.$eval('.cal-day:not(.other)', (c) => c.dataset.day.slice(0, 8) + '15');
  await page.click(`.cal-day[data-day="${farDay}"]`);
  await page.waitForSelector('.cal-day-panel h2');
  await page.click('.cal-day-panel button:text-is("새 일정…")');
  await page.waitForSelector('dialog[open]');
  await page.fill('dialog input[name=summary]', '먼 일정');
  await page.check('dialog label.check input');
  await page.click('dialog button:text-is("저장")');
  // its own title: on a day of the same weekday as today the weekly event made earlier is already there
  await page.waitForSelector(`.cal-day[data-day="${farDay}"] .cal-ev:has-text("먼 일정")`).catch(() => null);
  step('굴려서 나온 주에 쓴 일정이 그 날에 보인다 (C42)', (await texts(`.cal-day[data-day="${farDay}"] .cal-ev .cal-title`)).includes('먼 일정'),
    `${farDay} ${JSON.stringify(await texts(`.cal-day[data-day="${farDay}"]`))} ${JSON.stringify(calendarMock.events().filter((e) => e.rrule).map((e) => [e.summary, e.start, e.rrule]))}`);
  await menuOf(`.cal-day[data-day="${farDay}"] .cal-ev:has-text("먼 일정")`);
  await pick('지우기…');
  await page.waitForSelector('dialog[open] h2:text-is("일정 지우기")');
  await page.click('dialog[open] button[type=submit].danger');
  await sleep(300);
  step('굴려서 열두 달 넘게 뒤로 간다 (C42)', (await scrollTo(-1, monthName(-14))) === monthName(-14), await calTitle());
  await page.keyboard.press('t');
  await page.waitForSelector('.cal-day.today.selected');
  await page.click('.cal-nav button:text-is("›")');
  await sleep(150);
  const afterNext = await calTitle();
  await page.keyboard.press('ArrowLeft');
  await sleep(150);
  step('› 와 ← 는 옆 달의 첫 주를 올린다 (C42)', afterNext === monthName(1) && (await calTitle()) === monthName(0), `${afterNext} ${await calTitle()}`);
  // the title goes up, a day goes down (C43)
  await page.click('.cal-head h1 button');
  await page.waitForSelector('.cal-year .month');
  step('제목은 한 단계 위다: 달 → 연, 열두 달이고 연의 제목은 버튼이 아니다 (C43)', (await page.$$('.cal-year .month')).length === 12 && !(await page.$('.cal-head h1 button'))
    && (await calTitle()) === String(new Date().getFullYear()) && page.url().includes('v=year'));
  step('연에서 일정 있는 날은 농도가 있다 (C45)', (await page.$$('.cal-year button.month-day[data-level="1"], .cal-year button.month-day[data-level="2"], .cal-year button.month-day[data-level="3"]')).length >= 1);
  await page.click(`.cal-year .month >> nth=${new Date().getMonth()} >> button.month-title`);
  await page.waitForSelector('.cal-weeks .cal-week');
  step('연에서 달의 이름을 누르면 그 달이다 (C43)', (await calTitle()) === monthName(0) && !page.url().includes('v='), `${await calTitle()} ${page.url()}`);
  await page.click('.cal-day.today .cal-num');
  await page.waitForSelector('.cal-day-panel h2 button');
  await page.click('.cal-day-panel h2 button');
  await page.waitForSelector('.wk-body');
  step('달에서 고른 날의 제목을 누르면 그 날의 일 보기다: 한 열, 24시간, 종일 줄 (C43, C45)', (await page.$$('.wk-col')).length === 1 && (await page.$$('.wk-hours .wk-hour')).length === 24 && (await page.$$('.wk-allcol')).length === 1
    && page.url().includes(`v=day&d=${todayKey}`) && (await page.$eval('.wk-col', (e) => e.dataset.day)) === todayKey, page.url());
  await page.$eval('.wk-body', (e) => { e.scrollTop = 0; });
  await page.click('.wk-col', { position: { x: 40, y: H * 5 + H / 11 } });
  await page.waitForSelector('.peek input[name=summary]');
  const slot = await page.$eval('.wk-col .wk-ghost', (e) => Math.round(parseFloat(e.style.top)));
  const qSlotDay = await page.$eval('.wk-col', (e) => e.dataset.day);
  const qCount2 = calendarMock.events().length;
  await page.keyboard.press('Escape');
  await sleep(150);
  step('일 보기의 빈 칸은 그 시각의 새 일정 카드이고, Esc 는 아무것도 쓰지 않고 닫는다 (C45, C49)', slot === Math.round(5 * H) && qSlotDay === todayKey && !(await page.$('.peek')) && !(await page.$('.wk-ghost'))
    && calendarMock.events().length === qCount2, `${slot}`);
  // (e3) the quick card and the event's card (C49–C52), in the day view
  for (const [hour, name] of [[5, '피크 하나'], [3, '피크 둘']]) {
    await page.$eval('.wk-body', (e) => { e.scrollTop = 0; });
    await page.click('.wk-col', { position: { x: 40, y: H * hour + H / 11 } });
    await page.waitForSelector('.peek input[name=summary]');
    await page.keyboard.type(name);
    await page.keyboard.press('Enter');
    await page.waitForSelector(`.wk-col .wk-ev:has-text("${name}")`);
  }
  const pkMade = calendarMock.events().filter((e) => e.summary.startsWith('피크 '));
  step('빠른 만들기: 제목과 Enter 가 그 시각의 한 시간짜리 일정을 쓴다 (C49)', pkMade.length === 2 && pkMade.every((e) => !e.allday && new Date(e.end) - new Date(e.start) === 3600000)
    && (await page.$eval('.wk-col .wk-ev:has-text("피크 하나")', (e) => Math.round(parseFloat(e.style.top)))) === Math.round(5 * H)
    && (await page.$eval('.wk-col .wk-ev:has-text("피크 둘")', (e) => Math.round(parseFloat(e.style.top)))) === Math.round(3 * H) && !(await page.$('.peek')), JSON.stringify(pkMade));
  await page.click('.wk-col .wk-ev:has-text("피크 하나")');
  await page.waitForSelector('.peek h2:text-is("피크 하나")');
  const pkWhen = await page.$eval('.peek .peek-when', (e) => e.textContent);
  const pkCal = await page.$eval('.peek .peek-cal', (e) => e.textContent.trim());
  await page.click('.wk-col .wk-ev:has-text("피크 둘")');
  await page.waitForSelector('.peek h2:text-is("피크 둘")');
  step('일정을 누르면 그 카드가 제목·시각·캘린더를 보이고, 다른 일정을 누르면 그 일정의 카드 하나로 바뀐다 (C51)', pkWhen.includes('5:00') && pkWhen.includes('6:00') && pkCal.length > 0
    && (await page.$$('.peek')).length === 1 && !(await page.$('dialog[open]')), `${pkWhen} / ${pkCal}`);
  await page.keyboard.press('Escape');
  await sleep(100);
  const pkBack = await page.evaluate(() => document.activeElement?.textContent ?? '');
  const pkClosed = !(await page.$('.peek'));
  await page.click('.wk-col .wk-ev:has-text("피크 둘")');
  await page.waitForSelector('.peek');
  await page.click('.peek button.more');
  await page.waitForSelector('.menu[role=menu]');
  const pkMenu = await texts('.menu[role=menu] .menu-item strong');
  await page.keyboard.press('Escape');
  await sleep(100);
  step('Esc 는 카드를 닫고 초점을 그 일정에 돌려준다; ⋯ 는 그 일정의 메뉴이고 메뉴를 닫아도 카드는 남는다 (C51)', pkClosed && pkBack.includes('피크 둘') && pkMenu.includes('복제') && pkMenu.includes('지우기…')
    && !(await page.$('.menu[role=menu]')) && !!(await page.$('.peek')), `${pkBack} / ${pkMenu.join()}`);
  const pkWide = page.viewportSize();
  await page.setViewportSize({ width: 390, height: 780 });
  await sleep(200);
  const pkSheet = await page.$eval('.peek', (e) => { const r = e.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.right), Math.round(r.bottom), Math.round(document.body.getBoundingClientRect().right), innerHeight]; }).catch(() => null);   // the page's edge: a scroll bar's room is not the page's
  await page.setViewportSize(pkWide);
  await sleep(200);
  const pkExported = await page.evaluate(async () => { const m = await import('/auth/static/site.js'); return typeof m.peek === 'function' && typeof m.closePeek === 'function'; });
  step('좁은 화면에서 카드는 아래 가장자리의 시트다; 프레임이 peek 과 closePeek 을 내보낸다 (C52)', !!pkSheet && pkSheet[0] === 0 && pkSheet[1] === pkSheet[3] && pkSheet[2] === pkSheet[4] && pkExported, JSON.stringify(pkSheet));
  for (const name of ['피크 둘', '피크 하나']) {
    if (!(await page.$(`.peek h2:text-is("${name}")`))) { await page.click(`.wk-col .wk-ev:has-text("${name}")`); await page.waitForSelector(`.peek h2:text-is("${name}")`); }
    await page.click('.peek button:text-is("지우기…")');
    await page.waitForSelector('dialog[open] h2:text-is("일정 지우기")');
    await page.click('dialog[open] button[type=submit].danger');
    await page.waitForFunction((n) => ![...document.querySelectorAll('.wk-col .wk-ev')].some((e) => e.textContent.includes(n)), name);
  }
  step('카드의 지우기는 한 번 묻고 지운다 (C51)', !calendarMock.events().some((e) => e.summary.startsWith('피크 ')) && !(await page.$('.peek')) && !(await page.$('dialog[open]')));
  await page.click('.cal-head h1 button');
  await page.waitForFunction(() => document.querySelectorAll('.wk-col').length === 7);
  const upWeek = page.url().includes('v=week');
  await page.click(`.wk-day[data-day="${todayKey}"] button.wk-num`);
  await page.waitForFunction(() => document.querySelectorAll('.wk-col').length === 1);
  step('일의 제목은 주로 올라가고, 주의 날 머리는 그 날로 내려간다 (C43)', upWeek && page.url().includes(`v=day&d=${todayKey}`), page.url());
  // the keys and the other views (C41, C45)
  const reads = [];
  const onRead = (r) => { if (r.url().includes('/calendar/api/v1/events?')) reads.push(r.url()); };
  page.on('request', onRead);
  const spanDays = (u) => { const q = new URL(u).searchParams; return Math.round((new Date(q.get('to')) - new Date(q.get('from'))) / 86400000); };
  await page.keyboard.press('a');
  await page.waitForSelector('.cal-list .cal-list-day');
  step('a 는 목록이다: 일정 있는 날만, 날마다 묶여, 일정마다 메뉴 (C41, C45)', page.url().includes('v=list')
    && (await page.$$eval('.cal-list .cal-list-day', (days) => days.length >= 1 && days.every((d) => d.querySelectorAll('.day-row .cal-ev').length >= 1 && d.querySelectorAll('.day-row button.more').length === d.querySelectorAll('.day-row').length)))
    && !(await page.$('.cal-list button:text-is("더 보기")')) && !!(await page.$('.cal-list .long-end')), page.url());
  const firstSpan = reads.length ? spanDays(reads[0]) : 0;
  await page.evaluate(() => document.querySelector('.cal-list .long-end')?.scrollIntoView());
  await sleep(600);
  step('목록의 끝에 닿으면 목록이 읽는 날이 늘어난다: 누를 단추 없이 (C45, frame R35)', firstSpan > 0 && spanDays(reads[reads.length - 1]) > firstSpan, `${firstSpan} → ${reads.length ? spanDays(reads[reads.length - 1]) : '-'}`);
  page.off('request', onRead);
  await page.keyboard.press('y');
  await page.waitForSelector('.cal-year .month');
  await page.click('.cal-year button.month-day[data-today]');
  await page.waitForFunction(() => document.querySelectorAll('.wk-col').length === 1);
  step('y 는 연이고, 연에서 날을 누르면 그 날의 일 보기다 (C41, C43)', page.url().includes(`v=day&d=${todayKey}`), page.url());
  await open(`/calendar?v=day&d=${todayKey}`, '.wk-body');
  step('주소로 다시 열어도 그 보기와 그 날이다 (C41)', (await page.$$('.wk-col')).length === 1 && (await texts('.cal-nav .segs button[aria-pressed="true"]')).join() === '일'
    && JSON.stringify(await texts('.cal-nav .segs button')) === '["연","월","주","일","목록"]');
  // g goes to a date (C44)
  await page.keyboard.press('m');
  await page.waitForSelector('.cal-weeks .cal-week');
  await page.keyboard.press('g');
  await page.waitForSelector('dialog[open] input[type=date]');
  const gd = new Date(); gd.setDate(1); gd.setMonth(gd.getMonth() + 5);
  const goKey = `${gd.getFullYear()}-${String(gd.getMonth() + 1).padStart(2, '0')}-20`;
  await page.fill('dialog input[type=date]', goKey);
  await page.keyboard.press('Enter');
  await page.waitForSelector(`.cal-day.selected[data-day="${goKey}"]`);
  step('g 는 날짜로 간다: 그 달이 보이고 그 날이 골라져 아래 열린다 (C44)', (await calTitle()) === monthName(5) && page.url().includes(`d=${goKey}`) && !!(await page.$('.cal-day-panel h2'))
    && (await page.$eval(`.cal-day[data-day="${goKey}"]`, (c) => { const b = c.closest('.cal-weeks').getBoundingClientRect(), r = c.getBoundingClientRect(); return r.top >= b.top && r.bottom <= b.bottom + 1; })), `${await calTitle()} ${page.url()}`);
  // on the hours, a sideways wheel or swipe moves one range a gesture (C46)
  await page.keyboard.press('w');
  await page.waitForSelector('.wk-body');
  const wk0 = await calTitle();
  await page.hover('.wk-body');
  await page.mouse.wheel(200, 0);
  await sleep(250);
  const wk1 = await calTitle();
  await page.mouse.wheel(200, 0);
  await sleep(150);
  step('주에서 옆으로 굴리면 한 번에 한 주 간다 (C46)', wk1 !== wk0 && (await calTitle()) === wk1 && page.url().includes('v=week'), `${wk0} | ${wk1} | ${await calTitle()}`);
  await sleep(700);
  await page.$eval('.wk', (el) => {
    const at = (x) => new Touch({ identifier: 1, target: el, clientX: x, clientY: 300 });
    el.dispatchEvent(new TouchEvent('touchstart', { touches: [at(600)], changedTouches: [at(600)], bubbles: true }));
    el.dispatchEvent(new TouchEvent('touchend', { touches: [], changedTouches: [at(300)], bubbles: true }));
  });
  await sleep(250);
  step('주에서 왼쪽으로 쓸면 다음 주다 (C46)', (await calTitle()) !== wk1, await calTitle());
  await page.keyboard.press('t');
  await page.waitForSelector(`.wk-col[data-day="${todayKey}"]`);
  await page.keyboard.press('m');
  await page.waitForSelector('.cal-weeks .cal-week');
  step('시간 축의 단계들이 일정을 남기지 않았다', calendarMock.events().length === evBefore, `${evBefore} → ${calendarMock.events().length}`);

  // one event by the address that is its own (?e=<id>): what its name leads to on the approvals, on a to-do, in a note's head
  const monday = new Date(); monday.setDate(monday.getDate() + ((8 - monday.getDay()) % 7 || 7)); monday.setHours(10, 0, 0, 0);
  const iso = (d) => d.toISOString().replace(/\.\d{3}Z$/, 'Z');
  const kept = calendarMock.addEvent({ summary: '격주 모임', start: iso(monday), end: iso(new Date(monday.getTime() + 3600e3)), rrule: 'FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,WE', alarms: [1440, 15], alarms_else: 1 });
  await open(`/calendar?e=${kept.id}`, '.peek');
  step('일정 하나의 주소는 그 날에 그 일정의 카드를 연다', (await texts('.peek h2')).join() === '격주 모임' && page.url().includes('v=day') === false && (await page.$$('.wk-col')).length === 1, `${await texts('.peek h2')} ${page.url()}`);
  step('반복은 규칙이 말하는 그대로를 사람의 말로 적는다', (await texts('.peek .peek-when')).join().includes('2주마다 월·수'), JSON.stringify(await texts('.peek .peek-when')));
  step('알림도 정한 그대로를 적는다, 폰이 정한 것까지', (await texts('.peek .peek-alarm')).join().includes('1일 전, 15분 전, 기기에서 정한 1개'), JSON.stringify(await texts('.peek .peek-alarm')));
  await page.click('.peek button:text-is("편집…")');
  await page.waitForSelector('dialog[open] select[name=rrule]');
  const alarmNow = () => page.$eval('dialog[open] select[name=alarms]', (s) => [s.value, s.selectedOptions[0].text, s.options.length]);
  const timedAlarm = await alarmNow();
  await page.check('dialog[open] label.check input');
  const wholeAlarm = await alarmNow();
  await page.uncheck('dialog[open] label.check input');
  step('알림의 고를 것은 종일이면 날의 시각이고, 고르지 않으면 지금대로다', timedAlarm[0] === '' && timedAlarm[1] === '1일 전, 15분 전, 기기에서 정한 1개' && wholeAlarm[0] === '' && wholeAlarm[1].startsWith('지금대로') && (await alarmNow()).join() === timedAlarm.join(), JSON.stringify([timedAlarm, wholeAlarm]));
  await page.click('dialog[open] button[type=submit]');
  await page.waitForSelector('dialog[open]', { state: 'detached' });
  await sleep(150);
  step('고르는 넷에 없는 반복과 알림도 고침창이 바꾸지 않는다', calendarMock.events().find((e) => e.id === kept.id).rrule === 'FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,WE' && calendarMock.events().find((e) => e.id === kept.id).alarms.join() === '1440,15', calendarMock.events().find((e) => e.id === kept.id).rrule);
  provoke(404);
  await open('/calendar?e=nowhere', '.cal-weeks .cal-week');
  step('없는 일정의 주소는 달력을 열고 없다고 말한다', (await texts('.flash')).join().includes('그런 일정이 없습니다'), JSON.stringify(await texts('.flash')));
  provoke(0);
}, { width: 1100, height: 820, apps: ['calendar', 'todo', 'vault', 'projects'] });
