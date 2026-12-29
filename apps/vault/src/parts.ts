// What the notes lend the others (docs/frame.md §1.9, `provides` of apps/vault/app.toml): the note of a day, for the page of today
// (docs/today.md).

import { wears } from '/auth/static/site.js';
import type { DayPiece } from '/auth/static/site.js';
import './i18n';

export const styles = wears(new URL('./parts.css', import.meta.url));

export const day: DayPiece[] = [{ id: 'note', place: 'foot', page: true, draw: async (host, d) => (await import('./day')).note(host, d) }];

declare module '/auth/static/site.js' { interface Parts { vault: typeof import('./parts') } }
