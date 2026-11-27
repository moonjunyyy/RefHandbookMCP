// To-dos (docs/calendar.md "To-dos"), kept by the calendar service (/calendar/api/v1/tasks): a person's own
// list, and a list for each project — what is on a project's list is the project's (the same for every
// member), with one member as its 담당 or none. A view says which are shown: mine · assigned (to me, on my
// projects' lists) · all (both) · @<project>. Which view a place shows is the viewer's own choice. Drawn by the main page's `tasks` widget — grouped by when they are due (지남,
// 오늘, 7일 안, 나중, 기한 없음, then the done ones) under how much is done — and by the calendar's day
// panel (the ones due that day, flat): a line is written in place (Enter), checked off in place, and the
// rest — a due day, the text, taking it out — is on its menu (⋯ or right-click: R10). On a project's list
// what one may do is the project's permissions (portal/permissions.py, as the calendar service says them):
// one's own to-dos with task.create, anyone's with task.edit, the 담당 with task.assign, and a to-do's 담당
// checks it off.

import { api, button, dialog, frame, groupHead, h, menuButton, meter, onMenu, replace, stats } from '/auth/static/site.js';
import type { MenuSection } from '/auth/static/site.js';
import { t } from './i18n';

const cal = api('/calendar/api/v1');
const pad = (n: number) => String(n).padStart(2, '0');
const dayKey = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const fromDay = (s: string) => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d); };

export interface Task { id: string; text: string; done: boolean; due: string; rank: number; group?: string; assignee?: string; by?: string }

/** How a due day reads next to the line: today, tomorrow, overdue (by how much), or the date. */
export function dueWord(due: string, today = dayKey(new Date())): { text: string; kind: '' | 'warn' | 'bad' } {
  if (!due) return { text: '', kind: '' };
  if (due === today) return { text: t('오늘'), kind: 'warn' };
  const d = fromDay(due);
  const late = Math.round((fromDay(today).getTime() - d.getTime()) / 86400000);
  if (late === -1) return { text: t('내일'), kind: '' };
  if (late > 0) return { text: t('{n}일 지남', { n: late }), kind: 'bad' };
  return { text: d.toLocaleDateString(undefined, { month: 'numeric', day: 'numeric' }), kind: '' };
}

/** The to-do list, drawn into `host`; `filter` keeps only some (the day panel shows the ones due that day). */
/** Where a to-do falls by its due day: overdue, today, the next seven days, later, none — or done. */
type Bucket = 'late' | 'today' | 'week' | 'later' | 'none' | 'done';
const WEEK = 7;  // the days ahead that count as soon (the main page's 'upcoming' shows as many)
function bucketOf(x: Task, today: Date): Bucket {
  if (x.done) return 'done';
  if (!x.due) return 'none';
  const key = dayKey(today);
  const week = new Date(today); week.setDate(today.getDate() + WEEK);
  return x.due < key ? 'late' : x.due === key ? 'today' : x.due <= dayKey(week) ? 'week' : 'later';
}
const BUCKETS: [Bucket, () => string][] = [['late', () => t('지남')], ['today', () => t('오늘')], ['week', () => t('7일 안')],
                                          ['later', () => t('나중')], ['none', () => t('기한 없음')], ['done', () => t('끝남')]];

/** The to-do list, drawn into `host`; `filter` keeps only some (the day panel shows the ones due that day);
 * `grouped`: by when they are due, under the numbers (overdue, today, done of all) — the main page's widget. */
export async function taskList(host: HTMLElement, opts: { filter?: (x: Task) => boolean; compact?: boolean; due?: string; grouped?: boolean; list?: string } = {}): Promise<() => Promise<void>> {
  const view = opts.list ?? '';                               // '' (mine) · mine · assigned · all · @<project>
  const group = view.startsWith('@') ? view.slice(1) : '';    // a project's list: what is written here is the project's
  const members = new Map<string, string[]>();                // of the projects whose to-dos are shown: whom one may be assigned to
  let rights: Record<string, string[]> | null = null;         // what the viewer may do in each of their projects
  const may = (g: string | undefined, key: string) => !g || (rights?.[g] ?? []).includes(key);
  const mayChange = (x: Task) => !x.group || may(x.group, 'task.edit') || (x.by === frame.uid && may(x.group, 'task.create'));
  const mayCheck = (x: Task) => mayChange(x) || (!!x.group && x.assignee === frame.uid);
  const list = h(opts.grouped ? 'div' : 'ul', { class: opts.grouped ? 'task-groups' : 'tasks' });
  const summary = h('div', { class: 'widget-top' });
  const input = h('input', { type: 'text', name: 'task', maxlength: 200, autocomplete: 'off',
                             placeholder: group ? t('프로젝트 {g} 의 할 일을 적고 Enter', { g: group }) : t('할 일을 적고 Enter'), 'aria-label': t('새 할 일') });
  const foot = h('div', { class: 'tasks-foot small muted' });
  const add = h('form', { class: 'tasks-add' }, input);
  add.addEventListener('submit', ev => {
    ev.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    input.disabled = true;
    cal.post('/tasks', { text, ...(opts.due ? { due: opts.due } : {}), ...(group ? { group } : {}) }).then(() => { input.value = ''; return load(); })
      .catch((e: Error) => { foot.textContent = e.message; }).finally(() => { input.disabled = false; input.focus(); });
  });
  async function load(): Promise<void> {
    const r = await cal.get(view ? `/tasks?list=${encodeURIComponent(view)}` : '/tasks');
    const items = (r.tasks as Task[]).filter(opts.filter ?? (() => true));
    if (rights === null && (group || items.some(x => x.group))) rights = (await cal.get('/calendars').then(c => c.rights, () => ({}))) ?? {};
    for (const g of new Set([group, ...items.map(x => x.group ?? '')])) {
      if (g && !members.has(g)) members.set(g, await cal.get(`/members?group=${encodeURIComponent(g)}`).then(m => m.members as string[], () => []));
    }
    draw(items);
  }
  async function change(x: Task, body: Partial<Task>): Promise<void> {
    await cal.patch(`/tasks/${x.id}`, body);
    await load();
  }
  function dateOf(x: Task): Promise<void> {
    const d = h('input', { type: 'date', name: 'due', value: x.due });
    return dialog(t('기한일'), h('label', null, t('날짜'), d), { ok: t('적용') }).then(async ok => { if (ok && d.value) await change(x, { due: d.value }); });
  }
  function textOf(x: Task): Promise<void> {
    const i = h('input', { type: 'text', name: 'text', value: x.text, maxlength: 200 });
    return dialog(t('할 일 고치기'), h('label', null, t('할 일'), i), { ok: t('적용') }).then(async ok => {
      if (ok && i.value.trim() && i.value.trim() !== x.text) await change(x, { text: i.value.trim() });
    });
  }
  const today = dayKey(new Date());
  const tomorrow = dayKey(new Date(Date.now() + 86400000));
  const sections = (x: Task): MenuSection[] => [
    ...(mayChange(x) ? [{ title: t('기한일'), items: [
      { label: t('오늘까지'), run: () => change(x, { due: today }), disabled: x.due === today },
      { label: t('내일까지'), run: () => change(x, { due: tomorrow }), disabled: x.due === tomorrow },
      { label: t('날짜 고르기…'), run: () => dateOf(x) },
      { label: t('기한 없애기'), run: () => change(x, { due: '' }), disabled: !x.due } ] }] : []),
    ...(x.group && may(x.group, 'task.assign') ? [{ title: t('담당'), items: [
      { label: t('담당 없음'), run: () => change(x, { assignee: '' }), disabled: !x.assignee },
      ...(members.get(x.group) ?? []).map(m => ({ label: m, run: () => change(x, { assignee: m }), disabled: x.assignee === m })) ] }] : []),
    { items: [
      ...(mayChange(x) ? [{ label: t('고치기…'), run: () => textOf(x) }] : []),
      { label: x.done ? t('다시 할 일로') : t('끝남'), run: () => change(x, { done: !x.done }), disabled: !mayCheck(x) },
      ...(mayChange(x) ? [{ label: t('지우기'), danger: true, run: async () => { await cal.del(`/tasks/${x.id}`); await load(); } }] : []) ] }];
  function row(x: Task): HTMLElement {
    const box = h('input', { type: 'checkbox', checked: x.done, 'aria-label': x.text, disabled: !mayCheck(x) });
    box.addEventListener('change', () => { box.disabled = true; void change(x, { done: box.checked }).catch(() => { box.checked = !box.checked; box.disabled = false; }); });
    const due = dueWord(x.due);
    const li = h('li', { class: x.done ? 'done' : null, 'data-task': x.id },
      h('label', { class: 'check inline' }, box, h('span', { class: 'text' }, x.text)),
      due.text && h('span', { class: `tag small ${due.kind}`.trim() }, due.text),
      x.assignee && h('span', { class: 'tag small' }, `@${x.assignee}`),
      !group && x.group && h('span', { class: 'tag small' }, x.group),
      menuButton(() => sections(x)));
    onMenu(li, () => sections(x));
    return li;
  }
  function draw(items: Task[]): void {
    const open = items.filter(x => !x.done);
    if (opts.grouped) {
      const now = new Date();
      const by = new Map<Bucket, Task[]>();
      for (const x of items) by.set(bucketOf(x, now), [...(by.get(bucketOf(x, now)) ?? []), x]);
      replace(list, BUCKETS.filter(([b]) => by.get(b)?.length).map(([b, title]) => [groupHead(title(), String(by.get(b)!.length)),
                                                                                    h('ul', { class: 'tasks' }, by.get(b)!.map(row))]));
      const late = by.get('late')?.length ?? 0, due = by.get('today')?.length ?? 0;
      replace(summary, stats([{ n: open.length, label: t('남음') }, { n: due, label: t('오늘 마감'), tone: due ? 'warn' : '' },
                              ...(late ? [{ n: late, label: t('지남'), tone: 'bad' as const }] : [])]),
        items.length > 0 && meter(items.length - open.length, items.length, t('{n}개 중 {m}개 끝남', { n: items.length, m: items.length - open.length })));
    } else {
      replace(list, items.map(row));
    }
    replace(foot,
      items.length === 0 ? (opts.filter ? t('이 날까지인 할 일이 없습니다.') : t('할 일이 없습니다. 위에 적으세요.'))
        : open.length ? t('{n}개 남음', { n: open.length }) : t('다 끝났습니다.'),
      items.some(x => x.done && (group || !x.group)) && (!group || may(group, 'task.edit')) && button(t('끝난 것 치우기'), async () => {
        // a project's list is every member's: taking the done ones out takes them from everyone, so it asks
        if (group && !await dialog(t('끝난 것 치우기'), h('p', null, t('프로젝트 {g} 의 끝난 할 일을 모든 구성원에게서 치웁니다.', { g: group })), { ok: t('치우기'), danger: true })) return;
        await cal.post(group ? `/tasks/clear-done?group=${encodeURIComponent(group)}` : '/tasks/clear-done');
        await load();
      }, 'link'));
  }
  // what is assigned to me is written on its project's list, not here: this view has no line to write on
  replace(host, h('div', { class: `tasks-widget${opts.compact ? ' compact' : ''}` }, opts.grouped && summary, view !== 'assigned' && add, list, foot));
  await load();
  add.hidden = !!group && !may(group, 'task.create');  // a project's list one may only read
  return load;
}


export { dayKey as taskDayKey };
