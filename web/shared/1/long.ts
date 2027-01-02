// A list however long it is (docs/frame.md §1.7 R35): the first of it is drawn at once, and the rest as one comes near its end, so that
// nothing is left out of it and nobody has to know a name to get at it; what is fetched by pieces, asked for as its end comes (ahead).
// What a field that narrows a list takes for the same letters is the frame's (seek.ts, R40).

import { h } from '/auth/static/site.js';

const STEP = 200;
const going = new WeakMap<HTMLElement, { n: number; near?: IntersectionObserver }>();

/** Draws `all` into the list, in place of what it was drawn with before; what stands in it besides goes too. `to`: one that is to be there from
 * the beginning (what is picked), and all before it. `same`: it is what stood there, a little otherwise: as much of it stands again, where it was scrolled to. */
export function long<T>(list: HTMLElement, all: readonly T[], row: (x: T, i: number) => HTMLElement, { to = 0, same = false, empty }: { to?: number; same?: boolean; empty?: HTMLElement } = {}): void {
  const was = going.get(list), at = list.scrollTop, now: { n: number; near?: IntersectionObserver } = { n: 0 };
  was?.near?.disconnect();
  going.set(list, now);
  const end = h('li', { class: 'long-end', role: 'presentation' });  // it reaches up over the last rows (parts.css): it is in sight before they are
  const more = (most: number): void => { const from = now.n; now.n = Math.min(all.length, most); end.before(...all.slice(from, now.n).map((x, i) => row(x, from + i))); if (now.n >= all.length) { now.near?.disconnect(); end.remove(); } };
  list.replaceChildren(...(all.length || !empty ? [] : [empty]), end);
  more(Math.max(STEP, to + STEP / 4, same ? was?.n ?? 0 : 0));
  list.scrollTop = same ? at : 0;
  if (now.n >= all.length) return;
  const near = now.near = new IntersectionObserver(es => { if (!es.some(e => e.isIntersecting)) return; more(now.n + STEP); if (end.isConnected) { near.unobserve(end); near.observe(end); } });
  near.observe(end);
}

/** Ask for more (`load`) whenever `end` — what stands after the last row — comes near the window; asked again while it stays
 * near, once what it brought is drawn. What is fetched by pieces (photos, the calendar's days) goes so (R35). Give it back
 * to stop. */
export function ahead(end: HTMLElement, load: () => Promise<unknown> | void): () => void {
  let busy = false;
  const go = async (): Promise<void> => {
    if (busy || !end.isConnected) return;
    busy = true;
    try { await load(); } finally { busy = false; }
    if (end.isConnected && end.getBoundingClientRect().top < innerHeight + 800) requestAnimationFrame(() => void go());
  };
  const near = new IntersectionObserver(es => { if (es.some(e => e.isIntersecting)) void go(); }, { rootMargin: '800px' });
  near.observe(end);
  return () => near.disconnect();
}
