// The sorting, in piles: the photos that wait to be put away; those that were put away and do not fit where they are, for the
// folders are held to the policy again and again, as a mailbox's rules are run over the mail that is in it; the files that are one
// and the same; and, asked for from its menu, a folder sorted again. Nothing moves by itself: photos stand together by where they
// would go, in each group the ones that go are the picked ones — all, until some are pressed out — and one press is for all of them.

import { act, button, choice, dialog, empty, flash, go, h, help, link, main, menu, menuButton, num, replace, section, tag, title, toggle } from '/auth/static/site.js';
import type { AppContext, Child, MenuSection } from '/auth/static/site.js';
import { toTrash } from '/apps/site/shared/1/explorer.js';
import { remove } from '/apps/site/shared/1/take.js';
import { move } from './browse';
import { blockOf } from '/apps/site/shared/1/blocks.js';
import type { Flow } from '/apps/site/shared/1/blocks.js';
import { reads } from '/apps/site/shared/1/conditions.js';
import { kitOf, ruleWords } from './kit';
import type { Tables } from './kit';
import { t } from './i18n';
import { cell, fileHref, filesOf, folderName, head, openPhoto, pageOf, pathOf, percent, photos, pickFolder, setPicked } from './lib';
import type { Library, Photo, To } from './lib';
import { helping } from './look';
import { same } from './same';
import { nodeOf, zipOf } from './tree';

/** `from`: they are in this folder, which has less of them; `n`: how many there are, when not all of them are here. */
interface Group { folder: string | null; from?: string; new: boolean; n?: number; photos: Photo[] }
interface Suggested { total: number; offset: number; round?: number; stay?: number; pairs?: number; groups: Group[]; sure: { score: number; share: number; right: number } | null; unseen: number }
type Pile = 'new' | 'astray' | 'same' | 'folder';
const FEW = 24;  // photos of a group shown at first

export async function sort(id: string, ctx: AppContext): Promise<void> {
  let lib: Library = await photos.get(`/${id}`);
  const { tables, policy: flow } = await photos.get(`/${id}/policy`) as { tables: Tables; policy: Flow }, kit = kitOf(() => lib, tables);
  const page = h('div', { class: 'sort-page' }), top = h('div'), help_ = h('div'), piles = h('div', { class: 'sort-piles' });
  const asked = new URLSearchParams(location.search), folder = asked.get('folder');
  let pile: Pile = folder !== null ? 'folder' : (['new', 'astray', 'same'] as const).find(x => x === asked.get('of')) ?? (lib.waiting || !lib.piles.astray ? 'new' : 'astray');
  let inside = folder !== null && !!nodeOf(lib, folder)?.kids.some(k => !zipOf(k.path)), from = 0, soon = 0;
  title(`${t('정리')} · ${lib.name}`);
  replace(main(), top, help_, piles, page);

  const words = (label: string, n: number): Child => [label, n > 0 && h('span', { class: 'badge' }, num(n))];
  function drawPiles(): void {
    replace(piles, choice([['new', words(t('새 사진'), lib.waiting)], ['astray', words(t('자리가 맞지 않는 사진'), lib.piles.astray)], ['same', words(t('똑같은 파일'), lib.piles.same)], ...(folder !== null ? [['folder', folderName(folder)] as [string, Child]] : [])],
      pile, v => { pile = v as Pile; from = 0; ctx.move(`${pageOf(id, 'sort')}?${new URLSearchParams(pile === 'folder' ? { folder: folder! } : { of: pile })}`); void act(null, draw); }, { 'data-row': 'sort-pile' }));
  }
  /** Looked at again while the worker goes on: what it finds gathers here. */
  const later = (): void => { window.clearTimeout(soon); if (lib.working) soon = window.setTimeout(() => { if (page.isConnected) void draw(); }, 5000); };

  async function draw(): Promise<void> {
    const mine = pile;
    lib = await photos.get(`/${id}`);
    replace(top, head(lib));
    replace(help_, helping(lib, () => void draw()));
    drawPiles();
    if (pile === 'same') { const el = await same(lib, draw); if (pile === mine) replace(page, section('', el)); if (!lib.piles.same) later(); return; }
    const held = lib.piles.judge > lib.piles.judged && h('p', { class: 'small muted', role: 'status' }, t('제자리에 있는지 견주어 본 사진 {n} / {all}', { n: num(lib.piles.judged) === '-' ? 0 : num(lib.piles.judged), all: num(lib.piles.judge) }));
    if (pile === 'new' && !lib.waiting) {
      replace(page, section('', empty(lib.working ? t('사진을 읽는 중입니다. 정리할 것이 있으면 여기에 모입니다.') : t('정리를 기다리는 새 사진이 없습니다.')),
        h('p', { class: 'small muted' }, t('새 사진이 들어오는 폴더: {folders}', { folders: lib.inbox.length > 4 ? t('폴더 {n}곳', { n: lib.inbox.length }) : lib.inbox.map(folderName).join(', ') || '-' }), ' ', link(`${pageOf(id, 'policy')}#folders`, t('바꾸기')))));
      later();
      return;
    }
    if (pile === 'astray' && !lib.piles.astray) {
      replace(page, section('', empty(lib.working && held ? t('폴더마다 든 사진을 정책에 다시 견주는 중입니다. 맞지 않는 것이 있으면 여기에 모입니다.') : t('자리가 맞지 않는 사진이 없습니다.')), held));
      later();
      return;
    }
    const d = await photos.get(`/${id}/suggest?${new URLSearchParams({ offset: String(from), ...(pile === 'astray' ? { of: 'astray' } : pile === 'folder' ? { of: 'folder', folder: folder!, ...(inside ? { inside: '1' } : {}) } : {}) })}`) as Suggested;
    if (pile !== mine) return;
    const certain = d.groups.flatMap(g => (g.folder === null ? [] : g.photos.filter(p => p.sure).map(p => ({ id: p.id, to: g.folder! }))));
    const shown = d.groups.reduce((n, g) => n + g.photos.length, 0);
    replace(page, pile === 'new' ? h('div', { class: 'sort-head' }, h('p', null, t('정리할 사진 {n}장', { n: num(d.total) }), d.total > shown && h('span', { class: 'muted' }, ` · ${t('먼저 {n}장', { n: num(shown) })}`)),
        !lib.ro && certain.length > 1 && button(t('확실한 것 {n}장 모두 옮기기', { n: certain.length }), () => put(certain)),
        d.sure && certain.length > 0 && h('span', { class: 'small muted' }, t('이미 정리한 사진으로 재 보면 확실한 것은 {right} 맞습니다.', { right: percent(d.sure.right) })))
      : pile === 'astray' ? h('div', { class: 'sort-head' }, h('p', null, t('다른 폴더가 더 맞는 사진 {n}장', { n: num(d.total) }), ' ', help(t('폴더마다 든 사진을 한 장씩 빼고 정책에 다시 물었을 때, 지금 폴더보다 다른 폴더가 뚜렷이 앞선 사진입니다. 옮기거나, 여기가 맞다고 하면 다시 묻지 않습니다. 폴더가 정돈될수록 더 잘 찾습니다.'))), held)
      : h('div', { class: 'sort-head' }, h('p', null, t('{folder} 의 사진 {n}장을 다시 정리합니다', { folder: folderName(folder!), n: num(d.total) }), d.stay ? h('span', { class: 'muted' }, ` · ${t('{n}장은 지금 자리가 맞습니다', { n: num(d.stay) })}`) : null),
          toggle(t('이 폴더 안의 폴더로만'), inside, async on => { inside = on; from = 0; await draw(); }), link(`${pageOf(id)}?${new URLSearchParams({ folder: folder! })}`, t('폴더 보기'))),
      d.unseen > 0 && lib.looks.ready && h('p', { class: 'small muted' }, t('{n}장은 아직 모습을 살펴보기 전이라 다른 규칙으로만 제안했습니다.', { n: num(d.unseen) })),
      d.groups.map(group),
      pile === 'folder' && !d.groups.length && section('', empty(t('옮길 사진이 없습니다. 모두 지금 자리가 맞습니다.')), h('p', { class: 'small muted' }, t('안의 폴더로 나누려면 정책에서 넣을 폴더를 "지금 있는 폴더 안의…" 로 정하세요.'), ' ', link(pageOf(id, 'policy'), t('정책으로')))),
      h('p', { class: 'folds-more' }, pile !== 'new' && from > 0 && button(t('처음부터'), () => { from = 0; return draw(); }, 'link'),
        (pile === 'folder' ? d.offset + (d.round ?? 0) < d.total : pile === 'astray' && d.offset < (d.pairs ?? 0)) && button(t('다음 사진들'), () => { from = d.offset + (d.round ?? 0); window.scrollTo(0, 0); return draw(); }, 'secondary')));
  }
  const put = (moves: { id: number; to: string }[]): Promise<unknown> => act(null, async () => { if (await move(lib, moves, () => void draw())) await draw(); });
  /** Why a folder: what was weighed for it, or — it was named outright — what the photo was asked before it came there. */
  const why = (p: Photo, to: To): string => [...new Set(to.why.filter(([, , how]) => how > 0.1).map(([id, i]) => {
    const b = blockOf(flow, id);
    if (b?.kind === 'weigh') return b.rules[i] && ruleWords(tables, b.rules[i]);
    const way = p.way ?? [], last = way.slice(0, way.findIndex(([x]) => x === id)).filter(([, e]) => e === 'yes').at(-1), ask = last && blockOf(flow, last[0]);
    return ask?.kind === 'ask' ? reads(kit, ask.if.of[0]) : t('정책에서 정한 폴더');
  }))].filter(Boolean).join(', ');

  function group(g: Group): HTMLElement {
    const out = new Set<number>(), list = h('ul', { class: 'shots small-shots' }), head_ = h('div', { class: 'sort-group-head' }), again = pile !== 'new';
    let left = [...g.photos], shown = 0;
    const going = (): Photo[] => left.filter(p => !out.has(p.id));
    /** Photos of the group go somewhere, and the rest of it stays as it is. Where the person says another folder than the policy, that is right from then on. */
    const send = (some: Photo[], to: string): Promise<unknown> => act(null, async () => {
      if (await move(lib, some.map(p => ({ id: p.id, to, ...(to !== g.folder ? { own: true } : {}) })), () => void draw())) gone(some);
    });
    const gone = (some: Photo[]): void => {
      const went = new Set(some.map(p => p.id));
      left = left.filter(p => !went.has(p.id));
      for (const el of [...list.children]) if (went.has(Number((el as HTMLElement).dataset.photo))) { el.remove(); shown--; }
      if (left.length) { fill(); drawHead(); return; }
      el.remove();
      if (!page.querySelector('.sort-group') || (g.n ?? 0) > g.photos.length) void draw();
    };
    /** They are where they belong, whatever the policy says. */
    const right = (some: Photo[]): Promise<unknown> => act(null, async () => {
      const ids = some.map(p => p.id);
      await photos.post(`/${id}/right`, { photos: ids });
      flash('ok', t('사진 {n}장은 지금 폴더가 맞습니다. 다시 묻지 않습니다.', { n: num(ids.length) }), { label: t('되돌리기'), run: () => void act(null, async () => { await photos.post(`/${id}/right`, { photos: ids, right: false }); await draw(); }) });
      gone(some);
    });
    const elsewhere = async (some: Photo[]): Promise<void> => { const f = await pickFolder(lib, t('옮길 폴더'), { now: g.folder ?? '', make: true, ok: t('옮기기') }); if (f !== null) await send(some, f); };
    const targets = (p: Photo): MenuSection[] => [
      { title: p.name, items: [...(p.to ?? []).map(to => ({ label: folderName(to.folder), detail: to.new ? t('새 폴더') : [percent(to.score), why(p, to)].filter(Boolean).join(' · '), run: () => void send([p], to.folder) })),
        { label: t('다른 폴더…'), run: () => void elsewhere([p]) }, ...(again ? [{ label: t('지금 폴더가 맞음'), detail: folderName(p.folder), run: () => void right([p]) }] : [])] },
      { items: [{ label: t('크게 보기'), run: () => openPhoto(lib, left, p) }, { label: t('어떻게 여기로 왔나'), run: () => go(`${pageOf(id, 'policy')}?photo=${p.id}`) }, { label: t('비슷한 사진'), run: () => window.open(`${pageOf(id)}?like=${p.id}`, '_blank', 'noopener') },
        ...(ctx.href('storage', lib.place) ? [{ label: t('파일에서 보기'), detail: t('새 탭'), run: () => { window.open(fileHref(lib, pathOf(lib, p), ctx), '_blank', 'noopener'); } }] : []),
        ...(lib.ro ? [] : [{ label: t('지우기'), danger: true, detail: '.trash', run: () => drop(p) }])] }];
    /** One that is not worth a folder. */
    const drop = async (p: Photo): Promise<void> => {
      if (await dialog(t('지우기'), h('p', null, toTrash([{ name: p.name, path: p.name, kind: 'file' }], lib.name, '.trash')), { ok: t('지우기'), danger: true })) await act(null, async () => { await remove(filesOf(lib), [pathOf(lib, p)]); gone([p]); });
    };
    function drawHead(): void {
      const n = going().length;
      replace(head_, h('h2', null, g.from !== undefined && h('span', { class: 'muted' }, folderName(g.from), ' → '), g.folder === null ? t('제안할 폴더가 없는 사진') : folderName(g.folder)), g.new && tag(t('새 폴더')), h('span', { class: 'badge' }, num(Math.max(left.length, (g.n ?? 0) - g.photos.length + left.length))),
        !lib.ro && h('span', { class: 'actions' },
          g.folder !== null && n > 0 && button(t('{n}장 옮기기', { n }), () => send(going(), g.folder!)),
          again && n > 0 && button(t('지금 폴더가 맞음'), () => right(going()), 'secondary'),
          n > 0 && button(t('다른 폴더로…'), () => elsewhere(going()), g.folder === null ? '' : 'secondary'),
          button(out.size ? t('모두 고르기') : t('모두 빼기'), () => { if (out.size) out.clear(); else for (const p of left) out.add(p.id); for (const x of list.children) mark(x as HTMLElement); drawHead(); }, 'link')));
    }
    const mark = (x: HTMLElement): void => { const on = !out.has(Number(x.dataset.photo)); setPicked(x, on); x.classList.toggle('left-out', !on); };
    const flip = (p: Photo): void => { if (!out.delete(p.id)) out.add(p.id); for (const x of list.children) if (Number((x as HTMLElement).dataset.photo) === p.id) mark(x as HTMLElement); drawHead(); };
    function fill(most = Math.max(FEW, shown)): void {
      const have = new Set([...list.children].map(x => Number((x as HTMLElement).dataset.photo)));
      for (const p of left.slice(0, most)) if (!have.has(p.id)) {
        const more = menuButton(() => targets(p), t('{name} 을(를) 넣을 폴더', { name: p.name }));
        const x = cell(id, p, { open: () => (lib.ro ? openPhoto(lib, left, p) : flip(p)), pick: lib.ro ? undefined : () => flip(p), picked: !out.has(p.id), marks: [p.sure && !again && h('span', { class: 'shot-sure', title: t('확실한 제안') }, t('확실')), !lib.ro && more] });
        x.addEventListener('contextmenu', ev => { ev.preventDefault(); menu({ x: ev.clientX, y: ev.clientY }, targets(p)); });
        x.addEventListener('dblclick', () => openPhoto(lib, left, p));
        list.append(x);
        mark(x);
      }
      shown = Math.min(most, left.length);
      rest.hidden = shown >= left.length;
      replace(rest, button(t('{n}장 더', { n: num(left.length - shown) }), () => fill(shown + 10 * FEW), 'link'));
    }
    const rest = h('p', { class: 'folds-more' });
    const el = h('section', { class: 'card section sort-group', 'data-folder': g.folder ?? '', 'data-from': g.from ?? null }, head_, list, rest);
    drawHead();
    fill();
    return el;
  }
  await draw();
  if (lib.ro) flash('error', t('읽기 전용 저장소라 옮길 수 없습니다.'));
}
