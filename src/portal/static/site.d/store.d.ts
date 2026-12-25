export interface Store {
    /** Whose store it is: the account's, or (null) only this browser's — nobody is signed in. */
    uid: string | null;
    /** The value, or null when there is none. When the site does not answer, the copy this browser has of it. */
    get<T>(key: string): Promise<T | null>;
    /** Keep a value. False: the account did not take it, and it stays in this browser. */
    put(key: string, value: unknown): Promise<boolean>;
    /** Keep a value once `ms` pass without another for the same key. */
    putSoon(key: string, value: unknown, ms: number, done?: (ok: boolean) => void): void;
    /** Send what waits for its pause of quiet now (a page being left). */
    flush(): void;
}
export declare function store(app: string): Store;
