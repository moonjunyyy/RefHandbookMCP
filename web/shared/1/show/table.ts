// A table written as text (.csv, .tsv), in cells.

import { replace } from '/auth/static/site.js';
import { extOf } from '../filekind';
import { wordsOf } from '../viewer';
import type { Draw } from '../viewer';
import { grid } from './grid';

/** What parts the cells: a tab in a .tsv; else the sign the first lines have most of, outside quotes. */
function parting(words: string, ext: string): string {
  if (ext === 'tsv') return '\t';
  const head = words.split('\n', 20).join('\n').replace(/"[^"]*"/g, '');
  return [',', ';', '\t', '|'].map(x => [x, head.split(x).length] as const).sort((a, b) => b[1] - a[1])[0][0];
}

/** The rows of the text (RFC 4180: a cell in quotes may hold the sign, a line's end and a doubled quote). */
export function rowsOf(words: string, sep: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [], cell = '', quoted = false;
  for (let i = 0; i < words.length; i++) {
    const c = words[i];
    if (quoted) { if (c !== '"') cell += c; else if (words[i + 1] === '"') { cell += '"'; i++; } else quoted = false; }
    else if (c === '"' && !cell) quoted = true;
    else if (c === sep) { row.push(cell); cell = ''; }
    else if (c === '\n' || c === '\r') { if (c === '\r' && words[i + 1] === '\n') i++; row.push(cell); rows.push(row); row = []; cell = ''; }
    else cell += c;
  }
  if (cell || row.length) { row.push(cell); rows.push(row); }
  return rows;
}

const NUMBER = /^\s*[-+(]?[₩$€£¥]?\s*\d[\d,]*(?:\.\d+)?(?:e[-+]?\d+)?\s*[%)]?\s*$/i;

export const draw: Draw = async (host, file) => {
  const words = (await wordsOf(file) ?? '').replace(/^\ufeff/, '');
  const rows = rowsOf(words, parting(words, extOf(file.name)));
  replace(host, grid(rows.map(r => r.map(text => ({ text, number: NUMBER.test(text) })))));
};
