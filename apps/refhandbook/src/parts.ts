// What the connector's app lends the others (docs/frame.md §1.9, `provides` of apps/refhandbook/app.toml): what a shared copy
// of a preset or a layer holds, drawn as its own pages draw it, for whoever thinks of taking it.
// Built into dist/parts.js, one instance with what the app's own pages have of it.

import { late, wears } from '/auth/static/site.js';
import type { DayPiece } from '/auth/static/site.js';

export const styles = wears(new URL('./parts.css', import.meta.url));

export { shared } from './shared';
/** What waits for the person's word, for the page of today (docs/today.md). */
export const day: DayPiece[] = [{ id: 'waits', place: 'first', draw: async (host, d) => (d.day === d.today ? (await late(() => import('./waiting'))).waiting(host, d) : undefined) }];
/** The review panel's expert seat, on the site's settings page: fetched when that page is, not with the site. */
export const settings = async (): Promise<HTMLElement | null> => (await late(() => import('./review-setting'))).settings();

declare module '/auth/static/site.js' { interface Parts { refhandbook: typeof import('./parts') } }
