// A folder's pictures read as the pages of a book (web/shared/1/reader.ts): where the person is in each and how they read
// them is kept by the service, theirs alone, so a book begun on one device goes on on another.

import { go, h, message, flash, num } from '/auth/static/site.js';
import type { AppContext } from '/auth/static/site.js';
import { HOW, read } from './reader';
import type { Book, How } from './reader';
import { t } from './i18n';
import { FILE, LIKE } from './signs';
import { API, fileHref, folderName, pageOf, pathOf, photos, rawOf, smallOf, smalls, thumb } from './lib';
import type { Library, Photo, Place } from './lib';
import { above, nameOf, nodeOf, ways } from './tree';

/** All the pages of a folder, in order. */
export async function pagesOf(lib: Library, folder: string): Promise<Photo[]> {
  const out: Photo[] = [];
  for (;;) {
    const d = await photos.post(`/${lib.id}/find`, { folder, order: 'name', offset: out.length, n: 1000 });
    out.push(...d.photos);
    if (!d.photos.length || out.length >= d.total) return out;
  }
}

/** A book by its name and its series'. */
const called = (folder: string): string => folder.split('/').slice(-2).map(nameOf).join(' / ') || folderName(folder);
/** Where a way of reading is kept: with the series a book is of — the folder it is in — or, where that is the top, with the book. */
const series = (folder: string): string => above(folder) || folder;
/** How the books of a folder are read, when that was said of it or of a folder it is in. */
export function wayOf(lib: Library, folder: string): How | null {
  for (const w of ways(folder).reverse()) { const x = lib.ways.find(y => y.folder === w); if (x) return x.how; }
  return null;
}
/** And when it was not: as the book nearest to it in the tree is — another series of the same shelf — else as all of them are,
 * where they are all read one way. */
function howOf(lib: Library, folder: string): How {
  const said = wayOf(lib, folder);
  if (said) return said;
  const near = (w: string): number => { const a = folder.split('/'), b = w.split('/'); let n = 0; while (n < a.length && a[n] === b[n]) n++; return n; };
  const most = Math.max(0, ...lib.ways.map(w => near(w.folder)));
  if (most) return lib.ways.find(w => near(w.folder) === most)!.how;
  const plain: How = nodeOf(lib, folder)?.book ? HOW : { ...HOW, lay: 'one' }, first = lib.ways[0]?.how;
  return first ? Object.fromEntries(Object.entries(plain).map(([k, v]) => { const x = first[k as keyof How]; return [k, lib.ways.every(w => w.how[k as keyof How] === x) ? x : v]; })) as unknown as How : plain;
}
export const placeOf = (lib: Library, folder: string): Place | undefined => lib.reading.find(r => r.folder === folder);
export const finished = (p: Place | undefined): boolean => !!p && p.at >= p.of - 1;

/** A picture as a few dots, to tell whether two look the same. */
async function dots(src: string): Promise<number[]> {
  const img = new Image(), n = 12, at = new OffscreenCanvas(n, n).getContext('2d', { willReadFrequently: true })!;
  img.src = src;
  await img.decode();
  at.drawImage(img, 0, 0, n, n);
  const px = at.getImageData(0, 0, n, n).data;
  return [...px].filter((_, i) => i % 4 < 3);
}
const same = (a: number[], b: number[]): boolean => a.reduce((s, x, i) => s + Math.abs(x - b[i]), 0) / a.length < 6;
const FIRST = 12;  // how far into a book a page of its own is looked for

/** A book as it is shown to whoever ends the one before it: by its cover — or, where every book of the series begins with the
 * same page, by the first one of its own, for that page says nothing of which it is. */
function faceOf(lib: Library, folder: string, before: string): HTMLImageElement {
  const cover = nodeOf(lib, folder)!.cover!, was = nodeOf(lib, before)?.cover, img = thumb(lib.id, cover);
  if (typeof was === 'number') void (async () => {
    const both = await smalls(lib.id, [was, cover]), [a, b] = [both.get(was), both.get(cover)];
    if (!a || !b) return;
    const old = await dots(a);
    if (!same(old, await dots(b))) return;
    const some = (await photos.post(`/${lib.id}/find`, { folder, order: 'name', offset: 1, n: FIRST })).photos as Photo[], at = await smalls(lib.id, some.map(p => p.id));
    for (const p of some) { const src = at.get(p.id); if (src && !same(old, await dots(src))) { img.dataset.id = String(p.id); img.src = src; return; } }
  })().catch(() => { /* its cover stands */ });
  return img;
}

/** The book after (or before) one: the next folder of photos in the tree's order. */
export function besideOf(lib: Library, folder: string, by: 1 | -1): string | null {
  const all = lib.folders.filter(f => !f.path.startsWith('/')), i = all.findIndex(f => f.path === folder);
  return i < 0 ? null : all[i + by]?.path ?? null;
}
/** What the person would read on with, under a folder: the book they were in last, or the one after it when they had read it through. */
export function goesOn(lib: Library, top: string): { folder: string; at: number; of: number } | null {
  const last = lib.reading.find(r => (top === '' || r.folder === top || r.folder.startsWith(`${top}/`)) && nodeOf(lib, r.folder)?.own);
  if (!last) return null;
  if (!finished(last)) return last;
  const next = besideOf(lib, last.folder, 1);
  if (next === null || (top && next !== top && !next.startsWith(`${top}/`))) return null;
  const p = placeOf(lib, next);
  return finished(p) ? null : { folder: next, at: p?.at ?? 0, of: nodeOf(lib, next)!.own };
}

/** What the reader was closed at, for the page that is drawn after it. */
export let came: { folder: string; page: number } | null = null;
export const forget = (): void => { came = null; };

/** Opens a book: at a page, or where the person was in it. `pushed`: this window went to the reader's address from the folder's. */
export async function open(lib: Library, ctx: AppContext, folder: string, start: number | null, pushed: boolean): Promise<void> {
  const ids = new Map<string, number>();
  async function book(of: string, start_: number | null): Promise<Book> {
    const pages = await pagesOf(lib, of), was = placeOf(lib, of);
    ids.clear();
    for (const p of pages) ids.set(pathOf(lib, p), p.id);
    const named = was && !finished(was) ? pages.findIndex(p => p.name === was.page) : -1;  // by its name: pages may have come in before it
    return { name: called(of), pages: pages.map(p => ({ name: p.name, path: pathOf(lib, p), width: p.width, height: p.height })), how: howOf(lib, of), key: of,
      at: start_ ?? (named >= 0 ? named : was && !finished(was) ? was.at : 0), for: above(of) && nodeOf(lib, above(of))!.kids.length > 1 ? nameOf(above(of)) : '' };
  }
  let waits: { folder: string; page: string; at: number; of: number } | null = null, soon = 0, at = 0, now = folder;
  const send = (path: string, d: unknown): void => { void fetch(`${API}/${lib.id}/${path}`, { method: 'PUT', credentials: 'same-origin', keepalive: true, headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'fetch' }, body: JSON.stringify(d) }).catch(() => { /* the next page is kept with the next */ }); };
  const flush = (): void => { window.clearTimeout(soon); if (waits) send('reading', waits); waits = null; };
  const hidden = (): void => { if (document.hidden) flush(); };
  document.addEventListener('visibilitychange', hidden);
  try {
    const first = await book(folder, start);
    if (!first.pages.length) { flash('error', t('이 폴더에는 사진이 없습니다.')); return; }
    read(first, {
      raw: path => rawOf(lib, path),
      small: path => smallOf(lib.id, ids.get(path) ?? 0),
      at(i, b) {
        if (b.key !== now) { flush(); now = b.key; history.replaceState(history.state, '', `${pageOf(lib.id)}?${new URLSearchParams({ folder: now, read: '1' })}`); }
        at = i;
        waits = { folder: b.key, page: b.pages[i].name, at: i, of: b.pages.length };
        lib.reading = [{ ...waits, seen: Date.now() / 1000 }, ...lib.reading.filter(r => r.folder !== b.key)];
        window.clearTimeout(soon);
        soon = window.setTimeout(flush, 1200);
      },
      how(how, b) { const of = series(b.key); lib.ways = [{ folder: of, how }, ...lib.ways.filter(w => w.folder !== of)]; send('ways', { folder: of, how }); },
      beside(by, b) {
        const next = besideOf(lib, b.key, by);
        return next === null ? null : { name: above(next) === above(b.key) ? nameOf(next) : called(next), about: t('{n}쪽', { n: num(nodeOf(lib, next)!.own) }), face: () => faceOf(lib, next, b.key), open: () => book(next, null) };
      },
      acts: [
        ...(lib.looks.ready && !nodeOf(lib, folder)?.book ? [{ sign: LIKE, label: t('비슷한 사진'), run: (p: { path: string }, shut: () => void) => { const id = ids.get(p.path); shut(); if (id) go(`${pageOf(lib.id)}?like=${id}`); } }] : []),
        { sign: FILE, label: t('파일에서 보기'), run: (p: { path: string }, shut: () => void) => { const to = fileHref(lib, p.path, ctx); if (to) { shut(); go(to); } } },
      ],
      shut() {
        flush();
        document.removeEventListener('visibilitychange', hidden);
        if (!new URLSearchParams(location.search).has('read')) return;  // the page was left
        came = { folder: now, page: at };
        if (pushed) history.back(); else ctx.move(`${pageOf(lib.id)}?${new URLSearchParams({ folder: now })}`);
      },
    });
  } catch (e) { flash('error', message(e)); document.removeEventListener('visibilitychange', hidden); }
}
export const readHref = (lib: Library, folder: string): string => `${pageOf(lib.id)}?${new URLSearchParams({ folder, read: '1' })}`;
export const bar = (p: Place): HTMLElement => { const b = h('span', { class: 'read-bar', role: 'img', 'aria-label': t('{n} / {all} 쪽', { n: p.at + 1, all: p.of }) }, h('span')); (b.firstElementChild as HTMLElement).style.width = `${100 * (p.at + 1) / p.of}%`; return b; };
