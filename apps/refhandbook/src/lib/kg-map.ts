// The knowledge graph as a map (docs/entry-graph.md, the graph's page): what ties two topics, which of the ties are
// drawn before anyone points, and where everything stands. Numbers only: the page (pages/graph.ts) draws them, and
// ../../e2e/graph-map.mjs reads this file as it is.
//
// Two topics are tied by what both reach: a route from one to the other, the statements both route to, the tags of
// both. Drawn as nodes of their own, these are hundreds of marks and twice as many lines, and nothing is seen; summed
// into one tie a pair they are a map of the topics. A tie can be opened to say what it is made of.

export interface Raw { id: string; type: string; title: string; n?: number; shared?: boolean; kind?: string; state?: string; done?: boolean }
export interface RawLink { s: string; t: string; kind: string; n?: number }

/** What ties two topics: the statements and the tags both reach, and whether one routes to the other. */
export interface Tie { a: string; b: string; rows: string[]; tags: string[]; route: boolean; strength: number; main: boolean }

/** How much a route counts beside one shared statement; a tag counts by how few topics have it. */
const ROUTE = 2;
const TAG = .6;
/** A topic's strongest ties, drawn before anyone points at it; the ones that hold the map together are drawn too. */
const MAIN = 2;

export function tiesOf(nodes: readonly Raw[], links: readonly RawLink[]): Tie[] {
  const type = new Map(nodes.map(n => [n.id, n.type]));
  const topics = nodes.filter(n => n.type === 'entry').length;
  const ties = new Map<string, Tie>();
  const tie = (x: string, y: string): Tie => {
    const [a, b] = x < y ? [x, y] : [y, x], key = `${a} ${b}`;
    let got = ties.get(key);
    if (!got) { got = { a, b, rows: [], tags: [], route: false, strength: 0, main: false }; ties.set(key, got); }
    return got;
  };
  const reach = new Map<string, Set<string>>();  // a statement or a tag -> the topics that reach it
  for (const l of links) {
    if (type.get(l.s) !== 'entry') continue;
    if (type.get(l.t) === 'entry') { if (l.s !== l.t) { const k = tie(l.s, l.t); if (!k.route) { k.route = true; k.strength += ROUTE; } } }
    else if (l.kind === 'shared' || l.kind === 'tag') (reach.get(l.t) ?? reach.set(l.t, new Set()).get(l.t)!).add(l.s);
  }
  for (const [id, by] of reach) {
    const some = [...by].sort(), tag = type.get(id) === 'tag';
    if (some.length < 2) continue;
    const each = tag ? TAG * Math.max(0, Math.log(topics / some.length)) : 1 / (some.length - 1);  // what many reach says less of any two of them
    for (let i = 0; i < some.length; i++) for (let j = i + 1; j < some.length; j++) {
      const k = tie(some[i], some[j]);
      (tag ? k.tags : k.rows).push(id);
      k.strength += each;
    }
  }
  const all = [...ties.values()].sort((x, y) => y.strength - x.strength || (x.a + x.b < y.a + y.b ? -1 : 1));
  const own = new Map<string, number>(), root = new Map<string, string>();
  const find = (x: string): string => { let r = x; while (root.has(r)) r = root.get(r)!; return r; };
  for (const k of all) {
    const na = own.get(k.a) ?? 0, nb = own.get(k.b) ?? 0, ra = find(k.a), rb = find(k.b);
    k.main = na < MAIN || nb < MAIN || ra !== rb;
    if (ra !== rb) root.set(ra, rb);
    own.set(k.a, na + 1); own.set(k.b, nb + 1);
  }
  return all;
}

/** A title's own name: what stands before the colon or the dash that begins its description. */
export function shortName(title: string): string {
  const cut = title.search(/(?<=\S)(: | — | \([^()]*: )/);
  return cut >= 2 ? title.slice(0, cut) : title;
}

/** Something that stands on the map: its place, and the room it wants on the screen around it (px). */
export interface Spot { id: string; x: number; y: number; fixed?: boolean; left: number; right: number; up: number; down: number }

/** A place to begin from that is the same each time the map is drawn: from the letters of the id. */
export function seed(id: string): [number, number] {
  let a = 2166136261;
  for (let i = 0; i < id.length; i++) a = Math.imul(a ^ id.charCodeAt(i), 16777619);
  const u = (a >>> 0) / 2 ** 32, v = (Math.imul(a ^ (a >>> 13), 1540483477) >>> 0) / 2 ** 32;
  return [Math.cos(u * 2 * Math.PI) * (80 + 260 * v), Math.sin(u * 2 * Math.PI) * (80 + 260 * v)];
}

/** Forces: every two push apart, a tie draws its ends together (the stronger, the nearer), all lean to the middle —
 * across more than along, so the map takes the shape of its window (w × h). */
export function settle(spots: Spot[], ties: readonly Tie[], w: number, h: number, steps = 420): void {
  const at = new Map(spots.map((s, i) => [s.id, i]));
  const vx = new Float64Array(spots.length), vy = new Float64Array(spots.length);
  const wide = Math.max(.5, Math.min(2.4, w / h));
  const pulls = ties.flatMap(k => { const i = at.get(k.a), j = at.get(k.b); return i === undefined || j === undefined ? [] : [[i, j, k.main ? .035 : .004, 110 + 150 / (1 + k.strength)] as const]; });
  for (let n = 0; n < steps; n++) {
    const heat = 1 - n / steps;
    for (let i = 0; i < spots.length; i++) {
      const a = spots[i];
      for (let j = i + 1; j < spots.length; j++) {
        const b = spots[j];
        let dx = a.x - b.x, dy = a.y - b.y, d2 = dx * dx + dy * dy;
        if (d2 < 1) { dx = 1; dy = .5; d2 = 1.25; }
        const d = Math.sqrt(d2), f = 9000 / Math.max(d2, 400) / d;
        vx[i] += dx * f; vy[i] += dy * f; vx[j] -= dx * f; vy[j] -= dy * f;
      }
      vx[i] -= a.x * .006 / wide; vy[i] -= a.y * .006 * wide;
    }
    for (const [i, j, k, rest] of pulls) {
      const a = spots[i], b = spots[j], dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy) || 1, f = (d - rest) * k / d;
      vx[i] += dx * f; vy[i] += dy * f; vx[j] -= dx * f; vy[j] -= dy * f;
    }
    for (let i = 0; i < spots.length; i++) {
      vx[i] *= .8; vy[i] *= .8;
      if (spots[i].fixed) continue;
      const v = Math.hypot(vx[i], vy[i]), most = 4 + 26 * heat, by = v > most ? most / v : 1;
      spots[i].x += vx[i] * by; spots[i].y += vy[i] * by;
    }
  }
}

/** The view that holds all the spots, with their room on the screen, in a window: its scale, and where it puts the middle. */
export function viewOf(spots: readonly Spot[], w: number, h: number, most = 1.6, pad = 18): { scale: number; tx: number; ty: number } {
  if (!spots.length) return { scale: 1, tx: 0, ty: 0 };
  const ends = (s: number): [number, number, number, number] => [Math.min(...spots.map(p => p.x * s - p.left)), Math.max(...spots.map(p => p.x * s + p.right)),
    Math.min(...spots.map(p => p.y * s - p.up)), Math.max(...spots.map(p => p.y * s + p.down))];
  let lo = .02, hi = most;
  for (let i = 0; i < 24; i++) {
    const s = (lo + hi) / 2, [l, r, u, d] = ends(s);
    if (r - l <= w - 2 * pad && d - u <= h - 2 * pad) lo = s; else hi = s;
  }
  const [l, r, u, d] = ends(lo);
  return { scale: lo, tx: -(l + r) / 2, ty: -(u + d) / 2 };
}

/** Move apart what would lie over another at a scale: each pair along the way it overlaps least. True when any still
 * does. With `within` (the window's half width and height, and where the view puts the middle), nothing is moved out of it. */
export function part(spots: Spot[], scale: number, passes = 80, within?: { w: number; h: number; tx: number; ty: number }): boolean {
  let any = false;
  for (let n = 0; n < passes; n++) {
    any = false;
    if (within) for (const p of spots) if (!p.fixed) {
      p.x = Math.max(-within.w + p.left, Math.min(within.w - p.right, p.x * scale + within.tx)) / scale - within.tx / scale;
      p.y = Math.max(-within.h + p.up, Math.min(within.h - p.down, p.y * scale + within.ty)) / scale - within.ty / scale;
    }
    for (let i = 0; i < spots.length; i++) for (let j = i + 1; j < spots.length; j++) {
      const a = spots[i], b = spots[j];
      if (a.fixed && b.fixed) continue;
      const ax = a.x * scale, ay = a.y * scale, bx = b.x * scale, by = b.y * scale;
      const ox = Math.min(ax + a.right, bx + b.right) - Math.max(ax - a.left, bx - b.left), oy = Math.min(ay + a.down, by + b.down) - Math.max(ay - a.up, by - b.up);
      if (ox <= 0 || oy <= 0) continue;
      any = true;
      // where many stand close the shortest way leads back and forth: now and then the other way is taken
      const across = (ox < oy) !== (n > 60 && (i * 31 + j * 17 + n) % 9 === 0);
      const share = a.fixed || b.fixed ? 1 : .5, way = across ? Math.sign(ax - bx || 1) * (ox + 1) : Math.sign(ay - by || 1) * (oy + 1);
      const by1 = way * share / scale;
      if (across) { if (!a.fixed) a.x += by1; if (!b.fixed) b.x -= by1; } else { if (!a.fixed) a.y += by1; if (!b.fixed) b.y -= by1; }
    }
    if (!any) break;
  }
  return any;
}

/** How much of a window the spots' room may take for a place to be found for each. */
export const DENSE = .42;

/** Lay the spots out for a window: settled, then parted within the view that holds them all until none lies over another. */
export function layOut(spots: Spot[], ties: readonly Tie[], w: number, h: number): { scale: number; tx: number; ty: number } {
  settle(spots, ties, w, h);
  const view = viewOf(spots, w, h);
  part(spots, view.scale, 1500, { w: w / 2 - 8, h: h / 2 - 8, tx: view.tx, ty: view.ty });
  return view;
}

/** One topic opened: its statements in a disc about it, a sector a kind (the largest first, from the top), each sector
 * filled from the middle by what is still open. `at` is from the topic's middle, in steps of the disc's grain. */
export interface Disc { r: number; at: Map<string, [number, number]>; kinds: { kind: string; n: number; open: number; from: number; to: number }[] }
export function disc(rows: readonly Raw[], grain: number): Disc {
  const by = new Map<string, Raw[]>();
  for (const r of rows) (by.get(r.kind ?? '') ?? by.set(r.kind ?? '', []).get(r.kind ?? '')!).push(r);
  const kinds = [...by].sort((a, b) => b[1].length - a[1].length || (a[0] < b[0] ? -1 : 1));
  const hole = 6, golden = Math.PI * (3 - Math.sqrt(5)), TURN = 2 * Math.PI;
  const points = rows.map((_, k) => { const r = grain * Math.sqrt(k + hole), a = (k * golden) % TURN; return { r, a }; }).sort((p, q) => p.a - q.a);
  const out: Disc = { r: grain * Math.sqrt(rows.length + hole) + grain, at: new Map(), kinds: [] };
  let k = 0;
  for (const [kind, some] of kinds) {
    const mine = points.slice(k, k + some.length), end = points[k + some.length]?.a ?? TURN;
    out.kinds.push({ kind, n: some.length, open: some.filter(r => !r.done).length, from: (mine[0]?.a ?? 0) - Math.PI / 2, to: end - Math.PI / 2 });
    mine.sort((p, q) => p.r - q.r);
    [...some].sort((p, q) => Number(!!p.done) - Number(!!q.done)).forEach((r, i) => out.at.set(r.id, [Math.cos(mine[i].a - Math.PI / 2) * mine[i].r, Math.sin(mine[i].a - Math.PI / 2) * mine[i].r]));
    k += some.length;
  }
  return out;
}
