// The photo folders there are: the person's and their projects', each with the newest photos of a few of its folders; and the making of one.

import { act, button, dialog, empty, flash, frame, go, h, link, main, menuButton, num, onMenu, pageHead, primaryLink, replace, section, tag, title } from '/auth/static/site.js';
import type { AppContext, Child, Json, MenuSection } from '/auth/static/site.js';
import { mark } from '/apps/site/shared/1/filekind.js';
import { isHidden } from '/apps/site/shared/1/explorer.js';
import { many } from '/apps/site/shared/1/many.js';
import { api } from '/auth/static/site.js';
import { t } from './i18n';
import { fileHref, pageOf, photos, thumb } from './lib';
import type { Library } from './lib';
import { asked as about, make } from './make';
import { PICTURE, ZIP } from './paths';
import { bring, forget, rename } from './put';

const storage = api('/vault/api/v1/storage');
const placeName = (p: Json): string => (p.group ? t('프로젝트 {group}', { group: p.group }) : t('내 저장소'));

let drawn = async (): Promise<void> => { /* the page is not there */ };

export async function libraries(ctx: AppContext): Promise<void> {
  drawn = () => libraries(ctx);
  title(t('사진'));
  if (!frame.uid) { replace(main(), pageHead(t('사진')), h('p', { class: 'actions' }, primaryLink(`${frame.signin}/login?next=${encodeURIComponent('/photos')}`, t('로그인')))); return; }
  const d = await photos.get(''), again = drawn;
  const open = (d.places as Json[]).filter(p => p.ready && p.status === 'ok' && !p.ro);
  const add = open.length > 0 && button(t('사진 폴더 정하기…'), () => choose(open), d.libraries.length ? 'secondary' : '');
  const asked = new URLSearchParams(location.search);
  /** Photos, or the pages of books; what was said of its folders before comes back with it. */
  const as = (lib: Json, now: { books: string[]; inbox: string[] }): Promise<unknown> => act(null, async () => {
    await photos.patch(`/${lib.id}`, now);
    flash('ok', now.books.includes('') ? t('{name} 을(를) 책으로 봅니다.', { name: lib.name }) : t('{name} 을(를) 사진으로 봅니다.', { name: lib.name }), { label: t('되돌리기'), run: () => void as(lib, { books: lib.books, inbox: lib.inbox }) });
    await again();
  });
  /** All that can be done with one from here, as in the files: what it is opened for, what it is, and where it is. */
  const ways = (lib: Json): MenuSection[] => {
    const book = lib.books.includes(''), file = ctx.href('storage', lib.place);
    return [{ title: lib.name, items: [{ label: t('열기'), run: () => go(pageOf(lib.id)) }, { label: t('정리'), detail: lib.waiting > 0 && !book ? t('{n}장', { n: num(lib.waiting) }) : undefined, run: () => go(pageOf(lib.id, 'sort')) },
      ...(lib.put > 0 ? [{ label: t('정한 것을 디스크에 반영'), detail: t('{n}장', { n: num(lib.put) }), run: () => void act(null, () => bring(lib.id, again)) }] : []), { label: book ? t('설정') : t('정책'), run: () => go(pageOf(lib.id, 'policy')) }] },
    { items: [{ label: t('이름 바꾸기…'), run: () => void rename(lib as { id: string; name: string }, again) },
      { label: book ? t('사진 폴더로 바꾸기') : t('책 폴더로 바꾸기'), detail: book ? undefined : t('만화·스캔'), run: () => void as(lib, book ? { books: [], inbox: lib.inbox.length ? lib.inbox : [''] } : { books: [''], inbox: lib.inbox }) },
      { label: t('폴더를 다시 살펴보기'), run: () => void act(null, async () => { await photos.post(`/${lib.id}/look-again`, {}); flash('ok', t('폴더를 다시 살펴봅니다.')); await again(); }) },
      ...(file ? [{ label: t('파일에서 보기'), detail: lib.path || undefined, run: () => go(`${file}?path=${encodeURIComponent(lib.path)}`) }] : [])] },
    { items: [{ label: t('사진 폴더에서 빼기…'), danger: true, detail: t('사진은 그대로'), run: () => void forget(lib as { id: string; name: string }, again) }] }];
  };
  const card = (lib: Json): HTMLElement => {
    const book = lib.books.includes('');
    return onMenu(h('li', { class: `card library${book ? ' book' : ''}`, 'data-library': lib.id },
      h('a', { href: pageOf(lib.id), class: 'library-face', 'aria-hidden': 'true', tabindex: '-1', onclick: (ev: MouseEvent) => { if (!ev.ctrlKey && !ev.metaKey) { ev.preventDefault(); go(pageOf(lib.id)); } } }, lib.faces.map((id: number) => thumb(lib.id, id))),
      h('div', { class: 'item-head' }, link(pageOf(lib.id), lib.name), lib.group && tag(t('프로젝트 {group}', { group: lib.group })), !lib.there && tag(t('폴더 없음'), 'bad'), menuButton(() => ways(lib), t('{name} 의 메뉴', { name: lib.name }))),
      h('p', { class: 'desc' }, book ? t('책 {n}쪽', { n: num(lib.photos) === '-' ? 0 : num(lib.photos) }) : t('사진 {n}장', { n: num(lib.photos) === '-' ? 0 : num(lib.photos) }), lib.working && ` · ${t('읽는 중')}`,
        !book && lib.waiting > 0 && [' · ', link(pageOf(lib.id, 'sort'), t('정리할 것 {n}장', { n: num(lib.waiting) }))], lib.put > 0 && [' · ', link(`${pageOf(lib.id, 'sort')}?of=put`, t('정한 것 {n}장', { n: num(lib.put) }))])), () => ways(lib));
  };
  const list = h('ul', { class: 'libraries' }, d.libraries.map(card));
  replace(main(), pageHead(t('사진'), undefined, undefined, { tools: add, about: t('사진은 있던 자리에 그대로 있습니다. 옮기는 것은 정리에서 디스크에 반영할 때뿐이고, 사진 폴더에서 빼도 사진은 지워지지 않습니다.') }),
    d.libraries.length ? list : section('', empty(t('아직 사진 폴더가 없습니다. 사진이나 스캔한 책(zip)이 든 폴더를 정하면 그 안의 것을 한눈에 봅니다.'))));
  if (asked.get('place')) { history.replaceState(null, '', '/photos'); await choose(open, asked.get('place')!, asked.get('path') ?? ''); }
}

/** One folder of a place, walked down to a level at a time. */
async function walked(at: Json): Promise<{ body: Child; path(): string }> {
  let path = '';
  const list = h('ul', { class: 'folder-pick' }), way = h('p', { class: 'crumbs' });
  const draw = async (): Promise<void> => {
    const here = path, parts = here.split('/').filter(Boolean);  // a row that still stands while the next level comes leads where it says
    const step = (label: string, to: string, last: boolean) => (last ? h('b', { 'aria-current': 'true' }, label) : button(label, () => { path = to; return draw(); }, 'link'));
    replace(way, step(placeName(at), '', !parts.length), parts.map((x, i) => [h('span', { class: 'muted' }, '/'), step(x, parts.slice(0, i + 1).join('/'), i === parts.length - 1)]));
    const held: Json[] = (await storage.get(`/${at.id}/files?path=${encodeURIComponent(here)}`)).entries.filter((e: Json) => e.kind === 'dir' && !isHidden(e.name));
    if (here !== path) return;
    held.sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
    replace(list, held.map(e => h('li', null, h('button', { type: 'button', onclick: () => { path = [here, e.name].filter(Boolean).join('/'); void draw(); } }, mark({ name: '', kind: 'dir' }), h('span', null, e.name), e.items != null && h('span', { class: 'badge' }, num(e.items))))),
      !held.length && h('li', { class: 'muted small' }, t('이 안에는 폴더가 없습니다.')));
  };
  await draw();
  return { body: [way, list], path: () => path };
}

/** The folders that become photo folders: as many as one likes at once, from any level of a place, each a photo folder of its own;
 * with none picked, the one that is open. */
async function choose(places: Json[], first = '', start = ''): Promise<void> {
  const what = about(), picked = new Set<string>();
  let at = places.find(p => p.id === first) ?? places[0], path = start, named = false;
  what.name.addEventListener('input', () => { named = !!what.name.value; });
  const way = h('p', { class: 'crumbs' }), holds = h('p', { class: 'small muted' }), level = h('div'), chosen = h('div', { class: 'picked-folders', role: 'status' });
  const last = (p: string): string => p.split('/').pop() || placeName(at);
  function said(): void {
    const some = [...picked];
    replace(chosen, some.length ? [h('span', { class: 'small muted' }, t('고른 폴더 {n}곳, 저마다 사진 폴더가 됩니다', { n: num(some.length) })), some.slice(0, 12).map(p => h('button', { type: 'button', class: 'chip', title: p, 'aria-label': t('{name} 빼기', { name: p }), onclick: () => { picked.delete(p); void draw(); } }, last(p), ' ×')), some.length > 12 && h('span', { class: 'small muted' }, t('{n}개 더', { n: num(some.length - 12) }))]
      : h('span', { class: 'small muted' }, t('고르지 않으면 지금 열린 폴더 하나로 만듭니다: {name}', { name: last(path) })));
    what.name.closest('label')!.hidden = some.length > 1;
    if (!named) what.name.value = last(some[0] ?? path);
  }
  async function draw(): Promise<void> {
    const here = path, parts = here.split('/').filter(Boolean), step = (label: string, to: string, end: boolean) => (end ? h('b', { 'aria-current': 'true' }, label) : button(label, () => { path = to; return draw(); }, 'link'));
    const all = (await storage.get(`/${at.id}/files?path=${encodeURIComponent(here)}`)).entries as Json[];
    if (here !== path) return;
    // with the list of what is in it: a way that was ahead of it had a press on all take the folders one came from
    replace(way, step(placeName(at), '', !parts.length), parts.map((x, i) => [h('span', { class: 'muted' }, '/'), step(x, parts.slice(0, i + 1).join('/'), i === parts.length - 1)]));
    const dirs = all.filter(e => e.kind === 'dir' && !isHidden(e.name)).sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
    const pictures = all.filter(e => e.kind === 'file' && PICTURE.test(e.name)).length, zips = all.filter(e => e.kind === 'file' && ZIP.test(e.name)).length, idOf = (e: Json): string => [here, e.name].filter(Boolean).join('/');
    replace(holds, t('여기에 바로 든 것: 폴더 {f} · 사진 {p} · zip {z}', { f: num(dirs.length) === '-' ? 0 : num(dirs.length), p: num(pictures) === '-' ? 0 : num(pictures), z: num(zips) === '-' ? 0 : num(zips) }));
    const list = many(dirs.map(e => ({ id: idOf(e), name: e.name, mark: mark({ name: '', kind: 'dir' }), note: h('span', { class: 'folder-said' }, e.items != null && h('span', { class: 'badge' }, num(e.items)), button(t('열기'), () => { path = idOf(e); return draw(); }, 'link')) })),
      { label: t('폴더'), find: t('폴더 찾기'), picked: dirs.map(idOf).filter(x => picked.has(x)), changed: () => { for (const e of dirs) if (list.picked.has(idOf(e))) picked.add(idOf(e)); else picked.delete(idOf(e)); said(); } });
    replace(level, dirs.length ? list.el : h('p', { class: 'small muted' }, t('이 안에는 폴더가 없습니다.')));
    said();
  }
  const which = places.length > 1 && h('label', null, t('저장소'), h('select', { onchange: (ev: Event) => { at = places.find(p => p.id === (ev.target as HTMLSelectElement).value)!; path = ''; picked.clear(); void draw(); } }, places.map(p => h('option', { value: p.id, selected: p === at }, placeName(p)))));
  await draw();
  if (!await dialog(t('사진 폴더 정하기'), h('div', { class: 'folder-picker' }, which, way, holds, level, chosen, what.fields), { ok: t('사진 폴더로 만들기') })) return;
  if (picked.size < 2) { await make(at.id, [...picked][0] ?? path, what.said()); return; }
  await act(null, async () => {
    const r = await photos.post('', { place: at.id, paths: [...picked], books: what.said().books });
    flash('ok', t('사진 폴더 {n}곳을 만들었습니다. 번갈아 읽습니다.', { n: num(r.libraries.length) }));
    if (r.left.length) void dialog(t('{n}곳은 만들지 않았습니다', { n: r.left.length }), h('ul', { class: 'plain small' }, r.left.map((x: { path: string; why: string }) => h('li', null, h('code', null, x.path), ' ', x.why))), { justClose: true });
    await drawn();
  });
}

/** Of a library whose folder is not where it was: that it is so, and the ways on. What is known of its photos is kept for when it
 * is found again. */
export function lost(lib: Library, ctx: AppContext, after: () => void): HTMLElement {
  const up = lib.path.includes('/') ? lib.path.slice(0, lib.path.lastIndexOf('/')) : '', files = fileHref(lib, up, ctx);
  return h('div', { class: 'flash error photos-lost', role: 'status' }, h('p', null, t('이 사진 폴더가 있던 자리에 폴더가 없습니다: {path}', { path: lib.path })),
    h('p', { class: 'actions' }, button(t('폴더 다시 정하기…'), async () => {
      const place = ((await storage.get('')).places as Json[]).find(p => p.id === lib.place);
      const to = place && await walked(place);
      if (to && await dialog(t('폴더 다시 정하기'), h('div', { class: 'folder-picker' }, to.body), { ok: t('이 폴더로') })) await act(null, async () => { await photos.patch(`/${lib.id}`, { path: to.path() }); after(); });
    }), files && link(files, t('파일에서 찾아보기'))));
}
