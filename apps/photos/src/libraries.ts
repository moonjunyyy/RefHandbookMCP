// The photo folders there are: the person's and their projects', each with the newest photos of a few of its folders; and the making of one.

import { act, button, dialog, empty, flash, frame, go, h, help, link, main, num, pageHead, primaryLink, replace, section, tag, title, toggle } from '/auth/static/site.js';
import type { Json } from '/auth/static/site.js';
import { mark } from '/apps/site/shared/1/filekind.js';
import { isHidden } from '/apps/site/shared/1/explorer.js';
import { api } from '/auth/static/site.js';
import { t } from './i18n';
import { pageOf, photos, thumb } from './lib';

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
      h('div', { class: 'item-head' }, link(pageOf(lib.id), lib.name), lib.group && tag(t('프로젝트 {group}', { group: lib.group }))),
      h('p', { class: 'desc' }, lib.books.includes('') ? t('책 {n}쪽', { n: num(lib.photos) === '-' ? 0 : num(lib.photos) }) : t('사진 {n}장', { n: num(lib.photos) === '-' ? 0 : num(lib.photos) }), lib.waiting > 0 && [' · ', link(pageOf(lib.id, 'sort'), t('정리할 것 {n}장', { n: num(lib.waiting) }))]))))
      : section('', empty(t('아직 사진 폴더가 없습니다. 사진이 든 폴더 하나를 정하면 그 안의 사진을 한눈에 봅니다.'))),
    h('p', { class: 'actions' }, add, help(t('사진은 있던 자리에 그대로 있습니다. 옮기는 것은 정리에서 누를 때뿐이고, 사진 폴더에서 빼도 사진은 지워지지 않습니다.'))));
  if (asked.get('place')) { history.replaceState(null, '', '/photos'); await choose(open, asked.get('place')!, asked.get('path') ?? ''); }
}

/** A folder of a place, walked down to: the place first, then its folders a level at a time. */
async function choose(places: Json[], first = '', start = ''): Promise<void> {
  let at = places.find(p => p.id === first) ?? places[0], path = start;
  const list = h('ul', { class: 'folder-pick' }), way = h('p', { class: 'crumbs' });
  const name = h('input', { type: 'text', maxlength: 60, autocomplete: 'off' });
  let named = false, books = false;
  name.addEventListener('input', () => { named = !!name.value; });
  const draw = async (): Promise<void> => {
    const parts = path.split('/').filter(Boolean);
    const step = (label: string, to: string, last: boolean) => (last ? h('b', { 'aria-current': 'true' }, label) : button(label, () => { path = to; return draw(); }, 'link'));
    replace(way, step(placeName(at), '', !parts.length), parts.map((x, i) => [h('span', { class: 'muted' }, '/'), step(x, parts.slice(0, i + 1).join('/'), i === parts.length - 1)]));
    if (!named) name.value = parts[parts.length - 1] ?? placeName(at);
    const held: Json[] = (await storage.get(`/${at.id}/files?path=${encodeURIComponent(path)}`)).entries.filter((e: Json) => e.kind === 'dir' && !isHidden(e.name));
    held.sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
    replace(list, held.map(e => h('li', null, h('button', { type: 'button', onclick: () => { path = [path, e.name].filter(Boolean).join('/'); void draw(); } }, mark({ name: '', kind: 'dir' }), h('span', null, e.name), e.items != null && h('span', { class: 'badge' }, num(e.items))))),
      !held.length && h('li', { class: 'muted small' }, t('이 안에는 폴더가 없습니다.')));
  };
  const which = places.length > 1 && h('label', null, t('저장소'), h('select', { onchange: (ev: Event) => { at = places.find(p => p.id === (ev.target as HTMLSelectElement).value)!; path = ''; void draw(); } }, places.map(p => h('option', { value: p.id, selected: p === at }, placeName(p)))));
  await draw();
  if (!await dialog(t('사진 폴더 정하기'), h('div', { class: 'folder-picker' }, which, way, list, h('label', null, t('이름'), name),
    h('p', null, toggle(t('만화·스캔한 책을 모은 폴더'), false, async on => { books = on; }), help(t('그림을 책의 쪽으로 봅니다. 모습을 살펴보거나 정리를 제안하지 않습니다. 한 폴더만 책이면 나중에 그 폴더에서 정합니다. zip·cbz 로 묶은 책은 정하지 않아도 풀지 않고 책으로 봅니다.')))), { ok: t('이 폴더로') })) return;
  await act(null, async () => {
    const lib = await photos.post('', { place: at.id, path, name: name.value, books });
    flash('ok', t('사진을 읽기 시작했습니다. 읽는 대로 보입니다.'));
    go(pageOf(lib.id));
  });
}
