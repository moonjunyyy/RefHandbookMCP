// What the projects app lends the others (docs/frame.md §1.9, `provides` of apps/projects/app.toml): a project as a card, for
// a place that offers projects to join.
// Built by web/ into dist/parts/projects.js, one instance with the app's own page.

export { card } from '../src/pages/projects';

declare module '/auth/static/site.js' { interface Parts { projects: typeof import('./projects') } }
