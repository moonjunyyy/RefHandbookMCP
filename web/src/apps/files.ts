// The files: the storage places, and a folder of one.

import { app } from '/apps/site/shared/1/app.js';
import * as files from '../pages/files';

export default app(() => [
  [/^\/files\/?$/, files.places],
  [/^\/files\/([0-9a-f]+)\/?$/, files.place],
]);
