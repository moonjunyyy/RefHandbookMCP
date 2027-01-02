// The mail (docs/mail.md) on its own service and a mailbox made up for it (mail-host.py), from nothing: a mailbox is connected, what is
// received is said by phrases and tried first, and only that comes in; a message is read, and nothing it holds acts; nothing in the
// mailbox is changed.
const { run } = require('../../../web/e2e/kit');
const { ask, start, happens } = require('./site');

run('mail', async ({ ctx, page, mock, step, sleep, open, texts, menuItems, pick, shot, BASE, watch, provoke, on }) => {
  await start({ MAIL_NEW: '1' });
  const card = { id: 'mail', title: '메일', description: '내가 정한 문구가 든 메일만 받아 읽기', about: '', tags: [], code: '', icon: '✉️', href: '/mail', optional: true, links: [{ label: '메일', href: '/mail' }, { label: '받을 것', href: '/mail/rules' }, { label: '메일함', href: '/mail/boxes' }],
    widgets: [{ id: 'received', title: '받은 메일', description: '', href: '/apps/mail/widgets.js', size: '1x2' }] };
  mock.addCard(card);
  const out = [];  // what was asked for elsewhere than on the site
  await ctx.route(/^https?:\/\/(?!mock\.local)/, (route) => { out.push(route.request().url()); return route.fulfill({ status: 200, contentType: 'image/svg+xml', body: '<svg xmlns="http://www.w3.org/2000/svg" width="30" height="20"/>' }); });
  const said = async (path) => JSON.parse((await ask({ method: 'GET', path: `/mail/api/v1${path}`, headers: {}, body: '' })).body);
  const settled = async (n) => { for (let i = 0; i < 100; i++) { const b = await said('/boxes'); if (!b.boxes.some((x) => x.reading) && (n === undefined || b.boxes.reduce((x, y) => x + y.n, 0) === n)) return b; await sleep(100); } return said('/boxes'); };

  // ── connected ──
  await open('/mail', '.mail-connect');
  step('이은 메일함이 없으면 잇는 양식이 선다', (await texts('.mail-connect button[type=submit]')).join() === '잇기');
  await page.fill('.mail-connect [name=address]', 'me@school.example');
  step('모르는 주소면 서버를 적게 한다', (await page.isVisible('.mail-connect [name=host]')) && (await page.inputValue('.mail-connect [name=service]')) === 'other');
  await page.selectOption('.mail-connect [name=service]', 'gmail');
  step('회사나 학교 주소도 Gmail 로 고를 수 있다', !(await page.isVisible('.mail-connect [name=host]')));
  await page.reload(); await page.waitForSelector('.mail-connect');
  await page.fill('.mail-connect [name=address]', 'me@gmail.com');
  step('아는 메일이면 서버를 묻지 않고, 앱 비밀번호 만드는 곳을 알려 준다', !(await page.isVisible('.mail-connect [name=host]')) && (await page.inputValue('.mail-connect [name=service]')) === 'gmail' && (await page.getAttribute('.mail-about a', 'href')) === 'https://myaccount.google.com/apppasswords');
  await shot('connect');
  provoke(400);
  await page.fill('.mail-connect [name=password]', 'wrong');
  await page.click('.mail-connect button[type=submit]');
  await page.waitForSelector('.toast, .flash.error');
  const no = (await texts('.toast, .flash.error')).join();
  step('틀린 비밀번호는 서버의 말과 함께 거절되고, 남지 않는다', no.includes('받지 않았습니다') && no.includes('Invalid credentials') && !(await said('/boxes')).boxes.length, no);
  provoke(0);
  await page.fill('.mail-connect [name=password]', 'abcd efgh ijkl mnop');
  await page.selectOption('.mail-connect [name=since]', { label: '있는 것 모두' });
  await page.click('.mail-connect button[type=submit]');
  await page.waitForSelector('.mail-rule-card');
  const box = (await said('/boxes')).boxes[0];
  step('네 낱말로 적은 앱 비밀번호로 이어지고, 받을 것으로 간다', new URL(page.url()).pathname === '/mail/rules' && box.folders.map((f) => f.name).join() === '[Gmail]/All Mail', JSON.stringify(box.folders));

  // ── what is received ──
  step('문구가 없으면 저장할 것이 없다', await page.isDisabled('.mail-do button:has-text("저장")'));
  const phrase = '.phrases input';
  await page.fill(phrase, '세미나,콜로퀴'); await page.keyboard.type('엄');
  step('쉼표를 찍으면 앞의 것이 문구가 된다', (await page.$$eval('.phrases .chip', (els) => els.map((e) => e.dataset.phrase).join())) === '세미나' && (await page.inputValue(phrase)) === '콜로퀴엄', await page.inputValue(phrase));
  await page.keyboard.press('Enter');
  await page.evaluate(() => { const d = new DataTransfer(); d.setData('text', '학회\n워크숍\n\n 세미나 '); document.querySelector('.phrases input').dispatchEvent(new ClipboardEvent('paste', { clipboardData: d, bubbles: true, cancelable: true })); });
  step('여러 줄을 붙여 넣으면 줄마다 문구 하나이고, 같은 것은 하나다', (await page.$$eval('.phrases .chip', (els) => els.map((e) => e.dataset.phrase).join())) === '세미나,콜로퀴엄,학회,워크숍');
  await page.click('.phrases [data-phrase="워크숍"]');
  await page.click('.mail-do button:has-text("해 보기")');
  await page.waitForSelector('.mail-cols');
  const cols = await page.$$eval('.mail-col', (els) => els.map((e) => [e.querySelector('.badge').textContent, [...e.querySelectorAll('.mail-subject')].map((x) => x.textContent)]));
  step('저장하기 전에 지금 메일로 해 본다: 받을 것과 지나칠 것', cols[0][0] === '3' && cols[1][0] === '5' && cols[0][1].join() === '겨울 콜로퀴엄에 초대합니다,Re: 회의실,세미나 자료를 올렸습니다' && !(await said('/messages')).all, JSON.stringify(cols));
  await shot('rules');
  await page.click('.mail-do button:has-text("저장")');
  await page.waitForSelector('.mail-rows li[data-id]');
  await settled(3); await open('/mail', '.mail-rows li[data-id]');
  step('저장하면 맞는 메일만 들어온다', (await texts('.mail-subject')).join() === '겨울 콜로퀴엄에 초대합니다,Re: 회의실,세미나 자료를 올렸습니다', (await texts('.mail-subject')).join());
  step('메일함에서 읽은 것은 읽은 것으로 선다', (await page.$$eval('.mail-rows li[data-id]', (els) => els.map((e) => e.classList.contains('unread')).join())) === 'true,true,false');
  await shot('list');

  // ── a message ──
  await page.click('.mail-rows li[data-id] a');
  await page.waitForSelector('.mail-paper');
  await page.waitForFunction(() => { const i = document.querySelector('.mail-paper').contentDocument?.images[0]; return i && i.complete && i.naturalWidth > 0; });
  await sleep(400);
  const paper = await page.evaluate(() => { const f = document.querySelector('.mail-paper'), d = f.contentDocument; return { sandbox: f.getAttribute('sandbox'), text: d.body.innerText, bad: d.querySelectorAll('script, form, iframe, meta[http-equiv="refresh"], [onload]').length, links: [...d.links].map((a) => `${a.href} ${a.target}`), images: [...d.images].map((i) => i.naturalWidth), high: f.clientHeight, needs: d.body.getBoundingClientRect().height, at: d.location.href }; });
  step('누르면 옆에 열리고, 보낸 모양 그대로 읽힌다', paper.text.includes('자연과학동 301호') && paper.images[0] === 64 && /\/mail\/m\/[0-9a-f]{16}$/.test(page.url()) && Math.abs(paper.high - paper.needs) < 3, JSON.stringify(paper));
  step('메일 안의 것은 아무 일도 하지 않는다: 스크립트, 양식, 다른 곳으로 보내기', !paper.bad && !paper.sandbox.includes('allow-scripts') && !(await page.title()).includes('taken') && paper.at === 'about:srcdoc' && paper.links.join() === 'https://forms.example.org/winter _blank', JSON.stringify(paper));
  step('바깥 그림은 가져오지 않았다고 말하고, 아무 데도 묻지 않았다', (await page.isVisible('.mail-outside')) && !out.length, out.join());
  await shot('message');
  await page.click('.mail-outside button');
  await page.waitForFunction(() => { const d = document.querySelector('.mail-paper')?.contentDocument; return d && [...d.images].some((i) => i.src.startsWith('https:') && i.complete && i.naturalWidth); });
  step('보겠다고 하면 가져온다. 한 점짜리 그림은 그래도 아니다', out.join() === 'https://pictures.example.org/photo.png', out.join());
  await page.click('.mail-bar button:has-text("글만")');
  step('글만으로도 본다', (await texts('.mail-text')).join().startsWith('겨울 콜로퀴엄에 초대합니다. 1월 5일') && !(await page.$('.mail-paper')));
  step('메일함에서 여는 길이 있다', (await page.getAttribute('.mail-bar > a', 'href')).startsWith('https://mail.google.com/mail/u/me@gmail.com/#search/rfc822msgid%3Am'), await page.getAttribute('.mail-bar > a', 'href'));
  step('읽은 것은 목록에서도 읽은 것이 된다', (await page.$$eval('.mail-rows li[data-id]', (els) => els.map((e) => e.classList.contains('unread')).join())) === 'false,true,false');
  await page.keyboard.press('j'); await sleep(200); await page.keyboard.press('j');
  await page.waitForSelector('.mail-files');
  const files = await page.$$eval('.mail-files li', (els) => els.map((e) => [e.querySelector('a').download, e.querySelector('a').getAttribute('href'), e.querySelector('span').textContent]));
  step('j 와 k 로 다음과 앞의 메일로 간다. 첨부한 파일이 선다', files.map((f) => f[0]).join() === '발표 자료.pdf,목록.xlsx' && files[0][2] === '176 KB', JSON.stringify(files));
  const file = await ask({ method: 'GET', path: files[0][1], headers: {}, body: '' });
  step('파일은 메일함에서 그때 가져온다', file.status === 200 && file.body.length === 180009 && file.body.subarray(0, 8).toString() === '%PDF-1.7', String(file.body.length));
  step('글 속의 주소는 링크다', (await page.getAttribute('.mail-text a', 'href')) === 'https://files.example.org/seminar-12');
  await page.keyboard.press('Escape'); await sleep(150);
  step('Esc 로 닫는다', !(await page.$('.mail-one')) && new URL(page.url()).pathname === '/mail');

  // ── looked through ──
  await page.fill('.mail-tools input', '3층'); await page.waitForFunction(() => document.querySelectorAll('.mail-rows li[data-id]').length === 1);
  step('본문에서도 찾고, 찾는 말이 주소에 남는다', (await texts('.mail-subject')).join() === 'Re: 회의실' && new URL(page.url()).searchParams.get('q') === '3층');
  await open('/mail/rules', '.mail-rule-card');
  await page.click('button:has-text("받을 것 추가")');
  await page.fill('.mail-rule-card:last-of-type .phrases input', '마감'); await page.keyboard.press('Enter');
  await page.selectOption('.mail-rule-card:last-of-type .condition select >> nth=0', 'subject');
  step('무엇을 볼지 바꾸면 문구는 새로 적는다', (await page.$$('.mail-rule-card:last-of-type .phrases .chip')).length === 0);
  await page.fill('.mail-rule-card:last-of-type .phrases input', '마감'); await page.keyboard.press('Enter');
  step('변수를 묻는 칸은 없다', !(await page.$('.condition optgroup[label="변수"]')));
  await page.click('.mail-do button:has-text("저장")'); await sleep(200);
  await settled(4); await open('/mail', '.mail-which button');
  step('받을 것이 여럿이면 까닭으로 가른다', (await texts('.mail-which button')).join() === '전체 4,세미나, 콜로퀴엄… 3,마감 1', (await texts('.mail-which button')).join());
  await page.click('.mail-which button:has-text("마감")'); await page.waitForFunction(() => document.querySelectorAll('.mail-rows li[data-id]').length === 1);
  step('하나를 고르면 그것으로 들어온 것만', (await texts('.mail-subject')).join() === '★ 과제 마감 안내', (await texts('.mail-subject')).join());

  // ── as it goes on ──
  await happens({ do: 'add', subject: '세미나 자리 바꿈', text: '4층으로 옮깁니다' }); await happens({ do: 'add', subject: '아무 상관 없는 것', text: '…' });
  await settled(5); await open('/mail', '.mail-rows li[data-id]');
  step('새로 온 메일도 맞는 것만', (await texts('.mail-subject'))[0] === '세미나 자리 바꿈' && (await texts('.mail-subject')).length === 5, (await texts('.mail-subject')).join());
  await happens({ do: 'password', password: 'changed-there' }); await sleep(200);
  for (let i = 0; i < 80 && !(await said('/boxes')).boxes[0].stopped; i++) await sleep(150);
  await open('/mail', '.mail-state .flash');
  step('메일함이 비밀번호를 받지 않게 되면 멈추고 그 까닭을 말한다. 받아 둔 것은 그대로 있다', (await texts('.mail-state .flash')).join().includes('앱 비밀번호') && (await texts('.mail-subject')).length === 5);
  await page.click('.mail-state a'); await page.waitForSelector('.mail-box');
  await page.click('.mail-box button:has-text("비밀번호 다시 넣기…")');
  await page.fill('dialog[open] input[type=password]', 'changed-there');
  await page.click('dialog[open] button:has-text("바꾸기")'); await page.waitForFunction(() => !document.querySelector('.mail-box .tag'));
  step('다시 넣으면 이어서 받는다', !(await settled()).boxes[0].state);
  await page.click('.mail-box button.more'); await page.waitForSelector('.menu[role=menu]');
  step('메일함의 메뉴', (await menuItems()).join() === '폴더 고르기…,언제부터의 메일을…,비밀번호 바꾸기…,잠시 쉬기,연결 끊기…', (await menuItems()).join());
  await pick('폴더 고르기…'); await page.waitForSelector('dialog[open] .many-one');
  step('폴더는 여럿을 한 번에 고른다', (await texts('dialog[open] .many-one .many-name')).join() === 'INBOX,[Gmail]/All Mail,[Gmail]/Spam,연구', (await texts('dialog[open] .many-one .many-name')).join());
  await shot('folders');
  await page.keyboard.press('Escape'); await sleep(100);
  await shot('boxes');

  // ── the main page, a phone, and its end ──
  mock.put('site', 'prefs', { apps: ['mail'], home: [{ app: 'mail', widget: 'received' }] });
  await open('/', '.items .item');
  step('홈의 위젯: 새것부터', (await texts('.item .item-text'))[0] === '세미나 자리 바꿈', (await texts('.item .item-text')).join());
  await shot('widget');
  const phone = await page.context().browser().newContext({ viewport: { width: 390, height: 800 }, locale: 'en-US', hasTouch: true, isMobile: true });
  await mock.install(phone);
  const small = await phone.newPage(); watch(small);
  const wide = () => small.evaluate(() => document.documentElement.scrollWidth - innerWidth), over = {};
  await small.goto(`${BASE}/mail`, { waitUntil: 'networkidle' }); await small.waitForSelector('.mail-rows li[data-id]'); over.list = await wide();
  await on(small).shot('phone-list');
  await small.tap('.mail-rows li:nth-child(2 of [data-id]) a'); await small.waitForSelector('.mail-paper, .mail-text'); await sleep(500); over.one = await wide();
  const alone = !(await small.isVisible('.mail-list')) && (await small.isVisible('.mail-back'));
  await on(small).shot('phone-one');
  await small.tap('.mail-back button'); await sleep(200);
  const back = (await small.isVisible('.mail-list')) && !(await small.$('.mail-one'));
  for (const at of ['rules', 'boxes']) { await small.goto(`${BASE}/mail/${at}`, { waitUntil: 'networkidle' }); await small.waitForSelector('.mail-rule-card, .mail-box'); over[at] = await wide(); await on(small).shot(`phone-${at}`); }
  step('폰에서는 메일이 목록의 자리에 서고 돌아올 수 있다. 어느 화면도 옆으로 넘치지 않는다', alone && back && Object.values(over).every((x) => x <= 0), JSON.stringify({ alone, back, over }));
  await phone.close();
  await open('/mail/boxes', '.mail-box');
  const there = await happens({ do: 'asked' });
  step('메일함에서는 아무것도 바뀌지 않았다: 바꾸는 명령도, 읽음 표시도 없다', !there.wrong.length && there.flags.join() === '\\Flagged,\\Seen' && there.in === 10, JSON.stringify(there));
  await page.click('.mail-box button.more'); await page.waitForSelector('.menu[role=menu]'); await pick('연결 끊기…');
  await page.waitForSelector('dialog[open]'); await page.click('dialog[open] button:has-text("끊기")'); await page.waitForFunction(() => !document.querySelector('.mail-box'));
  step('끊으면 받아 둔 것도 함께 간다', !(await said('/messages')).all && (await happens({ do: 'asked' })).in === 10);
}, { apps: ['mail', 'refhandbook'] });
