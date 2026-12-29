// A day, of the pieces the apps lend for one (DayPiece, web/frame/index.ts): what is on it is theirs, and this module knows no app.
// Which stand here is which apps the person has on, in the site's order; a piece goes where it says. When one changed what others
// may show, the others are asked again. A piece that fails says so where it stands, and the rest go on.

import { failed, h, lent, onApps, stats, store } from '/auth/static/site.js';
import type { DayPiece, Stat } from '/auth/static/site.js';

export type Place = DayPiece['place'];
const kept = store('today');  // the person's choices, a piece's each under the names of its app and itself

/** Draw the pieces of `day` into the hosts of their places; `head` holds what the day comes to. */
export async function pieces(day: string, today: string, hosts: Partial<Record<Place, HTMLElement>>, head: HTMLElement, opts: { small: boolean; go: (day: string) => void }): Promise<void> {
  const on = new Set(onApps().map(c => c.id));
  const all = (await lent<DayPiece[], { app: string; piece: DayPiece }[]>('day', (list, app) => (on.has(app) ? list.map(piece => ({ app, piece })) : null))).flat()
    .filter(({ piece }) => hosts[piece.place] && !(opts.small && piece.page));
  const held = kept.keys();  // asked once: a key the account has not is not asked for
  const numbers: Stat[][] = all.map(() => []), again: (() => Promise<unknown>)[] = [];
  await Promise.all(all.map(async ({ app, piece }, i) => {
    const el = h('section', { class: opts.small ? 'day-piece' : 'card section day-piece', 'data-piece': `${app}.${piece.id}` });
    const key = (name: string): string => `${app}.${piece.id}.${name}`;
    hosts[piece.place]!.append(el);
    const draw = async (): Promise<void> => {
      try {
        const redraw = await piece.draw(el, { day, today, small: opts.small, go: opts.go,
          changed: () => again.forEach((f, k) => { if (k !== i) void f?.().catch(() => undefined); }),
          says: list => { numbers[i] = list; head.replaceChildren(stats(numbers.flat())); },
          get: async name => kept.get(key(name), await held), put: (name, value) => void kept.put(key(name), value) });
        if (redraw) again[i] = redraw;
      } catch (e) { console.warn('day', app, e); failed(el, e, () => void draw()); }
    };
    await draw();
  }));
}
