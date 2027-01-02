// The approvals (/approvals…) and the sandbox (/sandbox…) in Chromium, before the mock site: what waits and what is decided, the
// records, the containers, the images, the units and the jobs.
const { run } = require('../../../web/e2e/kit');

run('approvals', async ({ page, step, open, texts, menuItems, pick, shot, sleep, provoke, mock, ctx, BASE, on }) => {
  const handbookMock = mock.of('refhandbook');
  // (m3) the approvals (/approvals…, pages/approvals.ts): the site's own parts over their API (site-frame U38 — the pages a
  // service drew kept a look and ways of their own), and every name on them leads to the thing in full (site-frame U56)
  handbookMock.resetApprovals();
  const appr = handbookMock.approvals;
  const views = () => texts('main .page-head nav.segs a');
  // (m3a) what a model wants to do in the site's apps (src/acts.ts): what it is, before and after, and the three answers
  await open('/approvals', 'main .item');
  const act = (n) => `main section:nth-of-type(1) > .item:nth-of-type(${n})`;
  step('앱에서 하려는 일이 맨 앞에 선다 — 새 앱, 적을 것, 지울 것', (await texts('main section:nth-of-type(1) > h2')).join() === '앱에서 하려는 일9' && (await texts('main section:nth-of-type(1) .item-head b')).join('|') === '앱 내기: 실험 일지|글타래에 적기|글타래에 둔 것 지우기|할 일 추가|일정 편집|할 일 3개 추가|할 일 지우기|노트 편집|노트 추가', JSON.stringify(await texts('main section:nth-of-type(1) .item-head b')));
  step('바뀌기 전과 뒤를 함께 보인다', (await texts(`${act(2)} summary`)).join() === '지금 있는 것,바꿀 것' && (await texts(`${act(2)} details[open] pre`)).join() === '["하나", "둘"]' && (await texts(`${act(3)} summary`)).join() === '지울 것', JSON.stringify([await texts(`${act(2)} summary`), await texts(`${act(3)} summary`)]));
  step('답은 셋이다: 이번만, 앞으로 바로, 거절', (await texts(`${act(2)} > .actions button`)).join() === '이번만,이 앱은 앞으로 바로,거절', JSON.stringify(await texts(`${act(2)} > .actions button`)));
  const rows = (n) => page.$$eval(`${act(n)} dl.kv.said dt`, (xs) => xs.map((x) => `${x.textContent}: ${x.nextElementSibling.textContent}`));
  const day = (s, hour) => (hour ? new Date(s).toLocaleString('ko-KR', { year: 'numeric', month: 'short', day: 'numeric', weekday: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }) : new Date(`${s}T00:00:00`).toLocaleDateString('ko-KR', { year: 'numeric', month: 'short', day: 'numeric', weekday: 'short' }));
  step('새 할 일은 적히는 것 전부를 사람의 말로 — 날짜와 반복도', (await rows(4)).join('|') === `할 일: 보고서 쓰기|기한: ${day('2026-12-31')}|반복: 2주마다 월·수, 모두 5번`, JSON.stringify(await rows(4)));
  step('고치는 일은 바뀌는 칸만 전과 뒤로, 때는 보는 사람의 시간대로', (await rows(5)).join('|') === `시작: ${day('2026-12-30T01:00:00Z', true)} → ${day('2026-12-30T05:00:00Z', true)}|장소: 없음 → 세미나실`, JSON.stringify(await rows(5)));
  step('함께 쓰는 것이면 그렇다고 말하고, 그 일정으로 가는 길이 있다', (await texts(`${act(5)} .tag`)).join() === '함께 쓰는 것' && (await texts(`${act(5)} p.muted`)).join().includes('구성원에게도') && (await page.getAttribute(`${act(5)} .item-head a`, 'href')) === '/calendar?e=e7' && !(await texts(`${act(4)} .tag`)).length, JSON.stringify([await texts(`${act(5)} .tag`), await page.$$eval(`${act(5)} .item-head a`, (xs) => xs.map((x) => x.getAttribute('href')))]));
  step('여럿이면 한 줄에 하나씩 모두 보인다', (await texts(`${act(6)} .act-many li`)).join('|') === ['하나', '둘', '셋'].map((x) => `${x} · 할 날 ${day('2026-12-30')}`).join('|'), JSON.stringify(await texts(`${act(6)} .act-many li`)));
  step('지우는 일은 함께 없어지는 것까지 말한다', (await rows(7)).join('|') === '할 일: 이사|중요: 예|함께 지워지는 것: 상자, 열쇠', JSON.stringify(await rows(7)));
  const lines = (n) => page.$$eval(`${act(n)} .by-lines pre > *`, (xs) => xs.map((x) => `${x.localName}: ${x.textContent}`));
  step('노트를 고치는 일은 바뀌는 줄만 부호와 함께, 곁의 줄과 건너뛴 줄 수도 — 바뀐 자리는 짚는다', (await lines(8)).join('|') === 'span: 같은 줄 19개|span:   연산자의 영역을 먼저 정한다.|del: - 유계 연산자는 모든 곳에서 정의된다.|ins: + 유계 연산자는 조밀한 곳에서 정의되면 넓혀진다.|ins: + 넓힌 것은 하나뿐이다.|span:   |span: 같은 줄 40개|del: - 돌아가기: [[Hom]]|ins: + 돌아가기: [[Home]]' && (await texts(`${act(8)} mark`)).join('|') === '|e' && (await texts(`${act(8)} summary`)).join() === '내용 넣는 줄 3개, 빼는 줄 2개' && (await page.getAttribute(`${act(8)} .item-head a`, 'href')) === '/vault/v1/Ideas/Operators.md', JSON.stringify([await lines(8), await texts(`${act(8)} mark`), await texts(`${act(8)} summary`)]));
  step('새 노트의 긴 글은 접힌 채 몇 줄인지 말하고, 펴면 적힌 그대로다', (await rows(9)).join('|') === '자리: Ideas/긴 글.md|볼트: Research' && (await texts(`${act(9)} summary`)).join() === '내용 72줄' && !(await page.$(`${act(9)} .by-lines[open]`)) && (await page.$eval(`${act(9)} pre`, (x) => x.textContent)).startsWith('1번째 줄\n2번째 줄') && (await page.$eval(`${act(9)} .by-lines p`, (x) => x.textContent)) === '12줄 더 있음', JSON.stringify([await rows(9), await texts(`${act(9)} summary`)]));
  await shot('acts');
  await page.click(`${act(1)} button:text-is("이번만")`);
  await page.waitForSelector(`${act(1)}.decided`);
  await page.click(`${act(2)} button:text-is("이 앱은 앞으로 바로")`);
  await page.waitForSelector(`${act(2)}.decided`);
  await page.click(`${act(3)} button:text-is("거절")`);
  await page.waitForSelector(`${act(3)}.decided`);
  for (const [n, word] of [[4, '이번만'], [5, '이 앱은 함께 쓰는 것도 앞으로 바로'], [6, '거절'], [7, '이 앱은 앞으로 바로'], [8, '이번만'], [9, '이 앱은 앞으로 바로']]) {
    await page.click(`${act(n)} button:text-is("${word}")`);
    await page.waitForSelector(`${act(n)}.decided`);
  }
  step('이번만은 그 일만, 앞으로 바로는 그 앱의 그 일을 정한 뒤 승인한다', JSON.stringify(appr().decided) === '[["acts/act:app1",{"decision":"approve"}],["acting/wordgen",{"write":"yes"}],["acts/act:st1",{"decision":"approve"}],["acts/act:st2",{"decision":"reject"}],["acts/act:t1",{"decision":"approve"}],["acting/calendar",{"write":"yes","share":"yes"}],["acts/act:t2",{"decision":"approve"}],["acts/act:t3",{"decision":"reject"}],["acting/todo",{"remove":"yes"}],["acts/act:t4",{"decision":"approve"}],["acts/act:n1",{"decision":"approve"}],["acting/vault",{"write":"yes"}],["acts/act:n2",{"decision":"approve"}]]', JSON.stringify(appr().decided));
  step('낸 앱은 관리자의 승인이 남았음을 그 자리에서 말한다', (await texts(`${act(1)} > .actions`)).join().includes('관리자가 승인하면'), JSON.stringify(await texts(`${act(1)} > .actions`)));
  mock.of('vault').vaults()[0].path = '/data/tester/Vault/Research';  // the container dev mounts what it lies in
  await page.click('main .page-head nav.segs a:text-is("앱 맡기기")');
  await page.waitForSelector('main table.entrusted');
  const cell = (app, deed) => page.$eval(`main select[name="${app}.${deed}"]`, (el) => [el.value, [...el.options].map((o) => o.text).join('/')].join(' '));
  step('앱마다 읽기 · 쓰기 · 지우기를 고르고, 고르지 않은 것은 사이트의 처음 값이다', [await cell('site', 'write'), await cell('wordgen', 'read'), await cell('wordgen', 'write'), await cell('eq-sandbox', 'remove')].join('|') === 'ask 끔/물어보고/바로|no 끔/켬|yes 끔/물어보고/바로|ask 끔/물어보고/바로', JSON.stringify([await cell('site', 'write'), await cell('wordgen', 'read'), await cell('wordgen', 'write'), await cell('eq-sandbox', 'remove')]));
  step('모델이 손댈 것이 있는 앱만 표에 서고, 나머지는 아직이라고 말한다', (await page.$$eval('main tr[data-app]', (xs) => xs.map((x) => x.dataset.app))).join() === 'site,wordgen,eq-sandbox,calendar,todo,vault' && (await texts('main p.small.muted')).join().includes('게시판') && !(await texts('main p.small.muted')).join().includes('캘린더'), JSON.stringify(await texts('main p.small.muted')));
  step('함께 쓰는 것은 프로젝트의 것이 있는 앱에만 묻는다', (await cell('calendar', 'share')) === 'yes 끔/물어보고/바로' && (await cell('todo', 'share')) === 'ask 끔/물어보고/바로' && !(await page.$('main select[name="wordgen.share"]')) && !(await page.$('main select[name="site.share"]')));
  await page.selectOption('main select[name="wordgen.write"]', 'no');
  await sleep(200);
  step('고르면 곧바로 저장된다', appr().lets.wordgen.write === 'no', JSON.stringify(appr().lets));
  provoke(503);
  await page.selectOption('main select[name="eq-sandbox.write"]', 'no');
  await page.waitForSelector('.flash.toast');
  step('저장되지 않으면 고른 것이 되돌아가고 까닭을 말한다', (await cell('eq-sandbox', 'write')).startsWith('ask') && (await texts('.flash')).join().includes('저장할 수 없'), JSON.stringify([await cell('eq-sandbox', 'write'), await texts('.flash')]));
  provoke(0);
  // the folders an app's things lie in, that a container mounts: whether a model's commands may write there is a choice too
  await page.waitForSelector('main table.by-folder');
  const mounted = () => page.$$eval('main table.by-folder tbody tr', (xs) => xs.map((x) => [x.dataset.mount, x.cells[0].innerText.replace(/\s+/g, ' '), x.cells[1].textContent, x.querySelector('select').value].join(' / ')));
  step('폴더로 닿는 길: 노트가 있는 폴더를 붙인 컨테이너만, 지금 쓸 수 있는지와 함께', (await mounted()).join('|') === 'dev:/Vault / Research 노트 /data/tester/Vault / dev /Vault / ro', JSON.stringify(await mounted()));
  await page.selectOption('main table.by-folder select', 'rw');
  await sleep(200);
  const box = () => appr().containers.find((c) => c.name === 'dev').mounts.map((x) => `${x.target} ${x.rw}`).join();
  step('쓰기를 고르면 그 폴더만 바뀌고 컨테이너의 나머지는 그대로다', (await box()) === '/Workspace true,/Vault true' && appr().containers.find((c) => c.name === 'dev').units.length === 2, box());
  const held = appr().containers.find((c) => c.name === 'dev'), both = held.mounts;
  held.mounts = both.slice(0, 1);  // taken off on another screen meanwhile
  await page.selectOption('main table.by-folder select', 'ro');
  await sleep(200);
  step('그사이 떼어진 폴더는 다시 붙이지 않는다. 고른 것이 되돌아가고 까닭을 말한다', (await mounted())[0].endsWith('/ rw') && held.mounts.length === 1 && (await texts('.flash')).join().includes('이미 떼어졌'), JSON.stringify([await mounted(), await texts('.flash')]));
  held.mounts = both;
  await page.selectOption('main table.by-folder select', 'ro');
  await sleep(200);
  await shot('entrusted');
  appr().decided.length = 0;
  await open('/approvals', 'main .item');
  step('승인: 다른 페이지와 같은 머리 — 앱의 쪽들과 승인의 보기 셋', (await texts('main .page-head nav.tabs a[aria-current]')).join() === '승인' && (await views()).join() === '승인할 것,앱 맡기기,기능 기록', JSON.stringify([await texts('main .page-head nav.tabs a'), await views()]));
  step('승인: 첫 화면은 기다리는 것만 보인다 — 실행 · 넓어지는 권한 · 제안된 규칙', (await texts('main section h2')).map((x) => x.split(' i')[0]).join().startsWith('모델이 요청한 실행1,넓어지는 권한1,제안된 규칙1'), JSON.stringify(await texts('main section h2')));
  step('넓어지는 권한은 바뀌는 것만 견주어 보인다', (await texts('main section:nth-of-type(2) > .item > dl.kv dt')).join() === 'egress', JSON.stringify(await texts('main section:nth-of-type(2) dl.kv')));
  await page.click('main section:nth-of-type(2) .item > .actions button:text-is("승인")');
  await page.waitForSelector('main .item.decided');
  step('승인하면 그 자리에서 승인함이 된다', (await texts('main .item.decided > .actions')).join() === '승인함' && JSON.stringify(appr().decided[0]) === '["grants/policy/dev",{"version":3,"decision":"approve"}]', JSON.stringify(appr().decided));
  await page.click('main section:nth-of-type(3) .item > .actions button:text-is("거절")');
  await page.waitForFunction(() => document.querySelectorAll('main .item.decided').length === 2);
  step('규칙의 거절은 읽은 글의 해시와 함께 간다', JSON.stringify(appr().decided[1]) === '["rules/rv_basis",{"decision":"reject","seen":"abcdef123456"}]', JSON.stringify(appr().decided));
  await page.click('main a:text-is("키와 한도를 정해 승인")');
  await page.waitForSelector('main .route-row select');
  await page.fill('main input[name=max_agents]', '4');
  await page.click('main button:text-is("승인하고 시작")');
  await sleep(300);
  const sent = appr().decided[2];
  step('모델이 요청한 실행: 키 · 모델 · 역할과 한도를 정해 승인하면 그 실행으로 간다', sent?.[0] === 'runs/run:ask1' && sent[1].grant.max_agents === 4 && sent[1].grant.routes[0].key === 'anthropic/main' && sent[1].grant.routes[0].roles.length === 3 && page.url().includes('/agents/runs/run%3Aask1'), JSON.stringify([sent, page.url()]));
  await open('/approvals', 'main p.empty');
  step('다 정하면 기다리는 것이 없다고 말하고, 정책과 기록으로 이어진다', (await texts('main section .actions a')).join() === '컨테이너 3개,기능 기록 15개', JSON.stringify(await texts('main section')));
  // (m3b) the sandbox (/sandbox…, pages/sandbox.ts): containers, images, units, jobs, and what is still on the host (site-frame U57–U60)
  await page.click('main a:text-is("컨테이너 3개")');
  await page.waitForSelector('main .item');
  const heads = () => texts('main section > h2, main section > .section-head > h2');
  step('샌드박스: 컨테이너 · 사용량 · 이미지 · 기능 단위 · 작업이 제 메뉴다', page.url().endsWith('/sandbox') && (await views()).join() === '컨테이너,사용량,이미지,기능 단위,작업' && (await texts('main .page-head nav.tabs a[aria-current]')).join() === '샌드박스', JSON.stringify([page.url(), await views()]));
  step('호스트 위에 남은 것은 컨테이너와 섞이지 않고 옮길 것에 모인다', (await texts('main section:nth-of-type(1) .item-head > a')).join() === 'build,dev' && (await texts('main section:nth-of-type(2) .item-head > a')).join() === 'sci,sci-python' && (await heads())[1].startsWith('옮길 것2'), JSON.stringify(await texts('main .item-head > a')));
  step('승인을 기다리는 것이 있으면 그 화면으로 이어진다', (await texts('main p.flash')).join().includes('dev'), JSON.stringify(await texts('main p.flash')));
  await shot('sandbox-containers');
  // (m3c) the disk against its limit, on top of the sandbox's first page (shared/room.ts), and how much is used (src/use.ts)
  const disk = async () => [await page.$eval('main .room', (e) => e.dataset.full ?? ''), ...(await texts('main .room .room-left')), ...(await texts('main .room .meter-label'))].join('|');
  step('샌드박스의 첫 화면 맨 위에 디스크가 한도까지 얼마나 남았는지 선다', (await disk()) === '|25 GB 남음|39 GB / 64 GB · 61%' && (await page.$eval('main', (m) => [...m.children].findIndex((x) => x.classList.contains('room')) < [...m.children].findIndex((x) => x.classList.contains('section')))), await disk());
  for (const [held, want] of [[58, 'near|6 GB 남음|58 GB / 64 GB · 91%'], [70, 'over|6 GB 넘음|70 GB / 64 GB · 109%']]) {
    appr().use.held = held;
    await open('/sandbox', 'main .room .meter');
    step(`한도에 가까우면 경고가 되고, 넘으면 멈춘다고 말한다 (${held} GB)`, (await disk()) === want && (await texts('main .room')).join().includes(held > 64 ? '멈춥니다. 다 쓴 것' : '한도에 가깝습니다'), await disk());
    await shot(`sandbox-disk-${held}`);
  }
  await open('/agents/files', 'main table.files');
  step('파일 보기에도 같은 자리에 선다 — 작업 공간은 컨테이너의 한도로', (await disk()) === 'over|6 GB 넘음|70 GB / 64 GB · 109%' && (await page.$$eval('main .room a', (xs) => xs.map((x) => x.getAttribute('href')))).join() === '/sandbox/containers/dev,/sandbox/use', await disk());
  await shot('files-disk');
  await open('/agents/files/cccc000011112222', 'main table.files');
  step('컨테이너에 붙은 내 폴더는 그 폴더가 있는 디스크로', (await disk()) === '|380 GB 남음|120 GB / 500 GB · 24%', await disk());
  appr().use.held = 39;
  await open('/sandbox', 'main .room .meter');
  await page.click('main .page-head nav.segs a:text-is("사용량")');
  await page.waitForFunction(() => /재는 중/.test(document.querySelector('main section')?.textContent ?? ''));
  await page.waitForSelector('main table.use');
  step('사용량: 처음 잴 때는 재는 중이라 하고, 재고 나면 그 자리에 선다 — 큰 것부터, 오래 그대로인 것은 표시가 붙는다', (await texts('main table.use tbody td:first-child')).map((x) => x.trim()).join('|') === 'runs|notes.txt 7일 넘게 그대로', JSON.stringify(await texts('main table.use tbody td:first-child')));
  await page.waitForSelector('main table.running');
  step('지금 도는 작업은 쓰는 CPU 와 메모리가 한도와 함께 보인다', (await texts('main table.running .meter-label')).join('|') === '2.6 / 4|1.5 GB / 4 GB', JSON.stringify(await texts('main table.running .meter-label')));
  step('지난 7일은 컨테이너마다 센다. 한도를 넘은 것은 표시가 붙는다', (await texts('main table.use-days tbody tr:nth-child(1) td')).map((x) => x.trim()).join('|') === 'dev|312|4시간 13분|6시간 7분|3 GB / 8 GB|39 GB / 64 GB' && (await page.$$eval('main table.use-days td:last-child .meter', (ms) => ms.map((m) => m.dataset.tone ?? ''))).join() === ',bad', JSON.stringify(await texts('main table.use-days tbody td')));
  await shot('sandbox-use');
  await page.click('main table.use a:text-is("runs")');
  await page.waitForSelector('main .crumbs');
  await page.waitForSelector('main table.use a:text-is("r1")');
  step('폴더를 누르면 그 안을 다시 재어 보인다. 파일로 이어진다', page.url().endsWith('/sandbox/use?path=runs') && (await texts('main .crumbs')).join() === '/work / runs' && (await page.$eval('main p.muted a', (a) => a.getAttribute('href'))) === '/agents/files?path=runs', JSON.stringify([page.url(), await texts('main .crumbs')]));
  await open('/sandbox', 'main .item');
  await page.click('main .item-head a:has-text("dev")');
  await page.waitForSelector('main .mount-row');
  step('컨테이너는 제 페이지에 양식 · 폴더의 상태 · 이것을 쓰는 것이 있다', page.url().endsWith('/sandbox/containers/dev') && (await texts('main .mount-stands a')).join() === '파일 보기,파일 보기' && (await texts('main .used-by a')).join() === 'fsx', JSON.stringify(await texts('main .used-by li')));
  const askedOf = () => page.evaluate(() => [...document.querySelectorAll('main .policy-form :is(textarea, input:not([type=hidden]), select)[name]')].map((x) => (x.name === 'unit' ? `${x.checked ? '+' : ''}${x.value}` : x.name)).filter((x) => /^(commands|network|ports|\+?[a-z:]+[-a-z0-9]*@?\d*)$/.test(x) && !/^(description|image|egress|exec_work|source|target|rw|timeout|memory_mb|cpus|disk_mb|tmp_mb|concurrent)$/.test(x)).join());
  step('컨테이너에는 호스트의 명령 · 네트워크 · 포트를 묻지 않고, 그 이미지 위의 단위만 내놓는다', (await askedOf()) === '+tool-text@1,+node@2,ml-python,sys:fonts', await askedOf());
  await page.click('main .unit-row button:text-is("새 빌드 @2 로")');
  await page.fill('main input[name=timeout]', 'soon');
  provoke(400);
  await page.click('main .policy-form button:text-is("저장")');
  await page.waitForSelector('.toast.error');
  step('거절된 저장은 까닭을 말하고 적은 것을 남긴다', (await texts('.toast.error')).join().includes('숫자로') && (await page.inputValue('main input[name=timeout]')) === 'soon');
  provoke(0);
  await page.fill('main input[name=timeout]', '300');
  await page.check('main .unit-row input[value=ml-python]');
  await page.click('main button:text-is("폴더 추가")');
  await page.fill('main .mount-row:last-child [name=source]', '/data/tester/papers');
  await page.fill('main .mount-row:last-child [name=target]', '/Papers');
  await page.click('main .policy-form button:text-is("저장")');
  await page.waitForFunction(() => document.querySelector('main .policy-form [role=status]')?.textContent === '저장함');
  const dev = appr().containers.find((p) => p.name === 'dev');
  step('저장은 그 자리에서 말하고, 단위는 고른 빌드로, 폴더는 줄로 더한다', dev.timeout === '300' && dev.mounts.length === 3 && dev.mounts[2].target === '/Papers' && dev.units.join() === 'tool-text@2,node@2,ml-python@1' && !('commands' in dev), JSON.stringify(dev));
  await shot('sandbox-container');
  await open('/sandbox', 'main .item');
  await page.click('main a:text-is("이미지 위로 옮기기")');
  await page.waitForSelector('main .unit-row');
  step('옮기기: 이미지가 골라져 있고, 쓰던 단위는 그 이미지 위의 것으로, 없는 것은 다시 지을 것으로 말한다', (await page.inputValue('main select[name=image]')) === 'sys:ubuntu-26.04' && (await askedOf()).startsWith('+tool-text,node') && (await texts('main fieldset p.small a')).join() === 'sci-python', JSON.stringify([await askedOf(), await texts('main fieldset p.small')]));
  await page.click('main .policy-form button:text-is("옮기기")');
  await page.waitForFunction(() => document.querySelector('main .meta a')?.textContent === '컨테이너');
  const boxed = appr().containers.find((p) => p.name === 'sci');
  step('옮기면 컨테이너가 되고 호스트의 것은 남지 않는다', boxed.image === 'sys:ubuntu-26.04' && !boxed.host && boxed.units.join() === 'tool-text@2', JSON.stringify(boxed));
  await page.click('main .page-head a:text-is("기능 단위")');
  await page.waitForSelector('main .item');
  await page.waitForFunction(() => [...document.querySelectorAll('main [data-size]')].every((x) => x.textContent));
  step('기능 단위는 이미지별로 서고, 상태 · 크기 · 쓰는 컨테이너를 말한다', (await texts('main section .item-head > a')).join() === 'tool-text,node,ml-python,lean-438,sys:fonts' && (await texts('main .item:has(.item-head b:text-is("lean-438")) .tag')).join() === '짓는 중' && (await texts('main .item:has(.item-head b:text-is("tool-text")) p.small a')).join() === 'dev,sci', JSON.stringify(await texts('main section .item')));
  await shot('sandbox-units');
  await page.click('main .item-head a:has-text("ml-python")');
  await page.waitForSelector('main table.builds');
  step('단위는 담은 것 · 빌드 · 스크립트가 한 페이지다', (await heads()).join().startsWith('이 단위,담은 것') && (await texts('main ul.holds li')).join() === '/usr/local/lib/python3.14/dist-packages/torch,/etc/ld.so.cache 아래 것을 바꿈' && (await page.inputValue('main textarea[name=script]')) === 'mkdir -p /opt/ml-python\n', JSON.stringify([await heads(), await texts('main ul.holds li')]));
  await shot('sandbox-unit');
  await open('/sandbox/units/sci-python', 'main form#build');
  step('호스트 위에서 지은 것은 짓는 컨테이너를 골라 다시 짓는다', (await texts('main p.flash')).join().includes('호스트 위에서 지은') && (await texts('main select[name=container] option')).join() === 'build,dev,sci', JSON.stringify(await texts('main p.flash')));
  await page.click('main form#build button:text-is("새 빌드 짓기")');
  await page.waitForFunction(() => document.querySelector('main .meta .tag')?.textContent === '짓는 중');
  step('다시 지으면 짓는 중이 되고 그 작업으로 이어진다', (await texts('main p.flash a')).join() === '진행 보기' && appr().units.find((u) => u.name === 'sci-python').container === 'sci', JSON.stringify(await texts('main p.flash')));
  await page.click('main .page-head a:text-is("이미지")');
  await page.waitForSelector('main .item dl');
  step('이미지는 그 위에 선 컨테이너와 단위를 말한다', (await texts('main .item dd:nth-of-type(1) a')).join() === 'build,dev,sci', JSON.stringify(await texts('main .item dl')));
  await shot('sandbox-images');
  await page.click('main .page-head a:text-is("작업")');
  await page.waitForSelector('main table.jobs');
  step('작업은 명령이면 명령 줄로, 빌드면 단위의 이름으로 선다', (await texts('main table.jobs tbody td:first-child b')).join('|') === 'fsx|fsx|lean-438 짓기|$ cd RefHandbookMCP && git log -3', JSON.stringify(await texts('main table.jobs tbody td:first-child b')));
  await shot('sandbox-jobs');
  await page.click('main table.jobs tbody tr:last-child a');
  await page.waitForSelector('main pre');
  step('명령의 작업은 여러 줄이면 모두 보인다', (await texts('main pre')).join().includes('git status --short'), JSON.stringify(await texts('main pre')));
  for (const [was, now] of [['/approvals/policies', '/sandbox'], ['/approvals/policies/dev', '/sandbox/containers/dev'], ['/approvals/jobs', '/sandbox/jobs'], ['/approvals/new-policy', '/sandbox/new-container']]) {
    await open(was, 'main .page-head');
    await page.waitForFunction((to) => location.pathname === to, now).catch(() => {});
    step(`예전의 주소 ${was} 는 ${now} 로 간다`, new URL(page.url()).pathname === now, page.url());
  }
  await open('/sandbox/containers/dev', 'main .mount-row');
  await page.click('main .mount-stands a:text-is("파일 보기")');
  await page.waitForSelector('main table.files tbody tr');
  step('폴더에서 그 파일로 이어진다', page.url().includes('/agents/files/'), page.url());
  await page.click('main .meta a:text-is("dev")');
  await page.waitForSelector('main .mount-row');
  step('파일의 컨테이너 이름에서 그 컨테이너로 돌아온다', page.url().endsWith('/sandbox/containers/dev'), page.url());
  await page.click('main .used-by a:has-text("fsx")');
  await page.waitForSelector('main ol.history');
  step('기록은 설정 · 본문 · 이력이 한 페이지다', page.url().endsWith('/approvals/records/script/fsx') && (await texts('main section > h2')).join() === '설정,본문,이력2' && (await texts('main dl.kv a')).join() === 'dev', JSON.stringify(await texts('main section > h2')));
  await page.click('main .page-head button.more');
  await page.waitForSelector('.menu[role=menu]');
  step('기록의 ⋯: 이름 바꾸기 · 점검 · 폐기 예정 · 제거', JSON.stringify(await menuItems()) === '["이름 바꾸기…","지금 점검","폐기 예정으로…","은퇴시키기…"]', JSON.stringify(await menuItems()));
  await pick('폐기 예정으로…');
  await page.fill('dialog[open] input', '새 것이 있다');
  await page.keyboard.press('Enter');
  await page.waitForSelector('main .meta .tag.bad');
  step('폐기 예정으로 두면 까닭이 그 페이지에 선다', (await texts('main > p.flash')).join().includes('새 것이 있다'), JSON.stringify(await texts('main > p.flash')));
  await open('/approvals/records', 'main table.records');
  await page.fill('main input[type=search]', 'tool-text');
  step('기록을 찾고 갈래로 좁힌다', (await texts('main table.records tbody a b')).join() === 'tool-text' && page.url().includes('q=tool-text'), page.url());
  await page.fill('main input[type=search]', '');
  await page.click('main .segs button:has-text("은퇴")');
  step('은퇴한 기록은 제 갈래에 있고, 대신한 것으로 이어진다', (await texts('main table.records tbody a')).join() === 'old-probe,대체: fsx', JSON.stringify(await texts('main table.records tbody a')));
  await open('/sandbox/jobs', 'main table.jobs');
  // a table's day head (R38): in its own row — not pushed down over the row under it —, on the table's ground, its word where
  // every cell's begins; a table in a box that scrolls sideways is not stuck to the window (local-inference: the runs' table, 2027-01-02)
  const dayRow = await page.evaluate(() => {
    const tr = document.querySelector('main table.jobs tbody tr.dated-head'), td = tr?.firstElementChild, next = tr?.nextElementSibling?.firstElementChild;
    if (!tr || !td || !next) return null;
    const a = tr.getBoundingClientRect(), b = td.getBoundingClientRect(), c = next.getBoundingClientRect(), ground = (e) => { for (; e; e = e.parentElement) { const x = getComputedStyle(e).backgroundColor; if (x !== 'rgba(0, 0, 0, 0)' && x !== 'transparent') return x; } return ''; };
    return { shift: Math.round(b.top - a.top), over: Math.round(b.bottom - c.top), own: ground(td), under: ground(next), pad: getComputedStyle(td).paddingLeft, padNext: getComputedStyle(next).paddingLeft };
  });
  step('표의 날짜 머리는 제 줄에 서고(밀려 다음 줄 위에 겹치지 않는다), 표의 바탕 위에 있으며, 글은 다른 칸과 같은 데서 시작한다 (R38)',
    !!dayRow && Math.abs(dayRow.shift) <= 1 && dayRow.over <= 1 && dayRow.own === dayRow.under && dayRow.pad === dayRow.padNext, JSON.stringify(dayRow));
  await page.click('main table.jobs tbody tr:not(.dated-head) a');
  await page.waitForSelector('main pre');
  step('작업을 누르면 그 출력 · 스크립트 · 기다리는 계획으로 이어진다', page.url().endsWith('/sandbox/jobs/job%3Aaa11') && (await texts('main pre')).join().includes('db494a2') && (await texts('main dl a')).join() === 'fsx,dev,끝나면 결과를 읽는다', JSON.stringify(await texts('main dl a')));
  await open('/approvals#policy-dev', 'main .mount-row');
  step('예전의 정책 자리(#policy-…)도 그 컨테이너로 간다', page.url().endsWith('/sandbox/containers/dev'), page.url());
  // a run's branches (agents/branches.py): what became of each repository of its read-write mounts
  handbookMock.slowPlaces(1500);
  const r0 = Date.now();
  await page.goto(`${BASE}/agents/runs/run:b1`);
  await page.waitForSelector('ul.branches', { timeout: 4000 });
  const runAt = Date.now() - r0;
  step('실행 화면이 저장소의 자리(1.5s 지연)를 기다리지 않는다', runAt < 1200 && !(await page.$('ul.branches a')), `${runAt}ms`);
  await page.waitForSelector('ul.branches a', { timeout: 4000 });
  step('자리가 오면 저장소의 경로가 그 폴더로 가는 링크가 된다', (await page.$$eval('ul.branches a', (as) => as.map((x) => x.getAttribute('href'))))[0].startsWith('/agents/files/'));
  handbookMock.slowPlaces(0);
  const brs = await page.$$eval('ul.branches li', (ls) => ls.map((l) => [l.querySelector('code').textContent, l.querySelector('.tag').textContent, l.querySelector('pre') ? l.querySelector('pre').textContent : '']));
  step('실행 페이지가 고친 저장소마다 어디에 합쳐졌는지, 남았으면 까닭과 합치는 법을 말한다; 고치지 않은 것은 수만', (await texts('main section h2')).some((x) => x.startsWith('고친 저장소'))
    && JSON.stringify(brs) === JSON.stringify([['/Workspace/RefHandbookMCP', 'dev에 합쳐짐', ''], ['/Workspace/NNG-lean', '합치지 않고 남김', 'README.md']])
    && (await page.textContent('ul.branches')).includes('git merge run/b1') && (await page.textContent('main')).includes('열었지만 고치지 않은 저장소 1개'), JSON.stringify(brs));
  await shot('agents-run-branches');
  const live = await ctx.newPage();
  let checks = 0;
  await live.route(url => decodeURIComponent(url.pathname) === '/agents/api/v1/runs/run:live', route => {
    checks++;
    return route.fulfill({ json: { id: 'run:live', title: 'Live', phase: 'running', state: checks > 1 ? 'closed' : 'open',
      goal: 'work', requested_by: 'user', usage: { input: checks, output: 0, cache_read: 0 }, tree: [], board: [],
      recipe: { input: 'work', title: '', grant: {}, flow: null } } });
  });
  await on(live).open('/agents/runs/run:live', 'input[name=name]');
  await live.fill('input[name=name]', 'draft-preset');
  await live.waitForFunction(() => document.querySelector('main').textContent.includes('입력 2'));
  step('실행 상태가 자동 갱신돼도 프리셋 입력과 초점을 지킨다',
    (await live.inputValue('input[name=name]')) === 'draft-preset'
    && await live.$eval('input[name=name]', el => el === document.activeElement));
  await live.close();

  const copyPage = await ctx.newPage();
  await copyPage.addInitScript(() => Object.defineProperty(navigator, 'clipboard', { value: undefined }));
  await on(copyPage).open('/vault/v1/Home.md', '.note-body');
  await copyPage.click('.page-head .head-tools button.more');
  await on(copyPage).pick('경로');
  await copyPage.waitForSelector('dialog[open] textarea');
  step('클립보드가 없어도 경로를 직접 복사할 수 있고 가짜 성공을 표시하지 않는다',
    await copyPage.$eval('dialog[open] textarea', field => field.value.length > 0 && field.selectionEnd === field.value.length)
    && !(await copyPage.$('.toast.ok')));
  await copyPage.close();

  const journey = await ctx.newPage();
  await on(journey).open('/calendar?v=week', '.cal-nav');
  let fetches = 0, releaseOld;
  const old = new Promise(resolve => { releaseOld = resolve; });
  await journey.route('**/calendar/api/v1/events?*', async route => {
    const n = ++fetches;
    const start = new Date(new URL(route.request().url()).searchParams.get('from'));
    start.setUTCDate(start.getUTCDate() + 3);
    const end = new Date(start.getTime() + 3600000);
    if (n === 1) await old;
    await route.fulfill({ json: { events: [{ id: 'race-' + n, cal: 'u-1', start: start.toISOString(), end: end.toISOString(),
      summary: 'Fetch ' + n, allday: false }] } });
  });
  const next = journey.locator('.cal-nav button').filter({ hasText: '›' });
  await next.click();
  await next.click();
  await journey.waitForSelector('.wk :text-is("Fetch 2")');
  releaseOld();
  await journey.waitForLoadState('networkidle');
  step('캘린더의 느린 이전 응답이 최신 화면을 덮지 않는다', (await journey.locator('.wk :text-is("Fetch 2")').count()) > 0);
  await journey.close();
}, { width: 1100, height: 820, apps: ['refhandbook'] });
