// The public board: one page.

import { app } from '/apps/site/shared/1/app.js';
import { boardPage } from '../pages/board';

export default app(() => [
  [/^\/board\/?$/, boardPage],
]);
