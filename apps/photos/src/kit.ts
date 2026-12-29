// What a photo folder's flows and conditions are made of (web/shared/1/blocks.ts, conditions.ts): the service's tables
// (portal/photorules.py), and how the kinds of value that are its own are filled in: a folder, a folder with variables in its
// name, and the rules folders are weighed by.

import { button, choice, dialog, h, help, menu, menuButton, toggle } from '/auth/static/site.js';
import type { Child, Json } from '/auth/static/site.js';
import { NONE, conditions, filling, reads } from '/apps/site/shared/1/conditions.js';
import type { Filling, Kit, Tables as Generic, Where } from '/apps/site/shared/1/conditions.js';
import { plainly, wordsField, wordsOf } from '/apps/site/shared/1/words.js';
import { t } from './i18n';
import { folderName, pickFolder } from './lib';
import type { Library } from './lib';

export interface Rule { kind: string; on: boolean; how: string; if: Where; [option: string]: Json }
export interface Tables extends Generic { kinds: { id: string; label: string; about: string; options: Record<string, Json> }[]; how: [string, string][] }

/** A rule by a few words. */
export function ruleWords(tables: Tables, r: Rule): string {
  const k = tables.kinds.find(x => x.id === r.kind)!;
  const [first] = Object.entries(k.options), said = first && ((first[1].choices ?? []) as [string, string][]).find(x => x[0] === String(r[first[0]]))?.[1];
  return r.kind === 'near' && said ? said : r.kind === 'dated' && said ? t('이름의 날짜: {what}', { what: said }) : r.kind === 'named' ? t('이름: {what}', { what: wordsOf(r.text, tables.own) }) : k.label;
}

export function kitOf(lib: () => Library, tables: Tables): Kit {
  const kit: Kit = { tables, thing: t('사진'), drawers: {
    folder: { blank: true, words: folderName, fill: o => {
      const at = button(folderName(o.now), async () => { const f = await pickFolder(lib(), t('폴더 고르기'), { now: o.now, any: true }); if (f !== null) { o.put(f); at.textContent = folderName(f); } }, 'secondary');
      return at;
    } },
    goes: { fill: o => goes(o), words: v => wordsOf(v, tables.own), lines: v => [{ text: wordsOf(v, tables.own), folder: true }] },
    among: { blank: true, fill: o => goes(o, true), words: v => wordsOf(v, tables.own), lines: v => (v ? [{ text: t('{folder} 안에서', { folder: wordsOf(v, tables.own) }) }] : []) },
    rules: { bare: true, fill: rules, hint: v => ((v as Rule[]).some(r => r.on) ? '' : t('규칙을 더하세요')), lines: v => (v as Rule[]).filter(r => r.on).map(r => ({ text: ruleWords(tables, r) + (r.if.of.length ? ' *' : ''), end: tables.how.find(x => x[0] === r.how)![1] })) },
  } };

  /** A folder that is there, or one named by what each photo says: in the one it is in, or in the one a block picked. `among`: the
   * one whose folders are weighed, or none. */
  function goes(o: Filling, among = false): Child {
    const el = h('div', { class: 'goes-to' }), put = (v: string): void => { o.put(v); draw(v); };
    const inside: [string, string, string][] = among ? [[t('지금 있는 폴더 안에서'), '{folder}', t('안에 폴더가 없으면 그 옆 폴더들에서')], [t('모든 폴더에서'), '', '']]
      : [[t('지금 있는 폴더 안의 달마다'), '{folder}/{yyyy}-{mm}', t('제주 → 제주/2024-05')], [t('지금 있는 폴더 안의 카메라마다'), '{folder}/{camera}', t('제주 → 제주/Pixel 9')], [t('고른 폴더 안의 달마다'), '{picked}/{yyyy}-{mm}', t('견주어 고른 다음에')], [t('맨 위의 연도와 달마다'), '{yyyy}/{mm}', '2024/05']];
    const more = h('button', { type: 'button', class: 'secondary', 'aria-haspopup': 'menu', onclick: () => { menu(more, [{ items: inside.map(([label, v, detail]) => ({ label, detail, run: () => put(v) })) }]); } }, t('폴더 안으로…'));
    const draw = (now: string): void => el.replaceChildren(  // the field last: while one writes in it the variables open below it
      h('span', { class: 'actions' }, button(t('폴더 고르기…'), async () => { const f = await pickFolder(lib(), among ? t('어느 폴더 안에서') : t('넣을 폴더'), { any: among }); if (f) put(plainly(f)); }, 'secondary'), more),
      wordsField({ value: now, label: o.label, known: o.known, forms: tables.forms, live: o.live, placeholder: among ? t('모든 폴더') : '{yyyy}/{mm}', put: o.put }));
    draw(o.now);
    return el;
  }

  function rules(o: Filling): Child {
    let all = o.now as Rule[];
    const set = (i: number, what: Partial<Rule>, typing = false): void => { all = all.map((r, j) => (j === i ? { ...r, ...what } as Rule : r)); o.put(all, typing); };
    const option = (r: Rule, i: number, name: string, x: Json): Child => {
      const k = tables.kinds.find(y => y.id === r.kind)!, label = `${k.label}: ${x.label}`;
      if ('text' in x) return filling(kit, 'text', { now: r[name], label, known: o.known, live: true, put: v => set(i, { [name]: v }, true) });
      const may = (x.by ? x.by[r.by] : x.choices) as [string, string][];
      if (may.length < 2) return h('span', null, may[0]?.[1] ?? '');
      return h('select', { name, 'aria-label': label, onchange: (ev: Event) => { const v = (ev.target as HTMLSelectElement).value; set(i, { [name]: v, ...(name === 'by' && k.options.within ? { within: k.options.within.by[v][0]?.[0] } : {}) }); } }, may.map(([v, words]) => h('option', { value: v, selected: v === String(r[name]) }, words)));
    };
    const when = async (i: number): Promise<void> => { let next = all[i].if; if (await dialog(t('이 규칙을 쓸 사진'), conditions(kit, next, w => { next = w; }, { known: o.known }), { ok: t('저장') })) set(i, { if: next }); };
    const fresh = (k: Tables['kinds'][number]): Rule => ({ kind: k.id, on: true, how: 'some', if: NONE, ...Object.fromEntries(Object.entries(k.options).map(([n, x]) => [n, 'text' in x ? x.text : (x.by ? x.by[k.options.by.choices[0][0]] : x.choices)[0]?.[0]])) });
    const more = h('button', { type: 'button', class: 'secondary', 'aria-haspopup': 'menu', onclick: () => { menu(more, [{ items: tables.kinds.map(k => ({ label: k.label, detail: '', run: () => o.put([...all, fresh(k)]) })) }]); } }, t('규칙 더하기'));
    return [h('div', { class: 'rules' }, all.map((r, i) => {
      const k = tables.kinds.find(x => x.id === r.kind)!;
      return h('article', { class: `rule${r.on ? '' : ' off'}`, 'data-rule': i, 'data-kind': r.kind },
        h('div', { class: 'rule-head' }, toggle(k.label, r.on, async on => set(i, { on })), help(k.about),
          menuButton(() => [{ items: [{ label: r.if.of.length ? t('조건 고치기…') : t('어떤 사진에만 쓰기…'), run: () => when(i) }, { label: t('빼기'), danger: true, run: () => o.put(all.filter((_, j) => j !== i)) }] }], t('{rule} 규칙의 메뉴', { rule: ruleWords(tables, r) }))),
        h('div', { class: 'rule-body' }, r.if.of.length > 0 && h('button', { type: 'button', class: 'rule-if', onclick: () => when(i) }, r.if.of.map((c, j) => [j > 0 && h('span', { class: 'muted' }, r.if.any ? t(' 또는 ') : t(' 그리고 ')), reads(kit, c)])),
          Object.entries(k.options).map(([name, x]) => option(r, i, name, x)),
          choice(tables.how, r.how, v => set(i, { how: v }), { 'aria-label': t('{rule}: 얼마나 중요한지', { rule: k.label }), 'data-row': `how-${i}` })));
    }), !all.length && h('p', { class: 'empty muted' }, t('규칙이 없으면 제안도 없습니다.'))), h('p', { class: 'actions' }, more)];
  }
  return kit;
}
