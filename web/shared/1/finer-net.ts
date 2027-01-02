// The networks that draw pictures larger, as the two ways of working them out (finer.ts: WebGPU, finer-gl.ts: WebGL 2) take them: each is
// a row of convolutions, three dots wide and high, and what they are is said by the site's larger.json (web/scripts/larger.mjs).

/** One of them: how many numbers of a dot it takes and gives (`o` in fours), how what comes out is bent, and the one before it whose numbers are added then. */
export interface Row { i: number; o: number; bend: '' | 'relu' | 'prelu' | 'silu'; add?: number }
export interface Net {
  id: string;
  for: 'photo' | 'drawing';
  scale: 2 | 4;
  /** What it draws of a dot: three colours, or how light it is (1), and then the colour is the picture's own. */
  colours: 1 | 3;
  /** What of the picture its drawing is added to: as it is, or in straight lines between its dots; '' — it draws all of it. */
  under: 'near' | 'line' | '';
  row: Row[];
  /** Where its numbers are; of two, what lies between them is a network as well. */
  files: string[];
  bytes: number;
  /** Who made it, under what it is given away, and what they call it. */
  name: string; by: string; licence: string; home: string;
}
/** How light a colour is, as those who made the networks that draw that alone reckon it (BT.709). */
export const LIGHT = [.2126, .7152, .0722];

export interface Upper {
  /** Of a picture's piece the part at (x, y), w by h, `grow` times as large. The rest of the piece is what it looks at besides. */
  larger(piece: ImageData, x: number, y: number, w: number, h: number, grow: number): Promise<ImageData>;
  off(): void;
}

/** The rooms the row is worked in: which one each of it writes into, none that is still to be read. */
export function rooms(row: Row[]): { at: number[]; n: number } {
  const until = row.map((_, n) => Math.max(n + 1, ...row.map((r, m) => (r.add === n ? m : 0)))), at: number[] = [];
  let n = 0;
  row.forEach((_, k) => { let s = 0; while (at.some((q, j) => q === s && until[j] >= k)) s++; at.push(s); n = Math.max(n, s + 1); });
  return { at, n };
}
/** The numbers of each, cut from all of them: the weights (out, in, down, across), what is added, and how much of what is below nought is let through. */
export function cut(row: Row[], all: Float32Array): { w: Float32Array; plus: Float32Array; low: Float32Array }[] {
  let at = 0;
  const take = (n: number): Float32Array => all.subarray(at, at += n);
  const out = row.map(r => ({ w: take(r.i * r.o * 9), plus: take(r.o), low: r.bend === 'prelu' ? take(r.o) : new Float32Array(r.o).fill(r.bend === 'relu' ? 0 : 1) }));
  if (at !== all.length) throw new Error('these are not the numbers of that network');
  return out;
}
/** One after another, whoever asks: a runner has one set of rooms. */
export function queued(larger: Upper['larger'], off: () => void): Upper {
  let busy: Promise<unknown> = Promise.resolve(), gone = false;
  return {
    larger: (...of) => { const then = busy.then(() => { if (gone) throw new Error('gone'); return larger(...of); }); busy = then.catch(() => undefined); return then; },
    off() { if (!gone) { gone = true; void busy.then(off); } },
  };
}
/** Whether it comes out right here: there are more kinds of graphics than were tried. What is made larger is, made smaller again, what it was. */
export async function sound(u: Upper): Promise<boolean> {
  const n = 24, px = new ImageData(n, n);
  for (let i = 0; i < n * n; i++) { const v = (i % n) + Math.floor(i / n) < n ? 70 : 190; px.data.set([v, v, 255 - v, 255], 4 * i); }
  const r = await u.larger(px, 4, 4, 16, 16, 1);
  let far = 0;
  for (let y = 0; y < 16; y++) for (let x = 0; x < 16; x++) for (let c = 0; c < 3; c++) far += Math.abs(r.data[4 * (y * 16 + x) + c] - px.data[4 * ((y + 4) * n + x + 4) + c]);
  return far / 16 / 16 / 3 < 20;
}
