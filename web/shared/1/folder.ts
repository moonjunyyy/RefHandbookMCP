// One folder page for every place whose files the site shows as a page of their own: the sandbox's workspace and the
// directories its policies mount (the MCP app's Files), and a person's or a project's storage (the files app, /files).
// A place gives where its files API is and how its pages are addressed; the page is this one part — so a place never
// lacks what another has (docs/files.md §1).
//
// The page is one list: the path above it (every folder of the path a link and a place to drop onto), the folder's
// entries with their mark, kind, size and time, sorted by the column pressed, and what the folder holds in a line below.
// There is no tree beside it (2026-12-25): the path and the row up lead out of the folder, a folder held over with a
// drag opens, and 옮기기… has the tree to pick from — the second list of the same names only took the width.
//
// Several entries are picked by their boxes (a slide down the boxes picks a run, the head's box all), by a frame drawn
// with the mouse over the rows, or by a press on a row (Ctrl or ⌘ one more, Shift a run), and are dragged, downloaded,
// moved or deleted together. How a folder is shown (the order, the hidden names) is the person's, kept with their account.
//
// A file has a page of its own, which shows what is in it (viewer.ts).

import { api, button, dialog, empty, flash, go, h, keys as pageKeys, link, menu, menuButton, message, num, onMenu, prefs, replace, savePrefs, section, settle, tag } from '/auth/static/site.js';
import type { Child, FilesView, Json, MenuItem, MenuSection } from '/auth/static/site.js';
import { t } from './i18n';
import { copyText } from './clipboard';
import { explorer, followed, inside, isHidden, parentOf, quietClick, toTrash, within as under } from './explorer';
import type { Entry } from './explorer';
import { kindWord, mark, modeWord, size, stamp } from './filekind';
import { gauge } from './room';
import type { Room } from './room';
import { remove, take } from './take';
import { shown as fileShown } from './viewer';

/** What another app has of the same files, for the pages of the files (docs/frame.md §1.9): a word beside a folder's name, what
 * stands for a file of a folder in place of its mark, and the ways an entry is opened there, or what it is made to be there
 * (`run`). The one marked `first` stands at the head of the entry's own page too. */
export interface Lens {
  note?(path: string): Child;
  faces?(dir: string): Promise<((name: string) => HTMLElement | null) | null>;
  ways(path: string, kind: string): Way[];
}
export interface Way { label: string; detail?: string; href?: string; run?(): unknown; first?: boolean }

export interface Place {
  id: string;                     // names the place for the file view (a row and a crumb carry it: where a drag may land)
  name: string;                   // the place's top as the path line shows it ('/work', '내 저장소')
  files: string;                  // the files API: GET ?path= · /info · /raw · /download · /mkdir · /move · DELETE ?path= · /upload
  href(path: string): string;     // the page of a path in the place: its address with ?path=
  trash?: string;                 // where deleted things go; absent: a deletion is for good
  notes?: Room['notes'];          // what is said of the place's room (room.ts), in the app's words
  pack?: boolean;                 // it takes the names of what is downloaded together by themselves (POST /pack; take.ts)
  lens?: Promise<Lens | null>;    // what else the files are, once that is known
}

const trimmed = (p: string) => p.trim().replace(/^\/+|\/+$/g, '');
/** The path the page's address names. */
export const pathHere = () => trimmed(new URLSearchParams(location.search).get('path') ?? '');

/** The places beside the one that is open, a tab each (as SMB's list of shares is a step away); none when it is the only
 * one. `off`: a place that does not open now — its page says why. */
export function placeSwitch(places: { id: string; name: string; off?: boolean }[], at: string, href: (id: string) => string): HTMLElement | null {
  return places.length < 2 ? null : settle(h('nav', { class: 'tabs place-switch', 'aria-label': t('저장소') }, places.map(p => {
    const a = link(href(p.id), mark({ name: p.name, kind: 'dir' }), p.name);
    if (p.off) a.className = 'off';
    if (p.id === at) a.setAttribute('aria-current', 'true');
    return a;
  })), 'places');
}

/** The columns a folder is sorted by: what of an entry is compared, and whether the greatest comes first when pressed. */
const COLUMNS: { id: string; label: () => string; key(e: Json): string | number; down?: boolean; cls: string }[] = [
  { id: 'name', label: () => t('이름'), key: e => e.name, cls: '' },
  { id: 'kind', label: () => t('종류'), key: e => kindWord(e), cls: 'kind' },
  { id: 'size', label: () => t('크기'), key: e => (e.kind === 'dir' ? e.items ?? 0 : e.size), down: true, cls: 'num' },
  { id: 'mtime', label: () => t('수정한 때'), key: e => e.mtime ?? 0, down: true, cls: 'time' },
];

const byName = (a: Json, b: Json) => a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' });

/** The entries in the person's order: folders first, then by the column, a tie by name. */
function ordered(entries: Json[], view: FilesView): Json[] {
  const col = COLUMNS.find(c => c.id === view.sort) ?? COLUMNS[0];
  const way = view.desc ? -1 : 1;
  return [...entries].sort((a, b) => {
    const folder = (a.kind === 'dir' ? 0 : 1) - (b.kind === 'dir' ? 0 : 1);
    if (folder) return folder;
    if (col.id === 'name') return way * byName(a, b);
    const x = col.key(a), y = col.key(b);
    return way * (typeof x === 'string' ? x.localeCompare(String(y)) : x - Number(y)) || byName(a, b);
  });
}

/** What an entry holds, in short: a folder's number of entries, a file's size. */
const held = (e: Json): string => (e.kind === 'dir' ? (e.items == null ? '' : t('{n}개', { n: num(e.items) === '-' ? 0 : num(e.items) }))
  : e.kind === 'file' ? size(e.size) : '');

/** The page of `path` in a place: its folder's entries, or the file. Returns the element the page shows. */
export async function folderPage(place: Place, path: string): Promise<HTMLElement> {
  const files = api(place.files);
  const at = (what: string, ps: string[]) => `${place.files}${what}?${ps.map(p => `path=${encodeURIComponent(p)}`).join('&')}`;
  const d = await files.get(`?path=${encodeURIComponent(path)}`);
  const ro = d.ro === true;
  const redraw = (p: string) => go(place.href(p));  // the page again, at p (the same page: drawn anew)
  let lens: Lens | null = null;
  const ways = (p: string, kind: string): Way[] => lens?.ways(p, kind) ?? [];
  const goes = (w: Way): void => { if (w.href) go(w.href); else void w.run?.(); };
  /** The ways out of this page to where the same thing is something else, at its head. */
  const doors = (kind: string): Child => ways(path, kind).filter(w => w.first).map(w => button(w.label, () => goes(w), 'secondary'));

  const entryOf = (p: string, e: Json): Entry =>
    ({ name: p.split('/').pop() ?? '', path: p, kind: e.kind === 'dir' ? 'dir' : e.kind === 'file' ? 'file' : 'other', size: e.size, mode: e.mode });
  const gone = (ps: string[]) => !place.trash || ps.every(p => under(place.trash!, p));  // deleting it here is for good

  // what is done to an entry, and how it is dragged: the site's one file view (lib/explorer.ts), its tree not shown here
  const view = explorer({
    id: place.id,
    inApp: true,
    ro,
    list: async dir => ((await files.get(`?path=${encodeURIComponent(dir)}`)).entries ?? []).map((e: Json) => entryOf(inside(dir, e.name), e)),
    href: e => (e.kind === 'other' ? null : place.href(e.path)),
    mkdir: p => files.post('/mkdir', { path: p }),
    move: async (from, to) => (await files.post('/move', { from, to })).path,
    moveAll: async (from, into) => (await files.post('/move', { from, into })).moved,
    remove: ps => remove(place.files, ps),
    removal: es => {
      const one = es.length === 1 ? es[0] : null;
      if (!gone(es.map(e => e.path))) return toTrash(es, place.name, place.trash!);
      return !one ? t('폴더는 그 안의 것과 함께 지워집니다. 되돌릴 수 없습니다.')
        : one.kind === 'dir' ? t('{name} 폴더와 그 안의 모든 것을 지웁니다. 되돌릴 수 없습니다.', { name: one.path })
        : t('{name} 을(를) 지웁니다. 되돌릴 수 없습니다.', { name: one.path });
    },
    trash: place.trash,
    download: p => at('/download', [p]),
    extra: (e): MenuItem[] => [
      ...ways(e.path, e.kind).map(w => ({ label: w.label, detail: w.detail, run: () => goes(w) })),
      ...(e.kind === 'file' ? [{ label: t('브라우저에서 열기'), detail: t('새 탭'), run: () => { window.open(at('/raw', [e.path]), '_blank', 'noopener'); } }] : []),
      { label: t('정보…'), run: () => about(e.path) },
    ],
    upload: ro ? undefined : `${place.files}/upload`,
  }, {
    // the page again where the person is now (a drag may have opened another folder meanwhile): the open thing follows
    // its new name; what went leaves for the folder it was in
    changed: c => {
      const here = pathHere();
      redraw(c.kind === 'moved' ? followed(c.moves, here)
        : c.kind === 'removed' ? c.paths.reduce((p, x) => (under(x, p) ? parentOf(x) : p), here) : here);
      return true;
    },
    open: dir => { if (dir !== pathHere()) redraw(dir); },
  });

  /** An entry in full: what the list says of it exactly, where it is, and for a folder what it holds all the way down. */
  async function about(p: string): Promise<void> {
    const i = await files.get(`/info?path=${encodeURIComponent(p)}`);
    const row = (term: string, ...value: Child[]) => [h('dt', null, term), h('dd', null, ...value)];
    const total = i.total && [t('파일 {files}개 · 폴더 {folders}개', { files: i.total.files.toLocaleString(), folders: i.total.folders.toLocaleString() }),
      ' · ', size(i.total.bytes), i.total.more && ` ${t('이상')}`];
    await dialog(i.name || place.name, h('dl', { class: 'file-about' },
      row(t('종류'), mark(i), kindWord(i)),
      i.kind === 'file' && row(t('크기'), `${size(i.size)} (${i.size.toLocaleString()} B)`),
      total && row(t('안에 든 것'), total),
      i.target && row(t('가리키는 곳'), h('code', null, i.target)),
      row(t('수정한 때'), new Date(i.mtime * 1000).toLocaleString()),
      row(t('권한'), h('code', null, modeWord(i.mode))),
      row(t('위치'), h('code', { class: 'where' }, i.where), ' ', button(t('복사'), () => copyText(i.where), 'link'))), { justClose: true });
  }

  /** An entry's actions, at its row and at the head of its own page. */
  const entryMenu = (p: string, e: Json, opened = false): MenuSection[] => view.menu(entryOf(p, e), opened);

  // the path: the place's top and every folder above, each a link and a place to drop onto
  const parts = path.split('/').filter(Boolean);
  const crumb = (p: string, name: string, last: boolean) => {
    const a = link(place.href(p), !p && mark({ name, kind: 'dir' }), name);
    if (last) a.setAttribute('aria-current', 'page');
    if (!last || d.kind === 'dir') { a.dataset.dir = p; a.dataset.explorer = place.id; }
    return a;
  };
  const crumbs = h('nav', { class: 'crumbs', 'aria-label': t('경로') }, crumb('', place.name, !parts.length),
    parts.map((p, i) => [h('span', { class: 'muted', 'aria-hidden': 'true' }, '/'), crumb(parts.slice(0, i + 1).join('/'), p, i === parts.length - 1)]));

  if (d.kind !== 'dir') return filePage();

  // ── the folder ──

  const all: Json[] = d.entries;
  let rows: Json[] = [];                       // the entries shown, in their order
  const trs = new Map<string, HTMLElement>();  // by name
  const boxes = new Map<string, HTMLInputElement>();
  const picked = new Set<string>();
  let anchor = '';                             // the entry a run is picked from
  const whole = (e: Json) => entryOf(inside(path, e.name), e);
  const pickedEntries = () => rows.filter(e => picked.has(e.name)).map(whole);

  const head = h('div', { class: 'actions folder-tools' });
  const body = h('div');
  const foot = h('p', { class: 'folder-foot small muted' });
  const every = h('input', { type: 'checkbox', 'aria-label': t('모두 고르기'),
                             onchange: () => { pickOnly(every.checked ? rows.map(e => e.name) : []); } });

  /** The view as the person set it, kept with their account; the list is drawn again at once. */
  function setView(change: FilesView): void {
    const next = { ...prefs.files, ...change };
    prefs.files = next;
    drawRows();
    void savePrefs({ files: next }).catch(e => flash('error', message(e)));
  }
  const sortBy = (id: string): void => {
    const now = prefs.files ?? {}, col = COLUMNS.find(c => c.id === id)!;
    setView({ sort: id, desc: (now.sort ?? 'name') === id ? !now.desc : !!col.down });
  };

  const viewMenu = (): MenuSection[] => {
    const v = prefs.files ?? {}, by = v.sort ?? 'name';
    return [
      { title: t('정렬'), items: COLUMNS.map(c => ({ label: c.label(), detail: by === c.id ? (v.desc ? t('내림차순 ↓') : t('오름차순 ↑')) : '', run: () => sortBy(c.id) })) },
      { title: t('보기'), items: [{ label: v.hidden ? t('숨긴 항목 감추기') : t('숨긴 항목 보기'), run: () => setView({ hidden: !v.hidden }) }] },
    ];
  };
  const viewButton = h('button', { type: 'button', class: 'secondary', 'aria-haspopup': 'menu', onclick: () => { menu(viewButton, viewMenu()); } }, t('보기'));

  /** What the folder's own ⋯ holds: its menu, and the way into the trash. */
  function folderMenu(): MenuSection[] {
    const own: MenuSection[] = path ? entryMenu(path, { kind: 'dir' }, true)
      : [{ items: [{ label: t('내려받기'), detail: 'zip', run: () => location.assign(at('/download', [''])) }, { label: t('정보…'), run: () => about('') }] }];
    if (place.trash && !under(place.trash, path)) own.push({ items: [{ label: t('휴지통 열기'), detail: place.trash, run: () => go(place.href(place.trash!)) }] });
    return own;
  }

  const downloadPicked = (): Promise<void> => take(place.files, pickedEntries().map(e => e.path), place.pack);

  /** The head of the folder: what to do with it, or, while something is picked, with the pick. */
  function drawHead(): void {
    replace(head, picked.size
      ? [h('strong', { class: 'picked' }, t('{n}개 고름', { n: picked.size })),
         button(t('내려받기'), downloadPicked),
         !ro && button(t('옮기기…'), () => view.moveTo(pickedEntries()), 'secondary'),
         !ro && button(t('지우기'), () => view.remove(pickedEntries()), 'danger'),
         button(t('고르기 해제'), () => pickOnly([]), 'link')]
      : [doors('dir'), !ro && button(t('새 폴더'), () => view.makeFolder(path), 'secondary'),
         !ro && button(t('올리기'), () => view.send(path), 'secondary'),
         viewButton, menuButton(folderMenu, t('이 폴더의 메뉴'))]);
  }

  /** The pick as it stands: the rows marked, their boxes, the head. */
  function shown(): void {
    for (const e of rows) {
      const on = picked.has(e.name);
      trs.get(e.name)?.classList.toggle('picked', on);
      trs.get(e.name)?.setAttribute('aria-selected', String(on));
      const box = boxes.get(e.name);
      if (box) box.checked = on;
    }
    every.checked = picked.size > 0 && picked.size === rows.length;
    every.indeterminate = picked.size > 0 && picked.size < rows.length;
    drawHead();
  }
  function pickOnly(names: Iterable<string>): void {
    picked.clear();
    for (const n of names) picked.add(n);
    shown();
  }
  /** The names from one row to another, both ends included. */
  const run = (a: string, b: string): string[] => {
    const i = rows.findIndex(e => e.name === a), j = rows.findIndex(e => e.name === b);
    return i < 0 || j < 0 ? [b] : rows.slice(Math.min(i, j), Math.max(i, j) + 1).map(e => e.name);
  };
  /** A press on a row or its box: that one, one more (`more`), or the run to it (`through`). */
  function pick(name: string, how: { more?: boolean; through?: boolean }): void {
    if (how.through && anchor) { pickOnly([...(how.more ? picked : []), ...run(anchor, name)]); return; }
    anchor = name;
    if (!how.more) { pickOnly([name]); return; }
    if (!picked.delete(name)) picked.add(name);
    shown();
  }

  let face: ((name: string) => HTMLElement | null) | null = null;
  const markOf = (e: Json): Element => { const own = e.kind === 'file' && face?.(e.name); return own ? h('span', { class: 'file-face' }, own) : mark(e); };
  const noteOf = (p: string): HTMLElement => h('span', { class: 'file-note', 'data-note': p }, lens?.note?.(p));
  const entryRow = (e: Json) => {
    const p = inside(path, e.name), opens = e.kind === 'dir' || e.kind === 'file';
    const box = h('input', { type: 'checkbox', 'aria-label': t('{name} 고르기', { name: e.name }) });
    box.addEventListener('click', (ev: MouseEvent) => pick(e.name, { more: true, through: ev.shiftKey }));
    boxes.set(e.name, box);
    const name = opens ? link(place.href(p), markOf(e), h('span', null, e.name)) : h('span', null, mark(e), h('span', null, e.name));
    name.classList.add('file-name');
    const words = [held(e), kindWord(e)].filter(Boolean).join(' · ');
    const tr = h('tr', { class: isHidden(e.name) ? 'hidden-name' : null, 'data-name': e.name,
                         ...(e.kind === 'dir' ? { 'data-dir': p, 'data-explorer': place.id } : {}) },
      h('td', { class: 'pick' }, box),
      h('td', { class: 'wrap' }, name, e.target && h('span', { class: 'muted small' }, ' → ', e.target), e.kind === 'dir' && noteOf(p),
        h('span', { class: 'file-line small muted' }, words, words && ' · ', stamp(e.mtime))),
      h('td', { class: 'kind muted small' }, kindWord(e)),
      h('td', { class: 'num muted small', title: e.kind === 'file' ? `${e.size.toLocaleString()} B` : null }, held(e)),
      h('td', { class: 'time muted small' }, stamp(e.mtime)),
      h('td', { class: 'actions' }, menuButton(() => rowMenu(e), t('{name} 의 메뉴', { name: e.name }))));
    tr.addEventListener('click', ev => {
      if ((ev.target as Element).closest('a, button, input, td.pick')) return;
      const finger = (ev as PointerEvent).pointerType === 'touch';
      if (finger && !picked.size) { if (opens) go(place.href(p)); return; }  // a finger's tap on the row opens it, as its name does
      pick(e.name, { more: finger || ev.ctrlKey || ev.metaKey, through: ev.shiftKey });
    });
    tr.addEventListener('dblclick', ev => { if (opens && !(ev.target as Element).closest('a, button, input')) go(place.href(p)); });
    onMenu(tr, () => rowMenu(e));
    return view.drag(tr, entryOf(p, e), { handle: '.file-name', along: x => (picked.has(e.name) ? pickedEntries() : [x]) });
  };
  /** A row's menu: the entry's own — of a picked one among several, the pick's. */
  function rowMenu(e: Json): MenuSection[] {
    if (!picked.has(e.name) || picked.size < 2) return entryMenu(inside(path, e.name), e);
    const es = pickedEntries();
    return [{ title: t('{n}개 고름', { n: es.length }), items: [
      { label: t('내려받기'), detail: 'zip', run: downloadPicked },
      ...(ro ? [] : [{ label: t('옮기기…'), run: () => view.moveTo(es) }, { label: t('지우기'), danger: true, detail: place.trash ?? '', run: () => view.remove(es) }])] }];
  }

  const headCell = (c: (typeof COLUMNS)[number]) => {
    const v = prefs.files ?? {}, on = (v.sort ?? 'name') === c.id;
    return h('th', { class: c.cls || null, 'aria-sort': on ? (v.desc ? 'descending' : 'ascending') : 'none' },
      h('button', { type: 'button', class: 'link sort', onclick: () => sortBy(c.id) }, c.label(),
        h('span', { class: 'sort-way', 'aria-hidden': 'true' }, on ? (v.desc ? '↓' : '↑') : '')));
  };

  /** The list as the view says: the row up, the entries, and the line under them. */
  function drawRows(): void {
    const v = prefs.files ?? {};
    const hidden = all.filter(e => isHidden(e.name)).length;
    rows = ordered(v.hidden ? all : all.filter(e => !isHidden(e.name)), v);
    for (const n of [...picked]) if (!rows.some(e => e.name === n)) picked.delete(n);
    trs.clear(); boxes.clear();
    const up = parentOf(path);
    const list = h('tbody', null,
      path && h('tr', { class: 'up', 'data-dir': up, 'data-explorer': place.id }, h('td', { class: 'pick' }),
        h('td', { class: 'wrap', colspan: 5 }, link(place.href(up), mark('up'), h('span', null, t('상위 폴더')), h('span', { class: 'muted small' }, up.split('/').pop() || place.name)))),
      rows.map(e => { const tr = entryRow(e); trs.set(e.name, tr); return tr; }));
    list.querySelector('tr.up a')?.classList.add('file-name');
    replace(body, h('div', { class: 'table-wrap' }, h('table', { class: 'files' },
      h('thead', null, h('tr', null, h('th', { class: 'pick' }, rows.length > 0 && every), COLUMNS.map(headCell), h('th', { class: 'actions' }))), list)),
      !rows.length && empty(all.length ? t('숨긴 항목만 있습니다.') : t('비어 있습니다.')));
    const dirs = rows.filter(e => e.kind === 'dir').length, sum = rows.reduce((n, e) => n + (e.kind === 'file' ? e.size : 0), 0);
    replace(foot, rows.length > 0 && [t('폴더 {n}개', { n: dirs }), ' · ', t('파일 {n}개', { n: rows.length - dirs }), sum > 0 && ` (${size(sum)})`],
      hidden > 0 && [rows.length > 0 && ' · ', v.hidden ? t('숨긴 항목 {n}개 포함', { n: hidden }) : t('숨긴 항목 {n}개', { n: hidden }), ' ',
        button(v.hidden ? t('감추기') : t('보기'), () => setView({ hidden: !v.hidden }), 'link')]);
    shown();
  }

  // ── picking by a drag: down the boxes (a finger's too), or a frame drawn over the rows with the mouse ──

  const rowAt = (y: number): string | null => {
    for (const [name, tr] of trs) { const r = tr.getBoundingClientRect(); if (y >= r.top && y < r.bottom) return name; }
    return null;
  };
  /** Follow a pointer until it is let go: `move` at every step (true once it has become a drag), the click after a drag quiet. */
  function follow(down: PointerEvent, move: (ev: PointerEvent) => boolean, done: () => void): void {
    let dragged = false;
    const step = (ev: PointerEvent): void => {
      if (ev.pointerId !== down.pointerId) return;
      dragged = move(ev) || dragged;
      if (!dragged) return;
      ev.preventDefault();
      if (ev.clientY < 48) window.scrollBy(0, -16); else if (ev.clientY > innerHeight - 48) window.scrollBy(0, 16);
    };
    const end = (): void => {
      document.removeEventListener('pointermove', step);
      document.removeEventListener('pointerup', end);
      document.removeEventListener('pointercancel', end);
      if (dragged) quietClick();
      done();
    };
    document.addEventListener('pointermove', step);
    document.addEventListener('pointerup', end);
    document.addEventListener('pointercancel', end);
  }

  /** Down the boxes: every row from the first to the one under the pointer takes what the first took. */
  function sweep(down: PointerEvent): void {
    const first = rowAt(down.clientY);
    if (!first) return;
    const before = new Set(picked), on = !before.has(first);
    let last = first;
    follow(down, ev => {
      const now = rowAt(ev.clientY);
      if (!now || (now === last && last === first)) return false;
      last = now;
      const span = run(first, now);
      pickOnly(on ? [...before, ...span] : [...before].filter(n => !span.includes(n)));
      anchor = first;
      return true;
    }, () => undefined);
  }

  /** A frame from where the mouse went down to where it is: the rows it touches are the pick (with Ctrl, ⌘ or Shift, added). */
  function frameOver(down: PointerEvent): void {
    const before = down.ctrlKey || down.metaKey || down.shiftKey ? new Set(picked) : new Set<string>();
    const x0 = down.clientX + window.scrollX, y0 = down.clientY + window.scrollY;
    const box = h('div', { class: 'pick-frame' });
    follow(down, ev => {
      const x = ev.clientX + window.scrollX, y = ev.clientY + window.scrollY;
      if (!box.isConnected && Math.hypot(x - x0, y - y0) < 5) return false;
      if (!box.isConnected) { document.body.append(box); document.body.classList.add('picking'); }
      Object.assign(box.style, { left: `${Math.min(x, x0)}px`, top: `${Math.min(y, y0)}px`, width: `${Math.abs(x - x0)}px`, height: `${Math.abs(y - y0)}px` });
      const a = Math.min(y, y0) - window.scrollY, b = Math.max(y, y0) - window.scrollY;
      const hit = rows.filter(e => { const r = trs.get(e.name)!.getBoundingClientRect(); return r.bottom > a && r.top < b; }).map(e => e.name);
      pickOnly([...before, ...hit]);
      if (hit.length) anchor = hit[0];
      return true;
    }, () => { box.remove(); document.body.classList.remove('picking'); });
  }

  const pane = section('', h('div', { class: 'folder-head' }, crumbs, head), body, foot);
  pane.addEventListener('pointerdown', ev => {
    const on = ev.target as Element;
    if (ev.button !== 0) return;
    if (on.closest('tbody td.pick')) { sweep(ev); return; }
    if (ev.pointerType !== 'mouse' || on.closest('a, button, input, .file-name, thead, .folder-head, tr.picked')) return;
    ev.preventDefault();  // no text is selected under the frame
    (document.activeElement as HTMLElement | null)?.blur?.();
    frameOver(ev);
  });
  pane.addEventListener('click', ev => {  // a press beside the rows lets the pick go
    if (picked.size && !(ev.target as Element).closest('tr, a, button, input, .folder-head')) pickOnly([]);
  });

  /** The keyboard's own way down the list: the names, one after another. */
  const step = (by: number) => () => {
    const names = [...body.querySelectorAll<HTMLElement>('a.file-name')];
    const i = names.indexOf(document.activeElement as HTMLElement);
    names[i < 0 ? (by > 0 ? 0 : names.length - 1) : Math.max(0, Math.min(names.length - 1, i + by))]?.focus();
  };
  const some = () => picked.size > 0;
  pageKeys([
    { key: 'ArrowDown', label: t('다음 항목'), run: step(1) },
    { key: 'ArrowUp', label: t('이전 항목'), run: step(-1) },
    { key: 'Alt+ArrowUp', label: t('상위 폴더'), run: () => redraw(parentOf(path)), when: () => !!path },
    { key: 'Ctrl+a', label: t('모두 고르기'), run: () => pickOnly(rows.map(e => e.name)), when: () => rows.length > 0 },
    { key: '.', label: t('숨긴 항목 보기 · 감추기'), run: () => setView({ hidden: !prefs.files?.hidden }) },
    { key: 'F2', label: t('이름 바꾸기'), run: () => view.move(pickedEntries()[0]), when: () => picked.size === 1 && !ro },
    { key: 'Escape', label: t('고르기 해제'), run: () => pickOnly([]), when: some },
    { key: 'Delete', label: t('고른 것 지우기'), run: () => view.remove(pickedEntries()), when: () => some() && !ro },
  ]);

  drawRows();
  void place.lens?.then(x => {
    if (!(lens = x)) return;
    drawHead();
    for (const el of body.querySelectorAll<HTMLElement>('[data-note]')) replace(el, x!.note?.(el.dataset.note!));
    void x!.faces?.(path).then(f => {
      face = f;
      if (f) for (const e of rows) if (e.kind === 'file') trs.get(e.name)?.querySelector('.file-name > .file-mark')?.replaceWith(markOf(e));
    }).catch(y => console.warn('lens', y));
  }, e => console.warn('lens', e));
  // files dropped from the desktop onto the folder go into it (onto a folder's row: into that folder)
  const room = d.room && gauge(d.room, { name: place.name, notes: place.notes, again: async () => (await files.get(`?path=${encodeURIComponent(path)}`)).room });
  const page = h('div', { class: 'folder', 'data-dir': path, 'data-explorer': place.id }, room, pane);
  return ro ? page : view.takeDrops(page);

  // ── a file ──

  function filePage(): HTMLElement {
    const e = { kind: 'file', name: parts[parts.length - 1] ?? '', size: d.size, mode: 0 };
    const said = h('p', { class: 'folder-foot small muted' }, kindWord(e), ' · ', size(d.size));
    void files.get(`/info?path=${encodeURIComponent(path)}`).then(i => {
      replace(said, kindWord(i), ' · ', size(i.size), ' · ', stamp(i.mtime), ' · ', button(t('정보'), () => about(path), 'link'));
    }).catch(() => undefined);  // the line stands as the listing said it
    const raw = at('/raw', [path]);
    const { el, tools } = fileShown({ name: e.name, path, size: d.size, text: d.text, raw: p => at('/raw', [p ?? path]), href: place.href, open: redraw,
      beside: async () => { const v = prefs.files ?? {}; return ordered((await files.get(`?path=${encodeURIComponent(parentOf(path))}`)).entries.filter((x: Json) => v.hidden || !isHidden(x.name)), v); } });
    pageKeys([{ key: 'Alt+ArrowUp', label: t('상위 폴더'), run: () => redraw(parentOf(path)) }]);
    const door = h('span', { class: 'doors' });
    void place.lens?.then(x => { lens = x; replace(door, doors('file')); }, x => console.warn('lens', x));
    return h('div', { class: 'folder' }, section('',
      h('div', { class: 'folder-head' }, crumbs, h('div', { class: 'actions folder-tools' }, door,
        button(t('내려받기'), () => location.assign(at('/download', [path]))),
        button(t('브라우저에서 열기'), () => { window.open(raw, '_blank', 'noopener'); }, 'secondary'),
        tools,
        ro && tag(t('읽기 전용')),
        menuButton(() => entryMenu(path, e, true), t('{name} 의 메뉴', { name: e.name })))),
      said, el));
  }
}
