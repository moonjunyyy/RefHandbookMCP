// What a day has to do, lent to the page of today (parts.ts, docs/today.md): today, what is meant for it or due by it, what is
// being done, and what was finished on it; of another day, what is meant for or due on that one. It is the list of the to-dos'
// own widget, so the two say the same. What is written here is meant for the day.
// What is left of a day that is ending goes on in one press: tomorrow, next week, no day, or away. The day a thing is meant
// for is what moves; the day it is due stays (docs/todo.md).

import { act, button, choice, dialog, flash, h, link, replace } from '/auth/static/site.js';
import type { DayContext } from '/auth/static/site.js';
import { many } from '/apps/site/shared/1/many.js';
import { t } from './i18n';
import { taskList } from './lib/tasks';
import { cal, comes, dayKey, plus, said } from './lib/todo';
import type { Task } from './lib/todo';

const WEEK = 7;

export async function tasks(host: HTMLElement, d: DayContext): Promise<() => Promise<unknown>> {
  const isToday = d.day === d.today, head = h('div', { class: 'day-head' }), body = h('div'), foot = h('div', { class: 'actions' });
  replace(host, head, body, foot);
  const has = isToday ? (x: Task) => (x.done ? dayKey(new Date(x.done_at * 1000)) === d.day : x.state === 'doing' || (!!comes(x) && comes(x) <= d.day))
    : (x: Task) => x.day === d.day || x.due === d.day;
  const again = await taskList(body, { grouped: isToday, list: 'all', filter: has, seed: { day: d.day }, changed: () => d.changed(), drawn: list => {
    const open = list.filter(x => !x.done), over = list.length - open.length;
    d.says([{ n: open.length, label: t('할 것') }]);
    replace(head, h('h2', null, open.length ? t('할 것 {n}개', { n: open.length }) : list.length ? t('할 것을 다 끝냈습니다') : t('할 것이 없습니다')), over > 0 && h('span', { class: 'small muted' }, t('{n}개 끝냄', { n: over })),
      h('span', { class: 'day-more small' }, link('/todo', t('할 일 열기'))));
    replace(foot, isToday && open.length > 0 && button(t('남은 것 넘기기…'), () => carry(open, d.today, async () => { await again(); d.changed(); }), 'secondary'));
  } });
  return again;
}

type Where = 'next' | 'week' | 'some' | 'drop';
/** Put off what is left, several at once (R19); `redo` draws what it came to. */
async function carry(open: Task[], today: string, redo: () => Promise<void>): Promise<void> {
  let where = 'next' as Where;
  const NAMES: [Where, string][] = [['next', t('내일')], ['week', t('다음 주')], ['some', t('언젠가')], ['drop', t('지우기')]];
  const list = many(open.map(x => ({ id: x.id, name: x.text, note: h('span', { class: 'small muted' }, said(x).text) })), { label: t('남은 것'), picked: open.map(x => x.id) });
  if (!await dialog(t('남은 것 넘기기'), h('div', { class: 'carry' }, choice(NAMES, where, v => { where = v as Where; }, { 'aria-label': t('어디로') }), list.el), { ok: t('넘기기') }) || !list.picked.size) return;
  const picked = open.filter(x => list.picked.has(x.id));
  const send = (what: Record<string, unknown>): Promise<boolean | undefined> => act(null, async () => { await cal.post('/tasks/several', what); await redo(); return true; });
  if (where === 'drop') {
    const shared = picked.filter(x => x.group);
    if (!await dialog(t('할 일 지우기'), h('div', null, h('p', null, t('{n}개를 지웁니다. 아래에 있는 것도 함께 지웁니다.', { n: picked.length })),
      shared.length > 0 && h('p', null, t('그 가운데 {n}개는 프로젝트의 것이라 모든 구성원에게서 없어집니다.', { n: shared.length }))), { ok: t('지우기'), danger: true })) return;
    await send({ remove: picked.map(x => x.id) });
    return;
  }
  // one that repeats counts from its day: without a day it would repeat no more
  const stays = where === 'some' ? picked.filter(x => x.rrule && !x.due) : [], moved = picked.filter(x => !stays.includes(x));
  const day = where === 'some' ? '' : plus(today, where === 'week' ? WEEK : 1);
  if (moved.length && !await send({ changes: moved.map(x => ({ id: x.id, day })) })) return;
  const due = moved.filter(x => x.due && x.due <= today).length;  // what is due stands here still, whatever day it is meant for
  flash('ok', [t('{n}개를 넘겼습니다: {where}.', { n: moved.length, where: NAMES.find(([w]) => w === where)![1] }),
    due ? t('{n}개는 기한이 되어 여기에 남습니다.', { n: due }) : '', stays.length ? t('반복하는 {n}개는 날짜가 있어야 해서 그대로 두었습니다.', { n: stays.length }) : ''].filter(Boolean).join(' '),
    moved.length ? { label: t('되돌리기'), run: () => void send({ changes: moved.map(x => ({ id: x.id, day: x.day })) }) } : undefined);
}
