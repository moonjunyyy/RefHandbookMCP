export interface Store {
    /** Whose store it is: the account's, or (null) only this browser's — nobody is signed in. */
    uid: string | null;
    /** The keys the account holds, or null when nobody is signed in or the site does not answer. Asking for a key the
     * account lacks is a 404, so a page that may come before its keys do (a first visit) reads this first. */
    keys(): Promise<Set<string> | null>;
    /** The value, or null when there is none. When the site does not answer, the copy this browser has of it. With
     * `held` (what keys() said), a key the account lacks is not asked for: this browser's copy, or null. */
    get<T>(key: string, held?: Set<string> | null): Promise<T | null>;
    /** Keep a value. False: the account did not take it, and it stays in this browser. */
    put(key: string, value: unknown): Promise<boolean>;
    /** Forget a value, here and in the account. False: the account still has it. */
    drop(key: string): Promise<boolean>;
    /** Keep a value once `ms` pass without another for the same key. */
    putSoon(key: string, value: unknown, ms: number, done?: (ok: boolean) => void): void;
    /** Send what waits for its pause of quiet now (a page being left). */
    flush(): void;
}
export declare function store(app: string): Store;
