// What an entry of a folder is, as the site's file views say it: its mark (a folder is a filled shape, a file a sheet
// with a sign of what is in it), its kind in words, its size and its time (lib/folder.ts, lib/explorer.ts). The kinds
// are the table below and nothing else: a new one is a row of it.

import { h, locale, svg } from '/auth/static/site.js';
import { n_, t } from './i18n';

export interface Named { name: string; kind: string; mode?: number }

interface Kind { id: string; label: string; glyph: string; ext: string }

/** The sign inside the sheet, on a 20×20 field; the kind's name; the endings it is known by. */
const KINDS: Kind[] = [
  { id: 'text', label: n_('글'), glyph: 'M7 9h6M7 11.5h6M7 14h4', ext: 'md markdown txt text rst tex log org rtf doc docx odt pages hwp hwpx' },
  { id: 'pdf', label: n_('문서'), glyph: 'M7 14.5V9.5h2a1.5 1.5 0 0 1 0 3H7M12 9.5v5', ext: 'pdf ps eps djvu epub mobi' },
  { id: 'image', label: n_('그림'), glyph: 'M6.5 14.5l2.5-3 1.8 2 1.2-1.3 1.5 2.3zM8.3 9.2h.01', ext: 'png jpg jpeg gif webp avif heic heif bmp tif tiff svg ico psd ai raw cr2 nef' },
  { id: 'video', label: n_('영상'), glyph: 'M8.5 9v5l4-2.5z', ext: 'mp4 m4v mov mkv webm avi mpg mpeg wmv' },
  { id: 'audio', label: n_('소리'), glyph: 'M8.5 14V9l4-.8v4.6M8.5 14a1 1 0 1 1-1.2-1M12.5 12.8a1 1 0 1 1-1.2-1', ext: 'mp3 wav flac m4a ogg opus aac aiff mid midi' },
  { id: 'code', label: n_('코드'), glyph: 'M8.5 9l-2 2.5 2 2.5M11.5 9l2 2.5-2 2.5', ext: 'py pyi ipynb js mjs cjs ts tsx jsx css scss html htm xml c h cc cpp cxx hpp cu cuh rs go java kt swift rb php lua r jl m sh bash zsh fish ps1 lean hs ml sql vim el asm s cmake' },
  { id: 'data', label: n_('데이터'), glyph: 'M7 10c0-1.4 6-1.4 6 0s-6 1.4-6 0M7 10v4c0 1.4 6 1.4 6 0v-4M7 12c0 1.4 6 1.4 6 0', ext: 'json jsonl yaml yml toml ini cfg conf env lock db sqlite sqlite3 parquet arrow npy npz pkl pt pth ckpt safetensors gguf onnx h5 hdf5 mat' },
  { id: 'table', label: n_('표'), glyph: 'M7 9h6v5.5H7zM7 11h6M7 12.8h6M9.5 9v5.5', ext: 'csv tsv xls xlsx ods numbers' },
  { id: 'slides', label: n_('발표'), glyph: 'M6.8 9h6.4v4H6.8zM10 13v1.8', ext: 'ppt pptx odp key' },
  { id: 'archive', label: n_('압축'), glyph: 'M10 7.5v1M10 9.5v1M10 11.5v1M9 13.5h2v1.5H9z', ext: 'zip tar gz tgz bz2 xz zst 7z rar jar whl deb rpm dmg iso img bundle' },
  { id: 'font', label: n_('글꼴'), glyph: 'M7.5 14.5l2.5-6 2.5 6M8.4 12.5h3.2', ext: 'ttf otf woff woff2 eot' },
];
const BY_EXT = new Map(KINDS.flatMap(k => k.ext.split(' ').map(x => [x, k] as [string, Kind])));
const PROGRAM: Kind = { id: 'program', label: n_('실행 파일'), glyph: 'M7 9.5l2 2-2 2M10.5 13.5H13', ext: '' };
const PLAIN: Kind = { id: 'plain', label: n_('파일'), glyph: '', ext: '' };

const FOLDER = 'M2.5 5.2c0-.7.5-1.2 1.2-1.2h4l1.6 1.8h7c.7 0 1.2.5 1.2 1.2v8.3c0 .7-.5 1.2-1.2 1.2H3.7c-.7 0-1.2-.5-1.2-1.2z';
const SHEET = 'M5 2.5h6.8L15.5 6.2V17c0 .3-.2.5-.5.5H5c-.3 0-.5-.2-.5-.5V3c0-.3.2-.5.5-.5zM11.8 2.5v3.7h3.7';
const LINK = 'M8.5 12.5l3-3M9.3 8.4l1.2-1.2a2.1 2.1 0 0 1 3 3l-1.2 1.2M10.7 11.6l-1.2 1.2a2.1 2.1 0 0 1-3-3l1.2-1.2';
const UP = 'M10 16V5M5.5 9.5L10 5l4.5 4.5';

export const extOf = (name: string): string => { const at = name.lastIndexOf('.'); return at > 0 ? name.slice(at + 1).toLowerCase() : ''; };

function kindOf(e: Named): Kind {
  return BY_EXT.get(extOf(e.name)) ?? ((e.mode ?? 0) & 0o111 ? PROGRAM : PLAIN);
}

/** What the entry is, in words: 폴더, PNG 그림, 링크. A file whose ending says nothing is what its mode says. */
export function kindWord(e: Named): string {
  if (e.kind === 'dir') return t('폴더');
  if (e.kind !== 'file') return e.kind === 'link' ? t('링크') : t('특수 파일');
  const k = kindOf(e), ext = extOf(e.name);
  return ext && ext.length <= 6 ? `${ext.toUpperCase()} ${t(k.label)}` : t(k.label);
}

/** Whether the browser can draw the file on a page as it is, and as what. */
export function drawnAs(name: string): 'img' | 'video' | 'audio' | null {
  const id = BY_EXT.get(extOf(name))?.id, ext = extOf(name);
  if (id === 'image') return ['png', 'jpg', 'jpeg', 'gif', 'webp', 'avif', 'bmp', 'ico'].includes(ext) ? 'img' : null;
  if (id === 'video') return ['mp4', 'm4v', 'webm', 'mov'].includes(ext) ? 'video' : null;
  return id === 'audio' ? 'audio' : null;
}

/** The entry's mark: a folder is a filled shape in the site's accent, a file a sheet in the muted ink with its sign. */
export function mark(e: Named | 'up'): SVGSVGElement {
  const what = e === 'up' ? 'up' : e.kind === 'dir' ? 'dir' : e.kind === 'file' ? kindOf(e).id : 'link';
  const paths = e === 'up' ? [UP] : e.kind === 'dir' ? [FOLDER] : e.kind === 'file' ? [SHEET, kindOf(e).glyph] : [SHEET, LINK];
  return svg('svg', { class: `file-mark is-${what}`, viewBox: '0 0 20 20', 'aria-hidden': 'true', focusable: 'false' },
    paths.filter(Boolean).map(d => svg('path', { d })));
}

const UNITS = ['B', 'KB', 'MB', 'GB', 'TB'];
/** A size as a person reads it (1.4 MB). */
export function size(n: number): string {
  let i = 0, v = n;
  while (v >= 1024 && i < UNITS.length - 1) { v /= 1024; i++; }
  return `${v.toLocaleString(locale(), { maximumFractionDigits: v < 10 && i > 0 ? 1 : 0 })} ${UNITS[i]}`;
}

/** When a thing changed: the day and the hour, the year in place of the hour when it is not this one. */
export function stamp(ts: number | undefined): HTMLElement | string {
  if (!ts) return '';
  const d = new Date(ts * 1000), now = new Date();
  const text = d.getFullYear() === now.getFullYear()
    ? d.toLocaleString(locale(), { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false })
    : d.toLocaleDateString(locale(), { year: 'numeric', month: 'numeric', day: 'numeric' });
  return h('time', { datetime: d.toISOString(), title: d.toLocaleString(locale()) }, text);
}

/** The rwx bits as ls writes them, and their number. */
export function modeWord(mode: number): string {
  const rwx = [6, 3, 0].map(s => ['r', 'w', 'x'].map((c, i) => ((mode >> s) & (4 >> i) ? c : '-')).join('')).join('');
  return `${rwx} (${(mode & 0o7777).toString(8).padStart(3, '0')})`;
}
