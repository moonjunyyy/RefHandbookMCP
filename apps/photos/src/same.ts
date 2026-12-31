// The files that are one and the same, to the last bit: set by set, which one is kept and which go. One rule says it for all of
// them, a press on another picture of a set for that set, and one button puts all the others into the trash of their storage, from
// where they are taken back at once. Nothing here is gone through one by one.

import { act, button, choice, count, dialog, empty, flash, h, help, num, onMenu, replace } from '/auth/static/site.js';
import { mark, size } from '/apps/site/shared/1/filekind.js';
import { t } from './i18n';
import { cell, folderName, hand, openPhoto, photos, when } from './lib';
import type { Library, Photo } from './lib';

interface Twin extends Photo { path: string; size: number; mtime: number }
interface Same { photos: number; zips: number; files: number; bytes: number; offset: number; keep: [string, string][]; sets: Twin[][] }

/** `after`: something was put away, or taken back. */
export async function same(lib: Library, after: () => Promise<void>): Promise<HTMLElement> {
  const el = h('div', { class: 'same' }), top = h('div', { class: 'sort-head' }), list = h('div', { class: 'same-sets' }), end = h('p', { class: 'folds-more' });
  const mine = new Map<string, string>(), but = new Set<string>();  // by a set's own name: the one the person keeps of it; the sets they leave alone
  let of: 'photos' | 'zips' = 'photos', by = 'placed', d: Same;
  const nameOf = (set: Twin[]): string => set.map(x => x.path).sort()[0];
  const load = (offset = 0): Promise<Same> => photos.get(`/${lib.id}/same?${new URLSearchParams({ of, by, offset: String(offset) })}`);

  function drawTop(): void {
    const n = d.files - [...but].reduce((sum, k) => sum + (d.sets.find(s => nameOf(s) === k)?.length ?? 1) - 1, 0);
    replace(top, h('p', null, t('똑같은 파일이 하나씩만 남으면 {n}개가 줄고 {size} 가 빕니다.', { n: num(d.files), size: size(d.bytes) }), ' ', help(t('이름과 날짜가 달라도 내용이 마지막 한 바이트까지 같은 파일만 여기에 나옵니다. 크기를 줄이거나 다시 저장한 사진은 같은 파일이 아닙니다.'))),
      d.photos > 0 && d.zips > 0 && choice([['photos', [t('사진'), count(d.photos)]], ['zips', ['zip', count(d.zips)]]], of, v => { of = v as typeof of; mine.clear(); but.clear(); void act(null, start); }, { 'data-row': 'same-of' }),
      h('label', { class: 'same-by' }, h('span', { class: 'small muted' }, t('남길 것')), h('select', { onchange: (ev: Event) => { by = (ev.target as HTMLSelectElement).value; mine.clear(); void act(null, start); } }, d.keep.map(([k, words]) => h('option', { value: k, selected: k === by }, words)))),
      !lib.ro && n > 0 && button(t('나머지 {n}개 지우기…', { n: num(n) }), clear, 'secondary danger-text'));
  }
  function one(set: Twin[]): HTMLElement {
    const key = nameOf(set), box = h('section', { class: 'same-set' });
    const draw = (): void => {
      const kept = mine.get(key) ?? set[0].path, left = but.has(key), keep = (x: Twin): void => { if (left || lib.ro) return; mine.set(key, x.path); draw(); };
      box.classList.toggle('left-out', left);
      const list = h('ul', { class: of === 'photos' ? 'shots small-shots' : 'plain same-zips' }, set.map(x => {
        const stays = left || x.path === kept, words = h('span', { class: `same-said${stays ? ' stays' : ''}` }, stays ? t('남김') : t('지움'));
        const said = h('span', { class: 'small same-where', title: x.path }, x.name, h('span', { class: 'muted' }, ` · ${folderName(x.folder)}`));
        if (of === 'photos') return h('li', { class: 'same-one' }, h('ul', { class: 'plain' }, onMenu(cell(lib.id, x, { open: () => openPhoto(lib, set, x), pick: !lib.ro, picked: stays, marks: words }), () => [{ items: [{ label: t('크게 보기'), run: () => openPhoto(lib, set, x) }] }])), said);
        return h('li', null, h('button', { type: 'button', class: 'same-zip', onclick: () => keep(x) }, mark({ name: x.name, kind: 'file' }), h('span', null, x.path), words));
      }));
      if (of === 'photos') hand(list, { always: true, single: true, picked: () => (left ? set : set.filter(x => x.path === kept)).map(x => x.id), pick: now => { const x = set.find(y => now.has(y.id)); if (x) keep(x); } })();
      replace(box, list, h('p', { class: 'small muted' }, [size(set[0].size), of === 'photos' && set[0].width ? `${set[0].width} × ${set[0].height}` : '', when(set[0].taken === undefined ? { taken: null } : set[0])].filter(Boolean).join(' · '), ' ',
        !lib.ro && button(left ? t('이 묶음도 정리하기') : t('이 묶음은 그대로'), () => { if (!but.delete(key)) but.add(key); draw(); drawTop(); }, 'link')));
    };
    draw();
    return box;
  }
  function more(next: Same): void {
    list.append(...next.sets.map(one));
    const shown = list.childElementCount, all = of === 'photos' ? d.photos : d.zips;
    replace(end, shown < all && button(t('{n}묶음 더', { n: num(all - shown) }), async () => { const x = await load(shown); d.sets.push(...x.sets); more(x); }, 'link'));
  }
  async function clear(): Promise<void> {
    if (!await dialog(t('똑같은 파일 지우기'), h('p', null, t('묶음마다 하나씩 남기고 나머지를 저장소의 휴지통(.trash)으로 옮깁니다. 지운 뒤에도 정책의 옮긴 기록에서 되돌릴 수 있습니다.')), { ok: t('지우기'), danger: true })) return;
    let batch = '', moved = 0, freed = 0;
    const left: { path: string; why: string }[] = [], said = h('p', { role: 'status', class: 'muted' });
    top.append(said);
    for (let r = { moved: 1, more: 1 }; r.moved && r.more;) {
      const x = await photos.post(`/${lib.id}/same`, { of, by, keep: [...mine.values()], but: [...but], batch });
      batch = x.batch; moved += x.moved; freed += x.bytes; left.push(...x.left); r = x;
      said.textContent = t('{n}개를 옮겼습니다…', { n: num(moved) });
    }
    if (left.length) void dialog(t('{n}개는 그대로 두었습니다', { n: left.length }), h('ul', { class: 'plain small' }, left.slice(0, 20).map(x => h('li', null, h('code', null, x.path), ' ', x.why))), { justClose: true });
    if (moved) flash('ok', t('똑같은 파일 {n}개({size})를 지웠습니다.', { n: num(moved), size: size(freed) }), { label: t('되돌리기'), run: () => void act(null, async () => { await photos.post(`/${lib.id}/undo`, { batch }); await after(); }) });
    await after();
  }
  async function start(): Promise<void> {
    d = await load();
    if (!d.sets.length && of === 'photos' && d.zips) { of = 'zips'; d = await load(); }
    replace(list);
    if (!d.photos && !d.zips) { replace(el, empty(lib.working ? t('파일을 견주는 중입니다. 똑같은 것이 있으면 여기에 모입니다.') : t('똑같은 파일이 없습니다.'))); return; }
    replace(el, top, list, end);
    drawTop();
    more(d);
  }
  await start();
  return el;
}
