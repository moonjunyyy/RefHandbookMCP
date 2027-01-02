// The to-dos (/todo, docs/todo.md): what to do — a person's own, what they are assigned, and what is on their projects'
// lists. On the left what to look at: today (what is meant for or due by today, the late first), ahead (by day), someday
// (no day), assigned, each project, all, done. In the middle a line to write one on, and the to-dos, as a list by when they
// come up, as a board by how they stand (to do, being done, done), or as bars: what was planned against what came of it
// (lib/plan.ts). A to-do pressed opens beside them: the day it is meant
// for and the day it is due, how long it takes, its note, what lies under it, the time taken for it on the calendar and the
// notes linked to it; each field is kept as it is left. A to-do dragged onto a view goes there (today: meant for today;
// someday: no day), onto a column of the board it stands so, onto another of its group before that one. Everything a drag
// does is on its menu too. Where a to-do has no date, the page does not invent one.
//
// Everything is read once (`list=every`) and looked at from there: changing the view asks the server nothing.

import { button, choice, count, dialog, empty, flash, frame, go, groupHead, h, href, keys, locale, main, menuButton, message, onMenu, pageHead, primaryLink, ref, replace, title } from '/auth/static/site.js';
import type { Child, MenuSection } from '/auth/static/site.js';
import { alarmChoices } from '/apps/site/shared/1/alarms.js';
import { repeatChoices } from '/apps/site/shared/1/repeats.js';
import { timeWord } from '/apps/site/shared/1/time.js';
import { t } from './i18n';
import { linked } from './lib/linked';
import { came, sums } from './lib/plan';
import type { Came } from './lib/plan';
import { days, spanKeys, spans } from '/apps/site/shared/1/spans.js';
import type { As } from '/apps/site/shared/1/spans.js';
import { LENGTHS, askTime, cal, comes, dayKey, dayWord, daysBetween, fromDay, hm, hourOf, lateBy, lengthOf, plus, toUtc, todayKey } from './lib/todo';
import type { Task } from './lib/todo';

const LOOKS = ['list', 'board', 'plan'] as const;
type Look = (typeof LOOKS)[number];
const LOOK = 'todo.look';          // how this browser shows them
const DONE_SHOWN = 100;            // the done ones a view draws
const DONE_BOARD = 7;              // days a done one stays on the board
const DONE_PLAN = 30;              // and on the bars; where only the done are looked at, further back
const BEFORE = 60, AFTER = 60;     // days the bars show about today, where they reach so far
const WEEK = 7;

/** A day said to be the one a to-do was begun on, as an instant: its morning, and no later than now or when it was done. */
const beganOn = (day: string, x: Task): string => day && toUtc(new Date(Math.min(new Date(`${day}T09:00`).getTime(), x.done && x.done_at ? x.done_at * 1000 : Date.now())));

export async function todo(): Promise<void> {
  title(t('할 일'));
  keys([]);
  if (!frame.uid) {
    replace(main(), pageHead(t('할 일')), h('p', { class: 'actions' }, primaryLink(`${frame.signin}/login?next=/todo`, t('로그인'))));
    return;
  }
  const q = new URLSearchParams(location.search);
  let chosen = q.get('t') ?? '';
  let view = q.get('v') ?? (chosen ? 'all' : 'today');
  let look: Look = 'list';
  const looked = (v: string | null): void => { look = LOOKS.find(x => x === v) ?? look; };
  try { looked(localStorage.getItem(LOOK)); } catch { /* off */ }
  looked(q.get('as'));
  let tasks: Task[] = [];
  let projects: string[] = [];
  let rights: Record<string, string[]> = {};
  const members = new Map<string, string[]>();
  let dragging: Task | null = null;

  const nav = h('nav', { class: 'todo-nav', 'aria-label': t('볼 것') });
  const add = h('div'), said = h('p', { class: 'todo-said muted small', role: 'status' }), body = h('div', { class: 'todo-body' });
  const switcher = h('div', { class: 'todo-look' });
  const side = h('aside', { class: 'todo-side', 'aria-label': t('고른 할 일') });
  const page = h('div', { class: 'todo' }, nav, h('div', { class: 'todo-main' }, add, h('div', { class: 'todo-top' }, said, switcher), body), side);

  // ── what each view holds
  const today = todayKey();
  const byId = () => new Map(tasks.map(x => [x.id, x]));
  const mine = (x: Task) => !x.group || x.assignee === frame.uid;     // what this person has to do: their own, and what they are assigned
  const under = (x: Task) => tasks.filter(y => y.parent === x.id);
  const VIEWS: Record<string, { name: () => string; has: (x: Task) => boolean; seed?: () => Partial<Task>; drop?: (x: Task) => Partial<Task> }> = {
    today: { name: () => t('오늘'), has: x => !x.done && mine(x) && (x.state === 'doing' || (!!comes(x) && comes(x) <= today)), seed: () => ({ day: today }), drop: () => ({ day: today }) },
    ahead: { name: () => t('앞으로'), has: x => !x.done && mine(x) && comes(x) > today, seed: () => ({ day: plus(today, 1) }), drop: x => ({ day: x.day > today ? x.day : plus(today, 1) }) },
    some: { name: () => t('언젠가'), has: x => !x.done && mine(x) && !comes(x), drop: () => ({ day: '', due: '', rrule: '' }) },
    given: { name: () => t('맡은 것'), has: x => !x.done && x.assignee === frame.uid },
    all: { name: () => t('모두'), has: x => !x.done && mine(x) },
    done: { name: () => t('끝난 것'), has: x => x.done && (mine(x) || x.by === frame.uid) },
  };
  const viewOf = (v: string) => VIEWS[v] ?? { name: () => v.slice(1), has: (x: Task) => !x.done && x.group === v.slice(1), seed: () => ({ group: v.slice(1) }) };
  const holds = (v: string) => tasks.filter(viewOf(v).has);
  /** The lines of a view: one that lies under another of the view is drawn there, not twice. */
  const tops = (list: Task[]) => { const in_ = new Set(list.map(x => x.id)); return list.filter(x => !x.parent || !in_.has(x.parent)); };
  const order = (a: Task, b: Task) => Number(b.star) - Number(a.star) || (comes(a) || '9').localeCompare(comes(b) || '9') || a.rank - b.rank;

  function address(): void {
    const p = new URLSearchParams();
    if (view !== 'today') p.set('v', view);
    if (chosen) p.set('t', chosen);
    if (look === 'plan') p.set('as', look);
    history.replaceState(history.state, '', p.size ? `/todo?${p}` : '/todo');
  }

  // ── changing one
  async function change(x: Task, body: Partial<Task>): Promise<void> {
    try { await cal.patch(`/tasks/${x.id}`, { ...body, ...(body.done ? { today } : {}) }); } catch (e) { flash('error', message(e)); }
    await load();
  }
  async function finish(x: Task): Promise<void> {
    await change(x, { done: !x.done });
    if (!x.done && x.rrule) { const y = byId().get(x.id); if (y && !y.done) flash('ok', t('다음은 {day}입니다.', { day: dayWord(comes(y)) })); }
  }
  async function remove(x: Task): Promise<void> {
    const n = under(x).length;
    if (!await dialog(t('할 일 지우기'), h('div', null, h('p', null, x.text), n > 0 && h('p', null, t('아래에 있는 {n}개도 함께 지웁니다.', { n })),
      x.group && h('p', null, t('프로젝트 {g} 의 모든 구성원에게서 없어집니다.', { g: x.group }))), { ok: t('지우기'), danger: true })) return;
    try { await cal.del(`/tasks/${x.id}`); } catch (e) { flash('error', message(e)); }
    if (chosen === x.id) chosen = '';
    await load();
  }
  const mayAssign = (g: string) => (rights[g] ?? []).includes('task.assign');
  const menuOf = (x: Task): MenuSection[] => [
    { title: x.text, items: [
      { label: t('열기'), kbd: 'Enter', run: () => choose(x.id) },
      { label: x.done ? t('다시 할 일로') : t('끝남'), run: () => finish(x) },
      ...(!x.done ? [{ label: x.state === 'doing' ? t('하는 중 아님') : t('하는 중'), run: () => change(x, { state: x.state === 'doing' ? '' : 'doing' }) },
                     { label: t('시간 잡기…'), detail: t('캘린더에'), run: async () => { if (await askTime(x)) await load(); } }] : []) ] },
    { title: t('할 날'), items: [
      { label: t('오늘'), run: () => change(x, { day: today }), disabled: x.day === today },
      { label: t('내일'), run: () => change(x, { day: plus(today, 1) }), disabled: x.day === plus(today, 1) },
      { label: t('다음 주'), run: () => change(x, { day: plus(today, WEEK) }) },
      { label: t('정하지 않음'), run: () => change(x, { day: '' }), disabled: !x.day } ] },
    { items: [
      { label: x.star ? t('중요 표시 빼기') : t('중요'), run: () => change(x, { star: !x.star }) },
      { label: t('지우기…'), danger: true, run: () => remove(x) } ] }];

  // ── a line
  function tags(x: Task): Child[] {
    const late = lateBy(x), kids = under(x), done = kids.filter(y => y.done).length;
    const ahead = x.blocks.filter(b => new Date(b.end) > new Date()).slice(0, 1);
    return [
      kids.length > 0 && h('span', { class: 'muted small', title: t('하위 항목') }, `${done}/${kids.length}`),
      ahead.map(b => h('span', { class: 'muted small', title: t('캘린더에 잡은 시간') }, `🗓️ ${dayWord(dayKey(new Date(b.start)))} ${hm(new Date(b.start))}`)),
      !ahead.length && x.est > 0 && h('span', { class: 'muted small' }, timeWord(x.est)),
      x.rrule && h('span', { class: 'muted small', title: t('반복') }, '↻'),
      x.note && h('span', { class: 'muted small', title: t('메모 있음') }, '≡'),
      x.day && x.day !== x.due && !(view === 'today' && x.day <= today) && view !== 'ahead' && h('span', { class: 'tag small' }, dayWord(x.day)),
      x.due && h('span', { class: `tag small${late ? ' bad' : x.due === today ? ' warn' : ''}` },
        late ? t('{n}일 지남', { n: late }) : t('{day}까지', { day: dayWord(x.due) + (x.due_at ? ` ${hourOf(x.due_at)}` : '') })),
      x.assignee && x.assignee !== frame.uid && h('span', { class: 'tag small' }, `@${x.assignee}`),
      x.group && view !== `@${x.group}` && h('span', { class: 'tag small' }, ref('project', x.group))];
  }
  function row(x: Task, nested = false): HTMLElement {
    const box = h('input', { type: 'checkbox', checked: x.done, 'aria-label': t('끝냄: {text}', { text: x.text }) });
    box.addEventListener('change', () => { box.disabled = true; void finish(x); });
    const up = x.parent && !nested ? byId().get(x.parent) : null;
    const li = h('li', { class: `todo-row${x.done ? ' done' : ''}${x.id === chosen ? ' sel' : ''}${nested ? ' under' : ''}`, 'data-task': x.id, draggable: 'true' },
      box, h('button', { type: 'button', class: 'todo-text', 'aria-expanded': String(x.id === chosen), onclick: () => choose(x.id === chosen ? '' : x.id) },
        x.star && h('span', { class: 'todo-star', title: t('중요') }, '★'), h('span', { class: 'text' }, x.text), up && h('span', { class: 'muted small' }, ` ‹ ${up.text}`)),
      h('span', { class: 'todo-tags' }, tags(x)), menuButton(() => menuOf(x)));
    onMenu(li, () => menuOf(x), { label: x.text });
    li.addEventListener('dragstart', ev => { dragging = x; ev.dataTransfer?.setData('text/plain', x.text); li.classList.add('dragging'); ev.stopPropagation(); });
    li.addEventListener('dragend', () => { dragging = null; li.classList.remove('dragging'); });
    // onto one it could stand before: of the same day and weight, so that the order kept is the order seen
    dropOn(li, d => d.id !== x.id && !x.done && !d.done && d.group === x.group && d.star === x.star && comes(d) === comes(x) && d.parent === x.parent, d => before(d, x));
    return li;
  }
  function dropOn(el: HTMLElement, may: (x: Task) => boolean, fn: (x: Task) => Promise<void> | void): void {
    el.addEventListener('dragover', ev => { if (dragging && may(dragging)) { ev.preventDefault(); ev.stopPropagation(); el.classList.add('over'); } });
    el.addEventListener('dragleave', () => el.classList.remove('over'));
    el.addEventListener('drop', ev => { el.classList.remove('over'); if (dragging && may(dragging)) { ev.preventDefault(); ev.stopPropagation(); void fn(dragging); } });
  }
  /** Put one before another in its list's order. */
  async function before(d: Task, x: Task): Promise<void> {
    const line = tasks.filter(y => y.group === x.group && !y.done && y.id !== d.id).sort((a, b) => a.rank - b.rank);
    const i = line.findIndex(y => y.id === x.id), prev = line[i - 1];
    await change(d, { rank: prev ? (prev.rank + x.rank) / 2 : x.rank - 1 });
  }
  /** A to-do and what lies under it (the open ones, and the done while its parent is open). */
  const lines = (x: Task): HTMLElement[] => [row(x), ...under(x).sort((a, b) => Number(a.done) - Number(b.done) || a.rank - b.rank).map(y => row(y, true))];
  const group = (name: string, list: Task[], tone = ''): Child => list.length > 0 && h('section', { class: `todo-group ${tone}`.trim() },
    groupHead(name, list.length), h('ul', { class: 'todo-rows' }, list.map(lines)));

  // ── the list, by when they come up
  function drawList(list: Task[]): void {
    const all = tops(list).sort(order);
    const out: Child[] = [];
    if (view === 'done') {
      const done = [...list].sort((a, b) => b.done_at - a.done_at || b.updated - a.updated).slice(0, DONE_SHOWN);
      const by = new Map<string, Task[]>();
      for (const x of done) { const k = dayKey(new Date((x.done_at || x.updated) * 1000)); by.set(k, [...(by.get(k) ?? []), x]); }
      for (const [k, xs] of by) out.push(h('section', { class: 'todo-group' }, groupHead(dayWord(k), xs.length), h('ul', { class: 'todo-rows' }, xs.map(x => row(x)))));
    } else if (view === 'ahead') {
      const by = new Map<string, Task[]>();
      for (const x of all) { const n = daysBetween(today, comes(x)), k = n < WEEK ? comes(x) : n < 2 * WEEK ? 'next' : 'later'; by.set(k, [...(by.get(k) ?? []), x]); }
      for (const [k, xs] of [...by].sort()) out.push(group(k === 'next' ? t('다음 주') : k === 'later' ? t('그 뒤') : `${dayWord(k)} · ${fromDay(k).toLocaleDateString(locale(), { month: 'long', day: 'numeric' })}`, xs));
    } else if (view === 'some') {
      out.push(group(t('날짜 없음'), all));
    } else {
      const late = all.filter(x => lateBy(x) > 0), rest = all.filter(x => !lateBy(x));
      const doing = rest.filter(x => x.state === 'doing'), other = rest.filter(x => x.state !== 'doing');
      out.push(group(t('기한이 지남'), late, 'late'), group(t('하는 중'), doing));
      if (view === 'today') out.push(group(t('오늘 할 것'), other.filter(x => !x.day || x.day >= today || x.due === today)), group(t('하려던 날이 지남'), other.filter(x => x.day && x.day < today && x.due !== today)));
      else out.push(group(t('오늘'), other.filter(x => comes(x) && comes(x) <= today)), group(t('7일 안'), other.filter(x => comes(x) > today && comes(x) <= plus(today, WEEK))),
        group(t('그 뒤'), other.filter(x => comes(x) > plus(today, WEEK))), group(t('날짜 없음'), other.filter(x => !comes(x))));
    }
    const none: Record<string, string> = { today: t('오늘 할 것이 없습니다. 위에 적거나, 다른 보기의 할 일을 오늘로 끌어 오세요.'), ahead: t('앞으로 잡힌 할 일이 없습니다.'),
      some: t('날짜 없이 적어 둔 것이 없습니다.'), given: t('맡은 것이 없습니다. 프로젝트의 할 일에서 담당으로 정해지면 여기에 모입니다.'), done: t('끝낸 것이 없습니다.') };
    replace(body, out.some(Boolean) ? out : empty(none[view] ?? t('할 일이 없습니다. 위에 적으세요.')));
  }

  /** Whose done ones stand beside a view's open ones. */
  const beside = (): ((x: Task) => boolean) => (view.startsWith('@') ? x => x.group === view.slice(1) : view === 'given' ? x => x.assignee === frame.uid : mine);

  // ── the bars: what was planned, and what came of it
  function drawPlan(list: Task[]): void {
    const over = view === 'done', since = over ? 0 : Date.now() / 1000 - DONE_PLAN * 86400, has = beside();
    const done = (over ? list : tasks.filter(x => x.done && has(x) && (x.done_at || x.updated) > since)).sort((a, b) => (b.done_at || b.updated) - (a.done_at || a.updated)).slice(0, DONE_SHOWN);
    const of = (xs: Task[]): Came[] => xs.map(x => came(x, today)).filter(c => c !== null);
    const open = of(over ? [] : list).sort((a, b) => Number(b.bad) - Number(a.bad) || a.start - b.start || a.end - b.end), ended = of(done), all = [...open, ...ended];
    replace(said, sums(all) || sentence(list));
    if (!all.length) { replace(body, empty(t('할 날이나 기한이 있는 할 일이 막대로 섭니다. 시작한 날은 하는 중으로 바꾼 날입니다.'))); return; }
    const lo = Math.max(over ? -3 * BEFORE : -BEFORE, Math.min(-1, ...all.map(c => c.start))), hi = Math.min(AFTER, Math.max(2, ...all.map(c => c.end + 1)));
    const scale = { lo, hi, marks: days(lo, hi), now: { at: .5, word: t('오늘') } };
    const words: [As, string][] = [['plan', t('계획')], ['moved', t('옮긴 만큼')], ['real', t('실제')], ['over', t('기한을 넘김')], ['late', t('시작하지 않고 넘김')]];
    const drawn = new Set(all.flatMap(c => c.bars.map(b => b.as)));
    const part = (name: string, rows: Came[], left = 0): Child => rows.length > 0 && h('section', { class: 'todo-group' }, groupHead([name, count(rows.length)], left ? t('날짜 없는 {left}개 빼고', { left }) : undefined),
      spans(rows.map(c => ({ ...c, open: () => choose(c.id), name: h('button', { type: 'button', class: 'todo-text', 'aria-expanded': String(c.id === chosen), onclick: () => choose(c.id === chosen ? '' : c.id) }, c.task.star && h('span', { class: 'todo-star', title: t('중요') }, '★'), h('span', { class: 'text' }, c.title)) })), scale));
    replace(body, spanKeys(words.filter(([as]) => drawn.has(as))), part(t('남은 것'), open, over ? 0 : list.length - open.length), part(over ? t('끝남') : t('끝남 · 최근 {n}일', { n: DONE_PLAN }), ended));
    for (const li of body.querySelectorAll<HTMLElement>('.span-row')) { const x = byId().get(li.dataset.span!)!; onMenu(li, () => menuOf(x), { label: x.text }); }
  }

  // ── the board, by how they stand
  function drawBoard(list: Task[]): void {
    const since = Date.now() / 1000 - DONE_BOARD * 86400;
    const all = byId(), top = (x: Task) => !x.parent || !all.has(x.parent);  // what lies under one is counted on it (1/3)
    const has = beside();
    const columns: [string, string, Task[], Partial<Task>][] = [
      ['todo', t('할 것'), list.filter(x => top(x) && x.state !== 'doing').sort(order), { done: false, state: '' }],
      ['doing', t('하는 중'), list.filter(x => top(x) && x.state === 'doing').sort(order), { done: false, state: 'doing' }],
      ['done', t('끝남 · 최근 {n}일', { n: DONE_BOARD }), tasks.filter(x => x.done && top(x) && has(x) && (x.done_at || x.updated) > since).sort((a, b) => b.done_at - a.done_at), { done: true }]];
    replace(body, h('div', { class: 'todo-board' }, columns.map(([id, name, xs, to]) => {
      const col = h('section', { class: 'todo-col', 'data-col': id }, groupHead(name, xs.length),
        h('ul', { class: 'todo-rows' }, xs.map(x => row(x))));
      dropOn(col, x => (id === 'done' ? !x.done : x.done || x.state !== to.state), x => change(x, to));
      return col;
    })));
  }

  // ── what the view comes to, in a sentence
  function sentence(list: Task[]): string {
    if (view === 'done') { const n = list.filter(x => dayKey(new Date((x.done_at || x.updated) * 1000)) > plus(today, -WEEK)).length; return t('지난 7일에 {n}개를 끝냈습니다.', { n }); }
    if (!list.length) return '';
    const late = list.filter(x => lateBy(x) > 0).length, est = list.reduce((n, x) => n + x.est, 0), unsaid = list.filter(x => !x.est).length;
    const parts = [t('{n}개', { n: list.length })];
    if (est) parts.push(unsaid ? t('어림 {time} (시간을 적지 않은 것 {n}개 빼고)', { time: timeWord(est), n: unsaid }) : t('어림 {time}', { time: timeWord(est) }));
    if (late) parts.push(t('기한이 지난 것 {n}개', { n: late }));
    return parts.join(' · ');
  }

  function drawNav(): void {
    const item = (v: string) => {
      const n = v === 'done' ? 0 : holds(v).length, late = v === 'today' && holds(v).some(x => lateBy(x) > 0);
      const b = h('button', { type: 'button', 'aria-current': v === view ? 'page' : null, 'data-view': v, onclick: () => { view = v; chosen = ''; draw(); } },
        h('span', null, viewOf(v).name()), n > 0 && h('span', { class: `badge${late ? ' bad' : ''}` }, String(n)));
      const to = VIEWS[v]?.drop;
      if (to) dropOn(b, x => !x.done && !viewOf(v).has(x), x => change(x, to(x)));
      return b;
    };
    replace(nav, h('div', { class: 'todo-views' }, ['today', 'ahead', 'some', 'given', 'all', 'done'].map(item)),
      projects.length > 0 && h('div', { class: 'todo-views' }, h('p', { class: 'todo-nav-head' }, t('프로젝트')), projects.map(g => item(`@${g}`))));
  }

  function drawAdd(): void {
    if (view === 'done' || view === 'given') { replace(add); return; }  // what is assigned to me is written on its project's list
    const v = viewOf(view), g = view.startsWith('@') ? view.slice(1) : '';
    const input = h('input', { type: 'text', name: 'task', maxlength: 200, autocomplete: 'off', 'aria-label': t('새 할 일'),
      placeholder: g ? t('프로젝트 {g} 의 할 일을 적고 Enter', { g }) : view === 'today' ? t('오늘 할 것을 적고 Enter') : view === 'ahead' ? t('내일 할 것을 적고 Enter') : t('할 일을 적고 Enter') });
    const f = h('form', { class: 'tasks-add' }, input);
    f.addEventListener('submit', async ev => {
      ev.preventDefault();
      const text = input.value.trim();
      if (!text) return;
      input.disabled = true;
      try { await cal.post('/tasks', { text, ...(v.seed?.() ?? {}) }); input.value = ''; await load(); }
      catch (e) { flash('error', message(e)); }
      input.disabled = false; input.focus();
    });
    replace(add, f);
  }

  // ── the chosen one, beside them: each field is kept as it is left
  let drawnSide = '';
  function drawSide(force = false): void {
    const x = byId().get(chosen);
    page.classList.toggle('open', !!x);
    if (!x) { drawnSide = ''; replace(side); return; }
    const now = JSON.stringify([x, under(x)]);
    if (!force && now === drawnSide) return;
    drawnSide = now;
    const field = document.activeElement instanceof HTMLElement && side.contains(document.activeElement) ? document.activeElement.getAttribute('name') : null;
    const set = (body: Partial<Task>) => change(x, body);
    const text = h('textarea', { name: 'text', rows: 1, maxlength: 200, class: 'todo-title', 'aria-label': t('할 일') }, x.text);
    const grow = () => { text.style.height = 'auto'; text.style.height = `${text.scrollHeight}px`; };
    text.addEventListener('input', grow);
    text.addEventListener('keydown', ev => { if (ev.key === 'Enter' && !ev.isComposing) { ev.preventDefault(); text.blur(); } });
    text.addEventListener('change', () => { const v = text.value.replace(/\s+/g, ' ').trim(); if (v && v !== x.text) void set({ text: v }); else text.value = x.text; });
    const date = (name: 'day' | 'due') => h('input', { type: 'date', name, value: x[name], onchange: (ev: Event) => void set({ [name]: (ev.target as HTMLInputElement).value }) });
    const at = h('input', { type: 'time', name: 'at', value: x.due_at ? hourOf(x.due_at) : '', disabled: !x.due, 'aria-label': t('기한 시각'),
      onchange: (ev: Event) => { const v = (ev.target as HTMLInputElement).value; const first = v && !x.due_at && !x.alarms.length && !x.alarms_else;
        void set({ due_at: v ? toUtc(new Date(`${x.due}T${v}`)) : '', ...(first ? { alarms: [0] } : {}) }); } });  // one with an hour rings at it, until said otherwise
    const est = h('select', { name: 'est', onchange: (ev: Event) => void set({ est: Number((ev.target as HTMLSelectElement).value) }) },
      h('option', { value: 0, selected: !x.est }, t('적지 않음')), [...new Set([...LENGTHS, ...(x.est ? [x.est] : [])])].sort((a, b) => a - b).map(n => h('option', { value: n, selected: n === x.est }, timeWord(n))));
    const repeat = h('select', { name: 'rrule', disabled: !comes(x), onchange: (ev: Event) => void set({ rrule: (ev.target as HTMLSelectElement).value }) },
      repeatChoices(x.rrule).map(([v, name]) => h('option', { value: v, selected: v === x.rrule }, name)));
    const alarm = h('select', { name: 'alarms', disabled: !comes(x), onchange: (ev: Event) => { const v = (ev.target as HTMLSelectElement).value; if (v) void set({ alarms: JSON.parse(v) as number[] }); } },
      alarmChoices(x.alarms, x.alarms_else, !x.due_at).map(([v, name]) => h('option', { value: v }, name)));
    const note = h('textarea', { name: 'note', rows: 4, maxlength: 4000, placeholder: t('메모') }, x.note);
    note.addEventListener('change', () => { if (note.value.trim() !== x.note) void set({ note: note.value }); });
    const kids = under(x).sort((a, b) => Number(a.done) - Number(b.done) || a.rank - b.rank);
    const step = h('input', { type: 'text', name: 'step', maxlength: 200, autocomplete: 'off', placeholder: t('하위 항목을 적고 Enter'), 'aria-label': t('새 하위 항목') });
    const steps = h('form', { class: 'tasks-add' }, step);
    steps.addEventListener('submit', async ev => {
      ev.preventDefault();
      if (!step.value.trim()) return;
      try { await cal.post('/tasks', { text: step.value.trim(), parent: x.id, ...(x.group ? { group: x.group } : {}) }); } catch (e) { flash('error', message(e)); }
      await load();
      side.querySelector<HTMLInputElement>('input[name=step]')?.focus();
    });
    const taken = x.blocks.reduce((n, b) => n + (b.allday ? 0 : lengthOf(b)), 0);
    const notes = h('div', { class: 'todo-links' });
    const people = x.group && mayAssign(x.group) ? h('select', { name: 'assignee', onchange: (ev: Event) => void set({ assignee: (ev.target as HTMLSelectElement).value }) },
      h('option', { value: '' }, t('담당 없음')), (members.get(x.group) ?? [x.assignee].filter(Boolean)).map(m => h('option', { value: m, selected: m === x.assignee }, m))) : null;
    replace(side,
      h('div', { class: 'todo-side-head' },
        h('label', { class: 'check inline' }, h('input', { type: 'checkbox', name: 'done', checked: x.done, onchange: () => void finish(x) }), h('span', null, x.done ? t('끝남') : t('끝냄'))),
        h('span', { class: 'actions' },
          h('button', { type: 'button', class: 'link todo-star', 'aria-pressed': String(x.star), title: t('중요'), 'aria-label': t('중요'), onclick: () => void set({ star: !x.star }) }, x.star ? '★' : '☆'),
          menuButton(() => menuOf(x)), button(t('닫기'), () => choose(''), 'link'))),
      text,
      x.group && h('p', { class: 'small' }, t('프로젝트'), ' ', ref('project', x.group)),
      h('div', { class: 'todo-fields' },
        h('label', null, t('할 날'), date('day')), h('label', null, t('예상 시간'), est),
        h('div', { class: 'todo-due' }, h('label', null, t('기한'), date('due')), h('label', null, t('시각'), at)),
        h('label', null, t('반복'), repeat), h('label', null, t('알림'), alarm),
        !x.done && h('label', null, t('상태'), h('select', { name: 'state', onchange: (ev: Event) => void set({ state: (ev.target as HTMLSelectElement).value as Task['state'] }) },
          h('option', { value: '', selected: !x.state }, t('할 것')), h('option', { value: 'doing', selected: x.state === 'doing' }, t('하는 중')))),
        (x.began || x.done || x.state === 'doing') && h('label', null, t('시작한 날'), h('input', { type: 'date', name: 'began', max: x.done ? dayKey(new Date(x.done_at * 1000)) : today, value: x.began && dayKey(new Date(x.began)),
          onchange: (ev: Event) => void set({ began: beganOn((ev.target as HTMLInputElement).value, x) }) })),
        people ? h('label', null, t('담당'), people) : x.assignee && h('p', { class: 'small' }, t('담당'), ' ', h('code', null, x.assignee))),
      note,
      !x.parent && [h('h3', null, t('하위 항목'), kids.length > 0 && h('span', { class: 'badge' }, `${kids.filter(y => y.done).length}/${kids.length}`)),
        kids.length > 0 && h('ul', { class: 'todo-rows' }, kids.map(y => row(y, true))), steps],
      x.parent && h('p', { class: 'small' }, t('위에 있는 것'), ' ', button(byId().get(x.parent)?.text ?? '', () => choose(x.parent), 'link')),
      h('h3', null, t('잡은 시간'), taken > 0 && h('span', { class: 'muted small' }, ' ', x.est ? t('{taken} / 예상 {est}', { taken: timeWord(taken), est: timeWord(x.est) }) : timeWord(taken))),
      x.blocks.length > 0 && h('ul', { class: 'linked' }, x.blocks.map(b => { const s = new Date(b.start), e = new Date(b.end); return h('li', { 'data-linked': `event:${b.id}` },
        ref('event', b.id, b.allday ? dayWord(b.start) : `${dayWord(dayKey(s))} ${hm(s)} – ${hm(e)}`), b.summary !== x.text && h('span', { class: 'muted small' }, b.summary)); })),
      !x.done && h('p', { class: 'linked-add' }, button(t('시간 잡기…'), async () => { if (await askTime(x)) await load(); }, 'link')),
      h('h3', null, t('이어진 것')), notes,
      h('p', { class: 'actions todo-side-foot' }, button(t('지우기…'), () => remove(x), 'secondary danger-text')));
    const due = x.moved.filter(m => m.field === 'due');
    if (due.length) side.querySelector('.todo-due')!.append(h('p', { class: 'small muted todo-moved' }, t('처음에는 {day}까지 · {n}번 옮김', { day: dayWord(due[0].was), n: due.length })));
    requestAnimationFrame(grow);
    void linked(notes, `task:${x.id}`, { add: ['note'], skip: ['event'], name: x.text, group: x.group }).catch(e => replace(notes, h('p', { class: 'flash error' }, message(e))));
    if (field) side.querySelector<HTMLElement>(`[name="${field}"]`)?.focus();
    if (x.group && mayAssign(x.group) && !members.has(x.group)) {
      members.set(x.group, []);
      void cal.get(`/members?group=${encodeURIComponent(x.group)}`).then(m => { members.set(x.group, m.members); drawSide(true); }).catch(() => { /* the ones there are stand */ });
    }
  }
  function choose(id: string): void {
    chosen = id;
    address();
    for (const el of body.querySelectorAll<HTMLElement>('.todo-row, .span-row')) { const on = (el.dataset.task ?? el.dataset.span) === id; el.classList.toggle('sel', on); el.querySelector('.todo-text')?.setAttribute('aria-expanded', String(on)); }
    drawSide(true);
    if (id) side.scrollTop = 0; else body.querySelector<HTMLElement>('.todo-text')?.focus({ preventScroll: true });
  }

  const lookAs = (v: Look): void => { look = v; try { localStorage.setItem(LOOK, v); } catch { /* off */ } draw(); };
  function drawSwitch(): void {
    const names: Record<Look, string> = { list: t('목록'), board: t('판'), plan: t('계획과 실제') };
    replace(switcher,
      view === 'done' && tasks.some(x => x.done && !x.group) && button(t('끝난 것 치우기…'), async () => {
        if (!await dialog(t('끝난 것 치우기'), h('p', null, t('내 목록에서 끝난 할 일을 모두 지웁니다.')), { ok: t('치우기'), danger: true })) return;
        await cal.post('/tasks/clear-done'); await load();
      }, 'link'),
      choice(LOOKS.filter(x => view !== 'done' || x !== 'board').map(x => [x, names[x]]), view === 'done' && look === 'board' ? 'list' : look, v => lookAs(v as Look), { 'aria-label': t('모양'), 'data-row': 'todo-look' }));
  }
  function draw(): void {
    address();
    drawNav(); drawAdd(); drawSwitch();
    const list = holds(view);
    replace(said, sentence(list));
    if (look === 'plan') drawPlan(list); else if (look === 'board' && view !== 'done') drawBoard(list); else drawList(list);
    drawSide();
  }
  async function load(): Promise<void> {
    const r = await cal.get('/tasks?list=every');
    if (page.isConnected || !tasks.length) { tasks = r.tasks; draw(); }
  }

  const listed = await cal.get('/calendars');
  projects = listed.projects ?? [];
  rights = listed.rights ?? {};
  if (view.startsWith('@') ? !projects.includes(view.slice(1)) : !VIEWS[view]) view = 'today';
  replace(main(), pageHead(t('할 일')), page);
  const views = ['today', 'ahead', 'some', 'given', 'all', 'done'];
  keys([
    { key: 'n', label: t('새 할 일'), run: () => add.querySelector('input')?.focus() },
    ...views.map((v, i) => ({ key: String(i + 1), label: VIEWS[v].name(), run: () => { view = v; chosen = ''; draw(); } })),
    { key: 'b', label: t('모양 바꾸기'), run: () => { const may = LOOKS.filter(x => view !== 'done' || x !== 'board'); lookAs(may[(may.indexOf(look) + 1) % may.length]); } },
    { key: 'c', label: t('캘린더로'), when: () => !!href('week', today), run: () => go(href('week', today)!) },
    { key: 'Escape', label: t('닫기'), when: () => !!chosen, run: () => choose('') },
  ]);
  await load();
}
