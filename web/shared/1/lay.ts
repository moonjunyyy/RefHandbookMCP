// Where the blocks of a flow stand and which way its arrows go (docs/blockflow.md, "The drawing"): figures alone, nothing drawn here.
//
// Blocks stand in cells of a grid. Arrows run between them: in the lanes between two columns, in those between two rows, and across
// cells nobody stands in. Four steps, each on what the one before found: a cell for each block (`cells`), or the person's own; for each
// arrow the lanes it goes by (`ways`); in each lane who runs beside whom (`sort`); and then how wide each lane is, as wide as what
// runs in it (`measure`). No two arrows are ever given the same line, so none lies on another; that few cross is what is looked for.
//
// A place on the grid is counted in halves: 2c is the lane left of column c, 2c + 1 the column; 2r the lane above row r, 2r + 1 the row.

export interface Cell { col: number; row: number }
/** A block, and how high it is. `mark`: how much above it is something else's (where the flow starts). */
export interface Box { id: string; h: number; mark?: number }
/** An arrow, or ('' in `to`) a place one may start from. `side`: it leaves at the right, else at the bottom, `foot` from the middle.
 * `room`: what stands by its start takes this much, to the right or down. */
export interface Wire { key: string; from: string; to: string; side: boolean; foot: number; room: number }
export interface Point { x: number; y: number }
export interface Laid {
  at: Map<string, Point>; ways: Map<string, Point[]>; crossings: number;
  w: number; h: number;
  cols: { from: number; to: number }[]; rows: { from: number; to: number }[];
}

export const WIDE = 264;
const LANE = 14, ENTRY = 24, BESIDE = 16, HEAD = 18, NEAR = 12;  // between two arrows; between two that come in at the top, at the left; an arrowhead's; to a block that is none of theirs
const EMPTY = 44;  // a row nobody stands in

/** A straight piece of an arrow: the lane it runs in, and from where to where, on the grid. */
interface Piece { down: boolean; line: number; lo: number; hi: number; run: number; at: number; pin: number; off: number; before: Piece | null; after: Piece | null; way: Way }
interface Way { wire: Wire; from: Cell; to: Cell; left: boolean /* it comes in at the left */; pieces: Piece[]; path: number[]; long: number }

const BEND = 70, CROSS = 420, SHARE = 6, UP = 90;

// ── the lanes each arrow goes by ──

/** What stands and runs on the grid, for the ways to be found one after another: each takes the cheapest there is beside those before it. */
class Grid {
  readonly nx: number; readonly ny: number;
  private readonly taken: Uint8Array;
  private readonly straight: Int16Array[]; private readonly used: Int16Array[];  // [across, down], for each place
  private readonly cost: Float64Array; private readonly by: Int32Array; private readonly entered: Map<number, number> = new Map();
  constructor(readonly at: Map<string, Cell>, readonly cols: number, readonly rows: number) {
    this.nx = 2 * cols + 1; this.ny = 2 * rows + 1;
    const n = this.nx * this.ny;
    this.taken = new Uint8Array(n);
    for (const c of at.values()) this.taken[(2 * c.row + 1) * this.nx + 2 * c.col + 1] = 1;
    this.straight = [new Int16Array(n), new Int16Array(n)]; this.used = [new Int16Array(n), new Int16Array(n)];
    this.cost = new Float64Array(2 * n + 2); this.by = new Int32Array(2 * n + 2);
  }

  /** Takes note of a way (`by` 1), or takes it back (-1). */
  put(w: Way, by: number): void {
    const { path } = w;
    let came = w.wire.side ? 0 : 1;
    for (let i = 0; i < path.length; i++) {
      const goes = i + 1 < path.length ? (Math.abs(path[i + 1] - path[i]) === 1 ? 0 : 1) : w.left ? 0 : 1;
      this.used[came][path[i]] += by;
      if (goes === came) this.straight[goes][path[i]] += by; else this.used[goes][path[i]] += by;
      came = goes;
    }
    if (w.left) { const k = w.to.row * this.cols + w.to.col; this.entered.set(k, (this.entered.get(k) ?? 0) + by); }
  }

  /** The cheapest way from a block to another: short, with few corners, across few others. */
  find(wire: Wire, from: Cell, to: Cell, most: number): Way {
    const { nx, ny, taken, cost, by } = this, n = nx * ny, topAt = 2 * to.row * nx + 2 * to.col + 1, leftAt = (2 * to.row + 1) * nx + 2 * to.col;
    const heap: number[] = [], at: number[] = [];
    cost.fill(Infinity);
    const push = (s: number, c: number, was: number): void => {
      if (c >= cost[s]) return;
      cost[s] = c; by[s] = was;
      let i = heap.length;
      heap.push(s); at.push(c);
      while (i) { const p = (i - 1) >> 1; if (at[p] <= c) break; heap[i] = heap[p]; at[i] = at[p]; i = p; }
      heap[i] = s; at[i] = c;
    };
    const pop = (): [number, number] => {
      const s = heap[0], c = at[0], ls = heap.pop()!, lc = at.pop()!, size = heap.length;
      if (size) {
        let i = 0;
        for (;;) { let k = 2 * i + 1; if (k >= size) break; if (k + 1 < size && at[k + 1] < at[k]) k++; if (at[k] >= lc) break; heap[i] = heap[k]; at[i] = at[k]; i = k; }
        heap[i] = ls; at[i] = lc;
      }
      return [s, c];
    };
    const here = (p: number, came: number, goes: number): number => (came === goes ? CROSS * this.straight[1 - goes][p] : BEND) + SHARE * this.used[goes][p];
    const already = this.entered.get(to.row * this.cols + to.col) ?? 0;
    push(2 * (wire.side ? (2 * from.row + 1) * nx + 2 * from.col + 2 : (2 * from.row + 2) * nx + 2 * from.col + 1) + (wire.side ? 0 : 1), 0, -1);
    let end = -1;
    while (heap.length) {
      const [s, c] = pop();
      if (c > cost[s]) continue;
      if (s >= 2 * n) { end = s; break; }
      const p = s >> 1, came = s & 1, x = p % nx, y = (p - x) / nx;
      if (p === topAt) push(2 * n, c + here(p, came, 1), s);
      if (p === leftAt && already < most) push(2 * n + 1, c + here(p, came, 0) + 40 * already, s);
      const go = (q: number, goes: number, far: number): void => { if (!taken[q]) push(2 * q + goes, c + far + here(p, came, goes), s); };
      if (x) go(p - 1, 0, 160);
      if (x + 1 < nx) go(p + 1, 0, 160);
      if (y) go(p - nx, 1, 90);
      if (y + 1 < ny) go(p + nx, 1, 62);
    }
    const path: number[] = [];
    for (let s = by[end]; s >= 0; s = by[s]) if (path[path.length - 1] !== s >> 1) path.push(s >> 1);
    path.reverse();
    return { wire, from, to, left: end === 2 * n + 1, pieces: [], path, long: cost[end] };
  }

  /** How many blocks stand above a place in its column, left of it in its row: what is between two of them is a run of its own. */
  run(down: boolean, line: number, at: number): number {
    if (!(line & 1)) return 0;
    let n = 0;
    for (let i = 1; i < at; i += 2) n += this.taken[down ? i * this.nx + line : line * this.nx + i];
    return n;
  }
}

function pieces(g: Grid, w: Way): void {
  const { path } = w, out: Piece[] = [];
  let down = !w.wire.side;
  const start = (p: number): Piece => { const x = p % g.nx, y = (p - x) / g.nx, line = down ? x : y, at = down ? y : x; const one: Piece = { down, line, lo: at, hi: at, run: g.run(down, line, at), at: .5, pin: NaN, off: 0, before: out.at(-1) ?? null, after: null, way: w }; if (one.before) one.before.after = one; out.push(one); return one; };
  let now = start(path[0]);
  now.pin = w.wire.side ? 0 : w.wire.foot;
  for (let i = 1; i < path.length; i++) {
    const v = Math.abs(path[i] - path[i - 1]) !== 1;
    if (v !== down) { down = v; now = start(path[i - 1]); }
    const x = path[i] % g.nx, at = down ? (path[i] - x) / g.nx : x;
    if (at < now.lo) now.lo = at; else if (at > now.hi) now.hi = at;
  }
  if (down === w.left) { down = !down; start(path[path.length - 1]); }
  w.pieces = out;
}

// ── who runs beside whom ──

const meet = (a: Piece, b: Piece): boolean => a.lo <= b.hi && b.lo <= a.hi;
const on = (p: Piece): number => p.line + p.at;
/** Where a piece begins and ends: at the piece before and after it, or at a block's edge. */
const begins = (p: Piece): number => (p.before ? on(p.before) : p.down ? 2 * p.way.from.row + 2 : 2 * p.way.from.col + 2);
const ends = (p: Piece): number => (p.after ? on(p.after) : p.down ? 2 * p.way.to.row + 1 : 2 * p.way.to.col + 1);
/** Which way it turns there: -1 to where the lane's first run, 1 to its last; 0: it does not. */
const turns = (p: Piece, next: Piece | null): number => (next ? Math.sign((next === p.before ? begins(next) : ends(next)) - p.line - .5) : 0);

/** How often two in one lane cross, where `a` runs before `b`: a corner of one that turns through the other. */
function costs(a: Piece, b: Piece): number {
  let n = 0;
  const a0 = begins(a), a1 = ends(a), b0 = begins(b), b1 = ends(b), inA = (q: number): number => ((q - a0) * (q - a1) < 0 ? 1 : 0), inB = (q: number): number => ((q - b0) * (q - b1) < 0 ? 1 : 0);
  if (turns(a, a.before) > 0) n += inB(a0);
  if (turns(a, a.after) > 0) n += inB(a1);
  if (turns(b, b.before) < 0) n += inA(b0);
  if (turns(b, b.after) < 0) n += inA(b1);
  return n;
}

type Lane = Piece[];
function lanes(all: Way[]): Lane[] {
  const by = new Map<number, Lane>();
  for (const w of all) for (const p of w.pieces) { const k = (p.line * 256 + p.run) * 2 + (p.down ? 1 : 0), l = by.get(k); if (l) l.push(p); else by.set(k, [p]); }
  return [...by.values()];
}

/** Puts the pieces of each lane in the order in which the fewest cross; what crosses in one follows from the order in others, so it is gone over again. */
function sort(all: Lane[], times: number): void {
  const lean = (p: Piece): number => turns(p, p.before) + turns(p, p.after);
  const seat = (l: Lane): void => l.forEach((p, i) => { p.at = (i + 1) / (l.length + 1); });
  for (const l of all) { l.sort((a, b) => lean(a) - lean(b) || a.lo - b.lo || b.hi - a.hi); seat(l); }
  const shared = all.filter(l => l.length > 1);
  for (let t = 0; t < times; t++) {
    let moved = false;
    for (const l of shared) {
      const n = l.length, was = [...l], c = was.map(a => was.map(b => (a !== b && meet(a, b) ? costs(a, b) + (a.pin > b.pin ? 9 : 0) : 0)));  // pins stand as they stand
      const order = was.map((_, i) => i);
      for (let again = true, k = 0; again && k < 6; k++) {
        again = false;
        for (let i = 0; i < n; i++) {  // each to where it crosses the fewest
          const me = order[i];
          let best = i, gain = 0, sum = 0;
          for (let j = i - 1; j >= 0; j--) { sum += c[me][order[j]] - c[order[j]][me]; if (sum < gain) { gain = sum; best = j; } }
          sum = 0;
          for (let j = i + 1; j < n; j++) { sum += c[order[j]][me] - c[me][order[j]]; if (sum < gain) { gain = sum; best = j; } }
          if (best !== i) { order.splice(i, 1); order.splice(best, 0, me); again = moved = true; }
        }
      }
      order.forEach((k, i) => { l[i] = was[k]; });
      seat(l);
    }
    if (!moved) break;
  }
}

function crossings(all: Way[]): number {
  const down: number[][] = [], across: number[][] = [];
  for (const w of all) for (const p of w.pieces) { const a = begins(p), b = ends(p); (p.down ? down : across).push([on(p), Math.min(a, b), Math.max(a, b)]); }
  let n = 0;
  for (const [x, y0, y1] of down) for (const [y, x0, x1] of across) if (x > x0 && x < x1 && y > y0 && y < y1) n++;
  return n;
}

// ── how wide each lane is ──

/** How far from the middle of a column or a row each that comes in there runs: those that may meet `gap` apart, what starts there where it starts. */
function spread(l: Lane, gap: number, wide: number): void {
  const pinned = l.map((p, i) => (Number.isNaN(p.pin) ? -1 : i)).filter(i => i >= 0);
  const mid = pinned.length ? pinned[pinned.length >> 1] : (l.length - 1) >> 1;
  l.forEach(p => { p.off = Number.isNaN(p.pin) ? 0 : p.pin; });
  for (let i = mid + 1; i < l.length; i++) if (Number.isNaN(l[i].pin)) l[i].off = l.slice(mid, i).reduce((m, p) => (meet(p, l[i]) ? Math.max(m, p.off + gap) : m), 0);
  for (let i = mid - 1; i >= 0; i--) if (Number.isNaN(l[i].pin)) l[i].off = l.slice(i + 1).reduce((m, p) => (meet(p, l[i]) ? Math.min(m, p.off - gap) : m), 0);
  const free = l.filter(p => Number.isNaN(p.pin));
  if (!pinned.length && free.length > 1) { const m = (Math.min(...free.map(p => p.off)) + Math.max(...free.map(p => p.off))) / 2; if (l.every((p, i) => l.every((q, j) => i === j || meet(p, q)))) for (const p of free) p.off -= m; }
  const far = Math.max(...free.map(p => Math.abs(p.off)), 0);
  if (far > wide) for (const p of free) p.off *= wide / far;
}

function measure(boxes: Box[], wires: Wire[], at: Map<string, Cell>, g: Grid, ways: Way[], all: Lane[]): Laid {
  const high = Array.from({ length: g.rows }, () => 0), box = new Map(boxes.map(b => [b.id, b]));
  for (const b of boxes) { const r = at.get(b.id)!.row; high[r] = Math.max(high[r], b.h); }
  const from = { x: Array.from({ length: g.cols + 1 }, () => 0), y: Array.from({ length: g.rows + 1 }, () => 0) };  // what stands at the start of a lane: words
  const to = { x: Array.from({ length: g.cols + 1 }, () => 0), y: Array.from({ length: g.rows + 1 }, () => 0) };    // and at its end: arrowheads
  for (const w of wires) { const c = at.get(w.from); if (c) { if (w.side) from.x[c.col + 1] = Math.max(from.x[c.col + 1], w.room); else from.y[c.row + 1] = Math.max(from.y[c.row + 1], w.room); } }
  for (const w of ways) if (w.left) to.x[w.to.col] = HEAD; else to.y[w.to.row] = Math.max(to.y[w.to.row], HEAD);
  for (const b of boxes) if (b.mark) { const r = at.get(b.id)!.row; to.y[r] = Math.max(to.y[r], b.mark); }
  const tracks = { x: Array.from({ length: g.cols + 1 }, () => 0), y: Array.from({ length: g.rows + 1 }, () => 0) };
  for (const l of all) {
    const p = l[0];
    if (p.line & 1) {
      const h = p.down ? 0 : Math.min(high[p.line >> 1] || EMPTY, ...l.filter(q => !q.after).map(q => box.get(q.way.wire.to)!.h));
      spread(l, p.down ? ENTRY : BESIDE, p.down ? WIDE / 2 - 20 : h / 2 - 9);
      if (p.down && l.some(q => !q.after && box.get(q.way.wire.to)!.mark)) for (const q of l) if (Number.isNaN(q.pin)) q.off += q.off > 0 ? 38 : -44;  // beside the word where the flow starts
    } else {
      l.forEach((q, i) => { q.off = l.slice(0, i).reduce((m, o) => (meet(o, q) ? Math.max(m, o.off + LANE) : m), 0); });
      const t = p.down ? tracks.x : tracks.y;
      t[p.line >> 1] = Math.max(...l.map(q => q.off)) + 1;
    }
  }
  const wide = (k: 'x' | 'y', i: number, n: number, least: number): number => {
    const some = tracks[k][i], a = from[k][i], b = to[k][i], w = a + (some ? some - 1 : 0) + b + (some ? (a ? 2 : NEAR) + (b ? 6 : NEAR) : 0);
    return i && i < n ? Math.max(least, w) : i ? w : some || b ? w : 0;
  };
  const x0: number[] = [], x1: number[] = [], y0: number[] = [], y1: number[] = [];  // where a lane begins; where it ends, and the column or row does begin
  let x = 0, y = 0;
  for (let c = 0; c <= g.cols; c++) { x0[c] = x; x += wide('x', c, g.cols, 36); x1[c] = x; x += c < g.cols ? WIDE : 0; }
  for (let r = 0; r <= g.rows; r++) { y0[r] = y; y += wide('y', r, g.rows, 36); y1[r] = y; y += r < g.rows ? high[r] || EMPTY : 0; }
  const mid = (r: number): number => y1[r] + (high[r] || EMPTY) / 2;
  const px = (p: Piece): number => { const i = p.line >> 1; if (p.down) return p.line & 1 ? x1[i] + WIDE / 2 + p.off : x0[i] + (from.x[i] ? from.x[i] + 2 : NEAR) + p.off; return p.line & 1 ? mid(i) + p.off : y0[i] + (from.y[i] ? from.y[i] + 2 : NEAR) + p.off; };
  const stand = new Map(boxes.map(b => { const c = at.get(b.id)!; return [b.id, { x: x1[c.col], y: mid(c.row) - b.h / 2 }]; }));
  const out = new Map<string, Point[]>();
  for (const w of ways) {
    const a = stand.get(w.wire.from)!, b = stand.get(w.wire.to)!, ps = w.pieces;
    const pts: Point[] = [w.wire.side ? { x: a.x + WIDE, y: px(ps[0]) } : { x: px(ps[0]), y: a.y + box.get(w.wire.from)!.h }];
    for (let i = 1; i < ps.length; i++) pts.push(ps[i].down ? { x: px(ps[i]), y: px(ps[i - 1]) } : { x: px(ps[i - 1]), y: px(ps[i]) });
    pts.push(w.left ? { x: b.x, y: px(ps.at(-1)!) } : { x: px(ps.at(-1)!), y: b.y });
    out.set(w.wire.key, pts);
  }
  return { at: stand, ways: out, crossings: crossings(ways), w: x, h: y, cols: x1.slice(0, g.cols).map(v => ({ from: v, to: v + WIDE })), rows: y1.slice(0, g.rows).map((v, r) => ({ from: v, to: v + (high[r] || EMPTY) })) };
}

/** The arrows of blocks that stand where they stand. `care`: how often what was found is gone over again. */
export function lay(boxes: Box[], wires: Wire[], at: Map<string, Cell>, care = 2): Laid {
  let cols = 1, rows = 1;
  for (const c of at.values()) { cols = Math.max(cols, c.col + 1); rows = Math.max(rows, c.row + 1); }
  const g = new Grid(at, cols, rows), high = new Map(boxes.map(b => [b.id, b.h]));
  const go = wires.filter(w => w.to && at.has(w.to) && at.has(w.from) && w.to !== w.from);
  const far = (w: Wire): number => { const a = at.get(w.from)!, b = at.get(w.to)!; return Math.abs(a.col - b.col) * 2 + Math.abs(a.row - b.row); };
  const find = (w: Wire): Way => g.find(w, at.get(w.from)!, at.get(w.to)!, Math.max(1, 2 * Math.floor((high.get(w.to)! / 2 - 9) / BESIDE) + 1));
  const ways = go.map(w => [far(w), w] as const).sort((a, b) => a[0] - b[0]).map(([, w]) => { const one = find(w); g.put(one, 1); return one; });
  for (let k = 1; k < care; k++) for (let i = ways.length - 1; i >= 0; i--) { g.put(ways[i], -1); ways[i] = find(ways[i].wire); g.put(ways[i], 1); }
  for (const w of ways) pieces(g, w);
  const all = lanes(ways);
  sort(all, 1 + 2 * care);
  return measure(boxes, wires, at, g, ways, all);
}

// ── a cell for each block ──

/** A first guess: rows from the top, a block under all that lead to it, but one that the arrow at the side leads to beside it.
 * `boxes` in their order, `start` first; what nothing leads to comes after, each with what follows it. */
export function guess(boxes: Box[], wires: Wire[], start: string): Map<string, Cell> {
  const at = new Map<string, Cell>(), known = new Set(boxes.map(b => b.id)), full = new Set<string>();
  const out = new Map<string, Wire[]>(boxes.map(b => [b.id, wires.filter(w => w.from === b.id && known.has(w.to))]));
  let row = -1;
  function from(starts: string[]): void {
    const all = new Set<string>(), todo = [...starts];
    while (todo.length) { const id = todo.pop()!; if (all.has(id) || at.has(id)) continue; all.add(id); todo.push(...out.get(id)!.map(w => w.to)); }
    const waits = new Map<string, number>([...all].map(id => [id, 0]));
    for (const id of all) for (const w of out.get(id)!) if (waits.has(w.to)) waits.set(w.to, waits.get(w.to)! + 1);
    const col = new Map<string, number>(starts.map(s => [s, 0])), beside = new Map<string, number>(), next = [...starts].reverse();
    while (next.length) {
      const id = next.pop()!, c = col.get(id) ?? 0;
      if (at.has(id)) continue;
      const r = beside.get(id) === row && !full.has(`${c},${row}`) ? row : ++row;
      at.set(id, { col: c, row: r }); full.add(`${c},${r}`);
      for (const w of [...out.get(id)!].sort((a, b) => Number(a.side) - Number(b.side))) {  // what goes on down is put by first: the one at the side is laid out before it
        if (!waits.has(w.to)) continue;
        const to = c + (w.side ? 1 : 0);
        col.set(w.to, Math.min(col.get(w.to) ?? to, to));
        if (w.side && waits.get(w.to) === 1) beside.set(w.to, r); else beside.delete(w.to);
        waits.set(w.to, waits.get(w.to)! - 1);
        if (!waits.get(w.to)) next.push(w.to);
      }
    }
  }
  if (known.has(start)) from([start]);
  const led = new Set(boxes.filter(b => !at.has(b.id)).flatMap(b => out.get(b.id)!.map(w => w.to)));
  from(boxes.filter(b => !at.has(b.id) && !led.has(b.id)).map(b => b.id));
  from(boxes.filter(b => !at.has(b.id)).map(b => b.id));
  return at;
}

/** How good a picture is: the less the better. Few crossings first, then all of it large on the page, then short arrows that go down. */
function worth(l: Laid, wires: Wire[], at: Map<string, Cell>, page: { w: number; h: number }, start: string): number {
  const s = at.get(start);
  let n = CROSS * 1.5 * l.crossings + 600 * Math.max(.8, l.w / page.w, l.h / page.h) + 200 * l.w * l.h / (page.w * page.h) + .1 * (l.w + l.h) + (s ? 120 * s.row + 60 * s.col : 0);
  for (const w of wires) {
    const pts = l.ways.get(w.key);
    if (!pts) continue;
    const a = at.get(w.from)!, b = at.get(w.to)!;
    n += 22 * (pts.length - 2) + (b.row < a.row || (b.row === a.row && (!w.side || b.col < a.col)) ? UP : 0);
    for (let i = 1; i < pts.length; i++) n += .1 * (Math.abs(pts[i].x - pts[i - 1].x) + Math.abs(pts[i].y - pts[i - 1].y));
  }
  return n;
}

/** Without the rows and columns nobody stands in. */
export function closed(at: Map<string, Cell>): Map<string, Cell> {
  const less = (k: 'col' | 'row'): Map<number, number> => new Map([...new Set([...at.values()].map(c => c[k]))].sort((a, b) => a - b).map((v, i) => [v, i]));
  const cols = less('col'), rows = less('row');
  return new Map([...at].map(([id, c]) => [id, { col: cols.get(c.col)!, row: rows.get(c.row)! }]));
}

/** The cells where a flow is as small as it gets and its arrows cross as little: from the first guess on, what makes the picture better is
 * done until nothing does, or `tries` pictures were looked at. The same flow stands the same way each time. */
export function cells(boxes: Box[], wires: Wire[], first: Map<string, Cell>, start: string, page: { w: number; h: number }, tries: number): { at: Map<string, Cell>; worth: number } {
  let best = closed(first), left = tries;
  const judge = (at: Map<string, Cell>): number => { left--; return worth(lay(boxes, wires, at, 1), wires, at, page, start); };
  let now = judge(best);
  const key = (c: Cell): string => `${c.col},${c.row}`;
  const near = new Map<string, string[]>(boxes.map(b => [b.id, []]));
  for (const w of wires) if (w.to && near.has(w.to) && near.has(w.from)) { near.get(w.from)!.push(w.to); near.get(w.to)!.push(w.from); }
  const seen = new Set<string>();
  const tryIt = (next: Map<string, Cell>): boolean => {
    const at = closed(next), k = boxes.map(b => key(at.get(b.id)!)).join(' ');
    if (seen.has(k) || left <= 0) return false;
    seen.add(k);
    const n = judge(at);
    if (n >= now - 1) return false;
    now = n; best = at;
    return true;
  };
  /** A block in another cell: free, or its own from now on, and those there and below go down by one. */
  const moved = (id: string, to: Cell, push: 'none' | 'row' | 'col'): Map<string, Cell> => new Map([...best].map(([k, c]) => [k, k === id ? to : push === 'row' && c.row >= to.row ? { col: c.col, row: c.row + 1 } : push === 'col' && c.col >= to.col ? { col: c.col + 1, row: c.row } : c]));
  for (let again = true; again && left > 0;) {
    again = false;
    // all from one row on beside what is above it, as a text goes on in the next column: from the row where that is best
    const was = best, before = now;
    let to = best, least = now;
    for (let r = 1, rows = Math.max(...[...was.values()].map(c => c.row)); r <= rows; r++) {
      const w = 1 + Math.max(...[...was.values()].filter(c => c.row < r).map(c => c.col));
      best = was; now = before;
      if (tryIt(new Map([...was].map(([id, c]) => [id, c.row < r ? c : { col: c.col + w, row: c.row - r }]))) && now < least) { to = best; least = now; }
    }
    best = to; now = least;
    again = least < before;
    for (const b of boxes) {
      const me = best.get(b.id)!, full = new Map([...best].map(([id, c]) => [key(c), id])), spots = new Map<string, Cell>();
      const spot = (col: number, row: number): void => { if (col >= 0 && row >= 0 && (col !== me.col || row !== me.row)) spots.set(`${col},${row}`, { col, row }); };
      for (const id of near.get(b.id)!) { const c = best.get(id)!; for (const [dc, dr] of [[0, 1], [1, 0], [1, 1], [0, -1], [-1, 0], [-1, 1], [1, -1], [-1, -1], [0, 2], [2, 0]]) spot(c.col + dc, c.row + dr); }
      for (const [dc, dr] of [[0, 1], [1, 0], [0, -1], [-1, 0]]) spot(me.col + dc, me.row + dr);
      for (const [k, c] of spots) {
        const other = full.get(k);
        if (!other) { if (tryIt(moved(b.id, c, 'none'))) { again = true; break; } continue; }
        const swap = new Map(best);
        swap.set(b.id, c); swap.set(other, me);
        if (tryIt(swap) || tryIt(moved(b.id, c, 'row')) || tryIt(moved(b.id, c, 'col'))) { again = true; break; }
      }
      if (left <= 0) break;
    }
    // several at once: all of a column below a block, or all of a row right of it, go up, down or aside
    if (left > 0) for (const b of boxes) {
      const me = best.get(b.id)!, below = new Set([b.id]), todo = [b.id];
      while (todo.length) { const id = todo.pop()!; for (const w of wires) if (w.from === id && w.to && !below.has(w.to) && best.has(w.to)) { below.add(w.to); todo.push(w.to); } }
      const rest = new Set([...best].filter(([id]) => !below.has(id)).map(([, c]) => key(c)));
      for (const [dc, dr] of [[1, 0], [-1, 0], [0, -1], [0, 1], [1, -1], [-1, 1]]) {
        const next = new Map([...best].map(([id, c]) => [id, below.has(id) ? { col: c.col + dc, row: c.row + dr } : c]));
        if (me.col + dc < 0 || [...below].some(id => { const c = next.get(id)!; return c.col < 0 || c.row < 0 || rest.has(key(c)); })) continue;
        if (tryIt(next)) { again = true; break; }
      }
      if (left <= 0) break;
    }
  }
  return { at: best, worth: now };
}

/** Where a flow stands that somebody laid out: as it was laid, and a block that has no cell yet (or one that is taken) by the one that
 * leads to it, where there is room or room is made. */
export function kept(boxes: Box[], wires: Wire[], given: Map<string, Cell>): Map<string, Cell> {
  const at = new Map<string, Cell>(), full = new Set<string>(), key = (c: Cell): string => `${c.col},${c.row}`, rest: string[] = [];
  for (const { id } of boxes) { const c = given.get(id); if (c && !full.has(key(c))) { at.set(id, c); full.add(key(c)); } else rest.push(id); }
  while (rest.length) {
    const i = Math.max(0, rest.findIndex(id => wires.some(w => w.to === id && at.has(w.from)))), [id] = rest.splice(i, 1), by = wires.find(w => w.to === id && at.has(w.from)), a = by && at.get(by.from)!;
    let c = !a ? { col: 0, row: 1 + Math.max(-1, ...[...at.values()].map(x => x.row)) } : by.side ? { col: a.col + 1, row: a.row } : { col: a.col, row: a.row + 1 };
    if (full.has(key(c))) {  // a row of its own is put in
      if (by!.side) c = { col: c.col, row: c.row + 1 };
      if (full.has(key(c))) for (const [k, x] of at) if (x.row >= c.row) at.set(k, { col: x.col, row: x.row + 1 });
    }
    at.set(id, c);
    full.clear();
    for (const x of at.values()) full.add(key(x));
  }
  return closed(at);
}

/** A block to where it is let go, by the picture it was taken up from: into a cell, where another gives it its own; between two rows, or
 * over an edge, a new one opens. */
export function dropped(l: Laid, at: Map<string, Cell>, id: string, x: number, y: number): Map<string, Cell> {
  const me = at.get(id)!, { cols, rows } = l, over = 50;
  const col = x < cols[0].from - over ? -1 : x > cols.at(-1)!.to + over ? cols.length : cols.reduce((n, c, i) => (Math.abs(x - (c.from + c.to) / 2) < Math.abs(x - (cols[n].from + cols[n].to) / 2) ? i : n), 0);
  const row = rows.findIndex(r => y < r.to);
  const opens = row < 0 ? rows.length : y < rows[row].from ? row : -1;
  const next = new Map(at);
  if (opens >= 0) { for (const [k, c] of next) if (c.row >= opens) next.set(k, { col: c.col, row: c.row + 1 }); next.set(id, { col, row: opens }); }
  else { for (const [k, c] of next) if (k !== id && c.col === col && c.row === row) next.set(k, me); next.set(id, { col, row }); }
  return closed(next);
}
/** One cell on, by a key. */
export function stepped(at: Map<string, Cell>, id: string, dc: number, dr: number): Map<string, Cell> {
  const me = at.get(id)!, to = { col: me.col + dc, row: me.row + dr };
  return closed(new Map([...at].map(([k, c]) => [k, k === id ? to : c.col === to.col && c.row === to.row ? me : c])));
}
