// The knowledge graph's page (/handbook, src/graph.ts), in Chromium against the mock site (run.sh sets the
// roots): the topics alone at first, what two of them share summed into one line, drawn as marks when its key is switched
// on and said beside the map when the line is pressed; a topic pressed opens into its statements, a sector a kind, says
// itself beside the map, where it is edited, and closes back to the same places; found by name; a topic dragged stays, also
// after a reload, until it is put back; a larger scale moves the marks apart and keeps the letters' size. How the map is
// worked out is graph-map.mjs. First line of the output: "graph view: N steps, failed: M".
const { chromium } = require('playwright');
const mock = require('../../../web/e2e/mock');

const BASE = mock.ORIGIN;
const lines = [], failed = [], errors = [];
const step = (name, ok, detail) => { lines.push(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ' — ' + detail : ''}`); if (!ok) failed.push(name); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const nodes = (page) => page.$eval('.kg-canvas', (c) => c.graph.nodes());
const point = (page, id) => page.$eval('.kg-canvas', (c, i) => c.graph.point(i), id);
const side = (page) => page.$eval('.kg-side', (e) => e.innerText.trim());
const press = async (page, id) => { const [x, y] = await point(page, id); await page.mouse.click(x, y); await sleep(500); };

(async () => {
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  const ctx = await browser.newContext({ viewport: { width: 1100, height: 820 }, locale: 'ko-KR' });
  await mock.install(ctx);
  mock.reset();
  mock.put('site', 'prefs', { apps: ['refhandbook'] });
  const page = await ctx.newPage();
  page.on('pageerror', (e) => errors.push(String(e)));
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  await page.goto(`${BASE}/handbook`, { waitUntil: 'networkidle' });
  await page.waitForSelector('.kg-canvas[data-nodes]');
  await sleep(400);

  const first = await nodes(page);
  const ties = await page.$eval('.kg-canvas', (c) => c.graph.ties());
  step('개괄: 주제만 서고, 둘이 함께 닿는 것(행 · 태그)과 길은 선 하나로 모인다', first.map((n) => n.id).sort().join() === 'n:geo,n:num' && ties.length === 1 && ties[0].rows === 1 && ties[0].tags === 1 && ties[0].main,
    JSON.stringify([first.map((n) => n.id), ties]));
  const inked = await page.$eval('.kg-canvas', (c) => { const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let n = 0; for (let i = 3; i < d.length; i += 4) if (d[i]) n++; return n; });
  step('그림: 캔버스에 그려져 있다', inked > 500, String(inked));
  const stage = await page.$eval('.kg-stage', (b) => ({ bottom: Math.round(b.getBoundingClientRect().bottom), window: window.innerHeight, height: b.clientHeight }));
  step('그림은 창 아래 끝까지를 쓴다', stage.bottom <= stage.window && stage.window - stage.bottom < 80 && stage.height > 300, JSON.stringify(stage));
  step('옆에는 주제의 목록과 찾기가 선다', (await page.$$('.kg-side .kg-topics li')).length === 2 && (await side(page)).includes('로그 차트'));
  await page.reload({ waitUntil: 'networkidle' });
  await page.waitForSelector('.kg-canvas[data-nodes]');
  await sleep(300);
  step('다시 열어도 같은 자리다', JSON.stringify(await nodes(page)) === JSON.stringify(first));

  // the layers: what several topics reach, drawn as marks when its key is switched on
  const layer = (name) => page.click(`.kg-legend button:has-text("${name}")`);
  await layer('태그');
  step('범례의 태그를 켜면 두 주제가 함께 가진 태그가 그 사이에 선다', (await nodes(page)).some((n) => n.id === 'tag:charts') && (await nodes(page)).length === 3);
  await press(page, 'tag:charts');
  step('그것을 누르면 그것을 말하고, 여기서 고치지 않는다', (await side(page)).includes('charts') && !(await page.$('.kg-side .actions button')), (await side(page)).slice(0, 40));
  await page.keyboard.press('Escape');
  await layer('태그');
  step('끄면 다시 주제만 선다; 한 주제만 가진 카드는 켤 것이 없다', (await nodes(page)).length === 2 && await page.$eval('.kg-legend button:has-text("카드")', (b) => b.disabled));

  // a tie pressed says what it is made of
  const [ga, gb] = [await point(page, 'n:geo'), await point(page, 'n:num')];
  await page.mouse.click((ga[0] + gb[0]) / 2, (ga[1] + gb[1]) / 2);
  await sleep(200);
  step('선을 누르면 두 주제가 함께 닿는 것을 늘어놓는다', (await side(page)).includes('함께 닿는 행 1') && (await side(page)).includes('geo/E1') && (await side(page)).includes('함께 가진 태그 1'), (await side(page)).replace(/\s+/g, ' ').slice(0, 160));
  await page.click('.kg-side .kg-topics button:has-text("geo/E1")');
  await sleep(300);
  step('거기서 행을 누르면 그것을 말한다', (await side(page)).includes('본문'), (await side(page)).slice(0, 60));
  await page.keyboard.press('Escape');
  await sleep(100);

  await press(page, 'n:geo');
  await sleep(300);
  const opened = await nodes(page), what = await page.$eval('.kg-canvas', (c) => c.graph.opened());
  step('주제를 누르면 그 행이 종류마다 한 부채꼴로 펼쳐진다', opened.length === 5 && opened.some((n) => n.id === 'n:h1') && what.id === 'n:geo' && what.kinds.map((k) => `${k.kind} ${k.n}`).join() === 'object 2,claim 1', JSON.stringify([opened.map((n) => n.id), what]));
  const said = await side(page);
  step('옆에 그 주제를 말한다', said.includes('로그 차트') && said.includes('행 3개'), said.replace(/\s+/g, ' ').slice(0, 120));
  // the topic is edited beside the drawing (lib/kg-edit.ts; graph_api.edit): its title and question; the drawing takes the title
  await page.click('.kg-side .actions button:text-is("편집…")');
  await page.waitForSelector('dialog[open] input[name=title]');
  step('주제의 고치기 창: 제목과 질문, 지금 제목으로 시작한다', await page.$eval('dialog[open] input[name=title]', (e) => e.value) === '로그 차트'
    && !!(await page.$('dialog[open] textarea[name=question]')) && !(await page.$('dialog[open] textarea[name=text]')));
  await page.fill('dialog[open] input[name=title]', '로그 차트, 고쳐 씀');
  await page.fill('dialog[open] textarea[name=question]', '차트는 무엇을 지키는가?');
  await page.click('dialog[open] button:text-is("저장")');
  await page.waitForFunction(() => (document.querySelector('.kg-side h2') || {}).textContent === '로그 차트, 고쳐 씀');
  const drawn = (await nodes(page)).find((n) => n.id === 'n:geo');
  step('고친 제목이 옆과 그림에 함께 바뀌고, 열린 것은 그대로다', drawn.title === '로그 차트, 고쳐 씀' && (await nodes(page)).length === 5, JSON.stringify(drawn));
  await press(page, 'n:h1');
  step('펼친 행을 누르면 그것을 말한다', (await side(page)).includes('H1'), (await side(page)).slice(0, 60));
  const shut = await page.$eval('.kg-canvas', (c) => { const o = c.graph.opened(), p = c.graph.point(o.id); return [p[0], p[1] - o.r * .97]; });
  await page.mouse.click(...shut);
  await sleep(500);
  step('펼친 주제의 바탕을 누르면 접히고, 모두 제자리로 돌아온다', JSON.stringify((await nodes(page)).map((n) => [n.id, Math.round(n.x), Math.round(n.y)])) === JSON.stringify(first.map((n) => [n.id, Math.round(n.x), Math.round(n.y)])), JSON.stringify(await nodes(page)));

  // found by name: the list narrows, Enter opens the first
  await page.keyboard.press('/');
  await page.waitForFunction(() => document.activeElement?.matches('.kg-find'));
  await page.keyboard.type('자연');
  step('/ 로 주제를 찾는다: 적는 대로 줄어든다', (await page.$$('.kg-side .kg-topics li')).length === 1 && (await side(page)).includes('자연수'));
  await page.fill('.kg-find', '');

  const [x, y] = await point(page, 'n:num');
  await page.mouse.move(x, y); await page.mouse.down(); await page.mouse.move(x + 90, y + 40, { steps: 6 });
  await page.mouse.up();
  await sleep(200);
  const [x2, y2] = await point(page, 'n:num');
  step('끌면 옮겨져 거기 서고, 누른 것으로 치지 않는다', Math.abs(x2 - x - 90) < 3 && Math.abs(y2 - y - 40) < 3 && (await nodes(page)).length === 2, JSON.stringify([Math.round(x2 - x), Math.round(y2 - y)]));
  const moved = (await nodes(page)).find((n) => n.id === 'n:num');
  await page.reload({ waitUntil: 'networkidle' });
  await page.waitForSelector('.kg-canvas[data-nodes]');
  await sleep(300);
  const still = (await nodes(page)).find((n) => n.id === 'n:num');
  step('다시 열어도 옮긴 자리에 있다', Math.hypot(still.x - moved.x, still.y - moved.y) < 2, JSON.stringify([still, moved]));
  await page.click('.kg-tools button[aria-label="옮긴 자리 되돌리기"]');
  step('되돌리면 처음 자리다', JSON.stringify((await nodes(page)).map((n) => [n.id, n.x, n.y])) === JSON.stringify(first.map((n) => [n.id, n.x, n.y])) && await page.$eval('.kg-tools', (e) => ![...e.children].some((b) => b.getAttribute('aria-label') === '옮긴 자리 되돌리기' && getComputedStyle(b).display !== 'none')));

  const before = await point(page, 'n:geo'), other = await point(page, 'n:num');
  await page.click('.kg-tools button:nth-child(2)');
  await sleep(200);
  const after = await point(page, 'n:geo'), other2 = await point(page, 'n:num');
  step('+ 로 커진다', Math.hypot(after[0] - other2[0], after[1] - other2[1]) > Math.hypot(before[0] - other[0], before[1] - other[1]) * 1.1);
  // the scale moves the nodes apart and leaves what is drawn its size (U23-1)
  const seen = () => page.$eval('.kg-canvas', (c) => ({ scale: c.graph.scale(), letters: c.graph.letters(), written: c.graph.written(), mark: c.graph.mark('n:geo') }));
  const crossing = (list) => list.some((a, i) => list.some((b, j) => j > i && a.box[0] < b.box[2] && b.box[0] < a.box[2] && a.box[1] < b.box[3] && b.box[1] < a.box[3]));
  await page.keyboard.press('0');
  await sleep(400);
  const low = await seen();
  const [cx, cy] = await point(page, 'n:geo');
  await page.mouse.move(cx, cy);
  for (let i = 0; i < 10; i++) { await page.mouse.wheel(0, -120); await sleep(30); }
  await sleep(200);
  const high = await seen(), [zx, zy] = await point(page, 'n:geo');
  step('확대는 사이를 벌리고 그린 것의 크기는 둔다: 짚은 자리가 그대로이고, 글자 크기가 같으며, 이름이 서로 겹치지 않고, 표식은 조금만 커진다',
    high.scale > low.scale * 3 && Math.hypot(zx - cx, zy - cy) < 5 && high.written.length > 0 && high.written.every((l) => low.written.every((m) => m.id !== l.id || m.px === l.px))
    && !crossing(low.written) && !crossing(high.written) && high.mark > 0 && high.mark <= low.mark * 1.9 && high.letters > low.letters,
    JSON.stringify({ low: [low.scale, low.letters, low.mark, low.written.map((l) => [l.id, l.px])], high: [high.scale, high.letters, high.mark, high.written.map((l) => [l.id, l.px])], at: [zx - cx, zy - cy] }));
  step('쪽 오류 없음', errors.length === 0, errors.join(' / ').slice(0, 300));

  await browser.close();
  console.log(`graph view: ${lines.length} steps, failed: ${failed.length}`);
  console.log(lines.join('\n'));
  process.exit(failed.length ? 1 : 0);
})().catch((e) => { console.log(`graph view: exception: ${e && e.stack || e}`); process.exit(2); });
