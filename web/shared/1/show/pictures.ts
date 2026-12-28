// A picture, and the pictures beside it in the folder: on the page whole, a press away as large as the window. There the
// next comes by the arrows, the wheel, a finger's sweep or a mouse's own buttons, and a double press looks closer — as
// imgsort has it, so one hand knows both.

import { empty, h, locale, replace, svg } from '/auth/static/site.js';
import type { Json } from '/auth/static/site.js';
import { inside, parentOf } from '../explorer';
import { size } from '../filekind';
import { t } from '../i18n';
import { viewOf } from '../viewer';
import type { Draw, Shown } from '../viewer';

const icon = (d: string): SVGSVGElement => svg('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true', class: 'picture-sign' }, svg('path', { d }));
const BACK = 'M15 5l-7 7 7 7', NEXT = 'M9 5l7 7-7 7', LARGE = 'M9 4H4v5M15 4h5v5M9 20H4v-5M15 20h5v-5', SHUT = 'M6 6l12 12M18 6L6 18', TAKE = 'M12 4v11M7 11l5 5 5-5M5 20h14';

const unseen = (name: string): HTMLElement => empty(/\.hei[cf]$/i.test(name) ? t('이 브라우저는 HEIC 사진을 그리지 못합니다. 내려받아 여세요.') : t('이 그림을 읽지 못했습니다. 내려받아 여세요.'));

export const draw: Draw = async (host, file) => {
  const dir = parentOf(file.path);
  const all = (await file.beside().catch(() => [] as Json[])).filter(e => e.kind === 'file' && viewOf(e.name) === 'picture').map(e => ({ name: e.name as string, path: inside(dir, e.name), size: e.size as number }));
  if (!all.some(p => p.path === file.path)) all.push({ name: file.name, path: file.path, size: file.size });  // a hidden one, opened by its address
  const at = all.findIndex(p => p.path === file.path);
  const img = h('img', { src: file.raw(), alt: file.name, draggable: 'false' });
  const stage = h('div', { class: 'picture-stage' }, img);
  const said = h('span', { class: 'picture-size' });
  img.addEventListener('load', () => { said.textContent = `${img.naturalWidth.toLocaleString(locale())} × ${img.naturalHeight.toLocaleString(locale())}`; });
  img.addEventListener('error', () => { replace(stage, unseen(file.name)); });
  const large = (): void => whole(all, at, file);
  img.addEventListener('click', large);
  const step = (by: number, d: string, label: string): HTMLElement | null => {
    const to = all[at + by];
    if (!to) return null;
    const b = h('button', { type: 'button', class: `picture-step ${by < 0 ? 'back' : 'next'}`, 'aria-label': label, title: `${label}: ${to.name}`, onclick: () => file.open(to.path) }, icon(d));
    return b;
  };
  const full = h('button', { type: 'button', class: 'secondary', onclick: large }, icon(LARGE), t('크게 보기'));
  replace(host, h('div', { class: 'doc-bar picture-bar' }, h('span', { class: 'small muted' }, all.length > 1 && `${at + 1} / ${all.length} · `, said), full),
    h('div', { class: 'picture' }, stage, step(-1, BACK, t('이전 그림')), step(1, NEXT, t('다음 그림'))));
  // the arrows where nothing else takes them; F for the whole window
  const keys = (ev: KeyboardEvent): void => {
    if (!host.isConnected) { document.removeEventListener('keydown', keys); return; }
    if (ev.defaultPrevented || ev.altKey || ev.ctrlKey || ev.metaKey || document.querySelector('dialog[open], .menu') || (ev.target as HTMLElement).closest?.('input, textarea, select')) return;
    const to = ev.key === 'ArrowLeft' ? all[at - 1] : ev.key === 'ArrowRight' ? all[at + 1] : null;
    if (to) { ev.preventDefault(); file.open(to.path); } else if (ev.key.toLowerCase() === 'f') large();
  };
  document.addEventListener('keydown', keys);
};

const CLOSER = 2.5, CLOSEST = 12, SWEEP = 48;

/** The pictures as large as the window, from the one at `start`. Shut on another, the page goes to that one. */
function whole(all: { name: string; path: string; size: number }[], start: number, file: Shown): void {
  let at = start, scale = 1, x = 0, y = 0;
  const img = h('img', { alt: '', draggable: 'false' });
  const stage = h('div', { class: 'whole-stage' }, img);
  const name = h('b'), about = h('span', { class: 'small' });
  const act = (d: string, label: string, run: () => void): HTMLButtonElement => h('button', { type: 'button', class: 'whole-act', 'aria-label': label, title: label, onclick: run }, icon(d));
  const back = act(BACK, t('이전 그림'), () => turn(-1)), next = act(NEXT, t('다음 그림'), () => turn(1));
  back.classList.add('back'); next.classList.add('next');
  const take = h('a', { class: 'whole-act', 'aria-label': t('내려받기'), title: t('내려받기'), download: '' }, icon(TAKE));
  const d = h('dialog', { class: 'whole', 'aria-label': t('크게 보기'), tabindex: '-1', autofocus: true }, stage,
    h('div', { class: 'whole-head' }, h('p', null, name, about), take, act(SHUT, t('닫기'), () => d.close())), back, next);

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
    img.src = file.raw(p.path);
    img.alt = name.textContent = p.name;
    about.textContent = [all.length > 1 && `${at + 1} / ${all.length}`, size(p.size)].filter(Boolean).join(' · ');
    take.href = file.raw(p.path);
    take.download = p.name;
    back.hidden = at === 0; next.hidden = at === all.length - 1;
    put();
    for (const q of [all[at + 1], all[at - 1]]) if (q) new Image().src = file.raw(q.path);  // the ones a step away are there when asked for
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
  d.addEventListener('close', () => { window.removeEventListener('resize', resized); window.clearTimeout(pressed); d.remove(); if (at !== start) file.open(all[at].path); });
  document.body.append(d);
  show();
  d.showModal();
}
