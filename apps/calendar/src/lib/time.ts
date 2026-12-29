// What every place that shows the calendar shares: its times in the browser's zone (the service keeps UTC), the events of a run
// of days with their calendars' colours, a day's in order, how they stand beside each other on the hours, and how long they take.

import { api, dayKey, locale } from '/auth/static/site.js';

export const cal = api('/calendar/api/v1');
export interface Calendar { id: string; name: string; color: string }
export interface Occurrence { id: string; cal: string; summary: string; location: string; start: string; end: string; allday: boolean;
                              tasks?: { id: string; text: string; done: boolean }[] }

/** A local instant as the service keeps it: UTC, seconds, Z. */
export const toUtc = (d: Date): string => d.toISOString().replace(/\.\d{3}Z$/, 'Z');
/** What the service gave (an instant, or a day at its local midnight) as a local Date. */
export function fromServer(s: string): Date {
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d); }
  return new Date(s);
}
export const hm = (d: Date): string => d.toLocaleTimeString(locale(), { hour: '2-digit', minute: '2-digit' });
export const addDays = (d: Date, n: number): Date => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
export const midnight = (d: Date): Date => new Date(d.getFullYear(), d.getMonth(), d.getDate());
/** Monday of the week that holds `d`. */
export const monday = (d: Date): Date => addDays(midnight(d), -((d.getDay() + 6) % 7));
export const minutesOf = (d: Date): number => d.getHours() * 60 + d.getMinutes();
const DAY = 24 * 60;

/** The days an event covers, as local keys (an all-day end is exclusive). */
export function daysOf(o: Pick<Occurrence, 'start' | 'end' | 'allday'>): string[] {
  const out: string[] = [], start = fromServer(o.start), end = fromServer(o.end);
  const last = new Date(o.allday ? end.getTime() - 1 : Math.max(end.getTime() - 1, start.getTime()));
  for (let d = midnight(start); d <= last; d = addDays(d, 1)) out.push(dayKey(d));
  return out;
}
/** A day's events in order: all-day first, then by start. */
export const onDay = <T extends Occurrence>(list: T[], key: string): T[] =>
  list.filter(o => daysOf(o).includes(key)).sort((a, b) => Number(b.allday) - Number(a.allday) || a.start.localeCompare(b.start));

/** The events of [from, to), with their calendars' colours; `only`: those of one calendar, when it is one the person has (a
 * calendar that is gone means all of them). */
export async function occurrences(from: Date, to: Date, only = ''): Promise<{ list: Occurrence[]; colour: (o: Occurrence) => string }> {
  const [cals, evs] = await Promise.all([cal.get('/calendars'), cal.get(`/events?from=${toUtc(from)}&to=${toUtc(to)}`)]);
  const colours = new Map((cals.calendars as Calendar[]).map(c => [c.id, c.color]));
  const all = evs.events as Occurrence[];
  return { list: colours.has(only) ? all.filter(o => o.cal === only) : all, colour: o => colours.get(o.cal) ?? '' };
}

/** A timed event on a day's hours, in minutes from its midnight, and its lane among those it overlaps. */
export interface Stand<T> { o: T; from: number; to: number; lane: number; lanes: number }
/** Where a day's timed events stand: one takes the first lane free at its start, and those that overlap share the width.
 * `least`: the minutes the shortest is drawn as. */
export function stands<T extends Pick<Occurrence, 'start' | 'end'>>(timed: T[], key: string, least = 15): Stand<T>[] {
  const all = timed.map(o => {
    const s = fromServer(o.start), e = fromServer(o.end), from = dayKey(s) === key ? minutesOf(s) : 0;
    return { o, from, to: dayKey(e) === key ? Math.max(minutesOf(e), from + least) : DAY, lane: 0, lanes: 1 };
  }).sort((a, b) => a.from - b.from || b.to - a.to);
  const ends: number[] = [];
  let cluster: Stand<T>[] = [];
  const close = (): void => { for (const x of cluster) x.lanes = ends.length; cluster = []; ends.length = 0; };
  for (const x of all) {
    if (cluster.length && x.from >= Math.max(...ends)) close();
    const free = ends.findIndex(end => end <= x.from);
    x.lane = free < 0 ? ends.length : free;
    ends[x.lane] = x.to;
    cluster.push(x);
  }
  close();
  return all;
}
/** The minutes of a day some events take; what two of them share counts once. */
export function taken(timed: Pick<Occurrence, 'start' | 'end'>[], key: string): number {
  let sum = 0, until = 0;
  for (const x of stands(timed, key, 0)) { sum += Math.max(0, x.to - Math.max(x.from, until)); until = Math.max(until, x.to); }
  return sum;
}
