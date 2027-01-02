// The photos that are there more than once: their pictures are the same bit for bit, whatever they are called and whatever else is written
// in their files — set by set, which one is kept and which go. One rule says it for all of
// them, a press on another picture of a set for that set, and one button puts all the others into the trash of their storage, from
// where they are taken back at once. Nothing here is gone through one by one.

import { act, button, choice, count, dialog, empty, flash, h, help, num, replace } from '/auth/static/site.js';
import { mark, size } from '/apps/site/shared/1/filekind.js';
import { t } from './i18n';
import { actsOf, bookish, cell, folderName, hand, openPhoto, pathOf, photos, menuOf, when } from './lib';
import type { Library, Photo } from './lib';
import { away, send } from './put';
import { YES } from './signs';

/** `other`: its file is not the same as the first one's of the set, though its picture is. */
interface Twin extends Photo { path: string; size: number; mtime: number; other: boolean }
type Of = 'photos' | 'zips';
interface Same extends Record<Of, number> { files: number; bytes: number; offset: number; keep: [string, string][]; sets: Twin[][] }

/** `after`: something was put away, or taken back. */
export async function same(lib: Library, after: () => Promise<void>): Promise<HTMLElement> {
  const el = h('div', { class: 'same' }), top = h('div', { class: 'sort-head' }), list = h('div', { class: 'same-sets' }), end = h('p', { class: 'folds-more' });
  const mine = new Map<string, string>(), but = new Set<string>();  // by a set's own name: the one the person keeps of it; the sets they leave alone
  let of: Of = 'photos', by = '', d: Same;
  const nameOf = (set: Twin[]): string => set.map(x => x.path).sort()[0];
  const load = (offset = 0): Promise<Same> => photos.get(`/${lib.id}/same?${new URLSearchParams({ of, by, offset: String(offset) })}`);

  function drawTop(): void {
    const n = d.files - [...but].reduce((sum, k) => sum + (d.sets.find(s => nameOf(s) === k)?.length ?? 1) - 1, 0);
    replace(top, h('p', null, t('하나씩만 남기면 {n}개가 줄고 {size} 가 빕니다.', { n: num(d.files), size: size(d.bytes) }), ' ', help(of === 'photos' ? t('그림의 비트가 모두 같으면 같은 사진입니다. 이름과 폴더, 파일에 적힌 정보(찍은 때, 곳, 카메라, 방향)는 달라도 됩니다. 크기를 줄이거나 다시 압축한 사진은 비트가 달라 나오지 않습니다.')
      : t('이름과 날짜가 달라도 내용이 마지막 한 바이트까지 같은 파일입니다.'))),
      d.photos > 0 && d.zips > 0 && choice([['photos', [t('사진'), count(d.photos)]], ['zips', ['zip', count(d.zips)]]], of, v => { of = v as Of; by = ''; mine.clear(); but.clear(); void act(null, start); }, { 'data-row': 'same-of' }),
      h('label', { class: 'same-by' }, h('span', { class: 'small muted' }, t('남길 것')), h('select', { onchange: (ev: Event) => { by = (ev.target as HTMLSelectElement).value; mine.clear(); void act(null, start); } }, d.keep.map(([k, words]) => h('option', { value: k, selected: k === (by || d.keep[0][0]) }, words)))),
      !lib.ro && n > 0 && button(t('나머지 {n}개 지우기…', { n: num(n) }), clear, 'secondary danger-text'));
  }
  function one(set: Twin[]): HTMLElement {
    const key = nameOf(set), box = h('section', { class: 'same-set' }), apart = set.some(x => x.other), turned = set.some(x => x.width !== set[0].width);
    const draw = (): void => {
      const kept = mine.get(key) ?? set[0].path, left = but.has(key), keep = (x: Twin): void => { if (left || lib.ro) return; mine.set(key, x.path); draw(); };
      const large = (x: Photo): void => openPhoto(lib, set, x, actsOf(lib, set, { own: lib.ro || left || set.length < 2 ? [] : [{ sign: YES, label: t('이것을 남기기'), key: 'y', run: (y, shut) => { const z = set.find(w => pathOf(lib, w) === y.path); shut(); if (z) keep(z); } }], move: y => send(lib, [y], after), drop: y => away(lib, [y], after) }));
      box.classList.toggle('left-out', left);
      const list = h('ul', { class: of !== 'zips' ? 'shots small-shots' : 'plain same-zips' }, set.map(x => {
        const stays = left || x.path === kept, words = h('span', { class: `same-said${stays ? ' stays' : ''}` }, stays ? t('남김') : t('지움'));
        const said = h('span', { class: 'small same-where', title: x.path }, x.name, h('span', { class: 'muted' }, ` · ${folderName(x.folder)}`), apart && h('span', { class: 'muted same-says' }, [size(x.size), turned && `${x.width} × ${x.height}`, x.own ? when(x) : t('찍은 때 없음'), x.camera, x.at && t('위치 있음')].filter(Boolean).join(' · ')));
        if (of !== 'zips') return h('li', { class: 'same-one' }, h('ul', { class: 'plain' }, cell(lib.id, x, { open: () => large(x), pick: !lib.ro, picked: stays, marks: words, more: () => menuOf(lib, set, x, { large: () => large(x), after, own: lib.ro || left || stays ? [] : [{ items: [{ label: t('이것을 남기기'), run: () => keep(x) }] }] }) })), said);
        return h('li', null, h('button', { type: 'button', class: 'same-zip', onclick: () => keep(x) }, mark({ name: x.name, kind: 'file' }), h('span', null, x.path), words));
      }));
      if (of !== 'zips') hand(list, { all: true, begun: () => false, single: true, picked: () => (left ? set : set.filter(x => x.path === kept)).map(x => x.id), pick: now => { const x = set.find(y => now.has(y.id)); if (x) keep(x); } })();
      replace(box, list, h('p', { class: 'small muted' }, apart ? [t('그림은 같고 적힌 정보가 다름'), !turned && `${set[0].width} × ${set[0].height}`].filter(Boolean).join(' · ') : [size(set[0].size), of !== 'zips' && set[0].width ? `${set[0].width} × ${set[0].height}` : '', when(set[0].taken === undefined ? { taken: null } : set[0])].filter(Boolean).join(' · '), ' ',
        !lib.ro && button(left ? t('이 묶음도 정리하기') : t('이 묶음은 그대로'), () => { if (!but.delete(key)) but.add(key); draw(); drawTop(); }, 'link')));
    };
    draw();
    return box;
  }
  function more(next: Same): void {
    list.append(...next.sets.map(one));
    const shown = list.childElementCount, all = d[of];
    replace(end, shown < all && button(t('{n}묶음 더', { n: num(all - shown) }), async () => { const x = await load(shown); d.sets.push(...x.sets); more(x); }, 'link'));
  }
  async function clear(): Promise<void> {
    if (!await dialog(of === 'photos' ? t('똑같은 사진 지우기') : t('똑같은 파일 지우기'), h('p', null, t('묶음마다 하나씩 남기고 나머지를 저장소의 휴지통(.trash)으로 옮깁니다. 지운 뒤에도 정책의 옮긴 기록에서 되돌릴 수 있습니다.')), { ok: t('지우기'), danger: true })) return;
    let batch = '', moved = 0, freed = 0;
    const left: { path: string; why: string }[] = [], said = h('p', { role: 'status', class: 'muted' });
    top.append(said);
    for (let r = { moved: 1, more: 1 }; r.moved && r.more;) {
      const x = await photos.post(`/${lib.id}/same`, { of, by, keep: [...mine.values()], but: [...but], batch });
      batch = x.batch; moved += x.moved; freed += x.bytes; left.push(...x.left); r = x;
      said.textContent = t('{n}개를 옮겼습니다…', { n: num(moved) });
    }
    if (left.length) void dialog(t('{n}개는 그대로 두었습니다', { n: left.length }), h('ul', { class: 'plain small' }, left.slice(0, 20).map(x => h('li', null, h('code', null, x.path), ' ', x.why))), { justClose: true });
    if (moved) flash('ok', t('사진 {n}개({size})를 지웠습니다.', { n: num(moved), size: size(freed) }), { label: t('되돌리기'), run: () => void act(null, async () => { await photos.post(`/${lib.id}/undo`, { batch }); await after(); }) });
    await after();
  }
  async function start(): Promise<void> {
    d = await load();
    const there = (['photos', 'zips'] as const).find(k => d[k] > 0);
    if (!d[of] && there) { of = there; by = ''; d = await load(); }
    replace(list);
    if (!there) { replace(el, empty(lib.working ? t('파일을 견주는 중입니다. 똑같은 것이 있으면 여기에 모입니다.') : bookish(lib) ? t('똑같은 zip 이 없습니다.') : t('똑같은 사진이 없습니다.'))); return; }
    replace(el, top, list, end);
    drawTop();
    more(d);
  }
  await start();
  return el;
}
