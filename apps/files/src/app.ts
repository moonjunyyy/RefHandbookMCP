// The files: the storage places, and a folder of one. The pages are fetched by whoever opens them: the site loads every app's
// module at its start.

import { late } from '/auth/static/site.js';
import { app } from '/apps/site/shared/1/app.js';

export default app(() => [
  [/^\/files\/?$/, async () => (await late(() => import('./files'))).places()],
  [/^\/files\/([0-9a-f]+)\/?$/, async id => (await late(() => import('./files'))).place(id)],
]);
