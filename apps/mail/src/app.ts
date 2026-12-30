// The mail that was received (docs/mail.md): it and one of it, what is received, and the mailboxes it comes from. Nothing here
// sends, answers or marks.

import { late, wears } from '/auth/static/site.js';
import { app } from '/apps/site/shared/1/app.js';

export const styles = wears(new URL('/auth/static/blocks.css', location.origin), new URL('./app.css', import.meta.url));

export default app(ctx => [
  [/^\/mail\/?$/, async () => (await late(() => import('./list'))).list('', ctx)],
  [/^\/mail\/m\/([0-9a-f]{16})\/?$/, async id => (await late(() => import('./list'))).list(id, ctx)],
  [/^\/mail\/rules\/?$/, async () => (await late(() => import('./rules'))).rules(ctx)],
  [/^\/mail\/boxes\/?$/, async () => (await late(() => import('./boxes'))).boxes()],
]);
