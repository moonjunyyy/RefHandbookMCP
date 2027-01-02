// What the site tells its people of when it is not open (docs/notices.md), in Chromium against the mock site: this browser is turned
// on by a press and off again, what is told and where is chosen in the settings, what is settled is put away when the site is looked
// at, and signing out ends it. The browser's half of the Push API is stood in for here — no browser of a test is given a push
// service — and the worker itself (src/portal/static/push.js) is run as it is, with what a browser would hand it.
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { run } = require('./kit');
const STATIC = process.env.STATIC_ROOT;
const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1';

/** The browser's half: one registration, whose subscription and notifications the page's own storage keeps over a reload. */
function browser({ permission, answer }) {
  const kept = (k, v) => (v === undefined ? JSON.parse(localStorage.getItem(`fake-${k}`) ?? 'null') : localStorage.setItem(`fake-${k}`, JSON.stringify(v)));
  const sub = (n) => n && ({ options: { applicationServerKey: new Uint8Array(kept('key') ?? []).buffer }, endpoint: `https://fcm.googleapis.com/fcm/send/${n}`, toJSON: () => ({ endpoint: `https://fcm.googleapis.com/fcm/send/${n}`, expirationTime: null, keys: { p256dh: 'P', auth: 'A' } }),
    unsubscribe: async () => { kept('sub', null); return true; } });
  const reg = { active: {}, pushManager: {
    getSubscription: async () => sub(kept('sub')) || null,
    subscribe: async (o) => { window.asked = { visible: o.userVisibleOnly, key: o.applicationServerKey.length }; kept('key', [...o.applicationServerKey]); kept('sub', (kept('count') ?? 0) + 1); kept('count', kept('sub')); return sub(kept('sub')); } },
  getNotifications: async () => (kept('up') ?? []).map((n) => ({ ...n, close: () => kept('up', (kept('up') ?? []).filter((x) => x.id !== n.id)) })) };
  Object.defineProperty(navigator, 'serviceWorker', { configurable: true, value: {
    register: async (at, o) => { kept('reg', [at, o.scope]); return reg; }, getRegistration: async (at) => (kept('reg')?.[1] === new URL(at, location.href).pathname ? reg : undefined) } });
  window.PushManager = function PushManager() {};
  window.Notification = { get permission() { return kept('permission') ?? permission; }, requestPermission: async () => { kept('permission', answer); return answer; } };
}

/** The worker, given an event: what it shows, and where a press leads. */
async function worker() {
  const on = {}, shown = [], opened = [], focused = [];
  const self = { location: new URL('https://site.example/auth/static/push.js'), addEventListener: (k, f) => { on[k] = f; }, skipWaiting: () => {},
    registration: { showNotification: async (title, o) => { shown.push({ title, ...o }); } },
    clients: { windows: [], matchAll: async () => self.clients.windows, openWindow: async (u) => { opened.push(u); } } };
  vm.runInNewContext(fs.readFileSync(path.join(STATIC, 'push.js'), 'utf8'), { self, URL });
  const give = async (kind, ev) => { let wait; on[kind]({ ...ev, waitUntil: (p) => { wait = p; } }); await wait; };
  return { self, shown, opened, focused, push: (data) => give('push', { data: { json: () => JSON.parse(data) } }), press: (data) => give('notificationclick', { notification: { data, close: () => {} } }) };
}

run('notices', async ({ ctx, page, step, open, texts, mock, sleep, shot, provoke, watch }) => {
  const shelf = mock.of('site'), press = (name, where = '#notices') => page.click(`${where} button:text-is("${name}")`);
  const toast = async () => { await page.waitForSelector('.toast'); const s = await page.$eval('.toast:last-child', (e) => e.innerText); await page.evaluate(() => document.querySelectorAll('.toast').forEach((t) => t.remove())); return s; };
  const up = (list) => page.evaluate((x) => localStorage.setItem('fake-up', JSON.stringify(x)), list), still = () => page.evaluate(() => JSON.parse(localStorage.getItem('fake-up') ?? '[]').map((n) => n.id).join());

  // ── a browser that can do nothing of the kind ──
  await open('/settings', '#notices');
  step('a browser without push says so, and has no button', (await texts('#notices .empty')).join() === '이 브라우저는 알림을 받지 못합니다.' && !(await texts('#notices button')).includes('알림 받기'), (await texts('#notices .empty')).join());
  step('what is told and the other devices are there all the same', (await texts('#notices [data-kind] .switch')).join() === '답을 기다리는 것 MCP' && (await texts('#notices [data-device] b')).join() === 'Safari · iPhone');
  const phone = await (await ctx.browser().newContext({ viewport: { width: 390, height: 844 }, userAgent: IPHONE, locale: 'ko-KR' }));
  await mock.install(phone);
  const p2 = await phone.newPage(); watch(p2);
  await p2.goto(`${mock.ORIGIN}/settings#notices`, { waitUntil: 'networkidle' }); await p2.waitForSelector('#notices .empty');
  step('an iPhone is told how: on the home screen', /홈 화면에 추가/.test(await p2.$eval('#notices .empty', (e) => e.innerText)));
  await phone.close();

  // ── one that can ──
  await ctx.addInitScript(browser, { permission: 'default', answer: 'denied' });
  shelf.told().devices = [];
  await open('/settings', '#notices button');
  step('with no device there is one button and nothing to choose', (await texts('#notices button')).join() === '알림 받기' && (await page.$$('#notices [data-kind]')).length === 0, (await texts('#notices button')).join());
  await press('알림 받기');
  await page.waitForSelector('#notices .empty');
  step('a no to the browser is said, with the way back', /막아 두었습니다/.test((await texts('#notices .empty')).join()) && shelf.told().devices.length === 0);
  await page.evaluate(() => localStorage.clear());
  await ctx.addInitScript(browser, { permission: 'default', answer: 'granted' });
  await open('/settings', '#notices button');
  await press('알림 받기');
  step('a press turns it on', /알림을 받습니다/.test(await toast()));
  await page.waitForSelector('#notices [data-device]');
  const d = shelf.told().devices[0];
  step('the site is given the address and the keys, for the key it gave', d.gives.endpoint.endsWith('/send/1') && d.gives.keys.auth === 'A' && JSON.stringify(await page.evaluate(() => window.asked)) === '{"visible":true,"key":65}', JSON.stringify(d.gives));
  step('the worker has its own folder and no page', (await page.evaluate(() => localStorage.getItem('fake-reg'))) === '["/auth/static/push.js","/auth/static/"]');
  step('the device is this one, and the button is gone', (await texts('#notices [data-device] .tag')).join() === '이 기기' && !(await texts('#notices button')).includes('알림 받기'));
  await shot('on');
  await page.locator('#notices').screenshot({ path: path.join(__dirname, 'out', 'notices-desk.png') });
  await page.setViewportSize({ width: 360, height: 800 });
  await page.locator('#notices').screenshot({ path: path.join(__dirname, 'out', 'notices-phone.png') });
  step('on a phone it is no wider than the page', await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.setViewportSize({ width: 1280, height: 860 });

  // what is told, and how much of it
  await page.click('#notices [data-kind="refhandbook.waits"] input');
  await page.click('#notices [data-device] input');
  await sleep(200);
  step('a kind is turned off, and a device told no more than how many', shelf.told().kinds[0].on === false && shelf.told().devices[0].bare === true);
  await press('시험');
  step('one is tried', /보냈습니다/.test(await toast()) && /마지막 알림/.test((await texts('#notices [data-device] .item-head')).join()));
  shelf.told().devices[0].failed = '403 BadJwtToken';
  await open('/settings#notices', '#notices [data-device]');
  step('one that did not go through says why', /403 BadJwtToken/.test((await texts('#notices .reason')).join()));
  step('the address leads to it', await page.$eval('#notices', (e) => e.getBoundingClientRect().top < innerHeight));

  // ── what is settled ──
  await up([{ id: 'a', data: { tag: 'refhandbook.waits', ids: ['ask:1', 'ask:2'] } }, { id: 'b', data: { tag: 'refhandbook.waits', ids: ['ask:3'] } }, { id: 'c', data: { tag: '', ids: [] } }]);
  shelf.told().standing = { 'refhandbook.waits': ['ask:2'] };
  const before = shelf.asked().length;
  await open('/apps', '.catalog');
  step('what was answered anywhere is put away when the site is opened, and the rest stands', (await still()) === 'a,c', await still());
  step('a browser that is as it was is not told of again', shelf.asked().slice(before).join() === '', shelf.asked().slice(before).join());
  shelf.told().standing = {};
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  await sleep(200);
  step('and when it is looked at again', (await still()) === 'c');

  // ── its address changes; it is taken off elsewhere ──
  await page.evaluate(() => localStorage.setItem('fake-sub', '7'));
  await open('/apps', '.catalog');
  step('another address of the same browser is the same device', shelf.told().devices.length === 1 && shelf.told().devices[0].gives.endpoint.endsWith('/send/7'));
  shelf.told().devices = [];
  await page.evaluate(() => { const h = JSON.parse(localStorage.getItem('push-device')); localStorage.setItem('push-device', JSON.stringify({ ...h, at: 0 })); });
  provoke(404);
  await open('/apps', '.catalog');
  await sleep(200);
  provoke(0);
  step('one taken off on another device is off here, and does not come back', (await page.evaluate(() => [localStorage.getItem('fake-sub'), localStorage.getItem('push-device')].join())) === 'null,' && shelf.told().devices.length === 0);

  // ── the site's key is another than it was ──
  await open('/settings', '#notices button');
  await press('알림 받기'); await toast(); await page.waitForSelector('#notices [data-device]');
  await page.evaluate(() => { localStorage.setItem('fake-key', '[1,2,3]'); const h = JSON.parse(localStorage.getItem('push-device')); localStorage.setItem('push-device', JSON.stringify({ ...h, at: 0 })); });
  const was = shelf.told().devices[0].gives.endpoint;
  await open('/apps', '.catalog'); await sleep(200);
  step('a browser registered for a key the site had before registers for this one', shelf.told().devices.length === 1 && shelf.told().devices[0].gives.endpoint !== was && (await page.evaluate(() => JSON.parse(localStorage.getItem('fake-key')).length)) === 65);
  await page.evaluate(() => localStorage.setItem('fake-sub', 'null')); shelf.told().devices = []; await page.evaluate(() => localStorage.removeItem('push-device'));

  // ── off, and signing out ──
  await open('/settings', '#notices button');
  await press('알림 받기'); await toast(); await page.waitForSelector('#notices [data-device]');
  await press('끄기');
  step('it is turned off here', /껐습니다/.test(await toast()) && shelf.told().devices.length === 0 && (await page.evaluate(() => localStorage.getItem('fake-sub'))) === 'null');
  await page.waitForSelector('#notices button:text-is("알림 받기")');
  await press('알림 받기'); await toast(); await page.waitForSelector('#notices [data-device]');
  let out = 0;
  await ctx.route('**/auth/logout', (r) => { if (r.request().method() === 'POST') { out += 1; return r.fulfill({ status: 200, contentType: 'text/html', body: '<p id="out">나갔습니다</p>' }); }
    return r.fulfill({ status: 200, contentType: 'text/html', body: '<form method="post" action="/auth/logout" data-leave><button>로그아웃</button></form><script type="module" src="/auth/static/leave.js"></script>' }); });
  await up([{ id: 'a', data: { tag: 'refhandbook.waits', ids: ['ask:9'] } }]);
  await open('/auth/logout', 'form');
  await page.click('button');
  await page.waitForSelector('#out');
  step('signing out ends it first: the device, the subscription and what was up', out === 1 && shelf.told().devices.length === 0 && (await page.evaluate(() => ['sub', 'up'].map((k) => localStorage.getItem(`fake-${k}`)).join())) === 'null,[]');

  // ── the worker ──
  const w = await worker();
  await w.push(JSON.stringify({ web_push: 8030, notification: { title: '답을 기다리는 것', body: '물음', navigate: 'https://site.example/approvals', tag: 'refhandbook.waits', renotify: true, icon: 'i', data: { tag: 'refhandbook.waits', ids: ['ask:1'] } } }));
  step('the worker shows what came', JSON.stringify(w.shown[0]) === JSON.stringify({ title: '답을 기다리는 것', body: '물음', tag: 'refhandbook.waits', renotify: true, icon: 'i', data: { tag: 'refhandbook.waits', ids: ['ask:1'], navigate: 'https://site.example/approvals' } }), JSON.stringify(w.shown[0]));
  await w.push('not json');
  step('something is shown whatever comes', w.shown[1].title === 'site.example');
  await w.press({ navigate: 'https://site.example/approvals' });
  w.self.clients.windows = [{ url: 'https://site.example/approvals', focus: async () => { w.focused.push(1); } }];
  await w.press({ navigate: 'https://site.example/approvals' });
  await w.press({ navigate: 'https://evil.example/' });
  step('a press opens its page, or goes to the window that has it, and nowhere outside', w.opened.join() === 'https://site.example/approvals' && w.focused.length === 1, w.opened.join());
}, { apps: ['calendar'], prefs: { guides: ['settings:1', 'apps:1', 'home:1'] } });
