// A list beside what is read from it: a vault's notes, a person's conversations (docs/frame.md R16). The list stays by
// the reader however long the text is: on a wide window it stands beside it, scrolling by itself, its search and buttons
// always at its top; on a narrow one it is folded under a button that stays at the window's top, and opens over the text,
// so that closing it — by picking from it, a press outside it, Esc — leaves the reader where they were. With it stay the
// two ends of the text: to its top, to its bottom. What is picked is read next, so the keys that scroll go to the text.

import { h, replace } from '/auth/static/site.js';
import { t } from './i18n';

export interface Beside {
  el: HTMLElement;
  /** Unfold it, where it is folded (a narrow window). */
  open(): void;
  /** Bring the row of what is open into view in the list, if it is not — or a row of it, to the list's top. The page
   * itself does not move. */
  show(row?: HTMLElement | null): void;
  /** What the folded list's button says besides its label: where in the list the reader is. */
  name(text: string): void;
}

/** `page` holds the list and the text (.beside); `list` is the part of `side` that scrolls. */
export function beside(page: HTMLElement, side: HTMLElement, list: HTMLElement, label: string, name = ''): Beside {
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
    if (on) show();
  }
  function show(row?: HTMLElement | null): void {
    const to = row ?? list.querySelector<HTMLElement>('li.current'), box = list.getBoundingClientRect();
    if (!to || !box.height) return;
    const at = (to.querySelector<HTMLElement>(':scope > a, :scope > details > summary') ?? to).getBoundingClientRect();
    if (row) list.scrollTop += at.top - box.top;
    else if (at.top < box.top || at.bottom > box.bottom) list.scrollTop += at.top - box.top - box.height / 3;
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
  return { el, open: () => set(true), show, name: say };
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
