// The files app (/files): a person's storage and their projects' in the browser — the way into the filesystem besides
// SMB and ssh (docs/files.md §3). The first screen is the list of places, like the shares SMB lists on connecting: their
// own storage, then each project's; a place that cannot be opened yet says why. A place opens on the site's one folder
// page (lib/folder.ts), as the sandbox's places do.

import { api, button, empty, frame, h, help, link, main, meta, pageHead, parts, primaryLink, ref, replace, section, tag, title } from '/auth/static/site.js';
import type { Json } from '/auth/static/site.js';
import { n_, t } from './i18n';
import { folderPage, pathHere, placeSwitch } from '/apps/site/shared/1/folder.js';

const storage = api('/vault/api/v1/storage');

/** The page of a path in a place. */
export const placeHref = (pid: string, path = '') => `/files/${pid}${path ? `?path=${encodeURIComponent(path)}` : ''}`;

/** A place's name: the person's own storage, or a project's. */
const nameOf = (p: Json): string => (p.group ? t('프로젝트 {group}', { group: p.group }) : t('내 저장소'));

const WHY: Record<string, string> = {
  'not-offered': n_('이 사이트는 프로젝트 저장소를 웹에 열지 않습니다'),
  'not-member': n_('구성원 목록이 아직 시스템에 반영되지 않았습니다'),
  'no-storage': n_('저장소가 아직 없습니다'),
};
const STATUS: Record<string, [string, string]> = { ok: [n_('준비됨'), 'ok'], pending: [n_('준비 중'), 'warn'], error: [n_('오류'), 'bad'] };

const signIn = (next: string) => replace(main(), pageHead(t('파일')),
  h('p', { class: 'actions' }, primaryLink(`${frame.signin}/login?next=${encodeURIComponent(next)}`, t('로그인'))));

let waiting = 0;  // the list looks again while a place is being prepared (root stages it within a minute)

/** The list of places: what opens, and what does not yet with why. */
export async function places(): Promise<void> {
  title(t('파일'));
  window.clearTimeout(waiting);
  if (!frame.uid) { signIn('/files'); return; }
  const list: Json[] = (await storage.get('')).places;
  const row = (p: Json) => {
    const open = p.ready && p.status === 'ok';
    const [word, kind] = p.ready ? STATUS[p.status] ?? STATUS.error : [n_('열 수 없음'), ''];
    return h('li', { class: 'item' },
      h('div', { class: 'item-head' }, open ? link(placeHref(p.id), nameOf(p)) : h('b', null, nameOf(p)),
        tag(t(word), kind), p.ro && tag(t('읽기 전용'))),
      (p.path || p.group) && meta(p.path && h('code', null, p.path), p.path && p.group && ' · ', p.group && ref('project', p.group, t('프로젝트 보기'))),
      !open && h('p', { class: 'reason' }, p.ready ? p.reason : t(WHY[p.why] ?? WHY['no-storage'])));
  };
  replace(main(), pageHead(t('파일')),
    meta(t('내 저장소와 내가 속한 프로젝트의 저장소'), help(t('SMB 로 붙이는 그 저장소입니다. 지운 것은 그 저장소의 .trash 로 갑니다 — SMB 로 보면 거기에 있습니다.'))),
    list.length ? section('', h('ul', { class: 'plain places' }, list.map(row))) : empty(t('열 수 있는 저장소가 없습니다.')),
    list.some(p => p.status === 'pending') && h('p', { class: 'actions' }, button(t('다시 보기'), () => void places(), 'secondary')));
  if (list.some(p => p.status === 'pending')) {
    waiting = window.setTimeout(() => { if (location.pathname.replace(/\/$/, '') === '/files') void places(); }, 5000);
  }
}

/** A place: its folders and files, on the site's one folder page. */
export async function place(pid: string): Promise<void> {
  title(t('파일'));
  window.clearTimeout(waiting);
  if (!frame.uid) { signIn(location.pathname + location.search); return; }
  const list: Json[] = (await storage.get('')).places;
  const p = list.find(x => x.id === pid);
  // the other places a step away, as SMB's list is: a tab each
  const switcher = placeSwitch(list.filter(x => x.ready && x.status === 'ok').map(x => ({ id: x.id, name: nameOf(x) })), pid, id => placeHref(id));
  if (!p || !p.ready || p.status !== 'ok') {  // not there, or not ready: where it stands, and the way back
    replace(main(), pageHead(t('파일')),
      section(p ? nameOf(p) : t('없는 저장소'), h('p', { class: 'reason' }, p ? (p.reason || t(WHY[p.why] ?? WHY['no-storage'])) : t('이 주소의 저장소가 없습니다.')),
        h('p', { class: 'actions' }, link('/files', t('저장소 목록')))));
    return;
  }
  const path = pathHere();
  const page = await folderPage({
    id: `storage.${pid}`,
    name: nameOf(p),
    files: `/vault/api/v1/storage/${encodeURIComponent(pid)}/files`,
    href: x => placeHref(pid, x),
    trash: '.trash',
    pack: true,
    lens: parts('photos').then(photos => photos?.files(pid, { ro: !!p.ro }) ?? null),
  }, path);
  title(`${path ? path.split('/').pop() + ' · ' : ''}${nameOf(p)} · ${t('파일')}`);
  replace(main(), pageHead(t('파일')),
    meta(link('/files', t('저장소 목록')), ' · ', h('b', null, nameOf(p)), ' ', h('code', null, p.path), p.group && [' · ', ref('project', p.group, t('프로젝트 보기'))], p.ro && [' ', tag(t('읽기 전용'))]),
    switcher, page);
}
