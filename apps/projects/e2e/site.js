// What the mock site (web/e2e/mock.js) has of the projects (portal/projects.py, under the account service): two of them, lab as
// its owner — the tester — sees it, with who may do what.
const { json, body } = require('../../../web/e2e/serve');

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
let lab;  // lab's base, groups and grants
let seq = 0;
function labView() {
  return { cn: 'lab', gid: 30001, title: '실험실', description: '', join_policy: 'request', listed: true, created: 1, created_by: 'tester', archived: null,
           members: lab.members, owner: 'tester', role: 'owner', member: true, requested: false, storage: null, storage_ready: false,
           rights: [...ALL, 'roles', 'hand_over', 'delete'],
           may: { manage: true, members: true, settings: true, grant: true, roles: true, hand_over: true, leave: false, join: false, archive: true, restore: false, delete: true },
           policy: lab, catalogue: CATALOGUE, common: COMMON, requests: lab.requests, invites: [] };
}
function reset() {
  lab = { base: [], groups: [{ id: 'admin', title: '관리자', keys: ALL.slice() }], grants: {}, members: ['tester', 'bob'], requests: [] };
}

module.exports = {
  reset,
  guides: ['projects'],
  pages: [['/projects', 'main h1'], ['/projects/lab', 'main h1']],
  lab: () => lab,
  rights: ALL,

  /** The answer to a request, or null: it is not for this service. */
  async answer(route, { req, path: p }) {
    let m;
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
    if ((m = /^\/account\/api\/v1\/projects\/lab\/members\/(\w+)$/.exec(p)) && req.method() === 'PUT') {
      if (m[1] === 'nobody') return json(route, 404, { error: '그런 사용자가 없습니다.' });
      lab.members = [...new Set([...lab.members, m[1]])];
      return json(route, 200, labView());
    }
    if ((m = /^\/account\/api\/v1\/projects\/lab\/requests\/(\w+)\/approve$/.exec(p))) {
      const r = lab.requests.find((x) => x.id === m[1]);
      lab.requests = lab.requests.filter((x) => x !== r);
      lab.members = [...lab.members, r.uid];
      return json(route, 200, labView());
    }
    if ((m = /^\/account\/api\/v1\/projects\/lab\/members\/(\w+)\/roles\/([\w-]+)$/.exec(p))) {
      const held = lab.grants[m[1]] || [];
      lab.grants[m[1]] = req.method() === 'PUT' ? [...held.filter((r) => r !== m[2]), m[2]] : held.filter((r) => r !== m[2]);
      if (!lab.grants[m[1]].length) delete lab.grants[m[1]];
      return json(route, 200, labView());
    }
    return null;
  },
};
