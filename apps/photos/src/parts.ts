// What the photo folders lend the others (docs/frame.md §1.9): to the pages of the files, what a folder or a picture is here.

import { late } from '/auth/static/site.js';

export const files = async (...asked: Parameters<typeof import('./lens').files>) => (await late(() => import('./lens'))).files(...asked);

declare module '/auth/static/site.js' { interface Parts { photos: typeof import('./parts') } }
