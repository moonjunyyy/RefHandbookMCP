// A workbook (.xlsx): each sheet's values in cells, as the workbook shows them — a date as a date, a share in percent. What
// was worked out last stands in the file beside each formula, so nothing is computed here; colours, charts and pictures
// are not drawn.

import { h, locale, replace } from '/auth/static/site.js';
import JSZip from 'jszip';
import { t } from '../i18n';
import { bytesOf } from '../viewer';
import type { Draw } from '../viewer';
import { COLUMNS, grid, ROWS } from './grid';
import type { Cell } from './grid';

const LARGEST = 200 << 20;  // of one part, unpacked
const all = (at: Document | Element, name: string): Element[] => [...at.getElementsByTagNameNS('*', name)];
/** What a string of the workbook reads: its runs one after another, without how it is said aloud (rPh). */
const said = (el: Element): string => all(el, 't').filter(x => x.parentElement?.localName !== 'rPh').map(x => x.textContent).join('');

/** A cell's place, 'BC12' → [11, 54]. */
function place(ref: string): [number, number] {
  const m = /^([A-Z]+)(\d+)$/.exec(ref);
  return m ? [Number(m[2]) - 1, [...m[1]].reduce((n, c) => n * 26 + c.charCodeAt(0) - 64, 0) - 1] : [-1, -1];
}

/** The formats a workbook names by number alone (ECMA-376 §18.8.30; 27–58 are the dates of East Asia). */
const BUILT_IN: Record<number, string> = { 1: '0', 2: '0.00', 3: '#,##0', 4: '#,##0.00', 9: '0%', 10: '0.00%', 11: '0.00E+00', 14: 'yyyy-mm-dd', 15: 'yyyy-mm-dd', 16: 'mm-dd', 17: 'yyyy-mm', 18: 'hh:mm', 19: 'hh:mm:ss',
  20: 'hh:mm', 21: 'hh:mm:ss', 22: 'yyyy-mm-dd hh:mm', 37: '#,##0', 38: '#,##0', 39: '#,##0.00', 40: '#,##0.00', 41: '#,##0', 42: '#,##0', 43: '#,##0.00', 44: '#,##0.00', 45: 'mm:ss', 46: 'hh:mm:ss', 47: 'mm:ss', 48: '0.00E+00', 49: '@' };
const formatOf = (id: number, own: Map<number, string>): string => own.get(id) ?? BUILT_IN[id] ?? (id >= 27 && id <= 58 ? 'yyyy-mm-dd' : '');

/** A number as its format has it: a date or an hour, a share, so many places, thousands parted, what is written around it. */
export function written(v: number, format: string, from1904 = false): string {
  const one = format.split(';')[v < 0 && format.includes(';') ? 1 : 0] || format;
  const bare = one.replace(/"[^"]*"|\\.|_.|\*./g, '').replace(/\[(?!h+\]|m+\]|s+\])[^\]]*\]/gi, '');
  if (!bare || /^general$/i.test(bare) || bare === '@') return Math.abs(v) >= 1e15 || (v && Math.abs(v) < 1e-9) ? String(v) : Number(v.toPrecision(12)).toString();
  if (/[ymdhs]/i.test(bare) && !/[0#]/.test(bare.replace(/[.,]0+/g, ''))) {
    const ms = Math.round((v + (from1904 ? 1462 : v < 60 ? 1 : 0) - 25569) * 86400) * 1000, d = new Date(ms).toISOString();  // the calendar counts 1900 a leap year
    const day = /y|d/i.test(bare) || (/m/i.test(bare) && !/[hs]/i.test(bare)), hour = /h|s/i.test(bare);
    return [day && (!/d/i.test(bare) ? d.slice(0, 7) : !/y/i.test(bare) ? d.slice(5, 10) : d.slice(0, 10)), hour && (/s/i.test(bare) ? d.slice(11, 19) : d.slice(11, 16))].filter(Boolean).join(' ');
  }
  if (!/[0#?]/.test(bare)) return Number(v.toPrecision(12)).toString();
  const places = /\.([0#?]+)/.exec(bare)?.[1] ?? '', share = bare.includes('%'), own = one !== format && v < 0;
  if (/e[+-]/i.test(bare)) return v.toExponential(places.length).toUpperCase();
  const n = (own ? Math.abs(v) : v) * (share ? 100 : 1);
  const body = n.toLocaleString(locale(), { minimumFractionDigits: (places.match(/0/g) ?? []).length, maximumFractionDigits: places.length, useGrouping: /[0#],[0#]/.test(bare) });
  const around = one.replace(/\[\$([^\]-]*)[^\]]*\]/g, '"$1"').replace(/\[[^\]]*\]/g, '').replace(/_.|\*./g, '');
  const quoted: string[] = [];  // what is quoted is no sign of the format: each stands aside until the number is put in
  return around.replace(/"([^"]*)"|\\(.)/g, (_, a, b) => { quoted.push(a ?? b); return '\ue000'; })
    .replace(/[0#?][0#?,.]*/, '\ue001').replace(/[0#?,.]/g, '').replace(/\ue001/, () => body).replace(/\ue000/g, () => quoted.shift()!).trim();
}

export const draw: Draw = async (host, file) => {
  const zip = await JSZip.loadAsync(await bytesOf(file));
  const xml = async (path: string): Promise<Document | null> => {
    const part = zip.file(path);
    if (!part) return null;
    if (((part as unknown as { _data?: { uncompressedSize?: number } })._data?.uncompressedSize ?? 0) > LARGEST) throw new Error(path);
    return new DOMParser().parseFromString(await part.async('text'), 'application/xml');
  };
  const [book, rels, strings, styles] = await Promise.all(['xl/workbook.xml', 'xl/_rels/workbook.xml.rels', 'xl/sharedStrings.xml', 'xl/styles.xml'].map(xml));
  if (!book || !rels) throw new Error(file.name);
  const target = new Map(all(rels, 'Relationship').map(x => [x.getAttribute('Id'), x.getAttribute('Target') ?? '']));
  const words = strings ? all(strings, 'si') : [];
  const own = new Map(styles ? all(styles, 'numFmt').map(x => [Number(x.getAttribute('numFmtId')), x.getAttribute('formatCode') ?? ''] as const) : []);
  const bold = styles ? all(all(styles, 'fonts')[0] ?? styles, 'font').map(x => all(x, 'b').some(b => b.getAttribute('val') !== '0')) : [];
  const looks = styles ? all(all(styles, 'cellXfs')[0] ?? styles, 'xf').map(x => ({ format: formatOf(Number(x.getAttribute('numFmtId')), own), bold: !!bold[Number(x.getAttribute('fontId'))] })) : [];
  const from1904 = all(book, 'workbookPr').some(x => /^(1|true)$/.test(x.getAttribute('date1904') ?? ''));
  const sheets = all(book, 'sheet').filter(x => (x.getAttribute('state') ?? 'visible') === 'visible').map(x => {
    const to = target.get(x.getAttributeNS('http://schemas.openxmlformats.org/officeDocument/2006/relationships', 'id') ?? x.getAttribute('r:id')) ?? '';
    return { name: x.getAttribute('name') ?? '', path: to.startsWith('/') ? to.slice(1) : `xl/${to}` };
  });

  /** A sheet's cells as far as they are drawn, and how far it goes. */
  async function read(path: string): Promise<{ rows: (Cell | undefined)[][]; high: number; wide: number }> {
    const sheet = await xml(path), rows: (Cell | undefined)[][] = [];
    let y = -1, high = 0, wide = 0;
    if (!sheet) return { rows, high, wide };
    for (const r of all(sheet, 'row')) {
      y = Number(r.getAttribute('r') ?? y + 2) - 1;
      if (!r.lastElementChild) continue;
      const row: (Cell | undefined)[] = [];
      if (y < ROWS) rows[y] = row;
      let x = -1;
      for (const c of r.children) {
        x = c.hasAttribute('r') ? place(c.getAttribute('r')!)[1] : x + 1;
        if (!c.firstElementChild) continue;
        wide = Math.max(wide, x + 1);
        high = y + 1;
        if (y >= ROWS || x >= COLUMNS) continue;
        const kind = c.getAttribute('t') ?? 'n', v = all(c, 'v')[0]?.textContent ?? '', look = looks[Number(c.getAttribute('s') ?? 0)];
        const number = kind === 'n' && v !== '';
        const text = kind === 's' ? (words[Number(v)] ? said(words[Number(v)]) : '') : kind === 'inlineStr' ? said(c) : kind === 'b' ? (v === '1' ? 'TRUE' : 'FALSE') : number ? written(Number(v), look?.format ?? '', from1904) : v;
        if (text !== '') row[x] = { text, number, bold: look?.bold };
      }
    }
    for (let i = 0; i < rows.length; i++) rows[i] ??= [];
    for (const m of all(sheet, 'mergeCell')) {
      const [a, b] = (m.getAttribute('ref') ?? '').split(':').map(place);
      if (!a || !b || a[0] < 0 || b[0] < 0 || a[0] >= rows.length) continue;
      if (a[1] >= COLUMNS) continue;
      const down = Math.min(b[0], rows.length - 1) - a[0] + 1, across = Math.min(b[1], COLUMNS - 1) - a[1] + 1;
      for (let i = 0; i < down; i++) for (let j = 0; j < across; j++) if (i || j) rows[a[0] + i][a[1] + j] = { text: '', under: true };
      rows[a[0]][a[1]] = { ...(rows[a[0]][a[1]] ?? { text: '' }), down, across };
      wide = Math.max(wide, a[1] + across);
    }
    return { rows, high, wide };
  }

  const at = h('div'), nav = h('nav', { class: 'segs', 'aria-label': t('시트') });
  const buttons = sheets.map((s, i) => h('button', { type: 'button', onclick: () => void turn(i) }, s.name));
  nav.append(...buttons);
  let asked = -1;
  async function turn(i: number): Promise<void> {
    asked = i;
    buttons.forEach((b, j) => b.setAttribute('aria-pressed', String(j === i)));
    const { rows, high, wide } = await read(sheets[i].path);
    if (asked === i) replace(at, grid(rows, high, wide));
  }
  if (!sheets.length) throw new Error(file.name);
  await turn(0);
  replace(host, sheets.length > 1 && nav, at);
};
