// A list however long it is (docs/frame.md §1.7 R35): the first of it is drawn at once, and the rest as one comes near its end, so that
// nothing is left out of it and nobody has to know a name to get at it. And what a field that narrows a list takes for the same letters.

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

/** Letters as they are looked for: large and small alike, a wide one and a narrow one, and one that is written down in its parts (a Mac writes 한글 and é so). */
export const plain = (text: string): string => text.normalize('NFKC').toLowerCase();
/** Whether a text has all the words of a field in it, wherever they stand; null where the field says nothing. */
export function seeker(words: string): ((text: string) => boolean) | null {
  const all = plain(words).split(/\s+/).filter(Boolean);
  return all.length ? text => { const x = plain(text); return all.every(w => x.includes(w)); } : null;
}
