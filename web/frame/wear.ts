// An app's own stylesheets (docs/frame.md §1.8). A module of an app — its pages, its widgets, what it lends — says which it
// is dressed in, and whoever has the module drawn need not know: on the main page, or on another app's page, it looks as it
// does on its own.
//
// Each sheet is in the document once, for the page that brought it. A page is left before the next is drawn, and stands there
// until that one takes its place: what it had on stays on until then, and stays altogether when the next brings it too — from
// one conversation to another nothing is fetched again and nothing is seen undressed.

/** What a module is dressed in: `export const styles = wears(new URL('./app.css', import.meta.url))`. The frame has the sheets
 * there before anything of the module is drawn (bring.ts). */
export const wears = (...sheets: URL[]): readonly string[] => sheets.map(x => x.href);

const sheets = new Map<string, { el: HTMLLinkElement; there: Promise<void>; on: Set<object> }>();
const undress = (): void => { for (const [href, s] of sheets) if (!s.on.size) { s.el.remove(); sheets.delete(href); } };

let here: object = {};  // the page that is drawn, or being drawn

/** Another page: what is brought from now on is its. */
export function arrive(): object { here = {}; return here; }

/** A stylesheet on, for a page (the one that is here, unless said): there when the promise ends. */
export function dress(href: string, page: object = here): Promise<void> {
  const had = sheets.get(href);
  if (had) { had.on.add(page); return had.there; }
  const el = document.createElement('link');
  const there = new Promise<void>(done => {
    el.onload = () => done();
    el.onerror = () => { el.remove(); sheets.delete(href); done(); };  // a sheet that does not come leaves the page in the site's own look, and is asked for again by the next
  });
  el.rel = 'stylesheet';
  el.href = href;
  sheets.set(href, { el, there, on: new Set([page]) });
  document.head.append(el);
  return there;
}

/** The page has been left: its sheets go when `host` holds something else, but those the next page has brought by then. */
export function depart(page: object, host: HTMLElement): void {
  for (const s of sheets.values()) s.on.delete(page);
  const next = new MutationObserver(() => { next.disconnect(); undress(); });
  next.observe(host, { childList: true });
}
