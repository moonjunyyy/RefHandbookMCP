// site.js — the frame every page of the site imports at run time (docs/frame.md §1):
//   import { load, header, pageHead, section, button, ... } from '/auth/static/site.js';
// Built from web/frame/ by `npm run build` (web/) into src/portal/static/site.js (+ site.d.ts for the
// types), which the sign-in serves. The exports, the tokens of theme.css and the classes of parts.css are
// the public contract; a change that breaks them ships as /auth/static/v2/ beside this one.

export const version = 1;

export { h, append, replace, svg, values } from './dom';
export type { Child } from './dom';
export { frame, prefs, DEFAULTS, THEMES, LOOK_KINDS, FONT_KINDS, IMAGE, load, savePrefs, applyTheme, applyLook, lookTokens, lookColors, editedColors, onApps, ownCard, sizeOf, stand,
         fontSheet, previewFonts, lookNow } from './frame';
export type { Address, Card, Page, Value, FilesView, Widget, Param, Frame, Open, Reader, Prefs, Placement, Theme, Size, Look, LookChoice, LookKind, LookPrefs, LookTokens, FontKind } from './frame';
export { LANGS, setLang, resolveLang, lang, locale, t, n_, words } from './i18n';
export type { Catalogs } from './i18n';
export { NotBrought, anew, had, late } from './bring';
export { wears } from './wear';
export { main, api, site, agents, account, ApiError, message, chrome, header, title, pageHead, section, empty, help, tag,
         flash, flashNext, showPending, act, report, button, toggle, select, choice, settle, form, dialog, go, link, newLink, primaryLink, meta, sectionHead, count,
         menu, onMenu, menuButton, closeMenu, fold, folds, peek, closePeek, keys, keysDialog } from './parts';
export type { Fold, Head, Heading, Json, MenuItem, MenuSection, MenuAt, Key, PageLink } from './parts';
export { brief, clock, day, dayWord, moment, num, size, when, whole } from './say';
export { folded, seeker } from './seek';
export { stick } from './stick';
export { grip, sortable } from './sort';
export { launcher, LAUNCHER, widgetsOf, mount, unmount, refresh, loading, failed, guard, paramsOf, choicesOf, widgetList, openWord, spanStyle, fit, dayKey, ago, items, groupHead, stats, meter, dayStrip, monthGrid, bars, activity, legend } from './widgets';
export type { WidgetContext, WidgetModule, Item, ItemGroup, Stat, Day, Month, Bar, None } from './widgets';

export { COLOR_ROLES, normalizeHex } from './colors';
export type { ColorRole, ColorScheme, ThemeColors } from './colors';

export { pageAt, mountPage, drawPage, mayLeave, MOVED } from './app';
export type { AppContext, AppModule, HostContext, Leave } from './app';
export { goesItself, keeps, landed, lately, leaves, returned, stays, step, stood } from './place';
export { href, ref, person, parts, lent, settingsLent } from './others';
/** What the apps lend each other, by the lender: each says here what its own are —
 *   declare module '/auth/static/site.js' { interface Parts { todo: typeof import('./todo') } } */
export interface Parts {}

/** What an app has for a day (`day: DayPiece[]` of what it lends): the page of a day stands them together and knows no app
 * (docs/today.md). `place`: what comes before the day (it waits for the person), what stands over it, the
 * day itself, beside it, under it. `draw` draws into a host of the piece's own and
 * may answer how it is asked again when another piece changed something; a host left empty is not shown. `page`: too much for a
 * cell of the main page. */
export interface DayPiece {
  id: string;
  place: 'first' | 'top' | 'main' | 'side' | 'foot';
  page?: boolean;
  draw(host: HTMLElement, day: DayContext): Promise<void | (() => Promise<unknown>)>;
}
export interface DayContext {
  day: string;                                      // the day, and today: YYYY-MM-DD
  today: string;
  small: boolean;                                   // in a cell of the main page
  go(day: string): void;                            // another day
  changed(): void;                                  // what others may show is changed: they are asked again
  says(numbers: import('./widgets').Stat[]): void;  // what the day comes to by this piece
  get<T>(key: string): Promise<T | null>;           // the person's own choices for this piece
  put(key: string, value: unknown): void;
}
export { store } from './store';
export type { Store } from './store';

export { guide } from './guide';
export type { GuideStep } from './guide';
export { cellsOf, isUnit } from './frame';
export { tile } from './widgets';
