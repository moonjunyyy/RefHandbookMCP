// The files: the storage places, and a folder of one. The pages are fetched by whoever opens them: the site loads every app's
// module at its start.

import { app } from '/apps/site/shared/1/app.js';
import './i18n';  // a module's words are fetched as it is brought: before its pages are

export default app(() => [
  [/^\/files\/?$/, async () => (await import('./files')).places()],
  [/^\/files\/([0-9a-f]+)\/?$/, async id => (await import('./files')).place(id)],
]);
