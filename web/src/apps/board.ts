// The public board: one page.

import { app } from '../lib/app';
import { boardPage } from '../pages/board';

export default app(() => [
  [/^\/board\/?$/, boardPage],
]);
