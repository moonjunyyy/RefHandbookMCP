// What the mock site (web/e2e/mock.js) has of the blog: its service, as it is (web/e2e/blog-host.py runs portal/blog.py with
// its store in memory and the posts that come with the site); and the page, for the measures that go over every page of the site.
const host = require('../../../web/e2e/blog-host');

module.exports = {
  pages: [['/blog', '.blog-mine li'], ['/blog/look', '.look-preview']],
  /** The answer to a request, or null: it is not for this app. */
  async answer(route, { path, uid, json }) {
    if (!path.startsWith('/blog/api/v1/')) return null;
    if (!uid) return json(401, { error: 'sign in first' });
    // the page of a blog's look needs a blog: who comes to it by its address has one
    if (path === '/blog/api/v1/posts' && /\/blog\/look$/.test(route.request().headers().referer ?? '') && !JSON.parse((await host.ask('site', 'GET', path, {}, null, uid)).body).blog) {
      await host.ask('site', 'PUT', '/blog/api/v1/blog', { 'x-requested-with': 'fetch', 'content-type': 'application/json' },
        Buffer.from(JSON.stringify({ name: 'paper', title: '펜과 종이', about: '적어 두는 곳', links: [{ label: 'GitHub', url: 'https://github.com/' }] })), uid);
    }
    await host.api(route, uid);
    return true;
  },
};
