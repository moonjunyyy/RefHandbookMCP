// What the mock site (mock.js) has of the site's own: the shelf of apps that stand without an install (portal/shelf.py), with one
// that waits for the tester — an administrator — and one of theirs that was sent back.
const { json, body } = require('./serve');

const NOW = 1798300000;
const API = '/apps/site/api/v1';
const MODULE = `import { h, replace, section, pageHead } from '/auth/static/site.js';
export default async (host, ctx) => { window.ran = (window.ran ?? 0) + 1; replace(host, pageHead('실험 노트', []), section('', h('p', { class: 'lablog' }, ctx.path))); };`;
const DAY = `import { h, replace } from '/auth/static/site.js';
export default (host) => { replace(host, h('p', { class: 'lablog-day' }, '오늘 셋')); };`;
const toml = (id, more = '') => `id = "${id}"\nicon = "🧪"\ntags = ["연구"]\nmodule = "app.js"\nbuild = "dist"\n${more}`;
let apps, admin, asked, told;
const said = (id) => ({ lablog: ['실험 노트', '하루의 실험을 적습니다'], paper: ['논문 서가', '읽을 논문을 모읍니다'] }[id] ?? [id, '']);
const version = (n, state, more = {}) => ({ n, state, declaration: toml('lablog'), note: '', created: NOW, offered: NOW + 60, decided: null, decided_by: null, why: '', files: { 'app.js': MODULE, 'day.js': DAY }, ...more });
function reset() {
  admin = true;
  asked = [];
  told = { kinds: [{ app: 'refhandbook', kind: 'waits', of: 'MCP', icon: '📘', title: '답을 기다리는 것', description: '모델이 물어본 것, 앱에서 하려는 일, 요청한 실행, 넓어지는 권한과 규칙', on: true }],
           devices: [{ id: 'p0', label: 'Safari · iPhone', created: NOW - 9e5, seen: NOW, told: NOW, failed: '', bare: true }], standing: {} };
  apps = { lablog: { author: 'bob', versions: [version(1, 'offered', { note: '처음 냅니다. 표가 넓은 화면에서 괜찮은지 봐 주세요.' })] },
           paper: { author: 'tester', versions: [version(2, 'refused', { declaration: toml('paper'), decided: NOW + 900, decided_by: 'bob', why: '바깥의 주소를 부르는 까닭을 적어 주세요.' }),
                                                 version(1, 'over', { declaration: toml('paper') })] } };
}
const brief = (id) => ({ id, author: apps[id].author, title: said(id)[0], icon: '🧪', description: said(id)[1],
  versions: apps[id].versions.map(({ files, declaration, ...v }) => v) });
const on = (id) => apps[id].versions.find((v) => v.state === 'on');
const card = (id) => ({ id, title: said(id)[0], description: said(id)[1], about: '', tags: ['연구'], code: [], icon: '🧪', href: `/apps/${id}/`, optional: true, default: false, links: [],
  widgets: [{ id: 'day', title: '오늘의 실험', description: '', href: `/apps/${id}/day.js`, size: '1x1' }], by: apps[id].author });

module.exports = {
  reset,
  pages: [['/apps/offers', '.item[data-app]'], ['/apps/offers/lablog', 'main table'], ['/apps/offers/paper', 'main table'], ['/apps/lablog/~1/', 'main .actions']],
  admin: (is) => { admin = is; },
  apps: () => apps,
  asked: () => asked,
  told: () => told,  // what the person's browsers are told of (portal/notices.py)

  async answer(route, { req, path: p, method, uid }) {
    let m;
    if ((m = /^\/apps\/([a-z0-9-]+)\/(?:~(\d+)\/)?(.*)$/.exec(p)) && apps[m[1]] && p !== `/apps/${m[1]}/`) {
      const v = m[2] ? apps[m[1]].versions.find((x) => x.n === Number(m[2])) : on(m[1]);
      if (v?.files[m[3]] !== undefined) return route.fulfill({ status: 200, contentType: 'text/javascript; charset=utf-8', body: v.files[m[3]] });
    }
    if (!p.startsWith(`${API}/`)) return null;
    if (!uid) return json(route, 401, { error: { code: 'unauthorized', message: '로그인하세요.' } });
    const rest = p.slice(API.length);
    if (method !== 'GET') asked.push(`${method} ${rest}`);
    const mine = (id) => apps[id] && (admin || apps[id].author === uid);
    const no = (status, message) => json(route, status, { error: { code: 'x', message } });
    if (rest === '/push') return json(route, 200, { here: true, key: 'BP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A8', kinds: told.kinds, devices: told.devices });
    if (rest === '/push/standing') return json(route, 200, told.standing);
    if ((m = /^\/push\/kinds\/([^/]+)\/([^/]+)$/.exec(rest))) { const k = told.kinds.find((x) => x.app === m[1] && x.kind === m[2]); k.on = body(req).on; return json(route, 200, { on: k.on }); }
    if (rest === '/push/devices') { const id = `p${told.devices.length}`; told.devices.push({ id, label: 'Chrome · Windows', created: NOW, seen: NOW, told: null, failed: '', bare: false, gives: body(req) }); return json(route, 201, { id }); }
    if ((m = /^\/push\/devices\/([^/]+)(\/try)?$/.exec(rest))) {
      const d = told.devices.find((x) => x.id === m[1]);
      if (!d) return no(404, '등록된 기기가 아닙니다.');
      if (method === 'DELETE') told.devices = told.devices.filter((x) => x !== d);
      if (method === 'PATCH') d.bare = body(req).bare;
      if (method === 'PUT') d.gives = body(req);
      if (m[2]) d.told = NOW + 60;
      return json(route, 200, { ok: true });
    }
    if (rest === '/shelf') {
      const standing = Object.keys(apps).filter(on);
      return json(route, 200, { cards: standing.map(card), pages: standing.map((id) => ({ app: id, module: `/apps/${id}/app.js`, paths: [`/apps/${id}/`] })),
        kinds: {}, parts: {}, waits: admin ? Object.values(apps).filter((a) => a.versions[0].state === 'offered').length : 0 });
    }
    if (rest === '/apps') return json(route, 200, { me: uid, offers: Object.keys(apps).filter(mine).map(brief),
      apps: [{ id: 'wordgen', title: '글타래', icon: '🔤', description: '', keeps: true }, { id: 'eq-sandbox', title: '수식 샌드박스', icon: '∑', description: '', keeps: true }, { id: 'calendar', title: '캘린더', icon: '📅', description: '', keeps: false, things: { event: { title: '일정', api: '/calendar/api/v1/events' } } },
        { id: 'todo', title: '할 일', icon: '☑️', description: '오늘 할 것과 앞으로 할 것', keeps: false, things: { task: { title: '할 일', api: '/calendar/api/v1/tasks' } } }, { id: 'vault', title: '노트', icon: '📝', description: '', keeps: false, things: { note: { title: '노트', api: '/vault/api/v1/notes' } } },
        { id: 'board', title: '게시판', icon: '📌', description: '', keeps: false, things: {} }] });
    if (rest === '/offers' && method === 'GET') return json(route, 200, { offers: Object.keys(apps).filter(mine).map(brief), me: uid, admin });
    if (rest === '/offers') {
      const d = body(req), id = /id = "([^"]*)"/.exec(d.declaration)[1];
      if (/^service/m.test(d.declaration)) return no(400, '설치 없이 내는 앱은 service 을(를) 적을 수 없습니다. 서버나 경로가 필요한 앱은 설치해야 합니다.');
      const a = apps[id] ??= { author: uid, versions: [] };
      a.versions = a.versions.filter((v) => v.state !== 'draft');
      a.versions.unshift(version((a.versions[0]?.n ?? 0) + 1, 'draft', { declaration: d.declaration, note: d.note, files: {} }));
      return json(route, 200, { id, n: a.versions[0].n });
    }
    if ((m = /^\/offers\/([a-z0-9-]+)(\/.*)?$/.exec(rest))) {
      const [, id, sub = ''] = m;
      if (!mine(id)) return no(404, '그런 앱이 없습니다.');
      const a = apps[id], [v] = a.versions;
      if (method === 'DELETE') { delete apps[id]; return json(route, 200, { ok: true }); }
      if (sub === '/hand-in') { for (const x of a.versions) if (x.state === 'offered') x.state = 'over'; v.state = 'offered'; return json(route, 200, { ok: true }); }
      if (sub && method === 'PUT') { v.files[decodeURIComponent(sub.slice('/files/'.length))] = (req.postDataBuffer() ?? '').toString(); return json(route, 200, { ok: true }); }
      if (sub) return route.fulfill({ status: 200, contentType: 'text/plain; charset=utf-8', body: v.files[decodeURIComponent(sub.slice('/files/'.length))] });
      const had = v.state === 'on' ? null : on(id);
      return json(route, 200, { ...brief(id), declaration: v.declaration, before: had?.declaration ?? null, module: `/apps/${id}/app.js`, admin, try: ['draft', 'offered'].includes(v.state) ? `/apps/${id}/~${v.n}/` : '',
        files: Object.entries(v.files).map(([path, x]) => ({ path, size: x.length, text: true, ...(had ? { change: had.files[path] === undefined ? 'new' : had.files[path] === x ? 'same' : 'changed' } : {}) })),
        gone: Object.keys(had?.files ?? {}).filter((x) => v.files[x] === undefined),
        asks: { site: id === 'lablog' ? [{ path: '/calendar/api/v1/events', app: 'calendar' }] : [], outside: id === 'lablog' ? ['api.crossref.org'] : [], runs: [] } });
    }
    if ((m = /^\/decisions\/([a-z0-9-]+)$/.exec(rest))) {
      if (!admin) return no(403, '관리자만 할 수 있습니다.');
      const d = body(req), a = apps[m[1]];
      const now = on(m[1]), kept = a.versions.find((v) => v.state === 'kept');
      if (d.back) { now.state = 'kept'; kept.state = 'on'; return json(route, 200, { ok: true }); }
      const v = a.versions.find((x) => x.n === d.n);
      if (d.take) { if (kept) kept.state = 'over'; if (now) now.state = 'kept'; }
      Object.assign(v, { state: d.take ? 'on' : 'refused', why: d.why ?? '', decided: NOW + 900, decided_by: uid });
      return json(route, 200, { ok: true });
    }
    return no(404, '그런 주소가 없습니다.');
  },
};
