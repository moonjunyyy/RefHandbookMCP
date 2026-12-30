// What was planned for a to-do against what came of it (docs/todo.md, "Planned and done"), as the shared bars (spans), in
// days from today. The plan is the first one it had, from the day it was meant for to the day it was due, so that putting it off does
// not make it look kept. What is not known is not drawn: one finished, or being done, without a word of when it was begun is a dot on
// its last day.

import { locale } from '/auth/static/site.js';
import type { As, Bar, Fact, Row } from '/apps/site/shared/1/spans.js';
import { timeWord } from '/apps/site/shared/1/time.js';
import { t } from '../i18n';
import { dayKey, daysBetween, fromDay, lengthOf } from './todo';
import type { Task } from './todo';

export interface Came extends Omit<Row, 'name' | 'open'> { task: Task; start: number; end: number; late: number | null }  // late: of one that is done, how many days after its plan

/** Said of an end against the one that was meant, in days. */
export const apart = (n: number): string => (n > 0 ? t('{n}일 늦게', { n }) : n < 0 ? t('{n}일 일찍', { n: -n }) : t('계획대로'));

const day = (at: number | string): string => dayKey(new Date(typeof at === 'number' ? at * 1000 : at));
const date = (key: string): string => fromDay(key).toLocaleDateString(locale(), { month: 'short', day: 'numeric' });
const run = (from: string, to: string): string => (from === to ? date(from) : `${t('{from} – {to}', { from: date(from), to: date(to) })} · ${t('{n}일', { n: daysBetween(from, to) + 1 })}`);

/** The days it had at first. */
const first = (x: Task, field: 'day' | 'due'): string => x.moved.find(m => m.field === field)?.was ?? x[field];

/** The first of the time taken for it on the calendar that is over or on. */
const taken = (x: Task): Task['blocks'] => { const now = new Date(x.done && x.done_at ? x.done_at * 1000 : Date.now()); return x.blocks.filter(b => !b.allday && new Date(b.start) <= now); };

/** Null: neither a plan nor anything that came of it. */
export function came(x: Task, today: string): Came | null {
  const at = (key: string): number => daysBetween(today, key), least = (...keys: string[]): string => keys.filter(Boolean).sort()[0] ?? '';
  // the plan: as it was first, and where it ends by now
  const due = first(x, 'due'), to = due || first(x, 'day'), meant = first(x, 'day') <= to ? first(x, 'day') : '';  // one put off past its due day says nothing of a start
  const from = to && least(meant || day(x.created), to), now = x.due || (due ? '' : x.day);
  // what came of it: the day it was begun, where that is known, and the last day it was at hand
  const slots = taken(x), done = x.done ? day(x.done_at || x.updated) : '';
  const said = least(x.began && day(x.began), slots.length ? day(slots[0].start) : ''), begun = said && done ? least(said, done) : said;
  const last = done || (begun || x.state === 'doing' ? today : '');
  if (!to && !last) return null;
  const over = x.due ? Math.max(0, daysBetween(x.due, done || today)) : 0, past = x.due ? at(x.due) + 1 : Infinity;  // past: the first day after the one it is due

  const bars: Bar[] = [], bar = (as: As, start: number, end: number): void => { bars.push({ as, from: start, to: end }); };
  if (to) bar('plan', at(from), at(to) + 1);
  if (to && now > to) bar('moved', at(to) + 1, at(now) + 1);
  if (begun && at(begun) < past) bar('real', at(begun), Math.min(at(last) + 1, past));
  if (over) bar(last ? 'over' : 'late', past, past + over);
  if (last && !begun) bar('real', at(last) + .5, at(last) + .5);

  const gap = done && to ? daysBetween(to, done) : null, left = now ? daysBetween(today, now) : 0, moves = new Set(x.moved.map(m => m.at)).size;  // both of its days at once are one
  const unsaid = t('시작한 날은 적히지 않음');
  const real = begun ? (done ? run(begun, done) : t('{day}부터', { day: date(begun) })) : done ? `${t('{day}에 끝남', { day: date(done) })} · ${unsaid}` : last ? `${t('하는 중')} · ${unsaid}` : t('아직 시작하지 않음');
  const differ = [meant && begun && t('시작 {how}', { how: apart(daysBetween(from, begun)) }), gap !== null && t('끝 {how}', { how: apart(gap) })].filter(Boolean).join(' · ');
  const time = timeWord(slots.reduce((n, b) => n + lengthOf(b), 0));
  const facts: (Fact | false | '')[] = [
    to && { name: t('계획'), as: 'plan', text: run(from, to) + (meant ? '' : ` · ${t('적은 날부터')}`) },
    moves > 0 && { name: t('옮김'), as: now > to ? 'moved' : undefined, text: t('{n}번', { n: moves }) + (now && now !== to ? ` · ${t('지금은 {day}까지', { day: date(now) })}` : '') },
    { name: t('실제'), as: last ? 'real' : undefined, text: real },
    differ && { name: t('차이'), text: differ },
    over > 0 && { name: t('기한'), as: last ? 'over' : 'late', text: t('{n}일 넘김', { n: over }) },
    slots.length > 0 && { name: t('잡은 시간'), text: x.est ? t('{taken} / 예상 {est}', { taken: time, est: timeWord(x.est) }) : time }];

  return { task: x, id: x.id, title: x.text, bars, facts: facts.filter(f => !!f), late: gap, start: Math.min(...bars.map(b => b.from)), end: Math.max(...bars.map(b => b.to)), bad: over > 0,
    said: gap !== null ? apart(gap) : done ? '' : over ? t('{n}일 지남', { n: over }) : !now ? '' : left < 0 ? t('{n}일 밀림', { n: -left }) : left ? t('{n}일 남음', { n: left }) : t('오늘까지') };
}

/** What they come to: how many of the finished were in time, and by how much the others were not. */
export function sums(all: Came[]): string {
  const ends = all.map(c => c.late).filter(n => n !== null), late = ends.filter(n => n > 0).sort((a, b) => a - b), over = all.filter(c => c.bad && !c.task.done).length;
  const open = over ? ` ${t('지금 {n}개가 기한을 넘겼습니다.', { n: over })}` : '';
  if (!ends.length) return open.trim();
  if (!late.length) return t('끝낸 {n}개가 모두 계획 안에 끝났습니다.', { n: ends.length }) + open;
  const half = late[Math.floor((late.length - 1) / 2)];
  return t('끝낸 {n}개 가운데 {late}개가 계획보다 늦었고, 보통 {days}일입니다.', { n: ends.length, late: late.length, days: half }) + open;
}
