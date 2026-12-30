// Every page of the site as the sweeps open it (fluid.js, rhythm.js): its path and what it shows once it is drawn; the
// sign-in's pages are the server's, rendered by fluid-pages.py into out/ and served from there.
const mock = require('./mock');
const calendarMock = mock.of('calendar');

const PAGES = [['/', '.widgets'], ['/apps', '.catalog .store-card .app-tools'], ['/app/calendar', '.page-head .app-icon'],
               ['/app/smb', '.addresses'], ['/settings', '.value'], ...mock.pages(),
               ['/apps/wordgen/', '.wordgen .wg-card'], ['/apps/wordgen/?tab=draft', '.wordgen textarea:enabled'], ['/apps/wordgen/?tab=dictionary', '.wordgen .wg-words-list li'],
               ['/auth/login', 'section.card form'], ['/auth/device', 'section.card'], ['/auth/devices', 'section.card'], ['/auth/logout', 'section.card']];
if (process.env.ONLY) PAGES.splice(0, PAGES.length, ...PAGES.filter(([p]) => new RegExp(process.env.ONLY).test(p)));  // ONLY=/mail: the pages one is at work on
const SERVER = { '/auth/login': 'login', '/auth/device': 'device', '/auth/devices': 'devices', '/auth/logout': 'logout' };
const APPS = ['refhandbook', 'today', 'calendar', 'todo', 'vault', 'projects', 'wordgen', 'eq-sandbox', 'smb', 'photos'];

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
  mock.without('agents');  // the site has one card for them, MCP: with a second the pages under /agents would show its tabs, which nobody sees
  mock.addCard({ id: 'refhandbook', title: 'MCP', description: '', about: '', tags: [], code: '', icon: '📘', href: '/handbook', optional: true, widgets: [],
    links: [['지식 그래프', '/handbook'], ['승인', '/approvals'], ['샌드박스', '/sandbox'], ['샌드박스 파일', '/agents/files'], ['에이전트 실행', '/agents/'], ['프리셋', '/agents/presets'], ['API 키', '/agents/keys']].map(([label, href]) => ({ label, href })) });
  mock.addCard({ id: 'budget', title: '가계부', description: '', about: '', tags: [], code: '', icon: '💰', href: '/budget', optional: true, links: [{ label: '가계부', href: '/budget' }], widgets: [] });
  mock.addCard({ id: 'mail', title: '메일', description: '', about: '', tags: [], code: '', icon: '✉️', href: '/mail', optional: true, links: [{ label: '메일', href: '/mail' }, { label: '받을 것', href: '/mail/rules' }, { label: '메일함', href: '/mail/boxes' }], widgets: [] });
  mock.of('refhandbook').approvals().asks = [{ id: 1, text: '두 갈래 가운데 어느 쪽으로 할까요? 앞의 것은 빠르고, 뒤의 것은 나중에 넓히기 쉽습니다.', asked: 1765000000 }, { id: 2, text: '이름은 무엇으로 할까요?', asked: 1765000000 }];
  await ctx.addInitScript(() => { try { if (location.pathname === '/calendar') localStorage.setItem('cal.tray', location.search.includes('v=week') ? '1' : ''); } catch { /* off */ } });  // the week with the to-dos beside it
  calendarMock.addTask({ text: '학회 초록을 마무리하고 그림 두 개를 다시 그려서 공저자에게 돌리기', day: mock.today(), due: mock.today(), est: 90, star: true, note: '분량 두 쪽', rrule: 'FREQ=WEEKLY' });  // t1: a long one with everything on it
  calendarMock.addTask({ text: '참고문헌', parent: 't1' });
  calendarMock.addTask({ text: '서버 점검', group: 'lab', by: 'bob', assignee: 'tester', due: '2026-01-02' });
  return ctx;
}

module.exports = { PAGES, SERVER, APPS, context, BASE: mock.ORIGIN };
