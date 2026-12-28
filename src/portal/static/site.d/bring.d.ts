/** The module did not come, or asks the frame for what this window's frame does not have: the site was published anew since
 * the window was opened, or the network is away. The shell loads the address anew once, when it was in the middle of a visit. */
export declare class NotBrought extends Error {
    readonly module: string;
    readonly cause: unknown;
    constructor(module: string, cause: unknown);
}
export declare function bring<T>(module: string): Promise<T>;
