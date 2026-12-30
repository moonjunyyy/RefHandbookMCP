// A list put in order by carrying its rows (web/frame/sort.ts, docs/frame.md §1.7 R20), on the one every page has: the
// apps' bar and its editor. By mouse, by finger, by keyboard; let go of nowhere; a list longer than its sheet; a save refused.
const { run } = require('./kit');

const APPS = ['projects', 'calendar', 'vault', 'agents', 'x1', 'x2', 'x3', 'x4'];

run('sort', async ({ browser, page, step, sleep, mock, open, shot, on, watch, BASE, provoke }) => {
  for (let i = 1; i <= 4; i++) mock.addCard({ id: `x${i}`, title: `도구 ${i}`, description: '', about: '', tags: [], code: '', icon: '🔧', href: `/app/x${i}`, optional: true, default: true, links: [], widgets: [] });
  const saved = () => mock.get('site', 'prefs');
  const LINE = '.bar-edit-line';
  const rows = (p = page) => p.$$eval('.bar-edit > li', (xs) => xs.map((x) => x.dataset.app ?? '—').join());
  const barOf = (p = page) => p.$$eval('header .app-bar > a, header .app-bar > details.nav-menu', (xs) => xs.map((x) => x.querySelector('summary')?.textContent.trim() ?? x.textContent.trim()));
  const edit = async (p = page) => {
    await p.hover('header details.nav-more > summary');  // a mouse opens it by coming
    await p.click('header details.nav-more button:text-is("앱 바 편집…")');
    await p.waitForSelector('dialog[open] .bar-edit');
    await sleep(100);
  };
  const row = (id) => (id === '—' ? LINE : `.bar-edit > li[data-app=${id}]`);
  const mid = (sel, p = page) => p.$eval(sel, (e) => { const r = e.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2, h: r.height, left: r.left, top: r.top }; });
  /** Takes a row by its name and carries it over another, whose place it takes; `then` sees it on the way. */
  const drag = async (what, over, side, then) => {
    const a = await mid(`${row(what)} > :is(.bar-edit-name, strong)`), b = await mid(row(over));
    await page.mouse.move(a.x, a.y);
    await page.mouse.down();
    await page.mouse.move(a.x, a.y + 8, { steps: 2 });
    await page.mouse.move(a.x + 12, b.y + side * b.h * 0.3, { steps: 6 });
    if (then) { await sleep(250); await then(); }
    await page.mouse.up();
    await sleep(450);
  };

  await open('/apps', 'header .app-bar');
  await edit();
  step('앱 바 편집은 줄마다 누를 것이 없다: 칸도 위아래 단추도 저장도 없고, 줄마다 손잡이가 있다',
    (await page.$$('.bar-edit input, .bar-edit button:not(.grip)')).length === 0 && (await page.$$('.bar-edit > li > button.grip')).length === 9 && (await page.$$('dialog[open] .actions button')).length === 1);
  step('뺀 앱이 없으면 줄은 맨 아래에 있고, 무엇을 하는 줄인지 말한다', (await rows()) === `${APPS.join()},—` && await page.isVisible('.bar-edit-hint'), await rows());

  let way = null;
  await drag('vault', 'projects', -1, async () => {
    way = await page.evaluate(() => ({ order: [...document.querySelectorAll('.bar-edit > li')].map((e) => [e.dataset.app ?? '—', Math.round(e.getBoundingClientRect().top)]).sort((a, b) => a[1] - b[1]).map((x) => x[0]).join(), lifted: getComputedStyle(document.querySelector('.bar-edit > .carried')).boxShadow !== 'none' }));
    await shot('carried');
  });
  step('끄는 동안 줄은 들려 있고, 나머지는 놓았을 때처럼 비켜 선다', way.order.startsWith('vault,projects,calendar,agents') && way.lifted, JSON.stringify(way));
  step('한 번 끌어 맨 앞에 놓으면 거기 서고, 따로 저장하지 않아도 뒤의 바가 바뀐다', (await rows()).startsWith('vault,projects,calendar,agents') && saved().apps.join() === 'vault,projects,calendar,agents,x1,x2,x3,x4'
    && saved().bar === undefined && (await barOf())[0].endsWith('노트'), JSON.stringify([await rows(), saved(), await barOf()]));

  await drag('—', 'x1', -1);
  step('줄을 끌면 그 아래의 앱이 한꺼번에 ⋯ 로 간다', (await rows()) === 'vault,projects,calendar,agents,—,x1,x2,x3,x4' && saved().bar.join() === 'vault,projects,calendar,agents' && (await barOf()).length === 4 && !(await page.isVisible('.bar-edit-hint')), JSON.stringify([await rows(), saved().bar, await barOf()]));
  await shot('line');
  await drag('x3', 'calendar', 0);
  step('⋯ 안의 앱을 줄 위로 끌면 놓은 자리에 선다', saved().bar.join() === 'vault,projects,x3,calendar,agents' && saved().apps.join() === 'vault,projects,x3,calendar,agents,x1,x2,x4', JSON.stringify(saved()));

  // let go of nowhere
  const was = await rows(), kept = JSON.stringify(saved());
  const from = await mid(`${row('agents')} > .bar-edit-name`);
  await page.mouse.move(from.x, from.y); await page.mouse.down(); await page.mouse.move(from.x, from.y - 90, { steps: 5 });
  await page.keyboard.press('Escape');
  await sleep(300);
  const put = [await rows(), await page.$eval(row('agents'), (e) => Math.round(e.getBoundingClientRect().top + e.getBoundingClientRect().height / 2))];
  await page.mouse.up();
  await sleep(300);
  step('끄는 중의 Esc 는 줄을 제자리에 돌려놓고 창은 닫지 않는다', put[0] === was && Math.abs(put[1] - from.y) < 3 && JSON.stringify(saved()) === kept && !!(await page.$('dialog[open]')) && !(await page.$('.carrying, .carried, .sorting')), JSON.stringify([put, was]));

  // by keyboard
  await page.focus(`${row('vault')} > .grip`);
  await page.keyboard.press('ArrowDown');
  await sleep(300);
  const told = await page.evaluate(() => [document.activeElement.closest('li').dataset.app, document.activeElement.getAttribute('aria-label')]);
  step('키보드: 손잡이에서 ↓ 는 한 자리 내려가고, 초점이 따라가며 자리를 말한다', saved().bar.join() === 'projects,vault,x3,calendar,agents' && told[0] === 'vault' && /노트 옮기기 · 9개 가운데 2번째/.test(told[1]), JSON.stringify([saved().bar, told]));
  await page.keyboard.press('End');
  await sleep(300);
  await page.keyboard.press('ArrowDown');  // there is nowhere further
  await sleep(300);
  step('End 는 맨 끝으로 보낸다', (await rows()).endsWith('x2,x4,vault') && saved().bar.join() === 'projects,x3,calendar,agents', JSON.stringify([await rows(), saved().bar]));
  await page.keyboard.press('Home');
  await sleep(400);

  // a save refused
  const before = await rows();
  provoke(500);
  const url = (u) => u.pathname.includes('/prefs');
  await page.route(url, (r) => (r.request().method() === 'PUT' ? r.fulfill({ status: 500, body: '{}' }) : r.fallback()));
  await drag('agents', 'vault', -1);
  await sleep(200);
  step('저장이 거절되면 그렇다고 말하고 목록은 남아 있는 대로 돌아간다', (await rows()) === before && !!(await page.$('.toast.error')), JSON.stringify([await rows(), before]));
  await page.unroute(url);
  provoke(0);

  await drag('—', 'x4', 1);
  step('줄을 맨 아래로 내리면 켠 앱이 모두 바에 선다 — 나중에 켜는 앱도', saved().bar === undefined && (await barOf()).length === 8, JSON.stringify([saved(), await barOf()]));
  await page.keyboard.press('Escape');
  await page.waitForFunction(() => !document.querySelector('dialog[open]'));
  step('Esc 로 닫아도 바꾼 것은 남는다', saved().apps[0] === 'vault' && (await barOf())[0].endsWith('노트'), JSON.stringify(saved().apps));

  // a finger, on a phone too low for the whole list
  mock.put('site', 'prefs', { apps: APPS });
  const ctx = await browser.newContext({ viewport: { width: 390, height: 460 }, locale: 'ko-KR', hasTouch: true, isMobile: true });
  await mock.install(ctx);
  const phone = await ctx.newPage(), hand = await ctx.newCDPSession(phone);
  watch(phone);
  const touch = (type, x, y) => hand.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x: Math.round(x), y: Math.round(y) }] });
  const slide = async (a, b, { wait = 0, hold = 0, n = 8 } = {}) => {
    await touch('touchStart', a.x, a.y);
    await sleep(wait);
    for (let i = 1; i <= n; i++) { await touch('touchMove', a.x + ((b.x - a.x) * i) / n, a.y + ((b.y - a.y) * i) / n); await sleep(16); }
    await sleep(hold);
    await touch('touchEnd');
    await sleep(450);
  };
  await phone.goto(`${BASE}/apps`, { waitUntil: 'networkidle' });
  await phone.tap('header details.nav-more > summary');
  await phone.tap('header details.nav-more button:text-is("앱 바 편집…")');
  await phone.waitForSelector('dialog[open] .bar-edit');
  await sleep(200);
  const grip = await phone.$eval('.bar-edit > li > .grip', (e) => [e.offsetWidth, e.offsetHeight]);
  let a = await mid(`${row('vault')} > .grip`, phone), b = await mid(row('projects'), phone);
  await slide(a, { x: a.x, y: b.y - b.h * 0.3 });
  step('손가락: 손잡이는 손끝 크기이고, 대고 끌면 바로 따라온다', Math.min(...grip) >= 40 && saved().apps.slice(0, 3).join() === 'vault,projects,calendar', JSON.stringify([grip, saved().apps]));
  const top = () => phone.$eval('dialog[open]', (d) => d.scrollTop);
  a = await mid(`${row('agents')} > .bar-edit-name`, phone);
  const order = await rows(phone);
  await slide(a, { x: a.x, y: a.y - 120 });
  await sleep(300);
  step('손잡이가 아닌 데를 쓸면 목록이 넘어갈 뿐이다', (await rows(phone)) === order && (await top()) > 20, JSON.stringify([await rows(phone), await top()]));
  await phone.$eval('dialog[open]', (d) => { d.scrollTop = 0; });
  await sleep(100);
  a = await mid(`${row('projects')} > .bar-edit-name`, phone); b = await mid(row('calendar'), phone);
  await slide(a, { x: a.x, y: b.y + b.h * 0.3 }, { wait: 420 });
  step('줄을 잠시 누르고 있으면 들린다', saved().apps.slice(0, 3).join() === 'vault,calendar,projects', JSON.stringify(saved().apps));
  a = await mid(`${row('vault')} > .grip`, phone);
  await slide(a, { x: a.x, y: 450 }, { hold: 1600 });
  step('가장자리에 대고 있으면 목록이 넘어가 맨 끝까지 한 번에 간다', (await rows(phone)).endsWith('x4,—,vault') && saved().bar.length === 7 && (await top()) > 20, JSON.stringify([await rows(phone), await top()]));
  await on(phone).shot('phone');
  await ctx.close();
}, { apps: APPS });
