// What the pages of the photo folders share: the library as the service says it, the small pictures (several in one answer), a
// grid of photos, a photo as large as the window, and the picking of a folder.

import { seeker, act, api, dialog, go, h, menu, moment, num, pageHead, replace, tag } from '/auth/static/site.js';
import { long } from '/apps/site/shared/1/long.js';
import type { AppContext, Child, Json, MenuSection } from '/auth/static/site.js';
import { into } from '/apps/site/shared/1/into.js';
import type { Dir, Offers } from '/apps/site/shared/1/into.js';
import { picks } from '/apps/site/shared/1/picks.js';
import { take } from '/apps/site/shared/1/take.js';
import { icon, whole } from '/apps/site/shared/1/whole.js';
import type { Act } from '/apps/site/shared/1/whole.js';
import type { How } from './reader';
import { fullOf, pageOf } from './paths';
import { away, send } from './put';
import { AWAY, FILE, LIKE, MOVE } from './signs';
import { nodeOf, under, zipOf } from './tree';
import type { Node } from './tree';
import { t } from './i18n';

export const API = '/photos/api/v1/libraries';
export const TRASH = '.trash';  // of the storage place (portal/filecore.py)
export const photos = api(API);

export interface Photo { id: number; name: string; folder: string; width: number; height: number; taken: number | null; own: boolean; camera: string; at: [number, number] | null; near?: number;
                         to?: To[]; way?: [string, string][]; got?: Record<string, string>; sure?: boolean; here?: number /* how much the folder it is in has of it */ }
export interface To { folder: string; score: number; why: [string, number, number][]; new: boolean }
/** `round`: another number, and there is something new; `stirred`: folders that are not what they were since all photos were asked. */
export interface Held { round: number; at: number | null; open: boolean; stirred: number }
export interface Folder { path: string; n: number; cover: number; waiting: boolean; target: boolean; book: boolean }
/** Where the person is in a book: the page's name, and which of how many. */
export interface Place { folder: string; page: string; at: number; of: number; seen: number }
export interface Library { id: string; name: string; group: string | null; place: string; path: string; inbox: string[]; leave: string[]; books: string[]; taken: string; ro: boolean; there: boolean;
                           photos: number; read: number; look: number; looked: number; wrong: number; waiting: number; /** Photos the person decided on, whose files are not there yet. */ put: number; walked: number; working: boolean; looks: { ready: boolean; here: boolean };
                           /** What the sorting has besides the photos that wait: those that do not fit where they are, the sets of files that are one and the same; and how many of all that are put away (`judge`) were held to the policy. */
                           piles: { astray: number; /** Not so plainly. */ less: number; same: number; judged: number; judge: number }; /** How those that are put away were held to the policy last (portal/photos.py held). */ held: Held;
                           folders: Folder[]; reading: Place[]; ways: { folder: string; how: How }[] }

export { fullOf, labelOf, pageOf } from './paths';

/** A library of books alone: nothing in it is looked at, sorted or suggested. */
export const bookish = (lib: Library): boolean => lib.books.includes('');

/** The head of a library's pages: its name, its pages, and the way out to the others. */
export const head = (lib: Library): Child => {
  const n = lib.waiting + lib.piles.astray;
  const others = h('button', { type: 'button', class: 'link', 'aria-haspopup': 'menu', onclick: () => void act(null, async () => {
    const all = (await photos.get('')).libraries as Json[];
    menu(others, [{ items: all.map(x => ({ label: x.name, detail: x.id === lib.id ? t('지금 여기') : x.books.includes('') ? t('책 {n}쪽', { n: num(x.photos) }) : t('사진 {n}장', { n: num(x.photos) }), run: () => go(pageOf(x.id)) })) }]);
  }) }, t('다른 사진 폴더로'));
  return [pageHead(lib.name, [{ href: pageOf(lib.id), label: bookish(lib) ? t('책') : t('사진') }, { href: pageOf(lib.id, 'sort'), label: t('정리'), n: (bookish(lib) ? lib.piles.same : n) || undefined },
    { href: pageOf(lib.id, 'policy'), label: bookish(lib) ? t('설정') : t('정책') }], undefined, { own: true, up: { href: '/photos', label: t('사진 폴더 목록') }, says: others })];
};

/** A folder as a person reads it: the top by its own words, one outside the library with the way to it. */
export const folderName = (path: string): string => path || t('맨 위');

/** The time a photo was taken, on the camera's own clock. */
export const when = (p: { taken: number | null }): string => (p.taken === null ? '' : moment(new Date(p.taken * 1000), 'UTC'));

export const percent = (x: number): string => `${Math.round(x * 100)}%`;

// ── the small pictures ────────────────────────────────────────────────────

/** Several files in one answer (portal/photoindex.py pack): the length of a head, the head, the files one after another. */
export function unpack(bytes: ArrayBuffer): { head: Json; files: Uint8Array<ArrayBuffer>[] } {
  const n = new DataView(bytes).getUint32(0, true), head = JSON.parse(new TextDecoder().decode(new Uint8Array(bytes, 4, n)));
  let at = 4 + n;
  return { head, files: head.items.map((x: { size: number }) => { const f = new Uint8Array(bytes, at, x.size); at += x.size; return f; }) };
}

const PACK = 60, HELD = 3000;
const held = new Map<string, string>();       // the pictures at hand, by library and photo: their addresses in this window, the oldest first
const wanted = new Map<string, Map<number, HTMLImageElement[]>>();
let asking = 0, pause = 1000;

/** A photo's small picture, when it is at hand. */
export const smallOf = (lib: string, id: number): string | undefined => held.get(`${lib}/${id}`);

/** The small pictures of a few photos, by their number: those that are there. */
export async function smalls(lib: string, ids: number[]): Promise<Map<number, string>> {
  const not = ids.filter(id => !held.has(`${lib}/${id}`));
  if (not.length) try {
    const r = await fetch(`${API}/${lib}/thumbs?ids=${not.join()}`, { credentials: 'same-origin' });
    if (r.ok) { const { head, files } = unpack(await r.arrayBuffer()); files.forEach((f, i) => held.set(`${lib}/${head.items[i].id}`, URL.createObjectURL(new Blob([f], { type: 'image/jpeg' })))); }
  } catch { /* what is at hand */ }
  return new Map(ids.map(id => [id, held.get(`${lib}/${id}`)] as const).filter((x): x is [number, string] => !!x[1]));
}

async function ask(lib: string): Promise<void> {
  const all = wanted.get(lib);
  if (!all?.size) return;
  const some = [...all.entries()].slice(0, PACK);
  for (const [id] of some) all.delete(id);
  if (all.size) void ask(lib);
  try {
    const r = await fetch(`${API}/${lib}/thumbs?ids=${some.map(([id]) => id).join()}`, { credentials: 'same-origin' });
    if (!r.ok) return;
    const { head, files } = unpack(await r.arrayBuffer());
    files.forEach((f, i) => held.set(`${lib}/${head.items[i].id}`, URL.createObjectURL(new Blob([f], { type: 'image/jpeg' }))));
    for (const [id, imgs] of some) for (const img of imgs) { const src = held.get(`${lib}/${id}`); if (src && img.dataset.id === String(id)) img.src = src; }
    const later = new Set<number>(head.later);  // they are being made: asked for again, those that are in sight then
    pause = later.size && !files.length ? Math.min(pause * 1.5, 8000) : 1000;
    if (later.size) window.setTimeout(() => { for (const [id, imgs] of some) if (later.has(id)) for (const img of imgs) if (img.isConnected) seen.observe(img); }, pause);
    for (const [k, src] of held) { if (held.size <= HELD) break; held.delete(k); URL.revokeObjectURL(src); }
  } catch { /* the window was left, or the way is broken: the place of the picture stays empty */ }
}

const seen = new IntersectionObserver(all => {
  for (const e of all) if (e.isIntersecting) {
    const img = e.target as HTMLImageElement, lib = img.dataset.lib!, id = Number(img.dataset.id);
    seen.unobserve(img);
    const at = held.get(`${lib}/${id}`);
    if (at) { img.src = at; continue; }
    const of = wanted.get(lib) ?? new Map<number, HTMLImageElement[]>();
    wanted.set(lib, of.set(id, [...(of.get(id) ?? []), img]));
    window.clearTimeout(asking);
    asking = window.setTimeout(() => { for (const k of wanted.keys()) void ask(k); }, 30);
  }
}, { rootMargin: '800px' });

/** A photo's small picture, asked for as it nears the window. */
export function thumb(lib: string, id: number, alt = ''): HTMLImageElement {
  const img = h('img', { alt, draggable: 'false', 'data-lib': lib, 'data-id': id });
  seen.observe(img);
  return img;
}

// ── the grid ──────────────────────────────────────────────────────────────

export interface Cell { el: HTMLElement; box: HTMLButtonElement }

/** A photo's cell: its picture, which opens it, its menu at the foot and under the right button, and — where it can be picked (`pick`) — whether
 * it is, at its corner. While some are picked a press picks (`hand`), and the way to see one large is at its other corner. */
export function cell(lib: string, p: Photo, { open, more, pick = false, picked = false, marks }: { open: (p: Photo) => void; more: () => MenuSection[]; pick?: boolean; picked?: boolean; marks?: Child }): HTMLElement {
  const words = [p.name, when(p)].filter(Boolean).join(' · ');
  const el = h('li', { class: 'shot', 'data-photo': p.id }, h('button', { type: 'button', class: 'shot-open', title: words, 'aria-label': words, onclick: () => open(p) }, thumb(lib, p.id)), marks);
  if (pick) el.append(pickMark(p.name, picked),
    h('button', { type: 'button', class: 'shot-large', 'aria-label': t('{name} 크게 보기', { name: p.name }), title: t('크게 보기'), onclick: () => open(p) }, icon(LARGE)));
  el.append(menuButton(more, t('{name} 의 메뉴', { name: p.name })));
  el.classList.toggle('picked', picked);
  return onMenu(el, more);
}
/** The mark at the corner of what can be picked: a photo, or a folder among them. */
export const pickMark = (name: string, picked: boolean): HTMLElement => h('button', { type: 'button', class: 'shot-pick', role: 'checkbox', 'aria-checked': String(picked), 'aria-label': t('{name} 고르기', { name }) });
const THING = '.shot, .cover', idOf = (el: HTMLElement): string => el.dataset.photo ?? `/${el.dataset.folder}`;
const LARGE = 'M10.5 4a6.5 6.5 0 1 0 0 13a6.5 6.5 0 1 0 0-13M15.5 15.5L20 20M10.5 7.5v6M7.5 10.5h6';
export const setPicked = (el: Element, on: boolean): void => { el.classList.toggle('picked', on); el.querySelector('.shot-pick')?.setAttribute('aria-checked', String(on)); };

/** The photos of a grid under the one hand there is for them (web/shared/1/picks.ts, docs/frame.md §1.7 R34), wherever they stand — and the covers
 * of folders among them, each by its way with a stroke before it (`/2024/05`), which a mouse carries off at once as long as nothing is picked:
 * a press opens one, and picks it once the person has begun to pick; drawn over, they are picked. `all`: they come picked, and the ones
 * that are taken out fade (`begun`: whether one was); `single`: one of them is, by its mark alone.
 * What it gives shows on each whether it is picked: after any change of the pick that is not the hand's own. */
export function hand<K extends number | string = number>(grid: HTMLElement, o: { picked(): Iterable<K>; pick(now: Set<K>): void; all?: boolean; begun?(): boolean; single?: boolean; carried?: boolean }): () => void {
  const choosing = (): boolean => grid.classList.contains('choosing'), ids = (): Set<string> => new Set([...o.picked()].map(String));
  const show = (): void => { const now = ids(); grid.classList.toggle('choosing', o.begun ? o.begun() : now.size > 0); grid.classList.toggle('always', !!o.all); for (const el of grid.querySelectorAll<HTMLElement>(THING)) setPicked(el, now.has(idOf(el))); };
  picks(grid, { one: THING, id: idOf, opens: '.shot-open, .cover-open', light: el => el.matches('.cover'), fixed: el => !el.querySelector('.shot-pick'), begun: o.begun, single: o.single, carried: o.carried,
    picked: ids, pick: now => { o.pick(new Set([...now].map(x => (x.startsWith('/') ? x : Number(x)) as K))); show(); } });
  grid.addEventListener('dblclick', ev => { const x = (ev.target as Element).closest<HTMLElement>('.shot-open, .cover-open'); if (!x || !choosing()) return; if (x.matches('a')) go(x.getAttribute('href')!); else x.parentElement!.querySelector<HTMLElement>('.shot-large')?.click(); });
  return show;
}

/** The photos as large as the window, from one of them. */
export function openPhoto(lib: Library, all: Photo[], p: Photo, acts: Act[] = []): void {
  whole(all.map(x => ({ name: x.name, path: pathOf(lib, x), width: x.width, height: x.height, small: smallOf(lib.id, x.id), said: [when(x), x.folder].filter(Boolean).join(' · ') })), Math.max(0, all.indexOf(p)), { raw: path => rawOf(lib, path), acts });
}
let site: AppContext | null = null;
/** The page is one of this site: what leads from a photo to another app is asked of it. */
export const within = (ctx: AppContext): void => { site = ctx; };
const tab = (href: string): void => { window.open(href, '_blank', 'noopener'); };
/** Where one of a library's photos stands among the others of its folder. */
export const standsAt = (lib: Library, p: Photo): string => `${pageOf(lib.id)}?${new URLSearchParams({ ...(p.folder ? { folder: p.folder } : {}), at: p.name })}`;
/** What can be done with a photo, in the one order it has wherever one is shown (the file view's too, explorer.ts `menu`): seen large, what the
 * page itself is for (`own`), what becomes of it, where else it leads, and — apart — put away. `after`: the page changes files, and is told. */
export function menuOf(lib: Library, all: Photo[], p: Photo, { own = [], large = () => openPhoto(lib, all, p, actsOf(lib, all)), after, drop = after && (() => away(lib, [p], after)) }: { own?: MenuSection[]; large?: () => void; after?: () => unknown; drop?: () => unknown } = {}): MenuSection[] {
  const file = site && fileHref(lib, pathOf(lib, p), site), fixed = lib.ro || !!zipOf(p.folder), there = t('새 탭');
  return [{ items: [{ label: t('크게 보기'), run: large }] }, ...own,
    { items: zipOf(p.folder) ? [] : [{ label: t('내려받기'), run: () => take(filesOf(lib), [pathOf(lib, p)]) }, ...(after && !fixed ? [{ label: t('옮기기…'), run: () => send(lib, [p], after) }] : [])] },
    { items: [{ label: t('폴더에서 보기'), detail: `${folderName(p.folder)} · ${there}`, run: () => tab(standsAt(lib, p)) },
      ...(lib.looks.ready && !zipOf(p.folder) ? [{ label: t('비슷한 사진'), detail: there, run: () => tab(`${pageOf(lib.id)}?like=${p.id}`) }] : []), ...(file ? [{ label: t('파일에서 보기'), detail: there, run: () => tab(file) }] : [])] },
    { items: drop && !fixed ? [{ label: t('지우기…'), danger: true, detail: TRASH, run: async () => { await drop(); } }] : [] }];
}
/** And at the top of the window while it is seen large, in the same order: what the page is for (`own`), another folder, the ones like it, its
 * file, away. What leaves the page opens beside it, where the page has no way of its own (`like`, `file`). */
export function actsOf(lib: Library, all: Photo[], { own = [], move, like, file, drop }: { own?: Act[]; move?: (p: Photo) => unknown; like?: (p: Photo) => unknown; file?: (p: Photo) => unknown; drop?: (p: Photo) => unknown } = {}): Act[] {
  const one = (run: (x: Photo) => unknown, stay = false) => (y: { path: string }, shut: () => void): void => { const x = all.find(z => pathOf(lib, z) === y.path); if (x) { if (!stay) shut(); void run(x); } };
  const fixed = lib.ro || all.some(p => zipOf(p.folder)), at = site && fileHref(lib, '', site);
  return [...own, ...(move && !fixed ? [{ sign: MOVE, label: t('옮기기…'), key: 'm', run: one(move) }] : []),
    ...(lib.looks.ready ? [{ sign: LIKE, label: t('비슷한 사진'), spare: true, run: like ? one(like) : one(x => tab(`${pageOf(lib.id)}?like=${x.id}`), true) }] : []),
    ...(at ? [{ sign: FILE, label: t('파일에서 보기'), spare: true, run: file ? one(file) : one(x => tab(fileHref(lib, pathOf(lib, x), site!)), true) }] : []),
    ...(drop && !fixed ? [{ sign: AWAY, label: t('지우기…'), run: one(drop) }] : [])];
}
/** The address of a photo's own bytes, by its way in the storage place: the files app's, or, of a page in a zip, this one's. */
export const rawOf = (lib: Library, path: string): string => `${zipOf(path) ? `${API}/${lib.id}/page` : `${filesOf(lib)}/raw`}?path=${encodeURIComponent(path)}`;
/** The page of the files app that shows a photo, or a folder; of a page in a zip, the zip. */
export const fileHref = (lib: Library, path: string, ctx: AppContext): string => { const at = ctx.href('storage', lib.place); return at ? `${at}?path=${encodeURIComponent(zipOf(path) || path)}` : ''; };
/** Where a photo is in its storage place, as the files app names it. */
export const pathOf = (lib: Library, p: { folder: string; name: string }): string => [fullOf(lib, p.folder), p.name].filter(Boolean).join('/');
/** The files API of the storage place a library is in: a photo is a file there like any other. */
export const filesOf = (lib: Library): string => `/vault/api/v1/storage/${lib.place}/files`;

// ── picking a folder ──────────────────────────────────────────────────────

/** A folder of the library picked by its name, or a new one written (`make`). `any`: not those photos are suggested into alone;
 * `top`: the library's own too. */
export async function pickFolder(lib: Library, title: string, { now = '', make = false, any = false, top = false, ok }: { now?: string; make?: boolean; any?: boolean; top?: boolean; ok?: string } = {}): Promise<string | null> {
  const field = h('input', { type: 'text', autocomplete: 'off', value: now, placeholder: make ? t('폴더 이름으로 찾거나 새 이름 쓰기') : t('폴더 이름으로 찾기'), 'aria-label': t('폴더') });
  const list = h('ul', { class: 'folder-pick', role: 'listbox', 'aria-label': t('폴더') });
  const said = h('p', { role: 'status', class: 'muted small' });
  const clean = (): string => field.value.split('/').map(x => x.trim()).filter(Boolean).join('/');
  let chosen: string | null = now || null;
  const draw = (): void => {
    const sought = seeker(field.value), may = any ? [...nodes(lib).values()].filter(n => (n.path || n.own || top) && !zipOf(n.path)).map(n => ({ path: n.path, n: n.all })).sort((a, b) => a.path.localeCompare(b.path, undefined, { numeric: true })) : lib.folders.filter(f => f.target), fit = may.filter(f => sought(f.path));
    const exact = may.some(f => f.path === clean());
    chosen = exact ? clean() : make && clean() ? clean() : null;
    long(list, exact ? may : fit, f => h('li', { role: 'option', 'aria-selected': String(f.path === chosen) },  // all of them, as the end comes (R39)
      h('button', { type: 'button', onclick: () => { field.value = f.path; draw(); } }, mark({ name: '', kind: 'dir' }), h('span', null, folderName(f.path)), h('span', { class: 'badge' }, num(f.n)))), { same: true });
    list.querySelector('[aria-selected=true]')?.scrollIntoView({ block: 'nearest' });
    const twin = chosen !== null && !exact && may.find(f => f.path.toLowerCase() === chosen!.toLowerCase());  // two folders, easily taken for one
    replace(said, chosen === null ? (clean() && t('그런 폴더가 없습니다.')) : !exact && [tag(t('새 폴더')), ' ', chosen, twin && [' · ', t('대소문자만 다른 폴더가 있습니다:'), ' ', h('button', { type: 'button', class: 'link', onclick: () => { field.value = twin.path; draw(); } }, twin.path)]]);
  };
  field.addEventListener('input', draw);
  draw();
  const body = h('div', { class: 'folder-picker' }, field, said, list);
  if (!await dialog(title, body, { ok: ok ?? t('고르기') })) return null;
  return chosen;
}
