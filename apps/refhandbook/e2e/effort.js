// How hard an agent thinks, set where the agent is (docs/agents.md §5): a block and a team block's helpers in a flow's
// editor, a route on the approval page, and what was sent shown on the run. In Chromium against the mock site (run.sh sets
// the roots). First line of the output: "effort: N steps, failed: M". Screenshots: out/effort-*.png.
const { chromium } = require('playwright');
const fs = require('fs');
const mock = require('../../../web/e2e/mock');
const handbookMock = mock.of('refhandbook');

const BASE = mock.ORIGIN;
const lines = [], failed = [], errors = [];
const step = (name, ok, detail) => { lines.push(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' — ' + detail : ''}`); if (!ok) failed.push(name); };
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

(async () => {
  fs.mkdirSync('out', { recursive: true });
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, locale: 'ko-KR' });
  await mock.install(ctx);
  mock.reset();
  mock.put('site', 'prefs', { apps: ['agents'] });
  const page = await ctx.newPage();
  page.on('pageerror', (e) => errors.push(String(e)));
  const levels = (sel) => page.$$eval(`${sel} option`, (o) => o.map((x) => x.value));
  const said = (sel) => page.$eval(sel, (e) => e.textContent);

  // a flow's block: the levels its model takes, over the run's own
  await page.goto(`${BASE}/agents/presets/daily`, { waitUntil: 'networkidle' });
  await page.click('.flow-block[data-step=a]');
  const own = '.flow-panel .effort-pick >> nth=0';
  step('블록에는 그 모델이 받는 수준만 나온다', same(await levels(own + ' >> select'), ['', 'low', 'medium', 'high', 'xhigh', 'max']), JSON.stringify(await levels(own + ' >> select')));
  await page.selectOption(own + ' >> select', 'xhigh');
  step('정한 수준은 블록에 적힌다', (await page.$$eval('.flow-block[data-step=a] .flow-level', (e) => e.map((x) => x.textContent))).join() === 'xhigh');
  await page.selectOption('.flow-panel select >> nth=0', 'gemini/main');
  await page.selectOption('.flow-panel .model-pick select', 'gemini-pro');
  step('모델을 바꾸면 그 모델이 실제로 받을 수준을 말한다', (await said(own + ' >> .effort-sent')) === '이 모델이 받는 수준: high', await said(own + ' >> .effort-sent'));
  await page.screenshot({ path: 'out/effort-block.png' });
  await page.selectOption('.flow-panel .model-pick select', 'gemini-tiny');
  step('수준을 받지 않는 모델은 그렇다고 말한다', (await said(own + ' >> .effort-sent')) === '이 모델은 사고 수준을 받지 않습니다');
  await page.selectOption('.flow-panel .model-pick select', 'gemini-pro');
  await page.selectOption(own + ' >> select', '');
  await page.click('details.panel summary');
  await page.selectOption('.grant select[name=effort]', 'max');
  step('정하지 않은 블록은 실행의 수준을 따르고, 그것도 모델에 맞춘다', (await page.$eval('.flow-panel .effort-pick select', (s) => s.selectedOptions[0].textContent)) === '실행 설정대로 (max)'
    && (await said(own + ' >> .effort-sent')) === '이 모델이 받는 수준: high', await said('.flow-panel .effort-pick'));
  await page.click('.flow-panel label.check input');
  await page.selectOption('.flow-panel .effort-pick >> nth=1 >> select', 'low');
  await page.selectOption(own + ' >> select', 'high');
  step('팀 블록은 하위 에이전트의 수준을 따로 갖는다', (await page.$$eval('.flow-level', (e) => e.map((x) => x.textContent))).join() === 'high,low');
  await page.screenshot({ path: 'out/effort-team.png' });
  await page.click('button[value=stay]');
  await page.waitForFunction(() => true);
  await page.waitForTimeout(200);
  const kept = handbookMock.preset('daily');
  step('저장한 것: 블록의 수준 · 하위 에이전트의 수준 · 실행의 수준', !!kept && kept.flow.steps[0].effort === 'high' && kept.flow.steps[0].helper_effort === 'low' && kept.grant.effort === 'max', JSON.stringify(kept && [kept.flow.steps[0].effort, kept.flow.steps[0].helper_effort, kept.grant.effort]));

  // a run the model asked for: a level a route
  await page.goto(`${BASE}/approvals/runs/run:ask1`, { waitUntil: 'networkidle' });
  await page.waitForSelector('.route-row .effort-pick');
  await page.selectOption('.route-row .effort-pick select', 'high');
  await page.click('main button:text-is("경로 추가")');
  step('경로마다 수준을 고른다', (await page.$$('.route-row .effort-pick')).length === 2 && (await page.$eval('.route-row .effort-pick select', (s) => s.value)) === 'high');
  await page.selectOption('.grant select[name=effort]', 'low');
  step('실행의 수준을 바꾸면 정하지 않은 경로가 따라간다', (await page.$eval('.route-row:nth-child(2) .effort-pick select', (s) => s.selectedOptions[0].textContent)) === '실행 설정대로 (low)');
  await page.screenshot({ path: 'out/effort-routes.png' });
  const grip = await (await page.$('.route-row:nth-child(2) .grip')).boundingBox(), first = await (await page.$('.route-row')).boundingBox();
  await page.mouse.move(grip.x + grip.width / 2, grip.y + grip.height / 2);
  await page.mouse.down();
  await page.mouse.move(grip.x + grip.width / 2, first.y + 4, { steps: 6 });
  await page.waitForTimeout(250);
  await page.screenshot({ path: 'out/effort-routes-carried.png' });
  await page.mouse.up();
  await page.waitForTimeout(300);
  const turns = await page.$$eval('.route-row', (rs) => rs.map((r) => [r.querySelector('.num').textContent, r.querySelector('.effort-pick select').value].join(':')).join());
  step('경로의 순서는 손잡이를 끌어 한 번에 바꾼다: 고른 것이 따라가고 번호는 새로 매겨진다', turns === '1:,2:high', turns);
  await page.press('.route-row:nth-child(2) .grip', 'ArrowUp');
  await page.click('.route-row:nth-child(2) button.link:not(.grip)');
  step('경로가 하나면 손잡이가 없다', (await page.$$('.route-row')).length === 1 && !(await page.$('.route-row .grip')));
  await page.click('main button:text-is("승인하고 시작")');
  await page.waitForTimeout(200);
  const sent = handbookMock.approvals().decided[0];
  step('승인에 경로의 수준이 실린다', sent?.[1].grant.routes[0].effort === 'high' && sent[1].grant.effort === 'low', JSON.stringify(sent?.[1].grant));

  // a run whose proposal names a provider where a model goes: the route goes to that provider's key and a model it lists
  handbookMock.approvals().runs.push({ id: 'run:ask2', title: '제안', goal: 'g', preset: null, requested: '2026-12-01T00:00:00Z', by: 'model',
    proposal: { roles: { lead: 'anthropic', worker: 'gemini-pro', verifier: 'claude-unlisted' } } });
  await page.goto(`${BASE}/approvals/runs/run:ask2`, { waitUntil: 'networkidle' });
  await page.waitForSelector('.route-row .model-pick');
  const rowsOf = () => page.$$eval('.route-row', (rs) => rs.map((r) => [r.querySelector('select').value, r.querySelector('.model-pick select')?.value ?? '',
    r.querySelector('.model-pick input:not(.hidden)')?.value ?? ''].join(':')));
  step('제안이 모델 자리에 공급자 이름을 적으면 그 공급자의 키와 그 키가 가진 모델로 간다; 목록에 없는 모델 이름은 직접 입력으로 남는다',
    same(await rowsOf(), ['anthropic/main:claude-x:', 'gemini/main:gemini-pro:', 'anthropic/main:__other__:claude-unlisted']), JSON.stringify(await rowsOf()));

  // the run: what was sent, after what was set where the two differ
  await page.route((u) => decodeURIComponent(u.pathname) === '/agents/api/v1/runs/run:e1', (r) => r.fulfill({ json: { id: 'run:e1', title: '조사', phase: 'done', state: 'closed', requested_by: 'user', goal: 'x', input: 'x', preset: null,
    recipe: { input: '', title: '', grant: {}, flow: null }, error: null, warnings: [], grant: { routes: [{ key: 'gemini/main', model: 'gemini-pro', roles: ['lead'], effort: 'xhigh' }], max_agents: 1, max_spawns: 1, max_depth: 1, max_steps: 9, max_tokens: 0, max_cost: 0, context: 'trim', retention: 'all', policy: 'dev', effort: '' },
    flow: null, flow_path: [], flow_end: null, proposal: null, approve_url: null, usage: { input: 1, output: 1, cache_read: 0 }, result: null, board: [], branches: null,
    tree: [{ id: 'run:e1:a1', role: 'lead', state: 'closed', status: 'done', model: 'gemini-pro', effort: 'high', asked: 'xhigh', steps: 3, usage: {}, goal: 'g', children: [{ id: 'run:e1:a2', role: 'worker', state: 'closed', status: 'done', model: 'gemini-tiny', effort: '', asked: 'low', steps: 1, usage: {}, goal: 'h', children: [] }] }] } }));
  await page.goto(`${BASE}/agents/runs/run:e1`, { waitUntil: 'networkidle' });
  const tree = (await page.$$eval('main ul.tree > li > .muted', (e) => e.map((x) => x.textContent))).map((x) => x.split(' · ')[1]);
  step('실행의 에이전트마다: 정한 수준 → 간 수준', same(tree, ['사고 수준 xhigh → high', '사고 수준 low → 받지 않음']), JSON.stringify(tree));

  // the keys: the models by the levels they take
  await page.goto(`${BASE}/agents/keys`, { waitUntil: 'networkidle' });
  await page.click('.item[id="gemini/main"] details summary');
  const by = await page.$$eval('.item[id="gemini/main"] dl.kv dt', (d) => d.map((x) => [x.textContent, x.nextElementSibling.textContent.trim()]));
  step('키의 모델은 받는 수준이 같은 것끼리 묶인다', same(by, [['low · medium · high', 'gemini-pro'], ['받지 않음', 'gemini-tiny'], ['아직 모름', 'gemini-flash']]), JSON.stringify(by));
  await page.screenshot({ path: 'out/effort-keys.png' });
  step('페이지 오류 없음', !errors.length, errors.join(' | ').slice(0, 300));
  await browser.close();
  console.log(`effort: ${lines.length} steps, failed: ${failed.length}`);
  console.log(lines.join('\n'));
  process.exit(failed.length ? 1 : 0);
})().catch((e) => { console.log(`effort: exception: ${e.message}`); console.log(lines.join('\n')); process.exit(1); });
