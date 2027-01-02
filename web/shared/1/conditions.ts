// Conditions, as rows to fill in: what is asked, and its value. Nothing is known here of what the things are: what can be asked of
// them, how it reads and what kind of value it takes is the service's table (portal/blockflow.py, tables). A kind of value that is
// a place's own (a folder of its photos) is filled in by a `Drawer` the place brings.

import { button, choice, h, help, replace } from '/auth/static/site.js';
import type { Child, Json } from '/auth/static/site.js';
import { t } from './i18n';
import { caughtBy, wordsField, wordsOf } from './words';
import type { Variable } from './words';

export type { Variable } from './words';
export interface Condition { field: string; op: string; value: string; /** Of a variable: which. */ what?: string; /** Large and small letters are not the same. */ case?: boolean }
export interface Where { any: boolean; of: Condition[] }
export interface Op { id: string; label: string; value: string; choices: [string, string][]; /** It can be told to tell large and small letters apart. */ cased?: boolean }
export interface FieldOf { id: string; label: string; ops: Op[] }
export interface ParamOf { id: string; label: string; type: string; about: string; choices: [string, string][]; only: Record<string, string[]>; empty: string; plain: Json; more: string }
export interface BlockOf { id: string; label: string; about: string; exits: [string, string][]; side: string; shape: 'box' | 'six' | 'round'; tried: boolean; params: ParamOf[] }
export interface Tables { fields: FieldOf[]; value: FieldOf; own: [string, string][]; forms: [string, string][]; blocks: BlockOf[] }

export interface Filling { now: Json; label: string; known: () => Variable[]; /** `typing`: more is to come, the control stays as it is. */ put: (v: Json, typing?: boolean) => void; live?: boolean; choices?: [string, string][] }
/** A line of a drawn block: its text, what stands at its end, and whether it is a folder. */
export interface Line { text: string; end?: string; folder?: boolean }
export interface Drawer {
  fill: (o: Filling) => Child;
  words?: (v: Json) => string;    // the value as it reads
  lines?: (v: Json) => Line[];    // in a drawn block
  hint?: (v: Json) => string;     // what is still to be done with it, where the flow may be kept without
  blank?: boolean;                // nothing is a value too
  bare?: boolean;                 // it says itself what it is: no name over it
}
/** What a place's flows are made of: the service's tables, and how the values that are its own are filled in. */
export interface Kit { tables: Tables; drawers?: Record<string, Drawer>; /** What goes down a flow, or is asked about, in a word. */ thing: string }

export const NONE: Where = { any: false, of: [] };
const VARIABLE = 'value';  // the field that asks about a variable
const fieldOf = (tables: Tables, c: Condition): FieldOf => (c.field === VARIABLE ? tables.value : tables.fields.find(x => x.id === c.field)!);
const opOf = (tables: Tables, c: Condition): Op => { const f = fieldOf(tables, c); return f.ops.find(o => o.id === c.op) ?? f.ops[0]; };

/** A variable by its words: what a thing has of its own has some, one a person named is called by that. */
export const variable = (tables: Tables, id: string): Variable => ({ id, label: tables.own.find(o => o[0] === id)?.[1] ?? (/^\d/.test(id) ? t('괄호 {n}', { n: id }) : id) });
/** The variables there are: the ones come by on the way, then what each thing has of its own. */
export const variables = (tables: Tables, got: string[] = [], samples: Record<string, string> = {}): Variable[] =>
  [...new Set([...got, ...tables.own.map(o => o[0])])].map(id => ({ ...variable(tables, id), sample: samples[id] }));

/** What the regular expressions of these conditions catch. */
export const catches = (tables: Tables, of: Condition[]): string[] => [...new Set(of.filter(c => opOf(tables, c).value === 'regex').flatMap(c => caughtBy(c.value)))];

/** A condition as it reads: 파일 이름: 〈제목〉 이(가) 들어 있음. */
export function reads(kit: Kit, c: Condition): string {
  const { tables } = kit, o = opOf(tables, c);
  const v = o.choices.find(x => x[0] === c.value)?.[1] ?? kit.drawers?.[o.value]?.words?.(c.value) ?? wordsOf(c.value, tables.own, o.value === 'regex');
  return `${c.field === VARIABLE ? variable(tables, c.what ?? '').label : fieldOf(tables, c).label}: ${o.label.replace('{}', v)}${c.case && o.cased ? ` (${t('대소문자 구분')})` : ''}`;
}

/** The control a value of some type is filled in by. */
export function filling(kit: Kit, type: string, o: Filling): Child {
  const own = kit.drawers?.[type];
  if (own) return own.fill(o);
  if (type === 'choice') return h('select', { 'aria-label': o.label, onchange: (ev: Event) => o.put((ev.target as HTMLSelectElement).value) }, (o.choices ?? []).map(([v, words]) => h('option', { value: v, selected: v === o.now }, words)));
  if (type === 'text' || type === 'regex' || type === 'sum')
    return wordsField({ value: o.now, label: o.label, known: o.known, forms: kit.tables.forms, put: o.put, live: o.live, regex: type === 'regex', placeholder: type === 'regex' ? '^(?P<title>.+) (\\d+)' : type === 'sum' ? '({1} - 1) // 10 + 1' : undefined });
  return h('input', { type: type === 'date' ? 'date' : 'text', autocapitalize: 'off', autocomplete: 'off', inputmode: type === 'number' ? 'numeric' : null, value: o.now, 'aria-label': o.label, maxlength: 200,
    [o.live && type !== 'name' ? 'oninput' : 'onchange']: (ev: Event) => o.put((ev.target as HTMLInputElement).value) });
}
/** `asks`: whether there are variables here, for what its brackets catch. */
export const regexHelp = (asks = true, cased = false): HTMLElement => help(!asks ? t('한글은 [가-힣], 숫자는 \\d 로 씁니다. 큰 글자와 작은 글자는 같게 봅니다.') : t('한글은 [가-힣], 숫자는 \\d 로 씁니다. 큰 글자와 작은 글자는 같게 봅니다. 괄호로 묶은 것은 변수가 되어 그 아래 어느 칸에나 넣을 수 있고, (?P<제목>…) 처럼 쓰면 제목이라는 이름이 붙습니다.') + (cased ? ` ${t('Aa 를 켜면 큰 글자와 작은 글자를 나누어 봅니다.')}` : ` ${t('(?-i:…) 안에서는 나누어 봅니다.')}`));

/** The rows, and what they say now; `changed` whenever a whole condition was written, taken out, or their joining changed (`live`:
 * with each letter). `known`: the variables there are before the first of them; `sample`: what one that is caught here holds in an example. */
export function conditions(kit: Kit, start: Where, changed: (w: Where) => void, { live = false, known = () => variables(kit.tables), sample = () => undefined }: { live?: boolean; known?: () => Variable[]; sample?: (id: string) => string | undefined } = {}): HTMLElement {
  const { tables } = kit;
  const asks = tables.value.ops.length > 0;  // a service with no variables gives nothing to ask of one
  let now: Where = structuredClone(start);
  let again: (() => void)[] = [];  // of each row: the variables it may ask about, drawn anew
  const el = h('div', { class: 'conditions' });
  const filled = (c: Condition): boolean => { const v = opOf(tables, c).value; return v === 'none' || !!kit.drawers?.[v]?.blank || !!c.value; };
  const say = (): void => changed({ any: now.any, of: now.of.filter(filled) });
  /** What is known to a row: with what the ones above it catch. */
  const above = (i: number): Variable[] => { if (!asks) return []; const mine = catches(tables, now.of.slice(0, i)), before = known(); return [...mine.map(id => ({ ...variable(tables, id), sample: sample(id) })), ...before.filter(v => !mine.includes(v.id))]; };
  const plain = (o: Op): string => (o.value === 'choice' ? o.choices[0]?.[0] ?? '' : '');

  /** Whether IMG and img are the same to it. */
  const apart = (c: Condition, i: number): HTMLElement => {
    const b = h('button', { type: 'button', class: 'secondary apart', title: t('대소문자 구분'), 'aria-label': t('대소문자 구분'), 'aria-pressed': String(!!c.case), onclick: () => {
      const { case: was, ...rest } = now.of[i];
      now.of[i] = was ? rest : { ...rest, case: true };
      b.ariaPressed = String(!was);
      say();
    } }, 'Aa');
    return b;
  };
  const row = (c: Condition, i: number): HTMLElement => {
    const field = fieldOf(tables, c), op = opOf(tables, c), label = c.field === VARIABLE ? variable(tables, c.what ?? '').label : field.label;
    const which = h('select', { 'aria-label': t('무엇을') });
    const offer = (): void => {
      const all = above(i), mine = c.what && !all.some(v => v.id === c.what) ? [variable(tables, c.what)] : [];
      replace(which, h('optgroup', { label: kit.thing }, tables.fields.filter(f => f.id === c.field || f.ops.some(o => o.value !== 'choice' || o.choices.length)).map(f => h('option', { value: f.id, selected: f === field }, f.label))),
        asks && h('optgroup', { label: tables.value.label }, [...mine, ...all].map(v => h('option', { value: `=${v.id}`, selected: c.field === VARIABLE && v.id === c.what }, v.label))));
    };
    offer();
    again[i] = offer;
    which.addEventListener('change', () => {
      const to = which.value.startsWith('=') ? which.value.slice(1) : null, f = to === null ? tables.fields.find(x => x.id === which.value)! : tables.value;
      const o = (to !== null && c.field === VARIABLE && f.ops.find(x => x.id === c.op)) || f.ops[0];
      now.of[i] = { field: f.id, op: o.id, value: to !== null && c.field === VARIABLE ? c.value : plain(o), ...(to !== null && { what: to }) };
      draw(i); say();
    });
    const how = (field.ops.length > 1 || op.label !== '{}') && h('select', { 'aria-label': t('어떻게') }, field.ops.map(o => h('option', { value: o.id, selected: o === op }, o.label.replace('{}', '…').trim())));
    if (how) how.addEventListener('change', () => { const o = field.ops.find(x => x.id === how.value)!; const { case: apart, ...rest } = now.of[i]; now.of[i] = { ...rest, op: o.id, value: o.value === op.value ? rest.value : plain(o), ...(apart && o.cased && { case: true }) }; draw(i); say(); });
    const put = (v: string): void => { now.of[i] = { ...now.of[i], value: v }; if (op.value === 'regex') for (const x of again.slice(i + 1)) x(); say(); };
    const field_ = op.value !== 'none' && filling(kit, op.value, { now: c.value, label, known: () => above(i), put, live, choices: op.choices });
    return h('div', { class: 'condition', role: 'group' }, which, op.cased ? h('div', { class: 'condition-text' }, field_, apart(c, i)) : field_, how, op.value === 'regex' && regexHelp(asks, op.cased),
      button(t('빼기'), () => { now.of.splice(i, 1); draw(); say(); }, 'link'));
  };
  const more = (): void => { const f = tables.fields[0]; now = { ...now, of: [...now.of, { field: f.id, op: f.ops[0].id, value: '' }] }; draw(now.of.length - 1); };
  const draw = (focus = -1): void => {
    again = [];
    replace(el, now.of.length > 1 && choice([['all', t('모두 맞을 때')], ['any', t('하나라도 맞을 때')]], now.any ? 'any' : 'all', v => { now.any = v === 'any'; say(); }, { 'aria-label': t('조건을 잇는 법') }),
      now.of.map(row), button(t('조건 추가'), more, 'secondary'));
    if (focus >= 0) el.querySelectorAll('.condition')[focus]?.querySelector<HTMLElement>('input, select')?.focus();
  };
  draw();
  return el;
}
