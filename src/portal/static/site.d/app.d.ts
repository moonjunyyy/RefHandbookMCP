import { Card, Page, Value, frame, prefs } from './frame';
import { t } from './i18n';
import { href, parts, ref } from './others';
import { api, go } from './parts';
import { Store } from './store';
/** What the site hands any piece of an app, a page or a widget. */
export interface HostContext {
    frame: typeof frame;
    prefs: typeof prefs;
    t: typeof t;
    lang: string;
    theme: string;
    go: typeof go;
    api: typeof api;
    href: typeof href;
    ref: typeof ref;
    parts: typeof parts;
}
/** What a page is drawn with. `app`: the app's id; `card`: its words, when it has a card; `path`: the address asked for
 * (location.pathname); `base`: where the app's own files and its store are; `store`: that store, for the person; `style`: one more
 * stylesheet, for this page alone (a file under `base`, a path, or an address: what every page of the app is dressed in, its
 * module says — wear.ts); `guard`: while `at` is on the page and `dirty()`, the person is asked before anything takes them from it; `move`: another address of the app's own,
 * drawn by the app in the same page — false when they were asked and stay; `values`: what the app declares for its own
 * module ([values] of its app.toml, docs/apps.md), by name. */
export interface AppContext extends HostContext {
    app: string;
    card: Card | null;
    values: Record<string, Value>;
    path: string;
    base: string;
    store: Store;
    style: (file: string) => Promise<void>;
    guard: (at: HTMLElement, dirty: () => boolean) => void;
    move: (to: string) => boolean;
}
/** What leaving a page does: the shell calls it once, before anything else is drawn in the element. */
export type Leave = () => void;
export type AppModule = {
    default: (host: HTMLElement, ctx: AppContext) => void | Leave | Promise<void | Leave>;
    styles?: readonly string[];
};
export declare const hostContext: () => HostContext;
/** Whether the page may be left: it has nothing unsaved, or the person says so. The shell asks before it draws another. */
export declare function mayLeave(): boolean;
/** What the document is told when a page moved to another address by itself (ctx.move): the shell keeps where the person is. */
export declare const MOVED = "page-moved";
/** The context of a page drawn into `host`, and how what it put in the document goes away with it. */
export declare function pageContext(app: string, path: string, host: HTMLElement, page?: object): {
    ctx: AppContext;
    clear: Leave;
};
/** The app whose page a path is (the longest path declared), or null: the shell's own, or no page of the site. */
export declare function pageAt(path: string): Page | null;
/** Draw a page with an app's own function, and say how to leave it: what the app does, then what the site put there for it. */
export declare function drawPage(draw: AppModule['default'], host: HTMLElement, app: string, path: string, here?: object): Promise<Leave>;
/** Draw an app's page into `host`: its module, imported once, with its context. The answer is how to leave it. */
export declare function mountPage(host: HTMLElement, page: Page, path: string): Promise<Leave>;
