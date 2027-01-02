/** What a page has kept of itself when it is left, under a name of its own; `now` is asked for it then. It holds for as long as the page does. */
export declare function keeps(name: string, now: () => string | number | null): void;
/** What the page said under that name when it was left, where one has come back to it; null on a visit that is a new one. */
export declare const stood: (name: string) => string | number | null;
/** And what it was the last time it was said in this tab, whichever visit that was. */
export declare const lately: (name: string) => string | number | null;
/** The page goes to a place of its own on this visit: it is not brought back to where it was scrolled. */
export declare function goesItself(): void;
/** To another address of the site: a new step, and the one that is left keeps where it stood. The page is drawn by who asks. */
export declare function step(to: string): void;
/** The shell's: the window went to another step by itself (back, on), or was just opened. `back`: the page that is left is still there. */
export declare function landed(back?: boolean): void;
/** The shell's: one stays after all. */
export declare function stays(at: string): void;
/** The shell's: a page is left; what it kept of itself was said. */
export declare function leaves(): void;
/** The shell's, once a page is drawn: back to where it was, held there while it fills, unless the person moves it. False on a new visit. */
export declare function returned(): boolean;
