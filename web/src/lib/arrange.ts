// Where the main page's cells stand (pages/home.ts, docs/frame.md §4). The grid is counted in units: n unit
// columns as the window gives them, rows without end. A cell stands where the person put it at that width
// (Placement.at[n]); a cell with no place there takes the first free room, in the list's order — which, when no
// cell has a place, is the packing a dense grid flow gives. Nothing here packs a placed cell upward: the room the
// person leaves stays. No DOM: these are the rules alone, so they are tested as they are (e2e/arrange.mjs).

export interface Box { col: number; row: number; w: number; h: number }
/** The column and the row of a cell's first unit, from 1. */
export type Place = [number, number];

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
    const want = { col, row, w: Math.min(s.cols, n), h: s.rows };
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
