// What the apps are to each other (docs/frame.md §1.8 guard · §1.9), in Chromium against the mock site (run.sh sets the
// roots). Half of it is asked of an app built by itself — a module at an address of its own, with nothing of the site's
// bundle in it — because that is where a variable the apps shared would have been two (site-frame T24): something not yet
// saved is asked about before the page is left, whoever takes the person from it; a thing of another app is a link by its
// kind and a name where no app has it; another app's part is drawn by it. Then the site without one of its apps: the ones
// that name it go on without it. Then an app published while a window is open (§1.10), and whose words a person fetches. First line of the output: "between: N steps, failed: M".
const fs = require('fs'), path = require('path');
const { chromium } = require('playwright');
const mock = require('./mock');
const calendarMock = mock.of('calendar');

const BASE = mock.ORIGIN;
const lines = [], failed = [], errors = [];
const step = (name, ok, detail) => { lines.push(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' — ' + detail : ''}`); if (!ok) failed.push(name); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const LONE = `import { h, replace, section, pageHead } from '/auth/static/site.js';
export default async (host, ctx) => {
  const text = h('textarea', { name: 'text' }, '');
  const list = h('div', { class: 'lent' });
  const second = ctx.path.endsWith('/two');
  replace(host, pageHead(second ? 'Two' : 'Lone', []), section('', text,
    h('p', { class: 'known' }, ctx.ref('project', 'lab')), h('p', { class: 'unknown' }, ctx.ref('no-such-kind', 'x/y', 'a thing')),
    h('p', { class: 'addresses' }, JSON.stringify([ctx.href('note', 'v1/Ideas/A b.md'), ctx.href('app', 'calendar'), ctx.href('app', 'nowhere'), ctx.href('nothing')])),
    h('button', { type: 'button', class: 'inside', onclick: () => { if (ctx.move('/apps/lone/two')) { text.value = ''; host.querySelector('h1').textContent = 'Moved'; } } }, 'inside'), list));
  ctx.guard(text, () => text.value !== '');
  const todo = await ctx.parts('todo');
  host.dataset.nobody = String(await ctx.parts('nobody'));
  await todo?.list(list, { list: 'mine' });
};`;

(async () => {
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  const ctx = await browser.newContext({ viewport: { width: 1200, height: 860 }, locale: 'ko-KR' });
  await mock.install(ctx);
  const page = await ctx.newPage();
  page.on('pageerror', (e) => errors.push(String(e)));
  let asked = [], stay = true;
  page.on('dialog', (d) => { asked.push(d.type()); return stay ? d.dismiss() : d.accept(); });
  const open = async (url, sel) => { stay = false; await page.goto(`${BASE}${url}`, { waitUntil: 'networkidle' }); await page.waitForSelector(sel); await sleep(150); asked = []; stay = true; };
  const at = () => new URL(page.url()).pathname;
  const fresh = (...apps) => { mock.reset(); mock.put('site', 'prefs', { apps }); };

  // ── something not yet saved, in an app of the site's own bundle and in one built by itself
  const ways = [
    ['머리글의 링크', () => page.click('header nav a[href="/calendar"]')],
    ['뒤로 가기', () => page.evaluate(() => history.back())],
    ['앱이 부르는 이동(go)', () => page.evaluate(async () => (await import('/auth/static/site.js')).go('/calendar'))],
  ];
  const lone = () => mock.addApp({ app: 'lone', module: '/apps/lone/app.js', paths: ['/apps/lone/', '/apps/lone/two'], files: { '/apps/lone/app.js': LONE } });
  const places = [
    ['노트', '/vault', async () => { await page.click('.note-head label.switch input'); await page.waitForSelector('textarea.editor'); return 'textarea.editor'; }, '.note-body'],
    ['샌드박스의 컨테이너', '/sandbox/new-container', async () => 'input[name=description]', '.policy-form'],
    ['따로 지은 앱', '/apps/lone/', async () => 'textarea[name=text]', '.known'],
  ];
  for (const [name, url, write, ready] of places) {
    fresh('calendar', 'vault', 'todo', 'refhandbook'); lone();
    for (const [way, leave] of ways) {
      await open('/todo', '.todo-nav');
      await page.evaluate(async (to) => (await import('/auth/static/site.js')).go(to), url);
      await page.waitForSelector(ready); await sleep(150);
      const field = await write();
      await page.fill(field, 'half written');
      await leave(); await sleep(500);
      step(`${name}: 쓰던 것이 있으면 ${way}에 한 번 묻고, 머물면 그대로다`, asked.join() === 'confirm' && at() === new URL(BASE + url).pathname && (await page.inputValue(field).catch(() => null)) === 'half written', `${asked.join()} ${at()}`);
    }
    asked = []; stay = false;
    await page.click('header nav a[href="/calendar"]'); await page.waitForSelector('.cal-head');
    step(`${name}: 버리고 가겠다고 하면 간다`, asked.join() === 'confirm' && at() === '/calendar', `${asked.join()} ${at()}`);
    asked = []; stay = true;
    await page.click('header nav a[href="/todo"]'); await page.waitForSelector('.todo-nav');
    step(`${name}: 떠난 뒤에는 그 페이지의 것을 다시 묻지 않는다`, asked.length === 0 && at() === '/todo', asked.join());
  }

  // ── an address of its own an app moves to in place
  await open('/apps/lone/', '.known');
  await page.fill('textarea[name=text]', 'half'); await page.click('button.inside'); await sleep(200);
  step('앱이 제 안에서 옮길 때(move)도 묻고, 머물면 주소가 그대로다', asked.join() === 'confirm' && at() === '/apps/lone/');
  asked = []; stay = false; await page.click('button.inside'); await sleep(200);
  step('버리면 주소가 바뀌고 페이지는 다시 그려지지 않는다', at() === '/apps/lone/two' && (await page.textContent('h1')) === 'Moved');
  await page.fill('textarea[name=text]', 'again'); asked = []; stay = true;
  await page.evaluate(() => history.back()); await sleep(400);
  step('그 뒤 뒤로 가기에 머물면 옮긴 주소에 있다', asked.join() === 'confirm' && at() === '/apps/lone/two', `${asked.join()} ${at()}`);
  asked = []; stay = false; await page.reload({ waitUntil: 'networkidle' });
  step('문서를 떠날 때(새로 고침)는 브라우저가 묻는다', asked.join() === 'beforeunload', asked.join());

  // ── the others' things, by their kind; their parts, drawn by them
  calendarMock.addTask({ text: '빌려 그린 할 일' });
  await open('/apps/lone/', '.lent .tasks');
  step('다른 앱의 것은 종류로 부르면 그 자리로 가는 링크다', (await page.getAttribute('.known a', 'href')) === '/projects/lab');
  step('아무 앱도 갖지 않은 종류는 이름만 선다', !(await page.$('.unknown a')) && (await page.textContent('.unknown')) === 'a thing');
  step('주소: 길의 조각마다 부호화하고, 앱의 자리도 같은 물음이며, 없으면 null', (await page.textContent('.addresses')) === JSON.stringify(['/vault/v1/Ideas/A%20b.md', '/calendar', null, null]), await page.textContent('.addresses'));
  step('할 일 앱의 목록을 빌려 그린다: 거기서 적으면 할 일이 된다', (await page.$$eval('.lent .tasks .text', (els) => els.map((e) => e.textContent))).includes('빌려 그린 할 일'));
  await page.fill('.lent input[name=task]', '여기서 적음'); await page.keyboard.press('Enter'); await sleep(400);
  const worn = () => page.$$eval('link[rel=stylesheet][href*="/apps/"]', (els) => els.map((e) => new URL(e.href).pathname));
  step('빌린 것은 제 앱의 옷을 입고 온다', await page.$eval('.lent ul.tasks li', (e) => getComputedStyle(e).display) === 'flex' && (await worn()).some((x) => x.startsWith('/apps/todo/')), JSON.stringify(await worn()));
  step('빌린 목록도 제 일을 한다', calendarMock.tasks().some((x) => x.text === '여기서 적음'));
  step('없는 앱의 부품은 null 이다', (await page.getAttribute('#main', 'data-nobody')) === 'null', await page.getAttribute('#main', 'data-nobody'));

  // ── a site without an app others name
  fresh('calendar', 'vault', 'projects', 'board');
  mock.without('todo');
  calendarMock.addTask({ text: '보이지 않을 것', due: mock.today() });
  calendarMock.addEvent({ summary: '회의', start: `${mock.today()}T03:00:00Z`, end: `${mock.today()}T04:00:00Z` });
  await open(`/calendar?d=${mock.today()}`, '.day-list');
  step('할 일 앱이 없는 캘린더: 일정은 그대로이고 할 일의 자리는 없다', !!(await page.$('.day-list')) && !(await page.$('.cal-tray-toggle')) && !(await page.$('.day-tasks')) && !(await page.textContent('#main')).includes('보이지 않을 것'));
  await open('/vault', '.note-body');
  step('할 일 앱이 없는 노트: 백링크는 있고 이어진 것은 없다', !!(await page.waitForSelector('.backlinks')) && !(await page.$('.joined')));
  await open('/projects/lab', '.project-todo, .grid');
  step('할 일 앱이 없는 프로젝트: 할 일은 없고 캘린더로 가는 문은 있다', !(await page.$('.project-todo')) && !!(await page.$('main a[href="/calendar"]')));
  fresh('calendar', 'todo', 'projects');
  mock.without('calendar', 'vault', 'files');
  await open('/projects/lab', '.project-todo');
  step('캘린더 · 노트 · 파일이 없는 프로젝트: 그리로 가는 문이 없다', !(await page.$('main a[href^="/calendar"], main a[href^="/vault"], main a[href^="/files"]')), await page.$$eval('main a', (els) => els.map((a) => a.getAttribute('href')).join(' ')));
  fresh('board');
  mock.without('projects');
  await open('/board', '.page-head .head-tools');
  step('프로젝트 앱이 없는 공개 보드: 프로젝트의 갈래가 없다', !(await page.$$eval('.segs button', (els) => els.map((b) => b.textContent))).includes('프로젝트'));

  // ── each app published by itself (docs/frame.md §1.10): a window open across a publication, and whose words are fetched
  const late = '**/apps/calendar/app.js', NEWER = `import { notInThisFrame } from '/auth/static/site.js';\nexport default () => notInThisFrame();`;
  const answer = (body) => (r) => r.fulfill({ status: 200, contentType: 'text/javascript', body });
  fresh('calendar', 'board');
  await open('/board', '.page-head .head-tools');
  await page.evaluate(() => { window.opened = 'before'; });
  await ctx.route(late, answer(NEWER), { times: 1 });
  await page.click('header nav a[href="/calendar"]');
  await page.waitForSelector('.cal-nav');
  step('열어 둔 창에 없는 것을 새 앱이 부르면, 그 주소를 문서로 다시 열어 그린다', at() === '/calendar' && await page.evaluate(() => window.opened === undefined));
  let times = 0;
  const never = (r) => { times += 1; return answer(NEWER)(r); };
  await ctx.route(late, never);
  await page.goto(`${BASE}/calendar`, { waitUntil: 'networkidle' });
  await sleep(400);
  step('새로 연 문서에서도 맞지 않으면 그렇다고 말하고, 되풀이해 열지 않는다', times === 1 && (await page.textContent('main')).includes('이 화면의 파일이 오지 않았습니다'), `${times}번`);
  await ctx.unroute(late, never);
  // what the window has had already: its own copy would draw, over the answers of the new site (portal-projects U64)
  const goes = async (to, sel) => { await page.evaluate(async (x) => (await import('/auth/static/site.js')).go(x), to); await page.waitForSelector(sel); await sleep(500); };
  const visits = async (published, file, type) => {  // there, away, `published` anew meanwhile, and there again: whether the window is the one that was open
    fresh('calendar', 'board');
    await open('/board', '.page-head .head-tools');
    await page.evaluate(() => { window.opened = 'before'; });
    await goes('/calendar', '.cal-nav'); await goes('/board', '.page-head .head-tools');
    const was = await page.evaluate(() => window.opened);
    const now = (r) => r.fulfill({ status: 200, contentType: type, body: `${fs.readFileSync(file, 'utf8')}\n` });
    if (published) await ctx.route(published, now);
    await goes('/calendar', '.cal-nav');
    const is = await page.evaluate(() => window.opened ?? 'anew');
    if (published) await ctx.unroute(published, now);
    return `${was} ${is}`;
  };
  const same = await visits();
  step('같은 판이면 다시 가도 문서를 새로 열지 않는다', same === 'before before', same);
  const app = await visits(late, path.join(__dirname, '../../apps/calendar/dist/app.js'), 'text/javascript');
  step('그 창이 이미 연 앱이 새로 나왔으면, 다시 갈 때 문서로 연다', app === 'before anew', app);
  const shell = await visits(`${BASE}/`, path.join(process.env.DIST_ROOT || path.join(__dirname, '../dist'), 'index.html'), 'text/html');
  step('사이트의 틀이 새로 나와도 그렇다', shell === 'before anew', shell);
  const read = async (lang) => {  // what of the site's scripts a visit to the board fetches, as text
    fresh('board'); mock.put('site', 'prefs', { apps: ['board', 'calendar'], lang });
    const got = [], hear = (r) => { if (/\/apps\/[\w-]+\/.*\.js$/.test(r.url())) got.push(r.text().catch(() => '')); };
    page.on('response', hear);
    await open('/board', '.page-head .head-tools');
    page.off('response', hear);
    return [(await Promise.all(got)).join('\n'), await page.textContent('h1')];
  };
  const [ko, h1ko] = await read('ko'), [en, h1en] = await read('en');
  step('한국어로 읽으면 영어 사전을 받지 않고, 영어로 읽으면 연 앱의 것만 받는다', h1ko === '공개 보드' && h1en === 'Public board' && !ko.includes('Search the board')
    && en.includes('Search the board') && !en.includes('Switch month and week views'), JSON.stringify([h1ko, h1en]));

  step('페이지 오류가 없다', errors.length === 0, errors.join(' | ').slice(0, 300));
  await browser.close();
  console.log(`between: ${lines.length} steps, failed: ${failed.length}`);
  console.log(lines.join('\n'));
  process.exit(failed.length ? 1 : 0);
})().catch((e) => { console.log(`between: ${lines.length} steps, failed: ${failed.length + 1}`); console.log(lines.join('\n')); console.log('FAIL exception — ' + String(e.stack || e).slice(0, 700)); process.exit(1); });
