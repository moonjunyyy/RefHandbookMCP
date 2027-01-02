// A library's photos. As the folders they are in: a folder shows the folders in it by their covers, then its own pictures in
// the order of their names, and one goes in level by level, or reads it as a book. Or all of them at once, the newest first;
// the ones like a photo, of the library or of the person's own device; the ones that hold to some conditions. They are files
// like any other: what the files app does with one — download, move, rename, delete, send into a folder — is done here too, by
// the same file view (web/shared/1/explorer.ts), and each is a press away there.

import { act, api, button, choice, dialog, empty, flash, go, h, help as help_, keys, main, menu, menuButton, message, num, onMenu, replace, seeker, tag, title } from '/auth/static/site.js';
import type { AppContext, MenuItem, MenuSection } from '/auth/static/site.js';
import { beside } from '/apps/site/shared/1/beside.js';
import { dated, stuckUnder } from '/apps/site/shared/1/dated.js';
import { ahead, long } from '/apps/site/shared/1/long.js';
import type { Span } from '/apps/site/shared/1/dated.js';
import { explorer, followed, inside, parentOf, toTrash } from '/apps/site/shared/1/explorer.js';
import type { Change, Entry, Move } from '/apps/site/shared/1/explorer.js';
import { mark } from '/apps/site/shared/1/filekind.js';
import { remove, take } from '/apps/site/shared/1/take.js';
import { dropped } from '/apps/site/shared/1/upload.js';
import { bar as readBar, came, finished, forget, goesOn, open, placeOf, readHref, wayOf } from './book';
import { lost } from './libraries';
import { NONE, conditions, reads } from '/apps/site/shared/1/conditions.js';
import type { Kit, Where } from '/apps/site/shared/1/conditions.js';
import { kitOf } from './kit';
import { t } from './i18n';
import { bookish, cell, fileHref, filesOf, folderName, fullOf, hand, head, openPhoto, pageOf, pathOf, percent, photos, pickFolder, thumb } from './lib';
import type { Library, Photo } from './lib';
import { saidOf } from './put';
import { AWAY, FILE, LIKE, MOVE } from './signs';
import { asking, helping, helps, setHelps } from './look';
import { above, nameOf, nodeOf, under, ways, zipOf } from './tree';
import type { Node } from './tree';

const TRASH = '.trash';  // of the storage place (portal/filecore.py)
const PAGE = 120, LIKELY = 200;
let was = '';  // the folder that was shown last: going up, one sees where one came from

/** Moves photos into a folder, says what became of it, and offers the way back. True when something moved. */
export async function move(lib: Library, some: { id: number; to: string; own?: boolean }[], after: () => void): Promise<boolean> {
  const r = await photos.post(`/${lib.id}/move`, { moves: some });
  if (r.left.length) void dialog(t('{n}장은 그대로 두었습니다', { n: r.left.length }), h('ul', { class: 'plain small' }, r.left.slice(0, 20).map((x: { path: string; why: string }) => h('li', null, h('code', null, x.path.split('/').pop()), ' ', x.why))), { justClose: true });
  const said = saidOf(r.named);
  if (r.moved) flash('ok', t('사진 {n}장을 옮겼습니다.', { n: r.moved }) + said, { label: t('되돌리기'), run: () => void act(null, async () => { await photos.post(`/${lib.id}/undo`, { batch: r.batch }); after(); }) });
  return r.moved > 0;
}

export async function browse(id: string, ctx: AppContext): Promise<void> {
  let lib: Library = await photos.get(`/${id}`);
  let kit: Kit | null = null;
  const asked = new URLSearchParams(location.search), reading = asked.has('read');
  let folder = asked.get('folder') ?? '', deep = asked.has('all'), byTime = asked.get('by') === 'time', like: number | null = Number(asked.get('like')) || null, where: Where = NONE;
  let own: { look: string } | { picture: string } | null = null, face = '';  // a photo of the person's own that is searched by
  let all: Photo[] = [], total = 0, turn = 0, loading = false, upTo = 0, named = asked.get('at') ?? '';  // the photo that is come for
  let stood = 0;  // how many stood here before what is being drawn again
  let spans: Span[] | undefined;  // the days of all that is asked for, where it is by the time it was taken
  if (came && !reading) { if (came.folder !== folder) history.replaceState(history.state, '', `${pageOf(id)}?${new URLSearchParams({ folder: folder = came.folder })}`); upTo = came.page + 1; }
  forget();
  const picked = new Set<number>();

  const grid = h('ul', { class: 'shots' }), bar = h('div', { class: 'shots-bar' }), end = h('div', { class: 'shots-end' }), note = h('div');
  const way = h('nav', { class: 'crumbs', 'aria-label': t('폴더의 길') }), tiles = h('ul', { class: 'covers' }), list = h('div'), page = h('div', { class: 'photos-page' }), help = h('div');

  const byLook = (): boolean => like !== null || own !== null;
  /** All at once, not a folder's own: asked for, or searched. */
  const flat = (): boolean => deep || byLook() || where.of.length > 0;
  /** By the time they were taken, the newest first: all at once not searched by a look, or a folder so ordered. */
  const timed = (): boolean => (flat() ? !byLook() : byTime);
  const here = (): Node | undefined => nodeOf(lib, folder);
  const asBook = (): boolean => !flat() && (!!here()?.book || wayOf(lib, folder) !== null);
  const nowWhere = (): Where => {
    if (!folder || byLook()) return where;
    const inside = { field: 'folder', op: 'in', value: folder };
    return where.any && where.of.length > 1 ? { any: false, of: [...where.of, inside] } : { any: false, of: [...where.of, inside] };
  };

  async function more(): Promise<void> {
    if (loading || (all.length && (all.length >= total || (byLook() && all.length >= LIKELY)))) return;
    if (!flat() && !here()?.own) { replace(grid); grid.inert = false; stood = 0; drawNote(); return; }
    loading = true;
    const mine = turn;
    try {
      const n = Math.max(PAGE, upTo && upTo + 24, stood);
      const d = await photos.post(`/${id}/find`, { ...(flat() ? { ...(own ?? (like !== null ? { like } : {})), where: nowWhere(), offset: all.length, n } : { folder, order: byTime ? 'time' : 'name', offset: all.length, n, ...(named ? { name: named } : {}) }),
        ...(timed() && !all.length ? { spans: true } : {}) });
      if (mine !== turn) return;
      if (stood) { replace(grid); grid.inert = false; stood = 0; }
      total = d.total;
      if (d.spans) spans = d.spans as Span[];
      if (named) { upTo = d.at === null || d.at === undefined ? 0 : d.at + 1; named = ''; }
      const next = d.photos as Photo[], from = all.length, book = asBook();
      all = [...all, ...next];
      grid.append(...next.map((p, i) => onMenu(tree.drag(cell(id, p, { open: show, pick: !zipOf(p.folder), picked: picked.has(p.id), marks: book ? h('span', { class: 'shot-no' }, from + i + 1) : p.near !== undefined && h('span', { class: 'shot-sure', title: t('닮은 정도') }, percent(p.near)) }), photoOf(p),
        { handle: '.shot-open', loose: 'none', menu: () => photoMenu(p), along: e => (picked.has(p.id) ? pickedPhotos().map(photoOf) : [e]) }), () => photoMenu(p))));
      // by their days, the rail the whole of it, and it goes to a day not yet here by bringing the photos up to it in (site-frame U121)
      const cells = [...grid.querySelectorAll<HTMLElement>(':scope > .shot')];
      dated(grid, timed() ? all.map((p, k) => ({ el: cells[k], at: p.taken })) : [], { zone: 'UTC', spans, total, reach: i => { upTo = i + 1; void more(); } });
      if (upTo && (all.length >= upTo || all.length >= total)) { const at = cells[upTo - 1]; upTo = 0; at?.classList.add('came'); at?.scrollIntoView({ block: 'center' }); }
      drawNote(); drawBar();
    } catch (e) { if (mine === turn) { replace(note, empty(message(e))); total = 0; } } finally { loading = false; }
    if (mine === turn && end.isConnected && (upTo || end.getBoundingClientRect().top < innerHeight + 800) && all.length < total) void more();
  }
  function drawNote(): void {
    replace(note, !all.length && !(!flat() && here()?.kids.length) && empty(flat() && lib.photos ? t('맞는 사진이 없습니다.') : lib.working ? t('사진을 찾는 중입니다. 읽는 대로 보입니다.') : t('이 폴더에는 사진이 없습니다.')));
  }
  /** What is asked for now, from its beginning. `same`: it is what stood here already, a little otherwise, and stands until that is there. */
  function again(same = false): void {
    stood = same ? all.length : 0;
    turn++; loading = false; all = []; total = 0; spans = undefined; picked.clear();
    if (!stood) replace(grid);
    grid.inert = stood > 0;
    showPicked();
    drawWay(); drawTiles(); drawBar();
    grid.classList.toggle('pages', asBook());
    void more();
  }
  const address = (o: { folder: string; deep?: boolean; like?: number | null; at?: string }): string => {
    const q = new URLSearchParams([...(o.folder ? [['folder', o.folder]] : []), ...(o.deep ? [['all', '1']] : []), ...(o.like ? [['like', String(o.like)]] : []), ...(byTime && !o.deep && !o.like ? [['by', 'time']] : []), ...(o.at ? [['at', o.at]] : [])]);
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

  /** Out to the files app: at a photo, or at the folder that is open. Coming back, one is at that photo again. */
  function toFile(path: string, p?: Photo): void {
    const at = fileHref(lib, path, ctx);
    if (p && !flat()) history.replaceState(history.state, '', address({ folder, at: p.name }));
    if (at) go(at);
  }
  const files = !!ctx.href('storage', lib.place);
  const show = (p: Photo): void => {
    if (asBook()) { void book(folder, all.indexOf(p)); return; }
    const one = (run: (x: Photo) => void) => (y: { path: string }, shut: () => void): void => { const x = all.find(z => pathOf(lib, z) === y.path); if (x) { shut(); run(x); } };
    const fixed = lib.ro || !!zipOf(p.folder);
    openPhoto(lib, all, p, [
      ...(lib.looks.ready ? [{ sign: LIKE, label: t('비슷한 사진'), run: one(x => to({ like: x.id, folder: '' })) }] : []),
      ...(fixed ? [] : [{ sign: MOVE, label: t('옮기기…'), run: one(x => void tree.moveTo([photoOf(x)])) }, { sign: AWAY, label: t('지우기…'), run: one(x => void tree.remove([photoOf(x)])) }]),
      ...(files ? [{ sign: FILE, label: t('파일에서 보기'), run: one(x => toFile(pathOf(lib, x), x)) }] : [])]);
  };
  /** Reads a folder: at a page of it, or where the person was. Its address is the reader's, so the way back closes it. */
  async function book(of: string, at: number | null): Promise<void> {
    if (ctx.move(readHref(lib, of))) await open(lib, ctx, of, byTime ? null : at, true);
  }

  const pick = (now: Iterable<number>): void => { const next = [...now]; picked.clear(); for (const x of next) picked.add(x); showPicked(); drawBar(); };
  const showPicked = hand(grid, { picked: () => picked, pick, carried: !lib.ro });
  const pickNone = (): void => pick([]);
  const pickedPhotos = (): Photo[] => all.filter(p => picked.has(p.id));

  // ── photos and folders as the files they are ──
  /** A photo, and a folder, as the file view knows them: by the library's own ways. */
  const photoOf = (p: Photo): Entry => ({ name: p.name, path: inside(p.folder, p.name), kind: 'file' });
  const folderOf = (n: Node): Entry => ({ name: n.path.slice(n.path.lastIndexOf('/') + 1), label: n.name, path: n.path, kind: 'dir', leaf: !n.kids.length, note: num(n.all) });
  const idOf = (path: string): number | undefined => all.find(p => inside(p.folder, p.name) === path)?.id;
  const likeIt = (x: number): void => to({ like: x, folder: '' });
  const photoMenu = (p: Photo): MenuSection[] => {
    const some = pickedPhotos();
    return !picked.has(p.id) || some.length < 2 ? [{ items: [{ label: t('크게 보기'), run: () => show(p) }] }, ...tree.menu(photoOf(p))] : [{ title: t('{n}장 고름', { n: some.length }), items: [
      { label: t('내려받기'), detail: 'zip', run: () => take(filesOf(lib), some.map(x => pathOf(lib, x)), true) },
      ...(lib.ro ? [] : [{ label: t('옮기기…'), run: () => tree.moveTo(some.map(photoOf)) }, { label: t('지우기…'), danger: true, detail: TRASH, run: () => tree.remove(some.map(photoOf)) }])] }];
  };
  /** Photos go to another folder as they do from the sorting: what stays is said, and all of it is taken back at once. */
  async function shift(from: string[], into: string): Promise<Move[]> {
    await move(lib, from.map(p => ({ id: idOf(p)!, to: into })), () => void fresh());
    return from.map(p => ({ from: p, path: inside(into, p.slice(p.lastIndexOf('/') + 1)) }));
  }
  /** The page follows what was done: the folder that is open by the name it has now, or the one it was in. */
  async function changed(c: Change): Promise<boolean> {
    const was = folder;
    if (c.kind === 'moved') folder = followed(c.moves, folder);
    if (c.kind === 'removed') while (folder && c.paths.some(p => folder === p || folder.startsWith(`${p}/`))) folder = above(folder);
    if (folder !== was) history.replaceState(history.state, '', address({ folder, deep, like }));
    await fresh();
    return true;
  }
  /** The library as it is now, and the photos again. */
  async function fresh(): Promise<void> { lib = await photos.get(`/${id}`); watch(); drawFolders(true); drawHead(); again(true); }
  /** Files go to the trash of their storage, and can be had back from there while one still looks. */
  async function away(paths: string[]): Promise<void> {
    const gone = await remove(filesOf(lib), paths.map(storage));
    flash('ok', t('{n}개를 지웠습니다.', { n: num(gone.length) }), { label: t('되돌리기'), run: () => void act(null, async () => {
      for (const g of gone) if (g.path) await api(filesOf(lib)).post('/move', { from: g.path, to: g.from });
      await fresh();
    }) });
  }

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
      h('a', { ...enter(w), ...(i < line.length - 1 ? dropAt(w) : {}), 'aria-current': i === line.length - 1 ? 'page' : null }, i === 0 && mark({ name: '', kind: 'dir' }), w === '' ? lib.name : nodeOf(lib, w)?.name ?? nameOf(w))]));
    title(`${folder ? `${nameOf(folder)} · ` : ''}${lib.name} · ${t('사진')}`);
  }
  const count = (n: Node): string => [zipOf(n.path) === n.path && n.path.slice(-3).toLowerCase(), n.kids.length > 0 && t('폴더 {n}', { n: num(n.kids.length) }), n.all > 0 && (n.book ? t('{n}쪽', { n: num(n.all) }) : t('{n}장', { n: num(n.all) }))].filter(Boolean).join(' · ');
  function tile(n: Node): HTMLElement {
    const p = n.own ? placeOf(lib, n.path) : undefined, through = n.full.filter(f => finished(placeOf(lib, f.path))).length, read = through === n.full.length;
    const more = (): MenuSection[] => tree.menu(folderOf(n));
    return onMenu(tree.drag(h('li', { class: `cover${n.book ? ' book' : ''}${n.kids.length ? ' many' : ''}`, 'data-folder': n.path, ...dropAt(n.path) },
      h('a', { ...enter(n.path), class: 'cover-open', title: n.name }, h('span', { class: 'cover-face' }, n.cover !== null && thumb(id, n.cover), read ? h('span', { class: 'cover-read' }, t('다 읽음')) : p && readBar(p)),
        h('span', { class: 'cover-name' }, n.name), h('span', { class: 'small muted' }, count(n), !read && n.full.length > 1 && through > 0 && ` · ${t('{n}권 읽음', { n: num(through) })}`), n.waiting && tag(t('정리 전'))),
      n.book && n.own > 0 && h('a', { ...step(readHref(lib, n.path), () => void book(n.path, null)), class: 'cover-go', 'aria-label': t('{name} 읽기', { name: n.name }), title: t('읽기') }, '▶'), menuButton(more, t('{name} 의 메뉴', { name: n.name }))), folderOf(n), { handle: '.cover-open' }), more);
  }
  /** A folder of the page that takes what is dragged onto it. */
  const dropAt = (path: string): Record<string, string> => ({ 'data-dir': path, 'data-explorer': `photos-${id}` });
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
      const some = pickedPhotos();
      replace(bar, h('strong', { class: 'picked' }, t('{n}장 고름', { n: picked.size })), !lib.ro && button(t('옮기기…'), () => tree.moveTo(some.map(photoOf))),
        button(t('내려받기'), () => take(filesOf(lib), some.map(p => pathOf(lib, p)), true), 'secondary'), !lib.ro && button(t('지우기…'), () => tree.remove(some.map(photoOf)), 'secondary danger-text'),
        some.length === 1 && lib.looks.ready && button(t('비슷한 사진'), () => likeIt(some[0].id), 'secondary'), button(t('고르기 해제'), pickNone, 'link'));
      return;
    }
    const by = own ? h('img', { src: face, alt: '', class: 'shots-face' }) : like !== null ? h('span', { class: 'shots-face' }, thumb(id, like)) : null;
    const n = here(), on = byLook() || deep ? null : goesOn(lib, folder), plain = !flat();
    replace(bar, by, byLook() ? [h('strong', null, t('이 사진과 닮은 순서')), help_(t('모델이 사진에 담긴 것과 짜임을 숫자로 옮겨 견준 값이며, 100%에 가까울수록 닮았습니다. 파일의 이름이나 찍은 때는 보지 않습니다.'))] : [choice([['tree', t('폴더')], ['all', t('모두')]], deep ? 'all' : 'tree', v => to({ deep: v === 'all' }), { 'data-row': 'photos-view' }), h('span', { class: 'muted small' }, flat() ? total > 0 && t('{n}장', { n: num(total) }) : n && count(n))],
      where.of.map((c, i) => h('button', { type: 'button', class: 'chip', title: t('이 조건 빼기'), onclick: () => { where = { ...where, of: where.of.filter((_, j) => j !== i) }; again(); } }, kit && reads(kit, c), ' ×')),
      h('span', { class: 'actions' }, byLook() && button(t('폴더로 돌아가기'), () => to({ like: null }), 'link'),
        on && plain && button([t('이어 읽기'), on.folder !== folder && nameOf(on.folder), `${on.at + 1}/${on.of}`].filter(Boolean).join(' · '), () => book(on.folder, null)),
        plain && !!n?.own && (n.book || (all.length > 3 && all.every(p => !p.camera))) && (!on || on.folder !== folder) && button(finished(placeOf(lib, folder)) ? t('다시 읽기') : t('책으로 보기'), () => book(folder, null), on ? 'secondary' : ''),
        plain && !lib.ro && lib.there && !zipOf(folder) && button(t('올리기…'), () => tree.send(folder), 'secondary shots-send'), lib.looks.ready && button(t('사진으로 찾기…'), choose, 'secondary'), !bookish(lib) && button(t('조건…'), ask, 'secondary'),
        menuButton(() => [{ title: folder ? folderName(folder) : '', items: folderItems() }, ...(flat() ? [] : folder ? n ? [{ items: tree.menu(folderOf(n), true)[0].items }] : [] : [{ items: topItems() }]), { items: [{ label: t('폴더 다시 보기'), detail: t('밖에서 넣은 사진 찾기'), run: () => act(null, async () => { await photos.post(`/${id}/look-again`); await fresh(); }) },
          ...(lib.looks.ready ? [{ label: t('이 기기에서 살펴보기'), detail: helps() ? t('켜짐') : t('꺼짐'), run: () => { setHelps(!helps()); drawHead(); flash('ok', helps() ? t('사진으로 찾을 때 이 기기가 살펴보고, 사이트에는 숫자만 보냅니다.') : t('사진으로 찾을 때 사이트가 살펴봅니다.')); } }] : []),
          ...(lib.wrong ? [{ label: t('읽지 못한 파일'), detail: num(lib.wrong), run: faults }] : [])] }], t('이 사진 폴더의 메뉴'))));
  }
  /** What can be done with the folder that is open. */
  function folderItems(): MenuItem[] {
    const n = here(), inOne = zipOf(folder) || lib.books.find(b => b !== folder && (b === '' || folder.startsWith(`${b}/`)));
    return flat() || !n ? [] : [
      ...(n.own && !folder ? [{ label: t('책으로 보기'), run: () => void book(folder, null) }] : []),  // of another folder the file view's menu has it
      ...(placeOf(lib, folder) ? [{ label: t('읽은 자리 지우기'), run: () => act(null, async () => { await photos.put(`/${id}/reading`, { folder, at: -1 }); await fresh(); }) }] : []),
      ...(n.own ? [{ label: byTime ? t('이름 순으로 놓기') : t('찍은 때 순으로 놓기'), run: () => { byTime = !byTime; to({}); } }] : []),
      ...(inOne === undefined ? [{ label: t('만화·스캔한 책 폴더'), detail: lib.books.includes(folder) ? t('켜짐') : t('꺼짐'), run: () => act(null, async () => {
        const on = !lib.books.includes(folder);
        await photos.patch(`/${id}`, { books: on ? [...lib.books.filter(b => !(folder === '' || b.startsWith(`${folder}/`))), folder] : lib.books.filter(b => b !== folder) });
        await fresh();
        flash('ok', on ? t('이 폴더의 그림은 책의 쪽으로 봅니다. 모습을 살펴보지 않고, 정리에서도 뺍니다.') : t('이 폴더의 그림을 사진으로 봅니다.'));
      }) }] : []),
      ...sorts(n),
      { label: t('여러 폴더 정하기…'), run: () => go(`${pageOf(id, 'policy')}#folders`) }];
  }
  /** Of a folder of photos: what is in it held to the policy again, where it is. */
  const sorts = (n: Node | undefined): MenuItem[] => (!n || n.book || lib.ro || lib.leave.some(x => under(n.path, x)) ? [] : [{ label: t('이 폴더 정리하기…'), detail: t('제자리에서 다시'), run: () => go(`${pageOf(id, 'sort')}?${new URLSearchParams({ folder: n.path })}`) }]);
  /** And with the library's own folder: what is put into it, and the way to it. It is moved and deleted where it stands. */
  const topItems = (): MenuItem[] => [
    ...(lib.ro ? [] : [{ label: t('여기에 올리기…'), run: () => tree.send('') }, { label: t('여기에 폴더 올리기…'), run: () => tree.send('', true) }]),
    { label: t('내려받기'), detail: 'zip', run: () => take(filesOf(lib), [lib.path]) },
    ...(files ? [{ label: t('파일에서 보기'), run: () => toFile(lib.path) }] : [])];
  async function faults(): Promise<void> {
    const d = await photos.get(`/${id}/faults`);
    await dialog(t('읽지 못한 파일'), h('ul', { class: 'plain small faults' }, d.faults.map((f: { path: string; why: string }) => h('li', null, h('code', null, f.path), h('br'), h('span', { class: 'muted' }, f.why)))), { justClose: true });
  }

  // ── the folders as a tree, beside ──
  const find = h('input', { type: 'search', placeholder: t('폴더 찾기'), 'aria-label': t('폴더 찾기'), oninput: () => drawFolders() });
  const storage = (path: string): string => fullOf(lib, path);
  const tree = explorer({
    id: `photos-${id}`,
    ro: lib.ro,
    list: dir => (nodeOf(lib, dir)?.kids ?? []).map(folderOf),
    href: e => (e.kind === 'dir' ? address({ folder: e.path }) : null),
    sealed: path => { const zip = zipOf(path); return !zip ? '' : zip === path ? 'in' : 'all'; },
    into: es => pickFolder(lib, t('옮길 폴더'), { make: true, ok: t('옮기기'), ...(es.some(e => e.kind === 'dir') ? { any: true, top: true, now: parentOf(es[0].path) } : {}) }),
    typed: (from, path) => (from.startsWith('/') ? `/${path}` : path),
    move: async (from, path) => (idOf(from) !== undefined && from.slice(from.lastIndexOf('/')) === path.slice(path.lastIndexOf('/')) ? (await shift([from], parentOf(path)))[0].path
      : (await api(filesOf(lib)).post('/move', { from: storage(from), to: storage(path) }), path)),
    moveAll: shift,
    remove: away,
    removal: es => toTrash(es, lib.name, TRASH),
    trash: TRASH,
    download: path => `${filesOf(lib)}/download?path=${encodeURIComponent(storage(path))}`,
    upload: lib.ro ? undefined : `${filesOf(lib)}/upload`,
    sentTo: storage,
    extra: e => {
      const x = e.kind === 'file' ? all.find(p => inside(p.folder, p.name) === e.path) : undefined;
      return [
        ...(e.kind === 'dir' && nodeOf(lib, e.path)?.own ? [{ label: t('책으로 보기'), run: () => void book(e.path, null) }] : []),
        ...(e.kind === 'dir' ? sorts(nodeOf(lib, e.path)) : []),
        ...(x && lib.looks.ready ? [{ label: t('비슷한 사진'), run: () => likeIt(x.id) }] : []),
        ...(files ? [{ label: t('파일에서 보기'), run: () => toFile(storage(e.path), x) }] : [])];
    },
  }, { changed, open: dir => to({ folder: dir, deep: false, like: null }) });
  list.addEventListener('click', ev => {
    const a = (ev.target as Element).closest<HTMLAnchorElement>('a[href]');
    if (!a || ev.button || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;
    ev.preventDefault();
    to({ folder: new URL(a.href).searchParams.get('folder') ?? '', deep: false, like: null });
  });
  const root = h('p', { class: 'tree-top', ...dropAt('') }, h('a', { href: pageOf(id) }, mark({ name: '', kind: 'dir' }), lib.name));
  let words = '';
  function drawFolders(changed = false): void {
    const now = find.value.toLowerCase().split(/\s+/).filter(Boolean), sought = seeker(find.value);
    if (now.length) {  // all that are found, drawn as the end comes (R39)
      const found = h('ul', { class: 'tree explorer' });
      replace(list, found);
      long(found, lib.folders.filter(f => sought(f.path)), f => h('li', { class: f.path === folder ? 'current' : null }, mark({ name: '', kind: 'dir' }), h('a', { href: address({ folder: f.path }) }, folderName(f.path)), h('span', { class: 'badge' }, num(f.n))));
    }
    else if (words || !list.childElementCount) replace(list, root, tree.tree);
    words = now.join(' ');
    root.classList.toggle('current', !folder && !byLook());
    if (changed) void tree.refresh();
    void tree.reveal(byLook() ? '' : folder).then(() => side.show());
    side.name(nameOf(folder));
  }
  const side = beside(page, h('div', null, find, list), list, t('폴더'));
  const body = h('div', { class: 'photos-body' }, way, bar, tiles, note, grid, end);
  stuckUnder(bar, body);  // the days' heads stay under the bar of what is picked
  page.append(side.el, body);

  // files dropped onto a folder go into it; onto the photos, into the folder that is open — but one photo may be there to be
  // searched by, and then the person says which
  const takes = (): boolean => !lib.ro && !flat() && !zipOf(folder);
  tree.takeDrops(tiles);
  page.addEventListener('dragover', ev => {
    const over = !ev.defaultPrevented && (lib.looks.ready || takes()) && !!ev.dataTransfer?.types.includes('Files');
    if (over) ev.preventDefault();
    page.classList.toggle('drop', over);
  });
  page.addEventListener('dragleave', ev => { if (!page.contains(ev.relatedTarget as globalThis.Node)) page.classList.remove('drop'); });
  page.addEventListener('drop', ev => {
    page.classList.remove('drop');
    if (ev.defaultPrevented || !ev.dataTransfer?.types.includes('Files')) return;
    ev.preventDefault();
    const some = [...ev.dataTransfer.files], f = lib.looks.ready && some.length === 1 && some[0].type.startsWith('image/') ? some[0] : null, items = dropped(ev.dataTransfer);
    const send = (): void => void items.then(x => tree.send(folder, false, x));
    if (f && takes()) menu({ x: ev.clientX, y: ev.clientY }, [{ title: f.name, items: [{ label: t('이 폴더에 올리기'), detail: folderName(folder), run: send }, { label: t('이 사진과 비슷한 사진'), run: () => byOwn(f) }] }]);
    else if (f) void byOwn(f);
    else if (takes()) send();
  });
  ahead(end, more);  // the next photos as the end comes (R39)
  keys([{ key: 'Escape', label: t('고르기 해제'), run: pickNone, when: () => picked.size > 0 },
    { key: 'Ctrl+a', label: t('모두 고르기'), run: () => pick(all.filter(p => !zipOf(p.folder)).map(p => p.id)), when: () => all.length > 0 },
    { key: 'Delete', label: t('고른 것 지우기'), run: () => tree.remove(pickedPhotos().map(photoOf)), when: () => picked.size > 0 && !lib.ro },
    { key: 'F2', label: t('이름 바꾸기'), run: () => tree.move(photoOf(pickedPhotos()[0])), when: () => picked.size === 1 && !lib.ro },
    { key: 'Alt+ArrowUp', label: t('한 단계 위로'), run: () => to({ folder: above(folder), deep: false, like: null }), when: () => !!folder }]);

  const top = h('div');
  const drawHead = (): void => { replace(top, head(lib)); replace(help, lib.there ? helping(lib, () => void fresh()) : lost(lib, ctx, () => void fresh())); };
  drawHead(); drawFolders();
  replace(main(), top, help, page);
  again(); back();
  if (reading) void open(lib, ctx, folder, null, false);

  // while the folders are walked, the photos that are new show as they come; while they are read, each picture comes to its place
  // by itself (lib.ts), and the page is not drawn again under whoever looks at it
  let watching = 0;
  const look = async (): Promise<void> => {
    watching = 0;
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
    watching ||= window.setTimeout(() => void look(), 4000);
  };
  function watch(): void { if (lib.working || lib.read < lib.photos) watching ||= window.setTimeout(() => void look(), 2500); }
  watch();
}
