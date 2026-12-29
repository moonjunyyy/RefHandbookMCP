// The policy of a library, as a flow the person puts together (chart.ts draws it): a block is pressed to say what it asks, which
// folder it names or what it weighs; the sign on an arrow puts another block there. While it is changed it is counted on the
// photos already put away, and nothing is kept until the person keeps it. What the blocks, the rules and the conditions can
// be comes from the service's tables (portal/photorules.py), so this page draws whatever there are.

import { act, ApiError, button, choice, dialog, flash, go, h, help, keys, main, menu, menuButton, message, num, replace, section, tag, title, toggle } from '/auth/static/site.js';
import type { AppContext, Json } from '/auth/static/site.js';
import { blockOf, chart, comes, EXITS, layout, lead, leads, nameOf, onOf, placeWords, ruleWords } from './chart';
import type { Ask, Block, Flow, Goes, Picked, Rule, Trial, Weigh } from './chart';
import { NONE, catches, conditions, reads } from './conditions';
import type { Tables } from './conditions';
import { t } from './i18n';
import { bookish, folderName, head, pageOf, percent, photos, pickFolder, thumb } from './lib';
import type { Library, Photo, To } from './lib';

const PAUSE = 450;  // ms of quiet before a change is counted
interface Went { id: number; to: To[]; way: [string, string][] }

export async function policy(id: string, ctx: AppContext): Promise<void> {
  let lib: Library = await photos.get(`/${id}`);
  const d = await photos.get(`/${id}/policy`);
  const tables: Tables = d.tables;
  let flow: Flow = d.policy, kept = JSON.stringify(flow), trial: Trial = d.trial, before: Trial | null = null, picked: Picked = null, bad = '';
  const past: { flow: string; of: string }[] = [];  // what it was before each change, to go back to
  let waiting: Photo[] = [], followed: number | null = Number(new URLSearchParams(location.search).get('photo')) || null, went: Went | null = null;
  const dirty = (): boolean => JSON.stringify(flow) !== kept;

  const drawn = chart(tables, () => ({ flow, trial, picked, way: went && went.id === followed ? went.way : null, bad }), {
    pick(what) { picked = what; draw(); if (what && 'step' in what && innerWidth <= 760) panel.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); },
    link(from, exit, to_) {
      const b = blockOf(flow, from);
      if (!b || !to_ || to_ === from) return;
      if (comes(flow, to_, from)) { flash('error', t('화살표가 왔던 블록으로 돌아갑니다. 사진은 한 방향으로만 지나갑니다.')); return; }
      change(() => lead(b, exit, to_));
    },
    remove: () => takeOut(),
    add: (from, exit, at) => menu({ x: at.right, y: at.bottom }, [{ title: t('여기에 넣을 블록'), items: tables.blocks.map(x => ({ label: x.label, run: () => { put(x.id as Block['kind'], from, exit); } })) }]),
  });
  const said = h('div', { class: 'trial', 'aria-live': 'polite' }), panel = h('div', { class: 'flow-panel policy-panel' }), bar = h('div', { class: 'policy-bar' }), strip = h('div', { class: 'policy-strip' });

  // ── changing it ──
  /** A change of the flow, taken back by one step; several of the same thing (`of`: letters typed into one field) are one.
   * `then` false: whoever asks counts it, once it is known to be readable. */
  function change(run: () => void, of = '', then = true): void {
    const was = JSON.stringify(flow);
    run();
    if (JSON.stringify(flow) === was) return;
    if (!of || past.at(-1)?.of !== of) past.push({ flow: was, of });
    bad = '';
    if (of) { drawn.draw(); drawBar(); } else draw();
    if (then) count();
  }
  function back(): void {
    const p = past.pop();
    if (!p) return;
    flow = JSON.parse(p.flow);
    if (picked && 'step' in picked && !blockOf(flow, picked.step)) picked = null;
    draw(); count();
  }
  const fresh = (): string => { let n = flow.blocks.length + 1; while (blockOf(flow, `b${n}`)) n++; return `b${n}`; };
  /** A new block on an arrow: what the arrow led to follows it. */
  function put(kind: Block['kind'], from: string, exit: string): string {
    const id_ = fresh(), b = blockOf(flow, from), then = b ? leads(b, exit) : flow.start;
    const one: Block = kind === 'ask' ? { id: id_, kind, if: NONE, yes: '', no: then } : kind === 'folder' ? { id: id_, kind, to: '', then } : { id: id_, kind, rules: [{ kind: 'near', by: 'look', on: true, how: 'some', if: NONE, within: tables.kinds.find(k => k.id === 'near')?.options.within?.by.look[0]?.[0] }], level: '0', unsure: then };
    change(() => { flow.blocks.push(structuredClone(one)); if (b) lead(b, exit, id_); else flow.start = id_; picked = { step: id_ }; });
    drawn.show(id_);
    panel.querySelector<HTMLElement>(kind === 'ask' ? 'button, input' : 'button')?.focus({ preventScroll: true });
    return id_;
  }
  /** Takes the picked block out — what led to it leads to what follows it — or the picked arrow. */
  function takeOut(): void {
    if (!picked) return;
    const what = picked;
    picked = null;
    change(() => {
      if ('edge' in what) { const [from, exit] = what.edge.split('.'), b = blockOf(flow, from); if (b) lead(b, exit, ''); return; }
      const gone = blockOf(flow, what.step)!, then = leads(gone, onOf(gone));
      flow.blocks = flow.blocks.filter(b => b !== gone);
      for (const b of flow.blocks) for (const e of EXITS[b.kind]) if (leads(b, e) === gone.id) lead(b, e, then);
      if (flow.start === gone.id) flow.start = then;
    });
  }
  async function keep(b: HTMLButtonElement | null): Promise<void> {
    const no = flow.blocks.find(x => (x.kind === 'ask' ? !x.if.of.length : x.kind === 'folder' ? !x.to : false));
    if (no) { picked = { step: no.id }; draw(); drawn.show(no.id); flash('error', no.kind === 'ask' ? t('조건을 하나는 적으세요.') : t('넣을 폴더를 고르세요.')); return; }
    await act(b, async () => {
      try { await photos.patch(`/${id}`, { policy: flow }); } catch (e) {
        if (e instanceof ApiError && e.code.startsWith('block:')) { bad = e.code.slice(6); picked = { step: bad }; draw(); drawn.show(bad); }
        throw e;
      }
      flow = (await photos.get(`/${id}/policy`)).policy; kept = JSON.stringify(flow); before = null;
      draw(); count();
      flash('ok', t('저장했습니다. 이제 정리에서 이대로 제안합니다.'), { label: t('정리로'), run: () => go(pageOf(id, 'sort')) });
    });
  }

  // ── how it does ──
  let turn = 0, soon = 0;
  function count(now = false): void {
    window.clearTimeout(soon);
    said.classList.add('counting');
    soon = window.setTimeout(async () => {
      const mine = ++turn, whole = !bad && flow.blocks.every(b => (b.kind === 'ask' ? b.if.of.length : b.kind === 'folder' ? b.to : true));
      if (!whole) { said.classList.remove('counting'); return; }  // a block is still being filled in
      try {
        const r = await photos.post(`/${id}/try`, { policy: flow, photos: waiting.map(p => p.id) });
        if (mine !== turn) return;
        if (dirty()) before ??= trial; else before = null;
        trial = r.trial; bad = '';
        for (const x of r.went as Went[]) { const p = waiting.find(y => y.id === x.id); if (p) { p.to = x.to; p.way = x.way; } }
        follow(followed);
      } catch (e) {
        if (mine !== turn) return;
        if (e instanceof ApiError && e.code.startsWith('block:')) bad = e.code.slice(6);
        replace(said, h('p', { class: 'small bad' }, message(e)));
        drawn.draw();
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

  // ── a photo followed down it ──
  function follow(which: number | null): void {
    followed = which;
    const p = waiting.find(x => x.id === which);
    went = p?.way ? { id: p.id, to: p.to ?? [], way: p.way } : null;
    draw();
  }
  function drawStrip(): void {
    const p = waiting.find(x => x.id === followed);
    strip.hidden = !waiting.length;
    replace(strip, h('span', { class: 'small muted' }, t('사진 한 장으로 따라가 보기')),
      h('ul', { class: 'plain strip' }, waiting.map(x => h('li', null, h('button', { type: 'button', class: 'strip-one', 'aria-pressed': String(x.id === followed), title: x.name, 'aria-label': x.name, onclick: () => follow(x.id === followed ? null : x.id) }, thumb(id, x.id))))),
      p && h('p', { class: 'small strip-said' }, h('code', null, p.name), ' → ', went?.to.length ? went.to.slice(0, 3).map((to, i) => [i > 0 && ', ', h(i ? 'span' : 'b', { class: i ? 'muted' : null }, folderName(to.folder)), to.new && [' ', tag(t('새 폴더'))]]) : h('span', { class: 'muted' }, t('제안할 폴더가 없습니다'))));
  }

  // ── what is picked ──
  function goesTo(b: Block, exit: string, words: string): HTMLElement {
    const now = leads(b, exit), may = [...layout(flow, () => 0).values()].map(p => p.b).filter(x => x !== b && !comes(flow, x.id, b.id));
    const el = h('select', { onchange: () => {
      const v = el.value;
      if (v.startsWith('+')) { const was = now; const one = put(v.slice(1) as Block['kind'], b.id, exit); if (!was) picked = { step: one }; } else change(() => lead(b, exit, v));
    } }, h('option', { value: '', selected: !now }, b.kind === 'ask' ? t('끝 (제안하지 않음)') : t('끝')), may.map(x => h('option', { value: x.id, selected: x.id === now }, nameOf(tables, x))),
      h('optgroup', { label: t('새 블록') }, tables.blocks.map(x => h('option', { value: `+${x.id}` }, x.label))));
    return h('label', { class: 'goes' }, h('span', null, words), el);
  }
  const exits = (b: Block): HTMLElement => h('div', { class: 'exits' }, tables.blocks.find(x => x.id === b.kind)!.exits.map(([e, words]) => goesTo(b, e, `${words} →`)));

  let asked = 0;
  function askPanel(b: Ask): (HTMLElement | null)[] {
    const found = h('div', { class: 'found', 'aria-live': 'polite' });
    const look = (changed = false): void => {
      window.clearTimeout(asked);
      if (!b.if.of.length) { replace(found); return; }
      asked = window.setTimeout(async () => {
        try {
          const r = await photos.post(`/${id}/holds`, { if: b.if });
          if (r.wrong) { bad = b.id; drawn.draw(); replace(found, h('p', { class: 'small bad' }, r.wrong)); return; }
          if (bad === b.id) { bad = ''; drawn.draw(); }
          if (changed) count(true);
          const some = r.photos as (Photo & { caught: Record<string, string> })[], names = [...new Set(some.flatMap(p => Object.keys(p.caught)))];
          replace(found, h('p', { class: 'small' }, h('b', null, t('{n}장', { n: num(r.total) === '-' ? 0 : num(r.total) })), ' ', t('이 맞습니다 (모두 {n}장)', { n: num(r.of) })),
            some.length > 0 && h('ul', { class: 'plain found-some' }, some.map(p => h('li', null, thumb(id, p.id), h('span', null, h('code', null, p.name), names.length > 0 && h('span', { class: 'small caught' }, names.filter(k => p.caught[k]).map(k => h('span', null, h('span', { class: 'muted' }, `{${k}} `), p.caught[k]))))))));
        } catch (e) { replace(found, h('p', { class: 'small bad' }, message(e))); }
      }, 300);
    };
    look();
    return [conditions(lib, tables, b.if.of.length ? b.if : { any: false, of: [{ field: 'name', op: 'has', value: '' }] }, w => { change(() => { b.if = w; }, `if:${b.id}`, false); look(true); }, true), found];
  }
  function folderPanel(b: Goes): (HTMLElement | null)[] {
    const up = flow.blocks.filter((x): x is Ask => x.kind === 'ask' && comes(flow, x.id, b.id)), more = [...new Set(up.flatMap(x => catches(tables, x.if)))].map(k => [k, `{${k}}`] as [string, string]);
    return [button(b.to ? placeWords(b.to, tables.places) : t('폴더 고르기…'), async () => {
      const f = await pickFolder(lib, t('넣을 폴더'), { now: b.to, make: true, places: [...tables.places, ...more] });
      if (f) change(() => { b.to = f; });
    }, 'secondary')];
  }
  function weighPanel(b: Weigh): (HTMLElement | null)[] {
    const set = (i: number, what: Partial<Rule>): void => change(() => { b.rules[i] = { ...b.rules[i], ...what } as Rule; });
    const option = (r: Rule, i: number, name: string, o: Json): HTMLElement => {
      const k = tables.kinds.find(x => x.id === r.kind)!, may = (o.by ? o.by[r.by] : o.choices) as [string, string][];
      if (may.length < 2) return h('span', null, may[0]?.[1] ?? '');
      return h('select', { name, 'aria-label': `${k.label}: ${o.label}`, onchange: (ev: Event) => { const v = (ev.target as HTMLSelectElement).value; set(i, { [name]: v, ...(name === 'by' && k.options.within ? { within: k.options.within.by[v][0]?.[0] } : {}) }); } }, may.map(([v, words]) => h('option', { value: v, selected: v === String(r[name]) }, words)));
    };
    const when = async (i: number): Promise<void> => { let next = b.rules[i].if; if (await dialog(t('이 규칙을 쓸 사진'), conditions(lib, tables, next, w => { next = w; }), { ok: t('저장') })) set(i, { if: next }); };
    const more = h('button', { type: 'button', class: 'secondary', 'aria-haspopup': 'menu', onclick: () => { menu(more, [{ items: tables.kinds.map(k => ({ label: k.label, detail: '', run: () => change(() => b.rules.push({ kind: k.id, on: true, how: 'some', if: NONE, ...Object.fromEntries(Object.entries(k.options).map(([n, o]) => [n, (o.by ? o.by[k.options.by.choices[0][0]] : o.choices)[0]?.[0]])) } as Rule)) })) }]); } }, t('규칙 더하기'));
    return [h('div', { class: 'rules' }, b.rules.map((r, i) => {
      const k = tables.kinds.find(x => x.id === r.kind)!;
      return h('article', { class: `rule${r.on ? '' : ' off'}`, 'data-rule': i, 'data-kind': r.kind },
        h('div', { class: 'rule-head' }, toggle(k.label, r.on, async on => set(i, { on })), help(k.about),
          menuButton(() => [{ items: [{ label: r.if.of.length ? t('조건 고치기…') : t('어떤 사진에만 쓰기…'), run: () => when(i) }, { label: t('빼기'), danger: true, run: () => change(() => b.rules.splice(i, 1)) }] }], t('{rule} 규칙의 메뉴', { rule: ruleWords(tables, r) }))),
        h('div', { class: 'rule-body' }, r.if.of.length > 0 && h('button', { type: 'button', class: 'rule-if', onclick: () => when(i) }, r.if.of.map((c, j) => [j > 0 && h('span', { class: 'muted' }, r.if.any ? t(' 또는 ') : t(' 그리고 ')), reads(tables, c)])),
          Object.entries(k.options).map(([name, o]) => option(r, i, name, o)),
          choice(tables.how, r.how, v => set(i, { how: v }), { 'aria-label': t('{rule}: 얼마나 중요한지', { rule: k.label }), 'data-row': `how-${b.id}-${i}` })));
    }), !b.rules.length && h('p', { class: 'empty muted' }, t('규칙이 없으면 제안도 없습니다.'))), h('p', { class: 'actions' }, more)];
  }
  function drawPanel(): void {
    const b = picked && 'step' in picked ? blockOf(flow, picked.step) : null;
    if (picked && 'edge' in picked) {
      const [from, exit] = picked.edge.split('.'), a = blockOf(flow, from);
      if (a) { replace(panel, h('h3', null, t('화살표')), h('p', { class: 'small muted' }, nameOf(tables, a)), h('div', { class: 'exits' }, goesTo(a, exit, `${tables.blocks.find(x => x.id === a.kind)!.exits.find(e => e[0] === exit)![1]} →`))); return; }
    }
    if (!b) {
      replace(panel, h('h3', null, t('얼마나 맞는지')), said, h('p', { class: 'small muted' }, t('블록을 누르면 여기서 고칩니다. 화살표의 + 로 그 자리에 블록을 넣고, 블록의 점을 다른 블록으로 끌어 잇습니다.')));
      return;
    }
    const kind = tables.blocks.find(x => x.id === b.kind)!;
    replace(panel, h('h3', null, kind.label, help(kind.about)), b.kind === 'ask' ? askPanel(b) : b.kind === 'folder' ? folderPanel(b) : weighPanel(b), exits(b),
      b.kind === 'weigh' && !!b.unsure && h('label', { class: 'goes' }, h('span', null, t('약하다는 것은')), h('select', { name: 'level', onchange: (ev: Event) => change(() => { b.level = (ev.target as HTMLSelectElement).value; }) }, tables.levels.map(([v, words]) => h('option', { value: v, selected: v === b.level }, words)))),
      h('p', { class: 'actions' }, flow.start !== b.id && !comes(flow, b.id, flow.start) && button(t('여기서 시작'), () => change(() => { const was = flow.start; flow.start = b.id; if (!leads(b, onOf(b))) lead(b, onOf(b), was); }), 'secondary'), button(t('블록 빼기'), takeOut, 'secondary')),
      h('div', { class: 'panel-trial' }, h('h3', null, t('얼마나 맞는지')), said));
  }
  function drawBar(): void {
    const changed = dirty();
    replace(bar, changed && button(t('저장'), keep), past.length > 0 && button(t('되돌리기'), back, 'secondary'), changed && h('span', { class: 'small muted', role: 'status' }, t('저장하지 않은 변경이 있습니다')),
      h('span', { class: 'actions' }, button(t('내 폴더에 맞춰 짜기'), fit, 'secondary'), help(t('정리해 둔 폴더를 보고, 넣었을 때 더 맞는 규칙만 골라 순서도를 새로 짭니다. 저장하기 전에는 바뀌지 않습니다.')),
        !flow.start && button(t('첫 블록 넣기…'), b => { menu(b, [{ items: tables.blocks.map(x => ({ label: x.label, run: () => { put(x.id as Block['kind'], '', ''); } })) }]); })));
  }
  function draw(): void { drawn.draw(); drawPanel(); drawBar(); drawTrial(); drawStrip(); }
  async function fit(): Promise<void> {
    const r = await photos.post(`/${id}/fit`, {});
    change(() => { flow = r.policy; picked = null; });
    drawn.fit();
    flash('ok', t('정리해 둔 폴더에 맞춰 새로 짰습니다. 마음에 들면 저장하세요.'));
  }

  // ── the folders ──
  const folders = h('div', { id: 'folders' });
  function drawFolders(): void {
    const line = (which: 'inbox' | 'leave' | 'books', label: string, about: string): HTMLElement => h('div', { class: 'value' }, h('span', { class: 'label' }, label, help(about)),
      h('div', { class: 'chips' }, lib[which].map(f => h('button', { type: 'button', class: 'chip', title: t('빼기'), onclick: () => set(which, lib[which].filter(x => x !== f)) }, folderName(f), ' ×')), !lib[which].length && h('span', { class: 'muted small' }, t('없음'))),
      button(t('더하기…'), async () => { const f = await pickFolder(lib, label, { any: true }); if (f !== null) await set(which, [...lib[which], f]); }, 'link'));
    const set = async (which: 'inbox' | 'leave' | 'books', to: string[]): Promise<void> => { await act(null, async () => { await photos.patch(`/${id}`, { [which]: to }); lib = await photos.get(`/${id}`); }); drawPage(); drawFolders(); if (!bookish(lib)) count(true); };
    const outside = button(t('저장소의 다른 폴더…'), async () => {
      const field = h('input', { type: 'text', autocomplete: 'off', placeholder: 'Camera/Phone' });
      if (!await dialog(t('새 사진이 들어오는 다른 폴더'), h('label', null, t('저장소 맨 위에서부터의 경로'), field), { ok: t('더하기') }) || !field.value.trim()) return;
      await set('inbox', [...lib.inbox, `/${field.value.trim().replace(/^\/+|\/+$/g, '')}`]);
    }, 'link');
    const books = line('books', t('만화·스캔한 책 폴더'), t('이 폴더 아래의 그림은 책의 쪽으로 봅니다. 모습을 살펴보지 않고, 사진을 제안하지도 않습니다.'));
    if (bookish(lib)) { replace(folders, books); return; }
    replace(folders, line('inbox', t('새 사진이 들어오는 폴더'), t('여기 있는 사진이 정리에 모입니다. 맨 위는 사진 폴더 바로 아래에 놓인 사진만입니다.')), h('p', { class: 'folders-more' }, outside),
      line('leave', t('손대지 않을 폴더'), t('이 폴더들에는 사진을 제안하지 않습니다.')), books);
  }
  async function rename(): Promise<void> {
    const name = h('input', { type: 'text', value: lib.name, maxlength: 60 });
    if (await dialog(t('이름 바꾸기'), h('label', null, t('이름'), name), { ok: t('저장') }) && name.value.trim()) await act(null, async () => { await photos.patch(`/${id}`, { name: name.value }); lib = await photos.get(`/${id}`); drawPage(); });
  }
  async function forget(): Promise<void> {
    if (await dialog(t('사진 폴더에서 빼기'), h('p', null, t('사진과 폴더는 그대로 있습니다. 이 화면과 정책, 살펴본 결과만 지웁니다.')), { ok: t('빼기'), danger: true })) await act(null, async () => { await photos.del(`/${id}`); kept = JSON.stringify(flow); go('/photos'); });
  }
  const lately = h('ul', { class: 'plain moves' });
  async function drawMoves(): Promise<void> {
    const { moves } = await photos.get(`/${id}/moves`);
    replace(lately, moves.map((m: Json) => h('li', null, h('span', null, new Date(m.at * 1000).toLocaleString(), ' · ', t('{n}장', { n: num(m.n) }), ' → ', m.folders > 1 ? t('폴더 {n}곳', { n: m.folders }) : folderName(m.to)),
      m.undone ? tag(t('되돌림')) : !lib.ro && button(t('되돌리기'), async () => { await photos.post(`/${id}/undo`, { batch: m.batch }); await drawMoves(); }, 'link'))), !moves.length && h('li', { class: 'muted small' }, t('옮긴 것이 없습니다.')));
  }

  const top = h('div'), page = section(t('순서도'), bar, h('div', { class: 'flow-editor' }, h('div', null, drawn.el, strip), panel));
  /** A library of books alone has no policy: nothing in it is put away. */
  function drawPage(): void {
    replace(top, head(lib));
    page.hidden = bookish(lib);
    title(`${bookish(lib) ? t('설정') : t('정책')} · ${lib.name}`);
  }
  drawPage();
  replace(main(), top, page, section(t('폴더'), folders), section(t('옮긴 기록'), lately),
    h('p', { class: 'actions' }, button(t('이름 바꾸기…'), rename, 'secondary'), button(t('사진 폴더에서 빼기…'), forget, 'danger')));
  drawFolders(); void drawMoves();
  ctx.guard(page, dirty);
  if (!bookish(lib)) {
    draw();
    keys([{ key: 'Escape', label: t('고른 블록 놓기'), run: () => { picked = null; draw(); }, when: () => picked !== null }, { key: 'z', label: t('되돌리기'), run: back, when: () => past.length > 0 }]);
    const s = await photos.get(`/${id}/suggest`) as { groups: { photos: Photo[] }[] }, all = s.groups.flatMap(g => g.photos);
    waiting = [...all.filter(p => p.id === followed), ...s.groups.flatMap(g => g.photos.slice(0, 2)), ...all].filter((p, i, xs) => xs.findIndex(q => q.id === p.id) === i).slice(0, 14);
    follow(followed);
    if (trial.first === undefined || !trial.arrows) count(true);
  }
  if (location.hash === '#folders') folders.scrollIntoView();
}
