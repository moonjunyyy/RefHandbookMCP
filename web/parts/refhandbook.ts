// What the connector's app lends the others (docs/frame.md §1.9, `provides` of apps/refhandbook/app.toml): what a shared copy
// of a preset or a layer holds, drawn as its own pages draw it, for whoever thinks of taking it.
// Built by web/ into dist/parts/refhandbook.js, one instance with the app's own pages.

export { shared } from '../src/pages/shared';

declare module '/auth/static/site.js' { interface Parts { refhandbook: typeof import('./refhandbook') } }
