// The notes (docs/vault.md) in Chromium, before the mock site: Home rendered, the tree and its menus, backlinks and search, an
// edit in place and a stale one refused, folders and what is dragged between them, a vault added, refused, renamed, taken off.
const { run } = require('../../../web/e2e/kit');

run('notes', async ({ page, step, open, texts, menuOf, menuItems, pick, shot, sleep, provoke, mock, ctx, browser, BASE, watch, on }) => {
  const notesMock = mock.of('vault');
  // (f) the notes: Home rendered (wikilinks, mathematics), the tree, backlinks, search, an edit in place, a stale save refused
  const fetched = [];
  page.on('request', (r) => fetched.push(r.url()));
  notesMock.slowLinks(1500);
  const t0 = Date.now();
  await page.goto(`${BASE}/vault`);
  await page.waitForSelector('.note-body', { timeout: 4000 });
  const bodyAt = Date.now() - t0;
  step('본문이 백링크 응답(1.5s 지연)을 기다리지 않는다 (C31)', bodyAt < 1200 && !(await page.$('details.backlinks:not(.joined)')), `${bodyAt}ms`);
  await page.waitForSelector('details.backlinks:not(.joined)', { timeout: 4000 });
  step('백링크는 그 뒤에 채워진다', (await texts('details.backlinks:not(.joined) summary'))[0] === '백링크1');
  notesMock.slowLinks(0);
  step('수식이 있는 노트가 KaTeX 청크를 가져왔다', fetched.some((u) => /katex/i.test(u)), fetched.filter((u) => /assets/.test(u)).join(' '));
  step('노트의 첫 요소는 Home 노트다', (await texts('.note h2.note-title')).join() === 'Home');
  step('위키링크가 노트로 가고 없는 노트는 표시된다', (await page.$eval('.note-body a.wikilink', (a) => a.getAttribute('href'))) === '/vault/v1/Ideas/Operators.md'
    && (await texts('.note-body a.wikilink'))[1] === 'the algebras'
    && !(await page.$('.note-body a.wikilink.missing')));
  step('수식이 그려진다', (await page.$$('.note-body .katex')).length >= 2 && !!(await page.$('.note-body .katex-display')));
  step('트리에 폴더와 노트가 있고 머리에 새 노트와 볼트의 ⋯ 가 있다', (await texts('.vault-side ul.tree summary')).includes('Ideas') && (await texts('.vault-side ul.tree a')).includes('Home')
    && (await texts('.vault-side .tree-head button')).includes('새 노트…') && !!(await page.$('.page-head .head-tools button.more')));
  step('백링크가 ⓘ 한 줄이다', (await texts('details.backlinks:not(.joined) summary'))[0] === '백링크1');
  await page.fill('.vault-side input[type=search]', 'bracket');
  await page.waitForSelector('.tree.hits');
  step('검색 결과가 트리 자리에 온다', (await texts('.tree.hits li a')).join() === 'Lie algebras');
  await page.fill('.vault-side input[type=search]', '');
  await page.waitForSelector('.vault-side ul.tree:not(.hits)');
  await page.click('.note-head label.switch input');
  await page.waitForSelector('textarea.editor');
  await page.fill('textarea.editor', '# Home\n\nchanged in the browser\n');
  await page.click('.note .actions button:text-is("저장")');
  await page.waitForSelector('.note .actions span:has-text("저장됨")');
  step('편집은 같은 자리에서, 저장은 버튼 하나, 결과는 제자리에', notesMock.files().get('Home.md').text === '# Home\n\nchanged in the browser\n');
  notesMock.setFile('Home.md', '# Home\n\nchanged elsewhere\n');
  await page.fill('textarea.editor', '# Home\n\nmine\n');
  provoke(412);
  await page.click('.note .actions button:text-is("저장")');
  await page.waitForSelector('.toast.error');
  provoke(0);
  step('그 사이 바뀐 노트는 덮어쓰지 않는다(412 → 한 줄)', notesMock.files().get('Home.md').text === '# Home\n\nchanged elsewhere\n' && (await texts('.toast.error'))[0].includes('다른 데서'));
  const attemptedDraft = await page.inputValue('textarea.editor');
  const draftUrl = page.url();
  page.once('dialog', dialog => dialog.dismiss());
  await page.click('.vault-side a:has-text("Lie algebras")');
  step('미저장 상태에서 노트 이동을 취소하면 입력과 주소를 지킨다',
    (await page.inputValue('textarea.editor')) === attemptedDraft && page.url() === draftUrl);
  await page.click('.note-head label.switch input');
  await page.waitForSelector('dialog[open]');
  await page.keyboard.press('Escape');
  await page.waitForFunction(() => !document.querySelector('dialog[open]') && document.querySelector('.note-head label.switch input').checked);
  step('보기 전환 취소는 편집 스위치와 초안을 되돌린다',
    (await page.isChecked('.note-head label.switch input')) && (await page.inputValue('textarea.editor')) === attemptedDraft);
  page.once('dialog', dialog => dialog.accept());
  await open('/vault/v1/Ideas/Operators.md', '.note-body');
  step('주소로 노트를 연다', (await texts('.note-head h2'))[0] === 'Operators' && (await texts('.vault-side li.current a'))[0] === 'Operators');
  step('없는 위키링크는 이동 링크가 아니라 표시 텍스트다',
    (await texts('.note-body span.wikilink.missing'))[0] === 'Missing note'
    && !(await page.$('.note-body a.wikilink.missing')));
  // a wide note in a fresh page: no KaTeX fetched; the table scrolls inside the note, the page does not widen (C31)
  const page5 = await ctx.newPage();
  watch(page5);
  const fetched5 = [];
  page5.on('request', (r) => fetched5.push(r.url()));
  await on(page5).open('/vault/v1/Wide.md', '.note-body table');
  const widths = await page5.$eval('article.note', (a) => ({ article: [a.scrollWidth, a.clientWidth], table: [a.querySelector('table').scrollWidth, a.querySelector('table').clientWidth], doc: [document.documentElement.scrollWidth, document.documentElement.clientWidth] }));
  step('수식 없는 노트는 KaTeX 를 가져오지 않는다 (C31)', !fetched5.some((u) => /katex/i.test(u)), fetched5.filter((u) => /assets/.test(u)).join(' '));
  step('넓은 표는 노트 안에서 스크롤되고 페이지는 넓어지지 않는다 (C31)', widths.article[0] <= widths.article[1] + 1 && widths.table[0] > widths.table[1] && widths.doc[0] <= widths.doc[1], JSON.stringify(widths));
  // the tree stays as drawn when another note opens; the keys: / finds, e edits, Esc leaves (asking when dirty)
  await page5.$eval('.vault-side ul.tree', (u) => { u.dataset.mark = 'kept'; });
  const closed = '.vault-side details[data-dir="Ideas"]';
  step('닫힌 폴더의 줄은 열 때 그린다', !(await page5.$(`${closed} li`)));
  await page5.click(`${closed} > summary`, { position: { x: 4, y: 8 } });
  step('열면 그 자리에 선다', !!(await page5.waitForSelector(`${closed} li[data-path="Ideas/Operators.md"]`, { timeout: 2000 })));
  await page5.click('.vault-side ul.tree li[data-path="Lie algebras.md"] a');
  await page5.waitForSelector('.note-head h2:text-is("Lie algebras")');
  step('노트를 바꿔도 트리는 다시 만들어지지 않는다 (C31)', (await page5.$eval('.vault-side ul.tree', (u) => u.dataset.mark)) === 'kept' && (await on(page5).texts('.vault-side li.current a'))[0] === 'Lie algebras');
  await page5.keyboard.press('/');
  step('/ 가 찾기에 초점을 둔다 (C33)', await page5.$eval('.vault-side input[type=search]', (e) => e === document.activeElement));
  await page5.keyboard.press('Escape');
  await page5.$eval('.vault-side input[type=search]', (e) => e.blur());
  await page5.keyboard.press('e');
  await page5.waitForSelector('textarea.editor');
  await page5.type('textarea.editor', 'x');
  await page5.$eval('textarea.editor', (e) => e.blur());
  await page5.keyboard.press('Escape');
  await page5.waitForSelector('dialog[open] h2:text-is("저장하지 않은 변경")');
  await page5.keyboard.press('Escape');
  await sleep(150);
  step('e 가 편집기를 열고, 고친 채 Esc 는 묻고, 취소하면 편집기가 남는다', !!(await page5.$('textarea.editor')));
  await page5.keyboard.press('Escape');
  await page5.waitForSelector('dialog[open]');
  await page5.keyboard.press('Enter');
  await page5.waitForSelector('.note-body');
  step('Enter 로 확인하면 보기로 돌아온다 (C33)', !(await page5.$('textarea.editor')));
  await page5.close();
  // (f1) the vault's menu (C27): rename, its path, retry (off when ready), take off, add
  await page.click('.page-head .head-tools button.more');
  await page.waitForSelector('.menu[role=menu]');
  step('볼트의 ⋯: 이름·경로·다시 시도·빼기·추가', JSON.stringify(await menuItems()) === '["이름 바꾸기…","경로","다시 시도","볼트 빼기…","볼트 추가…"]'
    && (await page.$eval('.menu[role=menu] .menu-item:has(strong:text-is("다시 시도"))', (b) => b.disabled)), JSON.stringify(await menuItems()));
  await pick('이름 바꾸기…');
  await page.waitForSelector('dialog[open] input[name=name]');
  await page.fill('dialog input[name=name]', 'Lab notes');
  await page.click('dialog button:text-is("저장")');
  await page.waitForSelector('.page-head h1:text-is("Lab notes")');
  step('볼트 이름을 바꾸면 제자리에 보이고 저장된다', notesMock.vaults()[0].name === 'Lab notes');
  // (f2) the note's menu: rename or move; a tree row's menu opens another note
  await page.click('.note-head button.more');
  await page.waitForSelector('.menu[role=menu]');
  step('노트의 ⋯: 옮기기, 한 단계 위로, 이름 바꾸기·옮기기, 파일 열기, 지우기', JSON.stringify(await menuItems()) === '["옮기기…","한 단계 위로","이름 바꾸기·옮기기…","파일 열기","지우기…"]', JSON.stringify(await menuItems()));
  await pick('이름 바꾸기·옮기기…');
  await page.waitForSelector('dialog[open] input[type=text]');
  await page.fill('dialog input[type=text]', 'Ideas/Ops');
  await page.click('dialog button:text-is("옮기기")');
  // where the open note is: the path in the side (over the note its title alone)
  const way = (p) => page.waitForFunction((want) => [...document.querySelectorAll('.way li > :is(a, button)')].map((x) => x.textContent.trim()).join('/') === want, `Home/${p}`);
  await way('Ideas/Ops');
  step('노트를 옮기면 새 주소로 열린다', page.url().endsWith('/vault/v1/Ideas/Ops.md') && notesMock.files().has('Ideas/Ops.md') && !notesMock.files().has('Ideas/Operators.md'));
  await menuOf('.vault-side ul.tree li[data-path="Lie algebras.md"]');
  await pick('열기');
  await page.waitForSelector('.note-head h2:text-is("Lie algebras")');
  step('트리 행의 메뉴로 노트를 연다', (await texts('.vault-side li.current a'))[0] === 'Lie algebras');
  // (f2b) the tree is the site's one file view (lib/explorer.ts): a folder is made from its head; a folder's row has its menu —
  // a note or a folder made in it, renamed or moved with what it holds, deleted whole (portal-projects U44, U45)
  step('트리 머리에 새 노트 · 새 폴더 · 올리기가 있다', (await texts('.vault-side .tree-head button')).join() === '새 노트…,새 폴더…,올리기…');
  await page.click('.vault-side .tree-head button:text-is("새 폴더…")');
  await page.fill('dialog[open] input', 'Drafts');
  await page.keyboard.press('Enter');
  await page.waitForSelector('.vault-side ul.tree details[data-dir="Drafts"]');
  step('새 폴더가 만들어져 빈 채로 트리에 서고 열린 노트는 그대로다', notesMock.folders().has('Drafts') && (await texts('.vault-side ul.tree summary')).includes('Drafts')
    && (await texts('.note-head h2'))[0] === 'Lie algebras' && (await texts('.vault-side li.current a'))[0] === 'Lie algebras');
  await menuOf('.vault-side ul.tree details[data-dir="Drafts"] > summary');
  step('폴더 줄의 메뉴: 여기에 새 노트·새 폴더, 옮기기, 이름 바꾸기·옮기기, 지우기 (맨 위의 것엔 한 단계 위로가 없다)', JSON.stringify(await menuItems()) === '["여기에 새 노트…","여기에 새 폴더…","여기에 올리기…","여기에 폴더 올리기…","옮기기…","이름 바꾸기·옮기기…","지우기…"]', JSON.stringify(await menuItems()));
  await pick('여기에 새 폴더…');
  step('폴더 안의 새 폴더는 그 폴더의 경로로 시작한다', (await page.inputValue('dialog[open] input')) === 'Drafts/');
  await page.fill('dialog[open] input', 'Drafts/2026');
  await page.keyboard.press('Enter');
  await page.waitForSelector('.vault-side ul.tree details[data-dir="Drafts/2026"]');
  await menuOf('.vault-side ul.tree details[data-dir="Ideas"] > summary');
  await pick('이름 바꾸기·옮기기…');
  await page.fill('dialog[open] input', 'Drafts/Ideas');
  await page.keyboard.press('Enter');
  await page.waitForSelector('.vault-side ul.tree details[data-dir="Drafts/Ideas"]');
  step('폴더를 옮기면 그 안의 노트가 함께 간다', notesMock.files().has('Drafts/Ideas/Ops.md') && !notesMock.files().has('Ideas/Ops.md') && !(await page.$('.vault-side ul.tree details[data-dir="Ideas"]')));
  await menuOf('.vault-side ul.tree details[data-dir="Drafts/2026"] > summary');
  await pick('지우기…');
  await page.click('dialog[open] button.danger');
  await sleep(400);
  step('폴더를 지우면 트리에서 빠진다', !notesMock.folders().has('Drafts/2026') && !(await page.$('.vault-side ul.tree details[data-dir="Drafts/2026"]')));
  await menuOf('.vault-side ul.tree details[data-dir="Drafts/Ideas"] > summary');  // back where the steps after expect it
  await pick('이름 바꾸기·옮기기…');
  await page.fill('dialog[open] input', 'Ideas');
  await page.keyboard.press('Enter');
  await page.waitForSelector('.vault-side ul.tree details[data-dir="Ideas"]');
  await menuOf('.vault-side ul.tree details[data-dir="Drafts"] > summary');
  await pick('지우기…');
  await page.click('dialog[open] button.danger');
  await sleep(400);
  step('트리가 처음대로 돌아왔다', notesMock.files().has('Ideas/Ops.md') && notesMock.folders().size === 0 && !(await page.$('.vault-side ul.tree details[data-dir="Drafts"]')));
  // (f2c) a row dragged onto a folder moves there: its name follows the pointer as a ghost and the folder is lit; a finger
  // drags after a long press (portal-projects U50)
  const dragRow = async (from, to) => {  // a row's start to another's, as a hand does it: down, a little, across, up
    const at = async (sel) => { const b = await (await page.$(sel)).boundingBox(); return [b.x + Math.min(b.width / 2, 30), b.y + b.height / 2]; };
    const [sx, sy] = await at(from), [tx, ty] = await at(to);
    await page.mouse.move(sx, sy); await page.mouse.down(); await page.mouse.move(sx + 9, sy + 9, { steps: 3 }); await page.mouse.move(tx, ty, { steps: 6 });
    const seen = [(await texts('.drag-ghost'))[0], await page.evaluate(() => document.querySelector('.drop')?.tagName ?? '')];
    await page.mouse.up();
    return seen;
  };
  const dragged1 = await dragRow('.vault-side ul.tree li[data-path="Lie algebras.md"] > a', '.vault-side ul.tree details[data-dir="Ideas"] > summary');
  await way('Ideas/Lie algebras');
  step('트리의 줄을 폴더로 끌면 이름이 포인터를 따라오고 그 폴더로 옮겨진다', dragged1.join() === 'Lie algebras,SUMMARY' && notesMock.files().has('Ideas/Lie algebras.md') && !(await page.$('.drag-ghost')), dragged1.join());
  await dragRow('.vault-side ul.tree li[data-path="Ideas/Lie algebras.md"] > a', '.vault-side ul.tree li[data-path="Home.md"] > a');
  await way('Lie algebras');
  step('폴더 밖의 줄에 놓으면 맨 위로 옮겨진다', notesMock.files().has('Lie algebras.md') && !notesMock.files().has('Ideas/Lie algebras.md'));
  const pressed = await page.evaluate(async () => {
    const row = document.querySelector('.vault-side ul.tree li[data-path="Lie algebras.md"]'), to = document.querySelector('.vault-side ul.tree details[data-dir="Ideas"] > summary');
    const at = (el) => { const b = el.getBoundingClientRect(); return { clientX: b.left + 20, clientY: b.top + b.height / 2 }; };
    const ev = (type, p) => new PointerEvent(type, { bubbles: true, cancelable: true, pointerId: 7, pointerType: 'touch', button: 0, isPrimary: true, ...p });
    row.dispatchEvent(ev('pointerdown', at(row)));
    const early = !!document.querySelector('.drag-ghost');
    await new Promise((r) => setTimeout(r, 600));
    const late = !!document.querySelector('.drag-ghost');
    document.dispatchEvent(ev('pointermove', at(to)));
    document.dispatchEvent(ev('pointerup', at(to)));
    return [early, late];
  });
  await way('Ideas/Lie algebras');
  step('손가락: 길게 눌러야 ghost 가 뜨고, 폴더에 놓으면 옮겨진다', pressed.join() === 'false,true' && notesMock.files().has('Ideas/Lie algebras.md'), pressed.join());
  const onWay = await dragRow('.vault-side ul.tree li[data-path="Ideas/Lie algebras.md"] > a', '.way a');
  await way('Lie algebras');
  step('경로의 한 단에 놓아도 그 폴더로 옮겨진다', onWay[1] === 'A' && notesMock.files().has('Lie algebras.md') && !notesMock.files().has('Ideas/Lie algebras.md'), onWay.join());
  // (f3) adding a vault: inside the offered root; refused with a reason; a missing folder is a status card with a retry; taken off
  // with one place the dialog is still a list — the case in which it used to be the same fixed text as before
  notesMock.places([{ path: '/data/tester', group: null, ready: true, why: '' }]);
  await page.reload({ waitUntil: 'networkidle' });
  await page.click('.page-head .head-tools button.more');
  await page.waitForSelector('.menu[role=menu]');
  await pick('볼트 추가…');
  await page.waitForSelector('dialog[open] input[name=sub]');
  step('자리가 하나뿐이어도 볼트 추가의 자리는 고르는 목록이다', (await page.$eval('dialog [name=root]', (e) => e.tagName)) === 'SELECT'
    && JSON.stringify(await texts('dialog select[name=root] option')) === '["내 저장소 — /data/tester"]', JSON.stringify(await texts('dialog select[name=root] option')));
  await page.keyboard.press('Escape');
  notesMock.places(null);
  await page.reload({ waitUntil: 'networkidle' });
  await page.click('.page-head .head-tools button.more');
  await page.waitForSelector('.menu[role=menu]');
  await pick('볼트 추가…');
  await page.waitForSelector('dialog[open] input[name=sub]');
  step('볼트 추가는 자리를 목록에서 고르고(내 저장소 · 내가 속한 프로젝트) 그 안의 경로를 받는다', JSON.stringify(await texts('dialog select[name=root] option')) === '["내 저장소 — /data/tester","프로젝트 chain — /project/chain","프로젝트 lab — 저장소가 아직 없습니다"]'
    && (await page.$eval('dialog select[name=root]', (e) => [...e.options].map((o) => o.disabled).join())) === 'false,false,true'
    && (await page.$eval('dialog select[name=root]', (e) => e.value)) === '/data/tester' && !!(await page.$('dialog input[name=name]')), JSON.stringify(await texts('dialog select[name=root] option')));
  await page.fill('dialog input[name=sub]', '../etc');
  provoke(400);
  await page.click('dialog button:text-is("추가")');
  await page.waitForSelector('.toast.error');
  provoke(0);
  step('안 되는 경로는 이유 한 줄로 거절된다', (await texts('.toast.error'))[0].includes('..'));
  await page.click('.page-head .head-tools button.more');
  await page.waitForSelector('.menu[role=menu]');
  await pick('볼트 추가…');
  await page.waitForSelector('dialog[open] input[name=sub]');
  await page.fill('dialog input[name=sub]', 'Obsidian/Nowhere');
  provoke(404);  // the folder that is not there: the service asks before making it (portal-projects U42 (2))
  await page.click('dialog button:text-is("추가")');
  await page.waitForSelector('dialog[open] h2:text-is("폴더 만들기")');
  step('없는 폴더를 지정하면 만들까요 하고 묻는다', (await texts('dialog[open] p')).join().includes('만들까요') && (await texts('dialog[open] code')).join() === '/data/tester/Obsidian/Nowhere'
    && notesMock.vaults().length === 1, JSON.stringify(await texts('dialog[open]')));
  await page.click('dialog[open] button:text-is("만들고 추가")');
  await page.waitForSelector('.page-head .tabs');
  provoke(0);
  step('만들면 폴더가 생기고 볼트가 칩으로 선다', notesMock.vaults().length === 2 && notesMock.vaults()[1].path === '/data/tester/Obsidian/Nowhere' && notesMock.vaults()[1].status === 'ok');
  // the folder went (over SMB, say): the card says so, and offers to make it again
  Object.assign(notesMock.vaults()[1], { status: 'error', missing: true, reason: '그 폴더가 없습니다. 폴더를 만들거나, 경로를 고쳐 다시 등록하세요.' });
  await open('/vault/v2', '.vault-status');
  step('준비 안 된 볼트는 상태 카드다: 상태·경로·이유·다음 행동(없는 폴더는 만들기부터)', (await texts('.vault-status .tag')).join() === '오류' && (await texts('.vault-status .reason'))[0].includes('폴더가 없습니다')
    && JSON.stringify(await texts('.vault-status .actions button')) === '["폴더 만들기…","다시 시도","이름 바꾸기…","볼트 빼기…","다른 볼트 추가…"]', JSON.stringify(await texts('.vault-status')));
  await page.click('.vault-status button:text-is("폴더 만들기…")');
  await page.waitForSelector('dialog[open] h2:text-is("폴더 만들기")');
  await page.click('dialog[open] button[type=submit]');
  await page.waitForSelector('.note-body');
  step('카드의 폴더 만들기로 폴더가 생기고 볼트가 열린다', notesMock.vaults()[1].status === 'ok' && notesMock.vaults()[1].missing === false);
  Object.assign(notesMock.vaults()[1], { status: 'error', missing: false, reason: '내 것이 아닌 폴더입니다. 내 저장소 안의 폴더를 등록하세요.' });
  await open('/vault/v2', '.vault-status');
  step('있는 폴더의 오류에는 만들기가 없다', JSON.stringify(await texts('.vault-status .actions button')) === '["다시 시도","이름 바꾸기…","볼트 빼기…","다른 볼트 추가…"]', JSON.stringify(await texts('.vault-status .actions button')));
  await page.click('.vault-status button:text-is("다시 시도")');
  await page.waitForSelector('.note-body');
  step('폴더를 고친 뒤 다시 시도하면 열린다', notesMock.vaults()[1].status === 'ok' && (await texts('.note-head h2'))[0] === 'Home');
  await page.click('.page-head .head-tools button.more');
  await page.waitForSelector('.menu[role=menu]');
  await pick('볼트 빼기…');
  await page.waitForSelector('dialog[open] h2:text-is("볼트 빼기")');
  await page.click('dialog[open] button[type=submit].danger');
  await page.waitForSelector('.page-head h1:text-is("Lab notes")');
  step('볼트를 빼면 목록에서 빠지고 다른 볼트가 열린다', notesMock.vaults().length === 1 && (await texts('.page-head h1')).join() === 'Lab notes');
  await shot('f-vault');
}, { width: 1100, height: 820, apps: ['vault', 'calendar', 'todo'] });
