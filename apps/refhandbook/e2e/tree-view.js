// The knowledge graph read as a tree (/handbook/tree, src/tree.ts), in Chromium against the mock site (run.sh
// sets the roots): the two tabs of the handbook (the drawing and the tree), a topic's statements one line each under what
// it rests on, the legend that shows and puts away, a line pressed or come to with the arrows said beside with what it
// rests on and what came of it marked in place, words looked for, a statement edited there (read again with the line still
// chosen), the outline read up from it, the address keeping the reading, the page within the window in both colour
// schemes and on a phone. Screenshots: out/tree-*.png.
// First line of the output: "tree view: N steps, failed: M".
const { chromium } = require('playwright');
const fs = require('fs');
const mock = require('../../../web/e2e/mock');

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
      const rowsOf = () => page.$$eval('.kg-line', (ls) => ls.map((x) => [+x.getAttribute('aria-level'), x.querySelector('.kg-said').textContent, (x.querySelector('.kg-end code') || {}).textContent || '', x.getAttribute('aria-expanded')]));
      const line = (id) => `.kg-line[data-id="${id}"]`;
      step('한 줄이 한 행이고, 닫힌 채 시작한다: 하는 말이 먼저, 짧은 이름은 끝에', JSON.stringify(await rowsOf()) === JSON.stringify([[1, 'the object', 'E1', 'false']]), JSON.stringify(await rowsOf()));
      const marks = await page.$$eval('.kg-show', (b) => b.map((x) => [x.querySelector('.kg-show-word').textContent, x.querySelector('.kg-n').textContent, x.getAttribute('aria-pressed')]));
      step('범례는 어떻게 서 있는지와 그 수이고, 누르면 보이고 가린다', JSON.stringify(marks) === JSON.stringify([['열린 것', '1', 'true'], ['서 있는 것', '2', 'true']]), JSON.stringify(marks));
      step('고른 주제가 선택 상자에 있다', await page.$eval('.kg-bar select', (s) => s.value) === 'n:geo');
      await page.click(`${line('n:e1')} .kg-twist`);
      step('화살표를 누르면 펼쳐지기만 하고 고르지는 않는다', (await rowsOf()).length === 2 && !(await page.$('.kg-line.sel')));
      await page.click(line('n:e2'));  // E2's line: it opens and is said beside
      await sleep(300);
      step('줄을 누르면 펼쳐지고 옆에 말한다', (await side(page)).includes('E2 · its chart') && JSON.stringify((await rowsOf()).map((r) => r.slice(0, 3))) === JSON.stringify([[1, 'the object', 'E1'], [2, 'its chart', 'E2'], [3, 'the chart is smooth', 'H1']]), (await side(page)).slice(0, 60));
      const near = await page.$$eval('.kg-near', (e) => e.map((x) => [x.closest('.kg-line').dataset.id, x.textContent]));
      step('고른 줄이 기대는 것과 거기서 나온 것이 제자리에서 표시된다', JSON.stringify(near) === JSON.stringify([['n:e1', '근거'], ['n:h1', '나온 것']]), JSON.stringify(near));
      step('줄마다 높이가 같다', new Set(await page.$$eval('.kg-line', (ls) => ls.map((x) => Math.round(x.getBoundingClientRect().height)))).size === 1);
      // by keyboard: the arrows go through the lines and are said once they rest; left closes, then goes to what it stands under
      await page.keyboard.press('ArrowDown');
      await sleep(400);
      step('↓ 로 다음 줄이 골라지고 말해진다', (await side(page)).includes('H1 · the chart is smooth') && await page.evaluate(() => document.activeElement.dataset.id) === 'n:h1');
      const way = await page.$eval('.kg-path', (n) => n.innerText.replace(/\s+/g, ' ').trim());
      step('거기까지의 길이 적힌다', way === 'E1 › E2 ›', way);
      await page.keyboard.press('ArrowLeft');
      await page.keyboard.press('ArrowLeft');
      step('← 는 위로 가고, 다시 누르면 접는다', await page.evaluate(() => document.activeElement.dataset.id) === 'n:e2' && (await rowsOf()).length === 2);
      await page.keyboard.press('ArrowRight');
      step('→ 는 편다', (await rowsOf()).length === 3);
      // found by a word: the lines that say it, under what they stand under
      await page.fill('.kg-find', 'smooth');
      step('찾은 말이 있는 줄만 그 위의 줄과 함께 남고, 말이 표시된다', (await rowsOf()).length === 3 && (await page.$$eval('.kg-line mark', (m) => m.map((x) => x.textContent))).join() === 'smooth');
      await page.fill('.kg-find', 'nowhere');
      step('없으면 없다고 말한다', (await page.$eval('.kg-rows', (e) => e.textContent)) === '그런 줄이 없습니다.');
      await page.fill('.kg-find', '');
      await page.click('.kg-show:has(.kg-dot.open)');
      step('범례를 끄면 그렇게 서 있는 줄이 빠진다', JSON.stringify((await rowsOf()).map((r) => r[2])) === '["E1","E2"]', JSON.stringify(await rowsOf()));
      await page.click('.kg-show:has(.kg-dot.open)');
      await page.click(line('n:e2'));
      await sleep(300);
      // each number of links opens the nodes it counts, and a node is a way to read the tree from there; how it is known
      // names the job that measured it, a link to its output (site-frame U56)
      await page.click('.kg-side .kg-links summary:text-is("담긴 주제 1")');
      const linked = await page.$$eval('.kg-side .kg-links details[open] a', (as) => as.map((a) => [a.textContent, a.getAttribute('href')]));
      step('연결의 수를 누르면 그 노드들이 나오고, 각각 그 자리로 이어진다', JSON.stringify(linked) === JSON.stringify([['로그 차트', '/handbook/tree?id=n%3Ageo']]), JSON.stringify(linked));
      step('근거에 적힌 작업은 그 출력으로 이어진다', (await page.$eval('.kg-side .kg-text a', (a) => a.getAttribute('href')).catch(() => '')) === '/sandbox/jobs/job%3Aaa11bb22cc');
      // what it says is edited beside the tree (lib/kg-edit.ts; graph_api.edit): the tree is read again and the line stays chosen
      const acts = await page.$$eval('.kg-side .actions button', (b) => b.map((x) => x.textContent));
      step('행 옆에는 고치기가 있다', JSON.stringify(acts) === JSON.stringify(['여기서 나온 것만', '근거를 거슬러', '고치기']), JSON.stringify(acts));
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
        && (await rowsOf()).length >= 2);
      if (!(await page.$(line('n:h1')))) await page.click(`${line('n:e2')} .kg-twist`);
      await page.click(line('n:h1'));  // H1, a leaf
      await sleep(300);
      step('잎을 누르면 그것을 말하고 표시한다', (await side(page)).includes('H1 · the chart is smooth') && (await page.$$('.kg-rows .sel')).length === 1);
      await page.click('.kg-side .actions button:nth-child(2)');  // what it rests on
      await page.waitForFunction(() => location.search.includes('dir=up'));
      await sleep(300);
      const up = (await rowsOf()).map((r) => [r[0], r[2]]);
      step('거슬러 읽으면 그것이 기대는 것이 아래로 펼쳐진 채 놓인다', JSON.stringify(up) === JSON.stringify([[1, 'geo/E2'], [2, 'geo/E1']]), JSON.stringify(up));
      step('주소가 읽기를 지닌다', new URL(page.url()).searchParams.get('id') === 'n:h1' && new URL(page.url()).searchParams.get('topic') === 'n:geo', page.url());
      const from = await page.$eval('.kg-where', (e) => e.innerText);
      step('무엇에서 읽는지 말하고, 주제로 돌아가는 길이 있다', from.includes('← 주제로') && from.includes('the chart is smooth') && from.includes('근거를 거슬러'), from);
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
