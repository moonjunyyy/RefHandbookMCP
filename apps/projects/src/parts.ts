// What the projects app lends the others (docs/frame.md §1.9, `provides` of apps/projects/app.toml): what a project says to
// someone who may join it, for a place that offers projects.
// Built into dist/parts.js, one instance with what the app's own pages have of it.

export { about } from './projects';

declare module '/auth/static/site.js' { interface Parts { projects: typeof import('./parts') } }
