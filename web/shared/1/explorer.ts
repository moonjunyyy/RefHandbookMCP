// One file view for every place the site shows files: the tree of a place's folders and files, and what a person
// does with them there — open, a new file, a new folder, rename or move, download, delete. A page gives a Source
// (how a folder is listed and how each thing is done in that place: a vault, the sandbox's /work, a storage root);
// the tree, the menus and the dialogs are this one part, so a place never lacks what another has. The notes' side
// and the agents' Files page both draw it. A row's actions are under its ⋯ and its right-click (R10); a folder
// opens where it stands, and which folders are open is kept for the tab. A row is moved by dragging it onto a folder:
// its name follows the pointer as a ghost — a mouse's once it has moved a little, a finger's after a long press — and
// goes with what else is picked. A folder held over for a moment opens, so any folder is reached in one drag. The
// menu moves it too, without a drag (2026-12-20: a folder above, off the screen or not in the list, was hard to reach):
// one folder up at once, or into any folder picked from the place's folders.
// Files come in from the person's computer where the place takes them (lib/upload.ts): picked from the head or a
// folder's menu, or dropped from the desktop onto a folder of the tree (or onto a page's folder that takes drops).

import { button, dialog, flash, go, h, link, menu as menuAt, menuButton, message, onMenu, prefs, replace } from '/auth/static/site.js';
import type { Child, MenuItem, MenuSection } from '/auth/static/site.js';
import { mark as fileMark } from './filekind';
import { t } from './i18n';
import { into as pickInto } from './into';
import type { Offers } from './into';
import { long } from './long';
import { quietClick } from './picks';
import { dropped, pick, upload } from './upload';
import type { Item } from './upload';

export type Kind = 'dir' | 'file' | 'other';  // other: a link or a special file — moved or deleted, never followed

export interface Entry {
  name: string;
  path: string;     // from the top of the place, no leading slash
  kind: Kind;
  size?: number;
  mode?: number;    // its rwx bits, where the place says them
  label?: string;   // the name as the tree shows it (a note without its .md)
  blank?: boolean;  // opens outside the page (a raw file, in a new tab)
  leaf?: boolean;   // a folder with none in it, as the place shows it: a row, nothing to unfold
  note?: string;    // a word at the row's end: how many are in it
}

/** A thing that went from one path to another. */
export interface Move { from: string; path: string }

/** Where the open thing is after some moved: its path under the one it went with, or as it was. */
export const followed = (moves: Move[], path: string): string => {
  const m = moves.find(x => within(x.from, path));
  return m ? m.path + path.slice(m.from.length) : path;
};

/** A name the person's view leaves out unless they ask for it. */
export const isHidden = (name: string): boolean => name.startsWith('.');

/** What happened, for the page to follow (the open thing moved, went, or a new one is to be opened). */
export type Change =
  | { kind: 'made'; path: string; file: boolean }
  | { kind: 'moved'; moves: Move[] }
  | { kind: 'removed'; paths: string[] }
  | { kind: 'added'; paths: string[] };  // files sent from the person's computer

export interface Source {
  id: string;                                       // names the place: its open folders are kept under it
  list(dir: string): Entry[] | Promise<Entry[]>;    // a folder's entries; at once (an array) where the whole tree is at hand
  href(e: Entry): string | null;                    // the page an entry opens on, or null
  inApp?: boolean;                                  // its links go through the pages app (go); else the page handles them itself
  mkdir?(path: string): Promise<unknown>;           // absent: a folder comes with what is put into it
  move(from: string, to: string): Promise<string>;  // the path it has now
  moveAll?(from: string[], into: string): Promise<Move[]>;  // several into a folder, all or none (else one after another)
  remove(paths: string[]): Promise<unknown>;
  removal(es: Entry[]): Child;                      // what deleting them does, as the dialog says it
  trash?: string;                                   // where deleted things go ('.trash'), shown beside "delete"
  newFile?: { label: string; here: string; make(path: string): Promise<string> };  // the place's own new file (a note)
  fit?(from: string, to: string): string;           // the place's rule for a new name (a note keeps its .md)
  download?(path: string): string;                  // the address a file, or a folder as a zip, is downloaded from
  extra?(e: Entry): MenuItem[];                     // the place's own items for an entry
  ro?: boolean;                                     // nothing in it is changed from here
  sealed?(path: string): '' | 'in' | 'all';         // nothing is put into it (a zip); 'all': nor is it itself changed (what is in one)
  folders?(): Entry[];                              // all its folders, each after the one it is in, where the whole tree is at hand
  offers?(es: Entry[]): Promise<Offers[]>;          // what speaks for some of them, for these: they stand first where a folder is picked
  grows?: boolean;                                  // a folder that is not there comes about by what is moved into it
  typed?(from: string, to: string): string;         // a path as it was written for `from`, as the place means it
  upload?: string;                                  // where the place takes files sent in pieces (lib/upload.ts), if it does
  sentTo?(dir: string): string;                     // and a folder as that names it, where it is another place's
}

export interface Hooks {
  /** Before a change is made (after its dialog): false stops it — a draft the person would lose. */
  before?(): Promise<boolean>;
  /** After a change: the page follows it. True when the page drew itself anew (the tree need not). */
  changed(c: Change): boolean | void | Promise<boolean | void>;
  /** A folder of the page held over with a drag: the page opens it (a folder of the tree opens where it stands). */
  open?(dir: string): void;
}

/** How a row is dragged: `handle` — where a mouse takes hold of it (elsewhere on the row the page may do another thing);
 * a button may be one; `along` — everything that goes with it (what is picked, when it is one of them). A finger holds it
 * anywhere, long. `loose` — which hand carries one that is not picked, where drawing over them picks (picks.ts): the mouse
 * alone, or none, until it has stayed over a folder a moment; else either. `menu` — its menu, when it is not the entry's own. */
export interface Grip { handle?: string; along?(e: Entry): Entry[]; loose?: 'mouse' | 'none'; menu?(): MenuSection[] }

export interface Explorer {
  tree: HTMLElement;
  /** The head of the tree: the place's new file, and a new folder, made in `dir()`. */
  head(dir: () => string): HTMLElement;
  /** Open the folders above `path` (and it, when it is a folder) and mark it. */
  reveal(path: string): Promise<void>;
  /** Open the folders down to `path`; its row, when it has one. What is marked stays marked. */
  unfold(path: string): Promise<HTMLElement | null>;
  /** List the tree again as it stands (the open folders stay open). */
  refresh(): Promise<void>;
  /** An entry's actions: at its row, and at the head of the page that shows it (`here`: no "open"). In one order everywhere: what it is opened
   * for, what is put into it, what becomes of it, where else it leads, and — apart — that it is deleted. */
  menu(e: Entry, here?: boolean): MenuSection[];
  /** The actions of several that are picked, in the same order; `own`: the page's own for them, `take`: how the page downloads several, `title`: what they are called. */
  menuOf(es: Entry[], o: { title: string; take(): unknown; own?: MenuItem[] }): MenuSection[];
  /** And as the bar that stands over them while they are picked. */
  bar(es: Entry[], o: { title: string; take(): unknown; none(): void; own?: Child }): Child[];
  /** Rows for folders that were found, wherever they are: each does all that its row in the tree does. */
  found(es: Entry[], empty: string): HTMLElement;
  makeFolder(dir: string): Promise<void>;
  newFile(dir: string): Promise<void>;
  move(e: Entry): Promise<void>;
  /** Move entries into `dir` (the top: ''), or into a folder picked from the place's folders when `dir` is not given. */
  moveTo(es: Entry[], dir?: string): Promise<void>;
  remove(es: Entry[]): Promise<void>;
  /** Make an element a thing that is dragged onto the folders (a row of the tree is one; a row of the page's own list may be).
   * A folder outside the tree takes drops when it carries data-dir (its path) and data-explorer (the source's id). */
  drag<T extends HTMLElement>(el: T, e: Entry, grip?: Grip): T;
  /** Send files from the person's computer into `dir`: picked (a folder with what it holds when `folder`), or given. */
  send(dir: string, folder?: boolean, items?: Item[]): Promise<void>;
  /** Make an element take files dropped from the desktop: onto a folder in it (data-dir), else onto the element as a
   * whole when it carries data-dir itself. The tree takes them (outside every folder: the top). */
  takeDrops<T extends HTMLElement>(el: T): T;
}

const trimmed = (p: string) => p.trim().replace(/^\/+|\/+$/g, '');
export const parentOf = (p: string) => p.slice(0, Math.max(0, p.lastIndexOf('/')));
export const inside = (dir: string, name: string) => (dir ? `${dir}/${name}` : name);
/** True when `p` is `dir` or under it. */
export const within = (dir: string, p: string) => p === dir || p.startsWith(`${dir}/`);

const order = (es: Entry[]) => [...es].sort((a, b) => (a.kind === 'dir' ? 0 : 1) - (b.kind === 'dir' ? 0 : 1)
  || a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' }));

const HOLD = 700;  // ms a drag is held over a folder before the folder opens
const STAY = 260;  // ms over a folder after which what draws over things carries the one it began at
const EDGE = 48;   // px from the window's edge where a drag scrolls the page

/** What deleting entries does, where what is deleted goes to the place's trash (`trash`; `place`: its name). */
export const toTrash = (es: Entry[], place: string, trash: string): Child => (es.length === 1 ? [es[0].path, ' ', h('span', { class: 'muted small' }, t('({trash} 로 옮깁니다)', { trash }))]
  : t('고른 것을 {place} 의 {trash} 로 옮깁니다.', { place, trash }));

// what a place listed last, by folder: a page drawn again shows its tree at once and checks it behind
const listed = new Map<string, Map<string, Entry[]>>();

export function explorer(src: Source, hooks: Hooks): Explorer {
  const KEY = `explorer.open.${src.id}`;
  const open = new Set<string>();
  try { for (const d of JSON.parse(sessionStorage.getItem(KEY) ?? '[]')) if (typeof d === 'string') open.add(d); } catch { /* storage may be off */ }
  const keep = () => { try { sessionStorage.setItem(KEY, JSON.stringify([...open])); } catch { /* storage may be off */ } };
  const cache = listed.get(src.id) ?? new Map<string, Entry[]>();
  listed.set(src.id, cache);
  let current = '';
  const tree = h('ul', { class: 'tree explorer' }), finds = h('ul', { class: 'tree explorer' });

  const anchor = (href: string, name: string): HTMLAnchorElement => (src.inApp ? link(href, name) : h('a', { href }, name));

  function mark(): void {
    for (const li of [tree, finds].flatMap(x => [...x.querySelectorAll<HTMLElement>('li.current')])) li.classList.remove('current');
    if (current) for (const li of [rowOf(current), finds.querySelector(`li[data-path="${CSS.escape(current)}"]`)]) li?.classList.add('current');
  }
  function found(es: Entry[], empty: string): HTMLElement {
    long(finds, es, e => { const li = row({ ...e, leaf: true }); li.dataset.explorer = src.id; li.classList.toggle('current', e.path === current); return li; }, { empty: h('li', { class: 'muted small' }, empty) });
    return finds;
  }

  const rowOf = (path: string): HTMLElement | null => tree.querySelector<HTMLElement>(`li[data-path="${CSS.escape(path)}"]`)
    ?? tree.querySelector<HTMLElement>(`details[data-dir="${CSS.escape(path)}"]`)?.parentElement ?? null;

  function row(e: Entry): HTMLElement {
    const more = menuButton(() => menu(e), t('{name} 의 메뉴', { name: e.name }));
    const note = e.note && h('span', { class: 'badge' }, e.note);
    if (e.kind === 'dir' && !e.leaf) {
      const sub = h('ul', { class: 'tree' });
      const href = src.href(e);
      const d = h('details', { 'data-dir': e.path, open: open.has(e.path) },
        drag(onMenu(h('summary', null, fileMark(e), href ? anchor(href, e.label ?? e.name) : (e.label ?? e.name), note), () => menu(e)), e), sub);
      d.addEventListener('toggle', () => {
        if (d.open) open.add(e.path); else open.delete(e.path);
        keep();
        if (d.open && !sub.dataset.filled) void fill(sub, e.path);
      });
      if (d.open) void fill(sub, e.path);  // a closed one when it is opened: a vault's thousands of rows are not drawn to be hidden
      return h('li', { class: 'dir' }, d, more);
    }
    const href = e.kind === 'other' ? null : src.href(e);
    const name = e.label ?? e.name;
    return drag(onMenu(h('li', { class: e.blank || !href ? 'muted' : null, 'data-path': e.path, 'data-dir': e.kind === 'dir' ? e.path : null }, fileMark(e),
      href ? (e.blank ? h('a', { href, target: '_blank', rel: 'noopener' }, name) : anchor(href, name)) : name, note, more), () => menu(e)), e);
  }

  /** Draw a folder's entries into its list: at once where they are at hand or were listed before, then as the place says. */
  function fill(ul: HTMLElement, dir: string): Promise<void> {
    ul.dataset.filled = '1';
    const draw = (all: Entry[]) => {
      const es = all.filter(e => prefs.files?.hidden || !isHidden(e.name));
      replace(ul, order(es).map(row));
      if (!es.length && dir === '') replace(ul, h('li', { class: 'muted small' }, t('비어 있습니다.')));
      mark();
    };
    const got = src.list(dir);
    if (Array.isArray(got)) { draw(got); return Promise.resolve(); }
    const had = cache.get(dir);
    if (had) draw(had);
    return got.then(es => {
      const same = had && JSON.stringify(had) === JSON.stringify(es);
      cache.set(dir, es);
      if (!same) draw(es);
    }, e => {
      cache.delete(dir);
      open.delete(dir); keep();
      delete ul.dataset.filled;
      if (!had) replace(ul, h('li', { class: 'muted small' }, message(e)));
    });
  }

  async function unfold(path: string): Promise<HTMLElement | null> {
    let dir = '';
    for (const part of path.split('/').filter(Boolean)) {
      dir = inside(dir, part);
      const d = tree.querySelector<HTMLDetailsElement>(`details[data-dir="${CSS.escape(dir)}"]`);
      if (!d) break;  // the last part of a file's path: its row
      const sub = d.querySelector<HTMLElement>(':scope > ul.tree')!;
      if (!d.open) { open.add(dir); keep(); d.open = true; }
      if (!sub.dataset.filled) await fill(sub, dir);
    }
    return rowOf(path);
  }

  async function reveal(path: string): Promise<void> {
    current = path;
    await unfold(path);
    mark();
  }

  const refresh = async (): Promise<void> => { cache.clear(); await fill(tree, ''); mark(); };

  /** Run one change: the page's leave first, then the call, then the page follows and the tree is listed again. */
  async function change(run: () => Promise<Change>): Promise<void> {
    if (hooks.before && !await hooks.before()) return;
    let c: Change;
    try { c = await run(); } catch (e) { flash('error', message(e)); return; }
    cache.clear();
    if (c.kind === 'moved') for (const d of [...open]) { open.delete(d); open.add(followed(c.moves, d)); }
    if (c.kind === 'removed') for (const d of [...open]) if (c.paths.some(p => within(p, d))) open.delete(d);
    if (c.kind === 'made') for (let d = c.file ? parentOf(c.path) : c.path; d; d = parentOf(d)) open.add(d);
    if (c.kind === 'added') for (const p of c.paths) for (let d = parentOf(p); d; d = parentOf(d)) open.add(d);
    keep();
    if (!await hooks.changed(c)) await refresh();
  }

  async function ask(heading: string, label: string, value: string, ok: string): Promise<string | null> {
    const input = h('input', { type: 'text', required: true, value, autofocus: true });
    if (!await dialog(heading, h('div', { class: 'fields' }, h('label', null, label, input)), { ok })) return null;
    return trimmed(input.value) || null;
  }

  async function makeFolder(dir: string): Promise<void> {
    const make = src.mkdir;
    if (!make) return;
    const q = await ask(t('새 폴더'), t('이름 (폴더/이름)'), dir ? `${dir}/` : '', t('만들기'));
    if (!q || q === dir) return;
    await change(async () => { await make(q); return { kind: 'made', path: q, file: false }; });
  }

  async function newFile(dir: string): Promise<void> {
    const make = src.newFile;
    if (!make) return;
    const q = await ask(make.label, t('이름 (폴더/이름)'), dir ? `${dir}/` : '', t('만들기'));
    if (!q || q === dir) return;
    await change(async () => ({ kind: 'made', path: await make.make(q), file: true }));
  }

  async function move(e: Entry): Promise<void> {
    let q = await ask(t('이름 바꾸기·옮기기'), t('새 경로 (폴더/이름)'), e.path, t('옮기기'));
    if (!q) return;
    if (src.typed) q = src.typed(e.path, q);
    if (src.fit) q = src.fit(e.path, q);
    if (q === e.path) return;
    const to = q;
    await change(async () => ({ kind: 'moved', moves: [{ from: e.path, path: await src.move(e.path, to) }] }));
  }

  /** Not a folder to move these to: where all of them are, or (one of them a folder) itself and what is under it, or one that takes nothing. */
  const barred = (es: Entry[], dir: string): boolean =>
    es.every(e => dir === parentOf(e.path)) || es.some(e => e.kind === 'dir' && within(e.path, dir)) || !!src.sealed?.(dir);

  /** Move entries into a folder, those already in it left where they are: one call where the place takes several. */
  const moveInto = (es: Entry[], dir: string): Promise<void> => change(async () => {
    const going = es.filter(e => parentOf(e.path) !== dir);
    const to = (e: Entry) => { const q = inside(dir, e.name); return src.fit ? src.fit(e.path, q) : q; };
    if (going.length > 1 && src.moveAll) return { kind: 'moved', moves: await src.moveAll(going.map(e => e.path), dir) };
    const moves: Move[] = [];
    for (const e of going) moves.push({ from: e.path, path: await src.move(e.path, to(e)) });
    return { kind: 'moved', moves };
  });

  /** What a dialog or a ghost calls these: the one's name, or how many. */
  const nameOf = (es: Entry[]): string => (es.length === 1 ? es[0].label ?? es[0].name : t('{n}개', { n: es.length }));

  /** The place's folders to pick from (into.ts), open down to where these are; the one above is picked first. Where the place makes folders, one that is not there is made. */
  async function picked(es: Entry[]): Promise<string | null> {
    const at = parentOf(es[0].path), near = (p: string): boolean => p === at || at.startsWith(`${p}/`);
    const shown = (x: Entry): boolean => x.kind === 'dir' && (prefs.files?.hidden || near(x.path) || !isHidden(x.name)) && !es.some(e => e.kind === 'dir' && within(e.path, x.path));
    const one = (x: Entry) => ({ path: x.path, name: x.label ?? x.name, leaf: x.leaf, note: x.note, not: barred(es, x.path) }), dirs = (all: Entry[]) => order(all.filter(shown)).map(one);
    const to = await pickInto(t('옮기기'), { near: at, now: !src.offers && at && !barred(es, parentOf(at)) ? parentOf(at) : null, make: !!src.mkdir || src.grows,
      top: { name: t('맨 위'), not: barred(es, '') }, list: dir => { const got = src.list(dir); return Array.isArray(got) ? dirs(got) : got.then(dirs); }, all: src.folders?.().filter(shown).map(one),
      offers: src.offers?.(es).then(all => all.map(s => ({ ...s, of: s.of.map(x => ({ ...x, not: x.not || barred(es, x.path) })) }))),
      say: [h('p', { class: 'muted small' }, t('{name} 을(를) 옮길 폴더', { name: nameOf(es) })), es.length > 1 && naming(es)] }, t('옮기기'));
    if (to?.new && src.mkdir) try { await src.mkdir(to.path); } catch (e) { flash('error', message(e)); return null; }
    return to && to.path;
  }

  async function moveTo(es: Entry[], dir?: string): Promise<void> {
    let to = dir;
    if (to === undefined) {
      const p = await picked(es);
      if (p === null) return;
      to = p;
    }
    if (!barred(es, to)) await moveInto(es, to);
  }

  /** What a dialog names of several: a few of them, and how many more. */
  const naming = (es: Entry[]) => h('ul', { class: 'plain small' }, es.slice(0, 8).map(e => h('li', null, h('code', null, e.path))),
    es.length > 8 && h('li', { class: 'muted' }, t('외 {n}개', { n: es.length - 8 })));

  async function remove(es: Entry[]): Promise<void> {
    const body = es.length === 1 ? h('p', null, src.removal(es)) : h('div', null, h('p', null, src.removal(es)), naming(es));
    if (!await dialog(es.length === 1 ? t('지우기') : t('{n}개 지우기', { n: es.length }), body, { ok: t('지우기'), danger: true })) return;
    const paths = es.map(e => e.path);
    await change(async () => { await src.remove(paths); return { kind: 'removed', paths }; });
  }

  function menu(e: Entry, here = false): MenuSection[] {
    const href = src.href(e), sealed = src.sealed?.(e.path) ?? '', whole = e.kind !== 'other', fixed = src.ro || sealed === 'all' || !e.path;  // nothing becomes of it: what is in a zip, or the place itself
    const opens: MenuItem[] = [], holds: MenuItem[] = [], goes: MenuItem[] = [];
    if (!here && whole && href) opens.push({ label: t('열기'), run: () => { if (e.blank) window.open(href, '_blank', 'noopener'); else go(href); } });
    if (e.kind === 'dir' && !src.ro && !sealed) {
      if (src.newFile) holds.push({ label: src.newFile.here, run: () => newFile(e.path) });
      if (src.mkdir) holds.push({ label: t('여기에 새 폴더…'), run: () => makeFolder(e.path) });
      if (src.upload) holds.push({ label: t('여기에 올리기…'), run: () => send(e.path) },
                                 { label: t('여기에 폴더 올리기…'), run: () => send(e.path, true) });
    }
    if (src.download && whole && sealed !== 'all') goes.push({ label: t('내려받기'), detail: e.kind === 'dir' && !sealed ? 'zip' : '', run: () => location.assign(src.download!(e.path)) });
    const at = parentOf(e.path);
    if (!fixed) {
      goes.push({ label: t('옮기기…'), run: () => moveTo([e]) });
      if (at) goes.push({ label: t('한 단계 위로'), detail: parentOf(at) || t('맨 위'), run: () => moveTo([e], parentOf(at)) });
      goes.push({ label: t('이름 바꾸기·옮기기…'), run: () => move(e) });
    }
    return [{ title: e.path || e.label || e.name, items: opens }, { items: holds }, { items: goes }, { items: src.extra?.(e) ?? [] },
      { items: fixed ? [] : [{ label: t('지우기…'), danger: true, detail: src.trash ?? '', run: () => remove([e]) }] }].filter((x, i) => i === 0 || x.items.length);
  }
  const fixedOf = (es: Entry[]): boolean => !!src.ro || es.some(e => src.sealed?.(e.path) === 'all');
  const menuOf = (es: Entry[], { title, take, own = [] }: { title: string; take(): unknown; own?: MenuItem[] }): MenuSection[] => [
    { title, items: [{ label: t('내려받기'), detail: 'zip', run: async () => take() }, ...(fixedOf(es) ? [] : [{ label: t('옮기기…'), run: () => moveTo(es) }])] }, { items: own },
    { items: fixedOf(es) ? [] : [{ label: t('지우기…'), danger: true, detail: src.trash ?? '', run: () => remove(es) }] }];
  const bar = (es: Entry[], { title, take, none, own }: { title: string; take(): unknown; none(): void; own?: Child }): Child[] => [h('strong', { class: 'picked' }, title),
    button(t('내려받기'), async () => take(), 'secondary'), !fixedOf(es) && button(t('옮기기…'), () => moveTo(es)), !fixedOf(es) && button(t('지우기…'), () => remove(es), 'secondary danger-text'), own, button(t('고르기 해제'), none, 'link')];

  // dragging: the folder under the pointer is lit, and letting go there moves what is dragged into it — on the tree
  // outside every folder, to the top. Where it already is, and a folder into itself, are not places to drop. A folder
  // held over opens: in the tree where it stands, on a page by the page (hooks.open), the drag going on
  let lit: Element | null = null;
  const light = (el: Element | null): void => { if (lit === el) return; lit?.classList.remove('drop'); lit = el; el?.classList.add('drop'); };
  function under(x: number, y: number): { dir: string; hit: HTMLElement | null } | null {
    const at = document.elementFromPoint(x, y);
    const hit = at?.closest<HTMLElement>('[data-dir]') ?? null;
    if (hit && (tree.contains(hit) || hit.dataset.explorer === src.id)) return { dir: hit.dataset.dir ?? '', hit };
    return at && tree.contains(at) ? { dir: '', hit: null } : null;
  }
  function dropAt(es: Entry[], x: number, y: number): { dir: string; el: Element } | null {
    const to = under(x, y);
    if (!to || barred(es, to.dir)) return null;
    return { dir: to.dir, el: to.hit ? (to.hit.matches('details') ? to.hit.querySelector(':scope > summary') ?? to.hit : to.hit) : tree };
  }
  /** Open the folder a drag has been held over: true when there was one to open. */
  function openAt(es: Entry[], x: number, y: number): void {
    const to = under(x, y);
    if (!to?.hit || es.some(e => e.kind === 'dir' && within(e.path, to.dir))) return;
    if (to.hit instanceof HTMLDetailsElement) to.hit.open = true;
    else if (!to.hit.contains(document.querySelector('table.files'))) hooks.open?.(to.dir);  // a row or a crumb, not the open folder's own page
  }

  function drag<T extends HTMLElement>(el: T, e: Entry, grip: Grip = {}): T {
    if (src.ro || src.sealed?.(e.path) === 'all') return el;
    el.addEventListener('dragstart', ev => ev.preventDefault());  // the browser's own drag of a link is not this one
    el.addEventListener('pointerdown', down => {
      const on = down.target instanceof Element ? down.target : null;
      const held = grip.handle && on?.closest(grip.handle);
      if (down.button !== 0 || (!held && on?.closest('button, input, td.pick'))) return;
      const touch = down.pointerType !== 'mouse';
      const loose = !el.classList.contains('picked') && (grip.loose === 'none' || (touch && grip.loose === 'mouse'));  // drawn over, it is picked (picks.ts)
      if (loose && grip.loose === 'mouse') return;
      let es = grip.along?.(e) ?? [e];
      // a mouse takes a row by its handle, or anywhere once it is picked
      if (!touch && grip.handle && !held && !el.classList.contains('picked')) return;
      let ghost: HTMLElement | null = null, moved = false, over: Element | null = null, hold = 0, aim: Element | null = null, turn = 0;
      const place = (x: number, y: number): void => {
        if (!ghost) return;
        ghost.style.transform = `translate(${x + 12}px, ${y + 12}px)`;
        light(dropAt(es, x, y)?.el ?? null);
        const hit = under(x, y)?.hit ?? null;
        if (hit !== over) {  // another folder: its own moment begins
          over = hit;
          window.clearTimeout(hold);
          if (hit) hold = window.setTimeout(() => { openAt(es, x, y); over = null; }, HOLD);
        }
        if (y < EDGE) window.scrollBy(0, -EDGE / 3); else if (y > innerHeight - EDGE) window.scrollBy(0, EDGE / 3);
      };
      const begin = (x: number, y: number): void => {
        ghost = h('div', { class: 'drag-ghost', role: 'status' }, fileMark(es.length === 1 ? e : { name: '', kind: 'dir' }), nameOf(es));
        document.body.append(ghost);
        document.body.classList.add('dragging');
        place(x, y);
      };
      const timer = touch && !loose ? window.setTimeout(() => begin(down.clientX, down.clientY), 450) : 0;  // a finger: the long press
      const move = (ev: PointerEvent): void => {
        if (ev.pointerId !== down.pointerId) return;
        const far = Math.hypot(ev.clientX - down.clientX, ev.clientY - down.clientY);
        if (!ghost && loose) {
          let hit = document.body.classList.contains('drawing') ? under(ev.clientX, ev.clientY)?.hit ?? null : null;
          if (hit?.parentElement === el.parentElement) hit = null;  // one of its own row, which is being drawn over: what is to go into that is picked first
          if (hit === aim) return;
          aim = hit;
          window.clearTimeout(turn);
          if (hit) turn = window.setTimeout(() => { moved = true; el.dispatchEvent(new CustomEvent('carried', { bubbles: true })); es = grip.along?.(e) ?? [e]; begin(ev.clientX, ev.clientY); }, STAY);
          return;
        }
        if (!ghost) {
          if (touch) { if (far > 10) stop(); return; }  // it moved before the press was long: a scroll, not a drag
          if (far < 6) return;
          begin(ev.clientX, ev.clientY);
        }
        if (far > 6) moved = true;
        ev.preventDefault();
        place(ev.clientX, ev.clientY);
      };
      const still = (ev: TouchEvent): void => { if (ghost) ev.preventDefault(); };  // the page does not scroll under a ghost
      const ours = (ev: Event): void => { ev.preventDefault(); ev.stopImmediatePropagation(); };  // the long press is the drag's while it lasts
      const esc = (ev: KeyboardEvent): void => { if (ghost && ev.key === 'Escape') { ours(ev); stop(); } };  // let go of nowhere
      function stop(): void {
        window.clearTimeout(timer);
        window.clearTimeout(hold);
        window.clearTimeout(turn);
        document.removeEventListener('pointermove', move);
        document.removeEventListener('pointerup', up);
        document.removeEventListener('pointercancel', stop);
        document.removeEventListener('keydown', esc, true);
        for (const at of [document, on]) at?.removeEventListener('touchmove', still as EventListener);
        el.removeEventListener('contextmenu', ours, true);
        ghost?.remove();
        ghost = null;
        document.body.classList.remove('dragging');
        light(null);
      }
      function up(ev: PointerEvent): void {
        if (ev.pointerId !== down.pointerId) return;
        const dragged = ghost !== null;
        const to = dragged && moved ? dropAt(es, ev.clientX, ev.clientY) : null;
        stop();
        if (!dragged) return;
        quietClick();
        if (to) void moveInto(es, to.dir);
        else if (touch && !moved) menuAt({ x: ev.clientX, y: ev.clientY }, grip.menu?.() ?? menu(e));  // pressed long and let go where it was: its menu
      }
      document.addEventListener('pointermove', move);
      document.addEventListener('pointerup', up);
      document.addEventListener('pointercancel', stop);
      document.addEventListener('keydown', esc, true);
      // the finger's own target too: when the page opens another folder under the drag, the row it began on is gone from
      // the document, and its touches no longer reach it
      for (const at of [document, on]) at?.addEventListener('touchmove', still as EventListener, { passive: false });
      if (touch) el.addEventListener('contextmenu', ours, true);
    });
    return el;
  }

  // files from the person's computer: sent into a folder, and what was sent is listed where it stands
  async function send(dir: string, folder = false, given?: Item[]): Promise<void> {
    const base = src.upload;
    if (!base) return;
    const items = given ?? await pick(folder);
    if (!items.length) return;
    const into = src.sentTo?.(dir) ?? dir;
    await change(async () => ({ kind: 'added', paths: (await upload(base, into, items)).map(s => inside(dir, s.path.slice(into.length).replace(/^\//, ''))) }));
  }

  const carries = (ev: DragEvent): boolean => !!ev.dataTransfer?.types.includes('Files');
  /** The folder a drop onto `target` goes into, under `root`: the nearest data-dir, else the top of the tree. */
  function dropInto(target: EventTarget | null, root: HTMLElement): { dir: string; el: Element } | null {
    const at = target instanceof Element ? target.closest<HTMLElement>('[data-dir]') : null;
    if (at && src.sealed?.(at.dataset.dir ?? '')) return null;
    if (at && root.contains(at)) return { dir: at.dataset.dir ?? '', el: at.matches('details') ? at.querySelector(':scope > summary') ?? at : at };
    return root === tree ? { dir: '', el: tree } : null;
  }

  function takeDrops<T extends HTMLElement>(root: T): T {
    if (!src.upload) return root;
    root.addEventListener('dragover', ev => {
      if (!carries(ev)) return;
      const to = dropInto(ev.target, root);
      if (!to) return;
      ev.preventDefault();
      ev.dataTransfer!.dropEffect = 'copy';
      light(to.el);
    });
    root.addEventListener('dragleave', ev => { if (!(ev.relatedTarget instanceof Node && root.contains(ev.relatedTarget))) light(null); });
    root.addEventListener('drop', ev => {
      if (!carries(ev)) return;
      const to = dropInto(ev.target, root);
      light(null);
      if (!to) return;
      ev.preventDefault();
      ev.stopPropagation();
      void dropped(ev.dataTransfer!).then(items => send(to.dir, false, items));
    });
    return root;
  }

  const head = (dir: () => string): HTMLElement => h('p', { class: 'tree-head' },
    src.newFile && button(src.newFile.label, () => newFile(dir()), 'secondary'),
    src.mkdir && button(t('새 폴더…'), () => makeFolder(dir()), 'secondary'),
    src.upload && button(t('올리기…'), () => send(dir()), 'secondary'));

  takeDrops(tree); takeDrops(finds);
  void fill(tree, '');
  return { tree, head, reveal, unfold, refresh, menu, menuOf, bar, found, makeFolder, newFile, move, moveTo, remove, drag, send, takeDrops };
}
