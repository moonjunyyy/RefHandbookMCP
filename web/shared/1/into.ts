// The one window in which a folder is picked (docs/frame.md §1.7 R36), wherever something goes into one: files, notes, photos, a policy's
// block. The folders stand as the tree they are, all of them, so one whose name is hard to type is found by looking; the field narrows
// them, and where the place makes folders it writes a new one. What speaks for some of them — where photos like these are, where the
// person put things lately — stands before the others.

import { dialog, h, message, num, replace, tag } from '/auth/static/site.js';
import type { Child } from '/auth/static/site.js';
import { mark } from './filekind';
import { t } from './i18n';
import { long, plain, seeker } from './long';

export interface Dir { path: string; name: string; leaf?: boolean /* nothing in it to unfold */; note?: Child; /** It cannot be the one. */ not?: boolean }
export interface Offer { path: string; note?: Child; new?: boolean; not?: boolean }
export interface Offers { title: string; of: Offer[] }
export interface Into {
  /** The folders in one, in their order; at once where the place has them at hand. */
  list(dir: string): Dir[] | Promise<Dir[]>;
  /** All of them, where the place has them at hand: what the field looks through. Else it looks through those that were unfolded. */
  all?: Dir[];
  /** The place's own folder, by its name, where it may be the one too. */
  top?: { name: string; not?: boolean };
  /** The one that is picked at first; the tree is open down to it, or to `near`. */
  now?: string | null;
  near?: string;
  /** One that is not there may be written. */
  make?: boolean;
  offers?: Offers[] | Promise<Offers[]>;
  /** What goes there, said over the folders. */
  say?: Child;
}
const OPEN = 60;  // a tree of no more than this stands open at first
const above = (p: string): string => p.slice(0, Math.max(0, p.lastIndexOf('/')));
const ways = (p: string): string[] => p.split('/').filter(Boolean).map((_, i, all) => all.slice(0, i + 1).join('/'));

/** The folder that was picked (`new`: it is not there yet), or null. */
export async function into(title: string, o: Into, ok: string): Promise<{ path: string; new: boolean } | null> {
  const open = new Set<string>(ways(o.near ?? above(o.now ?? ''))), kids = new Map<string, Dir[] | string>();
  let chosen: string | null = o.now ?? null, offers: Offers[] = [], waits = false;  // `waits`: what speaks for some is not here yet, and its place is kept
  const field = h('input', { type: 'search', autocomplete: 'off', placeholder: o.make ? t('찾거나 새 폴더 이름 쓰기') : t('폴더 찾기'), 'aria-label': t('폴더') });
  const list = h('ul', { class: 'many-list into-list', role: 'radiogroup', 'aria-label': t('폴더') }), said = h('p', { class: 'small muted into-said', role: 'status' });
  const clean = (): string => field.value.split('/').map(x => x.trim()).filter(Boolean).join('/');

  /** The folders of one: as they are at hand, or asked for now and drawn when they are there. */
  function held(dir: string): Dir[] {
    const had = kids.get(dir);
    if (Array.isArray(had)) return had;
    if (had === undefined) {
      const got = o.list(dir);
      if (Array.isArray(got)) { kids.set(dir, got); return got; }
      kids.set(dir, ' ');
      void got.then(x => { kids.set(dir, x); }, e => { kids.set(dir, message(e)); }).then(() => draw(true));
    }
    return [];
  }
  const known = (): Dir[] => o.all ?? [...kids.values()].flatMap(x => (Array.isArray(x) ? x : []));
  const at = (path: string): Dir | undefined => known().find(d => d.path === path);
  const there = (path: string): boolean => (path === '' ? !!o.top : !!at(path) || (!o.all && path === o.now));
  /** Where a place tells one folder at a time, a way that is written is followed down as far as it goes. */
  const follow = (): void => { if (!o.all) for (const w of ways(clean())) if (at(w)) held(w); };

  type Row = { d: Dir; deep: number; full?: boolean; turns?: boolean; new?: boolean; offer?: boolean } | { title: string } | { word: string; deep: number };
  function rows(): Row[] {
    const seek = seeker(field.value), out: Row[] = [];
    if (waits && !seek) out.push({ title: t('제안하는 폴더') }, { word: t('찾는 중…'), deep: 0 });
    for (const s of offers) {
      const of = s.of.filter(x => !seek || seek(x.path));
      if (of.length) out.push({ title: s.title }, ...of.map(x => ({ d: { path: x.path, name: x.path || o.top?.name || '', note: x.note, not: x.not }, deep: 0, full: true, new: x.new, offer: true })));
    }
    const first = out.length;
    if (seek) { out.push(...known().filter(d => seek(d.path)).map(d => ({ d, deep: 0, full: true }))); if (first && out.length > first) out.splice(first, 0, { title: t('찾은 폴더') }); return out; }
    if (first) out.push({ title: t('모든 폴더') });
    if (o.top) out.push({ d: { path: '', name: o.top.name, not: o.top.not }, deep: 0 });
    const walk = (dir: string, deep: number): void => {
      for (const d of held(dir)) { const turns = !d.leaf && kids.get(d.path)?.length !== 0; out.push({ d, deep, turns }); if (turns && open.has(d.path)) walk(d.path, deep + 1); }
      const word = kids.get(dir);
      if (typeof word === 'string') out.push({ word: word.trim() || t('불러오는 중…'), deep });
    };
    walk('', o.top ? 1 : 0);
    return out;
  }
  let turning = false;  // something in the tree unfolds: the others are in line with it
  function line(r: Row): HTMLElement {
    if ('title' in r) return h('li', { class: 'into-title small muted', role: 'presentation' }, r.title);
    if ('word' in r) return h('li', { class: 'many-one small muted', style: `--deep: ${r.deep}` }, r.word);
    const { d } = r, turn = (): void => { if (!open.delete(d.path)) open.add(d.path); draw(true); list.querySelector<HTMLElement>(`[data-path="${CSS.escape(d.path)}"] .many-turn`)?.focus(); };
    return h('li', { class: `many-one${d.not ? ' fixed' : ''}`, 'data-path': d.path, style: r.deep ? `--deep: ${r.deep}` : null },
      r.turns ? h('button', { type: 'button', class: 'many-turn', 'aria-expanded': String(open.has(d.path)), 'aria-label': t('{name} 안의 것', { name: d.name }), onclick: turn }) : !r.full && turning && h('span', { class: 'many-turn' }),
      h('label', { title: d.path }, h('input', { type: 'radio', name: r.offer ? 'to-offer' : 'to', value: d.path, checked: d.path === chosen, disabled: !!d.not, onchange: () => { chosen = d.path; say(); } }), mark({ name: '', kind: 'dir' }), h('span', { class: 'many-name' }, r.full ? d.path || d.name : d.name)),
      r.new && tag(t('새 폴더')), d.note && h('span', { class: 'into-note small muted' }, d.note));
  }
  /** `same`: what is drawn is what stood there, a little otherwise: it stays where it is scrolled to. */
  function draw(same = false): void {
    follow();
    if (chosen !== null && at(chosen)?.not) chosen = null;
    const all = rows(), on = chosen === null ? -1 : all.findIndex(r => 'd' in r && r.d.path === chosen);
    turning = all.some(r => 'd' in r && r.turns);
    const nothing = h('li', { class: 'many-one small muted' }, !field.value.trim() ? t('이 안에는 폴더가 없습니다.') : o.all ? t('맞는 폴더가 없습니다.') : t('펼친 폴더 가운데에는 없습니다. 찾는 말을 지우고 폴더를 펼쳐 보세요.'));
    long(list, all, line, { to: Math.max(on, 0), same, empty: nothing });
    if (!same && on > 0 && !waits && !offers.length) list.querySelector('input:checked')?.closest('li')?.scrollIntoView({ block: 'center' });
    say();
  }
  /** What the press would do: into which folder, and whether it is made for it. */
  function say(): void {
    for (const x of list.querySelectorAll<HTMLInputElement>('input[type=radio]')) x.checked = x.value === chosen;  // one that is put forward stands among the others too
    const ok_ = said.closest('form')?.querySelector<HTMLButtonElement>('button[type=submit]');
    if (ok_) ok_.disabled = chosen === null;
    const fresh = chosen !== null && !there(chosen), twin = fresh ? known().find(d => plain(d.path) === plain(chosen!)) : undefined;  // two folders, easily taken for one
    const inIt = o.make && chosen && !fresh && h('button', { type: 'button', class: 'link', onclick: () => { field.value = `${chosen}/`; chosen = null; draw(); field.focus(); } }, t('이 안에 새 폴더…'));
    replace(said, chosen === null ? (field.value.trim() && !clean().length ? '' : t('폴더를 고르세요.')) : [fresh && [tag(t('새 폴더')), ' '], h('b', null, chosen || o.top?.name), inIt && [' · ', inIt],
      twin && [' · ', t('글자만 조금 다른 폴더가 있습니다:'), ' ', h('button', { type: 'button', class: 'link', onclick: () => { chosen = twin.path; field.value = ''; for (const w of ways(above(twin.path))) open.add(w); draw(); } }, twin.path)]]);
  }
  field.addEventListener('input', () => {
    const path = clean();
    chosen = path && (o.make || at(path)) ? path : null;
    draw();
  });
  field.addEventListener('keydown', ev => { if (ev.key === 'ArrowDown') { ev.preventDefault(); list.querySelector<HTMLElement>('input:not(:disabled)')?.focus(); } });
  list.addEventListener('keydown', ev => {
    const row = (ev.target as Element).closest<HTMLElement>('[data-path]'), turn = row?.querySelector<HTMLElement>('button.many-turn');
    if (!row || (ev.key !== 'ArrowRight' && ev.key !== 'ArrowLeft') || (ev.target as Element).matches('.many-turn')) return;
    ev.preventDefault(); ev.stopPropagation();  // sideways it unfolds, and not the next one of the buttons
    const on = ev.key === 'ArrowRight';
    if (turn && open.has(row.dataset.path!) !== on) { if (on) open.add(row.dataset.path!); else open.delete(row.dataset.path!); draw(true); list.querySelector<HTMLElement>('input:checked')?.focus(); }
  });
  list.addEventListener('dblclick', ev => { const x = (ev.target as Element).closest('.many-one:not(.fixed) > label'); if (x) x.closest('form')?.requestSubmit(); });

  if (o.all && o.all.length <= OPEN) for (const d of o.all) open.add(d.path);
  if (o.make && o.now && o.all && !there(o.now)) field.value = o.now;  // one that is to be made, as it was thought of
  if (Array.isArray(o.offers)) offers = o.offers;
  else if (o.offers) { waits = true; void o.offers.catch(() => [] /* without them it is the folders alone */).then(x => { waits = false; offers = x.filter(s => s.of.length); if (list.isConnected) draw(list.scrollTop > 0 || !!offers.length); }); }
  draw();
  if (matchMedia('(pointer: coarse)').matches) { list.tabIndex = -1; list.setAttribute('autofocus', ''); }  // a keyboard that comes up by itself would stand over the folders
  const body = h('div', { class: 'into' }, o.say, h('div', { class: 'many-pick' }, h('div', { class: 'many-head' }, field, h('span', { class: 'small muted many-count' }, o.all ? t('{n}개', { n: num(o.all.length) }) : null)), list), said);
  const answer = dialog(title, body, { ok });
  say();
  if (!await answer || chosen === null) return null;
  return { path: chosen, new: !there(chosen) };
}
