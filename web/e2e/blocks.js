// Flows of blocks for things that are no photos (docs/blockflow.md): the editor (web/shared/1/blocks.ts) put on a page with nothing
// but the tables of a made-up place — letters put into boxes, tests/portal/test_blockflow.py — and the engine that answers for
// it. What an app has to bring is what stands in `mounted` below.
const { execFileSync } = require('child_process');
const path = require('path');
const { run } = require('./kit');
const { chance, clear, judged, made, seen } = require('./drawn');

const ROOT = path.join(__dirname, '../..');
const SAY = `
import json, sys
sys.path[:0] = [${JSON.stringify(ROOT)}, ${JSON.stringify(path.join(ROOT, 'src'))}]
from portal import blockflow
from tests.portal.test_blockflow import KIT, MAIL
d = json.load(sys.stdin)
if not d:
    out = blockflow.tables(KIT, MAIL)
elif d.get("block"):
    try:
        trip, come, said = blockflow.tried(KIT, d["flow"], d["block"], MAIL)
        out = {"of": len(come), "said": [[MAIL[i][0], x] for i, x in zip(come, said) if x is not None], "known": trip.known.all(come[0]) if come else {}}
    except blockflow.FlowError as e:
        out = {"wrong": str(e), "block": e.block}
else:
    trip, _ = blockflow.walk(KIT, blockflow.read(KIT, d["flow"]), MAIL, range(len(MAIL)), [None] * len(MAIL))
    out = trip.mine
print(json.dumps(out))`;
const engine = (d) => JSON.parse(execFileSync('python3', ['-c', SAY], { input: JSON.stringify(d) }));

run('blocks', async ({ page, step, open }) => {
  await page.exposeFunction('engine', engine);
  await open('/', 'main');
  const mounted = await page.evaluate(async () => {
    const { editor } = await import('/apps/site/shared/1/blocks.js');
    const sheet = document.createElement('link');
    Object.assign(sheet, { rel: 'stylesheet', href: '/auth/static/blocks.css' });
    document.head.append(sheet);
    const tables = await window.engine(null), said = document.createElement('p');
    const flow = editor({
      kit: { tables, thing: '편지' }, flow: { start: '', blocks: [] }, counted: () => null, way: () => null, foot: () => said, drawn: () => undefined,
      changed: () => { window.now = flow.flow(); },
      tried: async (b) => { const r = await window.engine({ flow: flow.flow(), block: b.id }); return { ...r, el: r.said ? `${r.of}: ${r.said.map(([of, x]) => `${of} ${JSON.stringify(x)}`).join(' | ')}` : null }; },
    });
    const main = document.querySelector('main'), el = document.createElement('div'), first = document.createElement('button');
    el.className = 'flow-editor'; first.id = 'first'; first.textContent = '+';
    first.onclick = () => flow.add(first);
    el.append(flow.el, flow.panel);
    main.replaceChildren(first, el);
    flow.draw(true);
    window.flow = flow;
    return tables.blocks.map((b) => b.id).join();
  });
  const found = (want) => page.waitForFunction((x) => document.querySelector('.found')?.textContent.includes(x), want).then(() => page.textContent('.found'));
  const add = async (from, kind) => { await page.$eval(from, (e) => e.scrollIntoView({ block: 'center' })); await page.click(from); await page.click(`.menu .menu-item:has-text("${kind}")`); };
  const block = (kind) => page.$$eval(`.chart-block.is-${kind}`, (e) => e.map((x) => ({ id: x.dataset.step, text: x.textContent })));

  await add('#first', '조건으로 나누기');
  step('첫 블록: 무엇을 물을 수 있는지는 그곳의 표가 정한다', mounted === 'ask,make,box' && (await page.$$eval('.condition select[aria-label="무엇을"] optgroup', (e) => e.map((x) => `${x.label}: ${[...x.children].map((o) => o.textContent).join(' ')}`))).join(' / ') === '편지: 제목 쪽수 보낸 이 / 변수: 보낸 이 쪽수');
  await page.selectOption('.condition select[aria-label="어떻게"]', 're');
  await page.fill('.condition .words input', String.raw`^\[Vol\.(?P<호>\d+)\] (?P<철>\S+)`);
  step('적는 대로 엔진에 묻는다', /^5: \[Vol\.02\] 봄호 원고 .*"호":"02"/.test(await found('봄호')), await page.textContent('.found'));
  const [q] = await block('ask');
  await add(`.chart-add[data-act="${q.id}.yes"]`, '변수 만들기');
  await page.fill('.fill[data-param="name"] input', '몇째'); await page.press('.fill[data-param="name"] input', 'Tab');
  await page.selectOption('.blocks-panel select[aria-label="만드는 법"]', 'sum');
  await page.click('.fill[data-param="sum"] input');
  await page.click('.words-bar .chip[data-variable="호"]');
  await page.keyboard.type(' * 2');
  await found('"몇째":"20"');
  const [m] = await block('make');
  await add(`.chart-add[data-act="${m.id}.then"]`, '함에 넣기');
  await page.click('.fill[data-param="box"] input');
  await page.click('.words-bar .chip[data-variable="철"]');
  await page.keyboard.type('/');
  await page.click('.words-bar .chip[data-variable="몇째"]');
  await page.click('.words-forms .chip:has-text("세 자리로")');
  step('제 블록도 선언만으로 그려지고, 위의 변수가 든다', /"":"여름호\/020"/.test(await found('여름호/020')) && /함에 넣기〈철〉\/〈몇째〉/.test((await block('box'))[0].text), (await block('box'))[0].text);
  await page.waitForFunction(() => window.now?.blocks.length === 3);
  step('짠 대로 엔진이 보낸다', JSON.stringify(engine({ flow: await page.evaluate(() => window.now) })) === '["봄호/004","여름호/020",null,null,null]', JSON.stringify(engine({ flow: await page.evaluate(() => window.now) })));

  // ── the drawing: arrows beside one another, whatever the flow ──
  const now = () => page.evaluate(() => structuredClone(window.flow.flow())), look = async () => judged(await seen(page, await now()));
  const show = (f) => page.evaluate((f) => { const t = performance.now(); window.flow.set(f, true); return performance.now() - t; }, f);
  const sum = { along: 0, over: 0, under: 0, on: 0, cross: 0 }, plus = (j) => { for (const k of Object.keys(sum)) sum[k] += j[k]; };
  let flows = 0, slow = 0;
  for (const n of [3, 5, 8, 12, 20]) for (let s = 0; s < 10; s++, flows++) { slow = Math.max(slow, await show(made(100 * n + s, n))); plus(await look()); }
  step('아무렇게나 만든 순서도에서도 화살표는 서로 겹치지 않고, 블록이나 남의 말 위로 지나지 않는다', clear(sum) && sum.cross < flows / 4, `${flows}: ${JSON.stringify(sum)}, ${Math.round(slow)} ms`);
  await show(made(3, 60));
  step('블록이 예순 개여도', clear(await look()), JSON.stringify(await look()));
  for (const k of Object.keys(sum)) sum[k] = 0;
  const r = chance(7);
  for (let s = 0; s < 20; s++) {  // put anywhere, upside down too
    const f = made(500 + s, 9), cells = Array.from({ length: 16 }, (_, i) => [i % 4, i >> 2]);
    for (const b of f.blocks) [b.at] = cells.splice(Math.floor(r() * cells.length), 1);
    await show(f);
    plus(await look());
  }
  step('손으로 아무 데나 놓아도', clear(sum), JSON.stringify(sum));

  // ── laid out by hand ──
  const asks = (id, yes, no) => ({ id, kind: 'ask', if: { any: false, of: [{ field: 'subject', op: 'has', value: id }] }, yes, no }), box = (id, then = '') => ({ id, kind: 'box', box: id, then });
  await show({ start: 'a', blocks: [asks('a', 'x', 'b'), asks('b', 'y', 'c'), asks('c', '', ''), box('x', 'c'), box('y')] });
  const mid = (sel) => page.$eval(sel, (e) => { const b = e.getBoundingClientRect(); return { x: b.x + b.width / 2, y: b.y + b.height / 2 }; }), step_ = (id) => `.chart-block[data-step="${id}"]`, shape = (id) => `${step_(id)} .chart-shape`;
  await page.$eval('.flow-canvas', (e) => e.scrollIntoView({ block: 'center' }));
  const drag = async (from, to, held) => { await page.mouse.move(from.x, from.y); await page.mouse.down(); await page.mouse.move((from.x + to.x) / 2, (from.y + to.y) / 2, { steps: 4 }); await page.mouse.move(to.x, to.y, { steps: 4 }); if (held) await held(); await page.mouse.up(); };
  const before = await now(), was = await mid(shape('x')), a = await mid(shape('a')), b = await mid(shape('b'));
  await page.mouse.click(was.x, was.y - 8);
  step('누르기만 하면 골라질 뿐, 움직이지 않는다', JSON.stringify(await now()) === JSON.stringify(before) && !!(await page.$(`${step_('x')}.selected`)));
  let held = '';
  await drag(was, b, async () => { held = `${!!(await page.$('.chart-place'))} ${!!(await page.$(`${step_('x')}.lifted`))} ${clear(judged(await seen(page, await now())))}`; await page.screenshot({ path: 'out/blocks-held.png' }); });
  const moved = await now(), cell = (f, id) => f.blocks.find((x) => x.id === id).at.join();
  step('블록을 끌면 놓일 자리가 먼저 보인다', held.startsWith('true true'), held);
  step('다른 블록 위에 놓으면 둘이 자리를 바꾸고, 모든 블록의 자리가 남는다', cell(moved, 'x') === '0,1' && cell(moved, 'b') === '1,0' && moved.blocks.every((x) => x.at?.length === 2) && clear(await look()), `${moved.blocks.map((x) => `${x.id} ${x.at}`).join(' · ')} ${JSON.stringify(await look())}`);
  await page.evaluate(() => window.flow.back());
  step('되돌리면 있던 그림으로', JSON.stringify(await now()) === JSON.stringify(before) && Math.abs((await mid(shape('x'))).x - was.x) < 1);
  const [y0, c0] = [await mid(shape('y')), await mid(shape('a'))];
  await drag(y0, { x: c0.x, y: (c0.y + b.y) / 2 });
  const between = await now();
  step('두 줄 사이에 놓으면 새 줄이 생긴다', cell(between, 'y') === '0,1' && cell(between, 'a') === '0,0' && cell(between, 'b') === '0,2' && clear(await look()), between.blocks.map((x) => `${x.id} ${x.at}`).join(' · '));
  await page.focus(step_('y'));
  await page.keyboard.press('Alt+ArrowRight');
  step('키로도 옮긴다: Alt+방향키', cell(await now(), 'y') === '1,1' && (await page.evaluate(() => document.activeElement.dataset.step)) === 'y', cell(await now(), 'y'));
  await page.click('.chart-add[data-act="y.then"]'); await page.click('.menu .menu-item:has-text("함에 넣기")');
  const grown = await now();
  step('손으로 놓은 순서도에 넣은 블록은 이은 블록 아래에 선다', grown.blocks.length === 6 && cell(grown, grown.blocks[5].id) === '1,2' && clear(await look()), grown.blocks.map((x) => `${x.id} ${x.at}`).join(' · '));
  await page.evaluate(() => window.flow.arrange());
  step('자동 정렬로 돌아간다', (await now()).blocks.every((x) => !('at' in x)) && clear(await look()));

  // ── joined by hand ──
  await show(before);
  await drag(await mid(`${step_('y')} [data-port=then]`), await mid(shape('c')), async () => { held = `${!!(await page.$(`${step_('c')}.aim`))}`; });
  step('점을 끌어 잇는다: 이을 블록이 밝아진다', (await now()).blocks[4].then === 'c' && held === 'true', held);
  await drag(await mid(`${step_('c')} [data-port=yes]`), await mid(shape('a')), async () => { held = `${!!(await page.$(`${step_('a')}.no-aim`))}`; });
  step('되돌아가는 블록은 흐려지고 이어지지 않는다', (await now()).blocks[2].yes === '' && held === 'true', held);
  await drag(await mid('.flow-end[data-end="x.then"]').then((p) => ({ x: p.x, y: p.y - 4 })), await mid(shape('y')));
  step('화살표의 끝을 끌어 다른 블록으로 옮긴다', (await now()).blocks[3].then === 'y' && clear(await look()), JSON.stringify((await now()).blocks[3]));
  const ground = await page.$eval('.flow-canvas', (e) => { const b = e.getBoundingClientRect(); return { x: b.right - 12, y: b.bottom - 12 }; });
  await drag(await mid(`${step_('c')} [data-port=no]`), ground);
  await page.click('.menu .menu-item:has-text("함에 넣기")');
  step('점을 빈 곳에 놓으면 거기 넣을 블록을 묻는다', (await now()).blocks.length === 6 && (await now()).blocks[2].no === (await now()).blocks[5].id && clear(await look()));
}, {});
