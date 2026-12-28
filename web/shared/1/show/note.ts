// A note as it reads: the site's Markdown (markdown.ts), with the pictures and the files beside it.

import { h, replace } from '/auth/static/site.js';
import { parentOf } from '../explorer';
import { hasMath, loadMath, renderer } from '../markdown';
import { wordsOf } from '../viewer';
import type { Draw } from '../viewer';

/** A path as a note writes it, from the folder the note is in. */
function from(dir: string, to: string): string {
  const parts = to.startsWith('/') ? [] : dir.split('/').filter(Boolean);
  for (const x of to.split('/')) { if (x === '..') parts.pop(); else if (x && x !== '.') parts.push(x); }
  return parts.join('/');
}

export const draw: Draw = async (host, file) => {
  const words = await wordsOf(file) ?? '', dir = parentOf(file.path);
  if (hasMath(words)) await loadMath();
  const el = h('div', { class: 'note-body' });
  el.innerHTML = renderer({ note: () => null, raw: p => file.raw(from(dir, p)) })(words);  // markdown-it, html: false
  for (const a of el.querySelectorAll<HTMLAnchorElement>('a[href]')) {  // a link to a file beside the note: its page
    const [to, part = ''] = a.getAttribute('href')!.split('#', 2);
    if (to && !/^(?:[a-z][a-z0-9+.-]*:|\/)/i.test(to)) a.setAttribute('href', file.href(from(dir, decodeURIComponent(to))) + (part && `#${part}`));
  }
  for (const img of el.querySelectorAll('img')) img.loading = 'lazy';
  replace(host, el);
};
