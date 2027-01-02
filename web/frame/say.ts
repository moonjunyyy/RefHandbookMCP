// How a time, a size and a number are written, in one place for every page (docs/frame.md §1.7 R25). There were nine ways of
// writing a time: a list of files in twenty-four hours, a run in 오전 · 오후 with a nought before the month, the sign-in's pages as
// 2026-12-30 02:02. A record or a list says a time in figures, `when`; a heading or a sentence says its day in words
// (12월 30일 수요일), by `dayWord`.

import { locale, t } from './i18n';

const CLOCK = { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' } as const;
const dayOf = (d: Date, zone?: string, always = false): Intl.DateTimeFormatOptions => {
  const year = (x: Date) => x.toLocaleDateString('en', { year: 'numeric', timeZone: zone });
  return { ...(always || year(d) !== year(new Date()) ? { year: 'numeric' } : {}), month: 'numeric', day: 'numeric', timeZone: zone };
};

/** A day ('YYYY-MM-DD') as it is said from `today` (its key on the same clock): 오늘 · 내일 · 어제, a day of the coming week by
 * its name, else the day in words as R25 has it (12월 30일 수요일, the year only when it is not today's). The one way a day is
 * named over a group of rows (a to-do's day, the calendar's list, the heads of a list by date: web/shared/1/dated.ts) and
 * in a sentence about when. */
export function dayWord(day: string, today: string): string {
  const at = (s: string): Date => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d); };
  const d = at(day), n = Math.round((d.getTime() - at(today).getTime()) / 864e5);
  if (n === 0) return t('오늘');
  if (n === 1) return t('내일');
  if (n === -1) return t('어제');
  if (n > 1 && n < 7) return d.toLocaleDateString(locale(), { weekday: 'long' });
  return d.toLocaleDateString(locale(), { ...(d.getFullYear() === at(today).getFullYear() ? {} : { year: 'numeric' }), month: 'long', day: 'numeric', weekday: 'long' });
}

/** A moment: `12. 3. 03:10`, with its year when that is not this one. `zone`: the clock it is read on (a camera's own). */
export const moment = (d: Date, zone?: string): string => d.toLocaleString(locale(), { ...dayOf(d, zone), ...CLOCK });

/** A day in figures: `12. 3.`, with its year when that is not this one. */
export const day = (d: Date): string => d.toLocaleDateString(locale(), dayOf(d));

/** The hour alone: `03:10`. */
export const clock = (d: Date): string => d.toLocaleTimeString(locale(), CLOCK);

/** A moment in a list looked through for what is new: today's by its hour, an older one by its day. */
export const brief = (d: Date): string => (d.toDateString() === new Date().toDateString() ? clock(d) : day(d));

/** A moment the services say, in seconds; a dash when there is none. */
export const when = (ts: number | null | undefined): string => (ts ? moment(new Date(ts * 1000)) : '-');

/** The whole of a moment, for the words that show when the pointer rests on a short one. */
export const whole = (d: Date): string => d.toLocaleString(locale(), { dateStyle: 'long', timeStyle: 'medium', hourCycle: 'h23' });

export const num = (n: number | null | undefined): string => (n ? n.toLocaleString(locale()) : '-');

const UNITS = ['B', 'KB', 'MB', 'GB', 'TB'];
/** A size in bytes as a person reads it: `1.4 MB`. */
export function size(n: number): string {
  let i = 0, v = n;
  while (v >= 1024 && i < UNITS.length - 1) { v /= 1024; i++; }
  return `${v.toLocaleString(locale(), { maximumFractionDigits: v < 10 && i > 0 ? 1 : 0 })} ${UNITS[i]}`;
}
