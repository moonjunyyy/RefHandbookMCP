// Many things picked at once out of a list of them (docs/frame.md §1, R19): a box on each line, one for all that is shown, a run
// of them with Shift, and a field that narrows the list. What they are and what is done with the picked ones is the caller's: its
// buttons stand beside the field (`tools`), or are the OK of the dialog the list is in. A list may be a tree, whose branches open.

import { h, num, replace } from '/auth/static/site.js';
import type { Child } from '/auth/static/site.js';
import { t } from './i18n';

export interface One {
  id: string;
  name: string;
  full?: string;      // as it is called where the tree is not seen: in what the field found
  mark?: Child;
  note?: Child;       // at the end of its line
  deep?: number;      // in a tree: how many it is under. The list is in the tree's order
  fixed?: boolean;    // shown, and not to be picked: it goes with what it is in
}
export interface Many { el: HTMLElement; picked: Set<string>; draw(all?: One[]): void; clear(): void }

const SHOWN = 400;    // lines drawn at once; more are found by the field
const OPEN = 60;      // a tree of no more than this stands open at first

/** `changed`: something was picked, or let go. */
export function many(all: One[], { label, find = t('찾기'), picked = [], tools, changed = () => undefined }: { label: string; find?: string; picked?: Iterable<string>; tools?: Child; changed?: () => void }): Many {
  const on = new Set(picked), turned = new Set<string>(), boxes = new Map<string, HTMLInputElement>();  // `turned`: the branches that stand otherwise than at first
  let rows: One[] = [], anchor = '';
  const field = h('input', { type: 'search', placeholder: find, 'aria-label': find, oninput: () => draw() });
  field.addEventListener('keydown', ev => { if (ev.key === 'Enter') { ev.preventDefault(); ev.stopPropagation(); } });  // it narrows; it does not say OK for the dialog it is in
  const every = h('input', { type: 'checkbox', 'aria-label': t('보이는 것 모두 고르기'), title: t('보이는 것 모두 고르기'), onchange: () => {
    for (const r of rows) if (!r.fixed) { if (every.checked) on.add(r.id); else on.delete(r.id); }
    show(); changed();
  } });
  const count = h('span', { class: 'small muted many-count', role: 'status' }), list = h('ul', { class: 'many-list' });
  const isOpen = (r: One): boolean => (all.length <= OPEN) !== turned.has(r.id);

  function pick(r: One, through: boolean): void {
    const want = !on.has(r.id), a = rows.findIndex(x => x.id === anchor), b = rows.indexOf(r);
    for (const x of through && a >= 0 ? rows.slice(Math.min(a, b), Math.max(a, b) + 1) : [r]) if (!x.fixed) { if (want) on.add(x.id); else on.delete(x.id); }
    anchor = r.id;
    show(); changed();
  }
  /** The boxes as they are picked. */
  function show(): void {
    for (const [id, box] of boxes) box.checked = on.has(id);
    const may = rows.filter(r => !r.fixed), n = may.filter(r => on.has(r.id)).length;
    every.checked = n > 0 && n === may.length;
    every.indeterminate = n > 0 && n < may.length;
    every.disabled = !may.length;
    replace(count, on.size ? t('{n}개 고름', { n: num(on.size) }) : t('{n}개', { n: num(rows.length) }));
  }
  function line(r: One, i: number, tree: boolean): HTMLElement {
    const box = h('input', { type: 'checkbox', checked: on.has(r.id), disabled: r.fixed }), name = tree ? r.name : r.full ?? r.name;
    box.addEventListener('click', ev => pick(r, ev.shiftKey));
    boxes.set(r.id, box);
    const has = tree && (all[all.indexOf(r) + 1]?.deep ?? 0) > (r.deep ?? 0);
    const turn = (): void => { if (!turned.delete(r.id)) turned.add(r.id); draw(); list.children[i]?.querySelector<HTMLElement>('.many-turn')?.focus(); };
    return h('li', { class: `many-one${r.fixed ? ' fixed' : ''}`, 'data-id': r.id, style: tree && r.deep ? `--deep: ${r.deep}` : null },
      tree && (has ? h('button', { type: 'button', class: 'many-turn', 'aria-expanded': String(isOpen(r)), 'aria-label': t('{name} 안의 것', { name: r.name }), onclick: turn }) : h('span', { class: 'many-turn' })),
      h('label', { title: r.full ?? r.name }, box, r.mark, h('span', { class: 'many-name' }, name)), r.note);
  }
  function draw(next?: One[]): void {
    if (next) { all = next; for (const id of [...on]) if (!all.some(r => r.id === id && !r.fixed)) on.delete(id); }
    const words = field.value.toLowerCase().split(/\s+/).filter(Boolean), tree = !words.length && all.some(r => r.deep);
    let shut = Infinity;
    rows = words.length ? all.filter(r => words.every(w => (r.full ?? r.name).toLowerCase().includes(w)))
      : all.filter(r => { const deep = r.deep ?? 0; if (deep > shut) return false; shut = isOpen(r) ? Infinity : deep; return true; });
    boxes.clear();
    replace(list, rows.slice(0, SHOWN).map((r, i) => line(r, i, tree)),
      rows.length > SHOWN && h('li', { class: 'many-one small muted' }, t('{n}개 더 있습니다. 찾아서 좁히세요. 모두 고르면 함께 고릅니다.', { n: num(rows.length - SHOWN) })),
      !rows.length && h('li', { class: 'many-one small muted' }, words.length ? t('맞는 것이 없습니다.') : t('비어 있습니다.')));
    show();
  }
  draw();
  return { el: h('div', { class: 'many-pick', role: 'group', 'aria-label': label }, h('div', { class: 'many-head' }, every, field, count, tools), list), picked: on, draw, clear: () => { on.clear(); show(); changed(); } };
}
