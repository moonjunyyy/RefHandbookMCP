// A document of Hangul is read and laid out by rhwp (Rust, WebAssembly) on a thread of its own: a long one takes seconds, and
// the page goes on meanwhile. The page says {open: its bytes} and is told its pages' sizes; then {page: n}, and is told its picture.

import init, { HwpDocument } from '@rhwp/core';
import wasm from '@rhwp/core/rhwp_bg.wasm?url';

const ctx = new OffscreenCanvas(1, 1).getContext('2d')!;
let font = '', book: HwpDocument | null = null;
// the letters are the reader's own fonts: the program asks how wide a word is in them
(globalThis as unknown as { measureTextWidth: (font: string, text: string) => number }).measureTextWidth = (f, text) => {
  if (f !== font) { ctx.font = f; font = f; }
  return ctx.measureText(text).width;
};

addEventListener('message', async (ev: MessageEvent<{ n: number; open?: ArrayBuffer; page?: number }>) => {
  const { n, open, page } = ev.data;
  try {
    if (open) {
      await init({ module_or_path: wasm });
      book = new HwpDocument(new Uint8Array(open));
      postMessage({ n, said: Array.from({ length: book.pageCount() }, (_, i) => { const s = JSON.parse(book!.getPageInfo(i)); return [s.width, s.height]; }) });
    } else postMessage({ n, said: book!.renderPageSvg(page!) });
  } catch (e) { postMessage({ n, wrong: String(e) }); }
});
