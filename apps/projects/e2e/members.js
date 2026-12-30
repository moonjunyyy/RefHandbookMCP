// The members of a project, many at once: put in, let in, given a permission group.
const { run } = require('../../../web/e2e/kit');

run('members', async ({ page, step, open, texts, sleep, mock, provoke }) => {
  const of = mock.of('projects'), lab = () => of.lab();
  lab().requests = ['carol', 'dave', 'erin'].map((uid, i) => ({ id: `q${i}`, uid, note: i ? '' : '세미나 준비', created: 1765000000 }));
  await open('/projects/lab', '.members');
  const settled = async (what) => { for (let i = 0; i < 60 && !what(); i++) await sleep(50); await sleep(150); };

  await page.fill('main input[name=uid]', 'gil, hong  frank');
  await page.click('main form:has(input[name=uid]) button');
  await settled(() => lab().members.length === 5);
  step('구성원 여럿을 한 번에 넣는다', lab().members.join() === 'tester,bob,gil,hong,frank' && (await page.$$('.members li')).length === 5, lab().members.join());
  provoke(404);
  await page.fill('main input[name=uid]', 'nobody ivan');
  await page.click('main form:has(input[name=uid]) button');
  await page.waitForSelector('.toast.error');
  step('하나가 안 되어도 나머지는 들어가고, 무엇이 왜 안 되었는지 보인다', lab().members.includes('ivan') && /nobody: 그런 사용자가 없습니다/.test((await texts('.toast'))[0]), `${lab().members} ${await texts('.toast')}`);
  provoke(0);

  await page.click('button:has-text("여럿 승인하기")');
  await page.waitForSelector('dialog .many-one');
  step('가입 신청은 모두 골라진 채 뜬다', (await page.$$('dialog .many-one input:checked')).length === 3 && /세미나 준비/.test((await texts('dialog .many-one'))[0]));
  await page.click('dialog .many-one[data-id=q1] input');
  await page.click('dialog button[type=submit]');
  await settled(() => lab().requests.length === 1);
  step('고른 것만 승인한다', lab().requests.map((r) => r.uid).join() === 'dave' && lab().members.includes('carol') && lab().members.includes('erin') && !lab().members.includes('dave'), lab().members.join());

  await page.click('table.rights th[data-perm=admin] button.more');
  await page.click('.menu [role=menuitem]:has-text("구성원 고르기…")');
  await page.waitForSelector('dialog .many-one');
  await page.check('dialog .many-head > input[type=checkbox]');
  step('소유자는 고르지 않는다: 이미 모두 가졌다', await page.isDisabled('dialog .many-one[data-id=tester] input') && !(await page.isChecked('dialog .many-one[data-id=tester] input')));
  await page.click('dialog button[type=submit]');
  await settled(() => Object.keys(lab().grants).length === 7);
  step('권한 그룹 하나를 여러 사람에게', Object.keys(lab().grants).length === 7 && !lab().grants.tester && lab().grants.bob.join() === 'admin', JSON.stringify(lab().grants));
}, { width: 1100, height: 820, apps: ['projects'] });
