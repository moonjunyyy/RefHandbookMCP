// The network of finer.ts worked out by WebGL 2, for the devices whose browser has no WebGPU: Firefox on Android (Mozilla's bug 2077114),
// Chrome there on some chips and before Android 12. It is the same row of convolutions on the same numbers, in the one way this older door
// to the graphics has: what a layer makes is drawn. 64 numbers a dot are 16 pictures of four, as the layers of one array; as many of
// them are drawn at once as the device can (four, everywhere that was seen), each dot of them from the nine about it in all sixteen
// before, and a layer's own numbers lie in a block of uniforms. What is kept between is in 16 bits.

import { LIGHT, cut, queued, rooms as placed, sound } from './finer-net';
import type { Net, Upper } from './finer-net';

const CORNERS = `#version 300 es
void main() { gl_Position = vec4(gl_VertexID == 1 ? 3. : -1., gl_VertexID == 2 ? 3. : -1., 0., 1.); }`;
const HEAD = `#version 300 es
precision highp float; precision highp int; precision highp sampler2DArray;`;
/** A layer, or the part of it that is drawn at once: `I` fours in, `N` fours out; `silu`: bent by its own share of one; `adds`: another's numbers are added then. */
const layer = (I: number, N: number, silu: boolean, adds: boolean): string => {
  const each = (s: (o: number) => string): string => Array.from({ length: N }, (_, o) => s(o)).join(' ');
  return `${HEAD}
uniform sampler2DArray x;${adds ? '\nuniform sampler2DArray a; uniform int part;' : ''}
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
  ${each(o => `y${o} = ${silu ? `s${o} / (1. + exp(-max(s${o}, -10.)))` : `mix(s${o} * b[${N + o}], s${o}, greaterThan(s${o}, vec4(0.)))`}${adds ? ` + texelFetch(a, ivec3(g, part + ${o}), 0)` : ''};`)}
}`;
};
/** What is drawn of each dot, laid out as S by S dots of it, on what the picture itself has there. */
const last = ({ scale: S, colours, under }: Net): string => `${HEAD}
uniform sampler2DArray x;   // the picture's piece
uniform sampler2DArray z;   // ${colours * S * S} numbers a dot: each of ${S * S} dots, colour after colour
uniform ivec2 from, size;
uniform int grow;
out vec4 y;
vec3 dot_(ivec2 p) { return texelFetch(x, ivec3(clamp(p, ivec2(0), size - 1), 0), 0).rgb; }
float of(ivec2 at, int k) { return texelFetch(z, ivec3(at, k / 4), 0)[k % 4]; }
void main() {
  ivec2 g = ivec2(gl_FragCoord.xy), at = from + g / grow;
  int n = ${S} / grow;
  ivec2 sub = (g % grow) * n;
  vec3 c = vec3(0.);
  for (int j = 0; j < n * n; j++) {
    ivec2 q = sub + ivec2(j % n, j / n);
    int s = q.y * ${S} + q.x;
    ${{ near: 'vec3 v = dot_(at);', line: `vec2 w = vec2(at) + (vec2(q) + .5) / ${S}. - .5, f = fract(w); ivec2 p = ivec2(floor(w));
    vec3 v = mix(mix(dot_(p), dot_(p + ivec2(1, 0)), f.x), mix(dot_(p + ivec2(0, 1)), dot_(p + 1), f.x), f.y);`, '': 'vec3 v = vec3(0.);' }[under]}
    ${colours === 3 ? `v += vec3(of(at, s), of(at, ${S * S} + s), of(at, ${2 * S * S} + s));` : `v += of(at, s) - dot(v, vec3(${LIGHT.join()}));`}
    c += v;
  }
  y = vec4(clamp(c / float(n * n), 0., 1.), 1.);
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

/** `all`: the numbers of the network, layer after layer as they are written down. */
export async function upper(net: Net, all: Float32Array, any = false): Promise<Upper | null> {
  const o = open(any);
  if (!o) return null;
  const { gl, most: N } = o, off = (): void => gl.getExtension('WEBGL_lose_context')?.loseContext();
  const program = (text: string): WebGLProgram => {
    const p = gl.createProgram()!;
    for (const [kind, s] of [[gl.VERTEX_SHADER, CORNERS], [gl.FRAGMENT_SHADER, text]] as const) { const at = gl.createShader(kind)!; gl.shaderSource(at, s); gl.compileShader(at); gl.attachShader(p, at); }
    gl.linkProgram(p);
    return p;
  };
  // the numbers of each layer, for each part of it that is drawn at once; what of the last part is no part of it is nought
  const numbers = cut(net.row, all), texts = new Map<string, WebGLProgram>(), place = placed(net.row), deep = Math.max(...net.row.map(r => N * Math.ceil(r.o / 4 / N)));
  const draws = net.row.flatMap(({ i: I, o: O, bend, add }, n) => {
    const i4 = Math.ceil(I / 4), { w, plus, low } = numbers[n], text = layer(i4, N, bend === 'silu', add !== undefined);
    if (!texts.has(text)) texts.set(text, program(text));
    return Array.from({ length: Math.ceil(O / 4 / N) }, (_x, part) => {
      const d = new Float32Array(block(i4, N) / 4), p0 = part * N * 4;
      for (let y = 0; y < Math.min(4 * N, O - p0); y++) for (let i = 0; i < I; i++) for (let k = 0; k < 9; k++) d[((k * i4 + (i >> 2)) * N + (y >> 2)) * 16 + (i & 3) * 4 + (y & 3)] = w[((p0 + y) * I + i) * 9 + k];
      d.set(plus.subarray(p0, p0 + 4 * N), 9 * i4 * N * 16);
      d.set(low.subarray(p0, p0 + 4 * N), 9 * i4 * N * 16 + 4 * N);
      const b = gl.createBuffer();
      gl.bindBuffer(gl.UNIFORM_BUFFER, b); gl.bufferData(gl.UNIFORM_BUFFER, d, gl.STATIC_DRAW);
      return { n, part, b, p: texts.get(text)!, add };
    });
  });
  const shape = program(last(net));
  for (const p of [...texts.values(), shape]) if (!gl.getProgramParameter(p, gl.LINK_STATUS)) { console.warn('finer:', gl.getProgramInfoLog(p), ...(gl.getAttachedShaders(p) ?? []).map(s => gl.getShaderInfoLog(s))); off(); return null; }
  const size = new Map([...texts.values()].map(p => { gl.useProgram(p); gl.uniformBlockBinding(p, gl.getUniformBlockIndex(p, 'Numbers'), 0); gl.uniform1i(gl.getUniformLocation(p, 'a'), 1); return [p, { size: gl.getUniformLocation(p, 'size'), part: gl.getUniformLocation(p, 'part') }]; }));
  gl.useProgram(shape);
  const from = gl.getUniformLocation(shape, 'from'), grown = gl.getUniformLocation(shape, 'grow'), sized = gl.getUniformLocation(shape, 'size');
  gl.uniform1i(gl.getUniformLocation(shape, 'z'), 1);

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
      rooms = Array.from({ length: place.n }, () => {
        const tex = texture(gl.TEXTURE_2D_ARRAY, gl.RGBA16F, W0, H0, deep);
        return { tex, into: Array.from({ length: deep / N }, (_, part) => {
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

  let stretch = N;
  async function larger(piece: ImageData, x: number, y: number, w: number, h: number, grow: number): Promise<ImageData> {
    const { width: W, height: H, data } = piece, wide = w * grow, high = h * grow;
    fit(W, H, Math.max(wide, high));
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D_ARRAY, picture);
    gl.texSubImage3D(gl.TEXTURE_2D_ARRAY, 0, 0, 0, 0, W, H, 1, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(data.buffer, data.byteOffset, data.byteLength));
    for (const [p, where] of size) { gl.useProgram(p); gl.uniform2i(where.size, W, H); }
    gl.viewport(0, 0, W, H);
    for (let k = 0; k < draws.length;) {
      const t = performance.now(), to = Math.min(draws.length, k + stretch);
      for (; k < to; k++) {
        const { n, part, b, p, add } = draws[k];
        gl.useProgram(p);
        gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D_ARRAY, add === undefined ? null : rooms[place.at[add]].tex);
        if (add !== undefined) gl.uniform1i(size.get(p)!.part, part * N);
        gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D_ARRAY, n ? rooms[place.at[n - 1]].tex : picture);
        gl.bindFramebuffer(gl.FRAMEBUFFER, rooms[place.at[n]].into[part]);
        gl.invalidateFramebuffer(gl.FRAMEBUFFER, FOURS);  // all of it is drawn: what was there need not be fetched
        gl.bindBufferBase(gl.UNIFORM_BUFFER, 0, b);
        gl.drawArrays(gl.TRIANGLES, 0, 3);
      }
      await done();
      const ms = performance.now() - t;
      if (ms > SLOW) stretch = Math.max(1, stretch >> 1); else if (ms < QUICK) stretch = Math.min(stretch * 2, 8 * N);
    }
    gl.useProgram(shape);
    gl.uniform2i(from, x, y); gl.uniform2i(sized, W, H); gl.uniform1i(grown, grow);
    gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D_ARRAY, rooms[place.at.at(-1)!].tex);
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
  const made_ = queued(larger, off);
  try { if (!await sound(made_)) throw new Error('what it draws is not the picture'); } catch (e) { console.warn('finer:', e); made_.off(); return null; }
  return made_;
}
