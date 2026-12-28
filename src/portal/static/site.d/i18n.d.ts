export declare const LANGS: [string, string][];
/** The language to show for a setting: itself if we have it, else for 'auto' the browser's first one we have. */
export declare function resolveLang(pref: string): string;
export declare function setLang(pref: string): string;
export declare const lang: () => string;
export declare const locale: () => string;
/** A text kept as it is (a table built before the language is known), translated where it is shown. */
export declare const n_: (text: string) => string;
type Catalog = Record<string, string>;
/** `text` (Korean) in the page's language, its {values} filled in. */
export declare function t(text: string, values?: Record<string, string | number>): string;
/** Where a module's words come from: for each language but Korean, how its catalog is fetched. */
export type Catalogs = Record<string, () => Promise<{
    default: Catalog;
}>>;
/** The t() and n_() of a module with words of its own (an app, a shared module): `words({ en: () => import('./en') })`. The
 * catalog of the language that is on is there before the frame calls anything of the module (speak). */
export declare function words(from: Catalogs): {
    t: typeof t;
    n_: typeof n_;
};
/** Fetches the catalogs, in the language that is on, of the modules that have come and do not have theirs yet: once the
 * language is known (load) and after each module (bring). One that does not come leaves its module in Korean. */
export declare function speak(): Promise<void>;
export {};
