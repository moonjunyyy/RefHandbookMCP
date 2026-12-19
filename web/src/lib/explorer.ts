// One file view for every place the site shows files: the tree of a place's folders and files, and what a person
// does with them there — open, a new file, a new folder, rename or move, download, delete. A page gives a Source
// (how a folder is listed and how each thing is done in that place: a vault, the sandbox's /work, a storage root);
// the tree, the menus and the dialogs are this one part, so a place never lacks what another has. The notes' side
// and the agents' Files page both draw it. A row's actions are under its ⋯ and its right-click (R10); a folder
// opens where it stands, and which folders are open is kept for the tab. A row is moved by dragging it onto a folder:
// its name follows the pointer as a ghost — a mouse's once it has moved a little, a finger's after a long press. Its
// menu moves it too, without a drag (2026-12-20: a folder above, off the screen or not in the list, was hard to reach):
// one folder up at once, or into any folder picked from the place's folders.
// Files come in from the person's computer where the place takes them (lib/upload.ts): picked from the head or a
// folder's menu, or dropped from the desktop onto a folder of the tree (or onto a page's folder that takes drops).

import { button, dialog, flash, go, h, link, menu as menuAt, menuButton, message, onMenu, replace } from '/auth/static/site.js';
import type { Child, MenuItem, MenuSection } from '/auth/static/site.js';
import { t } from './i18n';
import { dropped, pick, upload } from './upload';
import type { Item } from './upload';

export type Kind = 'dir' | 'file' | 'other';  // other: a link or a special file — moved or deleted, never followed

export interface Entry {
  name: string;
  path: string;     // from the top of the place, no leading slash
  kind: Kind;
  size?: number;
  label?: string;   // the name as the tree shows it (a note without its .md)
  blank?: boolean;  // opens outside the page (a raw file, in a new tab)
}

/** What happened, for the page to follow (the open thing moved, went, or a new one is to be opened). */
export type Change =
  | { kind: 'made'; path: string; file: boolean }
  | { kind: 'moved'; from: string; path: string }
  | { kind: 'removed'; paths: string[] }
  | { kind: 'added'; paths: string[] };  // files sent from the person's computer

export interface Source {
  id: string;                                       // names the place: its open folders are kept under it
  list(dir: string): Entry[] | Promise<Entry[]>;    // a folder's entries; at once (an array) where the whole tree is at hand
  href(e: Entry): string | null;                    // the page an entry opens on, or null
  inApp?: boolean;                                  // its links go through the pages app (go); else the page handles them itself
  mkdir(path: string): Promise<unknown>;
  move(from: string, to: string): Promise<string>;  // the path it has now
  remove(paths: string[]): Promise<unknown>;
  removal(e: Entry): Child;                         // what deleting it does, as the dialog says it
  trash?: string;                                   // where deleted things go ('.trash'), shown beside "delete"
  newFile?: { label: string; here: string; make(path: string): Promise<string> };  // the place's own new file (a note)
  fit?(from: string, to: string): string;           // the place's rule for a new name (a note keeps its .md)
  download?(path: string): string;                  // the address a file, or a folder as a zip, is downloaded from
  extra?(e: Entry): MenuItem[];                     // the place's own items for an entry
  upload?: string;                                  // where the place takes files sent in pieces (lib/upload.ts), if it does
}

export interface Hooks {
  /** Before a change is made (after its dialog): false stops it — a draft the person would lose. */
  before?(): Promise<boolean>;
  /** After a change: the page follows it. True when the page drew itself anew (the tree need not). */
  changed(c: Change): boolean | void | Promise<boolean | void>;
}

export interface Explorer {
  tree: HTMLElement;
  /** The head of the tree: the place's new file, and a new folder, made in `dir()`. */
  head(dir: () => string): HTMLElement;
  /** Open the folders above `path` (and it, when it is a folder) and mark it. */
  reveal(path: string): Promise<void>;
  /** List the tree again as it stands (the open folders stay open). */
  refresh(): Promise<void>;
  /** An entry's actions: at its row, and at the head of the page that shows it (`here`: no "open"). */
  menu(e: Entry, here?: boolean): MenuSection[];
  makeFolder(dir: string): Promise<void>;
  newFile(dir: string): Promise<void>;
  move(e: Entry): Promise<void>;
  /** Move an entry into `dir` (the top: ''), or into a folder picked from the place's folders when `dir` is not given. */
  moveTo(e: Entry, dir?: string): Promise<void>;
  remove(e: Entry): Promise<void>;
  /** Make an element a thing that is dragged onto the folders (a row of the tree is one; a row of the page's own list may be).
   * A folder outside the tree takes drops when it carries data-dir (its path) and data-explorer (the source's id). */
  drag<T extends HTMLElement>(el: T, e: Entry): T;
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
  const tree = h('ul', { class: 'tree explorer' });

  const anchor = (href: string, name: string): HTMLAnchorElement => (src.inApp ? link(href, name) : h('a', { href }, name));

  function mark(): void {
    for (const li of tree.querySelectorAll<HTMLElement>('li.current')) li.classList.remove('current');
    if (!current) return;
    const at = tree.querySelector<HTMLElement>(`li[data-path="${CSS.escape(current)}"]`)
      ?? tree.querySelector<HTMLElement>(`details[data-dir="${CSS.escape(current)}"]`)?.parentElement;
    at?.classList.add('current');
  }

  function row(e: Entry, eager: boolean): HTMLElement {
    const more = menuButton(() => menu(e), t('{name} 의 메뉴', { name: e.name }));
    if (e.kind === 'dir') {
      const sub = h('ul', { class: 'tree' });
      const href = src.href(e);
      const d = h('details', { 'data-dir': e.path, open: open.has(e.path) },
        drag(onMenu(h('summary', null, href ? anchor(href, e.label ?? e.name) : (e.label ?? e.name)), () => menu(e)), e), sub);
      d.addEventListener('toggle', () => {
        if (d.open) open.add(e.path); else open.delete(e.path);
        keep();
        if (d.open && !sub.dataset.filled) void fill(sub, e.path);
      });
      if (eager || d.open) void fill(sub, e.path);
      return h('li', { class: 'dir' }, d, more);
    }
    const href = e.kind === 'file' ? src.href(e) : null;
    const name = e.label ?? e.name;
    return drag(onMenu(h('li', { class: e.blank || !href ? 'muted' : null, 'data-path': e.path },
      href ? (e.blank ? h('a', { href, target: '_blank', rel: 'noopener' }, name) : anchor(href, name)) : name, more), () => menu(e)), e);
  }

  /** Draw a folder's entries into its list: at once where they are at hand or were listed before, then as the place says. */
  function fill(ul: HTMLElement, dir: string): Promise<void> {
    ul.dataset.filled = '1';
    const draw = (es: Entry[], eager: boolean) => {
      replace(ul, order(es).map(e => row(e, eager)));
      if (!es.length && dir === '') replace(ul, h('li', { class: 'muted small' }, t('비어 있습니다.')));
      mark();
    };
    const got = src.list(dir);
    if (Array.isArray(got)) { draw(got, true); return Promise.resolve(); }
    const had = cache.get(dir);
    if (had) draw(had, false);
    return got.then(es => {
      const same = had && JSON.stringify(had) === JSON.stringify(es);
      cache.set(dir, es);
      if (!same) draw(es, false);
    }, e => {
      cache.delete(dir);
      open.delete(dir); keep();
      delete ul.dataset.filled;
      if (!had) replace(ul, h('li', { class: 'muted small' }, message(e)));
    });
  }

  async function reveal(path: string): Promise<void> {
    current = path;
    let dir = '';
    for (const part of path.split('/').filter(Boolean)) {
      dir = inside(dir, part);
      const d = tree.querySelector<HTMLDetailsElement>(`details[data-dir="${CSS.escape(dir)}"]`);
      if (!d) break;  // the last part of a file's path: its row
      const sub = d.querySelector<HTMLElement>(':scope > ul.tree')!;
      if (!d.open) { open.add(dir); keep(); d.open = true; }
      if (!sub.dataset.filled) await fill(sub, dir);
    }
    mark();
  }

  const refresh = async (): Promise<void> => { cache.clear(); await fill(tree, ''); mark(); };

  /** Run one change: the page's leave first, then the call, then the page follows and the tree is listed again. */
  async function change(run: () => Promise<Change>): Promise<void> {
    if (hooks.before && !await hooks.before()) return;
    let c: Change;
    try { c = await run(); } catch (e) { flash('error', message(e)); return; }
    cache.clear();
    if (c.kind === 'moved') for (const d of [...open]) if (within(c.from, d)) { open.delete(d); open.add(c.path + d.slice(c.from.length)); }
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
    const q = await ask(t('새 폴더'), t('이름 (폴더/이름)'), dir ? `${dir}/` : '', t('만들기'));
    if (!q || q === dir) return;
    await change(async () => { await src.mkdir(q); return { kind: 'made', path: q, file: false }; });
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
    if (src.fit) q = src.fit(e.path, q);
    if (q === e.path) return;
    const to = q;
    await change(async () => ({ kind: 'moved', from: e.path, path: await src.move(e.path, to) }));
  }

  /** Not a place to move `e` to: where it is, or (a folder) itself and what is under it. */
  const barred = (e: Entry, dir: string): boolean => dir === parentOf(e.path) || (e.kind === 'dir' && within(e.path, dir));

  /** The place's folders to pick from, one choice each, opened down to where `e` is; one folder up is picked first. */
  function folders(e: Entry): { body: HTMLElement; picked: () => string | null } {
    const at = parentOf(e.path);
    const near = new Set<string>();
    for (let d = at; d; d = parentOf(d)) near.add(d);
    const first = at ? parentOf(at) : null;
    const choice = (dir: string, name: string): HTMLElement => h('label', { class: barred(e, dir) ? 'muted' : null },
      h('input', { type: 'radio', name: 'to', value: dir, disabled: barred(e, dir), checked: dir === first }), ' ', name);
    async function fill(ul: HTMLElement, dir: string): Promise<void> {
      ul.dataset.filled = '1';
      let es: Entry[];
      try { es = await src.list(dir); } catch (err) { replace(ul, h('li', { class: 'muted small' }, message(err))); return; }
      replace(ul, order(es).filter(x => x.kind === 'dir' && !(e.kind === 'dir' && within(e.path, x.path))).map(x => {
        const sub = h('ul', { class: 'tree' });
        const d = h('details', { open: near.has(x.path) }, h('summary', null, choice(x.path, x.label ?? x.name)), sub);
        d.addEventListener('toggle', () => { if (d.open && !sub.dataset.filled) void fill(sub, x.path); });
        if (near.has(x.path)) void fill(sub, x.path);
        return h('li', { class: 'dir' }, d);
      }));
    }
    const top = h('ul', { class: 'tree' });
    void fill(top, '');
    const body = h('div', { class: 'fields' },
      h('p', { class: 'muted small' }, t('{name} 을(를) 옮길 폴더', { name: e.label ?? e.name })),
      h('ul', { class: 'tree explorer' }, h('li', { class: 'dir' }, choice('', t('맨 위')), top)));
    const picked = (): string | null => body.querySelector<HTMLInputElement>('input[name="to"]:checked')?.value ?? null;
    return { body, picked };
  }

  async function moveTo(e: Entry, dir?: string): Promise<void> {
    let to = dir;
    if (to === undefined) {
      const f = folders(e);
      if (!await dialog(t('옮기기'), f.body, { ok: t('옮기기') })) return;
      const p = f.picked();
      if (p === null) return;
      to = p;
    }
    if (barred(e, to)) return;
    let q = inside(to, e.name);
    if (src.fit) q = src.fit(e.path, q);
    const path = q;
    await change(async () => ({ kind: 'moved', from: e.path, path: await src.move(e.path, path) }));
  }

  async function remove(e: Entry): Promise<void> {
    if (!await dialog(t('지우기'), h('p', null, src.removal(e)), { ok: t('지우기'), danger: true })) return;
    await change(async () => { await src.remove([e.path]); return { kind: 'removed', paths: [e.path] }; });
  }

  function menu(e: Entry, here = false): MenuSection[] {
    const href = src.href(e);
    const whole = e.kind !== 'other';
    const items: MenuItem[] = [];
    if (!here && whole && href) items.push({ label: t('열기'), run: () => { if (e.blank) window.open(href, '_blank', 'noopener'); else go(href); } });
    if (e.kind === 'dir') {
      if (src.newFile) items.push({ label: src.newFile.here, run: () => newFile(e.path) });
      items.push({ label: t('여기에 새 폴더…'), run: () => makeFolder(e.path) });
      if (src.upload) items.push({ label: t('여기에 올리기…'), run: () => send(e.path) },
                                 { label: t('여기에 폴더 올리기…'), run: () => send(e.path, true) });
    }
    if (src.download && whole) items.push({ label: t('내려받기'), detail: e.kind === 'dir' ? 'zip' : '', run: () => location.assign(src.download!(e.path)) });
    const at = parentOf(e.path);
    items.push({ label: t('옮기기…'), run: () => moveTo(e) });
    if (at) items.push({ label: t('한 단계 위로'), detail: parentOf(at) || t('맨 위'), run: () => moveTo(e, parentOf(at)) });
    items.push({ label: t('이름 바꾸기·옮기기…'), run: () => move(e) });
    if (e.kind === 'file') items.push(...(src.extra?.(e) ?? []));
    items.push({ label: t('지우기'), danger: true, detail: src.trash ?? '', run: () => remove(e) });
    return [{ title: e.path, items }];
  }

  // dragging: the folder under the pointer is lit, and letting go there moves the row into it — on the tree outside every
  // folder, to the top. Where the row already is, and a folder into itself, are not places to drop
  let lit: Element | null = null;
  const light = (el: Element | null): void => { if (lit === el) return; lit?.classList.remove('drop'); lit = el; el?.classList.add('drop'); };
  function dropAt(e: Entry, x: number, y: number): { dir: string; el: Element } | null {
    const under = document.elementFromPoint(x, y);
    const hit = under?.closest<HTMLElement>('[data-dir]') ?? null;
    const mine = hit !== null && (tree.contains(hit) || hit.dataset.explorer === src.id);
    if (!mine && !(under && tree.contains(under))) return null;
    const dir = mine ? hit!.dataset.dir ?? '' : '';
    if (dir === parentOf(e.path) || (e.kind === 'dir' && within(e.path, dir))) return null;
    return { dir, el: mine ? (hit!.matches('details') ? hit!.querySelector(':scope > summary') ?? hit! : hit!) : tree };
  }

  function drag<T extends HTMLElement>(el: T, e: Entry): T {
    el.addEventListener('dragstart', ev => ev.preventDefault());  // the browser's own drag of a link is not this one
    el.addEventListener('pointerdown', down => {
      if (down.button !== 0 || (down.target instanceof Element && down.target.closest('button, input'))) return;
      const touch = down.pointerType !== 'mouse';
      let ghost: HTMLElement | null = null, moved = false;
      const place = (x: number, y: number): void => {
        if (!ghost) return;
        ghost.style.transform = `translate(${x + 12}px, ${y + 12}px)`;
        light(dropAt(e, x, y)?.el ?? null);
      };
      const begin = (x: number, y: number): void => {
        ghost = h('div', { class: 'drag-ghost', role: 'status' }, e.label ?? e.name);
        document.body.append(ghost);
        document.body.classList.add('dragging');
        place(x, y);
      };
      const timer = touch ? window.setTimeout(() => begin(down.clientX, down.clientY), 450) : 0;  // a finger: the long press
      const move = (ev: PointerEvent): void => {
        if (ev.pointerId !== down.pointerId) return;
        const far = Math.hypot(ev.clientX - down.clientX, ev.clientY - down.clientY);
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
      function stop(): void {
        window.clearTimeout(timer);
        document.removeEventListener('pointermove', move);
        document.removeEventListener('pointerup', up);
        document.removeEventListener('pointercancel', stop);
        document.removeEventListener('touchmove', still);
        el.removeEventListener('contextmenu', ours, true);
        ghost?.remove();
        ghost = null;
        document.body.classList.remove('dragging');
        light(null);
      }
      function up(ev: PointerEvent): void {
        if (ev.pointerId !== down.pointerId) return;
        const dragged = ghost !== null;
        const to = dragged && moved ? dropAt(e, ev.clientX, ev.clientY) : null;
        stop();
        if (!dragged) return;
        const quiet = (c: Event): void => { c.preventDefault(); c.stopPropagation(); };  // the click that ends a drag opens nothing
        document.addEventListener('click', quiet, { capture: true, once: true });
        window.setTimeout(() => document.removeEventListener('click', quiet, true), 0);
        if (to) void change(async () => ({ kind: 'moved', from: e.path, path: await src.move(e.path, inside(to.dir, e.name)) }));
        else if (touch && !moved) menuAt({ x: ev.clientX, y: ev.clientY }, menu(e));  // pressed long and let go where it was: its menu
      }
      document.addEventListener('pointermove', move);
      document.addEventListener('pointerup', up);
      document.addEventListener('pointercancel', stop);
      document.addEventListener('touchmove', still, { passive: false });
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
    await change(async () => ({ kind: 'added', paths: (await upload(base, dir, items)).map(s => s.path) }));
  }

  const carries = (ev: DragEvent): boolean => !!ev.dataTransfer?.types.includes('Files');
  /** The folder a drop onto `target` goes into, under `root`: the nearest data-dir, else the top of the tree. */
  function dropInto(target: EventTarget | null, root: HTMLElement): { dir: string; el: Element } | null {
    const at = target instanceof Element ? target.closest<HTMLElement>('[data-dir]') : null;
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
    button(t('새 폴더'), () => makeFolder(dir()), 'secondary'),
    src.upload && button(t('올리기'), () => send(dir()), 'secondary'));

  takeDrops(tree);
  void fill(tree, '');
  return { tree, head, reveal, refresh, menu, makeFolder, newFile, move, moveTo, remove, drag, send, takeDrops };
}
