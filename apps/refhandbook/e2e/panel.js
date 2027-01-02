// The approvals panel (src/refhandbook/ui/approvals.html, MCP Apps: docs/handbook.md "Panels") in Chromium, in a frame of a
// page that plays the host as the spec has it (ext-apps 2026-01-26): the handshake, the tool's result drawn, a thing opened
// on the site by the host, the tool called again from the panel, the panel's size and the host's colours; and a host
// that never answers the handshake, which still hears that the panel is ready. The first line of the output is
// "panel: N steps, failed: M"; pictures go to web/e2e/out/panel-*.png.
const fs = require('fs');
const path = require('path');
const { run } = require('../../../web/e2e/kit');

const PAGE = fs.readFileSync(path.join(__dirname, '../../../src/refhandbook/ui/approvals.html'), 'utf8');
const SITE = 'https://site.test';
const NOW = Date.now() / 1000;
const WAITS = {
  url: `${SITE}/approvals`, at: NOW - 30,
  asks: [{ id: 41, text: 'keep the old table, or drop it?', asked: NOW - 600, url: `${SITE}/approvals` }],
  runs: [{ id: 'run:ab12', title: '로그 정리', goal: '지난주 로그를 정리한다', by: 'model', requested: NOW - 7200, url: `${SITE}/approvals/runs/run:ab12` }],
  grants: [{ kind: 'egress', name: 'pypi', version: 2, current: 1, widens: true, note: 'pip 이 닿게', author: 'model', asked: NOW - 90000, url: `${SITE}/approvals` }],
  rules: [], acts: [],
};

// the host: answers the panel as a client that draws MCP Apps does, and keeps what it was asked
const host = (answers) => `<!doctype html><html><body style="margin:0">
<iframe id="panel" sandbox="allow-scripts" style="width:640px;height:520px;border:0"></iframe>
<script>(() => {
  const log = window.__host = { got: [], opened: [], calls: [], sizes: [], initializedAfterAnswer: null };
  const frame = document.getElementById('panel');
  let answered = false;
  const to = (m) => frame.contentWindow.postMessage({ jsonrpc: '2.0', ...m }, '*');
  window.addEventListener('message', (ev) => {
    if (ev.source !== frame.contentWindow) return;
    const m = ev.data; log.got.push(m.method || ('answer ' + m.id));
    if (m.method === 'ui/initialize') {
      if (!${answers}) return;  // a host that says nothing
      answered = true;
      to({ id: m.id, result: { protocolVersion: '2026-01-26', hostInfo: { name: 'test host', version: '1' },
           hostCapabilities: { openLinks: {}, serverTools: {} },
           hostContext: { theme: 'light', styles: { variables: { '--color-text-primary': 'rgb(1, 2, 3)' } } } } });
    } else if (m.method === 'ui/notifications/initialized') {
      log.initializedAfterAnswer = answered;
      to({ method: 'ui/notifications/tool-input', params: { arguments: {} } });
      to({ method: 'ui/notifications/tool-result', params: { content: [{ type: 'text', text: 'WAITS' }], structuredContent: ${JSON.stringify(WAITS)} } });
    } else if (m.method === 'ui/open-link') { log.opened.push(m.params.url); to({ id: m.id, result: {} }); }
    else if (m.method === 'tools/call') {
      log.calls.push(m.params);
      to({ id: m.id, result: { content: [{ type: 'text', text: 'Nothing waits' }], structuredContent: { ...${JSON.stringify(WAITS)}, asks: [], runs: [], grants: [] } } });
    } else if (m.method === 'ui/notifications/size-changed') log.sizes.push(m.params);
  });
  frame.srcdoc = ${JSON.stringify(PAGE).replace(/</g, '\\u003c')};
})();</script></body></html>`;

run('panel', async ({ page, step, shot, sleep }) => {
  const seen = () => page.evaluate(() => JSON.parse(JSON.stringify(window.__host)));
  const panel = page.frameLocator('#panel');
  await page.setContent(host(true));
  await panel.locator('section[data-kind=runs] li').waitFor();
  let h = await seen();
  step('손잡기: 패널이 ui/initialize 를 묻고, 답을 들은 뒤 준비되었다고 말한다', h.got[0] === 'ui/initialize' && h.initializedAfterAnswer === true, JSON.stringify(h.got.slice(0, 4)));
  const heads = await panel.locator('section h2').allTextContents();
  step('도구의 결과를 종류마다 그린다: 물어본 것, 실행, 넓어지는 권한 (없는 종류는 서지 않는다)',
    JSON.stringify(heads) === JSON.stringify(['모델이 물어본 것1', '모델이 요청한 실행1', '넓어지는 권한1']), JSON.stringify(heads));
  const run1 = await panel.locator('section[data-kind=runs] li .what').innerText();
  step('실행은 이름 · 목표 · 누가 · 언제로 서고, 넓어지는 것은 그렇다고 표시된다',
    run1.includes('로그 정리') && run1.includes('지난주 로그를 정리한다') && run1.includes('2시간 전') && (await panel.locator('section[data-kind=grants] .tag').innerText()) === '넓어짐', run1);
  const ink = await panel.locator('h1').evaluate((e) => getComputedStyle(e).color);
  step('호스트가 준 색을 쓴다', ink === 'rgb(1, 2, 3)', ink);
  step('제 크기를 호스트에 알린다', h.sizes.length > 0 && h.sizes.at(-1).height > 100, JSON.stringify(h.sizes.at(-1)));
  await shot('drawn');
  await panel.locator('section[data-kind=runs] button.open').click();
  await panel.locator('#site').click();
  await sleep(200);
  h = await seen();
  step('열기는 그것을 사이트에서 연다: 호스트에게 ui/open-link 로 청한다', JSON.stringify(h.opened) === JSON.stringify([`${SITE}/approvals/runs/run:ab12`, `${SITE}/approvals`]), JSON.stringify(h.opened));
  await panel.locator('#again').click();
  await panel.locator('p.empty').waitFor();
  h = await seen();
  step('다시 보기는 호스트를 거쳐 approvals 도구를 다시 부르고 그 결과를 그린다',
    JSON.stringify(h.calls) === JSON.stringify([{ name: 'approvals', arguments: {} }]) && (await panel.locator('p.empty').innerText()) === '기다리는 것이 없습니다.', JSON.stringify(h.calls));
  step('여기서는 정하지 않는다: 승인 · 거절 · 답하는 단추가 없다',
    (await panel.locator('button').allTextContents()).every((t) => ['다시 보기', '사이트에서 열기', '열기'].includes(t)), JSON.stringify(await panel.locator('button').allTextContents()));
  // a host that never answers the handshake still hears that the panel is ready, and draws what it sends then
  await page.setContent(host(false));
  await panel.locator('section[data-kind=runs] li').waitFor({ timeout: 5000 });
  h = await seen();
  step('손잡기에 답하지 않는 호스트도 준비되었다는 말을 듣는다', h.initializedAfterAnswer === false && h.got.includes('ui/notifications/initialized'), JSON.stringify(h.got.slice(0, 4)));
}, { width: 720, height: 600 });
