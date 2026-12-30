// The first time (docs/budget.md): a vault with no book in it, where one is begun; and no vault at all.
const { run } = require('../../../web/e2e/kit');
const { start, note } = require('./site');

run('budget-begin', async ({ page, mock, step, sleep, open, texts, shot }) => {
  const { month } = await start({ BUDGET_NEW: '1' });
  mock.addCard({ id: 'budget', title: '가계부', description: '', about: '', tags: [], code: '', icon: '💰', href: '/budget', optional: true, links: [{ label: '가계부', href: '/budget' }], widgets: [] });
  await open('/budget', '.card.section form input');
  step('가계부가 없으면 어느 폴더에 둘지만 묻는다', (await page.$$('.card.section form label')).length === 1 && (await page.inputValue('.card.section form input')) === '가계부' && (await texts('.card.section form button')).join() === '시작');
  await shot('first');
  await page.click('.card.section form button'); await page.waitForSelector('.budget-entry'); await sleep(300);
  step('시작하면 이 달의 노트가 표 둘로 생긴다', (await note(`가계부/${month}.md`)).includes('| 분류 | 금액 |') && (await note(`가계부/${month}.md`)).includes('| 날짜 | 분류 | 내용 | 금액 |'));
  await page.fill('.budget-field textarea', '점심 9,000 식비'); await page.keyboard.press('Enter'); await page.waitForSelector('.budget-items li'); await sleep(200);
  step('빨리 쳐도 적힌다', (await note(`가계부/${month}.md`)).includes('| 식비 | 점심 | 9,000 |') && (await texts('[data-side=out] .span-said')).join() === '9,000,9,000', (await texts('.span-said')).join());
  await page.click('.budget-rows .head-tools button:has-text("계획 추가")'); await page.waitForSelector('dialog[open]');
  await page.fill('dialog[open] input >> nth=0', '식비'); await page.fill('dialog[open] input >> nth=1', '30만'); await page.click('dialog[open] button[type=submit]'); await sleep(500);
  step('분류에 계획을 적으면 막대가 둘이 된다', (await note(`가계부/${month}.md`)).includes('| 식비 | 300,000 |') && (await page.$$('.span-row[data-span="out:식비"] .span-track > .span')).length === 2);
  await page.route('**/budget/api/v1/books*', (r) => r.fulfill({ contentType: 'application/json', body: JSON.stringify({ books: [], vaults: [], folder: '가계부' }) }));
  await page.reload(); await page.waitForSelector('.card.section');
  step('볼트가 없으면 노트로 가는 길을 준다', (await texts('.card.section')).join().includes('먼저 볼트를 추가하세요'));
}, { apps: ['budget', 'vault'] });
