// What a thing is linked to (docs/todo.md "Links"): a to-do, an event or a note, and what stands on its other side, drawn
// the same wherever it is — the to-do's side, the event's card, the note's head. A link has no direction, so taking it out
// here takes it out there. A thing has an address: task:<id> · event:<id> · note:<vault>/<path>.

import { api, button, choice, dialog, flash, h, link, menuButton, message, replace } from '/auth/static/site.js';
import type { Child, Json } from '/auth/static/site.js';
import { t } from './i18n';
import { cal, dayKey, dayWord, hm, todayKey } from './todo';
import type { Task } from './todo';

const vaults = api('/vault/api/v1');
type Kind = 'task' | 'event' | 'note';
export interface Linked { address: string; kind: Kind; id?: string; title?: string; done?: boolean; due?: string; day?: string; group?: string;
                          start?: string; end?: string; allday?: boolean; vault?: string; path?: string }

const noteHref = (x: Linked) => `/vault/${x.vault}/${(x.path ?? '').split('/').map(encodeURIComponent).join('/')}`;
const noteName = (path: string) => path.split('/').pop()!.replace(/\.md$/, '');

/** One linked thing: what it is, where it opens; a to-do is checked off here. */
function shown(x: Linked, again: () => Promise<void>): Child {
  if (x.kind === 'note') return [h('span', { class: 'linked-kind', 'aria-hidden': 'true' }, '📝'), link(noteHref(x), noteName(x.path ?? ''))];
  if (x.kind === 'task') return [h('span', { class: 'linked-kind' }, h('input', { type: 'checkbox', checked: !!x.done, 'aria-label': t('끝냄: {text}', { text: x.title ?? '' }),
      onchange: (ev: Event) => void cal.patch(`/tasks/${x.id}`, { done: (ev.target as HTMLInputElement).checked, today: todayKey() }).catch(e => flash('error', message(e))).then(again) })),
    link(`/todo?t=${encodeURIComponent(x.id ?? '')}`, h('span', { class: x.done ? 'over' : null }, x.title)),
    !x.done && x.due && h('span', { class: 'muted small' }, t('{day}까지', { day: dayWord(x.due) }))];
  const at = new Date(x.allday ? `${x.start}T00:00` : x.start ?? '');
  return [h('span', { class: 'linked-kind', 'aria-hidden': 'true' }, '🗓️'),
    link(`/calendar?v=day&d=${dayKey(at)}`, x.title), h('span', { class: 'muted small' }, dayWord(dayKey(at)), !x.allday && ` ${hm(at)}`)];
}

/** Draw into `host` what is linked to `one`. `add`: the kinds that may be linked from here; `skip`: those shown elsewhere
 * beside it; `name`: what a new note or to-do made from here is first called. */
export async function linked(host: HTMLElement, one: string, opts: { add: Kind[]; skip?: Kind[]; name?: string; group?: string; changed?: () => void }): Promise<void> {
  const draw = async (): Promise<void> => {
    const { links } = await cal.get(`/links?of=${encodeURIComponent(one)}`) as { links: Linked[] };
    const list = links.filter(x => !opts.skip?.includes(x.kind));
    const again = async () => { await draw(); opts.changed?.(); };
    replace(host,
      list.length > 0 && h('ul', { class: 'linked' }, list.map(x => h('li', { 'data-linked': x.address }, shown(x, again),
        menuButton(() => [{ items: [{ label: t('연결 끊기'), run: async () => {
          await cal.del(`/links?a=${encodeURIComponent(one)}&b=${encodeURIComponent(x.address)}`); await again();
        } }] }])))),
      h('p', { class: 'linked-add' },
        opts.add.includes('note') && button(t('노트 잇기…'), async () => { if (await linkNote(one, opts.name ?? '')) await again(); }, 'link'),
        opts.add.includes('task') && button(t('할 일 잇기…'), async () => { if (await linkTask(one, opts.name ?? '', opts.group ?? '')) await again(); }, 'link')));
  };
  await draw();
}

/** A box to find one of many by, and what was found, one of which is chosen; the last may be what was typed, made anew. */
function finder(label: string, first: string, look: (q: string) => Promise<{ key: string; text: Child; sub?: Child }[]>, fresh?: (q: string) => string):
    { el: HTMLElement; picked: () => string; look: () => Promise<void> } {
  let picked = '', version = 0, timer = 0;
  const box = h('input', { type: 'search', name: 'find', value: first, 'aria-label': label, placeholder: label, autocomplete: 'off' });
  const list = h('ul', { class: 'found', role: 'listbox', 'aria-label': label });
  const NEW = '+';
  async function run(): Promise<void> {
    const mine = ++version, q = box.value.trim();
    let found: { key: string; text: Child; sub?: Child }[];
    try { found = await look(q); } catch (e) { if (mine === version) replace(list, h('li', { class: 'flash error' }, message(e))); return; }
    if (mine !== version) return;
    const rows = [...found, ...(q && fresh ? [{ key: NEW, text: fresh(q), sub: undefined }] : [])];
    if (!rows.some(r => r.key === picked)) picked = rows[0]?.key ?? '';
    replace(list, rows.length ? rows.map(r => h('li', null, h('label', { class: 'check inline' },
      h('input', { type: 'radio', name: 'found', value: r.key, checked: r.key === picked, onchange: () => { picked = r.key; } }),
      h('span', { class: 'found-text' }, r.text, r.sub && h('span', { class: 'muted small' }, ' ', r.sub))))) : h('li', { class: 'muted' }, t('없음')));
  }
  box.addEventListener('input', () => { window.clearTimeout(timer); timer = window.setTimeout(() => void run(), 200); });
  return { el: h('div', { class: 'finder' }, box, list), picked: () => (picked === NEW ? `${NEW}${box.value.trim()}` : picked), look: run };
}

/** Choose a note of one's vaults, or make one, and link it. */
async function linkNote(one: string, name: string): Promise<boolean> {
  const all = ((await vaults.get('/vaults')).vaults as Json[]).filter(v => v.status === 'ok');
  if (!all.length) { flash('error', t('노트가 있는 볼트가 없습니다. 노트 앱에서 볼트를 먼저 더하세요.')); return false; }
  let v = all[0];
  const f = finder(t('노트 찾기'), '', async q => {
    const r = q ? (await vaults.get(`/vaults/${v.id}/search?q=${encodeURIComponent(q)}`)).hits : (await vaults.get(`/vaults/${v.id}/recent?n=8`)).notes;
    return (r as Json[]).slice(0, 12).map(x => ({ key: x.path as string, text: noteName(x.path), sub: (x.path as string).includes('/') ? (x.path as string).split('/').slice(0, -1).join('/') : undefined }));
  }, q => t('새 노트 "{name}" 만들기', { name: q }));
  void f.look();
  const ok = await dialog(t('노트 잇기'), h('div', null,
    all.length > 1 && choice(all.map(x => [x.id, x.group ? `${x.name} · ${x.group}` : x.name]), v.id, id => { v = all.find(x => x.id === id)!; void f.look(); }, { 'aria-label': t('볼트') }),
    f.el, name && h('p', { class: 'muted small' }, name)), { ok: t('잇기') });
  let path = f.picked();
  if (!ok || !path) return false;
  if (path.startsWith('+')) {
    path = `${path.slice(1).replace(/\.md$/, '')}.md`;
    await vaults.put(`/vaults/${v.id}/file?path=${encodeURIComponent(path)}`, { text: `# ${noteName(path)}\n\n` });
  }
  await cal.post('/links', { a: one, b: `note:${v.id}/${path}`, ...(v.group ? { group: v.group } : {}) });
  return true;
}

/** Choose a to-do not done yet, or write one, and link it. */
async function linkTask(one: string, name: string, group: string): Promise<boolean> {
  const open = ((await cal.get('/tasks?list=every')).tasks as Task[]).filter(x => !x.done);
  const f = finder(t('할 일 찾기'), '', async q => open.filter(x => x.text.toLowerCase().includes(q.toLowerCase())).slice(0, 12)
    .map(x => ({ key: x.id, text: x.text, sub: [x.group, x.due && t('{day}까지', { day: dayWord(x.due) })].filter(Boolean).join(' · ') })), q => t('새 할 일 "{name}" 적기', { name: q }));
  void f.look();
  const ok = await dialog(t('할 일 잇기'), h('div', null, f.el, name && h('p', { class: 'muted small' }, name)), { ok: t('잇기') });
  let id = f.picked();
  if (!ok || !id) return false;
  if (id.startsWith('+')) id = (await cal.post('/tasks', { text: id.slice(1), ...(group ? { group } : {}) })).id;
  await cal.post('/links', { a: one, b: `task:${id}`, ...(group && one.startsWith('note:') ? { group } : {}) });
  return true;
}
