// The app on a page of its own: under `npm run dev`, or where the site's shell is not published. The shell does the same
// (RefHandbookMCP web/src/main.ts), with the other apps beside it.
import { chrome, drawPage, load, main } from '/auth/static/site.js';
import page from './page';

await load();
chrome();
await drawPage(page, main(), 'wordgen', location.pathname);
