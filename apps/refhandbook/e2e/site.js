// What the mock site (web/e2e/mock.js) has of the connector's service (refhandbook/), in memory and in its shapes: the graph and
// its tree, the approvals, the sandbox — containers, images, units, jobs, files — and the agents' keys, presets and runs.
const { json, body, placeFiles } = require('../../../web/e2e/serve');

let work, mounted;  // the workspace (/work); the directories the policies mount, by their place's id (agents/places.py)
let slowPlaces = 0;  // ms the sandbox's places are held back (a run's page must not wait for them)
const EFFORTS = ['none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'];  // agents/providers.EFFORT_SCALE; the order each is tried in is effort_order's
let kept = {};  // the presets saved here, as they were sent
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

function resetWork() {
  work = new Map([['notes.txt', 'remember the milk\n'], ['runs/r1/report.md', '# done\n'], ['runs/r1/data/x.csv', '1,2\n']]);
  mounted = new Map([['cccc000011112222', new Map([['src/main.py', 'print(1)\n'], ['RefHandbookMCP/README.md', '# R\n'], ['NNG-lean/README.md', '# N\n'], ['OnlineViL/README.md', '# O\n'], ['README.md', '# Workspace\n'], ['.git/HEAD', 'ref: refs/heads/dev\n']])],
                     ['dddd000011112222', new Map([['Papers/a.pdf', '%PDF'], ['index.md', '# Vault\n']])]]);
}
const SANDBOX = [{ id: 'work', name: '/work', targets: ['/work'], source: '', ro: false, shared: false, policies: ['default', 'dev'], status: 'ok', reason: '' },
                { id: 'dddd000011112222', name: '/Vault', targets: ['/Vault'], source: '/data/tester/Vault', ro: true, shared: false, policies: ['dev'], status: 'ok', reason: '' },
                { id: 'cccc000011112222', name: '/Workspace', targets: ['/Workspace'], source: '/data/tester/workspace', ro: false, shared: false, policies: ['dev'], status: 'ok', reason: '' }];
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
    asks: [],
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
    acts: [
      { id: 'act:app1', kind: 'app', app: 'site', deed: 'write', what: 'app:lablog', title: '실험 일지', why: '어제 말한 기록 앱입니다', asked: AT, folder: '/work/lablog', files: 3, size: 20480, sha: 'ab', declaration: 'id = "lablog"\ntitle = "실험 일지"\n' },
      { id: 'act:st1', kind: 'store', app: 'wordgen', deed: 'write', what: 'store:wordgen/words', why: '', asked: AT, value: '["하나", "둘"]', before: '["하나"]' },
      { id: 'act:st2', kind: 'store', app: 'wordgen', deed: 'remove', what: 'store:wordgen/old', why: '', asked: AT, before: '{"a": 1}' },
      // on an app's own things (src/portal/things.py), in the words of its app.toml: a new one, a change of a shared one, several, one that goes
      { id: 'act:t1', kind: 'task', app: 'todo', deed: 'write', what: 'task', why: '회의에서 정한 것', asked: AT, thing: '할 일', new: true,
        changes: [{ title: '보고서 쓰기', lines: [{ label: '할 일', before: null, after: '보고서 쓰기' }, { label: '기한', before: null, after: '2026-12-31' }, { label: '반복', before: null, after: 'FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,WE;COUNT=5' }] }] },
      { id: 'act:t2', kind: 'event', app: 'calendar', deed: 'write share', what: 'event:e7', why: '', asked: AT, thing: '일정', new: false,
        changes: [{ title: '랩 미팅', lines: [{ label: '시작', before: '2026-12-30T01:00:00Z', after: '2026-12-30T05:00:00Z' }, { label: '장소', before: null, after: '세미나실' }] }] },
      { id: 'act:t3', kind: 'task', app: 'todo', deed: 'write', what: 'task', why: '', asked: AT, thing: '할 일', new: true,
        changes: ['하나', '둘', '셋'].map((x) => ({ title: x, lines: [{ label: '할 일', before: null, after: x }, { label: '할 날', before: null, after: '2026-12-30' }] })) },
      { id: 'act:t4', kind: 'task', app: 'todo', deed: 'remove', what: 'task:7be2', why: '', asked: AT, thing: '할 일', new: false,
        changes: [{ title: '이사', lines: [{ label: '할 일', before: '이사', after: null }, { label: '중요', before: true, after: null }, { label: '함께 지워지는 것', before: ['상자', '열쇠'], after: null }] }] },
      // a note, whose long text is read by its lines (src/refhandbook/acts.py difference)
      { id: 'act:n1', kind: 'note', app: 'vault', deed: 'write', what: 'note:v1/Ideas/Operators.md', why: '', asked: AT, thing: '노트', new: false,
        changes: [{ title: 'Ideas/Operators.md', lines: [{ label: '내용', text: { more: 0, lines: [['@', 19], [' ', '연산자의 영역을 먼저 정한다.'], ['-', '유계 연산자는 모든 곳에서 정의된다.'], ['+', '유계 연산자는 조밀한 곳에서 정의되면 넓혀진다.'], ['+', '넓힌 것은 하나뿐이다.'], [' ', ''], ['@', 40], ['-', '돌아가기: [[Hom]]'], ['+', '돌아가기: [[Home]]']] } }] }] },
      { id: 'act:n2', kind: 'note', app: 'vault', deed: 'write', what: 'note', why: '', asked: AT, thing: '노트', new: true,
        changes: [{ title: 'Ideas/긴 글.md', lines: [{ label: '자리', before: null, after: 'Ideas/긴 글.md' }, { label: '볼트', before: null, after: 'Research' }, { label: '내용', text: { more: 12, lines: Array.from({ length: 60 }, (_, i) => ['+', `${i + 1}번째 줄`]) } }] }] }],
    lets: { wordgen: { read: 'no' } },
    use: { asked: 0, held: 39 },
  };
}
const actionsOf = (r) => (r.state === 'retired' ? ['restore'] : ['rename', 'deprecate', 'review', 'remove', ...(r.kind === 'policy' || r.kind === 'rule' ? [] : ['edit'])]);
function approvals(route, req, rest, uid) {
  const no = (status, message) => json(route, status, { error: { code: status === 404 ? 'not_found' : 'invalid', message } });
  const m = rest.split('/').map(decodeURIComponent), get = req.method() === 'GET';
  if (!get && req.headers()['x-requested-with'] !== 'fetch') return no(403, 'not a page of this site');
  if (rest === 'overview') return json(route, 200, { uid, acts: appr.acts, grants: appr.grants, rules: appr.rules, runs: appr.runs, asks: appr.asks, containers: appr.containers.length, records: appr.records.filter((r) => r.state !== 'retired').length });
  if (rest === 'asks' && !get) {
    const d = body(req);
    appr.decided.push(['asks', d]);
    appr.asks = appr.asks.filter((x) => !d.ids.includes(x.id));
    return json(route, 200, { answered: d.ids });
  }
  if (m[0] === 'acts' && !get) {
    if (!appr.acts.some((a) => a.id === m[1])) return no(400, 'it was decided already');
    appr.decided.push([m.join('/'), body(req)]);
    appr.acts = appr.acts.filter((a) => a.id !== m[1]);
    return json(route, 200, { state: 'done', said: 'done' });
  }
  if (m[0] === 'grants' || m[0] === 'rules' || (m[0] === 'runs' && !get)) {
    const d = body(req);
    appr.decided.push([m.join('/'), d]);
    if (m[0] === 'grants') appr.grants = appr.grants.filter((g) => g.name !== m[2]);
    if (m[0] === 'rules') appr.rules = appr.rules.filter((r) => r.id !== m[1]);
    if (m[0] === 'runs') appr.runs = appr.runs.filter((r) => r.id !== m[1]);
    return json(route, 200, { said: '했습니다' });
  }
  if (m[0] === 'runs') { const r = appr.runs.find((x) => x.id === m[1]); return json(route, 200, { id: m[1], title: r?.title ?? '', goal: r?.goal ?? '', input: r?.goal ?? '', waits: !!r, by: 'model', requested: AT, preset: null, error: null, flow: null, proposal: r?.proposal ?? { max_agents: 2 }, unbounded: [] }); }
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

// ── how much of it is used (refhandbook/agents/usage.py): /work (resetWork's files), whose first measure is on its way when asked for
const MB = 1 << 20, GB = 1 << 30, NOW = Date.now() / 1000;
const HELD = { '': [['runs', true, 39 * GB, 81234, NOW - 3600], ['notes.txt', false, 2048, 1, NOW - 30 * 86400]],
  runs: [['r1', true, 38 * GB, 81233, NOW - 3600], ['a-file-with-a-rather-long-name-that-a-tool-gave-it.bin', false, GB, 1, NOW - 3600]],
  'runs/r1': [['data', true, 38 * GB, 81232, NOW - 3600], ['report.md', false, 7, 1, NOW - 3600]], 'runs/r1/data': [['x.csv', false, 38 * GB, 1, NOW - 3600]] };
function use(of, at) {
  if (of === 'now') return { runs: [{ ...appr.jobs[2], started: NOW - 75, limits: { memory_mb: 4096, cpus: 4 }, takes: { cpus: 2.6, cpu_s: 190, memory: 1.5 * GB } }], at: NOW };
  const names = (HELD[at] ?? []).map(([name, dir, size, files, last]) => ({ name, dir, size, files, last }));
  const work = of !== 'disk' && appr.use.asked++ < 2 ? { path: at, busy: true } : { path: at, busy: false, at: NOW, size: names.reduce((a, x) => a + x.size, 0), files: names.reduce((a, x) => a + x.files, 0), names, more: { n: 0, size: 0 } };
  const held = appr.use.held * GB, full = (mb) => (held < 0.8 * mb * MB ? '' : held <= mb * MB ? 'near' : 'over');
  const disk = { size: held || null, at: NOW, busy: false, container: 'dev', limit: 65536 * MB, full: held ? full(65536) : '', by: { dev: held ? full(65536) : '', build: held ? full(20480) : '' } };
  if (of === 'disk') return disk;
  if (of === 'folder') return work;
  return { work, disk, filesystem: { total: 900 * GB, free: 412 * GB }, days: 7, containers: [{ name: 'dev', disk_mb: 65536, memory_mb: 8192, cpus: 4, runs: 312, wall_s: 15200, cpu_s: 22000, memory: 3 * GB },
    { name: 'build', disk_mb: 20480, memory_mb: 2048, cpus: 2, runs: 0, wall_s: null, cpu_s: null, memory: null }] };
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
    return json(route, 200, { disk: use('disk', ''), containers: lines.filter((c) => c.image !== 'host'), moving: { containers: lines.filter((c) => c.image === 'host'), units: appr.units.filter((u) => !onImage(u)).map(unitLine) },
      waiting: appr.records.filter((r) => r.pending).map((r) => ({ kind: r.kind, name: r.name })), base: { timeout: 120, memory_mb: 2048, cpus: 2, disk_mb: 2048, tmp_mb: 512, concurrent: 2 }, offered });
  }
  if (m[0] === 'containers') {
    let c = appr.containers.find((x) => x.name === m[1]);
    if (!get) {
      const d = body(req);
      if (/[^0-9.,]/.test(String(d.timeout ?? ''))) return no(400, `timeout: 숫자로 적어 주세요 ('${d.timeout}')`);
      if (!c) { c = containerOf(m[1]); appr.containers.push(c); appr.records.push(recordOf('policy', m[1], { version: 1 })); }
      const pin = (x) => (x.includes('@') ? x : `${x}@${appr.units.find((u) => u.name === x).build}`);
      Object.assign(c, { ...d, units: d.units ? d.units.map(pin) : c.units, mounts: d.mounts.filter((x) => x.source).map((x) => ({ place: '', status: 'pending', reason: '', ...c.mounts.find((o) => o.source === x.source && o.target === x.target), ...x })) });
      if (c.image !== 'host') delete c.host;
    }
    if (!c) return no(404, `그런 컨테이너가 없습니다: ${m[1]}`);
    const r = recordFor('policy', m[1]);
    return json(route, 200, { ...c, record: r, actions: actionsOf(r), offered, used_by: appr.records.filter((x) => x.kind !== 'policy' && x.state !== 'retired' && x.spec.policy === m[1]).map((x) => ({ kind: x.kind, name: x.name })) });
  }
  if (rest === 'images') return json(route, 200, { images: [{ name: IMAGE, description: '우분투 26.04 와 파이썬 3.14', created: '2026-12-25T16:26:00+0900', sha256: 'ab'.repeat(32), current: true,
    containers: appr.containers.filter((c) => c.image === IMAGE).map((c) => c.name), units: appr.units.filter((u) => u.image === IMAGE).map((u) => u.name) }] });
  if (rest === 'sizes') return json(route, 200, { images: { [IMAGE]: 3.1e9 }, units: Object.fromEntries(appr.units.flatMap((u) => [1, 2, 7].map((b) => [`${u.name}@${b}`, 1.2e8 * b]))) });
  if (m[0] === 'use') return json(route, 200, use(m[1] ?? '', new URL(req.url()).searchParams.get('path') ?? ''));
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

function reset() {
  kept = {};
  said = new Map();
  slowPlaces = 0;
  resetWork();
  resetApprovals();
}

module.exports = {
  reset,
  guides: ['agents', 'sandbox'],
  pages: [['/approvals/apps', 'main table.entrusted'], ['/sandbox/use', 'main table.use'], ['/sandbox/use?path=runs', 'main table.use'], ['/handbook', '.kg-canvas[data-nodes]'], ['/handbook/tree', '.kg-rows[data-rows]'], ['/agents/', 'main h1'],
          ['/agents/presets', 'main h1'], ['/agents/keys', 'main h1'], ['/agents/files', 'main table.files tbody tr'],
          ['/approvals', 'main .item'], ['/approvals/records', 'main table.records'], ['/approvals/records/script/fsx', 'main dl.kv'],
          ['/sandbox', 'main .item'], ['/sandbox/containers/dev', 'main .mount-row'], ['/sandbox/containers/sci', 'main .policy-form'],
          ['/sandbox/new-container', 'main .unit-row'], ['/sandbox/images', 'main .item dl'], ['/sandbox/units', 'main .item'],
          ['/sandbox/units/ml-python', 'main table.builds'], ['/sandbox/new-unit', 'main form#build'], ['/sandbox/jobs', 'main table.jobs'],
          ['/sandbox/jobs/job:dd44', 'main pre'], ['/approvals/runs/run:ask1', 'main .route-row']],
  preset: (name) => kept[name],
  work: () => work,
  approvals: () => appr,
  resetWork,
  resetApprovals,
  slowPlaces: (ms) => { slowPlaces = ms; },

  /** The answer to a request, or null: it is not for this service. */
  async answer(route, { req, path: p, query: q, uid }) {
    // who sits in the review panel's expert seat (review.py): a model on a key, so the settings page draws its whole form
    if (p === '/agents/api/v1/waiting') return json(route, 200, { acts: appr.acts, grants: appr.grants, rules: appr.rules, runs: appr.runs, asks: appr.asks });
    if (p === '/agents/api/v1/review') return json(route, 200, req.method() === 'PUT' ? body(req)
      : { mode: 'model', key: 'gemini/main', model: 'gemini-flash', max_cost: 0.5 });
    if (req.method() === 'GET' && p === '/agents/api/v1/keys') return json(route, 200, [{ ref: 'anthropic/main', provider: 'anthropic', label: 'main', fingerprint: 'sk-…3f2a',
      status: 'ok', format: 'anthropic', base_url: '', last_used: 1765000000, used_by: ['daily'], models_listed: true, models: ['claude-x', 'claude-y'], levels: { 'claude-x': ['low', 'medium', 'high', 'xhigh', 'max'] } },
      { ref: 'gemini/main', provider: 'gemini', label: 'main', fingerprint: 'AIza…e5hU', status: 'ok', format: 'gemini', base_url: '', last_used: 1765000000, used_by: [], models_listed: true,
        models: ['gemini-flash', 'gemini-pro', 'gemini-tiny'], levels: { 'gemini-pro': ['low', 'medium', 'high'], 'gemini-tiny': [] } }]);
    if (req.method() === 'GET' && p === '/agents/api/v1/options') return json(route, 200, { providers: ['anthropic', 'openai', 'custom'], formats: ['anthropic', 'openai-chat'], roles: ['lead', 'worker', 'verifier'], context: ['full', 'trim'], handoff: ['digest', 'all'],
      retention: ['all', 'verified'], efforts: ['', ...EFFORTS], effort_order: Object.fromEntries(EFFORTS.map((e, i) => [e, [...EFFORTS].sort((a, b) => Math.abs(EFFORTS.indexOf(a) - i) - Math.abs(EFFORTS.indexOf(b) - i) || EFFORTS.indexOf(a) - EFFORTS.indexOf(b))])), policies: ['default', 'dev'], defaults: { max_agents: 3, max_spawns: 12, max_depth: 2, max_steps: 40, max_tokens: 0, max_cost: 0, context: 'trim', handoff: 'digest', retention: 'verified', policy: 'default', effort: '' }, max_routes: 8,
      safety: { gemini: { categories: ['HARM_CATEGORY_HARASSMENT', 'HARM_CATEGORY_HATE_SPEECH', 'HARM_CATEGORY_SEXUALLY_EXPLICIT', 'HARM_CATEGORY_DANGEROUS_CONTENT', 'HARM_CATEGORY_JAILBREAK'], thresholds: ['OFF', 'BLOCK_NONE', 'BLOCK_ONLY_HIGH', 'BLOCK_MEDIUM_AND_ABOVE', 'BLOCK_LOW_AND_ABOVE'] } },
      image: { gemini: { aspect_ratio: ['1:1', '16:9', '9:16'], image_size: ['1K', '2K', '4K'] } } });
    if (req.method() === 'PUT' && p.startsWith('/agents/api/v1/presets/')) { const name = p.split('/').pop(), b = body(req); kept[name] = b; return json(route, 200, { name, title: b.title, goal: b.goal, grant: b.grant, flow: b.flow, schedules: [] }); }
    if (req.method() === 'GET' && p === '/agents/api/v1/presets') return json(route, 200, [{ name: 'daily', title: '아침 보고', goal: '오늘의 보고를 쓴다', schedules: [],
      flow: { start: 'a', max_visits: 3, edges: [], steps: [{ id: 'a', title: '보고', key: 'anthropic/main', provider: 'anthropic', model: 'claude-x', command: '오늘의 보고를 쓴다', team: false, x: 0, y: 0 }] } }]);
    if (req.method() === 'GET' && p === '/agents/api/v1/runs') return json(route, 200, [
      { id: 'run:a1', title: '아침 보고', preset: 'daily', phase: 'done', agents: 1, tokens: 12000, requested_by: 'me', requested: 1765000000 },
      { id: 'run:a2', title: '긴 조사 — 여러 블록을 거치는 실행', preset: '', phase: 'requested', agents: 3, tokens: 0, requested_by: 'model', requested: 1765003600 }]);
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
    const lets = /^\/auth\/api\/v1\/acting(?:\/([a-z0-9-]+))?$/.exec(p);
    if (lets && uid) {  // how far a model may go, kept by the sign-in (portal/acting.py)
      if (req.method() === 'PUT') { if (body(req).write === 'no' && lets[1] === 'eq-sandbox') return json(route, 503, { error: { code: 'busy', message: '지금은 저장할 수 없습니다.' } }); Object.assign(appr.lets[lets[1]] ??= {}, body(req)); appr.decided.push([`acting/${lets[1]}`, body(req)]); return json(route, 200, appr.lets[lets[1]]); }
      return json(route, 200, { deeds: { read: ['no', 'yes'], write: ['no', 'ask', 'yes'], remove: ['no', 'ask', 'yes'], share: ['no', 'ask', 'yes'] }, usual: { read: 'yes', write: 'ask', remove: 'ask', share: 'ask' }, apps: appr.lets });
    }
    if (p.startsWith('/approvals/api/v1/')) return uid ? approvals(route, req, p.slice('/approvals/api/v1/'.length), uid) : json(route, 401, { error: { code: 'unauthorized', message: 'sign in first' } });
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
      return placeFiles(route, req, p.slice('/agents/api/v1/files'.length), q, work, { name: 'work', where: '/work', room: use('disk', '') });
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
    return null;
  },
};
