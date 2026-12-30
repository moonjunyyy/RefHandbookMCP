// A user's groups, as whoever looks after the accounts sets them: all of them in one list, kept with one press.
const { run } = require('../../../web/e2e/kit');

run('groups', async ({ page, step, open, texts }) => {
  await open('/account/admin/users/bob', '.groups');
  const calls = [];
  page.on('request', (r) => { if (/\/groups\//.test(r.url())) calls.push(`${r.method()} ${r.url().split('/groups/')[1]}`); });
  const had = await texts('.groups li');
  await page.click('button:has-text("그룹 고르기…")');
  await page.waitForSelector('dialog .many-one');
  const picked = () => page.$$eval('dialog .many-one', (els) => els.filter((e) => e.querySelector('input').checked).map((e) => e.dataset.id).join());
  step('가진 그룹이 골라져 있고, 제 그룹은 바꾸지 않는다', await picked() === 'bob,lab,user' && await page.isDisabled('dialog .many-one[data-id=bob] input'), await picked());
  for (const g of ['admin', 'atlas', 'press', 'lab']) await page.click(`dialog .many-one[data-id=${g}] input`);
  await page.fill('dialog input[type=search]', 'pre');
  await page.keyboard.press('Enter');
  step('찾기에서 Enter 는 저장하지 않는다', !!(await page.$('dialog .many-one')) && (await texts('dialog .many-name')).join() === 'press' && !calls.length);
  await page.click('dialog button[type=submit]');
  await page.waitForFunction(() => /press/.test(document.querySelector('.groups').textContent));
  step('한 번에 셋을 넣고 하나를 뺀다', calls.sort().join() === 'DELETE lab,PUT admin,PUT atlas,PUT press' && (await texts('.groups li')).length === had.length + 2, `${calls} ${await texts('.groups li')}`);
}, { apps: ['account'] });
