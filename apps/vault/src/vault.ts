// The notes (/vault, /vault/<vault>/<path>): a person's markdown vaults — the directories Obsidian opens —
// read and written here (docs/apps-vault-calendar.md §4.3, §7.5). The first thing on the page is the
// note (Home when there is one); beside it the tree — the site's one file view (shared/1/explorer.ts): new note and
// new folder at its head, every row's menu (open, rename or move, delete; a folder: a new note or folder in it) — and
// the vault's menu (⋯: rename, its path, retry, take it off, add another). Between them where the open note is: Home,
// then a line a folder, each deeper than the one before. The note's head holds its
// title, the view/edit switch, its backlinks and its menu (rename or move, the file itself, delete); every
// row of the tree has one too (R10). Editing is in place: a text area and one button; the service refuses
// a save over a change made elsewhere (docs/vault.md), which shows as one line. With no vault yet, the
// page is the thing to do: add one — a folder inside the storage the site offers, chosen from its roots.
// A vault that is not ready is a card: its standing, why, and what to do next (R11).

import { api, ApiError, button, clock, count, dialog, empty, flash, frame, go, h, help, href, keeps, keys, main, menuButton, message, onMenu, pageHead, parts, primaryLink, replace, sectionHead, stood, tag, title, toggle } from '/auth/static/site.js';
import type { AppContext, Json, MenuSection } from '/auth/static/site.js';
import { n_, t } from './i18n';
import { beside } from '/apps/site/shared/1/beside.js';
import type { Beside } from '/apps/site/shared/1/beside.js';
import { copyText } from '/apps/site/shared/1/clipboard.js';
import { explorer, followed, within as under } from '/apps/site/shared/1/explorer.js';
import type { Entry } from '/apps/site/shared/1/explorer.js';
import { mark as fileMark } from '/apps/site/shared/1/filekind.js';

const vaults = api('/vault/api/v1');
const LAST = 'vault.last';  // the vault this browser opened last
const HOME = 'Home.md';

export const noteHref = (vid: string, path: string) => `/vault/${vid}/${path.split('/').map(encodeURIComponent).join('/')}`;
const rawHref = (vid: string, path: string) => `/vault/api/v1/vaults/${vid}/raw?path=${encodeURIComponent(path)}`;

/** Add a vault: a folder inside one of the places the site offers — the person's storage, the storage of each
 * project they are in — chosen from the list, by the rest of its path. The list is drawn whatever it holds, and
 * a project where no vault can be put yet is in it, not choosable, with why. True when one was added. */
async function addVault(places: Json[]): Promise<boolean> {
  const whose = (p: Json): string => p.group ? t('프로젝트 {group} — {path}', { group: p.group, path: p.path }) : t('내 저장소 — {path}', { path: p.path });
  const why = (p: Json): string => p.why === 'not-offered' ? t('프로젝트 {group} — 이 사이트는 프로젝트 저장소에 볼트를 두지 않습니다', { group: p.group })
    : p.why === 'not-member' ? t('프로젝트 {group} — 구성원 목록이 아직 시스템에 반영되지 않았습니다', { group: p.group })
    : t('프로젝트 {group} — 저장소가 아직 없습니다', { group: p.group });
  const root = h('select', { name: 'root' }, places.map(p => p.ready === false
    ? h('option', { disabled: true }, why(p)) : h('option', { value: p.path }, whose(p)))) as HTMLSelectElement;
  const sub = h('input', { type: 'text', name: 'sub', required: true, placeholder: 'Obsidian/Research', autofocus: true });
  const name = h('input', { type: 'text', name: 'name', maxlength: 60, placeholder: t('볼트 이름 (비우면 폴더 이름)') });
  const body = h('div', { class: 'fields' },
    h('p', { class: 'small' }, t('내 저장소나 내가 속한 프로젝트의 저장소 안의 폴더가 볼트입니다 — Obsidian 이 여는 그 폴더. 자리를 고르고 그 안의 경로를 적으세요.')),
    h('label', null, t('어디의'), root),
    h('label', null, t('폴더 (그 안의 경로)'), sub),
    h('label', null, t('이름'), name));
  const ok = await dialog(t('볼트 추가'), body, { ok: t('추가') });
  if (!ok) return false;
  const rel = sub.value.trim().replace(/^\/+|\/+$/g, '');
  if (!rel) { flash('error', t('폴더의 경로를 적으세요.')); return false; }
  const base = root.value;
  const asked = { path: base ? `${base}/${rel}` : rel, name: name.value.trim() };
  try {
    await vaults.post('/vaults', asked);
  } catch (e) {
    // the folder is not there: the service asks before making it, in the person's storage (or the project's)
    if (!(e instanceof ApiError) || e.code !== 'missing') throw e;
    if (!await dialog(t('폴더 만들기'), h('p', null, e.message, ' ', h('code', null, asked.path)), { ok: t('만들고 추가') })) return false;
    await vaults.post('/vaults', { ...asked, create: true });
  }
  return true;
}

/** Make a vault's folder that is not there (the vault stands in error: 'does not exist'). True when made. */
async function makeFolder(v: Json): Promise<boolean> {
  if (!await dialog(t('폴더 만들기'), h('p', null, t('이 볼트의 폴더가 없습니다. 만들까요?'), ' ', h('code', null, v.path)), { ok: t('만들기') })) return false;
  await vaults.post(`/vaults/${v.id}/create`);
  return true;
}

/** A vault's name as the lists show it: a group's vault (a project's) with the group. */
const nameOf = (v: Json): string => v.group ? `${v.name} · ${v.group}` : v.name;

/** Call a vault something else. True when renamed. */
async function renameVault(v: Json): Promise<boolean> {
  const name = h('input', { type: 'text', name: 'name', required: true, maxlength: 60, value: v.name, autofocus: true });
  const ok = await dialog(t('볼트 이름'), h('div', { class: 'fields' }, h('label', null, t('이름'), name)), { ok: t('저장') });
  if (!ok || !name.value.trim()) return false;
  await vaults.patch(`/vaults/${v.id}`, { name: name.value.trim() });
  return true;
}

/** Take a vault off the list (the files stay where they are). True when taken off. */
async function removeVault(v: Json): Promise<boolean> {
  if (!await dialog(t('볼트 빼기'), h('p', null, t('{name} 을(를) 목록에서 뺍니다. 파일은 그대로 남습니다.', { name: v.name }), ' ', h('code', null, v.path),
                                      v.group && [' ', t('프로젝트 {group} 의 볼트라, 구성원 모두의 목록에서 빠집니다.', { group: v.group })]),
                    { ok: t('빼기'), danger: true })) return false;
  await vaults.del(`/vaults/${v.id}`);
  return true;
}

/** Every note of a tree, flat: [path, name]. */
function notesOf(node: Json, out: [string, string][] = []): [string, string][] {
  for (const c of node.children ?? []) {
    if (c.type === 'dir') notesOf(c, out);
    else if (c.type === 'note' || c.type === 'text') out.push([c.path, c.name]);
  }
  return out;
}

const STATUS: Record<string, [string, string]> = { pending: [n_('준비 중'), 'warn'], error: [n_('오류'), 'bad'], ok: [n_('준비됨'), 'ok'] };

export async function vault(ctx: AppContext, vid = '', path = ''): Promise<void> {
  title(t('노트'));
  keys([]);
  if (!frame.uid) {
    replace(main(), pageHead(t('노트')), h('p', { class: 'actions' }, primaryLink(`${frame.signin}/login?next=/vault`, t('로그인'))));
    return;
  }
  const listed: Json = await vaults.get('/vaults');
  const have: Json[] = listed.vaults;
  const roots: Json[] = listed.places ?? (listed.roots ?? []).map((path: string) => ({ path }));  // the places a vault may be, with whose each is
  if (!have.length) {  // nothing yet: adding one is the page
    replace(main(), pageHead(t('노트')),
      h('p', { class: 'actions' }, button(t('볼트 추가…'), async () => { if (await addVault(roots)) await vault(ctx); }),
        help(t('볼트는 내 저장소 안의 폴더입니다 — Obsidian 이 여는 그 폴더. 하나 등록하면 여기서 읽고 씁니다.'))));
    return;
  }
  let last = '';
  try { last = localStorage.getItem(LAST) ?? ''; } catch { /* storage may be off */ }
  const current: Json = have.find(v => v.id === vid) ?? have.find(v => v.id === last) ?? have[0];
  try { localStorage.setItem(LAST, current.id); } catch { /* storage may be off */ }
  const v = api(`/vault/api/v1/vaults/${current.id}`);
  let opened: Json | null = null;  // {path, text, sha256}
  let editing = false;
  let folder = '';

  /** The vault's own actions (R10): its name, its path, a retry, taking it off; and another one. */
  const vaultMenu = (): MenuSection[] => [
    { title: nameOf(current), items: [
      { label: t('이름 바꾸기…'), run: async () => { if (await renameVault(current)) await vault(ctx, current.id, opened?.path ?? ''); } },
      { label: t('경로'), detail: current.path, run: () => copyText(current.path) },
      ...(current.group && href('project', current.group) ? [{ label: t('프로젝트 보기'), run: () => go(href('project', current.group)!) }] : []),
      { label: t('다시 시도'), detail: t('폴더를 고친 뒤'), disabled: current.status === 'ok', run: async () => { await vaults.post(`/vaults/${current.id}/retry`); await vault(ctx, current.id); } },
      { label: t('볼트 빼기…'), danger: true, detail: t('파일은 남습니다'), run: async () => { if (await removeVault(current)) { try { localStorage.removeItem(LAST); } catch { /* off */ } await vault(ctx); } } } ] },
    { items: [{ label: t('볼트 추가…'), run: async () => { if (await addVault(roots)) await vault(ctx, current.id, opened?.path ?? ''); } }] }];

  // its name, the other vaults a page each beside it, what is done to it
  const vaultHead = (): HTMLElement => pageHead(nameOf(current), have.map(x => ({ href: `/vault/${x.id}`, label: nameOf(x) })), undefined, { tools: menuButton(vaultMenu, t('볼트 설정')) });

  if (current.status !== 'ok') {  // not ready: the card says where it stands and what to do (R11)
    const [word, kind] = STATUS[current.status] ?? STATUS.error;
    replace(main(), vaultHead(),
      h('div', { class: 'card vault-status' },
        sectionHead({ name: [current.name, ' ', tag(t(word), kind)] }),
        h('p', { class: 'vault-path' }, h('code', null, current.path)),
        h('p', { class: 'reason' }, current.reason || t('볼트를 준비하는 중입니다. 잠시 뒤 다시 여세요.')),
        h('p', { class: 'actions' },
          current.missing && button(t('폴더 만들기…'), async () => { if (await makeFolder(current)) await vault(ctx, current.id); }),
          button(t('다시 시도'), async () => { await vaults.post(`/vaults/${current.id}/retry`); await vault(ctx, current.id); }, current.missing ? 'secondary' : undefined),
          button(t('이름 바꾸기…'), async () => { if (await renameVault(current)) await vault(ctx, current.id); }, 'secondary'),
          button(t('볼트 빼기…'), async () => { if (await removeVault(current)) { try { localStorage.removeItem(LAST); } catch { /* off */ } await vault(ctx); } }, 'secondary'),
          button(t('다른 볼트 추가…'), async () => { if (await addVault(roots)) await vault(ctx); }, 'link'))));
    return;
  }

  let tree: Json = await v.get('/tree');
  let notes: [string, string][] = [];
  let paths = new Set<string>();
  const byName = new Map<string, string>();  // a bare [[name]] is the first note of that name: looked up, not searched for among every note at every link
  const dirs = new Map<string, Json>();      // every folder of the tree by its path: what the file view lists
  /** What the page knows of the tree, read from it again when it has changed. */
  function index(): void {
    notes = notesOf(tree);
    paths = new Set(notes.map(([p]) => p));
    byName.clear();
    for (const [p] of notes) { const name = p.split('/').pop()!.toLowerCase(); if (!byName.has(name)) byName.set(name, p); }
    dirs.clear();
    const walk = (node: Json) => { dirs.set(node.path, node); for (const c of node.children ?? []) if (c.type === 'dir') walk(c); };
    walk(tree);
  }
  index();
  const md = await import('/apps/site/shared/1/markdown.js');  // markdown-it; KaTeX comes with the first note that has mathematics
  const render = md.renderer({
    note: target => {
      const name = target.replace(/^\/+|\/+$/g, '');
      for (const cand of [name, `${name}.md`]) if (paths.has(cand)) return noteHref(current.id, cand);
      const hit = byName.get(`${name.split('/').pop()!.toLowerCase()}.md`);
      return hit ? noteHref(current.id, hit) : null;
    },
    raw: p => rawHref(current.id, p.replace(/^\/+/, '')),
  });

  const aside = h('aside', { class: 'vault-side' });
  const article = h('article', { class: 'note' });

  const entryOf = (c: Json): Entry => ({ name: c.name, path: c.path, kind: c.type === 'dir' ? 'dir' : 'file', size: c.size,
    label: c.type === 'note' ? c.name.replace(/\.md$/, '') : c.name, blank: c.type === 'file' });
  /** An open note, as the file view names it. */
  const noteEntry = (p: string): Entry => ({ name: p.split('/').pop()!, path: p, kind: 'file' });

  // the tree and what is done in it: the site's one file view, over this vault (a deleted thing goes to .trash)
  const files = explorer({
    id: `vault.${current.id}`,
    list: dir => (dirs.get(dir)?.children ?? []).map(entryOf),
    href: e => e.kind === 'dir' ? null : e.blank ? rawHref(current.id, e.path) : noteHref(current.id, e.path),
    mkdir: p => v.post('/mkdir', { path: p }),
    move: async (from, to) => {
      await v.post('/move', { from, to });
      const end = dirs.has(from) ? '/' : '', at = (p: string) => `note:${current.id}/${p}${end}`;
      await api('/calendar/api/v1').post('/links/moved', { from: at(from), to: at(to) }).catch(() => { /* no calendar here: nothing was linked */ });
      return to;
    },
    remove: async ps => { for (const p of ps) await v.del(`/file?path=${encodeURIComponent(p)}`); },
    removal: es => [es.length === 1 ? [es[0].path, ' '] : null, h('span', { class: 'muted small' }, t('(.trash 로 옮깁니다)'))],
    trash: '.trash',
    newFile: { label: t('새 노트…'), here: t('여기에 새 노트…'), make: async q => {
      const p = /\.\w+$/.test(q) ? q : `${q}.md`;
      await v.put(`/file?path=${encodeURIComponent(p)}`, { text: `# ${p.split('/').pop()!.replace(/\.md$/, '')}\n\n` });
      return p;
    } },
    fit: (from, to) => (from.endsWith('.md') && !/\.\w+$/.test(to) ? `${to}.md` : to),
    extra: e => (e.kind !== 'file' ? [] : [{ label: t('파일 열기'), detail: t('원본, 새 탭'), run: () => { window.open(rawHref(current.id, e.path), '_blank', 'noopener'); } }]),
    upload: `/vault/api/v1/vaults/${encodeURIComponent(current.id)}/upload`,
  }, {
    before: async () => !dirty() || await leaveEditor(),
    changed: async c => {
      tree = await v.get('/tree');
      index();
      const at = opened?.path ?? '';
      if (c.kind === 'made' && c.file) go(noteHref(current.id, c.path));  // a new note is opened
      else if (c.kind === 'moved' && c.moves.length === 1 && !dirs.has(c.moves[0].path)) go(noteHref(current.id, c.moves[0].path));  // a note is opened where it now is
      else if (c.kind === 'moved' && at && followed(c.moves, at) !== at) go(noteHref(current.id, followed(c.moves, at)));  // the open note went with its folder
      else if (c.kind === 'removed' && at && c.paths.some(p => under(p, at))) go(`/vault/${current.id}`);
      else return false;  // the open note stands as it is: only the tree is listed again
      return true;
    },
  });

  /** A note's actions, at the note and at its row in the tree: the file view's. */
  const noteMenu = (p: string, here = false): MenuSection[] => files.menu(noteEntry(p), here);

  /** The tree stays as drawn; opening another note only moves the mark (and opens its folder). */
  const markCurrent = (): void => { drawWay(); void files.reveal(opened?.path ?? '').then(() => rail?.show()); };
  let rail: Beside | undefined;

  // where the open note is, by depth: the vault's Home, each folder it is in, itself. It stays while the note is read;
  // a folder of it brings the list to that folder, and takes what is dropped on it as a folder of the tree does
  const way = files.takeDrops(h('nav', { class: 'way', 'aria-label': t('경로') }));
  function drawWay(): void {
    const p = opened?.path ?? '', parts = p.split('/').filter(Boolean), self = parts.pop();
    const listed = async (to: string): Promise<void> => {
      if (search.value) { search.value = ''; window.clearTimeout(timer); ++queryVersion; }
      if (!files.tree.isConnected) drawTree();
      const row = await files.unfold(to);
      if (row) rail?.show(row); else found.scrollTop = 0;
    };
    const line = (name: string, to: string, kind: 'dir' | 'file') => h('button', { type: 'button', class: 'link', title: name, 'aria-current': kind === 'file' ? 'page' : null,
      'data-dir': kind === 'dir' ? to : null, 'data-explorer': kind === 'dir' ? `vault.${current.id}` : null, onclick: () => void listed(to) },
      fileMark({ name, kind }), h('span', null, name.replace(/\.md$/, '')));
    const top = paths.has(HOME)
      ? h('a', { href: noteHref(current.id, HOME), 'aria-current': p === HOME ? 'page' : null, 'data-dir': '', 'data-explorer': `vault.${current.id}` }, fileMark({ name: HOME, kind: 'file' }), h('span', null, 'Home'))
      : line(nameOf(current), '', 'dir');
    const lines = [top, ...parts.map((name: string, i: number) => line(name, parts.slice(0, i + 1).join('/'), 'dir'))];
    if (self && p !== HOME) lines.push(line(self, p, 'file'));
    replace(way, lines.reduceRight<HTMLElement | null>((under, x) => h('ol', null, h('li', null, x, under)), null));
    rail?.name(parts.at(-1) ?? nameOf(current));
  }

  const search = h('input', { type: 'search', placeholder: t('노트 찾기'), 'aria-label': t('노트 찾기') });
  const found = h('div');
  let timer = 0, queryVersion = 0;
  search.addEventListener('input', () => {
    const version = ++queryVersion;
    window.clearTimeout(timer);
    const q = search.value.trim();
    if (!q) { drawTree(); return; }
    timer = window.setTimeout(async () => {
      try {
        const { hits } = await v.get('/search?q=' + encodeURIComponent(q));
        if (version !== queryVersion || !found.isConnected) return;
        rail?.turn('hits', () => replace(found, h('ul', { class: 'tree hits' }, hits.length ? hits.map((x: Json) => h('li', null,
          h('a', { href: noteHref(current.id, x.path) }, x.title), h('p', { class: 'snippet small muted' }, x.snippet)))
          : h('li', { class: 'muted' }, t('없음')))));
      } catch (e) { if (version === queryVersion && found.isConnected) flash('error', message(e)); }
    }, 250);
  });
  function drawTree(): void {
    const draw = (): void => replace(found, files.tree);
    if (rail) rail.turn('', draw); else draw();
  }
  replace(aside, search, files.head(() => folder), way, found);
  drawTree();
  // ?q=… opens the page on a search (the main page's tags widget leads here with a tag)
  // — and one who comes back finds the search as it was left
  const asked = stood(`find vault.${current.id}`) ?? new URLSearchParams(location.search).get('q');
  keeps(`find vault.${current.id}`, () => search.value);
  if (asked) { search.value = String(asked); search.dispatchEvent(new Event('input')); }

  /** The backlinks, filled into their slot once the service answers — the note never waits for them (§8.2). */
  function backlinks(slot: HTMLElement, path: string): void {
    v.get(`/links?path=${encodeURIComponent(path)}`).then(r => {
      if (opened?.path !== path) return;  // another note meanwhile
      const list: string[] = r.backlinks;
      replace(slot, h('details', { class: 'help backlinks' }, h('summary', null, t('백링크'), count(list.length)),
        list.length ? h('ul', { class: 'plain' }, list.map(p => h('li', null, h('a', { href: noteHref(current.id, p) }, p.replace(/\.md$/, ''))))) : empty(t('없음'))));
    }).catch(() => { /* the links are a convenience: the note stands without them */ });
  }
  /** The to-dos and events linked to the note (docs/todo.md), as the backlinks are: they come after it. */
  function joined(slot: HTMLElement, path: string): void {
    const list = h('div'), name = h('summary', null, t('이어진 것'));
    const said = () => { const n = list.querySelectorAll('.linked li').length; replace(name, t('이어진 것'), n > 0 && count(n)); };
    void parts('todo').then(async todo => {
      await todo?.linked(list, `note:${current.id}/${path}`, { add: ['task'], name: path.replace(/\.md$/, ''), group: current.group ?? '', changed: said });
      if (!todo || opened?.path !== path) return;
      said();
      replace(slot, h('details', { class: 'help backlinks joined' }, name, list));
    }).catch(() => { /* no calendar here */ });
  }

  let area: HTMLTextAreaElement | null = null;
  const dirty = () => !!(editing && area && opened && area.value !== opened.text);

  /** Leave the editor: back to the view; a change not yet saved asks first. */
  async function leaveEditor(): Promise<boolean> {
    if (!editing) return true;
    if (dirty() && !await dialog(t('저장하지 않은 변경'), h('p', null, t('저장하지 않고 보기로 돌아갑니다.')), { ok: t('돌아가기'), danger: true })) return false;
    editing = false;
    await drawNote();
    return true;
  }

  async function drawNote(): Promise<void> {
    if (!opened) {
      replace(article, empty(t('노트가 없습니다.')), h('p', { class: 'actions' }, button(t('새 노트…'), () => files.newFile(folder))));
      return;
    }
    const o = opened;
    const links = h('span', { class: 'backlinks-slot' }), linkedTo = h('span', { class: 'backlinks-slot' });
    const editorToggle = toggle(t('편집'), editing, async on => {
      if (on) { editing = true; await drawNote(); }
      else if (!await leaveEditor()) editorToggle.querySelector('input')!.checked = true;
    });
    // its title alone: where it is, the path beside it says
    const heading = h('h2', { class: 'note-title' }, o.path.split('/').pop()!.replace(/\.md$/, ''));
    const head = onMenu(h('div', { class: 'note-head' },
      heading,
      h('span', { class: 'actions' },
        editorToggle,
        links, linkedTo,
        menuButton(() => noteMenu(o.path, true)))), () => noteMenu(o.path, true));
    backlinks(links, o.path);
    if (o.path.endsWith('.md')) joined(linkedTo, o.path);
    if (!editing) {
      area = null;
      const body = h('div', { class: 'note-body' });
      if (o.path.endsWith('.md') && md.hasMath(o.text)) await md.loadMath();  // KaTeX, the first time a note needs it
      if (opened !== o || editing) return;
      body.innerHTML = o.path.endsWith('.md') ? render(o.text) : `<pre class="wrap"></pre>`;
      if (!o.path.endsWith('.md')) body.querySelector('pre')!.textContent = o.text;
      // a note that opens with its own title has that for its head, once; another is called by its file
      const own = body.firstElementChild;
      if (own?.tagName === 'H1' && own.textContent!.trim()) { replace(heading, ...own.childNodes); own.remove(); }
      replace(article, head, body);
      return;
    }
    const ta = h('textarea', { class: 'editor', spellcheck: false, 'aria-label': o.path }, o.text);
    area = ta;
    const saved = h('span', { class: 'muted small', role: 'status' });
    // the hash the note was read with goes along: a change made elsewhere is refused, never overwritten
    const save = button(t('저장'), async () => {
      const submitted = ta.value;
      const r = await fetchPut(`/file?path=${encodeURIComponent(o.path)}`, { text: submitted }, o.sha256);
      o.text = submitted; o.sha256 = r.sha256;
      if (ta.value !== submitted) { replace(saved, t('아직 저장하지 않은 변경이 있습니다.')); return; }
      replace(saved, t('저장됨 {time}', { time: clock(new Date()) }));
    });
    ta.addEventListener('keydown', ev => { if ((ev.metaKey || ev.ctrlKey) && ev.key === 's') { ev.preventDefault(); save.click(); } });
    replace(article, head, ta, h('p', { class: 'actions' }, save, ' ', saved, ' ', button(t('지우기…'), () => files.remove([noteEntry(o.path)]), 'secondary danger-text')));
    ta.focus();
  }

  async function fetchPut(p: string, body: unknown, sha: string): Promise<Json> {
    const r = await fetch(`/vault/api/v1/vaults/${current.id}${p}`, { method: 'PUT', credentials: 'same-origin', body: JSON.stringify(body),
                                                                    headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'fetch', 'If-Match': sha } });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error ?? t('요청이 실패했습니다 ({status})', { status: r.status }));
    return data;
  }

  let noteVersion = 0;
  async function open(p: string): Promise<void> {
    const version = ++noteVersion;
    editing = false;
    if (!p) p = paths.has(HOME) ? HOME : (notes[0]?.[0] ?? '');
    if (!p) { opened = null; folder = ''; drawTree(); drawWay(); await drawNote(); return; }
    try {
      const next = await v.get(`/file?path=${encodeURIComponent(p)}`);
      if (version !== noteVersion || !article.isConnected) return;
      opened = next;
    } catch (e) {
      if (version !== noteVersion || !article.isConnected) return;
      flash('error', message(e));
      opened = null;
    }
    folder = p.includes('/') ? p.slice(0, p.lastIndexOf('/')) : '';
    title(`${p.split('/').pop()!.replace(/\.md$/, '')} · ${t('노트')}`);
    markCurrent();
    await drawNote();
  }

  // a link to a note of this vault (the tree, a wikilink, the hits) opens it in place: the tree stays as drawn
  const within = (ev: MouseEvent) => {
    if (ev.defaultPrevented || ev.button !== 0 || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
    const a = (ev.target as HTMLElement).closest('a');
    const base = `/vault/${current.id}/`;
    if (!a || !a.getAttribute('href')?.startsWith(base)) return;
    ev.preventDefault();
    const url = new URL(a.href);
    if (!ctx.move(a.href)) return;
    // another note is read from its top, wherever in the last one the reader was
    void open(url.pathname.slice(base.length).split('/').map(decodeURIComponent).join('/')).then(() => { if (!url.hash) window.scrollTo(0, 0); });
  };
  keys([
    { key: '/', label: t('노트 찾기'), run: () => { rail?.open(); search.focus(); } },
    { key: 'n', label: t('새 노트'), run: () => files.newFile(folder) },
    { key: 'e', label: t('편집'), run: async () => { if (!opened) return; if (editing) await leaveEditor(); else { editing = true; await drawNote(); } }, when: () => !!opened },
    { key: 'Escape', label: t('보기로'), run: async () => { await leaveEditor(); }, when: () => editing },
  ]);
  // the vault, its search and its tree stay by the note, however long it is
  const page = h('div', { class: 'vault', onclick: within });
  rail = beside(page, aside, found, t('목록'), nameOf(current), `vault.${current.id}`);
  page.append(rail.el, article);
  replace(main(), vaultHead(), page);
  ctx.guard(page, dirty);
  await open(path);
}
