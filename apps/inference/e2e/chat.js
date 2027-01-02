// The chat (docs/inference.md §5) in Chromium, before the mock site and a mock inference server (site.js): a conversation —
// sent with Enter, answered as it streams, kept in the person's store with its history and its session; a new one, and back
// by its name; the settings in the next request; a stop; a server that cannot be reached, said under the turn with a retry;
// an answer answered again and a turn written again, each a version gone back to, and a new chat from a turn; rename and
// delete from the list's menu; an Enter that ends a composition; the phone's list. Then on a key: the model
// picked in the head, a turn answered by a run of the agents and followed, stopped, left and come back to, refused, failed;
// a host with no inference server. Then a long one: what is sent
// is seen, and its answer; a reader gone back up stays there. Then what is so because the app is built and published by
// itself: its own style, never off between two of its pages, and gone after them.
const { run } = require('../../../web/e2e/kit');
const { state: server } = require('./site');

run('chat', async ({ page, step, open, texts, box, menuOf, pick, shot, sleep, provoke, mock }) => {
  const shown = async (sel) => page.$eval(sel, (b) => getComputedStyle(b).display !== 'none');
  const settled = (n) => page.waitForFunction((k) => document.querySelectorAll('.chat-turn').length === k && !document.querySelector('.chat-turn[aria-busy]')
    && !!document.querySelector('.chat-compose button[type=submit]:not([hidden])'), n);
  await open('/chat', '.chat .chat-compose textarea');
  await page.waitForFunction(() => document.querySelector('.chat-head select.chat-model')?.selectedOptions[0]?.textContent === 'gemma-test');
  step('빈 계정의 대화: 목록이 비었다고 말하고, 머리에 추론서버의 모델이 선다',
    (await texts('.chat-list li')).join() === '아직 대화가 없습니다.' && (await texts('.chat-head h2')).join() === '새 대화'
      && (await texts('.chat-log li')).join().includes('gemma-test'), JSON.stringify(await texts('.chat-log li')));
  await page.fill('.chat-compose textarea', '안녕');
  await page.press('.chat-compose textarea', 'Enter');
  await settled(2);
  await sleep(300);
  const chats1 = mock.get('inference', 'chats');
  const id1 = chats1 && chats1.list[0] && chats1.list[0].id;
  const c1 = id1 && mock.get('inference', `c.${id1}`);
  const asked1 = server.asked[0] || {};
  step('Enter 로 보낸 말에 답이 오는 대로 그려지고(마크다운, 수식), 대화가 저장소에 남고 주소가 그 대화다; 답이 끝나면 보내기만 보인다',
    !!c1 && c1.messages.length === 2 && c1.messages[1].content.startsWith('**받은 말**: 안녕') && new URL(page.url()).pathname === `/chat/${id1}`
      && (await texts('.chat-list li a')).join() === '안녕' && (await texts('.chat-head h2')).join() === '안녕'
      && !!(await page.$('.chat-turn[data-role=assistant] .note-body strong')) && !!(await page.$('.chat-turn[data-role=assistant] .note-body li'))
      && !!(await page.$('.chat-turn[data-role=assistant] .note-body .katex'))
      && await shown('.chat-compose button[type=submit]') && !(await shown('.chat-compose button:text-is("멈추기")')), JSON.stringify({ c1, url: page.url() }));
  step('요청은 스트리밍이고, 대화 id 를 session 으로, 처음의 말을 messages 로, 서버의 모델을 model 로 싣는다',
    asked1.stream === true && asked1.session === id1 && JSON.stringify(asked1.messages) === '[{"role":"user","content":"안녕"}]' && asked1.model === 'gemma-test', JSON.stringify(asked1));
  await shot('answered');
  await page.fill('.chat-compose textarea', '둘째 말');
  await page.click('.chat-compose button[type=submit]');
  await settled(4);
  const asked2 = server.asked[1] || { messages: [] };
  step('다음 요청은 앞의 차례(내 말 · 답)를 그대로 싣는다',
    asked2.messages.length === 3 && asked2.messages[1].role === 'assistant' && asked2.messages[2].content === '둘째 말' && asked2.session === id1,
    JSON.stringify(asked2.messages.map((x) => x.role)));
  await page.click('.page-head button:text-is("새 대화")');
  await page.waitForFunction(() => location.pathname === '/chat' && document.querySelector('.chat-head h2')?.textContent === '새 대화');
  const emptyLog = (await texts('.chat-log li')).join();
  await page.click(`.chat-list li a[href="/chat/${id1}"]`);
  await page.waitForFunction((id) => location.pathname === `/chat/${id}` && document.querySelectorAll('.chat-turn').length === 4, id1);
  step('새 대화는 빈 대화이고, 목록의 이름이 앞의 대화를 그 차례들과 함께 연다',
    emptyLog.includes('말을 걸어 보세요') && (await texts('.chat-list li.current a')).join() === '안녕', emptyLog);
  await page.click('.chat-head button:text-is("설정…")');
  await page.waitForSelector('dialog[open] textarea[name=system]');
  await page.fill('dialog[open] textarea[name=system]', '- 한 줄\n'.repeat(12));
  const sheet = await page.$eval('dialog[open]', (d) => {
    const r = (el) => el.getBoundingClientRect(), form = d.querySelector('form'), ta = d.querySelector('textarea[name=system]');
    const nums = [...d.querySelectorAll('input[type=number]')].map((x) => Math.round(r(x).top));
    return { dialog: Math.round(r(d).width), form: Math.round(r(form).width), ta: Math.round(r(ta).width), high: Math.round(r(ta).height),
             under: nums.every((y) => y > r(ta).bottom), row: new Set(nums).size === 1 };
  });
  step('설정 창은 시스템 지시를 창의 폭 그대로 쓰고(넓어진 창), 쓴 만큼 높아지며, 숫자 셋은 그 아래 한 줄에 선다; 이 사이트의 모델이 답하면 실행의 한도 · 안전 설정은 없다',
    !(await page.$('dialog[open] input[name=run-steps], dialog[open] select[name^=safety-]')) && sheet.dialog >= 640 && sheet.ta >= sheet.form - 2 && sheet.high > 200 && sheet.under && sheet.row, JSON.stringify(sheet));
  await shot('settings');
  await page.fill('dialog[open] textarea[name=system]', '짧게 답하세요.');
  await page.fill('dialog[open] input[name=temperature]', '0.3');
  await page.click('dialog[open] button[type=submit]');
  await page.waitForFunction(() => !document.querySelector('dialog[open]'));
  await page.fill('.chat-compose textarea', '셋째');
  await page.press('.chat-compose textarea', 'Enter');
  await settled(6);
  const asked3 = server.asked[2] || { messages: [] };
  step('설정의 시스템 지시와 온도가 다음 요청에 실리고, 비운 칸은 보내지 않는다; 설정은 대화와 새 대화의 기본으로 남는다',
    asked3.messages[0] && asked3.messages[0].role === 'system' && asked3.messages[0].content === '짧게 답하세요.' && asked3.temperature === 0.3
      && !('top_p' in asked3) && !('max_tokens' in asked3) && mock.get('inference', 'settings').temperature === 0.3
      && mock.get('inference', `c.${id1}`).settings.system === '짧게 답하세요.', JSON.stringify(asked3));
  server.mode = 'slow';
  await page.fill('.chat-compose textarea', '천천히');
  await page.press('.chat-compose textarea', 'Enter');
  await page.waitForSelector('.chat-compose button:text-is("멈추기"):not([hidden])');
  const busyShown = !!(await page.$('.chat-turn[aria-busy=true]')) && !(await shown('.chat-compose button[type=submit]'));
  await page.click('.chat-compose button:text-is("멈추기")');
  await settled(7);
  const c4 = mock.get('inference', `c.${id1}`);
  step('답을 받는 동안은 멈추기만 보이고, 멈추기는 요청을 끊고 쓰는 칸을 돌려주며, 보낸 말은 남는다',
    busyShown && c4.messages[c4.messages.length - 1].content === '천천히' && c4.messages[c4.messages.length - 1].role === 'user', JSON.stringify(c4.messages.slice(-2)));
  server.mode = 'down';
  provoke(502);
  await page.fill('.chat-compose textarea', '닿지 않는 때');
  await page.press('.chat-compose textarea', 'Enter');
  await page.waitForSelector('.chat-turn[data-role=user] .reason');
  const said = (await texts('.chat-turn[data-role=user] .reason')).pop() || '';
  server.mode = 'ok';
  await page.click('.chat-turn[data-role=user] button:text-is("다시 시도")');
  await settled(9);
  provoke(0);
  const c5 = mock.get('inference', `c.${id1}`);
  step('추론서버에 닿지 않으면 그 차례 아래에 까닭과 다시 시도가 서고, 다시 시도가 그 말에 답을 받는다',
    said.includes('추론서버에 닿지 않습니다') && c5.messages[c5.messages.length - 1].role === 'assistant'
      && c5.messages[c5.messages.length - 2].content === '닿지 않는 때' && !c5.messages.some((x) => x.error) && !(await page.$('.chat-turn .reason')), said);

  // versions (docs/inference.md §3): an answer answered again, a turn written again, each a version kept under its turn;
  // a new chat from a turn
  const ver = (i) => page.$eval(`.chat-turn[data-at="${i}"] .chat-ver > span`, (e) => e.textContent).catch(() => '');
  const userOf = (q) => JSON.stringify((q.messages || []).filter((x) => x.role !== 'system'));
  const before9 = server.asked[server.asked.length - 1];
  await page.click('.chat-turn[data-at="8"] .chat-acts button:text-is("다시 생성")');
  await page.waitForFunction(() => document.querySelector('.chat-turn[data-at="8"] .chat-ver > span')?.textContent === '2/2');
  await settled(9);
  const again = server.asked[server.asked.length - 1];
  const c6 = mock.get('inference', `c.${id1}`);
  step('다시 생성은 같은 차례들로 다시 묻고, 새 답이 2/2 로 서며 앞의 답은 그 아래 판으로 남는다',
    again !== before9 && userOf(again) === userOf(before9) && c6.messages.length === 9 && c6.messages[8].alts?.length === 1 && c6.messages[8].ver === 1,
    JSON.stringify({ ver: c6.messages[8].ver, alts: c6.messages[8].alts?.length }));
  await page.click('.chat-turn[data-at="8"] .chat-ver button[aria-label="앞 판"]');
  await page.waitForFunction(() => document.querySelector('.chat-turn[data-at="8"] .chat-ver > span')?.textContent === '1/2');
  await sleep(200);
  step('‹ 로 앞의 답이 다시 보이고 그 판이 저장소에 남는다', mock.get('inference', `c.${id1}`).messages[8].ver === 0);
  server.mode = 'down';
  provoke(502);
  await page.click('.chat-turn[data-at="8"] .chat-acts button:text-is("다시 생성")');
  await page.waitForSelector('.toast, [role=alert]', { timeout: 5000 }).catch(() => null);
  await settled(9);
  server.mode = 'ok';
  provoke(0);
  const c6b = mock.get('inference', `c.${id1}`);
  step('다시 생성이 아무것도 받지 못하면 그 앞에 보이던 답이 다시 보이고(판은 늘지 않는다), 내 말에 오류가 붙지 않는다',
    (await ver(8)) === '1/2' && c6b.messages[8].ver === 0 && c6b.messages[8].alts?.length === 1 && !c6b.messages[7].error && !(await page.$('.chat-turn .reason')),
    JSON.stringify({ ver: await ver(8), v: c6b.messages[8].ver, alts: c6b.messages[8].alts?.length, err: c6b.messages[7].error }));
  const n9 = server.asked.length;
  await page.click('.chat-turn[data-at="0"] .chat-acts button:text-is("편집")');
  await page.waitForSelector('.chat-turn[data-at="0"] .chat-edit textarea');
  const editing = await page.$eval('.chat-turn[data-at="0"] .chat-edit textarea', (b) => b.value);
  await page.press('.chat-turn[data-at="0"] .chat-edit textarea', 'Escape');
  await sleep(200);
  const left9 = !(await page.$('.chat-edit')) && server.asked.length === n9 && (await page.$$('.chat-turn')).length === 9;
  await page.click('.chat-turn[data-at="0"] .chat-acts button:text-is("편집")');
  await page.waitForSelector('.chat-turn[data-at="0"] .chat-edit textarea');
  await page.fill('.chat-turn[data-at="0"] .chat-edit textarea', '안녕!');
  await shot('editing');
  await page.press('.chat-turn[data-at="0"] .chat-edit textarea', 'Enter');
  await page.waitForFunction(() => document.querySelector('.chat-turn[data-at="0"] .chat-ver > span')?.textContent === '2/2');
  await settled(2);
  const edited = server.asked[server.asked.length - 1];
  const c7 = mock.get('inference', `c.${id1}`);
  step('편집은 그 말을 제자리에서 다시 쓰게 하고(Esc 는 그대로 둔다), 보내면 거기서부터 새 판이 되어 고친 말만 묻는다; 앞의 판은 뒤의 판들과 함께 남는다',
    editing === '안녕' && left9 && userOf(edited) === '[{"role":"user","content":"안녕!"}]' && c7.messages.length === 2
      && c7.messages[0].alts?.[0]?.length === 9 && c7.messages[0].alts[0][8].alts?.length === 1, JSON.stringify({ editing, left9, asked: userOf(edited), n: c7.messages.length }));
  await page.click('.chat-turn[data-at="0"] .chat-ver button[aria-label="앞 판"]');
  await settled(9);
  step('첫 말의 ‹ 가 편집 전의 대화 전체로, 그 안의 판(1/2)까지 그대로 돌아간다', (await ver(0)) === '1/2' && (await ver(8)) === '1/2', `${await ver(0)} ${await ver(8)}`);
  await shot('versions');
  await page.click('.chat-turn[data-at="1"] .chat-acts button:text-is("여기서 새 대화로")');
  await page.waitForFunction((id) => location.pathname !== `/chat/${id}` && document.querySelectorAll('.chat-turn').length === 2, id1);
  const idB = new URL(page.url()).pathname.split('/').pop();
  const cB = mock.get('inference', `c.${idB}`);
  step('여기서 새 대화로는 그 차례까지의 대화를 새 대화로 열고(판 없이), 설정을 받는다; 앞의 대화는 그대로다',
    !!cB && cB.title === '안녕 · 갈래' && cB.messages.length === 2 && !cB.messages.some((x) => x.alts) && cB.settings.system === '짧게 답하세요.'
      && (await texts('.chat-head h2')).join() === '안녕 · 갈래' && mock.get('inference', `c.${id1}`).messages.length === 9, JSON.stringify(cB && { t: cB.title, n: cB.messages.length }));
  await menuOf(`.chat-list li[data-chat="${idB}"]`);
  await pick('지우기…');
  await page.waitForSelector('dialog[open] button[type=submit].danger');
  await page.click('dialog[open] button[type=submit].danger');
  await page.waitForFunction(() => location.pathname === '/chat');
  await page.click(`.chat-list li a[href="/chat/${id1}"]`);
  await page.waitForFunction((id) => location.pathname === `/chat/${id}` && document.querySelectorAll('.chat-turn').length === 9, id1);
  await menuOf(`.chat-list li[data-chat="${id1}"]`);
  await pick('이름 바꾸기…');
  await page.waitForSelector('dialog[open] input[name=title]');
  await page.fill('dialog[open] input[name=title]', '첫 대화');
  await page.click('dialog[open] button[type=submit]');
  await page.waitForFunction(() => document.querySelector('.chat-head h2')?.textContent === '첫 대화');
  step('목록의 메뉴로 바꾼 이름이 목록 · 머리 · 저장소에 선다',
    (await texts('.chat-list li a')).includes('첫 대화') && mock.get('inference', `c.${id1}`).title === '첫 대화'
      && mock.get('inference', 'chats').list.find((x) => x.id === id1).title === '첫 대화');
  await page.fill('.chat-compose textarea', '조합');
  const n8 = server.asked.length;
  await page.$eval('.chat-compose textarea', (el) => el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', isComposing: true, bubbles: true, cancelable: true })));
  await sleep(300);
  step('한글을 조합하는 중의 Enter 는 보내지 않는다',
    server.asked.length === n8 && (await page.$eval('.chat-compose textarea', (el) => el.value)) === '조합');
  await page.fill('.chat-compose textarea', '');
  await page.setViewportSize({ width: 390, height: 844 });
  await sleep(300);
  const shut8 = await page.$eval('.chat-side', (s) => getComputedStyle(s).display === 'none');
  await page.click('.beside-toggle');
  const open8 = await page.$eval('.chat-side', (s) => { const r = s.getBoundingClientRect(); return getComputedStyle(s).display !== 'none' && r.top >= document.querySelector('.beside-toggle').getBoundingClientRect().bottom && r.bottom <= innerHeight; });
  step('폰 폭에서는 대화가 먼저이고, 목록을 누르면 대화 목록이 그 위에 겹쳐 열린다(대화를 내려 둔 채로도)', shut8 && open8, JSON.stringify({ shut8, open8, y: await page.evaluate(() => scrollY) }));
  await shot('phone');
  await page.setViewportSize({ width: 1280, height: 860 });
  await menuOf(`.chat-list li[data-chat="${id1}"]`);
  await pick('지우기…');
  await page.waitForSelector('dialog[open] button[type=submit].danger');
  await page.click('dialog[open] button[type=submit].danger');
  await page.waitForFunction(() => location.pathname === '/chat');
  await sleep(300);
  step('지운 대화는 목록과 저장소에서 빠지고 새 대화로 간다',
    !mock.get('inference', 'chats').list.some((x) => x.id === id1) && mock.get('inference', `c.${id1}`) === undefined
      && (await texts('.chat-list li')).join() === '아직 대화가 없습니다.', JSON.stringify(mock.get('inference', 'chats')));

  // on a key (docs/inference.md §6): a run of the agents with one block on the key's model, followed till it hands in
  const model = () => page.$eval('.chat-head select.chat-model', (s) => s.selectedOptions[0]?.textContent);
  await page.waitForFunction(() => document.querySelectorAll('.chat-head select.chat-model optgroup').length === 3);
  const groups = await page.$$eval('.chat-head select.chat-model optgroup', (gs) => gs.map((g) => [g.label, [...g.children].map((o) => o.textContent)]));
  step('머리의 고르개에 이 사이트의 모델과 내 키마다 그 모델들이 서고, 고른 것이 없으면 이 사이트의 것이 답한다',
    JSON.stringify(groups) === JSON.stringify([['이 사이트', ['gemma-test']], ['anthropic · main', ['claude-x', 'claude-y']], ['gemini · main', ['gemini-flash', 'gemini-pro', 'gemini-tiny']]])
      && (await model()) === 'gemma-test', JSON.stringify(groups));
  await page.selectOption('.chat-head select.chat-model', { label: 'gemini-pro' });
  await page.waitForFunction(() => document.querySelector('.chat-log li')?.textContent.includes('gemini-pro'));
  const asked0 = server.asked.length;
  await page.fill('.chat-compose textarea', '핸드북에서 찾아 줘');
  await page.press('.chat-compose textarea', 'Enter');
  await page.waitForSelector('.chat-turn[data-run][aria-busy] .chat-run-state');
  const progress = (await texts('.chat-turn[data-run] .chat-run-state')).join();
  const pickerBusy = await page.$eval('.chat-head select.chat-model', (s) => s.disabled);
  await settled(2);
  await sleep(200);
  const run1 = server.runs[0] || { body: { flow: { steps: [{}] }, goal: '' } };
  const idK = new URL(page.url()).pathname.split('/').pop();
  const cK = mock.get('inference', `c.${idK}`) || { messages: [{}, {}], settings: {} };
  const block = run1.body.flow.steps[0];
  step('키의 모델로 보낸 말은 그 키 · 모델의 블록 하나인 실행이 되고(대화의 시스템 지시와 차례는 goal 에), 추론서버에는 가지 않는다',
    server.asked.length === asked0 && run1.body.flow.steps.length === 1 && block.key === 'gemini/main' && block.model === 'gemini-pro' && block.team === false
      && run1.body.goal.startsWith("The user's instruction for this conversation:\n짧게 답하세요.") && run1.body.goal.endsWith('<user>\n핸드북에서 찾아 줘\n</user>')
      && run1.body.title === '대화: 핸드북에서 찾아 줘', JSON.stringify(run1.body));
  step('실행이 도는 동안 답 자리에 그 진행이 서고 고르개는 잠긴다; 끝나면 넘긴 글이 답으로 그려지고(마크다운), 쓴 모델과 실행이 그 차례에 남는다',
    /실행을 기다리는 중|답을 쓰는 중|· 모델 차례 \d/.test(progress) && pickerBusy && cK.messages[1].content.startsWith('**받은 말**: 핸드북에서 찾아 줘')
      && cK.messages[1].by === 'gemini-pro' && cK.messages[1].run === run1.id && !cK.messages[1].pending
      && (await texts('.chat-turn[data-role=assistant] .chat-who > span:first-child')).join() === 'gemini-pro' && !!(await page.$('.chat-turn[data-role=assistant] .note-body strong'))
      && !!(await page.$(`.chat-turn[data-run="${run1.id}"] a[href="/agents/runs/${encodeURIComponent(run1.id)}"]`))
      && !(await page.$eval('.chat-head select.chat-model', (s) => s.disabled)), JSON.stringify({ progress, m: cK.messages }));
  step('키로 답하는 실행의 블록은 핸드북 세션을 연다: 첫 차례는 새 대화로 내 말을 intake 에 싣고, 실행이 연 세션이 그 대화에 남는다',
    JSON.stringify(block.handbook) === '{"said":"핸드북에서 찾아 줘"}' && cK.session === run1.session && /^S\d+-[0-9a-f]{6}$/.test(cK.session || ''),
    JSON.stringify({ handbook: block.handbook, session: cK.session }));
  step('고른 모델은 그 대화의 설정과 새 대화의 기본으로 남는다',
    cK.settings.on?.key === 'gemini/main' && cK.settings.on.model === 'gemini-pro' && mock.get('inference', 'settings').on?.model === 'gemini-pro', JSON.stringify(cK.settings));
  await shot('on-a-key');
  server.runMode = 'slow';
  await page.fill('.chat-compose textarea', '오래 걸리는 것');
  await page.press('.chat-compose textarea', 'Enter');
  await page.waitForSelector('.chat-turn[data-run][aria-busy] .chat-run-state');
  await page.click('.chat-compose button:text-is("멈추기")');
  await settled(3);
  await sleep(200);
  const run2 = server.runs[1] || {};
  const cK2 = mock.get('inference', `c.${idK}`);
  step('다음 차례는 그 대화의 세션에서 이어 간다(실행의 블록이 앞 세션과 이번 말을 싣는다)',
    run2.body?.flow?.steps?.[0]?.handbook?.session === run1.session && run2.body.flow.steps[0].handbook.said === '오래 걸리는 것',
    JSON.stringify(run2.body?.flow?.steps?.[0]?.handbook));
  step('키의 답을 멈추면 그 실행을 취소하고 쓰는 칸을 돌려주며, 보낸 말은 남는다',
    run2.cancelled === true && cK2.messages.length === 3 && cK2.messages[2].content === '오래 걸리는 것' && await shown('.chat-compose button[type=submit]'), JSON.stringify(cK2.messages.slice(-1)));
  await page.fill('.chat-compose textarea', '떠났다 돌아오기');
  await page.press('.chat-compose textarea', 'Enter');
  await page.waitForSelector('.chat-turn[data-run][aria-busy] .chat-run-state');
  await sleep(300);
  await page.click('.page-head button:text-is("새 대화")');
  await page.waitForFunction(() => location.pathname === '/chat' && document.querySelector('.chat-head h2')?.textContent === '새 대화');
  await sleep(2500);  // the page that was left looks at the run once more, and lets it go
  const run3 = server.runs[2] || {};
  const left3 = mock.get('inference', `c.${idK}`).messages.slice(-1)[0];
  run3.mode = 'done';
  await page.click(`.chat-list li a[href="/chat/${idK}"]`);
  await settled(5);
  await sleep(200);
  const cK3 = mock.get('inference', `c.${idK}`);
  step('실행이 도는 중에 페이지를 떠나도 실행은 이어지고(취소하지 않는다) 답은 그것을 기다린다; 그 대화를 다시 열면 실행을 따라가 답을 받는다',
    left3.pending === true && left3.run === run3.id && !run3.cancelled && cK3.messages[4].content.startsWith('**받은 말**: 떠났다 돌아오기') && !cK3.messages[4].pending,
    JSON.stringify({ left3, run3: { ...run3, body: undefined }, last: cK3.messages[4] }));
  server.runMode = 'refused';
  provoke(400);
  await page.fill('.chat-compose textarea', '없는 키로');
  await page.press('.chat-compose textarea', 'Enter');
  await page.waitForSelector('.chat-turn[data-role=user] .reason');
  const refused = (await texts('.chat-turn[data-role=user] .reason')).pop() || '';
  provoke(0);
  server.runMode = 'failed';
  await page.click('.chat-turn[data-role=user] button:text-is("다시 시도")');
  await page.waitForFunction(() => document.querySelector('.chat-turn[data-role=user]:last-of-type .reason')?.textContent.includes('실행이 실패했습니다'));
  const failedSaid = (await texts('.chat-turn[data-role=user] .reason')).pop() || '';
  server.runMode = 'done';
  await page.click('.chat-turn[data-role=user] button:text-is("다시 시도")');
  await settled(7);
  const cK4 = mock.get('inference', `c.${idK}`);
  step('실행을 시작하지 못하면(서버의 말) 또는 실행이 실패하면 그 차례 아래에 까닭과 다시 시도가 서고, 다시 시도가 그 말에 답을 받는다',
    refused.includes('not a key you registered') && failedSaid.includes('the provider refused: overloaded') && cK4.messages[6]?.content.startsWith('**받은 말**: 없는 키로')
      && cK4.session === server.runs[server.runs.length - 1].session
      && !cK4.messages.some((x) => x.error) && !(await page.$('.chat-turn .reason')), JSON.stringify({ refused, failedSaid }));
  // a chat's block answers first (docs/inference.md §6): what it writes is drawn as it comes, its answer as soon as it is
  // shown, while the run goes on with the handbook
  server.runMode = 'writing';
  await page.fill('.chat-compose textarea', '쓰는 중');
  await page.press('.chat-compose textarea', 'Enter');
  await page.waitForFunction(() => document.querySelector('.chat-turn[data-run][aria-busy] .chat-text')?.textContent.includes('받은 말'));
  await page.waitForSelector('.chat-turn[data-run][aria-busy] details.chat-thinking');
  const writing = { text: (await texts('.chat-turn[data-run][aria-busy] .chat-text')).join(), state: (await texts('.chat-turn[data-run][aria-busy] .chat-run-state')).join(),
                   folded: await page.$eval('.chat-turn[data-run][aria-busy] details.chat-thinking', (d) => !d.open && d.querySelector('summary').textContent).catch(() => null) };
  await page.click('.chat-turn[data-run][aria-busy] details.chat-thinking summary');
  await page.waitForFunction(() => document.querySelector('.chat-turn[data-run][aria-busy] details.chat-thinking[open] strong'));
  writing.thought = (await texts('.chat-turn[data-run][aria-busy] details.chat-thinking .note-body')).join();
  await shot('thinking');
  await page.click('.chat-compose button:text-is("멈추기")');
  await settled(9);
  server.runMode = 'replied';
  await page.fill('.chat-compose textarea', '먼저 답');
  await page.press('.chat-compose textarea', 'Enter');
  await page.waitForFunction(() => [...document.querySelectorAll('.chat-turn[data-run] .chat-run-state')].some((x) => x.textContent.startsWith('답했습니다')));
  await sleep(150);
  const lastA = '.chat-turn[data-role=assistant]:last-child';
  const replied = { strong: !!(await page.$(`${lastA} .note-body strong`)), text: (await texts(`${lastA} .chat-text`)).join(),
                    busy: !!(await page.$(`${lastA}[aria-busy]`)), state: (await texts(`${lastA} .chat-run-state`)).join(),
                    send: await shown('.chat-compose button[type=submit]'), stop: await shown('.chat-compose button:text-is("멈추기")') };
  await shot('replied');
  const runR = server.runs[server.runs.length - 1];
  runR.mode = 'done';  // its handbook's work ends: the line under the answer goes, the answer stays
  await page.waitForFunction(() => !document.querySelector('.chat-run-state'));
  await settled(11);
  const cK5 = mock.get('inference', `c.${idK}`);
  const declared = JSON.parse(process.env.SITE_JSON ?? 'null')?.apps?.find((a) => a.app === 'inference')?.values;
  step('키의 블록은 먼저 답하는 대화의 것이다(reply): 쓰는 것이 오는 대로 그려지고, 답이 보이면 그 차례는 답한 것이다 — 보내기가 돌아오고, 실행이 핸드북 일을 하는 동안 답 밑에 그렇다고 선다; 답하기 전에 멈추면 받은 데까지 남는다',
    writing.text.includes('받은 말') && /답을 쓰는 중/.test(writing.state) && replied.strong && replied.text.includes('먼저 답')
      && !replied.busy && replied.send && !replied.stop && replied.state.startsWith('답했습니다')
      && cK5.messages[8]?.stopped && cK5.messages[10]?.content.startsWith('**받은 말**: 먼저 답') && !cK5.messages[10].stopped && !cK5.messages[10].pending,
    JSON.stringify({ writing, replied, m: cK5.messages.slice(-4).map((x) => [x.role, x.content.slice(0, 20), x.stopped]) }));
  step('모델이 보인 생각은 답 위에 \'생각\'으로 접혀 서고, 펼치면 마크다운으로 보이며, 차례에 남는다; 실행의 값(모델 차례, 적어 두는 간격, 생각)은 app.toml 의 [values] 다',
    writing.folded === '생각' && writing.thought.includes('읽는 중') && cK5.messages[10]?.thinking?.includes('핸드북에 적는다')
      && JSON.stringify(runR.body.flow.steps[0].reply) === JSON.stringify({ every: declared?.live, thinking: declared?.thinking, reply_by: declared?.reply_by })
      && runR.body.grant.sh_wait === declared?.wait && declared?.reply_by === 0
      && runR.body.grant.max_steps === declared?.steps && declared?.thinking === true,
    JSON.stringify({ writing, reply: runR.body.flow.steps[0].reply, grant: runR.body.grant, declared, kept: cK5.messages[10]?.thinking }));
  // pictures and files attached to a turn: into the sandbox under the conversation, shown under it, the pictures to the block
  server.runMode = 'done';
  const shownAttach = await shown('.chat-compose button:text-is("첨부…")');
  const [chooser] = await Promise.all([page.waitForEvent('filechooser'), page.click('.chat-compose button:text-is("첨부…")')]);
  await chooser.setFiles([{ name: 'cat.png', mimeType: 'image/png', buffer: Buffer.from('iVBORw0KGgo=', 'base64') },
                          { name: 'note.txt', mimeType: 'text/plain', buffer: Buffer.from('메모') }]);
  await page.waitForFunction(() => document.querySelectorAll('.chat-attached li').length === 2);
  await page.$eval('.chat-compose textarea', (el) => {  // a screenshot pasted
    const dt = new DataTransfer();
    dt.items.add(new File([new Uint8Array([137, 80, 78, 71])], 'shot.png', { type: 'image/png' }));
    el.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }));
  });
  await page.waitForFunction(() => document.querySelectorAll('.chat-attached li').length === 3);
  const chips = await texts('.chat-attached li .name');
  await page.click('.chat-attached li:last-child button');
  await page.fill('.chat-compose textarea', '이 그림 봐');
  await shot('attached');
  await page.press('.chat-compose textarea', 'Enter');
  await settled(13);
  await sleep(200);
  const cK6 = mock.get('inference', `c.${idK}`);
  const runA = server.runs[server.runs.length - 1];
  const sentTurn = cK6.messages[11] || {};
  const cat = (sentTurn.files || []).find((f) => f.name === 'cat.png') || {};
  step('첨부…(그리고 붙여넣은 스크린숏)는 다음 말에 실리고, 보내면 그 대화 밑 샌드박스(chat/<대화>/)에 올라가 그 말 아래 그림 · 파일로 선다; 그림은 블록에 보이고 모든 파일은 대화에 경로로 실린다',
    shownAttach && JSON.stringify(chips) === JSON.stringify(['cat.png', 'note.txt', 'shot.png']) && server.uploads.length === 2
      && server.uploads.every((u) => u.path.startsWith(`chat/${idK}/`)) && cat.type === 'image/png' && cat.path === server.uploads[0].path
      && JSON.stringify(runA.body.flow.steps[0].pictures) === JSON.stringify([`/work/${cat.path}`])
      && runA.body.goal.includes(`[attached: /work/${cat.path} (image/png), /work/chat/${idK}/`) && runA.body.goal.includes('note.txt (text/plain)')
      && !!(await page.$(`.chat-turn[data-at="11"] .chat-files img[src*="files/raw?path=chat%2F"]`)) && !!(await page.$('.chat-turn[data-at="11"] .chat-files a.chat-file'))
      && !(await page.$('.chat-attached li')), JSON.stringify({ shownAttach, chips, uploads: server.uploads, files: sentTurn.files, pictures: runA.body.flow.steps[0].pictures }));
  // the instruction's presets (the site's beside the app's module, the person's own in their store) and the sandbox a run
  // on a key is under: the conversation's, else the person's usual one (the agents' options: the mock's is 'default')
  const usualPolicy = runR.body.grant.policy;
  await page.click('.chat-head button:text-is("설정…")');
  await page.waitForSelector('dialog[open] select[name=preset] optgroup', { state: 'attached' });
  const shelf = await page.$$eval('dialog[open] select[name=preset] optgroup', (gs) => gs.map((g) => [g.label, [...g.children].map((o) => o.textContent)]));
  await page.selectOption('dialog[open] select[name=preset]', 'site:0');
  await page.waitForFunction(() => document.querySelector('dialog[open] textarea[name=system]').value.includes('**검증 보조자**'));
  await page.click('dialog[open] button:text-is("프리셋으로 남기기…")');
  await page.fill('dialog[open] input[name=preset-name]', '내 검증');
  await page.click('dialog[open] button:text-is("프리셋으로 남기기…")');
  await page.waitForFunction(() => [...document.querySelectorAll('dialog[open] select[name=preset] option')].some((o) => o.selected && o.textContent === '내 검증'));
  const keptPresets = mock.get('inference', 'presets');
  const forgettable = await page.$eval('dialog[open] .chat-presets button:text-is("지우기")', (b) => !b.disabled);
  const boxes = await page.$$eval('dialog[open] select[name=sandbox] option', (os) => os.map((o) => o.textContent));
  await page.selectOption('dialog[open] select[name=sandbox]', 'dev');
  await shot('presets');
  await page.click('dialog[open] button[type=submit]');
  await page.waitForFunction(() => !document.querySelector('dialog[open]'));
  server.runMode = 'done';
  await page.fill('.chat-compose textarea', '폴더를 봐 줘');
  await page.press('.chat-compose textarea', 'Enter');
  await settled(15);
  const runD = server.runs[server.runs.length - 1];
  step('시스템 지시는 프리셋에서 고른다: 이 사이트의 것(presets.json)이 그 글로 칸을 채우고, 지금 것을 내 프리셋으로 남기면 저장소에 남아 고를 수 있다',
    JSON.stringify(shelf) === JSON.stringify([['이 사이트의 것', ['이론 연구 검증 보조자', 'RefHandbook 작업 동료']]])
      && keptPresets?.list?.[0]?.title === '내 검증' && keptPresets.list[0].system.includes('**검증 보조자**') && forgettable
      && runD.body.goal.startsWith("The user's instruction for this conversation:\n## 역할과 범위"),
    JSON.stringify({ shelf, keptPresets: keptPresets?.list?.map((x) => x.title), forgettable }));
  step('키의 실행은 샌드박스를 이름으로 청한다: 고른 것이 없으면 평소 것, 고르면 그것이며, 고르개는 저마다 붙은 내 폴더를 말한다',
    usualPolicy === 'default' && runD.body.grant.policy === 'dev' && mock.get('inference', `c.${idK}`).settings.sandbox === 'dev'
      && JSON.stringify(boxes) === JSON.stringify(['평소 것 (default)', 'default — 내 폴더 없음', 'dev — /Vault (읽기만), /Workspace']),
    JSON.stringify({ usualPolicy, policy: runD.body.grant.policy, boxes }));
  // the settings show what goes to the one that answers (U58): a key's model its run's limits, in the approval form's
  // words, each blank one the chat's declared value (app.toml [values]); the temperature, top_p and most tokens go to it
  // too (U61: its provider's names, flows: sampling); no safety on a provider that has none (Claude)
  await page.selectOption('.chat-head select.chat-model', { label: 'claude-x' });
  await sleep(200);
  await page.click('.chat-head button:text-is("설정…")');
  await page.waitForSelector('dialog[open] input[name=run-steps]');
  const keyForm = await page.$eval('dialog[open]', (d) => ({
    site: !!d.querySelector('input[name=temperature]'), safety: d.querySelectorAll('select[name^=safety-]').length,
    steps: d.querySelector('input[name=run-steps]').placeholder, words: [...d.querySelectorAll('.fields label')].map((l) => l.firstChild.textContent),
    helpers: [...d.querySelectorAll('input[name=run-agents], input[name=run-spawns], input[name=run-depth]')].map((x) => x.disabled),
    levels: [...d.querySelectorAll('select[name=run-effort] option')].map((o) => o.value) }));
  await page.fill('dialog[open] input[name=temperature]', '0.7');
  await page.fill('dialog[open] input[name=max_tokens]', '4000');
  await page.fill('dialog[open] input[name=run-steps]', '30');
  await page.selectOption('dialog[open] select[name=run-effort]', 'high');
  await page.check('dialog[open] input[name=run-team]');
  await page.fill('dialog[open] input[name=run-agents]', '3');
  await page.selectOption('dialog[open] select[name=run-retention]', 'all');
  await shot('settings-key');
  await page.click('dialog[open] button[type=submit]');
  await page.waitForFunction(() => !document.querySelector('dialog[open]'));
  await page.fill('.chat-compose textarea', '한도대로');
  await page.press('.chat-compose textarea', 'Enter');
  await settled(17);
  const runL = server.runs[server.runs.length - 1], setL = mock.get('inference', `c.${idK}`).settings;
  step('키의 모델이 답하는 대화의 설정에는 온도 · top_p · 최대 토큰과 그 실행의 한도가 승인 화면의 말로 서고(비운 칸은 app.toml 의 값, 하위 에이전트의 셋은 부를 때만), 안전 설정은 없다; 정한 것은 그 대화의 것으로 실행에 다 실린다',
    keyForm.site && keyForm.safety === 0 && keyForm.steps === `기본 ${declared?.steps}` && keyForm.helpers.length === 3 && keyForm.helpers.every(Boolean)
      && JSON.stringify(keyForm.words) === JSON.stringify(['온도', 'top_p', '최대 토큰', '에이전트당 턴', '사고 수준', '토큰 한도 (0: 없음)', '비용 한도 USD (0: 없음)', '답을 재촉하는 차례 (0: 없음)', '명령을 기다리는 초 (0: 명령의 한도)', '동시 에이전트', '총 에이전트 수', '최대 깊이', '문맥', '전달', '보관'])
      && JSON.stringify(keyForm.levels) === JSON.stringify(['', 'low', 'medium', 'high', 'xhigh', 'max'])
      && JSON.stringify(runL.body.grant) === JSON.stringify({ max_steps: 30, max_tokens: declared?.tokens, max_cost: declared?.cost, max_agents: 3,
                                                              max_spawns: declared?.spawns, max_depth: declared?.depth, effort: 'high',
                                                              context: declared?.context, handoff: declared?.handoff, retention: 'all', sh_wait: declared?.wait, policy: 'dev' })
      && JSON.stringify(runL.body.flow.steps[0].sampling) === JSON.stringify({ temperature: 0.7, max_output: 4000 })
      && runL.body.flow.steps[0].key === 'anthropic/main' && runL.body.flow.steps[0].team === true && !('effort' in runL.body.flow.steps[0]) && !('safety' in runL.body.flow.steps[0]) && !('image' in runL.body.flow.steps[0])
      && JSON.stringify(setL.run) === JSON.stringify({ steps: 30, agents: 3, effort: 'high', retention: 'all', team: true }),
    JSON.stringify({ keyForm, grant: runL.body.grant, step: runL.body.flow.steps[0], run: setL.run }));
  // a Gemini key's model: its safety thresholds too, by category (the agents' options), each blank one the model's own
  await page.selectOption('.chat-head select.chat-model', { label: 'gemini-pro' });
  await sleep(200);
  await page.click('.chat-head button:text-is("설정…")');
  await page.waitForSelector('dialog[open] select[name^=safety-]');
  const cats = await page.$$eval('dialog[open] select[name^=safety-]', (xs) => xs.map((x) => [x.closest('label').firstChild.textContent, x.value]));
  const gLevels = await page.$$eval('dialog[open] select[name=run-effort] option', (os) => os.map((o) => o.value));
  await page.selectOption('dialog[open] select[name=safety-HARM_CATEGORY_DANGEROUS_CONTENT]', 'BLOCK_ONLY_HIGH');
  // the pictures its image models make (local-inference T117): a ratio and a size, drawn and kept as the thresholds are
  const pics = await page.$$eval('dialog[open] select[name^=image-]', (xs) => xs.map((x) => [x.closest('label').firstChild.textContent, x.value, x.options.length]));
  await page.selectOption('dialog[open] select[name=image-aspect_ratio]', '16:9');
  await page.selectOption('dialog[open] select[name=image-image_size]', '2K');
  await page.$eval('dialog[open] select[name=safety-HARM_CATEGORY_JAILBREAK]', (x) => x.scrollIntoView({ block: 'end' }));
  await shot('settings-gemini');
  await page.click('dialog[open] button[type=submit]');
  await page.waitForFunction(() => !document.querySelector('dialog[open]'));
  await page.fill('.chat-compose textarea', '안전하게');
  await page.press('.chat-compose textarea', 'Enter');
  await settled(19);
  const runG = server.runs[server.runs.length - 1], setG = mock.get('inference', `c.${idK}`).settings;
  step('Gemini 키의 모델이면 안전 설정이 범주마다 서고(비운 것은 모델의 기본), 사고 수준은 그 모델이 받는 것이며, 고른 기준이 그 블록에 실리고 공급자의 것으로 남는다',
    JSON.stringify(cats.map((c) => c[0])) === JSON.stringify(['괴롭힘', '혐오 발언', '성적인 내용', '위험한 내용', '탈옥 시도']) && cats.every((c) => c[1] === '')
      && JSON.stringify(gLevels) === JSON.stringify(['', 'low', 'medium', 'high'])
      && runG.body.flow.steps[0].key === 'gemini/main' && JSON.stringify(runG.body.flow.steps[0].safety) === JSON.stringify({ HARM_CATEGORY_DANGEROUS_CONTENT: 'BLOCK_ONLY_HIGH' })
      && JSON.stringify(setG.safety) === JSON.stringify({ gemini: { HARM_CATEGORY_DANGEROUS_CONTENT: 'BLOCK_ONLY_HIGH' } }),
    JSON.stringify({ cats, gLevels, step: runG.body.flow.steps[0], safety: setG.safety }));
  step('Gemini 키의 모델이면 그림의 종횡비와 크기도 서고(비운 것은 모델의 기본, 값은 에이전트 options 의 것), 고른 것이 그 블록의 image 로 실리고 공급자의 것으로 남는다',
    JSON.stringify(pics) === JSON.stringify([['종횡비', '', 4], ['크기', '', 4]])
      && JSON.stringify(runG.body.flow.steps[0].image) === JSON.stringify({ aspect_ratio: '16:9', image_size: '2K' })
      && JSON.stringify(setG.image) === JSON.stringify({ gemini: { aspect_ratio: '16:9', image_size: '2K' } }),
    JSON.stringify({ pics, step: runG.body.flow.steps[0], image: setG.image }));
  await page.selectOption('.chat-head select.chat-model', { label: 'gemma-test' });
  await sleep(200);
  step('이 사이트의 모델이 답하는 대화에는 첨부가 없다(글만 받는다)', !(await shown('.chat-compose button:text-is("첨부…")')));
  server.mode = 'absent';
  mock.put('inference', 'settings', {});
  await page.click('.page-head button:text-is("새 대화")');
  await page.waitForFunction(() => location.pathname === '/chat' && document.querySelectorAll('.chat-head select.chat-model optgroup').length === 2);
  const absent = await page.$$eval('.chat-head select.chat-model optgroup', (gs) => gs.map((g) => g.label));
  step('추론서버가 없는 호스트에서는 고르개에 내 키들만 있고, 고른 것이 없으면 첫 키의 첫 모델이 답한다; 까닭을 말할 것은 없다',
    JSON.stringify(absent) === JSON.stringify(['anthropic · main', 'gemini · main']) && (await model()) === 'claude-x'
      && (await texts('.chat-log li')).join().includes('claude-x') && !(await shown('.chat-talk > .reason')), JSON.stringify(absent));

  // a long conversation
  mock.reset();
  mock.put('site', 'prefs', {});
  await page.setViewportSize({ width: 1280, height: 800 });
  await open('/chat', '.chat-compose textarea');
  const at = () => page.evaluate(() => Math.round(scrollY)), full = () => page.evaluate(() => document.documentElement.scrollHeight - innerHeight);
  const to = async (y) => { await page.evaluate((v) => scrollTo(0, v), y); await sleep(120); };
  const say = async (words, n) => { await page.fill('.chat-compose textarea', words); await page.press('.chat-compose textarea', 'Enter'); return () => settled(n); };
  for (let i = 1; i <= 5; i++) await (await say(`질문 ${i}\n`.repeat(10), 2 * i))();
  await sleep(300);
  await to(0);
  await (await say('마지막 질문', 12))();
  await sleep(300);
  const head = await box('body > header'), last = await box('.chat-turn:last-child'), pen = await box('.chat-compose');
  step('긴 대화에서 보내면 그 끝으로 가고, 답이 쓰는 칸 위에 다 보인다', Math.abs((await at()) - (await full())) < 2 && last.top > head.bottom && last.bottom <= pen.top + 1, JSON.stringify([await at(), await full(), last, pen]));
  const ground = await page.$eval('.chat-compose', (e) => { const c = getComputedStyle(e); return [c.backdropFilter, c.backgroundColor]; });
  step('쓰는 칸 뒤로 글이 비치지 않는다', ground[0] !== 'none' && !/, 0\)|transparent/.test(ground[1]), ground.join(' '));
  Object.assign(server, { mode: 'slow', slowMs: 900 });
  const then = await say('천천히', 14);
  await page.waitForSelector('.chat-turn[aria-busy]');
  await to(500);
  await then();
  await sleep(300);
  step('답을 기다리며 위로 올려 읽으면 그 자리에 둔다', (await at()) === 500, String(await at()));
  await shot('long');
  step('대화의 상자에도 두 끝이 있다', await page.isVisible('.beside-end[aria-label="맨 아래"]'));

  // the app's own style (docs/frame.md §1.8 style): once in the document, on while one of its pages is, gone after the last
  server.mode = 'ok';
  const one = new URL(page.url()).pathname;
  await page.click('.page-head button:text-is("새 대화")');
  await page.waitForFunction(() => location.pathname === '/chat' && document.querySelector('.chat-head h2')?.textContent === '새 대화');
  let fetched = 0;
  page.on('request', (r) => { if (/\/apps\/inference\/.*\.css$/.test(r.url())) fetched += 1; });
  await page.evaluate(() => { window.bare = 0; const look = () => { const c = document.querySelector('.chat-talk'); if (c && getComputedStyle(c).display !== 'grid') window.bare += 1; requestAnimationFrame(look); }; look(); });
  await page.click(`.chat-list li a[href="${one}"]`);
  await page.waitForFunction((p) => location.pathname === p && document.querySelectorAll('.chat-turn').length === 14, one);
  const sheets = () => page.$$eval('head link[rel=stylesheet]', (ls) => ls.map((l) => new URL(l.href).pathname).filter((p) => p.startsWith('/apps/inference/')));
  step('대화에서 대화로 갈 때 앱의 스타일은 한 번도 벗겨지지 않고 다시 받지도 않는다', (await page.evaluate(() => window.bare)) === 0 && fetched === 0 && (await sheets()).length === 1, JSON.stringify([await page.evaluate(() => window.bare), fetched, await sheets()]));
  await page.click('header .brand');
  await page.waitForSelector('.widgets, .empty-home');
  await sleep(200);
  step('앱을 떠나면 그 스타일도 떠난다', (await sheets()).length === 0, JSON.stringify(await sheets()));

  // a key's model that makes pictures (an image model, local-inference U63): its answer is its line and the pictures,
  // the sandbox's files of the run, shown with the turn and kept with it
  server.runMode = 'drew';
  await page.goto(`${mock.ORIGIN}/chat/${idK}`);
  await page.waitForSelector('.chat .chat-compose textarea');
  await page.waitForFunction(() => !document.querySelector('.chat-turn[aria-busy]'));
  await page.selectOption('.chat-head select.chat-model', { label: 'gemini-pro' });
  await page.fill('.chat-compose textarea', '노을을 그려 줘');
  await page.press('.chat-compose textarea', 'Enter');
  await page.waitForSelector('.chat-turn[data-role=assistant]:last-child .chat-files img');
  const drew = (await page.$eval('.chat-turn[data-role=assistant]:last-child', (e) => e.dataset.run)).split(':')[1];
  const pic = await page.$eval('.chat-turn[data-role=assistant]:last-child .chat-files img', (i) => i.getAttribute('src'));
  const kept = mock.get('inference', `c.${idK}`)?.messages.at(-1);
  step('그림을 그리는 모델의 답은 그 한 줄과 그림이다: 실행의 drawn/ 파일이 그 차례에 보이고 대화에 남는다',
    pic === `/agents/api/v1/files/raw?path=${encodeURIComponent(`runs/${drew}/drawn/a2-1.png`)}`
      && (await texts('.chat-turn[data-role=assistant]:last-child .chat-text')).join().includes('노을을 그렸어요')
      && kept?.files?.[0]?.path === `runs/${drew}/drawn/a2-1.png`, JSON.stringify({ pic, kept }));
  await shot('drew');

  // the person goes on while a run that answered still does the handbook's work (local-inference U68): the next turn is sent
  // and answered, going on from the same RefHandbook session; the turn before stays answered, and no error comes over it
  // when its run ends
  await page.evaluate(() => document.querySelector('.toast')?.remove());
  await page.click('.page-head button:text-is("새 대화")');
  await page.waitForFunction(() => document.querySelector('.chat-head h2')?.textContent === '새 대화');
  await page.selectOption('.chat-head select.chat-model', { label: 'gemini-pro' });
  server.runMode = 'replied';
  await page.fill('.chat-compose textarea', '첫 말');
  await page.press('.chat-compose textarea', 'Enter');
  await page.waitForFunction(() => document.querySelector('.chat-turn[data-run] .chat-run-state')?.textContent.startsWith('답했습니다'));
  const first = server.runs[server.runs.length - 1];
  server.runMode = 'done';
  await page.fill('.chat-compose textarea', '둘째 말');
  await page.press('.chat-compose textarea', 'Enter');
  await settled(4);
  const second = server.runs[server.runs.length - 1];
  const during = (await texts('.chat-turn[data-at="1"] .chat-run-state')).join();
  first.mode = 'done';
  await page.waitForFunction(() => !document.querySelector('.chat-run-state'));
  await sleep(200);
  const idW = new URL(page.url()).pathname.split('/').pop();
  const cW = mock.get('inference', `c.${idW}`) || {};
  step('답한 실행이 핸드북 일을 하는 동안에도 다음 말을 보내고 답을 받는다: 같은 핸드북 세션에서 이어 가고, 앞 차례는 답한 채 남으며 그 실행이 끝날 때 답 위에 오류가 뜨지 않는다',
    second !== first && second.body.flow.steps[0].handbook?.session === first.session && cW.session === second.session
      && during.startsWith('답했습니다') && cW.messages?.[1]?.content.startsWith('**받은 말**: 첫 말') && !cW.messages[1].stopped && !cW.messages[1].pending
      && cW.messages[3]?.content.startsWith('**받은 말**: 둘째 말') && !cW.messages.some((x) => x.error)
      && !(await page.$('.toast.error, .chat-turn .reason')),
    JSON.stringify({ during, session: cW.session, first: first.session, second: [second.session, second.body.flow.steps[0].handbook],
                     m: (cW.messages || []).map((x) => [x.role, x.content.slice(0, 16), x.stopped, x.pending]) }));
  await shot('went-on');

  // a run that answered and was left before it ended (local-inference T119): the turn keeps that its run goes on, and the
  // conversation, opened again, follows it to its end: what came after the answer (the picture) is drawn and kept
  server.runMode = 'replied';
  await page.fill('.chat-compose textarea', '셋째 말');
  await page.press('.chat-compose textarea', 'Enter');
  await page.waitForFunction(() => [...document.querySelectorAll('.chat-turn[data-run] .chat-run-state')].some((x) => x.textContent.startsWith('답했습니다')));
  const third = server.runs[server.runs.length - 1];
  await page.click('.page-head button:text-is("새 대화")');
  await page.waitForFunction(() => document.querySelector('.chat-head h2')?.textContent === '새 대화');
  await sleep(2500);  // the page that was left looks at the run once more, and lets it go
  const leftW = mock.get('inference', `c.${idW}`)?.messages.find((x) => x.run === third.id) || {};
  third.mode = 'drew';
  await page.click(`.chat-list li a[href="/chat/${idW}"]`);
  await page.waitForSelector(`.chat-turn[data-run="${third.id}"] .chat-files img`);
  await page.waitForFunction(() => !document.querySelector('.chat-run-state'));
  await sleep(200);
  const backW = mock.get('inference', `c.${idW}`)?.messages.find((x) => x.run === third.id) || {};
  step('답한 실행을 끝나기 전에 떠나도 차례는 그 실행이 이어짐을 지니고, 그 대화를 다시 열면 끝까지 따라가 그 뒤에 온 그림을 그 차례에 보이고 남긴다; 쓰는 칸은 묶이지 않는다',
    leftW.writing === true && !leftW.pending && !leftW.files && backW.files?.[0]?.path === `runs/${third.id.split(':')[1]}/drawn/a2-1.png`
      && !backW.writing && !backW.stopped && await shown('.chat-compose button[type=submit]') && !(await page.$('.toast.error, .chat-turn .reason')),
    JSON.stringify({ leftW, backW }));

  // what the person has said of themselves (local-inference U64): in front of the site model's system message from a
  // conversation's first turn, the same for every turn after; a conversation begun before keeps none
  server.person = '- 전자공학을 전공했다\n- 짧고 정확하게 답받고 싶다';
  await page.click('.page-head button:text-is("새 대화")');
  await page.waitForFunction(() => document.querySelector('.chat-head h2')?.textContent === '새 대화');
  await page.selectOption('.chat-head select.chat-model', { label: 'gemma-test' });
  const before = server.asked.length;
  await (await say('나를 알아?', 2))();
  await (await say('또', 4))();
  const firstSys = server.asked[before]?.messages?.[0];
  const nextSys = server.asked[before + 1]?.messages?.[0];
  step('그 사람이 자신에 대해 말한 것이 새 대화의 첫 차례부터 사이트 모델의 시스템 지시 앞에 서고, 다음 차례에도 같다',
    firstSys?.role === 'system' && firstSys.content.startsWith('이 사람이 자신에 대해 말한 것 (RefHandbook):\n- 전자공학을 전공했다')
      && nextSys?.content === firstSys.content, JSON.stringify([firstSys, nextSys]));
  // a conversation read and reached by its days (site-frame U121, docs/frame.md R38): a head before each day's turns, in words,
  // staying under the header while they are read; longer than three screens, a rail at the window's edge goes where it is pressed
  const now = Date.now() / 1000, long = [];
  for (let d = 0; d < 40; d++) for (let k = 0; k < 2 + (d % 2); k++) {
    const at = now - (40 - d) * 86400 + k * 120;
    long.push({ role: 'user', content: `${d}일째의 말 ${k}`, at }, { role: 'assistant', content: `${d}일째의 답 ${k}\n\n${'긴 답의 한 줄. '.repeat(12)}`, at: at + 30, by: 'gemma-test' });
  }
  long.push({ role: 'user', content: '오늘의 말', at: now - 60 }, { role: 'assistant', content: '오늘의 답', at: now - 30, by: 'gemma-test' });
  mock.put('inference', 'c.dated1', { id: 'dated1', title: '날마다의 대화', created: long[0].at, updated: now, settings: {}, messages: long });
  mock.put('inference', 'chats', { list: [{ id: 'dated1', title: '날마다의 대화', updated: now }, ...(mock.get('inference', 'chats')?.list ?? [])] });
  await page.goto(`${mock.ORIGIN}/chat/dated1`);
  await page.waitForSelector('.chat-log .dated-head');
  await page.evaluate(() => window.scrollTo(0, 0));
  await sleep(200);
  const at0 = await page.evaluate(() => {
    const heads = [...document.querySelectorAll('.chat-log > .dated-head')], first = heads[0], rail = document.querySelector('.chat-log + .dated-rail');
    return { n: heads.length, first: first?.textContent, last: heads.at(-1)?.textContent, sticks: first && getComputedStyle(first).position,
             top: first && getComputedStyle(first).top, head: getComputedStyle(document.documentElement).getPropertyValue('--head-h').trim(),
             firstIsHead: document.querySelector('.chat-log').firstElementChild === first, rail: !!rail && !rail.hidden,
             listHeads: document.querySelectorAll('.chat-list > .dated-head').length };
  });
  const railBox = await page.$eval('.chat-log + .dated-rail', (r) => { const b = r.getBoundingClientRect(); return { x: b.left + b.width / 2, top: b.top, h: b.height }; });
  await page.mouse.move(railBox.x, railBox.top + railBox.h * 0.5);
  await page.mouse.down();
  await page.mouse.move(railBox.x, railBox.top + railBox.h * 0.52, { steps: 3 });
  const held = await page.evaluate(() => {
    const head = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--head-h')) || 0;
    const stuck = [...document.querySelectorAll('.chat-log > .dated-head')].filter((x) => x.getBoundingClientRect().top <= head + 1).at(-1);
    const bubble = document.querySelector('.chat-log + .dated-rail .dated-bubble');
    return { y: Math.round(window.scrollY), of: Math.round(document.documentElement.scrollHeight), stuck: stuck?.textContent, bubble: !bubble.hidden && bubble.textContent };
  });
  await shot('dated');
  await page.mouse.up();
  step('날마다의 대화는 날마다 머리가 서고(프레임의 묶음 제목, 날은 프레임이 오늘에서 말하는 대로), 그 머리는 제 차례들을 읽는 동안 머리글 밑에 붙어 있다; 목록도 날이나 달로 나뉜다',
    at0.n === 41 && at0.firstIsHead && at0.last === '오늘' && /^(\d+년 )?\d+월 \d+일 .요일$/.test(at0.first) && at0.sticks === 'sticky' && at0.top === at0.head && at0.listHeads >= 1,
    JSON.stringify(at0));
  step('세 화면보다 긴 대화에는 창 끝에 길이 있고, 그 가운데를 누르고 끌면 그만큼의 날로 가며, 가는 동안 그 날이 길 옆에 보인다(붙어 있는 머리와 같은 날)',
    at0.rail && held.y > held.of * 0.3 && held.y < held.of * 0.7 && !!held.stuck && held.bubble === held.stuck, JSON.stringify({ railBox, held }));
});
