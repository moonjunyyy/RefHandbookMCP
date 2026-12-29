// What the connector's app lends the others (docs/frame.md §1.9, `provides` of apps/refhandbook/app.toml): what a shared copy
// of a preset or a layer holds, drawn as its own pages draw it, for whoever thinks of taking it.
// Built into dist/parts.js, one instance with what the app's own pages have of it.

import { wears } from '/auth/static/site.js';

export const styles = wears(new URL('./parts.css', import.meta.url));

export { shared } from './shared';
/** The review panel's expert seat, on the site's settings page. Its pages' module draws it (app.ts `settings`), brought from
 * beside this one when the settings page asks, so that neither this module nor any first loading carries it (web/e2e/alone.mjs:
 * the shell and every app's first loading together stay under 150 KB). A name the builder does not follow: the module is the
 * app's own entry, already built beside this one. */
const PAGES = 'app.js';
export const settings = async (): Promise<HTMLElement | null> =>
  ((await import(/* @vite-ignore */ new URL(PAGES, import.meta.url).href)) as { settings: () => Promise<HTMLElement | null> }).settings();

declare module '/auth/static/site.js' { interface Parts { refhandbook: typeof import('./parts') } }
