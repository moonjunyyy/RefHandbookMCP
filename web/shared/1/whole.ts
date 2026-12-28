// Pictures as large as the window, one after another: the next comes by the arrows, the wheel, a finger's sweep or a mouse's own
// buttons, and a double press looks closer — as imgsort has it, so one hand knows every place that shows pictures (a file's
// page, show/pictures.ts; the photo folders, apps/photos).

import { empty, h, locale, svg } from '/auth/static/site.js';
import { size } from './filekind';
import { t } from './i18n';

/** A picture to show: its name, what names it to whoever opened this, and its size when that is known. */
export interface Pic { name: string; path: string; size?: number; said?: string }
/** What can be done to the picture that is open, beside taking it: a sign, a word, and the act (it is told how to shut the view). */
export interface Act { sign: string; label: string; run: (p: Pic, shut: () => void) => void }

export const icon = (d: string): SVGSVGElement => svg('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true', class: 'picture-sign' }, svg('path', { d }));
export const BACK = 'M15 5l-7 7 7 7', NEXT = 'M9 5l7 7-7 7';
const SHUT = 'M6 6l12 12M18 6L6 18', TAKE = 'M12 4v11M7 11l5 5 5-5M5 20h14';

export const unseen = (name: string): HTMLElement => empty(/\.hei[cf]$/i.test(name) ? t('이 브라우저는 HEIC 사진을 그리지 못합니다. 내려받아 여세요.') : t('이 그림을 읽지 못했습니다. 내려받아 여세요.'));

const CLOSER = 2.5, CLOSEST = 12, SWEEP = 48;

/** The pictures as large as the window, from the one at `start`: `raw` is where one's bytes are, `shut` is told which was open
 * last when it is another. */
export function whole(all: Pic[], start: number, { raw, shut, acts = [] }: { raw(path: string): string; shut?(path: string): void; acts?: Act[] }): void {
  let at = start, scale = 1, x = 0, y = 0;
  const img = h('img', { alt: '', draggable: 'false' });
  const stage = h('div', { class: 'whole-stage' }, img);
  const name = h('b'), about = h('span', { class: 'small' });
  const act = (d: string, label: string, run: () => void): HTMLButtonElement => h('button', { type: 'button', class: 'whole-act', 'aria-label': label, title: label, onclick: run }, icon(d));
  const back = act(BACK, t('이전 그림'), () => turn(-1)), next = act(NEXT, t('다음 그림'), () => turn(1));
  back.classList.add('back'); next.classList.add('next');
  const take = h('a', { class: 'whole-act', 'aria-label': t('내려받기'), title: t('내려받기'), download: '' }, icon(TAKE));
  const d = h('dialog', { class: 'whole', 'aria-label': t('크게 보기'), tabindex: '-1', autofocus: true }, stage,
    h('div', { class: 'whole-head' }, h('p', null, name, about), acts.map(a => act(a.sign, a.label, () => a.run(all[at], () => d.close()))), take, act(SHUT, t('닫기'), () => d.close())), back, next);

  /** The picture where it is: as large as it fits, or closer, and never off its own edge. */
  function put(smooth = false): void {
    const w = img.offsetWidth * scale, high = img.offsetHeight * scale;
    const over = (size: number, room: number, v: number): number => (size <= room ? 0 : Math.max(-(size - room) / 2, Math.min((size - room) / 2, v)));
    x = over(w, stage.clientWidth, x); y = over(high, stage.clientHeight, y);
    img.style.transition = smooth ? 'transform .18s' : '';
    img.style.transform = `translate(${x}px, ${y}px) scale(${scale})`;
    stage.classList.toggle('closer', scale > 1);
  }
  /** Closer or further, what is under (cx, cy) staying there. */
  function zoom(to: number, cx: number, cy: number, smooth = false): void {
    const r = stage.getBoundingClientRect(), px = cx - r.left - r.width / 2, py = cy - r.top - r.height / 2, now = Math.min(CLOSEST, Math.max(1, to));
    x = px - (px - x) * now / scale; y = py - (py - y) * now / scale; scale = now;
    put(smooth);
  }
  const middle = (): [number, number] => [innerWidth / 2, innerHeight / 2];

  function show(): void {
    const p = all[at];
    scale = 1; x = y = 0;
    stage.querySelector('.empty')?.remove();
    img.hidden = false;
    img.src = raw(p.path);
    img.alt = name.textContent = p.name;
    about.textContent = [all.length > 1 && `${at + 1} / ${all.length}`, p.said, p.size && size(p.size)].filter(Boolean).join(' · ');
    take.href = raw(p.path);
    take.download = p.name;
    back.hidden = at === 0; next.hidden = at === all.length - 1;
    put();
    for (const q of [all[at + 1], all[at - 1]]) if (q) new Image().src = raw(q.path);  // the ones a step away are there when asked for
  }
  function turn(by: number): void { if (all[at + by]) { at += by; show(); } }
  img.addEventListener('load', () => { about.textContent += ` · ${img.naturalWidth.toLocaleString(locale())} × ${img.naturalHeight.toLocaleString(locale())}`; });
  img.addEventListener('error', () => { img.hidden = true; stage.append(unseen(all[at].name)); });

  d.addEventListener('keydown', ev => {
    const keys: Record<string, () => void> = { ArrowLeft: () => turn(-1), ArrowRight: () => turn(1), ' ': () => turn(ev.shiftKey ? -1 : 1), '+': () => zoom(scale * 1.5, ...middle(), true), '=': () => zoom(scale * 1.5, ...middle(), true),
      '-': () => zoom(scale / 1.5, ...middle(), true), 0: () => zoom(1, ...middle(), true), i: () => d.classList.toggle('bare'), f: () => d.close() };
    const run = keys[ev.key.length === 1 ? ev.key.toLowerCase() : ev.key];
    if (!run || ev.ctrlKey || ev.metaKey || ev.altKey || (ev.key === ' ' && (ev.target as HTMLElement).closest('button, a'))) return;
    ev.preventDefault();
    run();
  });
  let turned = 0;  // a wheel's one turn is one step, however many events it makes
  stage.addEventListener('wheel', ev => {
    ev.preventDefault();
    if (ev.ctrlKey || ev.metaKey || scale > 1) { zoom(scale * Math.exp(-ev.deltaY / 300), ev.clientX, ev.clientY); return; }
    if (Date.now() - turned < 220 || Math.abs(ev.deltaY) + Math.abs(ev.deltaX) < 8) return;
    turned = Date.now();
    turn(ev.deltaY + ev.deltaX > 0 ? 1 : -1);
  }, { passive: false });
  d.addEventListener('mouseup', ev => { if (ev.button === 3 || ev.button === 4) { ev.preventDefault(); turn(ev.button === 3 ? -1 : 1); } });
  d.addEventListener('mousedown', ev => { if (ev.button === 3 || ev.button === 4) ev.preventDefault(); });

  // one pointer moves the picture, or sweeps to the next; two bring it closer; a press shows and hides the words, two presses look closer
  const down = new Map<number, { x: number; y: number }>();
  let from = { x: 0, y: 0, at: 0 }, apart = 0, moved = false, pressed = 0;
  stage.addEventListener('pointerdown', ev => {
    if (ev.button) return;
    stage.setPointerCapture(ev.pointerId);
    down.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
    if (down.size === 1) { from = { x: ev.clientX, y: ev.clientY, at: Date.now() }; moved = false; }
    const [a, b] = [...down.values()];
    apart = b ? Math.hypot(a.x - b.x, a.y - b.y) : 0;
  });
  stage.addEventListener('pointermove', ev => {
    const was = down.get(ev.pointerId);
    if (!was) return;
    down.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
    if (Math.hypot(ev.clientX - from.x, ev.clientY - from.y) > 6) moved = true;
    const [a, b] = [...down.values()];
    if (b) { const now = Math.hypot(a.x - b.x, a.y - b.y); if (apart) zoom(scale * now / apart, (a.x + b.x) / 2, (a.y + b.y) / 2); apart = now; moved = true; }
    else if (scale > 1) { x += ev.clientX - was.x; y += ev.clientY - was.y; put(); }
    else if (ev.pointerType !== 'mouse') img.style.transform = `translate(${ev.clientX - from.x}px, 0)`;
  });
  const up = (ev: PointerEvent): void => {
    if (!down.delete(ev.pointerId) || down.size) return;
    apart = 0;
    const dx = ev.clientX - from.x, dy = ev.clientY - from.y;
    if (ev.type === 'pointercancel') { put(); return; }
    if (scale === 1 && moved && ev.pointerType !== 'mouse') {
      if (Math.abs(dx) > SWEEP && Math.abs(dx) > Math.abs(dy) * 1.3 && all[at + (dx < 0 ? 1 : -1)]) turn(dx < 0 ? 1 : -1); else if (dy > 2 * SWEEP && dy > Math.abs(dx) * 1.3) d.close(); else put(true);
      return;
    }
    if (moved) return;
    window.clearTimeout(pressed);
    if (Date.now() - last < 300) { last = 0; zoom(scale > 1 ? 1 : CLOSER, ev.clientX, ev.clientY, true); return; }
    last = Date.now();
    pressed = window.setTimeout(() => d.classList.toggle('bare'), 300);
  };
  let last = 0;
  stage.addEventListener('pointerup', up);
  stage.addEventListener('pointercancel', up);
  const resized = (): void => put();
  window.addEventListener('resize', resized);
  d.addEventListener('close', () => { window.removeEventListener('resize', resized); window.clearTimeout(pressed); d.remove(); if (at !== start) shut?.(all[at].path); });
  document.body.append(d);
  show();
  d.showModal();
}
