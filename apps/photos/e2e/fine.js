// How a picture is seen, on this device (web/shared/1/fine.ts, finer.ts, fineset.ts): made larger, coloured, mapped, a file of it;
// what was chosen holds for the next one and is taken back; the pages of a book the same way; and the network, a small piece of a
// picture at a time, by WebGPU or, where the browser has not that, by WebGL 2 (here a processor stands for the graphics: slow, and the same numbers).
const { run } = require('../../../web/e2e/kit');
const fs = require('fs'), path = require('path');
const { start } = require('./site');

/** The dots of a part of the page: [r, g, b] of each, as the screen has them. */
async function dots(page, clip) {
  const png = (await page.screenshot({ clip })).toString('base64');
  return page.evaluate(async (b) => {
    const im = await createImageBitmap(await (await fetch(`data:image/png;base64,${b}`)).blob()).catch(() => null) ?? await new Promise((done) => { const i = new Image(); i.onload = () => done(i); i.src = `data:image/png;base64,${b}`; });
    const c = new OffscreenCanvas(im.width, im.height).getContext('2d'); c.drawImage(im, 0, 0);
    const d = c.getImageData(0, 0, im.width, im.height).data, out = [];
    for (let i = 0; i < d.length; i += 4 * 7) out.push([d[i], d[i + 1], d[i + 2]]);
    return out;
  }, png);
}
const apart = (a, b) => a.reduce((s, x, i) => s + Math.abs(x[0] - b[i][0]) + Math.abs(x[1] - b[i][1]) + Math.abs(x[2] - b[i][2]), 0) / a.length / 3;
const light = (x) => .2126 * x[0] + .7152 * x[1] + .0722 * x[2];

run('fine', async ({ ctx, page, step, sleep, open, shot }) => {
  const { library, books } = await start();
  const still = async () => { await page.waitForFunction(() => document.querySelector('.fine-pane')?.width > 10); await sleep(350); };
  const choose = async (label, value) => { await page.$eval(`.fine-sheet input[aria-label="${label}"]`, (el, v) => { el.value = v; el.dispatchEvent(new Event('input', { bubbles: true })); }, String(value)); await still(); };

  // ── a photo ──
  await open(`/photos/${library}?folder=${encodeURIComponent('20240501_제주')}`, '.shot img[src]');
  await page.click('.shot .shot-open');
  await page.waitForFunction(() => { const i = document.querySelector('dialog.whole img'); return i?.complete && i.naturalWidth > 900; });
  await sleep(200);
  const at = await page.$eval('dialog.whole img', (i) => { const r = i.getBoundingClientRect(); return { x: Math.round(r.left + r.width * .2), y: Math.round(r.top + r.height * .3), width: 240, height: 200 }; });
  const plain = await dots(page, at);
  step('아무것도 정하지 않으면 브라우저가 그린 그대로다: 판도 없다', !(await page.$('.fine-pane')));
  await page.click('dialog.whole [aria-label="보기 다듬기"]');
  await page.waitForSelector('.fine-sheet:not([hidden]) select');
  step('시트가 열린다: 아직은 그림 그대로', !(await page.$('.fine-pane')) && (await page.$$('.fine-map')).length === 9);
  await page.selectOption('.fine-sheet select', 'cubic');
  await still();
  const cubic = await dots(page, at);
  step('바이큐빅: 이 기기의 그래픽이 그린다, 같은 그림이다', (await page.$eval('dialog.whole img', (i) => i.style.opacity)) === '0' && apart(plain, cubic) < 2.5, `차이 ${apart(plain, cubic).toFixed(2)}`);
  await page.click('.fine-map[aria-label="반전"]');
  await still();
  const negative = await dots(page, at);
  step('컬러맵: 밝기가 정한 색이 된다', apart(negative, plain.map((x) => Array(3).fill(255 - light(x)))) < 3, `차이 ${apart(negative, plain.map((x) => Array(3).fill(255 - light(x)))).toFixed(2)}`);
  await page.click('.fine-map[aria-label="viridis"]');
  await still();
  const viridis = await dots(page, at), dark = plain.map((x, i) => [light(x), i]).sort((a, b) => a[0] - b[0]);
  step('viridis: 어두운 곳은 보라, 밝은 곳은 노랑 쪽', viridis[dark[0][1]][2] > viridis[dark[0][1]][1] && viridis[dark.at(-1)[1]][1] > viridis[dark.at(-1)[1]][2], `${viridis[dark[0][1]]} … ${viridis[dark.at(-1)[1]]}`);
  await shot('map');
  await page.click('.fine-map[aria-label="컬러맵 없음"]');
  await choose('밝기', .4);
  step('밝기', (await dots(page, at)).reduce((s, x) => s + light(x), 0) > plain.reduce((s, x) => s + light(x), 0) * 1.05);
  await choose('밝기', 0);

  // ── looked at closer: each dot as it is, or smooth ──
  const box = await page.$eval('dialog.whole .whole-stage', (e) => { const r = e.getBoundingClientRect(); return { x: r.left + r.width * .4, y: r.top + r.height / 2 }; });
  await page.selectOption('.fine-sheet select', 'near');
  await page.mouse.move(box.x, box.y);
  await page.keyboard.down('Control');
  for (let i = 0; i < 8; i++) { await page.mouse.wheel(0, -100); await sleep(30); }
  await page.keyboard.up('Control');
  await still();
  const near = await dots(page, at);
  const many = (all) => new Set(all.map((x) => x.join())).size;
  await shot('near');
  await page.selectOption('.fine-sheet select', 'lanczos');
  await still();
  const lanczos = await dots(page, at);
  await shot('lanczos');
  step('가까이: 최근접은 점이 점으로, 란초스는 그 사이가 이어진다', many(near) < many(lanczos) / 2, `빛깔 ${many(near)} · ${many(lanczos)}`);
  await page.click('dialog.whole', { position: { x: 5, y: 400 } });
  await sleep(500);
  await page.keyboard.press('0');

  // ── held up to the original, kept for the next picture, taken back ──
  if (!(await page.isVisible('.fine-sheet'))) await page.click('dialog.whole [aria-label="보기 다듬기"]');
  await page.click('.fine-more summary');
  await page.click('.fine-sheet [data-row="fine-night"] button:has-text("어둡게")');
  await still();
  const night = await dots(page, at), hold = await page.$('.fine-as button:has-text("원본 보기")');
  await hold.dispatchEvent('pointerdown');
  await sleep(250);
  const bare = await dots(page, at);
  await hold.dispatchEvent('pointerup');
  await sleep(250);
  step('누르는 동안은 원본', apart(night, plain) > 20 && apart(bare, plain) < 1 && apart(await dots(page, at), night) < 1, `${apart(night, plain).toFixed(1)} · ${apart(bare, plain).toFixed(1)}`);
  await page.keyboard.press('Escape');
  await page.keyboard.press('ArrowRight');
  await page.waitForFunction(() => { const i = document.querySelector('dialog.whole img'); return i.complete && i.naturalWidth > 900 && i.style.opacity === '0'; });
  step('다음 사진도 이대로 보인다', !(await page.isVisible('.fine-sheet')) && !!(await page.$('.fine-pane')));
  await page.keyboard.press('Escape');
  await page.waitForSelector('dialog.whole', { state: 'detached' });
  await page.click('.shot .shot-open');
  await page.waitForFunction(() => { const i = document.querySelector('dialog.whole img'); return i?.complete && i.naturalWidth > 900; });  // the small one stands in until then, and is not the same to the dot
  await still();
  step('다시 열어도 그대로다', apart(await dots(page, at), night) < 1.5);
  await page.click('dialog.whole [aria-label="보기 다듬기"]');
  await page.waitForSelector('.fine-as button');
  const [file] = await Promise.all([page.waitForEvent('download'), page.click('.fine-as button:has-text("파일로")')]);
  const png = fs.readFileSync(await file.path()), natural = await page.$eval('dialog.whole img', (i) => [i.naturalWidth, i.naturalHeight]);
  step('이 모습을 파일로: 원본 크기의 PNG', /\.png$/.test(file.suggestedFilename()) && png.readUInt32BE(16) === natural[0] && png.readUInt32BE(20) === natural[1], `${file.suggestedFilename()} ${png.readUInt32BE(16)}×${png.readUInt32BE(20)}`);
  await page.click('.fine-as button:has-text("모두 기본값으로")');
  await sleep(200);
  step('모두 처음으로: 브라우저가 그린 그대로다', !(await page.$('.fine-pane')) && apart(await dots(page, at), plain) < .5 && !(await page.evaluate(() => localStorage.getItem('fine:picture'))));
  await page.keyboard.press('Escape');
  await page.keyboard.press('Escape');

  // ── the pages of a book ──
  await open(`/photos/${books}?folder=${encodeURIComponent('만화/모험/1권')}&read=1`, '.reader .leaf img');
  await page.waitForFunction(() => [...document.querySelectorAll('.reader .leaf img')].every((i) => i.complete && i.naturalWidth));
  await page.click('.reader [aria-label="보기 다듬기"]');
  await page.click('.fine-more summary');
  await page.click('.fine-sheet [data-row="fine-night"] button:has-text("따뜻하게")');
  await still();
  await shot('book');
  const over = await page.evaluate(() => { const p = document.querySelector('.fine-pane').getBoundingClientRect(), leaves = [...document.querySelectorAll('.reader .leaf img')]; return { n: leaves.length, hid: leaves.filter((i) => i.style.opacity === '0').length, wide: Math.round(p.width) === innerWidth }; });
  step('책: 펼친 쪽이 모두 다듬어진다', over.n >= 1 && over.hid === over.n && over.wide, JSON.stringify(over));
  await page.keyboard.press('Escape');
  await page.keyboard.press('ArrowRight');
  await page.waitForFunction(() => { const all = [...document.querySelectorAll('.reader .leaf img')]; return all.length && all.every((i) => i.complete && i.style.opacity === '0'); });
  step('넘겨도 그대로다', true);
  await page.click('.reader [aria-label="보는 방법"]');
  await page.click('.reader-how button:has-text("아래로")');
  await page.waitForFunction(() => [...document.querySelectorAll('.reader-down .leaf img')].some((i) => i.style.opacity === '0'));
  await page.$eval('.reader-down', (e) => { e.scrollTop = 900; });
  await sleep(500);
  step('아래로 이어 볼 때도', await page.evaluate(() => { const o = innerHeight; return [...document.querySelectorAll('.reader-down .leaf img')].filter((i) => { const r = i.getBoundingClientRect(); return i.complete && r.bottom > 0 && r.top < o; }).every((i) => i.style.opacity === '0'); }));
  await page.evaluate(() => localStorage.removeItem('fine:book'));

  // ── the network ──
  const safe = await ctx.newPage();  // WebGPU is there for a page that came by https alone, which the mock site's do not
  await safe.route('https://mock.local/**', (r) => {
    const at = new URL(r.request().url()).pathname, file = path.join(process.env.DIST_ROOT, at.replace('/apps/site/', ''));
    if (at === '/') return r.fulfill({ contentType: 'text/html', body: '<!doctype html><title>·</title>' });
    return fs.existsSync(file) ? r.fulfill({ contentType: { '.js': 'text/javascript', '.json': 'application/json' }[path.extname(file)] ?? 'application/octet-stream', body: fs.readFileSync(file) }) : r.fulfill({ status: 404, body: '' });
  });
  await safe.goto('https://mock.local/');
  const net = await safe.evaluate(async () => {
    const m = await import('/apps/site/shared/1/finer.js');
    if (!await m.can()) return null;
    const n = 40, c = new OffscreenCanvas(n, n).getContext('2d');
    c.fillStyle = '#ddd'; c.fillRect(0, 0, n, n); c.strokeStyle = '#a33'; c.lineWidth = 2; c.beginPath(); c.moveTo(3, 5); c.lineTo(35, 33); c.stroke();
    const px = c.getImageData(0, 0, n, n), out = {};
    for (const kind of ['drawing', 'photo']) {
      const u = await m.upper(kind, .5), r = await u.larger(px, 4, 4, 32, 32, 4);
      let far = 0;
      for (let y = 0; y < 32; y++) for (let x = 0; x < 32; x++) for (let k = 0; k < 3; k++) { let s = 0; for (let j = 0; j < 4; j++) for (let i = 0; i < 4; i++) s += r.data[4 * ((4 * y + j) * 128 + 4 * x + i) + k]; far += Math.abs(s / 16 - px.data[4 * ((y + 4) * n + x + 4) + k]); }
      out[kind] = [r.width, r.height, far / 32 / 32 / 3];
      u.off();
    }
    return out;
  });
  // the same by WebGL 2, as Firefox on Android has to: on graphics that draw four at once, two, and one
  const two = net && await safe.evaluate(async () => {
    const m = await import('/apps/site/shared/1/finer.js'), n = 40, c = new OffscreenCanvas(n, n).getContext('2d'), P = WebGL2RenderingContext.prototype, was = P.getParameter, out = {};
    c.fillStyle = '#9bd'; c.fillRect(0, 0, n, n); c.fillStyle = '#420'; c.fillRect(9, 12, 20, 7); c.strokeStyle = '#fff'; c.lineWidth = 2; c.beginPath(); c.arc(20, 20, 12, 0, 5); c.stroke();
    const px = c.getImageData(0, 0, n, n), of = async (by, kind, grow) => { const u = await m.upper(kind, .5, by); if (!u) return null; const r = await u.larger(px, 3, 5, 31, 27, grow); u.off(); return r.data; };
    for (const [room, kind, grow] of [[65536, 'photo', 4], [32768, 'drawing', 2], [16384, 'drawing', 1]]) {
      P.getParameter = function (k) { return k === this.MAX_UNIFORM_BLOCK_SIZE ? room : was.call(this, k); };
      const a = await of('gpu', kind, grow), b = await of('gl', kind, grow);
      P.getParameter = was;
      out[room] = a && b && a.length === b.length ? a.reduce((most, v, i) => Math.max(most, Math.abs(v - b[i])), 0) : -1;
    }
    return out;
  });
  step('WebGPU 가 없는 브라우저에서는 WebGL 2 로 같은 그림을 그린다: 많이 그리는 기기에서도 적게 그리는 기기에서도', !two || Object.values(two).every((x) => x >= 0 && x <= 2), two ? JSON.stringify(two) : '이 빌드에 없음');
  if (two) {
    await page.addInitScript(() => {
      Object.defineProperty(Navigator.prototype, 'gpu', { get: () => undefined });
      const was = OffscreenCanvas.prototype.getContext;
      OffscreenCanvas.prototype.getContext = function (kind, how) { return was.call(this, kind, how && { ...how, failIfMajorPerformanceCaveat: false }); };  // here it is the processor
    });
    await open(`/photos/${library}?folder=${encodeURIComponent('20240501_제주')}`, '.shot img[src]');
    await page.click('.shot .shot-open');
    await page.click('dialog.whole [aria-label="보기 다듬기"]');
    const there = await page.waitForSelector('.fine-sheet select option[value="photo"]', { state: 'attached', timeout: 10000 }).then(() => true, () => false);
    step('그런 브라우저에도 AI 로 크게 보기가 있다', there && await page.evaluate(() => navigator.gpu === undefined));
  }
  step('신경망: 네 배로, 줄이면 다시 그 그림이다', net === null || ['drawing', 'photo'].every((k) => net[k][0] === 128 && net[k][1] === 128 && net[k][2] < 12), net === null ? '이 빌드에 없음' : JSON.stringify(net));
}, { args: ['--enable-unsafe-webgpu', '--use-webgpu-adapter=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
