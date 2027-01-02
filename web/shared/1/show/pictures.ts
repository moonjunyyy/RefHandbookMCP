// A picture, and the pictures beside it in the folder: on the page whole, a press away as large as the window (whole.ts).

import { h, locale, replace, stick } from '/auth/static/site.js';
import type { Json } from '/auth/static/site.js';
import { inside, parentOf } from '../explorer';
import { t } from '../i18n';
import { viewOf } from '../viewer';
import type { Draw } from '../viewer';
import { BACK, NEXT, icon, unseen, whole } from '../whole';

const LARGE = 'M9 4H4v5M15 4h5v5M9 20H4v-5M15 20h5v-5';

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
  const large = (): void => whole(all, at, { raw: p => file.raw(p), shut: p => file.open(p) });
  img.addEventListener('click', large);
  const step = (by: number, d: string, label: string): HTMLElement | null => {
    const to = all[at + by];
    if (!to) return null;
    const b = h('button', { type: 'button', class: `picture-step ${by < 0 ? 'back' : 'next'}`, 'aria-label': label, title: `${label}: ${to.name}`, onclick: () => file.open(to.path) }, icon(d));
    return b;
  };
  const full = h('button', { type: 'button', class: 'secondary', onclick: large }, icon(LARGE), t('크게 보기'));
  replace(host, stick(h('div', { class: 'doc-bar picture-bar' }, h('span', { class: 'small muted' }, all.length > 1 && `${at + 1} / ${all.length} · `, said), full)),  // R41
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
