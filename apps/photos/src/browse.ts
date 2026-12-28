// A library's photos: all of them or a folder's, the newest first; the ones like a photo, of the library or of the person's own
// device; the ones that hold to some conditions. Photos picked here are moved here too.

import { act, button, dialog, empty, flash, go, h, keys, main, menuButton, message, num, replace, title } from '/auth/static/site.js';
import type { AppContext } from '/auth/static/site.js';
import { beside } from '/apps/site/shared/1/beside.js';
import { mark } from '/apps/site/shared/1/filekind.js';
import { NONE, conditions, reads } from './conditions';
import type { Tables, Where } from './conditions';
import { t } from './i18n';
import { cell, folderName, head, openPhoto, pageOf, pathOf, photos, pickFolder, setPicked, thumb } from './lib';
import type { Library, Photo } from './lib';
import { asking, helping, helps, setHelps } from './look';

export const LIKE = 'M4 8h9v9H4zM11 8V5h9v9h-3', MOVE = 'M3 7h6l2 2h10v9H3zM10 13.5h6M13.5 11l2.5 2.5-2.5 2.5', FILE = 'M7 3h7l4 4v14H7zM14 3v4h4';
const PAGE = 120, LIKELY = 200;

/** Moves photos into a folder, says what became of it, and offers the way back. True when something moved. */
export async function move(lib: Library, some: { id: number; to: string }[], after: () => void): Promise<boolean> {
  const r = await photos.post(`/${lib.id}/move`, { moves: some });
  if (r.left.length) void dialog(t('{n}장은 그대로 두었습니다', { n: r.left.length }), h('ul', { class: 'plain small' }, r.left.slice(0, 20).map((x: { path: string; why: string }) => h('li', null, h('code', null, x.path.split('/').pop()), ' ', x.why))), { justClose: true });
  if (r.moved) flash('ok', t('사진 {n}장을 옮겼습니다.', { n: r.moved }), { label: t('되돌리기'), run: () => void act(null, async () => { await photos.post(`/${lib.id}/undo`, { batch: r.batch }); after(); }) });
  return r.moved > 0;
}

export async function browse(id: string, ctx: AppContext): Promise<void> {
  let lib: Library = await photos.get(`/${id}`);
  let tables: Tables | null = null;
  const asked = new URLSearchParams(location.search);
  let folder: string | null = asked.get('folder'), like: number | null = Number(asked.get('like')) || null, where: Where = NONE;
  let own: { look: string } | { picture: string } | null = null, face = '';  // a photo of the person's own that is searched by
  let all: Photo[] = [], total = 0, turn = 0, loading = false;
  const picked = new Set<number>();
  let anchor = -1;

  const grid = h('ul', { class: 'shots' }), bar = h('div', { class: 'shots-bar' }), end = h('div', { class: 'shots-end' }), note = h('div');
  const list = h('ul', { class: 'folder-list' }), page = h('div', { class: 'photos-page' }), help = h('div');

  const nowWhere = (): Where => {
    const of = [...where.of, ...(folder === null ? [] : [{ field: 'folder', op: 'in', value: folder }])];
    return folder !== null && where.any && where.of.length > 1 ? { any: false, of } : { any: where.any && folder === null, of };
  };
  const byLook = (): boolean => like !== null || own !== null;

  async function more(): Promise<void> {
    if (loading || (all.length && (all.length >= total || (byLook() && all.length >= LIKELY)))) return;
    loading = true;
    const mine = turn;
    try {
      const d = await photos.post(`/${id}/find`, { ...(own ?? (like !== null ? { like } : {})), where: nowWhere(), offset: all.length, n: PAGE });
      if (mine !== turn) return;
      total = d.total;
      const next = d.photos as Photo[];
      all = [...all, ...next];
      grid.append(...next.map(p => cell(id, p, { open: show, pick: lib.ro ? undefined : pick, picked: picked.has(p.id) })));
      replace(note, !all.length && empty(lib.photos ? t('맞는 사진이 없습니다.') : lib.working ? t('사진을 찾는 중입니다. 읽는 대로 보입니다.') : t('이 폴더에는 사진이 없습니다.')));
      drawBar();
    } catch (e) { if (mine === turn) { replace(note, empty(message(e))); total = 0; } } finally { loading = false; }
    if (mine === turn && end.isConnected && end.getBoundingClientRect().top < innerHeight + 800 && all.length < total) void more();
  }
  function again(): void {
    turn++; loading = false; all = []; total = 0; picked.clear();
    replace(grid); drawBar();
    void more();
  }
  /** The page as it is asked for now: its address says it, so that the way back and a link lead to it. */
  function to(change: { folder?: string | null; like?: number | null }): void {
    if ('folder' in change) folder = change.folder!;
    if ('like' in change) { like = change.like!; own = null; }
    const q = new URLSearchParams([...(folder === null ? [] : [['folder', folder]]), ...(like === null ? [] : [['like', String(like)]])]);
    ctx.move(`${pageOf(id)}${q.size ? `?${q}` : ''}`);
    drawFolders(); again();
    window.scrollTo(0, 0);
  }

  const acts = [
    { sign: LIKE, label: t('비슷한 사진'), run: (p: { path: string }, shut: () => void) => { const x = all.find(y => pathOf(lib, y) === p.path); if (x) { shut(); to({ like: x.id, folder: null }); } } },
    ...(lib.ro ? [] : [{ sign: MOVE, label: t('옮기기…'), run: (p: { path: string }, shut: () => void) => { const x = all.find(y => pathOf(lib, y) === p.path); if (x) { shut(); void moveSome([x]); } } }]),
    { sign: FILE, label: t('파일에서 보기'), run: (p: { path: string }, shut: () => void) => { const at = ctx.href('storage', lib.place); if (at) { shut(); go(`${at}?path=${encodeURIComponent(p.path)}`); } } },
  ];
  const show = (p: Photo): void => openPhoto(lib, all, p, acts);

  function pick(p: Photo, on: boolean, through: boolean): void {
    const at = all.indexOf(p), run = through && anchor >= 0 ? all.slice(Math.min(anchor, at), Math.max(anchor, at) + 1) : [p];
    for (const x of run) { if (on) picked.add(x.id); else picked.delete(x.id); }
    anchor = at;
    for (const el of grid.children) setPicked(el, picked.has(Number((el as HTMLElement).dataset.photo)));
    drawBar();
  }
  const pickNone = (): void => { picked.clear(); for (const el of grid.children) setPicked(el, false); drawBar(); };

  async function moveSome(some: Photo[]): Promise<void> {
    const f = await pickFolder(lib, t('옮길 폴더'), { make: true, ok: t('옮기기') });
    if (f === null) return;
    await act(null, async () => { if (await move(lib, some.map(p => ({ id: p.id, to: f })), () => void fresh())) await fresh(); });
  }
  /** The library as it is now, and the photos again. */
  async function fresh(): Promise<void> { lib = await photos.get(`/${id}`); drawFolders(); drawHead(); again(); }

  async function byOwn(file: File): Promise<void> {
    replace(note, h('p', { role: 'status', class: 'muted' }, t('사진을 살펴보는 중…')));
    try {
      own = await asking(file);
      like = null; folder = null;  // in all of them, wherever one was looking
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
    tables ??= (await photos.get(`/${id}/policy`)).tables;
    let next = where;
    if (await dialog(t('조건으로 찾기'), conditions(lib, tables!, where, w => { next = w; }), { ok: t('찾기') })) { where = next; again(); }
  }

  function drawBar(): void {
    if (picked.size && !bar.classList.contains('picking')) body.style.setProperty('--bar', `${bar.offsetHeight}px`);  // its place is kept: the photos stay where they are
    bar.classList.toggle('picking', picked.size > 0);
    if (picked.size) {
      const some = all.filter(p => picked.has(p.id));
      replace(bar, h('strong', { class: 'picked' }, t('{n}장 고름', { n: picked.size })), button(t('옮기기…'), () => moveSome(some)),
        some.length === 1 && lib.looks.ready && button(t('비슷한 사진'), () => to({ like: some[0].id, folder: null }), 'secondary'), button(t('고르기 해제'), pickNone, 'link'));
      return;
    }
    const by = own ? h('img', { src: face, alt: '', class: 'shots-face' }) : like !== null ? h('span', { class: 'shots-face' }, thumb(id, like)) : null;
    replace(bar, by,
      h('span', { class: 'shots-said' }, h('strong', null, byLook() ? t('이 사진과 닮은 순서') : folder === null ? t('모든 사진') : folderName(folder)), ' ', h('span', { class: 'badge' }, total > 0 && !byLook() && num(total))),
      where.of.map((c, i) => h('button', { type: 'button', class: 'chip', title: t('이 조건 빼기'), onclick: () => { where = { ...where, of: where.of.filter((_, j) => j !== i) }; again(); } }, tables && reads(tables, c), ' ×')),
      h('span', { class: 'actions' }, byLook() && button(t('모든 사진'), () => to({ like: null }), 'link'),
        lib.looks.ready && button(t('사진으로 찾기…'), choose, 'secondary'), button(t('조건…'), ask, 'secondary'),
        menuButton(() => [{ items: [{ label: t('폴더 다시 보기'), detail: t('밖에서 넣은 사진 찾기'), run: () => act(null, async () => { await photos.post(`/${id}/look-again`); await fresh(); }) },
          ...(lib.looks.ready ? [{ label: t('이 기기에서 살펴보기'), detail: helps() ? t('켜짐') : t('꺼짐'), run: () => { setHelps(!helps()); drawHead(); flash('ok', helps() ? t('사진으로 찾을 때 이 기기가 살펴보고, 사이트에는 숫자만 보냅니다.') : t('사진으로 찾을 때 사이트가 살펴봅니다.')); } }] : []),
          ...(lib.wrong ? [{ label: t('읽지 못한 파일'), detail: num(lib.wrong), run: faults }] : [])] }], t('이 사진 폴더의 메뉴'))));
  }
  async function faults(): Promise<void> {
    const d = await photos.get(`/${id}/faults`);
    await dialog(t('읽지 못한 파일'), h('ul', { class: 'plain small faults' }, d.faults.map((f: { path: string; why: string }) => h('li', null, h('code', null, f.path), h('br'), h('span', { class: 'muted' }, f.why)))), { justClose: true });
  }

  const find = h('input', { type: 'search', placeholder: t('폴더 찾기'), 'aria-label': t('폴더 찾기'), oninput: () => drawFolders() });
  function drawFolders(): void {
    const words = find.value.toLowerCase().split(/\s+/).filter(Boolean), line = (to_: string | null, name: string, n: number, waits = false) => h('li', { class: folder === to_ ? 'current' : null },
      h('button', { type: 'button', 'aria-current': folder === to_ ? 'true' : null, onclick: () => to({ folder: to_, like: null }) }, to_ === null ? null : mark({ name: '', kind: 'dir' }), h('span', null, name), waits && h('span', { class: 'small muted' }, t('정리 전')), h('span', { class: 'badge' }, num(n))));
    replace(list, line(null, t('모든 사진'), lib.photos), lib.folders.filter(f => words.every(w => f.path.toLowerCase().includes(w))).map(f => line(f.path, folderName(f.path), f.n, f.waiting)));
    side.name(folder === null ? '' : folderName(folder));
  }
  const side = beside(page, h('div', null, find, list), list, t('폴더'));
  const body = h('div', { class: 'photos-body' }, bar, note, grid, end);
  page.append(side.el, body);

  // a photo dropped anywhere on the page is searched by
  page.addEventListener('dragover', ev => { if (lib.looks.ready && ev.dataTransfer?.types.includes('Files')) { ev.preventDefault(); page.classList.add('drop'); } });
  page.addEventListener('dragleave', ev => { if (!page.contains(ev.relatedTarget as Node)) page.classList.remove('drop'); });
  page.addEventListener('drop', ev => {
    page.classList.remove('drop');
    const f = [...(ev.dataTransfer?.files ?? [])].find(x => x.type.startsWith('image/'));
    if (f && lib.looks.ready) { ev.preventDefault(); void byOwn(f); }
  });
  new IntersectionObserver(es => { if (es.some(e => e.isIntersecting)) void more(); }, { rootMargin: '800px' }).observe(end);
  keys([{ key: 'Escape', label: t('고르기 해제'), run: pickNone, when: () => picked.size > 0 }]);

  const top = h('div');
  const drawHead = (): void => { replace(top, head(lib)); replace(help, helping(lib, () => void fresh())); };
  drawHead(); drawFolders();
  title(`${lib.name} · ${t('사진')}`);
  replace(main(), top, help, page);
  again();

  // while the folders are walked and read, what is new shows as it comes
  let had = lib.photos + lib.read;
  const look = async (): Promise<void> => {
    if (!page.isConnected) return;
    if (!document.hidden) {
      const now: Library = await photos.get(`/${id}`).catch(() => lib);
      const n = now.photos + now.read, news = n !== had && !picked.size && !document.querySelector('dialog[open]') && window.scrollY < 200;
      if (news || (!now.working && lib.working)) { lib = now; had = n; drawFolders(); drawHead(); if (news && all.length < 2 * PAGE) again(); }
      if (!now.working) return;
    }
    window.setTimeout(() => void look(), 4000);
  };
  if (lib.working || lib.read < lib.photos) window.setTimeout(() => void look(), 2500);
}
