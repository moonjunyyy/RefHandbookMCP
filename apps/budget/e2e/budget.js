// The books (docs/budget.md) on their own service, over notes in a folder made up for it (budget-host.py): what was planned and what was
// spent as two bars, a line written, a statement pasted, a row changed and taken off — and each time the note itself, for that is all there
// is. What a person does in Obsidian meanwhile is done to the file.
const { run } = require('../../../web/e2e/kit');
const { start, write, note } = require('./site');

run('budget', async ({ page, mock, step, sleep, open, texts, menuItems, pick, shot, provoke, box }) => {
  const { month, last, next } = await start();
  const card = { id: 'budget', title: '가계부', description: '', about: '', tags: [], code: '', icon: '💰', href: '/budget', optional: true, links: [{ label: '가계부', href: '/budget' }],
    widgets: [{ id: 'month', title: '이달의 가계부', description: '', href: '/apps/budget/widgets.js', size: '1x2' }] };
  mock.addCard(card);
  const at = `가계부/${month}.md`, M = Number(month.slice(5)), seen = (sel) => page.waitForSelector(sel);
  const said = async (name) => page.$eval(`.span-row:has(.budget-name:text-is("${name}")) .span-said`, (e) => e.textContent);
  const quiet = async () => { await page.waitForLoadState('networkidle'); await sleep(250); };
  const kinds = (id) => page.$$eval(`.span-row[data-span="${id}"] .span-track > .span`, (els) => els.map((e) => [e.dataset.as, Number(e.style.getPropertyValue('--from')), Number(e.style.getPropertyValue('--to'))]));

  // ── what the notes say ──
  await open('/budget', '.budget-items li');
  step('노트의 표만으로 이 달이 분류마다 선다: 계획에 적힌 차례, 그다음 계획에 없는 것', (await texts('[data-side=out] .budget-name')).join() === '식비,교통,집,책,선물', (await texts('[data-side=out] .budget-name')).join());
  const over = await kinds('out:책');
  step('넘긴 만큼만 다른 막대이고, 계획의 끝에서 이어진다', over.map((b) => b[0]).join() === 'plan,real,over' && over[0][2] === over[1][2] && over[1][2] === over[2][1] && over[2][2] > over[0][2], JSON.stringify(over));
  step('줄 끝에 둘의 차이가 말로 적힌다', (await said('책')) === '9,500 넘음' && (await said('집')) === '다 씀' && (await said('식비')) === '327,800 남음' && (await said('선물')) === '32,000');
  step('모두의 합은 따로 서고, 들어온 것은 쓴 것과 섞이지 않는다', (await texts('.budget-of')).join() === '763,700 / 1,080,000' && (await said('월급')) === '1,500,000', (await texts('.budget-of')).join());
  await page.hover('.span-row[data-span="out:책"] .span-track'); await seen('.span-card:not([hidden])');
  const facts = await texts('.span-card:not([hidden]) dd');
  step('올리면 계획 · 쓴 돈 · 넘긴 돈과 최근에 쓴 것이 뜬다', facts.slice(0, 3).join() === '50,000,59,500,9,500' && facts.slice(3).join().includes('펜과 공책 21,500'), facts.join());
  await page.mouse.move(2, 2);
  await shot('month');

  // ── a category, and what it came to ──
  await page.click('.budget-name:text-is("책")'); await quiet();
  step('분류를 누르면 그 분류의 내역만 남는다', (await texts('.budget-items .budget-what')).join() === '펜과 공책,조합론 책' && (await texts('.budget-rows h2'))[0].startsWith('책'), (await texts('.budget-items .budget-what')).join());
  await page.click('.budget-rows .head-tools button:has-text("계획 편집")'); await seen('dialog[open]');
  await page.fill('dialog[open] [inputmode=decimal]', '6만원'); await page.click('dialog[open] button[type=submit]'); await quiet();
  step('계획을 고치면 노트의 그 칸이 고쳐진다, 표가 쓰던 꼴로', (await note(at)).includes('| 책 | 60,000 |') && (await said('책')) === '500 남음', (await note(at)).split('\n').filter((l) => l.includes('책')).join(' / '));
  await page.mouse.move(2, 2); await sleep(200);
  await page.keyboard.press('Escape'); await quiet();
  step('Esc 로 모두를 다시 본다', (await page.$$('.budget-items li')).length === 8);

  // ── a line ──
  const field = '.budget-field textarea';
  await page.fill(field, `${M}/2 김밥 4,500 식비`); await seen('.budget-lines li');
  const got = await page.$$eval('.budget-lines li :is(input, select)', (els) => els.map((e) => e.value));
  step('적는 동안 어떻게 읽었는지 칸으로 선다', got.join('|') === `${month}-02|식비|김밥|4,500|out`, got.join('|'));
  await page.keyboard.press('Enter'); await seen('.toast'); await quiet();
  const text = await note(at);
  step('Enter 로 적히고, 노트의 표에 그 표의 꼴로 들어간다', text.includes(`| ${M}/2 | 식비 | 김밥 | 4,500 |\n\n## 수입`) && (await said('식비')) === '323,300 남음', text.split('\n').filter((l) => l.includes('김밥')).join());
  step('적은 뒤에는 칸이 비고 다음 것을 적을 수 있다', (await page.inputValue(field)) === '' && await page.evaluate(() => document.activeElement.tagName === 'TEXTAREA'));
  await page.click('.toast button'); await quiet(); await quiet();
  step('되돌리기는 노트를 적기 전으로 돌려놓는다', !(await note(at)).includes('김밥') && (await said('식비')) === '327,800 남음');
  await page.fill(field, '점심 특선 11000'); await seen('.budget-hint');
  step('분류를 적지 않으면 전에 적은 대로 채우고 그렇다고 말한다', (await page.inputValue('.budget-lines [list]')) === '식비' && (await texts('.budget-hint'))[0] === '분류는 전에 적은 대로입니다', (await texts('.budget-hint')).join());
  await page.fill(field, '커피'); await seen('.budget-hint .bad');
  step('금액이 없으면 없다고 말하고 적지 않는다', (await texts('.budget-hint'))[0].startsWith('금액을 찾지 못했습니다'));
  await page.keyboard.press('Enter'); await quiet();
  step('그때 Enter 는 빈 금액 칸으로 간다', await page.evaluate(() => document.activeElement.getAttribute('aria-label')) === '금액' && !(await note(at)).includes('커피'));
  await page.fill(field, ''); await quiet();

  // ── a statement ──
  const paste = (s) => page.evaluate((x) => { const f = document.querySelector('.budget-field textarea'); f.focus(); f.value = x; f.dispatchEvent(new Event('input', { bubbles: true })); }, s);
  await paste(`이용일자\t승인번호\t가맹점명\t이용금액\n${month}-01\t3001\t점심\t9,000\n${month}-01\t3002\t택시 새벽\t14,300\n${month}-01\t3003\t택시 새벽\t8,000\n${month}-01\t3004\t문구점\t2,100`);
  await seen('.budget-put');
  step('붙여 넣은 내역은 어느 칸을 무엇으로 읽었는지 말한다', (await texts('.budget-read > p'))[0] === '날짜 ← 이용일자 · 내용 ← 가맹점명 · 금액 ← 이용금액', (await texts('.budget-read > p')).join());
  step('이미 적힌 것은 고르지 않은 채로 선다', (await page.$$eval('.budget-lines [type=checkbox]', (els) => els.map((e) => e.checked).join())) === 'false,true,true,true' && (await texts('.budget-lines .there .budget-hint')).join() === '이미 적혀 있습니다' && (await texts('.budget-put'))[0] === '3건 적기');
  await page.fill('.budget-lines li:nth-child(2) [aria-label="분류"]', '교통'); await page.keyboard.press('Tab');
  step('분류를 하나 적으면 같은 곳의 것도 같은 분류가 된다', (await page.inputValue('.budget-lines li:nth-child(3) [aria-label="분류"]')) === '교통' && (await page.inputValue('.budget-lines li:nth-child(4) [aria-label="분류"]')) === '');
  await shot('paste');
  await page.click('.budget-put'); await seen('.toast'); await quiet();
  const after = await note(at);
  step('고른 것만 한 번에 적힌다', (after.match(/택시 새벽/g) || []).length === 2 && after.includes('| 문구점 | 2,100 |') && (after.match(/\| 점심 \|/g) || []).length === 1 && (await said('교통')) === '7,700 남음', await said('교통'));

  // ── a row ──
  await page.click('.budget-item:has(.budget-what:text-is("문구점"))'); await seen('.budget-edit');
  await page.fill('.budget-edit [aria-label="분류"]', '책'); await page.fill('.budget-edit [aria-label="금액"]', '2,500'); await page.keyboard.press('Enter'); await quiet();
  step('줄을 눌러 그 자리에서 고치면 노트의 그 줄만 바뀐다', (await note(at)) === after.replace(/\| {2}\| 문구점 \| 2,100 \|/, '| 책 | 문구점 | 2,500 |'), (await note(at)).split('\n').filter((l) => l.includes('문구점')).join());
  await page.click('.budget-items li:has(.budget-what:text-is("문구점")) .more'); await seen('.menu[role=menu]');
  step('줄의 메뉴에 고치기 · 지우기 · 노트에서 보기가 있다', (await menuItems()).join() === '편집,지우기,노트에서 보기', (await menuItems()).join());
  await pick('지우기'); await quiet();
  step('지우면 노트에서도 없어진다', !(await note(at)).includes('문구점') && !(await texts('.budget-what')).includes('문구점'));

  // ── in Obsidian meanwhile ──
  await write(at, (await note(at)).replace('| 책 | 60,000 |', '| 책 | 100,000 |').replace('## 수입', '한 줄 메모\n\n## 수입'));
  await page.fill(field, `${M}/1 우표 700 책`); await seen('.budget-lines li'); await page.keyboard.press('Enter'); await seen('.toast'); await quiet();
  step('그 사이 노트를 손으로 고쳤어도 둘 다 남는다', (await note(at)).includes('우표') && (await note(at)).includes('한 줄 메모') && (await said('책')) === '39,800 남음', await said('책'));
  provoke(412);
  await write(at, (await note(at)).replace('| 우표 | 700 |', '| 우표 | 900 |'));
  await page.click('.budget-item:has(.budget-what:text-is("우표"))'); await seen('.budget-edit');
  await page.fill('.budget-edit [aria-label="금액"]', '1'); await page.keyboard.press('Enter'); await seen('.toast.error'); await quiet();
  step('고치려던 줄이 그 사이 바뀌었으면 덮어쓰지 않고 다시 읽는다', (await note(at)).includes('| 우표 | 900 |') && (await texts('.budget-item:has(.budget-what:text-is("우표")) .budget-sum')).join() === '900');
  provoke(0);

  // ── what could not be told ──
  await write(at, `${await note(at)}\n## 카드\n\n| 날짜 | 어디 | 결제 A | 결제 B |\n|---|---|---|---|\n| ${M}/1 | 약국 | 3,000 | 2,000 |\n| ${M}/1 | 빵집 | 약 만원 | 천원 |\n| ${M}/1 | 꽃집 | 5,000 | 4,000 |\n\n## 쓴 것\n\n| 날짜 | 내용 | 금액 |\n|---|---|---|\n| ${M}/1 | 우산 | 만원쯤 |\n| | **합계** | 5,000 |\n`);
  await open('/budget', '.budget-items li');
  if (await page.$('.budget-told details:not([open])')) await page.click('.budget-told summary');
  await seen('.budget-asks li');
  const asks = await texts('.budget-told .budget-asks li');
  step('읽지 못한 줄은 왜인지와 함께 위에 선다', asks.some((x) => x.includes('우산') && x.includes('금액을 읽지 못했습니다')), asks.join(' // '));
  await shot('asks');
  await page.click('.budget-asks button:text-is("결제 A")'); await seen('.toast'); await quiet();
  step('고르면 노트의 머리글에 적히고, 다시 묻지 않는다', (await note(at)).includes('| 금액 (결제 A) | 결제 B |') && !(await page.$('.budget-asks button:text-is("결제 A")')) && (await texts('.budget-what')).includes('약국'), (await note(at)).split('\n').filter((l) => l.includes('결제')).join());

  await write('가계부/2025-03.md', '# 3월\n\n| 분류 | 금액 |\n|---|---|\n| 식비 | 300,000 |\n');
  await open('/budget?at=2025-03', '.budget-asks li');
  step('계획인지 쓴 것인지 모를 표는 세지 않고 묻는다', (await texts('.budget-asks button')).join() === '계획입니다,쓴 것입니다' && !(await page.$('[data-side=out]')), (await texts('.budget-asks li')).join());
  await page.click('.budget-asks button:text-is("계획입니다")'); await seen('[data-side=out]');
  step('답은 노트에 제목으로 적히고, 그대로 읽힌다', (await note('가계부/2025-03.md')) === '# 3월\n\n## 계획\n\n| 분류 | 금액 |\n|---|---|\n| 식비 | 300,000 |\n' && (await said('식비')) === '300,000 남음', await note('가계부/2025-03.md'));

  // ── other times ──
  await open('/budget', '.budget-items li');
  await page.click('.page-head .head-steps button >> nth=0'); await quiet();
  step('앞의 달로 간다, 주소도', (await texts('.page-head h1'))[0].includes(`${Number(last.slice(5))}월`) && new URL(page.url()).searchParams.get('at') === last && (await said('식비')) === '41,000 넘음', page.url());
  await page.click('.page-head .segs button:text-is("해")'); await quiet();
  step('한 해로 보면 달마다의 계획을 더한 것에 견준다, 그 합은 여기서 고치지 않는다', new URL(page.url()).searchParams.get('span') === 'year' && !(await page.$('.budget-head button:has-text("계획")')), (await texts('.budget-of')).join());
  await page.click('.budget-months .budget-name >> nth=-1'); await quiet();
  step('달마다의 막대에서 그 달로 간다', (await texts('.page-head h1'))[0].includes(`${M}월`) && !new URL(page.url()).searchParams.get('span'));
  await page.keyboard.press('ArrowRight'); await quiet();
  await seen('.empty');
  step('노트가 없는 달은 비어 있고, 지난달 계획을 이어받아 시작할 수 있다', (await note(`가계부/${next}.md`)) === null && (await texts('.budget-bars button')).join() === '지난달 계획을 이어받아 시작');
  await page.click('.budget-bars button'); await seen('.toast'); await quiet();
  const begun = await note(`가계부/${next}.md`);
  step('이어받은 노트는 계획은 그대로이고 쓴 것은 비었다', begun.includes('| 식비 | 400,000 |') && begun.includes('| 책 | 100,000 |') && !begun.includes('월세') && begun.startsWith(`# ${next.slice(0, 4)}년 ${Number(next.slice(5))}월 가계부`), begun.slice(0, 120));
  await page.click('.toast button'); await quiet(); await quiet();
  step('그것도 되돌린다', (await note(`가계부/${next}.md`)) === null);

  // ── how the tables were read; the main page ──
  await open('/budget', '.budget-items li');
  await page.click('.budget-foot summary'); await sleep(200);
  step('어느 표를 어떻게 읽었는지 볼 수 있다', (await texts('.budget-foot .budget-asks li')).some((x) => x.includes('쓴 것') && x.includes('금액 ← 금액 (결제 A)')), (await texts('.budget-foot .budget-asks li')).join(' // ').slice(0, 300));
  await page.setViewportSize({ width: 390, height: 844 }); await sleep(250);
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), one = await box('.budget-field');
  step('폰의 폭에서 넘치지 않는다', wide <= 0 && one.right <= 390, `${wide}`);
  await page.fill(field, '점심 12,000 식비'); await seen('.budget-lines li'); await shot('phone');
  await page.setViewportSize({ width: 1280, height: 860 });
  mock.put('site', 'prefs', { apps: ['budget'], home: [{ app: 'budget', widget: 'month' }] });
  await open('/', '.budget-widget .span-row');
  const cell = await texts('.budget-widget .span-name');
  step('홈의 칸에는 이 달의 모두와 많이 쓴 분류가 선다', cell[0] === '가계부' && cell[1] === '집', cell.join());
  const cut = await page.$eval('.budget-widget', (e) => { const w = e.closest('.cell, .widget') ?? e.parentElement, rows = [...e.querySelectorAll('.span-row')].pop().getBoundingClientRect(); return rows.bottom - w.getBoundingClientRect().bottom; });
  step('칸 밖으로 잘리는 줄이 없다', cut <= 0, `${cut}`);
  await shot('widget');
}, { apps: ['budget'] });
