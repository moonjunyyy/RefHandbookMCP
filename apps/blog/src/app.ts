// The blog, where it is written (docs/blog.md): the posts, one of them, and how the blog looks. Where it is read is another host's.

import { late, wears } from '/auth/static/site.js';
import { app } from '/apps/site/shared/1/app.js';
import { postsPage } from './blog';

/** A post as it is read, where it is read too; and what is this app's own. */
export const styles = wears(new URL('/auth/static/post.css', location.origin), new URL('./app.css', import.meta.url));

export default app(ctx => [
  [/^\/blog\/?$/, postsPage],
  [/^\/blog\/look\/?$/, async () => (await late(() => import('./look'))).lookPage()],  // …and the next: fetched by whoever opens it
  [/^\/blog\/([0-9a-f]+)\/?$/, async id => (await late(() => import('./write'))).postPage(ctx, id)],
]);
