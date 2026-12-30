// A message as the page it was sent as (docs/mail.md, "What a message may do here"): on a paper of its own, a frame in which no
// script runs, no form is sent and nothing is fetched. Its pictures from elsewhere tell their sender that it was opened, and when:
// they come when the reader says so. The ones it brought along are its files, and stand where it has them.

import { h } from '/auth/static/site.js';

export interface Paper { el: HTMLIFrameElement; /** Pictures that are elsewhere, not fetched. */ outside: number }

const OUT = 'script, iframe, frame, frameset, object, embed, applet, link, meta, base, form > input[type="hidden"], audio, video, noscript, template';
const WEB = /^https?:\/\//i;

/** Its page with nothing left in it that acts: read by the browser's own parser, in a document that runs nothing. */
export function plainly(page: string, pictures: boolean): { html: string; outside: number } {
  const doc = new DOMParser().parseFromString(page, 'text/html');
  let outside = 0;
  for (const x of doc.querySelectorAll(OUT)) x.remove();
  for (const x of doc.querySelectorAll('img')) if (['width', 'height'].some(k => /^[01](?:px)?$/.test(x.getAttribute(k) ?? ''))) x.remove();  // a picture of one point is there to tell that it was fetched
  for (const form of doc.querySelectorAll('form')) form.replaceWith(...form.childNodes);
  for (const el of doc.querySelectorAll('*')) {
    for (const a of [...el.attributes]) if (/^on/i.test(a.name) || /^\s*(?:javascript|vbscript):/i.test(a.value)) el.removeAttribute(a.name);
    if (el instanceof HTMLAnchorElement || el instanceof HTMLAreaElement || el.localName === 'a' || el.localName === 'area') {
      if (/^(?:https?:|mailto:|tel:|#)/i.test(el.getAttribute('href') ?? '')) { el.setAttribute('target', '_blank'); el.setAttribute('rel', 'noopener noreferrer'); } else el.removeAttribute('href');
    }
    for (const name of ['src', 'background', 'srcset', 'poster']) {
      const v = el.getAttribute(name)?.trim() ?? '';
      if (!v || /^data:/i.test(v)) continue;
      if (/^cid:/i.test(v)) { if (name === 'src') el.setAttribute('data-cid', v.slice(4)); el.removeAttribute(name); continue; }
      const there = WEB.test(v) ? v : v.startsWith('//') ? `https:${v}` : '';
      if (there && name !== 'srcset') outside++;
      if (!pictures || !there || name === 'srcset') { el.removeAttribute(name); if (there && el.localName === 'img') el.setAttribute('data-out', ''); }
    }
  }
  const styles = [...doc.querySelectorAll('style')].map(x => x.textContent ?? '').concat([...doc.querySelectorAll('[style]')].map(x => x.getAttribute('style')!));
  if (styles.some(x => /url\(\s*['"]?(?:https?:)?\/\//i.test(x))) outside++;
  return { html: `${[...doc.head.querySelectorAll('style')].map(x => x.outerHTML).join('')}${doc.body?.outerHTML ?? ''}`, outside };
}

/** `cid`: a file of the message's own by its name in the page, as something a picture can be of. */
export function paper(page: string, title: string, { pictures = false, cid }: { pictures?: boolean; cid: (name: string) => Promise<string | null> }): Paper {
  const { html, outside } = plainly(page, pictures);
  const own = getComputedStyle(document.documentElement), sheet = ['--paper', '--paper-ink'].map(k => own.getPropertyValue(k).trim());
  const el = h('iframe', { class: 'mail-paper', title, sandbox: 'allow-same-origin allow-popups allow-popups-to-escape-sandbox', referrerpolicy: 'no-referrer',
    srcdoc: `<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data: blob:${pictures ? ' https: http:' : ''}; form-action 'none'; base-uri 'none'">`
      + `<meta name="referrer" content="no-referrer"><style>:root { color-scheme: light; background: ${sheet[0]}; color: ${sheet[1]}; font: 15px/1.6 ${own.getPropertyValue('--sans') || 'sans-serif'}; } body { display: flow-root; margin: 0; padding: 12px; overflow-wrap: break-word; }`
      + ` img { max-width: 100%; height: auto; } img[data-out], img[data-cid]:not([src]) { display: none; }</style>${html}` });
  el.addEventListener('load', () => {
    const doc = el.contentDocument;
    if (!doc?.body) return;
    const root = doc.documentElement;
    /** As high as it is; what is wider than its place is drawn smaller, whole. */
    const fit = (): void => {
      root.style.setProperty('zoom', '1');
      const wide = root.scrollWidth, room = el.clientWidth, k = wide > room + 1 && room > 0 ? room / wide : 1;
      if (k < 1) root.style.setProperty('zoom', String(k));
      el.style.height = `${Math.ceil(doc.body.getBoundingClientRect().height) + el.offsetHeight - el.clientHeight}px`;
    };
    root.style.overflow = 'hidden';
    fit();
    let at = 0;
    const later = (): void => { cancelAnimationFrame(at); at = requestAnimationFrame(fit); };
    let was = 0;
    new ResizeObserver(() => { if (el.clientWidth !== was) { was = el.clientWidth; later(); } }).observe(el);
    for (const img of doc.images) {
      img.addEventListener('load', later);
      const name = img.dataset.cid;
      if (name) void cid(name).then(src => { if (src) img.src = src; });
    }
  });
  return { el, outside: pictures ? 0 : outside };
}
