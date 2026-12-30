// What the books' pages share: the service, its shapes (portal/budget.py says what each is), money in words, and the two bars of a category.

import { api, dayKey, lang, locale } from '/auth/static/site.js';
import type { Child } from '/auth/static/site.js';
import type { Bar, Fact, Row, Scale } from '/apps/site/shared/1/spans.js';
import { t } from './i18n';

export const budget = api('/budget/api/v1');

export type Side = 'out' | 'in';
export type Span = 'month' | 'year' | 'all';
export interface Where { path: string; line: number; was: string }
export interface Item extends Where { day: string; month: string; what: string; category: string; amount: number; side: Side }
export interface Group { category: string; plan: number | null; spent: number; at: Where | null; items: Item[] }
export interface Column { n: number; name: string }
export interface Table extends Where { kind: 'plan' | 'spent'; side: Side; over: string[]; rows: number; flipped: boolean; columns: { role: string; name: string }[] }
export interface View {
  vault: string; folder: string; opens: Span; span: Span; at: string; currency: string; note: { path: string; there: boolean };
  plan_of: '' | 'month' | 'months' | 'year' | 'any' | 'sum'; left: number; elsewhere: number;
  out: Group[]; in: Group[]; others: { currency: string; out: number; in: number; n: number }[];
  unread: (Where & { why: string; text: string; counted: boolean })[]; unknown: (Where & { over: string[]; broken: boolean; head: string[]; rows: number })[];
  doubts: (Where & { role: string; columns: Column[] })[]; sums: (Where & { said: number; counted: number })[];
  tables: Table[]; categories: string[]; months: { month: string; plan: number | null; spent: number; in: number }[];
}
export interface Book { id: string; label: string; name: string; vault: string; in: string; shared: boolean; folder: string; months: number; notes: number; last: string }
export interface Books { books: Book[]; vaults: { id: string; name: string; shared: boolean }[]; folder: string }
export interface Line { day: string; category: string; guessed: boolean; what: string; amount: number | null; side: Side; currency: string; why: string; text: string; there: boolean; fresh: boolean }
export interface Reading { rows: Line[]; more: number; columns: { role: string; name: string }[] | null; doubt: { role: string; columns: Column[] } | null }
export interface Undo { notes: string[]; undo: { path: string; text: string | null; sha256: string }[] }

export const today = (): string => dayKey(new Date());
export const count = (n: number): string => (n ? n.toLocaleString(locale()) : '0');

/** An amount, in the book's currency where it says one. */
export function money(n: number, currency = ''): string {
  const even = Number.isInteger(n), digits = { minimumFractionDigits: even ? 0 : 2, maximumFractionDigits: 2 };
  if (!currency) return n.toLocaleString(locale(), digits);
  if (currency === 'KRW' && lang() === 'ko') return `${n.toLocaleString(locale(), digits)}원`;  // i18n: data
  return n.toLocaleString(locale(), { style: 'currency', currency, ...digits });
}
export const dateWord = (day: string): string => (day ? new Date(`${day}T12:00`).toLocaleDateString(locale(), { month: 'numeric', day: 'numeric', weekday: 'short' }) : t('날짜 없음'));
export const monthWord = (month: string, year = true): string => new Date(`${month}-15T12:00`).toLocaleDateString(locale(), year ? { year: 'numeric', month: 'long' } : { month: 'short' });
export function plus(month: string, n: number): string {
  const d = new Date(`${month}-15T12:00`);
  d.setMonth(d.getMonth() + n);
  return dayKey(d).slice(0, 7);
}

/** The marks of a scale of amounts: round ones, as many as are read at a glance. */
export function amounts(hi: number): Scale {
  const rough = hi / 4 || 1, ten = 10 ** Math.floor(Math.log10(rough)), step = [1, 2, 5, 10].map(x => x * ten).find(x => x >= rough) ?? rough;
  const marks: Scale['marks'] = [];
  for (let at = 0; at < hi; at += step) marks.push({ at, word: at.toLocaleString(locale(), { notation: 'compact', maximumFractionDigits: 1 }) });
  return { lo: 0, hi: hi || 1, marks };
}
export const highest = (groups: { plan: number | null; spent: number }[]): number => Math.max(0, ...groups.map(g => Math.max(g.plan ?? 0, g.spent))) * 1.02;

export interface Told { currency: string; side?: Side; left?: number; open?: () => void; more?: Fact[]; name?: Child }

/** A category, or all of them, as two bars: what was planned, and under it what came of it; past the plan in the colour of a warning, but
 *  for what came in. `left`: days of the time that are still to come, today with them. */
export function row(id: string, title: string, g: { plan: number | null; spent: number }, { currency, side = 'out', left = 0, open, more = [], name = title }: Told): Row {
  const m = (n: number): string => money(n, currency), { plan, spent } = g, rest = plan === null ? null : plan - spent, over = rest !== null && rest < 0;
  const bars: Bar[] = [];
  if (plan) bars.push({ as: 'plan', from: 0, to: plan });
  if (spent > 0) bars.push({ as: 'real', from: 0, to: over && side === 'out' ? plan! : spent });
  if (over && side === 'out') bars.push({ as: 'over', from: plan!, to: spent });
  const facts: (Fact | false)[] = [
    plan !== null && { name: t('계획'), as: 'plan', text: m(plan) },
    { name: side === 'out' ? t('쓴 돈') : t('들어온 돈'), as: 'real', text: m(spent) },
    rest !== null && (over ? { name: side === 'out' ? t('넘긴 돈') : t('더 들어온 돈'), as: side === 'out' ? 'over' as const : undefined, text: m(-rest) } : { name: side === 'out' ? t('남은 돈') : t('아직 안 들어온 돈'), text: m(rest) }),
    side === 'out' && rest !== null && rest > 0 && left > 1 && { name: t('하루에'), text: t('남은 {n}일 동안 {amount}', { n: left, amount: m(Math.floor(rest / left)) }) },
    ...more];
  return { id, title, name, bars, facts: facts.filter(f => !!f), bad: over && side === 'out', open,
    said: rest === null ? (spent ? m(spent) : '') : !rest ? t('다 씀') : over ? (side === 'out' ? t('{amount} 넘음', { amount: m(-rest) }) : `+${m(-rest)}`) : t('{amount} 남음', { amount: m(rest) }) };
}

/** What the categories of one side come to. */
export const whole = (groups: Group[]): { plan: number | null; spent: number } => ({
  plan: groups.some(g => g.plan !== null) ? groups.reduce((n, g) => n + (g.plan ?? 0), 0) : null, spent: groups.reduce((n, g) => n + g.spent, 0) });

/** Days left of the month, today with them; none of a month that is over or to come. */
export function daysLeft(at: string, now = new Date()): number {
  if (dayKey(now).slice(0, 7) !== at) return 0;
  return new Date(now.getFullYear(), now.getMonth() + 1, 0).getDate() - now.getDate() + 1;
}
