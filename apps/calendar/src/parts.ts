// What the calendar lends the others (docs/frame.md §1.9, `provides` of apps/calendar/app.toml): a day as it stands on it — how
// full its week is, and its hours — for the page of today (docs/today.md).

import { late, wears } from '/auth/static/site.js';
import type { DayPiece } from '/auth/static/site.js';

export const styles = wears(new URL('./parts.css', import.meta.url));

export const day: DayPiece[] = [
  { id: 'week', place: 'top', page: true, draw: async (host, d) => (await late(() => import('./day'))).week(host, d) },
  { id: 'hours', place: 'main', draw: async (host, d) => (await late(() => import('./day'))).hours(host, d) },
];

declare module '/auth/static/site.js' { interface Parts { calendar: typeof import('./parts') } }
