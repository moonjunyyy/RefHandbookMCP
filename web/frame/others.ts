// What an app may ask of the others without knowing them (docs/frame.md §1.9): where a thing of theirs opens, by the kind
// its app declared for it, and a part of theirs, by its name. Neither the address nor the module is ever written in another
// app's code, so an app moves, or is not in this site, and the ones that name it go on: a name instead of a link, no part.

import { bring } from './bring';
import type { Child } from './dom';
import { h } from './dom';
import { frame } from './frame';
import type { Parts } from './index';
import { link } from './parts';

/** Where a thing of a kind opens (`href('project', 'lab')`), or null: no app of this site has the kind, or not for this
 * person. A kind whose address takes no id is asked for by its name alone. The kind `app` is the frame's own: where an app opens. */
export function href(kind: string, id = ''): string | null {
  if (kind === 'app') return frame.cards.find(c => c.id === id)?.href || null;
  return frame.kinds[kind]?.replace('{id}', () => id.split('/').map(encodeURIComponent).join('/')) ?? null;
}

/** A thing by its name: the way to it, or, where there is none, the name alone. */
export function ref(kind: string, id: string, words: Child = id): HTMLElement {
  const to = href(kind, id);
  return to ? link(to, words) : words instanceof HTMLElement ? words : h('span', null, words);
}

/** A person, by their name on this site: their account's page for whoever may open it. */
export const person = (uid: string): HTMLElement => ref('person', uid, h('code', null, uid));

/** What another app lends (`provides` of its app.toml: a list, a card, a question to draw or ask in one's own page), or null:
 * that app is not in this site, or not for this person, or its module does not come. Its types are the lender's to say
 * (interface Parts). */
export async function parts<K extends keyof Parts>(app: K): Promise<Parts[K] | null> {
  const module = frame.parts[app];
  try {
    return module ? await bring<Parts[K]>(module) : null;
  } catch (e) { console.warn('parts', app, e); return null; }
}

/** What each app adds to the person's settings page, in the order of the apps: the section the `settings` export of its lent
 * module (`provides`) draws, or nothing. The settings page draws them under its own and knows none of them: an app that is
 * not in this site, not for this person, or that lends no settings, adds nothing (docs/frame.md §1.9). */
export async function settingsLent(): Promise<HTMLElement[]> {
  const drawn = await Promise.all(Object.entries(frame.parts).map(async ([app, module]) => {
    try {
      const lent = await bring<{ settings?: () => Promise<HTMLElement | null> }>(module);
      return typeof lent.settings === 'function' ? await lent.settings() : null;
    } catch (e) { console.warn('settings', app, e); return null; }
  }));
  return drawn.filter((x): x is HTMLElement => x instanceof HTMLElement);
}
