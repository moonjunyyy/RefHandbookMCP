// How near a place is to where it holds no more, on every page that has to do with it: the one file view (folder.ts), and the pages
// of an app that keeps things there. The service says it with the place (portal/filecore.py `room`): {size, limit, full: '' | near |
// over}, and `busy` while a new measure is on its way: the last one stands until that is there. What the limit is, and what comes of
// going over it, is the app's to say (`notes`).

import { h, meter, replace } from '/auth/static/site.js';
import type { Child, Json } from '/auth/static/site.js';
import { t } from './i18n';
import { size } from './filekind';

/** A meter in the color of what it says: near its end, over it. */
export function toned(m: HTMLElement, full: string): HTMLElement {
  if (full) m.dataset.tone = full === 'over' ? 'bad' : 'warn';
  return m;
}

export interface Room {
  name: string;                          // the place, as its page calls it
  notes?: (d: Json) => Child[];          // what the limit is and what comes of it, in the app's words; else a word when it is near
  again?: () => Promise<Json>;           // asks anew, while a measure is on its way
  then?: (d: Json) => void;              // what else on the page goes by it, told of each measure
}

const said = (d: Json, at: Room): Child => {
  const name = [h('b', null, t('디스크')), ' ', h('code', null, at.name)];
  if (d.size == null || !d.limit) return h('p', { class: 'room-head' }, name, h('span', { class: 'small muted' }, t('크기를 재는 중입니다…')));
  const left = d.limit - d.size;
  const notes = (at.notes?.(d) ?? [d.full && t('거의 찼습니다. 다 쓴 것을 지우세요.')]).filter(Boolean);
  return [h('p', { class: 'room-head' }, name, h('b', { class: 'room-left' }, left >= 0 ? t('{size} 남음', { size: size(left) }) : t('{size} 넘음', { size: size(-left) }))),
    toned(meter(d.size, d.limit, `${size(d.size)} / ${size(d.limit)} · ${Math.round((100 * d.size) / d.limit)}%`), d.full),
    notes.length > 0 && h('p', { class: 'small muted' }, notes.map((x, i) => [i > 0 && ' · ', x]))];
};

export function gauge(d: Json, at: Room): HTMLElement {
  const el = h('div', { class: 'card room' }), here = location.pathname + location.search;
  const draw = (x: Json) => { replace(el, said(x, at)); if (x.full) el.dataset.full = x.full; else delete el.dataset.full; at.then?.(x); };
  const wait = (x: Json) => {
    if (x.busy && at.again) window.setTimeout(() => { if (location.pathname + location.search === here) void at.again!().then(y => { draw(y); wait(y); }, () => undefined); }, 1500);
  };
  draw(d);
  wait(d);
  return el;
}
