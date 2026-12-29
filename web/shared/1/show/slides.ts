// A presentation (.pptx), a slide under a slide: words, pictures, tables and shapes where they stand (pptx-to-html).

import JSZip from 'jszip';
import { pptxToHtml } from '@jvmr/pptx-to-html';
import { bytesOf } from '../viewer';
import type { Draw } from '../viewer';
import { paper, tame } from './paper';
import { reel } from './reel';

const WIDE = 960;

/** How high a slide is for its width, as the presentation says. */
async function shape(bytes: ArrayBuffer): Promise<number> {
  const said = await (await JSZip.loadAsync(bytes)).file('ppt/presentation.xml')?.async('text');
  const size = said && new DOMParser().parseFromString(said, 'application/xml').getElementsByTagNameNS('*', 'sldSz')[0];
  const cx = Number(size && size.getAttribute('cx')), cy = Number(size && size.getAttribute('cy'));
  return cx > 0 && cy > 0 ? cy / cx : 9 / 16;
}

export const draw: Draw = async (host, file) => {
  const bytes = await bytesOf(file), high = Math.round(WIDE * await shape(bytes));
  const slides = await pptxToHtml(bytes, { width: WIDE, height: high, scaleToFit: true, letterbox: false });
  const at = reel(host), p = await paper(at.ground, file.name, `.deck-slide { position: relative; overflow: hidden; width: ${WIDE}px; height: ${high}px; margin: 0 0 12px; background: var(--paper); box-shadow: 0 0 0 1px var(--paper-edge); } .deck-slide:last-child { margin: 0; }`);
  const pages = slides.map(html => {
    const el = p.doc.createElement('div');
    el.className = 'deck-slide';
    p.pages.append(el);
    el.innerHTML = html;  // in a document that runs no script
    return el;
  });
  tame(p.pages);
  at.run({ pages, frame: p.frame, wide: WIDE, most: 1200, apply: p.apply });
};
