// The pages of a document, one under another on a ground, as wide as the room gives: which page is read, a page to go to,
// larger and smaller. The site's own page scrolls, so a document reads as the rest of the site does. A page is drawn when
// it comes near and let go when it is far (`near`), so a book of hundreds costs what is looked at.

import { button, h, replace, stick } from '/auth/static/site.js';
import { t } from '../i18n';

export interface Reel {
  ground: HTMLElement;                          // where the pages' holder is put: it is not moved after (a frame that is moved is loaded anew, and empty)
  run(o: Pages): { to(page: number): void };    // the pages are there: the bar, the sizes
}

export interface Pages {
  pages: HTMLElement[];
  frame?: HTMLIFrameElement;                    // the frame they stand in, if they do (paper.ts)
  wide: number;                                 // a page's width at its own size, in px
  most?: number;                                // the width it grows to at most by itself (900: a sheet of paper; slides more)
  apply(scale: number): void;                   // the pages at this scale
  near?(page: number, on: boolean): void;       // it is within reach of the window, or no more
}

const STEP = 1.25, SMALLEST = .25, LARGEST = 6;
const REACH = 1.5;  // windows above and below the one that is seen

export function reel(host: HTMLElement): Reel {
  const ground = h('div', { class: 'doc-ground' }), bar = stick(h('div', { class: 'doc-bar' })), el = h('div', { class: 'doc' }, bar, ground);
  host.append(el);
  return { ground, run: o => { for (const x of [...host.children]) if (x !== el) x.remove(); return run(o, el, bar, ground); } };
}

function run(o: Pages, el: HTMLElement, bar: HTMLElement, ground: HTMLElement): { to(page: number): void } {
  const n = o.pages.length;
  const which = h('input', { type: 'number', min: 1, max: n, value: 1, 'aria-label': t('쪽') });
  const percent = button('100%', () => zoomTo(1), 'secondary');
  percent.title = t('처음 크기로');
  replace(bar, n > 1 && h('label', { class: 'doc-page' }, which, ` / ${n}`),
    h('div', { class: 'doc-zoom' }, sign('−', t('작게'), () => zoomTo(zoom / STEP)), percent, sign('+', t('크게'), () => zoomTo(zoom * STEP))));

  function sign(word: string, label: string, run: () => void): HTMLButtonElement {
    const b = button(word, run, 'secondary');
    b.setAttribute('aria-label', label);
    b.title = label;
    return b;
  }

  let zoom = 1, scale = 0, at = 0;
  const reached = new Set<number>();
  const boxOf = (i: number): { top: number; bottom: number } => {
    const r = o.pages[i].getBoundingClientRect(), off = o.frame ? o.frame.getBoundingClientRect().top : 0;
    return { top: r.top + off, bottom: r.bottom + off };
  };

  function fit(): void {
    const css = getComputedStyle(ground), room = ground.clientWidth - parseFloat(css.paddingLeft) - parseFloat(css.paddingRight);
    if (room <= 0) return;
    const next = Math.min(LARGEST, Math.max(SMALLEST, Math.min(room, Math.max(o.wide, o.most ?? 900)) / o.wide * zoom));
    if (Math.abs(next - scale) < .001) return;
    const before = scale && boxOf(at), deep = before ? (line() - before.top) / Math.max(1, before.bottom - before.top) : 0;
    scale = next;
    o.apply(scale);
    percent.textContent = `${Math.round(scale * 100)}%`;
    if (before && before.top < line()) { const now = boxOf(at); window.scrollBy(0, now.top + deep * (now.bottom - now.top) - line()); }  // what was read stays where it was
    look();
  }
  function zoomTo(z: number): void { zoom = Math.min(8, Math.max(.3, z)); fit(); }

  /** Where the eye is: a third down the window. */
  const line = (): number => innerHeight / 3;
  function look(): void {
    let now = at;
    for (let i = 0; i < n; i++) {
      const b = boxOf(i);
      if (b.top <= line()) now = i;
      const on = b.bottom > -REACH * innerHeight && b.top < (1 + REACH) * innerHeight;
      if (on !== reached.has(i)) { if (on) reached.add(i); else reached.delete(i); o.near?.(i, on); }
      else if (!on && b.top > 0) break;  // the rest is further down
    }
    if (at !== now) at = now;
    if (document.activeElement !== which) which.value = String(at + 1);
  }
  let asked = 0;
  const soon = (): void => { if (!asked) asked = requestAnimationFrame(() => { asked = 0; if (el.isConnected) look(); else stop(); }); };
  const wide = new ResizeObserver(() => { if (el.isConnected) { fit(); soon(); } });
  function stop(): void { window.removeEventListener('scroll', soon); wide.disconnect(); }
  window.addEventListener('scroll', soon, { passive: true });
  wide.observe(ground);

  const to = (page: number): void => {
    const i = Math.min(n - 1, Math.max(0, page)), head = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--head-h')) || 0;
    window.scrollBy(0, boxOf(i).top - head - bar.offsetHeight - 12);
  };
  which.addEventListener('change', () => { const p = Number(which.value); if (p) to(p - 1); });
  which.addEventListener('keydown', ev => { if (ev.key === 'Enter') { ev.preventDefault(); which.blur(); } });
  requestAnimationFrame(() => { fit(); look(); });
  return { to };
}
