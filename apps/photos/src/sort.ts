// The sorting, in piles: the photos that wait to be put away; those that were put away and do not fit where they are, for the
// folders are held to the policy again and again, as a mailbox's rules are run over the mail that is in it; the files that are one
// and the same; and, asked for from its menu, a folder sorted again. Photos stand together by where they would go — or, without a folder, by
// being of a kind — in each group the ones that go are the picked ones, all until some are taken out, and one press is for all of them.
// It is a round that goes on: what the person says counts at once, so what is said of the others follows it, and the files stay where
// they are until the disk is brought to what was decided (`apply`). Once nothing is plainly out of place, the doubtful ones are next.

import { act, button, choice, dialog, empty, flash, go, h, help, link, main, menuButton, moment, num, onMenu, replace, section, sectionHead, tag, title, toggle } from '/auth/static/site.js';
import type { AppContext, Child, MenuSection } from '/auth/static/site.js';
import { toTrash } from '/apps/site/shared/1/explorer.js';
import { remove, take } from '/apps/site/shared/1/take.js';
import { blockOf } from '/apps/site/shared/1/blocks.js';
import type { Flow } from '/apps/site/shared/1/blocks.js';
import { reads } from '/apps/site/shared/1/conditions.js';
import { kitOf, ruleWords } from './kit';
import type { Tables } from './kit';
import { t } from './i18n';
import { bookish, cell, filesOf, folderName, hand, head, menuOf, openPhoto, pageOf, pathOf, percent, photos, pickFolder, within } from './lib';
import type { Held, Library, Photo, To } from './lib';
import { helping } from './look';
import { bring } from './put';
import { same } from './same';
import { nodeOf, zipOf } from './tree';
import { because, plainly } from './why';

/** `from`: they are in this folder, which has less of them; `n`: how many there are, `ids` all of them, when not all are here as `photos`.
 * `kind`: with a folder; of a kind, without one (`near`: the folders nearest to them all the same, `hint`: how a new one may begin); with one
 * that is hardly one (`weak`), or that a rule puts out (`loose`); and those of which nothing is known. */
interface Group { kind: 'folder' | 'kin' | 'weak' | 'none' | 'astray' | 'put'; folder: string | null; from?: string; new: boolean; n?: number; ids?: number[]; photos: Photo[]; loose?: boolean; hint?: string;
                  near?: { folder: string; score: number; new: boolean; loose: boolean }[]; /** What was asked of this folder: how much it has of its own photos. */ enough?: number }
/** A group as it stands on the page: what is left of it, and whether the person is picking in it. */
interface Stand { g: Group; el: HTMLElement; left: () => number[]; busy: () => boolean }
interface Suggested { total: number; offset: number; round?: number; stay?: number; pairs?: number; groups: Group[]; plainly?: number; enough?: [number, number]; sure: { score: number; share: number; right: number } | null; unseen: number;
                      counts?: Record<'sure' | 'maybe' | 'kin' | 'weak' | 'none' | 'later', number>; /** Of the last answers to what was doubtful: 1 where the photo went. */ answers?: number[] }
type Pile = 'new' | 'astray' | 'same' | 'folder' | 'put';
const DIRECT = 400;  // photos that wait: of more the site's worker says where they go (portal/photorules.py)
const YES = 'M5 12.5l4.5 4.5L19 7', STAY = 'M12 21s-6.5-6-6.5-11a6.5 6.5 0 0 1 13 0c0 5-6.5 11-6.5 11M12 7.5a2.5 2.5 0 1 0 0 5a2.5 2.5 0 1 0 0-5', OTHER = 'M3 7h6l2 2h10v9H3zM10 13.5h6M13.5 11l2.5 2.5-2.5 2.5';
const FEW = 24;  // photos of a group shown at first

export async function sort(id: string, ctx: AppContext): Promise<void> {
  within(ctx);
  let lib: Library = await photos.get(`/${id}`);
  const { tables, policy: flow } = await photos.get(`/${id}/policy`) as { tables: Tables; policy: Flow }, kit = kitOf(() => lib, tables);
  const page = h('div', { class: 'sort-page' }), top = h('div'), help_ = h('div'), piles = h('div', { class: 'sort-piles' });
  const asked = new URLSearchParams(location.search), folder = asked.get('folder');
  const doubtful = (): boolean => lib.piles.astray + lib.piles.less > 0;
  /** The pile that is the one to see to, when none is asked for. */
  const first = (): Pile => (bookish(lib) ? 'same' : lib.waiting || !doubtful() ? 'new' : 'astray');
  let pile: Pile = folder !== null ? 'folder' : bookish(lib) ? 'same' : (['new', 'astray', 'same', 'put'] as const).find(x => x === asked.get('of')) ?? first();
  let less = false;  // the doubtful ones: what was plainly out of place has been seen to
  let inside = folder !== null && !!nodeOf(lib, folder)?.kids.some(k => !zipOf(k.path)), from = 0, soon = 0, turn = 0, standing: Stand[] = [];
  const bar = h('div', { class: 'put-bar', role: 'status', hidden: true });
  const groups = h('div'), count = h('div'), state = h('p', { class: 'small muted sort-state', role: 'status' });
  title(`${t('정리')} · ${lib.name}`);
  replace(main(), top, help_, piles, page, bar);

  const words = (label: string, n: number): Child => [label, n > 0 && h('span', { class: 'badge' }, num(n))];
  /** What was decided is on the disk, or is not decided any more: its pile is there no longer, and the page is another's — all of it, its tab and
   * its address too. True when it was so. */
  function left(): boolean {
    if (lib.put || pile !== 'put') return false;
    pile = first(); from = 0;
    history.replaceState(history.state, '', `${pageOf(id, 'sort')}?of=${pile}`);
    return true;
  }
  function drawPiles(): void {
    drawBar();
    replace(piles, choice([...(bookish(lib) ? [] : [['new', words(t('새 사진'), lib.waiting)], ['astray', words(t('자리가 맞지 않는 사진'), lib.piles.astray || lib.piles.less)]] as [string, Child][]), ['same', words(t('똑같은 사진'), lib.piles.same)],
      ...(lib.put ? [['put', words(t('정한 것'), lib.put)] as [string, Child]] : []), ...(folder !== null ? [['folder', folderName(folder)] as [string, Child]] : [])],
      pile, v => { pile = v as Pile; from = 0; ctx.move(`${pageOf(id, 'sort')}?${new URLSearchParams(pile === 'folder' ? { folder: folder! } : { of: pile })}`); void act(null, draw); }, { 'data-row': 'sort-pile' }));
  }
  /** Looked at again while the worker goes on: what it finds gathers here. */
  const later = (): void => { window.clearTimeout(soon); if (lib.working) soon = window.setTimeout(() => { if (page.isConnected) void draw(); }, 5000); };

  const asks = (): Promise<Suggested> => photos.get(`/${id}/suggest?${new URLSearchParams({ offset: String(from), ...(pile === 'astray' ? { of: 'astray', ...(less ? { level: 'less' } : {}) } : pile === 'folder' ? { of: 'folder', folder: folder!, ...(inside ? { inside: '1' } : {}) } : {}) })}`);
  /** When what is said of the photos that are put away was worked out, and what came since. */
  function drawState(h_: Held, working: boolean): void {
    replace(state, pile === 'astray' && [working ? t('폴더에 든 사진이 바뀌어 제안을 다시 매기는 중입니다.') : [h_.at !== null && t('제안을 매긴 때: {when}', { when: moment(new Date(h_.at * 1000)) }), h_.stirred > 0 && ` · ${t('그 뒤 바뀐 폴더 {n}곳과 관계된 사진은 다시 매겼고, 나머지도 곧 다시 매깁니다', { n: num(h_.stirred) })}`], ' ',
      !working && button(t('모두 다시 매기기'), async () => { await photos.post(`/${id}/look-again`, { all: true }); drawState(h_, true); void freshen(); }, 'link')]);
  }
  /** What is suggested goes by what is in the folders: the groups are asked for anew. One that is what it was stays as it stands,
   * and so does one the person is picking in; for those put away, once the worker has held them to the policy again. */
  async function freshen(): Promise<void> {
    const mine = ++turn, now = (): boolean => mine === turn && page.isConnected;
    try {
      let had: { n: number; open: boolean } | null = null;
      if (pile === 'astray' || lib.waiting > DIRECT) for (let pause = 800; ; pause = Math.min(pause * 1.4, 8000)) {
        const x = await photos.get(`/${id}/now`) as { working: boolean; held: Held; asked: { n: number; open: boolean } };
        if (!now()) return;
        drawState(x.held, x.working);
        if (!x.working) break;
        // the new ones are told of as the policy is asked of them: the worker may be at the rest of a large library for days
        if (pile === 'new' && had && (x.asked.n - had.n > Math.max(100, had.n / 4) || (had.open && !x.asked.open))) { had = x.asked; if (!await told()) return; }
        had ??= x.asked; had.open ||= x.asked.open;
        await new Promise(done => window.setTimeout(done, pause));
        if (!now()) return;
      }
      await told();
    } catch { /* what stands there is good until the next time */ }

    /** The groups as they are now. False: the page is another's by now, or was drawn anew. */
    async function told(): Promise<boolean> {
      const next: Library = await photos.get(`/${id}`), d = pile === 'same' || pile === 'put' ? null : await asks();
      if (!now()) return false;
      lib = next;
      if (left()) { await draw(); return false; }
      replace(top, head(lib));
      drawPiles();
      if (!d) return true;
      const key = (g: Group): string => JSON.stringify([g.kind, g.from ?? null, g.folder, g.kind === 'kin' && g.ids![0]]), found = new Map(d.groups.map(g => [key(g), g]));
      standing = standing.flatMap(x => {
        const g = found.get(key(x.g)), ids = new Set(x.left()), now_ = g && idsOf(g);
        found.delete(key(x.g));
        if (x.busy() || (now_ && now_.length === ids.size && now_.every(i => ids.has(i)))) return [x];
        if (!g) { x.el.remove(); return []; }
        const y = group(g);
        x.el.replaceWith(y.el);
        return [y];
      });
      for (const g of found.values()) { const y = group(g); standing.push(y); groups.append(y.el); }
      if (!standing.length) { await draw(); return false; }
      drawCount(d);
      return true;
    }
  }
  let left_ = 0;
  const back = (): void => { if (!page.isConnected) { document.removeEventListener('visibilitychange', back); return; } if (document.hidden) left_ = Date.now(); else if (left_ && Date.now() - left_ > 3000 && standing.length) void freshen(); };
  document.addEventListener('visibilitychange', back);

  /** What was decided and is not on the disk yet, and the press that brings it there. */
  function drawBar(): void {
    bar.hidden = !lib.put || lib.ro;
    if (!bar.hidden) replace(bar, h('p', null, h('strong', null, t('정한 사진 {n}장', { n: num(lib.put) })), ' ', h('span', { class: 'small muted' }, t('파일은 아직 있던 자리에 있습니다.'))),
      h('span', { class: 'actions' }, pile !== 'put' && button(t('보기'), () => { pile = 'put'; ctx.move(`${pageOf(id, 'sort')}?of=put`); return draw(); }, 'link'), button(t('디스크에 반영'), apply)));
  }
  async function apply(): Promise<void> {
    const all = lib.put;
    await act(null, () => bring(id, draw, n => replace(bar, h('p', null, t('옮기는 중… {n} / {all}', { n: num(n), all: num(all) })))));
  }

  async function draw(): Promise<void> {
    less = less && !lib.piles.astray;
    const was = pile;
    turn++; standing = [];
    lib = await photos.get(`/${id}`);
    if (pile !== was) return;  // another was asked for meanwhile, and is drawn by who asked
    left();
    const mine = pile;
    replace(top, head(lib));
    replace(help_, helping(lib, () => void draw()));
    drawPiles();
    if (pile === 'same') { const el = await same(lib, draw); if (pile === mine) replace(page, section('', el)); if (!el.querySelector('.same-set')) later(); return; }
    const held = lib.piles.judge > lib.piles.judged && h('p', { class: 'small muted', role: 'status' }, t('제자리에 있는지 견주어 본 사진 {n} / {all}', { n: num(lib.piles.judged) === '-' ? 0 : num(lib.piles.judged), all: num(lib.piles.judge) }));
    if (pile === 'new' && !lib.waiting) {
      replace(page, section('', empty(lib.working ? t('사진을 읽는 중입니다. 정리할 것이 있으면 여기에 모입니다.') : t('정리를 기다리는 새 사진이 없습니다.')),
        h('p', { class: 'small muted' }, t('새 사진이 들어오는 폴더: {folders}', { folders: lib.inbox.length > 4 ? t('폴더 {n}곳', { n: lib.inbox.length }) : lib.inbox.map(folderName).join(', ') || '-' }), ' ', link(`${pageOf(id, 'policy')}#folders`, t('바꾸기')))));
      later();
      return;
    }
    if (pile === 'put') { await drawPut(); return; }
    less = pile === 'astray' && !lib.piles.astray && lib.piles.less > 0;
    if (pile === 'astray' && !doubtful()) {
      replace(page, section('', empty(lib.working && held ? t('폴더마다 든 사진을 정책에 다시 견주는 중입니다. 맞지 않는 것이 있으면 여기에 모입니다.') : t('자리가 맞지 않는 사진이 없습니다.')), held));
      later();
      return;
    }
    const d = await asks();
    if (pile !== mine) return;
    standing = d.groups.map(group);
    replace(groups, standing.map(x => x.el));
    drawState(lib.held, lib.working);
    drawCount(d);
    replace(page, count, state, groups,
      pile === 'folder' && !d.groups.length && section('', empty(t('옮길 사진이 없습니다. 모두 지금 자리가 맞습니다.')), h('p', { class: 'small muted' }, t('안의 폴더로 나누려면 정책에서 넣을 폴더를 "지금 있는 폴더 안의…" 로 정하세요.'), ' ', link(pageOf(id, 'policy'), t('정책으로')))),
      h('p', { class: 'folds-more' }, pile !== 'new' && from > 0 && button(t('처음부터'), () => { from = 0; return draw(); }, 'link'),
        (pile === 'folder' ? d.offset + (d.round ?? 0) < d.total : d.offset < (d.pairs ?? 0)) && button(t('다음 사진들'), () => { from = pile === 'folder' ? d.offset + (d.round ?? 0) : d.offset; window.scrollTo(0, 0); return draw(); }, 'secondary')));
    if (lib.working && (pile === 'astray' || lib.waiting > DIRECT)) void freshen();
  }
  /** What was decided, from where to where, to be looked over before the disk has it. */
  async function drawPut(): Promise<void> {
    const d = await photos.get(`/${id}/decided`) as { total: number; groups: Group[] };
    if (pile !== 'put') return;
    standing = d.groups.map(group);
    replace(groups, standing.map(x => x.el));
    replace(page, h('div', { class: 'sort-head' }, h('p', null, t('정한 사진 {n}장', { n: num(d.total) })), !lib.ro && d.total > 0 && button(t('모두 정하기 전으로'), () => act(null, async () => { await photos.post(`/${id}/decide`, { all: true }); await draw(); }), 'link')), groups);
  }
  /** How many there are, and what can be done with all that are sure. */
  function drawCount(d: Suggested): void {
    const held = lib.piles.judge > lib.piles.judged && h('p', { class: 'small muted', role: 'status' }, t('제자리에 있는지 견주어 본 사진 {n} / {all}', { n: num(lib.piles.judged) === '-' ? 0 : num(lib.piles.judged), all: num(lib.piles.judge) }));
    const c = d.counts, went = (d.answers ?? []).reduce((a, b) => a + b, 0);
    const parts = c && ([[c.sure, t('확실')], [c.maybe, t('제안')], [c.kin, t('새 묶음')], [c.weak, t('어렴풋함')], [c.none, t('모름')]] as const).filter(([n]) => n > 0);
    replace(count, pile === 'new' ? h('div', { class: 'sort-head' }, h('p', null, t('정리할 사진 {n}장', { n: num(d.total) }), parts && h('span', { class: 'muted' }, ` · ${parts.map(([n, w]) => `${w} ${num(n)}`).join(' · ')}`), ' ', help(t('정한 것은 그 자리에서 나머지의 근거가 됩니다. 몇 장을 정하면 닮은 사진의 제안이 달라지므로, 위에서부터 정해 내려가면 모르는 사진이 줄어듭니다.'))),
        !lib.ro && c!.sure > 1 && button(t('확실한 것 {n}장 모두 정하기', { n: num(c!.sure) }), () => act(null, async () => { const r = await photos.post(`/${id}/decide`, { sure: true }); flash('ok', t('사진 {n}장을 정했습니다.', { n: num(r.n) })); await draw(); })),
        d.sure && c!.sure > 0 && h('span', { class: 'small muted' }, t('이미 정리한 사진으로 재 보면 확실한 것은 {right} 맞습니다.', { right: percent(d.sure.right) })),
        c!.later > 0 && h('p', { class: 'small muted' }, t('{n}장은 아직 정책으로 살펴보는 중입니다. 살펴보는 대로 여기에 나옵니다.', { n: num(c!.later) })))
      : less ? h('div', { class: 'sort-head' }, h('p', null, t('뚜렷하게 어긋난 사진은 없습니다. 다음으로 의심스러운 사진 {n}장입니다.', { n: num(d.total) }), ' ', help(t('정책으로는 다른 폴더가 앞서지만 차이가 크지 않은 사진입니다. 차이가 큰 것부터 나오고, 한 번 답한 사진은 다시 묻지 않습니다.'))),
          (d.answers ?? []).length >= 5 && h('p', { class: 'small muted' }, t('최근에 답한 {of}장 가운데 {n}장이 다른 폴더로 갔습니다.', { of: d.answers!.length, n: went }), went * 10 <= d.answers!.length && ` ${t('여기서 그만두어도 됩니다.')}`), held)
      : pile === 'astray' ? h('div', { class: 'sort-head' }, h('p', null, t('다른 폴더가 더 맞는 사진 {n}장', { n: num(d.total) }), ' ', help([h('span', null, t('폴더에 든 사진을 한 장씩 빼고, 정책의 규칙으로 모든 폴더에 점수를 매깁니다.'), ' ', plainly(d.plainly!, ...d.enough!)), h('br'), h('span', null, t('폴더에 사진이 들어오거나 나가면 관계된 사진부터 바로, 나머지는 이어서 다시 매깁니다. 지금 폴더가 맞다고 한 사진은 다시 묻지 않습니다.'))])), held)
      : h('div', { class: 'sort-head' }, h('p', null, t('{folder} 의 사진 {n}장을 다시 정리합니다', { folder: folderName(folder!), n: num(d.total) }), d.stay ? h('span', { class: 'muted' }, ` · ${t('{n}장은 지금 자리가 맞습니다', { n: num(d.stay) })}`) : null),
          toggle(t('이 폴더 안의 폴더로만'), inside, async on => { inside = on; from = 0; await draw(); }), link(`${pageOf(id)}?${new URLSearchParams({ folder: folder! })}`, t('폴더 보기'))),
      d.unseen > 0 && lib.looks.ready && h('p', { class: 'small muted' }, t('{n}장은 아직 모습을 살펴보기 전이라 다른 규칙으로만 제안했습니다.', { n: num(d.unseen) })));
  }
  const idsOf = (g: Group): number[] => g.ids ?? g.photos.map(p => p.id);
  /** The rules that put a folder out of the policy's choice. */
  const musts = (): string => flow.blocks.flatMap(b => (b.kind === 'weigh' ? b.rules.filter((r: { on: boolean; how: string }) => r.on && r.how === 'must').map((r: Parameters<typeof ruleWords>[1]) => ruleWords(tables, r)) : [])).join(', ');
  /** Why a folder: what was weighed for it, or — it was named outright — what the photo was asked before it came there. */
  const whys = (p: Photo, to: To): string[] => [...new Set(to.why.filter(([, , how]) => how > 0.1).map(([id, i]) => {
    const b = blockOf(flow, id);
    if (b?.kind === 'weigh') return b.rules[i] && ruleWords(tables, b.rules[i]);
    const way = p.way ?? [], last = way.slice(0, way.findIndex(([x]) => x === id)).filter(([, e]) => e === 'yes').at(-1), ask = last && blockOf(flow, last[0]);
    return ask?.kind === 'ask' ? reads(kit, ask.if.of[0]) : t('정책에서 정한 폴더');
  }))].filter((x): x is string => !!x);
  const why = (p: Photo, to: To): string => whys(p, to).join(', ');
  /** By what a group was put together: the rules that spoke for its folder the most often, and how much it and the one they are in have. */
  function by(g: Group): Child {
    const some = g.photos.filter(p => p.to?.[0]), n = new Map<string, number>(), mean = (of: (p: Photo) => number): string => percent(some.reduce((sum, p) => sum + of(p), 0) / some.length);
    if (g.kind === 'kin') return h('p', { class: 'small muted sort-by' }, t('정책으로는 맞는 폴더가 없어, 서로 닮았고 가까운 때에 찍은 것끼리 모았습니다.'), !lib.ro && g.near!.length > 0 && [' ', t('그나마 가까운 폴더:'), ' ', g.near!.map(x => h('button', { type: 'button', class: 'chip', title: x.loose ? t('정책의 꼭 맞아야 하는 규칙에 걸립니다: {rules}', { rules: musts() }) : '', onclick: () => void sendAll(g, x.folder) }, folderName(x.folder), ' ', percent(x.score)))]);
    if (g.kind === 'none') return h('p', { class: 'small muted sort-by' }, t('정책으로 맞는 폴더가 없고, 비슷한 사진도 없거나 아직 모습을 살펴보지 않은 사진입니다.'));
    if (g.loose) return h('p', { class: 'small muted sort-by' }, t('비슷한 사진은 이 폴더에 있지만, 정책의 꼭 맞아야 하는 규칙에 걸립니다: {rules}', { rules: musts() }), ' ', link(pageOf(id, 'policy'), t('정책으로')));
    if (g.folder === null || !some.length) return null;
    for (const p of some) for (const w of whys(p, p.to![0])) n.set(w, (n.get(w) ?? 0) + 1);
    const rules = [...n].sort((a, b) => b[1] - a[1]).slice(0, 2).map(x => x[0]).join(', ');
    return h('p', { class: 'small muted sort-by' }, rules && `${t('기준: {rules}', { rules })} · `, g.from !== undefined ? t('이 폴더 {a}, 지금 폴더 {b}', { a: mean(p => p.to![0].score), b: mean(p => p.here ?? 0) }) : t('점수 {a}', { a: mean(p => p.to![0].score) }), ' ',
      button(t('근거 보기'), () => because(lib, tables, flow, some[0], g.folder!), 'link'));
  }

  /** Of a group with no folder of its own, all that are picked go to one the person pressed. */
  const sendAll = (g: Group, to: string): Promise<unknown> | undefined => sends.get(g)?.(to);
  const sends = new WeakMap<Group, (to: string) => Promise<unknown>>();

  function group(g: Group): Stand {
    // those the person turned: taken out where all come picked, picked where none does (what was decided)
    const turned = new Set<number>(), list = h('ul', { class: 'shots small-shots' }), head_ = h('div'), again = pile === 'astray' || pile === 'folder', put = g.kind === 'put';
    let ids = idsOf(g), here = [...g.photos], shown = 0;
    const going = (): number[] => (put && !turned.size ? ids : ids.filter(i => turned.has(i) === put));
    /** Whom a menu opened on a photo is for: once the person has begun to pick all that stand as it does, else it alone. */
    const along = (p: Photo): number[] => (turned.size && (!put || turned.has(p.id)) ? ids.filter(i => turned.has(i) === turned.has(p.id)) : [p.id]);
    /** Photos of the group are to go somewhere, and the rest of it stays as it is. Where the person says another folder than the policy, that is right from then on. */
    const send = (some: number[], to: string): Promise<unknown> => act(null, async () => {
      for (let i = 0; i < some.length; i += 1000) await photos.post(`/${id}/decide`, { moves: some.slice(i, i + 1000).map(x => ({ id: x, to, ...(to !== g.folder ? { own: true } : {}) })) });
      flash('ok', t('사진 {n}장의 자리를 정했습니다: {folder}', { n: num(some.length), folder: folderName(to) }), { label: t('되돌리기'), run: () => void act(null, async () => { await photos.post(`/${id}/decide`, put ? { moves: some.map(x => ({ id: x, to: g.folder, own: true })) } : { photos: some }); await draw(); }) });
      if (put) { await draw(); return; }  // it stands with those that go where it goes now
      gone(some);
      if (standing.length) void freshen(); else void draw();
    });
    sends.set(g, to => send(going(), to));
    const gone = (some: number[]): void => {
      const went = new Set(some);
      ids = ids.filter(i => !went.has(i)); here = here.filter(p => !went.has(p.id));
      for (const i of some) turned.delete(i);
      for (const el of [...list.children]) if (went.has(Number((el as HTMLElement).dataset.photo))) { el.remove(); shown--; }
      if (here.length) { fill(); drawHead(); return; }
      el.remove();
      standing = standing.filter(x => x.el !== el);
      if (!standing.length || ids.length) void draw();
    };
    /** They are where they belong, whatever the policy says. */
    const right = (some: number[]): Promise<unknown> => act(null, async () => {
      await photos.post(`/${id}/right`, { photos: some });
      flash('ok', t('사진 {n}장은 지금 폴더가 맞습니다. 다시 묻지 않습니다.', { n: num(some.length) }), { label: t('되돌리기'), run: () => void act(null, async () => { await photos.post(`/${id}/right`, { photos: some, right: false }); await draw(); }) });
      gone(some);
    });
    /** Not decided any more. */
    const undecide = (some: number[]): Promise<unknown> => act(null, async () => { await photos.post(`/${id}/decide`, { photos: some }); lib.put -= some.length; if (left()) { await draw(); return; } gone(some); drawPiles(); });
    const elsewhere = async (some: number[], now = g.folder ?? g.hint ?? ''): Promise<void> => { const f = await pickFolder(lib, t('옮길 폴더'), { now, make: true, ok: t('정하기') }); if (f !== null) await send(some, f); };
    /** What can be done with several at once: where the policy would have them, the one the most of them go to first, and what any may be told. */
    const several = (some: number[], title: string): MenuSection => {
      const these = new Set(some), to = new Map<string, { n: number; sum: number; new: boolean }>();
      if (!put) for (const p of here) if (these.has(p.id)) for (const x of p.to ?? []) { const was = to.get(x.folder) ?? { n: 0, sum: 0, new: x.new }; to.set(x.folder, { n: was.n + 1, sum: was.sum + x.score, new: x.new }); }
      const own = (f: string): number => Number(f === g.folder), ways = [...to].sort(([a, x], [b, y]) => own(b) - own(a) || y.n - x.n || y.sum - x.sum).slice(0, 5);
      return { title, items: [...ways.map(([f, x]) => ({ label: folderName(f), detail: [x.new ? t('새 폴더') : percent(x.sum / x.n), x.n < some.length && t('{n}장에 제안', { n: num(x.n) })].filter(Boolean).join(' · '), run: () => void send(some, f) })),
        { label: t('다른 폴더…'), run: () => void elsewhere(some) }, ...(again ? [{ label: t('지금 폴더가 맞음'), run: () => void right(some) }] : []), ...(put ? [{ label: t('정하기 전으로'), run: () => void undecide(some) }] : [])] };
    };
    const targets = (p: Photo): MenuSection[] => (along(p).length > 1 ? menuFor(p, along(p)) : menuOf(lib, here, p, { large: () => large(p), drop: () => drop([p]), own: [
      { title: !put && ids.length > 1 && !turned.size ? t('이 사진만') : t('어디로'), items: put ? [{ label: t('다른 폴더…'), run: () => void elsewhere([p.id]) }, { label: t('정하기 전으로'), run: () => void undecide([p.id]) }]
        : [...(p.to ?? []).map(to => ({ label: folderName(to.folder), detail: to.new ? t('새 폴더') : [percent(to.score), why(p, to)].filter(Boolean).join(' · '), run: () => void send([p.id], to.folder) })),
          { label: t('다른 폴더…'), run: () => void elsewhere([p.id]) }, ...(again ? [{ label: t('지금 폴더가 맞음'), detail: folderName(p.folder), run: () => void right([p.id]) }] : [])] },
      ...(put ? [] : [{ items: [...(p.to?.length ? [{ label: t('근거 보기'), detail: folderName(p.to[0].folder), run: () => void because(lib, tables, flow, p, p.to![0].folder) }] : []), { label: t('어떻게 여기로 왔나'), run: () => go(`${pageOf(id, 'policy')}?photo=${p.id}`) }] }]),
      ...(!put && !lib.ro && !turned.size && ids.length > 1 ? [several(ids, t('고른 {n}장 모두', { n: num(ids.length) }))] : [])] }));
    /** Of several that were picked: for all of them, as among the photos (browse.ts). */
    const menuFor = (p: Photo, some: number[]): MenuSection[] => {
      const these = new Set(some), all = here.filter(x => these.has(x.id)), n = { n: num(some.length) };
      return [{ items: [{ label: t('크게 보기'), run: () => large(p) }] }, several(some, !put && turned.has(p.id) ? t('뺀 {n}장', n) : t('{n}장 고름', n)),
        ...(all.length === some.length ? [{ items: [{ label: t('내려받기'), detail: 'zip', run: () => take(filesOf(lib), all.map(x => pathOf(lib, x)), true) }, { label: t('지우기…'), danger: true, detail: '.trash', run: () => drop(all) }] }] : [])];
    };
    /** Those that are not worth a folder. */
    const drop = async (some: Photo[]): Promise<void> => {
      if (await dialog(some.length === 1 ? t('지우기') : t('{n}장 지우기', { n: num(some.length) }), h('p', null, toTrash(some.map(p => ({ name: p.name, path: p.name, kind: 'file' })), lib.name, '.trash')), { ok: t('지우기'), danger: true })) await act(null, async () => { await remove(filesOf(lib), some.map(p => pathOf(lib, p))); gone(some.map(p => p.id)); });
    };
    /** As large as the window, with what can be said of it there: one goes from photo to photo and answers. */
    const large = (p: Photo): void => {
      const of = (y: { path: string }): Photo | undefined => here.find(x => pathOf(lib, x) === y.path);
      const one = (run: (x: Photo) => unknown) => (y: { path: string }, shut: () => void, next: () => void): void => { const x = of(y); if (x) { if (here.length > 1) next(); else shut(); void run(x); } };
      openPhoto(lib, here, p, lib.ro || put ? [] : [
        ...(g.folder !== null ? [{ sign: YES, label: t('{folder} 로', { folder: folderName(g.folder) }), key: 'y', run: one(x => send([x.id], g.folder!)) }] : []),
        ...(again ? [{ sign: STAY, label: t('지금 폴더가 맞음'), key: 'c', run: one(x => right([x.id])) }] : []),
        { sign: OTHER, label: t('다른 폴더…'), key: 'm', run: (y, shut) => { const x = of(y); shut(); if (x) void elsewhere([x.id]); } }]);
    };
    function drawHead(): void {
      const n = going().length, to = g.folder, name: Child = put || g.from !== undefined ? [h('span', { class: 'muted' }, folderName(g.from!), ' → '), folderName(to!)]
        : g.kind === 'kin' ? t('서로 닮은 사진') : g.kind === 'none' ? t('아직 알 수 없는 사진') : g.kind === 'weak' ? [folderName(to!), ' ', h('span', { class: 'muted' }, '?')] : folderName(to!);
      replace(head_, sectionHead({ name: [name, g.new && [' ', tag(t('새 폴더'))]], n: Math.max(ids.length, (g.n ?? 0) - idsOf(g).length + ids.length),
        tools: !lib.ro && (put ? [button(turned.size ? t('{n}장 정하기 전으로', { n: num(n) }) : t('정하기 전으로'), () => undecide(going()), 'secondary'), turned.size > 0 && button(t('다른 폴더로…'), () => elsewhere(going()), 'secondary')] : [to !== null && n > 0 && button(t('{n}장 이 폴더로', { n: num(n) }), () => send(going(), to), g.kind === 'weak' ? 'secondary' : ''),
          again && n > 0 && button(t('지금 폴더가 맞음'), () => right(going()), 'secondary'),
          n > 0 && button(g.kind === 'kin' ? t('{n}장 새 폴더로…', { n: num(n) }) : t('다른 폴더로…'), () => elsewhere(going()), g.kind === 'kin' ? '' : 'secondary'),
          button(turned.size ? t('모두 고르기') : t('모두 빼기'), () => { if (turned.size) turned.clear(); else for (const i of ids) turned.add(i); show(); drawHead(); }, 'link')]) }));
    }
    const show = lib.ro ? () => undefined : hand(list, { all: !put, begun: () => turned.size > 0, picked: () => (put && !turned.size ? [] : going()), pick: now => { for (const p of here) if (now.has(p.id) === put) turned.add(p.id); else turned.delete(p.id); drawHead(); } });
    function fill(most = Math.max(FEW, shown)): void {
      const have = new Set([...list.children].map(x => Number((x as HTMLElement).dataset.photo)));
      for (const p of here.slice(0, most)) if (!have.has(p.id)) {
        const x = cell(id, p, { open: large, pick: !lib.ro, picked: turned.has(p.id) === put, marks: [p.sure && g.kind === 'folder' && h('span', { class: 'shot-sure', title: t('확실한 제안') }, t('확실')), menuButton(() => targets(p), t('{name} 의 메뉴', { name: p.name }))] });
        list.append(onMenu(x, () => targets(p)));
      }
      shown = Math.min(most, here.length);
      show();
      const more = here.length - shown, after = ids.length - here.length;
      rest.hidden = more <= 0 && after <= 0;
      replace(rest, more > 0 ? button(t('{n}장 더', { n: num(more) }), () => fill(shown + 10 * FEW), 'link') : after > 0 && h('span', { class: 'small muted' }, t('이 밖에 {n}장도 함께 정해집니다.', { n: num(after) })));
    }
    const rest = h('p', { class: 'folds-more' });
    const el = h('section', { class: 'card section sort-group', 'data-folder': g.folder ?? '', 'data-from': g.from ?? null, 'data-kind': g.kind }, head_, by(g), list, rest);
    drawHead();
    fill();
    return { g, el, left: () => ids, busy: () => turned.size > 0 };
  }
  await draw();
  if (lib.ro) flash('error', t('읽기 전용 저장소라 옮길 수 없습니다.'));
}
