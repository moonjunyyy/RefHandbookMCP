// Pictures as large as the window, one after another: the next comes by the arrows, the wheel, a finger's sweep or a mouse's own
// buttons, and a double press looks closer — as imgsort has it, so one hand knows every place that shows pictures (a file's
// page, show/pictures.ts; the photo folders, apps/photos).

import { empty, h, locale, svg } from '/auth/static/site.js';
import { size } from './filekind';
import { hold } from './hold';
import { t } from './i18n';

/** A picture to show: its name, what names it to whoever opened this, and its size when that is known. */
export interface Pic { name: string; path: string; size?: number; said?: string }
/** What can be done to the picture that is open, beside taking it: a sign, a word, and the act (it is told how to shut the view). */
export interface Act { sign: string; label: string; run: (p: Pic, shut: () => void) => void }

export const icon = (d: string): SVGSVGElement => svg('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true', class: 'picture-sign' }, svg('path', { d }));
export const BACK = 'M15 5l-7 7 7 7', NEXT = 'M9 5l7 7-7 7';
const SHUT = 'M6 6l12 12M18 6L6 18', TAKE = 'M12 4v11M7 11l5 5 5-5M5 20h14';

export const unseen = (name: string): HTMLElement => empty(/\.hei[cf]$/i.test(name) ? t('이 브라우저는 HEIC 사진을 그리지 못합니다. 내려받아 여세요.') : t('이 그림을 읽지 못했습니다. 내려받아 여세요.'));

/** The pictures as large as the window, from the one at `start`: `raw` is where one's bytes are, `shut` is told which was open
 * last when it is another. */
export function whole(all: Pic[], start: number, { raw, shut, acts = [] }: { raw(path: string): string; shut?(path: string): void; acts?: Act[] }): void {
  let at = start;
  const img = h('img', { alt: '', draggable: 'false' });
  const stage = h('div', { class: 'whole-stage' }, img);
  const name = h('b'), about = h('span', { class: 'small' });
  const act = (d: string, label: string, run: () => void): HTMLButtonElement => h('button', { type: 'button', class: 'whole-act', 'aria-label': label, title: label, onclick: run }, icon(d));
  const back = act(BACK, t('이전 그림'), () => turn(-1)), next = act(NEXT, t('다음 그림'), () => turn(1));
  back.classList.add('back'); next.classList.add('next');
  const take = h('a', { class: 'whole-act', 'aria-label': t('내려받기'), title: t('내려받기'), download: '' }, icon(TAKE));
  const d = h('dialog', { class: 'whole', 'aria-label': t('크게 보기'), tabindex: '-1', autofocus: true }, stage,
    h('div', { class: 'whole-head' }, h('p', null, name, about), acts.map(a => act(a.sign, a.label, () => a.run(all[at], () => d.close()))), take, act(SHUT, t('닫기'), () => d.close())), back, next);

  const held = hold(stage, img, { side: turn, step: turn, drop: () => d.close(), press: () => d.classList.toggle('bare') });

  function show(): void {
    const p = all[at];
    stage.querySelector('.empty')?.remove();
    img.hidden = false;
    img.src = raw(p.path);
    img.alt = name.textContent = p.name;
    about.textContent = [all.length > 1 && `${at + 1} / ${all.length}`, p.said, p.size && size(p.size)].filter(Boolean).join(' · ');
    take.href = raw(p.path);
    take.download = p.name;
    back.hidden = at === 0; next.hidden = at === all.length - 1;
    held.fit();
    for (const q of [all[at + 1], all[at - 1]]) if (q) new Image().src = raw(q.path);  // the ones a step away are there when asked for
  }
  function turn(by: number): boolean { if (!all[at + by]) return false; at += by; show(); return true; }
  img.addEventListener('load', () => { about.textContent += ` · ${img.naturalWidth.toLocaleString(locale())} × ${img.naturalHeight.toLocaleString(locale())}`; });
  img.addEventListener('error', () => { img.hidden = true; stage.append(unseen(all[at].name)); });

  d.addEventListener('keydown', ev => {
    const keys: Record<string, () => unknown> = { ArrowLeft: () => turn(-1), ArrowRight: () => turn(1), ' ': () => turn(ev.shiftKey ? -1 : 1), '+': () => held.closer(1.5), '=': () => held.closer(1.5),
      '-': () => held.closer(1 / 1.5), 0: () => held.fit(), i: () => d.classList.toggle('bare'), f: () => d.close() };
    const run = keys[ev.key.length === 1 ? ev.key.toLowerCase() : ev.key];
    if (!run || ev.ctrlKey || ev.metaKey || ev.altKey || (ev.key === ' ' && (ev.target as HTMLElement).closest('button, a'))) return;
    ev.preventDefault();
    run();
  });
  d.addEventListener('mouseup', ev => { if (ev.button === 3 || ev.button === 4) { ev.preventDefault(); turn(ev.button === 3 ? -1 : 1); } });
  d.addEventListener('mousedown', ev => { if (ev.button === 3 || ev.button === 4) ev.preventDefault(); });

  d.addEventListener('close', () => { held.off(); d.remove(); if (at !== start) shut?.(all[at].path); });
  document.body.append(d);
  show();
  d.showModal();
}
