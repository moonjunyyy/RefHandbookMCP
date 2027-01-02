// The mock site as a Playwright route (no socket: the sandbox forbids listening): the sign-in's frame
// (/auth/api/v1/me, with the theme from the cookie as sso.py does), its static files (the real ones from
// src/portal/static), the shell (web/dist) at every page path, the build of each app, and each person's store
// (/apps/<id>/api/store, the real service's shapes). What an app's service answers is said in the app's folder
// (apps/<id>/e2e/site.js), in memory and in the real service's shapes; a test reaches it by mock.of('<id>').
const fs = require('fs');
const path = require('path');
const { json, body } = require('./serve');

const ORIGIN = 'http://mock.local';
const STATIC = process.env.STATIC_ROOT;   // src/portal/static
const DIST = process.env.DIST_ROOT;       // web/dist
const EQ = process.env.EQ_ROOT;           // eq-sandbox public/ (widget.js)
const TYPES = { '.wasm': 'application/wasm', '.json': 'application/json; charset=utf-8', '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
                '.woff2': 'font/woff2', '.woff': 'font/woff', '.ttf': 'font/ttf' };

// what the site's files declare (run.sh: site-json.py reads them with portal/declared.py), so the mock never says of an app what the
// site does not: the apps' pages as /me carries them, which are the paths nginx answers with the shell
const SITE = JSON.parse(process.env.SITE_JSON);
const DECLARED = SITE.apps;
const W = (app) => DECLARED.find((x) => x.app === app).widgets;
// a widget's settings as /me carries them ([ask] of its app's app.toml)
const P_CAL = { id: 'calendar', label: '캘린더', default: '', from: { path: '/calendar/api/v1/calendars', list: 'calendars', value: 'id', label: 'name' }, all: '모든 캘린더' };
const P_DAYS = { id: 'days', label: '기간', default: '7', choices: [{ value: '3', label: '3일' }, { value: '7', label: '7일' }, { value: '14', label: '14일' }] };
const P_FORM_UP = { id: 'form', label: '모양', default: 'both', choices: [{ value: 'both', label: '띠와 목록' }, { value: 'list', label: '목록만' }, { value: 'strip', label: '띠만' }] };
const P_FORM_RECENT = { id: 'form', label: '모양', default: 'both', choices: [{ value: 'both', label: '흐름과 목록' }, { value: 'list', label: '목록만' }] };
const P_VAULT = { id: 'vault', label: '볼트', default: '', from: { path: '/vault/api/v1/vaults', list: 'vaults', value: 'id', label: 'name' }, all: '첫 볼트' };
const CARDS = [
  { id: 'account', reports: { post: '/board/api/v1/reports', page: '/board?view=report' }, title: '계정', description: '내 프로필과 비밀번호', about: '프로필과 비밀번호를 고칩니다.', tags: [], code: '', icon: '👤', href: '/account/', optional: false,
    links: [{ label: '내 계정', href: '/account/' }, { label: '사용자 관리', href: '/account/admin/users' }], widgets: [] },
  { id: 'projects', title: '프로젝트', description: '함께 쓰는 그룹', about: '프로젝트는 사람들이 직접 만드는 그룹입니다.', tags: ['자료'], code: '', icon: '🧩', href: '/projects', optional: true, default: true,
    links: [{ label: '프로젝트', href: '/projects' }], widgets: [{ id: 'mine', title: '내 프로젝트', description: '내가 든 프로젝트와 그 캘린더로 바로', href: W('projects'), size: '1x2' }] },
  { id: 'calendar', title: '캘린더', description: '내 일정과 프로젝트 일정을 한 달력에', about: '내 캘린더와 프로젝트의 캘린더를 한 달력에 겹쳐 봅니다. 구독 주소를 폰에 넣을 수 있습니다.', tags: ['일정'], code: '', icon: '📅', href: '/calendar', optional: true, default: true,
    links: [{ label: '캘린더', href: '/calendar' }], widgets: [{ id: 'today', params: [P_CAL], title: '오늘', description: '오늘의 일정과 마감인 할 일 — 넓은 칸', href: W('calendar'), size: '2x1' }, { id: 'upcoming', params: [P_DAYS, P_CAL, P_FORM_UP], title: '다가오는 일', description: '앞으로 7일의 일정', href: W('calendar'), size: '1x2' },
             { id: 'month', params: [P_CAL], title: '이번 달', description: '한 달을 한눈에', href: W('calendar'), size: '2x2' }] },
  { id: 'todo', title: '할 일', description: '오늘 할 것과 앞으로 할 것, 내 것과 프로젝트의 것', about: '할 날과 기한을 따로 적고, 캘린더에 그 일을 할 시간을 잡습니다.', tags: ['일정'], code: '', icon: '☑️', href: '/todo', optional: true, default: true,
    links: [{ label: '할 일', href: '/todo' }], widgets: [{ id: 'tasks', was: 'calendar/tasks', title: '할 일', description: '체크리스트 — 홈에서 바로 적고, 끝나면 체크', href: W('todo'), size: '1x2' },
             { id: 'late', title: '밀린 것', description: '기한이 지난 할 일 — 늦은 날수만큼 긴 막대', href: W('todo'), size: '1x1' }] },
  { id: 'vault', title: '노트', description: 'Obsidian 볼트를 브라우저에서', about: '내 저장소의 마크다운 볼트를 읽고 고칩니다. 검색, 백링크, 최근 노트.', tags: ['글쓰기', '연구'], code: '', icon: '📝', href: '/vault', optional: true, default: true,
    links: [{ label: '노트', href: '/vault' }], widgets: [{ id: 'recent', params: [P_VAULT, P_FORM_RECENT], title: '최근 노트', description: '마지막으로 고친 노트 다섯', href: W('vault'), size: '1x2' },
                                                          { id: 'tags', params: [P_VAULT], title: '태그', description: '볼트의 태그', href: W('vault'), size: '1x2' }, { id: 'home', title: 'Home', description: '볼트의 Home 노트를 그대로 — 큰 칸', href: W('vault'), size: '2x2' }] },
  { id: 'eq-sandbox', title: '수학 샌드박스', description: '수식을 블록처럼 뒤집고 옮기는 작업판', about: '방정식의 항을 끌어 옮기고 뒤집어 정리합니다.', tags: ['연구', '도구'], code: '', icon: '🧮', href: '/apps/eq-sandbox/', optional: true,
    links: [{ label: '열기', href: '/apps/eq-sandbox/' }], widgets: [{ id: 'boards', title: '최근 작업판', description: '최근에 연 작업판으로 바로', href: '/apps/eq-sandbox/widget.js', size: '1x1' }] },
  { id: 'wordgen', title: '글타래', description: '소설을 위한 키워드와 집필 메모', about: '무작위 키워드로 이야기를 틔웁니다.', tags: ['글쓰기'], code: '', icon: '✍️', href: '/apps/wordgen/', optional: true,
    links: [{ label: '열기', href: '/apps/wordgen/' }], widgets: [] },
  { id: 'smb', title: 'SMB 저장소', description: '내 저장소를 탐색기나 Finder 에 붙이는 주소', tags: ['자료'], icon: '🗄️', href: '', optional: true, links: [], widgets: [],
    about: "저장소를 탐색기, Finder, 파일 관리자에 붙입니다. 포트는 표준(445)이 아닌 38445 입니다.",
    code: [{ label: "Windows — 처음 한 번, 명령 프롬프트에 (Windows 11 24H2 이상)", value: 'net use \\\\samba.example.org\\{user} /TCPPORT:38445' },
           { label: "Windows — 그다음부터, 탐색기 주소창에", value: '\\\\samba.example.org\\{user}' },
           { label: "macOS — Finder 의 '서버에 연결'에 · Linux — 파일 관리자 주소창에", value: 'smb://samba.example.org:38445/{user}' }] },
  { id: 'agents', title: '에이전트', description: '내 API 키로 돌리는 에이전트 팀과 샌드박스', about: '에이전트 팀을 실행합니다.', tags: ['AI', '도구'], code: '', icon: '🤖', href: '/agents/', optional: true,
    links: [{ label: '에이전트 실행', href: '/agents/' }, { label: '승인', href: '/approvals' }, { label: '샌드박스', href: '/sandbox' }, { label: '프리셋', href: '/agents/presets' }, { label: '파일', href: '/agents/files' }], widgets: [] },
];
const store = Object.fromEntries(DECLARED.filter((x) => x.storage).map((x) => [x.app, new Map()]));  // each app's own, for the person
// what each app says of itself for the mock: its service's answers, its pages, its guides
const APPS = Object.fromEntries(DECLARED.map((x) => [x.app, path.join(x.folder, 'e2e', 'site.js')]).filter(([, at]) => fs.existsSync(at)).map(([app, at]) => [app, require(at)]));
// where each build is that is not the site's own: what the app's file says, but for the two that are built elsewhere
const BUILT = { ...Object.fromEntries(DECLARED.filter((x) => x.build && x.app !== 'site').map((x) => [x.app, x.build])),
                'eq-sandbox': EQ, ...(process.env.WORDGEN_ROOT ? { wordgen: process.env.WORDGEN_ROOT } : {}) };
// the equations' build is in a repository of its own (EQ_ROOT): without its module the app's page here is a bare document
const EQ_MODULE = require('fs').existsSync(require('path').join(EQ, 'app.js'));
const PAGES = DECLARED.filter((x) => x.module && (x.app !== 'eq-sandbox' || EQ_MODULE));
let gone = new Set();   // apps this site is without (mock.without)
let added = new Map();  // apps of a build of their own (mock.addApp): id -> {app, module, paths, kinds, provides, card, files}
const here = () => [...PAGES.filter((x) => !gone.has(x.app)), ...added.values()];
const shell = (p) => [...DECLARED.filter((x) => x.app === 'site'), ...here()].some((x) => x.paths.some((d) => (d !== '/' && d.endsWith('/') ? p.startsWith(d) && !p.startsWith('/apps/') || p === d : p === d)));
// the sizes a cell may have, in the grid's units — GRID of them make a cell's side (portal/site.py SIZES and GRID, as /me carries them)
const GRID = 2;
const SIZES = [{ id: 'icon', cols: 1, rows: 1 }, ...[1, 2, 3, 4].flatMap((r) => [1, 2, 3, 4].map((c) => ({ id: `${c}x${r}`, cols: c * GRID, rows: r * GRID })))];
// the look's choices (deploy/look.toml, as /me carries them)
const GUIDES = ['home', 'apps', 'settings', 'wordgen', ...Object.values(APPS).flatMap((x) => x.guides ?? [])].map(id => id + ':1');
const LOOK = SITE.look;
let extraCards = [];
let uid = 'tester';

function reset() {
  for (const s of Object.values(store)) s.clear();
  for (const x of Object.values(APPS)) x.reset?.();
  extraCards = [];
  gone = new Set();
  added = new Map();
  uid = 'tester';
}
reset();

const file = (route, root, rel) => {
  const p = path.join(root, rel);
  if (!p.startsWith(root) || !fs.existsSync(p) || fs.statSync(p).isDirectory()) return route.fulfill({ status: 404, body: 'not found' });
  return route.fulfill({ status: 200, contentType: TYPES[path.extname(p)] || 'application/octet-stream', body: fs.readFileSync(p) });
};
const cookie = (req, name) => (new RegExp(`(?:^|; )${name}=([^;]*)`).exec(req.headers().cookie || '') || [])[1];

// what a page says of the public side to someone who is not signed in (portal/site.py for_anyone)
const OPEN = [{ id: 'blog', title: '블로그', icon: '🖋️', href: 'https://blog.m00nny.kr/' }, { id: 'eq-sandbox', title: '수학 샌드박스', icon: '🧮', href: 'https://blog.m00nny.kr/apps/eq-sandbox/' }];

async function handle(route) {
  const req = route.request();
  const url = new URL(req.url());
  const p = url.pathname;
  const q = url.searchParams;
  if (p === '/e2e/look.png') {  // an image to put under the page (the look's image): one pixel
    return route.fulfill({ status: 200, contentType: 'image/png', body: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=', 'base64') });
  }
  if (p === '/auth/api/v1/me') {
    const theme = ['light', 'dark'].includes(cookie(req, 'theme')) ? cookie(req, 'theme') : 'auto';
    return json(route, 200, { uid, title: '모의 사이트', signin: '/auth', portal: '/account', lang: 'ko', theme, frame: 1, version: '0.12.0', cards: [...CARDS.filter((c) => !gone.has(c.id)), ...extraCards],
      pages: uid ? here().map(({ app, module, paths, values }) => ({ app, module, paths, ...(values && Object.keys(values).length ? { values } : {}) })) : [], kinds: uid ? Object.assign({}, ...here().map((x) => x.kinds)) : {},
      parts: uid ? Object.fromEntries(here().filter((x) => x.provides).map((x) => [x.app, x.provides])) : {}, menu: [], sizes: SIZES, grid: GRID, look: LOOK, open: uid ? [] : OPEN });
  }
  if (/^\/apps\/(wordgen|eq-sandbox)\/api\/me$/.test(p)) return json(route, 200, { uid });
  if (p === '/auth/site.webmanifest') return route.fulfill({ status: 200, contentType: 'application/manifest+json', body: JSON.stringify({ id: '/', name: '모의 사이트', start_url: '/?start', display: 'standalone', icons: [] }) });
  if (p.startsWith('/auth/static/')) return file(route, STATIC, p.slice('/auth/static/'.length));
  let m;
  if ((m = /^\/apps\/([a-z0-9-]+)\/api\/store(?:\/([a-z0-9_.-]{1,64}))?$/.exec(p)) && (store[m[1]] || APPS.site.apps()[m[1]])) {
    const s = store[m[1]] ??= new Map();
    if (!m[2]) return json(route, 200, { keys: [...s.keys()].map((key) => ({ key })) });
    if (req.method() === 'GET') { const v = s.get(m[2]); return v === undefined ? json(route, 404, { error: 'no such key' }) : route.fulfill({ status: 200, contentType: 'application/json', body: v }); }
    if (req.method() === 'PUT') { s.set(m[2], req.postData() || 'null'); return route.fulfill({ status: 204, body: '' }); }
    if (req.method() === 'DELETE') { s.delete(m[2]); return route.fulfill({ status: 204, body: '' }); }
    return json(route, 404, { error: 'no such api' });
  }
  for (const x of Object.values(APPS)) {
    if (x.answer && (await x.answer(route, { req, path: p, query: q, method: req.method(), uid, body: () => body(req), json: (status, value) => json(route, status, value) })) !== null) return undefined;
  }
  for (const x of added.values()) if (x.files[p]) return route.fulfill({ status: 200, contentType: TYPES['.js'], body: x.files[p] });
  if (p === '/apps/eq-sandbox/widget.js') return file(route, EQ, 'widget.js');
  if (p.startsWith('/apps/site/')) return file(route, DIST, p.slice('/apps/site/'.length));
  if ((m = /^\/apps\/([a-z0-9-]+)\/(.*)$/.exec(p)) && BUILT[m[1]] && !shell(p) && (m[1] !== 'eq-sandbox' || EQ_MODULE)) {  // what is no file of the build is a page: the shell's (portal/site.py render_locations)
    const there = !m[2].includes('..') && fs.existsSync(path.join(BUILT[m[1]], m[2])) && fs.statSync(path.join(BUILT[m[1]], m[2])).isFile();
    return there ? file(route, BUILT[m[1]], m[2]) : file(route, DIST, 'index.html');
  }
  if (p.startsWith('/apps/eq-sandbox/') && !EQ_MODULE) return route.fulfill({ status: 200, contentType: TYPES['.html'], body: '<!doctype html><html><head><script src="/auth/static/theme.js"></script><link rel="stylesheet" href="/auth/static/style.css"></head><body><header><a class="brand" id="brand" href="/"></a><nav id="nav"></nav></header><main id="main"><h1>eq</h1></main><script type="module">import { load, header } from "/auth/static/site.js"; await load(); header(); document.body.dataset.ready = "1";</script></body></html>' });
  if (shell(p) || (p.startsWith('/apps/') && !/\.\w+$/.test(p))) return file(route, DIST, 'index.html');  // under /apps/, what is nobody's file is a page (portal/shelf.py)
  return route.fulfill({ status: 404, body: 'not found' });
}

module.exports = {
  ORIGIN,
  equations: EQ_MODULE,
  addCard: card => extraCards.push(card),
  // an app built by itself: its module and whatever else it has are `files`, by their addresses (nothing of the site's bundle)
  addApp: (x) => added.set(x.app, { kinds: {}, provides: '', ...x }),
  without: (...apps) => { gone = new Set(apps); },
  of: (app) => APPS[app],   // what an app's folder has here (apps/<id>/e2e/site.js): its service's state, and ways to set it
  pages: () => Object.values(APPS).flatMap((x) => x.pages ?? []),
  install: (context) => context.route(`${ORIGIN}/**`, handle),
  reset,
  signOut: () => { uid = null; },
  sizes: () => SIZES,
  grid: () => GRID,
  put: (app, key, value) => { store[app].set(key, JSON.stringify(app === 'site' && key === 'prefs' ? { guides: GUIDES, ...value } : value)); },
  get: (app, key) => { const v = store[app].get(key); return v === undefined ? undefined : JSON.parse(v); },
  today: () => { const d = new Date(), pad = (n) => String(n).padStart(2, '0'); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; },
};
