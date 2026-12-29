import type { Child } from './dom';
import type { Parts } from './index';
/** Where a thing of a kind opens (`href('project', 'lab')`), or null: no app of this site has the kind, or not for this
 * person. A kind whose address takes no id is asked for by its name alone. The kind `app` is the frame's own: where an app opens. */
export declare function href(kind: string, id?: string): string | null;
/** A thing by its name: the way to it, or, where there is none, the name alone. */
export declare function ref(kind: string, id: string, words?: Child): HTMLElement;
/** A person, by their name on this site: their account's page for whoever may open it. */
export declare const person: (uid: string) => HTMLElement;
/** What another app lends (`provides` of its app.toml: a list, a card, a question to draw or ask in one's own page), or null:
 * that app is not in this site, or not for this person, or its module does not come. Its types are the lender's to say
 * (interface Parts). */
export declare function parts<K extends keyof Parts>(app: K): Promise<Parts[K] | null>;
/** What each app lends under one name, by the app, in the order of the apps: whoever draws it knows none of them. An app that
 * is not in this site, not for this person, or that lends nothing by that name is left out; `use` makes of it what is wanted,
 * and one that fails takes nobody else along (docs/frame.md §1.9). */
export declare function lent<T, R>(what: string, use: (it: T, app: string) => R | null | Promise<R | null>): Promise<R[]>;
/** The sections the apps add to the person's settings page (`settings`). */
export declare const settingsLent: () => Promise<HTMLElement[]>;
