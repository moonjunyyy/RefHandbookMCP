// The calendar's widgets on the main page (docs/apps-vault-calendar.md §3.4, §7.3), drawn with the frame's parts
// (docs/frame.md §4.2). One module for all; the frame says which (ctx.widget.id) and how big the cell is (ctx.size).
//   today    — the day at a glance (its events, the to-dos due, the overdue ones), the events as a timeline (all-day
//              first; past muted, the one now, the next), the to-dos due checked off in place; a taller cell adds tomorrow.
//   upcoming — the days ahead (the place's setting: 3, 7 or 14) as a strip (how full each is, in its calendars' colours), then their events by day.
//   month    — the month, each day shaded by how full it is; a day picked shows its events under it; ‹ › move.
// A place's settings (ctx.params): which calendar (today, upcoming, month), how many days and which form — the strip
// and the list, or one of them (upcoming). A form that shades days carries its legend.
// Built by web/ into dist/widgets/calendar.js and declared in the site file as an absolute module path.

import { ago, dayKey, dayStrip, failed, fit, guard, h, href, items, legend, locale, monthGrid, parts, replace, stats, wears } from '/auth/static/site.js';
import type { Item, ItemGroup, Parts, WidgetContext } from '/auth/static/site.js';
import { t } from './i18n';
import { addDays, cal, daysOf, fromServer, hm, midnight, occurrences, onDay } from './lib/time';
import type { Occurrence } from './lib/time';

export const styles = wears(new URL('./widgets.css', import.meta.url));

type Task = Parameters<Parts['todo']['askTime']>[0];
const dayHref = (key: string) => `/calendar?d=${key}`;
const WEEK = 7;  // a strip's days; the span of 'upcoming' when a place says none

/** An event as a row: its time (or 종일), its calendar's colour, where; past, now or next against `now`. */
function row(o: Occurrence, colour: string, now: Date, next: Occurrence | undefined): Item {
  const s = fromServer(o.start), e = fromServer(o.end);
  const state = o.allday ? undefined : e <= now ? 'past' : s <= now ? 'now' : o === next ? 'next' : undefined;
  return { text: o.summary || t('(제목 없음)'), href: dayHref(dayKey(s)), title: o.summary, mark: colour,
           lead: o.allday ? t('종일') : hm(s),
           sub: [o.allday ? '' : t('{time}까지', { time: hm(e) }), o.location].filter(Boolean).join(' · '),
           state, aside: state === 'now' ? t('지금') : state === 'next' ? ago(s, now.getTime()) : undefined };
}

/** A day's name in a list: 오늘, 내일, else its weekday and date. */
function dayTitle(d: Date, today: Date): string {
  const diff = Math.round((midnight(d).getTime() - midnight(today).getTime()) / 864e5);
  return diff === 0 ? t('오늘') : diff === 1 ? t('내일') : d.toLocaleDateString(locale(), { month: 'numeric', day: 'numeric', weekday: 'short' });
}

async function today(host: HTMLElement, ctx: WidgetContext): Promise<void> {
  const now = new Date();
  const start = midnight(now);
  const days = ctx.size.rows > 1 ? 2 : 1;
  const todo = await parts('todo');  // how a to-do's day is said; where the to-do app is not, the day is its events alone
  const [{ list, colour }, r] = await Promise.all([occurrences(start, addDays(start, days), ctx.params?.calendar), todo ? cal.get('/tasks?list=all') : { tasks: [] }]);
  const key = dayKey(now);
  const todays = onDay(list, key);
  const next = todays.find(o => !o.allday && fromServer(o.start) > now);
  const tasks = (r.tasks as Task[]).filter(x => !x.done && x.due && x.due <= key);
  const late = tasks.filter(x => x.due < key).length;
  const room = fit(ctx);
  const events: ItemGroup[] = [{ title: dayTitle(now, now), aside: String(todays.length), items: todays.slice(0, room).map(o => row(o, colour(o), now, next)) }];
  if (days > 1) {
    const k2 = dayKey(addDays(start, 1));
    const tomorrow = onDay(list, k2);
    events.push({ title: dayTitle(addDays(start, 1), now), aside: String(tomorrow.length), items: tomorrow.slice(0, room).map(o => row(o, colour(o), now, undefined)) });
  }
  const due = h('div', { class: 'widget-tasks' });
  const draw = (open: Task[]) => replace(due, items(open.length ? [{ title: t('할 일'), aside: String(open.length), items: open.slice(0, room).map(x => {
    const box = h('input', { type: 'checkbox', 'aria-label': x.text });
    box.addEventListener('change', () => {
      box.disabled = true;
      void cal.patch(`/tasks/${x.id}`, { done: true }).then(() => draw(open.filter(y => y.id !== x.id))).catch(() => { box.checked = false; box.disabled = false; });
    });
    const when = todo!.said({ ...x, day: '' });  // by when it is due, whatever day it is meant for
    return { text: x.text, lead: box, aside: h('span', { class: `tag small ${when.tone}`.trim() }, when.text) };
  }) }] : [], t('오늘까지 할 일이 없습니다.'), open.length > room ? { href: dayHref(key), n: open.length - room } : undefined));
  if (todo) draw(tasks);
  replace(host,
    h('div', { class: 'widget-top' }, h('a', { class: 'widget-date', href: href('today') ?? dayHref(key) }, now.toLocaleDateString(locale(), { month: 'long', day: 'numeric', weekday: 'long' })),
      stats([{ n: todays.length, label: t('일정') }, ...(todo ? [{ n: tasks.length - late, label: t('오늘 마감'), tone: tasks.length - late ? 'warn' as const : '' as const }] : []),
             ...(late ? [{ n: late, label: t('지남'), tone: 'bad' as const }] : [])])),
    h('div', { class: 'today-cols' },
      items(events, t('오늘은 일정이 없습니다.'), todays.length > room ? { href: dayHref(key), n: todays.length - room } : undefined), todo && due));
}

async function upcoming(host: HTMLElement, ctx: WidgetContext): Promise<void> {
  const now = new Date();
  const start = midnight(now);
  const n = Number(ctx.params?.days) || WEEK;
  const { list, colour } = await occurrences(start, addDays(start, n), ctx.params?.calendar);
  const span = [...Array(n)].map((_, i) => addDays(start, i));
  const byDay = span.map(d => ({ date: d, key: dayKey(d), list: onDay(list, dayKey(d)) }));
  const room = fit(ctx);
  let left = room;
  const groups: ItemGroup[] = [];
  for (const d of byDay) {
    if (!d.list.length || left <= 0) continue;
    const next = d.key === dayKey(now) ? d.list.find(o => !o.allday && fromServer(o.start) > now) : undefined;
    groups.push({ title: dayTitle(d.date, now), aside: String(d.list.length), items: d.list.slice(0, left).map(o => row(o, colour(o), now, next)) });
    left -= d.list.length;
  }
  const total = byDay.reduce((n, d) => n + d.list.length, 0);
  const strips: HTMLElement[] = [];  // a strip is a week long: a longer span is a strip per week
  for (let i = 0; i < byDay.length; i += WEEK) strips.push(dayStrip(byDay.slice(i, i + WEEK).map(d => ({ date: d.date, n: d.list.length, marks: d.list.map(colour), href: dayHref(d.key) })), now));
  const form = ctx.params?.form || 'both';  // the place's form: the strip and the list, or one of them
  replace(host, form !== 'list' && [strips, legend(t('점은 그 날의 일정 · 진할수록 일정이 많은 날'), 'days')],
    form !== 'strip' && items(groups, { text: t('앞으로 {n}일 동안 일정이 없습니다.', { n }), href: '/calendar', label: t('일정 만들기') }, total > room ? { href: '/calendar', n: total - room } : undefined));
}

async function month(host: HTMLElement, ctx: WidgetContext): Promise<void> {
  const now = new Date();
  let year = now.getFullYear(), mon = now.getMonth();
  let picked = dayKey(now);
  let list: Occurrence[] = [];
  let colour: (o: Occurrence) => string = () => '';
  const counts = new Map<string, number>();
  const agenda = h('div', { class: 'month-agenda' });
  const grid = h('div', { class: 'month-room' });
  const room = Math.max(1, fit(ctx) - ctx.size.rows * 2);  // the month takes most of the cell: the picked day's list gets the rest
  function drawAgenda(): void {
    const day = onDay(list, picked);
    const d = fromServer(picked);
    const next = picked === dayKey(now) ? day.find(o => !o.allday && fromServer(o.start) > now) : undefined;
    replace(agenda, items([{ title: dayTitle(d, now), aside: String(day.length), items: day.slice(0, room).map(o => row(o, colour(o), now, next)) }],
      t('이 날은 일정이 없습니다.'), { href: dayHref(picked), n: Math.max(0, day.length - room) }));
  }
  function drawGrid(): void {
    replace(grid, monthGrid({ year, month: mon, counts, today: now, picked,
      pick: k => { picked = k; drawGrid(); drawAgenda(); },
      move: by => { const d = new Date(year, mon + by, 1); year = d.getFullYear(); mon = d.getMonth(); void load().catch(e => failed(host, e, () => { void load().catch(() => {}); })); } }));
  }
  async function load(): Promise<void> {
    const first = new Date(year, mon, 1);
    const from = addDays(first, -((first.getDay() + 6) % 7));
    const r = await occurrences(from, addDays(from, 42), ctx.params?.calendar);
    list = r.list; colour = r.colour;
    counts.clear();
    for (const o of list) for (const k of daysOf(o)) counts.set(k, (counts.get(k) ?? 0) + 1);
    if (fromServer(picked).getMonth() !== mon) picked = dayKey(first);
    drawGrid(); drawAgenda();
  }
  replace(host, grid, legend(t('진할수록 일정이 많은 날'), 'month'), agenda);
  await load();
}

export default function widget(host: HTMLElement, ctx: WidgetContext): Promise<() => void> {
  return guard(host, async () => {
    if (ctx.widget.id === 'upcoming') { await upcoming(host, ctx); return; }
    if (ctx.widget.id === 'month') { await month(host, ctx); return; }
    await today(host, ctx);
  });
}
