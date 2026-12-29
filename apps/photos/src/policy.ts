// The policy of a library: rules put together by the person, each kept as it is changed, with how well they do beside them —
// counted anew on the photos already put away. What a rule can be comes from the service's tables (portal/photorules.py), so
// this page draws whatever kinds there are.

import { act, button, choice, dialog, flash, go, h, help, main, menu, menuButton, message, num, replace, section, tag, title, toggle } from '/auth/static/site.js';
import type { Json } from '/auth/static/site.js';
import { NONE, conditions, reads } from './conditions';
import type { Tables, Where } from './conditions';
import { t } from './i18n';
import { bookish, folderName, head, percent, photos, pickFolder } from './lib';
import type { Library } from './lib';

interface Rule { kind: string; on: boolean; how: string; if: Where; [option: string]: Json }
interface Policy { rules: Rule[] }
interface Trial { n: number; first?: number; shown?: number; fresh?: { first: number; shown: number }; sure?: { score: number; share: number; right: number } | null }

export async function policy(id: string): Promise<void> {
  let lib: Library = await photos.get(`/${id}`);
  const d = await photos.get(`/${id}/policy`);
  const tables: Tables = d.tables;
  let now: Policy = d.policy, trial: Trial = d.trial;
  const rules = h('div', { class: 'rules' }), said = h('div', { class: 'trial', 'aria-live': 'polite' });
  const kindOf = (r: Rule) => tables.kinds.find(k => k.id === r.kind)!;

  // ── how it does ──
  let turn = 0;
  function drawTrial(before?: Trial): void {
    const line = (label: string, x: { first?: number; shown?: number }, was: { first?: number } | undefined, about: string): HTMLElement => {
      const by = was?.first !== undefined ? Math.round((x.first! - was.first) * 100) : 0;
      return h('div', { class: 'trial-line' }, h('span', { class: 'trial-name' }, label, help(about)),
        h('span', { class: 'trial-bar', role: 'img', 'aria-label': `${label}: ${percent(x.first!)}, ${percent(x.shown!)}` }, bar('shown', x.shown!), bar('first', x.first!)),
        h('span', { class: 'trial-said' }, h('b', null, percent(x.first!)), by !== 0 && h('span', { class: by > 0 ? 'up' : 'down' }, ` ${by > 0 ? '+' : '−'}${Math.abs(by)}`), h('span', { class: 'muted small' }, ` ${t('다섯 안에 {n}', { n: percent(x.shown!) })}`)));
    };
    const bar = (cls: string, x: number): HTMLElement => { const b = h('span', { class: `trial-${cls}` }); b.style.width = percent(x); return b; };
    replace(said, trial.first === undefined ? h('p', { class: 'empty muted' }, t('이미 정리한 사진이 있어야 얼마나 맞는지 잴 수 있습니다.'))
      : [line(t('첫 제안이 맞음'), trial, before, t('이미 정리한 사진 {n}장을 하나씩 빼서 다시 물었을 때, 지금 있는 폴더를 첫째로 제안한 비율입니다.', { n: num(trial.n) })),
         trial.fresh && line(t('그날 첫 사진일 때'), trial.fresh, before?.fresh, t('같은 날 찍은 사진을 모두 뺀 채로 물었을 때입니다. 새 일정의 사진이 처음 들어왔을 때에 가깝습니다.')),
         h('p', { class: 'small muted' }, trial.sure ? t('{share} 는 확실한 제안이고, 그 가운데 {right} 가 맞았습니다.', { share: percent(trial.sure.share), right: percent(trial.sure.right) }) : t('확실하다고 할 만한 제안은 아직 없습니다.'))]);
  }
  async function count(before?: Trial): Promise<void> {
    const mine = ++turn;
    said.classList.add('counting');
    try { const r = await photos.post(`/${id}/try`, { policy: now }); if (mine !== turn) return; trial = r.trial; drawTrial(before); }
    catch (e) { if (mine === turn) replace(said, h('p', { class: 'small' }, message(e))); }
    finally { if (mine === turn) said.classList.remove('counting'); }
  }

  // ── the rules ──
  /** Keeps the policy as it is on the page now and counts anew; what the service will not have stays as it was. */
  async function keep(next: Policy, focus?: string): Promise<boolean> {
    const was = now, before = trial;
    now = next;
    const kept = await act(null, async () => { await photos.patch(`/${id}`, { policy: next }); return true; });
    if (!kept) { now = was; drawRules(); return false; }
    drawRules(focus);
    void count(before);
    return true;
  }
  const change = (i: number, what: Partial<Rule>, focus?: string): Promise<boolean> => keep({ rules: now.rules.map((r, j) => (j === i ? { ...r, ...what } as Rule : r)) }, focus);

  const placeWords = (words: string, places: [string, string][]): string => words.replace(/\{(\w+)\}/g, (_, k) => `〈${places.find(p => p[0] === k)?.[1] ?? k}〉`);
  function option(r: Rule, i: number, name: string, o: Json): HTMLElement {
    const label = `${kindOf(r).label}: ${o.label}`;
    if (o.folder) return button(placeWords(r[name], o.places ?? []) || t('폴더 고르기'), async () => {
      const f = await pickFolder(lib, t('넣을 폴더'), { now: r[name], make: true, places: o.places });
      if (f) await change(i, { [name]: f });
    }, 'secondary');
    const may = (o.by ? o.by[r.by] : o.choices) as [string, string][];
    if (may.length < 2) return h('span', null, may[0]?.[1] ?? '');
    return h('select', { name, 'aria-label': label, onchange: (ev: Event) => void change(i, { [name]: (ev.target as HTMLSelectElement).value, ...(name === 'by' ? { within: undefined } : {}) }, `[data-rule="${i}"] [name=${name}]`) },
      may.map(([v, words]) => h('option', { value: v, selected: v === String(r[name]) }, words)));
  }
  async function when(i: number): Promise<void> {
    const r = now.rules[i];
    let next = r.if;
    if (await dialog(t('이 규칙을 쓸 사진'), conditions(lib, tables, r.if, w => { next = w; }), { ok: t('저장') })) await change(i, { if: next });
  }
  const swap = (i: number, by: number): Promise<boolean> => { const rs = [...now.rules]; [rs[i], rs[i + by]] = [rs[i + by], rs[i]]; return keep({ rules: rs }); };

  function drawRules(focus?: string): void {
    replace(rules, now.rules.map((r, i) => {
      const k = kindOf(r);
      return h('article', { class: `rule${r.on ? '' : ' off'}`, 'data-rule': i, 'data-kind': r.kind },
        h('div', { class: 'rule-head' }, toggle(k.label, r.on, on => change(i, { on })), help(k.about),
          menuButton(() => [{ items: [{ label: r.if.of.length ? t('조건 고치기…') : t('어떤 사진에만 쓰기…'), run: () => when(i) },
            { label: t('위로'), disabled: i === 0, run: () => swap(i, -1) }, { label: t('아래로'), disabled: i === now.rules.length - 1, run: () => swap(i, 1) },
            { label: t('빼기'), danger: true, run: () => keep({ rules: now.rules.filter((_, j) => j !== i) }) }] }], t('{rule} 규칙의 메뉴', { rule: k.label }))),
        h('div', { class: 'rule-body' },
          r.if.of.length > 0 && h('button', { type: 'button', class: 'rule-if', onclick: () => when(i) }, r.if.of.map((c, j) => [j > 0 && h('span', { class: 'muted' }, r.if.any ? t(' 또는 ') : t(' 그리고 ')), reads(tables, c)]), k.names && h('span', { 'aria-hidden': 'true' }, ' →')),
          Object.entries(k.options).map(([name, o]) => option(r, i, name, o)),
          !k.names && choice(tables.how, r.how, v => void change(i, { how: v }, `[data-rule="${i}"] .segs [aria-pressed=true]`), { 'aria-label': t('{rule}: 얼마나 중요한지', { rule: k.label }), 'data-row': `how-${i}` })));
    }), !now.rules.length && h('p', { class: 'empty muted' }, t('규칙이 없으면 제안도 없습니다.')));
    if (focus) rules.querySelector<HTMLElement>(focus)?.focus();
  }

  async function add(kind: string): Promise<void> {
    const k = tables.kinds.find(x => x.id === kind)!;
    if (!k.names) { await keep({ rules: [...now.rules, { kind, on: true, how: 'some', if: NONE }] }); return void rereadPolicy(); }
    let where: Where = NONE;
    if (!await dialog(k.label, h('div', null, h('p', { class: 'small muted' }, k.about), conditions(lib, tables, { any: false, of: [{ field: 'name', op: 'has', value: '' }] }, w => { where = w; })), { ok: t('다음: 폴더') })) return;
    if (!where.of.length) { flash('error', t('조건을 하나는 적으세요.')); return; }
    const to = await pickFolder(lib, t('넣을 폴더'), { make: true, places: k.options.to.places });
    if (to) await keep({ rules: [{ kind, on: true, how: 'some', if: where, to }, ...now.rules] });
  }
  /** What the service made whole of a rule that was sent with its options left out. */
  async function rereadPolicy(): Promise<void> { now = (await photos.get(`/${id}/policy`)).policy; drawRules(); }
  const more = h('button', { type: 'button', class: 'secondary', 'aria-haspopup': 'menu', onclick: () => { menu(more, [{ items: tables.kinds.map(k => ({ label: k.label, run: () => add(k.id) })) }]); } }, t('규칙 더하기'));
  const fit = button(t('내 폴더에 맞춰 짜기'), async () => {
    const was = now, before = trial;
    const r = await photos.post(`/${id}/fit`, {});
    if (!await keep(r.policy)) return;
    trial = r.trial;
    drawTrial(before);
    flash('ok', t('정리해 둔 폴더에 맞춰 규칙을 새로 짰습니다.'), { label: t('되돌리기'), run: () => void keep(was) });
  }, 'secondary');

  // ── the folders ──
  const folders = h('div', { id: 'folders' });
  function drawFolders(): void {
    const line = (which: 'inbox' | 'leave' | 'books', label: string, about: string): HTMLElement => h('div', { class: 'value' }, h('span', { class: 'label' }, label, help(about)),
      h('div', { class: 'chips' }, lib[which].map(f => h('button', { type: 'button', class: 'chip', title: t('빼기'), onclick: () => set(which, lib[which].filter(x => x !== f)) }, folderName(f), ' ×')), !lib[which].length && h('span', { class: 'muted small' }, t('없음'))),
      button(t('더하기…'), async () => { const f = await pickFolder(lib, label, { any: true }); if (f !== null) await set(which, [...lib[which], f]); }, 'link'));
    const set = async (which: 'inbox' | 'leave' | 'books', to: string[]): Promise<void> => { await act(null, async () => { await photos.patch(`/${id}`, { [which]: to }); lib = await photos.get(`/${id}`); }); drawPage(); drawFolders(); if (!bookish(lib)) void count(trial); };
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
    if (await dialog(t('이름 바꾸기'), h('label', null, t('이름'), name), { ok: t('저장') }) && name.value.trim()) await act(null, async () => { await photos.patch(`/${id}`, { name: name.value }); lib = await photos.get(`/${id}`); replace(top, head(lib)); });
  }
  async function forget(): Promise<void> {
    if (await dialog(t('사진 폴더에서 빼기'), h('p', null, t('사진과 폴더는 그대로 있습니다. 이 화면과 정책, 살펴본 결과만 지웁니다.')), { ok: t('빼기'), danger: true })) await act(null, async () => { await photos.del(`/${id}`); go('/photos'); });
  }
  const lately = h('ul', { class: 'plain moves' });
  async function drawMoves(): Promise<void> {
    const { moves } = await photos.get(`/${id}/moves`);
    replace(lately, moves.map((m: Json) => h('li', null, h('span', null, new Date(m.at * 1000).toLocaleString(), ' · ', t('{n}장', { n: num(m.n) }), ' → ', m.folders > 1 ? t('폴더 {n}곳', { n: m.folders }) : folderName(m.to)),
      m.undone ? tag(t('되돌림')) : !lib.ro && button(t('되돌리기'), async () => { await photos.post(`/${id}/undo`, { batch: m.batch }); await drawMoves(); }, 'link'))), !moves.length && h('li', { class: 'muted small' }, t('옮긴 것이 없습니다.')));
  }

  const top = h('div'), page = h('div', { class: 'policy-page' });
  /** A library of books alone has no rules: nothing in it is put away. */
  function drawPage(): void {
    replace(top, head(lib));
    page.hidden = bookish(lib);
    title(`${bookish(lib) ? t('설정') : t('정책')} · ${lib.name}`);
  }
  drawPage();
  replace(page, section(t('규칙'), rules, h('p', { class: 'actions' }, more, fit, help(t('내 폴더에 맞춰 짜기는 정리해 둔 폴더를 보고, 넣었을 때 더 맞는 규칙만 골라 짭니다. 짠 뒤에 고칠 수 있습니다.')))),
    section(t('얼마나 맞는지'), said));
  replace(main(), top, page, section(t('폴더'), folders), section(t('옮긴 기록'), lately),
    h('p', { class: 'actions' }, button(t('이름 바꾸기…'), rename, 'secondary'), button(t('사진 폴더에서 빼기…'), forget, 'danger')));
  drawRules(); drawFolders(); void drawMoves();
  if (!bookish(lib)) { if (trial.first === undefined) void count(); else drawTrial(); }
  if (location.hash === '#folders') folders.scrollIntoView();
}
