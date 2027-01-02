// Pictures as large as the window, one after another: the next comes by the arrows, the wheel, a finger's sweep or a mouse's own
// buttons, and a double press looks closer — as imgsort has it, so one hand knows every place that shows pictures (a file's
// page, show/pictures.ts; the photo folders, apps/photos).

import { empty, h, late, locale, svg } from '/auth/static/site.js';
import { size } from './filekind';
import type { Fined } from './fineset';
import { hold } from './hold';
import { t } from './i18n';

/** A picture to show: its name, what names it to whoever opened this, and its size when that is known. `small`: a small one of it,
 * shown as large as it will be (`width`, `height`) until it is there. */
export interface Pic { name: string; path: string; size?: number; said?: string; width?: number; height?: number; small?: string }
/** What can be done to the picture that is open, beside taking it: a sign, a word, a key, and the act (it is told how to shut the view, and how to
 * go on to the next one, or shut it after the last). `spare`: it is in the picture's menu too, and gives way where all of them are more than a line. */
export interface Act { sign: string; label: string; key?: string; spare?: boolean; run: (p: Pic, shut: () => void, next: () => void) => void }

export const icon = (d: string): SVGSVGElement => svg('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true', class: 'picture-sign' }, svg('path', { d }));
export const BACK = 'M15 5l-7 7 7 7', NEXT = 'M9 5l7 7-7 7';
export const FULL = 'M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5';
/** All of the screen for what is in a view (a dialog itself may not have it), or the window again. */
export const filled = (el: HTMLElement): void => void (document.fullscreenElement ? document.exitFullscreen() : el.requestFullscreen());
const SHUT = 'M6 6l12 12M18 6L6 18';
export const TAKE = 'M12 4v11M7 11l5 5 5-5M5 20h14';
export const FINE = 'M12 4a8 8 0 1 0 0 16a8 8 0 1 0 0-16M12 4v16M12 8h6.9M12 12h8M12 16h6.9';
/** Whether pictures are seen otherwise than they are on this device (fine.ts `keep`): what does that is brought at once then, and else only when it is asked for. */
export const isFined = (what: string): boolean => { try { return !!localStorage.getItem(`fine:${what}`); } catch { return false; } };

export const unseen = (name: string): HTMLElement => empty(/\.hei[cf]$/i.test(name) ? t('이 브라우저는 HEIC 사진을 그리지 못합니다. 내려받아 여세요.') : t('이 그림을 읽지 못했습니다. 내려받아 여세요.'));

/** The pictures as large as the window, from the one at `start`: `raw` is where one's bytes are, `shut` is told which was open
 * last when it is another. */
export function whole(all: Pic[], start: number, { raw, shut, acts = [] }: { raw(path: string): string; shut?(path: string): void; acts?: Act[] }): void {
  let at = start;
  const img = h('img', { alt: '', draggable: 'false' }), coming = new Image();
  const stage = h('div', { class: 'whole-stage' }, img);
  const name = h('b'), about = h('span', { class: 'small' });
  const act = (d: string, label: string, run: () => void): HTMLButtonElement => h('button', { type: 'button', class: 'whole-act', 'aria-label': label, title: label, onclick: run }, icon(d));
  const back = act(BACK, t('이전 그림'), () => turn(-1)), next = act(NEXT, t('다음 그림'), () => turn(1));
  back.classList.add('back'); next.classList.add('next');
  const take = h('a', { class: 'whole-act', 'aria-label': t('내려받기'), title: t('내려받기'), download: '' }, icon(TAKE));
  let fine: Fined | null = null, beside: HTMLImageElement[] = [];
  const finer = act(FINE, t('보기 다듬기'), () => void set(!fine?.shown()));
  finer.setAttribute('aria-expanded', 'false');
  /** How the pictures are to look: brought when it is asked for, or was asked for the last time. */
  async function set(on: boolean): Promise<void> {
    if (!fine) {
      const { fined } = await late(() => import('./fineset'));
      if (!d.isConnected) return;
      fine ??= fined(stage, 'picture', () => [{ img }], () => (img.hidden ? null : { img, name: all[at].name }), now => finer.setAttribute('aria-expanded', String(now)),
        () => beside.map(q => ({ img: q, width: q.naturalWidth * Math.min(1, stage.clientWidth / (q.naturalWidth || 1), stage.clientHeight / (q.naturalHeight || 1)) })));
      if (!fine.el.isConnected) all_.append(fine.el);
    }
    fine.show(on);
    if (!on) d.focus();
  }
  const shutIt = (): void => d.close(), on = (): void => { if (!turn(1) && !turn(-1)) d.close(); };
  const all_ = h('div', { class: 'whole-room' }, stage,
    h('div', { class: 'whole-head' }, h('p', null, name, about), finer, acts.map(a => { const el = act(a.sign, a.key ? `${a.label} (${a.key.toUpperCase()})` : a.label, () => a.run(all[at], shutIt, on)); el.classList.toggle('spare', !!a.spare); return el; }), take,
      document.fullscreenEnabled && act(FULL, t('전체 화면 (F)'), () => filled(all_)), act(SHUT, t('닫기'), shutIt)), back, next);
  const d = h('dialog', { class: 'whole', 'aria-label': t('크게 보기'), tabindex: '-1', autofocus: true }, all_);

  const held = hold(stage, img, { side: turn, step: turn, drop: () => d.close(), press: () => { if (fine?.shown()) void set(false); else d.classList.toggle('bare'); }, moved: ms => fine?.again(ms) });

  function show(): void {
    const p = all[at];
    stage.querySelector('.empty')?.remove();
    img.hidden = false;
    coming.removeAttribute('src');  // one that is on its way still is not waited for
    const { width: w = 0, height: high = 0 } = p, k = Math.min(1, stage.clientWidth / w, stage.clientHeight / high);
    if (p.small && w && high && Math.max(w, high) <= 8 * Math.min(w, high) && k > 0) {  // of a longer one the small picture is a part
      img.style.width = `${w * k}px`; img.style.height = `${high * k}px`;
      img.src = p.small;
      coming.src = raw(p.path);
    } else { unsized(); img.src = raw(p.path); }
    img.alt = name.textContent = p.name;
    about.textContent = [all.length > 1 && `${at + 1} / ${all.length}`, p.said, p.size && size(p.size)].filter(Boolean).join(' · ');
    take.href = raw(p.path);
    take.download = p.name;
    back.hidden = at === 0; next.hidden = at === all.length - 1;
    held.fit();
  }
  const unsized = (): void => { img.style.width = img.style.height = ''; };
  function turn(by: number): boolean { if (!all[at + by]) return false; at += by; show(); return true; }
  coming.addEventListener('load', () => { img.src = coming.src; unsized(); });  // it is here: the small one goes
  img.addEventListener('load', () => {
    fine?.again();
    if (img.src === all[at].small) return;
    about.textContent += ` · ${img.naturalWidth.toLocaleString(locale())} × ${img.naturalHeight.toLocaleString(locale())}`;
    beside = [all[at + 1], all[at - 1]].filter(Boolean).map(q => { const one = new Image(); one.addEventListener('load', () => fine?.again()); one.src = raw(q.path); return one; });  // the ones a step away are there when asked for
  });
  const wrong = (): void => { img.hidden = true; stage.append(unseen(all[at].name)); };
  img.addEventListener('error', wrong);
  coming.addEventListener('error', () => { if (coming.hasAttribute('src')) wrong(); });

  d.addEventListener('cancel', ev => { if (fine?.shown()) { ev.preventDefault(); void set(false); } });  // a phone's way back takes away what lies on top, as Esc does
  d.addEventListener('keydown', ev => {
    if ((ev.target as HTMLElement).closest('.room-sheet')) return;
    const keys: Record<string, () => unknown> = { ArrowLeft: () => turn(-1), ArrowRight: () => turn(1), ' ': () => turn(ev.shiftKey ? -1 : 1), '+': () => held.closer(1.5), '=': () => held.closer(1.5),
      '-': () => held.closer(1 / 1.5), 0: () => held.fit(), i: () => d.classList.toggle('bare'), f: () => document.fullscreenEnabled && filled(all_),
      ...Object.fromEntries(acts.filter(a => a.key).map(a => [a.key!, () => a.run(all[at], shutIt, on)])) };
    const run = keys[ev.key.length === 1 ? ev.key.toLowerCase() : ev.key];
    if (!run || ev.ctrlKey || ev.metaKey || ev.altKey || (ev.key === ' ' && (ev.target as HTMLElement).closest('button, a'))) return;
    ev.preventDefault();
    run();
  });
  d.addEventListener('mouseup', ev => { if (ev.button === 3 || ev.button === 4) { ev.preventDefault(); turn(ev.button === 3 ? -1 : 1); } });
  d.addEventListener('mousedown', ev => { if (ev.button === 3 || ev.button === 4) ev.preventDefault(); });

  d.addEventListener('close', () => { held.off(); fine?.off(); d.remove(); if (at !== start) shut?.(all[at].path); });
  document.body.append(d);
  d.showModal();
  show();  // it has its size now
  if (isFined('picture')) void set(false);
}
