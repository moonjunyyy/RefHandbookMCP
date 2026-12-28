// Apps that stand without an install (docs/apps.md; web/src/pages/offers.ts), in Chromium against the mock site: an administrator
// looks one over, tries it — asked first, for it runs as they are — and takes it; it is among the apps then as any is, with its
// page and its widget; the one before is put back, and it is taken down. A person hands one in from a folder, of which only what
// is built is sent, and from their sandbox. First line of the output: "offers: N steps, failed: M".
const { chromium } = require('playwright');
const fs = require('fs');
const os = require('os');
const path = require('path');
const mock = require('./mock');
const shelf = mock.of('site');

const BASE = mock.ORIGIN;
const lines = [], failed = [], errors = [];
const step = (name, ok, detail) => { lines.push(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' — ' + detail : ''}`); if (!ok) failed.push(name); };
// the app docs/apps.md shows whole: it is handed in and tried here, so what is written there runs
const SAMPLE = /```js\n(\/\/ app\.js[\s\S]*?)```/.exec(fs.readFileSync(path.join(__dirname, '../../docs/apps.md'), 'utf8'))[1];
const TOML = 'id = "plot"\nmodule = "app.js"\nbuild = "dist"\n';

(async () => {
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  const ctx = await browser.newContext({ viewport: { width: 1200, height: 860 }, locale: 'ko-KR' });
  await mock.install(ctx);
  const page = await ctx.newPage();
  page.setDefaultTimeout(8000);
  page.on('pageerror', (e) => errors.push(String(e)));
  mock.put('site', 'prefs', { apps: ['calendar'] });
  const open = async (url, sel) => { await page.goto(BASE + url, { waitUntil: 'networkidle' }); await page.waitForSelector(sel); };
  const text = (sel) => page.$eval(sel, (e) => e.innerText);
  const press = (name, where = 'main') => page.click(`${where} button:text-is("${name}")`);
  const toast = async () => { await page.waitForSelector('.toast'); return text('.toast'); };

  // an administrator looks one over
  await open('/apps', '.catalog');
  step('the apps say one waits, to who may take it', (await text('.page-head')).includes('낸 앱 (1)'), await text('.page-head'));
  step('what waits is not among the apps', !(await text('.catalog')).includes('실험 노트'));
  await page.click('.page-head a[href="/apps/offers"]');
  await page.waitForSelector('.item[data-app="lablog"]');
  step('it is first in the list, and says whose it is', (await page.$$eval('main .item', (e) => e.map((x) => x.dataset.app))).join() === 'lablog,paper' && (await text('.item[data-app="lablog"]')).includes('bob'));
  step('one sent back says why', (await text('.item[data-app="paper"]')).includes('까닭을 적어 주세요'));
  await page.click('.item[data-app="lablog"] a[href="/apps/offers/lablog"]');
  await page.waitForSelector('main table');
  const whole = await text('main');
  step('what its code calls is told by the app it is', /캘린더[\s\S]*\/calendar\/api\/v1\/events/.test(whole) && /사이트 밖[\s\S]*api\.crossref\.org/.test(whole), whole.slice(0, 200));

  // trying it: it runs as who opens it, so an administrator is asked before any of it does
  await page.click('main a:text-is("써 보기")');
  await page.waitForSelector('main button:text-is("열기")');
  step('an address alone runs nothing of another person\'s app', (await page.evaluate(() => window.ran)) === undefined && page.url().endsWith('/apps/lablog/~1/'));
  await press('열기');
  await page.waitForSelector('.lablog');
  step('tried, it is drawn at an address of its own', (await text('.lablog')) === '/apps/lablog/~1/', await text('.lablog'));

  // taking it
  await open('/apps/offers/lablog', 'main table');
  await press('승인');
  step('taken', (await toast()).includes('승인했습니다'));
  await page.click('.page-head a[href="/apps"]');
  await page.waitForSelector('.store-card[data-app="lablog"]');
  step('it is among the apps at once, with whose it is, and nothing waits', (await text('.store-card[data-app="lablog"]')).includes('bob') && !(await text('.page-head')).includes('('), await text('.page-head'));
  await press('추가', '.store-card[data-app="lablog"]');
  await page.waitForSelector('.my-app[data-app="lablog"]');
  await page.click('.my-app[data-app="lablog"] a');
  await page.waitForSelector('.lablog');
  step('added, it opens in the site as any app does', page.url() === `${BASE}/apps/lablog/` && (await page.$$('header')).length === 1);
  mock.put('site', 'prefs', { apps: ['calendar', 'lablog'], home: [{ app: 'lablog', widget: 'day' }] });
  await open('/', '.lablog-day');
  step('its widget is on the main page', (await text('.lablog-day')) === '오늘 셋');
  await open('/apps/lablog/~1/', 'main table');
  step('an address to try it by leads to what became of it', page.url().endsWith('/apps/offers/lablog'));

  // the next version, and the one before
  const [first] = shelf.apps().lablog.versions;
  shelf.apps().lablog.versions.unshift({ ...first, n: 2, state: 'offered', files: { ...first.files, 'app.js': `${first.files['app.js']}// 2`, 'extra.js': '1' } });
  await open('/apps/offers/lablog', 'main table');
  const files = await text('main table');
  step('of the next version, what changed', /app\.js\s+바뀜/.test(files) && /extra\.js\s+새 파일/.test(files), files);
  await press('돌려보내기');
  await page.waitForSelector('dialog[open]');
  await page.fill('dialog textarea', '글자가 작아요');
  await press('돌려보내기', 'dialog');
  step('sent back with the reason', (await toast()).includes('돌려보냈습니다') && shelf.apps().lablog.versions[0].why === '글자가 작아요');
  shelf.apps().lablog.versions[0].state = 'on';
  first.state = 'kept';
  await open('/apps/offers/lablog', 'main table');
  await press('앞의 판으로');
  await press('확인', 'dialog');
  await toast();
  step('the one before is put back', first.state === 'on');
  await open('/apps/offers/lablog', 'main table');
  await press('내리기');
  await press('내리기', 'dialog');
  await toast();
  await open('/apps', '.catalog');
  step('taken down, it is nowhere', !shelf.apps().lablog && !(await text('main')).includes('실험 노트'));

  // a person hands one in, from the folder it was built in
  shelf.admin(false);
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'plot-'));
  for (const [at, what] of Object.entries({ 'app.toml': TOML, 'dist/app.js': SAMPLE, 'dist/assets/x-1.js': '1', 'dist/app.js.map': '{}', 'dist/index.html': '<p>', 'src/app.ts': 'secret', 'node_modules/a/app.toml': 'id = "a"' })) {
    fs.mkdirSync(path.dirname(path.join(dir, at)), { recursive: true });
    fs.writeFileSync(path.join(dir, at), what);
  }
  await open('/apps/offers', 'main h1');
  step('who is no administrator sees their own', (await text('main')).includes('논문 서가') && !(await text('main')).includes('승인을 기다리는 앱'));
  const picking = page.waitForEvent('filechooser');
  await press('폴더 고르기');
  await (await picking).setFiles(dir);
  await page.waitForSelector('main button:text-is("내기")');
  step('it says what it found', (await text('main')).includes('파일 2개'), await text('main'));
  await page.fill('main input[maxlength="500"]', '그래프를 그립니다');
  await press('내기');
  await page.waitForSelector('main table');
  const plot = shelf.apps().plot;
  step('handed in: only what is built is sent', plot.versions[0].state === 'offered' && Object.keys(plot.versions[0].files).sort().join() === 'app.js,assets/x-1.js' && plot.versions[0].note === '그래프를 그립니다', JSON.stringify(Object.keys(plot.versions[0].files)));
  step('it may be tried by who made it, and taken only by another', (await page.$('main a:text-is("써 보기")')) !== null && (await page.$('main button:text-is("승인")')) === null);
  await page.click('main a:text-is("써 보기")');
  await page.waitForSelector('main h1:text-is("실험 일지")');
  step('who made it is asked nothing', page.url().endsWith('/apps/plot/~1/'));
  await page.fill('main input', '시료 셋을 재었다');
  await page.press('main input', 'Enter');
  await page.waitForSelector('main li:text-is("시료 셋을 재었다")');
  step('the app the documents show runs as it is written, and keeps what is made in it', JSON.stringify(mock.get('plot', 'days')) === '["시료 셋을 재었다"]' && page.url().endsWith('/apps/plot/~1/'));

  // what cannot be handed in is said where it was picked
  fs.writeFileSync(path.join(dir, 'app.toml'), `${TOML}[service]\nname = "x"\n`);
  fs.appendFileSync(path.join(dir, 'app.toml'), 'service = 1\n');
  await open('/apps/offers', 'main h1');
  const again = page.waitForEvent('filechooser');
  await press('폴더 고르기');
  await (await again).setFiles(dir);
  await page.waitForSelector('main button:text-is("내기")');
  await press('내기');
  step('what an install is for is said', (await toast()).includes('설치해야 합니다'));
  fs.rmSync(path.join(dir, 'app.toml'));
  const none = page.waitForEvent('filechooser');
  await press('폴더 고르기');
  await (await none).setFiles(dir);
  await page.waitForSelector('main .flash.error');
  step('a folder without app.toml is told', (await text('main .flash.error')).includes('app.toml'));

  // from the sandbox, where a model built it: a link may name the folder
  const sent = { '/work/plot': [['app.toml', 'file'], ['dist', 'dir'], ['src', 'dir']], '/work/plot/dist': [['app.js', 'file']] };
  await ctx.route(`${BASE}/agents/api/v1/places`, (r) => r.fulfill({ json: { places: [{ id: 'work', where: '/work' }] } }));
  await ctx.route(`${BASE}/agents/api/v1/files?**`, (r) => r.fulfill({ json: { entries: sent[`/work/${new URL(r.request().url()).searchParams.get('path')}`].map(([name, kind]) => ({ name, kind })) } }));
  let turned = 0;  // the site turns one away that asks too fast: it is asked again
  await ctx.route(`${BASE}/agents/api/v1/files/download?**`, (r) => turned++ === 1 ? r.fulfill({ status: 503, body: '' }) : r.fulfill({ body: r.request().url().includes('toml') ? TOML : 'export default () => {}' }));
  await open('/apps/offers?from=/work/plot', 'main button:text-is("내기")');
  await press('내기');
  await page.waitForSelector('main table');
  step('from a folder of the sandbox', shelf.apps().plot.versions[0].n === 2 && Object.keys(shelf.apps().plot.versions[0].files).join() === 'app.js');

  step('no errors on the pages', errors.length === 0, errors.join(' | ').slice(0, 300));
  console.log(`offers: ${lines.length} steps, failed: ${failed.length}`);
  for (const l of lines) console.log(l);
  await browser.close();
  process.exit(failed.length ? 1 : 0);
})().catch((e) => { console.log(`offers: stopped\nFAIL ${e}\n${lines.join('\n')}`); process.exit(1); });
