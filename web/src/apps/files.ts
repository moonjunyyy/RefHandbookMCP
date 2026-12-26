// The files: the storage places, and a folder of one.

import { app } from '../lib/app';
import * as files from '../pages/files';

export default app(() => [
  [/^\/files\/?$/, files.places],
  [/^\/files\/([0-9a-f]+)\/?$/, files.place],
]);
