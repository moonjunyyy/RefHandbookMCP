export declare const version = 1;
export { h, append, replace, svg, values } from './dom';
export type { Child } from './dom';
export { frame, prefs, DEFAULTS, THEMES, LOOK_KINDS, FONT_KINDS, IMAGE, load, savePrefs, applyTheme, applyLook, lookTokens, lookColors, editedColors, onApps, ownCard, sizeOf, stand, fontSheet, previewFonts, lookNow } from './frame';
export type { Address, Card, Page, FilesView, Widget, Param, Frame, Open, Reader, Prefs, Placement, Theme, Size, Look, LookChoice, LookKind, LookPrefs, LookTokens, FontKind } from './frame';
export { LANGS, setLang, resolveLang, lang, locale, t, n_, words } from './i18n';
export type { Catalogs } from './i18n';
export { NotBrought, anew, had } from './bring';
export { wears } from './wear';
export { main, api, site, agents, account, ApiError, message, chrome, header, title, pageHead, section, empty, help, tag, flash, flashNext, showPending, act, report, button, toggle, select, choice, settle, form, dialog, go, link, primaryLink, when, num, meta, menu, onMenu, menuButton, closeMenu, fold, folds, peek, closePeek, keys, keysDialog } from './parts';
export type { Fold, Json, MenuItem, MenuSection, MenuAt, Key } from './parts';
export { launcher, LAUNCHER, widgetsOf, mount, unmount, refresh, loading, failed, guard, paramsOf, choicesOf, widgetList, openWord, spanStyle, fit, dayKey, ago, items, groupHead, stats, meter, dayStrip, monthGrid, bars, activity, legend } from './widgets';
export type { WidgetContext, WidgetModule, Item, ItemGroup, Stat, Day, Month, Bar, None } from './widgets';
export { COLOR_ROLES, normalizeHex } from './colors';
export type { ColorRole, ColorScheme, ThemeColors } from './colors';
export { pageAt, mountPage, drawPage, mayLeave, MOVED } from './app';
export type { AppContext, AppModule, HostContext, Leave } from './app';
export { href, ref, person, parts, settingsLent } from './others';
/** What the apps lend each other, by the lender: each says here what its own are —
 *   declare module '/auth/static/site.js' { interface Parts { todo: typeof import('./todo') } } */
export interface Parts {
}
export { store } from './store';
export type { Store } from './store';
export { guide } from './guide';
export type { GuideStep } from './guide';
export { cellsOf, isUnit } from './frame';
export { tile } from './widgets';
