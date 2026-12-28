/** What a module is dressed in: `export const styles = wears(new URL('./app.css', import.meta.url))`. The frame has the sheets
 * there before anything of the module is drawn (bring.ts). */
export declare const wears: (...sheets: URL[]) => readonly string[];
/** Another page: what is brought from now on is its. */
export declare function arrive(): object;
/** A stylesheet on, for a page (the one that is here, unless said): there when the promise ends. */
export declare function dress(href: string, page?: object): Promise<void>;
/** The page has been left: its sheets go when `host` holds something else, but those the next page has brought by then. */
export declare function depart(page: object, host: HTMLElement): void;
