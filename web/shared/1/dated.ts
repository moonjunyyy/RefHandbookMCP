// A list ordered by date, read and reached by its dates (site-frame U121, docs/frame.md R38). Before each day's rows a head
// that stays under what sticks above it while those rows are read — each month's, where days would hold fewer than three rows
// on the average —, and, where the list is longer than three screens, a rail at the window's edge that shows where one is in
// it and goes to a date by a press or a drag. A list fetched by pieces says the dates of all of it (`spans`) and brings a row
// in (`reach`), so that the rail is the whole list's. The heads have the look of a list's group names (.menu-title).

import { dayWord, groupHead, h, locale } from '/auth/static/site.js';
import { t } from './i18n';

/** A row of the list and when it is of (seconds; null: of no known time); `label`: a group of its own it stands in, not by
 * its day (a pinned one). */
export interface Row { el: HTMLElement; at: number | null; label?: string }
/** Where a day begins among all of a list fetched by pieces: the time of its first row and that row's place. */
export interface Span { at: number | null; first: number }
export interface Dated {
  /** The days of all of it (a list fetched by pieces) and how many rows it has. */
  spans?: Span[];
  total?: number;
  /** Bring the rows up to `index` in (a list fetched by pieces), the rail having gone there; the list then calls dated()
   * again and the row is shown. */
  reach?: (index: number) => void;
  /** The clock its times are on (a photo's camera: 'UTC'); the person's own by default. */
  zone?: string;
}

type Unit = 'day' | 'month';
const MIN = 3;  // rows a head holds on the average, at the least
const keyers = new Map<string, Intl.DateTimeFormat>();
/** 'YYYY-MM-DD' of a time on the given clock; '' for none. */
const keyOf = (at: number | null, zone?: string): string => {
  if (at === null || !Number.isFinite(at)) return '';
  const k = zone ?? '';
  let f = keyers.get(k);
  if (!f) keyers.set(k, f = new Intl.DateTimeFormat('en-CA', { timeZone: zone, year: 'numeric', month: '2-digit', day: '2-digit' }));
  return f.format(new Date(at * 1000));
};
const cut = (key: string, unit: Unit): string => (unit === 'month' ? key.slice(0, 7) : key);

/** A head's words: a day as the frame says one from today (dayWord: 오늘, 어제, 12월 30일), on the list's clock; a month: its
 * name, with its year only when it is not this one. */
function named(key: string, unit: Unit, zone?: string): string {
  if (!key) return t('날짜 없음');
  const today = keyOf(Date.now() / 1000, zone);
  if (unit === 'day') return dayWord(key, today);
  const [y, m] = key.split('-').map(Number);
  return new Date(Date.UTC(y, m - 1, 1, 12)).toLocaleDateString(locale(), { timeZone: 'UTC', ...(y === Number(today.slice(0, 4)) ? {} : { year: 'numeric' }), month: 'long' });
}
/** A mark of the rail: the month, short; the year where it begins one. */
function marked(key: string, year: boolean): string {
  if (!key) return '–';
  const [y, m] = key.split('-').map(Number);
  return year ? String(y) : new Date(Date.UTC(y, m - 1, 1, 12)).toLocaleDateString(locale(), { timeZone: 'UTC', month: 'short' });
}

interface Rail { el: HTMLElement; marks: HTMLElement; thumb: HTMLElement; bubble: HTMLElement; rows: Row[]; o: Dated; unit: Unit;
                 heads: { el: HTMLElement; key: string; first: number }[]; left: AbortController }
const rails = new WeakMap<HTMLElement, Rail>();

/** Put `list`'s heads and rail for its rows, in their order (newest first or oldest first: as drawn). Call it again
 * whenever the rows are drawn again or more come. */
export function dated(list: HTMLElement, rows: Row[], o: Dated = {}): void {
  for (const x of [...list.querySelectorAll(':scope > .dated-head')]) x.remove();
  const unit = unitOf(rows, o);
  const heads: Rail['heads'] = [];
  let was: string | null = null;
  const columns = list.closest('table')?.querySelector('thead tr')?.children.length ?? 1;
  rows.forEach((r, i) => {
    const key = r.label !== undefined ? `=${r.label}` : cut(keyOf(r.at, o.zone), unit);
    if (key === was) return;
    was = key;
    const name = groupHead(r.label ?? named(key, unit, o.zone));  // the look of every group's title (a to-do's day, a widget's group)
    const head = list.tagName === 'UL' || list.tagName === 'OL' ? h('li', { class: 'dated-head' }, name)
      : list.tagName === 'TBODY' ? h('tr', { class: 'dated-head' }, h('td', { colSpan: columns }, name)) : name;
    head.classList.add('dated-head');
    head.setAttribute('role', 'heading');
    head.setAttribute('aria-level', '3');
    r.el.before(head);
    if (r.label === undefined) heads.push({ el: head, key, first: i });
  });
  list.classList.add('dated');
  rail(list, rows, o, unit, heads);
}

/** Days, unless they would hold fewer than MIN rows on the average: then months. */
function unitOf(rows: Row[], o: Dated): Unit {
  const days = o.spans ? o.spans.length : new Set(rows.map(r => keyOf(r.at, o.zone))).size;
  const n = o.total ?? rows.length;
  return !days || n / days >= MIN ? 'day' : 'month';
}

/** Whether a box holds the list that is a scroll container — one that scrolls, or only sideways (a table's .table-wrap): a
 * head sticks to that box's top, not under the window's header, so it is given --stuck 0 (else it is pushed down by the
 * header's height inside the box, over the row under it: the runs' table, 2027-01-02). */
function boxed(list: HTMLElement): boolean {
  for (let e: HTMLElement | null = list; e && e !== document.body; e = e.parentElement) {
    const s = getComputedStyle(e);
    if (![s.overflowX, s.overflowY].every(v => v === 'visible' || v === 'clip')) return true;
  }
  return false;
}

/** The ground the list is drawn on: the first background that is not see-through, from the list up. A head is on it. */
function groundOf(list: HTMLElement): string {
  for (let e: HTMLElement | null = list; e; e = e.parentElement) {
    const c = getComputedStyle(e).backgroundColor;
    if (c && c !== 'transparent' && !/^rgba\(.*,\s*0\)$/.test(c)) return c;
  }
  return '';
}

/** Whether the window scrolls the list (and not a box of its own, as the list beside a text). */
function byWindow(list: HTMLElement): boolean {
  for (let e: HTMLElement | null = list; e && e !== document.body; e = e.parentElement) {
    const y = getComputedStyle(e).overflowY;
    if ((y === 'auto' || y === 'scroll') && e.scrollHeight > e.clientHeight) return false;
  }
  return true;
}

function rail(list: HTMLElement, rows: Row[], o: Dated, unit: Unit, heads: Rail['heads']): void {
  let r = rails.get(list);
  if (!r) {
    const marks = h('div', { class: 'dated-marks' }), thumb = h('div', { class: 'dated-thumb' }), bubble = h('div', { class: 'dated-bubble', hidden: true });
    const el = h('div', { class: 'dated-rail', 'aria-hidden': 'true', hidden: true }, marks, thumb, bubble);
    r = { el, marks, thumb, bubble, rows, o, unit, heads, left: new AbortController() };
    rails.set(list, r);
    hold(list, r);
  }
  Object.assign(r, { rows, o, unit, heads });
  drawMarks(r);
  const rl = r;
  let frames = 0;
  const stand = (): void => {  // a list drawn before its page is put up: the rail goes beside it once it is there
    if (!list.isConnected) { if (frames++ < 120) requestAnimationFrame(stand); return; }
    if (!rl.el.isConnected) (list.closest('table') ?? list).after(rl.el);
    if (boxed(list)) list.style.setProperty('--stuck', '0px'); else list.style.removeProperty('--stuck');  // its box's top, or under the window's header
    const ground = groundOf(list);
    if (ground) list.style.setProperty('--dated-ground', ground); else list.style.removeProperty('--dated-ground');
    place(list, rl);
  };
  stand();
}

/** The list's extent the rail stands for: by rows where all of it is known by spans, else by what is drawn. */
const whole = (r: Rail): number => r.o.total ?? r.rows.length;
const spansOf = (r: Rail): { key: string; first: number }[] => (r.o.spans
  ? r.o.spans.map(s => ({ key: keyOf(s.at, r.o.zone), first: s.first }))
  : r.heads.map(x => ({ key: x.key, first: x.first })));

function drawMarks(r: Rail): void {
  const all = spansOf(r), n = Math.max(1, whole(r));
  const months = new Set(all.map(s => s.key.slice(0, 7))).size;
  const by: 'year' | 'month' | 'day' = months > 24 ? 'year' : months > 1 ? 'month' : 'day';
  const seen = new Set<string>();
  const marks: HTMLElement[] = [];
  let last = -1;
  for (const s of all) {
    const k = by === 'year' ? s.key.slice(0, 4) : by === 'month' ? s.key.slice(0, 7) : s.key;
    if (seen.has(k)) continue;
    seen.add(k);
    const at = s.first / n;
    if (last >= 0 && at - last < 0.04) continue;  // marks a finger apart at the least, on a rail of a window's height
    last = at;
    const text = by === 'day' ? named(s.key, s.key.length > 7 ? 'day' : 'month', r.o.zone) : marked(s.key, by === 'year' || s.key.slice(5, 7) === '01' || !marks.length);
    marks.push(h('span', { class: 'dated-mark', style: `top: ${(at * 100).toFixed(2)}%` }, text));
  }
  r.marks.replaceChildren(...marks);
}

/** Where in the list the window stands, as a part of its whole (by rows), and the row there. */
function standing(list: HTMLElement, r: Rail): { part: number; row: number } {
  const top = list.getBoundingClientRect().top, y = stuck(list);
  let lo = 0, hi = r.rows.length - 1, row = Math.max(0, hi);
  while (lo <= hi) {  // the first row whose bottom is below what sticks: the rows go down the page in their order
    const mid = (lo + hi) >> 1;
    if (r.rows[mid].el.getBoundingClientRect().bottom > y) { row = mid; hi = mid - 1; } else lo = mid + 1;
  }
  if (r.o.total !== undefined) return { part: row / Math.max(1, whole(r)), row };
  const height = list.getBoundingClientRect().height - (window.innerHeight - y);
  return { part: height > 0 ? Math.min(1, Math.max(0, (y - top) / height)) : 0, row };
}
const stuck = (list: HTMLElement): number => parseFloat(getComputedStyle(list).getPropertyValue('--stuck')) || parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--head-h')) || 0;

function place(list: HTMLElement, r: Rail): void {
  const long = list.isConnected && byWindow(list) && ((r.o.total ?? 0) > r.rows.length || list.getBoundingClientRect().height > 3 * window.innerHeight);
  r.el.hidden = !long || !r.heads.length;
  if (r.el.hidden) return;
  const { part, row } = standing(list, r);
  r.thumb.style.top = `${(part * 100).toFixed(2)}%`;
  const head = [...r.heads].reverse().find(x => x.first <= row);
  if (head) r.bubble.textContent = named(head.key, r.unit, r.o.zone);
  r.bubble.style.top = r.thumb.style.top;
}

/** Go to a part of the list: the row there, brought in first if it is not yet. */
function go(list: HTMLElement, r: Rail, part: number): void {
  part = Math.min(1, Math.max(0, part));
  if (r.o.total !== undefined) {
    const i = Math.min(whole(r) - 1, Math.floor(part * whole(r)));
    if (i >= r.rows.length) { r.o.reach?.(i); return; }
    const el = r.rows[i].el;
    window.scrollTo(0, window.scrollY + el.getBoundingClientRect().top - stuck(list));
    return;
  }
  const top = list.getBoundingClientRect().top + window.scrollY, y = stuck(list);
  const height = list.getBoundingClientRect().height - (window.innerHeight - y);
  window.scrollTo(0, top - y + part * Math.max(0, height));
}

/** The rail follows the window, and a press or a drag on it goes where it is pressed; while so, the day or month there
 * shows beside the thumb. */
function hold(list: HTMLElement, r: Rail): void {
  const { signal } = r.left;
  let asked = 0, shownTill = 0;
  const later = (): void => {
    if (asked) return;
    asked = requestAnimationFrame(() => {
      asked = 0;
      if (!list.isConnected) { r.left.abort(); r.el.remove(); return; }  // the page was left
      place(list, r);
    });
  };
  const show = (): void => {
    r.el.classList.add('moving');
    r.bubble.hidden = false;
    window.clearTimeout(shownTill);
    shownTill = window.setTimeout(() => { if (!r.el.classList.contains('held')) { r.el.classList.remove('moving'); r.bubble.hidden = true; } }, 1200);
  };
  window.addEventListener('scroll', () => { later(); if (!r.el.hidden) show(); }, { passive: true, signal });
  window.addEventListener('resize', later, { passive: true, signal });
  const partAt = (ev: PointerEvent): number => { const b = r.el.getBoundingClientRect(); return (ev.clientY - b.top) / Math.max(1, b.height); };
  r.el.addEventListener('pointerdown', ev => {
    if (ev.button !== 0) return;
    ev.preventDefault();
    r.el.setPointerCapture(ev.pointerId);
    r.el.classList.add('held');
    go(list, r, partAt(ev));
    show();
  }, { signal });
  r.el.addEventListener('pointermove', ev => { if (r.el.classList.contains('held')) { go(list, r, partAt(ev)); show(); } }, { signal });
  const up = (ev: PointerEvent): void => { if (r.el.hasPointerCapture(ev.pointerId)) r.el.releasePointerCapture(ev.pointerId); r.el.classList.remove('held'); show(); };
  r.el.addEventListener('pointerup', up, { signal });
  r.el.addEventListener('pointercancel', up, { signal });
}
