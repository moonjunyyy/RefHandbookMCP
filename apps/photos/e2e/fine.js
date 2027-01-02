// How a picture is seen, on this device (web/shared/1/fine.ts, finer.ts, fineset.ts): made larger, coloured, mapped, a file of it;
// what was chosen holds for the next one and is taken back; the pages of a book the same way; and the networks (finer.ts), by WebGPU and by
// WebGL 2, held to the same worked out plainly (here a processor stands for the graphics: slow, and the same numbers), and how they are chosen and set.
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

/** Networks made up for this, small ones of each shape there is (web/shared/1/finer-net.ts), and their numbers: what comes out is the picture, a little lighter
 * and with a small grain, so that it is seen that one drew it. The sites' own are tried where the build has them. */
function networks() {
  let seed = 7;
  const grain = (by) => { seed = (seed * 16807) % 2147483647; return (seed / 2147483647 - .5) * by; };
  const half = (v) => { const x = Math.abs(v), sign = v < 0 ? 0x8000 : 0; if (x < 2 ** -14) return sign | Math.round(x * 2 ** 24); const e = Math.floor(Math.log2(x)); return sign | (((e + 15) << 10) + Math.round((x / 2 ** e - 1) * 1024)); };
  const file = (row, colours, lighter) => {
    const all = [];
    row.forEach(({ i, o, bend, add }, n) => {
      const end = n === row.length - 1;
      for (let to = 0; to < o; to++) for (let from = 0; from < i; from++) for (let d = 0; d < 9; d++) {
        // the first number of a dot is how light it is, handed from one to the next: where another's are added, it is in those already
        const light = colours === 1 && d === 4 && (n === 0 ? (to === 0 ? [.2126, .7152, .0722][from] : 0) : (end || (to === 0 && add === undefined)) && from === 0 ? 1 : 0);
        all.push(half(light + grain(end ? .004 : .05)));
      }
      for (let to = 0; to < o; to++) all.push(half(end ? lighter : grain(.02)));
      if (bend === 'prelu') for (let to = 0; to < o; to++) all.push(half(.2 + grain(.2)));
    });
    return Buffer.from(new Uint16Array(all).buffer);
  };
  const own = { by: '시험', licence: 'CC0', home: 'https://example.org/' }, files = {}, nets = [];
  const add = (id, scale, colours, under, row, n = 1) => {
    const names = Array.from({ length: n }, (_, k) => `assets/made-${id}-${k}.bin`);
    names.forEach((name, k) => { files[name] = file(row, colours, .05 - .03 * k); });
    nets.push({ id, for: id.split('-')[0], scale, colours, under, row, files: names, bytes: names.reduce((s, x) => s + files[x].length, 0), name: `made ${id}`, ...own });
  };
  const bent = (i, o) => ({ i, o, bend: 'prelu' });
  add('photo', 4, 3, 'near', [bent(3, 16), bent(16, 16), { i: 16, o: 48, bend: '' }], 2);
  add('photo-near', 2, 3, 'near', [bent(3, 32), bent(32, 32), { i: 32, o: 12, bend: '' }]);
  add('drawing-light', 2, 1, 'line', [{ i: 3, o: 16, bend: '' }, { i: 16, o: 16, bend: 'relu' }, { i: 16, o: 16, bend: '', add: 0 }, { i: 16, o: 4, bend: '' }]);
  add('drawing-near', 2, 1, 'line', [{ i: 3, o: 24, bend: '' }, { i: 24, o: 24, bend: 'silu' }, { i: 24, o: 24, bend: 'silu' }, { i: 24, o: 24, bend: '', add: 0 }, { i: 24, o: 24, bend: 'silu' }, { i: 24, o: 24, bend: '', add: 3 }, { i: 24, o: 24, bend: '', add: 0 }, { i: 24, o: 4, bend: '' }]);
  return { nets, files };
}
/** In a page: what a network comes to, worked out plainly, a number after another: r, g, b of each dot, 0 to 255 and what lies beyond. */
const PLAINLY = `async (net, px, clean) => {
  const { width: W, height: H, data } = px, S = net.scale, float = (v) => { const e = (v >> 10) & 31, m = v & 1023; return (v & 32768 ? -1 : 1) * (e ? 2 ** (e - 15) * (1 + m / 1024) : m * 2 ** -24); };
  const files = await Promise.all(net.files.map(async (f) => Array.from(new Uint16Array(await (await fetch('/apps/site/shared/1/' + f)).arrayBuffer()), float)));
  const all = Float64Array.from(files[0], (v, i) => (files[1] ? (1 - clean) * v + clean * files[1][i] : v)), gave = [];
  let x = Float64Array.from({ length: W * H * 3 }, (_, n) => data[4 * Math.floor(n / 3) + n % 3] / 255), at = 0;
  for (const { i: I, o: O, bend, add } of net.row) {
    const w = all.subarray(at, at += I * O * 9), plus = all.subarray(at, at += O), low = bend === 'prelu' ? all.subarray(at, at += O) : null, y = new Float64Array(W * H * O);
    for (let v = 0; v < H; v++) for (let u = 0; u < W; u++) for (let o = 0; o < O; o++) {
      let s = plus[o];
      for (let d = 0; d < 9; d++) { const a = u + d % 3 - 1, b = v + Math.floor(d / 3) - 1; if (a >= 0 && b >= 0 && a < W && b < H) for (let i = 0; i < I; i++) s += w[(o * I + i) * 9 + d] * x[(b * W + a) * I + i]; }
      y[(v * W + u) * O + o] = (bend === 'silu' ? s / (1 + Math.exp(-s)) : bend === 'relu' ? Math.max(0, s) : bend === 'prelu' && s < 0 ? s * low[o] : s) + (add === undefined ? 0 : gave[add][(v * W + u) * O + o]);
    }
    gave.push(x = y);
  }
  const dot = (u, v, c) => data[4 * (Math.min(H - 1, Math.max(0, v)) * W + Math.min(W - 1, Math.max(0, u))) + c] / 255, out = new Float64Array(W * H * S * S * 3), n = net.row.at(-1).o;
  for (let v = 0; v < H * S; v++) for (let u = 0; u < W * S; u++) {
    const a = Math.floor(u / S), b = Math.floor(v / S), s = (v % S) * S + u % S, p = (u + .5) / S - .5, q = (v + .5) / S - .5, f = p - Math.floor(p), g = q - Math.floor(q);
    const under = [0, 1, 2].map((c) => (net.under === 'near' ? dot(a, b, c) : net.under === 'line' ? (1 - g) * ((1 - f) * dot(Math.floor(p), Math.floor(q), c) + f * dot(Math.floor(p) + 1, Math.floor(q), c)) + g * ((1 - f) * dot(Math.floor(p), Math.floor(q) + 1, c) + f * dot(Math.floor(p) + 1, Math.floor(q) + 1, c)) : 0));
    const light = .2126 * under[0] + .7152 * under[1] + .0722 * under[2];
    for (let c = 0; c < 3; c++) out[3 * (v * W * S + u) + c] = 255 * (under[c] + (net.colours === 3 ? x[(b * W + a) * n + c * S * S + s] : x[(b * W + a) * n + s] - light));
  }
  return out;
}`;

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
  await page.click('.reader-how button:has-text("자동")');
  await page.evaluate(() => localStorage.removeItem('fine:book'));

  // ── the networks: by both ways to the graphics, held to the same worked out plainly ──
  const made = networks(), SHARED = '/apps/site/shared/1/', type = (at) => ({ '.js': 'text/javascript', '.json': 'application/json' }[path.extname(at)] ?? 'application/octet-stream');
  const own = (at) => (at === `${SHARED}larger.json` ? Buffer.from(JSON.stringify({ nets: made.nets })) : made.files[at.replace(SHARED, '')]);
  const safe = await ctx.newPage();  // WebGPU is there for a page that came by https alone, which the mock site's do not
  let whose = own;
  await safe.route('https://mock.local/**', (r) => {
    const at = new URL(r.request().url()).pathname, file = path.join(process.env.DIST_ROOT, at.replace('/apps/site/', ''));
    if (at === '/') return r.fulfill({ contentType: 'text/html', body: '<!doctype html><title>·</title>' });
    const body = whose(at) ?? (fs.existsSync(file) ? fs.readFileSync(file) : null);
    return body ? r.fulfill({ contentType: type(at), body }) : r.fulfill({ status: 404, body: '' });
  });
  /** Each network the page has, by each way, on graphics that draw four at once, two and one: how far it is from the plain working, and a part of it, smaller, from the whole. */
  const far = async (rooms) => {
    await safe.goto('https://mock.local/');
    return safe.evaluate(async ([plainly, rooms_]) => {
      const m = await import('/apps/site/shared/1/finer.js'), worked = (0, eval)(plainly), W = 22, H = 18, c = new OffscreenCanvas(W, H).getContext('2d'), P = WebGL2RenderingContext.prototype, was = P.getParameter, out = {};
      c.fillStyle = '#9bd'; c.fillRect(0, 0, W, H); c.fillStyle = '#420'; c.fillRect(3, 5, 12, 5); c.strokeStyle = '#eda'; c.lineWidth = 2; c.beginPath(); c.arc(11, 9, 6, 0, 5); c.stroke();
      const px = c.getImageData(0, 0, W, H), cut = (v) => Math.min(255, Math.max(0, v));
      for (const net of await m.nets()) {
        const want = await worked(net, px, .3), S = net.scale;
        for (const [way, room] of [['gpu', 0], ...rooms_.map((x) => ['gl', x])]) {
          P.getParameter = function (k) { return room && k === this.MAX_UNIFORM_BLOCK_SIZE ? room : was.call(this, k); };
          const u = await m.upper(net.id, .3, way, true);
          P.getParameter = was;
          if (!u) { out[`${net.id} ${way}`] = -1; continue; }
          const r = await u.larger(px, 0, 0, W, H, S), part = await u.larger(px, 3, 5, 10, 8, 1);
          let most = 0;
          for (let i = 0; i < W * H * S * S; i++) for (let k = 0; k < 3; k++) most = Math.max(most, Math.abs(r.data[4 * i + k] - cut(want[3 * i + k])));
          for (let y = 0; y < 8; y++) for (let x = 0; x < 10; x++) for (let k = 0; k < 3; k++) { let s = 0; for (let j = 0; j < S * S; j++) s += want[3 * (((y + 5) * S + Math.floor(j / S)) * W * S + (x + 3) * S + j % S) + k]; most = Math.max(most, Math.abs(cut(s / S / S) - part.data[4 * (y * 10 + x) + k])); }
          u.off();
          out[`${net.id} ${way}${room ? ` ${room >> 10}k` : ''}`] = Number(most.toFixed(1));
        }
      }
      return out;
    }, [PLAINLY, rooms]);
  };
  const near_ = (all) => Object.values(all).every((x) => x >= 0 && x < 4), worst = (all) => `${Object.keys(all).length} 가지, 가장 먼 것 ${Object.entries(all).sort((a, b) => (a[1] < 0 ? -1 : b[1] < 0 ? 1 : b[1] - a[1])).slice(0, 3).map((x) => x.join(' ')).join(', ')}`;
  const small = await far([65536, 32768, 16384]);
  step('신경망의 꼴마다 WebGPU 와 WebGL 2 가 하나씩 셈한 것과 같은 그림을 그린다: 많이 그리는 기기에서도 적게 그리는 기기에서도', Object.keys(small).length === 16 && near_(small), worst(small));
  whose = () => null;
  const real = await far([65536]);
  step('이 빌드에 있는 신경망도 그렇다', near_(real), Object.keys(real).length ? worst(real) : '이 빌드에 없음');
  whose = own;
  await safe.goto('https://mock.local/');
  const turns = await safe.evaluate(async () => {
    const m = await import('/apps/site/shared/1/finer.js'), px = new ImageData(30, 30), went = [];
    px.data.fill(200);
    const u = await m.upper('drawing-light', 0, '', true);
    for (let i = 0; i < 10; i++) { await u.larger(px, 2, 2, 26, 26, 2); went.push(u.pace().way); }
    u.off();
    const kept = JSON.parse(localStorage.getItem('finer:way')), again = await m.upper('photo-near', 0, '', true);
    await again.larger(px, 2, 2, 26, 26, 2);
    return { went, kept: kept?.way, again: again.pace().way, other: (await (async () => { const o = await m.upper('photo-near', 0, kept.way === 'gl' ? 'gpu' : 'gl', true); await o.larger(px, 2, 2, 26, 26, 2); return o.pace().way; })()) };
  });
  step('두 길이 있으면 첫 조각들을 번갈아 그려 보고 빠른 쪽으로 가며, 다음에도 그 길로 간다. 정해 주면 정한 길로', new Set(turns.went.slice(0, 8)).size === 2 && turns.went.slice(8).every((x) => x === turns.kept) && turns.again === turns.kept && turns.other !== turns.kept, JSON.stringify(turns));

  // ── the same as it is chosen: in a browser without WebGPU, as Firefox on Android is ──
  await page.addInitScript(() => {
    Object.defineProperty(Navigator.prototype, 'gpu', { get: () => undefined });
    const was = OffscreenCanvas.prototype.getContext, read = WebGL2RenderingContext.prototype.readPixels;
    OffscreenCanvas.prototype.getContext = function (kind, how) { return was.call(this, kind, how && { ...how, failIfMajorPerformanceCaveat: false }); };  // here it is the processor
    window.pieces = 0;
    WebGL2RenderingContext.prototype.readPixels = function (...of) { window.pieces += 1; return read.apply(this, of); };
  });
  await page.route('**/apps/site/shared/1/larger.json', (r) => r.fulfill({ contentType: 'application/json', body: own(`${SHARED}larger.json`) }));
  await page.route('**/apps/site/shared/1/assets/made-*', (r) => r.fulfill({ contentType: 'application/octet-stream', body: own(new URL(r.request().url()).pathname) }));
  /** When no piece has been drawn for a while. */
  const quiet = async () => { for (let was = -1; ;) { const n = await page.evaluate(() => window.pieces); if (n === was) return n; was = n; await sleep(1800); } };
  const sums = (all) => all.reduce((s, x) => s + light(x), 0) / all.length;
  await page.setViewportSize({ width: 640, height: 860 });  // the photo is seen smaller than it is
  await open(`/photos/${library}?folder=${encodeURIComponent('20240501_제주')}`, '.shot img[src]');
  await page.click('.shot .shot-open');
  await page.waitForFunction(() => { const i = document.querySelector('dialog.whole img'); return i?.complete && i.naturalWidth > 900; });
  await sleep(200);
  Object.assign(at, await page.$eval('dialog.whole img', (i) => { const r = i.getBoundingClientRect(); return { x: Math.round(r.left + 10), y: Math.round(r.top + r.height * .3) }; }));  // beside the sheet
  await page.click('dialog.whole [aria-label="보기 다듬기"]');
  await page.waitForSelector('.fine-sheet optgroup[label="AI"] option', { state: 'attached' });
  const named = await page.$$eval('.fine-sheet optgroup[label="AI"] option', (all) => all.map((o) => o.textContent));
  step('그런 브라우저에도 AI 가 있고, 무엇에 쓰는 것인지로 고른다', named.length === 4 && named.every((x) => /^(사진|그림) · /.test(x)) && await page.evaluate(() => navigator.gpu === undefined), named.join(' / '));
  await page.selectOption('.fine-sheet select', 'cubic');
  await still();
  const fit = sums(await dots(page, at));
  await page.selectOption('.fine-sheet select', 'drawing-light');
  await quiet();
  const first = await page.evaluate(() => window.pieces), plainest = sums(await dots(page, at));
  await shot('net');
  await page.click('.fine-more[data-row="fine-net"] summary');
  await page.click('.fine-more[data-row="fine-net"] label.switch:has-text("원본보다 작게")');
  const all_ = await quiet(), seenSmall = sums(await dots(page, at)), k = await page.$eval('dialog.whole img', (i) => i.getBoundingClientRect().width / i.naturalWidth * devicePixelRatio);
  step('원본보다 작게 볼 때는 쓰기로 해야 쓴다', k < .9 && first <= 2 && Math.abs(plainest - fit) < 1 && all_ > 20 && seenSmall - fit > 5, `${k.toFixed(2)} 배, 조각 ${first} → ${all_}, 밝기 ${fit.toFixed(1)} · ${plainest.toFixed(1)} · ${seenSmall.toFixed(1)}`);
  await choose('세기', .5);
  const halfway = sums(await dots(page, at));
  await choose('세기', 0);
  const none = sums(await dots(page, at));
  step('세기: 반이면 반만, 0 이면 없는 것과 같다', Math.abs(halfway - (fit + seenSmall) / 2) < 1.5 && Math.abs(none - fit) < .6, `${halfway.toFixed(1)} · ${none.toFixed(1)}`);
  await choose('세기', 1);
  const [big] = await Promise.all([page.waitForEvent('download', { timeout: 120000 }), page.click('.fine-as button:has-text("파일로")')]), large = fs.readFileSync(await big.path());
  step('파일은 그 신경망이 그리는 만큼 크다', / x2\.png$/.test(big.suggestedFilename()) && large.readUInt32BE(16) === 2 * natural[0], `${big.suggestedFilename()} ${large.readUInt32BE(16)}×${large.readUInt32BE(20)}`);
  step('누구의 것인지, 한 조각에 얼마나 걸리는지 적혀 있다', /made drawing-light · 시험 · CC0/.test(await page.textContent('.fine-more[data-row="fine-net"]')) && /\d+ ms · WebGL 2/.test(await page.textContent('.fine-more[data-row="fine-net"]')) && !(await page.$('[data-row="fine-by"]')), (await page.textContent('.fine-more[data-row="fine-net"]')).slice(-80));
  await shot('net-set');
  await page.evaluate(() => localStorage.removeItem('fine:picture'));
  await page.setViewportSize({ width: 1280, height: 860 });

  // the page that is turned to next is drawn before it is looked at, unless that is taken back
  const read = async (ahead) => {
    await page.evaluate((on) => { localStorage.setItem('fine:book', JSON.stringify({ way: 'drawing-light', always: true })); localStorage.setItem('fine:device', JSON.stringify({ ahead: on })); }, ahead);
    await open(`/photos/${books}?folder=${encodeURIComponent('만화/모험/1권')}&read=1`, '.reader .leaf img');
    await page.waitForSelector('.fine-pane', { state: 'attached' });
    const of = await page.$$eval('.reader .leaf img', (all) => all.reduce((s, i) => s + Math.ceil(i.naturalWidth / 176) * Math.ceil(i.naturalHeight / 176), 1));  // one more: the picture it tries itself on
    await page.waitForFunction((n) => window.pieces >= n, ahead ? of + 1 : of, { timeout: 90000 });
    return { seen: of, drawn: await quiet() };
  };
  await open(`/photos/${books}?folder=${encodeURIComponent('만화/모험/1권')}&read=1`, '.reader .leaf img');
  await page.click('.reader [aria-label="보는 방법"]');
  await page.click('.reader-how button:has-text("한 쪽")');
  await sleep(400);
  const on = await read(true), off = await read(false);
  step('다음 쪽은 보기 전에 그려 둔다; 끄면 보이는 것만', on.drawn === 2 * on.seen - 1 && off.drawn === off.seen, JSON.stringify({ on, off }));
  await page.evaluate(() => { localStorage.removeItem('fine:book'); localStorage.removeItem('fine:device'); });
}, { args: ['--enable-unsafe-webgpu', '--use-webgpu-adapter=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
