// What a file's page shows of the file (web/shared/1/viewer.ts, docs/files.md §1) in Chromium, before the mock site: a picture and
// those beside it, a PDF, documents of other programs, tables, notes — and that nothing a file holds is run.
const fs = require('fs'), path = require('path'), zlib = require('zlib');
const JSZip = require('jszip');
const { run } = require('../../../web/e2e/kit');

const sample = (name) => fs.readFileSync(path.join(__dirname, 'samples', name));

/** A picture of one colour, `w` by `h`. */
function png(w, h, [r, g, b]) {
  const table = [...Array(256)].map((_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
  const crc = (d) => { let c = 0xffffffff; for (const x of d) c = table[(c ^ x) & 255] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
  const part = (name, data) => { const d = Buffer.concat([Buffer.from(name), data]), n = Buffer.alloc(4), e = Buffer.alloc(4); n.writeUInt32BE(data.length); e.writeUInt32BE(crc(d)); return Buffer.concat([n, d, e]); };
  const head = Buffer.alloc(13); head.writeUInt32BE(w, 0); head.writeUInt32BE(h, 4); head.set([8, 2, 0, 0, 0], 8);
  const row = Buffer.concat([Buffer.from([0]), Buffer.concat(Array(w).fill(Buffer.from([r, g, b])))]);
  return Buffer.concat([Buffer.from('\x89PNG\r\n\x1a\n', 'latin1'), part('IHDR', head), part('IDAT', zlib.deflateSync(Buffer.concat(Array(h).fill(row)))), part('IEND', Buffer.alloc(0))]);
}

/** A PDF of `n` pages: a line of words on each, the second in Korean by a font that is not in the file (its letters are found by a table
 * of the program's), the first with a link to the last. `pad`: bytes nobody reads, so the whole is longer than one part. */
function pdf(n, pad = 0) {
  const kids = [...Array(n)].map((_, i) => 10 + 2 * i), objects = { 1: '<< /Type /Catalog /Pages 2 0 R >>', 2: `<< /Type /Pages /Count ${n} /Kids [${kids.map((k) => `${k} 0 R`).join(' ')}] >>`,
    3: '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>', 4: '<< /Type /Font /Subtype /Type0 /BaseFont /HYSMyeongJo-Medium /Encoding /UniKS-UCS2-H /DescendantFonts [5 0 R] >>',
    5: '<< /Type /Font /Subtype /CIDFontType0 /BaseFont /HYSMyeongJo-Medium /CIDSystemInfo << /Registry (Adobe) /Ordering (Korea1) /Supplement 1 >> /FontDescriptor 6 0 R /DW 1000 >>',
    6: '<< /Type /FontDescriptor /FontName /HYSMyeongJo-Medium /Flags 6 /FontBBox [0 -148 1001 880] /ItalicAngle 0 /Ascent 880 /Descent -120 /CapHeight 718 /StemV 60 >>',
    7: `<< /Type /Annot /Subtype /Link /Rect [72 600 300 640] /Border [0 0 0] /Dest [${kids[n - 1]} 0 R /Fit] >>`, 8: `<< /Length ${pad} >>\nstream\n${'x'.repeat(pad)}\nendstream` };
  kids.forEach((k, i) => {
    const words = i === 1 ? `/F2 28 Tf 72 700 Td <${Buffer.from('둘째 쪽', 'utf16le').swap16().toString('hex')}> Tj` : `/F1 28 Tf 72 700 Td (Page ${i + 1}) Tj`, stream = `BT ${words} ET`;
    objects[k] = `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents ${k + 1} 0 R${i ? '' : ' /Annots [7 0 R]'} >>`;
    objects[k + 1] = `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`;
  });
  let out = '%PDF-1.7\n';
  const at = {}, last = Math.max(...Object.keys(objects).map(Number));
  for (const [k, o] of Object.entries(objects)) { at[k] = out.length; out += `${k} 0 obj\n${o}\nendobj\n`; }
  const table = out.length;
  out += `xref\n0 ${last + 1}\n0000000000 65535 f \n${[...Array(last)].map((_, i) => (at[i + 1] ? `${String(at[i + 1]).padStart(10, '0')} 00000 n \n` : '0000000000 65535 f \n')).join('')}trailer\n<< /Size ${last + 1} /Root 1 0 R >>\nstartxref\n${table}\n%%EOF`;
  return Buffer.from(out, 'latin1');
}

run('viewer', async ({ page, ctx, step, sleep, texts, mock, watch, provoke, BASE }) => {
  const HERE = '/files/aaaa000011112222', store = mock.of('vault').stores().get('aaaa000011112222');
  const word = await JSZip.loadAsync(sample('report.docx'));  // the same report, with a link that is a program
  word.file('word/document.xml', (await word.file('word/document.xml').async('text')).replace('</w:body>', '<w:p><w:hyperlink r:id="rBad"><w:r><w:t>나쁜 링크</w:t></w:r></w:hyperlink><w:hyperlink r:id="rGood"><w:r><w:t>좋은 링크</w:t></w:r></w:hyperlink></w:p></w:body>'));
  word.file('word/_rels/document.xml.rels', (await word.file('word/_rels/document.xml.rels').async('text')).replace('</Relationships>', ['rBad" Target="javascript:top.ran=1', 'rGood" Target="https://example.org/'].map((x) => `<Relationship Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" TargetMode="External" Id="${x}"/>`).join('') + '</Relationships>'));
  const korean = Buffer.from([0xc0, 0xcc, 0xb8, 0xa7]);  // 이름, as an old spreadsheet writes it (CP949)
  for (const [name, data] of Object.entries({
    '사진/1.png': png(1600, 900, [180, 60, 40]), '사진/2.png': png(700, 1500, [40, 120, 180]), '사진/10.png': png(60, 40, [60, 160, 90]), '사진/글.txt': '글\n', '사진/폰.heic': Buffer.from('\0\0\0\x18ftypheic'),
    'book.pdf': pdf(40, 1500000), 'report.docx': await word.generateAsync({ type: 'nodebuffer' }), 'talk.pptx': sample('talk.pptx'), 'budget.xlsx': sample('budget.xlsx'), 'notice.hwp': sample('notice.hwp'), 'notice.hwpx': sample('notice.hwpx'),
    'locked.xlsx': Buffer.from('d0cf11e0a1b11ae1' + '00'.repeat(600), 'hex'), 'broken.docx': Buffer.from('PK\0\0 not a document'), 'data.bin': Buffer.from([0, 1, 2]), 'old.csv': Buffer.concat([korean, Buffer.from(',"1,200"\n"a ""b""\nc",-3.5\n')]),
    'trip/note.md': '# 여행\n\n![바다](../사진/1.png) 식 $x^2$, [계획](plan.md)\n\n<b onclick="top.ran=1">날것</b>\n', 'plain.txt': '보통 글\n' })) store.set(name, data);
  const parts = [];
  let read = 0;  // the bytes the page was sent of a file
  page.on('response', (r) => { if (r.url().includes('/raw?')) { parts.push(r.status()); if (r.status() === 206) read += Number(r.headers()['content-length']); } });
  const open = async (name, sel, at = page) => { await at.goto(`${BASE}${HERE}?path=${encodeURIComponent(name)}`, { waitUntil: 'networkidle' }); await at.waitForSelector(sel); await sleep(250); };
  const path_ = () => new URL(page.url()).searchParams.get('path');
  const said = () => page.$eval('.file-view', (e) => e.textContent.trim());

  // ── pictures ──
  await open('사진/2.png', '.picture-stage img');
  const box = () => page.$eval('.picture-stage', (s) => { const r = s.getBoundingClientRect(), i = s.firstElementChild.getBoundingClientRect(); return { fits: i.top >= r.top - 1 && i.bottom <= r.bottom + 1 && i.left >= r.left - 1 && i.right <= r.right + 1, high: Math.round(i.height), seen: r.bottom <= innerHeight + 60 }; });
  step('사진은 제 페이지에 온전히 보이고, 몇째인지와 크기를 말한다(이름의 수대로)', (await box()).fits && (await box()).seen && (await texts('.picture-bar span')).join().includes('2 / 4') && (await texts('.picture-size')).join() === '700 × 1,500', JSON.stringify([await box(), await texts('.picture-bar span')]));
  await page.keyboard.press('ArrowRight');
  await page.waitForFunction(() => document.querySelector('.picture-stage img')?.alt === '10.png');
  step('→ 는 옆의 사진으로 간다: 사진이 아닌 파일은 건너뛰고, 작은 사진은 늘리지 않는다', path_() === '사진/10.png' && (await box()).high === 40, path_());
  await page.click('.picture-step.back'); await page.waitForFunction(() => document.querySelector('.picture-stage img')?.alt === '2.png');
  await page.click('.picture-step.back'); await page.waitForFunction(() => document.querySelector('.picture-stage img')?.alt === '1.png');
  step('‹ 로 처음까지 가면 앞으로 가는 단추가 없다', !(await page.$('.picture-step.back')) && !!(await page.$('.picture-step.next')));
  await page.click('.picture-stage img');
  await page.waitForSelector('dialog.whole[open]');
  const whole = () => page.$eval('dialog.whole', (d) => { const r = d.getBoundingClientRect(), i = d.querySelector('img').getBoundingClientRect(); return { full: r.width === innerWidth && r.height === innerHeight, name: d.querySelector('b').textContent, wide: Math.round(i.width), left: Math.round(i.left), bare: d.classList.contains('bare') }; });
  await sleep(200);
  const first = await whole();
  step('누르면 창 전체에 뜬다', first.full && first.name === '1.png' && first.wide === 1280, JSON.stringify(first));
  await page.mouse.move(640, 430); await page.mouse.wheel(0, 120); await sleep(300);
  const wheel = (await whole()).name; await page.keyboard.press('ArrowRight'); await sleep(200); const arrow = (await whole()).name;
  await page.keyboard.press('ArrowLeft'); await page.keyboard.press('ArrowLeft'); await sleep(300);
  step('휠과 화살표로 넘긴다', [wheel, arrow, (await whole()).name].join() === '2.png,10.png,1.png', [wheel, arrow].join());
  await page.mouse.dblclick(1000, 430); await sleep(350);
  const near = await whole();
  await page.mouse.move(900, 430); await page.mouse.down(); await page.mouse.move(700, 430, { steps: 4 }); await page.mouse.up(); await sleep(100);
  const moved = await whole();
  await page.mouse.wheel(0, 100); await sleep(150); const wheeled = await whole();
  await page.mouse.dblclick(640, 430); await sleep(350);
  const again = await whole();
  step('두 번 누르면 그 자리가 다가오고 끌어서 옮긴다. 다가온 동안 휠은 크기를 바꾸고, 다시 두 번이면 처음대로', near.wide === 3200 && Math.abs(moved.left - near.left + 200) <= 2 && wheeled.name === '1.png' && wheeled.wide < 3200 && again.wide === 1280 && !again.bare, JSON.stringify([near, moved, wheeled, again]));
  await page.mouse.click(640, 430); await sleep(450); const bare = await whole(); await page.keyboard.press('i'); await sleep(80);
  step('한 번 누르면 글이 숨고, I 로 돌아온다', bare.bare && !(await whole()).bare);
  await page.keyboard.press('ArrowRight'); await page.keyboard.press('Escape');
  await page.waitForFunction(() => document.querySelector('.picture-stage img')?.alt === '2.png');
  step('Esc 로 닫으면 보던 사진의 페이지다', !(await page.$('dialog.whole')) && path_() === '사진/2.png', path_());
  await open('사진/폰.heic', '.picture-stage .empty');
  step('브라우저가 못 그리는 사진은 그렇다고 말한다', (await said()).includes('HEIC'));

  // ── a PDF ──
  parts.length = read = 0;
  await open('book.pdf', '.pdf-page canvas');
  await page.waitForSelector('.pdf-page:nth-child(1) .pdf-words span');
  const sheet = (n) => page.$eval(`.pdf-page:nth-child(${n})`, (e) => ({ wide: Math.round(e.getBoundingClientRect().width), top: Math.round(e.getBoundingClientRect().top), drawn: !!e.querySelector('canvas'), words: e.querySelector('.pdf-words')?.textContent ?? '' }));
  step('PDF 는 읽는 곳만 받아 쪽마다 그린다', (await texts('.doc-page')).join().includes('/ 40') && (await sheet(1)).words === 'Page 1' && parts.filter((x) => x === 206).length >= 2 && read < 1000000 && !(await sheet(20)).drawn, JSON.stringify([await sheet(1), parts, read]));
  await page.waitForFunction(() => document.querySelector('.pdf-page:nth-child(2) .pdf-words')?.textContent);
  const ink = await page.$eval('.pdf-page:nth-child(2) canvas', (c) => { const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let n = 0; for (let i = 0; i < d.length; i += 4) if (d[i] + d[i + 1] + d[i + 2] < 300 && d[i + 3]) n++; return n; });
  step('파일에 글꼴이 없는 한글도 읽힌다', (await sheet(2)).words === '둘째 쪽' && ink > 200, `${(await sheet(2)).words} ${ink}`);
  await page.click('.doc-zoom button:last-child'); await sleep(500);
  const larger = await sheet(1), back = page.locator('.doc-zoom button').nth(1); await back.click(); await sleep(400);
  step('+ 로 커지고 가운데 단추로 처음 크기가 된다', larger.wide > 1.2 * (await sheet(1)).wide && larger.drawn, JSON.stringify([larger.wide, (await sheet(1)).wide]));
  await page.click('.pdf-page:nth-child(1) > a'); await page.waitForFunction(() => document.querySelector('.pdf-page:nth-child(40) canvas')); await sleep(300);
  step('문서 안의 링크는 그 쪽으로 가고, 먼 쪽은 놓아준다', (await sheet(40)).top < 860 && (await page.inputValue('.doc-page input')) === '40' && !(await sheet(1)).drawn, JSON.stringify([await sheet(40), await page.inputValue('.doc-page input')]));
  await page.fill('.doc-page input', '7'); await page.keyboard.press('Enter'); await page.waitForFunction(() => document.querySelector('.pdf-page:nth-child(7) .pdf-words')?.textContent); await sleep(200);
  const seventh = await sheet(7), bar = await page.$eval('.doc-bar', (e) => Math.round(e.getBoundingClientRect().bottom));
  step('쪽을 적으면 그 쪽의 처음이 막대 아래에 선다', seventh.top >= bar && seventh.top < bar + 40, JSON.stringify([seventh, bar]));
  const threads = page.workers().length;
  await page.click('.crumbs a >> nth=0'); await page.waitForSelector('table.files'); await sleep(400);
  step('떠나면 읽던 일도 끝난다', threads === 1 && page.workers().length === 0, `${threads} ${page.workers().length}`);

  // ── documents of other programs ──
  const paper = async () => (await page.waitForSelector('iframe.doc-paper')).contentFrame();
  for (const name of ['notice.hwp', 'notice.hwpx']) {
    await open(name, 'iframe.doc-paper');
    const f = await paper(); await f.waitForFunction(() => document.querySelector('.page')?.shadowRoot.querySelector('svg'));
    step(`한글 문서가 쪽으로 보인다 (${name})`, (await f.evaluate(() => document.querySelector('.page').shadowRoot.textContent.replace(/\s/g, ''))).includes('한글문서의첫줄입니다.'));
  }
  await open('report.docx', 'iframe.doc-paper');
  let f = await paper();
  const report = await f.evaluate(() => ({ pages: document.querySelectorAll('section.docx').length, words: document.body.textContent, links: [...document.querySelectorAll('a')].map((a) => `${a.textContent}:${a.getAttribute('href')}`) }));
  const tall = await page.$eval('iframe.doc-paper', (e) => [e.getBoundingClientRect().height, e.contentDocument.getElementById('pages').getBoundingClientRect().height, getComputedStyle(e).visibility]);
  step('워드 문서가 쪽으로 보이고, 프로그램인 링크는 링크가 아니다', report.pages === 2 && report.words.includes('실험 보고서') && report.words.includes('300 K') && report.links.join() === '나쁜 링크:null,좋은 링크:https://example.org/' && Math.abs(tall[0] - tall[1]) < 2 && tall[2] === 'visible', JSON.stringify([report.links, tall]));
  provoke('Blocked script execution');  // the browser says so of each
  await f.evaluate(() => { document.body.insertAdjacentHTML('beforeend', '<img src="data:,x" onerror="top.ran = 1"><a id="x" href="#" onclick="top.ran = 1">x</a>'); document.getElementById('x').click(); });
  await sleep(200);
  step('문서가 놓이는 종이에서는 무엇도 실행되지 않는다', (await page.evaluate(() => window.ran)) === undefined && !(await page.getAttribute('iframe.doc-paper', 'sandbox')).includes('allow-scripts'));
  provoke(0);
  await open('talk.pptx', 'iframe.doc-paper');
  f = await paper();
  const slides = await f.evaluate(() => [...document.querySelectorAll('.deck-slide')].map((s) => [s.textContent.replace(/\s+/g, ' ').trim(), s.offsetWidth, s.offsetHeight]));
  step('발표 자료는 슬라이드의 비율 그대로다', slides.length === 2 && slides[0][0].includes('첫 슬라이드') && slides[0][0].includes('발표하는 글') && Math.abs(slides[0][1] / slides[0][2] - 16 / 9) < .01, JSON.stringify(slides));
  await open('budget.xlsx', 'table.cells');
  const cells = () => page.$$eval('table.cells tbody tr', (rs) => rs.map((r) => [...r.querySelectorAll('td')].map((c) => c.textContent + (c.colSpan > 1 ? `×${c.colSpan}` : ''))));
  const sums = await cells();
  step('엑셀은 보이는 대로 읽는다: 원화 · 빼기의 괄호 · 백분율 · 날짜 · 합친 칸, 숨긴 시트는 없다', JSON.stringify(sums.slice(1, 3)) === '[["재료비","₩1,250,000","62.5%","2026-12-28"],["여비","(₩750,001)","37.5%","2026-01-02 09:30"]]' && sums[4][0] === '합쳐진 칸×3' && (await texts('.file-view .segs button')).join() === '예산,메모', JSON.stringify(sums));
  await page.click('.file-view .segs button:text-is("메모")'); await page.waitForFunction(() => document.querySelector('table.cells').textContent.includes('둘째 시트'));
  step('시트를 바꾼다', (await cells())[1][1] === '둘째 시트' && (await page.getAttribute('.file-view .segs button:nth-child(2)', 'aria-pressed')) === 'true');
  await open('broken.docx', '.file-view .empty');
  const broken = await said(); await open('locked.xlsx', '.file-view .empty');
  step('망가진 문서와 암호가 걸린 문서는 저마다 그렇다고 말한다', broken === '이 파일을 열지 못했습니다. 내려받아 여세요.' && (await said()) === '암호가 걸린 문서입니다. 내려받아 여세요.', `${broken} | ${await said()}`);

  // ── words ──
  await open('old.csv', 'table.cells');
  step('옛 한글(CP949)로 적은 표도 깨지지 않고, 따옴표 안의 쉼표와 줄바꿈은 칸 안에 있다', JSON.stringify(await cells()) === JSON.stringify([['이름', '1,200'], ['a "b"\nc', '-3.5']]), JSON.stringify(await cells()));
  await page.click('.folder-tools button:text-is("원문")'); await page.waitForSelector('.file-view pre');
  step('원문을 보고 돌아온다', (await said()).startsWith('이름,"1,200"'));
  await page.click('.folder-tools button:text-is("원문")'); await page.waitForSelector('table.cells');
  let late = 500;  // the words are asked for first and come last
  await page.route(/\/raw\?.*old\.csv/, async (r) => { const wait = late; late = 0; await sleep(wait); await r.fallback(); });
  await page.$eval('.folder-tools button[aria-pressed]', async (b) => { b.click(); await new Promise((r) => setTimeout(r, 30)); b.click(); }); await sleep(900);
  step('늦게 온 것이 나중에 고른 것을 덮지 않는다', late === 0 && !!(await page.$('table.cells')) && !(await page.$('.file-view pre')), await page.$eval('.file-view', (e) => e.innerHTML.slice(0, 60)));
  await page.unroute(/\/raw\?.*old\.csv/);
  await open('trip/note.md', '.file-view .note-body');
  const note = await page.$eval('.file-view .note-body', (e) => ({ head: e.querySelector('h1').textContent, img: e.querySelector('img').naturalWidth, math: !!e.querySelector('.katex'), to: new URL(e.querySelector('a').href).searchParams.get('path'), raw: !!e.querySelector('b') }));
  step('노트는 꾸며 보인다: 옆 폴더의 사진, 수식, 옆 파일로 가는 링크, 날것의 HTML 은 글일 뿐', note.head === '여행' && note.img === 1600 && note.math && note.to === 'trip/plan.md' && !note.raw, JSON.stringify(note));
  await open('plain.txt', '.file-view pre');
  step('보통 글은 전처럼 보인다', (await said()) === '보통 글' && !(await page.$('.folder-tools button:text-is("원문")')));
  await open('data.bin', '.file-view .empty');
  step('모르는 파일은 전처럼 그렇다고 말한다', (await said()).includes('보여 줄 수 없는'));

  // ── a phone ──
  const phone = await ctx.browser().newContext({ viewport: { width: 390, height: 844 }, locale: 'ko-KR', hasTouch: true, isMobile: true, deviceScaleFactor: 2 });
  await mock.install(phone);
  const small = await phone.newPage(); watch(small);
  const over = () => small.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  const wide = [];
  for (const [name, sel] of [['사진/1.png', '.picture-stage img'], ['book.pdf', '.pdf-page canvas'], ['notice.hwp', 'iframe.doc-paper'], ['report.docx', 'iframe.doc-paper'], ['talk.pptx', 'iframe.doc-paper'], ['budget.xlsx', 'table.cells'], ['trip/note.md', '.note-body']]) { await open(name, sel, small); await sleep(200); wide.push([name, await over()]); }
  step('폰: 어느 문서도 옆으로 넘치지 않는다', wide.every(([, x]) => x <= 0), JSON.stringify(wide));
  await open('사진/1.png', '.picture-stage img', small);
  await small.tap('.picture-stage img'); await small.waitForSelector('dialog.whole[open]'); await sleep(200);
  const touch = await phone.newCDPSession(small);
  const sweep = async (x0, y0, x1, y1) => { await touch.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: x0, y: y0 }] }); for (let i = 1; i <= 5; i++) await touch.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: x0 + (x1 - x0) * i / 5, y: y0 + (y1 - y0) * i / 5 }] }); await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] }); await sleep(250); };
  const shown = () => small.$eval('dialog.whole', (d) => d.querySelector('b').textContent);
  await sweep(300, 400, 80, 410); const swept = await shown(); await sweep(80, 400, 300, 410); const home = await shown();
  await touch.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: 150, y: 400, id: 1 }, { x: 240, y: 400, id: 2 }] }); await touch.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: 60, y: 400, id: 1 }, { x: 330, y: 400, id: 2 }] }); await touch.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] }); await sleep(200);
  const pinched = await small.$eval('dialog.whole img', (i) => Math.round(i.getBoundingClientRect().width));
  step('폰: 쓸어 넘기고, 두 손가락으로 다가간다', swept === '2.png' && home === '1.png' && Math.abs(pinched - 390 * 3) < 30, JSON.stringify([swept, home, pinched]));
  await small.tap('dialog.whole .whole-head button[aria-label="닫기"]'); await sleep(200);
  await small.tap('.picture-stage img'); await small.waitForSelector('dialog.whole[open]'); await sleep(200); await sweep(200, 300, 205, 620);
  step('폰: 아래로 쓸면 닫힌다', !(await small.$('dialog.whole')));
  await phone.close();
}, { width: 1280, height: 860, apps: ['files'] });
