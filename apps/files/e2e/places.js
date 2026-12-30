// The files app (docs/files.md) in Chromium, before the mock site: the places, and a folder of one, whose deleted go to its .trash.
const { run } = require('../../../web/e2e/kit');

run('places', async ({ page, step, open, texts, menuOf, menuItems, pick, shot, mock, on }) => {
  const rowsOf = () => page.$$eval('main table.files tbody tr[data-name]', (rs) => rs.map((r) => r.dataset.name + (r.dataset.dir === undefined ? '' : '/')));  // a folder with its slash
  const tools = () => texts('main .folder-tools > *');
  const notesMock = mock.of('vault');
  // (m2) the files app (/files): the person's storage and their projects' as places, like the shares SMB lists on connecting; a
  // place opens on the same folder page as /work (lib/folder.ts), and deleting there goes to the place's .trash (portal-projects
  // U43 U45 U49: the storage explorer)
  await open('/files', 'main ul.places');
  step('파일 앱의 첫 화면은 저장소 목록이다: 내 저장소 · 내 프로젝트, 열 수 없는 곳은 이유와 함께', JSON.stringify(await texts('main ul.places .item-head > :first-child')) === '["내 저장소","프로젝트 chain","프로젝트 lab"]'
    && (await page.$$('main ul.places .item-head a')).length === 2 && (await texts('main ul.places .reason')).join() === '저장소가 아직 없습니다.', JSON.stringify(await texts('main ul.places li')));
  await page.click('main ul.places .item-head a:text-is("내 저장소")');
  await page.waitForSelector('main table.files tbody tr');
  step('저장소를 열면 /work 와 같은 폴더 페이지다: 항목(숨긴 이름 없이) · 머리', page.url().endsWith('/files/aaaa000011112222') && JSON.stringify(await rowsOf()) === '["Papers/","photo.png"]'
    && (await tools()).join() === '새 폴더…,올리기…,보기,⋯', JSON.stringify(await rowsOf()));
  await menuOf('main table tbody tr:has-text("photo.png")');
  step('저장소의 파일 메뉴: 열기 · 내려받기 · 옮기기 · 브라우저에서 열기 · 정보 · 지우기', JSON.stringify(await menuItems()) === '["열기","내려받기","옮기기…","이름 바꾸기·옮기기…","브라우저에서 열기","정보","지우기…"]', JSON.stringify(await menuItems()));
  await pick('지우기…');
  step('저장소에서 지우기는 .trash 로 옮긴다고 묻는다', (await texts('dialog[open] p')).join().includes('.trash'), JSON.stringify(await texts('dialog[open] p')));
  await page.click('dialog[open] button.danger');
  await page.waitForFunction(() => ![...document.querySelectorAll('main table tbody tr')].some((r) => r.textContent.includes('photo.png')));
  step('지운 것은 저장소의 .trash 로 가고 목록에서 빠진다', notesMock.stores().get('aaaa000011112222').has('.trash/photo.png') && JSON.stringify(await rowsOf()) === '["Papers/"]', JSON.stringify([...notesMock.stores().get('aaaa000011112222').keys()]));
  await page.click('main .folder-tools button:text-is("새 폴더…")');
  await page.fill('dialog[open] input', 'Shared');
  await page.keyboard.press('Enter');
  await page.waitForSelector('main table tbody tr[data-name="Shared"]');
  step('저장소에 새 폴더가 만들어진다', notesMock.stores().get('aaaa000011112222').get('Shared') === null);
  await page.click('main .page-head nav.tabs a:has-text("프로젝트 chain")');
  await page.waitForSelector('main table tbody tr:has-text("plan.txt")');
  step('위의 칩으로 다른 저장소(프로젝트)로 간다', page.url().endsWith('/files/bbbb000011112222') && JSON.stringify(await rowsOf()) === '["plan.txt"]', page.url());
  await shot('files-storage');
}, { width: 1100, height: 820, apps: ['files'] });
