// A day as the calendar has it, lent to the page of today (parts.ts, docs/today.md):
//   week  — how full each day of its week is: a column a day, the events and the time taken for to-dos on one another, as
//           high as they are long, their length said over them. A column is the way to its day. What two events share counts
//           once. The person may say how much a day holds: a line there, and what goes over it in the colour of a warning.
//   hours — the day from its first event to its last, each as long as it is, side by side where they overlap; the time taken
//           for a to-do says how that stands; today, a line where it is now. A to-do let go on an hour takes it.
// What each says in its heading is the answer it is looked at for: the fullest day, what is on now, what is next.

import { act, ago, dayKey, h, href, link, locale, menuButton, parts, replace, tag } from '/auth/static/site.js';
import type { Child, DayContext } from '/auth/static/site.js';
import { timeWord } from '/apps/site/shared/1/time.js';
import { t } from './i18n';
import { addDays, fromServer, hm, minutesOf, monday, occurrences, onDay, stands, taken } from './lib/time';
import type { Occurrence } from './lib/time';

const WEEK = 7, HOUR = 60;
// in rem: how tall an hour is, and the whole line at most (a long day's hours are lower, to LOW); an event is a line of its words at least
const PAGE = { hour: 2.75, most: 30 }, CELL = { hour: 1.75, most: 14 }, LOW = 1.5, LINE = 1.25;
const LIMITS = [4, 6, 8, 10, 12];  // hours a day may be said to hold
const TASK = 'application/x-site-task';  // a to-do carried from its list (apps/todo): its id
const long = (d: Date): string => d.toLocaleDateString(locale(), { month: 'long', day: 'numeric', weekday: 'long' });
const isBlock = (o: Occurrence): boolean => !!o.tasks?.length;

export async function week(host: HTMLElement, d: DayContext): Promise<() => Promise<unknown>> {
  let limit = (await d.get<number>('limit')) ?? 0;
  const draw = async (): Promise<void> => {
    const start = monday(fromServer(d.day)), days = [...Array(WEEK)].map((_, i) => addDays(start, i));
    const { list } = await occurrences(addDays(start, -WEEK), addDays(start, WEEK));
    const timed = list.filter(o => !o.allday);
    const of = (at: Date) => {
      const key = dayKey(at), on = onDay(timed, key), all = taken(on, key);
      return { at, key, all, work: all - taken(on.filter(o => !isBlock(o)), key), n: on.length };
    };
    const now = days.map(of), before = days.map(x => of(addDays(x, -WEEK)).all);
    const sum = now.reduce((n, x) => n + x.all, 0), work = now.reduce((n, x) => n + x.work, 0), was = before.reduce((n, x) => n + x, 0), top = Math.max(...now.map(x => x.all));
    const here = now.some(x => x.key === d.today), full = Math.max(top, ...before, limit * HOUR, 1);
    const most = now.filter(x => x.all === top).map(x => x.at.toLocaleDateString(locale(), { weekday: 'long' }));
    const heading = !top ? (here ? t('이번 주는 비어 있습니다') : t('이 주는 비어 있습니다'))
      : most.length < WEEK ? t('가장 바쁜 날은 {days} · {time}', { days: most.join(', '), time: timeWord(top) }) : t('날마다 {time}', { time: timeWord(top) });
    const than = sum === was ? '' : sum > was ? t('지난주보다 {time} 많음', { time: timeWord(sum - was) }) : t('지난주보다 {time} 적음', { time: timeWord(was - sum) });
    replace(host,
      h('div', { class: 'day-head' }, h('h2', null, heading), sum > 0 && h('span', { class: 'small muted' }, t('모두 {time}', { time: timeWord(sum) }),
          work > 0 && [' · ', h('span', { class: 'load-key load-work', 'aria-hidden': 'true' }), t('할 일에 잡은 {time}', { time: timeWord(work) })], here && was > 0 && than && ` · ${than}`),
        menuButton(() => [{ title: t('하루에 둘 만큼'), items: [0, ...LIMITS].map(n => ({ label: n ? timeWord(n * HOUR) : t('정하지 않음'), disabled: n === limit,
          run: () => { limit = n; d.put('limit', n); return draw(); } })) }], t('하루에 둘 만큼'))),
      h('ol', { class: 'week-load', style: `--full: ${full}; --limit: ${limit * HOUR}`, 'data-limit': limit ? '' : null, 'data-none': top ? null : '' }, now.map(x => h('li', null,
        h('button', { type: 'button', 'data-day': x.key, 'aria-current': x.key === d.day ? 'date' : null, class: x.key === d.today ? 'today' : null, title: long(x.at),
                      'data-over': limit && x.all > limit * HOUR ? '' : null, onclick: () => d.go(x.key),
                      'aria-label': [long(x.at), x.n ? t('일정 {time}', { time: timeWord(x.all - x.work) }) : t('일정 없음'), x.work && t('잡아 둔 작업 {time}', { time: timeWord(x.work) })].filter(Boolean).join(', ') },
          h('span', { class: 'load-room', 'aria-hidden': 'true' }, h('span', { class: 'load-said' }, x.all ? timeWord(x.all) : ''),
            x.work > 0 && h('span', { class: 'load-work', style: `--n: ${x.work}` }), x.all > x.work && h('span', { class: 'load-events', style: `--n: ${x.all - x.work}` })),
          h('span', { class: 'load-day' }, x.at.toLocaleDateString(locale(), { weekday: 'short' }), ' ', h('b', null, String(x.at.getDate()))))))));
  };
  await draw();
  return draw;
}

export async function hours(host: HTMLElement, d: DayContext): Promise<() => Promise<unknown>> {
  const todo = await parts('todo'), start = fromServer(d.day), today = d.day === d.today;
  let timed: Occurrence[] = [], first = 0;
  const head = h('div', { class: 'day-head' });
  /** What is on, what is next, or what there was. */
  function say(): void {
    const now = new Date(), on = timed.find(o => fromServer(o.start) <= now && fromServer(o.end) > now), next = timed.find(o => fromServer(o.start) > now);
    const what = (o: Occurrence): string => o.summary || t('(제목 없음)');
    const [words, aside]: [string, string] = !timed.length ? [today ? t('오늘은 잡힌 시간이 없습니다') : t('잡힌 시간이 없습니다'), '']
      : !today ? [t('일정 {n}개 · {time}', { n: timed.length, time: timeWord(taken(timed, d.day)) }), '']
      : on ? [t('지금 {what}', { what: what(on) }), t('{time}까지', { time: hm(fromServer(on.end)) })]
      : next ? [t('다음은 {what}', { what: what(next) }), `${hm(fromServer(next.start))} · ${ago(fromServer(next.start), now.getTime())}`] : [t('오늘 일정이 끝났습니다'), ''];
    const to = href('day', d.day);
    replace(head, h('h2', null, words), aside && h('span', { class: 'small muted' }, aside), to && h('span', { class: 'day-more small' }, link(to, t('캘린더에서 보기'))));
  }
  const draw = async (): Promise<void> => {
    const { list, colour } = await occurrences(start, addDays(start, 1)), all = onDay(list, d.day);
    const whole = all.filter(o => o.allday), now = new Date();
    timed = all.filter(o => !o.allday);
    d.says([{ n: all.length, label: t('일정') }]);
    say();
    // a cell has the room for what is left of the day
    const size = d.small ? CELL : PAGE, left = d.small && today ? timed.filter(o => fromServer(o.end) > now) : timed, room = d.small ? 0 : 1;
    const ends = [...stands(left, d.day).flatMap(x => [x.from, x.to]), ...(today ? [minutesOf(now)] : [])];
    first = Math.max(0, Math.floor(Math.min(...ends) / HOUR) - room);
    const last = Math.min(24, Math.ceil(Math.max(...ends) / HOUR) + room), tall = Math.max(LOW, Math.min(size.hour, size.most / (last - first)));
    const at = stands(left, d.day, Math.ceil(LINE / tall * HOUR));
    const event = (o: Occurrence, more: Child, style: string): HTMLElement => {
      const done = isBlock(o) && o.tasks!.every(x => x.done), words = [isBlock(o) && h('span', { 'aria-hidden': 'true' }, done ? '☑ ' : '☐ '), o.summary || t('(제목 없음)')];
      return h('a', { class: `hour-ev${done ? ' over' : ''}${today && !o.allday && fromServer(o.end) <= now ? ' past' : ''}`, href: href('event', o.id), 'data-event': o.id, style: `${colour(o) ? `--ev: ${colour(o)}; ` : ''}${style}`, title: o.summary },
        h('b', null, words), more);
    };
    const line = left.length > 0 && h('div', { class: 'hours', style: `--tall: ${tall}rem; --hours: ${last - first}` },
      [...Array(last - first)].map((_, i) => h('span', { class: 'hour', style: `--at: ${i * HOUR}` }, `${String(first + i).padStart(2, '0')}:00`)),
      today && h('div', { class: 'hour-now', style: `--at: ${minutesOf(now) - first * HOUR}`, 'aria-hidden': 'true' }),  // under the events: it strikes no words out
      at.map(x => event(x.o, h('span', { class: 'small' }, [`${hm(fromServer(x.o.start))} – ${hm(fromServer(x.o.end))}`, x.o.location].filter(Boolean).join(' · ')),
        `--at: ${x.from - first * HOUR}; --long: ${x.to - x.from}; --lane: ${x.lane}; --lanes: ${x.lanes}`)));
    if (line && todo) takes(line);
    replace(host, head, whole.length > 0 && h('div', { class: 'whole-day' }, tag(t('종일')), whole.map(o => event(o, null, ''))), line);
  };
  /** A to-do let go on an hour: that hour is taken for it. */
  function takes(line: HTMLElement): void {
    const HALF = 30;
    line.addEventListener('dragover', ev => { if (ev.dataTransfer?.types.includes(TASK)) { ev.preventDefault(); line.classList.add('over'); } });
    line.addEventListener('dragleave', () => line.classList.remove('over'));
    line.addEventListener('drop', ev => {
      const id = ev.dataTransfer?.getData(TASK);
      line.classList.remove('over');
      if (!id) return;
      ev.preventDefault();
      const box = line.getBoundingClientRect(), minutes = first * HOUR + (ev.clientY - box.top) / box.height * Number(line.style.getPropertyValue('--hours')) * HOUR;
      const when = new Date(start);
      when.setMinutes(Math.max(0, Math.floor(minutes / HALF) * HALF));
      void act(null, async () => { await todo!.takeTime({ id }, when); d.changed(); await draw(); });
    });
  }
  await draw();
  if (today) {  // the line goes on with the day
    const every = window.setInterval(() => {
      if (!host.isConnected) { window.clearInterval(every); return; }
      say();
      host.querySelector<HTMLElement>('.hour-now')?.style.setProperty('--at', String(minutesOf(new Date()) - first * HOUR));
    }, 60_000);
  }
  return draw;
}
