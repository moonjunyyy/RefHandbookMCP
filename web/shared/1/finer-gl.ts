// The network of finer.ts worked out by WebGL 2, for the devices whose browser has no WebGPU: Firefox on Android (Mozilla's bug 2077114),
// Chrome there on some chips and before Android 12. It is the same row of convolutions on the same numbers, in the one way this older door
// to the graphics has: what a layer makes is drawn. 64 numbers a dot are 16 pictures of four, as the layers of one array; as many of
// them are drawn at once as the device can (four, everywhere that was seen), each dot of them from the nine about it in all sixteen
// before, and a layer's own numbers lie in a block of uniforms. What is kept between is in 16 bits.

import type { Upper } from './finer';

const CORNERS = `#version 300 es
void main() { gl_Position = vec4(gl_VertexID == 1 ? 3. : -1., gl_VertexID == 2 ? 3. : -1., 0., 1.); }`;
const HEAD = `#version 300 es
precision highp float; precision highp int; precision highp sampler2DArray;`;
/** A layer, or the part of it that is drawn at once: `I` fours in, `N` fours out. */
const layer = (I: number, N: number): string => {
  const each = (s: (o: number) => string): string => Array.from({ length: N }, (_, o) => s(o)).join(' ');
  return `${HEAD}
uniform sampler2DArray x;
uniform ivec2 size;
layout(std140) uniform Numbers { mat4 k[${9 * I * N}]; vec4 b[${2 * N}]; };   // b: what is added, then how much of what is below nought is let through
${each(o => `layout(location = ${o}) out vec4 y${o};`)}
void main() {
  ivec2 g = ivec2(gl_FragCoord.xy);
  ${each(o => `vec4 s${o} = b[${o}];`)}
  for (int d = 0; d < 9; d++) {
    ivec2 at = g + ivec2(d % 3, d / 3) - 1;
    if (at.x < 0 || at.y < 0 || at.x >= size.x || at.y >= size.y) continue;
    for (int i = 0; i < ${I}; i++) {
      vec4 v = texelFetch(x, ivec3(at, i), 0);
      int n = (d * ${I} + i) * ${N};
      ${each(o => `s${o} += k[n + ${o}] * v;`)}
    }
  }
  ${each(o => `y${o} = mix(s${o} * b[${N + o}], s${o}, greaterThan(s${o}, vec4(0.)));`)}
}`;
};
const LAST = `${HEAD}
uniform sampler2DArray x;   // the picture's piece
uniform sampler2DArray z;   // 48 numbers a dot: what is added to each of 16 dots, colour after colour
uniform ivec2 from;
uniform int grow;
out vec4 y;
void main() {
  ivec2 g = ivec2(gl_FragCoord.xy), at = from + g / grow;
  int n = 4 / grow;
  ivec2 sub = (g % grow) * n;
  vec3 c = vec3(0.);
  for (int j = 0; j < n * n; j++) { int s = (sub.y + j / n) * 4 + sub.x + j % n; for (int q = 0; q < 3; q++) c[q] += texelFetch(z, ivec3(at, q * 4 + s / 4), 0)[s % 4]; }
  y = vec4(clamp(c / float(n * n) + texelFetch(x, ivec3(at, 0), 0).rgb, 0., 1.), 1.);
}`;
const SLOW = 30, QUICK = 10;  // ms the graphics are at one stretch of it: the screen is drawn between, by the same graphics
const block = (I: number, N: number): number => 9 * I * N * 64 + 2 * N * 16;

/** The door, and how many pictures it draws at once. `any`: also where the processor stands for the graphics, which takes minutes. */
function open(any: boolean): { gl: WebGL2RenderingContext; most: number } | null {
  if (typeof OffscreenCanvas === 'undefined') return null;
  const gl = new OffscreenCanvas(1, 1).getContext('webgl2', { alpha: false, antialias: false, depth: false, powerPreference: 'high-performance', failIfMajorPerformanceCaveat: !any }) as WebGL2RenderingContext | null;
  if (!gl) return null;
  const at = (k: number): number => gl.getParameter(k) as number;
  const most = gl.getExtension('EXT_color_buffer_float') || gl.getExtension('EXT_color_buffer_half_float') ? [4, 2, 1].find(n => n <= at(gl.MAX_DRAW_BUFFERS) && n <= at(gl.MAX_COLOR_ATTACHMENTS) && block(16, n) <= at(gl.MAX_UNIFORM_BLOCK_SIZE)) : 0;
  if (most) return { gl, most };
  gl.getExtension('WEBGL_lose_context')?.loseContext();
  return null;
}
let told: boolean | null = null;
export function can(): boolean {
  if (told === null) { const o = open(false); told = !!o; o?.gl.getExtension('WEBGL_lose_context')?.loseContext(); }
  return told;
}

/** `all`: the numbers of the network, layer after layer as they are written down; `layers`: how many there are between its first and its last. */
export async function upper(layers: number, all: Float32Array, any = false): Promise<Upper | null> {
  const o = open(any);
  if (!o) return null;
  const { gl, most: N } = o, off = (): void => gl.getExtension('WEBGL_lose_context')?.loseContext();
  const program = (text: string): WebGLProgram => {
    const p = gl.createProgram()!;
    for (const [kind, s] of [[gl.VERTEX_SHADER, CORNERS], [gl.FRAGMENT_SHADER, text]] as const) { const at = gl.createShader(kind)!; gl.shaderSource(at, s); gl.compileShader(at); gl.attachShader(p, at); }
    gl.linkProgram(p);
    return p;
  };
  const first = program(layer(1, N)), next = program(layer(16, N)), last = program(LAST);
  for (const p of [first, next, last]) if (!gl.getProgramParameter(p, gl.LINK_STATUS)) { console.warn('finer:', gl.getProgramInfoLog(p), ...(gl.getAttachedShaders(p) ?? []).map(s => gl.getShaderInfoLog(s))); off(); return null; }
  const size = new Map([first, next].map(p => { gl.uniformBlockBinding(p, gl.getUniformBlockIndex(p, 'Numbers'), 0); return [p, gl.getUniformLocation(p, 'size')]; }));
  gl.useProgram(last);
  const from = gl.getUniformLocation(last, 'from'), grown = gl.getUniformLocation(last, 'grow');
  gl.uniform1i(gl.getUniformLocation(last, 'z'), 1);

  // the numbers of each layer, for each part of it that is drawn at once
  let at = 0;
  const take = (n: number): Float32Array => all.subarray(at, at += n);
  const row = Array.from({ length: layers + 2 }, (_, n) => {
    const I = n ? 64 : 3, O = n > layers ? 48 : 64, i4 = Math.ceil(I / 4), w = take(I * O * 9), plus = take(O), bends = n <= layers ? take(O) : null;
    return Array.from({ length: O / 4 / N }, (_x, part) => {
      const d = new Float32Array(block(i4, N) / 4).fill(1, 9 * i4 * N * 16), p0 = part * N * 4;
      for (let y = 0; y < 4 * N; y++) for (let i = 0; i < I; i++) for (let k = 0; k < 9; k++) d[((k * i4 + (i >> 2)) * N + (y >> 2)) * 16 + (i & 3) * 4 + (y & 3)] = w[((p0 + y) * I + i) * 9 + k];
      d.set(plus.subarray(p0, p0 + 4 * N), 9 * i4 * N * 16);
      if (bends) d.set(bends.subarray(p0, p0 + 4 * N), 9 * i4 * N * 16 + 4 * N);
      const b = gl.createBuffer();
      gl.bindBuffer(gl.UNIFORM_BUFFER, b); gl.bufferData(gl.UNIFORM_BUFFER, d, gl.STATIC_DRAW);
      return b;
    });
  });
  const draws = row.flatMap((parts, n) => parts.map((b, part) => ({ n, part, b })));

  let W0 = 0, H0 = 0, big = 0, picture: WebGLTexture | null = null, made: WebGLTexture | null = null;
  let rooms: { tex: WebGLTexture; into: WebGLFramebuffer[] }[] = [];
  const end = gl.createFramebuffer(), back = gl.createBuffer(), FOURS = Array.from({ length: N }, (_, i) => gl.COLOR_ATTACHMENT0 + i);
  function texture(kind: number, format: number, w: number, h: number, deep: number): WebGLTexture {
    const t = gl.createTexture()!;
    gl.bindTexture(kind, t);
    if (kind === gl.TEXTURE_2D) gl.texStorage2D(kind, 1, format, w, h); else gl.texStorage3D(kind, 1, format, w, h, deep);
    gl.texParameteri(kind, gl.TEXTURE_MIN_FILTER, gl.NEAREST); gl.texParameteri(kind, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    return t;
  }
  /** The room it works in, for pieces as large as this. */
  function fit(w: number, h: number, side: number): void {
    gl.activeTexture(gl.TEXTURE0);
    if (w > W0 || h > H0) {
      W0 = Math.max(W0, w); H0 = Math.max(H0, h);
      gl.deleteTexture(picture);
      for (const r of rooms) { gl.deleteTexture(r.tex); r.into.forEach(f => gl.deleteFramebuffer(f)); }
      picture = texture(gl.TEXTURE_2D_ARRAY, gl.RGBA8, W0, H0, 1);
      rooms = [0, 1].map(() => {
        const tex = texture(gl.TEXTURE_2D_ARRAY, gl.RGBA16F, W0, H0, 16);
        return { tex, into: Array.from({ length: 16 / N }, (_, part) => {
          const f = gl.createFramebuffer()!;
          gl.bindFramebuffer(gl.FRAMEBUFFER, f);
          FOURS.forEach((a, i) => gl.framebufferTextureLayer(gl.FRAMEBUFFER, a, tex, 0, part * N + i));
          gl.drawBuffers(FOURS);
          if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE) throw new Error('this device does not draw into 16 bits');
          return f;
        }) };
      });
    }
    if (side > big) {
      big = side;
      gl.deleteTexture(made);
      made = texture(gl.TEXTURE_2D, gl.RGBA8, big, big, 1);
      gl.bindFramebuffer(gl.FRAMEBUFFER, end);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, made, 0);
    }
  }
  /** When all that was asked of the graphics is done: the page goes on meanwhile. */
  const done = (): Promise<void> => new Promise((ok, no) => {
    const f = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0);
    gl.flush();
    const look = (): void => {
      if (gl.isContextLost() || !f) { no(new Error('the graphics were taken away')); return; }
      if (gl.clientWaitSync(f, 0, 0) === gl.TIMEOUT_EXPIRED) { window.setTimeout(look, 2); return; }
      gl.deleteSync(f); ok();
    };
    window.setTimeout(look, 0);
  });

  let busy: Promise<unknown> = Promise.resolve(), gone = false, stretch = N;
  async function larger(piece: ImageData, x: number, y: number, w: number, h: number, grow: 1 | 2 | 4): Promise<ImageData> {
    const { width: W, height: H, data } = piece, wide = w * grow, high = h * grow;
    fit(W, H, Math.max(wide, high));
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D_ARRAY, picture);
    gl.texSubImage3D(gl.TEXTURE_2D_ARRAY, 0, 0, 0, 0, W, H, 1, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(data.buffer, data.byteOffset, data.byteLength));
    for (const [p, where] of size) { gl.useProgram(p); gl.uniform2i(where, W, H); }
    gl.viewport(0, 0, W, H);
    for (let k = 0; k < draws.length;) {
      const t = performance.now(), to = Math.min(draws.length, k + stretch);
      for (; k < to; k++) {
        const { n, part, b } = draws[k];
        gl.useProgram(n ? next : first);
        gl.bindTexture(gl.TEXTURE_2D_ARRAY, n ? rooms[(n - 1) % 2].tex : picture);
        gl.bindFramebuffer(gl.FRAMEBUFFER, rooms[n % 2].into[part]);
        gl.invalidateFramebuffer(gl.FRAMEBUFFER, FOURS);  // all of it is drawn: what was there need not be fetched
        gl.bindBufferBase(gl.UNIFORM_BUFFER, 0, b);
        gl.drawArrays(gl.TRIANGLES, 0, 3);
      }
      await done();
      const ms = performance.now() - t;
      if (ms > SLOW) stretch = Math.max(1, stretch >> 1); else if (ms < QUICK) stretch = Math.min(stretch * 2, 8 * N);
    }
    gl.useProgram(last);
    gl.uniform2i(from, x, y); gl.uniform1i(grown, grow);
    gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D_ARRAY, rooms[(row.length - 1) % 2].tex);
    gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D_ARRAY, picture);
    gl.bindFramebuffer(gl.FRAMEBUFFER, end);
    gl.viewport(0, 0, wide, high);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
    gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D_ARRAY, null);  // or the next piece would draw into what it reads
    gl.bindBuffer(gl.PIXEL_PACK_BUFFER, back);
    gl.bufferData(gl.PIXEL_PACK_BUFFER, 4 * wide * high, gl.STREAM_READ);
    gl.readPixels(0, 0, wide, high, gl.RGBA, gl.UNSIGNED_BYTE, 0);
    gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null);
    await done();
    const px = new Uint8ClampedArray(4 * wide * high);
    gl.bindBuffer(gl.PIXEL_PACK_BUFFER, back);
    gl.getBufferSubData(gl.PIXEL_PACK_BUFFER, 0, px);
    gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null);
    return new ImageData(px, wide, high);
  }
  /** Whether it comes out right here: there are more kinds of graphics than were tried. What is made larger is, made smaller again, what it was. */
  async function sound(): Promise<boolean> {
    const n = 24, px = new ImageData(n, n);
    for (let i = 0; i < n * n; i++) { const v = (i % n) + Math.floor(i / n) < n ? 70 : 190; px.data.set([v, v, 255 - v, 255], 4 * i); }
    const r = await larger(px, 4, 4, 16, 16, 1);
    let far = 0;
    for (let y = 0; y < 16; y++) for (let x = 0; x < 16; x++) for (let c = 0; c < 3; c++) far += Math.abs(r.data[4 * (y * 16 + x) + c] - px.data[4 * ((y + 4) * n + x + 4) + c]);
    return far / 16 / 16 / 3 < 20;
  }
  try { if (!await sound()) throw new Error('what it draws is not the picture'); } catch (e) { console.warn('finer:', e); off(); return null; }
  return {
    larger: (...of) => { const then = busy.then(() => { if (gone) throw new Error('gone'); return larger(...of); }); busy = then.catch(() => undefined); return then; },
    off() { gone = true; void busy.then(off); },
  };
}
