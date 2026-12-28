// The blog, where it is written (docs/blog.md): the posts, and one of them. Where it is read is another host's.

import { wears } from '/auth/static/site.js';
import { app } from '/apps/site/shared/1/app.js';
import { postPage, postsPage } from './blog';

/** A post as it is read, where it is read too; and what is this app's own. */
export const styles = wears(new URL('/auth/static/post.css', location.origin), new URL('./app.css', import.meta.url));

export default app(ctx => [
  [/^\/blog\/?$/, postsPage],
  [/^\/blog\/([0-9a-f]+)\/?$/, id => postPage(ctx, id)],
]);
