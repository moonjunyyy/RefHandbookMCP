// The frame's own words (the header, the parts' buttons, the main page's edit mode) in the site's languages.
// Korean is the source and its own key; each other language is a catalog (frame/i18n/<lang>.ts), falling
// back to the Korean. Each app has a catalog of its own for its own words, and brings it with words() below: no app reads
// another's, and nobody fetches a language they do not read. tests/portal/test_i18n.py holds every one to the same rule.

import { EN } from './i18n/en';

export const LANGS: [string, string][] = [['ko', '한국어'], ['en', 'English']];  // i18n: data (each in its own)
const CATALOGS: Record<string, Record<string, string>> = { en: EN };
const LOCALES: Record<string, string> = { ko: 'ko-KR', en: 'en-US' };

let current = 'ko';

/** The language to show for a setting: itself if we have it, else for 'auto' the browser's first one we have. */
export function resolveLang(pref: string): string {
  const known = (x: string) => LANGS.some(([code]) => code === x);
  const fromBrowser = (navigator.languages ?? [navigator.language]).map(x => x.toLowerCase().split('-')[0]).find(known);
  return known(pref) ? pref : fromBrowser ?? 'ko';
}

export function setLang(pref: string): string {
  current = resolveLang(pref);
  document.documentElement.lang = current;
  return current;
}

export const lang = () => current;
export const locale = () => LOCALES[current] ?? 'ko-KR';

/** A text kept as it is (a table built before the language is known), translated where it is shown. */
export const n_ = (text: string) => text;

type Catalog = Record<string, string>;
const said = (text: string, catalog: Catalog | undefined, values?: Record<string, string | number>): string => {
  const out = catalog?.[text] ?? text;
  return values ? out.replace(/\{(\w+)\}/g, (m, k: string) => (k in values ? String(values[k]) : m)) : out;
};

/** `text` (Korean) in the page's language, its {values} filled in. */
export function t(text: string, values?: Record<string, string | number>): string {
  return said(text, CATALOGS[current], values);
}

/** Where a module's words come from: for each language but Korean, how its catalog is fetched. */
export type Catalogs = Record<string, () => Promise<{ default: Catalog }>>;
const brought: { from: Catalogs; have: Record<string, Catalog> }[] = [];

/** The t() and n_() of a module with words of its own (an app, a shared module): `words({ en: () => import('./en') })`. The
 * catalog of the language that is on is there before the frame calls anything of the module (speak). */
export function words(from: Catalogs): { t: typeof t; n_: typeof n_ } {
  const have: Record<string, Catalog> = {};
  brought.push({ from, have });
  return { t: (text, values) => said(text, have[current], values), n_ };
}

/** Fetches the catalogs, in the language that is on, of the modules that have come and do not have theirs yet: once the
 * language is known (load) and after each module (bring). One that does not come leaves its module in Korean. */
export async function speak(): Promise<void> {
  await Promise.all(brought.map(async ({ from, have }) => {
    if (have[current] || !from[current]) return;
    try { have[current] = (await from[current]()).default; } catch (e) { console.warn('words', current, e); }
  }));
}
