// A post, drawn (docs/blog.md): markdown as the notes write it (markdown.ts), and beside the words what a reader looks at
// and works with. `![what it shows](name)` is a figure, by what the file is: a picture; a film; a document, a page at a
// time in the browser's own reader; a page of its own (.html), in a sandbox; a file an app of the site opens (a board of
// the mathematics sandbox), in that app. The words in the brackets stand under it, and may end with how big it is to be:
// `|600`, `|600x400`, `|80%`, `|text`, `|wide` (the first two as Obsidian has them).
//
// A page in a figure has no origin of its own, so it asks its host for nothing; it is told the look of the page it stands
// in, and says how high it is (src/portal/static/figure.js, the other half of this).

import { h, lookNow } from '/auth/static/site.js';
import { t } from './i18n';
import { hasMath, loadMath, renderer } from './markdown';

export interface Beside {
  /** Where a file of the post is. */
  raw: (name: string) => string;
  /** The files an app opens: by the end of their name, the address that shows one ({file}). */
  opens?: Record<string, string>;
}

const PICTURE = /\.(png|jpe?g|gif|webp|avif|svg)$/i, FILM = /\.(mp4|webm)$/i, SOUND = /\.mp3$/i, PAGE = /\.html$/i, DOCUMENT = /\.pdf$/i;

// ── how big a figure is ──
/** `width`: 'text' (as wide as the lines), 'wide' (the page's width), pixels, or a share of its place; '': as its kind has it.
 * `height`: pixels; 0: as high as it is. */
export interface Big { width: string; height: number }
const BIG = /\|\s*(text|wide|\d{1,4}%?)?(?:\s*x\s*(\d{2,4}))?\s*$/;
function bigOf(said: string): Big & { said: string } {
  const m = BIG.exec(said);
  return m && (m[1] || m[2]) ? { said: said.slice(0, m.index).trimEnd(), width: m[1] ?? '', height: Number(m[2] ?? 0) } : { said, width: '', height: 0 };
}
/** Where a file of the post stands as a figure in its words: the part between the brackets, from and to. */
function places(words: string, name: string): [number, number][] {
  const as = [`<${name}>`, name, encodeURI(name)].map(x => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|'), found: [number, number][] = [];
  for (const m of words.matchAll(new RegExp(`\\]\\(\\s*(?:${as})(?:\\s+"[^"\\n]*")?\\s*\\)`, 'g'))) {
    let from = m.index, deep = 1;
    while (deep && --from >= 0) if (words[from - 1] !== '\\') deep += words[from] === ']' ? 1 : words[from] === '[' ? -1 : 0;
    if (!deep && words[from - 1] === '!') found.push([from + 1, m.index]);
  }
  return found;
}
/** How big a file of the post is to be; null: it stands nowhere in the words. */
export function sizeIn(words: string, name: string): Big | null {
  const at = places(words, name)[0];
  return at ? bigOf(words.slice(...at)) : null;
}
/** The words with that file as big as this, wherever it stands. */
export function resize(words: string, name: string, { width, height }: Big): string {
  const size = width || height ? `|${width}${height ? `${/^[a-z]/.test(width) ? ' ' : ''}x${height}` : ''}` : '';
  return places(words, name).reverse().reduce((w, [from, to]) => w.slice(0, from) + bigOf(w.slice(from, to)).said + size + w.slice(to), words);
}
/** Whether a figure takes the page's width when nothing is said. */
export const widely = (name: string): boolean => FILM.test(name) || PAGE.test(name) || DOCUMENT.test(name) || !(PICTURE.test(name) || SOUND.test(name));

const own = (src: string): boolean => !!src && !/^(?:[a-z][a-z0-9+.-]*:|\/)/i.test(src);

/** What a page in a figure is told: the scheme in force and the look's own tokens. */
function look(): { scheme: string; tokens: Record<string, string>; fonts: string[] } {
  const set = document.documentElement.dataset.theme ?? (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  const of = lookNow();
  return { scheme: set, tokens: { ...(set === 'dark' ? of.dark : of.light), ...of.both }, fonts: of.fonts.map(x => new URL(x, location.href).href) };
}

/** A frame that stands in the text: as high as the page in it says, else as the stylesheet has it. */
function framed(src: string, title: string, sandbox: boolean): HTMLIFrameElement {
  const el = h('iframe', { src, title, loading: 'lazy', allow: 'fullscreen' }) as HTMLIFrameElement;
  if (sandbox) el.setAttribute('sandbox', 'allow-scripts allow-popups allow-downloads');
  const tell = (): void => { if (el.isConnected) el.contentWindow?.postMessage({ look: look() }, '*'); else watch.disconnect(); };
  el.addEventListener('load', tell);
  const hear = (ev: MessageEvent): void => {
    if (!el.isConnected) { window.removeEventListener('message', hear); watch.disconnect(); return; }
    if (ev.source !== el.contentWindow || typeof ev.data !== 'object' || !ev.data) return;
    if (ev.data.ready) tell();
    if (ev.data.height === undefined || el.dataset.high !== undefined) return;  // as high as its writer has it
    const high = Number(ev.data.height);
    if (high > 0) { el.style.height = `${Math.min(Math.ceil(high), 4000)}px`; el.dataset.fits = ''; } else { el.style.height = ''; delete el.dataset.fits; }
  };
  const watch = new MutationObserver(tell);
  watch.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'style'] });
  window.addEventListener('message', hear);
  return el;
}

/** The figure a file makes, and whether it takes the page's width; null: a picture, which the text holds already. */
function figure(name: string, src: string, alt: string, opens: Record<string, string>): { el: HTMLElement; wide: boolean; whole: string } | null {
  if (FILM.test(name)) return { el: h('video', { src, controls: true, preload: 'metadata', playsinline: true, title: alt }), wide: true, whole: '' };
  if (SOUND.test(name)) return { el: h('audio', { src, controls: true, preload: 'metadata', title: alt }), wide: false, whole: '' };
  if (PAGE.test(name)) return { el: framed(src.startsWith('/') ? `${src}?fit` : src, alt, true), wide: true, whole: src };
  if (DOCUMENT.test(name)) return { el: framed(src, alt, false), wide: true, whole: src };
  const end = Object.keys(opens).filter(x => name.toLowerCase().endsWith(`.${x}`)).sort((a, b) => b.length - a.length)[0];
  if (!end) return PICTURE.test(name) || /^(?:https?|data):/i.test(src) ? null : { el: h('p', null, h('a', { href: src, download: name }, name)), wide: false, whole: '' };  // no app here opens it: it is there to be taken
  const at = opens[end].replace('{file}', encodeURIComponent(src));
  return { el: framed(at, alt, false), wide: true, whole: at };
}

/** What each part of a drawn post was made from: a part whose words did not change stays as it is. */
const MADE = new WeakMap<Element, string>();

/** Draws a post's words into `at`, in the place of what is there. Drawn again as the words are typed, only the parts that
 * changed are: a figure a reader is working with keeps its state. */
export async function drawPost(at: HTMLElement, words: string, { raw, opens = {} }: Beside): Promise<void> {
  if (hasMath(words)) await loadMath();
  const el = document.createElement('div'), render = renderer({ note: () => null, raw });  // markdown-it, html: false
  el.innerHTML = render(words);
  /** The words under a figure: a line of the text, with its formulas and links. */
  const caption = (said: string): Node[] => { const c = document.createElement('div'); c.innerHTML = render(said); return [...(c.querySelector('p') ?? c).childNodes]; };
  const from = new Map([...el.children].map(x => [x, x.outerHTML] as const));
  const taken = new Set<string>();
  for (const x of el.querySelectorAll<HTMLElement>('h2, h3')) {  // a part of a post is an address
    const base = x.textContent!.trim().toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '-').replace(/^-|-$/g, '') || 'part';
    let id = base;
    for (let n = 2; taken.has(id); n++) id = `${base}-${n}`;
    taken.add(id);
    x.id = id;
  }
  for (const a of el.querySelectorAll<HTMLAnchorElement>('a[href]')) {  // a link to a file beside the post
    const to = a.getAttribute('href')!;
    if (own(to) && !to.startsWith('#') && !to.startsWith('?')) a.setAttribute('href', raw(decodeURIComponent(to)));
  }
  for (const img of el.querySelectorAll<HTMLImageElement>('img')) {
    const src = img.getAttribute('src')!, { said, width, height } = bigOf(img.dataset.said ?? ''), alt = img.alt = said.replace(/[$*`_]/g, ''), name = decodeURIComponent(src.split(/[?#]/)[0].split('/').pop() ?? '');
    const made = figure(name, src, alt, opens);
    const alone = img.parentElement?.tagName === 'P' && [...img.parentElement.childNodes].every(n => n === img || (n.nodeType === 3 && !n.textContent!.trim()));
    const what = made?.el ?? (alone ? img.cloneNode() as HTMLElement : img), px = /^\d+$/.test(width);
    if (px || width.endsWith('%')) { what.style.setProperty('--w', px ? `${width}px` : width); what.dataset.wide = ''; }
    if (height) { what.style.height = `${height}px`; what.dataset.high = ''; }
    if (!made && !alone) continue;  // a picture within a line stays in it
    const shown = h('figure', { class: (width === 'text' ? false : width === 'wide' || px || made?.wide) ? 'wide' : null }, what,
      (alt || made?.whole) && h('figcaption', null, caption(said), made?.whole && [' ', h('a', { href: made.whole, target: '_blank', rel: 'noopener' }, t('따로 열기'))]));
    if (alone) { from.set(shown, from.get(img.parentElement!) ?? ''); img.parentElement!.replaceWith(shown); } else img.replaceWith(shown);
  }
  for (const img of el.querySelectorAll<HTMLImageElement>('figure > img')) img.loading = 'lazy';
  const next = [...el.children], old = [...at.children];
  for (const x of next) MADE.set(x, from.get(x) ?? '');
  const same = (a: Element | undefined, b: Element | undefined): boolean => !!a && !!b && !!MADE.get(a) && MADE.get(a) === MADE.get(b);
  let head = 0, tail = 0;
  while (head < next.length && same(old[head], next[head])) head++;
  while (tail < Math.min(next.length, old.length) - head && same(old[old.length - 1 - tail], next[next.length - 1 - tail])) tail++;
  for (const x of old.slice(head, old.length - tail)) x.remove();
  const before = old[old.length - tail] ?? null;
  for (const x of next.slice(head, next.length - tail)) at.insertBefore(x, before);
}
