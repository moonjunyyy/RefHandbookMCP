// Where the main page's cells stand (pages/home.ts, docs/frame.md §4). The grid is counted in units: n unit
// columns as the window gives them, rows without end. While the person has put nothing by hand at a width, the cells
// arrange themselves there, with no gap left as far as their sizes allow (fill). Once they have, a cell stands where
// they put it (Placement.at[n]) and one with no place takes the first free room (arrange); nothing packs a placed cell
// upward: the room the person leaves stays. No DOM: these are the rules alone, so they are tested as they are
// (e2e/arrange.mjs).

export interface Box { col: number; row: number; w: number; h: number }
/** The column and the row of a cell's first unit, from 1; and its columns and rows, where they are not its size's. */
export type Place = [col: number, row: number, cols?: number, rows?: number];

const covers = (a: Box, b: Box): boolean =>
  a.col < b.col + b.w && b.col < a.col + a.w && a.row < b.row + b.h && b.row < a.row + a.h;

/** The first free room of w by h units among the boxes, in reading order from a row on (w is at most n). */
export function room(boxes: readonly (Box | null)[], w: number, h: number, n: number, from = 1): Place {
  for (let row = from; ; row++) {
    for (let col = 1; col + w - 1 <= n; col++) {
      const want = { col, row, w, h };
      if (!boxes.some(b => b && covers(b, want))) return [col, row];
    }
  }
}

/** The cells' boxes on a grid of n unit columns: a kept place holds while it is on the grid; where another holds it by
 * now (the earlier cell, one that has grown), the cell stands just below, in its own columns. Every other cell takes the
 * first free room, in order. A cell wider than the grid is as wide as the grid. */
export function arrange(sizes: readonly { cols: number; rows: number }[], places: readonly (Place | undefined)[], n: number): Box[] {
  const out: (Box | null)[] = sizes.map(() => null);
  sizes.forEach((s, i) => {
    const at = places[i];
    if (!Array.isArray(at)) return;
    const [col, row] = at;
    const own = Number.isInteger(at[2]) && Number.isInteger(at[3]);  // drawn there at another size than its own
    const want = { col, row, w: Math.min(own ? at[2]! : s.cols, n), h: own ? at[3]! : s.rows };
    if (!(Number.isInteger(col) && Number.isInteger(row) && col >= 1 && row >= 1 && col + want.w - 1 <= n)) return;
    for (let b; (b = out.find(x => x && covers(x, want))); ) want.row = b.row + b.h;
    out[i] = want;
  });
  sizes.forEach((s, i) => {
    if (out[i]) return;
    const w = Math.min(s.cols, n);
    const [col, row] = room(out, w, s.rows, n);
    out[i] = { col, row, w, h: s.rows };
  });
  return out as Box[];
}

/** After the person put boxes[k] where it is: what it covers gives way downward, to just below it, and what that
 * covers in turn. boxes[k] does not move; of two others the lower gives way (the later in the row, when level). */
export function settle(boxes: Box[], k: number): void {
  for (let pass = 0; pass < 10000; pass++) {
    let moved = false;
    for (let i = 0; i < boxes.length; i++) {
      for (let j = i + 1; j < boxes.length; j++) {
        const a = boxes[i], b = boxes[j];
        if (!covers(a, b)) continue;
        const first = j === k || (i !== k && (a.row > b.row || (a.row === b.row && a.col > b.col)));
        const [stay, go] = first ? [b, a] : [a, b];
        go.row = stay.row + stay.h;
        moved = true;
      }
    }
    if (!moved) return;
  }
}

/** The cells' indexes in the reading order of their boxes: by row, then by column. */
export function reading(boxes: readonly Box[]): number[] {
  return boxes.map((_, i) => i).sort((a, b) => boxes[a].row - boxes[b].row || boxes[a].col - boxes[b].col || a - b);
}

// ── the grid filled: where the cells stand while the person has put none by hand, and when they ask for it ──

/** A cell to place: its size in units, and whether it may be drawn larger to fill what is left beside it. */
export interface Piece { cols: number; rows: number; grows?: boolean }
/** What an arrangement costs, in cells left empty: one under the last row is seen less than one with something below it,
 * a cell drawn larger than it is less still, and one taken out of the order it stands in least. */
const COST = { hole: 6, tail: 4, grown: 2, wider: .4, turn: .5 };
const BEAM = 60;       // the arrangements followed side by side
const FOLLOWED = 28;   // more pieces than this are placed in their order alone

/** One arrangement so far: how deep each column is, the pieces placed (bits) and the cells of those left, what it costs. */
interface State { high: number[]; used: number; left: number; cost: number; at: Put | null }
interface Put { i: number; col: number; row: number; w: number; h: number; before: Put | null }

/** The cells' boxes with nothing left between them, as far as the sizes allow: cells stand on the lines of whole cells (g units
 * a side), icons side by side in cells of their own, in the order they are listed as near as that comes to; a cell that may
 * is drawn larger, to a size the site has (`sizes`), where it fills what would stay empty. Of the arrangements followed, the
 * one that costs least: the same each time for the same cells. */
export function fill(pieces: readonly Piece[], n: number, g: number, sizes: readonly { cols: number; rows: number }[]): Box[] {
  const columns = Math.max(1, Math.floor(n / g));
  const small = pieces.flatMap((p, i) => (p.cols < g || p.rows < g ? [i] : []));
  if (columns === 1 || small.length === pieces.length) return arrange(pieces, [], n);  // one under another; icons alone: rows of them
  const icons = small.length > 1 ? small : [];  // one icon among cells is drawn as a cell
  // the pieces as whole cells: each cell with the sizes it may be drawn at (its own first), and the icons as one block of
  // cells, wide or tall, as many as they need
  type Shape = [w: number, h: number, extra: number];
  const items: { i: number; shapes: Shape[] }[] = [];
  const need = Math.ceil(icons.length / (g * g));
  pieces.forEach((p, i) => {
    if (icons.includes(i)) {
      if (i !== icons[0]) return;
      const blocks: Shape[] = [];
      for (let h = 1; h <= need; h++) { const w = Math.ceil(need / h); if (w <= columns && !blocks.some(b => b[0] === w)) blocks.push([w, h, 0]); }
      items.push({ i: -1, shapes: blocks });
      return;
    }
    const w = Math.min(Math.max(1, Math.round(p.cols / g)), columns), h = Math.max(1, Math.round(p.rows / g));
    const larger: Shape[] = p.grows ? sizes.flatMap((s): Shape[] => {
      const [c, r] = [s.cols / g, s.rows / g], extra = c * r - w * h;
      return Number.isInteger(c) && Number.isInteger(r) && c >= w && r >= h && c <= columns && extra > 0 && extra <= Math.max(2, w * h) ? [[c, r, extra]] : [];
    }) : [];
    items.push({ i, shapes: [[w, h, 0], ...larger.sort((a, b) => a[2] - b[2])] });
  });

  const every = 2 ** items.length - 1;
  const own = (k: number): number => items[k].shapes[0][0] * items[k].shapes[0][1];
  let states: State[] = [{ high: Array(columns).fill(0), used: 0, left: items.reduce((sum, _, k) => sum + own(k), 0), cost: 0, at: null }];
  /** What it comes to at the least: the last row is made up to its end, and nothing makes up a cell for less than a cell grown. */
  const least = (s: State): number => s.cost + COST.grown * ((columns - (s.high.reduce((a, b) => a + b, 0) + s.left) % columns) % columns);
  let best: State | null = null;
  while (states.length) {
    const next = new Map<string, State>();
    const offer = (s: State): void => {
      if (best && least(s) >= best.cost) return;
      const key = `${s.used}|${s.high.join()}`, was = next.get(key);
      if (!was || s.cost < was.cost) next.set(key, s);
    };
    for (const s of states) {
      const low = Math.min(...s.high), col = s.high.indexOf(low);
      let room = 1;
      while (col + room < columns && s.high[col + room] === low) room++;
      if (s.used === every) {
        const top = Math.max(...s.high), cost = s.cost + COST.tail * s.high.reduce((sum, h) => sum + top - h, 0);
        if (!best || cost < best.cost) best = { ...s, cost };
        continue;
      }
      let passed = 0;
      const tried = new Set<string>();
      for (let k = 0; k < items.length; k++) {
        if (s.used & (1 << k)) continue;
        const it = items[k], alike = JSON.stringify(it.shapes);
        if (!tried.has(alike)) {  // of the same ones, the first in the order
          tried.add(alike);
          for (const [w, h, extra] of it.shapes) {
            if (w > room) continue;
            const high = s.high.slice();
            for (let c = col; c < col + w; c++) high[c] = low + h;
            offer({ high, used: s.used | (1 << k), left: s.left - own(k), at: { i: it.i, col, row: low, w, h, before: s.at },
              cost: s.cost + COST.turn * passed + COST.grown * extra + (extra && w > it.shapes[0][0] ? COST.wider : 0) });
          }
        }
        passed++;
        if (items.length > FOLLOWED) break;
      }
      // or nothing stands here: the gap is as deep as what is beside it
      const beside = Math.min(col > 0 ? s.high[col - 1] : Infinity, col + room < columns ? s.high[col + room] : Infinity);
      if (Number.isFinite(beside)) {
        const high = s.high.slice();
        for (let c = col; c < col + room; c++) high[c] = beside;
        offer({ ...s, high, cost: s.cost + COST.hole * room * (beside - low) });
      }
    }
    states = [...next.values()].sort((a, b) => least(a) - least(b) || a.left - b.left).slice(0, BEAM);
  }

  const out: Box[] = pieces.map(p => ({ col: 1, row: 1, w: Math.min(p.cols, n), h: p.rows }));
  for (let p = best?.at ?? null; p; p = p.before) {
    if (p.i >= 0) { out[p.i] = { col: p.col * g + 1, row: p.row * g + 1, w: p.w * g, h: p.h * g }; continue; }
    icons.forEach((i, m) => { out[i] = { col: p!.col * g + 1 + (m % (p!.w * g)), row: p!.row * g + 1 + Math.floor(m / (p!.w * g)), w: pieces[i].cols, h: pieces[i].rows }; });
  }
  return out;
}
