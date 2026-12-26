// The main page's widgets of the to-dos (docs/todo.md):
//   tasks    — the to-do list (written and checked in place) by when it is due, with how much is done.
//   late     — what is past its day: a bar as long as each is late, the oldest first; its head says how many and how late.
// A place's setting: which list (tasks).

import { bars, h, link, message, replace, stats } from '/auth/static/site.js';
import type { WidgetContext } from '/auth/static/site.js';
import { t } from '../src/lib/i18n';
import { taskList } from '../src/lib/tasks';
import { cal, lateBy } from '../src/lib/todo';
import type { Task } from '../src/lib/todo';

async function late(host: HTMLElement): Promise<void> {
  const all = ((await cal.get('/tasks?list=all')).tasks as Task[]).filter(x => lateBy(x) > 0).sort((a, b) => lateBy(b) - lateBy(a));
  if (!all.length) { replace(host, h('p', { class: 'items-none muted small' }, t('기한이 지난 것이 없습니다.'))); return; }
  replace(host,
    h('div', { class: 'widget-top' }, stats([{ n: all.length, label: t('기한이 지남'), tone: 'bad', href: '/todo' }])),
    h('div', { class: 'late-bars' }, bars(all.map(x => ({ label: x.text, n: lateBy(x), href: `/todo?t=${encodeURIComponent(x.id)}` })), '')),
    h('p', { class: 'form-said' }, h('span', null, t('늦은 날수'))));
}

export default async function widget(host: HTMLElement, ctx: WidgetContext): Promise<void> {
  if (ctx.widget.id === 'late') { await late(host).catch(e => replace(host, h('p', { class: 'flash error' }, message(e)))); return; }
  await taskList(host, { grouped: true, list: String(ctx.params?.list || 'all') });  // the place's own choice of list
  host.append(h('p', { class: 'items-more small' }, link('/todo', t('할 일 열기'))));
}
