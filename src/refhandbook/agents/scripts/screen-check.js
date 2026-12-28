// Pages looked at in Chromium: every page at three widths, light and dark, on one sheet; what can be measured is counted, and
// the looks a page has when nobody chose are named. Inputs: site (a folder), paths (text: pages in it, by spaces; empty: index.html).
const fs = require('fs'), path = require('path');
const IN = process.env.IN || '/work/in', OUT = process.env.OUT || '/work/out', PW = '/opt/browser/node_modules/playwright';
if (!fs.existsSync(PW)) { console.error('this container has no browser: the unit "browser" (and "fonts") is to be added to it'); process.exit(1); }
const { chromium } = require(PW);
const SITE = path.join(IN, 'site'), read = (f) => { try { return fs.readFileSync(path.join(IN, f), 'utf8').trim(); } catch { return ''; } };
const PAGES = (read('paths') || 'index.html').split(/\s+/), WIDTHS = [390, 768, 1280], TYPES = { html: 'text/html', css: 'text/css', js: 'text/javascript', mjs: 'text/javascript', svg: 'image/svg+xml', png: 'image/png', jpg: 'image/jpeg', webp: 'image/webp', woff2: 'font/woff2', json: 'application/json' };

const MEASURE = ({ width, dark }) => {
  const seen = (e) => { const b = e.getBoundingClientRect(), s = getComputedStyle(e); return b.width > 0 && b.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0.05; };
  const rgb = (c) => { const m = c.match(/rgba?\(([\d.]+)[, ]+([\d.]+)[, ]+([\d.]+)(?:[, /]+([\d.]+))?/); return m ? [+m[1], +m[2], +m[3], m[4] === undefined ? 1 : +m[4]] : null; };
  const lum = (c) => { const f = c.slice(0, 3).map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]; };
  const near = (c, h, d = 14) => c && Math.max(...[0, 2, 4].map((i, k) => Math.abs(parseInt(h.substr(i, 2), 16) - c[k]))) <= d;
  const say = (e) => `${e.tagName.toLowerCase()}${e.className && typeof e.className === 'string' ? '.' + e.className.trim().split(/\s+/)[0] : ''} "${(e.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 40)}"`;
  const back = (e) => { for (let n = e; n; n = n.parentElement) { const s = getComputedStyle(n); if (s.backgroundImage !== 'none') return null; const c = rgb(s.backgroundColor); if (c && c[3] > 0.95) return c; } return dark ? [18, 18, 18, 1] : [255, 255, 255, 1]; };
  const own = (e) => [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
  const all = [...document.body.querySelectorAll('*')].filter(seen), text = all.filter(own), out = { overflow: [], contrast: [], lines: [], focus: [], targets: [], tells: {} };
  if (document.documentElement.scrollWidth > innerWidth + 1) out.overflow.push(`${document.documentElement.scrollWidth}px in ${innerWidth}px: ` + all.filter((e) => e.getBoundingClientRect().right > innerWidth + 1).slice(0, 3).map(say).join(', '));
  for (const e of text) {
    const s = getComputedStyle(e), c = rgb(s.color), b = back(e); if (!c || !b) continue;
    const [x, y] = [lum(c), lum(b)].sort((p, q) => q - p), r = (x + 0.05) / (y + 0.05), px = parseFloat(s.fontSize), big = px >= 24 || (px >= 18.66 && +s.fontWeight >= 700);
    if (r < (big ? 3 : 4.5)) out.contrast.push(`${r.toFixed(2)} ${say(e)}`);
  }
  for (const e of all.filter((e) => /^(P|LI|BLOCKQUOTE|DD)$/.test(e.tagName) && e.textContent.trim().length > 120)) {
    const r = document.createRange(); r.selectNodeContents(e); const tops = new Set([...r.getClientRects()].filter((q) => q.width > 2).map((q) => Math.round(q.top / 6)));
    const wide = /[\u3131-\ud7a3\u4e00-\u9fff]/.test(e.textContent) ? 50 : 80, per = e.textContent.trim().length / Math.max(1, tops.size);
    if (per > wide * 1.05) out.lines.push(`${Math.round(per)} characters a line ${say(e)}`);
  }
  const acts = all.filter((e) => e.matches('a[href], button, input:not([type=hidden]), select, textarea, [tabindex]:not([tabindex="-1"])'));
  if (width === 390) for (const e of acts) { const b = e.getBoundingClientRect(), inline = e.tagName === 'A' && getComputedStyle(e).display === 'inline'; if (!inline && (b.height < 24 || b.width < 24)) out.targets.push(`${Math.round(b.width)}×${Math.round(b.height)} ${say(e)}`); }
  const look = (e) => { const s = getComputedStyle(e); return [s.outlineStyle === 'none' ? 0 : s.outlineWidth + s.outlineColor, s.boxShadow, s.borderColor, s.backgroundColor, s.textDecorationLine].join('|'); };
  if (width === 1280) for (const e of acts.slice(0, 60)) { const was = look(e); e.focus({ focusVisible: true }); if (document.activeElement === e && look(e) === was) out.focus.push(say(e)); e.blur(); }
  // the looks that come by themselves: each is fine when it was chosen
  const T = (k, v) => { if (v && v.length) out.tells[k] = v.slice(0, 4); }, page = back(document.body) || [0, 0, 0];
  T('capitals set apart as a label above things', text.filter((e) => { const s = getComputedStyle(e), t = e.textContent.trim(); return t.length < 40 && parseFloat(s.letterSpacing) > 0.4 && (s.textTransform === 'uppercase' || (/[A-Z]{3}/.test(t) && t === t.toUpperCase())); }).map(say));
  T('facts strung on middle dots', text.filter((e) => (e.textContent.match(/ · /g) || []).length >= 2 && e.textContent.length < 120).map(say));
  T('an arrow after a link or a button', acts.filter((e) => /[→➔➜↗]\s*$/.test(e.textContent)).map(say));
  T('01 / 02 / 03', text.filter((e) => /^0\d\s*[./)]?$/.test(e.textContent.trim())).map(say));
  T('one word of a heading in another color or slant', [...document.querySelectorAll('h1, h2')].filter((h) => { const s = getComputedStyle(h); return [...h.children].some((c) => { const k = getComputedStyle(c); return c.textContent.trim() && c.textContent.trim() !== h.textContent.trim() && (k.color !== s.color || k.fontStyle !== s.fontStyle); }); }).map(say));
  T('cream page with a clay accent', near(page, 'F4F1EA', 12) && all.some((e) => { const s = getComputedStyle(e); return near(rgb(s.backgroundColor), 'D97757', 26) || near(rgb(s.color), 'D97757', 26); }) ? ['the page and its accent'] : []);
  T('near-black page with one shrill accent', lum(page) < 0.012 && Math.max(...page.slice(0, 3)) > 0 && all.some((e) => { const c = rgb(getComputedStyle(e).backgroundColor); return c && c[3] > 0.9 && Math.max(c[0], c[1], c[2]) > 215 && Math.min(c[0], c[1], c[2]) < 70; }) ? ['the page and its accent'] : []);
  const cards = all.filter((e) => { const s = getComputedStyle(e), b = e.getBoundingClientRect(); return b.width > 140 && b.height > 60 && parseFloat(s.borderTopLeftRadius) >= 6 && s.boxShadow !== 'none'; });
  const same = {}; for (const e of cards) { const s = getComputedStyle(e), k = s.borderTopLeftRadius + s.boxShadow; (same[k] ||= []).push(e); }
  T('one card, many times: same corner, same soft shadow', (Object.values(same).find((v) => v.length >= 3) || []).map(say));
  T('a gradient as decoration', all.filter((e) => /gradient/.test(getComputedStyle(e).backgroundImage)).map(say));
  T('small labels in a monospace face', text.filter((e) => { const s = getComputedStyle(e); return /mono/i.test(s.fontFamily.split(',')[0]) && parseFloat(s.fontSize) <= 13 && !e.closest('pre, code, kbd'); }).map(say));
  return out;
};

(async () => {
  const browser = await chromium.launch({ args: ['--disable-dev-shm-usage'] }), shots = [], found = { overflow: {}, contrast: {}, lines: {}, focus: {}, targets: {}, motion: {}, errors: {}, tells: {} };
  const put = (k, what, at = '') => { const v = (found[k][what] ||= []); if (at && !v.includes(at)) v.push(at); }; // one fault, and every place it is seen
  for (const dark of [false, true]) for (const width of WIDTHS) {
    const ctx = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : 900 }, colorScheme: dark ? 'dark' : 'light', hasTouch: width === 390, reducedMotion: 'reduce', locale: 'ko-KR' });
    await ctx.route('**/*', (route) => { // the folder is the whole world: nothing is fetched from outside
      const u = new URL(route.request().url()); if (u.host !== 'page.local') return u.protocol === 'data:' ? route.continue() : (put('errors', `from outside: ${u.href.slice(0, 120)}`), route.abort());
      let f = path.join(SITE, decodeURIComponent(u.pathname)); if (fs.existsSync(f) && fs.statSync(f).isDirectory()) f = path.join(f, 'index.html');
      if (!f.startsWith(SITE) || !fs.existsSync(f)) return u.pathname === '/favicon.ico' ? route.fulfill({ status: 204 }) : (put('errors', `not there: ${u.pathname}`), route.fulfill({ status: 404, body: '' }));
      return route.fulfill({ body: fs.readFileSync(f), contentType: TYPES[path.extname(f).slice(1)] || 'application/octet-stream' });
    });
    for (const p of PAGES) {
      const page = await ctx.newPage(), at = `${p} ${width}px ${dark ? 'dark' : 'light'}`; page.on('pageerror', (e) => put('errors', String(e).slice(0, 160), at));
      await page.goto(`http://page.local/${p}`, { waitUntil: 'load' }); await page.waitForTimeout(400);
      const moving = await page.evaluate(() => document.getAnimations().filter((a) => a.playState === 'running' && (a.effect?.getComputedTiming().duration || 0) > 50).map((a) => a.animationName || a.transitionProperty || 'a script\'s'));
      if (moving.length) put('motion', `still moving though reduced motion is asked: ${[...new Set(moving)].slice(0, 4).join(', ')}`, at);
      const png = await page.screenshot({ fullPage: true }); shots.push({ at, png: png.toString('base64'), width });
      const m = await page.evaluate(MEASURE, { width, dark }); for (const k of ['overflow', 'contrast', 'lines', 'focus', 'targets']) m[k].forEach((x) => put(k, x, at));
      for (const [k, v] of Object.entries(m.tells)) (found.tells[k] ||= []).push(...v.filter((x) => !(found.tells[k] || []).includes(x)));
      await page.close();
    }
    await ctx.close();
  }
  const sheet = await browser.newPage({ viewport: { width: 1500, height: 900 } });
  await sheet.setContent(`<body style="margin:16px;font:13px sans-serif;background:#ddd;display:flex;flex-wrap:wrap;gap:14px;align-items:flex-start">${shots.map((s) => `<figure style="margin:0"><figcaption style="padding:2px 0">${s.at}</figcaption><div style="max-height:900px;overflow:hidden;border:1px solid #999"><img style="display:block;width:${s.width === 390 ? 240 : s.width === 768 ? 380 : 780}px" src="data:image/png;base64,${s.png}"></div></figure>`).join('')}</body>`);
  await sheet.waitForTimeout(200); fs.mkdirSync(OUT, { recursive: true }); fs.writeFileSync(path.join(OUT, 'sheet'), await sheet.screenshot({ fullPage: true })); await browser.close();
  const n = (k) => Object.keys(found[k]).length, names = Object.keys(found.tells);
  const report = [...['errors', 'overflow', 'contrast', 'focus', 'targets', 'motion', 'lines'].flatMap((k) => [`## ${k}: ${n(k)}`, ...Object.entries(found[k]).slice(0, 12).map(([x, v]) => `- ${x}${v.length ? `  (${v.length > 3 ? `${v.length} of ${shots.length} views` : v.join('; ')})` : ''}`)]), `## looks that come by themselves: ${names.length}`, ...names.flatMap((k) => [`- ${k}`, ...found.tells[k].slice(0, 4).map((x) => `    ${x}`)])].join('\n');
  fs.writeFileSync(path.join(OUT, 'report'), report + '\n');
  fs.writeFileSync(path.join(OUT, 'values.json'), JSON.stringify({ errors: n('errors'), overflow: n('overflow'), contrast: n('contrast'), focus: n('focus'), targets: n('targets'), motion: n('motion'), lines: n('lines'), defaults: names.length }));
  console.log(report);
})().catch((e) => { console.error(e); process.exit(1); });
