// The blog's own service behind a Playwright route (blog-host.py answers; no socket): the public host as nginx serves it —
// the built files of the pages' parts and of the open apps beside it — and the site's writing API for mock.js.
const { spawn } = require('child_process');
const fs = require('fs'), path = require('path'), readline = require('readline');

const ORIGIN = 'https://blog.m00nny.kr';
const TYPES = { '.js': 'text/javascript', '.css': 'text/css', '.html': 'text/html; charset=utf-8', '.svg': 'image/svg+xml', '.woff2': 'font/woff2', '.json': 'application/json' };
const OPEN_CSP = /^OPEN_CSP = "(.*)"$/m.exec(fs.readFileSync(path.join(__dirname, '../../src/portal/site.py'), 'utf8'))[1].replace('SITE', 'https://www.m00nny.kr');

let child = null, n = 0;
const waiting = new Map();
function ask(host, method, at, headers = {}, body = null, uid = 'alice') {
  if (!child) {
    child = spawn('python3', [path.join(__dirname, 'blog-host.py')], { stdio: ['pipe', 'pipe', 'inherit'] });
    for (const x of [child, child.stdin, child.stdout]) x.unref();  // a sweep that does not know of it ends when its browser does
    readline.createInterface({ input: child.stdout }).on('line', (l) => { const d = JSON.parse(l); waiting.get(d.n)(d); waiting.delete(d.n); });
  }
  return new Promise((done) => {
    waiting.set(++n, (d) => done({ status: d.status, headers: d.headers, body: Buffer.from(d.body, 'base64') }));
    child.stdin.write(`${JSON.stringify({ n, host, method, path: at, headers, uid, body: body ? body.toString('base64') : '' })}\n`);
  });
}
const file = (route, root, rel, headers = {}) => {
  const p = path.join(root, decodeURIComponent(rel));
  if (!p.startsWith(root) || !fs.existsSync(p) || fs.statSync(p).isDirectory()) return route.fulfill({ status: 404, body: 'not found' });
  return route.fulfill({ status: 200, headers: { 'Content-Type': TYPES[path.extname(p)] || 'application/octet-stream', ...headers }, body: fs.readFileSync(p) });
};

/** Everything a reader's browser asks the public host for; `asked`: every address, for what a page may not ask. */
async function handle(route, asked = []) {
  const req = route.request(), url = new URL(req.url());
  asked.push(url.href);
  if (url.pathname.startsWith('/apps/site/')) return file(route, process.env.DIST_ROOT, url.pathname.slice(11), { 'Access-Control-Allow-Origin': '*' });
  if (url.pathname.startsWith('/apps/eq-sandbox/api/')) return route.fulfill({ status: 404, body: '' });
  if (url.pathname.startsWith('/apps/eq-sandbox/')) return file(route, process.env.EQ_ROOT, url.pathname.slice(17) || 'index.html', { 'Content-Security-Policy': OPEN_CSP });
  const a = await ask('public', req.method(), url.pathname + url.search, req.headers(), req.postDataBuffer());
  // where an answered route leads is not asked of the route (Playwright): the page goes there by itself
  if (a.status === 301) return route.fulfill({ status: 200, contentType: 'text/html', body: `<script>location.replace(${JSON.stringify(a.headers.location)})</script>` });
  return route.fulfill(a);
}

/** The one thing the public host asks of the site: who reads. `reader.uid`: who is signed in there (null: nobody). */
const SITE = 'https://www.m00nny.kr', reader = { uid: null };
async function told(route, asked) {
  const req = route.request(), url = new URL(req.url());
  asked?.push(req.url());
  const headers = { 'Access-Control-Allow-Origin': ORIGIN, 'Access-Control-Allow-Credentials': 'true' };
  if (url.pathname === '/auth/api/v1/reader') return route.fulfill({ status: 200, contentType: 'application/json', headers, body: JSON.stringify({ uid: reader.uid }) });
  if (url.pathname === '/blog/api/v1/reader') {
    const a = await ask('site', 'GET', url.pathname, { ...req.headers(), origin: ORIGIN }, null, reader.uid);
    return route.fulfill({ ...a, body: JSON.stringify({ ...JSON.parse(a.body), prefs: reader.prefs ?? {} }) });
  }
  return route.fulfill({ status: 200, contentType: 'text/html', body: '<title>the site</title>' });
}

module.exports = {
  ORIGIN, ask, reader,
  install: async (context, asked) => { await context.route(`${SITE}/**`, (r) => told(r, asked)); await context.route(`${ORIGIN}/**`, (r) => handle(r, asked)); },
  /** Its addresses alone, for a page of the mock site that shows something of it. */
  beside: (context) => context.route(`${ORIGIN}/**`, (r) => handle(r)),
  /** The site's writing API, for a page of the mock site. */
  api: async (route, uid) => { const req = route.request(), url = new URL(req.url()); return route.fulfill(await ask('site', req.method(), url.pathname + url.search, { ...req.headers(), origin: undefined }, req.postDataBuffer(), uid)); },  // the mock's own origin is not the site's
  stop: () => { child?.stdin.end(); child = null; },
};
