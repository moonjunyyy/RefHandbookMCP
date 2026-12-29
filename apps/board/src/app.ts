// The public board: one page.

import { wears } from '/auth/static/site.js';
import { app } from '/apps/site/shared/1/app.js';
import { boardPage } from './board';

export const styles = wears(new URL('./app.css', import.meta.url));

export default app(() => [
  [/^\/board\/?$/, boardPage],
]);
