import { Child } from './dom';
import { prefs } from './frame';
import { lang } from './i18n';
export declare const main: () => HTMLElement;
export declare class ApiError extends Error {
    status: number;
    code: string;
    constructor(status: number, code: string, message: string);
}
export type Json = any;
/** One service's API at its prefix: api('/agents/api/v1').get('/runs'). */
export declare function api(prefix: string): {
    get: (path: string) => Promise<any>;
    post: (path: string, body?: unknown) => Promise<any>;
    put: (path: string, body: unknown) => Promise<any>;
    patch: (path: string, body: unknown) => Promise<any>;
    del: (path: string) => Promise<any>;
    options: (path?: string) => Promise<any>;
};
export declare const site: {
    get: (path: string) => Promise<any>;
    post: (path: string, body?: unknown) => Promise<any>;
    put: (path: string, body: unknown) => Promise<any>;
    patch: (path: string, body: unknown) => Promise<any>;
    del: (path: string) => Promise<any>;
    options: (path?: string) => Promise<any>;
};
export declare const agents: {
    get: (path: string) => Promise<any>;
    post: (path: string, body?: unknown) => Promise<any>;
    put: (path: string, body: unknown) => Promise<any>;
    patch: (path: string, body: unknown) => Promise<any>;
    del: (path: string) => Promise<any>;
    options: (path?: string) => Promise<any>;
};
/** The account portal's API: under the portal's root, which the frame says (/account). */
export declare const account: () => {
    get: (path: string) => Promise<any>;
    post: (path: string, body?: unknown) => Promise<any>;
    put: (path: string, body: unknown) => Promise<any>;
    patch: (path: string, body: unknown) => Promise<any>;
    del: (path: string) => Promise<any>;
    options: (path?: string) => Promise<any>;
};
export declare function message(e: unknown): string;
export declare function setHelp(open: (() => void) | null): void;
/** The site's chrome on any page — the site's pages and every app alike: the header (the site's name, the apps,
 * the person's menu with the page's help) at the top of the page, made here when the page has none, then
 * filled. An app adds its content and its own controls under it, never a header, links or help of its own. */
export declare function chrome(): HTMLElement;
/** The pages of the app the page is one of — the card one of whose pages the page is under (the longest match) — when
 * it has several: what the page's head shows as its tabs, so every page of an app is reached from each of its pages, not
 * only from the header's menu (docs/frame.md §1). From the site file, never a list of the page's own. */
export declare function appPages(path?: string): {
    href: string;
    label: string;
}[];
/** The header: the site's name (home), the apps' bar — an app with one page is a link, an app with more opens
 * their list under it, the rest under '⋯' — and their name: a menu with what is theirs (the account and its
 * pages, the apps catalog, the settings, the page's help) and the way out. Signed out, only the way in. */
export declare function header(): void;
export declare function title(text: string): void;
/** A place one goes to, by its name: a page beside this one, a view of it; `n` of what waits there, its `sign` before the name,
 * `off` where it does not open now (its page says why). */
export interface PageLink {
    href: string;
    label: string;
    n?: number;
    sign?: Child;
    off?: boolean;
}
/** What stands with a page's name (docs/frame.md §1.7 R22), each at its place on every page: `about`, what the page is for,
 * behind the i; `steps`, what moves the name itself (the day before, the day after); `tools`, what is done to the whole of the
 * page, and its ⋯, at the line's end; `up`, the list this is one of; `says`, its id, its state, its numbers. `own`: the pages
 * are this one thing's (a photo folder's: its photos, its policy), so the name is the thing's and not the open page's. */
export interface Head {
    about?: Child;
    steps?: Child;
    tools?: Child;
    up?: PageLink;
    says?: Child;
    own?: boolean;
}
/** The head of a page, one order everywhere: its name, its pages — those of its app (appPages) unless the page gives its own —,
 * the `views` of what it shows, and what it says of itself with the way back first. A page that needs a sentence to be
 * understood is a page to rename (docs/frame.md §5 R3). */
export declare function pageHead(heading: Child, tabs?: PageLink[], views?: PageLink[], more?: Head): HTMLElement;
/** Puts the mark of a row (`.tabs`, `.segs`) on the one that is chosen (aria-current, aria-pressed): one mark, which slides
 * there from where it was, since that is what changed. `name`: the row's, when a page draws it anew. Call it again
 * whenever the choice changes; a row that never calls it shows the choice all the same (parts.css). */
export declare function settle(row: HTMLElement, name?: string): HTMLElement;
/** A list's or a card's head (docs/frame.md §1.7 R23): its name, `n` how many there are, `about` it behind the i, what it `says`
 * besides in small letters; and at the line's end its `tools`: the way to where the rest is, what makes a new one, its ⋯. */
export interface Heading {
    name: Child;
    n?: number;
    about?: Child;
    says?: Child;
    tools?: Child;
}
export declare function sectionHead(x: Heading): HTMLElement;
/** How many there are of what it stands after: a small number, never brackets in the name. */
export declare const count: (n: number) => HTMLElement;
export declare function section(heading: Child | Heading, ...body: Child[]): HTMLElement;
export declare function empty(text: string): HTMLElement;
/** One line of help, shown when asked for: the only place an explanation lives (§5 R3). */
export declare function help(text: Child): HTMLElement;
/** What a thing says of itself under its name (its id, its state, its numbers): data, not an explanation. */
export declare function meta(...children: Child[]): HTMLElement;
export declare function tag(text: Child, kind?: string): HTMLElement;
/** A result from elsewhere than where it was asked (saved, failed), one at a time, gone on its own; with
 * one action when there is one (undo). The result of an action in place is shown in place, not here. */
export declare function flash(kind: 'ok' | 'error', text: string, action?: {
    label: string;
    run: () => void;
}): void;
/** A message for the page about to be shown (after go()): the router shows it once that page is drawn. */
export declare function flashNext(kind: 'ok' | 'error', text: string): void;
export declare function showPending(): void;
/** Say what stood in the way (docs/board.md, "Reports"): the words, and the page they were said on — its place among
 * the site's pages, not what was open in it. `what` is what they saw, to go on from. */
export declare function report(what?: string): Promise<void>;
/** Run an action: the button waits while it runs; a refusal is shown; what succeeded shows in place. A fault of the
 * service's own can be told of from where it is shown. */
export declare function act<T>(button: HTMLButtonElement | null, fn: () => Promise<T>): Promise<T | undefined>;
/** A button: one verb, and the action it runs (held while it runs). kind: '' | 'secondary' | 'danger' | 'link'. */
export declare function button(text: string, fn: (b: HTMLButtonElement) => void | Promise<unknown>, kind?: string): HTMLButtonElement;
export declare function toggle(label: Child, on: boolean, fn: (on: boolean) => Promise<unknown>, attrs?: Record<string, unknown>): HTMLLabelElement;
/** One choice of several, kept at once. */
export declare function select(name: string, choices: [string, string][], value: string, fn: (v: string) => Promise<unknown>): HTMLSelectElement;
/** One of several, in one tray (a filter, a view, a setting): the chosen one is raised. `attrs`: `data-row` names the row
 * when choosing draws the page again, so that its mark still goes from where it was. */
export declare function choice(choices: [string, Child][], value: string, fn: (v: string) => void, attrs?: Record<string, unknown>): HTMLElement;
/** A form that, when submitted, runs `fn` with its button held. */
export declare function form(attrs: Record<string, unknown>, fn: (f: HTMLFormElement, b: HTMLButtonElement | null) => Promise<void>, ...children: Child[]): HTMLFormElement;
/** A question (or a form) in a dialog: true when confirmed. `danger`: the confirming button is the red one;
 * `confirmWith`: a word the person must type (the name of what is being destroyed); `justClose`: the sheet
 * applies as the person goes (switches), so its one button closes it. */
export declare function dialog(heading: string, body: Child, opts?: {
    ok?: string;
    cancel?: string;
    danger?: boolean;
    confirmWith?: string;
    justClose?: boolean;
}): Promise<boolean>;
export interface Key {
    key: string;
    label: string;
    run: () => void | Promise<unknown>;
    when?: () => boolean;
}
/** The page's shortcuts: `key` as KeyboardEvent.key ('t', '/', 'ArrowLeft', 'Escape'; 'Shift+?'-style modifiers
 * as 'Alt+ArrowLeft'); a letter is not taken while typing, Escape and the arrows with Alt are. Called by a page when
 * it draws; the next page replaces the set. ? (Shift+/) shows the list. */
export declare function keys(list: Key[]): void;
/** The list of the page's keys, as declared — nothing is written here that the page did not declare. */
export declare function keysDialog(): Promise<boolean>;
export interface MenuItem {
    label: Child;
    detail?: Child;
    run: () => void | Promise<unknown>;
    danger?: boolean;
    disabled?: boolean;
    kbd?: string;
}
export interface MenuSection {
    title?: string;
    items: MenuItem[];
}
export type MenuAt = {
    x: number;
    y: number;
} | HTMLElement;
export declare function closeMenu(): void;
/** The actions of a thing, where it is: a list under the pointer (a right-click), or under its ⋯ button.
 * One line per item — a bold keyword and a dim detail; ↑↓ move, Enter runs, Esc and a click outside close;
 * the focus goes back to where it came from. A menu with one item is still a menu: the place is the point. */
export declare function menu(at: MenuAt, sections: MenuSection[], opts?: {
    label?: string;
}): HTMLElement;
/** A thing that has a menu: the right-click, and Shift+F10 (or the menu key) while it has the focus, open the
 * same one. `build` says what the menu holds now; null for nothing. */
export declare function onMenu(el: HTMLElement, build: () => MenuSection[] | null, opts?: {
    label?: string;
}): HTMLElement;
/** The ⋯ button of a row or a head: the same menu, under it. */
export declare function menuButton(build: () => MenuSection[], label?: string): HTMLButtonElement;
/** A thing in a list to be looked through (docs/frame.md §5 R15): its title, and at the end of the line what tells it from
 * the others (whose, when). What it holds is drawn under it when it is asked for, the first time, and not before.
 * `marks`: tags after the title; `hint`: words under it, when the title alone does not say why it is in the list;
 * `menu`: its ⋯, by the right-click too; `toggled` is told when it opens and closes. */
export interface Fold {
    title: string;
    marks?: Child;
    aside?: Child;
    hint?: Child;
    body: () => Child | Promise<Child>;
    menu?: () => MenuSection[];
    open?: boolean;
    toggled?: (open: boolean) => void;
}
export declare function fold(one: Fold, attrs?: Record<string, unknown>): HTMLElement;
/** The lines of a list: the first `few`, and the rest at a press (never one alone: it takes no more room than the word for
 * it). One that is open is never among the rest. */
export declare function folds(lines: HTMLElement[], few?: number): HTMLElement;
export declare function closePeek(): void;
/** A small card where a thing is: the thing at a glance, or the one line that makes a new one — between its
 * line in a list and its dialog or page. Not modal, one at a time: Esc closes it and gives the focus back; a
 * press, a wheel or a touch-move outside it closes it, and so does the focus going elsewhere; a menu opened
 * from inside belongs to it. The page's keys rest while it is open. Placed as a menu is; on a narrow screen
 * parts.css lays it across the bottom edge. */
export declare function peek(at: MenuAt, body: Child, opts: {
    label: string;
    onClose?: () => void;
}): {
    el: HTMLElement;
    close: () => void;
};
/** Go to a page of the site without a reload: the shell draws it (web/src/main.ts). */
export declare function go(path: string): void;
/** A move: a link. Every link to a page of the site goes without a reload, the header's and an app's own alike: the
 * shell takes the press (web/src/main.ts), so a plain `a` is as good. */
export declare function link(href: string, ...children: Child[]): HTMLAnchorElement;
/** What makes a new one of a list, on a page of its own: it stands in the list's head as the buttons there do. */
export declare function newLink(href: string, text: string): HTMLAnchorElement;
/** The first thing to do on a page that has nothing yet: the one link that looks like a button. */
export declare function primaryLink(href: string, text: string): HTMLAnchorElement;
export { lang, prefs };
