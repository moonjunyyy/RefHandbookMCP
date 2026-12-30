// What the mock site (web/e2e/mock.js) has of the photo folders: their service as it is (photos-host.py runs portal/photos.py on
// photos made up for it), the tests' small model in the place of the build's, and the pages for the measures.
const { spawn } = require('child_process');
const fs = require('fs'), path = require('path'), readline = require('readline');

const MODEL = process.env.PHOTO_MODEL || path.join(__dirname, '../../../tests/photo-model');  // PHOTO_MODEL=<…>/apps/photos/dist/model: with the site's own
let child = null, n = 0, ready = null;
const waiting = new Map();
/** The service, started by the first that asks: {library, books, odd, place}. */
function start(env = {}) {
  ready ??= new Promise((done) => {
    child = spawn('python3', [path.join(__dirname, 'photos-host.py')], { stdio: ['pipe', 'pipe', 'inherit'], env: { ...process.env, ...env } });
    for (const x of [child, child.stdin, child.stdout]) x.unref();
    waiting.set(0, done);
    readline.createInterface({ input: child.stdout }).on('line', (l) => { const d = JSON.parse(l); waiting.get(d.n)(d); waiting.delete(d.n); });
  });
  return ready;
}
async function ask(q) {
  await start();
  return new Promise((done) => {
    waiting.set(++n, (d) => done({ status: d.status, headers: d.headers, body: Buffer.from(d.body, 'base64') }));
    child.stdin.write(`${JSON.stringify({ n, ...q })}\n`);
  });
}

const all = () => start({ PHOTO_AGAIN: '1' });  // for the measures, which start nothing themselves: with photos that are out of place and files that are the same
const L = '/photos/_', B = '/photos/_books', O = '/photos/_odd';  // the libraries there are, by names the measures can write down: their own are made up anew each time
module.exports = {
  start, ask,
  guides: ['photos-policy'],
  pages: [['/photos', '.library'], [L, '.cover img[src]'], [`${L}?all=1`, '.shot img[src]'], [B, '.cover img[src]'], [`${B}?folder=${encodeURIComponent('만화/모험')}`, '.cover img[src]'], [`${B}?folder=${encodeURIComponent('만화/모험/1권')}`, '.shot img[src]'], [`${L}/sort`, '.sort-group .shot'], [`${L}/sort?of=astray`, '.sort-group .shot'], [`${L}/sort?of=same`, '.same-one'], [`${L}/policy`, '.trial-line'], [O, '.cover img[src]'], [`${O}/policy`, '.many-one']],
  /** The answer to a request, or null: it is not for this app. */
  async answer(route, { req, path: p, uid, json }) {
    if (p.startsWith('/apps/photos/model/')) {
      const at = path.join(MODEL, p.slice('/apps/photos/model/'.length));
      return fs.existsSync(at) ? route.fulfill({ status: 200, contentType: 'application/octet-stream', body: fs.readFileSync(at) }) : route.fulfill({ status: 404, body: '' });
    }
    const raw = /^\/vault\/api\/v1\/storage\/(\w+)\//.exec(p);
    if (p === '/photos/api/v1/at' && !ready) return json(200, { libraries: [] });  // the files' pages alone: nobody asked for photos
    if (!p.startsWith('/photos/api/v1/') && !(raw && raw[1] === (await all()).place)) return null;
    if (!uid) return json(401, { error: 'sign in first' });
    const url = new URL(req.url()), at = url.pathname.replace('/libraries/_books', `/libraries/${(await all()).books}`).replace('/libraries/_odd', `/libraries/${(await all()).odd}`).replace(/\/libraries\/_(?=\/|$)/, `/libraries/${(await all()).library}`);
    const said = await ask({ method: req.method(), path: at + url.search, headers: req.headers(), body: (req.postDataBuffer() ?? Buffer.from('')).toString('base64') });
    // asked by such a name, it answers by it: the page's links, and the tab that is open, are then of that name too
    const name = /\/libraries\/(_\w*)/.exec(url.pathname)?.[1], own = name && { _: (await all()).library, _books: (await all()).books, _odd: (await all()).odd }[name];
    return route.fulfill(own && /json/.test(JSON.stringify(said.headers ?? {})) ? { ...said, body: said.body.toString().replaceAll(own, name) } : said);
  },
};
