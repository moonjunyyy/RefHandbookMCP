// The policy of a library, as a flow the person puts together (web/shared/1/blocks.ts draws it and fills it in; what the blocks, the
// rules and the conditions can be is the service's, portal/photorules.py). While it is changed it is counted on the photos already
// put away, a photo that waits can be followed down it, and nothing is kept until the person keeps it.

import { act, ApiError, button, dialog, flash, go, h, help, keys, main, message, moment, num, onMenu, replace, section, tag, title } from '/auth/static/site.js';
import type { AppContext, Json } from '/auth/static/site.js';
import { editor } from '/apps/site/shared/1/blocks.js';
import type { Block, Tried } from '/apps/site/shared/1/blocks.js';
import { t } from './i18n';
import { folders } from './folders';
import { kitOf } from './kit';
import { names } from './names';
import { bookish, folderName, head, openPhoto, pageOf, percent, photos, thumb } from './lib';
import type { Library, Photo, To } from './lib';

interface Trial { n: number; first?: number; shown?: number; fresh?: { first: number; shown: number }; sure?: { score: number; share: number; right: number } | null;
                  arrows?: Record<string, number>; blocks?: Record<string, [number, number]> }
const PAUSE = 450;  // ms of quiet before a change is counted
interface Went { id: number; to: To[]; way: [string, string][]; got: Record<string, string> }

export async function policy(id: string, ctx: AppContext): Promise<void> {
  let lib: Library = await photos.get(`/${id}`);
  const d = await photos.get(`/${id}/policy`);
  let kept = JSON.stringify(d.policy), trial: Trial = d.trial, before: Trial | null = null;
  let waiting: Photo[] = [], followed: number | null = Number(new URLSearchParams(location.search).get('photo')) || null, went: Went | null = null;
  const said = h('div', { class: 'trial', 'aria-live': 'polite' }), bar = h('div', { class: 'policy-bar' }), strip = h('div', { class: 'policy-strip' });

  const flow = editor({
    kit: kitOf(() => lib, d.tables), flow: d.policy, counted: () => trial, way: () => (went && went.id === followed ? went.way : null), changed: () => count(), drawn: () => { drawBar(); drawTrial(); drawStrip(); }, tried,
    note: b => { const x = trial.blocks?.[b.id]; return b.kind !== 'ask' && b.kind !== 'make' && x && trial.n ? t('{share} 를 정하고 {right} 맞음', { share: percent(x[0] / trial.n), right: percent(x[1] / x[0]) }) : ''; },
    mark: b => (b.kind === 'weigh' && Number(b.level) > 0 ? ` (<${percent(Number(b.level))})` : ''),
    foot: () => [h('h3', null, t('얼마나 맞는지')), said],
  });
  const dirty = (): boolean => JSON.stringify(flow.flow()) !== kept;

  async function keep(b: HTMLButtonElement | null): Promise<void> {
    const no = flow.lacking();
    if (no) { flash('error', no); return; }
    await act(b, async () => {
      try { await photos.patch(`/${id}`, { policy: flow.flow() }); } catch (e) {
        if (e instanceof ApiError && e.code.startsWith('block:')) flow.refuse(e.code.slice(6), true);
        throw e;
      }
      const now = (await photos.get(`/${id}/policy`)).policy;
      kept = JSON.stringify(now); before = null;
      flow.set(now, true); count();
      flash('ok', t('저장했습니다. 이제 정리에서 이대로 제안합니다.'), { label: t('정리로'), run: () => go(pageOf(id, 'sort')) });
    });
  }

  // ── how it does ──
  let turn = 0, soon = 0;
  function count(now = false): void {
    window.clearTimeout(soon);
    said.classList.add('counting');
    soon = window.setTimeout(async () => {
      const mine = ++turn;
      if (!flow.whole()) { said.classList.remove('counting'); return; }  // a block is still being filled in
      try {
        const r = await photos.post(`/${id}/try`, { policy: flow.flow(), photos: waiting.map(p => p.id) });
        if (mine !== turn) return;
        if (dirty()) before ??= trial; else before = null;
        trial = r.trial;
        for (const x of r.went as Went[]) { const p = waiting.find(y => y.id === x.id); if (p) { p.to = x.to; p.way = x.way; p.got = x.got; } }
        follow(followed);
      } catch (e) {
        if (mine !== turn) return;
        if (e instanceof ApiError && e.code.startsWith('block:')) flow.refuse(e.code.slice(6));
        replace(said, h('p', { class: 'small bad' }, message(e)));
      } finally { if (mine === turn) said.classList.remove('counting'); }
    }, now ? 0 : PAUSE);
  }
  function drawTrial(): void {
    const bar_ = (cls: string, x: number): HTMLElement => { const b = h('span', { class: `trial-${cls}` }); b.style.width = percent(x); return b; };
    const line = (label: string, x: { first?: number; shown?: number }, was: { first?: number } | undefined, about: string): HTMLElement => {
      const by = was?.first !== undefined ? Math.round((x.first! - was.first) * 100) : 0;
      return h('div', { class: 'trial-line' }, h('span', { class: 'trial-name' }, label, help(about)),
        h('span', { class: 'trial-bar', role: 'img', 'aria-label': `${label}: ${percent(x.first!)}, ${percent(x.shown!)}` }, bar_('shown', x.shown!), bar_('first', x.first!)),
        h('span', { class: 'trial-said' }, h('b', null, percent(x.first!)), by !== 0 && h('span', { class: by > 0 ? 'up' : 'down' }, ` ${by > 0 ? '+' : '−'}${Math.abs(by)}`), h('span', { class: 'muted small' }, ` ${t('다섯 안에 {n}', { n: percent(x.shown!) })}`)));
    };
    replace(said, trial.first === undefined ? h('p', { class: 'empty muted' }, t('이미 정리한 사진이 있어야 얼마나 맞는지 잴 수 있습니다.'))
      : [line(t('첫 제안이 맞음'), trial, before ?? undefined, t('이미 정리한 사진 {n}장을 하나씩 빼서 다시 물었을 때, 지금 있는 폴더를 첫째로 제안한 비율입니다.', { n: num(trial.n) })),
         trial.fresh && line(t('그날 첫 사진일 때'), trial.fresh, before?.fresh, t('같은 날 찍은 사진을 모두 뺀 채로 물었을 때입니다. 새 일정의 사진이 처음 들어왔을 때에 가깝습니다.')),
         h('p', { class: 'small muted' }, trial.sure ? t('{share} 는 확실한 제안이고, 그 가운데 {right} 가 맞았습니다.', { share: percent(trial.sure.share), right: percent(trial.sure.right) }) : t('확실하다고 할 만한 제안은 아직 없습니다.'))]);
  }

  /** A small picture that stands for something else here is seen large as any is: pressed twice, or from its menu. */
  const seen = (p: Photo, among: Photo[], el: HTMLElement): HTMLElement => { el.addEventListener('dblclick', () => openPhoto(lib, among, p)); return onMenu(el, () => [{ title: p.name, items: [{ label: t('크게 보기'), run: () => openPhoto(lib, among, p) }] }]); };

  // ── a photo followed down it ──
  function follow(which: number | null): void {
    followed = which;
    const p = waiting.find(x => x.id === which);
    went = p?.way ? { id: p.id, to: p.to ?? [], way: p.way, got: p.got ?? {} } : null;
    flow.draw();
  }
  function drawStrip(): void {
    const p = waiting.find(x => x.id === followed), got = Object.entries(went?.got ?? {}).filter(([k, v]) => v && !/^\d/.test(k));
    strip.hidden = !waiting.length;
    replace(strip, h('span', { class: 'small muted' }, t('사진 한 장으로 따라가 보기')),
      h('ul', { class: 'plain strip' }, waiting.map(x => seen(x, waiting, h('li', null, h('button', { type: 'button', class: 'strip-one', 'aria-pressed': String(x.id === followed), title: x.name, 'aria-label': x.name, onclick: () => follow(x.id === followed ? null : x.id) }, thumb(id, x.id)))))),
      p && h('p', { class: 'small strip-said' }, h('code', null, p.name), ' → ', went?.to.length ? went.to.slice(0, 3).map((to, i) => [i > 0 && ', ', h(i ? 'span' : 'b', { class: i ? 'muted' : null }, folderName(to.folder)), to.new && [' ', tag(t('새 폴더'))]]) : h('span', { class: 'muted' }, t('제안할 폴더가 없습니다.'))),
      p && got.length > 0 && h('p', { class: 'small caught' }, got.map(([k, v]) => h('span', null, h('span', { class: 'muted' }, `${k} `), v))));
  }

  // ── a block that is being written ──
  /** Of the photos that come to it, how many it is about, and a few of them with what it caught, made or named. */
  async function tried(b: Block, gives: string[]): Promise<Tried> {
    const r = await photos.post(`/${id}/holds`, { policy: flow.flow(), block: b.id });
    if (r.wrong) return { ...r, el: null };
    const some = r.photos as (Photo & { caught: Record<string, string> })[], n = num(r.total) === '-' ? 0 : num(r.total), of = { n: num(r.of) === '-' ? 0 : num(r.of) };
    const said_ = (p: typeof some[number]): HTMLElement[] => (b.kind === 'folder' ? [h('span', null, '→ ', p.caught[''])] : gives.filter(k => p.caught[k]).map(k => h('span', null, h('span', { class: 'muted' }, `${k} `), p.caught[k])));
    return { known: r.known, el: [
      h('p', { class: 'small' }, h('b', null, t('{n}장', { n })), ' ', b.kind === 'ask' ? t('이 맞습니다 (여기 오는 {n}장 가운데)', of) : b.kind === 'make' ? t('에 값이 생깁니다 (여기 오는 {n}장 가운데)', of) : t('의 폴더가 정해집니다 (여기 오는 {n}장 가운데)', of)),
      r.near && h('p', { class: 'small muted found-near' }, t('이 글자가 있지만 그 자리(맨 앞이나 맨 끝)가 아닌 사진 {n}장:', { n: num(r.near.n) }), ' ', h('code', null, r.near.text)),
      r.cased && h('p', { class: 'small muted found-near' }, t('대소문자를 나누지 않으면 더 맞는 사진 {n}장:', { n: num(r.cased.n) }), ' ', h('code', null, r.cased.text)),
      some.length > 0 && h('ul', { class: 'plain found-some' }, some.map(p => h('li', null, seen(p, some, h('button', { type: 'button', class: 'found-one', 'aria-label': t('{name} 크게 보기', { name: p.name }), title: t('크게 보기'), onclick: () => openPhoto(lib, some, p) }, thumb(id, p.id))), h('span', null, h('code', null, p.name), h('span', { class: 'small caught' }, said_(p)))))) ] };
  }
  function drawBar(): void {
    const changed = dirty();
    replace(bar, changed && button(t('저장'), keep), flow.canBack() && button(t('되돌리기'), flow.back, 'secondary'), flow.byHand() && button(t('자동 정렬'), flow.arrange, 'secondary'), changed && h('span', { class: 'small muted', role: 'status' }, t('저장하지 않은 변경이 있습니다.')),
      !flow.flow().start && button(t('첫 블록 추가…'), b => { flow.add(b); }));
    bar.hidden = !bar.childElementCount;
  }
  async function fit(): Promise<void> {
    const r = await photos.post(`/${id}/fit`, {});
    flow.set(r.policy);
    flash('ok', t('정리해 둔 폴더에 맞춰 새로 짰습니다. 마음에 들면 저장하세요.'));
  }

  async function rename(): Promise<void> {
    const name = h('input', { type: 'text', value: lib.name, maxlength: 60 });
    if (await dialog(t('이름 바꾸기'), h('label', null, t('이름'), name), { ok: t('저장') }) && name.value.trim()) await act(null, async () => { await photos.patch(`/${id}`, { name: name.value }); lib = await photos.get(`/${id}`); drawPage(); });
  }
  async function forget(): Promise<void> {
    if (await dialog(t('사진 폴더에서 빼기'), h('p', null, t('사진과 폴더는 그대로 있습니다. 이 화면과 정책, 살펴본 결과만 지웁니다.')), { ok: t('빼기'), danger: true })) await act(null, async () => { await photos.del(`/${id}`); kept = JSON.stringify(flow.flow()); go('/photos'); });
  }
  const lately = h('ul', { class: 'plain moves' });
  async function drawMoves(): Promise<void> {
    const { moves } = await photos.get(`/${id}/moves`);
    replace(lately, moves.map((m: Json) => h('li', null, h('span', null, moment(new Date(m.at * 1000)), ' · ', t('{n}장', { n: num(m.n) }), ' → ', m.trash ? t('휴지통') : m.folders > 1 ? t('폴더 {n}곳', { n: m.folders }) : folderName(m.to)),
      m.undone ? tag(t('되돌림')) : !lib.ro && button(t('되돌리기'), async () => { await photos.post(`/${id}/undo`, { batch: m.batch }); await drawMoves(); }, 'link'))), !moves.length && h('li', { class: 'muted small' }, t('옮긴 것이 없습니다.')));
  }

  const top = h('div'), page = section({ name: t('순서도'), about: t('내 폴더에 맞춰 짜기: 정리해 둔 폴더를 보고, 넣었을 때 더 맞는 규칙만 골라 순서도를 새로 짭니다. 저장하기 전에는 바뀌지 않습니다.'), tools: button(t('내 폴더에 맞춰 짜기'), fit, 'secondary') }, bar, h('div', { class: 'flow-editor' }, h('div', null, flow.el, strip), flow.panel));
  /** A library of books alone has no policy: nothing in it is put away. */
  function drawPage(): void {
    replace(top, head(lib));
    page.hidden = bookish(lib);
    title(`${bookish(lib) ? t('설정') : t('정책')} · ${lib.name}`);
  }
  drawPage();
  const places = folders(() => lib, next => { lib = next; drawPage(); if (!bookish(lib)) count(true); });
  replace(main(), top, page, places, await names(() => lib), section(t('옮긴 기록'), lately),
    h('p', { class: 'actions' }, button(t('이름 바꾸기…'), rename, 'secondary'), button(t('사진 폴더에서 빼기…'), forget, 'secondary danger-text')));
  void drawMoves();
  ctx.guard(page, dirty);
  if (!bookish(lib)) {
    flow.draw(true);
    keys([{ key: 'Escape', label: t('고른 블록 놓기'), run: flow.drop, when: flow.picked }, { key: 'z', label: t('되돌리기'), run: flow.back, when: flow.canBack }]);
    const s = await photos.get(`/${id}/suggest`) as { groups: { photos: Photo[] }[] }, all = s.groups.flatMap(g => g.photos);
    waiting = [...all.filter(p => p.id === followed), ...s.groups.flatMap(g => g.photos.slice(0, 2)), ...all].filter((p, i, xs) => xs.findIndex(q => q.id === p.id) === i).slice(0, 14);
    follow(followed);
    if (trial.first === undefined || !trial.arrows) count(true);
  }
  if (location.hash === '#folders') places.scrollIntoView();
}
