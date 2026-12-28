// What the projects app lends the others (docs/frame.md §1.9, `provides` of apps/projects/app.toml): what a project says to
// someone who may join it, for a place that offers projects.
// Built by web/ into dist/parts/projects.js, one instance with the app's own page.

export { about } from '../src/pages/projects';

declare module '/auth/static/site.js' { interface Parts { projects: typeof import('./projects') } }
