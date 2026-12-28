// A flow's shape, drawn and run (docs/agents.md "Flows"): the end an arrow leads to, a flow with none, whom a team block
// hands parts to, and a run's agents as the blocks that ran and those they called. In Chromium against the mock site
// (run.sh sets the roots). First line of the output: "flow: N steps, failed: M". Screenshots: out/flow-*.png.
const { chromium } = require('playwright');
const fs = require('fs');
const mock = require('./mock');

const BASE = mock.ORIGIN;
const lines = [], failed = [], errors = [];
const step = (name, ok, detail) => { lines.push(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' — ' + detail : ''}`); if (!ok) failed.push(name); };
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

const at = (id, title, x, y, more) => ({ id, title, key: 'anthropic/main', model: 'claude-x', command: `${title}의 일`, team: false, x, y, ...more });
// a lead that plans, a team that does it, a reviewer that sends it on or back: round and round, no end drawn
const ROUND = { start: 's1', max_visits: 15, steps: [at('s1', 'Leader', 40, 100), at('s2', 'Worker', 380, 100, { model: 'claude-y', team: true }), at('s4', 'Reviewer', 720, 100)],
  edges: [{ from: 's1', to: 's2', label: 'Execute' }, { from: 's2', to: 's4', label: 'Submit' }, { from: 's4', to: 's1', label: 'Accept' }, { from: 's4', to: 's2', label: 'Reject' }] };
const agent = (n, more) => ({ id: `run:f1:a${n}`, state: 'closed', status: 'done', role: 'worker', model: 'claude-x', effort: null, asked: '', steps: 3, usage: {}, goal: `일 ${n}`, conductor: false, block: null, visit: null, team: false, children: [], ...more });
const RUN = { id: 'run:f1', title: '연구', phase: 'done', state: 'closed', requested_by: 'user', goal: 'x', input: 'x', preset: null, error: null, stuck: null, warnings: [],
  recipe: { input: '', title: '', grant: {}, flow: ROUND }, flow: ROUND, flow_end: 'end', proposal: null, approve_url: null, usage: { input: 1, output: 1, cache_read: 0 }, result: null, board: [], branches: null,
  grant: { routes: [{ key: 'anthropic/main', model: 'claude-x', roles: ['lead', 'worker', 'verifier'] }], max_agents: 4, max_spawns: 16, max_depth: 3, max_steps: 60, max_tokens: 0, max_cost: 0, context: 'trim', retention: 'all', policy: 'dev', effort: '' },
  flow_path: [{ step: 's1', agent: 'run:f1:a2', next: 'Execute' }, { step: 's2', agent: 'run:f1:a3', next: 'Submit' }, { step: 's4', agent: 'run:f1:a6', next: 'Accept' }, { step: 's1', agent: 'run:f1:a7', next: '끝' }],
  tree: [agent(1, { role: 'lead', conductor: true, steps: 0, children: [agent(2, { block: 'Leader', visit: 1 }),
    agent(3, { role: 'lead', model: 'claude-y', block: 'Worker', visit: 1, team: true, children: [agent(4, { model: 'claude-y' }), agent(5, { model: 'claude-y', role: 'verifier' })] }),
    agent(6, { block: 'Reviewer', visit: 1 }), agent(7, { block: 'Leader', visit: 2 })] })] };

(async () => {
  fs.mkdirSync('out', { recursive: true });
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, locale: 'ko-KR' });
  await mock.install(ctx);
  mock.reset();
  mock.put('site', 'prefs', { apps: ['agents'] });
  const page = await ctx.newPage();
  page.on('pageerror', (e) => errors.push(String(e)));
  const api = (path) => (u) => decodeURIComponent(u.pathname) === '/agents/api/v1/' + path;
  const texts = (sel) => page.$$eval(sel, (e) => e.map((x) => x.textContent));
  await page.route(api('presets'), (r) => r.request().method() === 'GET' ? r.fulfill({ json: [{ name: 'daily', title: '연구', goal: '', schedules: [], grant: {}, flow: ROUND }] }) : r.fallback());
  await page.route(api('runs/run:f1'), (r) => r.fulfill({ json: RUN }));

  // the editor: a flow with no end says so, and what ends it then; an arrow to the end is drawn, and the note goes
  await page.goto(`${BASE}/agents/presets/daily`, { waitUntil: 'networkidle' });
  const note = async () => (await page.isVisible('.flash[role=status]')) && page.$eval('.flash[role=status]', (e) => e.textContent);
  step('끝이 없는 순서도는 그렇다고 말한다', /끝이 없습니다/.test(await note()), String(await note()));
  await page.click('.flow-block[data-step=s1]');
  await page.selectOption('.next-actions select', '.');
  step('다음 동작에 끝을 더하면 그 말이 사라지고 끝이 그려진다', !(await note()) && same(await texts('.flow-edge-g.to-end .flow-label'), ['끝'])
    && same(await page.$$eval('.next-row span.small', (e) => e.map((x) => x.textContent)), ['→ Worker', '→ 끝']), JSON.stringify(await texts('.flow-edge-g.to-end .flow-label')));
  await page.fill('.next-row:nth-of-type(2) input', '충분');
  step('끝으로 가는 화살표에도 이름을 붙인다', same(await texts('.flow-edge-g.to-end .flow-label'), ['충분']) && !(await page.$('.next-actions select option[value="."]')));
  const inside = await page.evaluate(() => { const c = document.querySelector('.flow-canvas').getBoundingClientRect(), e = document.querySelector('.to-end .flow-label').getBoundingClientRect(); return e.top >= c.top && e.bottom <= c.bottom; });
  step('끝은 화면 안에 있다', inside);

  // a team block: whom it hands parts to, on the block and in the panel
  await page.click('.flow-block[data-step=s2]');
  const helper = '.flow-panel select[aria-label="하위 에이전트의 모델"]';
  const under = () => page.$eval('.flow-block[data-step=s2]', (g) => [...g.querySelectorAll('.flow-meta')].map((x) => x.textContent));
  step('팀 블럭은 하위 에이전트가 무엇으로 도는지 그림에 적는다: 정하지 않으면 그 블럭과 같다', same(await under(), ['claude-y', '└ 팀 · 같은 모델']) && (await page.$eval(helper, (s) => s.selectedOptions[0].textContent)) === '이 블럭과 같은 모델', JSON.stringify(await under()));
  await page.screenshot({ path: 'out/flow-team.png', fullPage: true });
  await page.selectOption(helper, 'gemini/main');
  await page.selectOption('.flow-panel .model-pick >> nth=1 >> select', 'gemini-pro');
  step('다른 키의 모델을 고르면 그 모델이 받는 수준만 고른다', same(await under(), ['claude-y', '└ 팀 · gemini-pro'])
    && same(await page.$$eval('.flow-panel .effort-pick', (e) => [...e[1].querySelectorAll('option')].map((o) => o.value)), ['', 'low', 'medium', 'high']), JSON.stringify(await under()));
  await page.click('button[value=stay]');
  await page.waitForTimeout(200);
  let kept = mock.preset('daily').flow;
  step('저장한 것: 끝으로 가는 화살표, 하위 에이전트의 키와 모델', same(kept.edges.at(-1), { from: 's1', to: '', label: '충분' })
    && kept.steps[1].helper_key === 'gemini/main' && kept.steps[1].helper_model === 'gemini-pro' && !('helper_model' in kept.steps[0]), JSON.stringify([kept.edges.at(-1), kept.steps[1]]));
  await page.selectOption(helper, '*');
  step('에이전트가 고르게 둘 수도 있다', same(await under(), ['claude-y', '└ 팀 · 에이전트가 고름']));
  await page.click('button[value=stay]');
  await page.waitForTimeout(200);
  kept = mock.preset('daily').flow;
  step('… 그러면 키는 남지 않는다', kept.steps[1].helper_model === '*' && !kept.steps[1].helper_key, JSON.stringify(kept.steps[1]));
  await page.click('details.panel summary');
  step('한도는 하위 에이전트의 수를 묻는다', (await texts('.grant .fields label')).some((x) => x.startsWith('하위 에이전트 총 수')) && !(await texts('.grant .fields label')).includes('총 에이전트 수'));

  // the run: the blocks in the order they ran, those a team block called under it, and no conductor
  await page.goto(`${BASE}/agents/runs/run:f1`, { waitUntil: 'networkidle' });
  const top = await page.$$eval('main > div > section > ul.tree > li, main section > ul.tree > li', (e) => [...new Set(e)].map((x) => x.querySelector('b').textContent + (x.textContent.includes('2번째') ? ' 2' : '')));
  step('실행의 에이전트: 블럭들이 돈 차례대로, 순서도 자신은 보이지 않는다', same(top, ['Leader', 'Worker', 'Reviewer', 'Leader 2']), JSON.stringify(top));
  const kids = await page.$$eval('ul.tree ul.tree > li', (e) => e.map((x) => `${x.querySelector('b').textContent} ${x.querySelector('.tag').textContent}`));
  step('팀 블럭이 부른 에이전트는 그 아래에 역할과 함께 선다', same(kids, ['a4 워커', 'a5 검증']), JSON.stringify(kids));
  step('지나온 길에 끝을 고른 것이 보인다', /→ Leader \(끝\)$/.test((await texts('main p.small'))[0]), (await texts('main p.small'))[0]);
  step('허가에는 순서도의 키·모델을 되풀이하지 않는다', !(await page.$('main section ol')) && (await page.textContent('main')).includes('하위 에이전트 16'));
  await page.screenshot({ path: 'out/flow-run.png', fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: 'out/flow-run-phone.png', fullPage: true });
  await page.goto(`${BASE}/agents/presets/daily`, { waitUntil: 'networkidle' });
  await page.screenshot({ path: 'out/flow-phone.png', fullPage: true });
  step('페이지 오류 없음', !errors.length, errors.join(' | ').slice(0, 300));
  await browser.close();
  console.log(`flow: ${lines.length} steps, failed: ${failed.length}`);
  console.log(lines.join('\n'));
  process.exit(failed.length ? 1 : 0);
})().catch((e) => { console.log(`flow: exception: ${e.message}`); console.log(lines.join('\n')); process.exit(1); });
