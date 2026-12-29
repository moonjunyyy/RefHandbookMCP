// Conditions of a photo, as rows to fill in: what is asked of it, and its value. The page knows none of them itself: what can
// be asked, how it reads and what kind of value it takes is the service's table (portal/photorules.py FIELDS).

import { button, choice, h, help, replace } from '/auth/static/site.js';
import type { Json } from '/auth/static/site.js';
import { t } from './i18n';
import { folderName, pickFolder } from './lib';
import type { Library } from './lib';

export interface Condition { field: string; op: string; value: string }
export interface Where { any: boolean; of: Condition[] }
export interface Op { id: string; label: string; value: 'text' | 'regex' | 'folder' | 'number' | 'date' | 'choice' | 'none'; choices: [string, string][] }
export interface Tables { kinds: { id: string; label: string; about: string; options: Record<string, Json> }[]; how: [string, string][]; fields: { id: string; label: string; ops: Op[] }[];
                          blocks: { id: string; label: string; about: string; exits: [string, string][] }[]; levels: [string, string][]; places: [string, string][] }

export const NONE: Where = { any: false, of: [] };
const opOf = (tables: Tables, c: Condition): Op => { const f = tables.fields.find(x => x.id === c.field)!; return f.ops.find(o => o.id === c.op) ?? f.ops[0]; };

/** What a regular expression of these conditions catches, as a folder's name may hold it: 1, 2 …, and the ones with a name. */
export function catches(tables: Tables, w: Where): string[] {
  return [...new Set(w.of.filter(c => opOf(tables, c).value === 'regex').flatMap(c => {
    try { const m = new RegExp(`${c.value.replace(/\(\?P</g, '(?<')}|`, 'u').exec('')!; return [...m.slice(1).map((_, i) => String(i + 1)), ...Object.keys(m.groups ?? {})]; } catch { return []; }
  }))];
}

/** A condition as it reads: 파일 이름에 … 이(가) 들어 있음. */
export function reads(tables: Tables, c: Condition): string {
  const o = opOf(tables, c), v = o.choices.find(x => x[0] === c.value)?.[1] ?? (o.value === 'folder' ? folderName(c.value) : c.value);
  return `${tables.fields.find(x => x.id === c.field)!.label}: ${o.label.replace('{}', v)}`;
}

/** The rows, and what they say now; `changed` whenever a whole condition was written, taken out, or their joining changed
 * (`live`: with each letter). */
export function conditions(lib: Library, tables: Tables, start: Where, changed: (w: Where) => void, live = false): HTMLElement {
  let now: Where = structuredClone(start);
  const el = h('div', { class: 'conditions' });
  const filled = (c: Condition): boolean => opOf(tables, c).value === 'none' || opOf(tables, c).value === 'folder' || !!c.value;
  const say = (): void => changed({ any: now.any, of: now.of.filter(filled) });
  const row = (c: Condition, i: number): HTMLElement => {
    const field = tables.fields.find(f => f.id === c.field)!, op = opOf(tables, c);
    const plain = (o: Op): string => (o.value === 'choice' ? o.choices[0]?.[0] ?? '' : '');
    const which = h('select', { 'aria-label': t('무엇을') }, tables.fields.filter(f => f.id === c.field || f.ops.some(o => o.value !== 'choice' || o.choices.length)).map(f => h('option', { value: f.id, selected: f === field }, f.label)));
    which.addEventListener('change', () => { const f = tables.fields.find(x => x.id === which.value)!; now.of[i] = { field: f.id, op: f.ops[0].id, value: plain(f.ops[0]) }; draw(i); say(); });
    const how = (field.ops.length > 1 || op.label !== '{}') && h('select', { 'aria-label': t('어떻게') }, field.ops.map(o => h('option', { value: o.id, selected: o === op }, o.label.replace('{}', '…').trim())));
    if (how) how.addEventListener('change', () => { const o = field.ops.find(x => x.id === how.value)!; now.of[i] = { ...c, op: o.id, value: o.value === op.value ? c.value : plain(o) }; draw(i); say(); });
    const put = (v: string): void => { now.of[i] = { ...now.of[i], value: v }; say(); };
    const value = op.value === 'choice' ? h('select', { 'aria-label': field.label, onchange: (ev: Event) => put((ev.target as HTMLSelectElement).value) }, op.choices.map(([v, label]) => h('option', { value: v, selected: v === c.value }, label)))
      : op.value === 'folder' ? button(folderName(c.value), async () => { const f = await pickFolder(lib, t('폴더 고르기'), { now: c.value, any: true }); if (f !== null) { put(f); draw(i); } }, 'secondary')
      : op.value !== 'none' && h('input', { type: op.value === 'date' ? 'date' : 'text', class: op.value === 'regex' ? 'regex' : null, spellcheck: op.value === 'regex' ? 'false' : null, autocapitalize: 'off', autocomplete: 'off', inputmode: op.value === 'number' ? 'numeric' : null, value: c.value, 'aria-label': field.label, maxlength: 200,
        placeholder: op.value === 'regex' ? '^(?P<title>.+) (\\d+)' : null, [live ? 'oninput' : 'onchange']: (ev: Event) => put((ev.target as HTMLInputElement).value) });
    return h('div', { class: 'condition', role: 'group' }, which, value, how, op.value === 'regex' && help(t('한글은 [가-힣], 숫자는 \\d 로 씁니다. 큰 글자와 작은 글자는 같게 봅니다. 괄호로 묶은 것은 폴더 이름에 {1}, {2} 로, (?P<제목>…) 처럼 이름을 붙이면 {제목} 으로 쓸 수 있습니다.')), button(t('빼기'), () => { now.of.splice(i, 1); draw(); say(); }, 'link'));
  };
  const more = (): void => { const f = tables.fields[0]; now = { ...now, of: [...now.of, { field: f.id, op: f.ops[0].id, value: '' }] }; draw(now.of.length - 1); };
  const draw = (focus = -1): void => {
    replace(el, now.of.length > 1 && choice([['all', t('모두 맞을 때')], ['any', t('하나라도 맞을 때')]], now.any ? 'any' : 'all', v => { now.any = v === 'any'; say(); }, { 'aria-label': t('조건을 잇는 법') }),
      now.of.map(row), button(now.of.length ? t('조건 하나 더') : t('조건 더하기'), more, 'link'));
    if (focus >= 0) el.querySelectorAll('.condition')[focus]?.querySelector<HTMLElement>('input, select')?.focus();
  };
  draw();
  return el;
}
