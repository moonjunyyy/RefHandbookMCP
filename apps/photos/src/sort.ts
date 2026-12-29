// The photos that wait to be put away, together by the folder the policy suggests first. Nothing moves by itself: in each
// group the photos that go are the picked ones — all, until some are pressed out — and go when the group's button is pressed.

import { act, button, dialog, empty, flash, go, h, link, main, menu, menuButton, num, replace, section, tag, title } from '/auth/static/site.js';
import type { AppContext, MenuSection } from '/auth/static/site.js';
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

interface Group { folder: string | null; new: boolean; photos: Photo[] }
interface Suggested { total: number; offset: number; groups: Group[]; sure: { score: number; share: number; right: number } | null; unseen: number }
const FEW = 24;  // photos of a group shown at first

export async function sort(id: string, ctx: AppContext): Promise<void> {
  let lib: Library = await photos.get(`/${id}`);
  const { tables, policy: flow } = await photos.get(`/${id}/policy`) as { tables: Tables; policy: Flow }, kit = kitOf(() => lib, tables);
  const page = h('div', { class: 'sort-page' }), top = h('div'), help = h('div');
  title(`${t('정리')} · ${lib.name}`);
  replace(main(), top, help, page);

  async function draw(): Promise<void> {
    lib = await photos.get(`/${id}`);
    replace(top, head(lib));
    replace(help, helping(lib, () => void draw()));
    if (!lib.waiting) {
      replace(page, section('', empty(lib.working ? t('사진을 읽는 중입니다. 정리할 것이 있으면 여기에 모입니다.') : t('정리할 사진이 없습니다.')),
        h('p', { class: 'small muted' }, t('새 사진이 들어오는 폴더: {folders}', { folders: lib.inbox.length > 4 ? t('폴더 {n}곳', { n: lib.inbox.length }) : lib.inbox.map(folderName).join(', ') || '-' }), ' ', link(`${pageOf(id, 'policy')}#folders`, t('바꾸기')))));
      if (lib.working) window.setTimeout(() => { if (page.isConnected) void draw(); }, 4000);
      return;
    }
    const d = await photos.get(`/${id}/suggest`) as Suggested;
    const certain = d.groups.flatMap(g => (g.folder === null ? [] : g.photos.filter(p => p.sure).map(p => ({ id: p.id, to: g.folder! }))));
    const shown = d.groups.reduce((n, g) => n + g.photos.length, 0);
    replace(page,
      h('div', { class: 'sort-head' }, h('p', null, t('정리할 사진 {n}장', { n: num(d.total) }), d.total > shown && h('span', { class: 'muted' }, ` · ${t('먼저 {n}장', { n: num(shown) })}`)),
        !lib.ro && certain.length > 1 && button(t('확실한 것 {n}장 모두 옮기기', { n: certain.length }), () => put(certain)),
        d.sure && certain.length > 0 && h('span', { class: 'small muted' }, t('이미 정리한 사진으로 재 보면 확실한 것은 {right} 맞습니다.', { right: percent(d.sure.right) }))),
      d.unseen > 0 && lib.looks.ready && h('p', { class: 'small muted' }, t('{n}장은 아직 모습을 살펴보기 전이라 다른 규칙으로만 제안했습니다.', { n: num(d.unseen) })),
      d.groups.map(group));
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
    const out = new Set<number>(), list = h('ul', { class: 'shots small-shots' }), head_ = h('div', { class: 'sort-group-head' });
    let left = [...g.photos], shown = 0;
    const going = (): Photo[] => left.filter(p => !out.has(p.id));
    /** Photos of the group go somewhere, and the rest of it stays as it is. */
    const send = (some: Photo[], to: string): Promise<unknown> => act(null, async () => {
      if (await move(lib, some.map(p => ({ id: p.id, to })), () => void draw())) gone(some);
    });
    const gone = (some: Photo[]): void => {
      const went = new Set(some.map(p => p.id));
      left = left.filter(p => !went.has(p.id));
      for (const el of [...list.children]) if (went.has(Number((el as HTMLElement).dataset.photo))) { el.remove(); shown--; }
      if (left.length) { fill(); drawHead(); return; }
      el.remove();
      if (!page.querySelector('.sort-group')) void draw();
    };
    const elsewhere = async (some: Photo[]): Promise<void> => { const f = await pickFolder(lib, t('옮길 폴더'), { now: g.folder ?? '', make: true, ok: t('옮기기') }); if (f !== null) await send(some, f); };
    const targets = (p: Photo): MenuSection[] => [
      { title: p.name, items: [...(p.to ?? []).map(to => ({ label: folderName(to.folder), detail: to.new ? t('새 폴더') : [percent(to.score), why(p, to)].filter(Boolean).join(' · '), run: () => void send([p], to.folder) })),
        { label: t('다른 폴더…'), run: () => void elsewhere([p]) }] },
      { items: [{ label: t('크게 보기'), run: () => openPhoto(lib, left, p) }, { label: t('어떻게 여기로 왔나'), run: () => go(`${pageOf(id, 'policy')}?photo=${p.id}`) }, { label: t('비슷한 사진'), run: () => window.open(`${pageOf(id)}?like=${p.id}`, '_blank', 'noopener') },
        ...(ctx.href('storage', lib.place) ? [{ label: t('파일에서 보기'), detail: t('새 탭'), run: () => { window.open(fileHref(lib, pathOf(lib, p), ctx), '_blank', 'noopener'); } }] : []),
        ...(lib.ro ? [] : [{ label: t('지우기'), danger: true, detail: '.trash', run: () => drop(p) }])] }];
    /** One that is not worth a folder. */
    const drop = async (p: Photo): Promise<void> => {
      if (await dialog(t('지우기'), h('p', null, toTrash([{ name: p.name, path: p.name, kind: 'file' }], lib.name, '.trash')), { ok: t('지우기'), danger: true })) await act(null, async () => { await remove(filesOf(lib), [pathOf(lib, p)]); gone([p]); });
    };
    function drawHead(): void {
      const n = going().length;
      replace(head_, h('h2', null, g.folder === null ? t('제안할 폴더가 없는 사진') : folderName(g.folder)), g.new && tag(t('새 폴더')), h('span', { class: 'badge' }, num(left.length)),
        !lib.ro && h('span', { class: 'actions' },
          g.folder !== null && n > 0 && button(t('{n}장 옮기기', { n }), () => send(going(), g.folder!)),
          n > 0 && button(t('다른 폴더로…'), () => elsewhere(going()), g.folder === null ? '' : 'secondary'),
          button(out.size ? t('모두 고르기') : t('모두 빼기'), () => { if (out.size) out.clear(); else for (const p of left) out.add(p.id); for (const x of list.children) mark(x as HTMLElement); drawHead(); }, 'link')));
    }
    const mark = (x: HTMLElement): void => { const on = !out.has(Number(x.dataset.photo)); setPicked(x, on); x.classList.toggle('left-out', !on); };
    const flip = (p: Photo): void => { if (!out.delete(p.id)) out.add(p.id); for (const x of list.children) if (Number((x as HTMLElement).dataset.photo) === p.id) mark(x as HTMLElement); drawHead(); };
    function fill(most = Math.max(FEW, shown)): void {
      const have = new Set([...list.children].map(x => Number((x as HTMLElement).dataset.photo)));
      for (const p of left.slice(0, most)) if (!have.has(p.id)) {
        const more = menuButton(() => targets(p), t('{name} 을(를) 넣을 폴더', { name: p.name }));
        const x = cell(id, p, { open: () => (lib.ro ? openPhoto(lib, left, p) : flip(p)), pick: lib.ro ? undefined : () => flip(p), picked: !out.has(p.id), marks: [p.sure && h('span', { class: 'shot-sure', title: t('확실한 제안') }, t('확실')), !lib.ro && more] });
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
    const el = h('section', { class: 'card section sort-group', 'data-folder': g.folder ?? '' }, head_, list, rest);
    drawHead();
    fill();
    return el;
  }
  await draw();
  if (lib.ro) flash('error', t('읽기 전용 저장소라 옮길 수 없습니다.'));
}
