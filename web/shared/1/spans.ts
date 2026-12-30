// What was planned against what came of it: a row a thing, the plan's bar over the bar of what came, all on one scale of numbers —
// days, an amount. What the numbers mean, and every word, is the caller's. A row's particulars come up over it, under the pointer or with
// the focus, and at a tap where there is no pointer; they are also what a screen reader is told of the bars (docs/frame.md §1, R21). The
// to-dos draw days with it, the books amounts.

import { h, locale, replace } from '/auth/static/site.js';
import type { Child } from '/auth/static/site.js';

/** plan: as it was first meant · moved: what was put onto it since · real: what came · over: of that, what went past the end ·
 *  late: past the end, and nothing came. */
export type As = 'plan' | 'moved' | 'real' | 'over' | 'late';
export interface Bar { as: As; from: number; to: number }  // `to` is where it ends; from === to: a moment
export interface Fact { name: string; text: string; as?: As }
export interface Row {
  id: string;
  title: string;      // over its particulars
  name: Child;        // at the head of its line
  said: string;       // what the two come to, at the end of it
  bad?: boolean;
  bars: Bar[];
  facts: Fact[];
  open?: () => void;  // a press on the bars, by a pointer that has shown the particulars already
}
export interface Scale { lo: number; hi: number; marks: { at: number; word: string }[]; now?: { at: number; word: string } }

const DAY = 864e5;
const STEPS = [1, 2, 7, 14];  // days between two marks; further apart, by months
const MARKS = 7;              // no more than so many are read at a glance

/** The marks of a run of days, each a number of days from `today`: every day, week or month, as many as are read at a glance. */
export function days(lo: number, hi: number, today = new Date()): Scale['marks'] {
  const date = (n: number): Date => new Date(today.getFullYear(), today.getMonth(), today.getDate() + n);
  const step = STEPS.find(s => (hi - lo) / s <= MARKS), out: Scale['marks'] = [];
  if (step) {
    const first = step < 7 ? 0 : -((date(0).getDay() + 6) % 7);  // weeks begin on a Monday
    for (let n = first + Math.ceil((lo - first) / step) * step; n < hi; n += step) out.push({ at: n, word: date(n).toLocaleDateString(locale(), { month: 'numeric', day: 'numeric' }) });
    return out;
  }
  const each = Math.ceil((hi - lo) / 30 / MARKS), from = date(lo);
  for (let m = 1; ; m += each) {
    const d = new Date(from.getFullYear(), from.getMonth() + m, 1), n = Math.round((d.getTime() - date(0).getTime()) / DAY);
    if (n >= hi) return out;
    out.push({ at: n, word: d.toLocaleDateString(locale(), { month: 'short' }) });
  }
}

const swatch = (as?: As): Child => as && h('i', { class: 'span', 'data-as': as, 'aria-hidden': 'true' });

/** What each kind of bar is, in words. */
export const spanKeys = (keys: [As, string][]): HTMLElement => h('ul', { class: 'span-keys' }, keys.map(([as, word]) => h('li', null, swatch(as), word)));

let shown: (() => void) | null = null;  // what puts the particulars away that are up: one row's at a time, whatever it is drawn in

export function spans(rows: Row[], scale: Scale): HTMLElement {
  const { lo, hi, marks, now } = scale, at = (n: number): number => Math.min(1, Math.max(0, (n - lo) / (hi - lo)));
  const percent = (n: number): string => `${(100 * at(n)).toFixed(2)}%`;
  const near = (n: number): boolean => !!now && Math.abs(at(n) - at(now.at)) < .09;

  function bar(b: Bar): HTMLElement | null {
    if (b.to < lo || b.from > hi) return null;
    const el = h('span', { class: `span${b.from === b.to ? ' moment' : ''}`, 'data-as': b.as });
    el.style.setProperty('--from', String(at(b.from)));
    el.style.setProperty('--to', String(at(b.to)));
    return el;
  }
  const lines = new Map<HTMLElement, Row>();
  const list = h('ul', null, rows.map(r => {
    const more = [r.bars.some(b => b.from < lo) && 'lo', r.bars.some(b => b.to > hi) && 'hi'].filter(Boolean).join(' ');  // it goes on past what is shown
    const track = h('div', { class: 'span-track', role: 'img', 'data-more': more || null, 'aria-label': r.facts.map(f => `${f.name} ${f.text}`).join(', ') }, r.bars.map(bar));
    const li = h('li', { class: 'span-row', 'data-span': r.id }, h('div', { class: 'span-name' }, r.name), track, h('span', { class: `span-said small${r.bad ? ' bad' : ''}` }, r.said));
    lines.set(li, r);
    return li;
  }));
  const word = (n: number, text: string, cls = ''): HTMLElement => {
    const el = h('span', { class: cls || null, 'data-end': at(n) < .04 ? 'lo' : at(n) > .96 ? 'hi' : null }, text);
    el.style.setProperty('--at', String(at(n)));
    return el;
  };
  const card = h('div', { class: 'span-card', role: 'tooltip', hidden: true });
  const el = h('div', { class: 'spans' }, h('div', { class: 'span-lines' },
    (marks.length > 0 || now) && h('div', { class: 'span-axis', 'aria-hidden': 'true' }, h('div', { class: 'span-words' }, marks.filter(m => !near(m.at)).map(m => word(m.at, m.word)), now && word(now.at, now.word, 'now'))),
    list), card);
  el.style.setProperty('--marks', [now && `linear-gradient(var(--muted) 0 0) ${percent(now.at)} 0 / 2px 100% no-repeat`,
    ...marks.map(m => `linear-gradient(var(--line) 0 0) ${percent(m.at)} 0 / 1px 100% no-repeat`)].filter(Boolean).join(', '));

  // ── a row's particulars
  let over: HTMLElement | null = null, sent: HTMLElement | null = null, going: ReturnType<typeof setTimeout> | undefined;  // sent: the row whose particulars were sent away, until the pointer has left it
  function hide(): void {
    clearTimeout(going);
    over = shown = null; card.hidden = true;
    document.removeEventListener('keydown', key, true);
    document.removeEventListener('pointerdown', away, true);
    removeEventListener('scroll', hide, true);
  }
  /** `x`: where the pointer came in. `through`: it came with the focus, and a pointer elsewhere is not to run into it. */
  function show(li: HTMLElement, x?: number, through = false): void {
    clearTimeout(going);
    if (over === li) return;
    shown?.();
    const r = lines.get(li)!, edge = 8, by = li.getBoundingClientRect();
    replace(card, h('strong', null, r.title), h('dl', null, r.facts.map(f => [h('dt', null, f.name, swatch(f.as)), h('dd', null, f.text)])));
    over = li; shown = hide; card.hidden = false; card.classList.toggle('through', through);
    const w = card.offsetWidth, high = card.offsetHeight, wide = document.documentElement.clientWidth, from = x === undefined ? li.querySelector('.span-track')!.getBoundingClientRect().left : x + 2 * edge;
    // beside the pointer, so that going on down the rows does not run into it
    card.style.left = `${Math.max(edge, from + w + edge <= wide ? from : x === undefined ? wide - w - edge : Math.min(x - w - 2 * edge, wide - w - edge))}px`;
    card.style.top = `${by.bottom + high + edge <= innerHeight || by.top < high + edge ? by.bottom : by.top - high}px`;
    document.addEventListener('keydown', key, true);
    document.addEventListener('pointerdown', away, true);
    addEventListener('scroll', hide, true);
  }
  const key = (ev: KeyboardEvent): void => { if (!el.isConnected) hide(); else if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); sent = over; hide(); } };
  const away = (ev: Event): void => { if (!(ev.target instanceof Node && (card.contains(ev.target) || over?.contains(ev.target)))) hide(); };
  const soon = (): void => { clearTimeout(going); going = setTimeout(hide, 120); };  // time to go onto it
  card.addEventListener('pointerenter', () => clearTimeout(going));
  card.addEventListener('pointerleave', soon);
  for (const [li, r] of lines) {
    li.addEventListener('pointerenter', ev => { if (ev.pointerType !== 'touch') show(li, ev.clientX); });
    li.addEventListener('pointermove', ev => { if (ev.pointerType !== 'touch' && !over && sent !== li) show(li, ev.clientX); });  // the page was scrolled under it
    li.addEventListener('pointerleave', ev => { if (ev.pointerType !== 'touch') { sent = null; soon(); } });
    li.addEventListener('focusin', ev => { if ((ev.target as Element).matches(':focus-visible')) show(li, undefined, true); });
    li.addEventListener('focusout', soon);
    li.querySelector('.span-track')!.addEventListener('click', ev => {
      if ((ev as PointerEvent).pointerType !== 'touch') { r.open?.(); return; }
      if (over === li) hide(); else show(li);
    });
  }
  return el;
}
