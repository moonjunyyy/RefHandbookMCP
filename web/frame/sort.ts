// A list its person puts in order (docs/frame.md §1.7 R20): a row is carried to its place in one go, never stepped there
// by a press for each place. A mouse takes a row anywhere that is not a control of its own, once it has gone a little way;
// a finger takes it by its grip at once, elsewhere after it has stayed a moment (a finger that goes at once scrolls). While
// it is carried the others stand as they will when it lands, near an edge the list scrolls on, and Esc puts it back. By
// keyboard the grip has the focus: ↑ ↓ a place, Home and End to either end. The looks are chrome.css's, as the header's own
// editor is on every page.

import { h } from './dom';
import { t } from './i18n';

/** What a row of a sortable list is taken by, and what makes it a row of it: a child without one stays where it is. `name`
 * is what the row is called. */
export const grip = (name: string): HTMLButtonElement =>
  h('button', { type: 'button', class: 'grip', title: t('끌어서 옮기기 (키보드는 ↑ ↓)'), 'aria-label': t('{name} 옮기기', { name }), 'aria-keyshortcuts': 'ArrowUp ArrowDown Home End' });

/** What in a row is its own to press, type in or choose from: the row is not taken by it. */
const OWN = 'a, button, input, select, textarea, label, summary, [contenteditable]';
const SLIDE = { duration: 160, easing: 'cubic-bezier(.3, .7, .3, 1)' };
const still = (): boolean => matchMedia('(prefers-reduced-motion: reduce)').matches;

/** What scrolls under a pointer near its edge: the nearest thing around the list that does; the page, unless a dialog lies over it. */
function scroller(el: HTMLElement): Element | null {
  for (let x = el.parentElement; x; x = x.parentElement) {
    if (x.scrollHeight > x.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(x).overflowY)) return x;
    if (x.tagName === 'DIALOG') return null;
  }
  return document.scrollingElement;
}

/** Makes the children of `list` that have a grip go where they are carried. They are moved in the page already when `moved`
 * is told (from which turn to which, among those rows), and it may draw them again. */
export function sortable<E extends HTMLElement>(list: E, moved: (from: number, to: number) => void): E {
  const rows = (): HTMLElement[] => [...list.children].filter((x): x is HTMLElement => x instanceof HTMLElement && !!x.querySelector('.grip'));
  const grips = (): HTMLElement[] => rows().map(r => r.querySelector<HTMLElement>('.grip')!);
  let carrying = false;

  /** The row at `from` stands at `to`; every row slides there from where it was seen. */
  function put(from: number, to: number, held: boolean): void {
    const all = rows(), was = all.map(r => r.getBoundingClientRect().top);
    for (const r of all) r.style.transform = '';
    if (from !== to) {
      const view = scroller(list), at = view?.scrollTop ?? 0;
      list.insertBefore(all[from], to > from ? all[to].nextSibling : all[to]);
      if (view) view.scrollTop = at;  // a row taken out for a moment makes a list shorter than where it was scrolled to
      const order = all.map((_, i) => i);
      order.splice(to, 0, ...order.splice(from, 1));
      was.splice(0, was.length, ...order.map(i => was[i]));
      moved(from, to);
    }
    const now = rows();
    if (!still() && now.length === was.length) now.forEach((r, i) => {
      const by = was[i] - r.getBoundingClientRect().top;
      if (Math.abs(by) >= 1) r.animate([{ transform: `translateY(${by}px)` }, { transform: 'none' }], SLIDE);
    });
    if (!held) return;
    const g = grips()[to];
    if (!g) return;
    g.setAttribute('aria-label', `${g.dataset.name ??= g.getAttribute('aria-label') ?? ''} · ${t('{all}개 가운데 {n}번째', { all: now.length, n: to + 1 })}`);
    g.focus({ preventScroll: true });  // where it is now is read as the focus comes back to it
    now[to]?.scrollIntoView({ block: 'nearest' });
  }

  function carry(row: HTMLElement, ev: PointerEvent, y: number): void {
    const all = rows(), from = all.indexOf(row), n = all.length;
    if (from < 0 || n < 2) return;
    for (const r of all) for (const a of r.getAnimations()) a.cancel();
    const top = (): number => list.getBoundingClientRect().top, t0 = top();
    const at = all.map(r => { const b = r.getBoundingClientRect(); return { y: b.top - t0, h: b.height }; });
    const me = at[from], last = at[n - 1], taken = ev.clientY - t0 - me.y;                         // where in the row it was taken
    const step = from + 1 < n ? at[from + 1].y - me.y : me.y + me.h - at[from - 1].y - at[from - 1].h;  // what its going frees
    const view = scroller(list);
    let to = from, id = 0;
    carrying = true;
    getSelection()?.removeAllRanges();
    document.body.classList.add('carrying');
    list.classList.add('sorting');
    row.classList.add('carried');

    const draw = (): void => {
      const now = Math.max(at[0].y, Math.min(y - top() - taken, last.y + last.h - me.h));
      row.style.transform = `translateY(${now - me.y}px)`;
      let turn = from;
      while (turn + 1 < n && now + me.h > at[turn + 1].y + at[turn + 1].h / 2) turn++;
      while (turn > 0 && turn <= from && now < at[turn - 1].y + at[turn - 1].h / 2) turn--;
      if (turn === to) return;
      to = turn;
      all.forEach((r, i) => { if (r !== row) r.style.transform = i > from && i <= to ? `translateY(${-step}px)` : i < from && i >= to ? `translateY(${step}px)` : ''; });
    };
    const edge = (): void => {
      const b = view === document.scrollingElement ? { top: 0, bottom: innerHeight } : view!.getBoundingClientRect();
      const by = y < b.top + 48 ? y - b.top - 48 : y > b.bottom - 48 ? y - b.bottom + 48 : 0;
      if (by) { view!.scrollTop += Math.max(-14, Math.min(by / 4, 14)); draw(); }
      id = requestAnimationFrame(edge);
    };
    const end = (keep: boolean): void => {
      cancelAnimationFrame(id);
      for (const [k, f, c] of on) removeEventListener(k, f as EventListener, c);
      carrying = false;
      document.body.classList.remove('carrying');
      const seen = all.map(r => r.getBoundingClientRect().top);
      list.classList.remove('sorting');  // from here on nothing slides by itself: each row is told from where
      row.classList.remove('carried');
      if (all.some(r => r.parentElement !== list)) return;  // drawn anew meanwhile
      all.forEach((r, i) => { r.style.transform = ''; const by = seen[i] - r.getBoundingClientRect().top; r.style.transform = by ? `translateY(${by}px)` : ''; });
      put(from, keep ? to : from, false);
      if (ev.target instanceof Element && ev.target.closest('.grip')) grips()[keep ? to : from]?.focus({ preventScroll: true });
    };
    const move = (e: PointerEvent): void => { if (e.pointerId === ev.pointerId) { y = e.clientY; draw(); } };
    const up = (e: PointerEvent): void => { if (e.pointerId === ev.pointerId) end(e.type === 'pointerup'); };
    const key = (e: KeyboardEvent): void => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); end(false); } };  // what it lies in stays open
    const hold = (e: Event): void => e.preventDefault();  // a finger that stays opens no menu of the browser's
    const on: [string, unknown, boolean][] = [['pointermove', move, false], ['pointerup', up, false], ['pointercancel', up, false], ['keydown', key, true], ['contextmenu', hold, true]];
    for (const [k, f, c] of on) addEventListener(k, f as EventListener, c);
    if (view) id = requestAnimationFrame(edge);
    draw();
  }

  list.addEventListener('pointerdown', ev => {
    if (ev.button !== 0 || !ev.isPrimary || carrying) return;
    const on = ev.target as Element, row = rows().find(r => r.contains(on)), by = on.closest('.grip'), own = on.closest(OWN);
    if (!row || (!by && own && row.contains(own))) return;
    const finger = ev.pointerType !== 'mouse', far = by ? 3 : finger ? 10 : 5;
    const begin = (y: number): void => { off(); if (finger) navigator.vibrate?.(15); carry(row, ev, y); };
    const go = (e: PointerEvent): void => {
      if (e.pointerId !== ev.pointerId || Math.hypot(e.clientX - ev.clientX, e.clientY - ev.clientY) < far) return;
      if (by || !finger) begin(e.clientY); else off();
    };
    const timer = finger && !by ? window.setTimeout(() => begin(ev.clientY), 320) : 0;
    const off = (): void => { clearTimeout(timer); for (const k of ['pointerup', 'pointercancel']) removeEventListener(k, off); removeEventListener('pointermove', go); };
    addEventListener('pointermove', go);
    for (const k of ['pointerup', 'pointercancel']) addEventListener(k, off);
  });
  list.addEventListener('touchmove', ev => { if (carrying) ev.preventDefault(); }, { passive: false });  // a finger that carries does not scroll
  list.addEventListener('keydown', ev => {
    const from = grips().indexOf(ev.target as HTMLElement), end = grips().length - 1;
    const to = { ArrowUp: from - 1, ArrowDown: from + 1, Home: 0, End: end }[ev.key];
    if (from < 0 || to === undefined || carrying || ev.ctrlKey || ev.metaKey) return;
    ev.preventDefault();
    ev.stopPropagation();
    if (to >= 0 && to <= end && to !== from) put(from, to, true);
  });
  return list;
}
