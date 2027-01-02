// The blog (docs/blog.md) in Chromium, both sides of it over its own service: what anyone reads on the public host — the
// list and its tags, a post with its formulas, a figure one works with (its size, its look, what it may not reach), the
// other addresses of the host, the header of someone who is not signed in at a phone's width — and what is written on the
// site: a new post, its reading beside it, files dropped on it, a page of another's look made to fit and its size chosen, saving, publishing, changing, an address that moved,
// withdrawing, deleting, and one who may not write.
const { run } = require('../../../web/e2e/kit');
const host = require('../../../web/e2e/blog-host');

run('blog', async ({ browser, page, step, open, sleep, pick, BASE, provoke, mock, shot }) => {
  // ── read, by someone who is not signed in ──
  const asked = [], wrong = [];
  const sought = (url) => /^\/(no-such-post|@pen\/(시험-글-하나|옮긴-글))$/.test(decodeURIComponent(new URL(url || host.ORIGIN).pathname));  // asked for to find nothing there
  const reader = async (options = {}) => {
    const c = await browser.newContext({ viewport: { width: 1280, height: 900 }, locale: 'ko-KR', ...options });
    await host.install(c, asked);
    const p = await c.newPage();
    p.on('pageerror', (e) => wrong.push(String(e)));
    p.on('console', (m) => { if (m.type() === 'error' && !sought(m.location().url)) wrong.push(`${m.text().slice(0, 160)} ${m.location().url}`); });
    return p;
  };
  const at = async (p, to) => { await p.goto(host.ORIGIN + to, { waitUntil: 'networkidle' }); await sleep(200); };
  const r = await reader();
  await at(r, '/');
  const titles = () => r.$$eval('.blog-list h2', (all) => all.map((x) => x.textContent));
  step('공개 호스트의 첫 화면은 글의 목록이다: 새 글부터, 머리에는 열린 것과 로그인', (await titles())[0] === '공액 복소평면으로 읽는 회로' && (await titles()).length === 3
    && (await r.$eval('header nav a[aria-current=page]', (a) => a.textContent)).includes('블로그') && (await r.$eval('header nav > a:last-child', (a) => a.href)) === 'https://www.m00nny.kr/auth/login', (await titles()).join(' | '));
  await r.click('main .segs a:has-text("푸리에")');
  await r.waitForLoadState('networkidle');
  step('태그를 고르면 그 글만 남고, 고른 것이 표시된다', (await titles()).join() === '맞바꾸어 읽기: 회로의 쌍대성과 푸리에 변환' && !!(await r.$('main .segs a[aria-current] .mark')), (await titles()).join(' | '));

  await at(r, '/conjugate-planes');
  const fig = await (await r.waitForSelector('.post figure.wide > iframe[data-fits]')).contentFrame();
  await fig.waitForSelector('#right text');
  const seen = await r.evaluate(() => { const f = document.querySelector('.post iframe'), d = f.getBoundingClientRect(), t = document.querySelector('.post > p').getBoundingClientRect();
    return { math: document.querySelectorAll('.post .katex').length, wide: Math.round(d.width), text: Math.round(t.width), high: Math.round(d.height), box: f.getAttribute('sandbox') }; });
  const inside = await fig.evaluate(() => ({ high: document.body.getBoundingClientRect().height, scroll: document.documentElement.scrollHeight > innerHeight + 1,
    origin: self.origin, card: getComputedStyle(document.querySelector('.board')).backgroundColor }));
  step('글에는 수식이 그려지고, 만져 보는 자료는 글줄보다 넓게 제 키만큼 선다', seen.math > 10 && seen.wide > seen.text + 200 && Math.abs(seen.high - inside.high) <= 1 && !inside.scroll, JSON.stringify([seen, inside]));
  const circle = () => fig.evaluate(() => [...document.querySelectorAll('#left polyline')].map((x) => x.getBBox().width).filter((w) => w > 60));
  const range = (id, v) => fig.evaluate(([k, x]) => { const el = document.getElementById(k); el.value = x; el.dispatchEvent(new Event('input')); }, [id, v]);
  const two = await circle(); await range('amp', 4); const four = await circle(); await range('amp', 1); const one = await fig.evaluate(() => [...document.querySelectorAll('#left polyline')].map((x) => x.getBBox().width));
  step('전류 크기를 바꾸면 전류의 원만 그 비로 커지고 작아진다: 4 A 는 2 A 의 두 배, 전압의 원은 그대로',
    Math.abs(four[1] / two[1] - 2) < .02 && Math.abs(four[0] - two[0]) < .5 && one.some((w) => Math.abs(w - two[1] / 2) < 1), JSON.stringify([two, four, one]));
  await range('amp', 2);
  const said = [];
  for (let i = 0; i < 7; i += 1) { await fig.click(`#nav button:nth-child(${i + 1})`); said.push(await fig.evaluate(() => [document.querySelector('#nav [aria-pressed=true]').textContent, document.getElementById('formula').textContent.length > 5, document.querySelectorAll('#right *').length > 8, /NaN|undefined|Infinity/.test(document.body.innerHTML)])); }
  step('일곱 장이 모두 그려진다', said.length === 7 && said.every(([, a, b, bad]) => a && b && !bad), said.map((x) => x[0]).join(' · '));
  // a knob that only the numbers follow says nothing: the drawing itself has to move with the current
  const still = await fig.evaluate(() => { const out = [], lines = () => [...document.querySelectorAll('#right > :not(text)')].map((x) => x.outerHTML).join('').match(/-?\d+(\.\d+)?/g).map(Number);
    for (const b of [...document.querySelectorAll('#nav button')].map((x) => x.textContent)) { [...document.querySelectorAll('#nav button')].find((x) => x.textContent === b).click();
      const k = ['amp', 'cur'].map((id) => document.getElementById(id)).find((x) => x?.offsetParent); if (!k) continue;
      const was = k.value, turn = (v) => { k.value = v; k.dispatchEvent(new Event('input')); return lines(); }, low = turn(1), high = turn(4); turn(was);
      if (low.length === high.length && low.every((v, i) => Math.abs(v - high[i]) < 1)) out.push(b); }
    return out; });
  step('전류를 바꾸면 전류 손잡이가 있는 모든 장에서 그림이 움직인다', still.length === 0, still.join());
  await fig.click('#nav button:has-text("르장드르")');
  const pair = () => fig.evaluate(() => { const L = [...document.querySelectorAll('#right line')].map((x) => ({ c: x.getAttribute('stroke'), w: +x.getAttribute('stroke-width'), x1: +x.getAttribute('x1'), y1: +x.getAttribute('y1'), x2: +x.getAttribute('x2'), y2: +x.getAttribute('y2') }));
    const thick = L.filter((l) => l.w === 7), thin = L.filter((l) => l.w === 3);
    return [0, 1].map((k) => { const [base, high, low] = thick.slice(3 * k, 3 * k + 3), t = thin[k]; return { base: base.c, high: high.c, low: low.c, tangent: t.c, up: Math.round(high.y1 - high.y2), down: Math.round(low.y2 - low.y1), at: Math.round(base.x2 - base.x1), rise: (t.y1 - t.y2) / (t.x2 - t.x1) }; }); });
  const [l, g] = await pair(); await range('cur', 2); const [l2, g2] = await pair(); await fig.click('#reset');
  step('르장드르 장은 그래프 둘이고 색이 서로 바뀐다: 한쪽 좌표의 색이 다른 쪽 접선의 색, 한쪽 높이의 길이가 다른 쪽 절편의 길이',
    l.base === g.tangent && g.base === l.tangent && l.base !== g.base && l.high === g.low && g.high === l.low && l.up === g.down && g.up === l.down, JSON.stringify([l, g]));
  step('전류를 3 A 에서 2 A 로 줄이면 두 그래프의 좌표와 기울기가 같은 비로 준다', [[l, l2], [g, g2]].every(([a, b]) => Math.abs(b.at / a.at - 2 / 3) < .02 && Math.abs(b.rise / a.rise - 2 / 3) < .02), JSON.stringify([l2, g2]));
  await fig.click('#nav button:nth-child(1)');
  const before = wrong.length;
  const out = await fig.evaluate(async () => { const tried = []; for (const f of [() => document.cookie, () => localStorage.length, () => fetch('/feed.xml').then((x) => x.text()), () => parent.document.title])
    { try { tried.push(typeof await f()); } catch (e) { tried.push(e.name); } } return tried; });
  step('자료는 제 상자 밖에 닿지 못한다: 쿠키, 저장소, 호스트의 다른 주소, 글의 문서', out.every((x) => /Error/.test(x)), out.join());
  await sleep(100);
  wrong.length = before;  // what it was refused is said in the console
  await r.click('header .scheme');
  await sleep(250);
  const dark = await fig.evaluate(() => [document.documentElement.dataset.theme, getComputedStyle(document.querySelector('.board')).backgroundColor]);
  step('어둡게 바꾸면 글도 자료도 바뀌고, 다른 글에서도 그대로다', dark[0] === 'dark' && dark[1] !== inside.card, dark.join());
  // the other app that stands there, holding a board of the post (the equations' build, their own repository's: EQ_ROOT)
  if (mock.equations) {
    const held = await r.waitForSelector('.post iframe[src^="/apps/eq-sandbox/?from="]');
    await held.scrollIntoViewIfNeeded();
    const b = await held.contentFrame();
    await b.waitForSelector('li.expr');
    step('글에 붙인 작업판은 수학 샌드박스가 그 자리에 연다: 머리 없이, 글과 같은 밝기로', (await b.$$('li.expr')).length === 4 && !(await b.$('body > header')) && (await b.evaluate(() => document.documentElement.dataset.theme)) === 'dark');
    await at(r, '/apps/eq-sandbox/');
    step('수학 샌드박스는 공개 호스트에서 로그인 없이 열린다', !!(await r.waitForSelector('input.formula')) && (await r.$eval('header nav a[aria-current=page]', (a) => a.textContent)).includes('수학 샌드박스'));
  }
  await at(r, '/field-equations');
  const pictures = await r.$$eval('.post figure > img', (all) => all.map((x) => [x.complete && x.naturalWidth, x.alt.length > 10]));
  step('…그림은 제자리에 서고 설명이 아래에 있다', (await r.evaluate(() => document.documentElement.dataset.theme)) === 'dark' && pictures.length === 2 && (await r.$$('.post figcaption')).length === 2, JSON.stringify(pictures));
  step('사이트에는 누가 읽는지만 묻는다: 다른 API 도 쿠키도 없다', asked.every((x) => x.startsWith(host.ORIGIN) || x === 'https://www.m00nny.kr/auth/api/v1/reader') && !asked.some((x) => /\/api\/(?!v1\/me$)/.test(x.replace(host.ORIGIN, '').replace(/^https:.*/, ''))), [...new Set(asked.filter((x) => x.includes('/api/')))].join());
  const gone = await r.goto(`${host.ORIGIN}/no-such-post`);
  step('없는 주소는 404 이고 목록으로 가는 길이 있다', gone.status() === 404 && !!(await r.$('main a.button[href="/"]')));
  const phone = await reader({ viewport: { width: 360, height: 740 }, hasTouch: true, isMobile: true });
  await at(phone, '/conjugate-planes');
  const small = await phone.evaluate(() => ({ wide: document.documentElement.scrollWidth, head: document.querySelector('header').getBoundingClientRect().height, bar: [...document.querySelectorAll('header nav a')].filter((a) => a.offsetWidth).map((a) => a.textContent) }));
  const tray = await (await (await phone.waitForSelector('.post iframe[data-fits]')).contentFrame()).evaluate(() => { const n = document.getElementById('nav'); return [n.getBoundingClientRect().height, n.scrollWidth > n.clientWidth, document.documentElement.scrollWidth <= innerWidth]; });
  step('폰: 넘치지 않고, 장을 고르는 줄은 한 줄로 밀린다', small.wide === 360 && small.head < 75 && small.bar[0].includes('블로그') && tray[0] < 60 && tray[1] && tray[2], JSON.stringify([small, tray]));
  const words = await reader({ javaScriptEnabled: false });
  await at(words, '/duality-fourier');
  step('스크립트가 없어도 제목과 글은 읽힌다', (await words.textContent('main h1')).startsWith('맞바꾸어') && (await words.textContent('.written')).includes('## 샘플링하면'));

  // ── a blog of one's own ──
  mock.addCard({ id: 'blog', title: '블로그', description: '누구나 읽는 내 블로그', about: '', tags: ['글쓰기', '자료'], code: '', icon: '🖋️', href: '/blog', optional: true, default: true, links: [{ label: '블로그', href: '/blog' }], widgets: [] });
  await open('/blog', '.blog-make');
  step('블로그가 없어도 올라가 있는 글이 맨 위에 보이고, 만드는 자리는 그 아래다', !(await page.$('.page-head .head-tools')) && (await page.$$('main > section:first-of-type .blog-mine li:not(.dated-head)')).length === 3
    && (await page.textContent('.blog-at')).includes('blog.m00nny.kr/@') && await page.evaluate(() => document.querySelector('.blog-mine').getBoundingClientRect().bottom < document.querySelector('.blog-make').getBoundingClientRect().top));
  await shot('make');
  await page.fill('.blog-make input[name=title]', '펜과 종이'); await page.fill('.blog-make input[name=name]', 'pen'); await page.fill('.blog-make textarea', '적어 두는 곳');
  await page.click('.blog-make button[type=submit]');
  await page.waitForSelector('.page-head .head-tools');
  await page.waitForFunction(() => document.querySelectorAll('.blog-mine li:not(.dated-head)').length === 3 && document.querySelectorAll('main section').length === 1);
  step('만들면 그 이름의 목록이 되고, 위의 글이 함께 들어온다', (await page.textContent('.page-head h1')) === '펜과 종이' && (await page.getAttribute('.page-head .meta a', 'href')) === `${host.ORIGIN}/@pen` && (await page.$$eval('.blog-mine .tag', (all) => all.map((x) => x.textContent))).every((x) => x === '공개'));
  await at(r, '/conjugate-planes');
  step('밖의 전 주소는 새 자리로 이어진다', new URL(r.url()).pathname === '/@pen/conjugate-planes' && (await r.textContent('.blog-post .whose')) === '펜과 종이', r.url());

  // ── how it looks ──
  await host.beside(page.context());
  await open('/blog/look', '.settings-controls .look-preview');
  const slow = async (route) => { await sleep(300); await route.fallback(); };  // a site that takes its time: the second choice is made before the first is kept
  await page.route('**/blog/api/v1/blog', slow);
  await page.click('[data-look=palette] button:has-text("바다")');
  await page.selectOption('#heading', 'maruburi');
  for (let i = 0; i < 2; i += 1) await page.waitForResponse((x) => x.url().endsWith('/blog/api/v1/blog') && x.request().method() === 'PUT');
  await page.unroute('**/blog/api/v1/blog', slow); await sleep(100);
  step('잇달아 고른 색과 글꼴이 둘 다 남는다', (await page.$('[data-look=palette] [aria-pressed=true]:has-text("바다")')) !== null && (await page.inputValue('#heading')) === 'maruburi');
  await page.click('[data-row=list] button:has-text("그림 카드")'); await sleep(300);
  for (const [which, w, hh, c] of [['cover', 1600, 500, '#7aa5c9'], ['face', 300, 300, '#c97a5a']]) {
    const data = await page.evaluate(([x, y, f]) => { const k = document.createElement('canvas'); k.width = x; k.height = y; const g = k.getContext('2d'); g.fillStyle = f; g.fillRect(0, 0, x, y); return k.toDataURL('image/png').split(',')[1]; }, [w, hh, c]);
    const [chooser] = await Promise.all([page.waitForEvent('filechooser'), page.click(`[data-picture=${which}] button:has-text("그림 고르기…")`)]);
    await chooser.setFiles({ name: `${which}.png`, mimeType: 'image/png', buffer: Buffer.from(data, 'base64') });
    await page.waitForSelector(`[data-picture=${which}] img`);
  }
  await page.click('button:has-text("링크 추가")'); await page.fill('.blog-links input[name=url]', 'https://github.com/pen'); await page.fill('.blog-links input[name=label]', 'GitHub');
  await page.click('.blog-make button:has-text("저장")'); await sleep(300);
  await shot('look');
  const seenAs = (p) => p.evaluate(() => { const c = getComputedStyle(document.documentElement); return { accent: c.getPropertyValue('--accent').trim(), serif: c.getPropertyValue('--serif'), dark: document.documentElement.dataset.theme ?? '' }; });
  const light = await reader();
  await at(light, '/@pen');
  const worn = await seenAs(light);
  step('블로그의 모양은 누구에게나 그 모양이다: 색, 제목 글꼴, 표지와 대표 그림, 링크, 카드', worn.accent === '#1d4ed8' && worn.serif.includes('MaruBuri') && (await light.$$eval('.blog-head img', (all) => all.map((x) => x.naturalWidth))).join() === '1600,300'
    && (await light.$eval('.blog-head .links a', (x) => x.href)) === 'https://github.com/pen' && (await light.$$('.blog-list.cards li')).length === 3, JSON.stringify(worn));
  await light.screenshot({ path: `${process.env.SHOTS || '/tmp'}/blog-own.png`, fullPage: true });
  await at(light, '/');
  step('모두의 첫 화면은 사이트의 모양이고, 글마다 누구의 블로그인지 보인다', (await seenAs(light)).accent !== '#1d4ed8' && (await light.$$eval('.blog-list .whose', (all) => all.map((x) => x.textContent))).join() === '펜과 종이,펜과 종이,펜과 종이');

  // ── who reads: known by the site ──
  step('아무도 아니면 고치는 길은 보이지 않는다', (await light.$eval('header nav > a:last-child', (x) => x.textContent)) === '로그인' && !(await light.isVisible('.blog-own').catch(() => false)));
  host.reader.uid = 'tester'; host.reader.prefs = { theme: 'dark', look: { palette: 'forest', size: 'large' } };
  await at(light, '/');
  await light.waitForSelector('header nav details.me');
  const mine = await seenAs(light);
  step('사이트에 로그인했으면 공개 쪽도 안다: 이름의 메뉴가 서고, 제 테마를 입는다', (await light.textContent('header nav details.me summary')) === 'tester' && mine.accent === '#4ade80' && mine.dark === 'dark' && !(await light.$('header nav a:text-is("로그인")')), JSON.stringify(mine));
  const SITE = 'https://www.m00nny.kr/';
  step('사이트로 돌아가는 길이 보인다: 이름을 눌러도, 그 옆의 링크로도', (await light.getAttribute('#brand', 'href')) === SITE && (await light.getAttribute('header nav > a.back-home', 'href')) === SITE && await light.isVisible('header nav > a.back-home'));
  step('누구에게나 열린 앱은 사이트에 있는 제 것으로 간다', (await light.$eval('header nav a:has-text("수학 샌드박스")', (x) => x.href)) === `${SITE}apps/eq-sandbox/`);
  await light.goto(`${host.ORIGIN}/apps/eq-sandbox/`, { waitUntil: 'networkidle' });
  await light.waitForURL(`${SITE}apps/eq-sandbox/`);
  step('주소로 바로 와도 사이트의 제 것이 열린다', light.url() === `${SITE}apps/eq-sandbox/`, light.url());
  await light.goto(`${host.ORIGIN}/apps/eq-sandbox/?from=%2F%40pen%2Fconjugate-planes%2Fphase.board.json`, { waitUntil: 'networkidle' });
  await light.waitForSelector('header nav details.me');
  step('글이 여기 있는 것을 가리켜 연 주소는 여기서 열린다', new URL(light.url()).origin === host.ORIGIN, light.url());
  const narrow = await reader({ viewport: { width: 360, height: 740 }, hasTouch: true, isMobile: true });
  await at(narrow, '/@pen'); await narrow.waitForSelector('header nav a.back-home');
  step('폰에서도 보이고, 머리글이 넘치지 않는다', await narrow.isVisible('header nav a.back-home') && await narrow.evaluate(() => document.documentElement.scrollWidth <= innerWidth && document.querySelector('header nav').getBoundingClientRect().right <= innerWidth));
  await narrow.screenshot({ path: `${process.env.SHOTS || '/tmp'}/blog-narrow.png` });
  await at(light, '/@pen/conjugate-planes');
  await light.waitForSelector('.blog-own:not([hidden]) a');
  step('제 글에는 고치기가 서고, 블로그의 모양은 그대로이되 밝기와 글자 크기는 읽는 사람의 것이다', (await light.$eval('.blog-own a', (x) => /^https:\/\/www\.m00nny\.kr\/blog\/[0-9a-f]+$/.test(x.href))) && (await seenAs(light)).accent === '#60a5fa'
    && (await light.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--root-size').trim())) === '112.5%', JSON.stringify(await seenAs(light)));
  await light.screenshot({ path: `${process.env.SHOTS || '/tmp'}/blog-reader.png` });
  await light.reload(); const early = await light.evaluate(() => document.documentElement.style.getPropertyValue('--accent'));
  step('다음에는 처음부터 그 모양으로 그려진다', early === '#60a5fa', early);
  host.reader.uid = 'bob'; host.reader.prefs = {};
  await at(light, '/@pen'); await light.waitForFunction(() => document.querySelector('header nav details.me summary')?.textContent === 'bob');
  step('남의 블로그에서는 고치는 길이 없다', !(await light.isVisible('.blog-own')));
  host.reader.uid = null;
  await at(light, '/'); await light.waitForSelector('header nav a:text-is("로그인")');
  const left = await seenAs(light);
  step('로그아웃하면 그 사람의 모양도 남지 않는다', left.dark === '' && !['#4ade80', '#60a5fa'].includes(left.accent), JSON.stringify(left));

  // ── written ──
  await open('/blog', '.page-head .head-tools');
  await page.click('main .head-tools button:has-text("새 글")');
  await page.fill('dialog input[name=title]', '시험 글 하나');
  await page.click('dialog button:has-text("쓰기")');
  await page.waitForSelector('.blog-write textarea');
  const id = new URL(page.url()).pathname.split('/').pop();
  step('제목을 적으면 초안이 생기고 쓰는 화면이 열린다: 주소는 제목에서', (await page.inputValue('input[name=slug]')) === '시험-글-하나' && (await page.textContent('.blog-tools .tag')) === '초안');
  await page.fill('.blog-write textarea', '첫 줄 $x^2$가 있다.\n\n## 둘째\n\n끝.');
  await page.waitForSelector('.blog-read .katex');
  // a page to work with and a picture, dropped on the writing
  await page.evaluate(() => {
    const dt = new DataTransfer();
    dt.items.add(new File(['<!doctype html><link rel="stylesheet" href="/auth/static/style.css"><link rel="stylesheet" href="/auth/static/figure.css"><p id="n">0</p><button type="button" onclick="n.textContent=+n.textContent+1">+</button><script src="/auth/static/figure.js"></script>'], 'count.html', { type: 'text/html' }));
    dt.items.add(new File(['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle r="5"/></svg>'], 'dot.svg', { type: 'image/svg+xml' }));
    const el = document.querySelector('.blog-write'), t = document.querySelector('.blog-write textarea');
    t.setSelectionRange(t.value.length, t.value.length);
    el.dispatchEvent(new DragEvent('dragover', { dataTransfer: dt, bubbles: true, cancelable: true }));
    el.dispatchEvent(new DragEvent('drop', { dataTransfer: dt, bubbles: true, cancelable: true }));
  });
  await page.waitForSelector('.blog-read iframe[data-fits]');
  await page.waitForFunction(() => document.querySelectorAll('.blog-files li').length === 2);
  step('끌어다 놓은 파일이 붙고 본문에 자리가 생긴다', (await page.inputValue('.blog-write textarea')).endsWith('끝.\n\n![](count.html)\n\n![](dot.svg)\n\n'), JSON.stringify(await page.inputValue('.blog-write textarea')));
  const f = await (await page.$('.blog-read iframe')).contentFrame();
  await f.click('button'); await f.click('button');
  await page.fill('.blog-write textarea', (await page.inputValue('.blog-write textarea')).replace('첫 줄', '고친 첫 줄'));
  await page.waitForFunction(() => document.querySelector('.blog-read p').textContent.startsWith('고친'));
  step('글을 고쳐도 만지던 자료는 그대로다', (await f.textContent('#n')) === '2', await f.textContent('#n').catch(String));
  step('저장하기 전에는 그렇게 말한다', (await page.textContent('.blog-tools [role=status]')).includes('저장하지 않은'));
  await page.focus('.blog-write textarea');
  await page.keyboard.press('Control+s');
  await page.waitForFunction(() => !document.querySelector('.blog-tools [role=status]').textContent);
  const drafted = await r.goto(`${host.ORIGIN}/@pen/시험-글-하나`);
  step('저장한 초안은 밖에서 보이지 않는다', drafted.status() === 404);
  await page.click('.blog-tools button:has-text("공개하기")');
  await page.waitForFunction(() => document.querySelector('.blog-tools .tag').textContent === '공개');
  await at(r, '/@pen/시험-글-하나');
  step('공개하면 읽힌다: 첫째로, 파일과 함께', (await r.textContent('.post > p')).startsWith('고친 첫 줄') && !!(await r.waitForSelector('.post iframe[data-fits]')) && (await r.$eval('.post figure > img', (x) => x.naturalWidth > 0)));
  // ── a page that was not written for a post: 1280 px wide, at least as high as its window, with colours of its own ──
  await page.evaluate(() => {
    const dt = new DataTransfer(), el = document.querySelector('.blog-write'), t = document.querySelector('.blog-write textarea');
    dt.items.add(new File(['<!doctype html><style>:root{--accent:#123456}body{margin:0;min-height:100vh;background:#123456}main{width:1280px;height:640px;background:var(--accent)}</style><main></main>'], 'slide.html', { type: 'text/html' }));
    t.setSelectionRange(t.value.length, t.value.length);
    el.dispatchEvent(new DragEvent('drop', { dataTransfer: dt, bubbles: true, cancelable: true }));
  });
  const slide = '.blog-read iframe[src$="slide.html?fit"]', within = async (p, sel) => (await (await p.waitForSelector(`${sel}[data-fits]`)).contentFrame()).evaluate(() => ({ wide: innerWidth, high: innerHeight, over: document.documentElement.scrollWidth > innerWidth || document.documentElement.scrollHeight > innerHeight,
    accent: getComputedStyle(document.documentElement).getPropertyValue('--accent').trim(), main: Math.round(document.querySelector('main').getBoundingClientRect().height) }));
  await page.waitForSelector(`${slide}[data-fits]`); await sleep(300);
  const fitted = await within(page, slide);
  step('제 모양이 있는 자료는 글줄에 맞춰 놓이고, 폭도 높이도 그 안에 다 들어온다: 색은 제 것 그대로', (await page.inputValue('.blog-write textarea')).includes('![|text](slide.html)') && !fitted.over && fitted.accent === '#123456' && Math.abs(fitted.high - fitted.main) <= 1 && Math.abs(fitted.high - fitted.wide / 2) <= 2, JSON.stringify(fitted));
  const size = async (kind, width = '', height = '') => {
    await page.click('.blog-files li:has(a:text-is("slide.html")) button:has-text("크기")');
    await page.selectOption('dialog select[name=kind]', kind);
    if (width) await page.fill('dialog input[name=width]', width);
    await page.fill('dialog input[name=height]', height);
    if (kind === 'own') await shot('size');
    await page.click('dialog button[type=submit]');
    await page.waitForFunction(() => !document.querySelector('dialog')); await sleep(500);
    return /!\[([^\]]*)\]\(slide\.html\)/.exec(await page.inputValue('.blog-write textarea'))[1];
  };
  const wrote = [await size('wide'), await size('text', '', '200'), await size('own', '80%'), await size('own', '500 px', '300'), await size('own', '400')];
  step('크기는 화면에서 고르고 본문에 적힌다', wrote.join() === ',|text x200,|80%,|500x300,|400', JSON.stringify(wrote));
  await page.click('.blog-tools button:has-text("고친 것 공개하기")');
  await page.waitForFunction(() => document.querySelector('.blog-tools .tag').textContent === '공개');
  await at(r, '/@pen/시험-글-하나');
  const outer = '.post iframe[src$="slide.html?fit"]';
  await (await r.waitForSelector(outer)).scrollIntoViewIfNeeded(); await r.waitForSelector(`${outer}[data-fits]`); await sleep(200);
  const read = await within(r, outer), mid = await r.$eval(outer, (x) => { const a = x.getBoundingClientRect(), b = x.parentElement.getBoundingClientRect(); return Math.abs((a.left + a.right) - (b.left + b.right)); });
  step('읽는 곳에서도 그 크기로, 가운데에 선다', read.wide === 400 && !read.over && Math.abs(read.high - 200) <= 2 && mid <= 1 && !(await r.textContent('.post')).includes('|400'), JSON.stringify([read, mid]));
  const plain = async (name, q) => (await host.ask('public', 'GET', `/@pen/${encodeURIComponent('시험-글-하나')}/${name}${q}`)).body.toString();
  step('파일은 그대로다: 글 안에 설 때만 맞추는 것이 덧붙고, 사이트의 모양을 입은 자료에는 붙지 않는다', !(await plain('slide.html', '')).includes('data-fit') && (await plain('slide.html', '?fit')).includes('data-fit') && (await plain('count.html', '?fit')) === await plain('count.html', ''));
  await page.fill('.blog-write textarea', '아주 다른 글');
  await page.fill('input[name=slug]', '옮긴-글');
  await page.click('.blog-tools button:has-text("저장")');
  await page.waitForFunction(() => document.querySelector('.blog-tools .tag').textContent !== '공개');
  await r.goto(`${host.ORIGIN}/@pen/시험-글-하나`);
  await r.waitForSelector('.post > p');
  step('고쳐 저장한 것은 다시 공개할 때까지 밖에 없고, 옮긴 주소로는 전의 주소가 이어진다', new URL(r.url()).pathname === `/@pen/${encodeURIComponent('옮긴-글')}` && (await r.textContent('.post')).startsWith('고친 첫 줄') && (await page.textContent('.blog-tools .tag')) === '고친 뒤 공개하지 않음', `${decodeURIComponent(r.url())} · ${await page.textContent('.blog-tools .tag')}`);
  await shot('write');
  let asks = 0;
  page.once('dialog', (d) => { asks += 1; void d.dismiss(); });
  await page.fill('.blog-write textarea', '저장하지 않은 글');
  await page.click('header a[href="/calendar"]');
  await sleep(200);
  step('저장하지 않고 떠나려 하면 묻는다', asks === 1 && new URL(page.url()).pathname === `/blog/${id}`);
  await page.click('.blog-tools button:has-text("고친 것 공개하기")');
  await page.waitForFunction(() => document.querySelector('.blog-tools .tag').textContent === '공개');
  await page.click('.blog-tools button[aria-haspopup], .blog-tools button.more');
  await pick('공개 거두기');
  await page.waitForFunction(() => document.querySelector('.blog-tools .tag').textContent === '초안');
  step('공개를 거두면 밖에서 사라지고 글은 남는다', (await r.goto(`${host.ORIGIN}/@pen/옮긴-글`)).status() === 404 && (await page.inputValue('.blog-write textarea')) === '저장하지 않은 글');
  await page.click('.blog-tools button[aria-haspopup], .blog-tools button.more');
  await pick('지우기…');
  await page.click('dialog button:has-text("지우기")');
  await page.waitForSelector('.blog-mine');
  step('지우면 목록으로 돌아온다', (await page.$$('.blog-mine li:not(.dated-head)')).length === 3 && new URL(page.url()).pathname === '/blog');
  step('밖의 페이지에 오류가 없다', wrong.length === 0, wrong.join(' | ').slice(0, 400));
  host.stop();
});
