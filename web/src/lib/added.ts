// Adding an app and taking it out: the store (pages/apps.ts) and the main page of someone with nothing on yet
// (pages/home.ts) do the same thing to the person's own settings.

import { prefs, savePrefs } from '/auth/static/site.js';
import type { Card } from '/auth/static/site.js';

/** Add an app or take it out: it enters (leaves) the person's apps and, when they arranged their main page by
 * hand, its launcher enters (its widgets leave) that arrangement. */
export async function setOn(c: Card, on: boolean): Promise<void> {
  await savePrefs(() => {
    const apps = on ? [...prefs.apps.filter(x => x !== c.id), c.id] : prefs.apps.filter(x => x !== c.id);
    let home = prefs.home;
    if (home.length || prefs.homeCustomized) home = on ? [...home.filter(p => p.app !== c.id || p.widget !== 'launcher'), { app: c.id, widget: 'launcher' }]
      : home.filter(p => p.app !== c.id);
    return { apps, home };
  });
}
