// What the to-do app lends the others (docs/frame.md §1.9, `provides` of apps/todo/app.toml): the list of to-dos, drawn and
// changed in place; what a thing is linked to; how a to-do's day is said; asking for its time, and taking it.
// Built into dist/parts.js, one instance with what the app's own pages have of it.

import { late, wears } from '/auth/static/site.js';
import type { DayPiece } from '/auth/static/site.js';

export const styles = wears(new URL('./parts.css', import.meta.url));

export { linked } from './lib/linked';
export { taskList as list } from './lib/tasks';
export { askTime, said, takeTime } from './lib/todo';
/** What a day has to do, for the page of today (docs/today.md). */
export const day: DayPiece[] = [{ id: 'tasks', place: 'side', draw: async (host, d) => (await late(() => import('./day'))).tasks(host, d) }];

declare module '/auth/static/site.js' { interface Parts { todo: typeof import('./parts') } }
