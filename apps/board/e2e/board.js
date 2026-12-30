// The public board (docs/board.md) in Chromium, before the mock site: the notices and the shares, one taken under one's own
// name, one's own shared, the reports; an administrator's notice and hiding; the board's widget.
const { run } = require('../../../web/e2e/kit');

run('board', async ({ page, step, open, texts, menuItems, pick, shot, sleep, provoke, mock, on }) => {
  const boardMock = mock.of('board');
  // (m) the public board (docs/board.md): the notices, the shares — a preset's blocks without its keys, taken under one's own name —
  // sharing one's own (a layer that cannot travel says why), an administrator's notice and hiding, the board's widget
  mock.addCard({ id: 'board', title: '공개 보드', description: '공지, 함께 쓰는 프리셋과 기능 단위, 들어갈 수 있는 프로젝트', about: '관리자의 공지를 읽고 공유된 것을 가져옵니다.', tags: ['AI', '도구'],
                 code: '', icon: '📌', href: '/board', optional: true, default: true, links: [{ label: '공개 보드', href: '/board' }],
                 widgets: [{ id: 'news', title: '공개 보드', description: '공지와 새 공유', href: '/apps/board/widgets.js', size: '1x1' }] });
  const shareLine = (sel) => texts(`.share${sel}`);
  const unfold = async (sel, holds) => { await page.click(`${sel} summary`); await page.waitForSelector(`${sel} .fold-body ${holds}`); };
  await open('/board', '.notice');
  const shut = await page.$$eval('.fold', (els) => els.map((e) => [Math.round(e.getBoundingClientRect().height), e.querySelector('details').open, e.querySelector('.fold-body').childElementCount]));
  step('보드는 제목의 목록이다: 닫힌 줄은 한 줄 높이이고, 펴기 전에는 그 안을 그리지 않는다', shut.length >= 2 && shut.every(([h, on, n]) => h <= 56 && !on && n === 0), JSON.stringify(shut));
  step('보드: 고정 공지는 그렇다고 하고, 공유의 줄은 종류와 올린 이를 말한다', (await texts('.notice[data-notice=n1] .tag')).join() === '고정'
    && /프리셋 · bob/.test((await shareLine('[data-share=s1]')).join()) && !(await page.$('.notice .note-body')), (await shareLine('')).join(' | '));
  step('칩은 전체·공지·종류(서버가 말한 것)·프로젝트다', JSON.stringify(await texts('.segs button')) === '["전체","공지","프리셋","기능 단위","프로젝트","제보"]', JSON.stringify(await texts('.segs button')));
  await unfold('.notice[data-notice=n1]', '.note-body strong');
  step('제목을 누르면 그 자리에서 본문이 펴지고, 주소가 그것을 가리킨다', page.url().endsWith('?open=n1'), page.url());
  await page.reload({ waitUntil: 'networkidle' });
  step('그 주소로 오면 그것이 펴져 있다', !!(await page.$('.notice[data-notice=n1] details[open] .note-body strong')) && (await page.$$('.fold details[open]')).length === 1);
  await page.click('.notice[data-notice=n1] summary');
  await sleep(80);
  step('다시 누르면 접히고 주소에서도 빠진다', !(await page.$('.fold details[open]')) && page.url().endsWith('/board'), page.url());
  await page.click('.segs button:text-is("기능 단위")');
  step('기능 단위 칩: 프리셋 공유는 빠지고 공지도 빠지며 주소에 남는다', !(await page.$('[data-share=s1]')) && !(await page.$('.notice')) && page.url().includes('view=layer'), page.url());
  await page.click('.segs button:text-is("전체")');
  await page.fill('main > input[type=search]', '두 시간');
  step('제목에 없고 본문에 있는 말로 찾으면, 그 말이 든 데가 줄에 보인다', (await texts('.notice .fold-hint b')).join() === '두 시간' && !(await page.$('[data-share]')), (await texts('.fold-hint')).join(' | '));
  await page.fill('main > input[type=search]', '없는말');
  step('검색이 공지와 공유를 함께 거른다', !(await page.$('.notice')) && !(await page.$('[data-share]')) && page.url().includes('q='));
  await page.fill('main > input[type=search]', '');
  await unfold('[data-share=s1]', '.flow-canvas');
  await shot('m-share');
  step('공유를 펴면 블록 그림·명령·한도와 판이 보이고 키는 없다', (await texts('[data-share=s1] .share-steps pre')).join() === '오늘의 보고를 쓴다'
    && (await texts('[data-share=s1] .share-preview dt code')).includes('max_turns') && (await shareLine('[data-share=s1]')).join().includes('판 1') && !(await shareLine('[data-share=s1]')).join().includes('anthropic/'));
  await page.click('[data-share=s1] .fold-body button:text-is("가져오기…")');
  await page.waitForSelector('dialog[open] input[name=as]');
  step('가져올 이름은 공유의 이름이 기본이고, 내 키로 돈다고 말한다', (await page.inputValue('dialog[open] input[name=as]')) === 'daily'
    && (await texts('dialog[open]')).join().includes('anthropic'));
  provoke(409);
  await page.click('dialog[open] button[type=submit]');
  await page.waitForSelector('.toast.error');
  step('이미 있는 이름이면 까닭을 말한다', (await texts('.toast.error')).join().includes('이미 있는'), (await texts('.toast.error')).join());
  provoke(0);
  await page.click('[data-share=s1] .fold-body button:text-is("가져오기…")');
  await page.waitForSelector('dialog[open] input[name=as]');
  await page.fill('dialog[open] input[name=as]', 'morning');
  await page.click('dialog[open] button[type=submit]');
  await page.waitForSelector('.toast.ok');
  await page.waitForFunction(() => document.querySelector('[data-share=s1] .fold-body')?.textContent.includes('1번 가져감'), null, { timeout: 5000 }).catch(() => {});
  step('다른 이름이면 내 프리셋이 되고, 알림에 열기가 있으며 펴 둔 그 자리에서 가져간 수가 오른다', boardMock.board().mine.preset.some((x) => x.name === 'morning')
    && (await texts('.toast.ok button')).join() === '열기' && (await shareLine('[data-share=s1]')).join().includes('1번 가져감'), (await shareLine('[data-share=s1]')).join());
  await page.click('.page-head .head-tools button:text-is("공유하기…")');
  await page.waitForSelector('dialog[open] select[name=kind]');
  await page.selectOption('dialog[open] select[name=kind]', 'layer');
  step('공유할 수 없는 기능 단위는 고를 수 없고 까닭이 보인다', JSON.stringify(await texts('dialog[open] select[name=name] option')) === '["a hello tool (greeter)"]'
    && (await texts('dialog[open] ul.plain li')).join().includes('child'), JSON.stringify(await texts('dialog[open] select[name=name] option')));
  await page.selectOption('dialog[open] select[name=kind]', 'preset');
  await page.fill('dialog[open] textarea[name=about]', '내 아침 보고');
  await page.click('dialog[open] button[type=submit]');
  const mineSel = '.share:has(.tag.ok)';  // mine: the one share that carries the ok tag (내 공유)
  await page.waitForSelector(mineSel);
  await unfold(mineSel, '.flow-canvas');
  step('내 프리셋을 공유하면 내 공유가 맨 앞에 서고, 내 것에는 가져오기 대신 그것으로 가는 길이 있다', (await texts(`${mineSel} .desc`)).join() === '내 아침 보고' && (await page.$eval('.share', (e) => !!e.querySelector('.tag.ok')))
    && !(await page.$(`${mineSel} button:text-is("가져오기…")`)) && (await texts(`${mineSel} .fold-body .actions a`)).join() === '내 프리셋 열기');
  await page.click(`${mineSel} button.more`);
  await page.waitForSelector('.menu[role=menu]');
  step('내 공유의 메뉴: 다시 공유·내리기 (관리자가 아니면 숨기기는 없다)', JSON.stringify(await menuItems()) === '["다시 공유…","내리기…"]', JSON.stringify(await menuItems()));
  await pick('다시 공유…');
  await page.waitForSelector('dialog[open] select[name=kind][disabled]');
  await page.click('dialog[open] button[type=submit]');
  await page.waitForFunction((sel) => document.querySelector(sel)?.textContent.includes('판 2'), mineSel);
  step('다시 공유하면 같은 줄의 판이 오른다', (await page.$$(mineSel)).length === 1 && (await shareLine(':has(.tag.ok)')).join().includes('판 2') && (await texts(`${mineSel} .tag.ok`)).join() === '내 공유');
  step('관리자가 아니면 공지 쓰기가 없다', !(await page.$('.page-head .head-tools button:text-is("공지 쓰기…")')) && !(await page.$('.notice button.more')));
  boardMock.boardAdmin(true);
  await open('/board', '.notice');
  await page.click('.page-head .head-tools button:text-is("공지 쓰기…")');
  await page.waitForSelector('dialog[open] textarea[name=body]');
  await page.fill('dialog[open] input[name=title]', '새 기능');
  await page.fill('dialog[open] textarea[name=body]', '**공개 보드**가 열렸습니다.\n\n- 프리셋\n- 기능 단위');
  await page.waitForSelector('dialog[open] .writing-read li');
  const wr = await page.evaluate(() => { const b = (s) => document.querySelector(`dialog[open] ${s}`).getBoundingClientRect(), f = b('textarea[name=body]'), r = b('.writing-read'); return [Math.round(f.width), Math.round(f.height), Math.round(r.width), r.left > f.right]; });
  step('긴 글을 쓰는 창: 글 칸이 넓고 높으며 읽힐 모습이 그 옆에 그려진다', wr[0] >= 440 && wr[1] >= 400 && wr[3] && (await texts('dialog[open] .writing-read li')).join() === '프리셋,기능 단위', JSON.stringify(wr));
  await page.click('dialog[open] summary:text-is("i")');
  const hp = await page.$eval('dialog[open] details.help > p', (p) => { const r = p.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height), r.right <= innerWidth]; });
  await page.keyboard.press('Escape');
  await sleep(80);
  step('도움말 풍선은 읽히는 폭으로 열리고, Esc 는 풍선만 닫는다', hp[0] > 200 && hp[1] < 100 && hp[2] && !(await page.$('details.help[open]')) && !!(await page.$('dialog[open]')), JSON.stringify(hp));
  await page.click('dialog[open] button[type=submit]');
  const fresh = '.notice:has(.fold-title:text-is("새 기능"))';
  await page.waitForSelector(fresh);
  await unfold(fresh, '.note-body li');
  step('관리자가 쓴 공지가 고정 공지 다음에 서고, 펴면 마크다운으로 그려진다', JSON.stringify(await texts('.notice .fold-title')) === '["점검 안내","새 기능"]', JSON.stringify(await texts('.notice .fold-title')));
// a version's notice waits for the administrator, and what stands in people's way is one list
  step('새 버전의 공지가, 배포가 건너뛴 판의 것과 하나로, 관리자를 기다린다', (await texts('.release b')).join() === '0.11.1–0.12.0 공지 2개가 하나로 준비되어 있습니다');
  await page.click('.release button:text-is("읽고 올리기…")');
  await page.waitForSelector('dialog[open] .writing-read li');
  step('읽고 올리기는 모은 판들의 글로 시작하고, 판마다 4000자를 받는다', (await page.$eval('dialog[open] input[name=title]', (i) => i.value)) === '0.11.1–0.12.0 업데이트 안내' && (await page.$eval('dialog[open] h2', (h) => h.textContent)) === '공지 쓰기'
    && (await page.$eval('dialog[open] textarea[name=body]', (x) => x.maxLength)) === 8000);
  await page.click('dialog[open] button:text-is("취소")');
  await page.click('.release button:text-is("올리지 않기")');
  await page.waitForFunction(() => !document.querySelector('.release'));
  await page.hover('header details.me summary');
  await page.click('header details.me button:text-is("불편 알리기…")');
  await page.waitForSelector('dialog[open] textarea[name=report]');
  await page.fill('dialog[open] textarea[name=report]', '공유 카드의 메뉴가 안 열린다');
  step('불편 알리기: 어느 쪽에서나 이름 메뉴에 있고, 보던 쪽의 주소가 함께 간다', (await texts('dialog[open]')).join().includes('/board'));
  await page.click('dialog[open] button[type=submit]');
  await page.waitForSelector('.flash.ok');
  await page.click('.flash.ok button:text-is("보기")');
  await page.waitForSelector('.report');
  const reps = () => page.$$eval('.report', (rs) => rs.map((r) => [r.dataset.state, r.querySelector('.fold-title').textContent, r.querySelector('summary').innerText.replace(/\s+/g, ' ')]));
  const r1 = await reps();
  step('제보는 사람 · 모델 · 자동 집계가 한 목록이고, 관리자는 모두 본다', r1.length === 3 && r1[0][1] === '공유 카드의 메뉴가 안 열린다' && r1.some((r) => r[1] === '컨테이너에 없는 명령: /usr/bin/time' && r[2].includes('2명이 12번') && r[2].includes('자동 집계'))
    && r1.some((r) => r[2].includes('모델')) && page.url().includes('view=report'), JSON.stringify(r1));
  await page.click('.report[data-report=ra] button.more');
  await page.waitForSelector('.menu[role=menu]');
  await pick('답하기…');
  await page.fill('dialog[open] textarea[name=answer]', 'tool-sys 단위에 있습니다.');
  await page.click('dialog[open] button[type=submit]');
  await page.waitForFunction(() => document.querySelectorAll('.report').length === 2);
  await page.click('.segs button:text-is("답한 것")');
  for (const s of await page.$$('.report summary')) await s.click();
  await sleep(80);
  step('관리자의 답은 답한 것에 남는다', (await texts('.report-answer')).join('|') === 'tool-sys 단위에 있습니다.|0.12.0 에서 고쳤습니다.', JSON.stringify(await texts('.report-answer')));
  boardMock.boardAdmin(false);
  await open('/board?view=report', '.report');
  step('다른 사람은 자기 것만 본다', (await reps()).every((r) => !r[1].includes('조회가')) && !(await page.$('.release')), JSON.stringify(await reps()));
  boardMock.boardAdmin(true);
  await open('/board', '.notice');
    await page.click('[data-share=s1] button.more');
  await page.waitForSelector('.menu[role=menu]');
  step('관리자의 남의 공유 메뉴: 숨기기·내리기', JSON.stringify(await menuItems()) === '["숨기기…","내리기…"]', JSON.stringify(await menuItems()));
  await pick('숨기기…');
  await page.waitForSelector('dialog[open] input[name=why]');
  await page.fill('dialog[open] input[name=why]', '확인 중');
  await page.click('dialog[open] button[type=submit]');
  await page.waitForSelector('[data-share=s1][data-hidden]');
  await unfold('[data-share=s1]', '.flow-canvas');
  step('숨기면 관리자에게는 그렇다고 보이고, 펴면 까닭을 말한다', (await texts('[data-share=s1] .tag.bad')).join() === '숨겨 둠' && (await shareLine('[data-share=s1]')).join().includes('숨김: 확인 중'));
  await shot('m-board');
  boardMock.boardAdmin(false);
  await open('/board', '.notice');
  step('숨긴 공유는 다른 사람에게 보이지 않는다', !(await page.$('[data-share=s1]')) && (await page.$$('.share')).length === 1);
  mock.put('site', 'prefs', { apps: ['board'], home: [{ app: 'board', widget: 'news' }] });
  await open('/', '.widget[data-widget=news] .items');
  const news = await texts('.widget[data-widget=news] .item-text');
  step('보드 위젯: 공지(고정 먼저)와 새 공유를 보인다', news[0] === '점검 안내' && news.includes('아침 보고') && (await texts('.widget[data-widget=news] .stat-n')).join() === '2,1', JSON.stringify(news));
  for (let i = 1; i <= 7; i++) boardMock.board().notices.push({ id: `m${i}`, title: `지난 공지 ${i}`, body: '본문\n'.repeat(60), author: 'root', pinned: false, created: 0, updated: 0 });
  await page.click('.widget[data-widget=news] a:has-text("새 기능")');
  await page.waitForSelector('.notice details[open] .note-body li');
  step('위젯의 줄은 보드에서 그것을 편 채로 연다', (await texts('.fold:has(details[open]) .fold-title')).join() === '새 기능', page.url());
  await open('/board', '.notice');
  const lines = async () => [(await page.$$('.notice')).length, (await texts('.folds-more button')).join()];
  const some = await lines();
  await page.click('.folds-more button');
  step('전체에서는 다섯 줄까지이고, 나머지는 누르면 이어진다', some.join() === '5,4개 더' && (await lines()).join() === '9,', `${some} → ${await lines()}`);
  await open('/board?open=m7', '.notice .note-body');
  step('나머지에 든 것을 주소가 가리키면 거기까지 보인다', (await page.$$('.notice')).length === 9 && await page.$eval('.notice[data-notice=m7]', (e) => { const r = e.getBoundingClientRect(); return r.top >= 0 && r.top < innerHeight; }));
}, { width: 1100, height: 820, apps: ['board'] });
