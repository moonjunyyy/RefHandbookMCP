// A project's page (docs/projects.md): who may do what — the base, 관리자, a group made from the catalogue and given to a member.
const { run } = require('../../../web/e2e/kit');

run('permissions', async ({ page, step, open, texts, shot, sleep, mock }) => {
  const projectsMock = mock.of('projects');
  // the project's page: who may do what — the base, 관리자, a group made from the catalogue and given to a member
  await open('/projects/lab', '.perm table.rights');
  const held = (perm) => page.$$eval(`table.rights input[data-perm="${perm}"]`, (bs) => bs.filter((b) => b.checked).map((b) => b.name));
  const [baseHeld, adminHeld, anyone] = [await held('base'), await held('admin'), await texts('table.rights tr:has(td.anyone) td:first-child')];
  step('프로젝트 화면의 권한은 표 하나다: 앱의 기능은 "누구나", 모든 구성원의 것(처음엔 없음)과 관리자 그룹은 열마다 칸',
    !baseHeld.length && adminHeld.length === 6 && anyone.length === 6 && anyone[0].startsWith('일정') && await page.$eval('.perm .actions button', (b) => b.disabled),
    JSON.stringify([baseHeld, adminHeld, anyone]));
  await page.fill('main form.row input[name=title]', '일정관리자');
  await page.click('main form.row:has(input[name=title]) button');
  await page.waitForFunction(() => document.querySelectorAll('table.rights thead th').length === 4);  // the features, the base, 관리자, the new one
  const rid = projectsMock.lab().groups.find((g) => g.title === '일정관리자').id;
  // drawn over, the boxes between take what the first one took (docs/frame.md §1.7 R34); nothing is kept until 저장
  const spots = await page.$$eval('table.rights tbody tr:not(.of) td:has(input[data-perm=base])', (els) => els.slice(0, 3).map((e) => { const r = e.getBoundingClientRect(); return [r.x + r.width * .25, r.y + r.height / 2]; }));
  const some = async () => page.$$eval('table.rights tbody tr:not(.of) input[data-perm=base]', (els) => els.slice(0, 3).map((e) => (e.checked ? 1 : 0)).join(''));
  const as0 = await some(), over = async () => { await page.mouse.move(...spots[0]); await page.mouse.down(); await page.mouse.move(spots[0][0] + 7, spots[0][1] + 3); await page.mouse.move(...spots[2], { steps: 6 }); await page.mouse.up(); await sleep(60); };
  await over(); const as1 = await some(); await over(); const as2 = await some();
  step('권한의 네모도 끌어서: 칸 안 어디서든, 처음 것이 된 대로', as1 === (as0[0] === '1' ? '000' : '111') && as2 === (as1 === '111' ? '000' : '111'), `${as0} → ${as1} → ${as2}`);
  await page.reload(); await page.waitForSelector('table.rights input');
  await page.check(`table.rights input[data-perm="${rid}"][name="event.assign"]`);
  await page.check('table.rights tr.of input[data-perm=base]');  // 프로젝트's head box: all three of its features
  await page.click('.perm .actions button');
  for (let i = 0; i < 40 && !projectsMock.lab().groups.find((g) => g.id === rid).keys.length; i++) await sleep(50);  // the columns go one after the other
  await page.waitForFunction((r) => !!document.querySelector(`table.rights input[data-perm="${r}"][name="event.assign"]:checked`) && document.querySelector('.perm .actions button').disabled, rid);
  step('바뀐 열을 저장 한 번이 모두 저장한다: 새 그룹의 한 칸과, 앱의 머리 칸이 고른 모든 구성원의 셋',
    JSON.stringify(projectsMock.lab().groups.find((g) => g.id === rid).keys) === '["event.assign"]' && JSON.stringify(projectsMock.lab().base) === '["members","settings","grant"]', JSON.stringify(projectsMock.lab()));
  await page.click(`table.rights th[data-perm="${rid}"] button.more`);
  await page.click('.menu [role=menuitem]:has-text("이름 바꾸기…")');
  await page.fill('dialog input[name=title]', '담당 정하는 이');
  await page.click('dialog button[type=submit]');
  await page.waitForFunction((r) => (document.querySelector(`table.rights th[data-perm="${r}"]`)?.textContent || '').startsWith('담당 정하는 이'), rid);
  step('그룹의 이름은 머리의 ⋯ 에서 바꾸고, 가진 것은 그대로다', JSON.stringify(projectsMock.lab().groups.find((g) => g.id === rid).keys) === '["event.assign"]', JSON.stringify(projectsMock.lab()));
  await page.selectOption('li[data-member=bob] select', rid);
  await page.waitForSelector(`li[data-member=bob] .tag[data-role=${rid}]`);
  step('구성원 줄에서 권한 그룹을 주면 그 구성원 옆에 붙는다', JSON.stringify(projectsMock.lab().grants) === JSON.stringify({ bob: [rid] }), JSON.stringify(projectsMock.lab().grants));
  await shot('e-project-permissions');
}, { width: 1100, height: 820, apps: ['projects'] });
