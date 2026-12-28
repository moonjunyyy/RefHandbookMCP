// The connector's words: Korean, which is its own key; what each other language says is a file of its own, fetched by whoever reads that
// language and by nobody else (words, web/frame/i18n.ts).

import { words } from '/auth/static/site.js';

export const { t, n_ } = words({ en: () => import('./en/refhandbook') });
