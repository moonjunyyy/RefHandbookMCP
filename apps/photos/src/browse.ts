// A library's photos. As the folders they are in: a folder shows the folders in it by their covers, then its own pictures in
// the order of their names, and one goes in level by level, or reads it as a book. Or all of them at once, the newest first;
// the ones like a photo, of the library or of the person's own device; the ones that hold to some conditions. They are files
// like any other: what the files app does with one — download, move, rename, delete, send into a folder — is done here too, by
// the same file view (web/shared/1/explorer.ts), and each is a press away there.

import { act, api, button, choice, dialog, empty, flash, go, goesItself, h, help as help_, keeps, keys, main, menu, menuButton, message, num, onMenu, replace, seeker, stick, stood, tag, title } from '/auth/static/site.js';
import type { AppContext, MenuItem, MenuSection } from '/auth/static/site.js';
import { beside } from '/apps/site/shared/1/beside.js';
import { dated } from '/apps/site/shared/1/dated.js';
import { ahead } from '/apps/site/shared/1/long.js';
import type { Span } from '/apps/site/shared/1/dated.js';
import { explorer, followed, inside, parentOf, toTrash } from '/apps/site/shared/1/explorer.js';
import type { Change, Entry, Move } from '/apps/site/shared/1/explorer.js';
import { mark } from '/apps/site/shared/1/filekind.js';
import { take } from '/apps/site/shared/1/take.js';
import { dropped } from '/apps/site/shared/1/upload.js';
import { bar as readBar, came, finished, forget, goesOn, open, placeOf, readHref, wayOf } from './book';
import { lost } from './libraries';
import { NONE, conditions, reads } from '/apps/site/shared/1/conditions.js';
import type { Kit, Where } from '/apps/site/shared/1/conditions.js';
import { kitOf } from './kit';
import { t } from './i18n';
import { TRASH, actsOf, bookish, cell, fileHref, filesOf, folderName, fullOf, hand, head, openPhoto, pageOf, pathOf, percent, photos, pickMark, standsAt, thumb, within } from './lib';
import type { Library, Photo } from './lib';
import { offersFor } from './offer';
import { saidOf, trash } from './put';
import { asking, helping, helps, setHelps } from './look';
import { above, nameOf, nodeOf, nodes, under, ways, zipOf } from './tree';
import type { Node } from './tree';

const PAGE = 120, LIKELY = 200;
let was = '';  // the folder that was shown last: going up, one sees where one came from

export async function browse(id: string, ctx: AppContext): Promise<void> {
  within(ctx);
  let lib: Library = await photos.get(`/${id}`);
  let kit: Kit | null = null;
  const asked = new URLSearchParams(location.search), reading = asked.has('read');
  let folder = asked.get('folder') ?? '', deep = asked.has('all'), byTime = asked.get('by') === 'time', like: number | null = Number(asked.get('like')) || null, where: Where = NONE;
  let own: { look: string } | { picture: string } | null = null, face = '';  // a photo of the person's own that is searched by
  let all: Photo[] = [], total = 0, turn = 0, loading = false, upTo = 0, named = asked.get('at') ?? '';  // the photo that is come for
  let spans: Span[] | undefined;  // the days of all that is asked for, where it is by the time it was taken (R38)
  let before = 0;  // how many stood here before what is being drawn again
  // one who comes back finds as many as there were, and what was looked for
  const of = `photos-${id}`, sought = stood(`${of} where`);
  let back_ = reading ? 0 : Number(stood(`${of} shown`) ?? 0);
  if (sought) { where = JSON.parse(String(sought)); kit = kitOf(() => lib, (await photos.get(`/${id}/policy`)).tables); }
  keeps(`${of} where`, () => (where.of.length ? JSON.stringify(where) : null));
  keeps(`${of} shown`, () => all.length);
  if (came && !reading) { if (came.folder !== folder) history.replaceState(history.state, '', `${pageOf(id)}?${new URLSearchParams({ folder: folder = came.folder })}`); upTo = came.page + 1; back_ = 0; goesItself(); }
  forget();
  const picked = new Set<number | string>();  // a photo by its number, a folder by its way with a stroke before it (lib.ts hand)

  const grid = h('ul', { class: 'shots' }), bar = h('div', { class: 'shots-bar' }), end = h('div', { class: 'shots-end' }), note = h('div');
  const way = h('nav', { class: 'crumbs', 'aria-label': t('폴더의 길') }), tiles = h('ul', { class: 'covers' }), things = h('div', { class: 'things' }, tiles, note, grid), list = h('div'), page = h('div', { class: 'photos-page' }), help = h('div');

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
    if (!flat() && !here()?.own) { replace(grid); grid.inert = false; before = 0; drawNote(); return; }
    loading = true;
    const mine = turn;
    try {
      const n = Math.max(PAGE, upTo && upTo + 24, before, back_ - all.length);
      const d = await photos.post(`/${id}/find`, { ...(flat() ? { ...(own ?? (like !== null ? { like } : {})), where: nowWhere(), offset: all.length, n } : { folder, order: byTime ? 'time' : 'name', offset: all.length, n, ...(named ? { name: named } : {}) }), ...(timed() && !all.length ? { spans: true } : {}) });
      if (mine !== turn) return;
      if (before) { replace(grid); grid.inert = false; before = 0; }
      total = d.total;
      if (d.spans) spans = d.spans as Span[];
      if (named) { upTo = d.at === null || d.at === undefined ? 0 : d.at + 1; named = ''; }
      const next = d.photos as Photo[], from = all.length, book = asBook();
      all = [...all, ...next];
      grid.append(...next.map((p, i) => tree.drag(cell(id, p, { open: show, more: () => photoMenu(p), pick: !zipOf(p.folder), picked: picked.has(p.id), marks: book ? h('span', { class: 'shot-no' }, from + i + 1) : p.near !== undefined && h('span', { class: 'shot-sure', title: t('닮은 정도') }, percent(p.near)) }), photoOf(p),
        { handle: '.shot-open', loose: 'none', menu: () => photoMenu(p), along: e => (picked.has(p.id) ? pickedAll() : [e]) })));
      if (all.length >= back_ || all.length >= total) back_ = 0;
      // by their days, the rail the whole of it, and it goes to a day not yet here by bringing the photos up to it in (R38)
      const cells = [...grid.querySelectorAll<HTMLElement>(':scope > .shot')];
      dated(grid, timed() ? all.map((p, k) => ({ el: cells[k], at: p.taken })) : [], { zone: 'UTC', spans, total, reach: i => { upTo = i + 1; void more(); } });
      if (upTo && (all.length >= upTo || all.length >= total)) { const at = cells[upTo - 1]; upTo = 0; at?.classList.add('came'); at?.scrollIntoView({ block: 'center' }); }
      drawNote(); drawBar();
    } catch (e) { if (mine === turn) { replace(note, empty(message(e))); total = 0; } } finally { loading = false; }
    if (mine === turn && end.isConnected && (upTo || back_ || end.getBoundingClientRect().top < innerHeight + 800) && all.length < total) void more();
  }
  function drawNote(): void {
    replace(note, !all.length && !(!flat() && here()?.kids.length) && empty(flat() && lib.photos ? t('맞는 사진이 없습니다.') : lib.working ? t('사진을 찾는 중입니다. 읽는 대로 보입니다.') : t('이 폴더에는 사진이 없습니다.')));
  }
  /** What is asked for now, from its beginning. `same`: it is what stood here already, a little otherwise, and stands until that is there. */
  function again(same = false): void {
    before = same ? all.length : 0;
    turn++; loading = false; all = []; total = 0; spans = undefined; picked.clear();
    if (!before) replace(grid);
    grid.inert = before > 0;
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
    if (stood('page') === null) el.scrollIntoView({ block: 'center' });  // else the window is where it was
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
    openPhoto(lib, all, p, actsOf(lib, all, { move: x => tree.moveTo([photoOf(x)]), like: x => likeIt(x.id), file: x => toFile(pathOf(lib, x), x), drop: x => tree.remove([photoOf(x)]) }));
  };
  /** Reads a folder: at a page of it, or where the person was. Its address is the reader's, so the way back closes it. */
  async function book(of: string, at: number | null): Promise<void> {
    if (ctx.move(readHref(lib, of))) await open(lib, ctx, of, byTime ? null : at, true);
  }

  const pick = (now: Iterable<number | string>): void => { const next = [...now]; picked.clear(); for (const x of next) picked.add(x); showPicked(); drawBar(); };
  const showPicked = hand<number | string>(things, { picked: () => picked, pick, carried: !lib.ro });
  const pickNone = (): void => pick([]);
  const pickedPhotos = (): Photo[] => all.filter(p => picked.has(p.id));
  const pickedFolders = (): Node[] => (flat() ? [] : (here()?.kids ?? []).filter(n => picked.has(`/${n.path}`)));
  const pickedAll = (): Entry[] => [...pickedFolders().map(folderOf), ...pickedPhotos().map(photoOf)];
  /** What is picked, in words, and how it is all downloaded: what the menu of one of them and the bar over them both have. */
  const pickedAs = (): { title: string; take(): unknown } => {
    const f = pickedFolders().length, n = picked.size - f;
    return { title: !f ? t('{n}장 고름', { n: num(n) }) : !n ? t('폴더 {n}곳 고름', { n: num(f) }) : t('폴더 {f}곳, 사진 {n}장 고름', { f: num(f), n: num(n) }), take: () => take(filesOf(lib), pickedAll().map(e => storage(e.path)), true) };
  };

  // ── photos and folders as the files they are ──
  /** A photo, and a folder, as the file view knows them: by the library's own ways. */
  const photoOf = (p: Photo): Entry => ({ name: p.name, path: inside(p.folder, p.name), kind: 'file' });
  const folderOf = (n: Node): Entry => ({ name: n.path.slice(n.path.lastIndexOf('/') + 1), label: n.name, path: n.path, kind: 'dir', leaf: !n.kids.length, note: num(n.all) });
  const idOf = (path: string): number | undefined => all.find(p => inside(p.folder, p.name) === path)?.id;
  const likeIt = (x: number): void => to({ like: x, folder: '' });
  const photoMenu = (p: Photo): MenuSection[] => [{ items: [{ label: t('크게 보기'), run: () => show(p) }] },
    ...(picked.has(p.id) && picked.size > 1 ? tree.menuOf(pickedAll(), pickedAs()) : tree.menu(photoOf(p)))];
  const coverMenu = (n: Node): MenuSection[] => (picked.has(`/${n.path}`) && picked.size > 1 ? tree.menuOf(pickedAll(), pickedAs()) : tree.menu(folderOf(n)));
  /** Photos and folders go into another folder: what stays is said, and all of it is taken back at once. */
  async function shift(from: string[], into: string): Promise<Move[]> {
    const ids = new Map(from.map(p => [p, idOf(p)] as const)), some = from.filter(p => ids.get(p) !== undefined), dirs = from.filter(p => ids.get(p) === undefined);
    const r = some.length ? await photos.post(`/${id}/move`, { moves: some.map(p => ({ id: ids.get(p)!, to: into })) }) : { moved: 0, left: [], named: [], batch: '' };
    const went: Move[] = [], left: { path: string; why: string }[] = [...r.left], at = (p: string): string => inside(into, p.slice(p.lastIndexOf('/') + 1)), files_ = api(filesOf(lib));
    for (const p of dirs) try { await files_.post('/move', { from: storage(p), to: storage(at(p)) }); went.push({ from: p, path: at(p) }); } catch (e) { left.push({ path: p, why: message(e) }); }
    if (left.length) void dialog(t('{n}개는 그대로 두었습니다', { n: left.length }), h('ul', { class: 'plain small' }, left.slice(0, 20).map(x => h('li', null, h('code', null, x.path.split('/').pop()), ' ', x.why))), { justClose: true });
    if (r.moved || went.length) flash('ok', (!went.length ? t('사진 {n}장을 옮겼습니다.', { n: num(r.moved) }) : !r.moved ? t('폴더 {n}곳을 옮겼습니다.', { n: num(went.length) }) : t('폴더 {f}곳과 사진 {n}장을 옮겼습니다.', { f: num(went.length), n: num(r.moved) })) + saidOf(r.named), { label: t('되돌리기'), run: () => void act(null, async () => {
      for (const x of went) await files_.post('/move', { from: storage(x.path), to: storage(x.from) });
      if (r.moved) await photos.post(`/${id}/undo`, { batch: r.batch });
      if (went.length && went.some(x => under(folder, x.path))) { folder = followed(went.map(x => ({ from: x.path, path: x.from })), folder); history.replaceState(history.state, '', address({ folder, deep, like })); }
      await fresh();
    }) });
    return [...some.map(p => ({ from: p, path: at(p) })), ...went];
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
      onMenu(h('a', { ...enter(w), ...(i < line.length - 1 ? dropAt(w) : {}), 'aria-current': i === line.length - 1 ? 'page' : null }, i === 0 && mark({ name: '', kind: 'dir' }), w === '' ? lib.name : nodeOf(lib, w)?.name ?? nameOf(w)), () => menuAt(w, i === line.length - 1))]));
    title(`${folder ? `${nameOf(folder)} · ` : ''}${lib.name} · ${t('사진')}`);
  }
  const count = (n: Node): string => [zipOf(n.path) === n.path && n.path.slice(-3).toLowerCase(), n.kids.length > 0 && t('폴더 {n}', { n: num(n.kids.length) }), n.all > 0 && (n.book ? t('{n}쪽', { n: num(n.all) }) : t('{n}장', { n: num(n.all) }))].filter(Boolean).join(' · ');
  function tile(n: Node): HTMLElement {
    const p = n.own ? placeOf(lib, n.path) : undefined, through = n.full.filter(f => finished(placeOf(lib, f.path))).length, read = through === n.full.length;
    const more = (): MenuSection[] => coverMenu(n), on = picked.has(`/${n.path}`);
    const el = h('li', { class: `cover${n.book ? ' book' : ''}${n.kids.length ? ' many' : ''}${on ? ' picked' : ''}`, 'data-folder': n.path, ...dropAt(n.path) },
      h('a', { ...enter(n.path), class: 'cover-open', title: n.name }, h('span', { class: 'cover-face' }, n.cover !== null && thumb(id, n.cover), read ? h('span', { class: 'cover-read' }, t('다 읽음')) : p && readBar(p)),
        h('span', { class: 'cover-name' }, n.name), h('span', { class: 'small muted' }, count(n), !read && n.full.length > 1 && through > 0 && ` · ${t('{n}권 읽음', { n: num(through) })}`), n.waiting && tag(t('정리 전'))),
      h('div', { class: 'cover-hands' }, pickMark(n.name, on), n.book && n.own > 0 && h('a', { ...step(readHref(lib, n.path), () => void book(n.path, null)), class: 'cover-go', 'aria-label': t('{name} 읽기', { name: n.name }), title: t('읽기') }, '▶'), menuButton(more, t('{name} 의 메뉴', { name: n.name }))));
    return onMenu(tree.drag(el, folderOf(n), { handle: '.cover-open', get loose() { return picked.size ? 'none' as const : 'mouse' as const; }, menu: more, along: e => (picked.has(`/${n.path}`) ? pickedAll() : [e]) }), more);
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
      replace(bar, tree.bar(pickedAll(), { ...pickedAs(), none: pickNone, own: picked.size === 1 && some.length === 1 && lib.looks.ready && button(t('비슷한 사진'), () => likeIt(some[0].id), 'secondary') }));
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
        menuButton(wholeMenu, t('이 사진 폴더의 메뉴'))));
  }
  /** All that can be done from here: with the folder that is open, as at its row and its cover, then with what the page shows of it, then with
   * the library; what deletes stands apart, last, as everywhere. */
  function wholeMenu(): MenuSection[] {
    const all_ = flat() ? [] : menuAt(folder, true), last = all_.filter(x => x.items.some(y => y.danger));
    return [...all_.filter(x => !last.includes(x)), { items: folderItems() }, { items: [
      { label: t('폴더 다시 보기'), detail: t('밖에서 넣은 사진 찾기'), run: () => act(null, async () => { await photos.post(`/${id}/look-again`); await fresh(); }) },
      ...(lib.looks.ready ? [{ label: t('이 기기에서 살펴보기'), detail: helps() ? t('켜짐') : t('꺼짐'), run: () => { setHelps(!helps()); drawHead(); flash('ok', helps() ? t('사진으로 찾을 때 이 기기가 살펴보고, 사이트에는 숫자만 보냅니다.') : t('사진으로 찾을 때 사이트가 살펴봅니다.')); } }] : []),
      ...(lib.wrong ? [{ label: t('읽지 못한 파일'), detail: num(lib.wrong), run: faults }] : [])] }, ...last];
  }
  /** What the page shows of the folder that is open, and what is said of it. */
  function folderItems(): MenuItem[] {
    const n = here(), inOne = zipOf(folder) || lib.books.find(b => b !== folder && (b === '' || folder.startsWith(`${b}/`)));
    return flat() || !n ? [] : [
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
  /** Of a folder of photos: what is in it held to the policy again, where it is. */
  const sorts = (n: Node | undefined): MenuItem[] => (!n || n.book || lib.ro || lib.leave.some(x => under(n.path, x)) ? [] : [{ label: t('이 폴더 정리하기…'), detail: t('제자리에서 다시'), run: () => go(`${pageOf(id, 'sort')}?${new URLSearchParams({ folder: n.path })}`) }]);
  const topOf = (): Entry => ({ name: lib.name, path: '', kind: 'dir' });
  /** What can be done with a folder of the way to where one is, the library's own among them; `here`: it is the one that is open. */
  const menuAt = (path: string, here_ = false): MenuSection[] => { const n = nodeOf(lib, path); return tree.menu(path && n ? folderOf(n) : topOf(), here_); };
  async function faults(): Promise<void> {
    const d = await photos.get(`/${id}/faults`);
    await dialog(t('읽지 못한 파일'), h('ul', { class: 'plain small faults' }, d.faults.map((f: { path: string; why: string }) => h('li', null, h('code', null, f.path), h('br'), h('span', { class: 'muted' }, f.why)))), { justClose: true });
  }

  // ── the folders as a tree, beside ──
  const find = h('input', { type: 'search', placeholder: t('폴더 찾기'), 'aria-label': t('폴더 찾기'), value: String(stood(`${of} find`) ?? ''), oninput: () => drawFolders() });
  keeps(`${of} find`, () => find.value);
  const storage = (path: string): string => fullOf(lib, path);
  const tree = explorer({
    id: `photos-${id}`,
    ro: lib.ro,
    list: dir => (nodeOf(lib, dir)?.kids ?? []).map(folderOf),
    href: e => (e.kind === 'dir' ? address({ folder: e.path }) : null),
    sealed: path => { const zip = zipOf(path); return !zip ? '' : zip === path ? 'in' : 'all'; },
    folders: () => [...nodes(lib).values()].filter(n => n.path && !zipOf(n.path)).map(folderOf).sort((a, b) => a.path.localeCompare(b.path, undefined, { numeric: true })),
    offers: es => offersFor(lib, es.flatMap(e => (e.kind === 'file' ? idOf(e.path) ?? [] : []))),
    grows: true,
    typed: (from, path) => (from.startsWith('/') ? `/${path}` : path),
    // one that keeps its name is moved as several are, and can be had back; else it is a new name, of a file or a folder like any other
    move: async (from, path) => (from.slice(from.lastIndexOf('/') + 1) === path.slice(path.lastIndexOf('/') + 1) ? (await shift([from], parentOf(path)))[0]?.path ?? from
      : (await api(filesOf(lib)).post('/move', { from: storage(from), to: storage(path) }), path)),
    moveAll: shift,
    remove: paths => trash(lib, paths.map(storage), fresh),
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
        ...(x && flat() ? [{ label: t('폴더에서 보기'), detail: folderName(x.folder), run: () => go(standsAt(lib, x)) }] : []),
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
  const topMenu = (): MenuSection[] => tree.menu(topOf());
  const root = onMenu(h('p', { class: 'tree-top', ...dropAt('') }, h('a', { href: pageOf(id) }, mark({ name: '', kind: 'dir' }), lib.name), menuButton(topMenu, t('{name} 의 메뉴', { name: lib.name }))), topMenu);
  let words = '';
  function drawFolders(changed = false): void {
    const now = seeker(find.value), draw = (): void => {
      if (now) replace(list, tree.found([...nodes(lib).values()].filter(n => n.path && now(n.path)).map(n => ({ ...folderOf(n), label: folderName(n.path) })), t('맞는 폴더가 없습니다.')));
      else if (words || !list.childElementCount) replace(list, root, tree.tree);
    };
    side.turn(now ? 'found' : '', draw);
    if (now && words && words !== find.value) list.scrollTop = 0;
    words = now ? find.value : '';
    root.classList.toggle('current', !folder && !byLook());
    if (changed) void tree.refresh();
    void tree.reveal(byLook() ? '' : folder).then(() => side.show());
    side.name(nameOf(folder));
  }
  const side = beside(page, h('div', null, find, list), list, t('폴더'), '', of);
  const body = h('div', { class: 'photos-body' }, way, bar, things, end);
  stick(bar);  // under the header, the days' heads under it (R41)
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
  ahead(end, more);  // the next photos as the end comes (R35)
  keys([{ key: 'Escape', label: t('고르기 해제'), run: pickNone, when: () => picked.size > 0 },
    { key: 'Ctrl+a', label: t('모두 고르기'), run: () => pick([...(flat() ? [] : (here()?.kids ?? []).map(n => `/${n.path}`)), ...all.filter(p => !zipOf(p.folder)).map(p => p.id)]), when: () => all.length > 0 || !tiles.hidden },
    { key: 'Delete', label: t('고른 것 지우기'), run: () => tree.remove(pickedAll()), when: () => picked.size > 0 && !lib.ro },
    { key: 'F2', label: t('이름 바꾸기'), run: () => tree.move(pickedAll()[0]), when: () => picked.size === 1 && !lib.ro },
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
