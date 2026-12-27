// What the to-do app lends the others (docs/frame.md §1.9, `provides` of apps/todo/app.toml): the list of to-dos, drawn and
// changed in place; what a thing is linked to; how a to-do's day is said; asking for its time, and taking it.
// Built by web/ into dist/parts/todo.js, one instance with the app's own page.

export { linked } from '../src/lib/linked';
export { taskList as list } from '../src/lib/tasks';
export { askTime, said, takeTime } from '../src/lib/todo';

declare module '/auth/static/site.js' { interface Parts { todo: typeof import('./todo') } }
