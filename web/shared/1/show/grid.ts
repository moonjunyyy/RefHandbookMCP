// Rows and columns as a spreadsheet has them: the letters above, the numbers at the left, a number to the right of its cell.

import { h } from '/auth/static/site.js';
import { t } from '../i18n';

export interface Cell { text: string; number?: boolean; bold?: boolean; across?: number; down?: number; under?: boolean }  // under: a cell that another covers

export const ROWS = 5000, COLUMNS = 100;  // what is drawn at most: past it the file is for a program of its own
const AT_ONCE = 200;    // rows drawn at a time, more as they are scrolled to
const LONGEST = 2000;   // letters of one cell

/** 0 → A, 25 → Z, 26 → AA. */
export function letters(n: number): string {
  let s = '';
  for (let i = n + 1; i > 0; i = Math.floor((i - 1) / 26)) s = String.fromCharCode(65 + (i - 1) % 26) + s;
  return s;
}

/** The cells. `high`: how many rows there are in all, when not all are given; `wide`: how many columns. */
export function grid(rows: (Cell | undefined)[][], high = rows.length, wide = rows.reduce((n, r) => Math.max(n, r.length), 0)): HTMLElement {
  const cols = Math.min(wide, COLUMNS), last = Math.min(rows.length, ROWS), body = h('tbody');
  const line = (y: number): HTMLElement => h('tr', null, h('th', { scope: 'row' }, y + 1), Array.from({ length: cols }, (_, x) => {
    const c = rows[y][x], text = c?.text ?? '';
    return c?.under ? null : h('td', { class: [c?.number && 'num', c?.bold && 'bold'].filter(Boolean).join(' ') || null, colspan: c?.across, rowspan: c?.down }, text.length > LONGEST ? `${text.slice(0, LONGEST)}…` : text);
  }));
  const more = (): void => { const from = body.children.length; for (let y = from; y < Math.min(last, from + AT_ONCE); y++) body.append(line(y)); };
  more();
  const wrap = h('div', { class: 'cells-wrap', tabindex: '0', role: 'region', 'aria-label': t('표'),
    onscroll: () => { if (body.children.length < last && wrap.scrollTop + 2 * wrap.clientHeight > wrap.scrollHeight) more(); } },
    h('table', { class: 'cells' }, h('thead', null, h('tr', null, h('td'), Array.from({ length: cols }, (_, i) => h('th', { scope: 'col' }, letters(i))))), body));
  return h('div', null, wrap, h('p', { class: 'folder-foot small muted' }, t('{rows}행 {columns}열', { rows: high.toLocaleString(), columns: wide.toLocaleString() }),
    (high > last || wide > cols) && ` · ${t('앞의 {rows}행 {columns}열까지 보입니다', { rows: last.toLocaleString(), columns: cols })}`));
}
