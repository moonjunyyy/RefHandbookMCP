// The rules of the main page's arrangement (web/src/lib/arrange.ts), as they are: node reads the TypeScript itself.
// Run by run.sh; exits 1 on the first rule that does not hold.
import assert from 'node:assert/strict';
import { arrange, reading, room, settle } from '../src/lib/arrange.ts';

const S = { icon: { cols: 1, rows: 1 }, '1x1': { cols: 2, rows: 2 }, '2x1': { cols: 4, rows: 2 }, '4x2': { cols: 8, rows: 4 } };
const overlap = (a, b) => a.col < b.col + b.w && b.col < a.col + a.w && a.row < b.row + b.h && b.row < a.row + a.h;
const clean = (boxes, n) => boxes.every((a, i) => a.col >= 1 && a.row >= 1 && a.col + a.w - 1 <= n && boxes.every((b, j) => i === j || !overlap(a, b)));
const at = (b) => [b.col, b.row];

// with no kept place: the packing of a dense row flow — each cell in order into the first room it fits
let b = arrange([S.icon, S.icon, S.icon, S.icon, S['1x1'], S['4x2']], [], 12);
assert.deepEqual(b.map(at), [[1, 1], [2, 1], [3, 1], [4, 1], [5, 1], [1, 3]]);
b = arrange([S['1x1'], S['4x2'], S.icon, S.icon], [], 8);  // the wide one goes below; the icons fill the room beside the first
assert.deepEqual(b.map(at), [[1, 1], [1, 3], [3, 1], [4, 1]]);
b = arrange([S['4x2'], S.icon], [], 4);  // wider than the grid: as wide as the grid
assert.deepEqual([b[0].w, at(b[1])], [4, [1, 5]]);

// the case of the message: a 4x2, a 1x1, icons. Flowed, the icons stand in one row; put in the second row they stay
// there, and a second 1x1 stands under the first — nothing packs them back up
const sizes = [S['4x2'], S['1x1'], S.icon, S.icon, S['1x1']];
b = arrange(sizes, [], 12);
assert.deepEqual(b.map(at), [[1, 1], [9, 1], [11, 1], [12, 1], [11, 2]]);  // the second 1x1 into the first room it fits: beside, half a cell lower
const kept = [[1, 1], [9, 1], [11, 1], [11, 2], [9, 3]];
b = arrange(sizes, kept, 12);
assert.deepEqual(b.map(at), kept);
assert.deepEqual(arrange(sizes, [[1, 1], [9, 1], undefined, [11, 2], [9, 3]], 12).map(at), [[1, 1], [9, 1], [11, 1], [11, 2], [9, 3]]);  // a new cell: the first free room
assert.deepEqual(arrange([S.icon, S.icon], [[3, 4], [1, 9]], 12).map(at), [[3, 4], [1, 9]]);  // room left empty stays empty

// a kept place that is off the grid is not held; one taken by an earlier cell gives way downward
assert.deepEqual(arrange([S["1x1"], S["1x1"]], [[1, 1], [2, 2]], 12).map(at), [[1, 1], [2, 3]]);  // just below, in its own columns
assert.deepEqual(arrange([S['1x1']], [[12, 1]], 12).map(at), [[1, 1]]);
assert.deepEqual(arrange([S.icon, S.icon], [[0, 1], ['2', 1]], 12).map(at), [[1, 1], [2, 1]]);

// settle: the one put stays; what it covers goes just below it, and what that covers in turn
b = arrange([S.icon, S.icon, S['1x1']], [[1, 1], [2, 1], [3, 1]], 8);
b[2].col = 1;  // the 1x1 put onto the two icons
settle(b, 2);
assert.deepEqual(b.map(at), [[1, 3], [2, 3], [1, 1]]);
b = [{ col: 1, row: 1, w: 2, h: 2 }, { col: 1, row: 3, w: 2, h: 2 }, { col: 1, row: 2, w: 2, h: 2 }];
settle(b, 2);  // put between two: the upper is covered and goes below it, onto the lower, which goes below that
assert.ok(clean(b, 8) && b[2].row === 2);
assert.deepEqual(reading([{ col: 3, row: 2, w: 1, h: 1 }, { col: 1, row: 2, w: 1, h: 1 }, { col: 5, row: 1, w: 1, h: 1 }]), [2, 1, 0]);
assert.deepEqual(room([{ col: 1, row: 1, w: 8, h: 1 }], 1, 1, 8), [1, 2]);

// generated arrangements (a fixed seed): after any put, no two boxes overlap, none is off the grid, the one put is where it was put
let seed = 20261126;
const rnd = (k) => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed % k; };
const all = Object.values(S);
for (let run = 0; run < 2000; run++) {
  const n = [2, 4, 8, 12, 16][rnd(5)];
  const cells = Array.from({ length: 1 + rnd(12) }, () => all[rnd(all.length)]);
  const boxes = arrange(cells, cells.map(() => (rnd(3) ? [1 + rnd(n), 1 + rnd(8)] : undefined)), n);
  assert.ok(clean(boxes, n), `arrange ${run}`);
  for (let step = 0; step < 6; step++) {
    const k = rnd(boxes.length);
    const put = { col: 1 + rnd(n - boxes[k].w + 1), row: 1 + rnd(10) };
    Object.assign(boxes[k], put);
    settle(boxes, k);
    assert.ok(clean(boxes, n) && boxes[k].col === put.col && boxes[k].row === put.row, `settle ${run}/${step}`);
  }
}
console.log('arrange: the rules hold (2000 generated arrangements, 12000 puts)');
