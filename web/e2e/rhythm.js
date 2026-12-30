// The site's rules of arrangement, counted on every page (docs/frame.md §1.7): spacing, length, alignment and ratio — the
// awkwardness the user named on 2026-12-14 — as rules a page keeps or breaks, and every place one breaks listed, so the
// fixing works from the whole list and not from the few places a screenshot shows:
//   R1  controls standing on one row are of one height (a field, a choice, a button);
//   R2  what stands on a row beside a control (a link, a switch, a tag) shares the control's middle;
//   R3  a control is the scale's height (--control-h: 34–40px with a mouse, 44px with a finger) — a field, a choice, a
//       button of the button's look;
//   R4  a form's fields stand at even gaps, its button too; its heading is no closer to the first field than the
//       fields are to each other;
//   R5  Hangul is not letter-spaced;
//   R6  running text's line height is between 1.45 and 1.8;
//   R7  a control's letters are the body's size (within 6%);
//   R8  a table or a block of code stays inside its card;
//   R9  a list of terms (dl) has even rows, and each term stands on the first line of its value;
//   R10 a small mark beside a heading or a label (help's i) sits on the middle of its line;
//   R11 a table is no wider than its box (one that is scrolls sideways inside it);
//   R12 running text is the body's size (within 6%; the muted kinds — .small, .muted, .meta — have theirs) — a page does not mix sizes of the same kind of text;
//   R13 a pill (a tag, a chip) and a control's label stand on one line;
//   R14 the header's content and the page's stand on one left edge and one right edge;
//   R18 a named value of a record's card (a table on a phone) is as high as its name.
// Three windows: a phone with a finger (390px), a narrow window (768px) and a wide one (1280px). First line of the
// output: "rhythm: N pages × 3 windows, violations: M"; then each place once, with the windows it holds at.
// touched: by page
const { chromium } = require('playwright');
const fs = require('fs');
const { PAGES, BASE, context } = require('./pages');

const WINDOWS = [['finger', 390], ['mouse', 768], ['mouse', 1280]];

const RULES = () => {
  const out = [];
  const box = (el) => el.getBoundingClientRect();
  const seen = (el) => {
    const b = box(el);
    if (b.width < 1 || b.height < 1) return false;
    for (let e = el; e && e !== document.documentElement; e = e.parentElement) {
      const cs = getComputedStyle(e);
      if (cs.display === 'none' || cs.visibility === 'hidden' || cs.opacity === '0') return false;
      if (e.tagName === 'DETAILS' && !e.open && e !== el && !(el.tagName === 'SUMMARY' && el.parentElement === e)) return false;
    }
    return true;
  };
  const words = (el) => (el.textContent || el.value || el.placeholder || '').trim().replace(/\s+/g, ' ').slice(0, 14);
  const where = (el) => {
    const c = typeof el.className === 'string' ? el.className.trim().split(/\s+/).filter(Boolean).slice(0, 2) : [];
    const w = words(el);
    return el.tagName.toLowerCase() + (c.length ? '.' + c.join('.') : '') + (w ? ` "${w}"` : '');
  };
  const px = (el, p) => Number.parseFloat(getComputedStyle(el)[p]);
  const probe = document.createElement('div');
  probe.style.cssText = 'position:absolute;visibility:hidden;height:var(--control-h)';
  document.body.append(probe);
  const CH = box(probe).height;
  probe.remove();
  const bodySize = px(document.body, 'fontSize');
  const mid = (el) => { const b = box(el); return (b.top + b.bottom) / 2; };
  const firstLine = (el) => { const r = document.createRange(); r.selectNodeContents(el); const rs = [...r.getClientRects()].filter((x) => x.width > .5 && x.height > 4); return rs.length ? rs.reduce((a, b) => (b.top < a.top ? b : a)) : null; };
  const textMid = (el) => { if (!/^(A|SPAN|B)$/.test(el.tagName) && !el.classList.contains('picked')) return mid(el); const l = firstLine(el); return l ? (l.top + l.bottom) / 2 : mid(el); };
  // a button that holds rows of its own (a font's name over its sample, a tile) is a row of a list, not a control
  const listRow = (el) => /^(BUTTON|A)$/.test(el.tagName) && [...el.children].some((c) => /^(block|flex|grid)$/.test(getComputedStyle(c).display));
  const outside = (el) => el.closest('body > header, svg, .kg-canvas, .flow-canvas, .menu, .peek, dialog:not([open]), .widget-tools');
  // a control is what looks like one: a field, a choice, a button of the button's look (parts.css); a button that is a part
  // of its own (a day's number, an event, a chip, a row) is not
  const CONTROL = 'input:not([type=checkbox]):not([type=radio]):not([type=hidden]):not([type=range]):not([type=color]):not([type=file]), select:not([multiple]), button:not([class]), button.secondary, button.danger, button.primary, a.button, a.primary, .segs:not([data-look=palette])';
  const controls = [...document.querySelectorAll(CONTROL)].filter((e) => seen(e) && !outside(e) && !listRow(e) && !e.parentElement.closest('.segs'));  // a tray of choices is the control, not its pieces
  const depth = (a, top) => { let n = 0; for (let e = a; e && e !== top; e = e.parentElement) n++; return n; };
  const lca = (a, b) => { const up = new Set(); for (let e = a; e; e = e.parentElement) up.add(e); for (let e = b; e; e = e.parentElement) if (up.has(e)) return e; return null; };
  const mates = (a, b) => {
    const A = box(a), B = box(b);
    if (Math.min(A.bottom, B.bottom) - Math.max(A.top, B.top) < .5 * Math.min(A.height, B.height)) return false;
    const gap = A.left < B.left ? B.left - A.right : A.left - B.right;
    if (gap < -1 || gap > 64) return false;
    const c = lca(a, b);
    return c && !['BODY', 'MAIN', 'HTML'].includes(c.tagName) && depth(a, c) <= 4 && depth(b, c) <= 4;
  };
  // R1, R2 — a row
  const single = controls.filter((e) => e.tagName !== 'TEXTAREA');
  for (let i = 0; i < single.length; i++) for (let j = i + 1; j < single.length; j++) {
    const a = single[i], b = single[j];
    if (!mates(a, b)) continue;
    const ha = box(a).height, hb = box(b).height;
    if (Math.abs(ha - hb) > 2) out.push(['R1', `${where(a)} ${Math.round(ha)}px · ${where(b)} ${Math.round(hb)}px`]);
    else if (Math.abs(mid(a) - mid(b)) > 2) out.push(['R2', `${where(a)} · ${where(b)} ${Math.round(mid(b) - mid(a))}px`]);
  }
  const besides = [...document.querySelectorAll('main a:not(.button):not(.primary), main label.switch, main .tag, main .chip, main .picked')].filter((e) => seen(e) && !outside(e) && !e.closest('table, .widget, .note-body, p, li, dd'));
  for (const c of single) for (const o of besides) {
    if (o.contains(c) || c.contains(o) || !mates(c, o)) continue;
    const d = textMid(o) - mid(c);
    if (Math.abs(d) > 2) out.push(['R2', `${where(c)} · ${where(o)} ${Math.round(d)}px`]);
  }
  // R3 — the scale's height; R7 — the body's letters
  for (const c of controls) {
    if (c.tagName === 'TEXTAREA') continue;
    const h = box(c).height;
    if (Math.abs(h - CH) > 1.5) out.push(['R3', `${where(c)} ${Math.round(h)}px (scale ${Math.round(CH)}px)`]);
    const f = px(c, 'fontSize');
    if (Math.abs(f / bodySize - 1) > .06) out.push(['R7', `${where(c)} ${f.toFixed(1)}px (body ${bodySize.toFixed(1)}px)`]);
  }
  // R4 — a form's gaps
  for (const f of document.querySelectorAll('main form, body > section form, section.card form')) {
    if (!seen(f) || outside(f)) continue;
    const cs = getComputedStyle(f);
    if (/flex/.test(cs.display) && !/column/.test(cs.flexDirection)) continue;  // a form that is a row: R1, R2
    const own = (el) => [...el.children].flatMap((e) => (getComputedStyle(e).display === 'contents' ? own(e) : [e]));  // what stands in the form's column
    const blocks = own(f).filter((e) => seen(e) && !(e.tagName === 'INPUT' && e.type === 'hidden'));
    if (blocks.length < 2) continue;
    const gaps = [];
    for (let i = 1; i < blocks.length; i++) gaps.push(Math.round(box(blocks[i]).top - box(blocks[i - 1]).bottom));
    if (blocks.length >= 3 && Math.max(...gaps) - Math.min(...gaps) > 3) out.push(['R4', `${where(f.closest('section, .card, main') || f).slice(0, 40)}: gaps ${gaps.join(' / ')}px`]);
    const head = f.previousElementSibling;
    if (head && /^H[1-4]$/.test(head.tagName) && seen(head)) {
      const g = Math.round(box(blocks[0]).top - box(head).bottom);
      if (g < Math.min(...gaps) - 2) out.push(['R4', `heading ${where(head)} ${g}px from its first field, fields ${Math.min(...gaps)}px apart`]);
    }
  }
  // R5 — Hangul letter-spaced
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const spaced = new Set();
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    if (!/[가-힣]/.test(n.textContent)) continue;
    const el = n.parentElement;
    if (!el || spaced.has(el) || !seen(el)) continue;
    const ls = getComputedStyle(el).letterSpacing;
    if (ls !== 'normal' && Math.abs(Number.parseFloat(ls)) > .2) { spaced.add(el); out.push(['R5', `${where(el)} ${ls}`]); }
  }
  // R6 — line height; R12 — running text's size
  for (const el of document.querySelectorAll('main p, main li, main dd, body > section p')) {
    if (!seen(el) || outside(el) || el.closest('.widget, pre, .note-body, .tree, .kg-rows, .menu')) continue;
    if ((el.textContent || '').trim().length < 40) continue;
    const lh = px(el, 'lineHeight'), fz = px(el, 'fontSize');
    if (box(el).height < 1.8 * (lh || fz * 1.2)) continue;   // one line: no line height to see
    const r = lh / fz;
    if (!(r >= 1.45 && r <= 1.8)) out.push(['R6', `${where(el)} ${Number.isFinite(r) ? r.toFixed(2) : 'normal'}`]);
    if (!el.closest('.small, .muted, .meta') && Math.abs(fz / bodySize - 1) > .06) out.push(['R12', `${where(el)} ${fz.toFixed(1)}px (body ${bodySize.toFixed(1)}px)`]);
  }
  // R8, R11 — what stays in its box
  for (const el of document.querySelectorAll('main table, main pre, main code.address, main img, main .secret, body > section pre')) {
    if (!seen(el) || outside(el)) continue;
    const wrap = el.closest('.table-wrap');
    if (wrap) { if (el.scrollWidth > wrap.clientWidth + 1) out.push(['R11', `${where(el.closest('section, .card') || wrap).slice(0, 30)} ${el.scrollWidth}px in ${wrap.clientWidth}px`]); continue; }
    const c = el.parentElement.closest('.card, section, main');
    const held = el.closest('.cells-wrap') ?? el;  // a file's cells are a sheet of any size, seen through a box that scrolls: the box is what has to stay
    if (c && box(held).right > box(c).right + 1) out.push(['R8', `${where(el)} ${Math.round(box(held).right - box(c).right)}px past ${where(c).slice(0, 30)}`]);
  }
  // R9 — a list of terms
  for (const dl of document.querySelectorAll('main dl, body > section dl')) {
    if (!seen(dl) || outside(dl)) continue;
    const kids = [...dl.children].filter(seen);
    const rows = [];
    for (let i = 0; i + 1 < kids.length; i += 2) if (kids[i].tagName === 'DT' && kids[i + 1].tagName === 'DD') rows.push([kids[i], kids[i + 1]]);
    if (rows.length < 2) continue;
    const gaps = [];
    for (let i = 1; i < rows.length; i++) {
      const prev = Math.max(box(rows[i - 1][0]).bottom, box(rows[i - 1][1]).bottom), top = Math.min(box(rows[i][0]).top, box(rows[i][1]).top);
      gaps.push(Math.round(top - prev));
    }
    if (Math.max(...gaps) - Math.min(...gaps) > 3) out.push(['R9', `${where(dl.closest('section, .card') || dl).slice(0, 30)}: row gaps ${gaps.join(' / ')}px`]);
    const baseline = (el) => {
      const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      let n = w.nextNode();
      while (n && !n.textContent.trim()) n = w.nextNode();
      if (!n) return null;
      const s = document.createElement('span');
      s.style.cssText = 'display:inline-block;width:0;height:0;vertical-align:baseline';
      n.parentNode.insertBefore(s, n);
      const y = box(s).top;
      s.remove();
      return y;
    };
    for (const [dt, dd] of rows) {
      const a = baseline(dt), b = baseline(dd);
      if (a !== null && b !== null && Math.abs(a - b) > 1.5) { out.push(['R9', `${where(dt)} ${Math.round(b - a)}px off its value's baseline`]); break; }
    }
  }
  // R13 — one line
  for (const el of [...document.querySelectorAll('main .tag, main .chip, body > section .tag'), ...single.filter((c) => c.tagName !== 'INPUT' && c.tagName !== 'SELECT')]) {
    if (!seen(el) || outside(el)) continue;
    const bands = [];
    const tw = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let n = tw.nextNode(); n; n = tw.nextNode()) {
      if (!n.textContent.trim()) continue;
      const r = document.createRange(); r.selectNodeContents(n);
      for (const x of r.getClientRects()) {
        if (x.width < .5) continue;
        const m = (x.top + x.bottom) / 2;
        if (!bands.some(([t, b]) => m >= t && m <= b)) bands.push([x.top, x.bottom]);
      }
    }
    if (bands.length > 1) out.push(['R13', `${where(el)} in ${bands.length} lines`]);
  }
  // R14 — the header's edges are the page's
  const head = document.querySelector('body > header'), page = document.querySelector('main');
  if (head && page && seen(head) && seen(page)) {
    const edge = (el) => { const b = box(el), cs = getComputedStyle(el); return [b.left + px(el, 'paddingLeft'), b.right - px(el, 'paddingRight')]; };
    const [hl, hr] = edge(head), [pl, pr] = edge(page);
    if (Math.abs(hl - pl) > 1.5 || Math.abs(hr - pr) > 1.5) out.push(['R14', `header ${Math.round(hl)}–${Math.round(hr)} · page ${Math.round(pl)}–${Math.round(pr)}`]);
  }
  // R18 — a named value's row holds its name: a name of two lines does not reach into the next row
  for (const td of document.querySelectorAll('main td[data-label]')) {
    if (!seen(td)) continue;
    const name = getComputedStyle(td, '::before'), h = parseFloat(name.height);
    if (name.content !== 'none' && h > box(td).height + 1) out.push(['R18', `${td.dataset.label} ${Math.round(h)}px in a row of ${Math.round(box(td).height)}px`]);
  }
  // R10 — a mark on its line
  for (const m of document.querySelectorAll('details.help > summary')) {
    if (!seen(m) || outside(m)) continue;
    const host = m.parentElement.parentElement;
    let before = m.parentElement.previousSibling;
    while (before && before.nodeType === 3 && !before.textContent.trim()) before = before.previousSibling;
    if (!before) continue;
    const r = document.createRange(); r.selectNodeContents(before);
    const all = r.getClientRects(), line = all[all.length - 1];
    if (line && Math.abs(mid(m) - (line.top + line.bottom) / 2) > 2) out.push(['R10', `${where(host)} ${Math.round(mid(m) - (line.top + line.bottom) / 2)}px`]);
  }
  return out;
};

(async () => {
  const browser = await chromium.launch({ args: ['--no-sandbox'] });
  const found = new Map();
  let count = 0;
  for (const [kind, width] of WINDOWS) {
    const ctx = await context(browser, kind === 'finger', width);
    const page = await ctx.newPage();
    for (const [path, ready] of PAGES) {
      try {
        await page.goto(`${BASE}${path}`, { waitUntil: 'networkidle' });
        await page.waitForSelector(ready, { timeout: 8000 });
        await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
      } catch (e) { const k = `R0 · ${path} · the page did not open`; if (!found.has(k)) found.set(k, { at: [] }); found.get(k).at.push(width); continue; }
      count++;
      for (const [rule, detail] of await page.evaluate(RULES)) {
        const key = `${rule} · ${path} · ${detail.replace(/-?\d+(\.\d+)?px/g, '#')}`;
        if (!found.has(key)) found.set(key, { rule, path, detail, at: [] });
        if (!found.get(key).at.includes(width)) found.get(key).at.push(width);
      }
    }
    await ctx.close();
  }
  await browser.close();
  const by = {};
  for (const v of found.values()) by[v.rule || 'R0'] = (by[v.rule || 'R0'] || 0) + 1;
  console.log(`rhythm: ${PAGES.length} pages × ${WINDOWS.length} windows (${count} measures), violations: ${found.size} — ${Object.entries(by).sort().map(([r, n]) => `${r} ${n}`).join(', ')}`);
  for (const [k, v] of [...found].sort()) console.log(`BAD  ${v.rule ? `${v.rule} · ${v.path} · ${v.detail}` : k} · at ${v.at.join(', ')}`);
  fs.writeFileSync('out/rhythm.json', JSON.stringify([...found.values()], null, 1));
  process.exit(found.size ? 1 : 0);
})().catch((e) => { console.log(`rhythm: exception: ${e && e.stack || e}`); process.exit(2); });
