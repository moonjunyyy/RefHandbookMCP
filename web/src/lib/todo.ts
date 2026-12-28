// What every place that shows a to-do shares (docs/todo.md): the to-do as the calendar service gives it, the words for its
// days and its time, and taking time for one on the calendar. The page is pages/todo.ts, the lists of the main page and the
// day lib/tasks.ts, and what is linked to a thing lib/linked.ts; what other apps use of all this is parts/todo.ts.

import { api, dialog, h } from '/auth/static/site.js';
import { t } from '../i18n/todo';

export const cal = api('/calendar/api/v1');

export interface Block { id: string; cal: string; summary: string; start: string; end: string; allday: boolean }
export interface Task { id: string; text: string; done: boolean; state: '' | 'doing'; day: string; due: string; due_at: string; note: string;
                        est: number; star: boolean; rrule: string; parent: string; rank: number; done_at: number; updated: number;
                        group: string; assignee: string; by: string; blocks: Block[] }

const pad = (n: number) => String(n).padStart(2, '0');
export const dayKey = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
export const fromDay = (s: string) => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d); };
export const todayKey = () => dayKey(new Date());
/** A day so many days from another. */
export const plus = (day: string, n: number) => { const d = fromDay(day); d.setDate(d.getDate() + n); return dayKey(d); };
export const daysBetween = (a: string, b: string) => Math.round((fromDay(b).getTime() - fromDay(a).getTime()) / 864e5);
export const toUtc = (d: Date) => d.toISOString().replace(/\.\d{3}Z$/, 'Z');
export const hm = (d: Date) => d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
export const hourOf = (instant: string) => { const d = new Date(instant); return `${pad(d.getHours())}:${pad(d.getMinutes())}`; };

/** The day a to-do comes up: the day it is meant for, else the day it is due; whichever is first. */
export const comes = (x: Pick<Task, 'day' | 'due'>) => [x.day, x.due].filter(Boolean).sort()[0] ?? '';
/** How many days it is past due (0: it is not). */
export const lateBy = (x: Pick<Task, 'due' | 'done'>, today = todayKey()) => (x.due && !x.done ? Math.max(0, daysBetween(x.due, today)) : 0);

/** When a to-do comes up (`on`), and how it is said beside it: how late it is, else its day. */
export function said(x: Pick<Task, 'day' | 'due' | 'done'>, today = todayKey()): { on: string; text: string; tone: '' | 'warn' | 'bad' } {
  const on = comes(x), late = lateBy(x, today);
  return late ? { on, text: t('{n}일 지남', { n: late }), tone: 'bad' } : { on, text: on && dayWord(on, today), tone: on === today ? 'warn' : '' };
}

/** A day, as it is said from today. */
export function dayWord(day: string, today = todayKey()): string {
  const n = daysBetween(today, day);
  if (n === 0) return t('오늘');
  if (n === 1) return t('내일');
  if (n === -1) return t('어제');
  const d = fromDay(day);
  if (n > 1 && n < 7) return d.toLocaleDateString(undefined, { weekday: 'long' });
  return d.toLocaleDateString(undefined, { ...(d.getFullYear() === new Date().getFullYear() ? {} : { year: 'numeric' }), month: 'long', day: 'numeric' });
}

/** Minutes, as they are said: 45분, 1시간 30분. */
export function timeWord(minutes: number): string {
  const hours = Math.floor(minutes / 60), rest = minutes % 60;
  return hours && rest ? t('{h}시간 {m}분', { h: hours, m: rest }) : hours ? t('{h}시간', { h: hours }) : t('{m}분', { m: rest });
}
export const lengthOf = (b: Block) => Math.round((new Date(b.end).getTime() - new Date(b.start).getTime()) / 60000);

/** Take time for a to-do: an event of the person's own at that hour, linked to it. */
export const takeTime = (x: Pick<Task, 'id'>, start: Date, minutes?: number): Promise<{ event: Block; task: Task }> =>
  cal.post(`/tasks/${x.id}/block`, { start: toUtc(start), day: dayKey(start), ...(minutes ? { end: toUtc(new Date(start.getTime() + minutes * 60000)) } : {}) });

/** The next hour that begins, on a day (today: from now on; another: nine in the morning). */
function nextHour(day: string): string {
  const now = new Date();
  return day === todayKey() ? `${pad(Math.min(23, now.getHours() + 1))}:00` : '09:00';
}

/** Ask when, and take the time. True when it was taken. */
export async function askTime(x: Task): Promise<boolean> {
  const today = todayKey();
  const on = x.day && x.day >= today ? x.day : x.due && x.due >= today ? x.due : today;
  const day = h('input', { type: 'date', name: 'day', value: on, required: true });
  const at = h('input', { type: 'time', name: 'at', value: nextHour(on), required: true });
  const length = h('select', { name: 'length' }, [...new Set([...LENGTHS, x.est || 60])].sort((a, b) => a - b)
    .map(n => h('option', { value: n, selected: n === (x.est || 60) }, timeWord(n))));
  const ok = await dialog(t('시간 잡기'), h('div', { class: 'fields' }, h('p', { class: 'wide' }, x.text),
    h('label', null, t('날짜'), day), h('label', null, t('시작'), at), h('label', null, t('길이'), length)), { ok: t('잡기') });
  if (!ok || !day.value || !at.value) return false;
  await takeTime(x, new Date(`${day.value}T${at.value}`), Number(length.value));
  return true;
}
export const LENGTHS = [15, 30, 45, 60, 90, 120, 180, 240, 360, 480];
