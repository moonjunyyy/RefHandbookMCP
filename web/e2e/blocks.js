// Flows of blocks for things that are no photos (docs/blockflow.md): the editor (web/shared/1/blocks.ts) put on a page with nothing
// but the tables of a made-up place — letters put into boxes, tests/portal/test_blockflow.py — and the engine that answers for
// it. What an app has to bring is what stands in `mounted` below.
const { execFileSync } = require('child_process');
const path = require('path');
const { run } = require('./kit');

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
}, {});
