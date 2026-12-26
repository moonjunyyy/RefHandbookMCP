// The knowledge graph read as a tree (/handbook/tree, web/src/pages/tree.ts), in Chromium against the mock site (run.sh
// sets the roots): the two tabs of the handbook (the drawing and the tree), a topic's rows nested under what each rests
// on with the rest marked on the line, a row pressed said beside the tree and edited there (the tree read again with
// the row still chosen), the tree read up from it, the address
// keeping the reading, the page within the window in both colour schemes and on a phone. Screenshots: out/tree-*.png.
// First line of the output: "tree view: N steps, failed: M".
const { chromium } = require('playwright');
const fs = require('fs');
const mock = require('./mock');

const BASE = mock.ORIGIN;
const lines = [], failed = [], errors = [];
const step = (name, ok, detail) => { lines.push(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' — ' + detail : ''}`); if (!ok) failed.push(name); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const side = (page) => page.$eval('.kg-side', (e) => e.innerText.trim());
const wide = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

(async () => {
  fs.mkdirSync('out', { recursive: true });
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  for (const scheme of ['light', 'dark']) {
    const ctx = await browser.newContext({ viewport: { width: 1100, height: 820 }, locale: 'ko-KR', colorScheme: scheme });
    await mock.install(ctx);
    mock.reset();
    mock.put('site', 'prefs', { apps: ['refhandbook'] });
    const page = await ctx.newPage();
    page.on('pageerror', (e) => errors.push(String(e)));
    page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
    page.on('response', (r) => { if (r.status() >= 400) errors.push(`${r.status()} ${r.url()}`); });
    await page.goto(`${BASE}/handbook/tree`, { waitUntil: 'networkidle' });
    await page.waitForSelector('.kg-rows[data-rows]');
    await sleep(200);
    if (scheme === 'light') {
      const tabs = await page.$$eval('.page-head :is(.tabs, .segs) a', (a) => a.map((x) => [x.textContent, x.getAttribute('href'), x.hasAttribute('aria-current')]));
      step('두 탭: 그래프와 트리, 지금 쪽이 트리', JSON.stringify(tabs) === JSON.stringify([['그래프', '/handbook', false], ['트리', '/handbook/tree', true]]), JSON.stringify(tabs));
      const rows = await page.$$eval('.kg-rows li', (li) => li.map((x) => { let d = 0; for (let p = x.parentElement; p && !p.classList.contains('kg-rows'); p = p.parentElement) if (p.tagName === 'UL') d++; return [d, x.querySelector('b').textContent]; }));
      step('주제의 행이 기대는 것 아래에 놓인다', JSON.stringify(rows) === JSON.stringify([[1, 'E1'], [2, 'E2'], [3, 'H1']]), JSON.stringify(rows));
      const text = await page.$eval('.kg-rows', (e) => e.textContent);
      step('나머지 근거는 줄에 적힌다: +같은 주제, ↗다른 주제', text.includes('+E1') && text.includes('↗ num/A1'), text.replace(/\s+/g, ' ').slice(0, 160));
      step('첫 단은 열려 있고 그 아래는 접혀 있다', await page.$eval('.kg-rows details', (d) => d.open) && !(await page.$$eval('.kg-rows details details', (d) => d.map((x) => x.open))).some(Boolean));
      step('고른 주제가 선택 상자에 있다', await page.$eval('.kg-bar select', (s) => s.value) === 'n:geo');
      await page.click('.kg-rows details details summary');  // E2's line, under the open E1: it opens and is said beside
      await sleep(300);
      step('줄을 누르면 펼쳐지고 옆에 말한다', (await side(page)).startsWith('E2 · its chart') && await page.$eval('.kg-rows details details', (d) => d.open), (await side(page)).slice(0, 40));
      // each number of links opens the nodes it counts, and a node is a way to read the tree from there; how it is known
      // names the job that measured it, a link to its output (site-frame U56)
      await page.click('.kg-side .kg-links summary:text-is("ref 1")');
      const linked = await page.$$eval('.kg-side .kg-links details[open] a', (as) => as.map((a) => [a.textContent, a.getAttribute('href')]));
      step('연결의 수를 누르면 그 노드들이 나오고, 각각 그 자리로 이어진다', JSON.stringify(linked) === JSON.stringify([['로그 차트', '/handbook/tree?id=n%3Ageo']]), JSON.stringify(linked));
      step('근거에 적힌 작업은 그 출력으로 이어진다', (await page.$eval('.kg-side .kg-text a', (a) => a.getAttribute('href')).catch(() => '')) === '/sandbox/jobs/job%3Aaa11bb22cc');
      // what it says is edited beside the tree (lib/kg-edit.ts; graph_api.edit): the tree is read again and the line stays chosen
      const acts = await page.$$eval('.kg-side .actions button', (b) => b.map((x) => x.textContent));
      step('행 옆에는 고치기가 있다', JSON.stringify(acts) === JSON.stringify(['이것에 기대는 것', '이것이 기대는 것', '고치기']), JSON.stringify(acts));
      await page.click('.kg-side .actions button:text-is("고치기")');
      await page.waitForSelector('dialog[open] textarea[name=text]');
      const was = await page.$eval('dialog[open] textarea[name=text]', (e) => e.value);
      step('고치기 창은 그 행의 지금 글로 시작한다', was.startsWith('E2 · its chart') && !(await page.$('dialog[open] input[name=title]')), JSON.stringify(was));
      await page.fill('dialog[open] textarea[name=text]', 'its chart over the whole line');
      await page.click('dialog[open] button:text-is("저장")');
      await page.waitForFunction(() => (document.querySelector('.kg-side h2') || {}).textContent === 'E2 · its chart over the whole line');
      const toast = await page.$eval('.toast', (e) => e.textContent).catch(() => '');
      step('고치면 옆에 새 글을 말하고, 기대는 것의 수를 알린다', toast.includes('1개는 다음 세션이 다시 판정합니다'), toast);
      step('다시 읽은 트리에서도 그 줄이 골라져 있다', await page.$eval('.kg-rows .sel', (e) => e.dataset.id).catch(() => '') === 'n:e2'
        && await page.$eval('.kg-rows details details', (d) => d.open));
      await page.click('.kg-rows button.kg-row');  // H1, a leaf
      await sleep(300);
      step('잎을 누르면 그것을 말하고 표시한다', (await side(page)).startsWith('H1 · the chart is smooth') && (await page.$$('.kg-rows .sel')).length === 1);
      await page.click('.kg-side .actions button:nth-child(2)');  // what it rests on
      await page.waitForFunction(() => location.search.includes('dir=up'));
      await sleep(300);
      const up = await page.$$eval('.kg-rows li b', (b) => b.map((x) => x.textContent));
      step('위로 읽으면 그것이 기대는 것이 아래로 놓인다', JSON.stringify(up) === JSON.stringify(['geo/E2', 'geo/E1']), JSON.stringify(up));
      step('주소가 읽기를 지닌다', new URL(page.url()).searchParams.get('id') === 'n:h1' && new URL(page.url()).searchParams.get('topic') === 'n:geo', page.url());
      step('주제로 돌아가는 길이 있다', (await page.$eval('.kg-outline .kg-meta', (e) => e.innerText)).includes('주제로'));
    }
    step(`창 안에 든다 (${scheme})`, (await wide(page)) <= 0, String(await wide(page)));
    await page.screenshot({ path: `out/tree-${scheme}.png`, fullPage: true });
    if (scheme === 'light') {
      await page.setViewportSize({ width: 390, height: 844 });
      await sleep(300);
      const cols = await page.$eval('.kg', (g) => getComputedStyle(g).gridTemplateColumns.split(' ').length);
      step('폰에서는 한 단', cols === 1 && (await wide(page)) <= 0, `${cols} · ${await wide(page)}`);
      await page.screenshot({ path: 'out/tree-phone.png', fullPage: true });
    }
    await ctx.close();
  }
  step('쪽 오류 없음', errors.length === 0, errors.join(' / ').slice(0, 300));
  await browser.close();
  console.log(`tree view: ${lines.length} steps, failed: ${failed.length}`);
  console.log(lines.join('\n'));
  process.exit(failed.length ? 1 : 0);
})().catch((e) => { console.log(`tree view: exception: ${e && e.stack || e}`); process.exit(2); });
