// What the mock site (web/e2e/mock.js) has of the public board (refhandbook/board.py, board_api.py), in memory and in its shapes:
// the notices, the shares, the reports.
const { json, body } = require('../../../web/e2e/serve');

let board;
function resetBoard() {
  const flow = { start: 'a', max_visits: 3, edges: [], steps: [{ id: 'a', title: '보고', provider: 'anthropic', model: 'claude-x', command: '오늘의 보고를 쓴다', team: false, x: 0, y: 0 }] };
  board = { admin: false, seq: 1,
    // the draft as board.unannounced gives it: here 0.11.1 was never told, a deploy went past it (site-frame U100)
    release: { version: '0.12.0', versions: ['0.11.1', '0.12.0'], title: '0.11.1–0.12.0 업데이트 안내', limit: 8000,
               body: '## 0.12.0 업데이트 안내\n\n- 위젯은 아무 데나 잡고 끕니다.\n\n## 0.11.1 업데이트 안내\n\n- 고침' },
    reports: [{ id: 'ra', source: 'service', text: 'no such command in the container: /usr/bin/time', at: 'sandbox', state: 'open', answer: '', n: 12, first: 1.7e9, last: 1.7e9, who: ['tester', 'bora'] },
              { id: 'rb', source: 'model', text: '조회가 칸을 120자에서 자른다', at: '', state: 'open', answer: '', n: 1, first: 1.7e9, last: 1.7e9, who: ['bora'] },
              { id: 'rc', source: 'person', text: '도움말이 세로로 길게 선다', at: '/sandbox', state: 'done', answer: '0.12.0 에서 고쳤습니다.', n: 1, first: 1.7e9, last: 1.7e9, who: ['tester'] }],
    notices: [{ id: 'n1', title: '점검 안내', body: '토요일 밤 **두 시간** 멈춥니다.', author: 'root', pinned: true, created: 1, updated: 1 }],
    shares: [{ id: 's1', kind: 'preset', name: 'daily', author: 'bob', title: '아침 보고', about: '매일 아침 보고서', version: 1, imports: 0, created: 1, updated: 1,
               hidden: false, hidden_why: null, payload: { title: '아침 보고', goal: '오늘의 보고', limits: { policy: 'default', max_turns: 20 }, flow } }],
    mine: { preset: [{ name: 'daily', title: '아침 보고', why: '' }],
            layer: [{ name: 'greeter', title: 'a hello tool', why: '' }, { name: 'child', title: 'child', why: '이 기능 단위는 내 기능 단위 위에 쌓여 있어 공유할 수 없습니다: base@1' }] } };
}

module.exports = {
  reset: resetBoard,
  pages: [['/board', 'main h1']],
  board: () => board,
  boardAdmin: (on) => { board.admin = on; },

  /** The answer to a request, or null: it is not for this service. */
  async answer(route, { req, path: p, uid }) {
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
    return null;
  },
};
