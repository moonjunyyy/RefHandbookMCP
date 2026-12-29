// blog.js — a page of the public host (docs/blog.md), as a reader gets it: the site's frame with nobody signed in, the
// header in the place of the page's own, and the post drawn from its words. The server wrote the words into the page, so
// they are there before this runs and without it.
import { chrome, frame, load, settle } from './site.js';

await load();
chrome();
for (const row of document.querySelectorAll('main .segs')) settle(row, 'tags');
// whose page it is may change it: the ways to do that are in the page, and are shown once the site has said who reads
const own = document.querySelector('.blog-own');
if (own) document.addEventListener('reader', () => {
  const { blog } = own.dataset, r = frame.reader;
  own.hidden = !r || (blog ? r.blog !== blog : !r.admin);
});
const at = document.querySelector('[data-post]');
if (at) {
  const { drawPost } = await import('/apps/site/shared/1/post.js');
  const words = at.querySelector('.written').textContent;
  await drawPost(at, words, { raw: name => at.dataset.post + encodeURIComponent(name), opens: Object.assign({}, ...frame.open.map(o => o.opens)) });
  if (location.hash) document.getElementById(decodeURIComponent(location.hash.slice(1)))?.scrollIntoView();
}
