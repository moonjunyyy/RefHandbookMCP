// The paper a document of another program is drawn on: a frame of the page's own origin in which no script runs, whatever
// the document holds (sandbox without allow-scripts), and whose styles are its own. The page draws into it and reads how
// high it is; the sizes on it are the document's, and the whole is scaled to the room (reel.ts).

import { h } from '/auth/static/site.js';

export interface Paper { frame: HTMLIFrameElement; doc: Document; pages: HTMLElement; apply(scale: number): void }

/** An empty paper in `host`, once it is there. `css`: how the document's pages stand on it. */
export async function paper(host: HTMLElement, title: string, css: string): Promise<Paper> {
  const look = getComputedStyle(document.documentElement);  // the site's names for a sheet's colours hold on the paper too
  const names = ['--paper', '--paper-ink', '--paper-edge'].map(k => `${k}: ${look.getPropertyValue(k)};`).join(' ');
  const frame = h('iframe', { class: 'doc-paper', title, scrolling: 'no', sandbox: 'allow-same-origin allow-popups allow-popups-to-escape-sandbox',
    srcdoc: `<!doctype html><meta charset="utf-8"><style>:root { ${names} color-scheme: light; } html, body { margin: 0; overflow: hidden; background: transparent; color: var(--paper-ink); }
      #pages { position: absolute; left: 0; top: 0; width: max-content; transform-origin: 0 0; } ${css}</style><div id="pages"></div>` });
  frame.style.visibility = 'hidden';
  await new Promise<void>(done => { frame.addEventListener('load', () => done(), { once: true }); host.append(frame); });
  const doc = frame.contentDocument!, pages = doc.getElementById('pages')!;
  let scale = 1;
  const settle = (): void => { frame.style.width = `${Math.ceil(pages.offsetWidth * scale)}px`; frame.style.height = `${Math.ceil(pages.offsetHeight * scale)}px`; };
  new ResizeObserver(settle).observe(pages);  // its pictures and its letters come after it
  return { frame, doc, pages, apply: s => { scale = s; pages.style.transform = `scale(${s})`; settle(); frame.style.visibility = ''; } };
}

/** The links of what was drawn: out to the web in a tab of their own, and no other. */
export function tame(root: ParentNode): void {
  for (const a of root.querySelectorAll('a')) {
    if (/^(?:https?:|mailto:)/i.test(a.getAttribute('href') ?? '')) { a.setAttribute('target', '_blank'); a.setAttribute('rel', 'noopener noreferrer'); } else a.removeAttribute('href');
  }
}
