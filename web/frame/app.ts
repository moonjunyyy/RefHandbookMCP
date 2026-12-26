// An app's pages (docs/frame.md §1.8). There is one kind of app: the module the site file names draws into the element
// the site's shell hands it, with the context below, at the paths it declared (me.pages). Whether the module was built
// with the shell (web/src/apps) or as an app of its own (apps/), the page has the same header, the same parts, the same
// ways of moving about and of being left. A widget (widgets.ts) is the same bargain for a cell of the main page.

import { Card, Page, frame, prefs } from './frame';
import { lang, t } from './i18n';
import { api, go } from './parts';
import { Store, store } from './store';

/** What the site hands any piece of an app, a page or a widget. */
export interface HostContext { frame: typeof frame; prefs: typeof prefs; t: typeof t; lang: string; theme: string; go: typeof go; api: typeof api }

/** What a page is drawn with. `app`: the app's id; `card`: its words, when it has a card; `path`: the address asked for
 * (location.pathname); `base`: where the app's own files and its store are; `store`: that store, for the person; `style`: a stylesheet of the app's own
 * (a file under `base`, or a path), there before the page is drawn and gone when it is left. */
export interface AppContext extends HostContext { app: string; card: Card | null; path: string; base: string; store: Store;
                                                  style: (file: string) => Promise<void> }

/** What leaving a page does: the shell calls it once, before anything else is drawn in the element. */
export type Leave = () => void;
export type AppModule = { default: (host: HTMLElement, ctx: AppContext) => void | Leave | Promise<void | Leave> };

export const hostContext = (): HostContext => ({ frame, prefs, t, lang: lang(), theme: frame.theme, go, api });

/** The context of a page, and how what it put in the document's head goes away with it. */
export function pageContext(app: string, path: string): { ctx: AppContext; clear: Leave } {
  const base = `/apps/${app}/`;
  const sheets: HTMLLinkElement[] = [];
  const style = (file: string): Promise<void> => new Promise(done => {
    const el = document.createElement('link');
    el.rel = 'stylesheet';
    el.href = file.startsWith('/') ? file : base + file;
    el.onload = el.onerror = () => done();  // a sheet that does not come leaves the page in the site's own look
    sheets.push(el);
    document.head.append(el);
  });
  return { ctx: { ...hostContext(), app, card: frame.cards.find(c => c.id === app) ?? null, path, base, store: store(app), style },
           clear: () => { for (const el of sheets.splice(0)) el.remove(); } };
}

const norm = (x: string) => x.replace(/\/$/, '') || '/';
/** Whether a path is one an app declared: a declared path ending in "/" takes everything below it, any other itself. */
const takes = (declared: string, path: string) => (declared === '/' || !declared.endsWith('/') ? norm(declared) === norm(path)
  : path.startsWith(declared) || path === norm(declared));

/** The app whose page a path is (the longest path declared), or null: the shell's own, or no page of the site. */
export function pageAt(path: string): Page | null {
  let best: Page | null = null, len = -1;
  for (const p of frame.pages) for (const d of p.paths) if (d.length > len && takes(d, path)) { best = p; len = d.length; }
  return best;
}

/** Draw a page with an app's own function, and say how to leave it: what the app does, then what the site put there for it. */
export async function drawPage(draw: AppModule['default'], host: HTMLElement, app: string, path: string): Promise<Leave> {
  const { ctx, clear } = pageContext(app, path);
  try {
    const leave = (await draw(host, ctx)) ?? null;
    return () => { try { leave?.(); } finally { clear(); } };
  } catch (e) { clear(); throw e; }
}

/** Draw an app's page into `host`: its module, imported once, with its context. The answer is how to leave it. */
export async function mountPage(host: HTMLElement, page: Page, path: string): Promise<Leave> {
  const mod = (await import(/* @vite-ignore */ page.module)) as AppModule;
  if (typeof mod.default !== 'function') throw new Error(`${page.module}: no default export`);
  return drawPage(mod.default, host, page.app, path);
}
