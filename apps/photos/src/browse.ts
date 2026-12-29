// A library's photos. As the folders they are in: a folder shows the folders in it by their covers, then its own pictures in
// the order of their names, and one goes in level by level, or reads it as a book. Or all of them at once, the newest first;
// the ones like a photo, of the library or of the person's own device; the ones that hold to some conditions. Photos picked
// here are moved here too.

import { act, button, choice, dialog, empty, flash, go, h, keys, main, menuButton, message, num, replace, tag, title } from '/auth/static/site.js';
import type { AppContext, MenuItem } from '/auth/static/site.js';
import { beside } from '/apps/site/shared/1/beside.js';
import { explorer } from '/apps/site/shared/1/explorer.js';
import { mark } from '/apps/site/shared/1/filekind.js';
import { bar as readBar, came, finished, forget, goesOn, open, placeOf, readHref, wayOf } from './book';
import { NONE, conditions, reads } from '/apps/site/shared/1/conditions.js';
import type { Kit, Where } from '/apps/site/shared/1/conditions.js';
import { kitOf } from './kit';
import { t } from './i18n';
import { bookish, cell, fileHref, folderName, head, openPhoto, pageOf, pathOf, photos, pickFolder, setPicked, thumb } from './lib';
import type { Library, Photo } from './lib';
import { asking, helping, helps, setHelps } from './look';
import { above, nameOf, nodeOf, ways, zipOf } from './tree';
import type { Node } from './tree';

export const LIKE = 'M4 8h9v9H4zM11 8V5h9v9h-3', MOVE = 'M3 7h6l2 2h10v9H3zM10 13.5h6M13.5 11l2.5 2.5-2.5 2.5', FILE = 'M7 3h7l4 4v14H7zM14 3v4h4';
const PAGE = 120, LIKELY = 200;
let was = '';  // the folder that was shown last: going up, one sees where one came from

/** Moves photos into a folder, says what became of it, and offers the way back. True when something moved. */
export async function move(lib: Library, some: { id: number; to: string }[], after: () => void): Promise<boolean> {
  const r = await photos.post(`/${lib.id}/move`, { moves: some });
  if (r.left.length) void dialog(t('{n}장은 그대로 두었습니다', { n: r.left.length }), h('ul', { class: 'plain small' }, r.left.slice(0, 20).map((x: { path: string; why: string }) => h('li', null, h('code', null, x.path.split('/').pop()), ' ', x.why))), { justClose: true });
  if (r.moved) flash('ok', t('사진 {n}장을 옮겼습니다.', { n: r.moved }), { label: t('되돌리기'), run: () => void act(null, async () => { await photos.post(`/${lib.id}/undo`, { batch: r.batch }); after(); }) });
  return r.moved > 0;
}

export async function browse(id: string, ctx: AppContext): Promise<void> {
  let lib: Library = await photos.get(`/${id}`);
  let kit: Kit | null = null;
  const asked = new URLSearchParams(location.search), reading = asked.has('read');
  let folder = asked.get('folder') ?? '', deep = asked.has('all'), byTime = asked.get('by') === 'time', like: number | null = Number(asked.get('like')) || null, where: Where = NONE;
  let own: { look: string } | { picture: string } | null = null, face = '';  // a photo of the person's own that is searched by
  let all: Photo[] = [], total = 0, turn = 0, loading = false, upTo = 0;
  if (came && !reading) { if (came.folder !== folder) history.replaceState(history.state, '', `${pageOf(id)}?${new URLSearchParams({ folder: folder = came.folder })}`); upTo = came.page + 1; }
  forget();
  const picked = new Set<number>();
  let anchor = -1;

  const grid = h('ul', { class: 'shots' }), bar = h('div', { class: 'shots-bar' }), end = h('div', { class: 'shots-end' }), note = h('div');
  const way = h('nav', { class: 'crumbs', 'aria-label': t('폴더의 길') }), tiles = h('ul', { class: 'covers' }), list = h('div'), page = h('div', { class: 'photos-page' }), help = h('div');

  const byLook = (): boolean => like !== null || own !== null;
  /** All at once, not a folder's own: asked for, or searched. */
  const flat = (): boolean => deep || byLook() || where.of.length > 0;
  const here = (): Node | undefined => nodeOf(lib, folder);
  const asBook = (): boolean => !flat() && (!!here()?.book || wayOf(lib, folder) !== null);
  const nowWhere = (): Where => {
    if (!folder || byLook()) return where;
    const inside = { field: 'folder', op: 'in', value: folder };
    return where.any && where.of.length > 1 ? { any: false, of: [...where.of, inside] } : { any: false, of: [...where.of, inside] };
  };

  async function more(): Promise<void> {
    if (loading || (all.length && (all.length >= total || (byLook() && all.length >= LIKELY)))) return;
    if (!flat() && !here()?.own) { drawNote(); return; }
    loading = true;
    const mine = turn;
    try {
      const n = Math.max(PAGE, upTo && upTo + 24);
      const d = await photos.post(`/${id}/find`, flat() ? { ...(own ?? (like !== null ? { like } : {})), where: nowWhere(), offset: all.length, n: PAGE } : { folder, order: byTime ? 'time' : 'name', offset: all.length, n });
      if (mine !== turn) return;
      total = d.total;
      const next = d.photos as Photo[], from = all.length, book = asBook();
      all = [...all, ...next];
      grid.append(...next.map((p, i) => cell(id, p, { open: show, pick: lib.ro || book || zipOf(p.folder) ? undefined : pick, picked: picked.has(p.id), marks: book && h('span', { class: 'shot-no' }, from + i + 1) })));
      if (upTo) { const at = grid.children[upTo - 1]; upTo = 0; at?.classList.add('came'); at?.scrollIntoView({ block: 'center' }); }
      drawNote(); drawBar();
    } catch (e) { if (mine === turn) { replace(note, empty(message(e))); total = 0; } } finally { loading = false; }
    if (mine === turn && end.isConnected && end.getBoundingClientRect().top < innerHeight + 800 && all.length < total) void more();
  }
  function drawNote(): void {
    replace(note, !all.length && !(!flat() && here()?.kids.length) && empty(flat() && lib.photos ? t('맞는 사진이 없습니다.') : lib.working ? t('사진을 찾는 중입니다. 읽는 대로 보입니다.') : t('이 폴더에는 사진이 없습니다.')));
  }
  function again(): void {
    turn++; loading = false; all = []; total = 0; picked.clear();
    replace(grid); drawWay(); drawTiles(); drawBar();
    grid.classList.toggle('pages', asBook());
    void more();
  }
  const address = (o: { folder: string; deep?: boolean; like?: number | null }): string => {
    const q = new URLSearchParams([...(o.folder ? [['folder', o.folder]] : []), ...(o.deep ? [['all', '1']] : []), ...(o.like ? [['like', String(o.like)]] : []), ...(byTime && !o.deep && !o.like ? [['by', 'time']] : [])]);
    return `${pageOf(id)}${q.size ? `?${q}` : ''}`;
  };
  /** The page as it is asked for now: its address says it, so that the way back and a link lead to it. */
  function to(change: { folder?: string; deep?: boolean; like?: number | null }): void {
    if ('like' in change) { like = change.like!; own = null; }
    if (change.folder !== undefined) { folder = change.folder; where = NONE; }
    if (change.deep !== undefined) deep = change.deep;
    ctx.move(address({ folder, deep, like }));
    drawFolders(); again();
    if (!back()) window.scrollTo(0, 0);
  }
  /** Gone up: the folder one was in is in sight, and has the focus. */
  function back(): boolean {
    const from = was, up = from !== folder && (folder === '' ? from !== '' : from.startsWith(`${folder}/`));
    was = folder;
    const child = up && !flat() ? ways(from).find(w => above(w) === folder) : undefined, el = child && tiles.querySelector<HTMLElement>(`[data-folder="${CSS.escape(child)}"] a`);
    if (!el) return false;
    el.scrollIntoView({ block: 'center' });
    el.focus({ preventScroll: true });
    return true;
  }
  /** A link of the page's own: pressed plainly it is drawn here, else it is the browser's. */
  const step = (href: string, run: () => void): Record<string, unknown> => ({ href, onclick: (ev: MouseEvent) => { if (ev.button || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return; ev.preventDefault(); run(); } });
  const enter = (path: string) => step(address({ folder: path }), () => to({ folder: path, deep: false, like: null }));

  const acts = [
    { sign: LIKE, label: t('비슷한 사진'), run: (p: { path: string }, shut: () => void) => { const x = all.find(y => pathOf(lib, y) === p.path); if (x) { shut(); to({ like: x.id, folder: '' }); } } },
    ...(lib.ro ? [] : [{ sign: MOVE, label: t('옮기기…'), run: (p: { path: string }, shut: () => void) => { const x = all.find(y => pathOf(lib, y) === p.path); if (x) { shut(); void moveSome([x]); } } }]),
    { sign: FILE, label: t('파일에서 보기'), run: (p: { path: string }, shut: () => void) => { const at = fileHref(lib, p.path, ctx); if (at) { shut(); go(at); } } },
  ].filter(a => a.sign !== LIKE || lib.looks.ready);
  const show = (p: Photo): void => { if (asBook()) void book(folder, all.indexOf(p)); else openPhoto(lib, all, p, acts); };
  /** Reads a folder: at a page of it, or where the person was. Its address is the reader's, so the way back closes it. */
  async function book(of: string, at: number | null): Promise<void> {
    if (ctx.move(readHref(lib, of))) await open(lib, ctx, of, byTime ? null : at, true);
  }

  function pick(p: Photo, on: boolean, through: boolean): void {
    const at = all.indexOf(p), run = through && anchor >= 0 ? all.slice(Math.min(anchor, at), Math.max(anchor, at) + 1) : [p];
    for (const x of run) { if (on) picked.add(x.id); else picked.delete(x.id); }
    anchor = at;
    for (const el of grid.children) setPicked(el, picked.has(Number((el as HTMLElement).dataset.photo)));
    drawBar();
  }
  const pickNone = (): void => { picked.clear(); for (const el of grid.children) setPicked(el, false); drawBar(); };

  async function moveSome(some: Photo[]): Promise<void> {
    if (some.some(p => zipOf(p.folder))) { flash('error', t('zip 안의 그림은 옮기지 않습니다.')); return; }
    const f = await pickFolder(lib, t('옮길 폴더'), { make: true, ok: t('옮기기') });
    if (f === null) return;
    await act(null, async () => { if (await move(lib, some.map(p => ({ id: p.id, to: f })), () => void fresh())) await fresh(); });
  }
  /** The library as it is now, and the photos again. */
  async function fresh(): Promise<void> { lib = await photos.get(`/${id}`); drawFolders(true); drawHead(); again(); }

  async function byOwn(file: File): Promise<void> {
    replace(note, h('p', { role: 'status', class: 'muted' }, t('사진을 살펴보는 중…')));
    try {
      own = await asking(file);
      like = null; folder = '';  // in all of them, wherever one was looking
      drawFolders();
      if (face) URL.revokeObjectURL(face);
      face = URL.createObjectURL(file);
      again();
    } catch (e) { replace(note, empty(message(e))); }
  }
  const choose = (): void => {
    const input = h('input', { type: 'file', accept: 'image/*', hidden: true, onchange: () => { const f = input.files?.[0]; input.remove(); if (f) void byOwn(f); } });
    input.addEventListener('cancel', () => input.remove());
    document.body.append(input);
    input.click();
  };
  async function ask(): Promise<void> {
    kit ??= kitOf(() => lib, (await photos.get(`/${id}/policy`)).tables);
    let next = where;
    if (await dialog(t('조건으로 찾기'), conditions(kit, where, w => { next = w; }), { ok: t('찾기') })) { where = next; again(); }
  }

  // ── where one is ──
  function drawWay(): void {
    const line = ['', ...ways(folder)];
    replace(way, byLook() ? [] : line.map((w, i) => [i > 0 && h('span', { class: 'muted', 'aria-hidden': 'true' }, '/'),
      h('a', { ...enter(w), 'aria-current': i === line.length - 1 ? 'page' : null }, i === 0 && mark({ name: '', kind: 'dir' }), w === '' ? lib.name : nodeOf(lib, w)?.name ?? nameOf(w))]));
    title(`${folder ? `${nameOf(folder)} · ` : ''}${lib.name} · ${t('사진')}`);
  }
  const count = (n: Node): string => [zipOf(n.path) === n.path && n.path.slice(-3).toLowerCase(), n.kids.length > 0 && t('폴더 {n}', { n: num(n.kids.length) }), n.all > 0 && (n.book ? t('{n}쪽', { n: num(n.all) }) : t('{n}장', { n: num(n.all) }))].filter(Boolean).join(' · ');
  function tile(n: Node): HTMLElement {
    const p = n.own ? placeOf(lib, n.path) : undefined, through = n.full.filter(f => finished(placeOf(lib, f.path))).length, read = through === n.full.length;
    return h('li', { class: `cover${n.book ? ' book' : ''}${n.kids.length ? ' many' : ''}`, 'data-folder': n.path },
      h('a', { ...enter(n.path), class: 'cover-open', title: n.name }, h('span', { class: 'cover-face' }, n.cover !== null && thumb(id, n.cover), read ? h('span', { class: 'cover-read' }, t('다 읽음')) : p && readBar(p)),
        h('span', { class: 'cover-name' }, n.name), h('span', { class: 'small muted' }, count(n), !read && n.full.length > 1 && through > 0 && ` · ${t('{n}권 읽음', { n: num(through) })}`), n.waiting && tag(t('정리 전'))),
      n.book && n.own > 0 && h('a', { ...step(readHref(lib, n.path), () => void book(n.path, null)), class: 'cover-go', 'aria-label': t('{name} 읽기', { name: n.name }), title: t('읽기') }, '▶'));
  }
  function drawTiles(): void {
    const kids = flat() ? [] : here()?.kids ?? [];
    replace(tiles, kids.map(tile));
    tiles.hidden = !kids.length;
  }

  function drawBar(): void {
    if (picked.size > 0 !== bar.classList.contains('picking')) {  // on a phone it goes to the foot then: its place is kept, and the photos stay where they are
      const at = grid.getBoundingClientRect().top;
      bar.classList.toggle('picking', picked.size > 0);
      body.style.setProperty('--bar', '0px');
      body.style.setProperty('--bar', `${at - grid.getBoundingClientRect().top}px`);
    }
    if (picked.size) {
      const some = all.filter(p => picked.has(p.id));
      replace(bar, h('strong', { class: 'picked' }, t('{n}장 고름', { n: picked.size })), button(t('옮기기…'), () => moveSome(some)),
        some.length === 1 && lib.looks.ready && button(t('비슷한 사진'), () => to({ like: some[0].id, folder: '' }), 'secondary'), button(t('고르기 해제'), pickNone, 'link'));
      return;
    }
    const by = own ? h('img', { src: face, alt: '', class: 'shots-face' }) : like !== null ? h('span', { class: 'shots-face' }, thumb(id, like)) : null;
    const n = here(), on = byLook() || deep ? null : goesOn(lib, folder), plain = !flat();
    replace(bar, by, byLook() ? h('strong', null, t('이 사진과 닮은 순서')) : [choice([['tree', t('폴더')], ['all', t('모두')]], deep ? 'all' : 'tree', v => to({ deep: v === 'all' }), { 'data-row': 'photos-view' }), h('span', { class: 'muted small' }, flat() ? total > 0 && t('{n}장', { n: num(total) }) : n && count(n))],
      where.of.map((c, i) => h('button', { type: 'button', class: 'chip', title: t('이 조건 빼기'), onclick: () => { where = { ...where, of: where.of.filter((_, j) => j !== i) }; again(); } }, kit && reads(kit, c), ' ×')),
      h('span', { class: 'actions' }, byLook() && button(t('폴더로 돌아가기'), () => to({ like: null }), 'link'),
        on && plain && button([t('이어 읽기'), on.folder !== folder && nameOf(on.folder), `${on.at + 1}/${on.of}`].filter(Boolean).join(' · '), () => book(on.folder, null)),
        plain && !!n?.own && (n.book || (all.length > 3 && all.every(p => !p.camera))) && (!on || on.folder !== folder) && button(finished(placeOf(lib, folder)) ? t('다시 읽기') : t('책으로 보기'), () => book(folder, null), on ? 'secondary' : ''),
        lib.looks.ready && button(t('사진으로 찾기…'), choose, 'secondary'), !bookish(lib) && button(t('조건…'), ask, 'secondary'),
        menuButton(() => [{ title: folder ? folderName(folder) : '', items: folderItems() }, { items: [{ label: t('폴더 다시 보기'), detail: t('밖에서 넣은 사진 찾기'), run: () => act(null, async () => { await photos.post(`/${id}/look-again`); await fresh(); }) },
          ...(lib.looks.ready ? [{ label: t('이 기기에서 살펴보기'), detail: helps() ? t('켜짐') : t('꺼짐'), run: () => { setHelps(!helps()); drawHead(); flash('ok', helps() ? t('사진으로 찾을 때 이 기기가 살펴보고, 사이트에는 숫자만 보냅니다.') : t('사진으로 찾을 때 사이트가 살펴봅니다.')); } }] : []),
          ...(lib.wrong ? [{ label: t('읽지 못한 파일'), detail: num(lib.wrong), run: faults }] : [])] }], t('이 사진 폴더의 메뉴'))));
  }
  /** What can be done with the folder that is open. */
  function folderItems(): MenuItem[] {
    const n = here(), inOne = zipOf(folder) || lib.books.find(b => b !== folder && (b === '' || folder.startsWith(`${b}/`)));
    return flat() || !n ? [] : [
      ...(n.own ? [{ label: t('책으로 보기'), run: () => void book(folder, null) }] : []),
      ...(placeOf(lib, folder) ? [{ label: t('읽은 자리 지우기'), run: () => act(null, async () => { await photos.put(`/${id}/reading`, { folder, at: -1 }); await fresh(); }) }] : []),
      ...(n.own ? [{ label: byTime ? t('이름 순으로 놓기') : t('찍은 때 순으로 놓기'), run: () => { byTime = !byTime; to({}); } }] : []),
      ...(inOne === undefined ? [{ label: t('만화·스캔한 책 폴더'), detail: lib.books.includes(folder) ? t('켜짐') : t('꺼짐'), run: () => act(null, async () => {
        const on = !lib.books.includes(folder);
        await photos.patch(`/${id}`, { books: on ? [...lib.books.filter(b => !(folder === '' || b.startsWith(`${folder}/`))), folder] : lib.books.filter(b => b !== folder) });
        await fresh();
        flash('ok', on ? t('이 폴더의 그림은 책의 쪽으로 봅니다. 모습을 살펴보지 않고, 정리에서도 뺍니다.') : t('이 폴더의 그림을 사진으로 봅니다.'));
      }) }] : []),
      { label: t('여러 폴더 정하기…'), run: () => go(`${pageOf(id, 'policy')}#folders`) }];
  }
  async function faults(): Promise<void> {
    const d = await photos.get(`/${id}/faults`);
    await dialog(t('읽지 못한 파일'), h('ul', { class: 'plain small faults' }, d.faults.map((f: { path: string; why: string }) => h('li', null, h('code', null, f.path), h('br'), h('span', { class: 'muted' }, f.why)))), { justClose: true });
  }

  // ── the folders as a tree, beside ──
  const find = h('input', { type: 'search', placeholder: t('폴더 찾기'), 'aria-label': t('폴더 찾기'), oninput: () => drawFolders() });
  const no = (): Promise<never> => Promise.reject(new Error(t('여기서는 바꾸지 않습니다.')));
  const entry = (n: Node) => ({ name: n.name, path: n.path, kind: 'dir' as const, leaf: !n.kids.length, note: num(n.all) });
  const tree = explorer({ id: `photos-${id}`, list: dir => (nodeOf(lib, dir)?.kids ?? []).map(entry), href: e => address({ folder: e.path }), mkdir: no, move: no, remove: no, removal: () => null, ro: true,
    extra: e => (nodeOf(lib, e.path)?.own ? [{ label: t('책으로 보기'), run: () => void book(e.path, null) }] : []) }, { changed: () => true });
  list.addEventListener('click', ev => {
    const a = (ev.target as Element).closest<HTMLAnchorElement>('a[href]');
    if (!a || ev.button || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;
    ev.preventDefault();
    to({ folder: new URL(a.href).searchParams.get('folder') ?? '', deep: false, like: null });
  });
  const root = h('p', { class: 'tree-top' }, h('a', { href: pageOf(id) }, mark({ name: '', kind: 'dir' }), lib.name));
  let words = '';
  function drawFolders(changed = false): void {
    const now = find.value.toLowerCase().split(/\s+/).filter(Boolean);
    if (now.length) replace(list, h('ul', { class: 'tree explorer' }, lib.folders.filter(f => now.every(w => f.path.toLowerCase().includes(w))).slice(0, 300).map(f => h('li', { class: f.path === folder ? 'current' : null }, mark({ name: '', kind: 'dir' }), h('a', { href: address({ folder: f.path }) }, folderName(f.path)), h('span', { class: 'badge' }, num(f.n))))));
    else if (words || !list.childElementCount) replace(list, root, tree.tree);
    words = now.join(' ');
    root.classList.toggle('current', !folder && !byLook());
    if (changed) void tree.refresh();
    void tree.reveal(byLook() ? '' : folder).then(() => side.show());
    side.name(nameOf(folder));
  }
  const side = beside(page, h('div', null, find, list), list, t('폴더'));
  const body = h('div', { class: 'photos-body' }, way, bar, tiles, note, grid, end);
  page.append(side.el, body);

  // a photo dropped anywhere on the page is searched by
  page.addEventListener('dragover', ev => { if (lib.looks.ready && ev.dataTransfer?.types.includes('Files')) { ev.preventDefault(); page.classList.add('drop'); } });
  page.addEventListener('dragleave', ev => { if (!page.contains(ev.relatedTarget as globalThis.Node)) page.classList.remove('drop'); });
  page.addEventListener('drop', ev => {
    page.classList.remove('drop');
    const f = [...(ev.dataTransfer?.files ?? [])].find(x => x.type.startsWith('image/'));
    if (f && lib.looks.ready) { ev.preventDefault(); void byOwn(f); }
  });
  new IntersectionObserver(es => { if (es.some(e => e.isIntersecting)) void more(); }, { rootMargin: '800px' }).observe(end);
  keys([{ key: 'Escape', label: t('고르기 해제'), run: pickNone, when: () => picked.size > 0 },
    { key: 'Alt+ArrowUp', label: t('한 단계 위로'), run: () => to({ folder: above(folder), deep: false, like: null }), when: () => !!folder }]);

  const top = h('div');
  const drawHead = (): void => { replace(top, head(lib)); replace(help, helping(lib, () => void fresh())); };
  drawHead(); drawFolders();
  replace(main(), top, help, page);
  again(); back();
  if (reading) void open(lib, ctx, folder, null, false);

  // while the folders are walked, the photos that are new show as they come; while they are read, each picture comes to its place
  // by itself (lib.ts), and the page is not drawn again under whoever looks at it
  const look = async (): Promise<void> => {
    if (!page.isConnected) return;
    if (!document.hidden) {
      const now: Pick<Library, 'photos' | 'look' | 'looked' | 'working'> = await photos.get(`/${id}/now`).catch(() => lib);
      const free = !picked.size && !document.querySelector('dialog[open]') && window.scrollY < 200, more_ = now.photos !== lib.photos;
      if ((more_ && free) || (!now.working && lib.working)) {
        lib = await photos.get(`/${id}`).catch(() => lib);
        drawFolders(true); drawHead();
        if (free && (more_ || flat()) && all.length < 2 * PAGE) again();  // by the time they were taken, which is known now
      } else if (help.firstElementChild) help.firstElementChild.dispatchEvent(new CustomEvent('now', { detail: now }));
      else if (now.looked < now.look) { lib = { ...lib, look: now.look, looked: now.looked }; drawHead(); }
      if (!now.working) return;
    }
    window.setTimeout(() => void look(), 4000);
  };
  if (lib.working || lib.read < lib.photos) window.setTimeout(() => void look(), 2500);
}
