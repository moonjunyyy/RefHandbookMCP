// The rest of a long list (site-frame K257, docs/frame.md R39): a list is never cut with a word to type instead, nor ended by a
// press for more. What is at hand is drawn in pieces as its end comes near (`long`); what is fetched by pieces is asked for
// as its end comes near (`ahead`). A summary that shows a few of something (a widget, the board's overview) is not a long
// list: it leads to the whole with a link or opens it, as before.

import { h } from '/auth/static/site.js';

const PIECE = 200;          // rows drawn at once
const NEAR = '800px';       // how far below the window the end may be when the next piece comes
const drawn = new WeakMap<HTMLElement, number>();  // how many rows a list had drawn: as many again when it is drawn the same

/** Draw `all` into `list` by `row`, a piece at a time as the list's end comes near the window (or its own box). `same`:
 * what stood there is drawn again (a search narrowed, a row changed): as many as before, where it was scrolled. */
export function long<T>(list: HTMLElement, all: T[], row: (x: T, i: number) => HTMLElement, o: { same?: boolean; piece?: number } = {}): void {
  const piece = o.piece ?? PIECE;
  let n = 0;
  const end = h(list.tagName === 'UL' || list.tagName === 'OL' ? 'li' : 'div', { class: 'long-end', 'aria-hidden': 'true' });
  const more = (upTo: number): void => {
    const to = Math.min(all.length, upTo);
    end.before(...all.slice(n, to).map((x, i) => row(x, n + i)));
    n = to;
    drawn.set(list, n);
    if (n >= all.length) { seen.disconnect(); end.remove(); }
  };
  const seen = new IntersectionObserver(es => { if (es.some(e => e.isIntersecting)) more(n + piece); }, { root: scroller(list), rootMargin: NEAR });
  list.replaceChildren(end);
  more(Math.max(piece, o.same ? drawn.get(list) ?? 0 : 0));
  if (end.isConnected) seen.observe(end);
}

/** Ask for more (`load`) whenever `end` — the element after the last row — comes near the window (or its own box); `load`
 * is asked again while the end stays near, after what it brought is drawn. Give it back to stop. */
export function ahead(end: HTMLElement, load: () => Promise<unknown> | void): () => void {
  let busy = false;
  const seen = new IntersectionObserver(es => { if (es.some(e => e.isIntersecting)) void go(); }, { root: scroller(end), rootMargin: NEAR });
  async function go(): Promise<void> {
    if (busy || !end.isConnected) return;
    busy = true;
    try { await load(); } finally { busy = false; }
    const r = end.getBoundingClientRect();  // still near: the next
    if (end.isConnected && r.top < innerHeight + 800 && r.height >= 0) requestAnimationFrame(() => void go());
  }
  seen.observe(end);
  return () => seen.disconnect();
}

/** The box that scrolls what holds `el`: null for the window. */
function scroller(el: HTMLElement): HTMLElement | null {
  for (let e = el.parentElement; e && e !== document.body; e = e.parentElement) {
    const y = getComputedStyle(e).overflowY;
    if (y === 'auto' || y === 'scroll') return e;
  }
  return null;
}
