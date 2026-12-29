// A PDF, page by page (pdf.js): its picture, its words over it to be found and copied, its links. The file is read by the
// parts that are looked at (/raw answers ranges), so a long one opens at once.

import { h } from '/auth/static/site.js';
import { getDocument, PDFWorker, TextLayer } from 'pdfjs-dist/legacy/build/pdf.mjs';
import type { PDFPageProxy, RenderTask } from 'pdfjs-dist/legacy/build/pdf.mjs';
import { t } from '../i18n';
import { Said, whenGone } from '../viewer';
import type { Draw } from '../viewer';
import { reel } from './reel';

const PX = 96 / 72;              // a point of the document in px
const PART = 1 << 18;            // bytes of the file asked for at a time
const DOTS = 16_777_216;         // of one canvas at most (a phone draws no larger one)
const chunk = import.meta.url;   // …/shared/1/assets/<this>.js; what the documents ask for by name stands in …/shared/1/pdf/ (build.mjs)
const kept = (what: string): string => new URL(`../pdf/${what}/`, chunk).href;

interface Sheet { el: HTMLElement; page?: PDFPageProxy; task?: RenderTask; drawn: number; near: boolean }

export const draw: Draw = async (host, file) => {
  const thread = new Worker(new URL('./pdf-worker.ts', import.meta.url), { type: 'module' });
  const opening = getDocument({ url: new URL(file.raw(), location.href).href, worker: PDFWorker.create({ port: thread }), cMapUrl: kept('cmaps'), standardFontDataUrl: kept('standard_fonts'),
                                wasmUrl: kept('wasm'), iccUrl: kept('iccs'), enableXfa: false, disableStream: true, disableAutoFetch: true, rangeChunkSize: PART });
  whenGone(host, () => { void opening.destroy().finally(() => thread.terminate()); });
  const doc = await opening.promise.catch(e => { throw e?.name === 'PasswordException' ? new Said(t('암호가 걸린 문서입니다. 내려받아 여세요.')) : e; });
  const first = (await doc.getPage(1)).getViewport({ scale: PX });
  const holder = h('div', { class: 'pdf' });
  let scale = 1;
  const size = (el: HTMLElement, w: number, high: number): void => { el.style.setProperty('--w', String(w)); el.style.setProperty('--h', String(high)); };
  const sheets: Sheet[] = Array.from({ length: doc.numPages }, () => { const el = h('div', { class: 'pdf-page' }); size(el, first.width, first.height); return { el, drawn: 0, near: false }; });
  holder.append(...sheets.map(s => s.el));

  /** Draw a page at the scale in force: the canvas anew, the words and the links once. */
  async function show(i: number): Promise<void> {
    const s = sheets[i];
    const page = s.page ??= await doc.getPage(i + 1);
    if (!s.near || s.drawn === scale) return;
    const plain = page.getViewport({ scale: PX }), view = page.getViewport({ scale: PX * scale });
    size(s.el, plain.width, plain.height);
    s.task?.cancel();
    const fine = Math.min(window.devicePixelRatio || 1, Math.sqrt(DOTS / (view.width * view.height)));
    const canvas = h('canvas', { width: Math.floor(view.width * fine), height: Math.floor(view.height * fine) });
    const at = scale, task = s.task = page.render({ canvas, viewport: view, transform: [fine, 0, 0, fine, 0, 0] });
    try { await task.promise; } catch (e) { if ((e as Error)?.name === 'RenderingCancelledException') return; throw e; }
    if (!s.near) return;
    s.drawn = at;
    s.el.querySelector('canvas')?.remove();
    s.el.prepend(canvas);
    if (s.el.querySelector('.pdf-words')) return;
    const words = h('div', { class: 'pdf-words' });
    s.el.append(words);
    await new TextLayer({ textContentSource: page.streamTextContent(), container: words, viewport: view }).render();
    for (const a of await page.getAnnotations({ intent: 'display' })) {
      if (a.subtype !== 'Link' || !(a.url || a.dest)) continue;
      const [x0, y0] = plain.convertToViewportPoint(a.rect[0], a.rect[1]), [x1, y1] = plain.convertToViewportPoint(a.rect[2], a.rect[3]);
      const link = h('a', a.url ? { href: a.url, target: '_blank', rel: 'noopener noreferrer', title: a.url } : { href: '#', onclick: (ev: Event) => { ev.preventDefault(); void follow(a.dest); } });
      Object.assign(link.style, { left: `${100 * Math.min(x0, x1) / plain.width}%`, top: `${100 * Math.min(y0, y1) / plain.height}%`,
                                  width: `${100 * Math.abs(x1 - x0) / plain.width}%`, height: `${100 * Math.abs(y1 - y0) / plain.height}%` });
      s.el.append(link);
    }
  }
  /** A link within the document: the page it names. */
  async function follow(dest: string | unknown[]): Promise<void> {
    const to = typeof dest === 'string' ? await doc.getDestination(dest) : dest;
    if (!to?.length) return;
    book.to(typeof to[0] === 'number' ? to[0] : await doc.getPageIndex(to[0] as { num: number; gen: number }));
  }

  const drawn = (i: number): void => { void show(i).catch(e => console.warn(file.path, i + 1, e)); };
  let later = 0;
  const at = reel(host);
  at.ground.append(holder);
  const book = at.run({ pages: sheets.map(s => s.el), wide: first.width,
    apply: s => {
      scale = s;
      holder.style.setProperty('--scale', String(s));
      holder.style.setProperty('--total-scale-factor', String(s * PX));  // the words' size (TextLayer)
      window.clearTimeout(later);
      later = window.setTimeout(() => sheets.forEach((x, i) => { if (x.near) drawn(i); }), 120);  // the picture as it was, stretched, until then
    },
    near: (i, on) => {
      const s = sheets[i];
      s.near = on;
      if (on) { drawn(i); return; }
      s.task?.cancel();
      s.drawn = 0;
      s.el.replaceChildren();
    } });
};
