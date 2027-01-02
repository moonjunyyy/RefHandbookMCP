// Pictures as the person wants to see them, worked out by the graphics of their own device (WebGL 2) as they look: how one is made
// larger or smaller, its light and colours, its brightness as a colour map, a scanned page's paper — and, where the device can
// (finer.ts), a small network that draws what a small picture lacks. The files stay as they are, nothing goes to the site,
// and while nothing is asked for there is nothing here: the browser shows the picture itself.
//
// `glass` is a pane over what shows the pictures: it draws each where it stands on the screen, at the screen's own dots, again
// whenever it moved, and the picture under it is let through where there is nothing to draw yet.

import type { Drawer, Net, Way } from './finer';

export interface Fine {
  way: string;                               // how it is made larger: one of WAYS, or a network (finer.ts) by its id; '': as the browser does, or cubic when something else is asked for
  much: number;                              // of a network: how much of what it draws is seen, over the picture made larger plainly, 0 to 1
  clean: number;                             // of one that is two: how much noise it takes away, 0 to 1
  always: boolean;                           // of a network: also where the picture is seen smaller than it is
  light: number; deep: number; contrast: number; colour: number; warm: number; sharp: number;  // -1 to 1, 0: as it is (sharp from 0)
  level: boolean;                            // from its darkest to its lightest, all there is
  map: string; of: 'l' | 'r' | 'g' | 'b';    // a colour map ('': none), and what of the picture it shows
  paper: number;                             // of a scan: its paper white, 0 to 1
  night: '' | 'warm' | 'dark';
}
export const WAYS = ['', 'near', 'linear', 'cubic', 'lanczos'];
/** What a network is asked for with that says nothing of itself. */
const HOW = ['much', 'clean', 'always', 'of'];
export const PLAIN: Fine = { way: '', much: 1, clean: .5, always: false, light: 0, deep: 0, contrast: 0, colour: 0, warm: 0, sharp: 0, level: false, map: '', of: 'l', paper: 0, night: '' };
export const isPlain = (f: Fine): boolean => (Object.keys(PLAIN) as (keyof Fine)[]).every(k => HOW.includes(k) || f[k] === PLAIN[k]);
/** How this device goes about it, whatever is seen: which way the networks go (''  — the faster one), and whether what comes next is drawn before it is looked at. */
export interface Device { by: '' | Way; ahead: boolean }
export function device(): Device {
  try { return { by: '', ahead: true, ...JSON.parse(localStorage.getItem('fine:device') ?? '{}') }; } catch { return { by: '', ahead: true }; }
}

/** What was chosen last on this device, for the pictures or for the books: it is the device that works it out. */
export function kept(what: string): Fine {
  try { return { ...PLAIN, ...JSON.parse(localStorage.getItem(`fine:${what}`) ?? '{}') }; } catch { return { ...PLAIN }; }
}
export function keep(what: string, f: Fine): void {
  try { if (isPlain(f)) localStorage.removeItem(`fine:${what}`); else localStorage.setItem(`fine:${what}`, JSON.stringify(f)); } catch { /* it holds for this window */ }
}
export function keepDevice(d: Device): void { try { localStorage.setItem('fine:device', JSON.stringify(d)); } catch { /* the same */ } }

/** The colour maps, 33 colours each, what is between them in a straight line: matplotlib's (viridis, magma, inferno: CC0; turbo: Google,
 * Apache 2.0; cividis: Nuñez, Anderton and Renslow), 2 of 255 off at the most, and cividis 5. */
export const MAPS: Record<string, string> = {
  gray: '000000ffffff',
  negative: 'ffffff000000',
  viridis: '440154470d6048186a482374472d7b4536814240863f49893b528b375a8d33638d2f6a8e2c728e297a8e26818e23898e21908c1f988b1f9f8821a68528ae8031b57b3ebc744cc26c5dc9636ece5882d34c96d83fabdc32c0df24d5e21aeae51afde725',
  magma: '0000040303110a0822130d331d114628115a36106a430f7650127c5d177f691c817621818226818f2a819c2e7fa9327db63779c33b75cf4170db486ae65163ee5c5ef5695cf9785dfb8761fd9668fea571feb47bfec387fed194fde0a2fceeb0fcfdbf',
  inferno: '0000040403120b0724150b37210c4a2e0a5a3c09654a0c6b57106d63146e70196e7d1e6d89226a962766a32b61af315cbb3755c63e4dd14644db4f3be35932eb6528f1711ef67f14f98d0afb9c06fcab0ffbba1ff9ca32f5d949f2e865f3f586fcffa4',
  cividis: '00224e00285b002e6a0433711a386f273e6e32436d3b496c434e6c4b546c52596d5a5f6e61656f686a716f70737576767c7b788481798b8778938d789b9376a39a75aba072b3a670bbad6cc3b469ccba64d4c15fddc958e6d051efd748f8df3cfee838',
  turbo: '30123b392a734040a14456c7466be3467ff64293ff37a7fa29bbec1dcdd818dcc31ee8b031f2994cf97e6bfd648aff4da3fd3cb8f735cced34dee037edd03af8c03afdae35fe982cfb8022f56817ec520fe04009d23105c02302ac1701950d017a0403',
  ice: '03051a1f2e6b2f6db51fa8c97fdcd0f4fdf6',
};
export const colours = (id: string): string[] => MAPS[id].match(/.{6}/g)!.map(x => `#${x}`);

const FRAGMENT = `#version 300 es
precision highp float; precision highp sampler2D;
uniform sampler2D tex, base, maps;
uniform vec4 at, all;       // a dot of the screen (x right, y down) as a place in tex, in its texels: (dot - at.xy) * at.zw; and in the whole picture, 0 to 1
uniform float high;         // dots of what is drawn on, up
uniform int way, map, of, night;
uniform vec2 level;         // the picture's darkest and lightest
uniform float light, deep, contrast, colour, warm, sharp, paper, ground;
out vec4 color;
const float PI = 3.14159265;
vec3 seen(vec3 c) { c = max(c, 0.); return mix(12.92 * c, 1.055 * pow(c, vec3(1. / 2.4)) - .055, step(.0031308, c)); }
vec3 lit(vec3 c) { c = max(c, 0.); return mix(c / 12.92, pow((c + .055) / 1.055, vec3(2.4)), step(.04045, c)); }
float bright(vec3 c) { return dot(c, vec3(.2126, .7152, .0722)); }
float share(float x) {
  x = abs(x);
  if (way == 1) return max(0., 1. - x);
  if (way == 2) return x < 1. ? (1.5 * x - 2.5) * x * x + 1. : x < 2. ? ((-.5 * x + 2.5) * x - 4.) * x + 2. : 0.;
  if (x < 1e-4) return 1.;
  return x >= 3. ? 0. : 3. * sin(PI * x) * sin(PI * x / 3.) / (PI * PI * x * x);
}
/* What is at a place of tex, as the eye sees it: made larger, in the colours as they are written down, where the edges stay clean;
   made smaller, of the light itself, from the level of it that is no more than twice as fine. */
vec4 read(vec2 p, float per) {
  int l = per > 1. ? min(int(floor(log2(per))), textureQueryLevels_()) : 0;
  ivec2 size = textureSize(tex, l), far = size - 1;
  vec2 q = p * vec2(size) / vec2(textureSize(tex, 0));
  float s = per / exp2(float(l));
  if (way == 0 && s <= 1.) { vec4 t = texelFetch(tex, clamp(ivec2(floor(q)), ivec2(0), far), l); return vec4(seen(t.rgb), t.a); }
  bool up = s <= 1.;
  s = max(s, 1.);
  float r = (way == 3 ? 3. : way == 2 ? 2. : 1.) * s;
  vec2 c = q - .5;
  ivec2 a = ivec2(ceil(c - r)), b = ivec2(floor(c + r));
  vec4 sum = vec4(0.); float whole = 0.;
  for (int y = a.y; y <= b.y; y++) {
    float wy = share((float(y) - c.y) / s);
    for (int x = a.x; x <= b.x; x++) {
      float w = wy * share((float(x) - c.x) / s);
      vec4 t = texelFetch(tex, clamp(ivec2(x, y), ivec2(0), far), l);
      if (up) t.rgb = seen(t.rgb);
      sum += w * t; whole += w;
    }
  }
  sum /= whole;
  return up ? clamp(sum, 0., 1.) : vec4(seen(sum.rgb), clamp(sum.a, 0., 1.));
}
void main() {
  vec2 dot_ = vec2(gl_FragCoord.x, high - gl_FragCoord.y), p = (dot_ - at.xy) * at.zw, uv = (dot_ - all.xy) * all.zw;
  vec4 t = read(p, at.z);
  vec3 v = t.rgb;
  if (sharp > 0.) {
    float l = max(0., log2(max(at.z, 1.))) + 1.3;
    float d = bright(v) - bright(seen(textureLod(tex, p / vec2(textureSize(tex, 0)), l).rgb));
    v += sharp * 1.6 * d;
  }
  if (paper > 0.) {  /* what is behind the letters there: the page, large and blurred. It is brought to white, with the shade a fold or a lamp left on it */
    vec3 g = seen(textureLod(base, uv, ground).rgb);
    vec3 w = clamp((v / max(g, .25) - .08) / .84, 0., 1.);
    v = mix(v, w, paper * smoothstep(.42, .68, bright(g)));
  }
  v = (v - level.x) / max(level.y - level.x, .02);
  if (light != 0.) v = seen(lit(v) * exp2(2. * light));
  if (deep != 0.) v = pow(clamp(v, 0., 1.), vec3(exp2(-deep)));
  if (contrast > 0.) { v = clamp(v, 0., 1.); v = mix(v, v * v * (3. - 2. * v), contrast); } else v = mix(v, vec3(.5), -.7 * contrast);
  v = mix(vec3(bright(v)), v, 1. + colour);
  v *= vec3(1. + .16 * warm, 1. + .02 * warm, 1. - .2 * warm);
  v = clamp(v, 0., 1.);
  if (map >= 0) { float x = of == 0 ? bright(v) : of == 1 ? v.r : of == 2 ? v.g : v.b; v = textureLod(maps, vec2((x * 255. + .5) / 256., (float(map) + .5) / float(textureSize(maps, 0).y)), 0.).rgb; }
  if (night == 1) v *= vec3(.82, .7, .53);
  if (night == 2) { v += 1. - max(v.r, max(v.g, v.b)) - min(v.r, min(v.g, v.b)); v = .07 + .8 * v; }  /* light and dark change places, a colour stays what it is */
  color = vec4(clamp(v, 0., 1.) * t.a, t.a);
}`.replace('textureQueryLevels_()', '(int(log2(float(max(textureSize(tex, 0).x, textureSize(tex, 0).y)))))');
const CORNERS = `#version 300 es
void main() { gl_Position = vec4(vec2(gl_VertexID == 1 ? 3. : -1., gl_VertexID == 2 ? 3. : -1.), 0., 1.); }`;
const NAMES = ['tex', 'base', 'maps', 'at', 'all', 'high', 'way', 'map', 'of', 'night', 'level', 'light', 'deep', 'contrast', 'colour', 'warm', 'sharp', 'paper', 'ground'] as const;

const LARGEST = 4096, ROOM = 420e6;    // px of a picture's side that is held whole; bytes held at once
const TILE = 176, EDGE = 12, SEAM = 2;  // px of the picture a network is given at once, those around it that it looks at besides, those drawn over each border

/** One picture on the glass: the element that shows it, and what it is seen through, when that is less than all of it. */
export interface Shown { img: HTMLImageElement; in?: Element | null }
/** One that is likely to be looked at next, and how wide it will be then (px of the page). */
export interface Coming { img: HTMLImageElement; width: number }
/** `left`: pieces the network is still to draw of what is seen; `wrong`: why it does not; `pace`: which way it goes, and the milliseconds of a piece. */
export interface Said { left: number; wrong: string; pace: { way: Way; ms: number } | null }
export interface Glass {
  wear(f: Fine, d: Device): void;
  /** They moved, or are others: drawn again, and on for `ms` while something glides. */
  again(ms?: number): void;
  /** The picture without all this, while it is held. */
  bare(on: boolean): void;
  /** The whole picture as it is now, in a file: `grow` times as large. */
  file(img: HTMLImageElement, grow: number): Promise<Blob>;
  off(): void;
}
interface Held { tex: WebGLTexture; w: number; h: number; level: [number, number]; bytes: number; used: number }

export const can = (): boolean => typeof OffscreenCanvas !== 'undefined' && !!new OffscreenCanvas(1, 1).getContext('webgl2');

/** A pane over `over`, whose pictures `shown` names each time. Null: this browser has not what it takes. */
export function glass(over: HTMLElement, shown: () => Shown[], said: (s: Said) => void = () => undefined, coming_: () => Coming[] = () => []): Glass | null {
  const work = new OffscreenCanvas(1, 1), made = work.getContext('webgl2', { alpha: true, antialias: false, premultipliedAlpha: true });
  if (!made) return null;
  const gl = made, pane = document.createElement('canvas'), out = pane.getContext('bitmaprenderer')!;
  pane.className = 'fine-pane';
  over.append(pane);
  const program = gl.createProgram()!;
  for (const [kind, text] of [[gl.VERTEX_SHADER, CORNERS], [gl.FRAGMENT_SHADER, FRAGMENT]] as const) { const s = gl.createShader(kind)!; gl.shaderSource(s, text); gl.compileShader(s); gl.attachShader(program, s); }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) { console.warn('fine:', gl.getProgramInfoLog(program), ...gl.getAttachedShaders(program)!.map(s => gl.getShaderInfoLog(s))); pane.remove(); return null; }
  gl.useProgram(program);
  const loc = Object.fromEntries(NAMES.map(n => [n, gl.getUniformLocation(program, n)])) as Record<typeof NAMES[number], WebGLUniformLocation | null>;
  gl.uniform1i(loc.tex, 0); gl.uniform1i(loc.base, 1); gl.uniform1i(loc.maps, 2);
  gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
  gl.activeTexture(gl.TEXTURE2);
  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
  const ids = Object.keys(MAPS), rows = new Uint8Array(256 * ids.length * 4);
  ids.forEach((id, y) => { const c = colours(id).map(x => [1, 3, 5].map(i => parseInt(x.slice(i, i + 2), 16))); for (let x = 0; x < 256; x++) { const p = x / 255 * (c.length - 1), a = Math.min(c.length - 2, Math.floor(p)); for (let k = 0; k < 4; k++) rows[4 * (256 * y + x) + k] = k === 3 ? 255 : Math.round(c[a][k] + (p - a) * (c[a + 1][k] - c[a][k])); } });
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, 256, ids.length, 0, gl.RGBA, gl.UNSIGNED_BYTE, rows);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);

  const most = Math.min(LARGEST, gl.getParameter(gl.MAX_TEXTURE_SIZE) as number), held = new Map<string, Held>(), coming = new Set<string>(), hidden = new Set<HTMLImageElement>();
  let fine: Fine = PLAIN, raf = 0, until = 0, clock = 0, plain = false, gone = false;
  let how: Device = device(), net: Net | null = null;  // the network that is asked for, once it is known what it is
  let up: { kind: string; it: Promise<Drawer | null>; now: Drawer | null } | null = null, wrong = '', going = false, line: { key: string; img: HTMLImageElement; x: number; y: number; grow: number; far: number }[] = [];

  function put(key: string, from: ImageBitmap | ImageData, level: [number, number] = [0, 1]): Held {
    const tex = gl.createTexture()!, { width: w, height: h } = from;
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.SRGB8_ALPHA8, gl.RGBA, gl.UNSIGNED_BYTE, from);
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    const it = { tex, w, h, level, bytes: w * h * 16 / 3, used: ++clock };
    held.set(key, it);
    let sum = [...held.values()].reduce((a, x) => a + x.bytes, 0);
    for (const [k, x] of [...held].sort((a, b) => a[1].used - b[1].used)) { if (sum <= ROOM || x === it) break; gl.deleteTexture(x.tex); held.delete(k); sum -= x.bytes; }
    return it;
  }
  /** Something that is made of a picture, when it is there; else it is being made, and drawn when it is. */
  function ask(key: string, make: () => Promise<[ImageBitmap | ImageData, [number, number]?]>): Held | null {
    const had = held.get(key);
    if (had) { had.used = ++clock; return had; }
    if (!coming.has(key)) {
      coming.add(key);
      make().then(([x, level]) => { if (!gone) { put(key, x, level); again(); } if ('close' in x) x.close(); }, e => { if (!gone) console.warn('fine:', e); }).finally(() => { window.setTimeout(() => coming.delete(key), 1000); });
    }
    return null;
  }
  const base = (img: HTMLImageElement): Held | null => ask(img.src, async () => {
    const { naturalWidth: w, naturalHeight: h } = img, k = Math.min(1, most / Math.max(w, h));
    const all = await createImageBitmap(img, k < 1 ? { resizeWidth: Math.max(1, Math.round(w * k)), resizeHeight: Math.max(1, Math.round(h * k)), resizeQuality: 'high' } : {});
    return [all, ends(all)];
  });
  /** Its darkest and its lightest, a two-hundredth of it left out at either end. */
  function ends(all: ImageBitmap): [number, number] {
    const n = 96, at = new OffscreenCanvas(n, n).getContext('2d', { willReadFrequently: true })!, much = new Uint32Array(256);
    at.drawImage(all, 0, 0, n, n);
    const px = at.getImageData(0, 0, n, n).data;
    for (let i = 0; i < px.length; i += 4) much[Math.round(.2126 * px[i] + .7152 * px[i + 1] + .0722 * px[i + 2])]++;
    let lo = 0, hi = 255;
    for (let sum = 0; lo < 255 && (sum += much[lo]) < n * n / 200; lo++);
    for (let sum = 0; hi > 0 && (sum += much[hi]) < n * n / 200; hi--);
    return hi - lo > 12 ? [lo / 255, hi / 255] : [0, 1];
  }

  // ── the drawing ──
  /** Draws `t`, which holds the picture from (x, y) on at `per` texels a px of it, where a px of the picture is `k` dots and its corner at (left, top); within a box of the canvas. */
  function draw(t: Held, whole: Held, x: number, y: number, per: number, left: number, top: number, k: number, w: number, h: number, box: [number, number, number, number]): void {
    const [x0, y0, x1, y1] = [Math.max(0, Math.round(box[0])), Math.max(0, Math.round(box[1])), Math.min(work.width, Math.round(box[2])), Math.min(work.height, Math.round(box[3]))];
    if (x1 <= x0 || y1 <= y0) return;
    gl.scissor(x0, work.height - y1, x1 - x0, y1 - y0);
    gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, t.tex);
    gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, whole.tex);
    gl.uniform4f(loc.at, left + x * k, top + y * k, per / k, per / k);
    gl.uniform4f(loc.all, left, top, 1 / (w * k), 1 / (h * k));
    gl.uniform1f(loc.ground, Math.max(0, Math.log2(Math.max(whole.w, whole.h) / 28)));
    gl.uniform2f(loc.level, ...(fine.level ? whole.level : [0, 1] as [number, number]));
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }
  function ready(): void {
    const f = fine;
    gl.viewport(0, 0, work.width, work.height);
    gl.disable(gl.SCISSOR_TEST); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); gl.enable(gl.SCISSOR_TEST);
    gl.uniform1f(loc.high, work.height);
    gl.uniform1i(loc.way, ({ near: 0, linear: 1, lanczos: 3 } as Record<string, number>)[f.way] ?? 2);
    gl.blendFunc(gl.CONSTANT_ALPHA, gl.ONE_MINUS_CONSTANT_ALPHA); gl.blendColor(0, 0, 0, f.much);
    gl.uniform1i(loc.map, f.map ? ids.indexOf(f.map) : -1);
    gl.uniform1i(loc.of, 'lrgb'.indexOf(f.of));
    gl.uniform1i(loc.night, ['', 'warm', 'dark'].indexOf(f.night));
    for (const n of ['light', 'deep', 'contrast', 'colour', 'warm', 'sharp', 'paper'] as const) gl.uniform1f(loc[n], f[n]);
  }
  /** What a network drew, over the picture made larger plainly: as much of it as is asked for. */
  function over_(...of: Parameters<typeof draw>): void { if (net && fine.much < 1) gl.enable(gl.BLEND); draw(...of); gl.disable(gl.BLEND); }
  const which = (): string => (net ? `${net.id}${net.files.length > 1 ? fine.clean.toFixed(2) : ''}` : '');
  const tileKey = (img: HTMLImageElement, grow: number, x: number, y: number): string => `${which()}×${grow} ${x},${y} ${img.src}`;
  /** How many times as large the network draws what is seen at `k` dots a px: no more than it can, and than is seen. 0: not at all. */
  const growth = (k: number): number => (!net || !fine.much || k < .9 && !fine.always ? 0 : Math.min(net.scale, k > 2 ? 4 : k > 1 ? 2 : 1));

  function frame(now: number): void {
    raf = 0;
    if (gone) return;
    if (gl.isContextLost()) { off(); return; }
    const o = over.getBoundingClientRect(), dots = devicePixelRatio || 1, W = Math.max(1, Math.round(o.width * dots)), H = Math.max(1, Math.round(o.height * dots));
    if (work.width !== W || work.height !== H) { work.width = W; work.height = H; }
    ready();
    const now_ = new Set<HTMLImageElement>(), want: typeof line = [];
    for (const { img, in: hole } of plain ? [] : shown()) {
      if (!img.complete || !img.naturalWidth) continue;
      const whole = base(img), { naturalWidth: w, naturalHeight: h } = img;
      if (!whole) continue;
      const r = img.getBoundingClientRect(), fit = Math.min(r.width / w, r.height / h), k = fit * dots;
      const left = (r.left + (r.width - w * fit) / 2 - o.left) * dots, top = (r.top + (r.height - h * fit) / 2 - o.top) * dots;
      const c = hole?.getBoundingClientRect(), box: [number, number, number, number] = [left, top, left + w * k, top + h * k];
      if (c) { box[0] = Math.max(box[0], (c.left - o.left) * dots); box[1] = Math.max(box[1], (c.top - o.top) * dots); box[2] = Math.min(box[2], (c.right - o.left) * dots); box[3] = Math.min(box[3], (c.bottom - o.top) * dots); }
      now_.add(img);
      draw(whole, whole, 0, 0, whole.w / w, left, top, k, w, h, box);
      const grows = growth(k), coarse = whole.w < w && k > whole.w / w * 1.05;  // it is seen closer than it is held
      if (!grows && !coarse) continue;
      const side = grows ? TILE : 1024, grow = grows || 1, x0 = Math.max(0, box[0]), y0 = Math.max(0, box[1]), x1 = Math.min(W, box[2]), y1 = Math.min(H, box[3]);
      if (x1 <= x0 || y1 <= y0) continue;
      const col = (v: number, d: number): number => Math.max(0, Math.floor((v - d) / k / side));
      for (let ty = col(y0, top); ty * side < Math.min(h, (y1 - top) / k); ty++) for (let tx = col(x0, left); tx * side < Math.min(w, (x1 - left) / k); tx++) {
        const x = tx * side, y = ty * side, a = Math.max(0, x - SEAM), b = Math.max(0, y - SEAM), key = tileKey(img, grow, x, y);
        const t = grows ? held.get(key) ?? null : ask(key, async () => [await createImageBitmap(img, a, b, Math.min(w, x + side + SEAM) - a, Math.min(h, y + side + SEAM) - b)]);
        if (t) { t.used = ++clock; (grows ? over_ : draw)(t, whole, a, b, grow, left, top, k, w, h, [Math.max(box[0], left + x * k), Math.max(box[1], top + y * k), Math.min(box[2], left + (x + side) * k), Math.min(box[3], top + (y + side) * k)]); }
        else if (grows) want.push({ key, img, x, y, grow, far: Math.hypot(left + (x + side / 2) * k - W / 2, top + (y + side / 2) * k - H / 2) });
      }
    }
    for (const img of hidden) if (!now_.has(img)) { img.style.opacity = ''; hidden.delete(img); }
    for (const img of now_) if (!hidden.has(img)) { img.style.opacity = '0'; hidden.add(img); }
    if (pane.width !== W || pane.height !== H) { pane.width = W; pane.height = H; }
    out.transferFromImageBitmap(work.transferToImageBitmap());
    line = want.sort((a, b) => a.far - b.far);
    if (net) { tell(); if (!line.length && !wrong && how.ahead && !plain) line = ahead(dots); void on(); }
    if (now < until) again();
  }
  function tell(): void { said({ left: wrong ? 0 : line.length, wrong, pace: up?.now?.pace() ?? null }); }
  /** The pieces of what is likely to be looked at next: as many as leave room for what is seen now. */
  function ahead(dots: number): typeof line {
    const out: typeof line = [];
    let much = 0;
    for (const { img, width } of coming_()) {
      if (!img.complete || !img.naturalWidth || !width) continue;
      base(img);
      const { naturalWidth: w, naturalHeight: h } = img, grow = growth(width * dots / w);
      if (!grow || (much += w * h * grow * grow * 16 / 3) > ROOM / 3) break;
      for (let y = 0; y < h; y += TILE) for (let x = 0; x < w; x += TILE) { const key = tileKey(img, grow, x, y); if (!held.has(key)) out.push({ key, img, x, y, grow, far: 0 }); }
    }
    return out;
  }
  function again(ms = 0): void { if (ms) until = Math.max(until, performance.now() + ms); if (!gone) raf ||= requestAnimationFrame(frame); }

  // ── the network, a piece at a time: the middle of what is looked at first ──
  async function drawer(): Promise<Drawer | null> {
    const key = `${which()} ${how.by}`;
    if (up?.kind !== key) {
      void up?.it.then(x => x?.off());
      const it = up = { kind: key, now: null as Drawer | null, it: import('./finer').then(m => m.upper(net!.id, fine.clean, how.by)) };
      void it.it.then(x => { it.now = x; }, () => undefined);
    }
    return up.it;
  }
  /** A piece of a picture, larger: its borders with it, for what the network sees around a dot, and SEAM of them kept. */
  async function piece(u: Drawer, img: HTMLImageElement, x: number, y: number, grow: number): Promise<ImageData> {
    const { naturalWidth: w, naturalHeight: h } = img, a = Math.max(0, x - SEAM - EDGE), b = Math.max(0, y - SEAM - EDGE), c = Math.min(w, x + TILE + SEAM + EDGE), d = Math.min(h, y + TILE + SEAM + EDGE);
    const cut = await createImageBitmap(img, a, b, c - a, d - b), at = new OffscreenCanvas(c - a, d - b).getContext('2d', { willReadFrequently: true })!;
    at.drawImage(cut, 0, 0); cut.close();
    const l = Math.max(0, x - SEAM), t = Math.max(0, y - SEAM);
    return u.larger(at.getImageData(0, 0, c - a, d - b), l - a, t - b, Math.min(w, x + TILE + SEAM) - l, Math.min(h, y + TILE + SEAM) - t, grow);
  }
  async function on(): Promise<void> {
    if (going || !line.length || wrong) return;
    going = true;
    try {
      const u = await drawer();
      if (!u) { wrong = 'none'; return; }
      while (line.length && !gone && net && u === up?.now) {
        const { key, img, x, y, grow } = line.shift()!;
        if (held.has(key) || !img.naturalWidth) continue;
        const px = await piece(u, img, x, y, grow);
        if (gone) return;
        put(key, px);
        again();
        await new Promise(done => requestAnimationFrame(done));  // it is seen, and what is wanted now is known
      }
    } catch (e) { console.warn('fine:', e); wrong = String(e); } finally { going = false; if (wrong) tell(); else if (net && line.length && !gone) void on(); }
  }

  async function file(img: HTMLImageElement, grow: number): Promise<Blob> {
    const { naturalWidth: w, naturalHeight: h } = img, k = Math.min(grow, 16384 / Math.max(w, h)), W = Math.round(w * k), H = Math.round(h * k), all = new OffscreenCanvas(W, H), at = all.getContext('2d')!;
    let whole = held.get(img.src);
    for (; !whole && !gone; whole = held.get(img.src)) { base(img); await new Promise(done => window.setTimeout(done, 50)); }
    if (!whole) throw new Error('gone');
    const u = net ? await drawer() : null, side = u ? TILE : 1024, g = u ? growth(Math.max(1, k)) : 1;
    for (let y = 0; y < h; y += side) for (let x = 0; x < w; x += side) {
      const a = Math.max(0, x - SEAM), b = Math.max(0, y - SEAM), key = tileKey(img, g, x, y), X = Math.round(x * k), Y = Math.round(y * k), X1 = Math.min(W, Math.round((x + side) * k)), Y1 = Math.min(H, Math.round((y + side) * k));
      let t = held.get(key);
      if (!t && u) t = put(key, await piece(u, img, x, y, g));
      if (!t && whole.w < w) { const cut = await createImageBitmap(img, a, b, Math.min(w, x + side + SEAM) - a, Math.min(h, y + side + SEAM) - b); t = put(key, cut); cut.close(); }
      work.width = X1 - X; work.height = Y1 - Y;  // all of this in one go: the pane is drawn again when it is done
      ready();
      if (!t || fine.much < 1) draw(whole, whole, 0, 0, whole.w / w, -X, -Y, k, w, h, [0, 0, X1 - X, Y1 - Y]);
      if (t) (u ? over_ : draw)(t, whole, a, b, g, -X, -Y, k, w, h, [0, 0, X1 - X, Y1 - Y]);
      at.drawImage(work, X, Y);
    }
    again();
    return all.convertToBlob({ type: 'image/png' });
  }
  function off(): void {
    if (gone) return;
    gone = true;
    cancelAnimationFrame(raf);
    for (const img of hidden) img.style.opacity = '';
    hidden.clear();
    void up?.it.then(x => x?.off());
    pane.remove();
    gl.getExtension('WEBGL_lose_context')?.loseContext();
  }
  function wear(f: Fine, d: Device): void {
    if (f.way !== fine.way || f.clean !== fine.clean || d.by !== how.by) wrong = '';
    fine = f; how = d; line = [];
    if (WAYS.includes(f.way)) net = null;
    else if (net?.id !== f.way) {
      net = null;
      void import('./finer').then(m => m.nets()).then(all => { if (fine.way !== f.way) return; net = all.find(n => n.id === f.way) ?? null; if (!net) { wrong = 'none'; tell(); } again(); });
    }
    again();
  }
  return { wear, again, bare(on_) { plain = on_; again(); }, file, off };
}
