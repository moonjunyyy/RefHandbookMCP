// The sandbox's files (/agents/files) in Chromium, before the mock site: a folder's page (web/shared/1/folder.ts) over the
// workspace — each entry's menu, picking many, a folder made, files sent in pieces, a name taken.
const { run } = require('../../../web/e2e/kit');

run('files', async ({ page, step, open, texts, box, menuOf, menuItems, pick, shot, sleep, provoke, mock, on }) => {
  const dragRow = async (from, to) => {  // a row's start to another's, as a hand does it: down, a little, across, up
    const at = async (sel) => { const b = await (await page.$(sel)).boundingBox(); return [b.x + Math.min(b.width / 2, 30), b.y + b.height / 2]; };
    const [sx, sy] = await at(from), [tx, ty] = await at(to);
    await page.mouse.move(sx, sy); await page.mouse.down(); await page.mouse.move(sx + 9, sy + 9, { steps: 3 }); await page.mouse.move(tx, ty, { steps: 6 });
    const seen = [(await texts('.drag-ghost'))[0], await page.evaluate(() => document.querySelector('.drop')?.tagName ?? '')];
    await page.mouse.up();
    return seen;
  };
  const handbookMock = mock.of('refhandbook');
  // (m) the agents' files: the workspace is the user's only way to the sandbox's files — each entry's menu downloads, renames or
  // moves, deletes; a folder is made; a folder downloads as a zip (site-agent-files U1). Only the workspace is set afresh: the
  // account's settings stay as the steps before left them (the steps after read them)
  handbookMock.resetWork();
  await open('/agents/files', 'main table');
  const rowsOf = () => page.$$eval('main table.files tbody tr[data-name]', (rs) => rs.map((r) => r.dataset.name + (r.dataset.dir === undefined ? '' : '/')));  // a folder with its slash
  const tools = () => texts('main .folder-tools > *');
  const rowSel = (name) => `main table.files tbody tr[data-name="${name}"]`;
  step('파일: 폴더의 항목(폴더 먼저)과 머리의 새 폴더 · 올리기 · 보기', JSON.stringify(await rowsOf()) === '["runs/","notes.txt"]'
       && (await tools()).join() === '새 폴더…,올리기…,보기,⋯', JSON.stringify([await rowsOf(), await tools()]));
  // a folder and a file are told apart by their marks and their words, and each says what it is, how large and when (portal-projects U58)
  step('폴더와 파일은 표식과 종류로 갈리고, 줄마다 종류 · 크기 · 수정한 때가 있다', !!(await page.$(`${rowSel('runs')} svg.is-dir`)) && !!(await page.$(`${rowSel('notes.txt')} svg.is-text`))
       && (await texts(`${rowSel('runs')} td.kind, ${rowSel('runs')} td.num`)).join() === '폴더,1개' && (await texts(`${rowSel('notes.txt')} td.kind, ${rowSel('notes.txt')} td.num`)).join() === 'TXT 글,18 B'
       && (await page.$$('main table.files tbody td.time time')).length === 2, JSON.stringify(await texts('main table.files tbody tr')));
  // the page's tabs are its app's pages as the site file declares them, the open one marked (site-frame U55)
  step('페이지 머리의 탭은 그 앱의 쪽들이다(사이트 파일의 링크) — 열린 쪽이 표시된다', (await texts('main .page-head nav.tabs a')).join() === '에이전트 실행,승인,샌드박스,프리셋,파일'
       && (await texts('main .page-head nav.tabs a[aria-current]')).join() === '파일', JSON.stringify(await texts('main .page-head nav.tabs a')));
  // the page is one list: no second list of the same names beside it (portal-projects U59); the path leads out of the folder
  step('폴더 옆에 목록이 또 있지 않다', !(await page.$('main .tree')));
  await page.click(`${rowSel('runs')} a.file-name`);
  await page.waitForSelector('main .crumbs a[aria-current]:text-is("runs")');
  step('폴더를 누르면 열리고, 경로와 맨 위의 상위 폴더 줄이 나가는 길이다', page.url().endsWith('/agents/files?path=runs') && (await texts('main .crumbs a')).join() === '/work,runs' && !!(await page.$('main table.files tr.up a')), page.url());
  await open('/agents/files', 'main table');
  const dragged2 = await dragRow(`${rowSel('notes.txt')} a.file-name`, rowSel('runs'));
  await page.waitForSelector(rowSel('notes.txt'), { state: 'detached' });
  step('파일 줄을 폴더 줄로 끌어 옮긴다', dragged2.join() === 'notes.txt,TR' && handbookMock.work().has('runs/notes.txt') && !handbookMock.work().has('notes.txt'), dragged2.join());
  // to a folder above: onto the path, or onto the row up (portal-projects U55)
  await open('/agents/files?path=runs', 'main table');
  const up1 = await dragRow(`${rowSel('notes.txt')} a.file-name`, 'main .crumbs a:text-is("/work")');
  await page.waitForSelector(rowSel('notes.txt'), { state: 'detached' });
  step('경로의 위 폴더로 끌어 옮긴다', up1.join() === 'notes.txt,A' && handbookMock.work().has('notes.txt') && !handbookMock.work().has('runs/notes.txt'), up1.join());
  await open('/agents/files?path=runs/r1', 'main table');
  const up2 = await dragRow(`${rowSel('report.md')} a.file-name`, 'main table.files tr.up');
  await page.waitForSelector(rowSel('report.md'), { state: 'detached' });
  step('상위 폴더 줄로 끌어 옮긴다', up2.join() === 'report.md,TR' && handbookMock.work().has('runs/report.md') && !handbookMock.work().has('runs/r1/report.md'), up2.join());
  // a folder held over with a drag opens, the drag going on: any folder is reached in one (runs → r1 → its data)
  const centre = async (sel) => { const r = await page.locator(sel).boundingBox(); return [r.x + Math.min(r.width / 2, 200), r.y + r.height / 2]; };
  await open('/agents/files', 'main table');
  await page.mouse.move(...(await page.locator(`${rowSel('notes.txt')} a.file-name span`).boundingBox().then((r) => [r.x + 8, r.y + 8])));
  await page.mouse.down();
  await page.mouse.move(...(await centre(rowSel('runs'))), { steps: 5 });
  await page.waitForSelector(rowSel('r1'));
  await page.mouse.move(...(await centre(rowSel('r1'))), { steps: 5 });
  await page.waitForSelector(rowSel('data'));
  const ghost = (await texts('.drag-ghost')).join();
  await page.mouse.move(...(await centre(rowSel('data'))), { steps: 5 });
  await page.mouse.up();
  await sleep(400);
  step('끌고 폴더 위에 머물면 그 폴더가 열리고, 끌기는 이어진다', ghost === 'notes.txt' && handbookMock.work().has('runs/r1/data/notes.txt') && page.url().endsWith('?path=runs%2Fr1') && !(await page.$('.drag-ghost')), JSON.stringify([ghost, page.url(), [...handbookMock.work().keys()]]));
  await page.evaluate(() => fetch('/agents/api/v1/files/move', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'fetch' }, body: JSON.stringify({ from: 'runs/report.md', to: 'runs/r1/report.md' }) }));
  await page.evaluate(() => fetch('/agents/api/v1/files/move', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'fetch' }, body: JSON.stringify({ from: 'runs/r1/data/notes.txt', to: 'runs/notes.txt' }) }));
  await page.evaluate(() => fetch('/agents/api/v1/files/move', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'fetch' }, body: JSON.stringify({ from: 'runs/notes.txt', to: 'notes.txt' }) }));
  await open('/agents/files', 'main table');
  await menuOf('main table tbody tr:has-text("notes.txt")');
  step('파일 줄의 오른쪽 클릭: 열기 · 내려받기 · 옮기기 · 브라우저에서 열기 · 정보 · 지우기', JSON.stringify(await menuItems()) === '["열기","내려받기","옮기기…","이름 바꾸기·옮기기…","브라우저에서 열기","정보","지우기…"]', JSON.stringify(await menuItems()));
  let dl = page.waitForEvent('download');
  await pick('내려받기');
  step('파일 내려받기는 그 이름으로 저장된다', (await dl).suggestedFilename() === 'notes.txt');
  dl = page.waitForEvent('download');
  await page.click('main table tbody tr[data-name="runs"] button.more');
  await page.waitForSelector('.menu[role=menu]');
  await pick('내려받기');
  step('폴더 내려받기는 zip 이다 (⋯ 메뉴)', (await dl).suggestedFilename() === 'runs.zip');
  await page.click('main .folder-tools button:text-is("새 폴더…")');
  await page.fill('dialog[open] input', 'keep');
  await page.keyboard.press('Enter');
  await page.waitForSelector('main table tbody tr[data-name="keep"]');
  step('새 폴더가 만들어지고 목록에 선다', handbookMock.work().get('keep') === null && JSON.stringify(await rowsOf()) === '["keep/","runs/","notes.txt"]', JSON.stringify(await rowsOf()));
  await page.focus('main table tbody tr:has-text("notes.txt") a');
  await page.keyboard.press('Shift+F10');
  await page.waitForSelector('.menu[role=menu]');
  step('Shift+F10 이 같은 메뉴를 연다', (await menuItems()).includes('이름 바꾸기·옮기기…'));
  await pick('이름 바꾸기·옮기기…');
  step('옮기기 칸은 지금 경로로 시작한다', (await page.inputValue('dialog[open] input')) === 'notes.txt');
  await page.fill('dialog[open] input', 'keep/notes.txt');
  await page.keyboard.press('Enter');
  await sleep(400);
  step('옮기면 줄이 이 폴더를 떠나고 새 경로에 있다', handbookMock.work().has('keep/notes.txt') && !handbookMock.work().has('notes.txt') && JSON.stringify(await rowsOf()) === '["keep/","runs/"]', JSON.stringify(await rowsOf()));
  // the menu moves a row without a drag (portal-projects U54): one folder up at once, or into a folder picked from the place's
  await open('/agents/files?path=keep', 'main table');
  await menuOf('main table tbody tr:has-text("notes.txt")');
  await pick('한 단계 위로');
  await sleep(400);
  step('한 단계 위로: 폴더 안의 파일이 그 위 폴더로 간다', handbookMock.work().has('notes.txt') && !handbookMock.work().has('keep/notes.txt'));
  await open('/agents/files', 'main table');
  await menuOf('main table tbody tr:has-text("notes.txt")');
  await pick('옮기기…');
  await page.waitForSelector('dialog[open] input[name=to][value="keep"]');
  step('옮기기…: 고를 폴더들이 보이고, 지금 있는 곳은 고를 수 없다', !!(await page.$('dialog[open] input[name=to][value=""][disabled]')) && !!(await page.$('dialog[open] input[name=to][value="runs"]')));
  await page.check('dialog[open] input[name=to][value="keep"]');
  await page.click('dialog[open] button:text-is("옮기기")');
  await sleep(400);
  step('고른 폴더로 옮겨진다', handbookMock.work().has('keep/notes.txt') && !handbookMock.work().has('notes.txt'));
  await open('/agents/files?path=keep/notes.txt', 'main pre');
  step('열린 파일: 내려받기 · 브라우저에서 열기 · ⋯, 그리고 그 글', (await texts('main .folder-tools button')).join() === '내려받기,브라우저에서 열기,⋯' && (await texts('main pre')).join() === 'remember the milk');
  await page.click('main .folder-tools button.more');
  await page.waitForSelector('.menu[role=menu]');
  step('열린 파일의 메뉴엔 열기가 없다', JSON.stringify(await menuItems()) === '["내려받기","옮기기…","한 단계 위로","이름 바꾸기·옮기기…","브라우저에서 열기","정보","지우기…"]', JSON.stringify(await menuItems()));
  await pick('지우기…');
  step('지우기는 되돌릴 수 없다고 묻는다', (await texts('dialog[open] p')).join().includes('되돌릴 수 없습니다') && !!(await page.$('dialog[open] button.danger')));
  await page.click('dialog[open] button.danger');
  await page.waitForSelector('main p.empty');
  step('열린 파일을 지우면 그 폴더로 돌아간다', !handbookMock.work().has('keep/notes.txt') && page.url().endsWith('/agents/files?path=keep'), page.url());
  await open('/agents/files', 'main table');
  await menuOf('main table tbody tr[data-name="runs"]');
  await pick('지우기…');
  step('폴더를 지울 땐 그 안의 모든 것이라고 말한다', (await texts('dialog[open] p')).join().includes('폴더와 그 안의 모든 것'));
  await page.click('dialog[open] button.danger');
  await page.waitForFunction(() => !document.querySelector('main table') || ![...document.querySelectorAll('main table tbody tr')].some((r) => r.dataset.name === 'runs'));
  step('폴더가 그 안의 것과 함께 지워진다', ![...handbookMock.work().keys()].some((k) => k.startsWith('runs')), JSON.stringify([...handbookMock.work().keys()]));
  // files from the person's computer (lib/upload.ts; portal-projects U48): the head's 올리기 picks them and they go in pieces
  // (the mock's piece is 8 bytes); a name taken asks, never overwrites, and the file goes beside it; files dropped from the
  // desktop onto a folder of the tree go into that folder
  handbookMock.work().set('keep', null);
  await open('/agents/files', 'main section');
  let chooser = page.waitForEvent('filechooser');
  await page.click('main .folder-tools button:text-is("올리기…")');
  await (await chooser).setFiles([{ name: 'hello.bin', mimeType: 'application/octet-stream', buffer: Buffer.from('0123456789abcdefXYZ') }]);
  await page.waitForSelector('main table tbody tr:has-text("hello.bin")');
  step('올리기: 고른 파일이 조각으로 가서 이 폴더에 선다', handbookMock.work().get('hello.bin') === '0123456789abcdefXYZ', JSON.stringify(handbookMock.work().get('hello.bin')));
  provoke(409);  // the taken name's answer: the scenario provokes it
  chooser = page.waitForEvent('filechooser');
  await page.click('main .folder-tools button:text-is("올리기…")');
  await (await chooser).setFiles([{ name: 'hello.bin', mimeType: 'application/octet-stream', buffer: Buffer.from('again') }]);
  await page.waitForSelector('dialog[open]');
  step('같은 이름이 있으면 덮어쓰지 않는다고 묻는다', (await texts('dialog[open] p')).join().includes('덮어쓰지 않습니다'), JSON.stringify(await texts('dialog[open] p')));
  await page.click('dialog[open] button[type=submit]');
  await page.waitForSelector('main table tbody tr:has-text("hello (2).bin")');
  provoke(0);
  step('옆에 다른 이름으로 올린다', handbookMock.work().get('hello (2).bin') === 'again' && handbookMock.work().get('hello.bin') === '0123456789abcdefXYZ');
  await page.waitForSelector('main table.files tr[data-name="keep"]');
  await page.evaluate(() => {
    const dt = new DataTransfer();
    dt.items.add(new File(['dropped bytes'], 'dropped.txt', { type: 'text/plain' }));
    const el = document.querySelector('main table.files tr[data-name="keep"]');
    for (const type of ['dragenter', 'dragover', 'drop']) el.dispatchEvent(new DragEvent(type, { dataTransfer: dt, bubbles: true, cancelable: true }));
  });
  await page.waitForFunction(() => !document.querySelector('.uploads progress:not([value="1"])'));
  await sleep(500);
  step('바탕화면에서 폴더 줄로 떨어뜨리면 그 폴더에 올라간다', handbookMock.work().get('keep/dropped.txt') === 'dropped bytes', JSON.stringify([...handbookMock.work().keys()]));
  // the pick: boxes, Shift-click for a run, the head's box for all; the bar downloads, moves, deletes them together
  handbookMock.resetWork();
  handbookMock.work().set('keep', null);
  await open('/agents/files', 'main table');
  const headActs = tools;
  await page.click('main table tbody tr[data-name="notes.txt"] td.pick input');
  await page.click('main table tbody tr[data-name="runs"] td.pick input', { modifiers: ['Shift'] });
  step('고르면 머리가 고른 것의 동작으로 바뀐다 (Shift 로 이어 고름)', JSON.stringify(await headActs()) === '["2개 고름","내려받기","옮기기…","지우기…","고르기 해제"]'
       && (await page.$$('main table tbody tr.picked')).length === 2 && (await page.$eval('main table thead input', (e) => e.indeterminate)), JSON.stringify(await headActs()));
  dl = page.waitForEvent('download');
  await page.click('main .folder-tools button:text-is("내려받기")');
  step('고른 것은 한 zip 으로 내려받는다', (await dl).suggestedFilename() === 'work.zip');
  await page.keyboard.press('Escape');
  await sleep(150);
  step('Esc 가 고른 것을 풀고 머리를 돌려놓는다', (await headActs()).join() === '새 폴더…,올리기…,보기,⋯' && (await page.$$('main table tbody tr.picked')).length === 0, JSON.stringify(await headActs()));
  await page.click('main table tbody tr:has-text("notes.txt") td.pick input');
  await page.click('main table tbody tr[data-name="runs"] td.pick input');
  await page.click('main .folder-tools button:text-is("옮기기…")');
  await page.waitForSelector('dialog[open] input[name=to][value="keep"]');
  step('옮기기 창은 고른 것을 이름으로 보이고, 갈 폴더를 고르게 한다', JSON.stringify(await texts('dialog[open] li code')) === '["runs","notes.txt"]' && !(await page.$('dialog[open] input[name=to][value="runs"]')), JSON.stringify(await texts('dialog[open] li code')));
  await page.check('dialog[open] input[name=to][value="keep"]');
  await page.click('dialog[open] button:text-is("옮기기")');
  await sleep(400);
  step('고른 것이 한 폴더로 옮겨진다', handbookMock.work().has('keep/notes.txt') && handbookMock.work().has('keep/runs/r1/report.md') && JSON.stringify(await rowsOf()) === '["keep/"]', JSON.stringify([...handbookMock.work().keys()]));
  await open('/agents/files?path=keep', 'main table');
  // picking by a drag (portal-projects U56): a frame drawn over the rows, a slide down the boxes; what is picked is dragged together
  for (const n of ['a.txt', 'b.txt', 'c.txt', 'd.txt']) handbookMock.work().set(`keep/${n}`, n);
  await open('/agents/files?path=keep', 'main table');
  const names = () => page.$$eval('main table.files tr.picked', (rs) => rs.map((r) => r.dataset.name).join());
  const middle = async (name, dx = 500) => { const r = await page.locator(rowSel(name)).boundingBox(); return [r.x + dx, r.y + r.height / 2]; };
  await page.mouse.move(...(await middle('a.txt', 620)));
  await page.mouse.down();
  await page.mouse.move(...(await middle('b.txt', 540)), { steps: 5 });
  const frame = !!(await page.$('.pick-frame')), during = await names();
  await page.mouse.up();
  step('줄 위에 마우스로 테두리를 그으면 닿은 줄이 골라진다', frame && during === 'a.txt,b.txt' && (await names()) === during && !(await page.$('.pick-frame')) && page.url().endsWith('?path=keep'), JSON.stringify([frame, during]));
  await page.keyboard.down('Control');
  await page.mouse.click(...(await middle('d.txt')));
  await page.keyboard.up('Control');
  step('Ctrl 을 누르고 줄을 누르면 하나 더 고른다', (await names()) === 'a.txt,b.txt,d.txt', await names());
  await page.mouse.click(...(await middle('c.txt')));
  step('줄을 누르면 그 줄만 고른다', (await names()) === 'c.txt', await names());
  await page.keyboard.press('Escape');
  const boxAt = async (name) => { const r = await page.locator(`${rowSel(name)} td.pick input`).boundingBox(); return [r.x + r.width / 2, r.y + r.height / 2]; };
  await page.mouse.move(...(await boxAt('b.txt')));
  await page.mouse.down();
  await page.mouse.move(...(await boxAt('d.txt')), { steps: 6 });
  await page.mouse.up();
  await sleep(100);
  step('확인란을 따라 끌어내리면 그 사이가 골라진다', (await names()) === 'b.txt,c.txt,d.txt', await names());
  const many = await dragRow(`${rowSel('c.txt')} a.file-name`, 'main .crumbs a:text-is("/work")');
  await page.waitForSelector(rowSel('c.txt'), { state: 'detached' });
  step('고른 것은 함께 끌려가 함께 옮겨진다', many.join() === '3개,A' && ['b.txt', 'c.txt', 'd.txt'].every((n) => handbookMock.work().has(n)) && handbookMock.work().has('keep/a.txt'), JSON.stringify([many, [...handbookMock.work().keys()]]));
  for (const n of ['b.txt', 'c.txt', 'd.txt', 'keep/a.txt']) handbookMock.work().delete(n);
  await open('/agents/files?path=keep', 'main table');
  await page.click('main table thead input');
  await page.keyboard.press('Delete');
  await page.waitForSelector('dialog[open]');
  step('머리의 칸이 모두 고르고, Delete 가 지우기를 묻는다', (await texts('dialog[open] h2')).join() === '2개 지우기' && !!(await page.$('dialog[open] button.danger')), (await texts('dialog[open] h2')).join());
  await page.click('dialog[open] button.danger');
  await page.waitForSelector('main p.empty');
  step('고른 것이 함께 지워진다', ![...handbookMock.work().keys()].some((k) => k.startsWith('keep/')), JSON.stringify([...handbookMock.work().keys()]));
  await shot('agents-files');
  // the order and the hidden names are the person's (portal-projects U58): a press on a column, a press again the other way round
  handbookMock.resetWork();
  handbookMock.work().set('.env', 'A=1\n').set('big.bin', 'x'.repeat(3000)).set('tool', '#!/bin/sh\n');
  await open('/agents/files', 'main table');
  const by = async (label) => { await page.click(`main table.files thead button.sort:has-text("${label}")`); await sleep(100); return (await rowsOf()).join(); };
  const sizes = [await by('크기'), await by('크기')];
  step('열 이름을 누르면 그 순서로, 다시 누르면 거꾸로 (폴더는 늘 먼저)', sizes[0] === 'runs/,big.bin,notes.txt,tool' && sizes[1] === 'runs/,tool,notes.txt,big.bin'
    && (await page.getAttribute('main table.files th.num', 'aria-sort')) === 'ascending', JSON.stringify(sizes));
  await page.reload({ waitUntil: 'networkidle' });
  await page.waitForSelector('main table.files tbody tr');
  step('순서는 계정에 남는다', (await rowsOf()).join() === sizes[1] && mock.get('site', 'prefs').files?.sort === 'size', JSON.stringify(mock.get('site', 'prefs').files));
  step('숨긴 이름은 빠지고, 몇 개인지 아래 줄이 말한다', !(await rowsOf()).includes('.env') && (await texts('main .folder-foot')).join().includes('숨긴 항목 1개'), JSON.stringify(await texts('main .folder-foot')));
  await page.click('main .folder-foot button:text-is("보기")');
  step('보기를 누르면 숨긴 이름도 서고, 감추면 다시 빠진다', (await rowsOf()).includes('.env') && !!(await page.$('tr.hidden-name')) && mock.get('site', 'prefs').files?.hidden === true, JSON.stringify(await rowsOf()));
  await page.click('main .folder-tools button:text-is("보기")');
  await page.waitForSelector('.menu[role=menu]');
  step('보기 메뉴: 정렬 넷과 숨긴 항목', JSON.stringify(await menuItems()) === '["이름","종류","크기","바뀐 때","숨긴 항목 감추기"]', JSON.stringify(await menuItems()));
  await pick('이름');
  await page.keyboard.press('.');
  await sleep(150);
  step('이름순으로, 점(.) 키가 숨긴 항목을 켜고 끈다', (await rowsOf()).join() === 'runs/,big.bin,notes.txt,tool', JSON.stringify(await rowsOf()));
  await menuOf(rowSel('runs'));
  await pick('정보');
  await page.waitForSelector('dialog[open] .file-about');
  const about = (await texts('dialog[open] .file-about')).join();
  step('정보: 종류 · 안에 든 것 · 권한 · 위치', about.includes('파일 2개') && about.includes('rwxr-xr-x (755)') && about.includes('/work/runs'), about);
  await page.keyboard.press('Escape');
  // the directories the policies mount stand beside the workspace, one chip each (portal-projects U57)
  step('마운트된 폴더가 /work 옆에 있다', (await texts('main .page-head nav.segs a')).join() === '/work,/Vault,/Workspace', JSON.stringify(await texts('main .page-head nav.segs a')));
  await page.click('main .page-head nav.segs a:has-text("/Workspace")');
  await page.waitForSelector(rowSel('README.md'));
  step('마운트된 폴더도 같은 폴더 페이지로 열린다 — 어느 컨테이너가 붙였는지와 함께', page.url().endsWith('/agents/files/cccc000011112222') && (await rowsOf()).join() === 'NNG-lean/,OnlineViL/,RefHandbookMCP/,src/,README.md' && (await texts('main .meta')).join().includes('컨테이너 dev'), JSON.stringify([page.url(), await rowsOf(), await texts('main .meta')]));
  await menuOf(rowSel('README.md'));
  await pick('지우기…');
  step('거기서 지우면 그 폴더의 .trash 로 간다고 묻는다', (await texts('dialog[open] p')).join().includes('.trash 로 옮깁니다'), JSON.stringify(await texts('dialog[open] p')));
  await page.keyboard.press('Escape');
  await page.click('main .page-head nav.segs a:has-text("/Vault")');
  await page.waitForSelector(rowSel('Papers'));
  await menuOf(rowSel('index.md'));
  step('쓰기를 허용하지 않은 마운트는 읽기만 한다: 만들기 · 옮기기 · 지우기가 없다', (await tools()).join() === '보기,⋯' && JSON.stringify(await menuItems()) === '["열기","내려받기","브라우저에서 열기","정보"]' && (await texts('main .meta')).join().includes('읽기 전용'), JSON.stringify([await tools(), await menuItems()]));
  await page.keyboard.press('Escape');
}, { width: 1100, height: 900, apps: ['refhandbook'] });
