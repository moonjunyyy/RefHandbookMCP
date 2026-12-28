// The mock site as a Playwright route (no socket: the sandbox forbids listening): the sign-in's frame
// (/auth/api/v1/me, with the theme from the cookie as sso.py does), its static files (the real ones from
// src/portal/static), the pages app (web/dist) at every page path and its widgets, the pages' store
// (/apps/site/api/store/prefs, the real service's shapes), eq-sandbox's widget with its store, and the
// calendar's and the vault's APIs in memory (the real services' shapes: portal/calendar.py, portal/vault.py).
const fs = require('fs');
const path = require('path');

const ORIGIN = 'http://mock.local';
const STATIC = process.env.STATIC_ROOT;   // src/portal/static
const DIST = process.env.DIST_ROOT;       // web/dist
const EQ = process.env.EQ_ROOT;           // eq-sandbox public/ (widget.js)
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
                '.woff2': 'font/woff2', '.woff': 'font/woff', '.ttf': 'font/ttf' };

const EFFORTS = ['none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'];  // agents/providers.EFFORT_SCALE; the order each is tried in is effort_order's
let kept = {};  // the presets saved here, as they were sent
const store = { site: new Map(), 'eq-sandbox': new Map(), wordgen: new Map(), inference: new Map() };
const W = (app) => `/apps/site/widgets/${app}.js`;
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
  { id: 'eq-sandbox', title: '수식 플립플롭', description: '수식을 블록처럼 뒤집고 옮기는 작업판', about: '방정식의 항을 끌어 옮기고 뒤집어 정리합니다.', tags: ['연구', '도구'], code: '', icon: '🧮', href: '/apps/eq-sandbox/', optional: true,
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
// what the site's files declare (run.sh: site-json.py reads them with portal/declared.py), so the mock never says of an app what the
// site does not: the apps' pages as /me carries them, which are the paths nginx answers with the shell
const SITE = JSON.parse(process.env.SITE_JSON);
const DECLARED = SITE.apps;
// the equations' build is in a repository of its own (EQ_ROOT): without its module the app's page here is a bare document
const EQ_MODULE = require('fs').existsSync(require('path').join(EQ, 'app.js'));
const PAGES = DECLARED.filter((x) => x.module && (x.app !== 'eq-sandbox' || EQ_MODULE));
let gone = new Set();   // apps this site is without (mock.without)
let added = new Map();  // apps of a build of their own (mock.addApp): id -> {app, module, paths, kinds, provides, card, files}
const here = () => [...PAGES.filter((x) => !gone.has(x.app)), ...added.values()];
const shell = (p) => [...DECLARED.filter((x) => x.app === 'site'), ...here()].some((x) => x.paths.some((d) => (d !== '/' && d.endsWith('/') ? p.startsWith(d) && !p.startsWith('/apps/') || p === d : p === d)));
// the handbook's graph (/handbook, refhandbook/graph_api.py): two topics, what joins them (a route, a row both reach, a
// tag of both), a card, and what one topic opens into
const GRAPH = {
  overview: {
    nodes: [{ id: 'n:geo', type: 'entry', title: '로그 차트', n: 3 }, { id: 'n:num', type: 'entry', title: '자연수', n: 2 },
            { id: 'card:geo-where', type: 'card', title: 'Geo: where things are' }, { id: 'tag:charts', type: 'tag', title: 'charts' },
            { id: 'n:e1', type: 'row', kind: 'object', state: 'established', title: 'geo/E1 · the object', shared: true }],
    links: [{ s: 'n:geo', t: 'n:num', kind: 'route', n: 1 }, { s: 'n:geo', t: 'card:geo-where', kind: 'card', n: 1 }, { s: 'n:geo', t: 'n:e1', kind: 'shared', n: 1 },
            { s: 'n:num', t: 'n:e1', kind: 'shared', n: 1 }, { s: 'n:geo', t: 'tag:charts', kind: 'tag', n: 1 }, { s: 'n:num', t: 'tag:charts', kind: 'tag', n: 1 }],
  },
  entries: { 'n:geo': {
    nodes: [{ id: 'n:e1', type: 'row', kind: 'object', state: 'established', label: 'E1', title: 'E1 · the object', mark: true },
            { id: 'n:e2', type: 'row', kind: 'object', state: 'established', label: 'E2', title: 'E2 · its chart', mark: false },
            { id: 'n:h1', type: 'row', kind: 'claim', state: 'open', label: 'H1', title: 'H1 · the chart is smooth', mark: false },
            { id: 'tag:charts', type: 'tag', title: 'charts' }],
    links: [{ s: 'n:e2', t: 'n:e1', kind: 'basis' }, { s: 'n:h1', t: 'n:e2', kind: 'basis' }, { s: 'n:e2', t: 'tag:charts', kind: 'tag' }],
  } },
  // the same topic read as a tree (refhandbook/entry_api.tree_rows): down from the topic, and up from its claim
  trees: {
    'n:geo|down': { root: { id: 'n:geo', title: '로그 차트', type: 'entry' }, context: 'n:geo', direction: 'down', total: 3, cut: 0, rows: [
      { id: 'n:e1', depth: 0, name: 'E1', type: 'object', state: 'established', head: 'the object', also: [], outside: [], below: 0, seen: false, finished: false },
      { id: 'n:e2', depth: 1, name: 'E2', type: 'object', state: 'established', head: 'its chart', also: [], outside: ['num/A1'], below: 0, seen: false, finished: false },
      { id: 'n:h1', depth: 2, name: 'H1', type: 'claim', state: 'open', head: 'the chart is smooth', also: ['E1'], outside: [], below: 0, seen: false, finished: false }] },
    'n:h1|up': { root: { id: 'n:h1', title: 'geo/H1 · the chart is smooth', type: 'claim' }, context: '', direction: 'up', total: 2, cut: 0, rows: [
      { id: 'n:e2', depth: 0, name: 'geo/E2', type: 'object', state: 'established', head: 'its chart', also: [], outside: [], below: 0, seen: false, finished: false },
      { id: 'n:e1', depth: 1, name: 'geo/E1', type: 'object', state: 'established', head: 'the object', also: [], outside: [], below: 0, seen: false, finished: false }] },
  },
};
// what the person wrote on the site over the graph (refhandbook/graph_api.py edit): a topic's title (its content) and
// question, a statement's text — by node id; reset() forgets it
let said = new Map();
const FIXED_KINDS = ['card', 'tag', 'session', 'missing', 'verdict', 'config'];  // read on the graph pages, changed elsewhere
// the sizes a cell may have, in the grid's units — GRID of them make a cell's side (portal/site.py SIZES and GRID, as /me carries them)
const GRID = 2;
const SIZES = [{ id: 'icon', cols: 1, rows: 1 }, ...[1, 2, 3, 4].flatMap((r) => [1, 2, 3, 4].map((c) => ({ id: `${c}x${r}`, cols: c * GRID, rows: r * GRID })))];
// the look's choices (deploy/look.toml, as /me carries them)
const GUIDES = ['home', 'apps', 'calendar', 'todo', 'vault', 'projects', 'agents', 'sandbox', 'settings', 'account', 'wordgen', 'chat'].map(id => id + ':1');
const LOOK = SITE.look;
let extraCards = [];
let slowLinks = 0;  // ms the /links answer is held back (the page must not wait for it)
let slowPlaces = 0;  // ms the sandbox's places are (a run's page must not wait for them)
let uid = 'tester';

// ── the public board, in memory (refhandbook/board.py, board_api.py) ─────────
let board;
function resetBoard() {
  const flow = { start: 'a', max_visits: 3, edges: [], steps: [{ id: 'a', title: '보고', provider: 'anthropic', model: 'claude-x', command: '오늘의 보고를 쓴다', team: false, x: 0, y: 0 }] };
  board = { admin: false, seq: 1,
    release: { version: '0.12.0', title: '0.12.0 업데이트 안내', body: '## 홈\n\n- 위젯은 아무 데나 잡고 끕니다.' },
    reports: [{ id: 'ra', source: 'service', text: 'no such command in the container: /usr/bin/time', at: 'sandbox', state: 'open', answer: '', n: 12, first: 1.7e9, last: 1.7e9, who: ['tester', 'bora'] },
              { id: 'rb', source: 'model', text: '조회가 칸을 120자에서 자른다', at: '', state: 'open', answer: '', n: 1, first: 1.7e9, last: 1.7e9, who: ['bora'] },
              { id: 'rc', source: 'person', text: '도움말이 세로로 길게 선다', at: '/sandbox', state: 'done', answer: '0.12.0 에서 고쳤습니다.', n: 1, first: 1.7e9, last: 1.7e9, who: ['tester'] }],
    notices: [{ id: 'n1', title: '점검 안내', body: '토요일 밤 **두 시간** 멈춥니다.', author: 'root', pinned: true, created: 1, updated: 1 }],
    shares: [{ id: 's1', kind: 'preset', name: 'daily', author: 'bob', title: '아침 보고', about: '매일 아침 보고서', version: 1, imports: 0, created: 1, updated: 1,
               hidden: false, hidden_why: null, payload: { title: '아침 보고', goal: '오늘의 보고', limits: { policy: 'default', max_turns: 20 }, flow } }],
    mine: { preset: [{ name: 'daily', title: '아침 보고', why: '' }],
            layer: [{ name: 'greeter', title: 'a hello tool', why: '' }, { name: 'child', title: 'child', why: '이 기능 단위는 내 기능 단위 위에 쌓여 있어 공유할 수 없습니다: base@1' }] } };
}

// ── the calendar, in memory ───────────────────────────────────────────────
let calendars, events, feeds, seq, tasks, devices;
let ties;  // the links: pairs of addresses (portal/todo.py links)
const TASK_FIELDS = ['text', 'done', 'due', 'rank', 'assignee', 'state', 'day', 'due_at', 'note', 'est', 'star', 'rrule', 'parent'];
function newTask(d) {
  const x = { text: '', done: false, state: '', day: '', due: '', due_at: '', note: '', est: 0, star: false, rrule: '', parent: '', done_at: 0, group: '', assignee: '', by: uid, rank: tasks.length + 1, ...d,
              id: `t${++seq}`, created: seq, updated: d.updated || seq };
  tasks.push(x); return x;
}
// where a vault may be: the tester's storage, a project's, and a project whose storage is not there yet (listed, not choosable)
const PLACES = [{ path: '/data/tester', group: null, ready: true, why: '' }, { path: '/project/chain', group: 'chain', ready: true, why: '' },
                { path: '/project/lab', group: 'lab', ready: false, why: 'no-storage' }];
let places = PLACES;
// a project's permissions (portal/permissions.py): what every member does (the apps' own), the catalogue of the
// project unit's features, and lab as its owner (the tester) sees it
const COMMON = [{ app: 'calendar', name: '일정', what: ['일정 만들기 · 고치기 · 지우기', '프로젝트 캘린더 만들기 · 고치기 · 지우기'] },
                { app: 'tasks', name: '할 일', what: ['할 일 만들기 · 고치기 · 지우기 · 끝내기', '끝난 할 일 치우기'] },
                { app: 'vault', name: '노트', what: ['프로젝트 볼트 등록 · 이름 바꾸기 · 빼기', '노트 읽고 쓰기'] }];
const CATALOGUE = [
  { app: 'project', name: '프로젝트', keys: [{ key: 'members', name: '구성원 넣고 빼기 · 가입 신청 답하기 · 초대 링크' }, { key: 'settings', name: '제목 · 설명 · 가입 방식 · 목록 · 보관' }, { key: 'grant', name: '구성원에게 권한 그룹 주고 거두기' }] },
  { app: 'calendar', name: '일정', keys: [{ key: 'event.assign', name: '일정의 담당 정하기' }] },
  { app: 'tasks', name: '할 일', keys: [{ key: 'task.assign', name: '할 일의 담당 정하기' }] }];
const ALL = CATALOGUE.flatMap((a) => a.keys.map((k) => k.key));
const ME = { uid: 'tester', display_name: '테스터', mail: 'tester@example.org', uid_number: 10001, gid_number: 10001, home: '/home/tester',
             groups: ['admin', 'tester', 'user'], login_shell: '/bin/zsh' };
const USERS = [{ uid: 'tester', display_name: '테스터', name: '테스터', mail: 'tester@example.org', groups: ['admin', 'tester', 'user'], disabled: false, complete: true },
               { uid: 'bob', display_name: '밥', name: '밥', mail: 'bob@example.org', groups: ['bob', 'user', 'lab'], disabled: false, complete: true },
               { uid: 'alice', display_name: '앨리스', name: '앨리스', mail: 'alice.long-address@example.org', groups: ['alice', 'user'], disabled: false, complete: false },
               { uid: 'dave', display_name: '', name: '데이브', mail: 'dave@example.org', groups: ['dave'], disabled: true, complete: true },
               { uid: 'erin', display_name: '에린', name: '에린', mail: '', groups: ['erin', 'user'], disabled: false, complete: true }];
let lab, labRights;  // lab's base, groups and grants; what the tester may do in lab (the calendar service's answer)
function labView() {
  return { cn: 'lab', gid: 30001, title: '실험실', description: '', join_policy: 'request', listed: true, created: 1, created_by: 'tester', archived: null,
           members: ['tester', 'bob'], owner: 'tester', role: 'owner', member: true, requested: false, storage: null, storage_ready: false,
           rights: [...ALL, 'roles', 'hand_over', 'delete'],
           may: { manage: true, members: true, settings: true, grant: true, roles: true, hand_over: true, leave: false, join: false, archive: true, restore: false, delete: true },
           policy: lab, catalogue: CATALOGUE, common: COMMON, requests: [], invites: [] };
}
const DAY = 86400_000;
const parse = (s, allday) => (allday || /^\d{4}-\d{2}-\d{2}$/.test(s) ? new Date(`${s}T00:00:00Z`) : new Date(s));
const fmt = (d, allday) => (allday ? d.toISOString().slice(0, 10) : d.toISOString().replace(/\.\d{3}Z$/, 'Z'));
function expand(e, lo, hi) {
  const start = parse(e.start, e.allday), end = parse(e.end, e.allday), len = end - start;
  const freq = (/FREQ=(\w+)/.exec(e.rrule || '') || [])[1];
  const stepDays = { DAILY: 1, WEEKLY: 7 }[freq];
  const out = [];
  for (let s = start, n = 0; s < hi && n < 400; n++, s = stepDays ? new Date(s.getTime() + stepDays * DAY) : new Date(hi.getTime() + 1)) {
    if (s.getTime() + len <= lo) continue;
    if (!freq && n > 0) break;
    if ((e.exdates || []).includes(fmt(s, e.allday))) continue;
    out.push({ ...e, start: fmt(s, e.allday), end: fmt(new Date(s.getTime() + len), e.allday), first: e.start, recurring: !!freq });
    if (!freq) break;
  }
  return out;
}

// ── the vault, in memory ──────────────────────────────────────────────────
let vaults, files, folders;  // folders: the ones made empty (a folder with a file in it is in the files' paths)
const sha = (text) => require('crypto').createHash('sha256').update(text).digest('hex');
function tree() {
  const top = { name: '', path: '', type: 'dir', children: [] };
  const nodes = { '': top };
  const folder = (rel) => {
    if (nodes[rel]) return nodes[rel];
    const parent = folder(rel.includes('/') ? rel.slice(0, rel.lastIndexOf('/')) : '');
    const node = { name: rel.split('/').pop(), path: rel, type: 'dir', children: [] };
    parent.children.push(node); nodes[rel] = node; return node;
  };
  for (const rel of [...files.keys()].sort()) {
    const parent = folder(rel.includes('/') ? rel.slice(0, rel.lastIndexOf('/')) : '');
    parent.children.push({ name: rel.split('/').pop(), path: rel, type: rel.endsWith('.md') ? 'note' : 'file', mtime: files.get(rel).mtime, size: files.get(rel).text.length });
  }
  for (const rel of [...folders].sort()) folder(rel);
  return top;
}
const links = (text) => [...text.matchAll(/\[\[([^\[\]|#]+)(?:#[^\[\]|]*)?(?:\|[^\[\]]*)?\]\]/g)].map((m) => m[1].trim());
const resolve = (target) => { const t = target.replace(/^\/+|\/+$/g, ''); for (const c of [t, `${t}.md`]) if (files.has(c)) return c; const tail = `${t.split('/').pop().toLowerCase()}.md`; return [...files.keys()].find((p) => p.split('/').pop().toLowerCase() === tail) || null; };

// ── a place of files, in memory: path → text for a file, null for a folder — the agents' workspace (/work) and the
// storage places of the files app (/files: the tester's own, a project's), each over the same API (lib/folder.ts)
let work, stores, mounted;  // mounted: the directories the policies mount, by their place's id (agents/places.py)
const under = (rel, top) => rel === top || rel.startsWith(`${top}/`);
function entriesOf(map, dir) {
  const out = new Map();
  for (const [rel, text] of map) {
    if (dir && !rel.startsWith(`${dir}/`)) continue;
    const rest = dir ? rel.slice(dir.length + 1) : rel;
    if (!rest) continue;
    const name = rest.split('/')[0], deeper = rest.includes('/');
    if (!out.has(name)) out.set(name, { ...rowOf(map, dir ? `${dir}/${name}` : name, deeper || text === null), name });
  }
  return [...out.values()].sort((a, b) => (a.name < b.name ? -1 : 1));
}
// what a listing says of an entry besides its name (portal/filecore.py listing); the time goes by the name, so a sort by it shows
function rowOf(map, rel, dir) {
  const inside = [...map.keys()].filter((k) => k.startsWith(`${rel}/`)).map((k) => k.slice(rel.length + 1).split('/')[0]);
  const mtime = Date.UTC(2026, 11, 1 + (rel.length * 7) % 20, 3, 10) / 1000;
  return dir ? { kind: 'dir', size: 0, mtime, mode: 0o755, items: new Set(inside).size }
    : { kind: 'file', size: Buffer.byteLength(map.get(rel)), mtime, mode: /\.sh$|^tool$/.test(rel) ? 0o755 : 0o644 };
}
const isDir = (map, rel) => !rel || map.get(rel) === null || [...map.keys()].some((k) => k.startsWith(`${rel}/`));

function resetWork() {
  work = new Map([['notes.txt', 'remember the milk\n'], ['runs/r1/report.md', '# done\n'], ['runs/r1/data/x.csv', '1,2\n']]);
  mounted = new Map([['cccc000011112222', new Map([['src/main.py', 'print(1)\n'], ['RefHandbookMCP/README.md', '# R\n'], ['NNG-lean/README.md', '# N\n'], ['OnlineViL/README.md', '# O\n'], ['README.md', '# Workspace\n'], ['.git/HEAD', 'ref: refs/heads/dev\n']])],
                     ['dddd000011112222', new Map([['Papers/a.pdf', '%PDF'], ['index.md', '# Vault\n']])]]);
}
const SANDBOX = [{ id: 'work', name: '/work', targets: ['/work'], source: '', ro: false, shared: false, policies: ['default', 'dev'], status: 'ok', reason: '' },
                { id: 'dddd000011112222', name: '/Vault', targets: ['/Vault'], source: '/data/tester/Vault', ro: true, shared: false, policies: ['dev'], status: 'ok', reason: '' },
                { id: 'cccc000011112222', name: '/Workspace', targets: ['/Workspace'], source: '/data/tester/workspace', ro: false, shared: false, policies: ['dev'], status: 'ok', reason: '' }];

// the storage places (portal/vault.py storage()): the tester's, a project's, and a project with no storage yet
const STORAGE = [{ id: 'aaaa000011112222', path: '/data/tester', group: null, ready: true, why: '', ro: false, status: 'ok', reason: '' },
                 { id: 'bbbb000011112222', path: '/project/chain', group: 'chain', ready: true, why: '', ro: false, status: 'ok', reason: '' },
                 { id: '', path: '/project/lab', group: 'lab', ready: false, why: 'no-storage', ro: false, status: '', reason: '' }];
function resetStores() {
  stores = new Map([['aaaa000011112222', new Map([['Papers/draft.md', '# Draft\n'], ['photo.png', 'PNG'], ['.bashrc', 'hidden\n']])],
                    ['bbbb000011112222', new Map([['plan.txt', 'the plan\n']])]]);
}

// ── the approvals (refhandbook/agents/approvals.py), in memory: what waits, the policies, the records, the jobs
let appr;
const AT = Date.UTC(2026, 11, 20, 3, 10) / 1000;
const recordOf = (kind, name, more = {}) => ({ kind, name, state: 'active', version: 2, pending: null, author: 'model', changed_by: 'user', changed: AT, review_after: AT + 30 * 86400,
  retire_at: null, replaced_by: null, reason: null, description: '', spec: {}, body: '', has_body: kind === 'script' || kind === 'layer', used_by: [], history: [{ version: 2, author: 'user', created: AT, note: 'typed' }, { version: 1, author: 'model', created: AT - 86400, note: '' }], ...more });
const IMAGE = 'sys:ubuntu-26.04';
const containerOf = (name, more = {}) => ({ name, description: '', image: IMAGE, egress: [], exec_work: false, units: [], mounts: [], timeout: 120, memory_mb: 1024, cpus: 1, disk_mb: 2048, tmp_mb: 512, concurrent: 2, ...more });
const unitOf = (name, more = {}) => ({ name, image: IMAGE, to: IMAGE, build: 1, state: 'built', job: null, error: '', description: '', needs: [], env: {}, server: false, container: 'build', script: `mkdir -p /opt/${name}\n`, holds: [{ path: `/opt/${name}`, how: 'new' }], ...more });
function resetApprovals() {
  appr = {
    grants: [{ kind: 'policy', name: 'dev', version: 3, current: 2, author: 'model', asked: AT, note: '외부 접속 하나 더', widens: ['the egress npm'], now: { image: IMAGE, egress: ['pypi'] }, spec: { image: IMAGE, egress: ['pypi', 'npm'] }, body: '' }],
    rules: [{ id: 'rv_basis', record: true, phase: 'check', severity: 'refuse', message: '근거 없는 주장', why: '같은 지적이 두 번 있었다', body: 'rv_basis(R) :- w_row(Self, X, R, claim).', approval: 'abcdef123456', replaces: [] }],
    runs: [{ id: 'run:ask1', title: '주간 정리', goal: '지난주 노트를 정리한다', preset: null, requested: AT, by: 'model' }],
    containers: [containerOf('build', { description: '기능 단위를 짓는 곳', egress: ['github', 'pypi'], exec_work: true }),
      containerOf('dev', { description: '개발', egress: ['pypi'], exec_work: true, units: ['tool-text@1', 'node@2'],
        mounts: [{ source: '/data/tester/workspace', target: '/Workspace', rw: true, place: 'cccc000011112222', status: 'ok', reason: '' }, { source: '/data/tester/Vault', target: '/Vault', rw: false, place: 'dddd000011112222', status: 'ok', reason: '' }] }),
      // from before there was an image: it borrows the host's commands
      containerOf('sci', { description: '과학 계산', image: 'host', units: ['sci-python@7', 'tool-text@1'], host: { commands: ['sh', 'cat', 'python3'], network: false, ports: 'any' } })],
    units: [unitOf('tool-text', { description: '글과 찾기 도구: jq, ripgrep, fd', build: 2, env: { PATH: '/opt/tool-text/bin:$PATH' } }),
      unitOf('node', { description: 'Node LTS 와 npm', build: 2 }),
      unitOf('ml-python', { description: 'torch(CPU)와 timm', needs: ['node@2'], holds: [{ path: '/usr/local/lib/python3.14/dist-packages/torch', how: 'new' }, { path: '/etc/ld.so.cache', how: 'changed' }] }),
      unitOf('lean-438', { description: 'Lean 4.38.0-rc2', build: null, state: 'building', job: 'job:cc33', holds: [] }),
      unitOf('sys:fonts', { description: '한글 글꼴', server: true, container: null, script: '' }),
      unitOf('sci-python', { description: 'numpy, scipy, sympy', image: 'host', to: 'host', build: 7, container: 'sci', script: 'pip install numpy\n' })],
    records: [recordOf('policy', 'dev', { pending: 3, spec: { image: IMAGE, layers: ['tool-text@1', 'node@2'] } }), recordOf('policy', 'build', {}), recordOf('policy', 'sci', { spec: { image: 'host' } }),
      recordOf('script', 'fsx', { description: '이름 붙은 뿌리 위의 파일 동작을 한 모듈로 모은 것', spec: { policy: 'dev', interpreter: 'python3', requires: ['grep', 'find'] }, body: 'print("hi")\n' }),
      recordOf('script', 'old-probe', { state: 'retired', reason: 'unused for 60 days', retire_at: AT, replaced_by: 'fsx', spec: { policy: 'dev' }, body: 'true\n' }),
      recordOf('rule', 'rv_basis', { state: 'proposed', version: 1, spec: { phase: 'check', severity: 'refuse', message: '근거 없는 주장' }, body: 'rv_basis(R) :- w_row(Self, X, R, claim).\n' }),
      recordOf('egress', 'pypi', { description: 'Python 패키지', spec: { hosts: ['pypi.org', 'files.pythonhosted.org'], ports: [443] } }),
      recordOf('egress', 'npm', { description: 'npm 패키지', spec: { hosts: ['registry.npmjs.org'], ports: [443] } }),
      recordOf('egress', 'arxiv', { description: 'arXiv', spec: { hosts: ['arxiv.org', 'export.arxiv.org'], ports: [443] } }),
      recordOf('egress', 'github', { description: 'GitHub', spec: { hosts: ['github.com'], ports: [443] } }),
      recordOf('egress', 'web', { description: '공개 호스트 전부', spec: { hosts: ['*'], ports: [443] } }),
      recordOf('layer', 'tool-text', { description: '글과 찾기 도구', used_by: [{ kind: 'policy', name: 'dev' }], spec: { policy: 'build' }, body: 'mkdir -p /opt/tool-text\n' }),
      recordOf('layer', 'node', { spec: { policy: 'build' } }), recordOf('layer', 'ml-python', { spec: { policy: 'build' } }), recordOf('layer', 'lean-438', { spec: { policy: 'build' } }), recordOf('layer', 'sci-python', { spec: { policy: 'sci' } })],
    jobs: [{ id: 'job:aa11', state: 'done', script: 'fsx', args: ['ws', 'sh', '--cd=RefHandbookMCP', 'git log -3'], exit: 0, command: null, unit: null, container: 'dev', author: 'model', submitted: AT, started: AT, ended: AT + 9.1, verdict: null },
      { id: 'job:bb22', state: 'failed', script: 'fsx', args: [], exit: 1, command: null, unit: null, container: 'dev', author: 'model', submitted: AT, started: AT, ended: AT + 75, verdict: { passed: false, condition: 'failed == 0' } },
      { id: 'job:cc33', state: 'running', script: 'layer:lean-438', command: null, unit: 'lean-438', args: [], exit: null, container: 'build', author: 'kernel', submitted: AT, started: AT, ended: null, verdict: null },
      { id: 'job:dd44', state: 'done', script: 'shell', command: 'cd RefHandbookMCP && git log -3\ngit status --short', unit: null, args: [], exit: 0, container: 'dev', author: 'model', submitted: AT, started: AT, ended: AT + 0.4, verdict: null }],
    decided: [],
  };
}
const actionsOf = (r) => (r.state === 'retired' ? ['restore'] : ['rename', 'deprecate', 'review', 'remove', ...(r.kind === 'policy' || r.kind === 'rule' ? [] : ['edit'])]);
function approvals(route, req, rest) {
  const no = (status, message) => json(route, status, { error: { code: status === 404 ? 'not_found' : 'invalid', message } });
  const m = rest.split('/').map(decodeURIComponent), get = req.method() === 'GET';
  if (!get && req.headers()['x-requested-with'] !== 'fetch') return no(403, 'not a page of this site');
  if (rest === 'overview') return json(route, 200, { uid, grants: appr.grants, rules: appr.rules, runs: appr.runs, containers: appr.containers.length, records: appr.records.filter((r) => r.state !== 'retired').length });
  if (m[0] === 'grants' || m[0] === 'rules' || (m[0] === 'runs' && !get)) {
    const d = body(req);
    appr.decided.push([m.join('/'), d]);
    if (m[0] === 'grants') appr.grants = appr.grants.filter((g) => g.name !== m[2]);
    if (m[0] === 'rules') appr.rules = appr.rules.filter((r) => r.id !== m[1]);
    if (m[0] === 'runs') appr.runs = appr.runs.filter((r) => r.id !== m[1]);
    return json(route, 200, { said: '했습니다' });
  }
  if (m[0] === 'runs') { const r = appr.runs.find((x) => x.id === m[1]); return json(route, 200, { id: m[1], title: r?.title ?? '', goal: r?.goal ?? '', input: r?.goal ?? '', waits: !!r, by: 'model', requested: AT, preset: null, error: null, flow: null, proposal: { max_agents: 2 }, unbounded: [] }); }
  if (rest === 'records') return json(route, 200, { records: appr.records });
  if (m[0] === 'records') {
    const r = appr.records.find((x) => x.kind === m[1] && x.name === m[2]);
    if (!r) return no(404, `그런 기록이 없습니다: ${m[2]}`);
    if (!get) {
      const d = body(req);
      appr.decided.push([m.join('/'), d]);
      if (d.action === 'rename') r.name = d.new;
      if (d.action === 'deprecate') { r.state = 'deprecated'; r.reason = d.why; }
      if (d.action === 'remove') r.state = 'retired';
      if (d.action === 'restore') { r.state = 'active'; r.reason = null; }
      if (d.action === 'edit') { r.version += 1; r.spec = d.spec; r.body = d.body; r.history.unshift({ version: r.version, author: 'user', created: AT, note: d.note }); }
      return json(route, 200, { said: `${m[2]}: 했습니다` });
    }
    return json(route, 200, { ...r, actions: actionsOf(r) });
  }
  return no(404, 'no such api');
}

// ── the sandbox (refhandbook/agents/containers.py), over the same store: the containers, the images, the units, the jobs
function sandbox(route, req, rest) {
  const no = (status, message) => json(route, status, { error: { code: status === 404 ? 'not_found' : 'invalid', message } });
  const m = rest.split('?')[0].split('/').map(decodeURIComponent), get = req.method() === 'GET';
  const recordFor = (kind, name) => appr.records.find((r) => r.kind === kind && r.name === name) ?? null;
  const onImage = (u) => u.image !== 'host' || u.to !== 'host';
  const stacked = (name) => appr.containers.flatMap((c) => c.units.filter((x) => x.split('@')[0] === name).map((x) => ({ container: c.name, build: Number(x.split('@')[1]) })));
  const unitLine = (u) => ({ name: u.name, image: u.image, to: u.to, build: u.build, state: u.state, job: u.job, error: u.error, description: u.description, needs: u.needs, env: u.env, server: u.server, record: recordFor('layer', u.name) });
  const offered = { images: [IMAGE], image: IMAGE, roots: [{ path: '/data/tester', ro: false, name: '' }], error: '', egress: ['arxiv', 'github', 'npm', 'pypi', 'web'].map((name) => ({ name, description: name })),
    units: appr.units.filter((u) => u.build && u.image !== 'host').map((u) => ({ name: u.name, image: u.image, build: u.build, description: u.description, needs: u.needs })) };
  if (!get && req.headers()['x-requested-with'] !== 'fetch') return no(403, 'not a page of this site');
  if (rest === 'containers') {
    const lines = appr.containers.map((c) => ({ ...c, record: recordFor('policy', c.name) }));
    return json(route, 200, { containers: lines.filter((c) => c.image !== 'host'), moving: { containers: lines.filter((c) => c.image === 'host'), units: appr.units.filter((u) => !onImage(u)).map(unitLine) },
      waiting: appr.records.filter((r) => r.pending).map((r) => ({ kind: r.kind, name: r.name })), base: { timeout: 120, memory_mb: 2048, cpus: 2, disk_mb: 2048, tmp_mb: 512, concurrent: 2 }, offered });
  }
  if (m[0] === 'containers') {
    let c = appr.containers.find((x) => x.name === m[1]);
    if (!get) {
      const d = body(req);
      if (/[^0-9.,]/.test(String(d.timeout ?? ''))) return no(400, `timeout: 숫자로 적어 주세요 ('${d.timeout}')`);
      if (!c) { c = containerOf(m[1]); appr.containers.push(c); appr.records.push(recordOf('policy', m[1], { version: 1 })); }
      const pin = (x) => (x.includes('@') ? x : `${x}@${appr.units.find((u) => u.name === x).build}`);
      Object.assign(c, { ...d, units: d.units ? d.units.map(pin) : c.units, mounts: d.mounts.filter((x) => x.source).map((x) => c.mounts.find((o) => o.source === x.source && o.target === x.target && o.rw === x.rw) ?? { ...x, place: '', status: 'pending', reason: '' }) });
      if (c.image !== 'host') delete c.host;
    }
    if (!c) return no(404, `그런 컨테이너가 없습니다: ${m[1]}`);
    const r = recordFor('policy', m[1]);
    return json(route, 200, { ...c, record: r, actions: actionsOf(r), offered, used_by: appr.records.filter((x) => x.kind !== 'policy' && x.state !== 'retired' && x.spec.policy === m[1]).map((x) => ({ kind: x.kind, name: x.name })) });
  }
  if (rest === 'images') return json(route, 200, { images: [{ name: IMAGE, description: '우분투 26.04 와 파이썬 3.14', created: '2026-12-25T16:26:00+0900', sha256: 'ab'.repeat(32), current: true,
    containers: appr.containers.filter((c) => c.image === IMAGE).map((c) => c.name), units: appr.units.filter((u) => u.image === IMAGE).map((u) => u.name) }] });
  if (rest === 'sizes') return json(route, 200, { images: { [IMAGE]: 3.1e9 }, units: Object.fromEntries(appr.units.flatMap((u) => [1, 2, 7].map((b) => [`${u.name}@${b}`, 1.2e8 * b]))) });
  if (rest === 'units') return json(route, 200, { units: appr.units.filter(onImage).map((u) => ({ ...unitLine(u), containers: stacked(u.name) })), images: [IMAGE], moving: appr.units.filter((u) => !onImage(u)).length });
  if (m[0] === 'units') {
    let u = appr.units.find((x) => x.name === m[1]);
    if (!get) {
      const d = body(req);
      if (!d.script.trim()) return no(400, 'a layer needs a body');
      if (!u) { u = unitOf(m[1], { build: null, holds: [] }); appr.units.push(u); appr.records.push(recordOf('layer', m[1], { version: 1, spec: { policy: d.container } })); }
      Object.assign(u, { container: d.container, needs: d.needs, description: d.description, env: Object.fromEntries(d.env.split('\n').filter(Boolean).map((x) => x.split(/=(.*)/s).slice(0, 2))), script: d.script, to: IMAGE, state: 'building', job: 'job:cc33' });
      return json(route, 200, { said: `${m[1]}: 짓기 시작했습니다.` });
    }
    if (!u) return no(404, `그런 기능 단위가 없습니다: ${m[1]}`);
    const by = stacked(u.name), r = recordFor('layer', u.name);
    return json(route, 200, { ...unitLine(u), container: u.container, script: u.script, holds: u.holds, more: false, containers: by, used_by: r?.used_by ?? [], actions: r ? actionsOf(r) : [],
      builds: u.build ? [...new Set([u.build, ...by.map((x) => x.build)])].sort((a, b) => b - a).map((b) => ({ build: b, image: u.image, created: '2026-12-26T13:00:00+0900', needs: u.needs, containers: by.filter((x) => x.build === b).map((x) => x.container) })) : [],
      offered: { ...offered, containers: appr.containers.filter((c) => c.image !== 'host').map((c) => c.name) } });
  }
  if (m[0] === 'jobs' && m.length === 1) return json(route, 200, { jobs: appr.jobs });
  if (m[0] === 'jobs') {
    const j = appr.jobs.find((x) => x.id === m[1]);
    return j ? json(route, 200, { ...j, interpreter: 'python3', timeout: 120, form: null, values: null, why: '', cwd: null, record: j.script === 'fsx' ? { kind: 'script', name: 'fsx' } : null, awaited_by: [{ id: 'n:1', text: '끝나면 결과를 읽는다', state: 'done' }], stdout: 'db494a2 a job\n', stderr: j.state === 'failed' ? 'boom\n' : '', cut: { stdout: 0, stderr: 0 }, now: AT })
      : no(404, '그런 작업이 없습니다');
  }
  return no(404, 'no such api');
}

/** One place's files API (the agents' /files, a storage place's …/files): `sub` is what follows the files prefix. */
function placeFiles(route, req, sub, q, map, opts) {
  const rel = (q.get('path') || '').replace(/^\/+|\/+$/g, '');
  const no = (what) => json(route, 400, { error: { code: 'invalid', message: what } });
  if (sub === '' && req.method() === 'GET') {
    if (isDir(map, rel)) return json(route, 200, { path: rel, kind: 'dir', entries: entriesOf(map, rel), ro: !!opts.ro });
    return map.has(rel) ? json(route, 200, { path: rel, kind: 'file', ro: !!opts.ro, size: Buffer.byteLength(map.get(rel)), text: map.get(rel) })
      : json(route, 404, { error: { code: 'not_found', message: `${rel}: no such file or directory` } });
  }
  if (sub === '/download' && q.getAll('path').length > 1) {
    const ps = q.getAll('path'), parents = [...new Set(ps.map((x) => x.slice(0, Math.max(0, x.lastIndexOf('/')))))];
    const name = (parents.length === 1 && parents[0].split('/').pop()) || opts.name;
    if (ps.some((x) => !map.has(x) && !isDir(map, x))) return json(route, 404, { error: { code: 'not_found', message: 'no such file' } });
    return route.fulfill({ status: 200, contentType: 'application/zip', headers: { 'Content-Disposition': `attachment; filename="${name}.zip"` }, body: 'PK\u0005\u0006' + '\u0000'.repeat(18) });
  }
  if (sub === '/download') {
    const name = rel.split('/').pop() || opts.name;
    if (isDir(map, rel)) return route.fulfill({ status: 200, contentType: 'application/zip', headers: { 'Content-Disposition': `attachment; filename="${name}.zip"` }, body: 'PK\u0005\u0006' + '\u0000'.repeat(18) });
    return route.fulfill({ status: 200, contentType: 'application/octet-stream', headers: { 'Content-Disposition': `attachment; filename="${name}"` }, body: map.get(rel) });
  }
  if (sub === '/info') {
    const held = [...map].filter(([k]) => !rel || k.startsWith(`${rel}/`));
    if (rel && !map.has(rel) && !held.length) return json(route, 404, { error: { code: 'not_found', message: `${rel}: no such file or directory` } });
    const row = rowOf(map, rel, isDir(map, rel));
    return json(route, 200, { path: rel, name: rel.split('/').pop(), ...row, where: [opts.where, rel].filter(Boolean).join('/'),
      ...(row.kind === 'dir' ? { total: { files: held.filter(([, x]) => x !== null).length, folders: 0, bytes: held.reduce((n, [, x]) => n + (x ? Buffer.byteLength(x) : 0), 0), more: false } } : {}) });
  }
  if (opts.ro && req.method() !== 'GET') return no(`${opts.where} is read-only`);
  if (sub === '/raw') return route.fulfill({ status: 200, contentType: 'text/plain', body: map.get(rel) || '' });
  const up = /^\/upload(?:\/(\w+))?$/.exec(sub);
  if (up) return uploaded(route, req, up[1], (x) => map.has(x) || isDir(map, x), (x, data) => map.set(x, data.toString()));
  if (sub === '/mkdir' && req.method() === 'POST') {
    const d = body(req).path;
    if (map.has(d) || isDir(map, d)) return no(`'${d}' already exists`);
    map.set(d, null); return json(route, 201, { path: d });
  }
  const move = (f, t) => { for (const k of [...map.keys()].filter((k) => under(k, f))) { map.set(t + k.slice(f.length), map.get(k)); map.delete(k); } };
  if (sub === '/move' && req.method() === 'POST' && Array.isArray(body(req).from)) {
    const { from, into } = body(req);
    const pairs = from.map((f) => [f, (into ? `${into}/` : '') + f.split('/').pop()]);
    for (const [f, t] of pairs) {
      if (map.has(t) || isDir(map, t)) return no(`'${t}' already exists`);
      if (under(into, f)) return no(`'${into}' is '${f}' itself or inside it`);
    }
    for (const [f, t] of pairs) move(f, t);
    return json(route, 200, { moved: pairs.map(([f, t]) => ({ from: f, path: t })) });
  }
  if (sub === '/move' && req.method() === 'POST') {
    const { from, to } = body(req);
    if (map.has(to) || isDir(map, to)) return no(`'${to}' already exists`);
    if (under(to, from)) return no(`'${to}' is '${from}' itself or inside it`);
    if (![...map.keys()].some((k) => under(k, from))) return no(`no '${from}' in ${opts.name}`);
    move(from, to);
    return json(route, 200, { from, path: to });
  }
  if (sub === '' && req.method() === 'DELETE') {
    const rels = q.getAll('path').map((x) => x.replace(/^\/+|\/+$/g, ''));
    if (!rels.length || rels.some((x) => !x)) return no(`${opts.name} itself cannot be removed`);
    if (rels.some((x) => ![...map.keys()].some((k) => under(k, x)))) return no(`no such entry in ${opts.name}`);
    if (opts.trash && !rels.every((x) => under(x, '.trash'))) { for (const x of rels) move(x, `.trash/${x}`); return json(route, 200, { deleted: rels, trash: rels.map((x) => `.trash/${x}`) }); }
    for (const x of rels) for (const k of [...map.keys()].filter((k) => under(k, x))) map.delete(k);
    return json(route, 200, { deleted: rels.length === 1 ? rels[0] : rels });
  }
  return json(route, 404, { error: { code: 'not_found', message: 'no such api' } });
}

// the inference server behind /chat/api/ (m00nny_utils torch/inference/server.py, OpenAI's shapes): one model, and
// an answer as server-sent events — `mode` ok, down (nginx's 502, the server unreachable) or slow (the answer after
// `slowMs`, for stopping one); `asked` keeps every request's body
let chatState;
const resetChat = () => { chatState = { mode: 'ok', slowMs: 4000, asked: [], answer: (q) => `**받은 말**: ${q}\n\n- 하나\n- 둘\n\n$x^2$` }; };

function reset() {
  kept = {};
  for (const s of Object.values(store)) s.clear();
  resetChat();
  said = new Map();
  extraCards = [];
  gone = new Set();
  added = new Map();
  uid = 'tester';
  calendars = [{ id: 'u-1', owner: 'tester', kind: 'user', name: '내 캘린더', color: '', main: true, created: 1 },
               { id: 'g-1', owner: 'lab', kind: 'group', name: 'lab', color: '#33aa55', main: true, created: 2 }];
  events = []; feeds = []; seq = 0; tasks = []; ties = []; devices = []; slowLinks = 0; slowPlaces = 0;
  lab = { base: [], groups: [{ id: 'admin', title: '관리자', keys: ALL.slice() }], grants: {} };
  labRights = ALL.slice();
  resetWork();
  resetStores();
  resetApprovals();
  resetBoard();
  vaults = [{ id: 'v1', name: 'Research', path: '/data/tester/Research', status: 'ok', reason: '', created: 1 }];
  folders = new Set();
  files = new Map([
    ['Home.md', { text: '# Home\n\nStart at [[Ideas/Operators]] and [[Lie algebras|the algebras]]. An operator $T$ acts. #math\n\n$$\\int_0^1 x\\,dx = \\tfrac12$$\n', mtime: 3 }],
    ['Ideas/Operators.md', { text: '# Operators\n\nSee [[Home]] and [[Missing note]]. #draft\n', mtime: 2 }],
    ['Lie algebras.md', { text: 'The algebras: $[x, y]$, a bracket. Back to [[Ideas/Operators#Chain]].\n', mtime: 1 }],
    ['Wide.md', { text: '# Wide\n\nA table wider than the page, and a long code line.\n\n| ' + [...Array(14)].map((_, i) => `column ${i + 1} with a long heading`).join(' | ') + ' |\n|' + ' --- |'.repeat(14) + '\n| ' + [...Array(14)].map((_, i) => `cell ${i + 1} of the only row`).join(' | ') + ' |\n\n```\n' + 'x'.repeat(400) + '\n```\n', mtime: 0 }],
  ]);
}
reset();

const json = (route, status, body) => route.fulfill({ status, contentType: 'application/json; charset=utf-8', body: JSON.stringify(body) });
const file = (route, root, rel) => {
  const p = path.join(root, rel);
  if (!p.startsWith(root) || !fs.existsSync(p) || fs.statSync(p).isDirectory()) return route.fulfill({ status: 404, body: 'not found' });
  return route.fulfill({ status: 200, contentType: TYPES[path.extname(p)] || 'application/octet-stream', body: fs.readFileSync(p) });
};
const cookie = (req, name) => (new RegExp(`(?:^|; )${name}=([^;]*)`).exec(req.headers().cookie || '') || [])[1];
const body = (req) => JSON.parse(req.postData() || '{}');

// uploads in pieces (portal/uploads.py): one protocol for every place. The mock's piece is 8 bytes, so a file takes several;
// `taken` says whether a name stands in the place, `put` puts the whole there
const sending = new Map();
let sendingN = 0;
function uploaded(route, req, id, taken, put) {
  const CHUNK = 8;
  const free = (p) => {
    if (!taken(p)) return p;
    const i = p.lastIndexOf('/'), head = p.slice(0, i + 1), name = p.slice(i + 1), dot = name.lastIndexOf('.');
    const [stem, ext] = dot > 0 ? [name.slice(0, dot), name.slice(dot)] : [name, ''];
    for (let n = 2; ; n++) { const c = `${head}${stem} (${n})${ext}`; if (!taken(c)) return c; }
  };
  if (!id && req.method() === 'POST') {
    const d = body(req);
    if (taken(d.path) && d.rename !== true) return json(route, 409, { error: { code: 'conflict', message: `이미 있는 이름입니다: ${d.path}` } });
    const u = { id: `u${++sendingN}`, path: free(d.path), size: d.size, parts: [], at: 0 };
    if (!u.size) { put(u.path, Buffer.alloc(0)); return json(route, 201, { path: u.path, size: 0, done: true }); }
    sending.set(u.id, u);
    return json(route, 201, { id: u.id, path: u.path, size: u.size, offset: 0, chunk: CHUNK });
  }
  const u = sending.get(id);
  if (!u) return json(route, 404, { error: { code: 'not_found', message: '그런 올리기가 없습니다.' } });
  if (req.method() === 'GET') return json(route, 200, { id, path: u.path, size: u.size, offset: u.at, chunk: CHUNK });
  if (req.method() === 'DELETE') { sending.delete(id); return json(route, 200, { cancelled: id }); }
  const at = Number(new URL(req.url()).searchParams.get('offset'));
  const data = req.postDataBuffer() || Buffer.alloc(0);
  if (at !== u.at) return json(route, 409, { error: { code: 'conflict', message: `the upload stands at ${u.at}` } });
  u.parts.push(data);
  u.at += data.length;
  if (u.at < u.size) return json(route, 200, { id, offset: u.at });
  const path = free(u.path);
  put(path, Buffer.concat(u.parts));
  sending.delete(id);
  return json(route, 200, { path, size: u.size, done: true });
}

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
      pages: uid ? here().map(({ app, module, paths }) => ({ app, module, paths })) : [], kinds: uid ? Object.assign({}, ...here().map((x) => x.kinds)) : {},
      parts: uid ? Object.fromEntries(here().filter((x) => x.provides).map((x) => [x.app, x.provides])) : {}, menu: [], sizes: SIZES, grid: GRID, look: LOOK });
  }
  if (/^\/apps\/(wordgen|eq-sandbox)\/api\/me$/.test(p)) return json(route, 200, { uid });
  if (p.startsWith('/auth/static/')) return file(route, STATIC, p.slice('/auth/static/'.length));
  let m;
  if ((m = /^\/apps\/(site|eq-sandbox|wordgen|inference)\/api\/store(?:\/([a-z0-9_.-]{1,64}))?$/.exec(p))) {
    const s = store[m[1]];
    if (!m[2]) return json(route, 200, { keys: [...s.keys()].map((key) => ({ key })) });
    if (req.method() === 'GET') { const v = s.get(m[2]); return v === undefined ? json(route, 404, { error: 'no such key' }) : route.fulfill({ status: 200, contentType: 'application/json', body: v }); }
    if (req.method() === 'PUT') { s.set(m[2], req.postData() || 'null'); return route.fulfill({ status: 204, body: '' }); }
    if (req.method() === 'DELETE') { s.delete(m[2]); return route.fulfill({ status: 204, body: '' }); }
    return json(route, 404, { error: 'no such api' });
  }
  if (p.startsWith('/account/api/v1/') && !p.startsWith('/account/api/v1/projects')) {
    const rest = p.slice('/account/api/v1'.length);
    if (rest === '/me' && req.method() === 'GET') return json(route, 200, { user: ME, roles: ['admin'], shells: ['/bin/bash', '/bin/zsh'], requests: true, invites: true,
      may: { view_users: true, create_user: true, review_requests: true, manage_invites: true } });
    if (rest === '/me' || rest === '/me/password') return json(route, 200, {});
    if (rest === '/users') return json(route, 200, USERS.filter((u) => !q.get('q') || JSON.stringify(u).includes(q.get('q'))));
    const one = /^\/users\/([a-z0-9_-]+)$/.exec(rest);
    if (one) {
      const u = USERS.find((x) => x.uid === one[1]);
      if (!u) return json(route, 404, { error: { code: 'not_found', message: 'no such user' } });
      return json(route, 200, { user: { ...u, uid_number: 10002, gid_number: 10002, home: `/home/${u.uid}`, login_shell: '/bin/bash', failed_logins: 0 },
        may: { reset_password: true, unlock: true, set_enabled: true, delete_user: true, manage_groups: true }, addable_groups: ['admin', 'lab'] });
    }
    if (rest === '/requests') return json(route, 200, [{ id: 'r1', uid: 'carol', name: '캐롤', mail: 'carol@example.org', created: 1765000000,
      purpose: '실험실의 공유 노트와 캘린더를 쓰려고 신청합니다. 다음 학기 세미나 준비에 씁니다.' }]);
    if (rest === '/invites') return json(route, 200, [{ id: 'i1', note: '새로 온 학생에게', created_by: 'tester', created: 1765000000, expires: 1765600000 }]);
    return json(route, 404, { error: { code: 'not_found', message: 'no such api' } });
  }
  if (p === '/account/api/v1/projects') return json(route, 200, { projects: [{ cn: 'lab', title: '실험실', member: true, role: 'owner', members: ['tester', 'bob'] }], may_create: true });
  if (p === '/account/api/v1/projects/lab' && req.method() === 'GET') return json(route, 200, labView());
  if (p === '/account/api/v1/projects/chain' && req.method() === 'GET') return json(route, 200, { ...labView(), cn: 'chain', gid: 30002, title: '사슬', storage: '/project/chain', storage_ready: true });
  if (p === '/account/api/v1/projects/lab/base' && req.method() === 'PUT') { lab.base = ALL.filter((k) => (body(req).keys || []).includes(k)); return json(route, 200, labView()); }
  if ((m = /^\/account\/api\/v1\/projects\/lab\/roles\/([\w-]+)$/.exec(p))) {
    if (req.method() === 'DELETE') { lab.groups = lab.groups.filter((g) => g.id !== m[1]); return json(route, 200, labView()); }
    const d = body(req), keys = ALL.filter((k) => (d.keys || []).includes(k));
    if (m[1] === 'new') lab.groups.push({ id: `r${++seq}`, title: d.title, keys });
    else { const g = lab.groups.find((x) => x.id === m[1]); if (!g) return json(route, 403, { error: '그런 권한 그룹이 없습니다.' }); g.keys = keys; if (g.id !== 'admin') g.title = d.title || g.title; }
    return json(route, 200, labView());
  }
  if ((m = /^\/account\/api\/v1\/projects\/lab\/members\/(\w+)\/roles\/([\w-]+)$/.exec(p))) {
    const held = lab.grants[m[1]] || [];
    lab.grants[m[1]] = req.method() === 'PUT' ? [...held.filter((r) => r !== m[2]), m[2]] : held.filter((r) => r !== m[2]);
    if (!lab.grants[m[1]].length) delete lab.grants[m[1]];
    return json(route, 200, labView());
  }
  // the inference server
  if (p.startsWith('/chat/api/v1/')) {
    if (!uid) return json(route, 401, { error: { message: 'sign in first' } });
    if (chatState.mode === 'down') return route.fulfill({ status: 502, contentType: 'text/html', body: '<html><body><h1>502 Bad Gateway</h1></body></html>' });
    if (p === '/chat/api/v1/models') return json(route, 200, { object: 'list', data: [{ id: 'gemma-test', object: 'model', owned_by: 'm00nny_utils' }] });
    if (p === '/chat/api/v1/chat/completions' && req.method() === 'POST') {
      const asked = body(req);
      chatState.asked.push(asked);
      if (chatState.mode === 'slow') await new Promise((r) => setTimeout(r, chatState.slowMs));
      const last = [...asked.messages].reverse().find((x) => x.role === 'user');
      const id = `chatcmpl-${chatState.asked.length}`;
      const ev = (o) => `data: ${JSON.stringify({ id, object: 'chat.completion.chunk', created: 1767000000, model: 'gemma-test', ...o })}\n\n`;
      const parts = [ev({ choices: [{ index: 0, delta: { role: 'assistant' }, finish_reason: null }] }),
        ...chatState.answer(last ? last.content : '').match(/[\s\S]{1,6}/g).map((c) => ev({ choices: [{ index: 0, delta: { content: c }, finish_reason: null }] })),
        ev({ choices: [{ index: 0, delta: {}, finish_reason: 'stop' }] }), 'data: [DONE]\n\n'];
      try { return await route.fulfill({ status: 200, contentType: 'text/event-stream', body: parts.join('') }); } catch { return undefined; }  // one the page stopped
    }
    return json(route, 404, { error: { message: 'no such api' } });
  }
  // the calendar
  if (p.startsWith('/calendar/api/v1/')) {
    if (!uid) return json(route, 401, { error: 'sign in first' });
    const rest = p.slice('/calendar/api/v1/'.length);
    if (rest === 'calendars' && req.method() === 'GET') return json(route, 200, { calendars, projects: ['lab'], rights: { lab: labRights } });
    if (rest === 'calendars' && req.method() === 'POST') {
      const d = body(req);
      if (!d.name) return json(route, 400, { error: 'name 을(를) 적으세요.' });
      const c = { id: `${d.group ? 'g' : 'u'}-${++seq}`, owner: d.group || uid, kind: d.group ? 'group' : 'user', name: d.name, color: d.color || '', main: false, created: 3 };
      calendars.push(c); return json(route, 201, c);
    }
    if ((m = /^calendars\/([\w-]+)$/.exec(rest))) {
      const c = calendars.find((x) => x.id === m[1]);
      if (!c) return json(route, 404, { error: '그런 캘린더가 없습니다.' });
      if (req.method() === 'PATCH') { const d = body(req); if ('name' in d) c.name = d.name; if ('color' in d) c.color = d.color; return json(route, 200, c); }
      if (req.method() === 'DELETE') { if (c.main) return json(route, 409, { error: '기본 캘린더는 지울 수 없습니다.' }); calendars = calendars.filter((x) => x !== c); events = events.filter((e) => e.cal !== c.id); return route.fulfill({ status: 204, body: '' }); }
    }
    if (rest === 'devices' && req.method() === 'GET') return json(route, 200, { devices: devices.map(({ password, ...d }) => d), url: `${ORIGIN}/calendar/dav/`, username: uid });
    if (rest === 'devices' && req.method() === 'POST') {
      const name = (body(req).name || '').trim();
      if (!name) return json(route, 400, { error: 'name 을(를) 적으세요.' });
      const d = { id: `d${++seq}`, name, created: seq, last_used: 0, password: `pw-${seq}-xxxxxxxxxxxxxxxxxxxx` };
      devices.push(d); return json(route, 201, { ...d, username: uid, url: `${ORIGIN}/calendar/dav/` });
    }
    if ((m = /^devices\/(\w+)$/.exec(rest)) && req.method() === 'DELETE') { const n = devices.length; devices = devices.filter((d) => d.id !== m[1]); return n === devices.length ? json(route, 404, { error: '그런 기기가 없습니다.' }) : route.fulfill({ status: 204, body: '' }); }
    if (rest === 'members' && req.method() === 'GET') return json(route, 200, { group: q.get('group'), members: ['bob', 'tester'] });
    if (rest === 'tasklists' && req.method() === 'GET') return json(route, 200, { lists: [{ id: 'mine', name: '내 것만' }, { id: 'assigned', name: '내가 맡은 것만' }, { id: '@lab', name: '프로젝트 lab' }] });
    // the to-dos and the links (portal/todo.py): what each view holds, one level under another, and what is linked to what
    const shownTask = (x) => ({ ...x, blocks: ties.filter((l) => l.includes(`task:${x.id}`)).map((l) => events.find((e) => l.includes(`event:${e.id}`))).filter(Boolean)
      .sort((a, b) => a.start.localeCompare(b.start)).map((e) => ({ id: e.id, cal: e.cal, summary: e.summary, start: e.start, end: e.end, allday: e.allday })) });
    if (rest === 'tasks' && req.method() === 'GET') {
      const list = q.get('list') || 'mine', own = (x) => !x.group && x.by === uid;
      const has = list[0] === '@' ? (x) => x.group === list.slice(1) : { mine: own, assigned: (x) => x.assignee === uid, all: (x) => own(x) || x.assignee === uid, every: (x) => own(x) || !!x.group }[list];
      if (!has) return json(route, 400, { error: 'list' });
      return json(route, 200, { tasks: tasks.filter(has).sort((a, b) => (a.done - b.done) || (a.done ? b.updated - a.updated : a.rank - b.rank)).map(shownTask) });
    }
    if (rest === 'tasks' && req.method() === 'POST') {
      const d = body(req), text = (d.text || '').trim();
      if (!text) return json(route, 400, { error: 'text 을(를) 적으세요.' });
      if (d.due && !/^\d{4}-\d{2}-\d{2}$/.test(d.due)) return json(route, 400, { error: 'due 는 날짜(2026-11-02)입니다.' });
      return json(route, 201, shownTask(newTask({ ...d, text })));
    }
    if (rest === 'tasks/clear-done' && req.method() === 'POST') { const n = tasks.filter((x) => x.done && !x.group).length; tasks = tasks.filter((x) => !x.done || x.group); return json(route, 200, { removed: n }); }
    if ((m = /^tasks\/(\w+)\/block$/.exec(rest)) && req.method() === 'POST') {
      const x = tasks.find((y) => y.id === m[1]), d = body(req);
      if (!x) return json(route, 404, { error: '그런 할 일이 없습니다.' });
      const end = d.end || new Date(new Date(d.start).getTime() + (x.est || 60) * 60000).toISOString().replace(/\.\d{3}Z$/, 'Z');
      const e = { id: `e${++seq}`, cal: d.cal || 'u-1', summary: x.text, description: '', location: '', start: d.start, end, allday: false, rrule: '', exdates: [], status: 'CONFIRMED',
                  created: 1, created_by: uid, updated: 1, updated_by: uid, seq: 0, assignee: '' };
      events.push(e); ties.push([`event:${e.id}`, `task:${x.id}`]);
      if (d.day && !x.day) x.day = d.day;
      return json(route, 201, { event: e, task: shownTask(x) });
    }
    if ((m = /^tasks\/(\w+)$/.exec(rest))) {
      const x = tasks.find((y) => y.id === m[1]);
      if (!x) return json(route, 404, { error: '그런 할 일이 없습니다.' });
      if (req.method() === 'GET') return json(route, 200, shownTask(x));
      if (req.method() === 'PATCH') {
        const d = body(req); for (const k of TASK_FIELDS) if (k in d) x[k] = d[k];
        x.updated = Date.now() / 1000 + ++seq / 1000;
        if ('done' in d) { x.done_at = d.done ? x.updated : 0; if (d.done) x.state = ''; }
        if (d.done && x.rrule === 'FREQ=DAILY') { newTask({ ...x, id: undefined, rrule: '' }); const next = d.today.slice(0, 8) + String(+d.today.slice(8) + 1).padStart(2, '0'); Object.assign(x, { done: false, done_at: 0, day: x.day && next, due: x.due && next }); }
        return json(route, 200, shownTask(x));
      }
      if (req.method() === 'DELETE') { tasks = tasks.filter((y) => y !== x && y.parent !== x.id); ties = ties.filter((l) => !l.includes(`task:${x.id}`)); return route.fulfill({ status: 204, body: '' }); }
    }
    if (rest === 'links/moved' && req.method() === 'POST') { const d = body(req), at = (s) => (d.from.endsWith('/') ? s.startsWith(d.from) : s === d.from); ties = ties.map((l) => l.map((s) => (at(s) ? d.to + s.slice(d.from.length) : s))); return json(route, 200, { moved: 1 }); }
    if (rest === 'links' && req.method() === 'POST') { const d = body(req); ties.push([d.a, d.b].sort()); return json(route, 201, { a: d.a, b: d.b }); }
    if (rest === 'links' && req.method() === 'DELETE') { const a = q.get('a'), b = q.get('b'); ties = ties.filter((l) => !(l.includes(a) && l.includes(b))); return route.fulfill({ status: 204, body: '' }); }
    if (rest === 'links' && req.method() === 'GET') {
      const of = q.get('of');
      return json(route, 200, { of, links: ties.filter((l) => l.includes(of)).map((l) => l.find((s) => s !== of)).map((address) => {
        const [kind, id] = [address.slice(0, address.indexOf(':')), address.slice(address.indexOf(':') + 1)];
        if (kind === 'task') { const x = tasks.find((y) => y.id === id); return x && { address, kind, id, title: x.text, done: x.done, due: x.due, day: x.day, group: x.group }; }
        if (kind === 'event') { const e = events.find((y) => y.id === id); return e && { address, kind, id, title: e.summary, start: e.start, end: e.end, allday: e.allday, cal: e.cal }; }
        return { address, kind, vault: id.slice(0, id.indexOf('/')), path: id.slice(id.indexOf('/') + 1) };
      }).filter(Boolean) });
    }
    if (rest === 'events' && req.method() === 'GET') {
      const lo = parse(q.get('from')), hi = parse(q.get('to'));
      const want = (q.get('cal') || '').split(',').filter(Boolean);
      const out = events.filter((e) => !want.length || want.includes(e.cal)).flatMap((e) => expand(e, lo, hi)).sort((a, b) => a.start.localeCompare(b.start))
        .map((e) => ({ ...e, tasks: ties.filter((l) => l.includes(`event:${e.id}`)).map((l) => tasks.find((x) => l.includes(`task:${x.id}`))).filter(Boolean).map((x) => ({ id: x.id, text: x.text, done: x.done })) }));
      return json(route, 200, { events: out });
    }
    if (rest === 'events' && req.method() === 'POST') {
      const d = body(req);
      if (!d.summary) return json(route, 400, { error: '제목 을(를) 적으세요.' });
      const e = { id: `e${++seq}`, cal: d.cal, summary: d.summary, description: d.description || '', location: d.location || '', start: d.start,
                  end: d.end || d.start, allday: !!d.allday, rrule: d.rrule || '', exdates: d.exdates || [], status: 'CONFIRMED', created: 1, created_by: uid, updated: 1, updated_by: uid, seq: 0, assignee: d.assignee || '' };
      events.push(e);
      return json(route, 201, e);
    }
    if ((m = /^events\/(\w+)$/.exec(rest))) {
      const e = events.find((x) => x.id === m[1]);
      if (!e) return json(route, 404, { error: '그런 일정이 없습니다.' });
      if (req.method() === 'GET') return json(route, 200, e);
      if (req.method() === 'PATCH') { Object.assign(e, body(req), { seq: e.seq + 1, updated_by: uid }); return json(route, 200, e); }
      if (req.method() === 'DELETE') { events = events.filter((x) => x !== e); ties = ties.filter((l) => !l.includes(`event:${e.id}`)); return route.fulfill({ status: 204, body: '' }); }
    }
    if (rest === 'feeds' && req.method() === 'GET') return json(route, 200, { feeds: feeds.map((f) => ({ ...f, url: `${ORIGIN}/calendar/feed/${f.token}.ics` })) });
    if (rest === 'feeds' && req.method() === 'POST') { const f = { token: `tok${++seq}`, cals: body(req).cals || [], name: body(req).name || '', created: 1 }; feeds.push(f); return json(route, 201, { ...f, url: `${ORIGIN}/calendar/feed/${f.token}.ics` }); }
    if ((m = /^feeds\/(\w+)$/.exec(rest)) && req.method() === 'DELETE') { feeds = feeds.filter((f) => f.token !== m[1]); return route.fulfill({ status: 204, body: '' }); }
    return json(route, 404, { error: 'no such api' });
  }
  // the vault
  if (p.startsWith('/vault/api/v1/')) {
    if (!uid) return json(route, 401, { error: 'sign in first' });
    const rest = p.slice('/vault/api/v1/'.length);
    if (rest === 'storage' && req.method() === 'GET') return json(route, 200, { places: STORAGE });
    if ((m = /^storage\/(\w+)\/files(\/.*)?$/.exec(rest))) {
      const map = stores.get(m[1]);
      if (!map) return json(route, 404, { error: '그런 저장소가 없습니다.' });
      return placeFiles(route, req, m[2] || '', q, map, { name: 'storage', trash: true, where: STORAGE.find((x) => x.id === m[1]).path });
    }
    if (rest === 'vaults' && req.method() === 'GET') return json(route, 200, { vaults, roots: places.filter((p) => p.ready).map((p) => p.path), places });  // my storage, and a project's
    if (rest === 'vaults' && req.method() === 'POST') {
      const d = body(req), where = '/data/tester';
      if (d.path && d.path.split('/').includes('..')) return json(route, 400, { error: "경로에 '..' 은 쓰지 않습니다." });
      if (!d.path || !(d.path === where || d.path.startsWith(`${where}/`))) return json(route, 400, { error: `${d.path} 은(는) 볼트로 등록할 수 있는 곳이 아닙니다. 등록할 수 있는 곳: ${where} 안의 폴더` });
      // a folder that is not there: asked about first ({error: {code: 'missing'}}), made when the person says so
      if (/Nowhere/.test(d.path) && d.create !== true) return json(route, 404, { error: { code: 'missing', message: `${d.path} 폴더가 없습니다. 만들까요?` } });
      const gone = /Gone/.test(d.path);  // registered while its storage was not reached: root says later that it is not there
      const v = { id: `v${vaults.length + 1}`, name: d.name || d.path.split('/').pop(), path: d.path, status: gone ? 'error' : 'ok', missing: gone,
                  reason: gone ? '그 폴더가 없습니다. 폴더를 만들거나, 경로를 고쳐 다시 등록하세요.' : '', created: 2 };
      vaults.push(v); return json(route, 201, v);
    }
    if ((m = /^vaults\/(\w+)$/.exec(rest))) {
      const v = vaults.find((x) => x.id === m[1]);
      if (!v) return json(route, 404, { error: '그런 볼트가 없습니다.' });
      if (req.method() === 'PATCH') { const name = (body(req).name || '').trim(); if (!name) return json(route, 400, { error: '이름을 적으세요.' }); v.name = name; return json(route, 200, v); }
      if (req.method() === 'DELETE') { vaults = vaults.filter((x) => x !== v); return route.fulfill({ status: 204, body: '' }); }
    }
    if ((m = /^vaults\/(\w+)\/create$/.exec(rest)) && req.method() === 'POST') {
      const v = vaults.find((x) => x.id === m[1]);
      if (!v) return json(route, 404, { error: '그런 볼트가 없습니다.' });
      v.status = 'ok'; v.reason = ''; v.missing = false;  // the folder made, as the person
      return json(route, 200, v);
    }
    if ((m = /^vaults\/(\w+)\/retry$/.exec(rest)) && req.method() === 'POST') {
      const v = vaults.find((x) => x.id === m[1]);
      if (!v) return json(route, 404, { error: '그런 볼트가 없습니다.' });
      v.status = 'ok'; v.reason = '';  // the folder was made meanwhile
      return json(route, 200, v);
    }
    if ((m = /^vaults\/(\w+)\/upload(?:\/(\w+))?$/.exec(rest))) {
      return uploaded(route, req, m[2], (x) => files.has(x) || folders.has(x), (x, data) => files.set(x, data.toString()));
    }
    if ((m = /^vaults\/(\w+)\/mkdir$/.exec(rest)) && req.method() === 'POST') {
      const d = body(req).path;
      if (files.has(d) || folders.has(d) || [...files.keys()].some((k) => k.startsWith(`${d}/`))) return json(route, 409, { error: `이미 있는 이름입니다: ${d}` });
      folders.add(d); return json(route, 201, { path: d });
    }
    if ((m = /^vaults\/(\w+)\/move$/.exec(rest)) && req.method() === 'POST') {
      const d = body(req);
      const held = [...files.keys()].filter((k) => k.startsWith(`${d.from}/`));
      if (folders.has(d.from) || held.length) {  // a folder moves with what it holds
        if (d.to === d.from || d.to.startsWith(`${d.from}/`)) return json(route, 400, { error: `폴더를 제 안으로 옮길 수 없습니다: ${d.to}` });
        for (const k of held) { files.set(d.to + k.slice(d.from.length), files.get(k)); files.delete(k); }
        for (const f of [...folders]) if (f === d.from || f.startsWith(`${d.from}/`)) { folders.delete(f); folders.add(d.to + f.slice(d.from.length)); }
        if (!held.length) folders.add(d.to);
        return json(route, 200, { path: d.to });
      }
      if (!files.has(d.from)) return json(route, 404, { error: `그런 노트가 없습니다: ${d.from}` });
      if (files.has(d.to)) return json(route, 409, { error: `이미 있는 이름입니다: ${d.to}` });
      files.set(d.to, files.get(d.from)); files.delete(d.from); return json(route, 200, { from: d.from, to: d.to });
    }
    if ((m = /^vaults\/(\w+)\/(\w+)$/.exec(rest))) {
      if (!vaults.find((v) => v.id === m[1])) return json(route, 404, { error: '그런 볼트가 없습니다.' });
      const what = m[2], rel = q.get('path') || '';
      if (what === 'tree') return json(route, 200, tree());
      if (what === 'file' && req.method() === 'GET') { const f = files.get(rel); return f ? json(route, 200, { path: rel, text: f.text, sha256: sha(f.text), mtime: f.mtime, size: f.text.length }) : json(route, 404, { error: `그런 노트가 없습니다: ${rel}` }); }
      if (what === 'file' && req.method() === 'PUT') {
        const f = files.get(rel), given = req.headers()['if-match'];
        if (f && !given) return json(route, 409, { error: '이미 있는 노트입니다. 지금 내용을 읽은 뒤 고치세요.' });
        if (f && given !== sha(f.text)) return json(route, 412, { error: '그 사이 다른 데서 고쳐졌습니다. 다시 읽은 뒤 고치세요.' });
        const text = body(req).text; files.set(rel, { text, mtime: Date.now() / 1000 });
        return json(route, 200, { path: rel, sha256: sha(text), mtime: Date.now() / 1000, size: text.length });
      }
      if (what === 'file' && req.method() === 'DELETE') {
        const held = [...files.keys()].filter((k) => k.startsWith(`${rel}/`)), dir = folders.has(rel) || held.length > 0;  // a folder goes whole
        for (const k of held) files.delete(k);
        for (const f of [...folders]) if (f === rel || f.startsWith(`${rel}/`)) folders.delete(f);
        if (!dir && !files.delete(rel)) return json(route, 404, { error: 'no such note' }); return json(route, 200, { path: rel, trash: `.trash/${rel}` }); }
      if (what === 'search') { const s = (q.get('q') || '').toLowerCase(); const hits = s ? [...files].filter(([, f]) => f.text.toLowerCase().includes(s)).map(([path_, f]) => ({ path: path_, title: path_.split('/').pop().replace(/\.md$/, ''), snippet: f.text.slice(0, 60) })) : []; return json(route, 200, { q: s, hits }); }
      if (what === 'links' && slowLinks) { await new Promise((r) => setTimeout(r, slowLinks)); }
      if (what === 'links') { const own = links((files.get(rel) || { text: '' }).text).map((x) => ({ path: resolve(x), text: x })); const back = [...files].filter(([src, f]) => src !== rel && links(f.text).some((x) => resolve(x) === rel)).map(([src]) => src).sort(); return json(route, 200, { path: rel, links: own, backlinks: back }); }
      if (what === 'recent') return json(route, 200, { notes: [...files].filter(([k]) => k.endsWith('.md')).sort((a, b) => b[1].mtime - a[1].mtime).slice(0, +(q.get('n') || 10)).map(([k, f]) => ({ path: k, title: k.split('/').pop().replace(/\.md$/, ''), mtime: f.mtime, size: f.text.length })) });
      if (what === 'tags') {  // portal/vault.py tags(): each tag with the notes that carry it, the most first
        const count = new Map();
        for (const [, f] of files) for (const tag of new Set([...f.text.matchAll(/(?:^|\s)#([\w/-]+)/g)].map((x) => x[1]))) count.set(tag, (count.get(tag) || 0) + 1);
        return json(route, 200, { tags: [...count].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1)).map(([tag, notes]) => ({ tag, notes })) });
      }
      if (what === 'raw') return route.fulfill({ status: 404, body: 'not found' });
    }
    return json(route, 404, { error: 'no such api' });
  }
  if (req.method() === 'GET' && p === '/agents/api/v1/keys') return json(route, 200, [{ ref: 'anthropic/main', provider: 'anthropic', label: 'main', fingerprint: 'sk-…3f2a',
    status: 'ok', format: 'anthropic', base_url: '', last_used: 1765000000, used_by: ['daily'], models_listed: true, models: ['claude-x', 'claude-y'], levels: { 'claude-x': ['low', 'medium', 'high', 'xhigh', 'max'] } },
    { ref: 'gemini/main', provider: 'gemini', label: 'main', fingerprint: 'AIza…e5hU', status: 'ok', format: 'gemini', base_url: '', last_used: 1765000000, used_by: [], models_listed: true,
      models: ['gemini-flash', 'gemini-pro', 'gemini-tiny'], levels: { 'gemini-pro': ['low', 'medium', 'high'], 'gemini-tiny': [] } }]);
  if (req.method() === 'GET' && p === '/agents/api/v1/options') return json(route, 200, { providers: ['anthropic', 'openai', 'custom'], formats: ['anthropic', 'openai-chat'], roles: ['lead', 'worker', 'verifier'], context: ['full', 'trim'], handoff: ['digest', 'all'],
    retention: ['all', 'verified'], efforts: ['', ...EFFORTS], effort_order: Object.fromEntries(EFFORTS.map((e, i) => [e, [...EFFORTS].sort((a, b) => Math.abs(EFFORTS.indexOf(a) - i) - Math.abs(EFFORTS.indexOf(b) - i) || EFFORTS.indexOf(a) - EFFORTS.indexOf(b))])), policies: ['default', 'dev'], defaults: { max_agents: 3, max_spawns: 12, max_depth: 2, max_steps: 40, max_tokens: 0, max_cost: 0, context: 'trim', handoff: 'digest', retention: 'verified', policy: 'default', effort: '' }, max_routes: 8 });
  if (req.method() === 'PUT' && p.startsWith('/agents/api/v1/presets/')) { const name = p.split('/').pop(), b = body(req); kept[name] = b; return json(route, 200, { name, title: b.title, goal: b.goal, grant: b.grant, flow: b.flow, schedules: [] }); }
  if (req.method() === 'GET' && p === '/agents/api/v1/presets') return json(route, 200, [{ name: 'daily', title: '아침 보고', goal: '오늘의 보고를 쓴다', schedules: [],
    flow: { start: 'a', max_visits: 3, edges: [], steps: [{ id: 'a', title: '보고', key: 'anthropic/main', provider: 'anthropic', model: 'claude-x', command: '오늘의 보고를 쓴다', team: false, x: 0, y: 0 }] } }]);
  if (req.method() === 'GET' && p === '/agents/api/v1/runs') return json(route, 200, [
    { id: 'run:a1', title: '아침 보고', preset: 'daily', phase: 'done', agents: 1, tokens: 12000, requested_by: 'me', requested: 1765000000 },
    { id: 'run:a2', title: '긴 조사 — 여러 블럭을 거치는 실행', preset: '', phase: 'requested', agents: 3, tokens: 0, requested_by: 'model', requested: 1765003600 }]);
  if (/\/agents\/api\/v1\/runs\/run:a[12]$/.test(decodeURIComponent(p)) && req.method() === 'GET') {  // the list's runs, bare
    const id = decodeURIComponent(p).split('/').pop(), asked = id === 'run:a2';
    return json(route, 200, { id, title: asked ? '긴 조사' : '아침 보고', phase: asked ? 'requested' : 'done', state: 'closed', requested_by: asked ? 'model' : 'user', goal: '오늘의 보고', input: '', preset: asked ? null : 'daily',
      recipe: { input: '', title: '', grant: {}, flow: null }, error: null, grant: null, flow: null, flow_path: [], flow_end: null, proposal: null, approve_url: asked ? '/approvals/runs/run:a2' : null,
      usage: { input: 0, output: 0, cache_read: 0 }, tree: [], result: null, board: [], branches: null });
  }
  if (decodeURIComponent(p) === '/agents/api/v1/runs/run:b1' && req.method() === 'GET') {  // a run that ended, with its branches (agents/branches.py)
    return json(route, 200, { id: 'run:b1', title: '노트 정리', phase: 'done', state: 'closed', requested_by: 'user', goal: '노트 정리', input: '노트 정리', preset: 'daily',
      recipe: { input: '노트 정리', title: '', grant: {}, flow: null }, error: null, warnings: [],
      grant: { routes: [{ key: 'anthropic/main', model: 'claude-x', roles: ['lead', 'worker'] }], max_agents: 2, max_spawns: 6, max_depth: 1, max_steps: 40, max_tokens: 0, max_cost: 0, context: 'trim', retention: 'verified', policy: 'dev' }, flow: null, flow_path: [], flow_end: null, proposal: null, approve_url: null,
      usage: { input: 10, output: 20, cache_read: 0 }, tree: [], result: { outcome: 'done', text: '정리했습니다', notes: [] }, board: [],
      branches: { branch: 'run/b1', why: '', repos: [
        { repo: '/Workspace/RefHandbookMCP', state: 'merged', files: 3, why: '', into: 'dev', made: true },
        { repo: '/Workspace/NNG-lean', state: 'kept', files: 1, why: 'conflicts:\nREADME.md', into: 'master', made: true },
        { repo: '/Workspace/OnlineViL', state: 'unchanged', files: 0, why: '', into: 'master', made: true }] } });
  }
  if (p.startsWith('/approvals/api/v1/')) return uid ? approvals(route, req, p.slice('/approvals/api/v1/'.length)) : json(route, 401, { error: { code: 'unauthorized', message: 'sign in first' } });
  if (p.startsWith('/sandbox/api/v1/')) return uid ? sandbox(route, req, p.slice('/sandbox/api/v1/'.length)) : json(route, 401, { error: { code: 'unauthorized', message: 'sign in first' } });
  if (p === '/agents/api/v1/places') { if (slowPlaces) await new Promise((r) => setTimeout(r, slowPlaces)); return json(route, 200, { places: SANDBOX }); }
  const at = /^\/agents\/api\/v1\/places\/(\w+)\/files(\/.*)?$/.exec(p);
  if (at) {
    const place = SANDBOX.find((x) => x.id === at[1]);
    return place ? placeFiles(route, req, at[2] || '', q, mounted.get(at[1]) || work, { name: place.name.slice(1), trash: true, ro: place.ro, where: place.name })
      : json(route, 404, { error: { code: 'not_found', message: `no place ${at[1]}` } });
  }
  if (p.startsWith('/agents/api/v1/files')) {
    if (!uid) return json(route, 401, { error: { code: 'unauthorized', message: 'sign in first' } });
    return placeFiles(route, req, p.slice('/agents/api/v1/files'.length), q, work, { name: 'work', where: '/work' });
  }
  if (p.startsWith('/handbook/api/v1/')) {  // the handbook's graph: read, and the person's edit of a node; {error: {code, message}} as the handbook says it
    if (!uid) return json(route, 401, { error: { code: 'unauthorized', message: 'sign in first' } });
    const id = new URL(req.url()).searchParams.get('id') || '';
    const none = () => json(route, 404, { error: { code: 'not_found', message: `no node '${id}'` } });
    if (p.endsWith('/graph')) return json(route, 200, GRAPH.overview);
    if (p.endsWith('/graph/entry')) return GRAPH.entries[id] ? json(route, 200, { id, ...GRAPH.entries[id] }) : none();
    if (p.endsWith('/tree')) {
      const dir = new URL(req.url()).searchParams.get('dir') || 'down', tree = GRAPH.trees[`${id}|${dir}`];
      return tree ? json(route, 200, tree) : json(route, 200, { root: { id, title: id, type: 'row' }, context: '', direction: dir, total: 0, cut: 0, rows: [] });
    }
    const find = (i) => [...GRAPH.overview.nodes, ...Object.values(GRAPH.entries).flatMap(e => e.nodes)].find(x => x.id === i);
    const shown = (n) => {  // /node: a topic's content is its title; a statement's title is its name and its first line
      const w = said.get(n.id) || {}, type = n.kind || n.type, entry = type === 'entry';
      const content = w.content ?? (entry ? n.title : `${n.title}\n본문`);
      const title = entry ? content : w.content === undefined ? n.title : `${n.title.split(' · ')[0]} · ${content.split('\n')[0]}`;
      return { id: n.id, type, state: n.state || '', author: w.content === undefined ? 'model' : 'user', title, name: '', content, cut: false,
               evidence: entry ? '' : 'measured (job:aa11bb22cc)', out: { ref: 2 }, in: { ref: 1 },
               leaves: entry ? [{ link: 'ref', id: 'n:e1', type: 'object', state: 'established', title: 'E1 · the object', reads: true }, { link: 'ref', id: 'card:geo-where', type: 'card', state: '', title: 'Geo: where things are', reads: false }] : [],
               reaches: [{ link: 'ref', id: 'n:geo', type: 'entry', state: '', title: '로그 차트', reads: true }], ...(entry ? { question: w.question ?? '' } : {}) };
    };
    if (p.endsWith('/node/edit') && req.method() === 'POST') {  // the person's edit: a topic's title or question, a statement's text
      const { id: at, field, value } = body(req), n = find(at);
      if (!n) return json(route, 404, { error: { code: 'not_found', message: `no node '${at}'` } });
      const type = n.kind || n.type, fields = type === 'entry' ? ['title', 'question'] : FIXED_KINDS.includes(type) ? [] : ['text'];
      if (!fields.includes(field)) return json(route, 400, { error: { code: 'invalid', message: `a ${type} takes ${fields.join(', ') || 'nothing'} here` } });
      const text = field === 'title' ? String(value).split(/\s+/).filter(Boolean).join(' ') : String(value).trim();
      said.set(at, { ...(said.get(at) || {}), [field === 'question' ? 'question' : 'content']: text });
      const rests = (GRAPH.entries['n:geo'].links || []).filter((l) => l.t === at && l.kind === 'basis').map((l) => find(l.s).title);
      return json(route, 200, { ...shown(n), rests_on_it: type === 'entry' ? [] : rests });
    }
    const n = find(id);
    return n ? json(route, 200, shown(n)) : none();
  }
  if (p.startsWith('/board/api/v1/')) {  // the handbook's board: {error: {code, message}} as the handbook says it
    if (!uid) return json(route, 401, { error: { code: 'unauthorized', message: 'sign in first' } });
    const B = board, admin = B.admin, rest = p.slice('/board/api/v1/'.length), method = req.method();
    const no = (status, message) => json(route, status, { error: { code: { 403: 'forbidden', 404: 'not_found', 409: 'conflict' }[status] || 'invalid', message } });
    const seen = (x) => !x.hidden || x.author === uid || admin;
    const bare = ({ payload, ...x }) => x;  // eslint-disable-line no-unused-vars
    const now = () => Date.now() / 1000;
    if (rest === '' && method === 'GET') {
      return json(route, 200, { me: { uid, admin }, kinds: ['preset', 'layer'], limits: { title: 80, about: 240, notice: 4000, report: 2000 }, version: '0.12.0', release: admin ? B.release : null,
        shares: B.shares.filter(seen).sort((a, b) => b.updated - a.updated).map(bare),
        notices: [...B.notices].sort((a, b) => Number(b.pinned) - Number(a.pinned) || b.updated - a.updated) });
    }
    if (rest === 'mine' && method === 'GET') return json(route, 200, B.mine);
    const pass = /^releases\/([\d.]+)\/pass$/.exec(rest);
    if (pass && method === 'POST') { B.release = null; return json(route, 200, { passed: pass[1] }); }
    // what stands in the way (refhandbook/reports.py): read by who left it and the administrators, who answer it
    if (rest === 'reports' && method === 'GET') return json(route, 200, { me: { uid, admin }, states: ['open', 'doing', 'done', 'aside'], limits: { report: 2000, answer: 1000 },
      reports: B.reports.filter((r) => admin || r.who.includes(uid)).map(({ who, ...r }) => ({ ...r, people: who.length, mine: who.includes(uid), by: admin ? who : [] })) });
    if (rest === 'reports' && method === 'POST') {
      const r = { id: `r${B.seq++}`, source: 'person', text: String(body(req).text).trim(), at: body(req).at || '', state: 'open', answer: '', n: 1, first: now(), last: now(), who: [uid] };
      B.reports.unshift(r);
      return json(route, 201, r);
    }
    const rep = /^reports\/(\w+)$/.exec(rest);
    if (rep) {
      const r = B.reports.find((x) => x.id === rep[1]);
      if (!r) return no(404, '그런 제보가 없습니다.');
      if (method === 'DELETE') { B.reports.splice(B.reports.indexOf(r), 1); return json(route, 200, { deleted: r.id }); }
      if (!admin) return no(403, '제보에는 관리자가 답합니다.');
      const d = body(req);
      Object.assign(r, { state: d.state, answer: d.answer ?? r.answer, answered: now() });
      return json(route, 200, r);
    }
    if (rest === 'shares' && method === 'POST') {
      const d = body(req);
      const item = (B.mine[d.kind] || []).find((x) => x.name === d.name && !x.why);
      if (!item) return no(404, `no such ${d.kind}: ${d.name}`);
      let x = B.shares.find((y) => y.kind === d.kind && y.name === d.name && y.author === uid);
      if (x) Object.assign(x, { title: d.title || item.title, about: d.about || '', version: x.version + 1, updated: now() });
      else {
        x = { id: `s${++B.seq}`, kind: d.kind, name: d.name, author: uid, title: d.title || item.title, about: d.about || '', version: 1, imports: 0, created: now(), updated: now(),
              hidden: false, hidden_why: null, payload: d.kind === 'preset' ? B.shares[B.shares.length - 1].payload : { script: 'echo hi\n', parents: ['sys:python@3'], env: {}, description: item.title } };
        B.shares.push(x);
      }
      return json(route, 201, bare(x));
    }
    let b;
    if ((b = /^shares\/([^/]+)(?:\/(import|hide|show))?$/.exec(rest))) {
      const x = B.shares.find((y) => y.id === b[1]);
      if (!x || !seen(x)) return no(404, '그런 공유가 없습니다.');
      if (!b[2] && method === 'GET') return json(route, 200, x);
      if (!b[2] && method === 'DELETE') {
        if (x.author !== uid && !admin) return no(403, '자기 공유만 내릴 수 있습니다.');
        B.shares.splice(B.shares.indexOf(x), 1);
        return json(route, 200, { deleted: x.id });
      }
      if (b[2] === 'import') {
        const name = String(body(req).as || x.name).trim().toLowerCase();
        if (B.mine[x.kind].some((y) => y.name === name)) return no(409, `이미 있는 프리셋 이름입니다: ${name}`);
        B.mine[x.kind].push({ name, title: x.title, why: '' });
        x.imports += 1;
        return json(route, 201, { kind: x.kind, name });
      }
      if (!admin) return no(403, '관리자만 숨길 수 있습니다.');
      if (b[2] === 'hide') {
        const why = String(body(req).why || '').trim();
        if (!why) return no(400, '숨기는 까닭 을(를) 적으세요.');
        Object.assign(x, { hidden: true, hidden_why: why });
      } else Object.assign(x, { hidden: false, hidden_why: null });
      return json(route, 200, bare(x));
    }
    if (rest === 'notices' && method === 'POST') {
      if (!admin) return no(403, '공지는 관리자가 씁니다.');
      const d = body(req);
      const n = { id: `n${++B.seq}`, title: d.title, body: d.body, author: uid, pinned: !!d.pinned, created: now(), updated: now() };
      B.notices.push(n);
      return json(route, 201, n);
    }
    if ((b = /^notices\/([^/]+)$/.exec(rest))) {
      if (!admin) return no(403, '공지는 관리자가 씁니다.');
      const n = B.notices.find((y) => y.id === b[1]);
      if (!n) return no(404, '그런 공지가 없습니다.');
      if (method === 'DELETE') { B.notices.splice(B.notices.indexOf(n), 1); return json(route, 200, { deleted: n.id }); }
      const d = body(req);
      for (const k of ['title', 'body', 'pinned']) if (d[k] !== undefined) n[k] = d[k];
      n.updated = now();
      return json(route, 200, n);
    }
    return no(404, 'no such api');
  }
  for (const x of added.values()) if (x.files[p]) return route.fulfill({ status: 200, contentType: TYPES['.js'], body: x.files[p] });
  if (p === '/apps/eq-sandbox/widget.js') return file(route, EQ, 'widget.js');
  if (p.startsWith('/apps/site/')) return file(route, DIST, p.slice('/apps/site/'.length));
  if (p.startsWith('/apps/wordgen/') && !shell(p) && process.env.WORDGEN_ROOT) return file(route, process.env.WORDGEN_ROOT, p.slice('/apps/wordgen/'.length) || 'index.html');
  if (p.startsWith('/apps/eq-sandbox/') && EQ_MODULE && !shell(p)) return file(route, EQ, p.slice('/apps/eq-sandbox/'.length));
  if (p.startsWith('/apps/eq-sandbox/') && !EQ_MODULE) return route.fulfill({ status: 200, contentType: TYPES['.html'], body: '<!doctype html><html><head><script src="/auth/static/theme.js"></script><link rel="stylesheet" href="/auth/static/style.css"></head><body><header><a class="brand" id="brand" href="/"></a><nav id="nav"></nav></header><main id="main"><h1>eq</h1></main><script type="module">import { load, header } from "/auth/static/site.js"; await load(); header(); document.body.dataset.ready = "1";</script></body></html>' });
  if (shell(p)) return file(route, DIST, 'index.html');
  return route.fulfill({ status: 404, body: 'not found' });
}

module.exports = {
  ORIGIN,
  preset: (name) => kept[name],
  equations: EQ_MODULE,
  addCard: card => extraCards.push(card),
  // an app built by itself: its module and whatever else it has are `files`, by their addresses (nothing of the site's bundle)
  addApp: (x) => added.set(x.app, { kinds: {}, provides: '', ...x }),
  without: (...apps) => { gone = new Set(apps); },
  chat: () => chatState,
  install: (context) => context.route(`${ORIGIN}/**`, handle),
  reset,
  signOut: () => { uid = null; },
  sizes: () => SIZES,
  grid: () => GRID,
  put: (app, key, value) => { store[app].set(key, JSON.stringify(app === 'site' && key === 'prefs' ? { guides: GUIDES, ...value } : value)); },
  get: (app, key) => { const v = store[app].get(key); return v === undefined ? undefined : JSON.parse(v); },
  events: () => events.slice(),
  tasks: () => tasks.slice(),
  places: (list) => { places = list || PLACES; },
  rights: (list) => { labRights = list || ALL.slice(); },
  lab: () => lab,
  today: () => { const d = new Date(), pad = (n) => String(n).padStart(2, '0'); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; },
  addTask: (x) => newTask(x),
  addEvent: (x) => { const e = { id: `e${++seq}`, cal: 'u-1', description: '', location: '', allday: false, rrule: '', exdates: [], status: 'CONFIRMED', created: 1, created_by: uid, updated: 1, updated_by: uid, seq: 0, assignee: '', ...x }; events.push(e); return e; },
  tie: (a, b) => { ties.push([a, b].sort()); },
  ties: () => ties.map((l) => l.slice()),
  vaults: () => vaults.slice(),
  calendars: () => calendars.slice(),
  files: () => files,
  folders: () => folders,
  work: () => work,
  approvals: () => appr,
  resetApprovals,
  resetWork,
  stores: () => stores,
  setFile: (rel, text) => { files.set(rel, { text, mtime: Date.now() / 1000 }); },
  devices: () => devices.slice(),
  slowLinks: (ms) => { slowLinks = ms; },
  slowPlaces: (ms) => { slowPlaces = ms; },
  board: () => board,
  boardAdmin: (on) => { board.admin = on; },
};
