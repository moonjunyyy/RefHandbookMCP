// Pictures made larger by a small network on the graphics of this device: a row of convolutions that was shown pictures which had been
// made smaller, blurred, noisy and pressed, and what they were before. There are several (larger.json; web/scripts/larger.mjs fetches
// their numbers from those who made them when this is built): for photos and for drawings, some that keep to what is there, some that
// draw more. What one draws where a small picture says nothing is a likely thing, not what was there: it is for looking, and the file
// stays as it is.
//
// There are two ways to the graphics, WebGPU here and WebGL 2 (finer-gl.ts), and the same numbers go through both. Which is the faster
// depends on the device, and no one can tell beforehand: where it has both, each draws a few of the first pieces, and the faster one
// the rest, now and the next time.

import { can as canGl, upper as byGl } from './finer-gl';
import { LIGHT, cut, queued, rooms, sound } from './finer-net';
import type { Net, Row, Upper } from './finer-net';
export type { Net } from './finer-net';

// what is used of WebGPU, said loosely: the library of types has it not yet
type GPUBuffer = any; type GPUBindGroup = any; type GPUComputePipeline = any;  // eslint-disable-line
declare const GPUBufferUsage: Record<string, number>, GPUMapMode: { READ: number };
const gpu = (): any => (navigator as any).gpu;  // eslint-disable-line

export type Way = 'gpu' | 'gl';
/** A network at work, and how it goes: which way, and the milliseconds a piece takes of late. */
export interface Drawer extends Upper { pace(): { way: Way; ms: number } | null }

const AT = '/apps/site/shared/1/';
let told: Promise<Net[]> | null = null;
/** The networks the site has. */
export const nets = (): Promise<Net[]> => (told ??= fetch(`${AT}larger.json`).then(async r => (r.ok && /json/.test(r.headers.get('content-type') ?? '') ? (await r.json()).nets ?? [] : []), () => []));
const adapter = async (): Promise<any> => gpu()?.requestAdapter({ powerPreference: 'high-performance' }).catch(() => null);  // eslint-disable-line
/** The ways this device has. */
export const ways = async (): Promise<Way[]> => [...(await adapter() ? ['gpu' as const] : []), ...(canGl() ? ['gl' as const] : [])];

/** 16-bit numbers as the site keeps them, as 32-bit ones, and back. */
function floats(b: ArrayBuffer): Float32Array {
  const from = new Uint16Array(b), out = new Float32Array(from.length);
  for (let i = 0; i < from.length; i++) { const v = from[i], e = (v >> 10) & 31, m = v & 1023; out[i] = (v & 32768 ? -1 : 1) * (e ? 2 ** (e - 15) * (1 + m / 1024) : m * 2 ** -24); }
  return out;
}
function halves(from: Float32Array): Uint16Array<ArrayBuffer> {
  const bits = new Uint32Array(from.buffer, from.byteOffset, from.length), out = new Uint16Array(from.length);
  for (let i = 0; i < from.length; i++) {
    const v = bits[i], e = ((v >>> 23) & 255) - 112;
    out[i] = (v >>> 16) & 32768 | (e > 0 ? ((e << 10) | ((v >>> 13) & 1023)) + ((v >>> 12) & 1) : Math.round(Math.abs(from[i]) * 2 ** 24));
  }
  return out;
}
const got = new Map<string, Promise<Float32Array>>();
const numbers = (file: string): Promise<Float32Array> => {
  if (!got.has(file)) {
    const it = fetch(AT + file).then(r => { if (!r.ok) throw new Error(String(r.status)); return r.arrayBuffer(); }).then(floats);
    it.catch(() => got.delete(file));  // asked for again the next time
    got.set(file, it);
  }
  return got.get(file)!;
};

/** A layer. `f`: the kind of number it is worked in, 16 bits where the graphics have them (half of what is to be carried, which is most of the work). */
const layer = ({ i: I, o: O, bend, add }: Row, first: boolean, f: 'f16' | 'f32'): string => `${f === 'f16' ? 'enable f16;' : ''}
struct Size { w: u32, h: u32 }
alias V = vec4<${f}>;
const I = ${Math.ceil(I / 4)}u; const O = ${O / 4}u;   // numbers in and out of a dot, four at a time
@group(0) @binding(0) var<uniform> p: Size;
@group(0) @binding(1) var<storage, read> x: array<${first ? 'u32' : 'V'}>;
@group(0) @binding(2) var<storage, read> k: array<mat4x4<${f}>>;
@group(0) @binding(3) var<storage, read> b: array<V>;        // what is added, then how much of what is below nought is let through
@group(0) @binding(4) var<storage, read_write> y: array<V>;
${add === undefined ? '' : '@group(0) @binding(5) var<storage, read> a: array<V>;   // what an earlier one gave, added at the end'}
@compute @workgroup_size(8, 8) fn main(@builtin(global_invocation_id) g: vec3u) {
  if (g.x >= p.w || g.y >= p.h) { return; }
  var s: array<V, O>;
  for (var o = 0u; o < O; o++) { s[o] = b[o]; }
  for (var d = 0u; d < 9u; d++) {
    let at = vec2i(g.xy) + vec2i(i32(d % 3u), i32(d / 3u)) - 1;
    if (any(at < vec2i(0)) || at.x >= i32(p.w) || at.y >= i32(p.h)) { continue; }
    let there = (u32(at.y) * p.w + u32(at.x)) * I;
    for (var i = 0u; i < I; i++) {
      let v = ${first ? 'V(unpack4x8unorm(x[there + i]))' : 'x[there + i]'};
      let n = (d * I + i) * O;
      for (var o = 0u; o < O; o++) { s[o] += k[n + o] * v; }
    }
  }
  let to = (g.y * p.w + g.x) * O;
  for (var o = 0u; o < O; o++) { y[to + o] = ${bend === 'silu' ? 's[o] / (1. + exp(-max(s[o], V(-10.))))' : 'select(s[o] * b[O + o], s[o], s[o] > V(0.))'}${add === undefined ? '' : ' + a[to + o]'}; }
}`;
/** What is drawn of each dot, laid out as S by S dots of it, on what the picture itself has there. */
const last = ({ scale: S, colours, under }: Net, f: 'f16' | 'f32'): string => `${f === 'f16' ? 'enable f16;' : ''}
struct Part { w: u32, h: u32, x: u32, y: u32, pw: u32, ph: u32, grow: u32, none: u32 }
const S = ${S}u; const Z = ${Math.ceil(colours * S * S / 4)}u;
@group(0) @binding(0) var<uniform> p: Part;
@group(0) @binding(1) var<storage, read> x: array<u32>;          // the picture's piece
@group(0) @binding(2) var<storage, read> z: array<vec4<${f}>>;   // each of S * S dots, colour after colour
@group(0) @binding(3) var<storage, read_write> out: array<u32>;
fn dot_(at: vec2i) -> vec3f { let q = vec2u(clamp(at, vec2i(0), vec2i(i32(p.w), i32(p.h)) - 1)); return unpack4x8unorm(x[q.y * p.w + q.x]).rgb; }
@compute @workgroup_size(8, 8) fn main(@builtin(global_invocation_id) g: vec3u) {
  if (g.x >= p.pw * p.grow || g.y >= p.ph * p.grow) { return; }
  let at = vec2u(p.x, p.y) + g.xy / p.grow;
  let n = S / p.grow;
  let i = (at.y * p.w + at.x) * Z;
  var c = vec3f(0.);
  for (var j = 0u; j < n * n; j++) {
    let q = (g.xy % p.grow) * n + vec2u(j % n, j / n);
    let s = q.y * S + q.x;
    ${{ near: 'var v = dot_(vec2i(at));', line: `let w = vec2f(at) + (vec2f(q) + .5) / f32(S) - .5; let f = fract(w); let o = vec2i(floor(w));
    var v = mix(mix(dot_(o), dot_(o + vec2i(1, 0)), f.x), mix(dot_(o + vec2i(0, 1)), dot_(o + 1), f.x), f.y);`, '': 'var v = vec3f(0.);' }[under]}
    ${colours === 3 ? 'v += vec3f(f32(z[i + s / 4u][s % 4u]), f32(z[i + (S * S + s) / 4u][s % 4u]), f32(z[i + (2u * S * S + s) / 4u][s % 4u]));' : `v += f32(z[i + s / 4u][s % 4u]) - dot(v, vec3f(${LIGHT.join()}));`}
    c += v;
  }
  out[g.y * p.pw * p.grow + g.x] = pack4x8unorm(vec4f(clamp(c / f32(n * n), vec3f(0.), vec3f(1.)), 1.));
}`;

/** The network, ready to draw. `clean`: of one that is two, where between them. `by`: this way alone; `any`: also where the processor stands for
 * the graphics (a try). Null: not on this device, or the site has it not. */
export async function upper(id: string, clean: number, by: Way | '' = '', any = false): Promise<Drawer | null> {
  const net = (await nets()).find(n => n.id === id);
  if (!net) return null;
  const [w1, w2] = await Promise.all(net.files.map(numbers));
  // the one that takes noise away and the one that keeps it are the same network, shown different things: what is between them is between their numbers
  const all = w2 ? w1.map((v, i) => (1 - clean) * v + clean * w2[i]) : w1;
  const make: Record<Way, () => Promise<Upper | null>> = { gpu: () => byGpu(net, all), gl: () => byGl(net, all, any) };
  const way = by || known();
  for (const w of way === 'gpu' ? ['gpu', 'gl'] as const : way === 'gl' ? ['gl', 'gpu'] as const : []) {
    const u = w === way || !by ? await make[w]().catch(() => null) : null;
    if (u) return timed({ [w]: u });
  }
  if (way) return null;
  const a = await make.gpu().catch(() => null), b = await make.gl().catch(() => null);
  return a || b ? timed({ ...(a ? { gpu: a } : {}), ...(b ? { gl: b } : {}) }) : null;
}
const KEPT = 'finer:way', TRIES = 3;
/** Which way was the faster on this browser, when that was seen. */
function known(): Way | '' {
  try { const k = JSON.parse(localStorage.getItem(KEPT) ?? 'null'); return k?.on === navigator.userAgent ? k.way : ''; } catch { return ''; }
}
/** The ways there are, by turns until each has drawn a few (the first of each does not count: what it needs is made then); the faster from then on. */
function timed(of: Partial<Record<Way, Upper>>): Drawer {
  const took: Record<Way, number[]> = { gpu: [], gl: [] }, least = (w: Way): number => Math.min(...took[w].slice(1));
  let last: { way: Way; ms: number } | null = null;
  async function larger(...[piece, ...rest]: Parameters<Upper['larger']>): Promise<ImageData> {
    const there = (Object.keys(of) as Way[]).sort((a, b) => took[a].length - took[b].length), way = there[0], t = performance.now();
    let made: ImageData;
    try { made = await of[way]!.larger(piece, ...rest); } catch (e) {
      if (there.length < 2) throw e;
      of[way]!.off(); delete of[way];
      return larger(piece, ...rest);
    }
    const ms = (performance.now() - t) * 40000 / (piece.width * piece.height);  // of a piece in the middle of a picture: those at its edge are smaller
    took[way].push(ms);
    last = { way, ms: last?.way === way ? last.ms + (ms - last.ms) / 4 : ms };
    if (there.length > 1 && there.every(w => took[w].length > TRIES)) {
      const [first, other] = there.sort((a, b) => least(a) - least(b));
      of[other]!.off(); delete of[other];
      try { localStorage.setItem(KEPT, JSON.stringify({ on: navigator.userAgent, way: first, ms: { [first]: Math.round(least(first)), [other]: Math.round(least(other)) } })); } catch { /* seen again the next time */ }
    }
    return made;
  }
  return { ...queued(larger, () => Object.values(of).forEach(u => u.off())), pace: () => last };
}

/** By WebGPU, in 16 bits where the graphics have them and it comes out right so. */
async function byGpu(net: Net, all: Float32Array): Promise<Upper | null> {
  let found = await adapter();
  for (const f of ['f16', 'f32'] as const) {
    if (!found || f === 'f16' && !found.features.has('shader-f16')) continue;
    const u = runner(await found.requestDevice({ requiredFeatures: f === 'f16' ? ['shader-f16'] : [] }), net, all, f);
    if (await sound(u).catch(() => false)) return u;
    console.warn(`finer: what it draws by WebGPU (${f}) is not the picture`);
    u.off();
    found = await adapter();  // one gives a device once
  }
  return null;
}
function runner(device: any, net: Net, all: Float32Array, f: 'f16' | 'f32'): Upper {  // eslint-disable-line
  const { STORAGE, UNIFORM, COPY_DST, COPY_SRC, MAP_READ } = GPUBufferUsage, { row } = net, place = rooms(row), wide = (f === 'f16' ? 2 : 4) * Math.max(...row.map(r => r.o));
  const filled = (from: Float32Array): GPUBuffer => { const data = f === 'f16' ? halves(from) : new Float32Array(from), b = device.createBuffer({ size: data.byteLength, usage: STORAGE, mappedAtCreation: true }); new Uint8Array(b.getMappedRange()).set(new Uint8Array(data.buffer)); b.unmap(); return b; };
  const made = new Map<string, GPUComputePipeline>();
  const pipe = (code: string): GPUComputePipeline => { if (!made.has(code)) made.set(code, device.createComputePipeline({ layout: 'auto', compute: { module: device.createShaderModule({ code }), entryPoint: 'main' } })); return made.get(code)!; };
  const layers = cut(row, all).map(({ w, plus, low }, n) => {
    const { i: I, o: O } = row[n], i4 = Math.ceil(I / 4), o4 = O / 4, k = new Float32Array(9 * i4 * o4 * 16), b = new Float32Array(2 * O);
    for (let o = 0; o < O; o++) for (let i = 0; i < I; i++) for (let d = 0; d < 9; d++) k[((d * i4 + (i >> 2)) * o4 + (o >> 2)) * 16 + (i & 3) * 4 + (o & 3)] = w[(o * I + i) * 9 + d];
    b.set(plus); b.set(low, O);
    return { k: filled(k), b: filled(b), pipe: pipe(layer(row[n], !n, f)) };
  });
  const end = pipe(last(net, f)), sizes = device.createBuffer({ size: 16, usage: UNIFORM | COPY_DST }), part = device.createBuffer({ size: 32, usage: UNIFORM | COPY_DST });
  let room = 0, big = 0, bufs: GPUBuffer[] = [], binds: GPUBindGroup[] = [], shape: GPUBindGroup, picture: GPUBuffer, back: GPUBuffer, out: GPUBuffer;
  /** The room it works in, for pieces of so many dots. */
  function fit(dots: number, px: number): void {
    if (dots <= room && px <= big) return;
    for (const b of bufs) b.destroy();
    room = Math.max(room, dots); big = Math.max(big, px);
    const buf = (size: number, usage: number): GPUBuffer => device.createBuffer({ size, usage });
    picture = buf(room * 4, STORAGE | COPY_DST); out = buf(big * 4, STORAGE | COPY_SRC); back = buf(big * 4, COPY_DST | MAP_READ);
    const held = Array.from({ length: place.n }, () => buf(room * wide, STORAGE));
    bufs = [picture, out, back, ...held];
    const group = (p: GPUComputePipeline, ...of: GPUBuffer[]): GPUBindGroup => device.createBindGroup({ layout: p.getBindGroupLayout(0), entries: of.map((buffer, binding) => ({ binding, resource: { buffer } })) });
    binds = layers.map((l, n) => group(l.pipe, sizes, n ? held[place.at[n - 1]] : picture, l.k, l.b, held[place.at[n]], ...(row[n].add === undefined ? [] : [held[place.at[row[n].add!]]])));
    shape = group(end, part, picture, held[place.at.at(-1)!], out);
  }
  async function larger(piece: ImageData, x: number, y: number, w: number, h: number, grow: number): Promise<ImageData> {
    const { width: W, height: H, data } = piece, n = w * h * grow * grow;
    fit(W * H, n);
    device.queue.writeBuffer(sizes, 0, new Uint32Array([W, H, 0, 0]));
    device.queue.writeBuffer(part, 0, new Uint32Array([W, H, x, y, w, h, grow, 0]));
    device.queue.writeBuffer(picture, 0, data);
    for (let k = 0; k < row.length; k += 6) {  // a few layers at a time: the screen is drawn between them
      const e = device.createCommandEncoder(), pass = e.beginComputePass();
      for (let i = k; i < Math.min(k + 6, row.length); i++) { pass.setPipeline(layers[i].pipe); pass.setBindGroup(0, binds[i]); pass.dispatchWorkgroups(Math.ceil(W / 8), Math.ceil(H / 8)); }
      pass.end();
      device.queue.submit([e.finish()]);
    }
    const e = device.createCommandEncoder(), pass = e.beginComputePass();
    pass.setPipeline(end); pass.setBindGroup(0, shape); pass.dispatchWorkgroups(Math.ceil(w * grow / 8), Math.ceil(h * grow / 8)); pass.end();
    e.copyBufferToBuffer(out, 0, back, 0, n * 4);
    device.queue.submit([e.finish()]);
    await back.mapAsync(GPUMapMode.READ, 0, n * 4);
    const made_ = new ImageData(new Uint8ClampedArray(back.getMappedRange(0, n * 4).slice(0)), w * grow, h * grow);
    back.unmap();
    return made_;
  }
  return queued(larger, () => device.destroy());
}
