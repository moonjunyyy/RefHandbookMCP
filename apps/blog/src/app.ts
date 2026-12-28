// The blog, where it is written (docs/blog.md): the posts, and one of them. Where it is read is another host's.

import { app } from '/apps/site/shared/1/app.js';
import { postPage, postsPage } from './blog';

export default app(ctx => [
  [/^\/blog\/?$/, () => postsPage(ctx)],
  [/^\/blog\/([0-9a-f]+)\/?$/, id => postPage(ctx, id)],
]);
