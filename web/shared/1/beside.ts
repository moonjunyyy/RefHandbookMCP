// A list beside what is read from it: a vault's notes, a person's conversations (docs/frame.md R16). The list stays by
// the reader however long the text is: on a wide window it stands beside it, scrolling by itself, its search and buttons
// always at its top; on a narrow one it is folded under a button that stays at the window's top, and opens over the text,
// so that closing it — by picking from it, a press outside it, Esc — leaves the reader where they were.

import { h } from '/auth/static/site.js';

export interface Beside {
  el: HTMLElement;
  /** Unfold it, where it is folded (a narrow window). */
  open(): void;
  /** Bring the row of what is open into view in the list, if it is not; the page itself does not move. */
  show(): void;
}

/** `page` holds the list and the text (.beside); `list` is the part of `side` that scrolls. */
export function beside(page: HTMLElement, side: HTMLElement, list: HTMLElement, label: string, name = ''): Beside {
  const toggle = h('button', { type: 'button', class: 'secondary beside-toggle', 'aria-expanded': 'false', onclick: () => set(!page.classList.contains('side-open')) },
    h('span', { 'aria-hidden': 'true' }, '☰'), ' ', label, name && h('span', { class: 'beside-name' }, ' · ', name));
  const el = h('div', { class: 'beside-rail' }, toggle, side);
  side.classList.add('beside-side');
  list.classList.add('beside-list');
  page.classList.add('beside');

  function set(on: boolean): void {
    page.classList.toggle('side-open', on);
    toggle.setAttribute('aria-expanded', String(on));
    if (on) show();
  }
  function show(): void {
    const row = list.querySelector<HTMLElement>('li.current'), box = list.getBoundingClientRect();
    if (!row || !box.height) return;
    const at = (row.querySelector<HTMLElement>(':scope > a, :scope > details > summary') ?? row).getBoundingClientRect();
    if (at.top < box.top || at.bottom > box.bottom) list.scrollTop += at.top - box.top - box.height / 3;
  }
  page.addEventListener('click', ev => {
    const to = ev.target as Element;
    if (page.classList.contains('side-open') && (!el.contains(to) || (side.contains(to) && to.closest('a[href]')))) set(false);
  });
  page.addEventListener('keydown', ev => {
    if (ev.key !== 'Escape' || !page.classList.contains('side-open')) return;
    ev.stopPropagation();
    set(false);
    toggle.focus();
  });
  return { el, open: () => set(true), show };
}
