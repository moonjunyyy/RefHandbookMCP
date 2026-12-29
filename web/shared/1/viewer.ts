// What a file's page shows of the file (folder.ts; docs/files.md §1): a picture with those beside it, a document page by
// page, a table, a note as it reads — or its words, or that it is not shown here. What is shown how is the table below and
// nothing else: a new kind is a row of it and a module under show/, which is fetched by whoever opens such a file and by
// nobody else (the readers of documents are large).
//
// A file is somebody's, and in a project's storage somebody else's. What it holds is never run: the readers build the page
// from text, or draw into a frame that no script runs in (show/paper.ts).

import { button, empty, h, replace } from '/auth/static/site.js';
import type { Child, Json } from '/auth/static/site.js';
import { extOf, size as sizeWord } from './filekind';
import { t } from './i18n';

/** The file, and how its page reaches what it needs of the place. */
export interface Shown {
  name: string;
  path: string;
  size: number;
  text: string | null;                  // its words as the place's API gives them; null: not text
  raw(path?: string): string;           // the address of its bytes, or of another file's of the place
  href(path: string): string;           // the page of a path of the place
  open(path: string): void;             // that page, instead of this one
  beside(): Promise<Json[]>;            // the entries of its folder, in the person's order
}

/** Draws the file into `host`, which stands in the page and has its width. */
export type Draw = (host: HTMLElement, file: Shown) => Promise<void> | void;

interface View { id: string; ext: string; load(): Promise<{ draw: Draw }>; words?: boolean; most?: number }

const MB = 1 << 20;
/** `words`: a file that also reads as text; `most`: the largest it is drawn from (it is read whole). */
const VIEWS: View[] = [
  { id: 'picture', ext: 'png jpg jpeg jfif gif webp avif bmp ico svg heic heif', load: () => import('./show/pictures') },
  { id: 'film', ext: 'mp4 m4v webm mov', load: () => import('./show/media') },
  { id: 'sound', ext: 'mp3 wav flac m4a ogg opus aac', load: () => import('./show/media') },
  { id: 'pdf', ext: 'pdf', load: () => import('./show/pdf') },
  { id: 'hwp', ext: 'hwp hwpx', load: () => import('./show/hwp'), most: 60 * MB },
  { id: 'word', ext: 'docx', load: () => import('./show/word'), most: 60 * MB },
  { id: 'slides', ext: 'pptx', load: () => import('./show/slides'), most: 120 * MB },
  { id: 'sheet', ext: 'xlsx xlsm', load: () => import('./show/sheet'), most: 30 * MB },
  { id: 'table', ext: 'csv tsv', load: () => import('./show/table'), words: true, most: 5 * MB },
  { id: 'note', ext: 'md markdown', load: () => import('./show/note'), words: true, most: 5 * MB },
];
const BY_EXT = new Map(VIEWS.flatMap(v => v.ext.split(' ').map(x => [x, v] as [string, View])));

export const viewOf = (name: string): string | null => BY_EXT.get(extOf(name))?.id ?? null;

/** Why a file is not shown, in words for whoever reads the page; any other error is the reader's own and goes to the console. */
export class Said extends Error {}

const LOCKED = 0xe011cfd0;  // how a Word, Excel or PowerPoint file that has a password begins: no zip, a box of the old kind

/** The bytes of a file, whole. */
export async function bytesOf(file: Shown): Promise<ArrayBuffer> {
  const r = await fetch(file.raw());
  if (!r.ok) throw new Said(t('파일을 읽지 못했습니다 ({status}).', { status: r.status }));
  const bytes = await r.arrayBuffer();
  if (['word', 'slides', 'sheet'].includes(viewOf(file.name)!) && bytes.byteLength > 4 && new DataView(bytes).getUint32(0, true) === LOCKED) throw new Said(t('암호가 걸린 문서입니다. 내려받아 여세요.'));
  return bytes;
}

/** The words of a file, read by the encoding it is in. The place says them as UTF-8; what a spreadsheet or an old editor saves
 * here is often in the Korean one of before (CP949), and shows as broken letters then. */
export async function wordsOf(file: Shown): Promise<string | null> {
  if ((file.text !== null && !file.text.includes('\ufffd')) || file.size > 5 * MB) return file.text;
  const bytes = new Uint8Array(await bytesOf(file));
  const marked = bytes[0] === 0xff && bytes[1] === 0xfe ? 'utf-16le' : bytes[0] === 0xfe && bytes[1] === 0xff ? 'utf-16be' : '';
  if (!marked && file.text === null) return null;
  for (const kind of marked ? [marked] : ['utf-8', 'euc-kr']) {
    try { return new TextDecoder(kind, { fatal: true }).decode(bytes); } catch { /* the next */ }
  }
  return file.text;
}

/** Runs `then` once the element is of the page no more: what it holds (a document, a worker) is let go. */
export function whenGone(el: HTMLElement, then: () => void): void {
  const seen = new MutationObserver(() => { if (!el.isConnected) { seen.disconnect(); then(); } });
  seen.observe(document.body, { childList: true, subtree: true });
}

/** What the page shows of the file, and the buttons that belong with it. */
export function shown(file: Shown): { el: HTMLElement; tools: Child } {
  const view = BY_EXT.get(extOf(file.name)), host = h('div', { class: 'file-view' });
  const unseen = () => empty(t('여기서 보여 줄 수 없는 파일입니다. 내려받거나 브라우저에서 엽니다.'));
  let turn = 0;  // what was asked for last is what stands: a slower one from before does not come over it
  const put = (mine: number, ...what: Child[]): void => { if (mine === turn) replace(host, ...what); };
  const words = async (): Promise<void> => {
    const mine = ++turn;
    if (file.text !== null && !file.text.includes('\ufffd')) { put(mine, h('pre', { class: 'wrap' }, file.text)); return; }
    const said = await wordsOf(file).catch(() => file.text);
    put(mine, said === null ? unseen() : h('pre', { class: 'wrap' }, said));
  };
  const drawn = async (): Promise<void> => {
    const mine = ++turn;
    if (view!.most && file.size > view!.most) { put(mine, empty(t('{size} 를 넘는 파일은 여기서 열지 않습니다. 내려받아 여세요.', { size: sizeWord(view!.most) }))); return; }
    const at = h('div');  // each drawing has a place of its own, in the page from the start: what is drawn is drawn to its width
    put(mine, at);
    replace(at, h('p', { class: 'muted' }, t('여는 중…')));
    try { await (await view!.load()).draw(at, file); } catch (e) {
      console.warn(file.path, e);
      put(mine, empty(e instanceof Said ? e.message : t('이 파일을 열지 못했습니다. 내려받아 여세요.')));
    }
  };
  /** Once the page has it in place: what is drawn is drawn to its width. */
  const first = new ResizeObserver(() => { if (host.clientWidth) { first.disconnect(); void (view ? drawn() : words()); } });
  first.observe(host);
  host.style.minHeight = '1px';
  if (!view?.words) return { el: host, tools: null };
  let plain = false;
  const swap = button(t('원문'), () => { plain = !plain; swap.setAttribute('aria-pressed', String(plain)); void (plain ? words() : drawn()); }, 'secondary');
  swap.setAttribute('aria-pressed', 'false');
  return { el: host, tools: swap };
}
