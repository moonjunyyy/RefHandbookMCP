// A Word document (.docx), page by page, as docx-preview lays it out.

import { renderAsync } from 'docx-preview';
import { bytesOf } from '../viewer';
import type { Draw } from '../viewer';
import { paper, tame } from './paper';
import { reel } from './reel';

export const draw: Draw = async (host, file) => {
  const bytes = await bytesOf(file);
  const at = reel(host), p = await paper(at.ground, file.name, 'section.docx { background: var(--paper); margin: 0 auto 12px !important; box-shadow: 0 0 0 1px var(--paper-edge); box-sizing: border-box; } section.docx:last-child { margin-bottom: 0 !important; }');
  const looks = p.doc.head.appendChild(p.doc.createElement('div'));  // the document's own styles
  await renderAsync(new Blob([bytes]), p.pages, looks, { inWrapper: false, renderAltChunks: false, renderComments: false, className: 'docx' });
  tame(p.pages);
  const pages = [...p.pages.querySelectorAll<HTMLElement>(':scope > section')];
  if (!pages.length) throw new Error(file.name);
  const wide = Math.max(...pages.map(x => x.offsetWidth));
  at.run({ pages, frame: p.frame, wide, apply: p.apply });
};
