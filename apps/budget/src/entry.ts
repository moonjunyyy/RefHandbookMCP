// What was spent, written: a line typed, or a statement pasted as it is. Either is read by the service while it is written and stands
// under the field as it was understood, where each part can be put right before it goes into the note.

import { button, flash, h, message, replace } from '/auth/static/site.js';
import type { Child } from '/auth/static/site.js';
import { t } from './i18n';
import { budget, count, money, today } from './lib';
import type { Line, Reading, Side, Undo } from './lib';

const PAUSE = 250;   // ms of quiet before what is written is read
const ROLES = { date: () => t('날짜'), category: () => t('분류'), what: () => t('내용'), amount: () => t('금액'), out: () => t('나간 돈'), in: () => t('들어온 돈'), plan: () => t('계획'), real: () => t('쓴 돈'), side: () => t('들고 남'), state: () => t('상태') } as Record<string, () => string>;
export const roleWord = (role: string): string => ROLES[role]?.() ?? role;
/** How the columns of a table were read: which of them is what. */
export const columnsWord = (columns: { role: string; name: string }[]): string => columns.map(c => (roleWord(c.role) === c.name ? c.name : `${roleWord(c.role)} ← ${c.name}`)).join(' · ');

export interface Fields { el: HTMLElement[]; value(): { day: string; category: string; what: string; amount: string; side: Side }; ok(): boolean; category: HTMLInputElement; amount: HTMLInputElement }

/** The parts of one thing spent, each in a field. `list`: the id of the list the categories are offered from. */
export function fields(x: { day: string; category: string; what: string; amount: number | null; side: Side; currency?: string }, list: string): Fields {
  const day = h('input', { type: 'date', value: x.day, required: true, 'aria-label': t('날짜') });
  const category = h('input', { type: 'text', value: x.category, list, placeholder: t('분류'), 'aria-label': t('분류'), autocomplete: 'off' });
  const what = h('input', { type: 'text', value: x.what, placeholder: t('내용'), 'aria-label': t('내용'), autocomplete: 'off' });
  const amount = h('input', { type: 'text', inputmode: 'decimal', value: x.amount === null ? '' : money(x.amount), placeholder: t('금액'), 'aria-label': t('금액'), required: true, autocomplete: 'off' });
  const side = h('select', { 'aria-label': t('들고 남') }, h('option', { value: 'out', selected: x.side === 'out' }, t('쓴 돈')), h('option', { value: 'in', selected: x.side === 'in' }, t('들어온 돈')));
  return { el: [day, category, what, amount, side], category, amount, ok: () => !!day.value && !!amount.value.trim(),
    value: () => ({ day: day.value, category: category.value.trim(), what: what.value.trim(), amount: amount.value.trim(), side: side.value as Side }) };
}

export interface Entry { el: HTMLElement; focus(): void }

/** `written`: what was done to the notes, and the day of the first that was written. */
export function entry(where: () => Record<string, unknown>, list: string, written: (did: Undo, n: number, day: string) => Promise<void>): Entry {
  const field = h('textarea', { rows: 1, placeholder: t('점심 12,000 식비'), 'aria-label': t('쓴 것 적기') });
  const under = h('div', { class: 'budget-read', 'aria-live': 'polite' });
  const el = h('form', { class: 'budget-entry' }, h('div', { class: 'budget-field' }, field, h('button', { type: 'submit' }, t('적기'))), under);
  let quiet = 0, asked = 0, read = '', take: number | null = null;
  let rows: { on: HTMLInputElement; x: Line; f: Fields }[] = [];

  const grow = (): void => { field.style.height = 'auto'; field.style.height = `${Math.min(field.scrollHeight + 2, 9 * 24)}px`; };
  const clear = (): void => { field.value = ''; read = ''; take = null; rows = []; replace(under); grow(); };
  const chosen = (): typeof rows => rows.filter(r => r.on.checked);

  async function look(): Promise<void> {
    const text = field.value, mine = ++asked;
    if (!text.trim()) { clear(); return; }
    const got: Reading = await budget.post('/read', { ...where(), text, take });
    if (mine !== asked) return;
    read = text;
    draw(got);
  }
  function draw(got: Reading): void {
    rows = got.rows.map(x => {
      const on = h('input', { type: 'checkbox', checked: !x.there && !x.why, 'aria-label': t('적기') }), f = fields(x, list);
      on.addEventListener('change', tell);
      f.amount.addEventListener('input', () => { if (x.why && f.amount.value.trim()) on.checked = true; tell(); });
      f.category.addEventListener('change', () => {  // what is called the same is of the same category, where nothing was said yet
        for (const r of rows) if (r.f !== f && !r.f.category.value && r.x.what && r.x.what === x.what) r.f.category.value = f.category.value;
      });
      return { on, x, f };
    });
    const one = rows.length === 1 && !got.columns;
    if (one) rows[0].on.checked = true;
    const every = h('input', { type: 'text', list, placeholder: t('분류'), 'aria-label': t('고른 것 모두의 분류'), autocomplete: 'off' });
    const all = button(t('고른 것 모두에'), () => { for (const r of chosen()) r.f.category.value = every.value.trim(); }, 'secondary');
    replace(under,
      got.columns && h('p', { class: 'small muted' }, columnsWord(got.columns)),
      got.doubt && h('p', { class: 'budget-ask' }, h('label', null, t('금액의 칸'), ' ', h('select', { onchange: (ev: Event) => { take = Number((ev.target as HTMLSelectElement).value); void look().catch(e => flash('error', message(e))); } },
        got.doubt.columns.map((c, i) => h('option', { value: String(c.n), selected: take === null ? i === 0 : c.n === take }, c.name))))),
      h('ul', { class: `budget-lines${one ? ' one' : ''}` }, rows.map(({ on, x, f }) => h('li', { class: x.there ? 'there' : null }, !one && on, f.el,
        (x.there || x.why || x.guessed || x.fresh) && h('span', { class: 'small budget-hint' }, x.why ? h('span', { class: 'bad' }, x.why === 'amount' ? t('금액을 찾지 못했습니다') : x.why === 'day' ? t('날짜를 찾지 못했습니다') : x.why === 'cancelled' ? t('취소된 것') : t('금액이 비었습니다'), x.text && x.text !== field.value.trim() ? `: ${x.text}` : '')
          : x.there ? t('이미 적혀 있습니다') : x.fresh ? t('새 분류입니다') : t('분류는 전에 적은 대로입니다'))))),
      got.more > 0 && h('p', { class: 'small muted' }, t('앞의 {n}건만 읽었습니다.', { n: count(rows.length) })),
      !one && h('div', { class: 'actions' }, h('button', { type: 'submit', class: 'budget-put' }, ''), h('span', { class: 'budget-every' }, every, all)));
    tell();
  }
  function tell(): void {
    const put = under.querySelector<HTMLButtonElement>('.budget-put');
    if (put) { put.textContent = t('{n}건 적기', { n: count(chosen().length) }); put.disabled = !chosen().length; }
  }

  field.addEventListener('input', () => { grow(); take = null; clearTimeout(quiet); quiet = window.setTimeout(() => void look().catch(e => flash('error', message(e))), PAUSE); });
  field.addEventListener('keydown', ev => {
    if (ev.key === 'Escape' && field.value) { ev.stopPropagation(); clear(); }
    if (ev.key === 'Enter' && !ev.shiftKey && !ev.isComposing && !field.value.includes('\n')) { ev.preventDefault(); el.requestSubmit(); }
  });
  let busy = false;
  el.addEventListener('submit', async ev => {
    ev.preventDefault();
    if (busy || !field.value.trim()) { field.focus(); return; }
    busy = true;
    try {
      clearTimeout(quiet);
      if (read !== field.value) await look();
      const put = chosen(), bad = put.find(r => !r.f.ok());
      if (bad) { (bad.f.amount.value.trim() ? bad.f.el[0] : bad.f.amount).focus(); return; }
      if (!put.length) return;
      const said = put.map(r => ({ ...r.f.value(), currency: r.x.currency })), did: Undo = await budget.post('/rows', { ...where(), rows: said });
      clear();
      await written(did, said.length, said.map(x => x.day).sort()[0] ?? today());
      field.focus();
    } catch (e) { flash('error', message(e)); } finally { busy = false; }
  });
  return { el, focus: () => field.focus() };
}
export type { Child };
