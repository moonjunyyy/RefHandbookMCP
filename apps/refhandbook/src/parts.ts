// What the connector's app lends the others (docs/frame.md §1.9, `provides` of apps/refhandbook/app.toml): what a shared copy
// of a preset or a layer holds, drawn as its own pages draw it, for whoever thinks of taking it.
// Built into dist/parts.js, one instance with what the app's own pages have of it.

import { wears } from '/auth/static/site.js';

export const styles = wears(new URL('./parts.css', import.meta.url));

export { shared } from './shared';
export { settings } from './review-setting';  // the review panel's expert seat, on the site's settings page

declare module '/auth/static/site.js' { interface Parts { refhandbook: typeof import('./parts') } }
