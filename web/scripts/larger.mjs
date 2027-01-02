// The networks that draw pictures larger (larger.json), beside the shared modules that work them out (shared/1/finer.ts):
// <out>/larger.json, what each of them is (finer-net.ts Net), and under its assets/ the numbers of each in 16 bits, layer after layer.
//
// What comes from those who made them is a PyTorch file (a zip whose entries are not packed, with a list of their names in Python's own
// way of writing) or an ONNX one (protobuf). Only names, kinds and numbers are read of them, nothing is run, and a file that is not the
// one larger.json names, or not a row of convolutions of that shape, is not taken.
//
// Of two shapes there are: `compact` (SRVGGNetCompact: one convolution, `layers` more, each bent by slopes of its own, and a last one for what
// is added to the picture's nearest dot) and `artcnn` (ArtCNN: of how light the picture is alone; `blocks` of three with what went in added again,
// or `layers` in a row, then what the first one gave added to all of it).
//
// Without them — no way out of the host while building — the pictures are made larger the other ways, and the page has only the networks
// that came; the next build asks again for the rest. What came is kept in web/.larger/ (a build empties dist).

import { createHash } from 'node:crypto';
import { copyFileSync, existsSync, mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const HERE = fileURLToPath(new URL('..', import.meta.url)), KEPT = `${HERE}.larger`;
const digest = b => createHash('sha256').update(b).digest('hex');

async function fetched(url, sha256) {
  const kept = `${KEPT}/${sha256}${/\.\w+$/.exec(url)[0]}`;
  if (!existsSync(kept) || digest(readFileSync(kept)) !== sha256) {
    mkdirSync(KEPT, { recursive: true });
    try {
      const r = await fetch(url);
      if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
      const b = Buffer.from(await r.arrayBuffer());
      if (digest(b) !== sha256) throw new Error('what came is not the file larger.json names');
      writeFileSync(`${kept}.part`, b);
      renameSync(`${kept}.part`, kept);
    } catch (e) { rmSync(`${kept}.part`, { force: true }); throw e; }
  }
  return readFileSync(kept);
}

/** Numbers in 16 bits and as the page has them, to the nearest. */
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
const whole = b => Float32Array.from(new Uint16Array(b), v => { const e = (v >> 10) & 31, m = v & 1023; return (v & 32768 ? -1 : 1) * (e ? 2 ** (e - 15) * (1 + m / 1024) : m * 2 ** -24); });
const bytes = b => b.buffer.slice(b.byteOffset, b.byteOffset + b.length);

/** What a list in Python's own way of writing says, as plain values: what it would call is not called, only said ({call, with}). */
function pickled(b) {
  const stack = [], memo = new Map(), marks = [];
  const pop = () => stack.pop(), since = () => stack.splice(marks.pop()), line = () => { const from = at; while (b[at] !== 10) at++; return b.toString('latin1', from, at++); };
  const put = pairs => { const into = stack.at(-1), of = into.pairs ?? into; for (let n = 0; n < pairs.length; n += 2) of.set(pairs[n], pairs[n + 1]); };
  let at = 0;
  for (;;) {
    const op = String.fromCharCode(b[at++]);
    switch (op) {
      case '\x80': at++; break;
      case 'c': stack.push(`${line()}.${line()}`); break;
      case 'q': memo.set(b[at++], stack.at(-1)); break;
      case 'r': memo.set(b.readUInt32LE(at), stack.at(-1)); at += 4; break;
      case 'h': stack.push(memo.get(b[at++])); break;
      case 'j': stack.push(memo.get(b.readUInt32LE(at))); at += 4; break;
      case '(': marks.push(stack.length); break;
      case 't': case 'l': stack.push(since()); break;
      case '\x85': case '\x86': case '\x87': stack.push(stack.splice(-(b[at - 1] - 0x84))); break;
      case ')': case ']': stack.push([]); break;
      case '}': stack.push(new Map()); break;
      case 'X': { const n = b.readUInt32LE(at); stack.push(b.toString('utf8', at + 4, at += 4 + n)); break; }
      case 'K': stack.push(b[at++]); break;
      case 'M': stack.push(b.readUInt16LE(at)); at += 2; break;
      case 'J': stack.push(b.readInt32LE(at)); at += 4; break;
      case 'G': stack.push(b.readDoubleBE(at)); at += 8; break;
      case '\x88': case '\x89': stack.push(op === '\x88'); break;
      case 'N': stack.push(null); break;
      case 'Q': stack.push({ held: pop() }); break;
      case 'R': { const w = pop(), call = pop(); stack.push({ call, with: w, pairs: new Map() }); break; }
      case 's': put(stack.splice(-2)); break;
      case 'u': put(since()); break;
      case 'a': { const v = pop(); stack.at(-1).push(v); break; }
      case 'e': { const v = since(); stack.at(-1).push(...v); break; }
      case 'b': pop(); break;
      case '.': return pop();
      default: throw new Error(`a list with something else in it (${op.charCodeAt(0)})`);
    }
  }
}
/** The arrays of a PyTorch file's network, by the numbers in their names, the weights of one before what is added; each laid out as it is counted, whatever way it was kept. */
export function arrays(b) {
  let end = b.length - 22, list = null;
  while (b.readUInt32LE(end) !== 0x06054b50) end--;
  const held = new Map();
  for (let i = 0, at = b.readUInt32LE(end + 16); i < b.readUInt16LE(end + 10); i++) {
    const size = b.readUInt32LE(at + 24), long = b.readUInt16LE(at + 28), head = b.readUInt32LE(at + 42), name = b.toString('utf8', at + 46, at + 46 + long), key = /\/data\/(\d+)$/.exec(name)?.[1];
    if (key || name.endsWith('/data.pkl')) {
      if (b.readUInt16LE(at + 10)) throw new Error(`${name} is packed`);
      const data = b.subarray(head + 30 + b.readUInt16LE(head + 26) + b.readUInt16LE(head + 28)).subarray(0, size);
      if (key) held.set(key, data); else list = pickled(data);
    }
    at += 46 + long + b.readUInt16LE(at + 30) + b.readUInt16LE(at + 32);
  }
  const all = list?.pairs ?? list, named = (x => x?.pairs ?? x)(all.get('params_ema') ?? all.get('params') ?? all), out = [];
  for (const [name, { call, with: w }] of named) {
    const [{ held: [, kind, key] }, from, size, step] = w, m = /\.(\d+)\.(weight|bias)$/.exec(name), data = held.get(key);
    if (call !== 'torch._utils._rebuild_tensor_v2' || !m || !data || !/^torch\.(Float|Half)Storage$/.test(kind)) throw new Error(`${name} is something else`);
    const flat = kind === 'torch.HalfStorage' ? whole(bytes(data)) : new Float32Array(bytes(data)), of = new Float32Array(size.reduce((a, n) => a * n, 1));
    for (let n = 0; n < of.length; n++) { let at = from; for (let k = size.length - 1, rest = n; k >= 0; rest = Math.floor(rest / size[k]), k--) at += (rest % size[k]) * step[k]; of[n] = flat[at]; }
    out.push({ at: 2 * Number(m[1]) + Number(m[2] === 'bias'), of });
  }
  return out.sort((a, b) => a.at - b.at).map(x => x.of);
}

/** What a piece of protobuf holds: [field, number or bytes] after one another. */
function* fields(b) {
  let at = 0;
  const number = () => { let v = 0, by = 1, c; do { c = b[at++]; v += (c & 127) * by; by *= 128; } while (c & 128); return v; };
  while (at < b.length) {
    const key = number(), kind = key & 7;
    if (kind === 0) yield [key >>> 3, number()];
    else if (kind === 2) { const n = number(); yield [key >>> 3, b.subarray(at, at += n)]; }
    else if (kind === 5 || kind === 1) { const n = kind === 5 ? 4 : 8; yield [key >>> 3, b.subarray(at, at += n)]; }
    else throw new Error('this is no ONNX file');
  }
}
/** An ONNX file's graph: what it does, in order, and the numbers of its convolutions — the weights, then what is added. */
export function graph(b) {
  const held = new Map(), does = [], out = [], all = (of, n) => of.filter(([f]) => f === n).map(([, v]) => v), text = v => v.toString('utf8');
  for (const [, v] of [...fields(all([...fields(b)], 7)[0])].filter(([f]) => f === 5)) {
    const of = [...fields(v)], raw = all(of, 9)[0];
    if (all(of, 2)[0] === 1 && raw) held.set(text(all(of, 8)[0]), new Float32Array(bytes(raw)));
  }
  for (const [, v] of [...fields(all([...fields(b)], 7)[0])].filter(([f]) => f === 1)) {
    const of = [...fields(v)], does_ = text(all(of, 4)[0]);
    does.push(does_);
    if (does_ === 'Conv') out.push(...all(of, 1).slice(1).map(x => held.get(text(x))));
  }
  return { does, out };
}

const LIGHT = [.2126, .7152, .0722];  // finer-net.ts
/** A network as the page takes it, and its numbers, made of the makers' file. */
const SHAPES = {
  compact({ layers, scale }, b) {
    const row = [3, ...Array(layers).fill(64)].map(i => ({ i, o: 64, bend: 'prelu' })).concat({ i: 64, o: 3 * scale * scale, bend: '' });
    return { net: { colours: 3, under: 'near', row }, all: arrays(b) };
  },
  artcnn({ layers = 0, blocks = 0, width: w, scale }, b) {
    const { does, out } = graph(b), row = [{ i: 1, o: w, bend: '' }], want = ['Conv'];
    const more = (bend, add) => { row.push({ i: w, o: w, bend, ...(add === undefined ? {} : { add }) }); want.push('Conv', ...{ relu: ['Relu'], silu: ['Sigmoid', 'Mul'], '': [] }[bend], ...(add === undefined ? [] : ['Add'])); };
    for (let n = 0; n < layers; n++) more('relu');
    for (let n = 0; n < blocks; n++) { const from = row.length - 1; more('silu'); more('silu'); more('', from); }
    more('', 0);
    row.push({ i: w, o: scale * scale, bend: '' });
    if (does.join() !== [...want, 'Conv', 'DepthToSpace', 'Clip'].join()) throw new Error('it does something else');
    // the first one is given how light a dot is: of its three colours, each by its share
    out[0] = Float32Array.from({ length: w * 27 }, (_, n) => out[0][Math.floor(n / 27) * 9 + n % 9] * LIGHT[Math.floor(n / 9) % 3]);
    row[0].i = 3;
    return { net: { colours: 1, under: 'line', row }, all: out };
  },
};

export async function larger(out) {
  const { nets } = JSON.parse(readFileSync(`${HERE}larger.json`, 'utf8')), said = [], not = [];
  mkdirSync(`${out}/assets`, { recursive: true });
  for (const { id, shape, files, for: for_, scale, name, by, licence, home } of nets) {
    try {
      const made = [];
      for (const [url, sha256] of Object.entries(files)) {
        const { net, all } = SHAPES[shape.kind]({ ...shape, scale }, await fetched(url, sha256)), want = net.row.flatMap(({ i, o, bend }) => [i * o * 9, o, ...(bend === 'prelu' ? [o] : [])]);
        if (all.map(a => a?.length).join() !== want.join()) throw new Error('it is not of that shape');
        const b = Buffer.from(halves(all).buffer), file = `assets/${/([^/]*)\.\w+$/.exec(url)[1]}-${digest(b).slice(0, 8)}.bin`;
        made.push({ net, b, file });
      }
      for (const { b, file } of made) writeFileSync(`${out}/${file}`, b);
      said.push({ id, for: for_, scale, ...made[0].net, files: made.map(m => m.file), bytes: made.reduce((n, m) => n + m.b.length, 0), name, by, licence, home });
    } catch (e) { not.push(`${id} (${e.cause?.code ?? e.message}): ${Object.keys(files).join(' ')}`); }
  }
  copyFileSync(`${HERE}larger.LICENSE.txt`, `${out}/assets/larger.LICENSE.txt`);  // it goes with what is given away
  if (said.length) writeFileSync(`${out}/larger.json`, JSON.stringify({ nets: said }));
  if (not.length) console.warn(`web: networks that draw pictures larger, not to be had: the pages do without them until a build fetches them\n  ${not.join('\n  ')}`);
}
