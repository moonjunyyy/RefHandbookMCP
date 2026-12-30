// The networks that draw pictures larger (larger.json), beside the shared modules that work them out (shared/1/finer.ts):
// <out>/larger.json and, under its assets/, the numbers of each in 16 bits, one after another as they were written. What comes from their makers is a PyTorch file: a zip, whose entries are not
// packed, with a list of their names in Python's own way of writing. Only the names and the numbers are read of it, nothing is run.
// Without them — no way out of the host while building — the pictures are shown, made larger the other ways, and the page has no
// choice for this; the next build asks again. What came is kept in web/.larger/ (a build empties dist).

import { createHash } from 'node:crypto';
import { copyFileSync, existsSync, mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const HERE = fileURLToPath(new URL('..', import.meta.url)), KEPT = `${HERE}.larger`;
const { about, from, ...kinds } = JSON.parse(readFileSync(`${HERE}larger.json`, 'utf8'));
const digest = b => createHash('sha256').update(b).digest('hex');

async function fetched(name, sha256) {
  const kept = `${KEPT}/${sha256}.pth`;
  if (!existsSync(kept) || digest(readFileSync(kept)) !== sha256) {
    mkdirSync(KEPT, { recursive: true });
    try {
      const r = await fetch(`${from}${name}.pth`);
      if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
      const b = Buffer.from(await r.arrayBuffer());
      if (digest(b) !== sha256) throw new Error('what came is not the file larger.json names');
      writeFileSync(`${kept}.part`, b);
      renameSync(`${kept}.part`, kept);
    } catch (e) { rmSync(`${kept}.part`, { force: true }); throw e; }
  }
  return readFileSync(kept);
}

/** The arrays of such a file, in the order they are named in it. */
export function arrays(b) {
  let end = b.length - 22;
  while (b.readUInt32LE(end) !== 0x06054b50) end--;
  const held = new Map();
  let names = '';
  for (let i = 0, at = b.readUInt32LE(end + 16); i < b.readUInt16LE(end + 10); i++) {
    const size = b.readUInt32LE(at + 24), long = b.readUInt16LE(at + 28), head = b.readUInt32LE(at + 42), name = b.toString('utf8', at + 46, at + 46 + long);
    if (b.readUInt16LE(at + 10)) throw new Error(`${name} is packed`);
    const data = b.subarray(head + 30 + b.readUInt16LE(head + 26) + b.readUInt16LE(head + 28)).subarray(0, size), key = /\/data\/(\d+)$/.exec(name)?.[1];
    if (key) held.set(key, new Float32Array(data.buffer.slice(data.byteOffset, data.byteOffset + size)));
    else if (name.endsWith('/data.pkl')) names = data.toString('latin1');
    at += 46 + long + b.readUInt16LE(at + 30) + b.readUInt16LE(at + 32);
  }
  const out = [];
  for (const m of names.matchAll(/X([\s\S]{4})/g)) {  // a word: X, how long it is, its letters
    const key = names.substr(m.index + 5, Buffer.from(m[1], 'latin1').readUInt32LE());
    if (/^\d+$/.test(key) && held.has(key)) { out.push(held.get(key)); held.delete(key); }
  }
  if (held.size) throw new Error('arrays that are not named');
  return out;
}
/** Numbers in 16 bits, to the nearest. */
function halves(all) {
  const n = all.reduce((sum, a) => sum + a.length, 0), out = new Uint16Array(n);
  let at = 0;
  for (const a of all) for (const v of a) {
    const x = Math.abs(v), sign = v < 0 ? 0x8000 : 0;
    if (!(x < 65520)) throw new Error(`${v} is no number for 16 bits`);
    if (x < 2 ** -14) { out[at++] = sign | Math.round(x * 2 ** 24); continue; }
    const e = Math.floor(Math.log2(x)), m = Math.round((x / 2 ** e - 1) * 1024);
    out[at++] = sign | (((e + 15) << 10) + m);  // a rounding up to 1024 is the next power
  }
  return out;
}

export async function larger(out) {
  try {
    const said = {};
    for (const [kind, { layers, files }] of Object.entries(kinds)) {
      said[kind] = { layers, files: [] };
      for (const [name, sha256] of Object.entries(files)) {
        const all = arrays(await fetched(name, sha256)), want = [[3, 64], ...Array(layers).fill([64, 64]), [64, 48]].flatMap(([i, o], n) => [i * o * 9, o, ...(n <= layers ? [o] : [])]);
        if (all.map(a => a.length).join() !== want.join()) throw new Error(`${name} is not such a network`);
        const b = Buffer.from(halves(all).buffer), file = `assets/${name}-${digest(b).slice(0, 8)}.bin`;
        mkdirSync(`${out}/assets`, { recursive: true });
        writeFileSync(`${out}/${file}`, b);
        said[kind].files.push(file);
      }
    }
    copyFileSync(`${HERE}larger.LICENSE.txt`, `${out}/assets/larger.LICENSE.txt`);  // it goes with what is given away
    writeFileSync(`${out}/larger.json`, JSON.stringify(said));
  } catch (e) {
    console.warn(`web: no networks to draw pictures larger (${e.cause?.code ?? e.message}): the pages do without until a build fetches them from\n  ${from}`);
  }
}
