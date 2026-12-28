// Every page of the site as the sweeps open it (fluid.js, rhythm.js): its path and what it shows once it is drawn; the
// sign-in's pages are the server's, rendered by fluid-pages.py into out/ and served from there.
const mock = require('./mock');
const calendarMock = mock.of('calendar');

const PAGES = [['/', '.widgets'], ['/apps', '.catalog .store-card .app-tools'], ['/app/calendar', '.store-head'],
               ['/app/smb', '.addresses'], ['/settings', '.value'], ...mock.pages(),
               ['/apps/wordgen/', '.wordgen .wg-card'], ['/apps/wordgen/?tab=draft', '.wordgen textarea:enabled'], ['/apps/wordgen/?tab=dictionary', '.wordgen .wg-words-list li'],
               ['/auth/login', 'section.card form'], ['/auth/device', 'section.card'], ['/auth/devices', 'section.card'], ['/auth/logout', 'section.card']];
const SERVER = { '/auth/login': 'login', '/auth/device': 'device', '/auth/devices': 'devices', '/auth/logout': 'logout' };
const APPS = ['refhandbook', 'calendar', 'todo', 'vault', 'projects', 'wordgen', 'eq-sandbox', 'smb', 'photos'];

/** A context with the mock site: a mouse, or a finger (touch, a phone's agent). */
async function context(browser, finger, width) {
  const ctx = await browser.newContext({ viewport: { width, height: 900 }, locale: 'ko-KR', ...(finger ? { hasTouch: true, isMobile: true } : {}) });
  await mock.install(ctx);
  await ctx.route(/\/auth\/(login|device|devices|logout)(\?.*)?$/, (route) => {
    const page = SERVER[new URL(route.request().url()).pathname];
    return route.fulfill({ path: `${__dirname}/out/sso-${page}.html`, contentType: 'text/html' });
  });
  mock.reset();
  mock.put('site', 'prefs', { apps: APPS });
  await ctx.addInitScript(() => { try { if (location.pathname === '/calendar') localStorage.setItem('cal.tray', location.search.includes('v=week') ? '1' : ''); } catch { /* off */ } });  // the week with the to-dos beside it
  calendarMock.addTask({ text: '학회 초록을 마무리하고 그림 두 개를 다시 그려서 공저자에게 돌리기', day: mock.today(), due: mock.today(), est: 90, star: true, note: '분량 두 쪽', rrule: 'FREQ=WEEKLY' });  // t1: a long one with everything on it
  calendarMock.addTask({ text: '참고문헌', parent: 't1' });
  calendarMock.addTask({ text: '서버 점검', group: 'lab', by: 'bob', assignee: 'tester', due: '2026-01-02' });
  return ctx;
}

module.exports = { PAGES, SERVER, APPS, context, BASE: mock.ORIGIN };
