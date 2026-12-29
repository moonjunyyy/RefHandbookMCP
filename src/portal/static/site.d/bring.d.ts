/** The module did not come, or asks the frame for what this window's frame does not have: the site was published anew since
 * the window was opened, or the network is away. The shell loads the address anew once, when it was in the middle of a visit. */
export declare class NotBrought extends Error {
    readonly module: string;
    readonly cause: unknown;
    constructor(module: string, cause: unknown);
}
/** Remembers a file of the site as this window has it — an app's module, the shell's document (`/`) — for `anew`. What the
 * window was given is in the browser's cache: nothing is asked for it. */
export declare function had(address: string): void;
/** Whether the site was published anew since: that file is another now. A window holds its code for as long as it is open, and
 * would draw the next page by the code of before over the answers of now — a list that looked empty (portal-projects U64).
 * The shell asks as it goes from one page to the next (web/src/main.ts); as a rule the answer is "the same" (its ETag). The
 * file of a build names what it is made of by their content, so any change in the build is a change in it. */
export declare function anew(address: string): Promise<boolean>;
export declare function bring<T>(module: string): Promise<T>;
/** A part of an app that is fetched when it is wanted: `(await late(() => import('./day'))).hours(…)`. What comes with it may
 * have words nobody had until now (the app's own, a shared module's): they are here before anything of it is called, which a
 * plain import() does not see to. */
export declare function late<T>(load: () => Promise<T>): Promise<T>;
