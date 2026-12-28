// What the mock site (web/e2e/mock.js) has of the blog: its service, as it is (web/e2e/blog-host.py runs portal/blog.py with
// its store in memory and the posts that come with the site); and the page, for the measures that go over every page of the site.
const host = require('../../../web/e2e/blog-host');

module.exports = {
  pages: [['/blog', '.blog-mine li']],
  /** The answer to a request, or null: it is not for this app. */
  async answer(route, { path, uid, json }) {
    if (!path.startsWith('/blog/api/v1/')) return null;
    if (!uid) return json(401, { error: 'sign in first' });
    await host.api(route, uid);
    return true;
  },
};
