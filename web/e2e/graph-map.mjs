// The knowledge graph's map, as it is worked out (web/src/lib/kg-map.ts, read by node as it stands): on generated graphs
// of topics, statements, tags and routes. A tie sums all that two topics share and nothing they do not; the ties drawn
// before anyone points hold together every topic that is tied at all; laid out, no topic's mark or name lies over
// another's, all of it is within the window, and the same graph is laid out the same; an opened topic's disc holds each
// of its statements once, apart from each other, a sector a kind.
import { DENSE, disc, layOut, seed, shortName, tiesOf } from '../src/lib/kg-map.ts';

let failed = 0, laid = 0;
const must = (ok, what) => { if (!ok) { failed++; if (failed < 8) console.log(`FAIL ${what}`); } };
let s = 7;
const rnd = () => { s = (s * 1103515245 + 12345) % 2147483648; return s / 2147483648; };
const pick = (list) => list[Math.floor(rnd() * list.length)];

for (let run = 0; run < 120; run++) {
  const T = 1 + Math.floor(rnd() * 40), topics = Array.from({ length: T }, (_, i) => ({ id: `n:${run}-${i}`, type: 'entry', title: `t${i}`, n: Math.floor(rnd() * 900) }));
  const nodes = [...topics], links = [], reach = new Map();
  for (let i = 0; i < T * 5; i++) {
    const tag = rnd() < .4, id = `${tag ? 'tag' : 'row'}:${i}`;
    nodes.push({ id, type: tag ? 'tag' : 'row', title: id, shared: !tag });
    const by = new Set(Array.from({ length: 1 + Math.floor(rnd() * 3) }, () => pick(topics).id));
    reach.set(id, by);
    for (const e of by) links.push({ s: e, t: id, kind: tag ? 'tag' : 'shared' });
  }
  const routes = new Set();
  for (let i = 0; i < T; i++) { const a = pick(topics).id, b = pick(topics).id; if (a !== b) { links.push({ s: a, t: b, kind: 'route' }); routes.add([a, b].sort().join(' ')); } }
  const ties = tiesOf(nodes, links);
  must(new Set(ties.map((k) => `${k.a} ${k.b}`)).size === ties.length, 'one tie a pair');
  for (const k of ties) {
    const both = [...reach].filter(([, by]) => by.has(k.a) && by.has(k.b)).map(([id]) => id).sort();
    must([...k.rows, ...k.tags].sort().join() === both.join() && k.route === routes.has(`${k.a} ${k.b}`), 'a tie is what both reach');
    must(k.a < k.b && k.strength >= 0, 'a tie has a strength');
  }
  // what is drawn at once joins what all the ties join
  const parts = (some) => { const root = new Map(topics.map((t) => [t.id, t.id])); const f = (x) => root.get(x) === x ? x : f(root.get(x)); for (const k of some) root.set(f(k.a), f(k.b)); return new Set(topics.map((t) => f(t.id))).size; };
  must(parts(ties) === parts(ties.filter((k) => k.main)), 'the main ties hold the map together');
  const [w, h] = pick([[1030, 680], [760, 560], [1500, 700]]);
  const lay = () => { const spots = topics.map((t) => { const [x, y] = seed(t.id), half = 20 + (t.n % 50); return { id: t.id, x, y, left: half, right: half, up: 14, down: 40 }; }); return { spots, view: layOut(spots, ties, w, h) }; };
  const { spots, view } = lay();
  if (spots.reduce((n, p) => n + (p.left + p.right) * (p.up + p.down), 0) > DENSE * w * h) continue;  // the page lays such a map out by the marks alone
  laid++;
  const box = (p) => [p.x * view.scale - p.left + view.tx, p.x * view.scale + p.right + view.tx, p.y * view.scale - p.up + view.ty, p.y * view.scale + p.down + view.ty];
  const lies = spots.flatMap((p, i) => spots.slice(i + 1).filter((q) => { const a = box(p), b = box(q); return Math.min(a[1], b[1]) - Math.max(a[0], b[0]) > .5 && Math.min(a[3], b[3]) - Math.max(a[2], b[2]) > .5; }));
  must(!lies.length, `none over another (${T} topics in ${w}×${h}: ${lies.length})`);
  must(spots.every((p) => { const b = box(p); return b[0] >= -w / 2 && b[1] <= w / 2 && b[2] >= -h / 2 && b[3] <= h / 2; }), `all in the window (${T} in ${w}×${h})`);
  must(JSON.stringify(lay().spots) === JSON.stringify(spots), 'the same each time');

  const rows = Array.from({ length: 1 + Math.floor(rnd() * 1200) }, (_, i) => ({ id: `r${i}`, type: 'row', title: '', kind: pick(['plan', 'claim', 'object', 'directive']), done: rnd() < .5 }));
  const d = disc(rows, 11), at = [...d.at.values()];
  must(d.at.size === rows.length && at.every(([x, y]) => Math.hypot(x, y) < d.r), 'each statement once, within the disc');
  must(d.kinds.reduce((n, k) => n + k.n, 0) === rows.length && d.kinds.every((k, i) => !i || d.kinds[i - 1].n >= k.n), 'a sector a kind, the largest first');
  if (rows.length < 400) must(at.every((p, i) => at.slice(i + 1).every((q) => Math.hypot(p[0] - q[0], p[1] - q[1]) > 11)), 'apart from each other');
}
must(shortName('자연수 가우시안(NNG): 가우시안 원자의 합') === '자연수 가우시안(NNG)' && shortName('이름뿐') === '이름뿐' && shortName('비율 1:2 의 뜻') === '비율 1:2 의 뜻', 'a title’s own name');
console.log(failed ? `graph map: ${failed} failed` : 'graph map: the rules hold (120 generated graphs)' + `, ${laid} laid out`);
process.exit(failed ? 1 : 0);
