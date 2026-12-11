// shell.js — a page a service renders itself (the sign-in's pages, the account's, the handbook's approvals and
// consent page) takes the site's frame the way every app does (docs/frame.md §1): the person's settings
// applied, then the site's header in the place of the page's own. The page's markup carries the same
// skeleton as the site's pages (web/index.html): <header><a class=brand id=brand><nav id=nav></header>, which
// is what a browser without scripts shows. theme.js, before the stylesheet, has set the theme and the look.
import { chrome, load } from './site.js';

await load();
chrome();
