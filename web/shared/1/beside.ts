// A list beside what is read from it: a vault's notes, a person's conversations (docs/frame.md R16). The list stays by
// the reader however long the text is: on a wide window it stands beside it, scrolling by itself, its search and buttons
// always at its top; on a narrow one it is folded under a button that stays at the window's top, and opens over the text,
// so that closing it — by picking from it, a press outside it, Esc — leaves the reader where they were. With it stay the
// two ends of the text: to its top, to its bottom. What is picked is read next, so the keys that scroll go to the text.
// The list stays where the person scrolled it, whatever is read beside it and however often the page is drawn anew: it moves by
// itself only when something else was opened whose row is out of sight, never as one comes back (docs/frame.md §1.7 R37).

import { h, keeps, lately, replace, stood } from '/auth/static/site.js';
import { t } from './i18n';

export interface Beside {
  el: HTMLElement;
  /** Unfold it, where it is folded (a narrow window). */
  open(): void;
  /** What is open may be another now: its row is brought into view in the list, if it is not — or a row of it, to the list's top. The
   * page itself does not move, and neither does the list while the same is open. */
  show(row?: HTMLElement | null): void;
  /** Another list stands in its place (`to`: which; '' the whole one): each of them keeps how far it was scrolled. */
  turn(to: string, draw: () => void): void;
  /** What the folded list's button says besides its label: where in the list the reader is. */
  name(text: string): void;
}

/** `page` holds the list and the text (.beside); `list` is the part of `side` that scrolls. `key`: what list it is, by which it is known
 * again when the page is drawn anew. */
export function beside(page: HTMLElement, side: HTMLElement, list: HTMLElement, label: string, name = '', key = ''): Beside {
  const where = h('span', { class: 'beside-name' });
  const toggle = h('button', { type: 'button', class: 'secondary beside-toggle', 'aria-expanded': 'false', onclick: () => set(!page.classList.contains('side-open')) },
    h('span', { 'aria-hidden': 'true' }, '☰'), ' ', label, where);
  const el = h('div', { class: 'beside-rail' }, h('div', { class: 'beside-bar' }, toggle, ends()), side);
  side.classList.add('beside-side');
  list.classList.add('beside-list');
  page.classList.add('beside');
  say(name);

  function say(text: string): void { replace(where, text && [' · ', text]); }
  function set(on: boolean): void {
    page.classList.toggle('side-open', on);
    toggle.setAttribute('aria-expanded', String(on));
    if (on) { want ??= tops.get(which) ?? null; show(); }
  }
  const of = `list ${key}`, tops = new Map<string, number>(), came = key ? stood(of) : null;
  let which = '', turned = false, open_: string | null | undefined, back = came !== null;  // `back`: one has come back, and the list is where it was
  let follows = false;  // the row of what was opened is to be in sight, however high the list is, until the person scrolls it
  let want: number | null = key ? Number(came ?? lately(of)) || null : null;           // how far it is to be, once it is long enough
  const seen = (): boolean => list.clientHeight > 0;
  /** As far as it was; a list that fills by and by, once it is there. */
  function put(): void {
    if (want === null || !seen()) return;
    list.scrollTop = want;
    if (Math.abs(list.scrollTop - want) < 2) { tops.set(which, want); want = null; }
  }
  const fills = new MutationObserver(() => { if (want === null) fills.disconnect(); else put(); });
  if (want !== null) fills.observe(list, { childList: true, subtree: true });
  // it has more or less of the window as the page is scrolled: what it cannot stand at for as long as that is comes back after
  new ResizeObserver(() => { if (follows) { bring(); return; } const was = tops.get(which) ?? 0; if (want === null && seen() && list.scrollTop < was - 1) want = was; put(); }).observe(list);
  for (const what of ['wheel', 'touchmove', 'pointerdown', 'keydown']) list.addEventListener(what, () => { want = null; follows = false; }, { passive: true });
  list.addEventListener('scroll', () => { if (want === null && seen()) tops.set(which, list.scrollTop); }, { passive: true });
  if (key) keeps(of, () => want ?? tops.get(which) ?? 0);

  function turn(to: string, draw: () => void): void {
    if (to === which || !turned) { which = to; turned = true; draw(); return; }
    if (seen()) tops.set(which, list.scrollTop);
    which = to; want = tops.get(to) ?? 0; follows = false;
    draw(); put();
  }
  /** A row into sight where it is not, a third of the way down; `top`: to the top of the list. */
  function bring(to = list.querySelector<HTMLElement>('li.current'), top = false): void {
    const at = to?.querySelector<HTMLElement>(':scope > a, :scope > details > summary') ?? to;
    if (!at || !seen()) return;
    const box = list.getBoundingClientRect(), line = at.getBoundingClientRect();
    if (!top && line.top >= box.top && line.bottom <= box.bottom) return;
    want = null;
    list.scrollTop += line.top - box.top - (top ? 0 : box.height / 3);
    tops.set(which, list.scrollTop);
  }
  function show(row?: HTMLElement | null): void {
    if (!seen()) return;
    if (row) { follows = false; bring(row, true); return; }
    const to = list.querySelector('li.current'), name = to && (to.querySelector('a[href]')?.getAttribute('href') ?? to.textContent);
    put();
    if (name === open_) return;
    open_ = name;
    if (back) { back = false; return; }
    follows = true;
    bring();
  }
  page.addEventListener('click', ev => {
    const to = ev.target as Element, picked = side.contains(to) && to.closest('a[href]');
    if (page.classList.contains('side-open') && (!el.contains(to) || picked)) set(false);
    if (!picked || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;
    const text = [...page.children].find((c): c is HTMLElement => c !== el && c instanceof HTMLElement);
    if (!text) return;
    if (!text.hasAttribute('tabindex')) text.tabIndex = -1;
    text.focus({ preventScroll: true });  // else Home, End and the arrows would go on moving the list
  });
  page.addEventListener('keydown', ev => {
    if (ev.key !== 'Escape' || !page.classList.contains('side-open')) return;
    ev.stopPropagation();
    set(false);
    toggle.focus();
  });
  return { el, open: () => set(true), show, turn, name: say };
}

/** What stands over the list and the text on their page — its name, its pages — leaves the list that much less of the window, for
 * as long as it is in sight (`--over`): else a long list beside a short text makes a page that scrolls. */
function under(box: HTMLElement): void {
  const rail = box.closest<HTMLElement>('.beside-rail'), page = rail?.parentElement, main = page?.closest('main');
  if (!rail || !page || !main) return;
  const from = main.getBoundingClientRect().top + Number.parseFloat(getComputedStyle(main).paddingTop), stays = Number.parseFloat(getComputedStyle(rail).top) || 0;
  rail.style.setProperty('--over', `${Math.max(0, Math.round(page.getBoundingClientRect().top - Math.max(from, stays)))}px`);
}

/** To the top and to the bottom of the page: what the Home and End keys do, for whoever has none at hand. The one the
 * reader is at says so; a page that does not scroll shows neither. */
function ends(): HTMLElement {
  const root = document.documentElement;
  const to = (sign: string, word: string, y: () => number) => h('button', { type: 'button', class: 'secondary beside-end', 'aria-label': word, title: word, onclick: () => window.scrollTo(0, y()) },
    h('span', { 'aria-hidden': 'true' }, sign), h('span', { class: 'beside-word' }, word));
  const up = to('↑', t('맨 위'), () => 0), down = to('↓', t('맨 아래'), () => root.scrollHeight);
  const box = h('div', { class: 'beside-ends' }, up, down);
  const left = new AbortController();
  let shown = false;
  const at = (): void => {
    if (!box.isConnected) { if (shown) { left.abort(); size.disconnect(); } return; }  // the page was left
    shown = true;
    under(box);
    const end = root.scrollHeight - window.innerHeight;
    box.hidden = end < 2;
    up.setAttribute('aria-disabled', String(window.scrollY < 2));
    down.setAttribute('aria-disabled', String(window.scrollY > end - 2));
  };
  const size = new ResizeObserver(at);
  size.observe(document.body);
  window.addEventListener('scroll', at, { passive: true, signal: left.signal });
  return box;
}
