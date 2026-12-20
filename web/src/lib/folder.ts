// One folder page for every place whose files the site shows as a page of their own: the sandbox's /work (the MCP app's
// Files) and a person's or a project's storage (the files app, /files). A place gives where its files API is and how its
// pages are addressed; the page is this one part: the tree beside the open folder (lib/explorer.ts), the folder's entries
// with their menus and a pick, or a file's text — so a place never lacks what another has (docs/files.md).
// Several entries are picked by their boxes (Shift-click picks a run of them, the head's box all) and handled together
// from the bar that picking brings up (download as one zip, move into a folder, delete). Esc lets the pick go; Delete deletes it.

import { api, button, dialog, empty, go, h, keys as pageKeys, link, menuButton, meta, num, onMenu, replace, section, tag } from '/auth/static/site.js';
import type { Child, Json, MenuItem, MenuSection } from '/auth/static/site.js';
import { t } from './i18n';
import { explorer, inside, parentOf, within as under } from './explorer';
import type { Entry } from './explorer';

export interface Place {
  id: string;                     // names the place for the file view (its open folders are kept under it)
  name: string;                   // the place's top as the path line shows it ('/work', '내 저장소')
  files: string;                  // the files API: GET ?path= · /download · /mkdir · /move · DELETE ?path= · /upload
  href(path: string): string;     // the page of a path in the place
  removal(e: Entry): Child;       // what deleting it does, as the dialog says it
  removalOfMany: string;          // the same for several picked
  trash?: string;                 // where deleted things go, shown beside "delete"
  raw?(path: string): string;     // where a file opens in the browser, when the place serves that
}

const trimmed = (p: string) => p.trim().replace(/^\/+|\/+$/g, '');

/** The page of `path` in a place: its folder's entries, or the file's text. Returns the element the page shows. */
export async function folderPage(place: Place, path: string): Promise<HTMLElement> {
  const files = api(place.files);
  const qs = (ps: string[]) => ps.map(p => `path=${encodeURIComponent(p)}`).join('&');
  const downloadHref = (p: string) => `${place.files}/download?path=${encodeURIComponent(p)}`;
  const d = await files.get(`?path=${encodeURIComponent(path)}`);
  const ro = d.ro === true;
  const parts = path.split('/').filter(Boolean);
  const crumbs = [link(place.href(''), place.name), ...parts.map((p, i) =>
    [' / ', link(place.href(parts.slice(0, i + 1).join('/')), p)])];
  const redraw = (p: string) => go(place.href(p));  // the page again, at p (the same page: drawn anew)

  const entryOf = (p: string, kind: string, size?: number): Entry =>
    ({ name: p.split('/').pop() ?? '', path: p, kind: kind === 'dir' ? 'dir' : kind === 'file' ? 'file' : 'other', size });

  // the tree beside the folder, and what is done to an entry: the site's one file view (lib/explorer.ts)
  const fileTree = explorer({
    id: place.id,
    inApp: true,
    list: async dir => ((await files.get(`?path=${encodeURIComponent(dir)}`)).entries ?? []).map((e: Json) => entryOf(inside(dir, e.name), e.kind, e.size)),
    href: e => (e.kind === 'other' ? null : place.href(e.path)),
    mkdir: p => files.post('/mkdir', { path: p }),
    move: async (from, to) => (await files.post('/move', { from, to })).path,
    remove: ps => files.del(`?${qs(ps)}`),
    removal: place.removal,
    trash: place.trash,
    download: downloadHref,
    extra: e => (place.raw ? [{ label: t('브라우저에서 열기'), detail: t('새 탭'), run: () => { window.open(place.raw!(e.path), '_blank', 'noopener'); } } as MenuItem] : []),
    upload: ro ? undefined : `${place.files}/upload`,
  }, {
    // the page again where the person is: the open thing follows its new name; what went leaves for the folder it was in
    changed: c => {
      redraw(c.kind === 'moved' && under(c.from, path) ? c.path + path.slice(c.from.length)
        : c.kind === 'removed' ? c.paths.reduce((at, p) => (under(p, at) ? parentOf(p) : at), path)
        : path);
      return true;
    },
  });

  /** An entry's actions, at its row and, for the open file, at its head. */
  const entryMenu = (p: string, kind: string, opened = false): MenuSection[] => fileTree.menu(entryOf(p, kind), opened);

  // the pick: entries of this folder handled together (their paths, in the folder's order)
  const entries: Json[] = d.kind === 'dir' ? d.entries : [];
  const picked = new Set<string>();
  let anchor = -1;  // the row a Shift-click picks from
  const boxes: HTMLInputElement[] = [];
  const all = h('input', { type: 'checkbox', 'aria-label': t('모두 고르기'),
                           onchange: () => { entries.forEach(e => (all.checked ? picked.add(e.name) : picked.delete(e.name))); shown(); } });
  const head = h('div', { class: 'actions' });
  const pickedPaths = () => entries.filter(e => picked.has(e.name)).map(e => inside(path, e.name));

  function pick(i: number, on: boolean, run: boolean): void {
    const [a, b] = run && anchor >= 0 ? [Math.min(anchor, i), Math.max(anchor, i)] : [i, i];
    for (let k = a; k <= b; k++) (on ? picked.add(entries[k].name) : picked.delete(entries[k].name));
    anchor = i;
    shown();
  }

  /** The head of the folder: what to do with it, or, while something is picked, with the pick. */
  function shown(): void {
    entries.forEach((e, i) => { if (boxes[i]) { boxes[i].checked = picked.has(e.name); boxes[i].closest('tr')?.classList.toggle('picked', boxes[i].checked); } });
    all.checked = picked.size > 0 && picked.size === entries.length;
    all.indeterminate = picked.size > 0 && picked.size < entries.length;
    replace(head, picked.size
      ? [h('strong', { class: 'picked' }, t('{n}개 고름', { n: picked.size })),
         button(t('내려받기'), () => location.assign(`${place.files}/download?${qs(pickedPaths())}`)),
         !ro && button(t('옮기기…'), () => movePicked(), 'secondary'),
         !ro && button(t('지우기'), () => removePicked(), 'danger'),
         button(t('고르기 해제'), () => { picked.clear(); shown(); }, 'link')]
      : [!ro && button(t('새 폴더'), () => fileTree.makeFolder(path), 'secondary'),
         !ro && button(t('올리기'), () => fileTree.send(path), 'secondary'),
         button(t('폴더 내려받기 (zip)'), () => location.assign(downloadHref(path)), 'secondary'),
         path && menuButton(() => entryMenu(path, 'dir', true))]);
  }

  /** What the dialogs name: the picked entries, a few of them by name. */
  const naming = (ps: string[]) => h('ul', { class: 'plain small' }, ps.slice(0, 8).map(p => h('li', null, h('code', null, p))),
    ps.length > 8 && h('li', { class: 'muted' }, t('외 {n}개', { n: ps.length - 8 })));

  async function movePicked(): Promise<void> {
    const ps = pickedPaths();
    const into = h('input', { type: 'text', value: path, autofocus: true });
    if (!await dialog(t('{n}개 옮기기', { n: ps.length }), h('div', { class: 'fields' }, naming(ps),
      h('label', null, t('옮길 폴더 (비우면 {top})', { top: place.name }), into)), { ok: t('옮기기') })) return;
    const q = trimmed(into.value);
    if (q === path) return;
    await files.post('/move', { from: ps, into: q });
    redraw(path);
  }

  async function removePicked(): Promise<void> {
    const ps = pickedPaths();
    if (!await dialog(t('{n}개 지우기', { n: ps.length }), h('div', null, h('p', null, place.removalOfMany), naming(ps)),
      { ok: t('지우기'), danger: true })) return;
    await files.del(`?${qs(ps)}`);
    redraw(path);
  }

  pageKeys([
    { key: 'Escape', label: t('고르기 해제'), run: () => { picked.clear(); shown(); }, when: () => picked.size > 0 },
    { key: 'Delete', label: t('고른 것 지우기'), run: () => removePicked(), when: () => picked.size > 0 && !ro },
  ]);

  const entryRow = (e: Json, i: number) => {
    const p = inside(path, e.name);
    const whole = e.kind === 'dir' || e.kind === 'file';
    const box = boxes[i] = h('input', { type: 'checkbox', 'aria-label': t('{name} 고르기', { name: e.name }) });
    box.addEventListener('click', (ev: MouseEvent) => pick(i, box.checked, ev.shiftKey));
    // a row is dragged onto a folder — of the tree, or a folder's row here (the file view's drag)
    return fileTree.drag(onMenu(h('tr', e.kind === 'dir' ? { 'data-dir': p, 'data-explorer': place.id } : null,
      h('td', { class: 'pick' }, box),
      h('td', { class: 'wrap' }, whole ? link(place.href(p), e.name + (e.kind === 'dir' ? '/' : ''))
        : [e.name, ' ', tag(e.kind === 'link' ? t('심볼릭 링크') : t('특수 파일'))]),
      h('td', { class: 'muted small num' }, e.kind === 'file' ? `${num(e.size)} B` : ''),
      h('td', { class: 'actions' }, menuButton(() => entryMenu(p, e.kind)))), () => entryMenu(p, e.kind)), entryOf(p, e.kind, e.size));
  };

  // the tree beside what is open, as the notes have it; on a narrow screen it opens from '목록'
  const here = d.kind === 'dir' ? path : parentOf(path);
  const side = h('aside', { class: 'side-pane' }, fileTree.head(() => here), fileTree.tree);
  const sideToggle = h('button', { type: 'button', class: 'secondary side-toggle', 'aria-expanded': 'false' },
    h('span', { 'aria-hidden': 'true' }, '☰'), ' ', t('목록'), ' · ', place.name);
  const pane = d.kind === 'dir'
    ? section(crumbs, head,
        entries.length ? h('div', { class: 'table-wrap' }, h('table', { class: 'files' },
          h('thead', null, h('tr', null, h('th', { class: 'pick' }, all), h('th', null, t('이름')), h('th', { class: 'num' }, t('크기')), h('th'))),
          h('tbody', null, entries.map(entryRow))))
          : empty(t('비어 있습니다.')))
    : section(crumbs,
        h('div', { class: 'actions' },
          button(t('내려받기'), () => location.assign(downloadHref(path))),
          place.raw && button(t('브라우저에서 열기'), () => { window.open(place.raw!(path), '_blank', 'noopener'); }, 'secondary'),
          menuButton(() => entryMenu(path, 'file', true))),
        d.text === null ? empty(t('텍스트가 아닌 파일입니다 ({size} B).', { size: num(d.size) }))
          : [meta(`${num(d.size)} B`), h('pre', { class: 'wrap' }, d.text)]);
  // files dropped from the desktop onto the folder go into it (onto a folder's row: into that folder)
  const page = h('div', { class: 'with-side' }, sideToggle, side,
    d.kind === 'dir' && !ro ? fileTree.takeDrops(h('div', { class: 'side-main', 'data-dir': path, 'data-explorer': place.id }, pane))
      : h('div', { class: 'side-main' }, pane));
  sideToggle.addEventListener('click', () => sideToggle.setAttribute('aria-expanded', String(page.classList.toggle('side-open'))));
  void fileTree.reveal(path);
  if (d.kind === 'dir') shown();
  return page;
}
