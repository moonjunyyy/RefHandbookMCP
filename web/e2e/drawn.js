// How a drawn flow is judged (docs/blockflow.md, "The drawing"): arrows that lie on one another, over a block, or cross; and flows
// made up at random to judge it by, the same for the same number.

const chance = (s) => () => { s = (s + 0x6D2B79F5) | 0; let t = Math.imul(s ^ (s >>> 15), 1 | s); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
/** Letters put into boxes (tests/portal/test_blockflow.py): `n` blocks, each leading to some below it, a few to none and from none. */
function made(seed, n) {
  const r = chance(seed), one = (xs) => xs[Math.floor(r() * xs.length)], blocks = [];
  for (let i = 0; i < n; i++) {
    const k = r(), id = `b${i + 1}`;
    blocks.push(k < .5 ? { id, kind: 'ask', if: { any: false, of: Array.from({ length: 1 + Math.floor(r() * 3) }, () => ({ field: 'subject', op: 'has', value: one(['원고', '회의', '세미나 안내', 'Vol.']) })) } }
      : k < .7 ? { id, kind: 'make', name: '몇째', how: 'text', text: '{호}번째', find: '', with: '', sum: '' } : { id, kind: 'box', box: '여름호/020' });
  }
  const to = (i) => (i + 1 >= n || r() < .12 ? '' : `b${Math.min(n, i + 2 + (r() < .55 ? 0 : Math.floor(r() * Math.min(5, n - i - 1))))}`);
  blocks.forEach((b, i) => { if (b.kind === 'ask') { b.yes = to(i); b.no = i + 1 < n ? `b${i + 2}` : ''; } else b.then = to(i); });
  return { start: 'b1', blocks };
}

/** What is on the page: each arrow with where it leads and its straight pieces, each block with its box, each word on an arrow with its. */
const seen = (page, flow) => page.evaluate((flow) => {
  const at = (e) => { const m = /translate\(([-\d.]+),([-\d.]+)\)/.exec(e.getAttribute('transform')); return { x: +m[1], y: +m[2] }; };
  const pieces = (d) => {
    const out = []; let x = 0, y = 0;
    for (const m of d.matchAll(/([MLHVQ])([^MLHVQ]*)/g)) {
      const v = m[2].trim().split(/[ ,]+/).map(Number), was = [x, y];
      if (m[1] === 'M') { [x, y] = v; continue; }
      if (m[1] === 'H') x = v[0]; else if (m[1] === 'V') y = v[0]; else if (m[1] === 'L') [x, y] = v; else { [, , x, y] = v; continue; }
      out.push([...was, x, y]);
    }
    return out;
  };
  return {
    arrows: [...document.querySelectorAll('.chart-edge:not(.to-end)')].map((g) => { const [id, e] = g.dataset.edge.split('.'); return { key: g.dataset.edge, to: flow.blocks.find((b) => b.id === id)[e], p: pieces(g.querySelector('.flow-edge').getAttribute('d')) }; }),
    blocks: [...document.querySelectorAll('.chart-block')].map((g) => { const s = g.querySelector('.chart-shape').getBBox(); return { id: g.dataset.step, ...at(g), w: s.width, h: s.height }; }),
    words: [...document.querySelectorAll('.chart-edge .flow-label')].map((g) => { const s = g.querySelector('rect').getBBox(); return { key: g.closest('.chart-edge').dataset.edge, ...at(g), w: s.width, h: s.height }; }),
  };
}, flow);

const within = (p, b, by = 2) => Math.max(p[0], p[2]) > b.x + by && Math.min(p[0], p[2]) < b.x + b.w - by && Math.max(p[1], p[3]) > b.y + by && Math.min(p[1], p[3]) < b.y + b.h - by;
/** `along`: pairs of arrows that lie on one another; `over`: arrows that go over a block; `under`: arrows that go under another's word;
 * `on`: blocks that stand on one another; `cross`: how often arrows cross. */
function judged({ arrows, blocks, words = [] }) {
  const out = { along: 0, over: 0, under: 0, on: 0, cross: 0 };
  arrows.forEach((a, i) => arrows.slice(i + 1).forEach((b) => {
    let long = 0;
    for (const p of a.p) for (const q of b.p) {
      const pv = Math.abs(p[0] - p[2]) < .5, qv = Math.abs(q[0] - q[2]) < .5, k = pv ? 0 : 1, l = 1 - k;
      if (pv === qv) { if (Math.abs(p[k] - q[k]) < 3) long += Math.max(0, Math.min(Math.max(p[l], p[l + 2]), Math.max(q[l], q[l + 2])) - Math.max(Math.min(p[l], p[l + 2]), Math.min(q[l], q[l + 2]))); continue; }
      const v = pv ? p : q, h = pv ? q : p;
      if (v[0] > Math.min(h[0], h[2]) + .5 && v[0] < Math.max(h[0], h[2]) - .5 && h[1] > Math.min(v[1], v[3]) + .5 && h[1] < Math.max(v[1], v[3]) - .5) out.cross++;
    }
    if (long > 3) out.along++;
  }));
  for (const a of arrows) { if (blocks.some((b) => a.p.some((p) => within(p, b)))) out.over++; if (words.some((w) => w.key !== a.key && a.p.some((p) => within(p, w)))) out.under++; }
  blocks.forEach((a, i) => { if (blocks.slice(i + 1).some((b) => within([a.x, a.y, a.x + a.w, a.y + a.h], b))) out.on++; });
  return out;
}
const clear = (j) => !j.along && !j.over && !j.under && !j.on;
module.exports = { chance, made, seen, judged, clear };
