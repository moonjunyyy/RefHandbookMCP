// Pictures made larger by a small network on the graphics of this device (WebGPU, or WebGL 2 where the browser has not that: finer-gl.ts): Real-ESRGAN's compact ones (Xintao Wang and others,
// BSD 3-Clause), a row of convolutions that was shown pictures that had been made smaller, blurred, noisy and pressed, and what
// they were before. One is for photos (33 layers of 64, 1.2 million numbers), mixed of two by how much noise is to go, and one for
// drawings and comics (17 layers, 0.6 million). What it draws where a small picture says nothing is a likely thing, not what was
// there: it is for looking, and the file stays as it is. The numbers are fetched from their makers when this is built (web/scripts/larger.mjs).

import { can as canGl, upper as byGl } from './finer-gl';

// what is used of WebGPU, said loosely: the library of types has it not yet
type GPUBuffer = any; type GPUBindGroup = any; type GPUComputePipeline = any;  // eslint-disable-line
declare const GPUBufferUsage: Record<string, number>, GPUMapMode: { READ: number };
const gpu = (): any => (navigator as any).gpu;  // eslint-disable-line

export type Kind = 'photo' | 'drawing';
export interface Upper {
  /** Of a picture's piece the part at (x, y), w by h, `grow` times as large. The rest of the piece is what it looks at besides. */
  larger(piece: ImageData, x: number, y: number, w: number, h: number, grow: 1 | 2 | 4): Promise<ImageData>;
  off(): void;
}
const AT = '/apps/site/shared/1/';
interface Said { photo: { layers: number; files: [string, string] }; drawing: { layers: number; files: [string] } }

let told: Promise<Said | null> | null = null;
const words = (): Promise<Said | null> => (told ??= fetch(`${AT}larger.json`).then(r => (r.ok && /json/.test(r.headers.get('content-type') ?? '') ? r.json() : null), () => null));
const adapter = async (): Promise<any> => gpu()?.requestAdapter({ powerPreference: 'high-performance' }).catch(() => null);  // eslint-disable-line
/** Whether this device can, and the site has the numbers. */
export const can = async (): Promise<boolean> => !!await words() && (!!await adapter() || canGl());

/** 16-bit numbers as the site keeps them, as 32-bit ones. */
function floats(b: ArrayBuffer): Float32Array {
  const from = new Uint16Array(b), out = new Float32Array(from.length);
  for (let i = 0; i < from.length; i++) { const v = from[i], e = (v >> 10) & 31, m = v & 1023; out[i] = (v & 32768 ? -1 : 1) * (e ? 2 ** (e - 15) * (1 + m / 1024) : m * 2 ** -24); }
  return out;
}
const got = new Map<string, Promise<Float32Array>>();
const numbers = (file: string): Promise<Float32Array> => { if (!got.has(file)) got.set(file, fetch(AT + file).then(r => { if (!r.ok) throw new Error(String(r.status)); return r.arrayBuffer(); }).then(floats)); return got.get(file)!; };

const LAYER = `
struct Size { w: u32, h: u32 }
override I: u32; override O: u32;   // numbers in and out of a dot, four at a time
@group(0) @binding(0) var<uniform> p: Size;
@group(0) @binding(1) var<storage, read> x: array<vec4f>;
@group(0) @binding(2) var<storage, read> k: array<mat4x4f>;
@group(0) @binding(3) var<storage, read> b: array<vec4f>;        // what is added, then how much of what is below nought is let through
@group(0) @binding(4) var<storage, read_write> y: array<vec4f>;
@compute @workgroup_size(8, 8) fn main(@builtin(global_invocation_id) g: vec3u) {
  if (g.x >= p.w || g.y >= p.h) { return; }
  var s: array<vec4f, 16>;
  for (var o = 0u; o < O; o++) { s[o] = b[o]; }
  for (var d = 0u; d < 9u; d++) {
    let at = vec2i(g.xy) + vec2i(i32(d % 3u), i32(d / 3u)) - 1;
    if (any(at < vec2i(0)) || at.x >= i32(p.w) || at.y >= i32(p.h)) { continue; }
    let there = (u32(at.y) * p.w + u32(at.x)) * I;
    for (var i = 0u; i < I; i++) {
      let v = x[there + i];
      let n = (d * I + i) * O;
      for (var o = 0u; o < O; o++) { s[o] += k[n + o] * v; }
    }
  }
  let to = (g.y * p.w + g.x) * O;
  for (var o = 0u; o < O; o++) { y[to + o] = select(s[o] * b[O + o], s[o], s[o] > vec4f(0.)); }
}`;
const LAST = `
struct Part { w: u32, h: u32, x: u32, y: u32, pw: u32, ph: u32, grow: u32, none: u32 }
@group(0) @binding(0) var<uniform> p: Part;
@group(0) @binding(1) var<storage, read> x: array<vec4f>;    // the picture's piece
@group(0) @binding(2) var<storage, read> z: array<vec4f>;    // 48 numbers a dot: what is added to each of 16 dots, colour after colour
@group(0) @binding(3) var<storage, read_write> out: array<u32>;
@compute @workgroup_size(8, 8) fn main(@builtin(global_invocation_id) g: vec3u) {
  if (g.x >= p.pw * p.grow || g.y >= p.ph * p.grow) { return; }
  let at = (vec2u(p.x, p.y) + g.xy / p.grow);
  let n = 4u / p.grow;
  let sub = (g.xy % p.grow) * n;
  let i = at.y * p.w + at.x;
  var c = vec3f(0.);
  for (var j = 0u; j < n * n; j++) { let s = (sub.y + j / n) * 4u + sub.x + j % n; c += vec3f(z[i * 12u + s / 4u][s % 4u], z[i * 12u + 4u + s / 4u][s % 4u], z[i * 12u + 8u + s / 4u][s % 4u]); }
  out[g.y * p.pw * p.grow + g.x] = pack4x8unorm(vec4f(clamp(c / f32(n * n) + x[i].rgb, vec3f(0.), vec3f(1.)), 1.));
}`;

/** The network, ready to draw. `clean`: of the one for photos, how much noise goes. `by`: by this alone (a try). Null: not on this device, or the site has it not. */
export async function upper(kind: Kind, clean: number, by?: 'gpu' | 'gl'): Promise<Upper | null> {
  const said = await words();
  if (!said) return null;
  const found = by !== 'gl' && await adapter(), layers = said[kind].layers, [w1, w2] = await Promise.all(said[kind].files.map(numbers));
  // the one that takes noise away and the one that keeps it are the same network, shown different things: what is between them is between their numbers
  const all = w2 ? w1.map((v, i) => (1 - clean) * v + clean * w2[i]) : w1;
  return found ? byGpu(await found.requestDevice(), layers, all) : by === 'gpu' ? null : byGl(layers, all, !!by);
}

function byGpu(device: any, layers: number, all: Float32Array): Upper {  // eslint-disable-line
  const { STORAGE, UNIFORM, COPY_DST, COPY_SRC, MAP_READ } = GPUBufferUsage;
  const filled = (data: Float32Array<ArrayBuffer>): GPUBuffer => { const b = device.createBuffer({ size: data.byteLength, usage: STORAGE, mappedAtCreation: true }); new Float32Array(b.getMappedRange()).set(data); b.unmap(); return b; };
  const pipe = (code: string, constants?: Record<string, number>): GPUComputePipeline => device.createComputePipeline({ layout: 'auto', compute: { module: device.createShaderModule({ code }), entryPoint: 'main', constants } });
  const one = { first: pipe(LAYER, { I: 1, O: 16 }), next: pipe(LAYER, { I: 16, O: 16 }), end: pipe(LAYER, { I: 16, O: 12 }) }, last = pipe(LAST);
  let at = 0;
  const take = (n: number): Float32Array => all.subarray(at, at += n);
  /** A layer's numbers as they are written down (out, in, down, across), as the program above takes them. */
  const layer = (I: number, O: number, bends: boolean): { k: GPUBuffer; b: GPUBuffer } => {
    const from = take(I * O * 9), i4 = Math.ceil(I / 4), o4 = O / 4, k = new Float32Array(9 * i4 * o4 * 16), b = new Float32Array(2 * O).fill(1);
    for (let o = 0; o < O; o++) for (let i = 0; i < I; i++) for (let d = 0; d < 9; d++) k[((d * i4 + (i >> 2)) * o4 + (o >> 2)) * 16 + (i & 3) * 4 + (o & 3)] = from[(o * I + i) * 9 + d];
    b.set(take(O));
    if (bends) b.set(take(O), O);
    return { k: filled(k), b: filled(b) };
  };
  const row = Array.from({ length: layers + 2 }, (_, n) => layer(n ? 64 : 3, n > layers ? 48 : 64, n <= layers));
  const sizes = device.createBuffer({ size: 16, usage: UNIFORM | COPY_DST }), part = device.createBuffer({ size: 32, usage: UNIFORM | COPY_DST });
  let room = 0, big = 0, bufs: GPUBuffer[] = [], binds: GPUBindGroup[] = [], shape: GPUBindGroup, picture: GPUBuffer, back: GPUBuffer, out: GPUBuffer;
  /** The room it works in, for pieces of so many dots. */
  function fit(dots: number, px: number): void {
    if (dots <= room && px <= big) return;
    for (const b of bufs) b.destroy();
    room = Math.max(room, dots); big = Math.max(big, px);
    const buf = (size: number, usage: number): GPUBuffer => device.createBuffer({ size, usage });
    picture = buf(room * 16, STORAGE | COPY_DST); out = buf(big * 4, STORAGE | COPY_SRC); back = buf(big * 4, COPY_DST | MAP_READ);
    const a = buf(room * 256, STORAGE), b = buf(room * 256, STORAGE);
    bufs = [picture, out, back, a, b];
    const group = (p: GPUComputePipeline, ...of: GPUBuffer[]): GPUBindGroup => device.createBindGroup({ layout: p.getBindGroupLayout(0), entries: of.map((buffer, binding) => ({ binding, resource: { buffer } })) });
    binds = row.map((l, n) => group(n ? n > layers ? one.end : one.next : one.first, sizes, n ? n % 2 ? a : b : picture, l.k, l.b, n % 2 ? b : a));
    shape = group(last, part, picture, row.length % 2 ? a : b, out);
  }
  let busy: Promise<unknown> = Promise.resolve(), gone = false;
  async function larger(piece: ImageData, x: number, y: number, w: number, h: number, grow: 1 | 2 | 4): Promise<ImageData> {
    const { width: W, height: H, data } = piece, px = new Float32Array(W * H * 4), n = w * h * grow * grow;
    for (let i = 0; i < W * H; i++) for (let c = 0; c < 3; c++) px[4 * i + c] = data[4 * i + c] / 255;
    fit(W * H, n);
    device.queue.writeBuffer(sizes, 0, new Uint32Array([W, H, 0, 0]));
    device.queue.writeBuffer(part, 0, new Uint32Array([W, H, x, y, w, h, grow, 0]));
    device.queue.writeBuffer(picture, 0, px);
    for (let k = 0; k < row.length; k += 6) {  // a few layers at a time: the screen is drawn between them
      const e = device.createCommandEncoder(), pass = e.beginComputePass();
      for (let i = k; i < Math.min(k + 6, row.length); i++) { pass.setPipeline(i ? i > layers ? one.end : one.next : one.first); pass.setBindGroup(0, binds[i]); pass.dispatchWorkgroups(Math.ceil(W / 8), Math.ceil(H / 8)); }
      pass.end();
      device.queue.submit([e.finish()]);
    }
    const e = device.createCommandEncoder(), pass = e.beginComputePass();
    pass.setPipeline(last); pass.setBindGroup(0, shape); pass.dispatchWorkgroups(Math.ceil(w * grow / 8), Math.ceil(h * grow / 8)); pass.end();
    e.copyBufferToBuffer(out, 0, back, 0, n * 4);
    device.queue.submit([e.finish()]);
    await back.mapAsync(GPUMapMode.READ, 0, n * 4);
    const made = new ImageData(new Uint8ClampedArray(back.getMappedRange(0, n * 4).slice(0)), w * grow, h * grow);
    back.unmap();
    return made;
  }
  return {
    larger: (...of) => { const next = busy.then(() => { if (gone) throw new Error('gone'); return larger(...of); }); busy = next.catch(() => undefined); return next; },
    off() { gone = true; void busy.then(() => device.destroy()); },
  };
}
