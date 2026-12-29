// The photo folders there are: the person's and their projects', each with the newest photos of a few of its folders; and the making of one.

import { act, button, dialog, empty, frame, go, h, help, link, main, num, pageHead, primaryLink, replace, section, tag, title } from '/auth/static/site.js';
import type { AppContext, Child, Json } from '/auth/static/site.js';
import { mark } from '/apps/site/shared/1/filekind.js';
import { isHidden } from '/apps/site/shared/1/explorer.js';
import { api } from '/auth/static/site.js';
import { t } from './i18n';
import { fileHref, pageOf, photos, thumb } from './lib';
import type { Library } from './lib';
import { asked as about, make } from './make';

const storage = api('/vault/api/v1/storage');
const placeName = (p: Json): string => (p.group ? t('프로젝트 {group}', { group: p.group }) : t('내 저장소'));

export async function libraries(): Promise<void> {
  title(t('사진'));
  if (!frame.uid) { replace(main(), pageHead(t('사진')), h('p', { class: 'actions' }, primaryLink(`${frame.signin}/login?next=${encodeURIComponent('/photos')}`, t('로그인')))); return; }
  const d = await photos.get('');
  const open = (d.places as Json[]).filter(p => p.ready && p.status === 'ok' && !p.ro);
  const add = open.length > 0 && button(t('사진 폴더 정하기…'), () => choose(open), d.libraries.length ? 'secondary' : '');
  const asked = new URLSearchParams(location.search);
  replace(main(), pageHead(t('사진')),
    d.libraries.length ? h('ul', { class: 'libraries' }, d.libraries.map((lib: Json) => h('li', { class: `card library${lib.books.includes('') ? ' book' : ''}` },
      h('a', { href: pageOf(lib.id), class: 'library-face', 'aria-hidden': 'true', tabindex: '-1', onclick: (ev: MouseEvent) => { if (!ev.ctrlKey && !ev.metaKey) { ev.preventDefault(); go(pageOf(lib.id)); } } }, lib.faces.map((id: number) => thumb(lib.id, id))),
      h('div', { class: 'item-head' }, link(pageOf(lib.id), lib.name), lib.group && tag(t('프로젝트 {group}', { group: lib.group })), !lib.there && tag(t('폴더 없음'), 'bad')),
      h('p', { class: 'desc' }, lib.books.includes('') ? t('책 {n}쪽', { n: num(lib.photos) === '-' ? 0 : num(lib.photos) }) : t('사진 {n}장', { n: num(lib.photos) === '-' ? 0 : num(lib.photos) }), lib.waiting > 0 && [' · ', link(pageOf(lib.id, 'sort'), t('정리할 것 {n}장', { n: num(lib.waiting) }))]))))
      : section('', empty(t('아직 사진 폴더가 없습니다. 사진이 든 폴더 하나를 정하면 그 안의 사진을 한눈에 봅니다.'))),
    h('p', { class: 'actions' }, add, help(t('사진은 있던 자리에 그대로 있습니다. 옮기는 것은 정리에서 누를 때뿐이고, 사진 폴더에서 빼도 사진은 지워지지 않습니다.'))));
  if (asked.get('place')) { history.replaceState(null, '', '/photos'); await choose(open, asked.get('place')!, asked.get('path') ?? ''); }
}

/** A folder of a place, walked down to: the place first, then its folders a level at a time. */
async function walked(places: Json[], first: string, start: string, moved: (name: string) => void = () => undefined): Promise<{ body: Child; place(): string; path(): string }> {
  let at = places.find(p => p.id === first) ?? places[0], path = start;
  const list = h('ul', { class: 'folder-pick' }), way = h('p', { class: 'crumbs' });
  const draw = async (): Promise<void> => {
    const parts = path.split('/').filter(Boolean);
    const step = (label: string, to: string, last: boolean) => (last ? h('b', { 'aria-current': 'true' }, label) : button(label, () => { path = to; return draw(); }, 'link'));
    replace(way, step(placeName(at), '', !parts.length), parts.map((x, i) => [h('span', { class: 'muted' }, '/'), step(x, parts.slice(0, i + 1).join('/'), i === parts.length - 1)]));
    moved(parts[parts.length - 1] ?? placeName(at));
    const held: Json[] = (await storage.get(`/${at.id}/files?path=${encodeURIComponent(path)}`)).entries.filter((e: Json) => e.kind === 'dir' && !isHidden(e.name));
    held.sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
    replace(list, held.map(e => h('li', null, h('button', { type: 'button', onclick: () => { path = [path, e.name].filter(Boolean).join('/'); void draw(); } }, mark({ name: '', kind: 'dir' }), h('span', null, e.name), e.items != null && h('span', { class: 'badge' }, num(e.items))))),
      !held.length && h('li', { class: 'muted small' }, t('이 안에는 폴더가 없습니다.')));
  };
  const which = places.length > 1 && h('label', null, t('저장소'), h('select', { onchange: (ev: Event) => { at = places.find(p => p.id === (ev.target as HTMLSelectElement).value)!; path = ''; void draw(); } }, places.map(p => h('option', { value: p.id, selected: p === at }, placeName(p)))));
  await draw();
  return { body: [which, way, list], place: () => at.id, path: () => path };
}

async function choose(places: Json[], first = '', start = ''): Promise<void> {
  const what = about();
  let named = false;
  what.name.addEventListener('input', () => { named = !!what.name.value; });
  const to = await walked(places, first, start, name => { if (!named) what.name.value = name; });
  if (await dialog(t('사진 폴더 정하기'), h('div', { class: 'folder-picker' }, to.body, what.fields), { ok: t('이 폴더로') })) await make(to.place(), to.path(), what.said());
}

/** Of a library whose folder is not where it was: that it is so, and the ways on. What is known of its photos is kept for when it
 * is found again. */
export function lost(lib: Library, ctx: AppContext, after: () => void): HTMLElement {
  const up = lib.path.includes('/') ? lib.path.slice(0, lib.path.lastIndexOf('/')) : '', files = fileHref(lib, up, ctx);
  return h('div', { class: 'flash error photos-lost', role: 'status' }, h('p', null, t('이 사진 폴더가 있던 자리에 폴더가 없습니다: {path}', { path: lib.path })),
    h('p', { class: 'actions' }, button(t('폴더 다시 정하기…'), async () => {
      const place = ((await storage.get('')).places as Json[]).find(p => p.id === lib.place);
      const to = place && await walked([place], place.id, '');
      if (to && await dialog(t('폴더 다시 정하기'), h('div', { class: 'folder-picker' }, to.body), { ok: t('이 폴더로') })) await act(null, async () => { await photos.patch(`/${lib.id}`, { path: to.path() }); after(); });
    }), files && link(files, t('파일에서 찾아보기'))));
}
