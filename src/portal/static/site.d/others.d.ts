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
/** What each app adds to the person's settings page, in the order of the apps: the section the `settings` export of its lent
 * module (`provides`) draws, or nothing. The settings page draws them under its own and knows none of them: an app that is
 * not in this site, not for this person, or that lends no settings, adds nothing (docs/frame.md §1.9). */
export declare function settingsLent(): Promise<HTMLElement[]>;
