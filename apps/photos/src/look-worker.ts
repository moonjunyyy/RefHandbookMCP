// What is in a picture, worked out on this device: the site's model (../model.json) on ONNX Runtime's WebAssembly, on a thread of
// its own. It is given a small picture as the site keeps them (a jpeg, its short side 256) and says its vector as the site
// keeps it: 384 numbers of 8 bits. It does what portal/photowork.py does, number for number as far as two machines can: one
// picture at a time — the model's own numbers are 8 bits, scaled by all it is given at once, so among others a picture would
// come out a little otherwise — and all of the picture, squeezed to a square the way Pillow does it, not a canvas, whose way
// is each browser's own.

import * as ort from 'onnxruntime-web/wasm';
import wasm from 'onnxruntime-web/ort-wasm-simd-threaded.wasm?url';

export interface Model { file: string; sha256: string; side: number; numbers: number; mean: number[]; std: number[] }

ort.env.wasm.numThreads = 1;  // more need a page apart from all others (COOP, COEP), which this site's is not: the page starts several of these instead
ort.env.wasm.wasmPaths = { wasm };

let model: Model, eye: ort.InferenceSession, at: OffscreenCanvasRenderingContext2D;

/** Each of `to` places along a side `from` long: where what it is made of begins, and how much of each (Pillow's bilinear, a triangle as wide as the shrinking). */
function shares(from: number, to: number): { at: number; of: Float32Array }[] {
  const scale = from / to, wide = Math.max(1, scale);
  return Array.from({ length: to }, (_, i) => {
    const mid = (i + .5) * scale, at = Math.max(0, Math.trunc(mid - wide + .5)), end = Math.min(from, Math.trunc(mid + wide + .5));
    const of = Float32Array.from({ length: end - at }, (_, k) => Math.max(0, 1 - Math.abs((at + k + .5 - mid) / wide))), sum = of.reduce((a, x) => a + x, 0);
    return { at, of: of.map(x => x / sum) };
  });
}
/** The picture's colours (3 a pixel) squeezed to n by n: along the rows, then down the columns, whole numbers after each as Pillow keeps them. */
function squeezed(px: Uint8ClampedArray, w: number, h: number, n: number): Uint8ClampedArray {
  const across = shares(w, n), down = shares(h, n), half = new Uint8ClampedArray(3 * n * h), out = new Uint8ClampedArray(3 * n * n);
  for (let y = 0; y < h; y++) for (let x = 0; x < n; x++) for (let c = 0; c < 3; c++) {
    const { at: from, of } = across[x];
    let v = 0;
    for (let k = 0; k < of.length; k++) v += of[k] * px[4 * (y * w + from + k) + c];
    half[3 * (y * n + x) + c] = v;
  }
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) for (let c = 0; c < 3; c++) {
    const { at: from, of } = down[y];
    let v = 0;
    for (let k = 0; k < of.length; k++) v += of[k] * half[3 * ((from + k) * n + x) + c];
    out[3 * (y * n + x) + c] = v;
  }
  return out;
}

async function look(picture: ArrayBuffer): Promise<Int8Array<ArrayBuffer>> {
  const im = await createImageBitmap(new Blob([picture], { type: 'image/jpeg' }), { colorSpaceConversion: 'none' });
  const n = model.side, area = n * n, x = new Float32Array(3 * area), { width: w, height: h } = im;
  if (at.canvas.width < w || at.canvas.height < h) { at.canvas.width = Math.max(at.canvas.width, w); at.canvas.height = Math.max(at.canvas.height, h); }
  at.drawImage(im, 0, 0);
  im.close();
  const px = squeezed(at.getImageData(0, 0, w, h).data, w, h, n);
  for (let i = 0; i < area; i++) for (let c = 0; c < 3; c++) x[c * area + i] = (px[3 * i + c] / 255 - model.mean[c]) / model.std[c];
  const out = (await eye.run({ [eye.inputNames[0]]: new ort.Tensor('float32', x, [1, 3, n, n]) }))[eye.outputNames[0]].data as Float32Array;
  const v = out.subarray(0, model.numbers);  // the first token stands for the whole picture
  let top = 0;
  for (const a of v) top = Math.max(top, Math.abs(a));
  return Int8Array.from(v, a => Math.round(a * 127 / top));
}

addEventListener('message', async (ev: MessageEvent<{ n: number; open?: { model: Model; address: string }; picture?: ArrayBuffer }>) => {
  const { n, open, picture } = ev.data;
  try {
    if (open) {
      model = open.model;
      at = new OffscreenCanvas(256, 256).getContext('2d', { willReadFrequently: true })!;
      eye = await ort.InferenceSession.create(open.address, { executionProviders: ['wasm'] });
      postMessage({ n });
    } else {
      const look_ = await look(picture!);
      postMessage({ n, look: look_ }, { transfer: [look_.buffer] });
    }
  } catch (e) { postMessage({ n, wrong: String(e) }); }
});
