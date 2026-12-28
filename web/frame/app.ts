// An app's pages (docs/frame.md §1.8). There is one kind of app: the module the site file names draws into the element
// the site's shell hands it, with the context below, at the paths it declared (me.pages). Whether the module was built
// with the shell (web/src/apps) or as an app of its own (apps/), the page has the same header, the same parts, the same
// ways of moving about and of being left. A widget (widgets.ts) is the same bargain for a cell of the main page.

import { bring } from './bring';
import { Card, Page, frame, prefs } from './frame';
import { lang, t } from './i18n';
import { href, parts, ref } from './others';
import { api, go } from './parts';
import { Store, store } from './store';

/** What the site hands any piece of an app, a page or a widget. */
export interface HostContext { frame: typeof frame; prefs: typeof prefs; t: typeof t; lang: string; theme: string; go: typeof go; api: typeof api;
                               href: typeof href; ref: typeof ref; parts: typeof parts }

/** What a page is drawn with. `app`: the app's id; `card`: its words, when it has a card; `path`: the address asked for
 * (location.pathname); `base`: where the app's own files and its store are; `store`: that store, for the person; `style`: a stylesheet of the app's own
 * (a file under `base`, a path, or an address), there before the page is drawn and gone once a page without it is; `guard`: while `at` is on the
 * page and `dirty()`, the person is asked before anything takes them from it; `move`: another address of the app's own,
 * drawn by the app in the same page — false when they were asked and stay. */
export interface AppContext extends HostContext { app: string; card: Card | null; path: string; base: string; store: Store;
                                                  style: (file: string) => Promise<void>; guard: (at: HTMLElement, dirty: () => boolean) => void;
                                                  move: (to: string) => boolean }

/** What leaving a page does: the shell calls it once, before anything else is drawn in the element. */
export type Leave = () => void;
export type AppModule = { default: (host: HTMLElement, ctx: AppContext) => void | Leave | Promise<void | Leave> };

export const hostContext = (): HostContext => ({ frame, prefs, t, lang: lang(), theme: frame.theme, go, api, href, ref, parts });

// ── what a page has that is not saved ────────────────────────────────────
// Kept here and nowhere else: the frame is the one module every app has the same instance of, however it was built. The
// shell and the notes once shared a variable of their own bundle, and an app built by itself would have left unasked.

let drafts: { at: HTMLElement; dirty: () => boolean }[] = [];
const unsaved = (): boolean => drafts.some(d => d.at.isConnected && d.dirty());
const closing = (ev: BeforeUnloadEvent): void => { if (unsaved()) { ev.preventDefault(); ev.returnValue = ''; } };

/** Whether the page may be left: it has nothing unsaved, or the person says so. The shell asks before it draws another. */
export function mayLeave(): boolean {
  return !unsaved() || window.confirm(t('저장하지 않은 변경을 버리고 이동할까요?'));
}
/** What the document is told when a page moved to another address by itself (ctx.move): the shell keeps where the person is. */
export const MOVED = 'page-moved';

// ── an app's own stylesheets ─────────────────────────────────────────────
// Each is in the document once, for the pages that asked for it. A page is left before the next is drawn, and stands there
// until that one takes its place: what it had on stays on until then, and stays altogether when the next asks for it too —
// from one conversation to another nothing is fetched again and nothing is seen undressed.

const sheets = new Map<string, { el: HTMLLinkElement; there: Promise<void>; on: Set<object> }>();
const undress = (): void => { for (const [href, s] of sheets) if (!s.on.size) { s.el.remove(); sheets.delete(href); } };

function dress(page: object, href: string): Promise<void> {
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

/** The page has been left: its sheets go when `host` holds something else, but those the next page has asked for by then. */
function leaveSheets(page: object, host: HTMLElement): void {
  for (const s of sheets.values()) s.on.delete(page);
  const next = new MutationObserver(() => { next.disconnect(); undress(); });
  next.observe(host, { childList: true });
}

/** The context of a page drawn into `host`, and how what it put in the document goes away with it. */
export function pageContext(app: string, path: string, host: HTMLElement): { ctx: AppContext; clear: Leave } {
  const base = `/apps/${app}/`, page = {};
  const style = (file: string): Promise<void> => dress(page, new URL(file, location.origin + base).href);
  const guard = (at: HTMLElement, dirty: () => boolean): void => { drafts.push({ at, dirty }); window.addEventListener('beforeunload', closing); };
  const move = (to: string): boolean => {
    if (!mayLeave()) return false;
    history.pushState(null, '', to);
    document.dispatchEvent(new Event(MOVED));
    return true;
  };
  return { ctx: { ...hostContext(), app, card: frame.cards.find(c => c.id === app) ?? null, path, base, store: store(app), style, guard, move },
           clear: () => { leaveSheets(page, host); drafts = []; window.removeEventListener('beforeunload', closing); } };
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
  const { ctx, clear } = pageContext(app, path, host);
  try {
    const leave = (await draw(host, ctx)) ?? null;
    return () => { try { leave?.(); } finally { clear(); } };
  } catch (e) { clear(); throw e; }
}

/** Draw an app's page into `host`: its module, imported once, with its context. The answer is how to leave it. */
export async function mountPage(host: HTMLElement, page: Page, path: string): Promise<Leave> {
  const mod = await bring<AppModule>(page.module);
  if (typeof mod.default !== 'function') throw new Error(`${page.module}: no default export`);
  return drawPage(mod.default, host, page.app, path);
}
